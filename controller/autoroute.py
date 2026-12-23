"""Routes controller.kicad_pcb (placed by make_board.py) with Freerouting, then checks the result.

Run with KiCad's Python:   <KiCad>/bin/python controller/autoroute.py
Needs Freerouting 2.6 and a Java 25 runtime: FREEROUTING_JAR and JAVA, or the copies under _dl/freerouting/.
The export, the import and the plane fill each run in their own process: pcbnew is not usable after an import.
The router is not deterministic: two runs give different, equally valid layouts. The committed board is one run.
"""
import glob
import json
import os
import subprocess
import sys

import pcbnew

HERE = os.path.dirname(os.path.abspath(__file__))
PCB, DSN, SES = (os.path.join(HERE, "controller." + e) for e in ("kicad_pcb", "dsn", "ses"))
DL = os.path.join(HERE, "..", "_dl", "freerouting")
JAR = os.environ.get("FREEROUTING_JAR") or (glob.glob(os.path.join(DL, "freerouting-*.jar")) or [""])[0]
JAVA = os.environ.get("JAVA") or (glob.glob(os.path.join(DL, "jdk-*", "bin", "java.exe")) or ["java"])[0]
PLANES = ("GND", "+3V3")
MAX_TO_PLANE = 3.0                                        # mm of track from a surface pad of a plane net to its via (judgement)
mm = pcbnew.ToMM

stage = sys.argv[1] if len(sys.argv) > 1 else "all"
if stage == "all":
    assert JAR, "Freerouting not found: set FREEROUTING_JAR"
    for s in ("export", "route", "import", "finish"):
        if s == "route":
            # The router saves its options in a profile under APPDATA (Windows) and reads them back on the next run:
            # give it a folder of its own, so a run depends on this line alone. Neck at a fine-pitch pin: the board's minimum
            # width, not the router's 75 % of it. Wide nets stay wide up to that neck. No usage statistics sent.
            os.makedirs(os.path.join(DL, "profile"), exist_ok=True)
            subprocess.run([JAVA, "-jar", JAR, "-de", DSN, "-do", SES, "-mp", "100", "-l", "en", "--router.neck_width_um=150", "--router.autorouter.start_necked=false",
                            "--usage_and_diagnostic_data.disable_analytics=true", "--profile.allow_telemetry=false"],
                           env=dict(os.environ, APPDATA=os.path.join(DL, "profile")), check=True, stdout=open(os.path.join(HERE, "autoroute.log"), "w"), stderr=subprocess.STDOUT)
        else:
            subprocess.run([sys.executable, __file__, s], check=True)
    subprocess.run([sys.executable, os.path.join(HERE, "relay.py")], check=True)       # re-lay and pour the thin supply stretches
    subprocess.run([sys.executable, os.path.join(HERE, "touchup.py")], check=True)     # taps of the current sources, wider tracks, larger vias
    os.remove(DSN); os.remove(SES)
    sys.exit(0)

board = pcbnew.LoadBoard(PCB)
if stage == "export":
    for t in list(board.GetTracks()):
        board.Remove(t)
    # a via beside every surface pad of a plane net, locked, so no pad borrows a via millimetres away
    V = pcbnew.VECTOR2I
    edge = pcbnew.SHAPE_POLY_SET(); board.GetBoardPolygonOutlines(edge, False)
    areas = [z.Outline() for z in board.Zones() if z.GetIsRuleArea()]
    boxes = [(p, p.GetBoundingBox()) for p in board.GetPads()]
    placed, missing, laid = [], [], []                    # laid: discs of copper already put down here (x, y, radius, net)
    def free(x, y, r, net):                               # a disc of radius r at x, y (nm) keeps the clearance to all other copper and holes
        q = V(int(x), int(y))
        if not edge.Contains(q) or any(a.Contains(q) for a in areas):
            return False
        for p, bb in boxes:
            gap = pcbnew.FromMM(0.2 if p.GetNetname() != net or p.HasHole() else -1)
            if gap > 0 and bb.GetLeft() - r - gap < x < bb.GetRight() + r + gap and bb.GetTop() - r - gap < y < bb.GetBottom() + r + gap:
                return False
        return all(n == net or (x - a) ** 2 + (y - b) ** 2 >= (r + c + pcbnew.FromMM(0.2)) ** 2 for a, b, c, n in laid)
    # --- The cooler driver's power pins, laid as a person would and locked. Its supply and switch pins alternate
    # along both sides, so left to the router they share one thin channel. Here: ground pins go straight into the
    # part's own thermal pad; each supply pin drops through a via at its tip to a bar on the bottom face that runs
    # to a reservoir capacitor; the switch pins run out as fingers between those vias into a bar that runs to the
    # inductor. Every piece is checked against all other copper before it is laid.
    F_, B_, done, FM = pcbnew.F_Cu, pcbnew.B_Cu, set(), pcbnew.FromMM
    def clear(x, y, r, net, layer):
        q = V(int(x), int(y))
        if not edge.Contains(q) or any(a.Contains(q) for a in areas):
            return False
        for p, bb in boxes:
            if (p.GetNetname() == net and not p.HasHole()) or not (p.HasHole() or p.IsOnLayer(layer)):
                continue
            g = r + FM(0.2)
            if bb.GetLeft() - g < x < bb.GetRight() + g and bb.GetTop() - g < y < bb.GetBottom() + g:
                return False
        return all(n == net or (x - a) ** 2 + (y - b) ** 2 >= (r + c + FM(0.2)) ** 2 for a, b, c, n in laid)
    def line(pad, pts, w, layer):
        for (ax, ay), (ex, ey) in zip(pts, pts[1:]):
            n = max(1, int(mm(abs(ex - ax) + abs(ey - ay)) / 0.1))
            for k in range(n + 1):
                x, y = ax + (ex - ax) * k / n, ay + (ey - ay) * k / n
                assert clear(x, y, FM(w) / 2, pad.GetNetname(), layer), "cooler fan-out: no room for %s at %.2f, %.2f" % (pad.GetNetname(), mm(x), mm(y))
                new.append((x, y, FM(w) / 2, pad.GetNetname()))
            t = pcbnew.PCB_TRACK(board); t.SetStart(V(int(ax), int(ay))); t.SetEnd(V(int(ex), int(ey))); t.SetWidth(FM(w)); t.SetLayer(layer); t.SetNet(pad.GetNet()); t.SetLocked(True); board.Add(t)
    def hole(pad, x, y, d, drill):
        assert clear(x, y, FM(d) / 2, pad.GetNetname(), F_) and clear(x, y, FM(d) / 2, pad.GetNetname(), B_), "cooler fan-out: no room for a via at %.2f, %.2f" % (mm(x), mm(y))
        new.append((x, y, FM(d) / 2, pad.GetNetname())); placed.append((x, y))
        v = pcbnew.PCB_VIA(board); v.SetPosition(V(int(x), int(y))); v.SetWidth(F_, FM(d)); v.SetDrill(FM(drill)); v.SetLayerPair(F_, B_); v.SetNet(pad.GetNet()); v.SetLocked(True); board.Add(v)
    new = []                                              # joins `laid` at the end: the pieces of one net may touch each other
    u = board.FindFootprintByReference("U33"); mid = u.GetBoundingBox(False).GetCenter()
    ep = max((p for p in u.Pads() if p.GetNetname() == "GND"), key=lambda p: p.GetBoundingBox().GetWidth() * p.GetBoundingBox().GetHeight()).GetBoundingBox()
    two = [p for p in board.GetPads() if p.GetParentFootprint().GetPadCount() == 2]
    caps = sorted((p for p in two if p.GetNetname() == "V5"), key=lambda p: abs(p.GetPosition().x - mid.x) + abs(p.GetPosition().y - mid.y))
    for s_ in (-1, 1):
        side = [p for p in u.Pads() if p.GetNumber() and (p.GetPosition().x - mid.x) * s_ > FM(1.5)]
        tip = (max if s_ > 0 else min)(p.GetBoundingBox().GetRight() if s_ > 0 else p.GetBoundingBox().GetLeft() for p in side)
        lx = sorted((p for p in side if "TEC_LX" in p.GetNetname()), key=lambda p: p.GetPosition().y)
        v5 = [p for p in side if p.GetNetname() == "V5" and lx[0].GetPosition().y - FM(1) < p.GetPosition().y < lx[-1].GetPosition().y + FM(1)]
        for p in side:                                    # ground pins facing the thermal pad
            if p.GetNetname() == "GND" and ep.GetTop() < p.GetPosition().y < ep.GetBottom():
                line(p, [(p.GetPosition().x, p.GetPosition().y), ((ep.GetRight() - FM(0.3)) if s_ > 0 else (ep.GetLeft() + FM(0.3)), p.GetPosition().y)], 0.3, F_)
                done.add(p.GetNumber())
        xv = tip + s_ * FM(0.5)
        for p in v5:                                      # supply: a via at each pin tip, joined on the bottom face
            line(p, [(p.GetPosition().x, p.GetPosition().y), (xv, p.GetPosition().y)], 0.3, F_)
            hole(p, xv, p.GetPosition().y, 0.5, 0.25)
        cap = caps.pop(0); c = cap.GetPosition(); ys = sorted(p.GetPosition().y for p in v5); yc = c.y - FM(2.1)
        line(v5[0], [(xv, ys[0]), (xv, yc), (c.x, yc)], 0.8, B_)
        hole(v5[0], c.x, yc, 0.8, 0.4)
        line(v5[0], [(c.x, yc), (c.x, c.y)], 0.8, F_)
        xb = tip + s_ * FM(1.7)                           # switch node: fingers past the vias into a bar, bar to the inductor
        for p in lx:
            line(p, [(p.GetPosition().x, p.GetPosition().y), (xb, p.GetPosition().y)], 0.4, F_)
        ind = next(p for p in two if p.GetNetname() == lx[0].GetNetname()).GetPosition()
        line(lx[0], [(xb, lx[0].GetPosition().y), (xb, max(lx[-1].GetPosition().y, ind.y)), (ind.x, max(lx[-1].GetPosition().y, ind.y))] + ([(ind.x, ind.y)] if ind.y < lx[-1].GetPosition().y else []), 0.8, F_)
    laid += new
    for pad in [p for p in board.GetPads() if p.GetNetname() in PLANES and not p.HasHole() and p.GetNumber()
                and not (p.GetParentFootprint().GetReference() == "U33" and p.GetNumber() in done)
                and not any(q.HasHole() and q.GetNumber() == p.GetNumber() for q in p.GetParentFootprint().Pads())]:      # a thermal pad with its own via needs none
        net, c, bb = pad.GetNetname(), pad.GetPosition(), pad.GetBoundingBox()
        o = pad.GetParentFootprint().GetBoundingBox(False).GetCenter()
        dx, dy = c.x - o.x, c.y - o.y
        inside = min(bb.GetWidth(), bb.GetHeight()) >= pcbnew.FromMM(1.0) and pad.GetParentFootprint().GetPadCount() > 6      # a thermal pad takes its via inside
        out = (0, 0) if inside else ((1 if dx > 0 else -1, 0) if abs(dx) >= abs(dy) else (0, 1 if dy > 0 else -1))
        w = min(pcbnew.FromMM(0.3), bb.GetWidth(), bb.GetHeight())
        if any(bb.Contains(V(int(a), int(b))) for a, b in placed):      # a thermal pad drawn as several pads: one via serves them
            continue
        spot = None
        for ux, uy in ([out] if out == (0, 0) else [out, (out[1], out[0]), (-out[1], -out[0]), (-out[0], -out[1])]):
            for far in (0.45, 0.65, 0.9, 1.2, 1.6):
                for side in (0, 0.3, -0.3, 0.6, -0.6):
                    half = (bb.GetWidth() if ux else bb.GetHeight()) / 2
                    x = c.x + ux * (half + pcbnew.FromMM(far)) + uy * pcbnew.FromMM(side) if out != (0, 0) else c.x
                    y = c.y + uy * (half + pcbnew.FromMM(far)) + ux * pcbnew.FromMM(side) if out != (0, 0) else c.y
                    steps = [(c.x + (x - c.x) * k / 8, c.y + (y - c.y) * k / 8) for k in range(9)]
                    if (out == (0, 0) or free(x, y, pcbnew.FromMM(0.25), net) and all(free(a, b, w / 2, net) for a, b in steps)) \
                            and all((x - a) ** 2 + (y - b) ** 2 >= pcbnew.FromMM(0.75) ** 2 for a, b in placed):
                        spot = (x, y); break
                    if out == (0, 0): break
                if spot or out == (0, 0): break
            if spot: break
        if not spot:
            missing.append(pad.GetParentFootprint().GetReference() + "." + pad.GetNumber()); continue
        placed.append(spot)
        laid += [(spot[0], spot[1], pcbnew.FromMM(0.25), net)] + [(c.x + (spot[0] - c.x) * k / 8, c.y + (spot[1] - c.y) * k / 8, w / 2, net) for k in range(9)]
        v = pcbnew.PCB_VIA(board); v.SetPosition(V(int(spot[0]), int(spot[1]))); v.SetWidth(pcbnew.F_Cu, pcbnew.FromMM(0.5)); v.SetDrill(pcbnew.FromMM(0.25))
        v.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu); v.SetNet(pad.GetNet()); v.SetLocked(True); board.Add(v)
        if out != (0, 0):
            t = pcbnew.PCB_TRACK(board); t.SetStart(c); t.SetEnd(V(int(spot[0]), int(spot[1]))); t.SetWidth(int(w)); t.SetLayer(pad.GetLayer()); t.SetNet(pad.GetNet()); t.SetLocked(True); board.Add(t)
    print("plane vias: %d placed, no room at %d pads (%s)" % (len(placed), len(missing), ", ".join(missing[:12])))
    assert pcbnew.ExportSpecctraDSN(board, DSN)
    text, out, inner = open(DSN).read().split("\n"), [], False
    for line in text:                                     # the inner layers are planes: no signal tracks there
        inner = inner or "(layer In" in line
        if inner and "(type signal)" in line:
            line, inner = line.replace("signal", "power"), False
        out.append(line)
    text = "\n".join(out)
    assert "(type fix)" in text, "the locked plane vias are not marked fixed"
    assert text.count("(type power)") == 2 and "(keepout" in text and "(class Supply" in text and "(class Heavy" in text, "planes, keep-outs or net classes are missing from the router's input"
    open(DSN, "w").write(text)
    pcbnew.SaveBoard(PCB, board)
elif stage == "import":
    assert pcbnew.ImportSpecctraSES(board, SES)
    pcbnew.SaveBoard(PCB, board)
elif stage == "finish":
    # cut supply tracks into pieces of about 2 mm, so one tight spot holds 2 mm thin and not the whole run
    for t in [t for t in board.GetTracks() if t.Type() == pcbnew.PCB_TRACE_T and t.GetNetClassName() != "Default" and mm(t.GetLength()) > 3]:
        ax, ay, ex, ey = t.GetStart().x, t.GetStart().y, t.GetEnd().x, t.GetEnd().y; n = int(mm(t.GetLength()) // 2)   # numbers, not live references
        pts = [pcbnew.VECTOR2I(ax + (ex - ax) * i // n, ay + (ey - ay) * i // n) for i in range(n)] + [pcbnew.VECTOR2I(ex, ey)]
        t.SetEnd(pts[1])
        for i in range(1, n):
            c = pcbnew.PCB_TRACK(board); c.SetStart(pts[i]); c.SetEnd(pts[i + 1]); c.SetWidth(t.GetWidth()); c.SetLayer(t.GetLayer()); c.SetNetCode(t.GetNetCode()); board.Add(c)
    tracks = [t for t in board.GetTracks() if t.Type() == pcbnew.PCB_TRACE_T]
    thin = board.GetDesignSettings().m_TrackMinWidth
    necked = [mm(t.GetLength()) for t in tracks if t.GetWidth() < thin]      # the router leaves fine-pitch pins on a thinner track
    print("below the minimum width as routed: %d pieces, longest %.1f mm; brought up to the minimum, the rule check judges the result" % (len(necked), max(necked, default=0)))
    # The router leaves a whole connection thin when one end is a fine-pitch pin. Widen every thin segment of the
    # supply nets as far as KiCad's own rule check allows: start at the class width, step down where it collides.
    STEPS = (0.8, 0.5, 0.4, 0.3, 0.25, 0.2, 0.15)
    full = {t.m_Uuid.AsString(): pcbnew.ToMM(board.GetDesignSettings().m_NetSettings.GetEffectiveNetClass(t.GetNetname()).GetTrackWidth()) for t in tracks}
    level = {u: next(i for i, w in enumerate(STEPS) if w <= full[u] + 1e-6) for u in full if full[u] > 0.2}
    by_id = {t.m_Uuid.AsString(): t for t in tracks}
    start = {u: by_id[u].GetWidth() for u in level}
    report = os.path.join(HERE, "widen.json")
    for _ in range(20):
        for u, i in level.items():
            by_id[u].SetWidth(max(start[u], pcbnew.FromMM(STEPS[i])))
        pcbnew.ZONE_FILLER(board).Fill(board.Zones())
        pcbnew.SaveBoard(PCB, board)
        subprocess.run([os.path.join(os.path.dirname(sys.executable), "kicad-cli"), "pcb", "drc", "--severity-all", "--all-track-errors", "--format", "json", "-o", report, PCB], check=True, stdout=subprocess.DEVNULL)   # every collision of a track at once: with the first one only, a track between three obstacles needs 18 rounds
        hit = {i["uuid"] for v in json.load(open(report))["violations"] if v["type"] != "track_dangling" for i in v["items"]} & {u for u, i in level.items() if i < len(STEPS) - 1}
        if not hit:
            break
        for u in hit:
            level[u] += 1
    else:
        raise SystemExit("widening did not settle: " + ", ".join(sorted(by_id[u].GetNetname() for u in hit)))
    os.remove(report)
    per = {}
    for u in level:
        t = by_id[u]; n = per.setdefault(t.GetNetname(), [0.0, 0.0, 0.0]); w, l = mm(t.GetWidth()), mm(t.GetLength())
        n[0 if w < 0.3 else 1] += l; n[2] = max(n[2], l if w < 0.3 else 0)
    for name, (thin, wide, longest) in sorted(per.items()):
        print("%-28s below 0.3 mm: %5.1f mm (longest piece %.1f), 0.3 mm and wider: %6.1f mm" % (name, thin, longest, wide))
    vias = [t for t in board.GetTracks() if t.Type() == pcbnew.PCB_VIA_T]
    for v in vias:                                        # the router sometimes puts the wide classes' drill in the small via
        if v.GetWidth(pcbnew.F_Cu) - v.GetDrill() < pcbnew.FromMM(0.2):
            v.SetDrill(pcbnew.FromMM(0.25))
    for t in tracks:
        if t.GetWidth() < thin:
            t.SetWidth(thin)
    classes = {}
    for t in tracks:
        c = classes.setdefault(t.GetNetClassName(), {}); w = round(mm(t.GetWidth()), 2); c[w] = c.get(w, 0) + mm(t.GetLength())
    for name, c in sorted(classes.items()):
        print("class %-8s %s" % (name, ", ".join("%.2f mm wide: %.0f mm" % (w, l) for w, l in sorted(c.items()))))
    # every surface pad of a plane net must reach a via (or a through-hole pad) over a short track, not through a chain of thin ones
    worst = []
    for net in PLANES:
        key = lambda p, layer: (round(mm(p.x), 3), round(mm(p.y), 3), layer)
        edges, done = {}, {}
        for t in (t for t in tracks if t.GetNetname() == net):
            a, b = key(t.GetStart(), t.GetLayer()), key(t.GetEnd(), t.GetLayer())
            edges.setdefault(a, []).append((b, mm(t.GetLength()))); edges.setdefault(b, []).append((a, mm(t.GetLength())))
        front = [(0.0, key(v.GetPosition(), layer)) for v in vias if v.GetNetname() == net for layer in (pcbnew.F_Cu, pcbnew.B_Cu)]
        pads = [p for p in board.GetPads() if p.GetNetname() == net]
        front += [(0.0, k) for p in pads if p.HasHole() for k in edges if p.HitTest(pcbnew.VECTOR2I(pcbnew.FromMM(k[0]), pcbnew.FromMM(k[1])))]
        holed = [p for p in pads if not p.HasHole() and any(p.GetBoundingBox().Contains(v.GetPosition()) for v in vias if v.GetNetname() == net)]
        front += [(0.0, k) for p in holed for k in edges if k[2] == p.GetLayer() and p.HitTest(pcbnew.VECTOR2I(pcbnew.FromMM(k[0]), pcbnew.FromMM(k[1])))]      # a pin tied into its part's thermal pad, which has a via
        while front:                                      # shortest track length from any via to every track end
            front.sort(); d, k = front.pop(0)
            if k not in done:
                done[k] = d
                front += [(d + l, n) for n, l in edges.get(k, []) if n not in done]
        for p in (p for p in pads if not p.HasHole()):
            ends = [d for k, d in done.items() if k[2] == p.GetLayer() and p.HitTest(pcbnew.VECTOR2I(pcbnew.FromMM(k[0]), pcbnew.FromMM(k[1])))]
            twins = [q for q in p.GetParentFootprint().Pads() if q.GetNumber() == p.GetNumber()]      # a thermal pad drawn as several pads
            same = [q.GetBoundingBox() for q in twins]
            if any(q.HasHole() for q in twins) or any(bb.Contains(v.GetPosition()) for bb in same for v in vias if v.GetNetname() == net):
                ends.append(0.0)
            worst.append((min(ends) if ends else 1e9, net, p.GetParentFootprint().GetReference(), p.GetNumber()))
        print("%s: %d surface pads, %d vias" % (net, sum(1 for p in pads if not p.HasHole()), sum(1 for v in vias if v.GetNetname() == net)))
    worst.sort(reverse=True)
    print("longest track from a plane pad to its via: " + ", ".join("%s.%s %s %.1f mm" % (r, n, net, d) for d, net, r, n in worst[:8]))
    for t in [t for t in tracks if t.GetLength() == 0]:     # last: the track list cannot be read again after a removal
        board.Remove(t)
    pcbnew.SaveBoard(PCB, board)
    assert worst[0][0] <= MAX_TO_PLANE, "plane pads reach their via only over long thin tracks"
    print("OK routed: %d tracks, %d vias" % (len(tracks), len(vias)))
