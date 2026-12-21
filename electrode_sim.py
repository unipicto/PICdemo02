"""Modulator electrode: capacitance of the 1 mm p-i-n phase shifter from its cross-section, and what it does
to the bandwidth of the link model (link_sim.electrode_response uses an assumed 0.8 pF).

    python electrode_sim.py  ->  results/electrode.png, results/electrode.txt

2D electrostatics (scikit-fem). The doped layers conduct at these frequencies, so the p side (cladding and electrode, 1 V)
and the n side (pedestal and substrate, 0 V) are the plates; the field lives in the undoped core and the
air around the ridge. Solved once with the real permittivities and once in air: C and C_air give the
line view, Z = 1 / (c sqrt(C C_air)) and n_rf = sqrt(C / C_air), to check that 1 mm is short enough to
treat as lumped. Same assumed stack as waveguide_sim.py, deep ridge 1.5 um wide; the 2.5 um electrode
sits on the ridge, as wide as it.

shortcut: no bond pads and no feed track (their capacitance adds; about 80 fF for a 100 um pad on 3 um of
polymer), the depletion width is the undoped core only (it grows with reverse bias, so C falls).
"""
import os
import sys
from collections import OrderedDict

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from femwell.mesh import mesh_from_OrderedDict
from shapely.geometry import box
from skfem import Basis, BilinearForm, ElementTriP0, ElementTriP1, Functional, condense, solve
from skfem.helpers import dot, grad
from skfem.io.meshio import from_meshio

from demo_params import nominal
from link_sim import eo_bandwidth
from waveguide_sim import CLAD, CORE, DEEP_BELOW, GUIDES

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "results")
EPS0, C0 = 8.854e-12, 2.998e8
EPS_R = {"core": 12.9, "air": 1.0}        # Q(1.25) and air
LENGTH = 1e-3                             # m, demo_params: 1 mm electrode
METAL, F_CHECK = 1.0, 7.7e9               # um gold; frequency for the electrical length (the link's 3 dB target)


def capacitance(eps):
    w, top = GUIDES["deep"][0], CORE + CLAD
    shapes = OrderedDict(core=box(-w / 2, 0, w / 2, CORE), p_side=box(-w / 2, CORE, w / 2, top + METAL),
                         n_side=box(-w / 2, -DEEP_BELOW, w / 2, 0), substrate=box(-30, -30, 30, -DEEP_BELOW),
                         air=box(-30, -30, 30, 30))
    fine = {"core": {"resolution": 0.03, "distance": 2}, "p_side": {"resolution": 0.05, "distance": 2}}
    mesh = from_meshio(mesh_from_OrderedDict(shapes, fine, default_resolution_max=0.8))
    b0 = Basis(mesh, ElementTriP0())
    er = np.ones(mesh.t.shape[1])
    er[b0.get_dofs(elements="core")] = eps["core"]
    er[b0.get_dofs(elements="air")] = eps["air"]
    basis = Basis(mesh, ElementTriP1())
    p_dofs, n_dofs = basis.get_dofs(elements="p_side"), np.union1d(basis.get_dofs(elements="n_side"), basis.get_dofs(elements="substrate"))
    # the outer box edge is far (30 um, 20x the core gap): left free, a zero-flux wall
    x0 = basis.zeros(); x0[p_dofs] = 1.0
    @BilinearForm
    def a(u, v, w):
        return w.e * dot(grad(u), grad(v))

    e = b0.interpolate(er)
    A = a.assemble(basis, e=e)
    D = np.union1d(p_dofs, n_dofs)
    phi = solve(*condense(A, np.zeros(basis.N), x=x0, D=D))
    energy = Functional(lambda v: v.e * dot(grad(v.phi), grad(v.phi))).assemble(basis, e=e, phi=basis.interpolate(phi))
    return EPS0 * energy, basis, phi                 # F/m: C' = eps0 * integral(eps_r |grad phi|^2) at 1 V


def main():
    c, basis, phi = capacitance(EPS_R)
    c_air, _, _ = capacitance({"core": 1.0, "air": 1.0})
    n_rf, z = np.sqrt(c / c_air), 1 / (C0 * np.sqrt(c * c_air))
    cap = c * LENGTH
    plate = EPS0 * EPS_R["core"] * GUIDES["deep"][0] / CORE      # parallel plate alone, F/m
    p = nominal()
    bw_assumed, bw_solved = eo_bandwidth(p), eo_bandwidth(dict(p, mzm_cap=cap))
    frac = LENGTH / (C0 / (F_CHECK * n_rf))
    lines = ["# Modulator electrode (electrode_sim.py)", "",
             "Assumed stack as in waveguide_sim.py; deep ridge %.1f um, undoped core %.1f um, 1 mm long." % (GUIDES["deep"][0], CORE), "",
             "| Quantity | Value |", "|---|---|",
             "| Capacitance per length | %.0f pF/m (parallel plate alone %.0f pF/m) |" % (c * 1e12, plate * 1e12),
             "| Junction capacitance, 1 mm | %.2f pF (link_sim assumes %.2f pF, corners %.1f to %.1f) |" % (cap * 1e12, p["mzm_cap"] * 1e12, 0.5, 1.2),
             "| As a line: impedance, RF index | %.1f ohm, %.2f |" % (z, n_rf),
             "| Electrode length / RF wavelength at %.1f GHz | %.3f (lumped is fair below about 0.1) |" % (F_CHECK / 1e9, frac),
             "| Electrode 3 dB bandwidth, link model | %.2f GHz with the assumed C, %.2f GHz with the solved C |" % (bw_assumed / 1e9, bw_solved / 1e9), "",
             "- " + ("OK: solved capacitance inside the link model's range (0.5 to 1.2 pF)." if 0.5e-12 <= cap <= 1.2e-12 else
                     "LOWER than the link model's range (0.5 to 1.2 pF): its 0.8 pF is conservative for this stack; kept until measured."
                     if cap < 0.5e-12 else "CHECK: above the link model's range; rerun link_sim with mzm_cap = %.2f pF." % (cap * 1e12)),
             "- %s: 1 mm electrode short enough to treat as lumped at %.1f GHz." % ("OK" if frac < 0.1 else "CHECK", F_CHECK / 1e9), ""]
    with open(os.path.join(OUT, "electrode.txt"), "w") as f:
        f.write("\n".join(lines))
    print("\n".join(lines))
    fig, ax = plt.subplots(figsize=(7, 5))
    m = basis.mesh
    tc = ax.tripcolor(m.p[0], m.p[1], m.t.T, phi, shading="gouraud", cmap="viridis", vmin=0, vmax=1)
    ax.tricontour(m.p[0], m.p[1], m.t.T, phi, levels=np.linspace(0.1, 0.9, 9), colors="w", linewidths=0.4, alpha=0.6)
    w, top = GUIDES["deep"][0], CORE + CLAD
    for (x0, y0, x1, y1), col in (((-w / 2, CORE, w / 2, top + METAL), "tab:red"), ((-w / 2, -DEEP_BELOW, w / 2, 0), "tab:blue")):
        ax.add_patch(plt.Rectangle((x0, y0), x1 - x0, y1 - y0, fill=False, ec=col, lw=1.2))
    ax.add_patch(plt.Rectangle((-15, -15), 30, 15 - DEEP_BELOW, fill=False, ec="tab:blue", lw=1.2))
    ax.set_xlim(-6, 6); ax.set_ylim(-3, 5); ax.set_aspect("equal"); ax.set_xlabel("um")
    ax.set_title("Electrode cross-section, potential at 1 V (red: p side, blue: n side)\n"
                 "%.2f pF per mm; %.1f ohm and RF index %.2f as a line" % (cap * 1e12, z, n_rf), fontsize=10)
    fig.colorbar(tc, ax=ax, label="V")
    fig.tight_layout(); fig.savefig(os.path.join(OUT, "electrode.png"), dpi=130)
    if any(l.startswith("- CHECK") for l in lines):
        sys.exit("electrode_sim: a result is outside its range, see results/electrode.txt")


if __name__ == "__main__":
    main()
