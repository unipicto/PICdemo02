"""Line card board: parts placed from circuit.py, the 10 Gb/s lines laid by rule and locked, the rest routed.

    <KiCad>/bin/python.exe linecard/make_board.py          place the parts, lay the fast lines
    <KiCad>/bin/python.exe linecard/make_board.py route    Freerouting for the other nets, ground pours, checks

84 x 44 mm, 4 layers as the chip board: L2 ground, L3 3.3 V. The module's cage lies along the north-west with
its mouth at the west edge; the three coaxial jacks are on the east edge. Every 10 Gb/s line stays on the top
layer, 0.33 mm wide over ground (the chip board's 50 ohm geometry, cpw_fieldsolve.py), necked to the pad width
for the last millimetre at the two chips. The two lines of a pair are 0.5 to 1.0 mm apart and are treated as
two 50 ohm lines: the coupled impedance is not solved. Rev A, never built: review before ordering.
"""
import importlib.util
import json
import os
import subprocess
import sys

import pcbnew
from pcbnew import FromMM as mm, VECTOR2I

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "controller"))
import kisym


def load(name, path):
    """A module by its file: this board, the stand-in and the controller each have a circuit.py or make_board.py of their own."""
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


sb = load("standin_board", os.path.join(HERE, "..", "standin", "make_board.py"))     # page origin, stack rules and the routing step
circuit = load("linecard_circuit", os.path.join(HERE, "circuit.py"))
pt, xy, F, B, IN1, IN2 = sb.pt, sb.xy, sb.F, sb.B, sb.IN1, sb.IN2
W_RF, GAP_RF, TRACK, CLEAR, EDGE, VIA, DRILL = sb.W_RF, sb.GAP_RF, sb.TRACK, sb.CLEAR, sb.EDGE, sb.VIA, sb.DRILL
kisym.LOCAL.append(HERE)

OUT = os.path.join(HERE, "linecard.kicad_pcb")
KICAD_CLI = os.path.join(os.path.dirname(sys.executable), "kicad-cli.exe")
REV = circuit.REV
BOX = (0.0, 84.0, 0.0, 44.0)                              # west, east, north, south edge
NECK, NECK_FINE = 0.2, 0.18                               # line width at the retimer's 0.5 mm pads and the driver's 0.4 mm pads
CAGE, RETIMER, DRIVER = (48.75, 17.0), (55.6, 16.8), (67.6, 20.5)
JACK_X, JACK_Y = BOX[1] - 1.6, {"RX_N": 9.0, "RX_P": 19.0, "TX": 29.0}     # 10 mm apart: room for a spanner
HOLES = [(3.6, 40.4), (80.4, 40.4), (75.5, 3.6), (3.6, 3.6)]
FAST = set(circuit.FAST["single"]) | {n for pair in circuit.FAST["pairs"] for n in pair} | {"DRV_OUT_N"}
CLASSES = {"Heavy": (0.8, ["V3_SW"]),                     # up to 1.6 A
           "Power": (0.5, ["+12V", "+3V3", "+2V5", "VCC_T", "VCC_R", "VCC_T_D", "VCC_R_D", "DRV_FEED"])}
# The two paths of each pair, for the length check: (one path's nets, the other's).
PAIRS = {"module to retimer": (["MOD_RD_P"], ["MOD_RD_N"]), "retimer to module": (["MOD_TD_P"], ["MOD_TD_N"]),
         "retimer to driver": (["RT_A_N", "DRV_IN_P"], ["RT_A_P", "DRV_IN_N"]), "jacks to retimer": (["RX_P", "RXB_P"], ["RX_N", "RXB_N"])}
FENCE, FENCE_OFF = 2.0, W_RF / 2 + GAP_RF + VIA / 2 + 0.1    # ground vias beside the fast lines: pitch, and distance from the line's centre
SKEW = 0.5                                                # mm the two paths of a pair may differ: 3.5 ps of the 97 ps bit

# Where each part goes: x, y, angle, and "B" for the bottom face.
POS = {
    "J1": (9.0, 30.0, 0), "J2": CAGE + (0,), "J3": (JACK_X, JACK_Y["RX_P"], 0), "J4": (JACK_X, JACK_Y["RX_N"], 0), "J5": (JACK_X, JACK_Y["TX"], 0),
    # supplies
    "C1": (15.8, 31.4, 90), "C2": (15.8, 36.6, 90), "U1": (20.0, 33.0, 0), "C3": (20.0, 36.2, 0), "L1": (26.0, 33.0, 0),
    "C4": (32.2, 31.2, 0), "C5": (32.2, 34.2, 0), "R1": (22.6, 37.6, 0), "R2": (24.6, 37.6, 0),
    "U2": (59.5, 30.6, 0), "C6": (54.9, 30.6, 0), "C8": (64.1, 30.6, 0), "C7": (59.5, 34.0, 0), "R3": (62.4, 34.0, 0), "R4": (56.4, 34.0, 0),
    # module: supply filters, the two small capacitors under the connector, pull-ups, expander
    "L2": (38.7, 29.0, 0), "C9": (38.7, 34.0, 0), "R5": (38.7, 36.2, 0), "C10": (42.5, 15.5, 0, "B"),
    "L3": (46.2, 29.0, 180), "C11": (46.2, 34.0, 0), "R6": (46.2, 36.2, 0), "C12": (42.5, 18.5, 0, "B"),
    "R7": (36.0, 39.0, 0), "R8": (38.0, 39.0, 0), "R9": (40.0, 39.0, 0), "R10": (42.0, 39.0, 0), "R11": (44.0, 39.0, 0), "R12": (46.0, 39.0, 0),
    "U3": (53.5, 38.0, 0), "C13": (58.9, 38.0, 0),
    # retimer
    "U4": RETIMER + (90,), "R13": (56.4, 20.4, 0), "R14": (58.4, 20.0, 0), "R15": (60.6, 19.6, 0), "R16": (62.4, 11.4, 0),
    "C14": (54.4, 20.2, 0), "C15": (53.9, 13.6, 0), "C16": (54.4, 11.7, 0), "C17": (55.9, 13.6, 0), "C18": (52.0, 15.8, 0, "B"), "C19": (52.0, 17.8, 0, "B"),
    "X1": (58.8, 10.6, 0), "R17": (58.0, 13.6, 0), "C20": (62.2, 9.4, 0),
    "C21": (72.5, 14.5, 180), "C22": (72.5, 13.5, 180), "C23": (60.6, 17.3, 0), "C24": (60.6, 18.3, 0),
    # driver
    "U5": DRIVER + (0,), "R18": (67.4, 24.6, 270), "FB1": (69.085, 24.4, 0), "L4": (71.7, 24.4, 0), "C25": (68.6, 25.8, 270),
    "R19": (66.0, 17.3, 0), "R20": (64.0, 17.3, 0), "R21": (66.0, 16.2, 0), "R22": (78.4, 24.4, 0), "R23": (78.4, 25.6, 0),
    "R24": (64.0, 16.2, 0), "R25": (63.9, 22.3, 0), "C26": (64.9, 23.7, 0), "C27": (71.2, 19.4, 0),
    "C28": (68.0, 17.3, 0), "C29": (70.0, 17.3, 0), "C30": (71.2, 20.6, 0), "C31": (65.7, 25.0, 0), "C32": (71.3, 22.7, 0), "C33": (73.6, 17.6, 0),
    "Q1": (75.3, 21.3, 0), "Q2": (75.3, 25.0, 0),
}
NOTES = """FABRICATION NOTES
1. 4 copper layers, finished thickness 1.6 mm, FR-4 (er 4.3 at 10 GHz assumed), Tg >= 170 C.
2. Copper 35 um on all layers. Dielectric L1-L2 and L3-L4: 0.20 mm. Core L2-L3: remainder.
3. Impedance: 50 ohm +/-10 % grounded coplanar on L1, width 0.33 mm, gap 0.25 mm, reference L2.
4. Finish ENIG. Solder mask both sides, vias covered. Legend white.
5. Minimum track and gap 0.15 mm, minimum drill 0.20 mm.
6. Drill sizes and counts: see the drill maps in fab/.

ASSEMBLY NOTES
7. Four capacitors are on the bottom face (C10, C12, C18, C19).
8. The cage is pressed or soldered last; its mouth is flush with the west edge."""


def place():
    board = pcbnew.BOARD()
    board.SetCopperLayerCount(4)
    nets = {}

    def net(name):
        if name not in nets:
            nets[name] = pcbnew.NETINFO_ITEM(board, name)
            board.Add(nets[name])
        return nets[name]

    def line(a, b, layer, width=0.1):
        s = pcbnew.PCB_SHAPE(board)
        s.SetShape(pcbnew.SHAPE_T_SEGMENT); s.SetStart(pt(*a)); s.SetEnd(pt(*b)); s.SetLayer(layer); s.SetWidth(mm(width))
        board.Add(s)

    def text(s, p, size=1.0, angle=0, layer=pcbnew.F_SilkS, justify=pcbnew.GR_TEXT_H_ALIGN_LEFT):
        t = pcbnew.PCB_TEXT(board)
        t.SetText(s); t.SetPosition(pt(*p)); t.SetLayer(layer); t.SetTextSize(VECTOR2I(mm(size), mm(size))); t.SetTextThickness(mm(size * 0.15))
        t.SetTextAngleDegrees(angle); t.SetHorizJustify(justify)
        board.Add(t)

    xw, xe, yn, ys = BOX
    for a, b in zip(((xw, yn), (xe, yn), (xe, ys), (xw, ys)), ((xe, yn), (xe, ys), (xw, ys), (xw, yn))):
        line(a, b, pcbnew.Edge_Cuts)

    # --- KiCad's own net names, from the schematic: the board must use the same ---------------------------------
    net_file = os.path.join(HERE, "linecard.net")
    subprocess.run([KICAD_CLI, "sch", "export", "netlist", "--format", "kicadsexpr", "-o", net_file, os.path.join(HERE, "linecard.kicad_sch")], check=True, capture_output=True)
    tree = kisym.parse(open(net_file, encoding="utf-8").read())[0]
    os.remove(net_file)
    pad_net = {}
    for n in next(t for t in tree if isinstance(t, list) and t[0] == "nets")[1:]:
        name = next(e[1] for e in n if isinstance(e, list) and e[0] == "name").strip('"')
        for node in (e for e in n if isinstance(e, list) and e[0] == "node"):
            pad_net[(node[1][1].strip('"'), node[2][1].strip('"'))] = name

    # --- the parts ----------------------------------------------------------------------------------------------
    assert set(POS) == {p["ref"] for p in circuit.parts}, "parts without a place, or places without a part: %s" % sorted(set(POS) ^ {p["ref"] for p in circuit.parts})
    kn, where = {}, {}                                    # circuit.py net -> the schematic's name; (ref, circuit net) -> pad centres
    for p in circuit.parts:
        lib, name = p["footprint"].split(":")
        fp = pcbnew.FootprintLoad(os.path.join(sb.FOOTPRINTS, lib + ".pretty"), name)
        assert fp, p["footprint"] + " not found"
        pins = kisym.resolve(p)[1]
        missing = {pin[1] for pin in pins} - {q.GetNumber() for q in fp.Pads()}
        assert not missing, "%s: footprint %s has no pad %s" % (p["ref"], name, sorted(missing))
        x, y, angle, *side = POS[p["ref"]]
        fp.SetReference(p["ref"]); fp.SetValue(p["value"]); fp.SetFPID(pcbnew.LIB_ID(lib, name))
        fp.SetField("Part", circuit.part_number(p).replace('"', "'")); fp.GetField("Part").SetVisible(False)      # as in the schematic: the rule check compares
        first = min({pin[0] for pin in pins} - {0} or {1})
        fp.SetPath(pcbnew.KIID_PATH("/%s/%s" % (kisym.uid("sheet", p["group"]), kisym.uid(p["ref"], first))))
        fp.Reference().SetLayer(pcbnew.F_Fab); fp.Reference().SetTextSize(VECTOR2I(mm(0.5), mm(0.5))); fp.Reference().SetTextThickness(mm(0.08))
        fp.Value().SetVisible(False)
        board.Add(fp)
        fp.SetPosition(pt(x, y))
        if side:
            fp.Flip(fp.GetPosition(), pcbnew.FLIP_DIRECTION_LEFT_RIGHT)
        fp.SetOrientationDegrees(angle)
        by_number = {pin[1]: pin[6] for pin in pins}
        for q in fp.Pads():
            if (p["ref"], q.GetNumber()) in pad_net:
                q.SetNet(net(pad_net[(p["ref"], q.GetNumber())]))
                kn[by_number[q.GetNumber()]] = pad_net[(p["ref"], q.GetNumber())]
                if q.GetAttribute() == pcbnew.PAD_ATTRIB_SMD:
                    where.setdefault((p["ref"], by_number[q.GetNumber()]), []).append(xy(q))
    for i, hole in enumerate(HOLES):
        fp = pcbnew.FootprintLoad(os.path.join(sb.FOOTPRINTS, "MountingHole.pretty"), "MountingHole_3.2mm_M3")
        fp.SetReference("H%d" % (i + 1)); fp.Reference().SetVisible(False); fp.SetValue("M3 hole"); fp.Value().SetVisible(False); fp.SetPosition(pt(*hole))
        fp.SetAttributes(pcbnew.FP_BOARD_ONLY | pcbnew.FP_EXCLUDE_FROM_BOM | pcbnew.FP_EXCLUDE_FROM_POS_FILES)
        board.Add(fp)

    def at(ref, name):
        """Centre of the one pad of a part that carries a net (the jacks: their centre pad)."""
        spots = where[(ref, name)]
        assert len(spots) == 1, "%s has %d pads on %s" % (ref, len(spots), name)
        return spots[0]

    def run(name, points, width=W_RF, layer=F):
        """A locked track through the points: laid here, not by the router."""
        for a, b in zip(points, points[1:]):
            if max(abs(a[0] - b[0]), abs(a[1] - b[1])) < 1e-6:
                continue
            t = pcbnew.PCB_TRACK(board)
            t.SetStart(pt(*a)); t.SetEnd(pt(*b)); t.SetLayer(layer); t.SetWidth(mm(width)); t.SetNet(net(kn[name])); t.SetLocked(True)
            board.Add(t)

    def via(p, name="GND", size=VIA, drill=DRILL):
        v = pcbnew.PCB_VIA(board)
        v.SetPosition(pt(*p)); v.SetWidth(F, mm(size)); v.SetDrill(mm(drill)); v.SetNet(net(kn[name])); v.SetLayerPair(F, B); v.SetLocked(True)
        board.Add(v)

    def link(name, a, b, x1, neck_a=0.0, neck_b=0.0, neck_d=0.0, neck=NECK):
        """From a along its own y to x1, one 45 degree run to b's y, then along that into b.
        neck_a, neck_b: length at each end laid at the pad width; neck_d: how much of the diagonal's end is necked too
        (then the whole last straight is)."""
        s, v, rise = (1 if b[0] > a[0] else -1), (1 if b[1] > a[1] else -1), abs(b[1] - a[1])
        x2 = x1 + s * rise
        assert s * (x1 - a[0]) >= neck_a - 1e-9 and s * (b[0] - x2) >= neck_b - 1e-9 and neck_d <= rise, "%s: no room for the diagonal" % name
        first, last = (a[0] + s * neck_a, a[1]), ((x2 if neck_d else b[0] - s * neck_b), b[1])
        turn = (x2 - s * neck_d, b[1] - v * neck_d)
        run(name, [a, first], neck)
        run(name, [first, (x1, a[1]), turn] + ([] if neck_d else [(x2, b[1]), last]))
        run(name, ([turn, (x2, b[1])] if neck_d else [last]) + [b], neck)

    # --- the 10 Gb/s lines ----------------------------------------------------------------------------------------
    x1 = CAGE[0] + 1.15                                   # the diagonals start east of the cage's rear pins
    for name in ("MOD_TD_N", "MOD_TD_P", "MOD_RD_P", "MOD_RD_N"):
        link(name, at("J2", name), at("U4", name), x1, neck_b=1.6)
    vdd = sorted(where[("U4", "RT_VDD")])                 # the retimer's own 2.5 V leaves between the two pairs: one via, capacitors below
    vx = vdd[0][0] - 0.91
    run("RT_VDD", [vdd[0], (vx, vdd[0][1]), (vx, vdd[1][1]), vdd[1]], NECK)
    via((vx, (vdd[0][1] + vdd[1][1]) / 2), "RT_VDD")
    for name, cap in (("RT_A_N", "C23"), ("RT_A_P", "C24")):
        link(name, at("U4", name), at(cap, name), 58.9, neck_a=1.0)
    link("DRV_IN_P", at("C23", "DRV_IN_P"), at("U5", "DRV_IN_P"), 62.1, neck_d=0.4, neck=NECK_FINE)
    link("DRV_IN_N", at("C24", "DRV_IN_N"), at("U5", "DRV_IN_N"), 61.8, neck_b=at("U5", "DRV_IN_N")[0] - 61.8 - abs(at("U5", "DRV_IN_N")[1] - at("C24", "DRV_IN_N")[1]), neck=NECK_FINE)
    for name, ac, cap, jack in (("RX_P", "RXB_P", "C21", "J3"), ("RX_N", "RXB_N", "C22", "J4")):
        link(name, at(jack, name), at(cap, name), 79.0)
        link(ac, at(cap, ac), at("U4", ac), 60.85, neck_b=1.0)
    out, out_n, bead, cap_in, cap_out, load = at("U5", "DRV_OUT"), at("U5", "DRV_OUT_N"), at("FB1", "DRV_OUT"), at("C25", "DRV_OUT"), at("C25", "TX"), at("R18", "DRV_OUT_N")
    assert abs(bead[0] - cap_in[0]) < 0.06 and cap_in[1] < cap_out[1] and abs(load[0] - out_n[0]) < 0.06 and load[1] > out_n[1], "the output parts are not in line with the driver's pins"
    y1, wide = DRIVER[1] + 2.6, 0.3                       # the line widens 0.3 mm into its diagonal: beside the pins it would touch the other output
    step = cap_in[0] - out[0]
    run("DRV_OUT", [out, (out[0], y1), (out[0] + wide, y1 + wide)], NECK_FINE)
    run("DRV_OUT", [(out[0] + wide, y1 + wide), (cap_in[0], y1 + step), bead, cap_in])   # the supply bead sits on the line: no stub
    run("DRV_OUT_N", [out_n, load], NECK_FINE)                                           # the unused output, to its 50 ohm
    jack = at("J5", "TX")
    y2 = jack[1] - 2.0
    run("TX", [cap_out, (cap_out[0], y2), (cap_out[0] + jack[1] - y2, jack[1]), jack])

    # --- ground vias along both sides of every full-width fast line: they hold the top ground strips to layer 2 --------
    def gap(p, a, b):
        """Distance from point p to the segment a-b."""
        (px, py), (ax, ay), (bx, by) = p, a, b
        dx, dy = bx - ax, by - ay
        t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / ((dx * dx + dy * dy) or 1.0)))
        return ((px - ax - t * dx) ** 2 + (py - ay - t * dy) ** 2) ** 0.5

    spot = lambda v: (pcbnew.ToMM(v.x) - sb.PAGE[0], pcbnew.ToMM(v.y) - sb.PAGE[1])
    laid = [(spot(t.GetStart()), spot(t.GetEnd()), pcbnew.ToMM(t.GetWidth())) for t in board.GetTracks() if t.Type() == pcbnew.PCB_TRACE_T]
    pads = [(pcbnew.ToMM(b.GetLeft()) - sb.PAGE[0], pcbnew.ToMM(b.GetRight()) - sb.PAGE[0], pcbnew.ToMM(b.GetTop()) - sb.PAGE[1], pcbnew.ToMM(b.GetBottom()) - sb.PAGE[1], room)
            for b, room in ((q.GetBoundingBox(), 1.5 if fp.GetReference() in ("U4", "U5") else 0.5) for fp in board.GetFootprints() for q in fp.Pads())]   # the two chips need the room for their other pins
    fence = []
    for a, b, width in laid:
        length = gap(a, b, b)
        if abs(width - W_RF) > 1e-6 or length < 1.0:
            continue
        ux, uy = (b[0] - a[0]) / length, (b[1] - a[1]) / length
        count = max(1, round(length / FENCE))
        for k in range(count):
            along = length * (k + 0.5) / count
            for side in (1, -1):
                p = (a[0] + ux * along - side * uy * FENCE_OFF, a[1] + uy * along + side * ux * FENCE_OFF)
                if not (BOX[0] + 1.0 < p[0] < BOX[1] - 1.0 and BOX[2] + 1.0 < p[1] < BOX[3] - 1.0):
                    continue
                if any(gap(p, c, d) < w / 2 + GAP_RF + VIA / 2 - 1e-6 for c, d, w in laid):          # keeps the gap of every line, and stays out of a pair
                    continue
                if any(x0 - r < p[0] < x1 + r and y0 - r < p[1] < y1 + r for x0, x1, y0, y1, r in pads) or any(gap(p, q, q) < 1.0 for q in fence):
                    continue
                fence.append(p)
    for p in fence:
        via(p)
    assert len(fence) >= 40, "only %d ground vias along the fast lines" % len(fence)

    # --- supply: the 3.3 V inner plane is reached through several vias where the current is high ------------------
    for ref, count in (("L1", 3), ("L2", 2), ("L3", 2)):
        fp = board.FindFootprintByReference(ref)
        p = next(q for q in fp.Pads() if q.GetNetname() == kn["+3V3"])
        (px, py), out_dir = xy(p), (1 if xy(p)[0] > xy(fp)[0] else -1)
        vxp = px + out_dir * (pcbnew.ToMM(p.GetBoundingBox().GetWidth()) / 2 + 0.8)
        pitch = min(1.3, (pcbnew.ToMM(p.GetBoundingBox().GetHeight()) - 0.6) / (count - 1))     # every stub starts on the pad
        assert pitch >= 0.6, ref + ": the pad is too short for %d vias" % count
        for k in range(count):
            vy = py + pitch * (k - (count - 1) / 2)
            run("+3V3", [(px, vy), (vxp, vy)], 0.6)
            via((vxp, vy), "+3V3", 0.6, 0.3)

    # --- the cage footprint's own no-track area, repeated on the board: the router does not see a footprint's ---------
    areas = list(board.FindFootprintByReference("J2").Zones())
    assert areas and all(a.GetDoNotAllowTracks() for a in areas), "the cage footprint has lost its no-track area"
    for area in areas:
        z = pcbnew.ZONE(board)
        z.SetIsRuleArea(True); z.SetDoNotAllowTracks(True); z.SetDoNotAllowVias(False); z.SetDoNotAllowZoneFills(False); z.SetDoNotAllowPads(False); z.SetDoNotAllowFootprints(False)
        z.SetLayer(F)
        poly = z.Outline(); poly.NewOutline()
        for k in range(area.Outline().Outline(0).PointCount()):
            poly.Append(area.Outline().Outline(0).CPoint(k))
        board.Add(z)

    # --- legend and notes -------------------------------------------------------------------------------------------
    for label, y in (("RX_N", 12.6), ("RX_P", 15.4), ("TX to RF_in", 33.6)):      # the two receive labels sit between their lines
        text(label, (BOX[1] - 4.7, y), 0.9, justify=pcbnew.GR_TEXT_H_ALIGN_RIGHT)
    text("PICdemo02 line card rev " + REV, (9.0, 42.3), 1.2)
    text("MODULE", (1.5, 26.9), 1.0)
    text("CONTROLLER 12V", (14.2, 27.6), 0.9)
    text("1", (6.1, 30.0), 0.9)
    text(NOTES, (BOX[1] + 22.0, 4.0), 1.3, layer=pcbnew.Dwgs_User)

    sb.ground(board, (IN1,), BOX)                         # planes for the router; the outer pours follow the routing
    sb.ground(board, (IN2,), BOX, kn["+3V3"])
    ds = board.GetDesignSettings()
    ds.SetAuxOrigin(pt(BOX[0], BOX[3]))
    ds.m_MinClearance, ds.m_TrackMinWidth, ds.m_CopperEdgeClearance = mm(CLEAR), mm(0.15), mm(EDGE)
    title = board.GetTitleBlock()
    title.SetTitle("PICdemo02 line card"); title.SetRevision(REV); title.SetDate("2026-12-14")
    title.SetComment(0, "Generated by linecard/make_board.py from linecard/circuit.py. Never built.")
    pcbnew.SaveBoard(OUT, board)

    rules = {"min_clearance": CLEAR, "min_track_width": 0.15, "min_copper_edge_clearance": EDGE, "min_via_diameter": 0.4,
             "min_through_hole_diameter": 0.2, "min_via_annular_width": 0.1, "min_hole_clearance": 0.2, "min_hole_to_hole": 0.25}
    cls = lambda name, width, clearance=CLEAR, via_=VIA, drill=DRILL: {"name": name, "clearance": clearance, "track_width": width, "via_diameter": via_, "via_drill": drill}
    project = {"board": {"design_settings": {"rules": rules, "rule_severities": {"lib_footprint_issues": "ignore", "lib_footprint_mismatch": "ignore"}}},
               "net_settings": {"classes": [cls("Default", TRACK), cls("Fast", W_RF, 0.2)] + [cls(k, w, CLEAR, 0.6, 0.3) for k, (w, _) in CLASSES.items()],
                                "netclass_patterns": [{"netclass": "Fast", "pattern": kn[n]} for n in sorted(FAST)]
                                + [{"netclass": k, "pattern": kn[n]} for k, (_, names) in CLASSES.items() for n in names]},
               "meta": {"filename": "linecard.kicad_pro", "version": 3}}
    json.dump(project, open(OUT.replace(".kicad_pcb", ".kicad_pro"), "w"), indent=1)
    with open(OUT.replace(".kicad_pcb", ".kicad_dru"), "w") as f:
        f.write('(version 1)\n'
                '(rule "edge-launch connector pads"\n  (condition "A.memberOfFootprint(\'J*\') && A.Type == \'Pad\' && A.Pad_Type == \'SMD\'")\n  (constraint edge_clearance (min 0mm)))\n'
                '(rule "the two lines of a pair, and a line beside its own chip\'s pads"\n  (condition "A.NetClass == \'Fast\' && B.NetClass == \'Fast\'")\n  (constraint clearance (min 0.15mm)))\n')
    print("fast line lengths, mm:", lengths(board, kn))
    print("OK placed, not routed (run with: route): %s - %d parts, %d nets" % (OUT, len(board.GetFootprints()), len(nets)))


def lengths(board, kn):
    """Track length of each fast net, and the difference between the two paths of each pair."""
    total = {}
    for t in board.GetTracks():
        if t.Type() == pcbnew.PCB_TRACE_T:
            total[t.GetNetname()] = total.get(t.GetNetname(), 0) + pcbnew.ToMM(t.GetLength())
    out = {n: round(total.get(kn[n], 0.0), 2) for n in sorted(FAST)}
    for name, (one, other) in PAIRS.items():
        skew = sum(out[n] for n in one) - sum(out[n] for n in other)
        assert abs(skew) <= SKEW, "%s: the two lines differ by %.2f mm" % (name, skew)
        out["skew, " + name] = round(skew, 2)
    return out


def route():
    before = pcbnew.LoadBoard(OUT)
    kn = {n: next(net for net in before.GetNetsByName().keys() if str(net) == n or str(net).endswith("/" + n)) for n in FAST}
    kn = {n: str(v) for n, v in kn.items()}
    laid = lengths(before, kn)
    board = sb.autoroute(OUT, BOX)
    after = lengths(board, kn)
    assert all(abs(after[n] - laid[n]) < 1.0 for n in FAST), "the router changed a fast line: %s" % {n: (laid[n], after[n]) for n in FAST if abs(after[n] - laid[n]) >= 1.0}
    print("fast line lengths, mm:", after)
    print("OK routed: %s - %d tracks and vias" % (OUT, len(board.GetTracks())))
    subprocess.run([sys.executable, os.path.join(HERE, "..", "controller", "touchup.py"), "linecard"], check=True)     # wider supply tracks, larger vias


if __name__ == "__main__":
    route() if sys.argv[1:] == ["route"] else place()
