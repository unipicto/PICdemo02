"""Bond diagram for the wire bonder, from the same tables the layouts are made from.

    .venv\\Scripts\\python.exe pcb/bond_diagram.py   -> pcb/drawings/bond_diagram.pdf, .png

Reads ../pads.csv (chip pads), fingers.csv (board fingers) and bonds.csv (every wire, numbered
here in file order). Chip coordinates: um, origin at the chip's south-west corner.
"""
import csv
import os
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
rows = lambda name: list(csv.DictReader(open(os.path.join(HERE, name), encoding="utf-8")))
pads, fingers, bonds = rows("../pads.csv"), rows("fingers.csv"), rows("bonds.csv")
CHIP, CARRIER, DIE = (0, 0, 6650, 2600), (-1600, -800, 6600, 3400), (-1110, 1330, -70, 2200)       # as make_carrier.py

fig, ax = plt.subplots(figsize=(16.5, 11.7))               # A3 landscape
for (x0, y0, x1, y1), colour, label in ((CARRIER, "#f3ead2", "carrier"), (CHIP, "#dfe7f2", "chip"), (DIE, "#e6d9ee", "amplifier die")):
    ax.add_patch(Rectangle((x0, y0), x1 - x0, y1 - y0, fc=colour, ec="k", lw=0.8))
    ax.text(x0 + 60, y1 - 60, label, va="top", fontsize=9, style="italic")
for p in pads:
    x, y = float(p["x_um"]), float(p["y_um"])
    ax.add_patch(Rectangle((x - 40, y - 40), 80, 80, fc="#c9a227", ec="k", lw=0.4))
    north = y > CHIP[3] / 2
    west = x < 400 and 400 < y < 2200
    ax.text(x + (90 if west else 0), y + (0 if west else -75 if north else 75), p["name"], fontsize=5.5, rotation=0 if west else 90,
            ha="left" if west else "center", va="center" if west else "top" if north else "bottom")
for f in fingers:
    x, y = float(f["x_mm"]) * 1000, float(f["y_mm"]) * 1000
    w, h = (1000, 200) if f["side"] in "WE" else (200, 1000)
    ax.add_patch(Rectangle((x - w / 2, y - h / 2), w, h, fc="#d98c5f", ec="k", lw=0.4))
    out = {"S": (0, -560, 90, "center", "top"), "N": (0, 560, 90, "center", "bottom"), "W": (-640, 0, 0, "right", "center"), "E": (560, 0, 0, "left", "center")}[f["side"]]
    ax.text(x + out[0], y + out[1], f["name"], fontsize=6, rotation=out[2], ha=out[3], va=out[4])
for n, b in enumerate(bonds, 1):
    x1, y1, x2, y2 = (float(b[k]) for k in ("x1_um", "y1_um", "x2_um", "y2_um"))
    double = b["wires"] == "2"
    ax.plot([x1, x2], [y1, y2], color="#b00020" if double else "#1a1a1a", lw=1.6 if double else 0.7, solid_capstyle="round")
    ax.plot([x1, x2], [y1, y2], "o", ms=1.8, color="k")
    ax.text((x1 + x2) / 2 + 22, (y1 + y2) / 2, str(n), fontsize=4.5, color="#00308f", ha="left", va="center")
ax.plot([], [], color="#b00020", lw=1.6, label="two wires side by side")
ax.plot([], [], color="#1a1a1a", lw=0.7, label="one wire")
ax.legend(loc="upper left", fontsize=8, frameon=False)
ax.set_aspect("equal"); ax.set_xlim(-3700, 7300); ax.set_ylim(-2900, 5700)
ax.set_xlabel("x, um (chip coordinates)"); ax.set_ylabel("y, um")
ax.set_title("PICdemo02 bond diagram: %d bond positions, numbers = row in pcb/bonds.csv; 25 um gold wire; wedge on the pad first, then on the lower surface" % len(bonds), fontsize=10)
os.makedirs(os.path.join(HERE, "drawings"), exist_ok=True)
for ext in ("pdf", "png"):
    fig.savefig(os.path.join(HERE, "drawings", "bond_diagram." + ext), dpi=200, bbox_inches="tight")
assert all(float(b["length_mm"]) <= 2.5 for b in bonds), "a wire is longer than 100 wire diameters (2.5 mm)"
print("OK: bond_diagram.pdf, %d bonds, %d pads, %d fingers" % (len(bonds), len(pads), len(fingers)))
