"""3D assembly: the chip board from KiCad plus chip, carrier, cooler, the optical connector and base plate, and
the controller board from KiCad plugged on top.

Run with FreeCAD's command-line Python:  "<FreeCAD>/bin/freecadcmd" pcb/assembly.py
  -> pcb/assembly.step and pcb/assembly.FCStd

Coordinates are those of pcb/picdemo01.step: mm, origin at the board's south-west
corner, board bottom at z = 0. The added parts are plain blocks at nominal size; they
show fit and stack height, they are not manufacturing models.
"""
import math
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
LENS_Y, CHIP_LENS = 1.425, (0.2, 2.45, 1.25)             # lens array centre on the chip; chip-side lens array length, width, height
# The optical connector, from connector_sim.py: 0.5 mm gap, fibre-side lens plate 0.688 mm thick, the ribbon ferrule's
# middle 0.125 mm south of the RX port. Ferrule 8 x 6.4 x 2.5 mm; plug, adaptor and their sizes: recalled from
# catalogue parts, not confirmed against the parts bought. They show the fit and the force path only.
LENS_GAP, FIBRE_LENS, FERRULE_SOUTH, MT = 0.5, 0.688, 0.125, (8.0, 6.4, 2.5)
RIBBON = (80.0, 83.0, 3.2, 0.4)                          # between ferrule and plug: distance, ribbon length, width, thickness
BEND_MIN = 30.0                                          # mm, ordinary single-mode ribbon (bend-insensitive fibre allows less)
PLUG, BOOT, ADAPTOR = (25.0, 12.5, 8.5), (20.0, 8.0, 5.0), (26.0, 13.5, 10.0)
BRACKET = (2.0, 34.0, 20.0)                              # upright: thickness, width, height above the adaptor's axis; foot 20 mm long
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
z_beam, y_beam = z_chip + CHIP[2], CHIP_XY[1] + LENS_Y        # the waveguides are at the chip top
ferrule = block("lens_ferrule", facet, y_beam - CHIP_LENS[1] / 2, z_beam - CHIP_LENS[2] / 2, *CHIP_LENS)   # the lens array glued to the facet


def along(name, x, size, y=None):
    """A block on the fibre axis from x eastwards: size is (length, width, height)."""
    return block(name, x, (y_beam - FERRULE_SOUTH if y is None else y) - size[1] / 2, z_beam - size[2] / 2, *size), x + size[0]


# The fibre side is a separate, standard piece: lens plate, 12-fibre ribbon ferrule, a ribbon with slack, a plug in a
# bulkhead adaptor on a bracket that stands on the base plate. A cable pushed into the adaptor loads the bracket and
# the plate; the slack ribbon carries no push to the ferrule, the lens plate or the cooled carrier.
fibre_lens, x = along("fibre_lens_plate", facet + CHIP_LENS[0] + LENS_GAP, (FIBRE_LENS,) + MT[1:])
mt, x = along("ribbon_ferrule", x, MT)
# Ferrule and boot both hold the ribbon in line, so it bows as a full cosine wave, not as one arc: for a span d with
# slack s the bow is (2/pi) sqrt(d s) high and tightest at its ends and top, radius d^1.5 / (4 pi sqrt(s)).
# shortcut: small-slope formula (the exact curve gives about 5 % more radius here), replace if the margin gets thin
slack = RIBBON[1] - RIBBON[0]
bend, rise = RIBBON[0] ** 1.5 / (4 * math.pi * math.sqrt(slack)), 2 / math.pi * math.sqrt(RIBBON[0] * slack)
assert bend >= BEND_MIN and RIBBON[1] - RIBBON[0] >= 3.0, "ribbon: bend radius %.0f mm, slack %.1f mm" % (bend, RIBBON[1] - RIBBON[0])
ribbon = block("ribbon", x, y_beam - FERRULE_SOUTH - RIBBON[2] / 2, z_beam - RIBBON[3] / 2, RIBBON[0], RIBBON[2], rise + RIBBON[3])   # the space its upward bow takes
boot, x = along("plug_boot", x + RIBBON[0], BOOT)
plug, x = along("connector_plug", x, PLUG)
adaptor, x_out = along("bulkhead_adaptor", x, ADAPTOR)
x_up = x + ADAPTOR[0] / 2 - BRACKET[0] / 2                    # the upright holds the adaptor at its middle
upright = Part.makeBox(BRACKET[0], BRACKET[1], z_beam + BRACKET[2] + STANDOFF, FreeCAD.Vector(x_up, y_beam - FERRULE_SOUTH - BRACKET[1] / 2, -STANDOFF))
foot = Part.makeBox(20.0, BRACKET[1], BRACKET[0], FreeCAD.Vector(x_up, y_beam - FERRULE_SOUTH - BRACKET[1] / 2, -STANDOFF))
bracket = doc.addObject("Part::Feature", "connector_bracket")
bracket.Shape = upright.fuse(foot).cut(adaptor.Shape)
optics = [fibre_lens, mt, ribbon, boot, plug, adaptor, bracket]
plate = block("base_plate", -103.0, -38.0, -STANDOFF - PLATE_T, math.ceil(x_out + 4.0) + 103.0, 136.0, PLATE_T)   # under both boards and the connector bracket
pedestal = block("pedestal", x0 - 1.0, y0 - 1.0, -STANDOFF, NOTCH[2] - x0 + 4.0, NOTCH[3] - NOTCH[1] - 2 * GAP + 2.0, z_tec + STANDOFF)
spacers = [block("spacer%d" % (i + 1), x - 3.0, y - 3.0, -STANDOFF, 6.0, 6.0, STANDOFF) for i, (x, y) in enumerate(((2.5, 48.0), (2.5, 12.0), (13.0, 42.0), (13.0, 18.0)))]
upper = [block("board_spacer%d" % (i + 1), x - 2.5, y - 2.5, T_PCB, 5.0, 5.0, z_ctl - T_PCB) for i, (x, y) in enumerate(SHARED_HOLES)]
posts = [block("controller_post%d" % (i + 1), x - 3.0, y - 3.0, -STANDOFF, 6.0, 6.0, z_ctl + STANDOFF) for i, (x, y) in enumerate(CTL_CORNERS)]
doc.recompute()

# self-check: nothing added may cut into the board or a connector, and the stack must close on the plate
pcb = max(solids, key=lambda shape: shape.Volume)
assert abs(pcb.BoundBox.ZLength - T_PCB) < 0.2 and abs(pcb.BoundBox.XLength - 34.0) < 0.1, "largest solid is not the bare board"
added = [carrier, tec, chip, die, ferrule, plate, pedestal] + spacers + upper + posts + optics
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
print("connector: ferrule z %.2f..%.2f (board top %.2f), ribbon %.0f mm over %.0f mm: bend radius %.0f mm, rises %.1f mm; adaptor face at x %.1f, plate to x %.0f" % (mt.Shape.BoundBox.ZMin, mt.Shape.BoundBox.ZMax, T_PCB, RIBBON[1], RIBBON[0], bend, rise, x_out, plate.Shape.BoundBox.XMax))
assert abs(bracket.Shape.BoundBox.ZMin - plate.Shape.BoundBox.ZMax) < 1e-6 and fibre_lens.Shape.BoundBox.XMin > pcb.BoundBox.XMax, "the bracket stands on the plate; the fibre side is clear of the board"
print("chip top z %.2f, board top z %.2f, cooler z %.2f..%.2f, plate top z %.2f" % (chip.Shape.BoundBox.ZMax, T_PCB, z_tec, z_carrier, -STANDOFF))

# the fibre side touches nothing of the chip board, of what is mounted in its notch, or of what holds it up
fixed = list(zip(chip_labels, solids)) + [(o.Name, o.Shape) for o in [carrier, tec, chip, die, ferrule, pedestal] + spacers]
hits = ["%s / %s" % (o.Name, l) for o in optics for l, s in fixed if o.Shape.BoundBox.intersect(s.BoundBox) and o.Shape.common(s).Volume > 1e-6]
assert not hits, "connector clashes: " + ", ".join(hits)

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
