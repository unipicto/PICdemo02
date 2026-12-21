"""Heat in the chip and its carrier: how warm each driven section runs while the thermistor reads 25 degC,
and whether the cooler keeps up. Steady state, finite elements (scikit-fem on gmsh meshes).

    python thermal_sim.py  ->  results/thermal.png, results/thermal.txt

3D: chip (InP), receive amplifier die and the AlN carrier under them; the carrier's back sits on the
cooler, whose cold plate is taken as one temperature. The plate is 7.3 mm long under the 8.2 mm carrier, so
the carrier's facet end has no cooler under it. Each driven section is a heat source 20 um wide and
10 um deep under the chip top, its power = drive current x TWIN["diode_voltage"]; the amplifier die heats
its own volume. All other faces lose no heat (the 0.02 W/K leak of the twin goes to the cooler budget).
2D: a cross-section of one ridge, to add what the 20 um source smooths away: the ridge's own rise.
The controller holds the thermistor (on the carrier, next to the die) at 25 degC; every temperature
below is that plus the difference the solution gives. Cooler: twin.heat_pumped, hot side at TWIN ambient,
which is 5 K above the cold face; the rating at a 30 K difference is worked out beside it, because the hot side
of a built stack sits above the plate's temperature by what pedestal and joints add (not modelled).

shortcut: the chip-to-carrier and carrier-to-cooler joints are perfect contacts (a solder layer adds a
few K/W); use measured values once the stack is built.
"""
import csv
import os
import sys

import gmsh
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.tri
import numpy as np
from scipy.optimize import brentq
from skfem import Basis, BilinearForm, ElementTetP0, ElementTetP1, ElementTriP0, ElementTriP1, LinearForm, MeshTet, MeshTri, condense, solve
from skfem.helpers import dot, grad

from demo_params import TWIN
from twin import heat_pumped

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "results")
T = {k: v[0] for k, v in TWIN.items()}

K = {"InP": 0.068, "AlN": 0.170, "Si": 0.148}          # W/(mm K): handbook values at room temperature
DIE_POWER = 0.10                                       # W, assumed: receive amplifier, about 30 mA at 3.3 V; take it from the datasheet
CHIP_T, CARRIER = 0.35, (-1.6, -0.8, 6.6, 3.4, 0.635)  # mm, from pcb/make_carrier.py and pcb/assembly.py
COLD_LEN = 7.3                                         # mm, the cooler's cold plate from the carrier's west end (pcb/assembly.py)
# shortcut: the plate is 4.1 mm wide under the 4.2 mm carrier; 0.05 mm a side is below the mesh size and left out
RATING = (3.0, 30.0)                                   # W, K: requirement C5
DIE = (-1.11, 1.33, 1.04, 0.87, 0.203)                 # x, y, length, width, height
NTC = (-0.75, 3.0)                                     # thermistor pad centre on the carrier
SRC_W, SRC_D = 0.020, 0.010
# Sections (x from, x to in mm, waveguide y): demofab dbr_laser(50, 500, 750, 70) placed by its east pin at
# 2070 um facing east (inp_blocks.transmitter), 20 um isolation between sections; soa_sh(300) after 100 um.
TX = {"DBRf": (1.925, 1.975), "GAIN": (1.155, 1.905), "PHASE": (1.065, 1.135), "DBRr": (0.545, 1.045), "SOA": (2.245, 2.545)}
SECTIONS = {**{n: (x0, x1, 0.600) for n, (x0, x1) in TX.items()},
            **{n + "b": (x0 + 1.4, x1 + 1.4, 1.900) for n, (x0, x1) in TX.items()},
            "RSOA": (4.950, 5.250, 1.425)}
with open(os.path.join(HERE, "controller", "channels.csv"), newline="") as f:
    FULL = {r["name"]: float(r["full_scale"]) for r in csv.DictReader(f) if r["kind"].startswith("source")}
CASES = {"demo": {"GAIN": 80, "SOA": 60, "GAINb": 80, "SOAb": 60, "RSOA": 60},   # twin.py's set values, both rows
         "full scale": FULL}
# 2D ridge, assumed (the demo PDK publishes no cross-section): 2 um wide ridge standing 2 um above the
# active layer, heat in the 2 x 0.3 um active layer at its foot; ridge sides lose no heat.
RIDGE_W, RIDGE_H, ACT_T = 0.002, 0.002, 0.0003


def mesh_3d():
    gmsh.initialize(); gmsh.option.setNumber("General.Terminal", 0)
    occ = gmsh.model.occ
    x0, y0, x1, y1, t = CARRIER
    xc = x0 + COLD_LEN                                    # two boxes, so the mesh has an edge where the cold plate ends
    carrier = [occ.addBox(x0, y0, -t, xc - x0, y1 - y0, t), occ.addBox(xc, y0, -t, x1 - xc, y1 - y0, t)]
    chip = occ.addBox(0, 0, 0, 6.65, 2.6, CHIP_T)
    die = occ.addBox(DIE[0], DIE[1], 0, DIE[2], DIE[3], DIE[4])
    src = {n: occ.addBox(a, y - SRC_W / 2, CHIP_T - SRC_D, b - a, SRC_W, SRC_D) for n, (a, b, y) in SECTIONS.items()}
    _, children = occ.fragment([(3, c) for c in carrier], [(3, chip), (3, die)] + [(3, s) for s in src.values()])
    occ.synchronize()
    srcs = {n: children[4 + i][0][1] for i, n in enumerate(src)}
    chip_rest = [tag for _, tag in children[2] if tag not in srcs.values()]
    faces = [f for s in srcs.values() for _, f in gmsh.model.getBoundary([(3, s)], oriented=False)]
    f = gmsh.model.mesh.field
    dist = f.add("Distance"); f.setNumbers(dist, "SurfacesList", faces); f.setNumber(dist, "Sampling", 40)
    thr = f.add("Threshold"); f.setNumber(thr, "InField", dist)
    for k, v in (("SizeMin", 0.006), ("SizeMax", 0.30), ("DistMin", 0.004), ("DistMax", 0.8)):
        f.setNumber(thr, k, v)
    f.setAsBackgroundMesh(thr)
    for k in ("Mesh.MeshSizeFromPoints", "Mesh.MeshSizeFromCurvature", "Mesh.MeshSizeExtendFromBoundary"):
        gmsh.option.setNumber(k, 0)
    gmsh.model.mesh.generate(3)
    tags, xyz, _ = gmsh.model.mesh.getNodes()
    index = np.zeros(int(tags.max()) + 1, int); index[tags.astype(int)] = np.arange(len(tags))
    t, region = [], []
    vols = {"carrier": [tag for c in children[:2] for _, tag in c], "chip": chip_rest, "die": [children[3][0][1]], **{n: [v] for n, v in srcs.items()}}
    for name, entities in vols.items():
        for e in entities:
            _, _, nodes = gmsh.model.mesh.getElements(3, e)
            tets = index[nodes[0].astype(int)].reshape(-1, 4)
            t.append(tets); region += [name] * len(tets)
    gmsh.finalize()
    return MeshTet(xyz.reshape(-1, 3).T, np.vstack(t).T), np.array(region)


def solve_heat(mesh, k, q, fixed, p0, p1):
    """Steady heat: div(k grad T) + q = 0, T = 0 where fixed(x); k, q per element. Returns basis, T."""
    basis = Basis(mesh, p1)
    b0 = basis.with_element(p0)

    @BilinearForm
    def a(u, v, w):
        return w.k * dot(grad(u), grad(v))

    @LinearForm
    def l(v, w):
        return w.q * v

    kk, qq = b0.interpolate(k), b0.interpolate(q)
    A, rhs = a.assemble(basis, k=kk), l.assemble(basis, q=qq)
    return basis, solve(*condense(A, rhs, D=basis.get_dofs(fixed)))


def ridge_correction():
    """Rise of the active layer in a real ridge minus that of the 20 x 10 um source, per W/mm (K mm/W)."""
    rise = {}
    for name in ("ridge", "box"):
        gmsh.initialize(); gmsh.option.setNumber("General.Terminal", 0)
        occ = gmsh.model.occ
        if name == "ridge":
            sub_top = CHIP_T - RIDGE_H                    # the active layer sits at the ridge foot
            sub = occ.addRectangle(-1.3, 0, 0, 2.6, sub_top)
            ridge = occ.addRectangle(-RIDGE_W / 2, sub_top, 0, RIDGE_W, RIDGE_H)
            src = occ.addRectangle(-RIDGE_W / 2, sub_top, 0, RIDGE_W, ACT_T)
            _, ch = occ.fragment([(2, sub), (2, ridge)], [(2, src)])
        else:
            sub = occ.addRectangle(-1.3, 0, 0, 2.6, CHIP_T)
            src = occ.addRectangle(-SRC_W / 2, CHIP_T - SRC_D, 0, SRC_W, SRC_D)
            _, ch = occ.fragment([(2, sub)], [(2, src)])
        occ.synchronize()
        src_tag = ch[-1][0][1]
        f = gmsh.model.mesh.field
        dist = f.add("Distance"); f.setNumbers(dist, "CurvesList", [c for _, c in gmsh.model.getBoundary([(2, src_tag)], oriented=False)])
        thr = f.add("Threshold"); f.setNumber(thr, "InField", dist)
        for k, v in (("SizeMin", 0.0001), ("SizeMax", 0.08), ("DistMin", 0.0005), ("DistMax", 0.5)):
            f.setNumber(thr, k, v)
        f.setAsBackgroundMesh(thr)
        gmsh.model.mesh.generate(2)
        tags, xyz, _ = gmsh.model.mesh.getNodes()
        index = np.zeros(int(tags.max()) + 1, int); index[tags.astype(int)] = np.arange(len(tags))
        t, is_src = [], []
        for _, e in gmsh.model.getEntities(2):
            _, _, nodes = gmsh.model.mesh.getElements(2, e)
            tri = index[nodes[0].astype(int)].reshape(-1, 3)
            t.append(tri); is_src += [e == src_tag] * len(tri)
        gmsh.finalize()
        mesh = MeshTri(xyz.reshape(-1, 3)[:, :2].T, np.vstack(t).T)
        is_src = np.array(is_src)
        area = mesh.p[:, mesh.t]                          # per-element source density for 1 W/mm
        a = 0.5 * np.abs((area[0, 1] - area[0, 0]) * (area[1, 2] - area[1, 0]) - (area[0, 2] - area[0, 0]) * (area[1, 1] - area[1, 0]))
        q = np.where(is_src, 1.0 / a[is_src].sum(), 0.0)
        basis, temp = solve_heat(mesh, np.full(mesh.t.shape[1], K["InP"]), q, lambda x: np.isclose(x[1], 0.0), ElementTriP0(), ElementTriP1())
        mean = (temp[mesh.t].mean(axis=0)[is_src] * a[is_src]).sum() / a[is_src].sum()     # P1: element mean = node mean
        rise[name] = (mean, basis, temp)
    return rise["ridge"][0] - rise["box"][0], rise["ridge"]


def cooler(cold, hot, load=None):
    """The cooler between these face temperatures (degC): current (A), voltage (V), heat taken from the cold face (W).
    With a load (W): the current that carries it, nan if the driver's limits do not allow it. Without: the most it takes."""
    a, r = T["tec_seebeck"], T["tec_resistance"]
    most = min(T["tec_limit"], (T["tec_vlimit"] - a * (hot - cold)) / r, a * (cold + 273.15) / r)   # current limit, voltage limit, the cooler's own best
    short = lambda i: heat_pumped(i, cold, hot) - load
    i = most if load is None else brentq(short, 0, most) if short(most) >= 0 else float("nan")
    return i, a * (hot - cold) + i * r, heat_pumped(i, cold, hot)


def main():
    mesh, region = mesh_3d()
    vol = np.abs(np.linalg.det(np.stack([mesh.p[:, mesh.t[i]] - mesh.p[:, mesh.t[0]] for i in (1, 2, 3)], axis=-1).transpose(1, 0, 2))) / 6
    k = np.select([region == "carrier", region == "die"], [K["AlN"], K["Si"]], K["InP"])
    corr, (_, rbasis, rtemp) = ridge_correction()
    probes = {"thermistor": (NTC[0], NTC[1], 0.0)}
    results, maps = {}, {}
    for case, ma in CASES.items():
        power = {n: ma.get(n, 0.0) * 1e-3 * T["diode_voltage"] for n in SECTIONS}
        q = np.zeros(len(region))
        for n, p in power.items():
            q[region == n] = p / vol[region == n].sum()
        q[region == "die"] = DIE_POWER / vol[region == "die"].sum()
        on_plate = lambda x: np.isclose(x[2], -CARRIER[4]) & (x[0] < CARRIER[0] + COLD_LEN + 1e-6)
        basis, temp = solve_heat(mesh, k, q, on_plate, ElementTetP0(), ElementTetP1())
        cell = temp[mesh.t].mean(axis=0)
        ntc = (basis.probes(np.array(probes["thermistor"])[:, None]) @ temp)[0]
        section = {n: (cell[region == n] * vol[region == n]).sum() / vol[region == n].sum() + power[n] / (SECTIONS[n][1] - SECTIONS[n][0]) * corr
                   for n in SECTIONS if power[n] > 0}
        heat = sum(power.values()) + DIE_POWER
        cold = 25.0 - ntc                                    # cooler face when the thermistor reads 25 degC
        at = lambda hot: cooler(cold, hot, heat + T["leak"] * (hot - cold))[:2]     # the carrier's leak from the air is the cooler's too
        results[case] = dict(heat=heat, ntc=ntc, cold=cold, section=section, tec=at(T["ambient"]), rated=at(cold + RATING[1]), power=power)
        maps[case] = (basis, temp, ntc)
    write(results, corr, mesh)
    plot(maps, rbasis, rtemp, results)


def write(results, corr, mesh):
    lines = ["# Heat in chip and carrier (thermal_sim.py)", "",
             "%d tetrahedra. Ridge rise added to every section: %.1f K per W/mm. Thermistor held at 25.00 degC." % (mesh.t.shape[1], corr), ""]
    for case, r in results.items():
        lines += ["## %s: %.2f W into the cooler's cold face (chip %.2f W, amplifier die %.2f W)" % (case, r["heat"], r["heat"] - DIE_POWER, DIE_POWER), "",
                  "| Section | Power | Temperature |", "|---|---|---|"]
        lines += ["| %s | %.0f mW | %.1f degC |" % (n, r["power"][n] * 1e3, 25.0 + t - r["ntc"]) for n, t in sorted(r["section"].items(), key=lambda kv: -kv[1])]
        lasers = [n for n in ("GAIN", "GAINb") if n in r["section"]]
        lines += ["", "- Cooler face %.2f degC, hot side %.0f degC: cooler current %.2f A of %.1f A, %.2f V of %.1f V." % (r["cold"], T["ambient"], r["tec"][0], T["tec_limit"], r["tec"][1], T["tec_vlimit"]),
                  "- Hot side %.0f K above the cooler face: %.2f A, %.2f V." % (RATING[1], *r["rated"])]
        if len(lasers) == 2:
            d = r["section"]["GAIN"] - r["section"]["GAINb"]
            lines += ["- Laser 1 minus laser 2 gain section: %+.2f K, %+.3f nm at %.1f nm/K." % (d, d * T["wavelength_drift"] * 1e9, T["wavelength_drift"] * 1e9)]
        lines += ["- %s: the cooler carries it inside the driver's limits at both." % ("OK" if np.isfinite(r["tec"] + r["rated"]).all() else "FAIL"), ""]
    i, v, w = cooler(25.0, 25.0 + RATING[1])
    lines += ["## Cooler rating: %.0f W at %.0f K" % RATING, "",
              "- Cold face 25 degC, hot side %.0f degC: at most %.2f W at %.2f A and %.2f V (driver limits %.1f A, %.1f V);" % (25.0 + RATING[1], w, i, v, T["tec_limit"], T["tec_vlimit"]),
              "  %.2f W of it is the carrier's leak from the air." % (T["leak"] * RATING[1]),
              "- %s: the cooler takes %.0f W at a %.0f K difference inside the driver's limits." % ("OK" if w >= RATING[0] else "FAIL", *RATING), ""]
    with open(os.path.join(OUT, "thermal.txt"), "w") as f:
        f.write("\n".join(lines))
    print("\n".join(lines))
    if any(l.startswith("- FAIL") for l in lines):
        sys.exit("thermal_sim: the cooler does not carry the heat inside the driver's limits")


def plot(maps, rbasis, rtemp, results):
    fig = plt.figure(figsize=(15, 8.4))
    gs = fig.add_gridspec(2, 2, width_ratios=(2.6, 1), hspace=0.3, wspace=0.28)
    for row, case in enumerate(maps):
        basis, temp, ntc = maps[case]
        # the top surfaces as seen from above: chip top, die top, carrier top elsewhere (mesh nodes, no probing)
        x, y, z = basis.mesh.p
        under = lambda x0, y0, w, h: (x > x0 + 1e-6) & (x < x0 + w - 1e-6) & (y > y0 + 1e-6) & (y < y0 + h - 1e-6)
        seen = (np.isclose(z, CHIP_T) | np.isclose(z, DIE[4]) & under(*DIE[:4])
                | np.isclose(z, 0) & ~under(0, 0, 6.65, 2.6) & ~under(*DIE[:4]))
        tri = matplotlib.tri.Triangulation(x[seen], y[seen])
        cx, cy = tri.x[tri.triangles].mean(1), tri.y[tri.triangles].mean(1)
        on_chip = (cx > 0) & (cx < 6.65) & (cy > 0) & (cy < 2.6)
        tri.set_mask(~(on_chip | (cx > CARRIER[0]) & (cx < CARRIER[2]) & (cy > CARRIER[1]) & (cy < CARRIER[3])))   # hull slivers
        ax = fig.add_subplot(gs[row, 0])
        im = ax.tripcolor(tri, temp[seen] + 25.0 - ntc, shading="gouraud", cmap="inferno")
        ax.add_patch(plt.Rectangle((0, 0), 6.65, 2.6, fill=False, ec="0.7", lw=0.8))
        ax.add_patch(plt.Rectangle(DIE[:2], DIE[2], DIE[3], fill=False, ec="0.7", lw=0.8, ls="--"))
        ax.axvline(CARRIER[0] + COLD_LEN, color="c", lw=0.8, ls=":"); ax.text(CARRIER[0] + COLD_LEN - 0.05, -0.75, "cold plate ends", color="c", fontsize=8, ha="right")
        ax.text(DIE[0] + DIE[2] / 2, DIE[1] - 0.15, "amplifier die", color="0.8", fontsize=8, ha="center", va="top")
        ax.plot(*NTC, "o", mfc="none", mec="c", ms=8); ax.text(NTC[0] + 0.15, NTC[1], "thermistor, held at 25.00", color="c", fontsize=8, va="center")
        for text, xx, yy in (("laser 1", 1.26, 0.35), ("booster 1", 2.4, 0.35), ("laser 2", 2.66, 2.15), ("booster 2", 3.8, 2.15), ("receive amplifier", 5.1, 1.2)):
            ax.text(xx, yy, text, color="0.85", fontsize=8, ha="center", va="center")
        ax.set_xlim(-1.7, 6.75); ax.set_ylim(-0.9, 3.5); ax.set_aspect("equal"); ax.set_facecolor("0.15")
        ax.set_xlabel("x, mm (chip frame)"); ax.set_ylabel("y, mm")
        ax.set_title("%s, %.2f W: chip, die and carrier tops, degC (20 um sources, without the ridge rise)" % (case, results[case]["heat"]), fontsize=10)
        fig.colorbar(im, ax=ax, fraction=0.025, pad=0.01)
    ax = fig.add_subplot(gs[0, 1])
    m = rbasis.mesh
    im = ax.tripcolor(m.p[0] * 1e3, (m.p[1] - CHIP_T) * 1e3, m.t.T, rtemp, shading="gouraud", cmap="inferno")
    ax.set_xlim(-6, 6); ax.set_ylim(-(RIDGE_H + 0.008) * 1e3, 0.3); ax.set_aspect("equal"); ax.set_facecolor("0.85")
    ax.set_xlabel("um"); ax.set_ylabel("um below chip top")
    ax.set_title("One ridge at 1 W/mm (assumed shape),\nK above the cooler face", fontsize=10)
    fig.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
    ax = fig.add_subplot(gs[1, 1])
    names = [n for n in SECTIONS if n in results["full scale"]["section"]]
    yy = np.arange(len(names))
    for dy, (case, color) in zip((-0.2, 0.2), (("demo", "tab:blue"), ("full scale", "tab:red"))):
        r = results[case]
        ax.barh(yy + dy, [25 + r["section"][n] - r["ntc"] - 25 if n in r["section"] else 0 for n in names], 0.38, left=25, color=color, label=case)
    ax.set_yticks(yy, names); ax.invert_yaxis(); ax.set_xlim(25, None); ax.grid(axis="x", alpha=0.3)
    ax.set_xlabel("degC, with the ridge rise"); ax.legend(fontsize=8, loc="lower right")
    ax.set_title("Each driven section", fontsize=10)
    fig.savefig(os.path.join(OUT, "thermal.png"), dpi=130, bbox_inches="tight")


if __name__ == "__main__":
    main()
