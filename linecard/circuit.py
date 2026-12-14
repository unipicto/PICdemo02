"""Line card: the 10 Gb/s data path between a pluggable module and the chip board's coaxial jacks, as data.

    <KiCad>/bin/python.exe linecard/circuit.py                    prints a summary, writes the symbol file
    <KiCad>/bin/python.exe controller/make_schematic.py linecard  draws and checks the schematic

Module receive pair -> retimer channel A -> modulator driver -> jack TX (to RF_in).
(The module's coupling capacitors are inside it, by its specification; the other pairs have theirs here.)
Jacks RX_P, RX_N -> retimer channel B -> module transmit pair. No processor in the path.
The controller reaches the card through its LINE CARD header: 12 V, a two-wire bus, enable, interrupt.

Off by default, by wiring: the driver's 2.5 V regulator is enabled by LC_EN (held low on the controller),
and the module's transmit-disable pin is pulled high until the firmware drives the expander pin low.

Pin tables of the retimer and the driver are from their data sheets (SNLS461A, SLLSEQ6A); the module's supply
filter and input limit from its specification (SFF-8431 rev 4.1, figure 56 and table 12). Not confirmed in the
text read and marked below: the driver's exposed pad to ground, the return of its loop filter capacitor
(ground assumed), the values of its output supply feed.
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
TITLE, REV = "line card", "A"
R, C, L_ = "Device:R", "Device:C", "Device:L"
F_R, F_C, F_C10, F_C22 = "Resistor_SMD:R_0402_1005Metric", "Capacitor_SMD:C_0402_1005Metric", "Capacitor_SMD:C_0805_2012Metric", "Capacitor_SMD:C_1206_3216Metric"
F_SOT23, F_IND, F_SMA = "Package_TO_SOT_SMD:SOT-23", "Inductor_SMD:L_Bourns_SRP5030T", "Connector_Coaxial:SMA_Samtec_SMA-J-P-H-ST-EM1_EdgeMount"
F_BEAD, F_L0603 = "Inductor_SMD:L_0402_1005Metric", "Inductor_SMD:L_0603_1608Metric"

# Two-wire bus addresses (7 bit). The module answers at 0x50 and 0x51 by its specification.
ADDRESS = {"driver": 0x08, "retimer": 0x18, "expander": 0x20, "module": 0x50, "module diagnostics": 0x51}
assert len(set(ADDRESS.values())) == len(ADDRESS)
EXPANDER = ["TX_FAULT", "RX_LOS", "MOD_ABS", "TX_DISABLE", "RT_LOS", "DRV_DIS"]     # expander pin 0 upwards
EXPANDER_OUT = ("TX_DISABLE", "DRV_DIS")                   # both pulled high: off until the firmware drives them low
# Retimer output amplitude, V differential, by register setting 0 to 7 (reset: 0). What it feeds sets the highest setting allowed.
RETIMER_VOD = [0.6, 0.7, 0.8, 0.9, 1.0, 1.1, 1.2, 1.3]
VOD_LIMIT = {"A": 1.0, "B": 0.7}                           # A to the driver (its input range); B to the module (mask: 350 mV each side)
VOD_MAX_SETTING = {ch: max(i for i, v in enumerate(RETIMER_VOD) if v <= limit) for ch, limit in VOD_LIMIT.items()}
assert all(RETIMER_VOD[0] <= limit for limit in VOD_LIMIT.values()), "the reset amplitude must be safe before any write"
# Supply budget in A: the cage by requirement D4, the others from their data sheets (driver: maximum, single-ended, retiming on)
LOAD_3V3 = {"module": 1.2, "retimer": 0.17, "driver through its regulator": 0.193, "expander, oscillator, pull-ups": 0.02}
BUCK_LIMIT = 2.0
assert sum(LOAD_3V3.values()) <= 0.8 * BUCK_LIMIT, "3.3 V converter loaded above 80 %"
V_3V3, V_2V5 = 0.596 * (1 + 100 / 22.1), 100e-6 * 24.9e3
assert 3.135 <= V_3V3 <= 3.465 and 2.375 <= V_2V5 <= 2.625, (V_3V3, V_2V5)   # module: 3.3 V 5 %; driver: 2.5 V 5 %

# Symbols KiCad's library does not have: (pin number, name, electrical type), left side first, then right.
SYMBOLS = {
    "DS110DF111": ([(24, "INA+", "input"), (23, "INA-", "input"), (11, "INB+", "input"), (12, "INB-", "input"), (14, "REFCLK_IN", "input"),
                    (3, "ENSMB", "input"), (6, "TX_DIS", "input"), (9, "READEN#", "input"), (10, "ADDR1", "input"), (4, "SDA", "bidirectional"),
                    (5, "SCL", "input"), (15, "VIN", "power_in"), (25, "GND", "power_in")],
                   [(7, "OUTA+", "output"), (8, "OUTA-", "output"), (20, "OUTB+", "output"), (19, "OUTB-", "output"), (13, "LOS/INT#", "open_collector"),
                    (16, "LOCK/ADDR0", "bidirectional"), (2, "LPF_CP_A", "passive"), (1, "LPF_REF_A", "passive"), (17, "LPF_CP_B", "passive"),
                    (18, "LPF_REF_B", "passive"), (21, "VDD", "power_in"), (22, "VDD", "power_in")]),
    "ONET1131EC": ([(4, "DIN+", "input"), (5, "DIN-", "input"), (32, "DIS", "input"), (16, "AMP", "input"), (7, "PD", "passive"), (17, "SDA", "bidirectional"),
                    (18, "SCK", "input"), (9, "LF", "passive"), (23, "COMP", "passive"), (15, "VDD", "power_in"), (11, "VCC", "power_in"), (14, "VCC", "power_in"),
                    (27, "VCC", "power_in"), (30, "VCC", "power_in"), (3, "GND", "power_in"), (6, "GND", "power_in"), (19, "GND", "power_in"), (22, "GND", "power_in"),
                    (33, "GND", "power_in")],
                   [(13, "OUT+", "output"), (12, "OUT-", "output"), (10, "BIAS", "passive"), (2, "MONB", "passive"), (8, "MONP", "passive"),
                    (1, "LOL", "open_collector"), (31, "FLT", "open_collector")] + [(n, "NC", "no_connect") for n in (20, 21, 24, 25, 26, 28, 29)]),
}


def symbol_file():
    """The two chips as plain boxes, in the form KiCad's own libraries have (controller/kisym.py reads both)."""
    font, out = "(effects (font (size 1.27 1.27)))", ['(kicad_symbol_lib\n\t(version 20231120)\n\t(generator "picdemo02")']
    for name, (left, right) in SYMBOLS.items():
        half, top = 15.24, 2.54 * (max(len(left), len(right)) // 2 + 1)
        pins = ['(pin %s line (at %.2f %.2f %d) (length 2.54) (name "%s" %s) (number "%d" %s))'
                % (kind, x, top - 2.54 * (i + 1), angle, pin, font, number, font)
                for side, x, angle in ((left, -half - 2.54, 0), (right, half + 2.54, 180)) for i, (number, pin, kind) in enumerate(side)]
        out.append('\t(symbol "%s"\n\t\t(exclude_from_sim no)\n\t\t(in_bom yes)\n\t\t(on_board yes)\n' % name + "".join(
            '\t\t(property "%s" "%s" (at 0 %.2f 0) (effects (font (size 1.27 1.27))%s))\n' % (key, value, top + 2.54 * (2 - i), " (hide yes)" if i > 1 else "")
            for i, (key, value) in enumerate((("Reference", "U"), ("Value", name), ("Footprint", ""), ("Datasheet", ""), ("Description", ""))))
            + '\t\t(symbol "%s_0_1"\n\t\t\t(rectangle (start %.2f %.2f) (end %.2f %.2f) (stroke (width 0.254) (type default)) (fill (type background)))\n\t\t)\n'
            % (name, -half, top, half, top - 2.54 * (max(len(left), len(right)) + 1))
            + '\t\t(symbol "%s_1_1"\n\t\t\t%s\n\t\t)\n\t)' % (name, "\n\t\t\t".join(pins)))
    return "\n".join(out) + "\n)\n"


with open(os.path.join(HERE, "linecard.kicad_sym"), "w", encoding="utf-8", newline="\n") as f:
    f.write(symbol_file())
with open(os.path.join(HERE, "sym-lib-table"), "w", encoding="utf-8", newline="\n") as f:
    f.write('(sym_lib_table\n  (version 7)\n  (lib (name "linecard")(type "KiCad")(uri "${KIPRJMOD}/linecard.kicad_sym")(options "")(descr "retimer and driver"))\n)\n')

if not os.path.exists(os.path.join(HERE, "linecard.kicad_pro")):         # KiCad reads the symbol table only beside a project file
    with open(os.path.join(HERE, "linecard.kicad_pro"), "w", encoding="utf-8", newline="\n") as f:
        f.write('{\n  "meta": {"filename": "linecard.kicad_pro", "version": 3}\n}\n')

PART = {
    "DS110DF111": "DS110DF111SQ/NOPB", "ONET1131EC": "ONET1131ECRSMT", "TCA9554": "TCA9554PWR", "BSS138": "BSS138",
    "TPS54202": "TPS54202DDCR", "LT3045": "LT3045EDD#PBF", "10u 3A": "SRP5030T-100M (check: saturation current at least 3 A)",
    "4.7u 3A": "SRP5030T-4R7M (check: at most 0.1 ohm)", "25 MHz": "generic 25 MHz CMOS oscillator, 3.3 V, 3.2 x 2.5 mm, 50 ppm or better (check pins against the footprint)",
    "module cage": "generic cage and 20-way connector for a pluggable 10 Gb/s module (check against the footprint)",
    "bead": "0402 ferrite bead, 1 kohm at 100 MHz, 300 mA or more", "4u7": "0603, 4.7 uH, 300 mA or more, at most 0.5 ohm",
    "TX": "SMA edge-launch jack, as on the chip board (pcb/bom.csv)", "RX_P": "SMA edge-launch jack, as on the chip board (pcb/bom.csv)",
    "RX_N": "SMA edge-launch jack, as on the chip board (pcb/bom.csv)",
    "CONTROLLER": "generic pin header 2x04, 2.54 mm; and an 8-way ribbon cable with two sockets to the controller's LINE CARD header",
}


def part_number(p):
    v, fp = p["value"], p["footprint"]
    if v in PART:
        return PART[v]
    if p["sym"] == R:
        return "generic thick film, 1 %%, %s" % fp.split("_")[-2]
    if p["sym"] == C:
        return "generic ceramic X7R or X5R, %s, %s" % ("25 V" if "25V" in v else "10 V", fp.split("_")[-2])
    raise KeyError("no part number for %s %s" % (p["ref"], v))       # a new part must be added to PART


# The same small helpers as controller/circuit.py; importing that file would bring its 400 parts along.
parts, counters = [], {}
GROUP = ""


def part(prefix, sym, footprint, value, pins, nc=()):
    """pins: {pin number or pin name: net}; a name applies to every pin of that name. nc: pins left open on purpose."""
    counters[prefix] = counters.get(prefix, 0) + 1
    ref = "%s%d" % (prefix, counters[prefix])
    parts.append(dict(ref=ref, sym=sym, footprint=footprint, value=value, pins={str(k): v for k, v in pins.items()}, nc=[str(n) for n in nc], group=GROUP))
    return ref


def r(value, a, b, fp=F_R):
    return part("R", R, fp, value, {1: a, 2: b})


def c(value, a, b="GND", fp=F_C):
    return part("C", C, fp, value, {1: a, 2: b})


GROUP = "Supplies: 3.3 V from the controller's 12 V; 2.5 V for the driver, on only while the controller enables it"
part("J", "Connector_Generic:Conn_02x04_Odd_Even", "Connector_PinHeader_2.54mm:PinHeader_2x04_P2.54mm_Vertical", "CONTROLLER",
     {1: "+12V", 2: "+12V", 3: "GND", 4: "GND", 5: "LC_SDA", 6: "LC_SCL", 7: "LC_EN", 8: "LC_INT"})     # pin for pin the controller's header; pull-ups are there
c("22u 25V", "+12V", fp=F_C22); c("10u 25V", "+12V", fp=F_C22)
part("U", "Regulator_Switching:TPS54202DDC", "Package_TO_SOT_SMD:SOT-23-6", "TPS54202",
     {"VIN": "+12V", "GND": "GND", "SW": "V3_SW", "BOOT": "V3_BOOT", "FB": "V3_FB"}, nc=["EN"])           # EN floats high inside the part
c("100n", "V3_BOOT", "V3_SW"); part("L", L_, F_IND, "10u 3A", {1: "V3_SW", 2: "+3V3"})
c("22u", "+3V3", fp=F_C22); c("22u", "+3V3", fp=F_C22)
r("100k", "+3V3", "V3_FB"); r("22.1k", "V3_FB", "GND")                                                    # FB = 0.596 V: 3.29 V
part("U", "Regulator_Linear:LT3045xDD", "Package_DFN_QFN:DFN-10-1EP_3x3mm_P0.5mm_EP1.65x2.38mm", "LT3045",  # 100 uA x 24.9k = 2.49 V
     {"IN": "+3V3", "EN/UV": "LC_EN", "PGFB": "+3V3", "ILIM": "GND", "SET": "V2_SET", "GND": "GND", "OUTS": "+2V5", "OUT": "+2V5"}, nc=["PG"])
c("4.7u", "+3V3", fp=F_C10); c("4.7u", "V2_SET", fp=F_C10); r("24.9k", "V2_SET", "GND"); c("10u", "+2V5", fp=F_C10)
r("100k", "LC_EN", "GND")                                                                                 # off with the cable unplugged too

GROUP = "Module cage: supply filters, status pins on an expander"
part("J", "Interface_Optical:SFP+", "Connector:Connector_SFP_and_Cage", "module cage",
     {"VeeT": "GND", "VeeR": "GND", "CAGE": "GND", "VccT": "VCC_T", "VccR": "VCC_R", "TD+": "MOD_TD_P", "TD-": "MOD_TD_N", "RD+": "MOD_RD_P", "RD-": "MOD_RD_N",
      "SDA": "LC_SDA", "SCL": "LC_SCL", "TX_FAULT": "TX_FAULT", "TX_DISABLE": "TX_DISABLE", "MOD_ABS": "MOD_ABS", "RX_LOS": "RX_LOS", "RS0": "RS0", "RS1": "RS1"})
for rail in ("VCC_T", "VCC_R"):                                    # the filter of the module specification; 0.5 ohm in all damps it
    part("L", L_, F_IND, "4.7u 3A", {1: "+3V3", 2: rail}); c("22u", rail, rail + "_D", fp=F_C22); r("0.47R", rail + "_D", "GND"); c("100n", rail)
for net in ("TX_FAULT", "RX_LOS", "MOD_ABS", "TX_DISABLE", "RS0", "RS1"):   # RS0, RS1 high: the 10 Gb/s rate. TX_DISABLE high: module transmitter off
    r("4.7k", net, "+3V3")
part("U", "Interface_Expansion:TCA9554PW", "Package_SO:TSSOP-16_4.4x5mm_P0.65mm", "TCA9554",
     dict({"A0": "GND", "A1": "GND", "A2": "GND", "GND": "GND", "VDD": "+3V3", "SDA": "LC_SDA", "SCL": "LC_SCL", "~{INT}": "LC_INT"},
          **{"P%d" % i: net for i, net in enumerate(EXPANDER)}), nc=["P%d" % i for i in range(len(EXPANDER), 8)])   # open pins have pull-ups inside
c("100n", "+3V3")

GROUP = "Retimer: both directions, 25 MHz reference"
part("U", "linecard:DS110DF111", "Package_DFN_QFN:QFN-24-1EP_4x4mm_P0.5mm_EP2.6x2.6mm_ThermalVias", "DS110DF111",
     {"INA+": "MOD_RD_N", "INA-": "MOD_RD_P", "OUTA+": "RT_A_P", "OUTA-": "RT_A_N",       # swapped here and again at the driver: see below
      "INB+": "RXB_P", "INB-": "RXB_N", "OUTB+": "MOD_TD_P", "OUTB-": "MOD_TD_N",
      "REFCLK_IN": "REFCLK", "ENSMB": "RT_ENSMB", "TX_DIS": "RT_TXDIS", "READEN#": "RT_READEN", "SDA": "LC_SDA", "SCL": "LC_SCL",
      "LOS/INT#": "RT_LOS", "LPF_CP_A": "LPF_A1", "LPF_REF_A": "LPF_A2", "LPF_CP_B": "LPF_B1", "LPF_REF_B": "LPF_B2",
      "VIN": "+3V3", "VDD": "RT_VDD", "GND": "GND"},
     nc=["ADDR1", "LOCK/ADDR0"])                                    # both address pins open: read as 0 at power-up, write address 0x30
r("1k", "RT_ENSMB", "+3V3")                                         # registers over the bus
r("1k", "RT_TXDIS", "GND"); r("1k", "RT_READEN", "GND")             # both outputs on; no EEPROM
r("10k", "RT_LOS", "+3V3")
c("22n", "LPF_A1", "LPF_A2"); c("22n", "LPF_B1", "LPF_B2")
c("10u", "+3V3", fp=F_C10); c("1u", "+3V3"); c("220n", "RT_VDD"); c("220n", "RT_VDD")    # the retimer's own 2.5 V: these two capacitors and nothing else
part("X", "Oscillator:ASE-xxxMHz", "Oscillator:Oscillator_SMD_Abracon_ASE-4Pin_3.2x2.5mm", "25 MHz", {"EN": "+3V3", "GND": "GND", "Vdd": "+3V3", "OUT": "OSC_OUT"})
r("33R", "OSC_OUT", "REFCLK"); c("100n", "+3V3")
c("100n", "RX_P", "RXB_P"); c("100n", "RX_N", "RXB_N")
part("J", "Connector:Conn_Coaxial", F_SMA, "RX_P", {"In": "RX_P", "Ext": "GND"})
part("J", "Connector:Conn_Coaxial", F_SMA, "RX_N", {"In": "RX_N", "Ext": "GND"})

GROUP = "Modulator driver: single-ended, 50 ohm, to the chip board's RF_in"
part("U", "linecard:ONET1131EC", "Package_DFN_QFN:VQFN-32-1EP_4x4mm_P0.4mm_EP2.8x2.8mm_ThermalVias", "ONET1131EC",
     {"DIN+": "DRV_IN_P", "DIN-": "DRV_IN_N", "OUT+": "DRV_OUT", "OUT-": "DRV_OUT_N", "DIS": "DRV_DIS", "LOL": "DRV_LOL", "FLT": "DRV_FLT",
      "SDA": "DRV_SDA", "SCK": "DRV_SCL", "LF": "DRV_LF", "COMP": "DRV_COMP", "MONB": "DRV_MONB", "MONP": "DRV_MONP",
      "VCC": "+2V5", "VDD": "+2V5", "GND": "GND"},                  # exposed pad to ground: usual for the package, not stated in the text read
     nc=["AMP", "PD", "BIAS", "NC"])                                # amplitude by register; the laser bias output is not used (the controller feeds the laser)
# The pins of connector, retimer and driver face each other in an order that would cross each pair of channel A once.
# Swapping both pairs keeps every line straight and the two inversions cancel; inside the retimer channel A is inverted.
c("100n", "RT_A_N", "DRV_IN_P"); c("100n", "RT_A_P", "DRV_IN_N")
r("49.9R", "DRV_OUT_N", "+2V5")                                     # the unused output
part("FB", "Device:FerriteBead", F_BEAD, "bead", {1: "DRV_OUT", 2: "DRV_FEED"}); part("L", L_, F_L0603, "4u7", {1: "DRV_FEED", 2: "+2V5"})   # output stage supply; values a first guess
c("100n", "DRV_OUT", "TX"); part("J", "Connector:Conn_Coaxial", F_SMA, "TX", {"In": "TX", "Ext": "GND"})
r("10k", "DRV_DIS", "+2V5"); r("10k", "DRV_LOL", "+2V5"); r("10k", "DRV_FLT", "+2V5")    # DIS high until the expander pulls it low. Status is read over the bus
r("4.7k", "DRV_SDA", "+2V5"); r("4.7k", "DRV_SCL", "+2V5")
r("1k", "DRV_MONB", "GND"); r("1k", "DRV_MONP", "GND")              # monitor currents into resistors, so an open pin cannot read as a fault
c("2.2n", "DRV_LF"); c("10n", "DRV_COMP")
for _ in range(5):
    c("100n", "+2V5")
c("10u", "+2V5", fp=F_C10)
# Bus to the driver through two transistors: its side is at 2.5 V, and with 2.5 V off the transistors are off, so it cannot load the bus
part("Q", "Transistor_FET:BSS138", F_SOT23, "BSS138", {"G": "+2V5", "S": "DRV_SDA", "D": "LC_SDA"})
part("Q", "Transistor_FET:BSS138", F_SOT23, "BSS138", {"G": "+2V5", "S": "DRV_SCL", "D": "LC_SCL"})

FAST = {"single": ("TX", "DRV_OUT", "RX_P", "RX_N", "RXB_P", "RXB_N"),                  # 50 ohm each
        "pairs": (("MOD_RD_P", "MOD_RD_N"), ("MOD_TD_P", "MOD_TD_N"), ("RT_A_P", "RT_A_N"), ("DRV_IN_P", "DRV_IN_N"))}   # 100 ohm differential

if __name__ == "__main__":
    nets = {}
    for p in parts:
        for net in p["pins"].values():
            nets[net] = nets.get(net, 0) + 1
    assert all(n in nets for group in FAST.values() for item in group for n in ([item] if isinstance(item, str) else item))
    with open(os.path.join(HERE, "bus.csv"), "w", newline="\n") as f:      # firmware/build.rs reads it: one table for board and firmware
        f.write("name,kind,value\n" + "".join("%s,address,%d\n" % (k.upper().replace(" ", "_"), v) for k, v in ADDRESS.items())
                + "".join("%s,pin,%d\n" % (name, i) for i, name in enumerate(EXPANDER)))
    print("OK: %d parts, %d nets; 3.3 V %.2f V at %.2f of %.1f A, driver %.2f V; bus addresses %s"
          % (len(parts), len(nets), V_3V3, sum(LOAD_3V3.values()), BUCK_LIMIT, V_2V5, ", ".join("%s 0x%02x" % kv for kv in ADDRESS.items())))
