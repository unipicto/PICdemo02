"""Short portrait video for social media (1080 x 1920, 24 fps, captions, no sound) from the project's own figures.

    python images/make_video.py  ->  images/_build/picdemo02_video.mp4

Needs ffmpeg on the PATH and the chip animation frames from images/render_chip.py
(`blender ... -- images/_build/chipframes/f frames 1080 720 96`). Numbers in the captions are read from
results/ where they change with the models; everything shown is simulated, and the end card says so.
"""
import os
import re
import shutil
import subprocess
import sys

import matplotlib
import matplotlib.pyplot as plt
import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from chip_post import glow

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
BUILD = os.path.join(HERE, "_build")
W, H, FPS, FADE = 1080, 1920, 24, 8
BG, INK, DIM, ACCENT = (13, 17, 23), (230, 237, 243), (139, 148, 158), (255, 160, 60)
FONT_DIR = os.path.join(os.path.dirname(matplotlib.__file__), "mpl-data", "fonts", "ttf")
BOLD = lambda size: ImageFont.truetype(os.path.join(FONT_DIR, "DejaVuSans-Bold.ttf"), size)
REG = lambda size: ImageFont.truetype(os.path.join(FONT_DIR, "DejaVuSans.ttf"), size)


def summary(label):
    """A value from results/summary.md by the start of its row label."""
    text = open(os.path.join(ROOT, "results", "summary.md"), encoding="utf-8").read()
    return float(re.search(r"^\| " + re.escape(label) + r"[^|]*\| ([-\d.]+) \|", text, re.M).group(1))


def thermal(pattern):
    return float(re.search(pattern, open(os.path.join(ROOT, "results", "thermal.txt"), encoding="utf-8").read(), re.S).group(1))


def wrap(draw, text, font, width):
    lines, line = [], ""
    for word in text.split():
        test = (line + " " + word).strip()
        if draw.textlength(test, font=font) > width and line:
            lines.append(line); line = word
        else:
            line = test
    return lines + [line]


def card(img, light):
    """A figure on a rounded card; light figures (white plots) get a white card, renders none."""
    img = img.convert("RGB")
    if not light:
        return img
    pad = 24
    out = Image.new("RGB", (img.width + 2 * pad, img.height + 2 * pad), (255, 255, 255))
    out.paste(img, (pad, pad))
    return out


def frame(title, sub, picture, t, zoom=0.06):
    """One frame: caption on top, picture in the middle (slow zoom over the scene, t in 0..1), footer."""
    f = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(f)
    y = 150
    for line in wrap(d, title, BOLD(62), W - 120):
        d.text((60, y), line, font=BOLD(62), fill=INK); y += 78
    y += 14
    for line in wrap(d, sub, REG(36), W - 120):
        d.text((60, y), line, font=REG(36), fill=DIM); y += 48
    if picture is not None:
        box_w, box_h, top = W - 80, 1080, 640
        s = min(box_w / picture.width, box_h / picture.height) * (1 + zoom * t)
        pic = picture.resize((int(picture.width * s), int(picture.height * s)), Image.LANCZOS)
        cw, ch = min(pic.width, box_w), min(pic.height, box_h)
        pic = pic.crop(((pic.width - cw) // 2, (pic.height - ch) // 2, (pic.width - cw) // 2 + cw, (pic.height - ch) // 2 + ch))
        f.paste(pic, ((W - cw) // 2, top + (box_h - ch) // 2))
    d.text((60, H - 110), "PICdemo02", font=BOLD(34), fill=ACCENT)
    d.text((60 + d.textlength("PICdemo02  ", font=BOLD(34)), H - 104), "open photonic transceiver demonstrator", font=REG(28), fill=DIM)
    return f


def fade(img, k, n):
    a = min(1.0, (k + 1) / FADE, (n - k) / FADE)
    return Image.blend(Image.new("RGB", (W, H), BG), img, a) if a < 1 else img


def chip_frames():
    folder = os.path.join(BUILD, "chipframes")
    names = sorted(n for n in os.listdir(folder) if re.fullmatch(r"f\d{4}\.png", n))
    out = []
    for n in names:
        img, light = plt.imread(os.path.join(folder, n)), plt.imread(os.path.join(folder, n.replace("f", "f_light")))
        out.append(Image.fromarray((glow(img, light) * 255).astype(np.uint8)))
    return out


def main():
    margin, sens = summary("Link margin over a 10.9 dB channel"), summary("Receiver sensitivity, OMA, ideal transmitter")
    i_demo = thermal(r"## demo.*?cooler current ([\d.]+) A")
    def load(p, light=True, crop=None):
        """A figure, cut to one panel (crop: left, top, right, bottom as fractions) so it reads on a phone."""
        img = Image.open(os.path.join(ROOT, p))
        if crop:
            img = img.crop(tuple(int(c * (img.width if i % 2 == 0 else img.height)) for i, c in enumerate(crop)))
        return card(img, light)
    chip = chip_frames()
    scenes = [  # title, subtitle, picture (or a list of frames), seconds
        ("PICdemo02", "An open indium phosphide transceiver demonstrator: chip, boards, firmware and simulations, all from code.", load("images/stack_assembled.png", False, (0.15, 0.1, 0.85, 0.9)), 4),
        ("One chip, two transmitters and a receiver",
         "Light paths drawn from the layout file. Amber: transmitted, pulsed after the modulators. Cyan: received, split into four channels. "
         "The colours are a code: the light is 1550 nm infrared.", chip, 8),
        ("Laid out in code", "Nazca with a demo process kit; checked in KLayout for shorts and waveguide crossings.", load("inp_blocks.png", False), 5),
        ("Chip board and controller", "Two boards in KiCad. The controller drives 11 current sources and the cooler, with a debug probe on its USB-C port.",
         [load("images/stack_exploded.png", False), load("images/stack_assembled.png", False)], 6),
        ("RF path checked in 3D", "openEMS field solution of the board-to-carrier bond hop. Blue, the design with all 11 ground wires: -10.7 dB reflection to 7.7 GHz, at the limit. Fewer ground wires fail.",
         load("results/bond_transition.png", crop=(0, 0.07, 0.5, 1)), 5),
        ("Heat, waveguides, electrode", "Finite elements (femwell, scikit-fem). The loop holds the carrier at 25 °C; the driven sections run warmer. The cooler needs %.2f A of its 1.5 A." % i_demo,
         load("results/thermal.png", crop=(0.64, 0.5, 1, 1)), 5),
        ("Firmware in the loop", "The Rust control code of the board runs against models of the board: cool down, lasers on, a loose thermistor shuts everything off in 10 ms.",
         load("results/twin.png"), 5),
        ("A simulated 10 Gb/s link", "Sensitivity %.1f dBm modulation amplitude; %.1f dB margin over a 10.9 dB channel. Simulated, on assumed device values." % (sens, margin),
         load("results/eye_transmitter.png", crop=(0.5, 0, 1, 1)), 5),
        ("Open on GitHub", "github.com/unipicto/PICdemo02. Code MIT, hardware CERN-OHL-P-2.0, documents CC BY 4.0. A simulated design: not yet fabricated or measured.",
         load("images/chip_3d.png", False, (0, 0.2, 1, 0.9)), 4),
    ]
    out = os.path.join(BUILD, "picdemo02_video.mp4")
    ffmpeg = shutil.which("ffmpeg") or "ffmpeg"
    enc = subprocess.Popen([ffmpeg, "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "%dx%d" % (W, H), "-r", str(FPS), "-i", "-",
                            "-c:v", "libx264", "-preset", "slow", "-crf", "20", "-pix_fmt", "yuv420p", "-movflags", "+faststart", out], stdin=subprocess.PIPE)
    total = 0
    for title, sub, pic, sec in scenes:
        n = sec * FPS
        for k in range(n):
            if isinstance(pic, list) and len(pic) > 2:              # animation: loop its frames, no zoom
                img = frame(title, sub, pic[k % len(pic)], 0, zoom=0)
            elif isinstance(pic, list):                              # two stills: cross-fade in the middle third
                a = np.clip((k / n - 1 / 3) * 3, 0, 1)
                img = frame(title, sub, Image.blend(pic[0], pic[1].resize(pic[0].size), float(a)), k / n)
            else:
                img = frame(title, sub, pic, k / n)
            enc.stdin.write(fade(img, k, n).tobytes())
        total += n
    enc.stdin.close()
    assert enc.wait() == 0, "ffmpeg failed"
    print("OK: %s, %.1f s, %.1f MB" % (out, total / FPS, os.path.getsize(out) / 1e6))


if __name__ == "__main__":
    main()
