"""3D assembly: the chip board from KiCad plus chip, carrier, cooler, the optical connector and base plate, and
the controller board from KiCad plugged on top, and the line card beside them.

Run with FreeCAD's command-line Python:  "<FreeCAD>/bin/freecadcmd" pcb/assembly.py
  -> pcb/assembly.step and pcb/assembly.FCStd

Coordinates are those of pcb/picdemo02.step: mm, origin at the board's south-west
corner, board bottom at z = 0. The added parts are plain blocks at nominal size; they
show fit and stack height, they are not manufacturing models. The cooler is drawn with
its two plates, its pellets and its terminal pads, at the sizes of the part in bom.csv.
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
CARRIER_T, GAP, PLATE_T = 0.635, 0.2, 4.0
# The cooler of bom.csv, from its data sheet: cold and hot plate (length, width), plate thickness, height, and the
# pellets' edge and count. The hot plate is 1.2 mm longer at one end and carries the two terminal pads there. That
# end points east: the notch is closed to the west, so the leads can only leave east. The cold plate then lies under
# the amplifier die, the thermistor and every driven section, and the carrier's facet end stands 0.9 mm clear of it.
# Pellet grid, pad size and pad thickness are drawn to look right, they are not from the maker's drawing; the
# leads to J13 are not drawn.
TEC_COLD, TEC_HOT, TEC_PLATE, TEC_T, PELLET, PELLETS = (7.3, 4.1), (8.5, 4.1), 0.25, 0.9, 0.4, (14, 6)
TEC_PAD = (1.0, 1.5, 0.05)
BOSS = 1.0                                               # the pedestal's top is a boss as large as the hot plate: 0.9 mm of cooler does not reach below the board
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
# Line card: an arrangement, not a requirement. It stands on the plate south-east of the chip board, turned half
# round, so its three coaxial jacks face west and its module cage opens east, beside the fibre adaptor. LC_AT is
# where its own origin (south-west corner in linecard.step) lands. From there the TX and RX_N jacks lie 25 and 45 mm
# south of the chip board's RF_in and RX_N jacks: room for a plug and one quarter turn of 15 mm radius.
# Cables are not drawn and their lengths not checked; the RX_P jack is on the chip board's north edge.
LC_AT, LC_HOLES = (159.0, -20.0), ((3.6, 3.6), (80.4, 3.6), (75.5, 40.4), (3.6, 40.4))      # holes: linecard.kicad_pcb H1..H4
LC_JACKS = {"TX": ((82.4, 15.0), (16.5, 1.6)), "RX_P": ((82.4, 25.0), (6.5, 58.4)), "RX_N": ((82.4, 35.0), (6.5, 1.6))}   # card jack, chip board jack
PLATE_SOUTH = -68.0                                      # was -38: 30 mm more for the line card
# Envelopes of parts KiCad's library has no model for. Cage: outline of the footprint (x -49.2..1.25 from its origin
# at 48.8, 27.0), 14.5 mm wide over its pin rows; opening 8.95 mm and module 8.55 mm high (SFF-8432), so 9.7 mm with
# the sheet metal. Module width and the 13 mm it stands out: assumed. Ethernet module (maker's data sheet): board
# 23 x 25 x 1.6 mm, jack 13.61 mm high, 2.54 mm of header plastic on the socket strips; jack 2.7 mm proud of the west
# edge (controller/make_board.py), its depth and width assumed. USB-C shell: 8.94 x 3.26 mm, as images/render_stack.py.
CAGE, MODULE = (-0.4, 50.05, 27.0, 14.5, 9.7), (13.0, 13.4, 8.55)
ETH_BOARD, ETH_ROWS, ETH_STRIP, ETH_JACK = (0.0, 10.5, 25.0, 23.0, 1.6), (11.84, 32.16), (5.13, 20.37, 2.54), (-2.7, 21.0, 16.0, 13.61)
USB_C = ((47.95, 71.95), (-0.6, 6.75), 8.94, 3.26)       # controller J2, J5: y; x from..to; width; height

doc = FreeCAD.newDocument("picdemo02")
Import.insert(os.path.join(HERE, "picdemo02.step"), doc.Name)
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
before = set(doc.Objects)
Import.insert(os.path.join(HERE, "..", "linecard", "linecard.step"), doc.Name)
doc.recompute()
turn = FreeCAD.Placement(FreeCAD.Vector(LC_AT[0], LC_AT[1], 0), FreeCAD.Rotation(FreeCAD.Vector(0, 0, 1), 180))
for o in doc.Objects:
    if o not in before and not o.InList:
        o.Placement = turn.multiply(o.Placement)
doc.recompute()
lc = [(o.Label, world(o)) for o in doc.Objects if o not in before and o.isDerivedFrom("Part::Feature") and o.Shape.Solids]
on_card = lambda x, y: (LC_AT[0] - x, LC_AT[1] - y)      # a point of the card's own frame, in the assembly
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
y_mid = (NOTCH[1] + NOTCH[3]) / 2
y_tec, z_gap = y_mid - TEC_HOT[1] / 2, z_tec + TEC_PLATE
hot = block("cooler_hot_plate", x0, y_tec, z_tec, *TEC_HOT, TEC_PLATE)
cold = block("cooler_cold_plate", x0, y_tec, z_carrier - TEC_PLATE, *TEC_COLD, TEC_PLATE)


def group(name, boxes):
    """Several boxes (x, y, z, dx, dy, dz) as one part: the clash check then takes them in one go."""
    obj = doc.addObject("Part::Feature", name)
    obj.Shape = Part.makeCompound([Part.makeBox(*b[3:], FreeCAD.Vector(*b[:3])) for b in boxes])
    return obj


# the pellets fill the space between the plates: their solder and conductor strips are drawn into them
pitch = (TEC_COLD[0] / PELLETS[0], TEC_COLD[1] / PELLETS[1])
pellets = group("cooler_pellets", [(x0 + (i + 0.5) * pitch[0] - PELLET / 2, y_tec + (j + 0.5) * pitch[1] - PELLET / 2, z_gap, PELLET, PELLET, TEC_T - 2 * TEC_PLATE)
                                   for i in range(PELLETS[0]) for j in range(PELLETS[1])])
x_pad = x0 + TEC_COLD[0] + (TEC_HOT[0] - TEC_COLD[0] - TEC_PAD[0]) / 2
pads = group("cooler_pads", [(x_pad, y_mid + side * (TEC_PAD[1] / 2 + 0.2) - TEC_PAD[1] / 2, z_gap, *TEC_PAD) for side in (-1, 1)])
tec = [hot, pellets, cold, pads]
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
plate = block("base_plate", -103.0, PLATE_SOUTH, -STANDOFF - PLATE_T, math.ceil(x_out + 4.0) + 103.0, 98.0 - PLATE_SOUTH, PLATE_T)   # under the three boards and the connector bracket
# The pedestal is wider than the notch, so it stays under the board and only a boss under the hot plate comes up to the cooler.
z_ped = z_tec - BOSS
pedestal = doc.addObject("Part::Feature", "pedestal")
pedestal.Shape = Part.makeBox(NOTCH[2] - x0 + 4.0, NOTCH[3] - NOTCH[1] - 2 * GAP + 2.0, z_ped + STANDOFF, FreeCAD.Vector(x0 - 1.0, y0 - 1.0, -STANDOFF)).fuse(
    Part.makeBox(*TEC_HOT, BOSS, FreeCAD.Vector(x0, y_tec, z_ped)))
spacers = [block("spacer%d" % (i + 1), x - 3.0, y - 3.0, -STANDOFF, 6.0, 6.0, STANDOFF) for i, (x, y) in enumerate(((2.5, 48.0), (2.5, 12.0), (13.0, 42.0), (13.0, 18.0)))]
upper = [block("board_spacer%d" % (i + 1), x - 2.5, y - 2.5, T_PCB, 5.0, 5.0, z_ctl - T_PCB) for i, (x, y) in enumerate(SHARED_HOLES)]
posts = [block("controller_post%d" % (i + 1), x - 3.0, y - 3.0, -STANDOFF, 6.0, 6.0, z_ctl + STANDOFF) for i, (x, y) in enumerate(CTL_CORNERS)]
# The line card on four posts at the chip board's height, so the coaxial jacks of both boards are level; its cage
# with a module in it; the Ethernet module on the controller's two socket strips; the two USB-C shells.
lc_pcb = max((s for l, s in lc), key=lambda s: s.Volume)
z_lc = lc_pcb.BoundBox.ZMax
lc_posts = [block("linecard_post%d" % (i + 1), on_card(x, y)[0] - 3.0, on_card(x, y)[1] - 3.0, -STANDOFF, 6.0, 6.0, STANDOFF) for i, (x, y) in enumerate(LC_HOLES)]
cx, cy = on_card(CAGE[1], CAGE[2] + CAGE[3] / 2)         # the cage's south-west corner here is its north-east corner on the card
cage = block("module_cage", cx, cy, z_lc, CAGE[1] - CAGE[0], CAGE[3], CAGE[4])
module = block("pluggable_module", cage.Shape.BoundBox.XMax, on_card(0, CAGE[2])[1] - MODULE[1] / 2, z_lc + (CAGE[4] - MODULE[2]) / 2, *MODULE)
ctl_pcb = max((s for l, s in ctl), key=lambda s: s.Volume)
z_top = ctl_pcb.BoundBox.ZMax
strips = [s for l, s in ctl if "PinSocket_1x06_P2.54mm" in l]
assert len(strips) == 2, "the Ethernet module's two socket strips"
z_mod = max(s.BoundBox.ZMax for s in strips) + ETH_STRIP[2]
on_ctl = lambda x, y: (CTL_SHIFT[0] + x, CTL_SHIFT[1] + y)
eth = [block("ethernet_module_header%d" % (i + 1), on_ctl(ETH_STRIP[0], y)[0], on_ctl(0, y)[1] - 1.27, z_mod - ETH_STRIP[2], ETH_STRIP[1] - ETH_STRIP[0], 2.54, ETH_STRIP[2]) for i, y in enumerate(ETH_ROWS)]
eth.append(block("ethernet_module_board", *on_ctl(*ETH_BOARD[:2]), z_mod, *ETH_BOARD[2:]))
y_mid = ETH_BOARD[1] + ETH_BOARD[3] / 2
eth.append(block("ethernet_jack", *on_ctl(ETH_JACK[0], y_mid - ETH_JACK[2] / 2), z_mod + ETH_BOARD[4], *ETH_JACK[1:]))
usb = [block("usb_c_shell%d" % (i + 1), *on_ctl(USB_C[1][0], y - USB_C[2] / 2), z_top, USB_C[1][1] - USB_C[1][0], USB_C[2], USB_C[3]) for i, y in enumerate(USB_C[0])]
ports = lc_posts + [cage, module] + eth + usb
doc.recompute()

# self-check: nothing added may cut into the board or a connector, and the stack must close on the plate
pcb = max(solids, key=lambda shape: shape.Volume)
assert abs(pcb.BoundBox.ZLength - T_PCB) < 0.2 and abs(pcb.BoundBox.XLength - 34.0) < 0.1, "largest solid is not the bare board"
added = [carrier, chip, die, ferrule, plate, pedestal] + tec + spacers + upper + posts + optics
for part in added:
    for shape in solids:
        if shape is pcb and part in spacers + upper:
            continue                                         # spacers touch the board face
        assert part.Shape.common(shape).Volume < 1e-6, part.Name + " cuts into the board or a connector"
for i, a in enumerate(added):
    for b in added[i + 1:]:
        assert a.Shape.common(b.Shape).Volume < 1e-6, a.Name + " cuts into " + b.Name
assert abs(hot.Shape.BoundBox.ZMin - pedestal.Shape.BoundBox.ZMax) < 1e-6 and abs(pedestal.Shape.BoundBox.ZMin - plate.Shape.BoundBox.ZMax) < 1e-6
assert abs(cold.Shape.BoundBox.ZMax - carrier.Shape.BoundBox.ZMin) < 1e-6 and abs(pellets.Shape.BoundBox.ZLength - (TEC_T - 2 * TEC_PLATE)) < 1e-6, "the cooler does not fill the space between pedestal and carrier"
# parts that only touch pass the test above, so the clearances are checked on their own: cooler and boss to the notch's
# three walls, the pedestal's wide part to the board's bottom face, and the room over the pads for the leads
wall = min(hot.Shape.BoundBox.XMin - NOTCH[0], hot.Shape.BoundBox.YMin - NOTCH[1], NOTCH[3] - hot.Shape.BoundBox.YMax)
over_pads = carrier.Shape.BoundBox.ZMin - pads.Shape.BoundBox.ZMax
assert wall >= GAP - 1e-6 and hot.Shape.BoundBox.XMax <= NOTCH[2] and z_ped <= -0.5 and over_pads >= 0.5, "cooler: %.2f mm to the notch wall, pedestal %.2f mm under the board, %.2f mm over the pads" % (wall, -z_ped, over_pads)
assert cold.Shape.BoundBox.XMin <= DIE[0] and cold.Shape.BoundBox.XMax >= CHIP_XY[0] + 5.25, "the cold plate must lie under the amplifier die and the last driven section (thermal_sim.py SECTIONS)"
assert chip.Shape.BoundBox.YMin > carrier.Shape.BoundBox.YMin and chip.Shape.BoundBox.YMax < carrier.Shape.BoundBox.YMax
assert abs(carrier.Shape.BoundBox.ZMax - T_PCB) < 1e-6 and die.Shape.BoundBox.XMax < CHIP_XY[0]
print("connector: ferrule z %.2f..%.2f (board top %.2f), ribbon %.0f mm over %.0f mm: bend radius %.0f mm, rises %.1f mm; adaptor face at x %.1f, plate to x %.0f" % (mt.Shape.BoundBox.ZMin, mt.Shape.BoundBox.ZMax, T_PCB, RIBBON[1], RIBBON[0], bend, rise, x_out, plate.Shape.BoundBox.XMax))
assert abs(bracket.Shape.BoundBox.ZMin - plate.Shape.BoundBox.ZMax) < 1e-6 and fibre_lens.Shape.BoundBox.XMin > pcb.BoundBox.XMax, "the bracket stands on the plate; the fibre side is clear of the board"
print("chip top z %.2f, board top z %.2f, cooler z %.2f..%.2f, plate top z %.2f" % (chip.Shape.BoundBox.ZMax, T_PCB, z_tec, z_carrier, -STANDOFF))
print("cooler: cold plate x %.1f..%.1f under the carrier's %.1f..%.2f, pads to x %.1f; %.2f mm to the notch walls, %.2f mm over the pads; pedestal %.2f mm under the board, boss %.1f mm" % (
    cold.Shape.BoundBox.XMin, cold.Shape.BoundBox.XMax, x0, x1, pads.Shape.BoundBox.XMax, wall, over_pads, -z_ped, BOSS))

# the fibre side touches nothing of the chip board, of what is mounted in its notch, or of what holds it up
fixed = list(zip(chip_labels, solids)) + [(o.Name, o.Shape) for o in [carrier, chip, die, ferrule, pedestal] + tec + spacers]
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

# the line card and the port envelopes: they may touch (a post under the card, the cage on it, a header on its socket
# strip) but cut into nothing: not each other, the chip board, the controller, or anything else added
new = lc + [(o.Name, o.Shape) for o in ports]              # one list, so that a shape is not checked against itself
everything = list(zip(chip_labels, solids)) + ctl + [(o.Name, o.Shape) for o in added] + new
hits, card = [], {id(shape) for label, shape in lc}             # the card's own parts may sit in each other, as KiCad placed them
for label, shape in new:
    for other_label, other in everything:
        if other is not shape and not (id(shape) in card and id(other) in card) and near(shape, other) and shape.common(other).Volume > 1e-6:
            hits.append("%s / %s" % (label, other_label))
assert not hits, "line card or port clashes: " + ", ".join(sorted(set(hits))[:12])
for o in lc_posts:
    assert abs(o.Shape.BoundBox.ZMax - lc_pcb.BoundBox.ZMin) < 0.05 and abs(o.Shape.BoundBox.ZMin - plate.Shape.BoundBox.ZMax) < 1e-6, "a line card post does not reach"
assert plate.Shape.BoundBox.YMin <= lc_pcb.BoundBox.YMin - 3.0 and plate.Shape.BoundBox.XMax >= module.Shape.BoundBox.XMax, "the line card is not over the plate"
reach = ", ".join("%s %.0f mm" % (k, math.hypot(on_card(*a)[0] - b[0], on_card(*a)[1] - b[1])) for k, (a, b) in LC_JACKS.items())
print("line card x %.0f..%.0f y %.0f..%.0f, top z %.2f: %d solids, cage opening at x %.1f; jack to jack in a straight line: %s (cables not drawn)" % (
    lc_pcb.BoundBox.XMin, lc_pcb.BoundBox.XMax, lc_pcb.BoundBox.YMin, lc_pcb.BoundBox.YMax, z_lc, len(lc), cage.Shape.BoundBox.XMax, reach))
print("Ethernet module: board z %.2f..%.2f, jack top z %.2f, %.1f mm above the controller board; plate %.0f x %.0f mm" % (
    z_mod, z_mod + ETH_BOARD[4], eth[-1].Shape.BoundBox.ZMax, eth[-1].Shape.BoundBox.ZMax - z_top, plate.Shape.BoundBox.XLength, plate.Shape.BoundBox.YLength))

Import.export([o for o in doc.Objects if not o.InList], os.path.join(HERE, "assembly.step"))     # top-level objects only
doc.saveAs(os.path.join(HERE, "assembly.FCStd"))
print("OK: assembly.step, assembly.FCStd")
