"""Circuit simulation of one current source and the cooler set-point network, with the ngspice engine KiCad ships.

Each current source (controller/circuit.py): set voltage -> 10k / 10n filter -> first amplifier and N-FET put
V_set across 10k, so V_set / 10k flows through 4.99k from the rail -> second amplifier and P-FET copy that
voltage across the sense resistor -> load. I = V_set x 0.499 / R_sense.

Checked here, for the 150 mA (8.25 ohm) and the 20 mA (61.9 ohm) source, each into a laser-like diode:
  - accuracy at 10, 50 and 100 % of full scale (bring-up B10 allows +-2 % +-0.2 mA);
  - the hardware bound: a converter wrongly set to 5 V must give at most 135 % of full scale (B11);
  - full scale again with TRACK_OHM between the transistor and the load: the track from the sense resistor to the
    chip, which controller/check_supply.py holds the boards under;
  - a step from 0 to 80 %, and a small step at 80 %: overshoot and settling, as the sign of a stable loop;
  - the rail switched on (EN_VQ) with the set voltage at 0: no current pulse into the laser.
And the cooler set-point: converter -> 10k -> CTLI, with 100k to the driver's 1.5 V reference and 100n: its
time constant against the 10 ms control step, and the safe state when the converter pin floats.

Models are generic, not the parts' own: amplifiers are a 350 kHz single-pole stage with rail-limited output
(the data-sheet gain-bandwidth of the chosen part), FETs are level-1 models with the data sheets' threshold
and input capacitance, the rail is an ideal 5 V. Run with any Python 3:
    python controller/spice_check.py   ->  results/spice.txt, results/current_source.png
"""
import ctypes
import os
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "results")
DLL = os.environ.get("NGSPICE", r"C:\Program Files\KiCad\10.0\bin\ngspice.dll")
MIRROR, DAC_FS = 4.99 / 10.0, 2.5
TRACK_OHM = 1.0                                           # track between sense resistor and chip: check_supply.py holds the boards to it

MODELS = """
.subckt amp inp inn out vcc vee
* 350 kHz gain-bandwidth, open-loop gain 1e5, output within 50 mV of the rails, 50 ohm output
E1 n1 0 inp inn 1e5
R1 n1 n2 1k
C1 n2 0 45.5u
B1 n3 0 V = max(min(V(n2), V(vcc) - 0.05), V(vee) + 0.05)
Ro n3 out 50
.ends
.model nfet nmos (level=1 vto=1.3 kp=0.25 lambda=0.01)
.model pfet pmos (level=1 vto=-0.9 kp=8 lambda=0.01)
.model laser d (is=1e-9 n=1.6 rs=4 cjo=20p)
.model clamp d (is=1e-6 n=1.05 rs=0.1)
"""


def source(sense, set_wave):
    """One current source as wired in controller/circuit.py; the load is the laser model with 2 nH of wire."""
    return """
Vq rail 0 5
Vset set 0 %s
R10 set in 10k
C10 in 0 10n
Xa1 in fb1 o1 rail 0 amp
Rg1 o1 g1 100
Rf1 s1 fb1 1k
Cf1 o1 fb1 1n
M1 mir g1 s1 s1 nfet w=1 l=1
Cgs1 g1 s1 40p
Cgd1 g1 mir 10p
Rs1 s1 0 10k
Rm rail mir 4.99k
Xa2 mir fb2 o2 rail 0 amp
Rg2 o2 g2 100
Rf2 s2 fb2 1k
Cf2 o2 fb2 1n
Rpu rail g2 100k
M2 drn g2 s2 s2 pfet w=1 l=1
Cgs2 g2 s2 600p
Cgd2 g2 drn 80p
Rsense rail s2 %g
Lw drn led 2n
Dl led 0 laser
Dc 0 drn clamp
""" % (set_wave, sense)


class Spice:
    def __init__(self):
        self.lib = ctypes.CDLL(DLL)
        self.log = []
        out = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_void_p)
        self._keep = (out(lambda s, i, p: self.log.append(s.decode(errors="replace")) or 0),
                      ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_void_p)(lambda s, i, p: 0),
                      ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_int, ctypes.c_bool, ctypes.c_bool, ctypes.c_int, ctypes.c_void_p)(lambda *a: 0))
        self.lib.ngSpice_Init(self._keep[0], self._keep[1], self._keep[2], None, None, None, None)
        self.lib.ngGet_Vec_Info.restype = ctypes.POINTER(VecInfo)

    def run(self, netlist, analysis):
        lines = ["* check"] + netlist.strip().splitlines() + [".end"]
        arr = (ctypes.c_char_p * (len(lines) + 1))(*[l.encode() for l in lines], None)
        self.log.clear()
        assert self.lib.ngSpice_Circ(arr) == 0, "\n".join(self.log[-20:])
        assert self.lib.ngSpice_Command(analysis.encode()) == 0, "\n".join(self.log[-20:])
        bad = [l for l in self.log if "error" in l.lower() or "singular" in l.lower() or "too small" in l.lower()]
        assert not bad, "\n".join(bad)

    def vec(self, name):
        v = self.lib.ngGet_Vec_Info(name.encode())
        assert v, "no vector " + name
        return np.array(v.contents.v_realdata[:v.contents.v_length])


class VecInfo(ctypes.Structure):
    _fields_ = [("v_name", ctypes.c_char_p), ("v_type", ctypes.c_int), ("v_flags", ctypes.c_short),
                ("v_realdata", ctypes.POINTER(ctypes.c_double)), ("v_compdata", ctypes.c_void_p), ("v_length", ctypes.c_int)]


def settle(t, i, final, t0, band=0.01):
    """Time after t0 from which the current stays within band x final."""
    out = np.abs(i - final) > band * final
    late = np.where(out & (t > t0))[0]
    return (t[late[-1]] - t0) if len(late) else 0.0


def main():
    sp = Spice()
    rows, figure = [], plt.subplots(1, 2, figsize=(11, 4))
    ax = figure[1]
    for name, full_ma, sense in (("GAIN", 150, 8.25), ("PHASE", 20, 61.9)):
        # DC: converter voltage swept 0 to 5 V
        sp.run(MODELS + source(sense, "dc 0"), "dc vset 0 5 0.01")
        vset = sp.vec("set")
        i_load = (5.0 - sp.vec("s2")) / sense * 1e3
        for frac in (0.1, 0.5, 1.0):
            want = frac * DAC_FS * MIRROR / sense * 1e3          # the design value; the rounded full scale is 0.8 % lower
            got = float(np.interp(frac * DAC_FS, vset, i_load))
            rows.append((name, "%d %% of full scale" % (frac * 100), "%.2f mA" % got, "%.2f mA" % want,
                         "%+.2f %%" % ((got / want - 1) * 100), "pass" if abs(got - want) <= 0.02 * want + 0.2 else "FAIL"))
        top = float(i_load.max())
        rows.append((name, "converter at 5 V (fault)", "%.1f mA" % top, "at most %.1f mA (135 %%)" % (1.35 * full_ma),
                     "%.0f %% of full scale" % (top / full_ma * 100), "pass" if top <= 1.35 * full_ma * 1.01 else "FAIL"))
        ax[0].plot(vset, i_load / full_ma * 100, label="%s (%d mA, %g ohm)" % (name, full_ma, sense))
        # full scale with the most track the boards may have between sense resistor and chip: the source must still reach it
        sp.run(MODELS + source(sense, "dc 0").replace("Lw drn led 2n", "Rt drn trk %g\nLw trk led 2n" % TRACK_OHM), "dc vset 0 5 0.01")
        got, want = float(np.interp(DAC_FS, sp.vec("set"), (5.0 - sp.vec("s2")) / sense * 1e3)), DAC_FS * MIRROR / sense * 1e3
        rows.append((name, "100 %% of full scale through %g ohm of track" % TRACK_OHM, "%.2f mA" % got, "%.2f mA" % want,
                     "%+.2f %%" % ((got / want - 1) * 100), "pass" if abs(got - want) <= 0.02 * want + 0.2 else "FAIL"))
        # transient: 0 -> 80 % at 0.5 ms, then 80 -> 88 % at 3 ms
        wave = "pwl(0 0 0.5m 0 0.501m %g 3m %g 3.001m %g)" % (0.8 * DAC_FS, 0.8 * DAC_FS, 0.88 * DAC_FS)
        sp.run(MODELS + source(sense, wave), "tran 0.2u 5m")      # from the operating point, rail already up
        t, i_t = sp.vec("time"), (5.0 - sp.vec("s2")) / sense * 1e3
        for t0, t1, final, label in ((0.5e-3, 3e-3, 0.8 * DAC_FS * MIRROR / sense * 1e3, "step 0 to 80 %"), (3e-3, 5e-3, 0.88 * DAC_FS * MIRROR / sense * 1e3, "step 80 to 88 %")):
            win = (t > t0) & (t < t1)
            over = (i_t[win].max() - final) / final * 100
            rows.append((name, label, "overshoot %.1f %%" % max(over, 0), "settles to 1 %% in %.0f us" % (settle(t[win], i_t[win], final, t0) * 1e6),
                         "", "pass" if over < 5 else "check"))
        ax[1].plot(t * 1e3, i_t / full_ma * 100, label=name)
        # rail switched on (EN_VQ) with the set voltage at 0: the 200 us ramp is assumed, the regulator's own is slower
        sp.run(MODELS + source(sense, "dc 0").replace("Vq rail 0 5", "Vq rail 0 pwl(0 0 0.2m 5)"), "tran 0.2u 2m")
        peak = float(((sp.vec("rail") - sp.vec("s2")) / sense * 1e3).max())
        rows.append((name, "rail switched on, set at 0", "peak %.2f mA" % peak, "no pulse: under 2 % of full scale", "",
                     "pass" if peak < 0.02 * full_ma else "FAIL"))

    # cooler set-point: converter -> 10k -> CTLI; 100k to the 1.5 V reference; 100n. The converter pin is let go at 6 ms.
    net = """
Vref ref 0 1.5
Vd dac 0 pwl(0 1.5 1m 1.5 1.001m 2.5)
S1 dac pin ctl 0 sw
Vctl ctl 0 pwl(0 1 6m 1 6.001m 0)
.model sw sw (vt=0.5 ron=1 roff=1e12)
Rmix pin ctli 10k
Rref ref ctli 100k
Cc ctli 0 100n
"""
    sp.run(net, "tran 5u 60m uic")
    t, v = sp.vec("time"), sp.vec("ctli")
    final = 1.5 + (2.5 - 1.5) * 100 / 110
    tau = float(np.interp(1.5 + (final - 1.5) * (1 - np.exp(-1)), v[(t > 1e-3) & (t < 6e-3)], t[(t > 1e-3) & (t < 6e-3)]) - 1e-3)
    rows.append(("cooler set-point", "time constant", "%.2f ms" % (tau * 1e3), "well under the 10 ms step", "", "pass" if tau < 2e-3 else "check"))
    released = float(v[-1])
    after = (t > 6e-3)
    tau_off = float(np.interp(1.5 + (v[after][0] - 1.5) * np.exp(-1), v[after][::-1], t[after][::-1]) - 6e-3)
    rows.append(("cooler set-point", "time constant after the pin floats", "%.1f ms" % (tau_off * 1e3), "100k x 100n = 10 ms", "", "pass" if abs(tau_off - 0.01) < 0.002 else "check"))
    rows.append(("cooler set-point", "converter pin floating, 54 ms later", "CTLI %.3f V" % released, "1.5 V: no cooler current",
                 "%.1f mA in the cooler" % ((released - 1.5) / 0.5 * 1e3), "pass" if abs(released - 1.5) < 0.02 else "FAIL"))

    a, b = figure[1]
    a.set(xlabel="converter output (V)", ylabel="current (% of full scale)", title="Set voltage to current (the two sources coincide)")
    a.axhline(135, color="C3", ls="--", lw=0.8); a.axvline(2.5, color="grey", ls=":", lw=0.8); a.legend(); a.grid(alpha=0.3)
    b.set(xlabel="time (ms)", ylabel="current (% of full scale)", title="Step to 80 %, then 80 to 88 %"); b.legend(); b.grid(alpha=0.3)
    figure[0].tight_layout()
    os.makedirs(OUT, exist_ok=True)
    figure[0].savefig(os.path.join(OUT, "current_source.png"), dpi=130)
    lines = ["# Circuit simulation (controller/spice_check.py, ngspice from KiCad)", "",
             "Generic models (see the script): this checks the circuit's structure and margins, not the parts' own behaviour.", "",
             "| Circuit | Case | Result | Expected | Error | |", "|---|---|---|---|---|---|"] + ["| %s |" % " | ".join(r) for r in rows]
    with open(os.path.join(OUT, "spice.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print("\n".join(lines[4:]))
    failed = [r for r in rows if r[-1] != "pass"]             # "check" stops the build too: it is a result to look at
    sys.exit("spice_check, not passed:\n  " + "\n  ".join(" | ".join(r) for r in failed) if failed else 0)


if __name__ == "__main__":
    main()
