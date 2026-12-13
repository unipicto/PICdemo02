"""Stand-in front end: a catalogue 10 Gb/s cooled transmitter (laser with electro-absorption modulator) and a
receiver with amplifier in place of the chip, on the same headers and jacks. This file holds the limits that
keep the controller inside the parts' ratings, and checks them. Run it: it prints the table and asserts.

Part figures: the two data sheets named in docs/requirements.md (rows S1 to S9). The receiver sheet is
preliminary and the transmitter sheet's tables were read from extracted text: confirm against the parts bought.
"""
import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "controller"))
from circuit import BIAS_GAIN, DAC_FULL_SCALE, PD_BIAS, SOURCES, TEC_DIVIDER, TEC_LIMIT_RAIL, TEC_SENSE, V_RAIL    # the controller as drawn

# --- the parts ---------------------------------------------------------------------------------
LASER_OP_MAX, LASER_ABS_MAX, LASER_VF = 95.0, 125.0, (1.06, 1.6)      # mA end of life, mA absolute, V
EA_ABS_MAX, EA_BIAS, EA_CURRENT_MAX = 2.5, (-1.0, -0.4, 0.0), 40.0   # V reverse; V bias lowest, typical, highest; mA into the bias source
DRIVE_VPP = 2.0                                                       # V, requirement D1: it rides on the bias
TEC_ABS = (0.6, 0.9)                                                  # A, V
TEC_NEED = (0.5, 0.9)                                                 # A at the hottest case, V
NTC_R25, NTC_B, NTC_I_MAX, T_SET, T_RANGE = 10e3, 3900.0, 100e-6, 45.0, (40.0, 50.0)
MONITOR_REVERSE_MAX = 10.0                                            # V
RX_SUPPLY, RX_CURRENT = (2.97, 3.63), 44.0                           # V, mA

# --- the controller, rev B ---------------------------------------------------------------------
# Limit divider from the 3.3 V rail. A P-channel transistor puts the link resistor in parallel with the
# upper one while its gate is grounded: only the chip board grounds it, through one pin of the cooler cable.
TEC_UP, TEC_LOW, TEC_LINK = TEC_DIVIDER
NTC_REF, NTC_FIXED = 2.5, 10e3
BIAS_SERIES = 1e3
VEE, VEE_MAX_MA = -3.3, 250.0
ADC_ZERO, ADC_LSB = 32768, 0.0003125                                  # firmware/src/lib.rs adc_code()

# --- on the stand-in board ---------------------------------------------------------------------
LASER_SERIES = 27.0      # ohm: the current source runs out of voltage before the laser's absolute maximum
NTC_SERIES = 12e3        # ohm: keeps the thermistor current under its maximum
BIAS_TOP, BIAS_BOTTOM = 1.3e3, 1e3                                    # divider to the follower's base
VBE, GAIN = (1.05, 1.45), 1000                                        # two-transistor follower: drop unloaded and at full load (estimates), least current gain
TERMINATION = 50.0       # ohm to ground inside the transmitter, if it is DC-coupled (not stated in the sheet)


def tec_limit(linked):
    """Cooler limit (A, V): open link (no chip board on the cable) gives the low one."""
    up = TEC_UP * TEC_LINK / (TEC_UP + TEC_LINK) if linked else TEC_UP
    v = TEC_LIMIT_RAIL * TEC_LOW / (up + TEC_LOW)
    return v / (10 * TEC_SENSE), 4 * v


def ntc(t):
    return NTC_R25 * math.exp(NTC_B * (1 / (t + 273.15) - 1 / 298.15))


def ntc_code(t):
    """Read-out converter code at temperature t with the series resistor in place."""
    return round(ADC_ZERO + NTC_REF * (NTC_SERIES + ntc(t)) / (NTC_FIXED + NTC_SERIES + ntc(t)) / ADC_LSB)


def laser_limit(vf):
    """Most current the GAIN source can push through the series resistor, mA."""
    sense = next(s[3] for s in SOURCES if s[0] == "GAIN")
    return (V_RAIL - vf) / (sense + LASER_SERIES) * 1000


def ea_bias(v_set, vbe, load_ma=0.0, gain=GAIN):
    """Modulator bias for a set voltage at the controller's converter (0 to 2.5 V)."""
    source = BIAS_SERIES + BIAS_TOP
    base = (v_set * BIAS_GAIN / source + load_ma / gain * 1e-3) / (1 / source + 1 / BIAS_BOTTOM)   # the base current lifts the node
    return base + vbe


if __name__ == "__main__":
    low, high = tec_limit(False), tec_limit(True)
    print("cooler limit, no chip board on the cable  %.2f A, %.2f V   (part: %.1f A, %.1f V absolute)" % (*low, *TEC_ABS))
    print("cooler limit, chip board on the cable     %.2f A, %.2f V" % high)
    assert low[0] < TEC_ABS[0] and low[1] < TEC_ABS[1] and abs(high[0] - 1.5) < 0.01 and abs(high[1] - 3.0) < 0.02
    # worst case for the small cooler: rail 3 % high, both resistors 1 % the wrong way, 1 uA of leakage into the node (estimate)
    worst = TEC_LIMIT_RAIL * 1.03 * TEC_LOW * 1.01 / (TEC_UP * 0.99 + TEC_LOW * 1.01) + 1e-6 * TEC_UP * TEC_LOW / (TEC_UP + TEC_LOW)
    print("  worst case without the chip board      %.2f A, %.2f V" % (worst / (10 * TEC_SENSE), 4 * worst))
    assert worst / (10 * TEC_SENSE) < TEC_ABS[0] and 4 * worst < TEC_ABS[1]
    print("  shortcut: 0.40 A is under the 0.50 A the part may need at a 75 C case; raise the lower resistor if a hot case is ever tested")

    lim = [laser_limit(vf) for vf in LASER_VF]
    print("laser current, hard limit                 %.0f to %.0f mA   (works to %.0f, absolute %.0f)" % (min(lim), max(lim), LASER_OP_MAX, LASER_ABS_MAX))
    assert LASER_OP_MAX <= min(lim) and max(lim) < LASER_ABS_MAX
    assert (max(lim) / 1000) ** 2 * LASER_SERIES < 0.5 * 1.0, "series resistor above half of a 1 W part"

    i_ntc = NTC_REF / (NTC_FIXED + NTC_SERIES + ntc(T_RANGE[1]))
    print("thermistor current at %.0f C               %.0f uA   (maximum %.0f)" % (T_RANGE[1], i_ntc * 1e6, NTC_I_MAX * 1e6))
    assert i_ntc < NTC_I_MAX
    per_k = ntc_code(T_SET) - ntc_code(T_SET + 1)
    print("set point %.0f C, too hot at 55 C           codes %d, %d   (%d codes per kelvin)" % (T_SET, ntc_code(T_SET), ntc_code(55.0), per_k))
    assert per_k >= 15 and ntc_code(55.0) < ntc_code(T_SET)
    firmware = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "firmware", "src", "lib.rs"), encoding="utf-8").read()
    assert all("%d_%03d" % divmod(ntc_code(t), 1000) in firmware for t in (T_SET, 55.0)), "firmware STANDIN codes differ from this file"

    idle = ea_bias(DAC_FULL_SCALE, VBE[0])                           # laser off: nothing loads the follower
    work = ea_bias(DAC_FULL_SCALE, VBE[1], EA_CURRENT_MAX + -EA_BIAS[0] / TERMINATION * 1000)
    print("modulator bias, full code                 %.2f V unloaded, %.2f V at full load   (typical %.1f, lowest %.1f)" % (idle, work, EA_BIAS[1], EA_BIAS[0]))
    print("modulator peak with %.1f V drive on top    %.2f V   (absolute -%.1f)" % (DRIVE_VPP, idle - DRIVE_VPP / 2, EA_ABS_MAX))
    assert -EA_ABS_MAX < idle - DRIVE_VPP / 2 and work <= EA_BIAS[1] - 0.4
    print("  shortcut: full load reaches %.2f V, not the sheet's lowest %.1f V; more would pass the absolute maximum with the drive on top" % (work, EA_BIAS[0]))
    print("  not single-fault safe: a shorted follower puts %.1f V on a %.1f V part" % (VEE, EA_ABS_MAX))

    vee = RX_CURRENT + EA_CURRENT_MAX + EA_ABS_MAX / TERMINATION * 1000
    print("load on the -3.3 V rail                   %.0f mA of %.0f" % (vee, VEE_MAX_MA))
    assert vee < 0.6 * VEE_MAX_MA and RX_SUPPLY[0] <= -VEE <= RX_SUPPLY[1] and -PD_BIAS < MONITOR_REVERSE_MAX
    print("OK")
