"""Place the controller board from circuit.py, then let KiCad check it.

    <KiCad>/bin/python.exe controller/make_board.py

Placement only: block by block as the schematic pages, parts in the order circuit.py lists them. Ground and
3.3 V are inner planes. Routing is done by autoroute.py (Freerouting). Rev B, never built: review before ordering.
"""
import json
import os
import subprocess
import sys

import numpy as np
import pcbnew
from pcbnew import VECTOR2I, FromMM as mm, ToMM

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import circuit
import kisym

HERE = circuit.HERE
OUT = os.path.join(HERE, "controller.kicad_pcb")
KICAD_CLI = os.path.join(os.path.dirname(sys.executable), "kicad-cli.exe")
F, B, IN1, IN2 = pcbnew.F_Cu, pcbnew.B_Cu, pcbnew.In1_Cu, pcbnew.In2_Cu

# --- rules (mm) -----------------------------------------------------------------------------------
TRACK, FAT, CLEAR, EDGE, VIA, DRILL = 0.15, 0.5, 0.15, 0.3, 0.5, 0.25
G = 0.1                                                   # placement grid
CHANNEL = 1.6                                             # between blocks: room for the supply tracks
GAP = 0.8                                                 # between part outlines: room for a via beside a pad
PLANES = {"GND": IN1, "+3V3": IN2}
HEAVY, HEAVY_NETS = 0.8, ["+12V", "VIN_RAW", "TEC+", "TEC-", "TEC_LX1", "TEC_LX2"]      # the 12 V input and the cooler, up to 1.5 A
FAT_NETS = ["+12V", "VIN_RAW", "V5", "V6", "V5_SW", "V6_SW", "VQA", "VQB", "VQC", "VNEG",      # +5VA and VEE carry tens of mA: ordinary tracks
            "TEC+", "TEC-", "TEC_CS", "TEC_LX1", "TEC_LX2"]

# --- outline: page coordinates shared with the chip board, so the sockets land on its headers --------
X0, Y0, X1, Y1 = -24.0, 10.0, 110.0, 140.0
BODY, TONGUE = (X0, 10.0, 74.0, 140.0), (74.0, 53.0, 110.0, 97.0)     # the tongue lies over the chip board, between its connector rows
WINDOW, CABLE = (96.0, 64.0, 110.0, 86.0), (74.9, 67.0, 83.4, 83.0)    # open over the chip and fibre; hole for the cooler cable down to J13
OUTLINE = [(X0, 10), (74, 10), (74, 53), (110, 53), (110, 64), (96, 64), (96, 86), (110, 86), (110, 97), (74, 97), (74, 140), (X0, 140)]
HOLES = [(89.0, 63.0), (89.0, 87.0), (X0 + 3.5, 136.5), (70.5, 136.5), (70.5, 13.5), (X0 + 3.5, 13.5)]     # the first two are shared with the chip board
# The Ethernet module (23 x 25 mm) lies with its board edge on the west edge and its jack 2.7 mm proud of it. From the
# module's drawing: strips 20.32 mm apart, pin 1 of each 6.4 mm from the jack-side edge; seen from above with the jack
# to the west, strip J1 is the southern one.
ETH_Y, ETH_ROWS, ETH_PIN1, ETH_BODY = 118.0, 20.32, 6.4, (25.0, 23.0)
MODULE = (X0, ETH_Y - ETH_BODY[1] / 2, X0 + ETH_BODY[0], ETH_Y + ETH_BODY[1] / 2)      # low parts may lie under it (it stands on its socket strips, about 8 mm up), but nothing to plug, press or see
FIXED = {"12 V 3 A": (X0 + 14.1, 47.0), "USB-C DEBUG": (X0 + 3.2, 68.0), "USB-C TARGET": (X0 + 3.2, 92.0), "cable to J13": (68.5, 69.9),
         "BOOTSEL": (X0 + 4.0, 77.5), "PROBE RESET": (X0 + 4.0, 82.0),
         "Ethernet module J1": (X0 + ETH_PIN1, ETH_Y + ETH_ROWS / 2, 90), "Ethernet module J2": (X0 + ETH_PIN1, ETH_Y - ETH_ROWS / 2, 90),
         "LINE CARD": (68.0, 21.0), "NET WRITE": (69.3, 34.0), "RADIO (not fitted)": (69.3, 41.5),      # at the east edge, north of the tongue
         "green": (X0 + 2.0, 99.0), "red": (X0 + 2.0, 102.0), "SWD": (X0 + 11.0, 100.5, 90), "UART": (X0 + 20.0, 100.5, 90)}      # in reach beside the module
LABELS = (("12 V", (X0 + 1.0, 55.0)), ("USB DEBUG", (X0 + 1.0, 61.4)), ("BOOTSEL", (X0 + 6.3, 77.5)), ("PROBE RESET", (X0 + 6.3, 82.0)), ("USB TARGET", (X0 + 1.0, 85.4)),
          ("<JACK ETHERNET", (X0 + 1.0, ETH_Y - ETH_BODY[1] / 2 - 1.2)), ("OK", (X0 + 4.0, 99.0)), ("FAULT", (X0 + 4.0, 102.0)), ("LINE CARD 12V", (62.8, 18.9)), ("NET WRITE", (65.6, 31.9)), ("RADIO", (68.4, 39.4)))
PINNED = {"Cooler driver": (44.0, 58.0)}                      # beside its cable header: short cooler leads, and the block shape autoroute.py's fan-out is laid for
AREA = (X0 + 1.0, 11.0, 73.2, 139.0)                          # where the blocks go: west of the tongue, east of the connectors

board = pcbnew.BOARD()
board.SetCopperLayerCount(4)
pt = lambda x, y: VECTOR2I(mm(x), mm(y))
nets = {}


def set_part(fp, p):
    """The schematic's ordering field, hidden, so the board and schematic stay equal (rule check: schematic parity)."""
    fp.SetField("Part", circuit.part_number(p).replace('"', "'"))
    fp.GetField("Part").SetVisible(False)


def net(name):
    if name not in nets:
        nets[name] = pcbnew.NETINFO_ITEM(board, name)
        board.Add(nets[name])
    return nets[name]


def shape(points, layer, width=0.1):
    for a, b in zip(points, points[1:] + points[:1]):
        s = pcbnew.PCB_SHAPE(board)
        s.SetShape(pcbnew.SHAPE_T_SEGMENT); s.SetStart(pt(*a)); s.SetEnd(pt(*b)); s.SetLayer(layer); s.SetWidth(mm(width))
        board.Add(s)


def text(s, p, size=1.0, layer=pcbnew.F_SilkS, angle=0):
    t = pcbnew.PCB_TEXT(board)
    t.SetText(s); t.SetPosition(pt(*p)); t.SetLayer(layer); t.SetTextSize(VECTOR2I(mm(size), mm(size))); t.SetTextThickness(mm(size * 0.15))
    t.SetTextAngleDegrees(angle); t.SetHorizJustify(pcbnew.GR_TEXT_H_ALIGN_LEFT)
    board.Add(t)


shape(OUTLINE, pcbnew.Edge_Cuts)
x0, y0, x1, y1 = CABLE
shape([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], pcbnew.Edge_Cuts)

# --- KiCad's own net names, from the schematic --------------------------------------------------------
net_file = os.path.join(HERE, "controller.net")
subprocess.run([KICAD_CLI, "sch", "export", "netlist", "--format", "kicadsexpr", "-o", net_file, os.path.join(HERE, "controller.kicad_sch")], check=True, capture_output=True)
tree = kisym.parse(open(net_file, encoding="utf-8").read())[0]
os.remove(net_file)
pad_net = {}
for n in next(t for t in tree if isinstance(t, list) and t[0] == "nets")[1:]:
    name = next(e[1] for e in n if isinstance(e, list) and e[0] == "name").strip('"')
    for node in (e for e in n if isinstance(e, list) and e[0] == "node"):
        pad_net[(node[1][1].strip('"'), node[2][1].strip('"'))] = name

# --- footprints ------------------------------------------------------------------------------------------
parts, kicad_name = {}, {}                                # kicad_name: circuit.py net -> the schematic's name for it
for p in circuit.parts:
    lib, name = p["footprint"].split(":")
    fp = pcbnew.FootprintLoad(os.path.join(circuit.FOOTPRINTS, lib + ".pretty"), name)
    assert fp, p["footprint"] + " not found"
    pins = kisym.resolve(p)[1]
    missing = {pin[1] for pin in pins} - {q.GetNumber() for q in fp.Pads()}
    assert not missing, "%s: footprint %s has no pad %s" % (p["ref"], name, sorted(missing))
    for pin in pins:
        if pin[6]:
            kicad_name[pin[6]] = pad_net[(p["ref"], pin[1])]
    fp.SetReference(p["ref"]); fp.SetValue(p["value"]); fp.SetFPID(pcbnew.LIB_ID(lib, name))
    set_part(fp, p)
    first = min({pin[0] for pin in pins} - {0} or {1})
    fp.SetPath(pcbnew.KIID_PATH("/%s/%s" % (kisym.uid("sheet", p["group"]), kisym.uid(p["ref"], first))))
    fp.Reference().SetLayer(pcbnew.F_Fab); fp.Reference().SetTextSize(VECTOR2I(mm(0.5), mm(0.5))); fp.Reference().SetTextThickness(mm(0.08))
    fp.Value().SetVisible(False)
    board.Add(fp)
    for q in fp.Pads():
        if (p["ref"], q.GetNumber()) in pad_net:
            q.SetNet(net(pad_net[(p["ref"], q.GetNumber())]))
    parts[p["ref"]] = (p, fp)


def yard(fp):
    """Outline of a part at its present place: (left, top, right, bottom) in mm."""
    bb = fp.GetCourtyard(pcbnew.B_CrtYd if fp.IsFlipped() else pcbnew.F_CrtYd).BBox()
    if bb.GetWidth() == 0:
        bb = fp.GetBoundingBox(False)
    return ToMM(bb.GetLeft()), ToMM(bb.GetTop()), ToMM(bb.GetRight()), ToMM(bb.GetBottom())


def on_grid(fp):
    """Shift by 0 or 0.05 mm so the centre lines of the narrow pads fall on the routing grid."""
    def score(dx, dy):
        s = 0
        for q in fp.Pads():
            x, y, w, h = ToMM(q.GetPosition().x) + dx, ToMM(q.GetPosition().y) + dy, q.GetBoundingBox().GetWidth(), q.GetBoundingBox().GetHeight()
            s += (w <= h and abs(x / G - round(x / G)) < 0.01) + (h <= w and abs(y / G - round(y / G)) < 0.01)
        return s
    dx, dy = max(((a, b) for a in (0, 0.05) for b in (0, 0.05)), key=lambda d: score(*d))
    fp.Move(pt(dx, dy))


def put(fp, x, y, angle=0):
    fp.SetOrientationDegrees(angle); fp.SetPosition(pt(round(x / G) * G, round(y / G) * G)); on_grid(fp)


# fixed parts: connectors on the west edge with the mouth outwards, sockets under the tongue
reserved = [(x - 3.6, y - 3.6, x + 3.6, y + 3.6) for x, y in HOLES] + [(x - 0.3, y - 0.9, x + 0.75 * len(s) + 0.5, y + 0.9) for s, (x, y) in LABELS]
for ref, (p, fp) in parts.items():
    if p["value"] in FIXED:
        x, y, *turned = FIXED[p["value"]]
        if "USB" in p["value"] or "12 V" in p["value"]:        # mouth to the west: the pads sit east of the middle of the part
            def lean(a):
                fp.SetOrientationDegrees(a); fp.SetPosition(pt(0, 0)); bb = yard(fp)
                return sum(ToMM(q.GetPosition().x) for q in fp.Pads() if q.GetNumber()) / len([q for q in fp.Pads() if q.GetNumber()]) - (bb[0] + bb[2]) / 2
            angle = max((0, 90, 180, 270), key=lean)
            put(fp, 0, 0, angle); bb = yard(fp)
            put(fp, x - (bb[0] + bb[2]) / 2 + (bb[2] - bb[0]) / 2 - (bb[2] - bb[0]) / 2, y - (bb[1] + bb[3]) / 2, angle)   # centred on y
            bb = yard(fp); fp.Move(pt(round(((X0 if "12 V" in p["value"] else X0 - 1.0) - bb[0]) / G) * G, 0))           # the USB sockets stand 1 mm proud of the edge
        else:
            put(fp, x, y, *turned)
        reserved.append(yard(fp))
    elif ref in circuit.SOCKETS:
        x, y, angle = circuit.SOCKETS[ref]
        fp.SetPosition(pt(x, y)); fp.Flip(fp.GetPosition(), pcbnew.FLIP_DIRECTION_LEFT_RIGHT); fp.SetOrientationDegrees(angle)
        fp.Reference().SetLayer(pcbnew.B_Fab)

# blocks: one per schematic page, rows of parts in circuit.py's order; blocks fill columns from the north-west
groups, misfit = {}, []
for ref, (p, fp) in parts.items():
    if p["value"] not in FIXED and ref not in circuit.SOCKETS:
        groups.setdefault(p["group"], []).append(fp)
access = lambda fps: any(fp.GetReference()[0] in "JS" or "LED" in fp.GetFPIDAsString() for fp in fps)      # something to plug, press or see
pin = lambda group: next((at for name, at in PINNED.items() if group.startswith(name)), None)
for group, fps in sorted(groups.items(), key=lambda g: pin(g[0]) is None):      # pinned blocks first, the others in circuit.py's order around them
    sizes = []
    fps.sort(key=lambda fp: -round(yard(fp)[3] - yard(fp)[1]))     # tall parts first, so each row holds parts of one height; the listed order is kept within a height
    for fp in fps:
        put(fp, 0, 0); bb = yard(fp); e = 0.7 if fp.GetPadCount() > 6 else 0.0      # room for the fan-out of parts with many pins
        sizes.append((bb[2] - bb[0] + 2 * e, bb[3] - bb[1] + 2 * e, bb[0] - e, bb[1] - e))
    taken = reserved + [MODULE] * access(fps)
    square = max(max(s[0] for s in sizes) + GAP, (1.1 * sum((s[0] + GAP) * (s[1] + GAP) for s in sizes)) ** 0.5)
    for stretch in (1.0,) if pin(group) else (1.0, 1.4, 0.75, 1.8, 2.3):               # near square first; a wider or taller block only if that finds no room
        wide = max(max(s[0] for s in sizes) + GAP, square * stretch)
        rows, row, used = [], [], 0.0
        for i, s in enumerate(sizes):
            if row and used + s[0] + GAP > wide:
                rows.append(row); row, used = [], 0.0
            row.append(i); used += s[0] + GAP
        rows.append(row)
        w = max(sum(sizes[i][0] + GAP for i in r) for r in rows)
        h = sum(max(sizes[i][1] for i in r) + GAP for r in rows)
        xs, ys = ([v] for v in pin(group)) if pin(group) else (np.arange(AREA[0], AREA[2] - w + GAP, 0.5), np.arange(AREA[1], AREA[3] - h + GAP, 0.5))
        spot = next(((x, y) for x in xs for y in ys      # first free place, west first; the last row and column need no gap after them
                     if not any(x < r[2] + CHANNEL and x + w + CHANNEL > r[0] and y < r[3] + CHANNEL and y + h + CHANNEL > r[1] for r in taken)), None)
        if spot:
            break
    if not spot:
        misfit.append("%s %.0f x %.0f" % (group[:30], w, h))
        continue
    col_x, y = float(spot[0]), float(spot[1])
    reserved.append((col_x, y, col_x + w, y + h))
    ry = y
    for r in rows:
        rx, tall = col_x, max(sizes[i][1] for i in r)
        for i in r:
            put(fps[i], rx - sizes[i][2], ry + (tall - sizes[i][1]) / 2 - sizes[i][3]); rx += sizes[i][0] + GAP
        ry += tall + GAP

assert not misfit, "the blocks do not fit; no room for: " + "; ".join(misfit)
for x, y in HOLES:
    fp = pcbnew.FootprintLoad(os.path.join(circuit.FOOTPRINTS, "MountingHole.pretty"), "MountingHole_3.2mm_M3")
    fp.SetReference("H%d" % (HOLES.index((x, y)) + 1)); fp.SetPosition(pt(x, y)); fp.Reference().SetVisible(False); fp.Value().SetVisible(False)
    fp.SetAttributes(pcbnew.FP_BOARD_ONLY | pcbnew.FP_EXCLUDE_FROM_BOM | pcbnew.FP_EXCLUDE_FROM_POS_FILES)
    board.Add(fp)

# checks the rule check does not make
for ref, (x, y, angle) in circuit.SOCKETS.items():
    fp = parts[ref][1]
    assert fp.IsFlipped() and abs(ToMM(fp.GetPosition().x) - x) < 1e-6 and abs(ToMM(fp.GetPosition().y) - y) < 1e-6, ref + " is not on its header"
for ref, (p, fp) in parts.items():
    bb = yard(fp)
    assert ref in circuit.SOCKETS or not fp.IsFlipped(), ref + " is on the bottom face"
    assert ref in circuit.SOCKETS or bb[2] <= BODY[2], ref + " is on the tongue, over the chip board"
    assert p["value"] not in FIXED or "USB" not in p["value"] and "12 V" not in p["value"] or bb[0] <= X0 + 0.05, ref + " is not at the west edge"
    if p["value"].startswith("Ethernet module"):          # every socket contact where the module's drawing puts its pin
        row = ETH_Y + (ETH_ROWS / 2 if p["value"].endswith("J1") else -ETH_ROWS / 2)
        for q in fp.Pads():
            want = (X0 + ETH_PIN1 + 2.54 * (int(q.GetNumber()) - 1), row)
            assert abs(ToMM(q.GetPosition().x) - want[0]) < 0.06 and abs(ToMM(q.GetPosition().y) - want[1]) < 0.06, "%s pin %s is not under the module's pin" % (ref, q.GetNumber())

# --- planes, keep-outs, labels ----------------------------------------------------------------------------
for name, layer in PLANES.items():
    z = pcbnew.ZONE(board)
    z.SetLayer(layer); z.SetNet(nets[kicad_name[name]]); z.SetLocalClearance(mm(0.2)); z.SetMinThickness(mm(0.2)); z.SetPadConnection(pcbnew.ZONE_CONNECTION_FULL)
    poly = z.Outline(); poly.NewOutline()
    for x, y in ((X0, Y0), (X1, Y0), (X1, Y1), (X0, Y1)):
        poly.Append(pt(x, y))
    board.Add(z)

def keepout(x0, y0, x1, y1):                               # no track or via here: the router's own edge distance is smaller than the rule
    z = pcbnew.ZONE(board)
    z.SetIsRuleArea(True); z.SetLayerSet(pcbnew.LSET.AllCuMask()); z.SetDoNotAllowTracks(True); z.SetDoNotAllowVias(True)
    z.SetDoNotAllowZoneFills(False); z.SetDoNotAllowPads(False); z.SetDoNotAllowFootprints(False)
    poly = z.Outline(); poly.NewOutline()
    for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)):
        poly.Append(pt(x, y))
    board.Add(z)
BAND = EDGE + 0.1
for (xa, ya), (xb, yb) in zip(OUTLINE, OUTLINE[1:] + OUTLINE[:1]):
    keepout(min(xa, xb) - BAND, min(ya, yb) - BAND, max(xa, xb) + BAND, max(ya, yb) + BAND)
keepout(CABLE[0] - BAND, CABLE[1] - BAND, CABLE[2] + BAND, CABLE[3] + BAND)
for ref, (p, fp) in parts.items():                        # the USB sockets stand proud of the edge: their outline is not printed beyond it
    for g in [g for g in fp.GraphicalItems() if g.GetLayer() == pcbnew.F_SilkS and ToMM(g.GetBoundingBox().GetLeft()) < X0 + 0.3]:
        fp.Remove(g)

text("PICdemo01 controller rev B", (75.5, 59.0), 1.1)
for label, (x, y) in LABELS:
    text(label, (x, y), 0.9)
DX = 34.0                                                 # everything above is in the chip board's coordinates; this puts the board on the drawing sheet
for item in list(board.GetFootprints()) + list(board.GetTracks()) + list(board.GetDrawings()) + list(board.Zones()):
    item.Move(pt(DX, 0))
ds = board.GetDesignSettings()
ds.SetAuxOrigin(pt(X0 + DX, Y1))
ds.m_MinClearance, ds.m_TrackMinWidth, ds.m_CopperEdgeClearance = mm(CLEAR), mm(TRACK), mm(EDGE)
pcbnew.ZONE_FILLER(board).Fill(board.Zones())
title = board.GetTitleBlock()
title.SetTitle("PICdemo01 controller board"); title.SetRevision("B"); title.SetDate("2026-12-13")
title.SetComment(0, "Generated by controller/make_board.py from controller/circuit.py. Never built.")
pcbnew.SaveBoard(OUT, board)
with open(OUT, encoding="utf-8") as f:                    # A3 paper: the scripting interface has no call for it
    text = f.read()
with open(OUT, "w", encoding="utf-8") as f:
    f.write(text.replace('(paper "A4")', '(paper "A3")', 1))
rules = {"min_clearance": CLEAR, "min_track_width": TRACK, "min_copper_edge_clearance": EDGE, "min_via_diameter": 0.4,
         "min_through_hole_diameter": 0.2, "min_via_annular_width": 0.1, "min_hole_clearance": 0.2, "min_hole_to_hole": 0.25}
pro = os.path.join(HERE, "controller.kicad_pro")
project = json.load(open(pro)) if os.path.exists(pro) else {}
project.setdefault("meta", {"filename": "controller.kicad_pro", "version": 3})
project["board"] = {"design_settings": {"rules": rules, "rule_severities": {"lib_footprint_issues": "ignore", "lib_footprint_mismatch": "ignore"}}}
wide = lambda w: {"clearance": CLEAR, "track_width": w, "via_diameter": 0.8, "via_drill": 0.4}
project["net_settings"] = {"classes": [{"name": "Default", "clearance": CLEAR, "track_width": TRACK, "via_diameter": VIA, "via_drill": DRILL},
                                       dict(wide(FAT), name="Supply"), dict(wide(HEAVY), name="Heavy")],
                           "netclass_patterns": [{"netclass": "Heavy" if n in HEAVY_NETS else "Supply", "pattern": kicad_name[n]} for n in FAT_NETS]}
json.dump(project, open(pro, "w"), indent=1)
print("OK placed, not routed (run autoroute.py): %s - %d parts" % (OUT, len(parts)))
