"""3D field check (openEMS, FDTD) of one RF path: board line -> bond wires -> carrier line.

    .venv\\Scripts\\python.exe pcb/bond_fieldcheck.py      -> results/bond_transition.png, results/bond_transition.txt

Needs openEMS (free): unzip the Windows package, install its two Python wheels, and point
OPENEMS_INSTALL_PATH at the unzipped folder (default: _dl/openems/openEMS).

What is modelled (um, y along the line, z = 0 the top of board and carrier):
  floor    a metal plate 1.2 mm under the surfaces (the base plate); the board's ground plane is solid down to it.
  board    FR-4 er 4.3, line 330 wide, gaps 250, ground plane 200 below, side grounds stitched to it;
           the line ends in a 200 um finger with a ground finger each side at 450 um pitch,
           each ground finger on ONE via (as built).
  wires    25 um gold, 0.97 mm long, as thin wires on a 40 to 50 um mesh.
  carrier  AlN er 8.8, 8.2 x 4.2 x 0.635 mm, gold top and back, NO connection between them (as drawn),
           air between its back and the floor where the cooler is;
           line 200/90 at the edge tapering to 80/36 at the chip, 0.68 mm long.
  ports    1: on the board line.  2: a 50 ohm resistor where the chip bond would start.
Limits, set before the first run: board line 50 +/- 5 ohm; up to 7.7 GHz (0.75 x bit rate)
reflection below -10 dB and loss below 1 dB.

shortcut: metal has no thickness and no loss, AlN is lossless, the runs stop at a step limit before the
carrier's resonances have died away (curves near a resonance are rough), the chip, its bond, the cooler
under the carrier and the neighbouring lines are left out; measure the built part with a network analyser.
"""
import os
import sys
import tempfile

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EMS = os.environ.get("OPENEMS_INSTALL_PATH", os.path.join(ROOT, "_dl", "openems", "openEMS"))
os.environ.setdefault("CSXCAD_INSTALL_PATH", EMS)
if hasattr(os, "add_dll_directory"):
    os.add_dll_directory(EMS)
from CSXCAD import ContinuousStructure
from openEMS import openEMS

F_MAX, F_PASS = 20e9, 0.75 * 10.3125e9
H_FR4, H_ALN, LOOP = 200.0, 635.0, 100.0            # dielectric under the board line, carrier thickness, wire height
X_W, X_E = -4800.0, 3400.0                          # carrier edges seen from the "RF in" line
Y0, Y_EDGE, Y_CARRIER, Y_CHIP, Y1 = -7000.0, -1000.0, -800.0, -60.0, 3400.0
Y_FINGER, Y_BOND_B, Y_BOND_C = -1300.0, -1450.0, -680.0


def run(name, signal_wires, wrap=False, all_grounds=False):
    """S11, S21, board-line impedance for one variant. wrap: carrier top ground joined to its back along three edges.
    all_grounds: also the ground wires of the other lines (two south, four north, three west), as in pcb/bonds.csv."""
    fdtd = openEMS(NrTS=80000, EndCriteria=1e-4)
    fdtd.SetGaussExcite(F_MAX / 2, F_MAX / 2)
    fdtd.SetBoundaryCond(["MUR", "MUR", "PML_8", "MUR", "PEC", "MUR"])       # the floor is the metal base plate: the common ground
    csx = ContinuousStructure()
    fdtd.SetCSX(csx)
    mesh = csx.GetGrid()
    mesh.SetDeltaUnit(1e-6)
    mesh.AddLine("x", [0, 40, 76, 100, 165, 190, 350, 415, 450, 550, 1500, X_E - 50, X_E, X_E + 600, 900, 800, 1000, 950, 1800, 1700, 1900, 1850, 2300, 3200])
    mesh.AddLine("x", [-40, -76, -100, -165, -190, -350, -415, -450, -550, -1500, X_W + 50, X_W, X_W - 200, X_W - 650, X_W - 1000, X_W + 110])
    mesh.AddLine("x", np.arange(-640, 641, 45))
    mesh.SmoothMeshLines("x", 250, 1.4)
    mesh.AddLine("y", [Y0, -2700, -2500, -2300, Y_BOND_B, Y_FINGER, Y_EDGE, Y_CARRIER, -740, Y_BOND_C, Y_CHIP, Y_CHIP + 36, Y1 - 120, Y1 - 50, Y1, Y1 + 200, Y1 + 650, Y1 + 1100, 1300, 2200, 3100])
    mesh.AddLine("y", np.arange(-2800, 80, 45))
    mesh.AddLine("y", np.arange(Y0, -2800, 100))              # even cells where the port sits, so the feed is clear of the absorbing layer
    mesh.SmoothMeshLines("y", 150, 1.4)
    mesh.AddLine("z", [-1200, -H_ALN, -H_FR4, -150, -100, -50, 0, 50, LOOP, 1600])
    mesh.SmoothMeshLines("z", 200, 1.4)

    fr4, aln, metal = csx.AddMaterial("FR4", epsilon=4.3, kappa=0.024), csx.AddMaterial("AlN", epsilon=8.8), csx.AddMetal("metal")     # FR-4 loss tangent 0.02 at 5 GHz
    xa, xb = mesh.GetLine("x", 0), mesh.GetLine("x", -1)
    # board: plane 0.3 mm back from the edge, side grounds joined to it by a wall (the via row), ground fingers on one via each
    fr4.AddBox([xa, Y0, -1200], [xb, Y_EDGE, 0])
    metal.AddBox([xa, Y0, -1200], [xb, Y_FINGER, -H_FR4], priority=5)   # ground plane, solid down to the floor: a plane floating in the mesh gives a wrong port impedance
    for s in (-1, 1):
        metal.AddBox([s * 415, Y0, 0], [s * 1500, -2700, 0], priority=10)
        metal.AddBox([s * 1500, Y0, -H_FR4], [s * 1500, -2700, 0], priority=10)
        metal.AddBox([s * 350, -2500, 0], [s * 550, Y_FINGER, 0], priority=10)
        metal.AddBox([s * 350, -2500, -H_FR4], [s * 550, -2300, 0], priority=10)                 # the via
        metal.AddCurve([[s * 450] * 4, [Y_BOND_B, Y_BOND_B, Y_BOND_C, Y_BOND_C], [0, LOOP, LOOP, 0]])
    if all_grounds:
        for x in (900, 1800):                                  # the next line's ground fingers, each on its via
            metal.AddBox([x - 100, -2500, 0], [x + 100, Y_FINGER, 0], priority=10)
            metal.AddBox([x - 100, -2500, -H_FR4], [x + 100, -2300, 0], priority=10)
            metal.AddCurve([[x] * 4, [Y_BOND_B, Y_BOND_B, Y_BOND_C, Y_BOND_C], [0, LOOP, LOOP, 0]])
        metal.AddBox([-1500, Y1 + 200, -1200], [X_E, Y1 + 1100, 0], priority=5)             # board ground north and west of the carrier, as solid metal
        metal.AddBox([X_W - 1000, 0, -1200], [X_W - 200, Y1, 0], priority=5)
        for x in (950, 1850, 2300, 3200):
            metal.AddCurve([[x] * 4, [Y1 - 120, Y1 - 120, Y1 + 650, Y1 + 650], [0, LOOP, LOOP, 0]])
        for y in (1300, 2200, 3100):
            metal.AddCurve([[X_W + 110, X_W + 110, X_W - 650, X_W - 650], [y] * 4, [0, LOOP, LOOP, 0]])
    port1 = fdtd.AddMSLPort(1, metal, [-165, Y0, 0], [165, -3400, -H_FR4], "y", "z", excite=-1, FeedShift=1000, MeasPlaneShift=2200, priority=10)
    metal.AddBox([-165, -3400, 0], [165, -2300, 0], priority=10)
    metal.AddBox([-100, -2300, 0], [100, Y_FINGER, 0], priority=10)
    for x in ([0] if signal_wires == 1 else [-40, 40]):
        metal.AddCurve([[x] * 4, [Y_BOND_B, Y_BOND_B, Y_BOND_C, Y_BOND_C], [0, LOOP, LOOP, 0]])
    # carrier
    aln.AddBox([X_W, Y_CARRIER, -H_ALN], [X_E, Y1, 0])
    metal.AddBox([X_W, Y_CARRIER, -H_ALN], [X_E, Y1, -H_ALN])
    metal.AddPolygon([[-100, 100, 40, -40], [-740, -740, Y_CHIP, Y_CHIP]], "z", 0, priority=10)
    for s, edge in ((-1, X_W + 50), (1, X_E - 50)):
        metal.AddPolygon([[edge, s * 190, s * 76, s * 76, edge], [-740, -740, Y_CHIP, Y_CHIP + 36, Y_CHIP + 36]], "z", 0, priority=10)
        if wrap:
            metal.AddBox([edge, -740, -H_ALN], [edge, Y1 - 50, 0], priority=10)
    metal.AddBox([X_W + 50, Y_CHIP + 36, 0], [X_E - 50, Y1 - 50, 0], priority=10)
    if wrap:
        metal.AddBox([X_W + 50, Y1 - 50, -H_ALN], [X_E - 50, Y1 - 50, 0], priority=10)
    port2 = fdtd.AddLumpedPort(2, 50, [-40, Y_CHIP, 0], [40, Y_CHIP + 36, 0], "y", excite=0, priority=5)

    path = os.path.join(tempfile.gettempdir(), "picdemo02_" + name)
    cells = np.prod([len(mesh.GetLines(d)) for d in "xyz"])
    print("%s: %d cells" % (name, cells), flush=True)
    if not (os.environ.get("FIELDCHECK_REUSE") and os.path.isdir(path)):       # set it to redo only the post-processing
        fdtd.Run(path, cleanup=True, verbose=0)
    f = np.linspace(1e9, F_MAX, 381)
    port1.ReadUIData(path, f)
    z_line = np.real(port1.Z_ref)                              # the line's own impedance, before CalcPort replaces it by the reference
    port1.CalcPort(path, f, ref_impedance=50)
    port2.CalcPort(path, f, ref_impedance=50)
    return f, port1.uf_ref / port1.uf_inc, port2.uf_ref / port1.uf_inc, z_line


def line():
    """The board line alone, 11 mm, matched at both ends: its impedance must come out near 50 ohm before the rest is believed."""
    fdtd = openEMS(NrTS=80000, EndCriteria=1e-4)
    fdtd.SetGaussExcite(F_MAX / 2, F_MAX / 2)
    fdtd.SetBoundaryCond(["MUR", "MUR", "PML_8", "PML_8", "PEC", "MUR"])
    csx = ContinuousStructure()
    fdtd.SetCSX(csx)
    mesh = csx.GetGrid()
    mesh.SetDeltaUnit(1e-6)
    mesh.AddLine("x", [0, 55, 110, 165, 207, 248, 290, 332, 373, 415, 500, 1500, 2500])
    mesh.AddLine("x", [-55, -110, -165, -207, -248, -290, -332, -373, -415, -500, -1500, -2500])
    mesh.SmoothMeshLines("x", 250, 1.4)
    mesh.AddLine("y", np.arange(Y0, 4001, 100))
    mesh.AddLine("z", [-1200, -H_FR4, -150, -100, -50, 0, 50, 100, 1600])
    mesh.SmoothMeshLines("z", 200, 1.4)
    fr4, metal = csx.AddMaterial("FR4", epsilon=4.3), csx.AddMetal("metal")
    fr4.AddBox([-2500, Y0, -1200], [2500, 4000, 0])
    metal.AddBox([-2500, Y0, -1200], [2500, 4000, -H_FR4], priority=5)
    for s in (-1, 1):
        metal.AddBox([s * 415, Y0, 0], [s * 1500, 4000, 0], priority=10)
        metal.AddBox([s * 1500, Y0, -H_FR4], [s * 1500, 4000, 0], priority=10)
    port1 = fdtd.AddMSLPort(1, metal, [-165, Y0, 0], [165, -1500, -H_FR4], "y", "z", excite=-1, FeedShift=1000, MeasPlaneShift=3000, priority=10)
    port2 = fdtd.AddMSLPort(2, metal, [-165, 4000, 0], [165, -1500, -H_FR4], "y", "z", MeasPlaneShift=3000, priority=10)
    path = os.path.join(tempfile.gettempdir(), "picdemo02_line")
    fdtd.Run(path, cleanup=True, verbose=0)
    f = np.linspace(1e9, F_MAX, 200)
    port1.ReadUIData(path, f)
    z = np.real(port1.Z_ref)
    port1.CalcPort(path, f, ref_impedance=50)
    port2.CalcPort(path, f, ref_impedance=50)
    band = f <= F_PASS
    return float(np.mean(z[band])), float((20 * np.log10(np.abs(port1.uf_ref / port1.uf_inc)))[band].max()), float((20 * np.log10(np.abs(port2.uf_ref / port1.uf_inc)))[band].min())


if __name__ == "__main__":
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    variants = [("as drawn: all 11 ground wires", 2, False, True), ("only this line's 2 ground wires", 2, False, False), ("1 signal wire, 2 ground wires", 1, False, False),
                ("2 ground wires, carrier top joined to back", 2, True, False)]
    db = lambda s: 20 * np.log10(np.abs(s))
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(11, 4.2), tight_layout=True)
    z_line, s11_line, s21_line = line()
    lines = ["board line alone: %.1f ohm, S11 max %.1f dB, S21 min %.2f dB to %.1f GHz | %s" % (z_line, s11_line, s21_line, F_PASS / 1e9, "PASS" if abs(z_line - 50) <= 5 else "FAIL")]
    print(lines[0], flush=True)
    ok = abs(z_line - 50) <= 5
    for i, (label, wires, wrap, grounds) in enumerate(variants):
        f, s11, s21, z = run("v%d" % i, wires, wrap, grounds)
        band = f <= F_PASS
        z0 = float(np.mean(z[(f > 1e9) & (f < 10e9)]))
        k = np.argmin(np.abs(f - 2e9))
        l_nh = 2 * 50 * abs(s11[k]) / (2 * np.pi * f[k]) * 1e9
        worst11, worst21 = db(s11)[band].max(), db(s21)[band].min()
        passed = worst11 <= -10 and worst21 >= -1
        ok &= passed or i > 0                                  # the limits apply to the part as drawn
        lines.append("%-42s line %.1f ohm | to %.1f GHz: S11 max %.1f dB, S21 min %.2f dB | about %.2f nH at 2 GHz | %s"
                     % (label, z0, F_PASS / 1e9, worst11, worst21, l_nh, "PASS" if passed else "FAIL"))
        print(lines[-1], flush=True)
        a1.plot(f / 1e9, db(s11), label=label)
        a2.plot(f / 1e9, db(s21), label=label)
    for ax, title, limit in ((a1, "reflection S11, dB", -10), (a2, "transmission S21, dB", -1)):
        ax.plot([0.5, F_PASS / 1e9], [limit, limit], "k--", lw=1, label="limit to %.1f GHz" % (F_PASS / 1e9))
        ax.set_xlabel("frequency, GHz"); ax.set_title(title); ax.grid(alpha=0.3); ax.set_xlim(0, F_MAX / 1e9)
    a1.set_ylim(-40, 0); a2.set_ylim(-6, 0.5); a2.legend(fontsize=8, loc="lower left")
    fig.suptitle("Board line - bond wires - carrier line, into 50 ohm at the chip end (3D field solution)", fontsize=10)
    os.makedirs(os.path.join(ROOT, "results"), exist_ok=True)
    fig.savefig(os.path.join(ROOT, "results", "bond_transition.png"), dpi=130)
    with open(os.path.join(ROOT, "results", "bond_transition.txt"), "w") as out:
        out.write("\n".join(lines) + "\n")
    sys.exit(0 if ok else 1)
