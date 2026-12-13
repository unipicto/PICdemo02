"""Gaussian-beam model of an expanded-beam, micro-lens-array chip-to-fibre connector.

Run:  python connector_sim.py
      ->  table + connector_sim.png

Each half of the connector is one moulded lens of a high-index polyetherimide-class thermoplastic: flat face glued
to the chip facet (or fibre end), convex face towards a free-space gap where the
beam is wide and collimated.

shortcut: paraxial Gaussian beams and ideal lenses, no aberrations. Good for
budgets and tolerances; move to ray tracing for the real lens surface.
"""
import numpy as np

# --- From the resin datasheet ------------------------------------------------
# Sellmeier constants of the lens resin, valid 0.5-1.7 um (supplier datasheet;
# trade names are left out on purpose, see connector_notes.md).
SELLMEIER_B = (0.56262, 0.56145, 0.56329)
SELLMEIER_C = (0.03324, 0.03264, 0.03307)
CTE_RESIN = 5e-5        # 1/K, -40..150 C (same table)
DN_DT = -10e-5          # 1/K, at 1270 nm (same table)
T_AR_COATED = 0.95      # "over 95 %" through a coated part (same datasheet)

# --- Assumptions: the brief gives none of these ---------------------------
WAVELENGTH = 1.55       # um, usual for InP; 1.31 is also reported
W_CHIP = 1.5            # um, mode-field radius at the chip facet
W_FIBRE = 5.2           # um, mode-field radius of standard single-mode fibre
W_BEAM = 40.0           # um, radius of the expanded beam in the gap
PITCH = 250.0           # um, port pitch (standard fibre-ribbon spacing)
PORTS = ("loop", "loop", "TX1 out", "RX in", "TX2 out")   # chip ports, south to north
N_PORTS = len(PORTS)
N_LENSES = 7            # two unused lenses beyond "TX2 out" put the array's centre on "RX in"
GAP = 500.0             # um, free-space gap between the two lens arrays
CTE_INP = 4.6e-6        # 1/K, textbook value for the InP chip
DELTA_T = 60.0          # K, e.g. 25 C -> 85 C


def index(wl):
    """Refractive index of the lens resin from its Sellmeier constants."""
    return np.sqrt(1 + sum(b * wl**2 / (wl**2 - c) for b, c in zip(SELLMEIER_B, SELLMEIER_C)))


def lens(w0, wl=WAVELENGTH, w_beam=W_BEAM):
    """Thickness and surface radius of a lens that collimates waist w0 to w_beam."""
    n = index(wl)
    thickness = np.pi * w0 * n * np.sqrt(w_beam**2 - w0**2) / wl   # beam grows inside the resin
    radius = thickness * (n - 1) / n                               # single convex surface
    return thickness, radius


def db(eta):
    return -10 * np.log10(eta)


def overlap(w1, w2, offset=0.0, tilt=0.0, wl=WAVELENGTH):
    """Power coupling between two Gaussian modes at a common waist plane."""
    s = w1**2 + w2**2
    return ((2 * w1 * w2 / s) ** 2
            * np.exp(-2 * offset**2 / s)
            * np.exp(-2 * (np.pi * w1 * w2 * tilt / wl) ** 2 / s))


def offset_for(loss_db, w):
    """Sideways offset of two equal beams (radius w) that costs loss_db."""
    return w * np.sqrt(loss_db * np.log(10) / 10)


def report(wl=WAVELENGTH):
    n = index(wl)
    t_chip, r_chip = lens(W_CHIP, wl)
    t_fib, r_fib = lens(W_FIBRE, wl)
    fresnel = ((n - 1) / (n + 1)) ** 2              # one uncoated resin/air surface
    bare = db((1 - fresnel) ** 2)                   # two convex surfaces face the gap
    coated = db(T_AR_COATED)
    f_chip = t_chip / n                             # focal length seen from the gap
    # A sideways error at the chip is magnified into a tilt of the wide beam.
    tilt_1db = offset_for(1, W_BEAM) * wl / (np.pi * W_BEAM**2)
    print(f"\n=== {wl * 1000:.0f} nm ===")
    print(f"index of the lens resin             {n:.4f}")
    print(f"chip-side lens   thickness / radius {t_chip:6.0f} / {r_chip:5.0f} um")
    print(f"fibre-side lens  thickness / radius {t_fib:6.0f} / {r_fib:5.0f} um")
    print(f"direct butt coupling, mode mismatch {db(overlap(W_CHIP, W_FIBRE, wl=wl)):6.2f} dB")
    print(f"expanded beam, uncoated lenses      {bare:6.2f} dB")
    print(f"expanded beam, AR-coated lenses     {coated:6.2f} dB  (upper bound)")
    gap = db(1 / (1 + (GAP * wl / (2 * np.pi * W_BEAM**2)) ** 2))   # beam spreading across the gap
    print(f"extra loss from the {GAP:.0f} um gap        {gap:6.2f} dB")
    print(f"1 dB sideways tolerance, mated pair {offset_for(1, W_BEAM):6.1f} um"
          f"   (bare fibre to fibre: {offset_for(1, W_FIBRE):.1f} um)")
    print(f"1 dB tilt tolerance, mated pair     {1000 * tilt_1db:6.2f} mrad")
    print(f"1 dB sideways tolerance, lens/chip  {tilt_1db * f_chip:6.2f} um")
    # The resin array expands more than the chip; it is taken as fixed at its centre,
    # so a port's drift grows with its distance from the middle lens.
    for i, name in enumerate(PORTS):
        drift = abs(i - (N_LENSES - 1) / 2) * PITCH * (CTE_RESIN - CTE_INP) * DELTA_T
        print(f"drift over {DELTA_T:.0f} K, port {name:<8}      {drift:6.2f} um"
              f"  -> {db(overlap(W_BEAM, W_BEAM, tilt=drift / f_chip, wl=wl)) + 0.0:.2f} dB")
    return t_chip, r_chip, t_fib, r_fib


# --- Standard 12-fibre ribbon ferrule on the fibre side ----------------------
# Fibre pitch 250 um, guide pins 0.7 mm on a 4.6 mm pitch: supplier listings citing IEC 61754-5 and 61754-7.
# Body 6.4 x 2.5 mm: recalled, not confirmed against the standard's drawing.
FERRULE_FIBRES, FERRULE_PIN_PITCH, FERRULE_PIN, FERRULE_BODY = 12, 4600.0, 700.0, (6400.0, 2500.0)
FACET_INSIDE_EDGE = 350.0   # um, chip facet west of the board's east edge (pcb/assembly.py: 33.65 against 34.0)
NOTCH_WIDTH = 4600.0        # um, the board's notch (pcb/make_board.py)
FIRST_FIBRE = 4             # ferrule position (1 = south) of the first chip port; the five ports take 4 to 8


def standard_ferrule(t_chip, t_fib):
    """Fit of a standard ribbon ferrule behind the fibre-side lens plate; returns {port: ferrule position}."""
    ports = {name + (" %d" % (i + 1) if PORTS.count(name) > 1 else ""): FIRST_FIBRE + i for i, name in enumerate(PORTS)}
    assert FIRST_FIBRE >= 1 and FIRST_FIBRE + N_PORTS - 1 <= FERRULE_FIBRES, "ports do not fit the ferrule's positions"
    plate_from_edge = t_chip + GAP - FACET_INSIDE_EDGE          # where the wide fibre-side parts begin, east of the board
    assert plate_from_edge > 0, "the fibre-side lens plate is wider than the notch and would meet the board"
    # The ferrule's middle lies between positions 6 and 7; the chip's array is centred on "RX in".
    centre_offset = (FIRST_FIBRE + PORTS.index("RX in") - (FERRULE_FIBRES + 1) / 2) * PITCH
    pin_clear = NOTCH_WIDTH / 2 - (FERRULE_PIN_PITCH / 2 + abs(centre_offset) + FERRULE_PIN / 2)
    print(f"\n=== standard {FERRULE_FIBRES}-fibre ribbon ferrule on the fibre side ===")
    print("ferrule positions                   " + ", ".join(f"{k}: {v}" for k, v in ports.items()))
    print(f"ferrule centre from the RX port     {centre_offset:6.0f} um")
    print(f"lens plate begins east of the board {plate_from_edge:6.0f} um  (plate and ferrule body are {FERRULE_BODY[0] / 1000:.1f} mm wide, the notch {NOTCH_WIDTH / 1000:.1f} mm)")
    print(f"ferrule face from the chip facet    {t_chip + GAP + t_fib:6.0f} um")
    print(f"guide pins towards the chip         {'clear the notch by %.0f um' % pin_clear if pin_clear > 0 else 'would meet the notch walls by %.0f um: pins must point away from the chip' % -pin_clear}")
    return ports


# The beam (99 % of its power lies within 1.5 radii) must fit inside one port pitch.
CLEAR_APERTURE = 3 * W_BEAM
assert CLEAR_APERTURE < PITCH, "expanded beams of neighbouring ports overlap"
assert N_LENSES >= N_PORTS and PORTS[(N_LENSES - 1) // 2] == "RX in", "lens array is not centred on the receive port"
assert abs(overlap(3.0, 3.0) - 1) < 1e-12 and overlap(3.0, 3.0, offset=3.0) < 0.4

if __name__ == "__main__":
    import os
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    for wl in (1.31, WAVELENGTH):
        t_chip, _, t_fib, _ = report(wl)
    standard_ferrule(t_chip, t_fib)                 # at the design wavelength
    x = np.linspace(0, 40, 200)
    plt.plot(x, db(overlap(W_BEAM, W_BEAM, offset=x)), label="expanded beam, lens to lens")
    plt.plot(x, db(overlap(W_FIBRE, W_FIBRE, offset=x)), label="bare fibre to fibre")
    plt.ylim(0, 6); plt.xlabel("sideways offset at the connector (um)")
    plt.ylabel("extra loss (dB)"); plt.legend(); plt.grid(alpha=0.3)
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "connector_sim.png")
    plt.savefig(out, dpi=120)
    print("\nOK:", out)
