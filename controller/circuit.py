"""The controller board's circuit, as data: parts, pins and nets. Rev B, never built.

Run by KiCad's Python (the socket pin order is read from the chip board file).
make_schematic.py turns this into controller.kicad_sch, make_board.py into controller.kicad_pcb;
KiCad then checks each and checks one against the other. channels.csv carries the channel
tables to the firmware.

Unsimulated: every loop here (current sources, regulators, cooler driver). Review each block
against its datasheet and simulate the current source before ordering (docs/controller.md).
"""
import csv
import os

HERE = os.path.dirname(os.path.abspath(__file__))
CHIP_BOARD = os.path.join(HERE, "..", "pcb", "picdemo01.kicad_pcb")
FOOTPRINTS = os.environ.get("KICAD10_FOOTPRINT_DIR", r"C:\Program Files\KiCad\10.0\share\kicad\footprints")

R, C, L_ = "Device:R", "Device:C", "Device:L"
F_R, F_C, F_C10, F_C22 = "Resistor_SMD:R_0402_1005Metric", "Capacitor_SMD:C_0402_1005Metric", "Capacitor_SMD:C_0805_2012Metric", "Capacitor_SMD:C_1206_3216Metric"
F_SOT23, F_IND = "Package_TO_SOT_SMD:SOT-23", "Inductor_SMD:L_Bourns_SRP5030T"

# Current sources: (chip pad, rail, full scale in mA, sense resistor in ohm).
# I = V_set x MIRROR / R_sense. The converter's full scale is 2.5 V, so full code gives the full scale below
# and no more. If firmware misprograms the converter to 5 V, the first stage runs out of headroom at
# V_rail / 3 across the sense resistor: 135 % of full scale is the most this hardware can deliver.
DAC_FULL_SCALE, MIRROR, V_RAIL = 2.5, 4.99 / 10.0, 5.0
F_SENSE = {8.25: "Resistor_SMD:R_1210_3225Metric", 24.9: "Resistor_SMD:R_1206_3216Metric", 61.9: "Resistor_SMD:R_0805_2012Metric"}
RATING_W = {"R_1210_3225Metric": 0.5, "R_1206_3216Metric": 0.25, "R_0805_2012Metric": 0.125}
TX = [("GAIN", 150, 8.25), ("SOA", 150, 8.25), ("DBRf", 50, 24.9), ("DBRr", 50, 24.9), ("PHASE", 20, 61.9)]
SOURCES = [(n, "A", ma, ohm) for n, ma, ohm in TX] + [(n + "b", "B", ma, ohm) for n, ma, ohm in TX] + [("RSOA", "C", 150, 8.25)]
RAIL_LIMIT_MA = 500                                       # one linear regulator per rail
BIAS = ["MZT1", "MZT1b"]                                  # one end of each modulator bias electrode
BIAS_GAIN = -32.4 / 10.0                                  # 0 to 2.5 V in, 0 to -8.1 V out
PHOTODIODES = ["MON", "MONb", "PD2", "PD3", "PD4"]        # slow read-out; PD1 goes to the amplifier die on the carrier
PD_OHM, PD_BIAS = 1000.0, -2.5                            # transimpedance, photodiode reverse bias
ADC_IN = PHOTODIODES + ["NTC", "MZT2", "MZT2b"]           # the far ends of the bias electrodes are read back: continuity and bias check
DAC_CHANNELS = [s[0] for s in SOURCES] + BIAS             # 13 of 16 outputs used, in this order
TEC_SENSE, TEC_LIMIT_A = 0.05, 1.5                        # I = (V_CTLI - 1.5 V) / (10 x 50 mohm)
# Cooler limit: upper, lower and link resistor, from the 3.3 V rail and not from the driver's reference, so that the
# processor can read the limit while the driver is off, and a few uA of leakage move it by millivolts only. The limit
# pins see 3.3 V x lower / (upper + lower) = 0.20 V: 0.4 A and 0.8 V, safe for a small catalogue cooler. With the link
# resistor in parallel with the upper one they see 0.75 V: 1.5 A and 3 V, for the chip's cooler (standin/limits.py).
TEC_LIMIT_RAIL, TEC_DIVIDER = 3.3, (69.8e3, 4.53e3, 19.6e3)
TEC_MIX = (100.0, 10.0)                                   # CTLI = (V_dac x 100k + 1.5 V x 10k) / 110k: floats to 1.5 V (no current) at reset

for rail in "ABC":
    total = sum(s[2] for s in SOURCES if s[1] == rail)
    assert total <= RAIL_LIMIT_MA, "rail %s carries %d mA" % (rail, total)
for name, rail, full_ma, sense in SOURCES:
    assert abs(DAC_FULL_SCALE * MIRROR / sense * 1000 - full_ma) < 0.02 * full_ma, name + ": full code is not the full scale"
    assert (DAC_FULL_SCALE * MIRROR) ** 2 / sense < 0.5 * RATING_W[F_SENSE[sense].split(":")[1]], name + ": sense resistor above half its rating"

# What to order. Active parts and connectors: manufacturer part numbers. Passives: a specification, as usual
# for open hardware. The set-point converters must be the "Z" (power-on at zero) version: no laser current
# can flow before the firmware runs.
PART = {
    "STM32G474CET6": "STM32G474CET6", "RP2040": "RP2040", "W25Q16JV": "W25Q16JVSSIQ",
    "DAC80504": "DAC80504ZRTER (zero at power-on)", "ADS8688": "ADS8688IDBT", "OPA2333": "OPA2333AIDGKR",
    "TL074": "TL074CDR", "AO3401A": "AO3401A", "BSS138": "BSS138", "LT3045": "LT3045EDD#PBF",
    "MAX1968": "MAX1968EUI+", "TPS54202": "TPS54202DDCR", "LT1054": "LT1054CS8#PBF", "LM27761": "LM27761DSGR",
    "LM4040-2.5": "LM4040BIM3-2.5", "USBLC6-2SC6": "USBLC6-2SC6", "5.0 V 1 A": "AMS1117-5.0",
    "3.3 V 1 A": "AMS1117-3.3", "3 A 40 V": "SS34", "reverse clamp": "1N5819HW",
    "10u 3A": "SRP5030T-100M (check: saturation current at least 3 A)",
    "3.3u 3A": "SRP5030T-3R3M (check: saturation current at least 3 A)",
    "12 MHz": "generic 12 MHz crystal, 3.2 x 2.5 mm, 10 pF load, 20 ppm",
    "12 V 3 A": "generic 5.5 x 2.1 mm barrel jack, horizontal (check pins against the footprint)",
    "USB-C DEBUG": "TYPE-C-31-M-12", "USB-C TARGET": "TYPE-C-31-M-12",
    "BOOTSEL": "B3U-1000P", "PROBE RESET": "B3U-1000P",
    "Ethernet module J1": "generic socket strip 1x06, 2.54 mm; and order one WIZ850io Ethernet module, which plugs into this strip and the next",
    "Ethernet module J2": "generic socket strip 1x06, 2.54 mm",
    "RADIO (not fitted)": "not fitted; the footprint takes a pin header 1x06, 2.54 mm",
    "red": "generic 0603 LED, red", "green": "generic 0603 LED, green", "blue": "generic 0603 LED, blue",
}


def part_number(p):
    v, fp = p["value"], p["footprint"]
    if v in PART:
        return PART[v]
    if p["sym"] == "Device:R":
        if "0.1%" in v:
            return "generic thin film, 0.1 %%, 25 ppm/K, %s" % fp.split("_")[-2]
        return "generic thick film, %s, %s" % ("1 %" if "%" not in v else v.split()[-1], fp.split("_")[-2])
    if p["sym"] == "Device:C":
        return ("generic ceramic C0G, 50 V, %s" if v.endswith("p") else "generic ceramic X7R or X5R, 25 V, %s") % fp.split("_")[-2]
    if "PinSocket" in fp or "PinHeader" in fp:
        return "generic %s, gold plated%s" % (fp.split(":")[1].replace("_", " "), "; mating height to suit the chip board headers" if "Socket" in fp else "")
    raise KeyError("no part number for %s %s" % (p["ref"], v))       # a new part must be added to PART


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


def sockets():
    """One socket under this board per header of the chip board: {header ref: (footprint, x, y, angle, {pin: net})}.
    The socket sits on the bottom face, so its pin order is mirrored; the map is found by laying the flipped
    footprint on the header and reading which header pad each socket pad lands on."""
    import pcbnew
    chip, found = pcbnew.LoadBoard(CHIP_BOARD), {}
    for ref in ("J4", "J5", "J8", "J9", "J12"):
        header = chip.FindFootprintByReference(ref)
        want = {(p.GetPosition().x, p.GetPosition().y): p.GetNetname() for p in header.Pads()}
        name = "PinSocket_1x%02d_P1.27mm_Vertical" % len(want)
        for angle, anchor in ((a, xy) for a in (0, 90, 180, 270) for xy in want):
            scratch = pcbnew.BOARD()
            sock = pcbnew.FootprintLoad(os.path.join(FOOTPRINTS, "Connector_PinSocket_1.27mm.pretty"), name)
            scratch.Add(sock)
            sock.Flip(sock.GetPosition(), pcbnew.FLIP_DIRECTION_LEFT_RIGHT)
            sock.SetOrientationDegrees(angle)
            pin1 = next(p for p in sock.Pads() if p.GetNumber() == "1").GetPosition()
            sock.Move(pcbnew.VECTOR2I(anchor[0] - pin1.x, anchor[1] - pin1.y))       # pin 1 on a header pad: do the rest land too?
            got = {(p.GetPosition().x, p.GetPosition().y): p.GetNumber() for p in sock.Pads()}
            if set(got) == set(want):
                found[ref] = ("Connector_PinSocket_1.27mm:" + name, pcbnew.ToMM(sock.GetPosition().x), pcbnew.ToMM(sock.GetPosition().y),
                              angle, {got[xy]: want[xy] for xy in want})
                break
        assert ref in found, "no way to lay a socket on " + ref
    return found


# --- power ------------------------------------------------------------------------------
GROUP = "Power in: 12 V, 5 V for the cooler, 6.5 V ahead of the linear regulators"
part("J", "Connector:Barrel_Jack", "Connector_BarrelJack:BarrelJack_Horizontal", "12 V 3 A", {1: "VIN_RAW", 2: "GND"})
part("D", "Device:D_Schottky", "Diode_SMD:D_SMA", "3 A 40 V", {"A": "VIN_RAW", "K": "+12V"})            # reverse-polarity protection
c("22u 25V", "+12V", fp=F_C22)
for out, top, bottom in (("V5", "100k", "13.3k"), ("V6", "100k", "10k")):    # FB = 0.596 V: 5.08 V and 6.56 V
    part("U", "Regulator_Switching:TPS54202DDC", "Package_TO_SOT_SMD:SOT-23-6", "TPS54202",
         {"VIN": "+12V", "GND": "GND", "SW": out + "_SW", "BOOT": out + "_BOOT", "FB": out + "_FB"}, nc=["EN"])    # EN floats high inside the part
    c("10u 25V", "+12V", fp=F_C22); c("100n", out + "_BOOT", out + "_SW")
    part("L", L_, F_IND, "10u 3A", {1: out + "_SW", 2: out})
    c("22u", out, fp=F_C22); c("22u", out, fp=F_C22)
    r(top, out, out + "_FB"); r(bottom, out + "_FB", "GND")

GROUP = "Quiet 5 V rails for the current sources (off until the firmware enables them), logic and analogue rails"
for g in "ABC":                                           # 100 uA x 49.9k = 5.0 V, 500 mA each
    part("U", "Regulator_Linear:LT3045xDD", "Package_DFN_QFN:DFN-10-1EP_3x3mm_P0.5mm_EP1.65x2.38mm", "LT3045",
         {"IN": "V6", "EN/UV": "EN_VQ", "PGFB": "V6", "ILIM": "GND", "SET": "VQ%s_SET" % g, "GND": "GND", "OUTS": "VQ" + g, "OUT": "VQ" + g}, nc=["PG"])
    c("4.7u", "V6", fp=F_C10); c("4.7u", "VQ%s_SET" % g, fp=F_C10); r("49.9k 0.1%", "VQ%s_SET" % g, "GND"); c("10u", "VQ" + g, fp=F_C10)
r("100k", "EN_VQ", "GND")                                 # rails off while the microcontroller is in reset
part("U", "Regulator_Linear:AMS1117-3.3", "Package_TO_SOT_SMD:SOT-223-3_TabPin2", "3.3 V 1 A", {"VI": "V6", "GND": "GND", "VO": "+3V3"})
c("10u", "V6", fp=F_C10); c("22u", "+3V3", fp=F_C22)
part("U", "Regulator_Linear:AMS1117-5.0", "Package_TO_SOT_SMD:SOT-223-3_TabPin2", "5.0 V 1 A", {"VI": "V6", "GND": "GND", "VO": "+5VA"})
c("22u", "+5VA", fp=F_C22)

GROUP = "Negative rails: about -11 V for the amplifiers, VEE (-3.3 V) for the receive amplifier die; references"
part("U", "Regulator_SwitchedCapacitor:LT1054", "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm", "LT1054",
     {"V+": "+12V", "GND": "GND", "CAP+": "VNEG_CP", "CAP-": "VNEG_CN", "-VOUT": "VNEG"}, nc=["FB/SHDN", "VREF", "OSC"])
c("10u 25V", "VNEG_CP", "VNEG_CN", fp=F_C22); c("22u 25V", "VNEG", fp=F_C22); c("100n", "VNEG"); c("10u 25V", "+12V", fp=F_C22)
part("U", "Regulator_SwitchedCapacitor:LM27761", "Package_SON:Texas_DSG0008A_WSON-8-1EP_2x2mm_P0.5mm_EP0.9x1.6mm", "LM27761",
     {"VIN": "+5VA", "EN": "+5VA", "GND": "GND", "PAD": "GND", "C+": "VEE_CP", "C-": "VEE_CN", "CPOUT": "VEE_CPOUT", "VOUT": "VEE", "VFB": "VEE_FB"})
c("1u", "VEE_CP", "VEE_CN"); c("4.7u", "VEE_CPOUT", fp=F_C10); c("4.7u", "VEE", fp=F_C10); c("4.7u", "+5VA", fp=F_C10)
r("340k", "VEE", "VEE_FB"); r("200k", "VEE_FB", "GND")    # -1.22 V x (1 + 340/200) = -3.29 V
part("D", "Reference_Voltage:LM4040DBZ-2.5", F_SOT23, "LM4040-2.5", {"K": "GND", "A": "VB_PD"}, nc=["NC"])      # -2.5 V photodiode bias
r("4.7k", "VB_PD", "VNEG"); c("1u", "VB_PD")
part("D", "Reference_Voltage:LM4040DBZ-2.5", F_SOT23, "LM4040-2.5", {"K": "REF2V5", "A": "GND"}, nc=["NC"])     # thermistor excitation
r("1k", "+5VA", "REF2V5"); c("1u", "REF2V5")

# --- microcontroller ----------------------------------------------------------------------
GROUP = "Microcontroller, its own USB, headers"
MCU = {"PA5": "SCK", "PA6": "MISO", "PA7": "MOSI", "PB0": "CS_DAC1", "PB1": "CS_DAC2", "PB2": "CS_DAC3", "PB10": "CS_DAC4", "PB11": "CS_ADC",
       "PA11": "USB_DM", "PA12": "USB_DP", "PA13": "SWDIO", "PA14": "SWCLK", "PG10": "NRST", "PB8": "BOOT0",
       "PA0": "ITEC", "PA1": "VIN_MON", "PA4": "TEC_SET", "PB12": "EN_VQ", "PB13": "TEC_ON", "PB14": "LED_OK", "PB15": "LED_FAULT",
       "PB3": "ETH_SCK", "PB4": "ETH_MISO", "PB5": "ETH_MOSI", "PF1": "ETH_CS", "PB6": "ETH_INT", "PC15": "ETH_RST",      # the network module on its own bus
       "PA15": "LC_SCL", "PB9": "LC_SDA", "PA8": "LC_EN", "PB7": "LC_INT", "PA2": "RADIO_TX", "PA3": "RADIO_RX", "PC14": "RADIO_EN",
       "PC13": "NET_WRITE", "PF0": "TEC_LIM",
       "PA9": "UART_TX", "PA10": "UART_RX", "VDD": "+3V3", "VDDA": "+3V3", "VREF+": "+3V3", "VBAT": "+3V3", "VSS": "GND", "VSSA": "GND"}
# 512 kB part: the firmware with the network stack needs 97 kB. Same package and pin numbers as the 128 kB part of rev A.
part("U", "MCU_ST_STM32G4:STM32G474CETx", "Package_QFP:LQFP-48_7x7mm_P0.5mm", "STM32G474CET6", MCU)
for _ in range(5):
    c("100n", "+3V3")
c("4.7u", "+3V3", fp=F_C10); c("1u", "+3V3"); c("100n", "NRST"); r("10k", "BOOT0", "GND")
r("100k", "+12V", "VIN_MON"); r("10k", "VIN_MON", "GND")                       # 12 V monitor, 1:11
part("D", "Device:LED", "LED_SMD:LED_0603_1608Metric", "green", {"A": "LED_OK", "K": "LED_OK_K"}); r("1k", "LED_OK_K", "GND")
part("D", "Device:LED", "LED_SMD:LED_0603_1608Metric", "red", {"A": "LED_FAULT", "K": "LED_FAULT_K"}); r("1k", "LED_FAULT_K", "GND")
part("J", "Connector:USB_C_Receptacle_USB2.0_16P", "Connector_USB:USB_C_Receptacle_HRO_TYPE-C-31-M-12", "USB-C TARGET",
     {"GND": "GND", "SHIELD": "GND", "VBUS": "VBUS", "CC1": "CC1", "CC2": "CC2", "D+": "USB_CON_DP", "D-": "USB_CON_DM"}, nc=["SBU1", "SBU2"])
r("5.1k", "CC1", "GND"); r("5.1k", "CC2", "GND"); c("100n", "VBUS")              # the board is self-powered: VBUS only feeds the protection part
part("U", "Power_Protection:USBLC6-2SC6", "Package_TO_SOT_SMD:SOT-23-6", "USBLC6-2SC6", {1: "USB_CON_DM", 6: "USB_DM", 3: "USB_CON_DP", 4: "USB_DP", "GND": "GND", "VBUS": "VBUS"})
part("J", "Connector_Generic:Conn_01x05", "Connector_PinHeader_1.27mm:PinHeader_1x05_P1.27mm_Vertical", "SWD", {1: "+3V3", 2: "SWDIO", 3: "SWCLK", 4: "NRST", 5: "GND"})
part("J", "Connector_Generic:Conn_01x03", "Connector_PinHeader_2.54mm:PinHeader_1x03_P2.54mm_Vertical", "UART", {1: "UART_TX", 2: "UART_RX", 3: "GND"})

# --- programmer and debugger on the board ------------------------------------------------------
# A second small processor running the open CMSIS-DAP probe firmware ("debugprobe", pin map of its board_pico_config.h):
# one USB-C cable gives flashing, debugging and a serial console. Its own boot ROM shows up as a USB drive while
# BOOTSEL is held while the probe starts (press and release PROBE RESET with BOOTSEL held), so the probe firmware is
# loaded by copying one file: no other programmer is ever needed.
# Powered from this board's 3.3 V, not from the cable: the 12 V supply must be on to program or debug.
GROUP = "Programmer and debugger: USB-C to SWD and serial"
PROBE = {"GPIO1": "P_NRST", "GPIO2": "P_SWCLK", "GPIO3": "P_SWDIO", "GPIO4": "P_TX", "GPIO5": "P_RX", "GPIO25": "P_LED",
         "IOVDD": "+3V3", "USB_VDD": "+3V3", "ADC_AVDD": "+3V3", "VREG_VIN": "+3V3", "VREG_VOUT": "P_1V1", "DVDD": "P_1V1", "GND": "GND", "TESTEN": "GND",
         "XIN": "P_XIN", "XOUT": "P_XOUT", "RUN": "P_RUN", "USB_DP": "P_DP_R", "USB_DM": "P_DM_R",
         "QSPI_SCLK": "P_QCLK", "QSPI_SD0": "P_QD0", "QSPI_SD1": "P_QD1", "QSPI_SD2": "P_QD2", "QSPI_SD3": "P_QD3", "~{QSPI_SS}": "P_QSS"}
part("U", "MCU_RaspberryPi:RP2040", "Package_DFN_QFN:QFN-56-1EP_7x7mm_P0.4mm_EP3.2x3.2mm", "RP2040", PROBE,
     nc=["GPIO0", "SWCLK", "SWDIO"] + ["GPIO%d" % i for i in range(6, 25)] + ["GPIO26/ADC0", "GPIO27/ADC1", "GPIO28/ADC2", "GPIO29/ADC3"])
for _ in range(6):
    c("100n", "+3V3")
c("1u", "+3V3"); c("1u", "P_1V1"); c("100n", "P_1V1"); c("100n", "P_1V1"); r("10k", "P_RUN", "+3V3")
part("U", "Memory_Flash:W25Q16JVSS", "Package_SO:SOIC-8_5.3x5.3mm_P1.27mm", "W25Q16JV",
     {1: "P_QSS", 2: "P_QD1", 3: "P_QD2", 4: "GND", 5: "P_QD0", 6: "P_QCLK", 7: "P_QD3", 8: "+3V3"})
c("100n", "+3V3"); r("10k", "P_QSS", "+3V3")
part("SW", "Switch:SW_Push", "Button_Switch_SMD:SW_SPST_B3U-1000P", "BOOTSEL", {1: "P_BOOT", 2: "GND"}); r("1k", "P_QSS", "P_BOOT")
part("Y", "Device:Crystal_GND24", "Crystal:Crystal_SMD_3225-4Pin_3.2x2.5mm", "12 MHz", {1: "P_XIN", 3: "P_XO", "G": "GND"})
c("15p", "P_XIN"); c("15p", "P_XO"); r("1k", "P_XOUT", "P_XO")
part("J", "Connector:USB_C_Receptacle_USB2.0_16P", "Connector_USB:USB_C_Receptacle_HRO_TYPE-C-31-M-12", "USB-C DEBUG",
     {"GND": "GND", "SHIELD": "GND", "VBUS": "P_VBUS", "CC1": "P_CC1", "CC2": "P_CC2", "D+": "P_CON_DP", "D-": "P_CON_DM"}, nc=["SBU1", "SBU2"])
r("5.1k", "P_CC1", "GND"); r("5.1k", "P_CC2", "GND"); c("100n", "P_VBUS")
part("U", "Power_Protection:USBLC6-2SC6", "Package_TO_SOT_SMD:SOT-23-6", "USBLC6-2SC6", {1: "P_CON_DM", 6: "P_DM", 3: "P_CON_DP", 4: "P_DP", "GND": "GND", "VBUS": "P_VBUS"})
r("27R", "P_DP", "P_DP_R"); r("27R", "P_DM", "P_DM_R")
# series resistors: an outside probe on the SWD header, or an outside serial adapter, can still win against this one
r("100R", "P_SWCLK", "SWCLK"); r("100R", "P_SWDIO", "SWDIO"); r("100R", "P_NRST", "NRST"); r("1k", "P_TX", "UART_RX"); r("100R", "P_RX", "UART_TX")
part("D", "Device:LED", "LED_SMD:LED_0603_1608Metric", "blue", {"A": "P_LED", "K": "P_LED_K"}); r("1k", "P_LED_K", "GND")
part("SW", "Switch:SW_Push", "Button_Switch_SMD:SW_SPST_B3U-1000P", "PROBE RESET", {1: "P_RUN", 2: "GND"})
# The probe's pins are inputs with weak pull-downs until its firmware runs: hold the target's reset and serial input high against them.
r("10k", "NRST", "+3V3"); r("10k", "UART_RX", "+3V3")

# --- converters ----------------------------------------------------------------------------
GROUP = "Set-point converters (4 x 4 channels, 16 bit; outputs at 0 V after reset)"
# Straps: reference / 2 and gain 2 give 2.5 V full scale (the datasheet's recommended way to it); RSTSEL low resets to zero.
for k in range(4):
    names = (DAC_CHANNELS + [None] * 16)[4 * k:4 * k + 4]
    out = {"OUT%d" % i: "SET_" + n for i, n in enumerate(names) if n}
    part("U", "Analog_DAC:DAC80504", "Package_DFN_QFN:Texas_RTE0016D_WQFN-16-1EP_3x3mm_P0.5mm_EP0.8x0.8mm_ThermalVias", "DAC80504",
         dict(out, VDD="+5VA", VIO="+3V3", GND="GND", EP="GND", REF="DAC%d_REF" % (k + 1), GAIN="+3V3", RSTSEL="GND", REFDIV="+3V3", SCLK="SCK", SDI="MOSI",
              **{"~{LDAC}": "GND", "~{CS}": "CS_DAC%d" % (k + 1), "SDO/~{ALARM}": "MISO_DAC%d" % (k + 1)}), nc=["OUT%d" % i for i, n in enumerate(names) if not n])
    c("150n", "DAC%d_REF" % (k + 1)); c("100n", "+5VA"); c("100n", "+3V3"); r("100k", "CS_DAC%d" % (k + 1), "+3V3"); r("33R", "MISO_DAC%d" % (k + 1), "MISO")

GROUP = "Read-out converter (8 channels, 16 bit, +/-10 V inputs)"
adc = {"AIN_%dP" % i: "ADC_" + name for i, name in enumerate(ADC_IN)}
adc.update({"AIN_%dGND" % i: "GND" for i in range(8)})
part("U", "Analog_ADC:ADS8688", "Package_SO:TSSOP-38_4.4x9.7mm_P0.5mm", "ADS8688",
     dict(adc, AVDD="+5VA", DVDD="+3V3", AGND="GND", DGND="GND", REFGND="GND", REFIO="ADC_REF", REFCAP="ADC_REFCAP", AUX_IN="GND", AUX_GND="GND", DAISY="GND",
          SDI="MOSI", SDO="MISO_ADC", SCLK="SCK", **{"~{CS}": "CS_ADC", "~{RST/PD}": "+3V3", "~{REFSEL}": "GND"}), nc=["DNC"])
c("10u", "ADC_REF", fp=F_C10); c("22u", "ADC_REFCAP", fp=F_C22); c("1u", "ADC_REFCAP"); c("10u", "+5VA", fp=F_C10); c("100n", "+5VA"); c("100n", "+3V3")
r("100k", "CS_ADC", "+3V3"); r("33R", "MISO_ADC", "MISO")           # each data output has its own series resistor onto the shared line
r("10k 0.1%", "REF2V5", "NTC"); r("1k", "NTC", "ADC_NTC"); c("100n", "ADC_NTC")     # thermistor: 10 k to ground on the carrier
for name in ("MZT2", "MZT2b"):
    r("10k", name, "ADC_" + name); c("10n", "ADC_" + name)

# --- eleven current sources -------------------------------------------------------------------
# Set voltage -> half of it below the rail (first amplifier, N-FET, 10k and 4.99k) -> the same across the sense
# resistor (second amplifier, P-FET). The load's other side is ground. The P-FET gate is pulled to the rail,
# so the source stays off while its amplifier has no supply.
for name, rail, full_ma, sense in SOURCES:
    GROUP = "Current source %s: 0 to %d mA, sense %s ohm, rail VQ%s" % (name, full_ma, sense, rail)
    n, rail = "I_" + name, "VQ" + rail
    part("U", "Amplifier_Operational:OPA2333xxDGK", "Package_SO:VSSOP-8_3x3mm_P0.65mm", "OPA2333",
         {3: n + "_IN", 2: n + "_FB1", 1: n + "_O1", 5: n + "_MIR", 6: n + "_FB2", 7: n + "_O2", "V+": rail, "V-": "GND"})
    c("100n", rail)
    r("10k", "SET_" + name, n + "_IN"); c("10n", n + "_IN")     # the converter is powered before this rail: limit the current into the input clamp; 1.6 kHz noise filter
    r("100R", n + "_O1", n + "_G1"); r("1k", n + "_S1", n + "_FB1"); c("1n", n + "_O1", n + "_FB1")
    part("Q", "Transistor_FET:BSS138", F_SOT23, "BSS138", {"G": n + "_G1", "S": n + "_S1", "D": n + "_MIR"})
    r("10k 0.1%", n + "_S1", "GND"); r("4.99k 0.1%", rail, n + "_MIR")
    r("100R", n + "_O2", n + "_G2"); r("1k", n + "_S2", n + "_FB2"); c("1n", n + "_O2", n + "_FB2"); r("100k", rail, n + "_G2")
    part("Q", "Transistor_FET:AO3401A", F_SOT23, "AO3401A", {"G": n + "_G2", "S": n + "_S2", "D": name})
    r("%sR 0.1%% 25ppm" % sense, rail, n + "_S2", fp=F_SENSE[sense])
    part("D", "Device:D_Schottky", "Diode_SMD:D_SOD-123", "reverse clamp", {"K": name, "A": "GND"})

# --- modulator bias, photodiode read-out: seven amplifiers in two quad parts ------------------------
GROUP = "Photodiode read-out (pad held at -2.5 V, output = -2.5 V - I x 1 kohm) and modulator bias (0 to -8.1 V)"
SECTIONS = ((3, 2, 1), (5, 6, 7), (10, 9, 8), (12, 13, 14))               # +, -, output of each quarter
jobs = [("pd", n) for n in PHOTODIODES] + [("bias", n) for n in BIAS] + [("spare", None)]
for k in range(2):
    amp = {"V+": "+12V", "V-": "VNEG"}
    for (plus, minus, out), (job, name) in zip(SECTIONS, jobs[4 * k:4 * k + 4]):
        if job == "pd":
            amp.update({plus: "VB_PD", minus: name, out: "T_%s_O" % name})
            r("1k 0.1%", name, "T_%s_O" % name); c("100p", name, "T_%s_O" % name); r("1k", "T_%s_O" % name, "ADC_" + name); c("10n", "ADC_" + name)
        elif job == "bias":
            amp.update({plus: "GND", minus: "B_%s_FB" % name, out: "B_%s_O" % name})
            r("10k 0.1%", "SET_" + name, "B_%s_FB" % name); r("32.4k 0.1%", "B_%s_FB" % name, "B_%s_O" % name); r("1k", "B_%s_O" % name, name); c("100n", name)
        else:
            amp.update({plus: "GND", minus: "SPARE_O", out: "SPARE_O"})   # unused quarter: follower on ground
    part("U", "Amplifier_Operational:TL074", "Package_SO:SOIC-14_3.9x8.7mm_P1.27mm", "TL074", amp)
    c("100n", "+12V"); c("100n", "VNEG")

# --- cooler driver ------------------------------------------------------------------------------
# Limits: one divider on MAXIP, MAXIN and MAXV (I = V / (10 x 50 mohm), V_cooler = 4 x V). ITEC reads 1.5 V + 8 x 50 mohm x I.
# The limit is the low one unless the fifth wire of the cooler cable is grounded, which only the chip board does: an
# open pin, a four-wire cable, no cable or the stand-in front end leave 0.4 A. The processor reads the limit node (TEC_LIM).
GROUP = "Cooler driver: +/-1.5 A or +/-0.4 A, off until the firmware enables it, zero current while the set pin floats"
part("U", "Driver:MAX1968xUI", "Package_SO:HTSSOP-28-1EP_4.4x9.7mm_P0.65mm_EP2.85x5.4mm", "MAX1968",
     {"VDD": "V5", "PVDD1": "V5", "PVDD2": "V5", "GND": "GND", "PGND": "GND", "CTLI": "TEC_CTLI", "REF": "TEC_REF", "LX1": "TEC_LX1", "LX2": "TEC_LX2",
      "FREQ": "GND", "ITEC": "ITEC", "OS1": "TEC+", "OS2": "TEC-", "CS": "TEC_CS", "~{SHDN}": "TEC_ON", "COMP": "TEC_COMP",
      "MAXIN": "TEC_MAX", "MAXIP": "TEC_MAX", "MAXV": "TEC_MAX"})
r("%gk" % TEC_MIX[1], "TEC_SET", "TEC_CTLI"); r("%gk" % TEC_MIX[0], "TEC_REF", "TEC_CTLI"); c("100n", "TEC_CTLI")
r("100k", "TEC_ON", "GND")
part("L", L_, F_IND, "3.3u 3A", {1: "TEC_LX1", 2: "TEC_CS"}); part("L", L_, F_IND, "3.3u 3A", {1: "TEC_LX2", 2: "TEC-"})
r("50m 1%", "TEC_CS", "TEC+", fp="Resistor_SMD:R_1206_3216Metric")
c("1u", "TEC_CS"); c("1u", "TEC-"); c("10u", "TEC+", "TEC-", fp=F_C10); c("10n", "TEC_COMP"); c("1u", "TEC_REF")
r("%gk" % (TEC_DIVIDER[0] / 1e3), "+3V3", "TEC_MAX"); r("%gk" % (TEC_DIVIDER[1] / 1e3), "TEC_MAX", "GND")
c("100n", "TEC_MAX")
c("10u", "V5", fp=F_C10); c("10u", "V5", fp=F_C10); c("100n", "V5")
part("J", "Connector_Generic:Conn_02x05_Odd_Even", "Connector_PinHeader_2.54mm:PinHeader_2x05_P2.54mm_Vertical", "cable to J13",
     {1: "TEC+", 2: "TEC+", 3: "TEC-", 4: "TEC-", 5: "NTC", 6: "NTC", 7: "GND", 8: "GND", 9: "LIMIT_PIN", 10: "LIMIT_PIN"})

# --- sockets onto the chip board ----------------------------------------------------------------
GROUP = "Sockets under the board, onto the chip board's headers"
ABSORBERS = ("TERM", "TERMb")                             # absorber photodiodes: shorted to ground
UNUSED = ("R1", "R2", "TPD")                              # probe-station test structures: not driven from this board
SOCKETS = {}
for header, (footprint, x, y, angle, pin_net) in sockets().items():
    pins = {p: ("GND" if net in ABSORBERS else net) for p, net in pin_net.items() if net not in UNUSED}
    ref = part("J", "Connector_Generic:Conn_01x%02d" % len(pin_net), footprint, "onto " + header, pins, nc=[p for p, net in pin_net.items() if net in UNUSED])
    SOCKETS[ref] = (x, y, angle)

# --- network, line card, radio ---------------------------------------------------------------------
# A ready-made Ethernet module (controller chip, transformer and jack) on two socket strips: no Ethernet circuit
# of this board's own to review. Its strips are 20.32 mm apart, pin 1 of each 6.4 mm from the module's jack edge.
GROUP = "Network: Ethernet module, write jumper, line-card and radio headers; cooler limit link"
H254 = "Connector_PinHeader_2.54mm:PinHeader_%s_P2.54mm_Vertical"
part("J", "Connector_Generic:Conn_01x06", "Connector_PinSocket_2.54mm:PinSocket_1x06_P2.54mm_Vertical", "Ethernet module J1",
     {1: "GND", 2: "GND", 3: "ETH_MOSI", 4: "ETH_SCK", 5: "ETH_CS", 6: "ETH_INT"})
part("J", "Connector_Generic:Conn_01x06", "Connector_PinSocket_2.54mm:PinSocket_1x06_P2.54mm_Vertical", "Ethernet module J2",
     {1: "GND", 2: "+3V3", 3: "+3V3", 5: "ETH_RST", 6: "ETH_MISO"}, nc=[4])
c("10u", "+3V3", fp=F_C10); c("100n", "+3V3")
r("10k", "ETH_CS", "+3V3"); r("10k", "ETH_INT", "+3V3"); r("10k", "ETH_RST", "GND")      # deselected and held in reset until the firmware runs
# Jumper fitted: network clients may start, set and clear. Open: they may only read and stop (firmware/src/lib.rs).
part("J", "Connector_Generic:Conn_01x02", H254 % "1x02", "NET WRITE", {1: "NET_WRITE", 2: "GND"}); r("10k", "NET_WRITE", "+3V3")
# Line card (10 Gb/s data path): it makes its own supplies from 12 V. Two-wire bus, enable (low at reset), interrupt.
part("J", "Connector_Generic:Conn_02x04_Odd_Even", H254 % "2x04", "LINE CARD",
     {1: "+12V", 2: "+12V", 3: "GND", 4: "GND", 5: "LC_SDA", 6: "LC_SCL", 7: "LC_EN", 8: "LC_INT"})
r("4.7k", "LC_SDA", "+3V3"); r("4.7k", "LC_SCL", "+3V3"); r("10k", "LC_EN", "GND"); r("10k", "LC_INT", "+3V3")
# Radio: a header for a certified module with a serial port. Not fitted, and no firmware for it: a 2.4 GHz
# transmitter lies inside the receiver's band. Check the 3.3 V budget before fitting one.
part("J", "Connector_Generic:Conn_01x06", H254 % "1x06", "RADIO (not fitted)",
     {1: "+3V3", 2: "GND", 3: "RADIO_TX", 4: "RADIO_RX", 5: "RADIO_EN", 6: "GND"})
r("10k", "RADIO_EN", "GND")
# Cooler limit link (see the cooler driver): the transistor is on with its gate at ground, off with it open.
part("Q", "Transistor_FET:AO3401A", F_SOT23, "AO3401A", {"G": "LIMIT_G", "S": "+3V3", "D": "TEC_LINK"})
r("%gk" % (TEC_DIVIDER[2] / 1e3), "TEC_LINK", "TEC_MAX"); r("1M", "LIMIT_G", "+3V3"); r("1k", "LIMIT_PIN", "LIMIT_G")
r("10k", "TEC_MAX", "TEC_LIM"); c("100n", "TEC_LIM")

if __name__ == "__main__":
    with open(os.path.join(HERE, "channels.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["name", "kind", "converter_channel", "full_scale", "unit", "per_volt"])
        for i, (name, rail, full_ma, sense) in enumerate(SOURCES):
            w.writerow([name, "source_" + rail, i, full_ma, "mA", round(MIRROR / sense * 1000, 4)])
        for i, name in enumerate(BIAS):
            w.writerow([name, "bias", len(SOURCES) + i, round(DAC_FULL_SCALE * BIAS_GAIN, 2), "V", BIAS_GAIN])
        for i, name in enumerate(ADC_IN):
            w.writerow([name, "read", i, "", "", ""])
    nets = {}
    for p in parts:
        for net in p["pins"].values():
            nets[net] = nets.get(net, 0) + 1
    print("OK: %d parts, %d nets, %d current sources; sockets %s" % (len(parts), len(nets), len(SOURCES), ", ".join(sorted(SOCKETS))))
