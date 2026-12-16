"""Labels on the pulled-apart cooler view of images/render_stack.py (mode "cooler").

    python images/stack_post.py <render.png> <labels.json> <out.png>

Blender gives the place of each part's end face in the picture (labels.json); the text is drawn in 2D so it
stays sharp, as images/chip_post.py does for the chip.
"""
import json
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

TITLE = "PICdemo02: the stack under the chip, pulled apart"
NOTE = ("Drawn from pcb/assembly.py. Assembled, the cooler is 0.9 mm high and lies hidden in the board's notch; the carrier's top is level with the board's.\n"
        "Pellet grid and pad size are drawn, not taken from the maker's drawing; the cooler's leads are not drawn.")


def main(src, labels, out):
    img = plt.imread(src)
    h, w = img.shape[:2]
    f = h / 1200                                       # type sized for a 1200-high picture
    fig = plt.figure(figsize=(w / 100, h / 100), dpi=100)
    ax = fig.add_axes((0, 0, 1, 1)); ax.imshow(img); ax.set_xlim(0, w); ax.set_ylim(h, 0); ax.axis("off")
    labs = json.load(open(labels))["labels"]
    column = {1: max(l["x"] for l in labs if l["side"] > 0) + 0.035 * w, -1: min(l["x"] for l in labs if l["side"] < 0) - 0.035 * w}
    for lab in labs:                                   # one column a side, so the leaders run level and never cross
        tx = column[lab["side"]]
        ax.plot([lab["x"], tx], [lab["y"], lab["y"]], color="#c9d1d9", lw=1.0 * f, alpha=0.8)
        ax.plot(lab["x"], lab["y"], "o", color="#c9d1d9", ms=4 * f)
        ax.text(tx + lab["side"] * 0.006 * w, lab["y"], lab["text"], color="#e6edf3", fontsize=17 * f, va="center", ha="left" if lab["side"] > 0 else "right",
                bbox=dict(boxstyle="round,pad=0.25", fc="#0d1117", ec="none", alpha=0.75))
    ax.text(0.03 * w, 0.06 * h, TITLE, color="#e6edf3", fontsize=26 * f, weight="bold", va="top")
    ax.text(0.03 * w, 0.94 * h, NOTE, color="#8b949e", fontsize=13 * f, va="center")
    fig.savefig(out, dpi=100)
    plt.close(fig)
    print("OK:", out)


if __name__ == "__main__":
    main(*sys.argv[1:4])
