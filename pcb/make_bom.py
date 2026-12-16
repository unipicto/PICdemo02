"""Parts list of the chip board from its placement file, plus the parts mounted with the chip.

    python pcb/make_bom.py   ->  pcb/bom.csv
"""
import csv
import os

HERE = os.path.dirname(os.path.abspath(__file__))
PART = {  # placement-file value -> what to order
    "SMA edge-launch jack": "generic SMA edge-launch jack for 1.6 mm board, 18 GHz or better (check against the footprint SMA_edge_launch_1.6mm)",
    "1x09 header 1.27mm": "generic pin header 1x09, 1.27 mm, gold plated; mating height to suit the controller's sockets",
    "1x05 header 1.27mm": "generic pin header 1x05, 1.27 mm, gold plated; mating height to suit the controller's sockets",
    "1x01 header 1.27mm": "generic pin header 1x01, 1.27 mm, gold plated; mating height to suit the controller's sockets",
    "2x05 header 2.54mm": "generic pin header 2x05, 2.54 mm, gold plated",
    "InP_TRX_demo_revB": "the InP chip, inp_blocks.gds (built in a multi-project wafer run)",
}
OFF_BOARD = [  # mounted with the chip, not placed on the board itself
    ("", "carrier", "custom AlN carrier, pcb/carrier/carrier.gds", 1),
    ("", "receive amplifier", "ONET8551T bare die (10 Gb/s limiting transimpedance amplifier)", 1),
    ("", "thermoelectric cooler", "1MD04-042-03: 42 couples, cold plate 4.1 x 7.3 mm, hot plate 4.1 x 8.5 mm, 0.9 mm high; order with both faces metallised for soldering; terminals (pads or fitted leads) to be settled on the maker's drawing; 3.5 W at a 30 K difference inside the driver's 1.5 A and 3 V (results/thermal.txt)", 1),
    ("", "thermistor", "generic 10 kohm NTC, 1 %, B about 3950, 0402", 1),
    ("", "bond wire", "25 um gold wire, 63 positions (pcb/drawings/bond_diagram.pdf)", 1),
    ("", "lens arrays", "chip-side lens array and fibre-side lens plate, see connector_notes.md", 1),
    ("", "ribbon jumper", "12-fibre single-mode ribbon, one end a bare 12-fibre ribbon ferrule (flat, guide pins fitted), the other an angled multi-fibre push-on plug without pins; 83 mm of free ribbon; ferrule position 1 is fibre 1 of the plug", 1),
    ("", "bulkhead adaptor", "multi-fibre push-on adaptor, flanged, single-mode, key up to key down", 1),
    ("", "adaptor bracket", "custom angle, 2 mm aluminium, stands on the base plate (pcb/assembly.py)", 1),
    ("", "breakout cable", "angled multi-fibre push-on plug with pins to 12 single-fibre LC connectors, single-mode, straight-through (fibre n on leg n); legs 6, 7 and 8 are used", 1),
]

groups = {}
with open(os.path.join(HERE, "fab", "picdemo02-pos.csv"), newline="") as f:
    for row in csv.DictReader(f):
        groups.setdefault(row["Val"], []).append(row["Ref"])
with open(os.path.join(HERE, "bom.csv"), "w", newline="") as f:
    w = csv.writer(f, quoting=csv.QUOTE_ALL)
    w.writerow(["Refs", "Value", "Part", "Qty"])
    for val, refs in groups.items():
        w.writerow([",".join(refs), val, PART[val], len(refs)])     # KeyError: a new part needs a line in PART
    w.writerows(OFF_BOARD)
print("OK: pcb/bom.csv, %d placed parts in %d lines, %d parts mounted with the chip" % (sum(map(len, groups.values())), len(groups), len(OFF_BOARD)))
