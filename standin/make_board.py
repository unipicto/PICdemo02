"""Stand-in front end board: a catalogue cooled 10 Gb/s transmitter and a receiver in place of the chip.

Run with KiCad's Python:  python standin/make_board.py          places the parts and lays the three 10 Gb/s lines
                          python standin/make_board.py route    routes the slow nets (Freerouting, as controller/)

Headers, cooler header, holes and the three jacks it keeps are read from the chip board file, so the
controller plugs on and the cables reach exactly as they do there. The two optical parts solder to pad rows
at the east edge by their flexible circuits and lie beyond the edge. Part values and the limits they keep:
limits.py. Pad tables: the transmitter's from its outline drawing; the receiver's order from its drawing's
labels. Which end of each flex is the first pad was not readable: the legend names the end pads.
"""
import csv
import glob
import json
import os
import subprocess
import sys

import pcbnew
from pcbnew import FromMM as mm, VECTOR2I

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import limits

OUT, DSN, SES = (os.path.join(HERE, "standin." + e) for e in ("kicad_pcb", "dsn", "ses"))
CHIP = os.path.join(HERE, "..", "pcb", "picdemo02.kicad_pcb")
FOOTPRINTS = os.environ.get("KICAD10_FOOTPRINT_DIR", r"C:\Program Files\KiCad\10.0\share\kicad\footprints")
DL = os.path.join(HERE, "..", "_dl", "freerouting")
REV = "A"

# --- geometry, mm, in the chip board's frame (x right, y down) ------------------------------------
X_W, X_E, Y_N, Y_S = 36.0, 70.0, 0.0, 60.0           # the chip board's outline, without its notch
Y_MID = 30.0
PAGE = (40.0, 45.0)
W_RF, GAP_RF = 0.33, 0.25                            # 50 ohm grounded coplanar on this stack: pcb/make_board.py, cpw_fieldsolve.py
TRACK, CLEAR, EDGE, VIA, DRILL = 0.2, 0.15, 0.3, 0.5, 0.25
ROW_X, SIDE_X, PITCH = 67.5, 68.8, 0.79              # flex pad row, the transmitter's two side pads, pad pitch
RX_Y, TX_Y = Y_MID, 41.0                             # centre lines of receiver and transmitter: 11 mm apart, bodies 5 mm apart
RX_TURN, RX_SPLIT, RX_REACH = 57.9, 1.2, 9.5         # receiver lines: where they turn, how far each sits from the centre line, how far north and south they go
KEEP = {"GND", "VEE", "PD2", "MZT1", "MZT2", "GAIN", "MON", "TEC+", "TEC-", "NTC", "RF_in", "RX_P", "RX_N"}    # chip board signals this board uses
RF_NETS = ("RF_in", "MOD", "RX_P", "RX_N", "RXP_AC", "RXN_AC")

R, C, L = "Resistor_SMD:R_0402_1005Metric", "Capacitor_SMD:C_0402_1005Metric", "Inductor_SMD:L_0402_1005Metric"
# ref, footprint, value, part to order, x, y, angle, {pad: net}
PARTS = [
    ("R1", "Resistor_SMD:R_2512_6332Metric", "27R", "thick film 2512, 1 W, 1 %", 62.0, 55.0, 0, {"1": "GAIN", "2": "LD_A"}),
    ("R2", R, "12k", "0402, 1 %", 66.3, 45.7, 0, {"1": "NTC", "2": "NTC_T"}),
    ("R3", R, "1k3", "0402, 1 %", 55.6, 35.6, 0, {"1": "MZT1", "2": "BASE"}),
    ("R4", R, "1k", "0402, 1 %", 55.6, 36.8, 0, {"1": "GND", "2": "BASE"}),
    ("R5", R, "1k", "0402, 1 %; keeps the follower conducting with the laser off", 61.6, 36.5, 0, {"1": "GND", "2": "EA_BIAS"}),
    ("R6", R, "1k", "0402, 1 %; bias read-back", 61.6, 35.4, 0, {"1": "MZT2", "2": "EA_BIAS"}),
    ("Q1", "Package_TO_SOT_SMD:SOT-23", "PNP Darlington", "MMBTA64 or equivalent: SOT-23, pins base, emitter, collector; 30 V, 500 mA", 58.6, 36.4, 0, {"1": "BASE", "2": "EA_BIAS", "3": "VEE"}),
    ("C1", C, "100n", "0402 X7R 16 V", 63.2, TX_Y - PITCH / 2, 0, {"1": "RF_in", "2": "MOD"}),
    ("FB1", L, "bead", "0402 ferrite bead, 1 kohm at 100 MHz, 200 mA", 64.6, TX_Y - PITCH / 2 - 0.48, 90, {"S": "MOD", "N": "EA_FEED"}),
    ("L1", "Inductor_SMD:L_0603_1608Metric", "4u7", "0603, 4.7 uH, 150 mA or more", 62.4, 39.0, 0, {"1": "EA_BIAS", "2": "EA_FEED"}),
    ("C4", C, "100n", "0402 X7R 16 V", 61.6, 37.6, 0, {"1": "GND", "2": "EA_BIAS"}),
    ("C2", C, "100n", "0402 X7R 16 V", 63.7, RX_Y - RX_SPLIT, 0, {"1": "RX_P", "2": "RXP_AC"}),
    ("C3", C, "100n", "0402 X7R 16 V", 63.7, RX_Y + RX_SPLIT, 0, {"1": "RX_N", "2": "RXN_AC"}),
    ("C5", C, "100n", "0402 X7R 16 V", 64.6, 27.3, 0, {"1": "GND", "2": "VEE_RX"}),
    ("C6", C, "100n", "0402 X7R 16 V", 64.6, 32.7, 0, {"1": "GND", "2": "VEE_RX"}),
    ("C7", "Capacitor_SMD:C_0805_2012Metric", "10u", "0805 X7R 10 V", 62.8, 25.4, 0, {"1": "GND", "2": "VEE_RX"}),
    ("FB2", L, "bead", "0402 ferrite bead, 1 kohm at 100 MHz, 200 mA", 59.8, 25.4, 0, {"1": "VEE", "2": "VEE_RX"}),
]
ohms = lambda value: float(value.replace("R", ".").replace("k", ".").rstrip(".")) * (1e3 if "k" in value else 1)
assert [ohms(p[2]) for p in PARTS[:4]] == [limits.LASER_SERIES, limits.NTC_SERIES, limits.BIAS_TOP, limits.BIAS_BOTTOM], "R1 to R4 differ from limits.py"
# The two optical parts: (pad, name on the part, net), north to south along the pad row; then the side pads.
TX = ("U1", "cooled 10 Gb/s transmitter", "8-pad flexible circuit; laser with electro-absorption modulator, cooler, thermistor, monitor; 1550 nm, 40 km class; drawn for series 3030300601", TX_Y,
      [("2", "TEC+", "TEC+"), ("3", "GND", "GND"), ("4", "MOD", "MOD"), ("5", "GND", "GND"), ("6", "MON", "MON"), ("7", "LD", "LD_A")],
      [("1", "TEC-", "TEC-", -2.9), ("8", "NTC", "NTC_T", 2.9)])
# The receiver runs between ground and -3.3 V (the headers carry no +3.3 V): its supply pad is this board's ground, its ground pads the -3.3 V rail.
RX = ("U2", "10 Gb/s receiver", "6-pad flexible circuit; PIN photodiode with amplifier, differential output, signal-strength pin; 3.3 V; drawn for NR3316TM",
      RX_Y, [("1", "VCC", "GND"), ("2", "GND", "VEE_RX"), ("3", "D+", "RXP_AC"), ("4", "D-", "RXN_AC"), ("5", "GND", "VEE_RX"), ("6", "RSSI", "PD2")], [])

F, B, IN1, IN2 = pcbnew.F_Cu, pcbnew.B_Cu, pcbnew.In1_Cu, pcbnew.In2_Cu
pt = lambda x, y: VECTOR2I(mm(x + PAGE[0]), mm(y + PAGE[1]))
xy = lambda item: (pcbnew.ToMM(item.GetPosition().x) - PAGE[0], pcbnew.ToMM(item.GetPosition().y) - PAGE[1])


def ground(board, layers, box=(X_W, X_E, Y_N, Y_S), net="GND"):
    xw, xe, yn, ys = box
    for layer in layers:
        z = pcbnew.ZONE(board)
        z.SetLayer(layer); z.SetNetCode(board.GetNetcodeFromNetname(net)); z.SetLocalClearance(mm(GAP_RF)); z.SetMinThickness(mm(0.2))
        z.SetPadConnection(pcbnew.ZONE_CONNECTION_FULL)
        poly = z.Outline(); poly.NewOutline()
        for x, y in ((xw, yn), (xe, yn), (xe, ys), (xw, ys)):
            poly.Append(pt(x, y))
        board.Add(z)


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

    def text(s, p, size=0.8, angle=0, layer=pcbnew.F_SilkS, justify=pcbnew.GR_TEXT_H_ALIGN_LEFT):
        t = pcbnew.PCB_TEXT(board)
        t.SetText(s); t.SetPosition(pt(*p)); t.SetLayer(layer); t.SetTextSize(VECTOR2I(mm(size), mm(size))); t.SetTextThickness(mm(size * 0.15))
        t.SetTextAngleDegrees(angle); t.SetHorizJustify(justify)
        board.Add(t)

    def run(name, points, width=W_RF, layer=F):
        """A locked track through the points: laid here, not by the router."""
        for a, b in zip(points, points[1:]):
            t = pcbnew.PCB_TRACK(board)
            t.SetStart(pt(*a)); t.SetEnd(pt(*b)); t.SetLayer(layer); t.SetWidth(mm(width)); t.SetNet(net(name)); t.SetLocked(True)
            board.Add(t)

    def via(p, name="GND"):
        v = pcbnew.PCB_VIA(board)
        v.SetPosition(pt(*p)); v.SetWidth(F, mm(VIA)); v.SetDrill(mm(DRILL)); v.SetNet(net(name)); v.SetLayerPair(F, B); v.SetLocked(True)
        board.Add(v)

    def load(spec, ref, value, p, angle):
        lib, name = spec.split(":")
        fp = pcbnew.FootprintLoad(os.path.join(FOOTPRINTS, lib + ".pretty"), name)
        assert fp, "footprint %s not found in %s" % (spec, FOOTPRINTS)
        fp.SetReference(ref); fp.SetValue(value); fp.Value().SetVisible(False); fp.SetPosition(pt(*p)); fp.SetOrientationDegrees(angle)
        board.Add(fp)
        return fp

    for a, b in zip(((X_W, Y_N), (X_E, Y_N), (X_E, Y_S), (X_W, Y_S)), ((X_E, Y_N), (X_E, Y_S), (X_W, Y_S), (X_W, Y_N))):
        line(a, b, pcbnew.Edge_Cuts)

    # --- everything the controller and the cables meet: from the chip board, position for position -------------
    chip = pcbnew.LoadBoard(CHIP)
    for src in sorted(chip.GetFootprints(), key=lambda f: f.GetReference()):
        ref, name, used = src.GetReference(), str(src.GetFPID().GetLibItemName()), {p.GetNetname() for p in src.Pads()} & (KEEP - {"GND"})
        if ref[0] == "U" or ("SMA" in name and not used):
            continue                                      # the chip itself; the jacks of the second transmitter and the loop output
        lib = "MountingHole" if ref[0] == "H" else "Connector_Coaxial" if "SMA" in name else "Connector_PinHeader_%smm" % name.split("_P")[1].split("mm")[0]
        fp = load(lib + ":" + ("SMA_Samtec_SMA-J-P-H-ST-EM1_EdgeMount" if "SMA" in name else name), ref, src.GetValue(), xy(src), src.GetOrientationDegrees())
        if "SMA" in name:
            fp.SetFPID(pcbnew.LIB_ID("picdemo02", "SMA_edge_launch_1.6mm"))      # generic name in the outputs, as on the chip board
        fp.Reference().SetVisible(False)
        want = {p.GetNumber(): p.GetNetname() for p in src.Pads()}
        assert sorted(xy(p) for p in fp.Pads()) == sorted(xy(p) for p in src.Pads()), ref + " does not land where the chip board has it"
        for p in fp.Pads():
            link = ref == "J13" and p.GetNumber() in ("9", "10")       # the cooler limit link: grounded on the chip board only
            if want[p.GetNumber()] in KEEP and not link:
                p.SetNet(net(want[p.GetNumber()]))
        if "SMA" in name:
            north = xy(fp)[1] < Y_MID
            text(next(iter(used)), (xy(fp)[0] + 5.0, Y_N + 0.7 if north else Y_S - 0.7), 0.9, angle=90, justify=pcbnew.GR_TEXT_H_ALIGN_RIGHT if north else pcbnew.GR_TEXT_H_ALIGN_LEFT)
    cooler = board.FindFootprintByReference("J13")
    assert all(p.GetNetname() == "" for p in cooler.Pads() if p.GetNumber() in ("9", "10")), "the cooler limit link must stay open: 1.5 A would destroy this cooler"
    for i, name in enumerate(("TEC+", "TEC-", "NTC", "GND", "open")):
        row = sorted(cooler.Pads(), key=lambda p: (p.GetPosition().y, p.GetPosition().x))[2 * i:2 * i + 2]
        text(name, (xy(row[1])[0] + 1.4, xy(row[1])[1]))
        if name != "open":
            run(name, [xy(row[0]), xy(row[1])], 0.5)

    # --- the parts --------------------------------------------------------------------------------------------
    for ref, spec, value, _, x, y, angle, pads in PARTS:
        fp = load(spec, ref, value, (x, y), angle)
        fp.Reference().SetVisible(False)
        south = max(fp.Pads(), key=lambda p: p.GetPosition().y).GetNumber()
        for p in fp.Pads():
            p.SetNet(net(pads.get(p.GetNumber()) or pads["S" if p.GetNumber() == south else "N"]))
    pad = lambda ref, number: xy(next(p for p in board.FindFootprintByReference(ref).Pads() if p.GetNumber() == number))

    for ref, value, _, yc, row, sides in (TX, RX):
        fp = pcbnew.FOOTPRINT(board)
        fp.SetReference(ref); fp.Reference().SetVisible(False); fp.SetValue(value); fp.Value().SetVisible(False); fp.SetPosition(pt(ROW_X, yc))
        fp.SetFPID(pcbnew.LIB_ID("picdemo02", "flex_%dpad" % (len(row) + len(sides))))
        board.Add(fp)
        spots = [(n, name, nn, ROW_X, yc + PITCH * (i - (len(row) - 1) / 2), (1.8, 0.45)) for i, (n, name, nn) in enumerate(row)]
        spots += [(n, name, nn, SIDE_X, yc + dy, (1.0, 0.9)) for n, name, nn, dy in sides]
        for n, name, nn, x, y, size in spots:
            p = pcbnew.PAD(fp)
            p.SetShape(pcbnew.PAD_SHAPE_RECT); p.SetAttribute(pcbnew.PAD_ATTRIB_SMD); p.SetLayerSet(p.SMDMask())
            p.SetSize(VECTOR2I(mm(size[0]), mm(size[1]))); p.SetPosition(pt(x, y)); p.SetNumber(n); p.SetNet(net(nn))
            fp.Add(p)
        # reference drawing: the flex on the board, the body beyond the edge
        for a, b in (((ROW_X - 0.9, yc - 2.8), (X_E + 9.0, yc - 2.8)), ((ROW_X - 0.9, yc + 2.8), (X_E + 9.0, yc + 2.8)), ((ROW_X - 0.9, yc - 2.8), (ROW_X - 0.9, yc + 2.8)),
                     ((X_E + 9.0, yc - 3.0), (X_E + 22.6, yc - 3.0)), ((X_E + 9.0, yc + 3.0), (X_E + 22.6, yc + 3.0)), ((X_E + 9.0, yc - 3.0), (X_E + 9.0, yc + 3.0)), ((X_E + 22.6, yc - 3.0), (X_E + 22.6, yc + 3.0))):
            line(a, b, pcbnew.Dwgs_User)
        text("%s: %s" % (ref, value), (X_E + 9.5, yc + 0.4), 0.9, layer=pcbnew.Dwgs_User)
    # the legend names every pad in order: check the flex against it before soldering
    for i, s in enumerate(("RX pads, N to S:", " ".join(r[1] for r in RX[4]), "TX pads, N to S:", " ".join(r[1] for r in TX[4]), "TX side pads: %s N, %s S" % (TX[5][0][1], TX[5][1][1]))):
        text(s, (69.0, 13.0 + 1.3 * i + 0.4 * (i // 2)), justify=pcbnew.GR_TEXT_H_ALIGN_RIGHT)
    text("RX: BODY AT -3.3 V", (53.0, 23.4), 0.8)
    text("PICdemo02 stand-in rev " + REV, (37.0, 21.0), 1.2)

    # --- the three 10 Gb/s lines, laid by rule and locked -------------------------------------------------------
    y_mod = pad("U1", "4")[1]
    jack = lambda name: next(xy(p) for f in board.GetFootprints() for p in f.Pads() if p.GetNetname() == name and "SMA" in str(f.GetFPID().GetLibItemName()))
    x0, y0 = jack("RF_in")
    c1a, c1b = pad("C1", "1"), pad("C1", "2")
    assert abs(c1a[1] - y_mod) < 1e-6
    rise = 43.0 - y_mod                                   # the last diagonal ends on the modulator pad's line
    run("RF_in", [(x0, y0), (x0, 54.0), (x0 + 7.5, 46.5), (x0 + 7.5, 43.0), (x0 + 7.5 + rise, y_mod), c1a])   # between the two south headers
    run("MOD", [c1b, pad("U1", "4")])
    for number in ("3", "5"):                             # ground-signal-ground at the transmitter: a via at the tip of each ground pad
        x, y = pad("U1", number)
        run("GND", [(x, y), (ROW_X - 1.35, y)], 0.3); via((ROW_X - 1.35, y))
    x, y = pad("U2", "1")
    run("GND", [(x, y), (ROW_X - 1.35, y)], 0.3); via((ROW_X - 1.35, y))
    for name, ac, cap, number, sign in (("RX_P", "RXP_AC", "C2", "3", -1), ("RX_N", "RXN_AC", "C3", "4", 1)):
        (px, py), near, far, end = pad("U2", number), pad(cap, "2"), pad(cap, "1"), jack(name)
        step = abs(near[1] - py)
        run(ac, [(px, py), (ROW_X - 2.0, py), (ROW_X - 2.0 - step, near[1]), near])
        corner = (end[0], RX_Y + sign * RX_REACH)
        run(name, [far, (RX_TURN, far[1]), corner, end])
        for i in range(1, 5):                             # ground via fence along the straight run, as on the chip board
            for side in (-1, 1):
                via((end[0] + side * (W_RF / 2 + GAP_RF + VIA / 2 + 0.25), corner[1] + (end[1] - corner[1]) * i / 5))

    ground(board, (IN1, IN2))                             # planes for the router; the outer pours follow the routing
    notes = """FABRICATION NOTES
1. 4 copper layers, finished thickness 1.6 mm, FR-4 (er 4.3 at 10 GHz assumed), Tg >= 170 C.
2. Copper 35 um on all layers. Dielectric L1-L2 and L3-L4: 0.20 mm. Core L2-L3: remainder.
3. Impedance: 50 ohm +/-10 % grounded coplanar on L1, width 0.33 mm, gap 0.25 mm, reference L2.
4. Finish ENIG. Solder mask both sides. Legend white, top only.
5. Minimum track and gap 0.15 mm, minimum drill 0.20 mm.
6. Drill sizes and counts: see the drill maps in fab/.
ASSEMBLY NOTES
7. U1 and U2 are soldered by hand, by their flexible circuits, after everything else. Hold their bodies
   in a cradle on the base plate: the flexible circuits must not carry them.
8. The receiver's body is at -3.3 V. It must not touch the transmitter's body or the base plate."""
    text(notes, (76.0, 4.0), 1.3, layer=pcbnew.Dwgs_User)
    ds = board.GetDesignSettings()
    ds.SetAuxOrigin(pt(X_W, Y_S))
    ds.m_MinClearance, ds.m_TrackMinWidth, ds.m_CopperEdgeClearance = mm(CLEAR), mm(0.15), mm(EDGE)
    title = board.GetTitleBlock()
    title.SetTitle("PICdemo02 stand-in front end"); title.SetRevision(REV); title.SetDate("2026-12-14")
    title.SetComment(0, "Generated by standin/make_board.py; limits in standin/limits.py")
    pcbnew.SaveBoard(OUT, board)

    rules = {"min_clearance": CLEAR, "min_track_width": 0.15, "min_copper_edge_clearance": EDGE, "min_via_diameter": 0.4,
             "min_through_hole_diameter": 0.2, "min_via_annular_width": 0.1, "min_hole_clearance": 0.2, "min_hole_to_hole": 0.25}
    cls = lambda name, width, clearance=CLEAR: {"name": name, "clearance": clearance, "track_width": width, "via_diameter": VIA, "via_drill": DRILL}
    project = {"board": {"design_settings": {"rules": rules, "rule_severities": {"lib_footprint_issues": "ignore", "lib_footprint_mismatch": "ignore"}}},
               "net_settings": {"classes": [cls("Default", TRACK), cls("Fast", W_RF, GAP_RF), cls("Cooler", 0.5), cls("Feed", 0.3)],
                                "netclass_patterns": [{"netclass": "Fast", "pattern": n} for n in RF_NETS] + [{"netclass": "Cooler", "pattern": "TEC?"}]
                                + [{"netclass": "Feed", "pattern": n} for n in ("GAIN", "LD_A", "VEE", "VEE_RX", "EA_BIAS", "EA_FEED")]},
               "meta": {"filename": "standin.kicad_pro", "version": 3}}
    json.dump(project, open(OUT.replace(".kicad_pcb", ".kicad_pro"), "w"), indent=1)
    with open(OUT.replace(".kicad_pcb", ".kicad_dru"), "w") as f:      # edge-mount connector pads reach the board edge by design
        f.write('(version 1)\n(rule "edge-launch connector pads"\n  (condition "A.memberOfFootprint(\'J*\') && A.Type == \'Pad\' && A.Pad_Type == \'SMD\'")\n  (constraint edge_clearance (min 0mm)))\n')
    with open(os.path.join(HERE, "bom.csv"), "w", newline="") as f:
        w = csv.writer(f, quoting=csv.QUOTE_ALL)
        w.writerow(["Refs", "Value", "Part", "Qty"])
        groups = {}
        for ref, _, value, part, *_ in PARTS:
            groups.setdefault((value, part), []).append(ref)
        for (value, part), refs in groups.items():
            w.writerow([" ".join(refs), value, part, len(refs)])
        for ref, value, part, *_ in (TX, RX):
            w.writerow([ref, value, part, 1])
        heads = {}
        for fp in board.GetFootprints():
            if fp.GetReference()[0] == "J":
                heads.setdefault(fp.GetValue(), []).append(fp.GetReference())
        for value, refs in heads.items():
            w.writerow([" ".join(sorted(refs)), value, "as on the chip board (pcb/bom.csv)", len(refs)])
        w.writerow(["", "cradle", "custom: holds the bodies of U1 and U2 on the base plate, the receiver's insulated; not drawn", 1])
    print("OK placed, not routed (run with: route): %s - %d parts, %d nets" % (OUT, len(board.GetFootprints()), len(nets)))


def autoroute(out, box):
    """Freerouting for every net not laid and locked, then ground pours on both outer layers. box: west, east, north, south edge.
    Also used by linecard/make_board.py."""
    dsn, ses, here = out.replace(".kicad_pcb", ".dsn"), out.replace(".kicad_pcb", ".ses"), os.path.dirname(out)
    xw, xe, yn, ys = box
    jar = os.environ.get("FREEROUTING_JAR") or (glob.glob(os.path.join(DL, "freerouting-*.jar")) or [""])[0]
    java = os.environ.get("JAVA") or (glob.glob(os.path.join(DL, "jdk-*", "bin", "java.exe")) or ["java"])[0]
    assert jar, "Freerouting not found: set FREEROUTING_JAR"
    board = pcbnew.LoadBoard(out)
    assert not [t for t in board.GetTracks() if not t.IsLocked()], "already routed: run without arguments first"
    for x, y, w, h in ((xw, yn, xe - xw, 0.2), (xw, ys - 0.2, xe - xw, 0.2), (xw, yn, 0.2, ys - yn), (xe - 0.2, yn, 0.2, ys - yn)):
        z = pcbnew.ZONE(board)                            # for the router only: its own clearance from this frame adds up to the board's edge clearance
        z.SetIsRuleArea(True); z.SetDoNotAllowTracks(True); z.SetDoNotAllowVias(True); z.SetDoNotAllowZoneFills(False); z.SetDoNotAllowPads(False); z.SetDoNotAllowFootprints(False)
        z.SetLayerSet(pcbnew.LSET.AllCuMask(4))
        poly = z.Outline(); poly.NewOutline()
        for px, py in ((x, y), (x + w, y), (x + w, y + h), (x, y + h)):
            poly.Append(pt(px, py))
        board.Add(z)
    assert pcbnew.ExportSpecctraDSN(board, dsn)
    board = pcbnew.LoadBoard(out)                         # without the frame
    rows, inner = [], False
    for row in open(dsn).read().split("\n"):              # the inner layers are planes: no signal tracks there (as controller/autoroute.py)
        inner = inner or "(layer In" in row
        if inner and "(type signal)" in row:
            row, inner = row.replace("signal", "power"), False
        rows.append(row)
    assert "\n".join(rows).count("(type power)") == 2 and "(class Fast" in "\n".join(rows) and "(keepout" in "\n".join(rows), "planes, net classes or the edge frame are missing from the router's input"
    open(dsn, "w").write("\n".join(rows))
    os.makedirs(os.path.join(DL, "profile"), exist_ok=True)   # its own settings folder and no usage statistics: see controller/autoroute.py
    subprocess.run([java, "-jar", jar, "-de", dsn, "-do", ses, "-mp", "100", "-l", "en", "--router.neck_width_um=150", "--router.autorouter.start_necked=false",
                    "--usage_and_diagnostic_data.disable_analytics=true", "--profile.allow_telemetry=false"],
                   env=dict(os.environ, APPDATA=os.path.join(DL, "profile")), check=True, stdout=open(os.path.join(here, "autoroute.log"), "w"), stderr=subprocess.STDOUT)
    assert pcbnew.ImportSpecctraSES(board, ses)
    ground(board, (F, B), box)
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    pcbnew.SaveBoard(out, board)
    os.remove(dsn); os.remove(ses)
    return board


def route():
    board = autoroute(OUT, (X_W, X_E, Y_N, Y_S))
    length = {}
    for t in board.GetTracks():
        if t.GetNetname() in RF_NETS and t.Type() == pcbnew.PCB_TRACE_T:
            length[t.GetNetname()] = length.get(t.GetNetname(), 0) + pcbnew.ToMM(t.GetLength())
    assert abs(length["RX_P"] + length["RXP_AC"] - length["RX_N"] - length["RXN_AC"]) < 0.05, "the receiver's two lines differ in length"
    print("10 Gb/s line lengths, mm:", {n: round(v, 1) for n, v in length.items()})
    print("OK routed: %s - %d tracks and vias" % (OUT, len(board.GetTracks())))
    subprocess.run([sys.executable, os.path.join(HERE, "..", "controller", "touchup.py"), "standin"], check=True)     # wider supply tracks, larger vias


if __name__ == "__main__":
    route() if sys.argv[1:] == ["route"] else place()
