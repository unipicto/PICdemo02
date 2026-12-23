"""Re-lay the thin stretches of the high-current nets. Run by autoroute.py after its finish stage.

The autorouter keeps a connection at the width of the narrowest pin it starts from, and widening in place stops at
every tight spot. For each net in WIDE this takes every connected stretch of track that is still thin and
- searches a wide path between its ends on a 0.1 mm grid (0.05 mm was tried: slower and no better) through free
  space on either outer layer and replaces the stretch (a neck is allowed only within NECK_REACH of an end), or,
  where there is no such path,
- keeps the stretch; and in both cases lays a copper pour over the place, which KiCad fills as far as the
  clearances allow (measured: the pours do more than the re-laid tracks).
check_supply.py measures what came out; KiCad's rule check is the judge of the copper.
"""
import collections
import heapq
import math
import os
import sys

import numpy as np
import pcbnew

PCB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "controller.kicad_pcb")
WIDE = {"V5": 0.8, "TEC_LX1": 0.8, "TEC_LX2": 0.8, "+12V": 0.8, "VQA": 0.5}     # short net name -> track width, mm
THIN, NECK, NECK_REACH, CLEAR, G, SLACK = 0.5, 0.2, 1.5, 0.15, 0.1, 0.03      # THIN: below what check_supply.py asks of these nets
VIA, DRILL, VIA_COST, LIMIT, POUR = 0.8, 0.4, 60, 3000000, 1.5
mm = pcbnew.ToMM
board = pcbnew.LoadBoard(PCB)
F, B = pcbnew.F_Cu, pcbnew.B_Cu
assert not [z for z in board.Zones() if not z.GetIsRuleArea() and (z.IsOnLayer(F) or z.IsOnLayer(B))], "outer-layer zones are not handled"
bb = board.GetBoardEdgesBoundingBox()
X0, Y0 = mm(bb.GetLeft()) - 1, mm(bb.GetTop()) - 1
W, H = int((mm(bb.GetWidth()) + 2) / G) + 1, int((mm(bb.GetHeight()) + 2) / G) + 1
cell = lambda x, y: (int(round((y - Y0) / G)), int(round((x - X0) / G)))


def stamp(a, x0, y0, x1, y1):
    a[max(0, int(math.floor((y0 - Y0) / G))):int(math.ceil((y1 - Y0) / G)) + 1, max(0, int(math.floor((x0 - X0) / G))):int(math.ceil((x1 - X0) / G)) + 1] = True


def blocked(net, grow):
    """Per outer layer: cells where the centre of copper of this net, `grow` from centre to edge, would be too close."""
    out = {F: np.zeros((H, W), bool), B: np.zeros((H, W), bool)}
    r = grow + CLEAR + SLACK
    for t in board.GetTracks():
        if t.GetNetname() == net:
            continue
        if t.Type() == pcbnew.PCB_VIA_T:
            x, y, h = mm(t.GetPosition().x), mm(t.GetPosition().y), mm(t.GetWidth(F)) / 2 + r
            for l in out:
                stamp(out[l], x - h, y - h, x + h, y + h)
        elif t.GetLayer() in out:
            ax, ay, ex, ey, h = mm(t.GetStart().x), mm(t.GetStart().y), mm(t.GetEnd().x), mm(t.GetEnd().y), mm(t.GetWidth()) / 2 + r
            n = int(math.hypot(ex - ax, ey - ay) / G) + 1
            for i in range(n + 1):
                x, y = ax + (ex - ax) * i / n, ay + (ey - ay) * i / n
                stamp(out[t.GetLayer()], x - h, y - h, x + h, y + h)
    for p in board.GetPads():
        if p.GetNetname() == net and net:
            continue
        q = p.GetBoundingBox()
        for l in out:
            if p.HasHole() or p.IsOnLayer(l):
                stamp(out[l], mm(q.GetLeft()) - r, mm(q.GetTop()) - r, mm(q.GetRight()) + r, mm(q.GetBottom()) + r)
    for z in board.Zones():                               # the keep-out bands along the outline
        if z.GetIsRuleArea():
            q = z.GetBoundingBox()
            for l in out:
                stamp(out[l], mm(q.GetLeft()) - grow, mm(q.GetTop()) - grow, mm(q.GetRight()) + grow, mm(q.GetBottom()) + grow)
    return out


def search(starts, goals, ok, viaok, aim):
    """Cheapest path of (cell index, layer) from any start to any goal; ok[layer][i] is 0 closed, 1 wide, 2 neck only."""
    far = lambda i: 10 * max(abs(i % W - aim[1]), abs(i // W - aim[0])) + 4 * min(abs(i % W - aim[1]), abs(i // W - aim[0]))
    best, back, heap = {}, {}, []
    for s in starts:
        best[s] = 0
        heapq.heappush(heap, (far(s[0]), s))
    while heap and len(best) < LIMIT:
        _, s = heapq.heappop(heap)
        if s in goals:
            path = [s]
            while path[-1] in back:
                path.append(back[path[-1]])
            return path[::-1]
        i, l = s
        steps = [((i + d, l), c) for d, c in ((1, 10), (-1, 10), (W, 10), (-W, 10), (W + 1, 14), (W - 1, 14), (1 - W, 14), (-W - 1, 14)) if ok[l][i + d]]
        if viaok[i]:
            steps.append(((i, F + B - l), VIA_COST * 10))
        for j, c in steps:
            g = best[s] + c * (3 if ok[j[1]][j[0]] == 2 else 1)       # a neck costs three times its length
            if g < best.get(j, 1 << 60):
                best[j], back[j] = g, s
                heapq.heappush(heap, (g + far(j[0]), j))
    searched[0] = len(best)
    return None


searched = [0]
report, total, doomed, pours = [], 0, [], []
laid = set()                                              # (net, x, y) of the vias laid in this run
for net in sorted({p.GetNetname() for p in board.GetPads() if p.GetNetname().split("/")[-1] in WIDE}):
    width = WIDE[net.split("/")[-1]]
    mine = [t for t in board.GetTracks() if t.GetNetname() == net]
    thin = [t for t in mine if t.Type() == pcbnew.PCB_TRACE_T and mm(t.GetWidth()) < THIN]
    if not thin:
        continue
    wide_blk, neck_blk, via_blk = blocked(net, width / 2), blocked(net, NECK / 2), blocked(net, VIA / 2)
    smd = np.zeros((H, W), bool)                          # no via in any surface pad
    for p in board.GetPads():
        q = p.GetBoundingBox()
        stamp(smd, mm(q.GetLeft()), mm(q.GetTop()), mm(q.GetRight()), mm(q.GetBottom()))
    viaok = (~(via_blk[F] | via_blk[B] | smd)).ravel().tolist()
    key = lambda p, l: (p.x, p.y, l)
    ends = collections.defaultdict(list)
    for t in thin:
        ends[key(t.GetStart(), t.GetLayer())].append(t)
        ends[key(t.GetEnd(), t.GetLayer())].append(t)
    anchors = collections.defaultdict(list)               # where a stretch may end: (kind, object) at a node
    for t in mine:
        if t.Type() == pcbnew.PCB_VIA_T:
            for l in (F, B):
                anchors[key(t.GetPosition(), l)].append("via")
        elif mm(t.GetWidth()) >= THIN:
            anchors[key(t.GetStart(), t.GetLayer())].append("track")
            anchors[key(t.GetEnd(), t.GetLayer())].append("track")
    pads = [p for p in board.GetPads() if p.GetNetname() == net]
    seen = set()
    for first in thin:
        if id(first) in seen:
            continue
        stack, comp, nodes = [first], [], set()
        while stack:
            t = stack.pop()
            if id(t) in seen:
                continue
            seen.add(id(t)); comp.append(t)
            for k in (key(t.GetStart(), t.GetLayer()), key(t.GetEnd(), t.GetLayer())):
                nodes.add(k); stack += ends[k]
        length = sum(mm(t.GetLength()) for t in comp)
        terms, neckzone, lanes = [], np.zeros((H, W), bool), []      # terminal: (x mm, y mm, layers); lane: a pin's own way out
        for x, y, l in sorted(nodes):
            pad = next((p for p in pads if (p.HasHole() or p.IsOnLayer(l)) and p.HitTest(pcbnew.VECTOR2I(x, y))), None)
            if pad:
                q = pad.GetBoundingBox()
                if min(mm(q.GetWidth()), mm(q.GetHeight())) < width:
                    stamp(neckzone, mm(x) - NECK_REACH, mm(y) - NECK_REACH, mm(x) + NECK_REACH, mm(y) + NECK_REACH)
                    c, o = pad.GetPosition(), pad.GetParentFootprint().GetBoundingBox(False).GetCenter()
                    along_x = q.GetWidth() > q.GetHeight()
                    d = ((1 if c.x > o.x else -1), 0) if along_x else (0, (1 if c.y > o.y else -1))
                    lanes.append((l, mm(c.x), mm(c.y), d, max(mm(q.GetWidth()), mm(q.GetHeight())) / 2 + 0.6))
                terms.append((mm(x), mm(y), (F, B) if pad.HasHole() else (l,)))
            elif anchors[(x, y, l)]:
                terms.append((mm(x), mm(y), (F, B) if "via" in anchors[(x, y, l)] else (l,)))
        terms = sorted(set(terms))
        for x, y, _ in terms:                             # leaving a via or a junction in a tight spot needs a neck too
            stamp(neckzone, x - NECK_REACH, y - NECK_REACH, x + NECK_REACH, y + NECK_REACH)
        where = "%s %.1f mm at %.1f, %.1f" % (net.split("/")[-1], length, mm(comp[0].GetStart().x), mm(comp[0].GetStart().y))
        if len(terms) < 2 or length < 1:
            continue
        ok = {l: (np.where(~wide_blk[l], 1, np.where(~neck_blk[l] & neckzone, 2, 0))).astype(np.uint8) for l in (F, B)}
        for l, x, y, d, reach in lanes:                   # straight out of a fine-pitch pin, as the pin's own old track went
            for k in range(int(reach / G) + 1):
                cy, cx = cell(x + d[0] * k * G, y + d[1] * k * G)
                ok[l][cy, cx] = ok[l][cy, cx] or 2
        for x, y, ls in terms:                            # the end points themselves are always open
            cy, cx = cell(x, y)
            for l in ls:
                ok[l][cy, cx] = ok[l][cy, cx] or 2
        okl = {l: ok[l].ravel().tolist() for l in ok}
        tree, paths = {(cell(*terms[0][:2])[0] * W + cell(*terms[0][:2])[1], l) for l in terms[0][2]}, []
        for x, y, ls in terms[1:]:
            cy, cx = cell(x, y)
            path = search([(cy * W + cx, l) for l in ls], tree, okl, viaok, divmod(next(iter(tree))[0], W))
            if not path:
                where += " (%d cells searched)" % searched[0]
                break
            paths.append(((x, y), path)); tree |= set(path)
        else:
            new = []                                      # (x0, y0, x1, y1, layer, width) and (x, y) vias
            xy = lambda i: (X0 + (i % W) * G, Y0 + (i // W) * G)
            for (tx, ty), path in paths:
                new.append((tx, ty) + xy(path[0][0]) + (path[0][1], NECK))     # at most 0.07 mm long
                for a, b in zip(path, path[1:]):
                    if a[1] != b[1]:
                        new.append(xy(a[0]))
                        continue
                    w = NECK if 2 in (okl[a[1]][a[0]], okl[b[1]][b[0]]) else width
                    last = new[-1]
                    if len(last) == 6 and last[4:] == (a[1], w) and last[2:4] == xy(a[0]) and abs((last[2] - last[0]) * (xy(b[0])[1] - last[3]) - (last[3] - last[1]) * (xy(b[0])[0] - last[2])) < 1e-9:
                        new[-1] = last[:2] + xy(b[0]) + last[4:]
                    else:
                        new.append(xy(a[0]) + xy(b[0]) + (a[1], w))
            x, y, ls = terms[0]                           # stub from the first terminal to its grid cell
            new.append((x, y) + xy(cell(x, y)[0] * W + cell(x, y)[1]) + (ls[0], NECK))
            code = comp[0].GetNetCode()
            doomed += comp
            for s in new:
                if len(s) == 2:
                    if (code,) + s in laid:               # two re-laid stretches of one net meet here: one via, not two on one spot
                        continue
                    laid.add((code,) + s)
                    v = pcbnew.PCB_VIA(board); v.SetPosition(pcbnew.VECTOR2I(pcbnew.FromMM(s[0]), pcbnew.FromMM(s[1])))
                    v.SetWidth(F, pcbnew.FromMM(VIA)); v.SetDrill(pcbnew.FromMM(DRILL)); v.SetLayerPair(F, B); v.SetNetCode(code); board.Add(v)
                elif s[:2] != s[2:4]:
                    t = pcbnew.PCB_TRACK(board); t.SetStart(pcbnew.VECTOR2I(pcbnew.FromMM(s[0]), pcbnew.FromMM(s[1]))); t.SetEnd(pcbnew.VECTOR2I(pcbnew.FromMM(s[2]), pcbnew.FromMM(s[3])))
                    t.SetLayer(s[4]); t.SetWidth(pcbnew.FromMM(s[5])); t.SetNetCode(code); board.Add(t)
            total += length
        if len(paths) < len(terms) - 1:
            report.append(where)
        q = comp[0].GetBoundingBox()
        for t in comp:
            q.Merge(t.GetBoundingBox())
        q.Inflate(pcbnew.FromMM(POUR))
        z = pcbnew.ZONE(board); z.SetLayer(comp[0].GetLayer()); z.SetNetCode(comp[0].GetNetCode()); z.SetZoneName("relay")
        z.Outline().NewOutline()
        for x, y in ((q.GetLeft(), q.GetTop()), (q.GetRight(), q.GetTop()), (q.GetRight(), q.GetBottom()), (q.GetLeft(), q.GetBottom())):
            z.Outline().Append(x, y)
        z.SetPadConnection(pcbnew.ZONE_CONNECTION_FULL); z.SetLocalClearance(pcbnew.FromMM(CLEAR)); z.SetMinThickness(pcbnew.FromMM(0.15))
        z.SetAssignedPriority(1 + len(pours)); z.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS); pours.append(z)
for t in doomed:                                          # last: the track list cannot be read again after a removal
    board.Remove(t)
for z in pours:
    board.Add(z)
pcbnew.ZONE_FILLER(board).Fill(board.Zones())
pcbnew.SaveBoard(PCB, board)
print("re-laid %.0f mm of thin supply track as wide track; no wide path for %d stretches; %d copper pours" % (total, len(report), len(pours)))
