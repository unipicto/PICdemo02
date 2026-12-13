"""3D assembly: the chip board from KiCad plus chip, carrier, cooler, lens ferrule and base plate, and the
controller board from KiCad plugged on top.

Run with FreeCAD's command-line Python:  "<FreeCAD>/bin/freecadcmd" pcb/assembly.py
  -> pcb/assembly.step and pcb/assembly.FCStd

Coordinates are those of pcb/picdemo01.step: mm, origin at the board's south-west
corner, board bottom at z = 0. The added parts are plain blocks at nominal size; they
show fit and stack height, they are not manufacturing models.
"""
import os

import FreeCAD
import Import
import Part

HERE = os.path.dirname(os.path.abspath(__file__))
T_PCB = 1.6
# from make_board.py: board 34 x 60, notch x 25.2..34, y 27.7..32.3, chip south-west corner at (27.0, 28.7)
NOTCH = (25.2, 27.7, 34.0, 32.3)
CHIP_XY, CHIP = (27.0, 28.7), (6.65, 2.6, 0.35)          # cleaved length, width, thickness (assumed, as in the README)
DIE = (25.89, 30.03, 1.04, 0.87, 0.203)                  # receive amplifier die, from make_carrier.py: x, y, length, width, thickness
CARRIER_T, TEC_T, GAP, PLATE_T = 0.635, 1.9, 0.2, 4.0
STANDOFF = 4.0                                           # board bottom to plate: the header pins reach 3 mm below the board
LENS_Y, FERRULE = 1.425, (3.0, 2.45, 1.25)               # lens array centre on the chip; ferrule length, width, height
# Controller: its sockets sit 34 mm right of the chip board's headers in KiCad (controller/fit_check.py); each STEP
# file has its origin at its board's south-west corner, so the controller's file moves by (-100, -35) mm here.
CTL_SHIFT = (-100.0, -35.0)
HEADER_BODY, SOCKET = 1.0, 4.49                          # 1.27 mm header plastic and socket body height, from KiCad's models
SHARED_HOLES = ((13.0, 42.0), (13.0, 18.0))              # M3 holes through both boards
CTL_CORNERS = ((-96.5, -31.5), (-5.5, -31.5), (-96.5, 91.5), (-5.5, 91.5))

doc = FreeCAD.newDocument("picdemo01")
Import.insert(os.path.join(HERE, "picdemo01.step"), doc.Name)
doc.recompute()


def world(o):
    """The object's shape where it really sits (connectors are placed copies of one model)."""
    shape = o.Shape.copy()
    shape.Placement = o.getGlobalPlacement()
    return shape


solids = [world(o) for o in doc.Objects if o.isDerivedFrom("Part::Feature") and o.Shape.Solids]      # leaves, not the containers
chip_labels = [o.Label for o in doc.Objects if o.isDerivedFrom("Part::Feature") and o.Shape.Solids]
before = set(doc.Objects)
Import.insert(os.path.join(HERE, "..", "controller", "controller.step"), doc.Name)
doc.recompute()
z_ctl = T_PCB + HEADER_BODY + SOCKET                     # controller board bottom: socket bodies rest on the header plastic
for o in doc.Objects:
    if o not in before and not o.InList:
        o.Placement.Base = o.Placement.Base + FreeCAD.Vector(CTL_SHIFT[0], CTL_SHIFT[1], z_ctl)
doc.recompute()
ctl_objs = [o for o in doc.Objects if o not in before and o.isDerivedFrom("Part::Feature") and o.Shape.Solids]
ctl = [(o.Label, world(o)) for o in ctl_objs]
box = FreeCAD.BoundBox()
for shape in solids:
    box.add(shape.BoundBox)
print("board with connectors: x %.1f..%.1f  y %.1f..%.1f  z %.1f..%.1f" % (box.XMin, box.XMax, box.YMin, box.YMax, box.ZMin, box.ZMax))


def block(name, x, y, z, dx, dy, dz):
    obj = doc.addObject("Part::Feature", name)
    obj.Shape = Part.makeBox(dx, dy, dz, FreeCAD.Vector(x, y, z))
    return obj


# The carrier's top is level with the board's, so the bonds between them are flat; chip and die stand on it.
z_chip = T_PCB
z_carrier = z_chip - CARRIER_T
z_tec = z_carrier - TEC_T
x0, y0 = NOTCH[0] + GAP, NOTCH[1] + GAP
facet = CHIP_XY[0] + CHIP[0]
x1 = facet - 0.05                                        # the facet overhangs the carrier so the ferrule can come close
carrier = block("carrier_AlN", x0, y0, z_carrier, x1 - x0, NOTCH[3] - NOTCH[1] - 2 * GAP, CARRIER_T)
tec = block("cooler", x0, y0, z_tec, x1 - x0, NOTCH[3] - NOTCH[1] - 2 * GAP, TEC_T)
chip = block("chip_InP", CHIP_XY[0], CHIP_XY[1], z_chip, *CHIP)
die = block("receive_amplifier_die", DIE[0], DIE[1], T_PCB, *DIE[2:])
ferrule = block("lens_ferrule", facet + 0.05, CHIP_XY[1] + LENS_Y - FERRULE[1] / 2, z_chip + CHIP[2] - FERRULE[2] / 2, *FERRULE)   # centred on the waveguides at the chip top
plate = block("base_plate", -103.0, -38.0, -STANDOFF - PLATE_T, 146.0, 136.0, PLATE_T)                  # under both boards
pedestal = block("pedestal", x0 - 1.0, y0 - 1.0, -STANDOFF, NOTCH[2] - x0 + 4.0, NOTCH[3] - NOTCH[1] - 2 * GAP + 2.0, z_tec + STANDOFF)
spacers = [block("spacer%d" % (i + 1), x - 3.0, y - 3.0, -STANDOFF, 6.0, 6.0, STANDOFF) for i, (x, y) in enumerate(((2.5, 48.0), (2.5, 12.0), (13.0, 42.0), (13.0, 18.0)))]
upper = [block("board_spacer%d" % (i + 1), x - 2.5, y - 2.5, T_PCB, 5.0, 5.0, z_ctl - T_PCB) for i, (x, y) in enumerate(SHARED_HOLES)]
posts = [block("controller_post%d" % (i + 1), x - 3.0, y - 3.0, -STANDOFF, 6.0, 6.0, z_ctl + STANDOFF) for i, (x, y) in enumerate(CTL_CORNERS)]
doc.recompute()

# self-check: nothing added may cut into the board or a connector, and the stack must close on the plate
pcb = max(solids, key=lambda shape: shape.Volume)
assert abs(pcb.BoundBox.ZLength - T_PCB) < 0.2 and abs(pcb.BoundBox.XLength - 34.0) < 0.1, "largest solid is not the bare board"
added = [carrier, tec, chip, die, ferrule, plate, pedestal] + spacers + upper + posts
for part in added:
    for shape in solids:
        if shape is pcb and part in spacers + upper:
            continue                                         # spacers touch the board face
        assert part.Shape.common(shape).Volume < 1e-6, part.Name + " cuts into the board or a connector"
for i, a in enumerate(added):
    for b in added[i + 1:]:
        assert a.Shape.common(b.Shape).Volume < 1e-6, a.Name + " cuts into " + b.Name
assert abs(tec.Shape.BoundBox.ZMin - pedestal.Shape.BoundBox.ZMax) < 1e-6 and abs(pedestal.Shape.BoundBox.ZMin - plate.Shape.BoundBox.ZMax) < 1e-6
assert chip.Shape.BoundBox.YMin > carrier.Shape.BoundBox.YMin and chip.Shape.BoundBox.YMax < carrier.Shape.BoundBox.YMax
assert abs(carrier.Shape.BoundBox.ZMax - T_PCB) < 1e-6 and die.Shape.BoundBox.XMax < CHIP_XY[0]
print("chip top z %.2f, board top z %.2f, cooler z %.2f..%.2f, plate top z %.2f" % (chip.Shape.BoundBox.ZMax, T_PCB, z_tec, z_carrier, -STANDOFF))

# the controller: header pins may enter sockets, nothing else may touch; every socket stands on a header
def near(a, b):
    return a.BoundBox.intersect(b.BoundBox)


mate = lambda la, lb: "PinSocket" in la and "PinHeader" in lb
clashes = []
for label, shape in ctl:
    others = [(l, s) for l, s in zip(chip_labels, solids)] + [(o.Name, o.Shape) for o in added if o not in posts]
    for other_label, other in others:
        if near(shape, other) and not mate(label, other_label) and shape.common(other).Volume > 1e-6:
            clashes.append("%s / %s" % (label, other_label))
assert not clashes, "controller clashes: " + ", ".join(clashes)
sockets = [s for l, s in ctl if "PinSocket" in l and "P1.27mm" in l]         # the 2.54 mm strips on top carry the Ethernet module
headers = [s for l, s in zip(chip_labels, solids) if "PinHeader_1x" in l]
assert len(sockets) == 5 and all(any(near(s, h) for h in headers) for s in sockets), "a socket is not over a header"
print("controller board bottom z %.2f: %d solids, sockets on %d headers, no clashes" % (z_ctl, len(ctl), len(sockets)))

Import.export([o for o in doc.Objects if not o.InList], os.path.join(HERE, "assembly.step"))     # top-level objects only
doc.saveAs(os.path.join(HERE, "assembly.FCStd"))
print("OK: assembly.step, assembly.FCStd")
