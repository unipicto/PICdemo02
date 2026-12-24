"""Touch up a routed board where the autorouter cannot know better. Run by autoroute.py after relay.py, and by hand
on a committed board; running it again leaves what check_supply.py measures as it is (it may lay a stub of under
a millimetre at a pad anew).

    <KiCad>/bin/python controller/touchup.py [controller | linecard | standin]        (default: controller)

1. Taps (controller). A current source is as exact as the voltage across its sense resistor. The router joins a net
   wherever it is shortest, so the feedback tap left the load's track some way from the resistor, and the reference
   resistor hung on the rail some way from it: that copper adds to the sense resistor. Each of the two gets its own
   track to the sense resistor's pad, from its pad or from a joint of its old branch, and the rest of the old branch
   is cut. Where the tap finds no way, the load's track is laid anew instead. Nothing is cut unless a way is found.
   A via in the middle of the sense resistor's pad counts as the pad: the new track may end on it from the other side.
   The tap is tried first: it carries no current, and a load track laid anew is more resistance in the load's path.
   A tap that finds no way to the pad may join the load's track close to it, where that adds NEAR_PCT at most; where
   neither tap nor load finds a way, the tap joins the load's track as close to the pad as it gets.
   Where the rail passes through a reference resistor's pad on its way to other parts, the rail is first led past
   the pad, as wide as it was, within REACH of the pad. Left alone: what finds no way.
   A sense pin in `sense pins` is treated as a reference resistor is: its own track to the resistor's pad, and the
   net led past the pin's pad where it passes through it, as wide as `widen` asks if there is room.
2. Wider. Every track of the nets in `widen` that is thinner than asked is widened in place, as far as the rules allow.
3. Vias of the nets in `vias` are drilled larger, as far as the rules allow.
4. Pours (where `pour` is set). A stretch still thinner than asked gets a narrow copper pour, POUR to each side and
   above every other pour: narrow, so that it only widens the gap the track already cuts through a pour of another net.
   A sense pin's own track gets none: a pour would join it to the current's path again.
KiCad's rule check is the judge: a change it objects to is stepped back (in 1., the whole step is done again without
the job it objects to), and on a finding that is not from a change of this script the board file is put back as it was. check_supply.py measures what came out.
"""
import collections
import heapq
import json
import math
import os
import re
import subprocess
import sys
import tempfile

import numpy as np
import pcbnew

BOARDS = {   # file, widen {net: mm}, vias {net: drill mm}, pour, taps, sense pins ((net, resistor's pad, pin), ...)
    "controller": ("controller.kicad_pcb", {"TEC_CS": 0.8, "TEC_LX1": 0.8, "TEC_LX2": 0.8, "V6_SW": 0.8}, {"VIN_RAW": 0.6}, True, True, (("TEC_CS", "R168.1", "U33.16"), ("TEC+", "R168.2", "U33.15"))),
    # no pours on the line card: copper beside a 10 Gb/s line changes its impedance
    "linecard": ("../linecard/linecard.kicad_pcb", {"+2V5": 0.5}, {"V3_SW": 0.4}, False, False, ()),
    "standin": ("../standin/standin.kicad_pcb", {}, {"TEC+": 0.4, "TEC-": 0.4}, False, False, ()),
}
WIDTHS = (0.8, 0.6, 0.5, 0.4, 0.3, 0.25, 0.2)             # tried from the widest down
VIAS = ((1.0, 0.6), (0.8, 0.4), (0.7, 0.35), (0.6, 0.3))  # pad, drill: tried from the largest down
RAILS = {"VQA": "U3.10", "VQB": "U4.10", "VQC": "U5.10"}  # the current sources' rails and their regulator pins, as in check_supply.py
TAP, CLEAR, OWN, G, SLACK, VIA, DRILL, VIA_COST, LIMIT, POUR = 0.15, 0.15, 0.1, 0.05, 0.01, 0.5, 0.25, 80, 16000000, 0.4
NEAR_PCT, NEAR_COST, TINY = 0.05, 20000, 0.005            # a tap may join the load's track where that adds this much to the sense resistor, %; doing so costs as much as 100 mm of track; below TINY nothing is done
REACH = 12                                                # how far from a pad a bypass of the rail may go, mm
RHO, COPPER = 0.0172, 35                                  # as in check_supply.py: ohm = RHO x mm / (mm x um)
HERE = os.path.dirname(os.path.abspath(__file__))
WHICH = sys.argv[1] if len(sys.argv) > 1 else "controller"
FILE, WIDEN, DRILLS, POURS, TAPS, PINS = BOARDS[WHICH]
PCB = os.path.join(HERE, FILE)
CLI = os.path.join(os.path.dirname(sys.executable), "kicad-cli")
mm, FromMM = pcbnew.ToMM, pcbnew.FromMM
F, B = pcbnew.F_Cu, pcbnew.B_Cu
leaf = lambda n: n.split("/")[-1]
ref = lambda p: "%s.%s" % (p.GetParentFootprint().GetReference(), p.GetNumber())
uid = lambda t: t.m_Uuid.AsString()
before = open(PCB, "rb").read()


def save():
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    pcbnew.SaveBoard(PCB, board)


def findings():
    """Save the board and return what KiCad's rule check says about it."""
    save()
    handle, rpt = tempfile.mkstemp(suffix=".json")
    os.close(handle)
    subprocess.run([CLI, "pcb", "drc", "--severity-all", "--all-track-errors", "--schematic-parity", "--format", "json", "-o", rpt, PCB],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    d = json.load(open(rpt))
    os.remove(rpt)
    return d.get("violations", []) + d.get("unconnected_items", []) + d.get("schematic_parity", [])


def give_up(bad):
    open(PCB, "wb").write(before)
    sys.exit("touchup: the rule check finds what this script cannot undo; the board file is as it was:\n  "
             + "\n  ".join(sorted({v.get("type", "?") + ": " + " / ".join(i.get("description", "")[:70] for i in v.get("items", [])) for v in bad})[:8]))


board = pcbnew.LoadBoard(PCB)
old = [z for z in board.Zones() if z.GetZoneName() == "touch"]        # an earlier run's pours are laid anew
if old:
    for z in old:
        board.Remove(z)
    save()
    board = pcbnew.LoadBoard(PCB)                         # pcbnew's lists cannot be read again after a removal
report = []

# --- 1. taps ------------------------------------------------------------------------------------------------------
if TAPS:
    bb = board.GetBoardEdgesBoundingBox()
    X0, Y0 = mm(bb.GetLeft()) - 1, mm(bb.GetTop()) - 1
    W, H = int((mm(bb.GetWidth()) + 2) / G) + 1, int((mm(bb.GetHeight()) + 2) / G) + 1
    cell = lambda x, y: (int(round((y - Y0) / G)), int(round((x - X0) / G)))
    xy = lambda i: (X0 + (i % W) * G, Y0 + (i // W) * G)
    other = lambda p: next(q for q in p.GetParentFootprint().Pads() if q.GetNumber() != p.GetNumber())
    doomed = set()                                        # uuids of tracks to remove, all at once at the end
    owner, doing, barred = {}, [None], set()              # uuid of new copper -> the job that laid it; the job at work; jobs the rule check objected to
    live = lambda: [t for t in board.GetTracks() if uid(t) not in doomed]

    def stamp(a, x0, y0, x1, y1):
        a[max(0, int(math.floor((y0 - Y0) / G))):int(math.ceil((y1 - Y0) / G)) + 1, max(0, int(math.floor((x0 - X0) / G))):int(math.ceil((x1 - X0) / G)) + 1] = True

    def blocked(grow, free, net, through=(), own=True):
        """Per outer layer: cells where the centre of new copper, `grow` from centre to edge, would be too close to
        other copper. Copper of its own net is kept at OWN: no rule asks for it, but touching it is what must not happen.
        own=False leaves the net's own tracks and vias out; own, a width: those at least that wide, and its larger vias."""
        out = {F: np.zeros((H, W), bool), B: np.zeros((H, W), bool)}
        for t in live():
            if uid(t) in through:
                continue
            if own is not True and leaf(t.GetNetname()) == net and (own is False or (mm(t.GetWidth(F)) > VIA if t.Type() == pcbnew.PCB_VIA_T else mm(t.GetWidth()) >= own - 1e-6)):
                continue
            r = grow + (OWN if leaf(t.GetNetname()) == net else CLEAR + SLACK)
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
            if ref(p) in free:
                continue
            r, q = grow + (OWN if leaf(p.GetNetname()) == net else CLEAR + SLACK), p.GetBoundingBox()
            for l in out:
                if p.HasHole() or p.IsOnLayer(l):
                    stamp(out[l], mm(q.GetLeft()) - r, mm(q.GetTop()) - r, mm(q.GetRight()) + r, mm(q.GetBottom()) + r)
        for z in board.Zones():                           # the keep-out bands along the outline
            if z.GetIsRuleArea():
                q = z.GetBoundingBox()
                for l in out:
                    stamp(out[l], mm(q.GetLeft()) - grow, mm(q.GetTop()) - grow, mm(q.GetRight()) + grow, mm(q.GetBottom()) + grow)
        for a in out.values():                            # no step leaves the grid
            a[0, :] = a[-1, :] = a[:, 0] = a[:, -1] = True
        return out

    def search(starts, goals, ok, viaok, aim):
        """Cheapest path of (cell index, layer) from any start to any goal; goals: {goal: what ending there costs}."""
        far = (lambda i: 0) if aim is None else lambda i: 10 * max(abs(i % W - aim[1]), abs(i // W - aim[0])) + 4 * min(abs(i % W - aim[1]), abs(i // W - aim[0]))
        best, back, heap = {}, {}, []
        for s in starts:
            best[s] = 0
            heapq.heappush(heap, (far(s[0]), s))
        while heap and len(best) < LIMIT:
            f, s = heapq.heappop(heap)
            if s[0] < 0:                                  # an ending with its cost paid: the cheapest of all
                path = [(-1 - s[0], s[1])]
                while path[-1] in back:
                    path.append(back[path[-1]])
                return f, path[::-1]
            if s in goals:                                # a path ends at a goal, it does not go on through it
                heapq.heappush(heap, (best[s] + goals[s], (-1 - s[0], s[1])))
                continue
            i, l = s
            steps = [((i + d, l), c) for d, c in ((1, 10), (-1, 10), (W, 10), (-W, 10), (W + 1, 14), (W - 1, 14), (1 - W, 14), (-W - 1, 14)) if ok[l][i + d]]
            if viaok[i]:
                steps.append(((i, F + B - l), VIA_COST * 10))
            for j, c in steps:
                g = best[s] + c
                if g < best.get(j, 1 << 60):
                    best[j], back[j] = g, s
                    heapq.heappush(heap, (g + far(j[0]), j))
        return None

    def graph(net):
        """node -> [(node, track)]; a node is ("pad", reference) or (x, y, layer) in board units."""
        pads = [p for p in board.GetPads() if leaf(p.GetNetname()) == net]
        g = collections.defaultdict(list)

        def node(pt, layer):
            for p in pads:
                if (p.HasHole() or p.IsOnLayer(layer)) and p.GetBoundingBox().Contains(pt):
                    return ("pad", ref(p))
            return (pt.x, pt.y, layer)
        for t in live():
            if leaf(t.GetNetname()) != net:
                continue
            via = t.Type() == pcbnew.PCB_VIA_T
            a, b = (node(t.GetPosition(), F), node(t.GetPosition(), B)) if via else (node(t.GetStart(), t.GetLayer()), node(t.GetEnd(), t.GetLayer()))
            if a != b:
                g[a].append((b, t)); g[b].append((a, t))
        return g

    def way(g, a, b):
        """Shortest way from a to b: [(node reached, track used)]."""
        best, back, heap, k = {a: 0.0}, {}, [(0.0, 0, a)], 0
        while heap:
            d, _, n = heapq.heappop(heap)
            if n == b:
                out = []
                while n in back:
                    out.append((n, back[n][1])); n = back[n][0]
                return out[::-1]
            for m_, t in g[n]:
                length = 0.0 if t.Type() == pcbnew.PCB_VIA_T else mm(t.GetLength())
                if d + length < best.get(m_, 1e18):
                    best[m_], back[m_], k = d + length, (n, t), k + 1
                    heapq.heappush(heap, (best[m_], k, m_))
        sys.exit("touchup: %s is not joined to %s by track" % (a[1], b[1]))

    def shadow(path, half, maps, grow):
        """Blocks, in maps, where new copper, `grow` from centre to edge, would touch a planned path `half` wide."""
        for (i, l), (_, m_) in zip(path, path[1:] + path[-1:]):
            x, y = xy(i)
            for layer, h in ((l, half),) if l == m_ else ((F, VIA / 2), (B, VIA / 2)):       # a via where the layer changes
                stamp(maps[layer], x - h - grow - OWN, y - h - grow - OWN, x + h + grow + OWN, y + h + grow + OWN)

    def plan(net, star, move, near=(), around=None):
        """How to give `move` its own track to `star`: None, "own" where it has one, or what lay() needs.
        near: [(joint of the track that stays, % it adds to the sense resistor if the new track ends there)].
        around: the two tracks by which the net passes through `move` on its way to other parts; the net is led
        past the pad instead, as wide as they are."""
        g = graph(net)
        cut, nodes = [], [("pad", ref(move))]
        for n, t in way(g, ("pad", ref(move)), ("pad", ref(star))):       # from the moved pad up to the first junction or pad
            cut.append(t); nodes.append(n)
            if n[0] == "pad" or len(g[n]) != 2:
                break
        if around:
            cut, nodes = [t for _, t in around], nodes[:1]
        elif nodes[-1] == ("pad", ref(star)):
            return "own"
        uu = [uid(t) for t in cut]
        at = star.GetPosition()                           # a via of the net in the middle of the pad: the pad can be reached from the other side too
        through = {uid(t) for t in live() if t.Type() == pcbnew.PCB_VIA_T and leaf(t.GetNetname()) == net and (t.GetPosition().x, t.GetPosition().y) == (at.x, at.y)}
        smd = np.zeros((H, W), bool)                      # no via in any surface pad
        for p in board.GetPads():
            q = p.GetBoundingBox()
            stamp(smd, mm(q.GetLeft()), mm(q.GetTop()), mm(q.GetRight()), mm(q.GetBottom()))

        def thin(gone, rail=None):
            """The new track with the pieces `gone` taken away, clear of the planned bypass `rail`: (cost, path, take-off, start, end, %) or None."""
            doomed.update(gone)
            blk, vblk = blocked(TAP / 2, (ref(star), ref(move)), net, through), blocked(VIA / 2, (), net)
            other = blocked(TAP / 2, (ref(star), ref(move)), net, own=False) if near else None
            doomed.difference_update(gone)
            if rail:
                shadow(rail[0], rail[3] / 2, blk, TAP / 2)
                shadow(rail[0], rail[3] / 2, vblk, VIA / 2)
            ok = {l: ~blk[l] for l in (F, B)}
            viaok = (~(vblk[F] | vblk[B] | smd)).ravel().tolist()
            inner = []
            for p in (move, star):                        # inside its own two pads the new track may lie on anything
                l, q, a = (F if p.IsOnLayer(F) else B), p.GetBoundingBox(), np.zeros((H, W), bool)
                stamp(a, mm(q.GetLeft()) + TAP / 2, mm(q.GetTop()) + TAP / 2, mm(q.GetRight()) - TAP / 2, mm(q.GetBottom()) - TAP / 2)
                ok[l] |= a
                inner.append((l, a))
            tag = {(int(i), inner[0][0]): 0 for i in np.flatnonzero(inner[0][1].ravel())}
            for k, n in enumerate(nodes[1:-1], 1):        # a joint of the old branch may be the take-off
                cy, cx = cell(mm(n[0]), mm(n[1]))
                ok[n[2]][cy, cx] = True
                tag.setdefault((cy * W + cx, n[2]), k)
            goals, ending = {(int(i), inner[1][0]): 0 for i in np.flatnonzero(inner[1][1].ravel())}, {}
            if through:
                a, far = np.zeros((H, W), bool), F + B - inner[1][0]
                stamp(a, mm(at.x) - 0.3, mm(at.y) - 0.3, mm(at.x) + 0.3, mm(at.y) + 0.3)       # inside the via's own clearance
                ok[far] |= a
                goals.update({(int(i), far): 0 for i in np.flatnonzero(a.ravel())})
            for n, pct in near:                           # around a joint of the track that stays, as far as other nets allow
                a = np.zeros((H, W), bool)
                stamp(a, mm(n[0]) - 0.25, mm(n[1]) - 0.25, mm(n[0]) + 0.25, mm(n[1]) + 0.25)
                a &= ~other[n[2]]
                ok[n[2]] |= a
                for i in np.flatnonzero(a.ravel()):
                    if goals.get((int(i), n[2]), 1 << 60) > int(NEAR_COST * pct / NEAR_PCT):
                        goals[(int(i), n[2])], ending[(int(i), n[2])] = int(NEAR_COST * pct / NEAR_PCT), (pcbnew.VECTOR2I(n[0], n[1]), pct)
            okl = {l: ok[l].astype(np.uint8).ravel().tolist() for l in ok}
            found = search(list(tag), goals, okl, viaok, cell(mm(at.x), mm(at.y)))
            if not found:
                return None
            k = tag[found[1][0]]
            start = pcbnew.VECTOR2I(nodes[k][0], nodes[k][1]) if k else move.GetPosition()       # exact: the joint or the pad's centre
            return (found[0], found[1], k, start) + ending.get(found[1][-1], (at, 0.0))

        def bypass(avoid, w):
            """The net led past the pad, `w` wide, clear of the planned thin track `avoid`: (path, start, end, width, pieces to cut) or None.
            It may lie on the net's own wide copper, not on its thin tracks or its pads but `star`, and joins the net at joints of its wide tracks or in `star`."""
            was, c, me = min(mm(t.GetWidth()) for t in cut), move.GetPosition(), ("pad", ref(move))
            doomed.update(uu)
            wide, wvia = blocked(w / 2, (ref(star),), net, own=was), blocked(VIA / 2, (), net, own=was)
            doomed.difference_update(uu)
            shade, win = {F: np.zeros((H, W), bool), B: np.zeros((H, W), bool)}, np.zeros((H, W), bool)
            if avoid:
                shadow(avoid, TAP / 2, shade, w / 2)
                shadow(avoid, TAP / 2, wvia, VIA / 2)
            stamp(win, mm(c.x) - REACH, mm(c.y) - REACH, mm(c.x) + REACH, mm(c.y) + REACH)
            okw = {l: (~(wide[l] | shade[l]) & win).astype(np.uint8).ravel().tolist() for l in (F, B)}
            sides = []                                    # per side of the pad: {cell: (joint, what is cut if the bypass ends there)}
            for first, t in around:
                cuts, node, prev, reach = [uid(t)], first, me, {}
                while True:                               # along the net to its first junction or pad: cut up to where the bypass joins
                    reach[node] = list(cuts)
                    if node[0] == "pad" or len(g[node]) != 2:
                        break
                    nxt, x = next(e for e in g[node] if e[0] != prev)
                    cuts.append(uid(x)); prev, node = node, nxt
                seen, stack = {me} | set(reach), [node]   # beyond that, any joint will do
                while stack:
                    for m_, _ in g[stack.pop()]:
                        if m_ not in seen:
                            seen.add(m_); stack.append(m_); reach[m_] = cuts
                side = {}
                for n, cc in reach.items():
                    if n == ("pad", ref(star)):           # anywhere inside the pad
                        l, q, a = (F if star.IsOnLayer(F) else B), star.GetBoundingBox(), np.zeros((H, W), bool)
                        stamp(a, mm(q.GetLeft()) + w / 2 + G, mm(q.GetTop()) + w / 2 + G, mm(q.GetRight()) - w / 2 - G, mm(q.GetBottom()) - w / 2 - G)
                        for i in np.flatnonzero((a & win & ~shade[l]).ravel()):
                            side[(int(i), l)] = ((at.x, at.y, l), cc)
                            okw[l][int(i)] = 1
                    elif n[0] != "pad" and any(mm(x.GetWidth(F)) > VIA if x.Type() == pcbnew.PCB_VIA_T else mm(x.GetWidth()) >= was - 1e-6 for _, x in g[n]):
                        cy, cx = cell(mm(n[0]), mm(n[1]))
                        if win[cy, cx] and not shade[n[2]][cy, cx] and (w < was + 1e-6 or not wide[n[2]][cy, cx]):       # wider than it was: only where there is room
                            side[(cy * W + cx, n[2])] = (n, cc)
                            okw[n[2]][cy * W + cx] = 1
                sides.append(side)
            found = sides[0] and sides[1] and search(list(sides[0]), {k: 0 for k in sides[1]}, okw, (~(wvia[F] | wvia[B] | smd) & win).ravel().tolist(), None)
            if not found:
                return None
            (a, ca), (b, cb) = sides[0][found[1][0]], sides[1][found[1][-1]]
            return found[1], pcbnew.VECTOR2I(a[0], a[1]), pcbnew.VECTOR2I(b[0], b[1]), w, list(dict.fromkeys(ca + cb))

        t, by = thin(uu), None
        for w in sorted({mm(x.GetWidth()) for x in cut} | {WIDEN.get(net, 0)}, reverse=True) if around else ():
            if w + 1e-6 < min(mm(x.GetWidth()) for x in cut):
                break                                     # never thinner than it was
            by = t and bypass(t[1], w)                    # the thin track first and the net around it; failing that, the other way round
            if not by:
                by = bypass(None, w)
                t2 = by and thin(by[4], by)
                t, by = (t2, by) if t2 else (t, None)
            if by:
                break
        if not t or (around and not by):
            return None
        cost, path, k, start, end, pct = t
        return cost, path, (by[4] if by else uu[k:]), start, end, move.GetNetCode(), pct, by

    def lay(cost, path, cut, start, end, code, pct, by):
        doomed.update(cut)
        said = draw(path, start, end, code, TAP) + ", %d old pieces cut" % len(cut)
        if by:
            said += "; the net led past the pad on " + draw(by[0], by[1], by[2], code, by[3]) + ", %.2f mm wide" % by[3]
        return said + (", joins the load's track where that adds %.2f %%" % pct if pct else "")

    def draw(path, start, end, code, width):
        at = lambda i: pcbnew.VECTOR2I(FromMM(xy(i)[0]), FromMM(xy(i)[1]))
        runs, vias = [[start, at(path[0][0]), path[0][1], None]], 0      # from, to, layer, step between cells
        for a, b in zip(path, path[1:]):
            if a[1] != b[1]:
                v = pcbnew.PCB_VIA(board); v.SetPosition(at(a[0])); v.SetWidth(F, FromMM(VIA)); v.SetDrill(FromMM(DRILL))
                v.SetLayerPair(F, B); v.SetNetCode(code); board.Add(v); vias += 1; owner[uid(v)] = doing[0]
                runs.append([at(a[0]), at(a[0]), b[1], None])
            elif runs[-1][3] == b[0] - a[0]:
                runs[-1][1] = at(b[0])                    # straight on: one longer piece
            else:
                runs.append([runs[-1][1], at(b[0]), a[1], b[0] - a[0]])
        runs.append([runs[-1][1], end, path[-1][1], None])
        length = 0.0
        for p, q, l, _ in runs:
            if p != q:
                t = pcbnew.PCB_TRACK(board); t.SetStart(p); t.SetEnd(q); t.SetLayer(l); t.SetWidth(FromMM(width)); t.SetNetCode(code); board.Add(t); owner[uid(t)] = doing[0]
                length += mm(t.GetLength())
        return "new track %.1f mm, %d vias" % (length, vias)

    def apart(what, net, star, move, loads):
        """The pad `move` its own track to the pad `star`; where the net passes through `move` on its way to `loads`,
        the net is led past it first. Says what it did; True if `move` has its own track now."""
        g, me, carrying = graph(net), ("pad", ref(move)), 0
        for first, _ in g[me]:
            seen, stack, hit = {me, first}, [first], False
            while stack:
                n = stack.pop()
                hit |= n in loads
                for m_, _ in g[n]:
                    if m_ not in seen:
                        seen.add(m_); stack.append(m_)
            carrying += hit
        both = [e for e in g[me] if e[0][0] != "pad" and e[1].Type() != pcbnew.PCB_VIA_T]
        p = plan(net, star, move) if carrying < 2 else plan(net, star, move, around=both) if len(g[me]) == 2 and len(both) == 2 else None
        if not p:
            report.append("%s: %s, left as it is" % (what, "the net passes through its pad and finds no way past it" if carrying > 1 else "no way to the sense resistor's pad"))
        elif p != "own":
            report.append("%s: %s" % (what, lay(*p)))
        return bool(p)

    def job(label):
        """True if this job may run; the copper laid from here on is put down to it."""
        doing[0] = label
        if label in barred:
            report.append("%s: left as it is, the rule check objected to what was laid" % label)
        return label not in barred

    def tapped(name, net, sense, tap, fet):
        """The sense side of one source. True if its tap has its own track now, or shares NEAR_PCT at most."""
        # sense side. A tap carries no current; a load track laid anew is more resistance and more vias in the load's path.
        # So: the tap its own track to the pad, or to the load's track where that adds NEAR_PCT at most; else the load its
        # own track to the pad; else the tap to the load's track as close to the pad as it gets.
        g, star = graph(net), ("pad", ref(sense))
        load = way(g, star, ("pad", ref(fet)))            # from the pad outwards
        shared = {uid(t) for _, t in way(g, ("pad", ref(tap)), star)} & {uid(t) for _, t in load}
        r_sense = float(re.match(r"[\d.]+", sense.GetParentFootprint().GetValue()).group())
        joints, pct = [], 0.0
        for i, (n, t) in enumerate(load):                 # joints of the load's track before the one where the tap leaves it now
            pct += 100 * ohm(t) / r_sense
            if uid(t) in shared and i + 1 < len(load) and uid(load[i + 1][1]) in shared and n[0] != "pad":
                joints.append((n, pct))
        adds = 100 * sum(ohm(t) for _, t in load if uid(t) in shared) / r_sense
        p, what = "own", "tap"
        if adds > TINY:
            own = lambda p: None if p == "own" else p     # "own" here: the other one's track runs through this one's pad, so only the other can move
            p = own(plan(net, sense, tap, [j for j in joints if j[1] <= NEAR_PCT] if adds > NEAR_PCT else ()))
            if not p and adds > NEAR_PCT:
                p, what = own(plan(net, sense, fet)), "load"
            if not p and adds > NEAR_PCT:
                p, what = own(plan(net, sense, tap, joints)), "tap"
            if not p and adds <= NEAR_PCT:
                p = "own"                                 # joined within NEAR_PCT and no way to the pad itself
        if p and p != "own":
            report.append("%s %s: %s" % (name, what, lay(*p)))
        elif not p:
            report.append("%s tap: shares copper with the load that adds %.2f %% to the sense resistor, no way to less" % (name, adds))
        return p == "own" or bool(p) and p[6] <= NEAR_PCT

    ohm = lambda t: 0.0 if t.Type() == pcbnew.PCB_VIA_T else RHO * mm(t.GetLength()) / (mm(t.GetWidth()) * COPPER)
    while True:                                           # again without a job if the rule check objects to what it laid
        del report[:]
        doomed.clear(); owner.clear()
        pads, sources, done = collections.defaultdict(list), [], [0, 0]
        for p in board.GetPads():
            pads[leaf(p.GetNetname())].append(p)
        for net in sorted(pads):
            if not (net.startswith("I_") and net.endswith("_S2")):
                continue
            name = net[2:-3]
            rs = [p for p in pads[net] if p.GetParentFootprint().GetReference().startswith("R")]
            sense = next(p for p in rs if leaf(other(p).GetNetname()) in RAILS)
            tap = next(p for p in rs if ref(p) != ref(sense))
            fet = next(p for p in pads[net] if p.GetParentFootprint().GetReference().startswith("Q"))
            refr = other(next(p for p in pads["I_%s_MIR" % name] if p.GetParentFootprint().GetReference().startswith("R")))
            sources.append((name, net, sense, tap, fet, leaf(other(sense).GetNetname()), other(sense), refr))
        assert sources, "no current sources found"
        for name, net, sense, tap, fet, rail, sense1, refr in sources:
            done[0] += job("%s tap" % name) and tapped(name, net, sense, tap, fet)
            done[1] += job("%s reference" % name) and apart("%s reference" % name, rail, sense1, refr, {("pad", ref(s[6])) for s in sources if s[5] == rail} | {("pad", RAILS[rail])})
        by_ref = {ref(p): p for p in board.GetPads()}
        for net, star, pin in PINS:
            job("%s, sense pin %s" % (net, pin)) and apart("%s, sense pin %s" % (net, pin), net, by_ref[star], by_ref[pin], {("pad", ref(p)) for p in pads[net] if ref(p) != pin})
        report.append("taps: %d of %d on the sense side and %d of %d on the rail side have their own track (sense side: or share at most %.2f %%)" % (done[0], len(sources), done[1], len(sources), NEAR_PCT))
        for t in [t for t in board.GetTracks() if uid(t) in doomed]:
            board.Remove(t)
        bad = findings()
        if not bad:
            break
        blame = {owner[i["uuid"]] for v in bad for i in v.get("items", []) if i.get("uuid") in owner}
        if not blame or [v for v in bad if not any(i.get("uuid") in owner for i in v.get("items", []))]:
            give_up(bad)
        barred |= blame
        open(PCB, "wb").write(before)
        board = pcbnew.LoadBoard(PCB)
    board = pcbnew.LoadBoard(PCB)

# --- 2. wider tracks, 3. larger vias: each as far as the rule check allows -----------------------------------------
pins_own = lambda t: mm(t.GetWidth()) < TAP + 1e-6 and leaf(t.GetNetname()) in [p[0] for p in PINS]      # a sense pin's own track stays thin and bare
todo = {}                                                 # uuid -> [object, sizes still to try, size it had]
for t in board.GetTracks():
    net = leaf(t.GetNetname())
    if t.Type() == pcbnew.PCB_VIA_T and net in DRILLS:
        steps = [s for s in VIAS if mm(t.GetDrill()) + 1e-6 < s[1] <= DRILLS[net] + 1e-6]
        if steps:
            todo[uid(t)] = [t, steps, (mm(t.GetWidth(F)), mm(t.GetDrill()))]
    elif t.Type() == pcbnew.PCB_TRACE_T and net in WIDEN and not pins_own(t):
        steps = [w for w in WIDTHS if mm(t.GetWidth()) + 1e-6 < w <= WIDEN[net] + 1e-6]
        if steps:
            todo[uid(t)] = [t, steps, mm(t.GetWidth())]


def apply(entry):
    t, steps, was = entry
    size = steps[0] if steps else was
    if t.Type() == pcbnew.PCB_VIA_T:
        for l in (F, pcbnew.In1_Cu, pcbnew.In2_Cu, B):
            t.SetWidth(l, FromMM(size[0]))
        t.SetDrill(FromMM(size[1]))
    else:
        t.SetWidth(FromMM(size))


for e in todo.values():
    apply(e)
for attempt in range(60):
    bad = findings()
    back = {i["uuid"] for v in bad for i in v.get("items", []) if i.get("uuid") in todo and todo[i["uuid"]][1]}
    if not bad:
        break
    if not back or [v for v in bad if not any(i.get("uuid") in back for i in v.get("items", []))]:
        give_up(bad)
    for u in back:
        todo[u][1].pop(0); apply(todo[u])
else:
    give_up(bad)
kept = collections.Counter()
for t, steps, was in todo.values():
    now, via = (steps[0] if steps else was), t.Type() == pcbnew.PCB_VIA_T
    if now != was:
        kept[(leaf(t.GetNetname()), "via drill %.2f -> %.2f mm" % (was[1], now[1]) if via else "%.2f -> %.2f mm" % (was, now), via)] += 1 if via else mm(t.GetLength())
report += ["%s %s: %s" % (k[0], k[1], "%d" % v if k[2] else "%.1f mm of track" % v) for k, v in sorted(kept.items())]

# --- 4. pours over what is still thin ------------------------------------------------------------------------------
if POURS:
    boxes = []                                            # [net code, layer, box]: one narrow pour per piece of track
    for t in board.GetTracks():
        if t.Type() == pcbnew.PCB_TRACE_T and leaf(t.GetNetname()) in WIDEN and mm(t.GetWidth()) < WIDEN[leaf(t.GetNetname())] - 1e-6 and not pins_own(t):
            q = t.GetBoundingBox()
            q.Inflate(FromMM(POUR))
            boxes.append([t.GetNetCode(), t.GetLayer(), q])
    top = max([z.GetAssignedPriority() for z in board.Zones()] + [0])
    for n, (code, layer, q) in enumerate(boxes):
        z = pcbnew.ZONE(board); z.SetLayer(layer); z.SetNetCode(code); z.SetZoneName("touch")
        z.Outline().NewOutline()
        for x, y in ((q.GetLeft(), q.GetTop()), (q.GetRight(), q.GetTop()), (q.GetRight(), q.GetBottom()), (q.GetLeft(), q.GetBottom())):
            z.Outline().Append(x, y)
        z.SetPadConnection(pcbnew.ZONE_CONNECTION_FULL); z.SetLocalClearance(FromMM(CLEAR)); z.SetMinThickness(FromMM(0.15))
        z.SetAssignedPriority(top + 1 + n); z.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS); board.Add(z)
    laid = len(boxes)
    for attempt in range(laid + 1):                       # a pour the rule check objects to adds nothing: drop it
        bad = findings()
        mine = {uid(z) for z in board.Zones() if z.GetZoneName() == "touch"}
        drop = {i["uuid"] for v in bad for i in v.get("items", []) if i.get("uuid") in mine}
        if not bad:
            break
        if not drop:
            give_up(bad)
        for z in [z for z in board.Zones() if uid(z) in drop]:
            board.Remove(z)
        laid -= len(drop)
        save()
        board = pcbnew.LoadBoard(PCB)
    report.append("%d copper pours over stretches still thin" % laid)

bad = findings()
if bad:
    give_up(bad)
print("\n".join(report))
print("OK touched up: %s, rule check at zero" % WHICH)
