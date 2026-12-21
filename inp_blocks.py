"""Hands-on: an InP transceiver chip in Nazca with the bundled demo PDK (demofab).

Run:  python inp_blocks.py
      ->  inp_blocks.gds, written next to this file
View: klayout_app.exe -e inp_blocks.gds -l <demofab_klayout_colors.lyp>   (-e = editor mode)
demofab is a teaching PDK: the blocks are placeholders, not foundry IP.

Floorplan (um, origin = lower-left corner of the die):
  south edge   transmitter row: laser -> amplifier -> modulator; DC and RF pads on the south row
  north edge   second transmitter, mirrored and 1.4 mm further east; pads on the north row
  east facet   five optical ports on one pitch, served by one seven-lens array centred on the receive port
  north-west   receiver: AWG demultiplexer -> four photodiodes, pads on the west edge
"""
import os
import numpy as np
import nazca as nd
import nazca.demofab as demo
import connector_sim as con
import hashlib
import json
from scipy.optimize import brentq
import cpw_fieldsolve

HERE = os.path.dirname(os.path.abspath(__file__))
GDS = os.path.join(HERE, "inp_blocks.gds")

L, H = 6700, 2600                  # die size, including the cleave street
Y_NORTH = H - 100                  # demofab's frame is 100 wide inside the north edge; the south one lies below y = 0
X_FACET = L - 50                   # cleave line: demofab cleaves mid-street
Y_TX = 600                         # transmitter row; the second one is mirrored onto the north edge
TX2_SHIFT = 1400                   # second transmitter starts this far east, clear of the AWG
PAD_S, PAD_W = 185, 235            # centre line of the south / west pad rows
GSG_PITCH = 125                    # ground-signal-ground probe pitch for the RF pads
GROUND_WIDTH = 80                  # width of the RF grounds beside the modulator's pad
GROUND_REACH = 120                 # how far the grounds run past the start of the signal track
EPS_INP = 12.4                     # relative permittivity of InP at RF
assert cpw_fieldsolve.EPS == EPS_INP, "cpw_fieldsolve.EPS is set for another material: the feed would be solved for it"
RF_PAD, DC_PAD, RF_CLEAR = (80, 70), 130, 20   # demofab pad metal (x, y) / square; metal clearance
PORT_Y = [675 + con.PITCH * i for i in range(con.N_PORTS)]
Y_LOOP1, Y_LOOP2, Y_OUT, Y_IN, Y_OUT2 = PORT_Y   # con.PORTS: alignment loop (x2), transmit 1, receive, transmit 2
LENS_Y = [PORT_Y[0] + con.PITCH * i for i in range(con.N_LENSES)]   # the lens array has unused lenses north of the ports
X_AWG = 1400
X_RSOA = 5200                      # receive amplifier: its contact sits above a free slot of the south pad row
FAN = (215, 240, 270, 305)         # headings (deg) of the four AWG outputs after fan-out
DOC = "FiberIO"                    # documentation layer: off-chip parts, not on the mask

nets = []                          # (corner points from contact to pad centre, name)


def label(text, x, y, height=40):
    nd.text(text, height=height, layer="BBtext", align="lb").put(x, y)


def xy(pin):
    x, y, _ = pin.xya()
    return float(x), float(y)


def track(points, metal):
    """Metal track through corner points (right-angle turns only); returns its end."""
    r = metal.radius
    heading = [round(np.degrees(np.arctan2(b[1] - a[1], b[0] - a[0]))) for a, b in zip(points, points[1:])]
    for i, (a, b) in enumerate(zip(points, points[1:])):
        length = np.hypot(b[0] - a[0], b[1] - a[1]) - r * ((i > 0) + (i < len(heading) - 1))
        assert length >= 0, f"track corner too tight near {a}"
        if i == 0:
            end = metal.strt(length=length).put(a[0], a[1], heading[0])
        else:
            metal.bend(angle=(heading[i] - heading[i - 1] + 180) % 360 - 180).put()
            end = metal.strt(length=length).put()
    assert np.allclose(xy(end.pin["b0"]), points[-1], atol=1e-3), "track missed its pad"
    return points[-1]


def cpw_impedance(width, gap, ground=np.inf):
    """Coplanar line with grounds of finite width, on a thick substrate, thin metal,
    no backside metal. Conformal-mapping result for the three-strip line (Ghione and
    Naldi 1987; Simons, Coplanar Waveguide Circuits, ch. 4); ground=inf is the usual line."""
    a, b = width / 2, width / 2 + gap
    c = b + ground
    k = a / b * (1 if np.isinf(c) else np.sqrt((c * c - b * b) / (c * c - a * a)))
    agm = lambda x, y: x if abs(x - y) < 1e-12 else agm((x + y) / 2, np.sqrt(x * y))
    return 30 * np.pi / np.sqrt((EPS_INP + 1) / 2) * agm(1, np.sqrt(1 - k * k)) / agm(1, k)  # = K(k')/K(k)


CHIP_THICKNESS, METAL_THICKNESS = 350.0, 1.0   # um, assumed: demofab gives neither. Chip in air, no metal carrier.


# Solver results are kept between builds; a change to the solver's code discards them,
# and the file keeps the results of the last KEEP_DESIGNS different designs built.
KEEP_DESIGNS = 5
CACHE = os.path.join(HERE, "cpw_cache.json")
with open(cpw_fieldsolve.__file__, "rb") as f:
    SOLVER_ID = hashlib.sha1(f.read()).hexdigest()
try:
    with open(CACHE) as f:
        solved = json.load(f)
    solved, designs = (solved["values"], solved.get("designs", [])) if solved["solver"] == SOLVER_ID else ({}, [])
except (OSError, ValueError, KeyError):
    solved, designs = {}, []
used = set()   # keys this build asked for: together they identify this design


def feed_impedance(width, gap, ground):
    """Field-solver impedance of one cross-section, with the real metal and chip thickness."""
    key = repr((float(width), float(gap), float(ground), CHIP_THICKNESS, METAL_THICKNESS))
    used.add(key)
    if key not in solved:
        solved[key] = float(cpw_fieldsolve.impedance(width, gap, ground, substrate=CHIP_THICKNESS, metal=METAL_THICKNESS)[0])
    return solved[key]


def cpw_gap(width, ground=None, outer=None, z0=50.0):
    """Gap that gives z0 for this signal width, for a ground of fixed width or one
    that runs out to a fixed outer edge (measured from the centre line)."""
    wide = (lambda gap: ground) if outer is None else (lambda gap: outer - width / 2 - gap)
    top = 3 * width if outer is None else min(3 * width, outer - width / 2 - 5)
    return brentq(lambda gap: feed_impedance(width, gap, wide(gap)) - z0, width / 20, top, xtol=1e-3)


# 50 ohm gaps for the RF feed, each from the field solver with the ground width actually drawn there.
W_RF = demo.metalrf.width
GAP_BLOCK = cpw_gap(DC_PAD, GROUND_WIDTH)                  # beside the modulator's own pad
X_GROUND = DC_PAD / 2 + GAP_BLOCK + GROUND_WIDTH           # outer ground edge there, from the centre line
GAP_TRACK = cpw_gap(W_RF, outer=X_GROUND)                  # the track's ground runs out to X_GROUND
# Probe pads: pitch and pad fix signal width and gap, so the ground pads' width is solved instead.
GAP_PAD = GSG_PITCH - RF_PAD[0]
GROUND_PAD = brentq(lambda ground: feed_impedance(RF_PAD[0], GAP_PAD, ground) - 50, RF_PAD[0] / 2, 500, xtol=1e-3)
# Taper from probe pad to track: the signal narrows in a straight line and the grounds'
# inner edge is curved, each cross-section solved for 50 ohm with the ground width there.
X_PAD_GROUND = GSG_PITCH - RF_PAD[0] / 2 + GROUND_PAD      # outer ground edge at the pads and the taper
TAPER = []                                                 # (fraction along, signal width, gap)
for t in np.linspace(0, 1, 13):
    width = RF_PAD[0] + (W_RF - RF_PAD[0]) * t
    TAPER.append((t, width, cpw_gap(width, outer=X_PAD_GROUND)))


def facet_port(y):
    """Edge coupler on the east facet; returns its deep-waveguide pin, facing west."""
    io = demo.io().put("a0", L, y, 180)
    return demo.s2d().put(io.pin["b0"]).pin["b0"]


def transmitter(x_shift, y_row, port_y, mirrored=False, tag=""):
    """Laser -> amplifier -> modulator on one facet port, and its nets (pad names end in tag).
    mirrored: flipped top to bottom, so its contacts and pads face the north edge."""
    up = -1 if mirrored else 1                   # +1: this channel's pads are on the south row
    pad_y = PAD_S if up > 0 else Y_NORTH - PAD_S
    # The laser emits through its short mirror, pin a0, so it is placed by that pin
    # facing east; this also turns its contacts to the pad row.
    laser = demo.dbr_laser().put("a0", 2070 + x_shift, y_row, 180, flip=mirrored)
    demo.shallow.strt(length=100).put(laser.pin["a0"])
    soa = demo.soa_sh(length=300).put(flip=not mirrored)
    demo.shallow.strt(length=100).put()
    demo.s2d().put()
    demo.deep.strt(length=50).put()
    # The modulator has two 2x2 MMI couplers and its own four bond pads.
    mzi = demo.mzi(length=1000).put(flip=mirrored)
    port = facet_port(port_y)
    out = demo.deep.sbend_p2p(mzi.pin["b0"], port).put()
    assert np.allclose(xy(out.pin["b0"]), xy(port), atol=1e-3), "transmitter output misses its facet port"
    demo.deep.sbend(offset=-150 * up).put(mzi.pin["b1"])
    monitor = demo.pd().put()                    # second modulator output -> monitor
    # demofab has no termination block: the spare input ends in a photodiode used as
    # an absorber, bonded out so it can be grounded or read as a reflection monitor.
    demo.deep.sbend(offset=150 * up).put(mzi.pin["a1"])
    absorber = demo.pd().put()
    for pin, name in [(laser.pin[f"c{i}"], n) for i, n in enumerate(("DBRf", "GAIN", "PHASE", "DBRr"))] + [(soa.pin["c0"], "SOA")]:
        x, y = xy(pin)
        nets.append(([(x, y), (x, pad_y)], name + tag))            # straight to the pad row
    x, y = xy(absorber.pin["c0"])
    nets.append(([(x, y), (x, pad_y)], "TERM" + tag))
    x, y = xy(monitor.pin["c0"])
    nets.append(([(x, y), (x + 150, y), (x + 150, pad_y)], "MON" + tag))
    # Modulator, single drive: the arm nearer the pad row is the RF arm. Its two contacts
    # run straight to RF pads, RF in at the west end and RF out at the east end for an
    # off-chip 50 ohm load. The other arm is the DC bias arm; its pads are boxed in by
    # waveguides on three sides, so their tracks run west through the corridor beside the
    # laser, then to the pad row past the laser's end.
    (x0, y0), (x1, _) = xy(mzi.pin["c0"]), xy(mzi.pin["c1"])      # bias pads, west and east
    for pin, name in ((mzi.pin["d0"], "in"), (mzi.pin["d1"], "out")):
        x, y = xy(pin)
        nets.append(([(x, y - 40 * up), (x, pad_y)], f"RF{tag} {name}"))
    nets.append(([(x0, y_row + 100 * up), (400 + x_shift, y_row + 100 * up), (400 + x_shift, pad_y)], "MZT1" + tag))
    nets.append(([(x1, y0 + 20 * up), (x1, y_row + 285 * up), (x0 - 170, y_row + 285 * up), (x0 - 170, y_row + 160 * up),
                  (200 + x_shift, y_row + 160 * up), (200 + x_shift, pad_y)], "MZT2" + tag))   # loops over the MZT1 pad
    text_y = lambda d: y_row + up * d - (60 if mirrored else 0)   # labels are 60 high, anchored at their base
    label("laser", 865 + x_shift, text_y(-300), height=60)
    label("amplifier", xy(soa.pin["c0"])[0] - 350, text_y(-300), height=60)
    label("modulator", xy(mzi.pin["a0"])[0], text_y(330), height=60)


with nd.Cell("inp_transceiver") as chip:
    # demofab alternates angled and straight facet slots; at half the port pitch
    # every port lands on a straight one.
    demo.DesignArea(length=L, height=H, coatingL="NO", coatingR="AR", pitch=con.PITCH / 2).cell().put(0)

    # --- Two transmitters, each on its own facet port: the "RX in" waveguide runs between
    # them across the whole chip, so they cannot be combined without a waveguide crossing.
    transmitter(0, Y_TX, Y_OUT)
    transmitter(TX2_SHIFT, Y_NORTH - Y_TX, Y_OUT2, mirrored=True, tag="b")

    # --- Alignment loop: light sent into one port returns from its neighbour.
    demo.deep.strt(length=50).put(facet_port(Y_LOOP1))
    demo.deep.bend(angle=-180, radius=con.PITCH / 2).put()
    loop_end = demo.deep.strt(length=50).put()
    assert np.allclose(xy(loop_end.pin["b0"]), xy(facet_port(Y_LOOP2)), atol=1e-3)

    # --- Receiver: facet -> AWG -> four photodiodes facing the west pads.
    # A 300 um amplifier in the line lifts the signal above the electrical amplifier's noise;
    # the AWG behind it passes only 200 GHz of its spontaneous emission to each photodiode.
    rx = facet_port(Y_IN)
    demo.deep.strt(length=xy(rx)[0] - X_RSOA - 300).put(rx)
    demo.shallow.strt(length=100).put(demo.s2d().put("b0").pin["a0"])
    rsoa = demo.soa_sh(length=300).put()
    demo.shallow.strt(length=100).put()
    rx = demo.s2d().put().pin["b0"]
    x, y = xy(rsoa.pin["c0"])
    assert y < Y_IN, "receive amplifier's contact faces away from its pad row"
    # shortcut: this track crosses the "TX1 out" waveguide, the only metal over a waveguide on
    # the chip (the amplifier is enclosed by waveguides); check the foundry's rule for it.
    nets.append(([(x, y), (x, PAD_S)], "RSOA"))
    label("receive amplifier", x - 240, y + 110, height=60)
    demo.deep.strt(length=xy(rx)[0] - X_AWG - demo.Rdeep).put(rx)
    demo.deep.bend(angle=-90).put()
    awg = demo.awg1x4().put(flip=True)           # reversed, the same AWG multiplexes
    outputs = sorted((awg.pin[f"b{i}"] for i in range(4)), key=lambda p: xy(p)[0])
    # The outputs leave the AWG 3.7 um apart, closer than one trench width, so each
    # turns to its own heading at once; side by side they would share a trench all the way.
    for i, (out, heading) in enumerate(zip(outputs, FAN)):   # westmost output takes the top row
        y = xy(awg.pin["a0"])[1] - 120 - 170 * i
        demo.deep.bend(angle=heading - out.xya()[2]).put(out)
        fan = demo.deep.strt(length=100 if heading > 270 else 40).put()
        if heading > 270:                        # stepped east; turn back to straight down
            fan = demo.deep.bend(angle=270 - heading).put()
        wg = demo.deep.strt_bend_strt_p2p(fan.pin["b0"], (X_AWG - 650, y, 180)).put()
        assert np.isclose(wg.pin["b0"].xya()[2] % 360, 180), "fan-out misses its photodiode row"
        pd = demo.pd().put(wg.pin["b0"])
        nets.append(([xy(pd.pin["c0"]), (PAD_W, y)], f"PD{i + 1}"))

    # --- Test structures in the south-east corner, on the two free straight facet slots
    # below the lens array, for a probe station before the array is attached: light into
    # the upper slot is split, half looping back to the lower slot (transmission) and
    # half to a photodiode. (demofab's angled slots report a width mismatch against its
    # own coupler, so only these two slots are usable.)
    test_in, test_out = facet_port(425), facet_port(175)
    tap = demo.mmi1x2_dp().put(test_in)
    low, high = sorted((tap.pin["b0"], tap.pin["b1"]), key=lambda pin: xy(pin)[1])
    back = demo.deep.bend_strt_bend_p2p(low, test_out).put()
    assert np.allclose(xy(back.pin["b0"]), xy(test_out), atol=1e-3), "test loop misses its second slot"
    rise = demo.deep.sbend(offset=-40).put(high)
    assert xy(rise.pin["b0"])[1] > xy(high)[1], "photodiode branch bends towards the loop"
    demo.deep.strt(length=300).put()
    test_pd = demo.pd().put()
    x, y = xy(test_pd.pin["c0"])
    nets.append(([(x, y), (x, PAD_S)], "TPD"))
    label("test loop + PD", x - 60, y + 45, height=45)

    # --- Track-resistance test between the MON and TPD pads: one DC track, about 4.5 mm long
    # like the longest bias runs, folded between two pads. It joins its two pads by
    # design, which klayout_check.py allows for (JOINED).
    # shortcut: two pads, so probe contact resistance is in the reading; use four for Kelvin.
    R_PADS, lo, hi = (5300, 5800), 400, 1000    # east of the receive amplifier's pad
    legs = np.arange(R_PADS[1], R_PADS[0] - 1, -100)
    turns = [(x, y) for i, x in enumerate(legs) for y in ((hi, lo) if i % 2 else (lo, hi))]
    nets.append(([(legs[0], PAD_S)] + turns[1:-1] + [(legs[-1], PAD_S)], "R1"))
    label("metal track test", R_PADS[0] + 60, hi + 40, height=45)

    # --- Chip label and alignment crosses in the band enclosed by channel 1 and "RX in":
    # unconnected metal by design, in its own cell so the short check can allow for it.
    with nd.Cell("marks") as marks:
        nd.text("InP TRX demo  rev B", height=150, layer="MetalDC", align="cc").put(3150, 1195)
        for x in (1900, 4400):
            for w, h in ((100, 10), (10, 100)):
                nd.Polygon(layer="MetalDC", points=[(-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2)]).put(x, 1195)
    marks.put(0)

    # --- Bond pads and single-layer metal, in their own cell so shorts can be checked.
    with nd.Cell("routing") as routing:
        demo.pad_dc().put("c0", R_PADS[1], PAD_S)                # far end of the track-resistance test
        pad_map = [("R2", R_PADS[1], PAD_S, "DC")]               # (name, x, y, kind): source for bonding and the PCB
        label("R2", R_PADS[1] - 70, PAD_S - 118)
        for points, name in nets:
            rf = name.startswith("RF")
            px, py = track(points, demo.metalrf if rf else demo.metaldc)
            pad_map += [(name, px, py, "RF" if rf else "DC")] + [(name + " G", px + dx, py, "RF ground") for dx in (-GSG_PITCH, GSG_PITCH) if rf]
            up = np.sign(round(points[-2][1] - py))   # +1: pad on the south row, -1: north row, 0: west row
            text_y = py - (80 if rf else 118) if up > 0 else py + (40 if rf else 78)
            label(name, *((px - 70, text_y) if up else (px + 95, py + 25)))
            if not rf:
                demo.pad_dc().put("c0", px, py)
                continue
            # shortcut: the grounds end beside the modulator's pad, because demofab's
            # modulator has no top-side ground metal; connect them when a real PDK gives one.
            for dx in (-GSG_PITCH, 0, GSG_PITCH):
                demo.pad_rf().put("cc", px + dx, py)
                if dx:
                    label("G", px + dx - 14, text_y)
            # 50 ohm coplanar feed: the grounds follow the signal at a constant width/gap
            # ratio while it narrows from the probe pad to the track and widens again
            # at the modulator's own pad.
            w = demo.metalrf.width
            pad_top, taper_end = py + up * RF_PAD[1] / 2, py + up * (RF_PAD[1] / 2 + 60)
            block_pad = points[0][1] + up * (40 - DC_PAD / 2 - RF_CLEAR)   # ground edge facing the modulator's pad
            inner = [(GSG_PITCH - RF_PAD[0] / 2, py),
                     *((tw / 2 + gap, pad_top + (taper_end - pad_top) * t) for t, tw, gap in TAPER[:-1]),
                     (w / 2 + GAP_TRACK, taper_end), (w / 2 + GAP_TRACK, block_pad),
                     (DC_PAD / 2 + GAP_BLOCK, block_pad), (DC_PAD / 2 + GAP_BLOCK, points[0][1] + up * GROUND_REACH)]
            # Outer edge: GROUND_PAD wide over the full height of the probe pads, then
            # stepped so the grounds beside the modulator's pad are GROUND_WIDTH wide.
            outer, wide, pad_bottom = X_PAD_GROUND, X_GROUND, py - up * RF_PAD[1] / 2
            assert up * (block_pad - taper_end) > 0, "no room for the coplanar grounds"
            edge = inner + [(wide, inner[-1][1]), (wide, taper_end), (outer, taper_end),
                            (outer, pad_bottom), (inner[0][0], pad_bottom)]
            for side in (-1, 1):
                nd.Polygon(layer="MetalRF", points=[(px + side * x, y) for x, y in edge]).put(0)
            nd.Polygon(layer="MetalRF", points=[(px - RF_PAD[0] / 2, pad_top), (px + RF_PAD[0] / 2, pad_top),
                                                (px + w / 2, taper_end), (px - w / 2, taper_end)]).put(0)
    routing.put(0)

    # --- Off-chip: expanded-beam connector, drawn from the simulation's lens data.
    t_chip, r_chip, t_fib, r_fib = (float(v) for v in con.report())
    half = con.CLEAR_APERTURE / 2
    y_lo, y_hi = LENS_Y[0] - con.PITCH / 2, LENS_Y[-1] + con.PITCH / 2

    def lens_array(x_flat, thickness, radius, sign):
        """Top view of one moulded array: slab plus one convex cap per port."""
        sag = radius - np.sqrt(radius**2 - half**2)
        x_base = x_flat + sign * (thickness - sag)
        nd.Polygon(layer=DOC, points=[(x_flat, y_lo), (x_base, y_lo), (x_base, y_hi), (x_flat, y_hi)]).put(0)
        t = np.linspace(-np.arcsin(half / radius), np.arcsin(half / radius), 25)
        for y in LENS_Y:
            cap = [(x_flat + sign * (thickness - radius + radius * np.cos(a)), y + radius * np.sin(a)) for a in t]
            nd.Polygon(layer=DOC, points=cap).put(0)

    lens_array(X_FACET, t_chip, r_chip, +1)                  # glued to the chip facet
    x_fibre = X_FACET + t_chip + con.GAP + t_fib
    lens_array(x_fibre, t_fib, r_fib, -1)                    # in the mating ferrule
    for y in PORT_Y:                                         # 125 um fibre cladding
        nd.Polygon(layer=DOC, points=[(x_fibre, y - 62.5), (x_fibre + 600, y - 62.5),
                                      (x_fibre + 600, y + 62.5), (x_fibre, y + 62.5)]).put(0)
    # Co-packaged substrate: carries the chip and its lens array; the ferrule plugs in.
    nd.Polygon(layer="bbox", points=nd.geometries.frame(sizew=20, sizel=L + t_chip + 700, sizeh=H + 600)).put(-400, -300)

    label("AWG (de)mux", X_AWG - 800, 1650, height=60)
    for y, name in zip(PORT_Y, con.PORTS):
        label(name, L - 470, y + 25, height=45)
    # Kept off the substrate outline, which runs through the gap at X_FACET + 550.
    label("lens array", X_FACET + 70, y_hi + 100, height=45)
    label("on chip", X_FACET + 70, y_hi + 40, height=45)
    label("expanded beam", X_FACET + 590, y_lo - 90, height=45)
    for y in LENS_Y[con.N_PORTS:]:
        label("unused", x_fibre + 60, y - 20, height=45)
    label("lens array + fibres in ferrule", x_fibre - t_fib + 150, y_hi + 40, height=45)
    label("co-packaged substrate", -380, H + 230, height=40)

assert abs(cpw_impedance(2, np.sqrt(2) - 1) - 30 * np.pi / np.sqrt((EPS_INP + 1) / 2)) < 1e-6   # k = 1/sqrt(2): K'/K = 1
assert abs(cpw_impedance(20, 12, 1e9) - cpw_impedance(20, 12)) < 1e-6        # wide grounds: the usual line
assert cpw_impedance(20, 12, 20) > cpw_impedance(20, 12, 200) > cpw_impedance(20, 12)   # narrower ground, higher impedance
track_ground = X_GROUND - W_RF / 2 - GAP_TRACK
taper = [("taper %d%%" % (100 * t), width, gap, X_PAD_GROUND - width / 2 - gap) for t, width, gap in TAPER[3:-1:3]]
for name, width, gap, ground in (("probe pads", RF_PAD[0], GAP_PAD, GROUND_PAD),
                                 *taper,
                                 ("track", W_RF, GAP_TRACK, track_ground),
                                 ("beside modulator pad", DC_PAD, GAP_BLOCK, GROUND_WIDTH)):
    print("RF feed %-21s signal %5.1f  gap %5.1f  ground %5.1f um  ->  %.1f ohm (%.1f by the thin-metal formula)"
          % (name, width, gap, ground, feed_impedance(width, gap, ground), cpw_impedance(width, gap, ground)))
    assert abs(feed_impedance(width, gap, ground) - 50) < 0.05, name + " is off 50 ohm"
assert all(abs(feed_impedance(width, gap, X_PAD_GROUND - width / 2 - gap) - 50) < 0.05 for _, width, gap in TAPER), "taper is off 50 ohm"
assert abs(TAPER[0][2] - GAP_PAD) < 0.05 and abs(TAPER[-1][2] - GAP_TRACK) < 0.2, "taper does not meet the pad or the track"
designs = ([sorted(used)] + [d for d in designs if d != sorted(used)])[:KEEP_DESIGNS]   # most recent first
keep = set().union(*designs)
print("field solver: %d cross-sections for this design; %s holds %d design(s), %d old result(s) dropped"
      % (len(used), os.path.basename(CACHE), len(designs), len(set(solved) - keep)))
with open(CACHE, "w") as f:
    json.dump({"solver": SOLVER_ID, "designs": designs, "values": {key: solved[key] for key in sorted(keep)}}, f)
nd.export_gds(topcells=chip, filename=GDS)

# Self-check: every block must be in the file. A wrong connection is reported
# separately, as "ERROR : DRC-1 ... xsection mismatch" in the log above.
from nazca.gds_import import GDSII_stream

cells = list(GDSII_stream(GDS).cells)
for block in ("dbr_laser", "soa_sh", "mzi", "mmi2x2_dp", "awg1x4", "pd_", "pad_dc", "pad_rf", "s2d", "io_", "routing", "marks"):
    assert any(c.startswith(block) for c in cells), f"{block} missing from {GDS}: {cells}"
with open(os.path.join(HERE, "pads.csv"), "w") as f:
    f.write("name,x_um,y_um,kind\n")
    f.writelines("%s,%.1f,%.1f,%s\n" % pad for pad in sorted(pad_map, key=lambda pad: (pad[2], pad[1])))
assert len(pad_map) == 38, "pad map and pad count disagree"
print("OK:", GDS)
