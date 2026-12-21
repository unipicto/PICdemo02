"""Measure the copper of the high-current paths: for each source and load, the widest track that fits all the way,
the temperature rise that width gives at the path's worst-case current, and the vias the whole current must pass.

The net's copper on both outer layers (tracks, pads, vias, filled pours) is drawn on a 0.05 mm grid. For a width w the
drawing is shrunk by w/2; if source and load are still joined, copper at least w wide runs between them. Within
REACH of a source or load pad the width is not judged (a pin narrower than the track needs a neck there; less than
REACH where source and load are close, so that the two zones never meet and hide the copper between them), and a via
joins the layers wherever shrunk copper lies within REACH_VIA of it.

Rise: IPC-2221 for outer layers, I = 0.048 x dT^0.44 x A^0.725 (A in square mil), on the measured width x COPPER.
A via is judged by the same formula on its barrel, pi x drill x PLATING: an estimate, the formula is made for tracks.
COPPER and PLATING are assumed; this board's fabrication files do not state them. A via carries the whole current
when source and load are no longer joined without it; vias that share a current are not judged.

Prints a table; exits 1 if a path is below its width, or if its track or one of those vias warms by more than RISE.
"""
import collections
import functools
import math
import os
import sys

import numpy as np
import pcbnew

G, REACH, REACH_VIA = 0.05, 1.5, 0.6
COPPER, PLATING, RISE = 35, 18, 20                        # outer copper and hole plating in um (assumed), allowed rise in K
WIDTHS = (0.15, 0.2, 0.3, 0.4, 0.5, 0.6, 0.8)
PATHS = [   # net, source pad, load pads, required width (None: report only), worst-case current in A (None: not judged)
    # A path to one pin of several is judged at the whole current: the stretch they share carries it.
    ("V5", "L1.2", ("U33.9", "U33.11", "U33.18", "U33.20", "U33.1"), 0.5, 1.0),   # cooler driver feed: 1.5 A at up to 3 V, from 5 V
    ("TEC_LX1", "L3.1", ("U33.19", "U33.21", "U33.23"), 0.5, 1.5),               # the cooler driver's limit (circuit.py)
    ("TEC_LX2", "L4.1", ("U33.6", "U33.8", "U33.10"), 0.5, 1.5),
    ("TEC_CS", "L3.2", ("R168.1",), 0.5, 1.5),
    ("TEC+", "R168.2", ("J6.1", "J6.2"), 0.5, 1.5),
    ("TEC-", "L4.2", ("J6.3", "J6.4"), 0.5, 1.5),
    # 12 V input, estimated: 5 V rail 1.0 A and 6.5 V rail 1.5 A (current sources at full scale 0.99 A, the rest about
    # 0.5 A) through 90 % converters, 16.5 W; line card 0.6 A, 7.2 W; at 10.8 V in. Not the 3 A the supply may deliver.
    ("VIN_RAW", "J1.1", ("D1.2",), 0.8, 2.2),
    ("V5_SW", "U1.2", ("L1.1",), 0.5, None),
    ("V6_SW", "U2.2", ("L2.1",), 0.5, None),
    ("+12V", "D1.1", ("U1.3", "U2.3"), None, 1.5),        # the two converters: 16.5 W at 10.8 V
    ("+12V", "D1.1", ("U8.8", "U31.4", "U32.4"), None, None),
    ("+12V", "D1.1", ("J15.1", "J15.2"), 0.5, 0.6),       # the line card: about 0.6 A
    ("V6", "L2.2", ("U3.1", "U4.1", "U5.1"), None, None),
    ("VQA", "U3.10", ("U20.8", "U21.8", "U22.8", "U23.8", "U24.8"), None, None),
]
mm = pcbnew.ToMM
board = pcbnew.LoadBoard(os.path.join(os.path.dirname(os.path.abspath(__file__)), "controller.kicad_pcb"))
LAYERS = (pcbnew.F_Cu, pcbnew.B_Cu)
pad_of = {"%s.%s" % (p.GetParentFootprint().GetReference(), p.GetNumber()): p for p in board.GetPads()}


def rise(amps, area):
    """Temperature rise in K of an outer-layer conductor with this cross-section in mm2 (IPC-2221)."""
    return (amps / (0.048 * (area / 0.00064516) ** 0.725)) ** (1 / 0.44)


assert 10 < rise(1.5, 0.5 * 0.035) < 12, "the rise formula is off: 1.5 A in 0.5 mm of 35 um copper is about 11 K"


def disc(r):
    k = int(math.ceil(r / G))
    y, x = np.ogrid[-k:k + 1, -k:k + 1]
    return (x * x + y * y) * G * G <= r * r + 1e-9


def shrink(a, r):
    """Cells whose whole disc of radius r is copper."""
    d, out = disc(r), np.ones_like(a)
    k = d.shape[0] // 2
    p = np.pad(a, k)
    for dy, dx in zip(*np.nonzero(d)):
        out &= p[dy:dy + a.shape[0], dx:dx + a.shape[1]]
    return out


@functools.lru_cache(None)
def draw(short):
    """The net's copper per outer layer on the grid, and where the layers are joined: (x, y, drill; None at a pad's hole)."""
    net = next(n for n in {p.GetNetname() for p in board.GetPads()} if n.split("/")[-1] == short)
    tracks = [t for t in board.GetTracks() if t.GetNetname() == net]
    pads = [p for p in board.GetPads() if p.GetNetname() == net]
    zones = [z for z in board.Zones() if z.GetNetname() == net and not z.GetIsRuleArea()]
    box = pads[0].GetBoundingBox()
    for o in tracks + pads + zones:
        box.Merge(o.GetBoundingBox())
    x0, y0 = mm(box.GetLeft()) - 1, mm(box.GetTop()) - 1
    w, h = int((mm(box.GetWidth()) + 2) / G) + 1, int((mm(box.GetHeight()) + 2) / G) + 1
    cu = {l: np.zeros((h, w), bool) for l in LAYERS}
    ij = lambda x, y: (int(round((y - y0) / G)), int(round((x - x0) / G)))

    def dot(l, x, y, r):
        d = disc(r); k = d.shape[0] // 2; i, j = ij(x, y)
        cu[l][i - k:i + k + 1, j - k:j + k + 1] |= d

    links = []
    for t in tracks:
        if t.Type() == pcbnew.PCB_VIA_T:
            x, y = mm(t.GetPosition().x), mm(t.GetPosition().y)
            for l in LAYERS:
                dot(l, x, y, mm(t.GetWidth(l)) / 2)
            links.append((x, y, mm(t.GetDrill())))
        elif t.GetLayer() in cu:
            ax, ay, ex, ey = mm(t.GetStart().x), mm(t.GetStart().y), mm(t.GetEnd().x), mm(t.GetEnd().y)
            n = int(math.hypot(ex - ax, ey - ay) / (G / 2)) + 1
            for i in range(n + 1):
                dot(t.GetLayer(), ax + (ex - ax) * i / n, ay + (ey - ay) * i / n, mm(t.GetWidth()) / 2)
    for p in pads:
        q = p.GetBoundingBox(); (i0, j0), (i1, j1) = ij(mm(q.GetLeft()), mm(q.GetTop())), ij(mm(q.GetRight()), mm(q.GetBottom()))
        for l in LAYERS:
            if p.HasHole() or p.IsOnLayer(l):
                cu[l][i0:i1 + 1, j0:j1 + 1] = True
        if p.HasHole():
            links.append((mm(p.GetPosition().x), mm(p.GetPosition().y), None))
    for z in zones:
        for l in LAYERS:
            if not z.IsOnLayer(l):
                continue
            poly = z.GetFilledPolysList(l); q = poly.BBox()
            (i0, j0), (i1, j1) = ij(mm(q.GetLeft()), mm(q.GetTop())), ij(mm(q.GetRight()), mm(q.GetBottom()))
            for i in range(max(i0, 0), min(i1, h - 1) + 1):
                for j in range(max(j0, 0), min(j1, w - 1) + 1):
                    if not cu[l][i, j] and poly.Contains(pcbnew.VECTOR2I(pcbnew.FromMM(x0 + j * G), pcbnew.FromMM(y0 + i * G))):
                        cu[l][i, j] = True
    return cu, links, ij, h, w


@functools.lru_cache(None)
def shrunk(short, width):
    return {l: shrink(draw(short)[0][l], width / 2 - G / 2) for l in LAYERS}       # half a cell of grace for the drawing


def joined(short, source, loads, width, without=None):
    """The loads that copper at least this wide joins to the source. `without`: one via to leave out."""
    cu, links, ij, h, w = draw(short)
    ok, links = shrunk(short, width), [v for v in links if v != without]

    def near(pad, reach):
        q = pad.GetBoundingBox(); (i0, j0), (i1, j1) = ij(mm(q.GetLeft()) - reach, mm(q.GetTop()) - reach), ij(mm(q.GetRight()) + reach, mm(q.GetBottom()) + reach)
        return [l for l in LAYERS if pad.HasHole() or pad.IsOnLayer(l)], max(i0, 0), max(j0, 0), i1, j1

    def gap(a, b):                                        # clear distance between two pads' boxes, mm
        p, q = a.GetBoundingBox(), b.GetBoundingBox()
        return math.hypot(mm(max(q.GetLeft() - p.GetRight(), p.GetLeft() - q.GetRight(), 0)), mm(max(q.GetTop() - p.GetBottom(), p.GetTop() - q.GetBottom(), 0)))

    reach = max(min(REACH, min(gap(pad_of[source], pad_of[name]) for name in loads) / 2 - G), 0)
    seen = {l: np.zeros((h, w), bool) for l in LAYERS}
    ls, i0, j0, i1, j1 = near(pad_of[source], reach)
    stack = [(l, i, j) for l in ls for i, j in zip(*np.nonzero(ok[l][i0:i1 + 1, j0:j1 + 1]))]
    stack = [(l, i + i0, j + j0) for l, i, j in stack]
    for s in stack:
        seen[s[0]][s[1], s[2]] = True
    k = int(REACH_VIA / G)
    hops = {}                                             # cell near a via -> cells near it on the other layer
    while stack:
        l, i, j = stack.pop()
        for di in (-1, 0, 1):
            for dj in (-1, 0, 1):
                a, b = i + di, j + dj
                if 0 <= a < h and 0 <= b < w and ok[l][a, b] and not seen[l][a, b]:
                    seen[l][a, b] = True; stack.append((l, a, b))
        for x, y, _ in links:
            vi, vj = ij(x, y)
            if abs(vi - i) <= k and abs(vj - j) <= k and (x, y, l) not in hops:
                hops[(x, y, l)] = True
                o = LAYERS[1 - LAYERS.index(l)]
                for a, b in zip(*np.nonzero(ok[o][vi - k:vi + k + 1, vj - k:vj + k + 1])):
                    a, b = a + vi - k, b + vj - k
                    if not seen[o][a, b]:
                        seen[o][a, b] = True; stack.append((o, a, b))
    out = []
    for name in loads:
        ls, i0, j0, i1, j1 = near(pad_of[name], reach)
        if any(seen[l][i0:i1 + 1, j0:j1 + 1].any() for l in ls):
            out.append(name)
    return out


bad = []
print("| Net | From | To | Copper at least this wide all the way, mm | Worst-case current, A | Rise at that width, K | Vias that carry all of it |\n|---|---|---|---|---|---|---|")
for short, source, loads, need, amps in PATHS:
    width = {name: 0.0 for name in loads}
    for step in WIDTHS:
        width.update({name: step for name in joined(short, source, loads, step)})
    must = {name: collections.Counter() for name in loads}
    for via in [v for v in draw(short)[1] if amps and v[2]]:
        left = joined(short, source, loads, WIDTHS[0], via)
        for name in loads:
            if width[name] and name not in left:
                must[name][via[2]] += 1
    for name in loads:
        wide = width[name]
        warm = rise(amps, wide * COPPER / 1000) if amps and wide else None
        hot = [(n, drill, rise(amps, math.pi * drill * PLATING / 1000)) for drill, n in sorted(must[name].items())]
        print("| %s | %s | %s | %s | %s | %s | %s |" % (short, source, name, "%.2f" % wide if wide else "below 0.15 or not joined on the outer layers",
              "%.1f" % amps if amps else "-", "-" if warm is None else "%.0f" % warm,
              "-" if not amps else ", ".join("%d x %.2f mm drill, %.0f K" % v for v in hot) or "none"))
        if need and wide < need:
            bad.append("%s to %s: %.2f mm, needs %.1f" % (source, name, wide, need))
        elif amps and not wide:
            bad.append("%s to %s: carries %.1f A and is not joined on the outer layers" % (source, name, amps))
        if warm is not None and warm > RISE:
            bad.append("%s to %s: %.0f K at %.1f A in %.2f mm" % (source, name, warm, amps, wide))
        bad += ["%s to %s: via with %.2f mm drill, %.0f K at %.1f A" % (source, name, drill, k, amps) for _, drill, k in hot if k > RISE]
if bad:
    sys.exit("supply paths too thin or too warm (limit %d K): " % RISE + "; ".join(bad))
print("OK supply paths")
