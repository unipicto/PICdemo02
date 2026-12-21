"""Fit of the controller board over the chip board, in plan view: sockets on headers pin for pin, screw holes, and
nothing of the chip board under controller copper except the mating headers. Heights are not checked: no mating
height is fixed yet (docs/controller.md). Exits 1 on a mismatch.
"""
import os
import sys

import pcbnew

from circuit import ABSORBERS

HERE = os.path.dirname(os.path.abspath(__file__))
DX = 34.0                                                 # the controller is drawn this far to the right of the chip board (make_board.py)
mm = pcbnew.ToMM
chip = pcbnew.LoadBoard(os.path.join(HERE, "..", "pcb", "picdemo02.kicad_pcb"))
ctl = pcbnew.LoadBoard(os.path.join(HERE, "controller.kicad_pcb"))
under = {(round(mm(p.GetPosition().x), 2), round(mm(p.GetPosition().y), 2)): p for p in chip.GetPads()}
short = lambda p: p.GetNetname().split("/")[-1]
bad, pins, mated, open_pins, grounded = [], 0, set(), [], []
for fp in ctl.GetFootprints():
    if not fp.IsFlipped():
        continue
    for p in fp.Pads():
        q = under.get((round(mm(p.GetPosition().x) - DX, 2), round(mm(p.GetPosition().y), 2)))
        pins += 1
        if q is None or not q.HasHole():
            bad.append("%s.%s has no header pin under it" % (fp.GetReference(), p.GetNumber()))
        else:
            mated.add(q.GetParentFootprint().GetReference())
            if short(p).startswith("unconnected"):
                open_pins.append("%s (%s.%s)" % (short(q), q.GetParentFootprint().GetReference(), q.GetNumber()))
            elif short(p) == "GND" and short(q) in ABSORBERS:  # deliberate in circuit.py: the absorber diodes are shorted to ground
                grounded.append("%s (%s.%s)" % (short(q), q.GetParentFootprint().GetReference(), q.GetNumber()))
            elif short(p) != short(q):
                bad.append("%s.%s is %s but sits on %s.%s, which is %s" % (fp.GetReference(), p.GetNumber(), short(p), q.GetParentFootprint().GetReference(), q.GetNumber(), short(q)))
holes = lambda b: {(round(mm(f.GetPosition().x), 2), round(mm(f.GetPosition().y), 2)) for f in b.GetFootprints() if f.GetReference().startswith("H")}
shared = {(x, y) for x, y in holes(chip) if (round(x + DX, 2), y) in holes(ctl)}
if len(shared) < 2:
    bad.append("fewer than two screw holes line up")
outline = pcbnew.SHAPE_POLY_SET(); ctl.GetBoardPolygonOutlines(outline, False)
for fp in chip.GetFootprints():                           # chip-board parts under controller board material
    if fp.GetReference() in mated or fp.GetReference().startswith("H"):
        continue
    b = fp.GetBoundingBox(False)
    pts = [(x, y) for x in (b.GetLeft(), b.GetCenter().x, b.GetRight()) for y in (b.GetTop(), b.GetCenter().y, b.GetBottom())]
    if any(outline.Contains(pcbnew.VECTOR2I(int(x + pcbnew.FromMM(DX)), int(y))) for x, y in pts):
        bad.append("%s (%s) of the chip board lies under the controller board" % (fp.GetReference(), fp.GetValue()))
print("%d socket pins on %d headers, %d shared screw holes" % (pins, len(mated), len(shared)))
if open_pins:
    print("header pins the controller leaves open: " + ", ".join(sorted(open_pins)))
if grounded:
    print("header pins the controller ties to ground: " + ", ".join(sorted(grounded)))
if bad:
    sys.exit("fit check failed:\n  " + "\n  ".join(bad))
print("OK fit in plan view")
