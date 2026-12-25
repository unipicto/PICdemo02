"""Measure the copper of one board's high-current paths: for each source and load, the widest track that fits all
the way, the temperature rise that width gives at the path's worst-case current, and the vias the whole current must pass.

    check_supply.py [controller | linecard | standin]        (default: controller)
    check_supply.py controller --drop VNEG                   (self-check: without that net's rows it must fail)

What must be judged comes from the design, not from this file's memory. Every net the board's project file puts in a
class other than SIGNAL needs a row in the board's table or a reason in its `exempt`; a class pattern that matches no
net, and a project file with no such class at all, fail. The controller's current sources are in no class: they are
found on the board by their sense nets (I_<name>_S2) and judged too, each rail at the sum of its sources.

The net's copper on both outer layers (tracks, pads, vias, filled pours) is drawn on a 0.05 mm grid. For a width w the
drawing is shrunk by w/2; if source and load are still joined, copper at least w wide runs between them. Within
REACH of a source or load pad the width is not judged (a pin narrower than the track needs a neck there; less than
REACH where source and load are close, so that the two zones never meet and hide the copper between them), and a via
joins the layers wherever shrunk copper lies within REACH_VIA of it. A reading is not rounded up: on this grid it
can be one step under the copper, never over. An inner pour of the net is taken as a perfect joint
between the vias and holes that touch it: the pour itself is not measured, the outer copper up to it and its vias are.

Rise: IPC-2221 for outer layers, I = 0.048 x dT^0.44 x A^0.725 (A in square mil), on the measured width x COPPER.
A track on an inner layer fails: the formula for inner layers is another one.
A via is judged by the same formula on its barrel, pi x drill x PLATING: an estimate, the formula is made for tracks.
COPPER and PLATING are assumed; the boards' fabrication files do not state them. A via carries the whole current
when source and load are no longer joined without it; vias that share a current are not judged.

Current sources: at up to 150 mA heat is not what limits their tracks. From the sense resistor through the transistor
and the socket to the chip board's bond finger, every track of the three nets is counted in series (more than the
path itself; vias left out) and must stay under TRACK_OHM, the resistance controller/spice_check.py puts in series
with its load. The second table also gives the track that carries the load current between the sense resistor's pad
and the point where the feedback tap leaves it: that copper adds to the sense resistor, and may add TAP_PCT at most
(touchup.py lays each tap its own track). The last column is the same on the rail side: the voltage along the rail
between the reference resistor's pad and the sense resistor's pad with every source of the rail at full scale, an
offset that also moves with the other sources. It is held to TAP_PCT of full scale too, either way (touchup.py
gives each reference resistor its own track, and leads the rail past its pad where the rail passes through it).
Copper of one net that comes closer than BRIDGE without touching counts as joined, at the point that hurts most, for
the tap and for the reference: the rule check holds the gap between nets only, and a fabricator may close it.

Sense pins: an IC pin on either net of a sense resistor whose value is given in milliohms (the cooler driver's two)
must reach the resistor's pad on copper of its own, or copper that carries the load adds to the resistor. The pins
are found on the board by that value. With the resistor's pad taken away, the pin's copper has to be an island: no
other pad on it, and no other copper of the net, pours included, closer than BRIDGE. Within BRIDGE of the resistor's
pad nothing is judged: there copper counts as the pad. Every run also tries the row on each pin that passes: a track
from the pin to another pad of the net, a loose stub beside the pin's track and a pour over it, each put on the board
in memory only and one at a time, must each be found by name, and the row must read clean again without them.

Prints the tables; exits 1 if a supply-class net has no row, if a path is below its width, if its track or one of
those vias warms by more than RISE, if a source's tracks come to more than TRACK_OHM, if its tap or its rail adds more
than TAP_PCT, or if a sense pin's copper is not its own.
"""
import collections
import fnmatch
import functools
import glob
import heapq
import json
import math
import os
import re
import sys

import numpy as np
import pcbnew

G, REACH, REACH_VIA = 0.05, 1.5, 0.6
COPPER, PLATING, RISE = 35, 18, 20                        # outer copper and hole plating in um (assumed), allowed rise in K
WIDTHS = (0.15, 0.2, 0.3, 0.4, 0.5, 0.6, 0.8)
SIGNAL = ("Default", "Fast")                              # classes that are not supplies: ordinary tracks, the 10 Gb/s lines
RHO = 0.0172                                              # copper, 1.72e-8 ohm m: ohm = RHO x mm / (mm x um)
DAC_FULL_SCALE, MIRROR = 2.5, 4.99 / 10.0                 # as in circuit.py: full scale = 2.5 V x 0.499 / sense resistor
TRACK_OHM = 1.0                                           # allowed between a sense resistor and the chip; spice_check.py tests with it
TAP_PCT = 0.1                                             # most that copper shared with a load may add to a sense resistor, on the tap's side and on the rail's, %: its tolerance
BRIDGE = 0.15                                             # the board's gap rule, mm. The rule check holds it between nets only; copper of one net
                                                          # that comes closer without touching may leave the fabricator joined, and counts as joined
RAILS = {"VQA": "U3.10", "VQB": "U4.10", "VQC": "U5.10"}  # the current sources' rails: output pin of each regulator
# Per board: file; rows of net, source pad, load pads, required width (None: report only), worst-case current in A
# (None: not judged); nets in a supply class that need no row, each with its reason.
# A path to one pin of several is judged at the whole current: the stretch they share carries it.
BOARDS = {
    "controller": ("controller.kicad_pcb", [
        ("V5", "L1.2", ("U33.9", "U33.11", "U33.18", "U33.20", "U33.1"), 0.5, 1.0),   # cooler driver feed: 1.5 A at up to 3 V, from 5 V
        ("TEC_LX1", "L3.1", ("U33.19", "U33.21", "U33.23"), 0.8, 1.5),               # the cooler driver's limit (circuit.py)
        ("TEC_LX2", "L4.1", ("U33.6", "U33.8", "U33.10"), 0.8, 1.5),
        ("TEC_CS", "L3.2", ("R168.1",), 0.8, 1.5),
        ("TEC+", "R168.2", ("J6.1", "J6.2"), 0.5, 1.5),
        ("TEC-", "L4.2", ("J6.3", "J6.4"), 0.5, 1.5),
        # 12 V input, estimated: 5 V rail 1.0 A and 6.5 V rail 1.5 A (current sources at full scale 0.99 A, the rest about
        # 0.5 A) through 90 % converters, 16.5 W; line card 0.6 A, 7.2 W; at 10.8 V in. Not the 3 A the supply may deliver.
        ("VIN_RAW", "J1.1", ("D1.2",), 0.8, 2.2),
        ("V5_SW", "U1.2", ("L1.1",), 0.5, 1.0),               # the 5 V rail's current, through its coil
        ("V6_SW", "U2.2", ("L2.1",), 0.8, 1.5),               # the 6.5 V rail's
        ("+12V", "D1.1", ("U1.3", "U2.3"), None, 1.5),        # the two converters: 16.5 W at 10.8 V
        ("+12V", "D1.1", ("U8.8", "U31.4", "U32.4"), None, None),   # amplifiers and the negative rail's converter: tens of mA
        ("+12V", "D1.1", ("J15.1", "J15.2"), 0.5, 0.6),       # the line card: about 0.6 A
        ("V6", "L2.2", ("U3.1", "U4.1", "U5.1"), 0.5, 1.0),   # the regulators of the current sources: 0.99 A at full scale
        ("VNEG", "U8.5", ("U31.11", "U32.11"), None, 0.05),   # two amplifier parts and the photodiode bias: tens of mA
    ], {}),
    "linecard": ("../linecard/linecard.kicad_pcb", [      # linecard/circuit.py LOAD_3V3: module 1.2, retimer 0.17, driver 0.193, the rest 0.02 A
        ("+12V", "J1.1", ("U1.3",), 0.5, 0.6),            # 1.6 A at 3.3 V through the converter, from 10.8 V
        ("V3_SW", "U1.2", ("L1.1",), 0.8, 1.6),
        ("+3V3", "L1.2", ("L2.1", "L3.1"), 0.5, 1.6),     # to the module's two filters; judged at all of the rail
        ("+3V3", "L1.2", ("U2.1", "U2.2"), None, 0.2),    # the 2.5 V regulator
        ("+3V3", "L1.2", ("U4.15",), None, 0.17),         # the retimer
        ("VCC_T", "L2.2", ("J2.16",), 0.5, 1.2),          # the module's whole 1.2 A on either pin: its split is not stated
        ("VCC_R", "L3.2", ("J2.15",), 0.5, 1.2),
        ("+2V5", "U2.10", ("U5.11", "U5.14", "U5.15", "U5.27", "U5.30", "L4.2"), None, 0.2),
        ("DRV_FEED", "L4.1", ("FB1.2",), None, 0.2),      # the driver's output stage
    ], {"VCC_T_D": "damping branch: a capacitor in series, no steady current",
        "VCC_R_D": "damping branch: a capacitor in series, no steady current"}),
    "standin": ("../standin/standin.kicad_pcb", [         # the controller's limits and standin/limits.py
        ("TEC+", "J13.1", ("U1.2",), 0.5, 1.5),           # the controller's cooler driver limit; the stand-in's divider sets less
        ("TEC-", "J13.3", ("U1.1",), 0.5, 1.5),
        ("GAIN", "J4.6", ("R1.1",), None, 0.15),          # the GAIN source at full scale
        ("LD_A", "R1.2", ("U1.7",), None, 0.15),
        ("VEE", "J12.1", ("FB2.1", "Q1.3"), None, 0.25),  # VEE_MAX_MA
        ("VEE_RX", "FB2.2", ("U2.2", "U2.5"), None, 0.05),    # RX_CURRENT, 44 mA
        ("EA_BIAS", "Q1.2", ("L1.1",), None, 0.04),       # EA_CURRENT_MAX
        ("EA_FEED", "L1.2", ("FB1.2",), None, 0.04),
    ], {}),
}
HERE = os.path.dirname(os.path.abspath(__file__))
WHICH = sys.argv[1] if len(sys.argv) > 1 else "controller"
FILE, PATHS, EXEMPT = BOARDS[WHICH]
if "--drop" in sys.argv:
    PATHS[:] = [row for row in PATHS if row[0] != sys.argv[sys.argv.index("--drop") + 1]]
mm = pcbnew.ToMM
board = pcbnew.LoadBoard(os.path.join(HERE, FILE))
LAYERS = (pcbnew.F_Cu, pcbnew.B_Cu)
pad_of = {"%s.%s" % (p.GetParentFootprint().GetReference(), p.GetNumber()): p for p in board.GetPads()}
leaf = lambda net: net.split("/")[-1]                     # a net's name without its sheet
far = lambda k: k[:-1] + "12"[k[-1] == "1"]               # the other pad of a two-pad part
Source = collections.namedtuple("Source", "name amps ohm net sense fet tap drain socket rail")


def classed():
    """The nets the project file puts in a supply class: name -> class. Fails where that file names none."""
    with open(os.path.join(HERE, FILE[:-3] + "pro")) as f:
        patterns = [p for p in json.load(f)["net_settings"].get("netclass_patterns", []) if p["netclass"] not in SIGNAL]
    nets, out = {p.GetNetname() for p in board.GetPads()}, {}
    for p in patterns:
        hit = [n for n in nets if fnmatch.fnmatchcase(n, p["pattern"])]
        if not hit:
            sys.exit("%s: class %s is given to %s, which is no net of this board" % (WHICH, p["netclass"], p["pattern"]))
        out.update({leaf(n): p["netclass"] for n in hit})
    if not out:
        sys.exit("%s: its project file puts no net in a supply class, so nothing says which paths to judge" % WHICH)
    return out


def sources():
    """The current sources as the board has them, found by their sense nets I_<name>_S2. Pads: the sense resistor's
    and the transistor's on that net, the feedback tap, the transistor's drain and the socket on the output net."""
    out = []
    for net in sorted({p.GetNetname() for p in board.GetPads()}):
        m = re.fullmatch(r"I_(\w+)_S2", leaf(net))
        if not m:
            continue
        on = [k for k, p in pad_of.items() if p.GetNetname() == net]
        sense = next(k for k in on if k[0] == "R" and leaf(pad_of[far(k)].GetNetname()) in RAILS)
        ohm = float(re.match(r"[\d.]+", pad_of[sense].GetParentFootprint().GetValue()).group())
        fet = next(k for k in on if k[0] == "Q")
        load = [k for k, p in pad_of.items() if leaf(p.GetNetname()) == m.group(1)]
        out.append(Source(m.group(1), DAC_FULL_SCALE * MIRROR / ohm, ohm, net, sense, fet, next(k for k in on if k[0] == "R" and k != sense),
                          next(k for k in load if k.split(".")[0] == fet.split(".")[0]), next(k for k in load if k[0] == "J"),
                          leaf(pad_of[far(sense)].GetNetname())))
    return out


def sense_pins():
    """The pins that read a sense resistor given in milliohms, as the board has them: (pin, the resistor's pad) for
    every IC pin on either net of such a resistor."""
    return [(u, k) for k, p in sorted(pad_of.items()) if k[0] == "R" and re.match(r"[\d.]+m\b", p.GetParentFootprint().GetValue())
            for u, q in sorted(pad_of.items()) if u[0] == "U" and q.GetNetname() == p.GetNetname()]


def mesh(net, keys):
    """The net's tracks as a graph, along centre lines: node -> [(node, (mm, ohm, width))]; a node is (x, y, layer). A via
    joins the two outer layers at no length. Each pad in `keys` is a node that joins every track end and via lying
    on it, on the layers it has: a track that passes under a surface pad on the other side is not joined to it."""
    edges = collections.defaultdict(list)
    spot = lambda v, layer: (round(mm(v.x), 3), round(mm(v.y), 3), layer)
    for t in board.GetTracks():
        if t.GetNetname() != net:
            continue
        if t.Type() == pcbnew.PCB_VIA_T:
            a, b, hop = spot(t.GetPosition(), pcbnew.F_Cu), spot(t.GetPosition(), pcbnew.B_Cu), (0.0, 0.0, mm(t.GetWidth(pcbnew.F_Cu)))
        else:
            a, b, hop = spot(t.GetStart(), t.GetLayer()), spot(t.GetEnd(), t.GetLayer()), (mm(t.GetLength()), RHO * mm(t.GetLength()) / (mm(t.GetWidth()) * COPPER), mm(t.GetWidth()))
        edges[a].append((b, hop)); edges[b].append((a, hop))
    for k in keys:
        pad, box = pad_of[k], pad_of[k].GetBoundingBox()
        for n in [n for n in edges if not isinstance(n, str) and (pad.HasHole() or pad.IsOnLayer(n[2]))
                  and box.Contains(pcbnew.VECTOR2I(pcbnew.FromMM(n[0]), pcbnew.FromMM(n[1])))]:
            edges[k].append((n, (0.0, 0.0, 0.0))); edges[n].append((k, (0.0, 0.0, 0.0)))
    return edges


def route(edges, start, goal):
    """Shortest way from start to goal: [(node, hop to it)], or None where the tracks do not meet end to end."""
    best, back, heap, n = {start: 0.0}, {}, [(0.0, 0, start)], 0
    while heap:
        d, _, u = heapq.heappop(heap)
        if u == goal:
            way = []
            while u != start:
                way.append((u, back[u][1])); u = back[u][0]
            return way[::-1]
        for v, hop in edges[u] if d <= best[u] else ():
            if d + hop[0] < best.get(v, 1e9):
                best[v], back[v], n = d + hop[0], (u, hop), n + 1
                heapq.heappush(heap, (d + hop[0], n, v))


def pieces(way, at):
    """The hops of a way as copper: (x0, y0, x1, y1, layers, width). A via is a dot on both layers."""
    out = []
    for node, hop in way:
        if not isinstance(at, str) and not isinstance(node, str):
            out.append((at[0], at[1], node[0], node[1], {at[2], node[2]}, hop[2]))
        at = node
    return out


def boxed(k):
    """A pad as copper: its box, on the layers it has."""
    b = pad_of[k].GetBoundingBox()
    return mm(b.GetLeft()), mm(b.GetTop()), mm(b.GetRight()), mm(b.GetBottom()), {l for l in LAYERS if pad_of[k].HasHole() or pad_of[k].IsOnLayer(l)}, None


def close(x, y, layer, half, copper):
    """True where copper of this half width, centred here, comes closer than BRIDGE to one of these pieces."""
    for x0, y0, x1, y1, layers, width in copper:
        if layer not in layers:
            continue
        if width is None:
            d = math.hypot(max(x0 - x, 0, x - x1), max(y0 - y, 0, y - y1))
        else:
            vx, vy = x1 - x0, y1 - y0
            f = max(0, min(1, ((x - x0) * vx + (y - y0) * vy) / (vx * vx + vy * vy))) if vx or vy else 0
            d = math.hypot(x - x0 - f * vx, y - y0 - f * vy) - width / 2
        if d - half < BRIDGE - 1e-6:
            return True
    return False


def along(a, b, hop):
    """Points on a track from a to b, G apart, with the layer: (part of the way, x, y, layer). A via: its centre, on both layers."""
    n = max(1, int(hop[0] / G + 0.5))
    return [(i / n, a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n, l) for i in range(n + 1) for l in {a[2], b[2]}]


def reaches(copper, k):
    """True where one of these tracks comes closer than BRIDGE to this pad."""
    pad = [boxed(k)]
    return any(close(x, y, l, w / 2, pad) for x0, y0, x1, y1, ls, w in copper if w is not None for l in ls
               for _, x, y, _ in along((x0, y0, l), (x1, y1, l), (math.hypot(x1 - x0, y1 - y0),)))


def inside_loop(s):
    """Track that carries the load current between the sense resistor's pad and the point where the feedback tap
    leaves it: (mm, ohm). None where the tracks do not meet end to end. Where the tap's own copper comes closer than
    BRIDGE to the load's track further on, outside the pad, the two count as joined there: the furthest such point."""
    edges = mesh(s.net, (s.sense, s.fet, s.tap))
    current, sensed = route(edges, s.sense, s.fet), route(edges, s.sense, s.tap)
    if current is None or sensed is None:
        return None
    shared = []
    for a, b in zip(current, sensed):                     # only the common start counts
        if a[0] != b[0]:
            break
        shared.append(a[1])
    worst = (sum(h[0] for h in shared), sum(h[1] for h in shared))
    own = pieces(sensed[len(shared):], current[len(shared) - 1][0] if shared else s.sense) + [boxed(s.tap)]
    pad, at, run = boxed(s.sense), s.sense, (0.0, 0.0)
    for node, hop in current:
        if not isinstance(at, str) and not isinstance(node, str):
            for f, x, y, l in along(at, node, hop):
                if not (pad[0] <= x <= pad[2] and pad[1] <= y <= pad[3]) and close(x, y, l, hop[2] / 2, own):
                    worst = max(worst, (run[0] + f * hop[0], run[1] + f * hop[1]))
        at, run = node, (run[0] + hop[0], run[1] + hop[1])
    return max(worst, run) if reaches(own, s.fet) else worst


def rail_offset(s, all_sources):
    """Volts between the sense resistor's rail pad and the reference resistor's rail pad, with every source of the
    rail at full scale: the rail's copper between the two, times what flows in it. None where it cannot be traced.
    Where the reference's own copper (its pad, and the track to it in which no source's current flows) comes closer
    than BRIDGE to other copper of the rail, the two count as joined there: the point that moves the source most."""
    rail, mine = pad_of[far(s.sense)].GetNetname(), [x for x in all_sources if x.rail == s.rail]
    mirror = next(k for k, p in pad_of.items() if k[0] == "R" and leaf(p.GetNetname()) == "I_%s_MIR" % s.name)
    every = [k for k, p in pad_of.items() if p.GetNetname() == rail]
    edges = mesh(rail, every)                             # every pad of the rail joins the track ends on it
    if any(route(edges, RAILS[s.rail], k) is None for k in [far(mirror)] + [far(x.sense) for x in mine]):
        return None
    amps = collections.Counter()                          # current in each stretch: every source draws through its way from the regulator
    for x in mine:
        at = RAILS[s.rail]
        for node, hop in route(edges, at, far(x.sense)):
            amps[frozenset((at, node))] += x.amps
            at = node

    def volt(goal):
        at, v = RAILS[s.rail], 0.0
        for node, hop in route(edges, at, goal):
            v, at = v - amps[frozenset((at, node))] * hop[1], node
        return v
    worst, at_sense, way = volt(far(s.sense)) - volt(far(mirror)), volt(far(s.sense)), route(edges, RAILS[s.rail], far(mirror))
    nodes = [RAILS[s.rail]] + [n for n, _ in way]
    i = len(way)
    while i and not amps[frozenset(nodes[i - 1:i + 1])]:
        i -= 1
    own, mine_too, seen = pieces(way[i:], nodes[i]) + [boxed(far(mirror))], {frozenset(nodes[j:j + 2]) for j in range(i, len(way))}, set()
    for u in list(edges):
        for v, hop in edges[u]:
            key = frozenset((u, v))
            if isinstance(u, str) or isinstance(v, str) or key in seen or key in mine_too:
                continue
            seen.add(key)
            hits = [f for f, x, y, l in along(u, v, hop) if close(x, y, l, hop[2] / 2, own)]
            if hits and route(edges, RAILS[s.rail], u) is not None:       # shortcut: copper that hangs on the rail by a pour or a pad only is left out
                vu, vv = volt(u), volt(v)
                for f in (hits[0], hits[-1]):             # the volts run evenly along a track: the ends of the close stretch are the extremes
                    if abs(at_sense - (vu + (vv - vu) * f)) > abs(worst):
                        worst = at_sense - (vu + (vv - vu) * f)
    for k in every:
        if k != far(mirror) and reaches(own, k) and route(edges, RAILS[s.rail], k) is not None and abs(at_sense - volt(k)) > abs(worst):
            worst = at_sense - volt(k)
    return worst


def alone(pin, star):
    """A sense pin's copper up to the sense resistor's pad: (mm of track, what else it meets, its tracks). With that pad and the
    track ends on it taken away, the pin's copper must be an island: no other pad on it, and no other copper of the
    net, pours included, closer than BRIDGE. Within BRIDGE of the resistor's pad nothing is judged."""
    net = pad_of[pin].GetNetname()
    every = [k for k, p in pad_of.items() if p.GetNetname() == net]
    edges = mesh(net, every)
    ends = {n for n, _ in edges[star]}                    # track ends on the resistor's pad: the island stops there
    island, stack = {pin}, [pin]
    while stack:
        for v, _ in edges[stack.pop()]:
            if v != star and v not in ends and v not in island:
                island.add(v); stack.append(v)
    met = ["pad %s hangs on it" % k for k in sorted(k for k in island if isinstance(k, str) and k != pin)]
    if not any(v in ends for u in island for v, _ in edges[u]):
        met.append("no track from it reaches %s" % star)
    own, other, seen = [], [boxed(k) for k in every if k not in island and k != star], set()
    for u in list(edges):
        for v, hop in edges[u]:
            # a track with both ends on the resistor's pad is the pad
            if not (isinstance(u, str) or isinstance(v, str) or frozenset((u, v)) in seen or (u in ends and v in ends)):
                seen.add(frozenset((u, v)))
                if u in island or v in island:
                    own.append((u, v, hop))
                else:
                    other.append((u[0], u[1], v[0], v[1], {u[2], v[2]}, hop[2]))
    zones = [z for z in board.Zones() if z.GetNetname() == net and not z.GetIsRuleArea()]
    assert not any(z.IsOnLayer(l) for z in zones for l in (pcbnew.In1_Cu, pcbnew.In2_Cu)), leaf(net) + ": an inner pour on a sense pin's net, which is not judged here"
    pours = [(l, z.GetFilledPolysList(l)) for z in zones for l in LAYERS if z.IsOnLayer(l)]
    pad, mine, hits = boxed(star), boxed(pin), {}
    points = [(min(mine[0] + i * G, mine[2]), min(mine[1] + j * G, mine[3]), l, 0.0) for l in mine[4]
              for i in range(int((mine[2] - mine[0]) / G) + 2) for j in range(int((mine[3] - mine[1]) / G) + 2)]
    points += [(x, y, l, hop[2] / 2) for u, v, hop in own for _, x, y, l in along(u, v, hop)]
    for x, y, l, half in points:
        if l in pad[4] and math.hypot(max(pad[0] - x, 0, x - pad[2]), max(pad[1] - y, 0, y - pad[3])) - half < BRIDGE:
            continue                                      # at the resistor's pad: the meeting point asked for
        if close(x, y, l, half, other):
            hits.setdefault("a track, via or pad of the net", (x, y))
        if any(l == on and poly.Collide(pcbnew.VECTOR2I(pcbnew.FromMM(x), pcbnew.FromMM(y)), pcbnew.FromMM(half + BRIDGE)) for on, poly in pours):
            hits.setdefault("a pour of the net", (x, y))
    return sum(hop[0] for _, _, hop in own), met + ["%s closer than %g mm at (%.2f, %.2f)" % (what, BRIDGE, x, y) for what, (x, y) in sorted(hits.items())], own


def tried(pin, star, own):
    """Self-check of alone() on a pin that passes: three faults, put on the board in memory only and one at a time, must
    each be found by name, and the pin must read clean again once the fault is off. A track from the pin to another pad
    of the net; a loose stub of the net 0.1 mm beside the pin's track; a pour of the net over that track. Stub and pour
    sit at the middle of the piece of the pin's track that lies furthest from both pads: at the resistor's pad nothing
    is judged, and a stub at the pin's pad would lie on it and be the pin's copper."""
    net, layers = pad_of[pin].GetNet(), boxed(pin)[4]
    clear = lambda e: min(math.hypot(max(b[0] - (e[0][0] + e[1][0]) / 2, 0, (e[0][0] + e[1][0]) / 2 - b[2]), max(b[1] - (e[0][1] + e[1][1]) / 2, 0, (e[0][1] + e[1][1]) / 2 - b[3]))
                          for b in (boxed(star), boxed(pin)))
    u, v, hop = max((e for e in own if e[2][0]), key=clear)
    x, y, layer, dx, dy = (u[0] + v[0]) / 2, (u[1] + v[1]) / 2, u[2], (v[0] - u[0]) / hop[0], (v[1] - u[1]) / hop[0]
    assert clear((u, v)) - hop[2] / 2 > 0.5, pin + ": its track is too short for the self-check: every piece lies within 0.5 mm of a pad"
    at = lambda x, y: pcbnew.VECTOR2I(pcbnew.FromMM(x), pcbnew.FromMM(y))
    other = next(k for k, p in sorted(pad_of.items()) if p.GetNetname() == net.GetNetname() and k not in (pin, star) and (p.HasHole() or layers & set(boxed(k)[4])))

    def track(a, b, on):
        t = pcbnew.PCB_TRACK(board)
        t.SetStart(a); t.SetEnd(b); t.SetWidth(pcbnew.FromMM(0.15)); t.SetLayer(on); t.SetNet(net)
        return t
    sx, sy = x + dy * (hop[2] / 2 + 0.075 + 0.1), y - dx * (hop[2] / 2 + 0.075 + 0.1)      # the stub's centre line: 0.1 mm of gap to the pin's track
    pour = pcbnew.ZONE(board)
    pour.SetLayer(layer); pour.SetNet(net)
    pour.AddPolygon(pcbnew.VECTOR_VECTOR2I([at(x - 0.2, y - 0.2), at(x + 0.2, y - 0.2), at(x + 0.2, y + 0.2), at(x - 0.2, y + 0.2)]))
    pour.SetFilledPolysList(layer, pour.Outline())
    for item, said, only in ((track(pad_of[pin].GetPosition(), pad_of[other].GetPosition(), min(layers)), "pad %s hangs on it" % other, False),
                             (track(at(sx - dx * 0.25, sy - dy * 0.25), at(sx + dx * 0.25, sy + dy * 0.25), layer), "a track, via or pad of the net closer", True),
                             (pour, "a pour of the net closer", True)):
        board.Add(item)
        met = alone(pin, star)[1]
        board.Remove(item)
        assert any(m.startswith(said) for m in met) and (len(met) == 1 or not only), "%s: with '%s' put on its copper the sense-pin row reads %s" % (pin, said, met or "nothing")
        assert not alone(pin, star)[1], pin + ": the sense-pin row does not read clean again after its self-check"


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
    """The net's copper per outer layer on the grid, where the layers are joined: (x, y, drill; None at a pad's hole),
    and which of those joints touch an inner pour of the net."""
    net = next(n for n in {p.GetNetname() for p in board.GetPads()} if n.split("/")[-1] == short)
    tracks = [t for t in board.GetTracks() if t.GetNetname() == net]
    pads = [p for p in board.GetPads() if p.GetNetname() == net]
    zones = [z for z in board.Zones() if z.GetNetname() == net and not z.GetIsRuleArea()]
    assert all(t.Type() == pcbnew.PCB_VIA_T or t.GetLayer() in LAYERS for t in tracks), short + ": a track on an inner layer, where the rise formula here does not hold"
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
    inner = [z.GetFilledPolysList(l) for z in zones for l in (pcbnew.In1_Cu, pcbnew.In2_Cu) if z.IsOnLayer(l)]
    assert all(q.OutlineCount() == 1 for q in inner), short + ": an inner pour in more than one piece, which is not handled here"
    bus = {v for v in links if any(q.Collide(pcbnew.VECTOR2I(pcbnew.FromMM(v[0]), pcbnew.FromMM(v[1])), pcbnew.FromMM(0.3)) for q in inner)}
    return cu, links, ij, h, w, bus


@functools.lru_cache(None)
def shrunk(short, width):
    cu = draw(short)[0]                                   # a layer without this net stays empty
    return {l: shrink(cu[l], width / 2) if cu[l].any() else cu[l] for l in LAYERS}


def joined(short, source, loads, width, without=None):
    """The loads that copper at least this wide joins to the source. `without`: one via to leave out."""
    cu, links, ij, h, w, bus = draw(short)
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
    hops, poured = {}, False                              # joints taken; whether the inner pour was reached

    def land(x, y, layers):                               # go on in the shrunk copper near a joint
        vi, vj = ij(x, y)
        for o in layers:
            for a, b in zip(*np.nonzero(ok[o][vi - k:vi + k + 1, vj - k:vj + k + 1])):
                a, b = a + vi - k, b + vj - k
                if not seen[o][a, b]:
                    seen[o][a, b] = True; stack.append((o, a, b))

    while stack:
        l, i, j = stack.pop()
        for di in (-1, 0, 1):
            for dj in (-1, 0, 1):
                a, b = i + di, j + dj
                if 0 <= a < h and 0 <= b < w and ok[l][a, b] and not seen[l][a, b]:
                    seen[l][a, b] = True; stack.append((l, a, b))
        for x, y, drill in links:
            vi, vj = ij(x, y)
            if abs(vi - i) <= k and abs(vj - j) <= k and (x, y, l) not in hops:
                hops[(x, y, l)] = True
                land(x, y, [o for o in LAYERS if o != l])
                if (x, y, drill) in bus and not poured:   # the pour joins it to every other joint that touches the pour
                    poured = True
                    for v in [v for v in links if v in bus]:
                        land(v[0], v[1], LAYERS)
    out = []
    for name in loads:
        ls, i0, j0, i1, j1 = near(pad_of[name], reach)
        if any(seen[l][i0:i1 + 1, j0:j1 + 1].any() for l in ls):
            out.append(name)
    return out


need_row = classed()
SOURCES = sources()
assert SOURCES or WHICH != "controller", "no current source found on the controller: their sense nets are named I_<name>_S2"
PINS = sense_pins()
assert PINS or WHICH != "controller", "no sense pin found on the controller: the cooler's sense resistor has its value in milliohms"
for s in SOURCES:                                         # sense resistor to transistor, transistor to socket
    PATHS += [(leaf(s.net), s.sense, (s.fet,), None, s.amps), (s.name, s.drain, (s.socket,), None, s.amps)]
for rail in sorted({s.rail for s in SOURCES}):            # each rail to its sense resistors, at all its sources' full scale
    PATHS.append((rail, RAILS[rail], tuple(far(s.sense) for s in SOURCES if s.rail == rail), 0.5, sum(s.amps for s in SOURCES if s.rail == rail)))
missing, stale = sorted(set(need_row) - {row[0] for row in PATHS} - set(EXEMPT)), sorted(set(EXEMPT) - set(need_row))
if missing:
    sys.exit("%s: in a supply class and not judged: %s. Give each a row in BOARDS, or a reason in its exempt" % (WHICH, ", ".join("%s (%s)" % (n, need_row[n]) for n in missing)))
if stale:
    sys.exit("%s: exempt and in no supply class: %s" % (WHICH, ", ".join(stale)))

bad = []
print("| Net | From | To | Copper at least this wide all the way, mm | Worst-case current, A | Rise at that width, K | Vias that carry all of it |\n|---|---|---|---|---|---|---|")
for short, source, loads, need, amps in PATHS:
    width = {name: 0.0 for name in loads}
    for step in WIDTHS:
        hit = joined(short, source, loads, step)
        if not hit:
            break                                         # wider copper cannot join what narrower copper does not
        width.update({name: step for name in hit})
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
        print("| %s | %s | %s | %s | %s | %s | %s |" % (short, source, name, "%.2f" % wide if wide else "below 0.15 or not joined",
              "%.2f" % amps if amps else "-", "-" if warm is None else "%.0f" % warm,
              "-" if not amps else ", ".join("%d x %.2f mm drill, %.0f K" % v for v in hot) or "none"))
        if need and wide < need:
            bad.append("%s to %s: %.2f mm, needs %.1f" % (source, name, wide, need))
        elif amps and not wide:
            bad.append("%s to %s: carries %.2f A and is not joined" % (source, name, amps))
        if warm is not None and warm > RISE:
            bad.append("%s to %s: %.0f K at %.2f A in %.2f mm" % (source, name, warm, amps, wide))
        bad += ["%s to %s: via with %.2f mm drill, %.0f K at %.2f A" % (source, name, drill, k, amps) for _, drill, k in hot if k > RISE]

if SOURCES:
    with open(os.path.join(HERE, "spice_check.py")) as f:
        assert float(re.search(r"^TRACK_OHM = ([\d.]+)", f.read(), re.M).group(1)) == TRACK_OHM, "spice_check.py tests the sources with another track resistance"
    chip = pcbnew.LoadBoard(glob.glob(os.path.join(HERE, "..", "pcb", "picdemo*.kicad_pcb"))[0])
    ohms = lambda b, net: sum(RHO * mm(t.GetLength()) / (mm(t.GetWidth()) * COPPER) for t in b.GetTracks() if t.Type() == pcbnew.PCB_TRACE_T and leaf(t.GetNetname()) == net)
    print("\n| Source | Full scale, mA | Sense resistor, ohm | Tracks from there to the chip, ohm (at most %g) | Drop in them at full scale, mV | Load-carrying track inside the sense loop, mm | It adds to the sense resistor, %% (at most %g) | Rail between reference and sense resistor, %% of full scale (at most %g either way) |\n|---|---|---|---|---|---|---|---|" % (TRACK_OHM, TAP_PCT, TAP_PCT))
    for s in SOURCES:
        parts = ohms(board, leaf(s.net)), ohms(board, s.name), ohms(chip, s.name)
        assert all(parts), "%s: a stretch of its path has no track" % s.name
        loop, rail = inside_loop(s), rail_offset(s, SOURCES)
        print("| %s | %.0f | %g | %.2f | %.0f | %s | %s | %s |" % (s.name, s.amps * 1000, s.ohm, sum(parts), sum(parts) * s.amps * 1000,
              "not traced" if loop is None else "%.1f" % loop[0], "-" if loop is None else "%.2f" % (100 * loop[1] / s.ohm),
              "not traced" if rail is None else "%+.2f" % (100 * rail / (s.amps * s.ohm))))
        if loop is None or 100 * loop[1] / s.ohm > TAP_PCT:
            bad.append("%s: its feedback tap %s, at most %g %%" % (s.name, "cannot be traced" if loop is None else "shares copper with the load that adds %.2f %% to the sense resistor" % (100 * loop[1] / s.ohm), TAP_PCT))
        if rail is None or abs(100 * rail / (s.amps * s.ohm)) > TAP_PCT:
            bad.append("%s: the rail between its reference and its sense resistor %s, at most %g %% either way" % (s.name, "cannot be traced" if rail is None else "moves it by %+.2f %% of full scale" % (100 * rail / (s.amps * s.ohm)), TAP_PCT))
        if sum(parts) > TRACK_OHM:
            bad.append("%s: %.2f ohm of track between its sense resistor and the chip, at most %g" % (s.name, sum(parts), TRACK_OHM))
if PINS:
    print("\n| Sense pin | Net | Sense resistor's pad | Track on the pin's side of that pad, mm | What else that copper meets (nothing allowed closer than %g mm) |\n|---|---|---|---|---|" % BRIDGE)
    for pin, star in PINS:
        length, met, own = alone(pin, star)
        print("| %s | %s | %s | %.1f | %s |" % (pin, leaf(pad_of[pin].GetNetname()), star, length, "; ".join(met) or "nothing"))
        if met:
            bad.append("%s: its copper to %s is not its own: %s" % (pin, star, "; ".join(met)))
        else:
            tried(pin, star, own)                         # after the real row: the tables above are not touched by it
    print("Self-check of that row: on %d of %d pins a track to another pad, a loose stub and a pour, put on the pin's copper in memory, were each found"
          % (len(PINS) - len([b for b in bad if "is not its own" in b]), len(PINS)))
if bad:
    sys.exit("%s: supply paths too thin, too warm (limit %d K) or too long: " % (WHICH, RISE) + "; ".join(bad))
print("OK supply paths: %s, %d nets in a supply class, %d current sources, %d sense pins" % (WHICH, len(need_row), len(SOURCES), len(PINS)))
