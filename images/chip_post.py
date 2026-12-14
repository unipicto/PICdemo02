"""Glow and labels on the chip renders of images/render_chip.py.

    python images/chip_post.py <render.png> <labels.json> <out.png> [--plain]

The emission-only render must sit beside it as <render>_light.png (render_chip.py writes both).

--plain: glow only (video frames get their captions elsewhere). Labels are drawn in 2D so they stay sharp:
Blender gives each block's position in the picture (labels.json), this script places text and a leader.
"""
import json
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from scipy.ndimage import gaussian_filter

# label offset from its block, in fractions of the picture height (x right, y up)
OFFSET = {
    "laser 1": (-0.02, -0.16), "booster 1": (0.0, -0.17), "modulator 1": (0.04, -0.16),
    "laser 2": (-0.03, 0.12), "booster 2": (0.0, 0.13), "modulator 2": (-0.03, 0.15),
    "receive amplifier": (0.10, -0.30), "demultiplexer": (-0.10, 0.05), "photodiodes": (-0.06, -0.12),
    "TX1 out": (0.0, -0.10), "RX in": (0.07, -0.02), "TX2 out": (0.0, 0.10),
}
TITLE = "PICdemo02 chip: two transmitters and a receiver on 6.7 x 2.6 mm of InP"
KEY = [((1.0, 0.55, 0.12), "transmitted: steady from laser and booster, data pulses after the modulator"),
       ((0.2, 0.85, 1.0), "received: through the amplifier into the demultiplexer"),
       ((1.0, 0.85, 0.2), "one colour per wavelength channel, to its photodiode")]
NOTE = ("Drawn from the layout file. Waveguides widened for visibility, heights not to scale; "
        "the colours are a code: the light is infrared (1550 nm).")


def glow(img, light):
    """Adds a halo made from the emission-only render, so only the light glows."""
    bright = light[..., :3]
    h = img.shape[0]
    halo = 0.9 * gaussian_filter(bright, (h / 400, h / 400, 0)) + 0.6 * gaussian_filter(bright, (h / 90, h / 90, 0))
    return np.clip(img[..., :3] + halo, 0, 1)


def main(src, labels, out, plain=False):
    img = glow(plt.imread(src), plt.imread(src.replace(".png", "_light.png") if "_light" not in src else src))
    h, w = img.shape[:2]
    fig = plt.figure(figsize=(w / 100, h / 100), dpi=100)
    ax = fig.add_axes((0, 0, 1, 1)); ax.imshow(img); ax.set_xlim(0, w); ax.set_ylim(h, 0); ax.axis("off")
    if not plain:
        f = h / 1080                                   # type sized for a 1080-high picture
        for lab in json.load(open(labels))["labels"]:
            dx, dy = OFFSET.get(lab["text"], (0, 0.1))
            tx, ty = lab["x"] + dx * h, lab["y"] - dy * h
            ax.plot([lab["x"], tx], [lab["y"], ty], color="#c9d1d9", lw=0.8 * f, alpha=0.8)
            ax.plot(lab["x"], lab["y"], "o", color="#c9d1d9", ms=3 * f)
            ax.text(tx, ty, lab["text"], color="#e6edf3", fontsize=15 * f, ha="center", va="bottom" if dy > 0 else "top",
                    bbox=dict(boxstyle="round,pad=0.25", fc="#0d1117", ec="none", alpha=0.75))
        ax.text(0.03 * w, 0.06 * h, TITLE, color="#e6edf3", fontsize=22 * f, weight="bold", va="top")
        for i, (c, text) in enumerate(KEY):
            y = 0.125 * h + i * 0.036 * h
            ax.plot([0.03 * w, 0.06 * w], [y, y], color=c, lw=4 * f, solid_capstyle="round")
            ax.text(0.07 * w, y, text, color="#c9d1d9", fontsize=13 * f, va="center")
        ax.text(0.03 * w, 0.95 * h, NOTE, color="#8b949e", fontsize=11 * f, va="center")
    fig.savefig(out, dpi=100)
    plt.close(fig)
    print("OK:", out)


if __name__ == "__main__":
    a = [x for x in sys.argv[1:] if x != "--plain"]
    main(a[0], a[1], a[2], "--plain" in sys.argv)
