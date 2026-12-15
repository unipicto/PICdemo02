"""Repository images: system block diagram, hero picture and the 1280 x 640 social preview.

    python images/make_figures.py   ->  images/block_diagram.png, images/hero.png, images/social_preview.png

Uses images already in the repository (chip layout, stack renders from images/render_stack.py, eye diagram,
error-ratio curve, twin run); run build.sh images first if the renders are missing.
"""
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch, Rectangle

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
INK, MUTED = "#1f2328", "#59636e"
PAPER, ACCENT = "#071318", "#3fd0c9"                  # hero and social preview: dark teal sheet, teal accent
C = {"pc": ("#f4f5f7", "#6e7781"), "ctl": ("#eaf1fb", "#2f6db5"), "chip": ("#e8f5ef", "#23845f"),
     "opt": ("#fdf1e9", "#c0622a"), "twin": ("#f2edfa", "#6a4fa3"), "data": ("#fbeaee", "#b03a57")}
plt.rcParams.update({"font.family": "DejaVu Sans", "text.color": INK})


def box(ax, x, y, w, h, kind, title, lines=(), title_size=12.5, line_size=10.5, fill=None, lw=1.6):
    face, edge = C[kind]
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0,rounding_size=1.2", fc=fill or face, ec=edge, lw=lw))
    ax.text(x + 1.6, y + h - 1.8, title, fontsize=title_size, weight="bold", va="top", color=edge if fill else INK)
    for i, t in enumerate(lines):
        ax.text(x + 1.6, y + h - 5.4 - 3.1 * i, t, fontsize=line_size, va="top", color=MUTED)


def arrow(ax, a, b, color, label=None, both=False, ls="-", lw=2.0, off=(0, 1.2), size=9.5):
    ax.add_patch(FancyArrowPatch(a, b, arrowstyle="<|-|>" if both else "-|>", mutation_scale=13, color=color, lw=lw, ls=ls,
                                 shrinkA=0, shrinkB=0))
    if label:
        ax.text((a[0] + b[0]) / 2 + off[0], (a[1] + b[1]) / 2 + off[1], label, fontsize=size, ha="center", va="bottom", color=color)


def block_diagram(path):
    fig = plt.figure(figsize=(16, 11.4), dpi=110)
    ax = fig.add_axes((0, 0, 1, 1)); ax.set_xlim(0, 160); ax.set_ylim(-18, 96); ax.axis("off")
    ax.text(3, 92.5, "PICdemo02: system", fontsize=20, weight="bold", va="top")
    ax.text(3, 87.6, "What runs where. Control above, the 10 Gb/s data path in the middle, the digital twin of the same control code below.", fontsize=12, color=MUTED, va="top")

    box(ax, 3, 52, 21, 30, "pc", "Host PC", ["terminal, 115200 Bd,", "or TCP port 5025:", "set · start · stop", "status · read · link", "", "probe-rs: flash, debug"])

    # controller board
    box(ax, 30, 31, 66, 53, "ctl", "Controller board", fill="#f7faff", title_size=13.5)
    ax.text(30 + 1.6, 31 + 53 - 5.4, "4 layers · 134 x 130 mm · autorouted, not yet reviewed", fontsize=10, color=MUTED, va="top")
    box(ax, 33, 64, 26, 12, "ctl", "Programmer / debugger", ["CMSIS-DAP + serial", "USB-C \"DEBUG\""], 11, 9.5)
    box(ax, 33, 48, 26, 13.5, "ctl", "Processor", ["Rust, Embassy, 10 ms loop", "USB-C \"TARGET\"", "Ethernet module"], 11, 9.5)
    box(ax, 33, 34, 26, 11, "ctl", "Supplies", ["12 V in; quiet 5 V rails", "off until enabled"], 11, 9.5)
    box(ax, 63, 64, 30, 12, "ctl", "Set-point converters", ["4 x 4 ch, 16 bit"], 11, 9.5)
    box(ax, 63, 48, 30, 13.5, "ctl", "11 current sources", ["0-150 mA, bound at 135 %", "2 bias amps, 0 to -8.1 V"], 11, 9.5)
    box(ax, 63, 34, 30, 11, "ctl", "Read-out and cooler", ["8 ch, 16 bit read-out", "cooler driver, 1.5 A"], 11, 9.5)

    # chip board
    box(ax, 102, 31, 28, 53, "chip", "Chip board", fill="#f6fcf9", title_size=13.5)
    ax.text(102 + 1.6, 31 + 53 - 5.4, "34 x 60 mm, rule check at zero", fontsize=10, color=MUTED, va="top")
    box(ax, 104.5, 52, 23, 24, "chip", "InP chip, 6.7 x 2.6 mm",
        ["2 transmitters:", " DBR laser, booster,", " MZ modulator, monitor", "receiver:", " amplifier, 1x4 AWG,", " 4 photodiodes"], 10.5, 9.2)
    box(ax, 104.5, 34, 23, 15, "chip", "Around the chip", ["AlN carrier on cooler,", "thermistor, amplifier die", "6 SMA on the board"], 10.5, 9.2)

    # optics, simulated
    box(ax, 136, 31, 21, 53, "opt", "Fibre link", ["(simulated)", "", "lens-array", "connector", "", "40 km", "single-mode", "fibre", "", "eye diagram,", "error ratio vs", "802.3 limits"], 13.5, 10.5)

    arrow(ax, (24, 70), (33, 70), C["ctl"][1], "USB-C", both=True)
    arrow(ax, (24, 56), (33, 56), C["ctl"][1], "USB-C, net", both=True)
    arrow(ax, (46, 64), (46, 61.5), C["ctl"][1], "SWD", off=(3.2, -1.2))
    arrow(ax, (59, 56), (63, 70), C["ctl"][1], both=False)
    arrow(ax, (59, 52), (63, 40), C["ctl"][1], both=True)
    arrow(ax, (78, 64), (78, 61.5), C["ctl"][1])
    arrow(ax, (93, 55), (104.5, 62), C["chip"][1], "headers", off=(-3.5, 0.8))
    arrow(ax, (104.5, 41), (93, 41), C["chip"][1], "PD, NTC", off=(0, 0.6))
    arrow(ax, (127.5, 64), (136, 64), C["opt"][1], "1550 nm", both=True, lw=3)

    # line card: the data path, beside the control path
    D = C["data"][1]
    box(ax, 3, 10.5, 21, 18, "pc", "Ethernet partner", ["a switch, a PC,", "or a second set;", "10 Gb/s by fibre", "or copper cable"])
    box(ax, 30, 10.5, 100, 18, "data", "Line card", fill="#fef8f9", title_size=13.5)
    ax.text(30 + 24, 10.5 + 18 - 2.3, "4 layers · 84 x 44 mm · fast lines laid by rule · never built", fontsize=10, color=MUTED, va="top")
    box(ax, 33, 13.5, 22, 9.5, "data", "Module cage", ["pluggable, no processor"], 11, 9.5)
    box(ax, 61, 13.5, 24, 9.5, "data", "Retimer", ["2 channels, eye monitor"], 11, 9.5)
    box(ax, 91, 13.5, 21, 9.5, "data", "Modulator driver", ["2 V into 50 ohm"], 11, 9.5)
    arrow(ax, (24, 18.2), (33, 18.2), D, both=True, lw=3)
    arrow(ax, (55, 18.2), (61, 18.2), D, both=True)
    arrow(ax, (85, 18.2), (91, 18.2), D)
    arrow(ax, (106, 23), (106, 31), D, "RF_in", off=(3.4, -1.6))
    ax.plot([122, 122, 73], [31, 11.9, 11.9], color=D, lw=2.0)                           # from the chip's receiver, under the driver
    arrow(ax, (73, 11.9), (73, 13.5), D)
    ax.text(123.2, 21, "RX_P, RX_N", fontsize=9.5, color=D, rotation=90, ha="left", va="center")
    arrow(ax, (40, 31), (40, 28.5), C["ctl"][1], "12 V, bus, enable", off=(8.6, -1.3))

    # digital twin
    box(ax, 3, -15, 154, 23, "twin", "Digital twin", fill="#faf7fe", title_size=13.5)
    box(ax, 6, -12, 42, 13.5, "twin", "Same control code", ["firmware/src/lib.rs on the PC", "(firmware/examples/twin.rs)"], 11, 9.5)
    box(ax, 58, -12, 46, 13.5, "twin", "Board and chip models", ["converters, current sources, cooler, thermistor,", "laser, monitor photodiode, line card bus"], 11, 9.5)
    box(ax, 114, -12, 40, 13.5, "twin", "Link model", ["operating point -> eye,", "error ratio (link_sim.py)"], 11, 9.5)
    arrow(ax, (48, -4), (58, -4), C["twin"][1], "set points", both=False, off=(0, 0.5), size=9)
    arrow(ax, (58, -8.5), (48, -8.5), C["twin"][1], "readings", off=(0, 0.5), size=9)
    arrow(ax, (104, -5.5), (114, -5.5), C["twin"][1])
    ax.plot([33, 27, 27], [50, 50, 4], color=C["twin"][1], lw=1.6, ls=(0, (4, 3)))     # down the gap beside the board
    arrow(ax, (27, 4), (27, 1.5), C["twin"][1], lw=1.6)
    ax.text(26, 36, "same code", fontsize=9.5, color=C["twin"][1], rotation=90, ha="right", va="center")
    fig.savefig(path, facecolor="white")
    plt.close(fig)


def panel(fig, rect, img, title=None, sub=None, fit="cover", card=False):
    """Image in a fixed frame: "cover" crops it to fill the frame, "contain" fits it whole on a light card."""
    im = plt.imread(os.path.join(ROOT, img)) if isinstance(img, str) else img
    fw, fh = fig.get_size_inches()
    frame = rect[2] * fw / (rect[3] * fh)                 # frame aspect, width / height
    h, w = im.shape[:2]
    if fit == "cover":
        if w / h > frame:
            cut = int((w - h * frame) / 2); im = im[:, cut:w - cut]
        else:
            cut = int((h - w / frame) / 2); im = im[cut:h - cut]
    outer = rect
    if card:                                              # rounded white card behind a plot with a white background
        fig.patches.append(FancyBboxPatch(rect[:2], rect[2], rect[3], boxstyle="round,pad=0,rounding_size=0.008",
                                          transform=fig.transFigure, fc="white", ec="none", zorder=0))
        pad = 0.006
        rect = (rect[0] + pad, rect[1] + 2 * pad, rect[2] - 2 * pad, rect[3] - 4 * pad)
    ax = fig.add_axes(rect, zorder=2)                     # above the card, which the figure draws after its axes
    ax.imshow(im, aspect="auto" if fit == "cover" else "equal", interpolation="lanczos")
    ax.axis("off")
    if title:
        fig.text(outer[0], outer[1] + outer[3] + 0.05, title, fontsize=15, weight="bold", color=ACCENT, va="bottom")
        fig.text(outer[0], outer[1] + outer[3] + 0.018, sub, fontsize=11, color="#9aa4ae", va="bottom")


def crop(img, box):
    im = plt.imread(os.path.join(ROOT, img))
    h, w = im.shape[:2]
    return im[int(box[1] * h):int(box[3] * h), int(box[0] * w):int(box[2] * w)]


def hero(path, social=False):
    """Dark teal sheet: the whole assembly large, its ports beside it. (PICdemo01's sheet is grey-black with the chip large.)"""
    fig = plt.figure(figsize=(16, 8), dpi=80 if social else 100, facecolor=PAPER)
    chip = crop("inp_blocks.png", (0.04, 0.15, 0.99, 0.84))
    eye = crop("results/eye_transmitter.png", (0.5, 0.0, 1.0, 1.0))
    if social:                                            # 1280 x 640, text large enough for a link card
        fig.text(0.04, 0.9, "PICdemo02", fontsize=44, weight="bold", color="#e6edf3", va="top")
        fig.patches.append(Rectangle((0.04, 0.775), 0.07, 0.008, transform=fig.transFigure, fc=ACCENT, ec="none"))
        fig.text(0.04, 0.75, "InP transceiver demonstrator with a network port,\na 10 Gb/s data path and a standard fibre connector",
                 fontsize=19, color="#9aa4ae", va="top", linespacing=1.4)
        panel(fig, (0.04, 0.06, 0.52, 0.47), "images/stack_assembled.png")
        panel(fig, (0.60, 0.53, 0.36, 0.41), "images/stack_ports.png")
        panel(fig, (0.60, 0.06, 0.36, 0.41), "images/stack_network.png")
    else:
        fig.text(0.03, 0.95, "PICdemo02", fontsize=30, weight="bold", color="#e6edf3", va="top")
        fig.patches.append(Rectangle((0.03, 0.868), 0.05, 0.006, transform=fig.transFigure, fc=ACCENT, ec="none"))
        fig.text(0.215, 0.935, "an InP transceiver demonstrator with a network port, a 10 Gb/s data path and a standard fibre connector",
                 fontsize=15, color="#9aa4ae", va="top")
        top, bottom, h, w, gap = 0.76, 0.05, 0.29, 0.175, 0.02        # right: two columns, two rows
        x1 = 0.97 - 2 * w - gap
        panel(fig, (0.03, bottom, x1 - 0.03 - 0.03, top - bottom), "images/stack_assembled.png", "Three boards on one plate", "controller on the chip board, line card, fibre connector; 3D assembly")
        panel(fig, (x1, top - h, w, h), "images/stack_network.png", "Network", "Ethernet, USB, 12 V")
        panel(fig, (x1 + w + gap, top - h, w, h), "images/stack_ports.png", "Data and fibre", "module cage, 12-fibre adaptor")
        panel(fig, (x1, bottom, w, h), chip, "Chip", "2 transmitters, 1 receiver")
        panel(fig, (x1 + w + gap, bottom, w, h), eye, "Eye", "after 40 km, simulated", fit="contain", card=True)
    fig.savefig(path, facecolor=fig.get_facecolor())
    plt.close(fig)


if __name__ == "__main__":
    block_diagram(os.path.join(HERE, "block_diagram.png"))
    hero(os.path.join(HERE, "hero.png"))
    hero(os.path.join(HERE, "social_preview.png"), social=True)
    im = plt.imread(os.path.join(HERE, "social_preview.png"))
    assert im.shape[:2] == (640, 1280), im.shape          # GitHub's social preview size
    print("OK: block_diagram.png, hero.png, social_preview.png")
