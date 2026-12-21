"""Behavioural simulation of the demonstrator: devices, 10.3125 GBd NRZ link, eye, BER.

Run:  python link_sim.py   ->  results/*.png and results/summary.md

Every number comes from demo_params.py. The device values there are assumptions
(demofab has no device data), frozen before the pass/fail comparison. The result is
"meets / misses the IEEE 802.3 Clause 52 per-lane limits under the stated
assumptions", not a qualification of a real chip.

shortcut: behavioural models (L-I line, saturating gain, lumped RLC electrode, ideal
Gaussian AWG passbands, linear fibre with dispersion only, Gaussian noise). Replace
each with measured data or a foundry compact model when a real PDK is used.
"""
import os
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.path import Path
from scipy import signal
from scipy.optimize import brentq
from scipy.special import erfc

import connector_sim as con
from demo_params import LIMITS, P, nominal

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "results")
C0, Q_E, H_PLANCK = 299792458.0, 1.602176634e-19, 6.62607015e-34
SPB = 32                                   # samples per bit
NOISE_BW = 1.05                            # noise bandwidth / 3 dB bandwidth, 4th-order Bessel-Thomson (assumed)
Q_1E12 = 7.034
LINE_CARD_SWING = 2.0                      # V single-ended: the most the line card's driver gives by its data sheet (linecard/circuit.py)
FRAME_BYTES, RATE = 1518 + 8, 10e9         # the longest ordinary Ethernet frame with its preamble; payload rate in bit/s
FRAME_BITS = FRAME_BYTES * 8 * 66 // 64    # on the line, in the 64b/66b code


def frame_loss(ber):
    """Share of full-length frames with at least one bit error: one bad bit fails the frame's checksum."""
    return -np.expm1(FRAME_BITS * np.log1p(-ber))


def dbm(watt):
    return 10 * np.log10(np.asarray(watt) * 1e3)


def watt(dbm_):
    return 1e-3 * 10 ** (np.asarray(dbm_) / 10)


def ber_of_q(q):
    return 0.5 * erfc(q / np.sqrt(2))


# --- devices ---------------------------------------------------------------
def laser_power(p, current):
    return p["laser_slope"] * np.clip(current - p["laser_threshold"], 0, None)


def soa_out(p, p_in, gain_db=None):
    """Output power of a gain block whose gain compresses as G0 / (1 + Pout / Psat)."""
    g0, psat = 10 ** ((p["soa_gain"] if gain_db is None else gain_db) / 10), watt(p["soa_psat"])
    a = p_in * g0
    return (-psat + np.sqrt(psat**2 + 4 * psat * a)) / 2


def electrode_response(p, f):
    """Voltage on the modulator junction / its DC value: 50 ohm source, bond wire,
    junction (Rs + C) to ground, bond wire, 50 ohm termination on the board."""
    w = 2j * np.pi * np.where(f == 0, 1e-3, f)
    z_c = 1 / (w * p["mzm_cap"])
    z_m = p["mzm_rs"] + z_c
    z_right = w * p["bond_l"] + p["z0"]
    z_p = z_m * z_right / (z_m + z_right)
    v_a = z_p / (p["z0"] + w * p["bond_l"] + z_p)
    return 2 * v_a * z_c / z_m                   # x2: a matched DC load sees half the source voltage


def eo_bandwidth(p):
    f = np.linspace(1e8, 40e9, 4000)
    h = np.abs(electrode_response(p, f))
    below = np.nonzero(h < np.sqrt(0.5))[0]
    return f[below[0]] if len(below) else f[-1]


def connector_loss(p, ports_out=0):
    """Mated expanded-beam connector, AR coated; ports_out = pitches from the array centre (hot case)."""
    wl = p["wavelength"] * 1e6
    t_chip, _ = con.lens(con.W_CHIP, wl)
    drift = ports_out * con.PITCH * (con.CTE_RESIN - con.CTE_INP) * con.DELTA_T
    hot = con.db(con.overlap(con.W_BEAM, con.W_BEAM, tilt=drift / (t_chip / con.index(wl)), wl=wl))
    gap = con.db(1 / (1 + (con.GAP * wl / (2 * np.pi * con.W_BEAM**2)) ** 2))
    return con.db(con.T_AR_COATED) + gap + hot + p["facet_mode"] + p["facet_align"]


def tx_on_power(p, hot=False):
    """Power in the fibre with the modulator fully on (W)."""
    chip = soa_out(p, laser_power(p, p["laser_current"]))
    loss = p["mzm_loss"] + p["wg_loss"] * p["tx_path"] + connector_loss(p, 1 if hot else 0)
    return chip * 10 ** (-loss / 10)


def rx_loss(p):
    """Fibre to photodiode, passive parts only: connector (centre port, no drift), waveguide, demultiplexer."""
    return connector_loss(p, 0) + p["wg_loss"] * p["rx_path"] + p["awg_loss"]


def rx_gain(p):
    """Fibre to photodiode, power ratio, with the receive amplifier (small signal)."""
    return 10 ** ((p["rx_soa_gain"] - rx_loss(p)) / 10)


def rx_ase(p):
    """The receive amplifier's spontaneous emission at a photodiode: (A per A of signal current
    for the signal beat, A^2 for the emission beating with itself, A of direct current), all per Hz.
    One polarisation beats with the signal, both reach the photodiode through one 200 GHz AWG passband."""
    gain = 10 ** (p["rx_soa_gain"] / 10)
    after = 10 ** (-(p["wg_loss"] * (p["rx_path"] - p["rx_pre_path"]) + p["awg_loss"]) / 10)
    density = 10 ** (p["rx_soa_nf"] / 10) / 2 * H_PLANCK * C0 / p["wavelength"] * (gain - 1) * after * p["pd_resp"]   # A/Hz
    optical_bw = p["awg_spacing"] / 2
    return 4 * density, 4 * density**2 * optical_bw, 2 * density * optical_bw


def awg_channel(p, f_offset, channel):
    """Power transmission of one demultiplexer channel: Gaussian passband, 3 dB width = half the spacing."""
    sigma = 0.5 * p["awg_spacing"] / (2 * np.sqrt(np.log(2)))
    gauss = np.exp(-((f_offset - channel * p["awg_spacing"]) / sigma) ** 2)
    return 10 ** (-p["awg_loss"] / 10) * np.maximum(gauss, 10 ** (p["awg_xtalk"] / 10))


# --- waveforms -------------------------------------------------------------
def prbs9():
    state, bits = 0x1FF, []
    for _ in range(511):
        bits.append(state & 1)
        state = (state >> 1) | (((state ^ (state >> 4)) & 1) << 8)   # x^9 + x^5 + 1
    return np.array(bits)


BITS = prbs9()
N = len(BITS) * SPB


def freq(p):
    return np.fft.fftfreq(N, 1 / (p["bit_rate"] * SPB))


def tx_field(p, chirp=+1, ideal=False):
    """Optical field envelope at the modulator output, 1 = fully on. chirp = +-1 picks
    the bias slope: the data is the same, the phase modulation changes sign."""
    f = freq(p)
    nrz = np.repeat(BITS, SPB) - 0.5
    sigma_t = p["drive_rise"] / 1.683                       # Gaussian edge, 20-80 %
    h = np.exp(-2 * (np.pi * f * sigma_t) ** 2)
    if not ideal:
        h = h * electrode_response(p, f)
    volt = p["drive_vpp"] * np.real(np.fft.ifft(np.fft.fft(nrz) * h))
    phase = np.pi * volt / p["mzm_vpi"]
    if ideal:                                                # push-pull, no imbalance: chirp-free reference
        return np.sqrt((1 + np.sin(phase)) / 2).astype(complex)
    d = 10 ** (-p["mzm_static_er"] / 20)
    field = 0.5 * ((1 + d) * np.exp(1j * phase) + (1 - d) * np.exp(0.5j * np.pi))   # single-arm drive at quadrature
    return field / (1 + 0j) if chirp > 0 else np.conj(field)


def fibre(p, field, length):
    f = freq(p)
    beta2 = -p["fibre_dispersion"] * p["wavelength"] ** 2 / (2 * np.pi * C0)
    return np.fft.ifft(np.fft.fft(field) * np.exp(0.5j * beta2 * (2 * np.pi * f) ** 2 * length))


def reference_receiver(p, power):
    b, a = signal.bessel(4, 2 * np.pi * p["rx_bandwidth"], "low", analog=True, norm="mag")
    _, h = signal.freqs(b, a, 2 * np.pi * freq(p))
    return np.real(np.fft.ifft(np.fft.fft(power) * h))


def align(y):
    """Remove the filter delay: shift y so that bit k occupies samples k*SPB ... (k+1)*SPB."""
    ideal = np.repeat(BITS, SPB) - 0.5
    shift = np.argmax(np.real(np.fft.ifft(np.fft.fft(y - y.mean()) * np.conj(np.fft.fft(ideal)))))
    return np.roll(y, -shift)


def mask_polygons(margin=0.0):
    x1, x2, x3, y1, y2, y3 = LIMITS["mask"][0]
    inner = np.array([(x1, 0.5), (x2, 1 - y2), (x3, 1 - y1), (1 - x3, 1 - y1), (1 - x2, 1 - y2),
                      (1 - x1, 0.5), (1 - x2, y2), (1 - x3, y1), (x3, y1), (x2, y2)])
    inner = 0.5 + (inner - 0.5) * (1 + margin)
    return inner, 1 + y3 * (1 - margin), -y3 * (1 - margin)


def eye_metrics(y):
    """Levels, extinction ratio, OMA, worst-case opening and mask margin of an aligned waveform."""
    rows = y.reshape(len(BITS), SPB)
    centre = rows[:, int(0.4 * SPB):int(0.6 * SPB)].mean(axis=1)
    one, zero = centre[BITS == 1].mean(), centre[BITS == 0].mean()
    k = SPB // 2
    opening = rows[BITS == 1, k].min() - rows[BITS == 0, k].max()
    x = np.tile((np.arange(SPB) + 0.5) / SPB, len(BITS))
    pts = np.column_stack([x, (y - zero) / (one - zero)])

    def hits(m):
        inner, top, bottom = mask_polygons(m)
        return Path(inner).contains_points(pts).sum() + (pts[:, 1] > top).sum() + (pts[:, 1] < bottom).sum()

    margin = -1.0
    for m in np.arange(0, 1.0, 0.01):
        if hits(m):
            break
        margin = m
    return dict(one=one, zero=zero, er_db=10 * np.log10(one / max(zero, 1e-12)), oma=one - zero, avg=y.mean(),
                opening=opening, closure_db=10 * np.log10((one - zero) / max(opening, 1e-12)),
                mask_margin=margin, mask_hits=int(hits(0.0)), points=pts)


def receiver_ber(p, power_at_fibre_end):
    """BER of the chip's receiver for an optical waveform (W) arriving at its connector."""
    beat, self_beat, ase_dc = rx_ase(p)
    current = p["pd_resp"] * power_at_fibre_end * rx_gain(p) + p["pd_dark"]
    current = align(reference_receiver(p, current))          # the amplifier is modelled as the same filter
    sample = current.reshape(len(BITS), SPB)[:, SPB // 2]
    bw = NOISE_BW * p["rx_bandwidth"]
    sigma = np.sqrt((p["tia_noise"] ** 2 + 2 * Q_E * (sample + ase_dc) + sample**2 * 10 ** (p["laser_rin"] / 10)
                     + beat * sample + self_beat) * bw)
    best = 1.0
    for th in np.linspace(sample.min(), sample.max(), 201)[1:-1]:
        q = np.where(BITS == 1, sample - th, th - sample) / sigma
        best = min(best, ber_of_q(q).mean())
    return best


def sensitivity_oma(p, shape, oma_per_avg):
    """Received OMA (dBm, at the chip's connector) for BER 1e-12, for a unit-average waveform shape."""
    target = np.log10(LIMITS["ber"][0])
    avg_dbm = brentq(lambda a: np.log10(max(receiver_ber(p, shape * watt(a)), 1e-300)) - target, -35, 5, xtol=0.01)
    return avg_dbm + 10 * np.log10(oma_per_avg)


# --- fast figures for the tolerance run ------------------------------------
def static_figures(p):
    swing = np.pi * p["drive_vpp"] / p["mzm_vpi"] / 2
    d = 10 ** (-p["mzm_static_er"] / 10)
    hi, lo = (1 + np.sin(swing)) / 2 + d, (1 - np.sin(swing)) / 2 + d
    on = tx_on_power(p, hot=True)
    # Q = I1 / (sigma1 + sigma0) with sigma1^2 = sigma0^2 + beat * I1 * bw solves to I1 = 2 Q sigma0 + Q^2 beat bw.
    beat, self_beat, ase_dc = rx_ase(p)
    bw = NOISE_BW * p["rx_bandwidth"]
    one = 2 * Q_1E12 * np.sqrt((p["tia_noise"] ** 2 + 2 * Q_E * ase_dc + self_beat) * bw) + Q_1E12**2 * beat * bw
    return dict(er_db=10 * np.log10(hi / lo), launch_avg=dbm(on * (hi + lo) / 2), launch_oma=dbm(on * (hi - lo)),
                eo_bw=eo_bandwidth(p), rx_sens=dbm(one / p["pd_resp"] / rx_gain(p)))


# --- self-checks -------------------------------------------------------------
assert abs(ber_of_q(Q_1E12) / 1e-12 - 1) < 0.02
_off = dict(nominal(), rx_soa_gain=0.0)        # amplifier off: no emission, the thermal-noise formula is left
assert rx_ase(_off) == (0, 0, 0) and abs(static_figures(_off)["rx_sens"] - rx_loss(_off)
           - dbm(2 * Q_1E12 * _off["tia_noise"] * np.sqrt(NOISE_BW * _off["rx_bandwidth"]) / _off["pd_resp"])) < 1e-9
assert abs(abs(electrode_response(nominal(), np.array([0.0]))[0]) - 1) < 1e-6
_p = nominal()
_e = tx_field(_p)
assert abs(np.mean(np.abs(fibre(_p, _e, 40e3)) ** 2) / np.mean(np.abs(_e) ** 2) - 1) < 1e-9, "fibre model must conserve power"
assert len(BITS) == 511 and BITS.sum() == 256, "PRBS9 has 256 ones in 511 bits"


def swing_sweep(volts=np.arange(0.5, 3.01, 0.25)):
    """Every per-lane limit against the drive swing, at the low, nominal and high Vpi: sizes the driver.
    Rows of (vpi, vpp, extinction dB, launch OMA dBm, average dBm, mask hits, link margin dB, all met)."""
    L = {k: v[0] for k, v in LIMITS.items()}
    rows = []
    for vpi in (P["mzm_vpi"][1], P["mzm_vpi"][0], P["mzm_vpi"][2]):
        for vpp in volts:
            p = dict(nominal(), mzm_vpi=vpi, drive_vpp=float(vpp))
            on = tx_on_power(p, hot=True)
            best = None
            for chirp in (+1, -1):                                  # the bias slope stays an operating choice
                e = tx_field(p, chirp)
                far = np.abs(fibre(p, e, p["fibre_length"])) ** 2
                opening = eye_metrics(align(reference_receiver(p, far)))["opening"]
                if best is None or opening > best[0]:
                    best = (opening, e, far)
            _, e, far = best
            b2b = eye_metrics(align(reference_receiver(p, np.abs(e) ** 2)))
            oma, avg = dbm(on * b2b["oma"]), dbm(on * b2b["avg"])
            try:
                margin = oma - L["channel_loss"] - sensitivity_oma(p, far / far.mean(), b2b["oma"] / b2b["avg"])
            except ValueError:                                      # eye closed: no power in the search range reaches 1e-12
                margin = float("-inf")
            ok = (b2b["er_db"] >= L["er_min"] and oma >= L["launch_oma_min"] and L["launch_avg_min"] <= avg <= L["launch_avg_max"]
                  and b2b["mask_hits"] == 0 and margin >= 0)
            rows.append((vpi, float(vpp), b2b["er_db"], oma, avg, b2b["mask_hits"], margin, ok))
    return rows


def main():
    os.makedirs(OUT, exist_ok=True)
    p = nominal()
    rows = []                                               # (quantity, value, unit, limit text, verdict)

    def check(name, value, unit, low=None, high=None, fmt="%.2f"):
        ok = (low is None or value >= low) and (high is None or value <= high)
        lim = " and ".join(t for t in (low is not None and ">= %g" % low, high is not None and "<= %g" % high) if t)
        rows.append((name, fmt % value, unit, lim or "-", ("PASS" if ok else "FAIL") if lim else "info"))
        return ok

    save = lambda name: (plt.tight_layout(), plt.savefig(os.path.join(OUT, name), dpi=130), plt.close())

    # 1. laser
    i = np.linspace(0, 120e-3, 200)
    fig, ax = plt.subplots(1, 2, figsize=(10, 4))
    for key, style in ((0, "-"), (1, ":"), (2, ":")):
        q = dict(p, laser_threshold=P["laser_threshold"][key], laser_slope=P["laser_slope"][(0, 2, 1)[key]])
        ax[0].plot(i * 1e3, laser_power(q, i) * 1e3, style, color="C0")
    ax[0].axvline(p["laser_current"] * 1e3, color="grey", lw=0.8)
    ax[0].set(xlabel="gain-section current (mA)", ylabel="power in the waveguide (mW)", title="DBR laser L-I (nominal and corners)")
    it = np.linspace(0, 50e-3, 100)
    ax[1].plot(it * 1e3, -p["dbr_tuning"] * 1e9 * np.sqrt(it / 50e-3))
    ax[1].set(xlabel="rear-grating current (mA)", ylabel="wavelength shift (nm)", title="DBR tuning (square-root law)")
    for a in ax:
        a.grid(alpha=0.3)
    save("laser.png")
    p_laser = laser_power(p, p["laser_current"])

    # 2. amplifier
    pin = np.linspace(-20, 12, 100)
    plt.figure(figsize=(5.5, 4))
    plt.plot(pin, dbm(soa_out(p, watt(pin))) - pin)
    plt.axvline(dbm(p_laser), color="grey", lw=0.8)
    plt.xlabel("input power (dBm)"); plt.ylabel("gain (dB)"); plt.title("Booster amplifier gain compression"); plt.grid(alpha=0.3)
    save("amplifier.png")
    p_soa = soa_out(p, p_laser)

    # 3. modulator
    v = np.linspace(-p["mzm_vpi"], p["mzm_vpi"], 300)
    f = np.linspace(1e8, 20e9, 400)
    fig, ax = plt.subplots(1, 2, figsize=(10, 4))
    ax[0].plot(v, (1 + np.sin(np.pi * v / p["mzm_vpi"])) / 2)
    ax[0].axvspan(-p["drive_vpp"] / 2, p["drive_vpp"] / 2, color="C1", alpha=0.2, label="drive swing")
    ax[0].set(xlabel="voltage about the quadrature bias (V)", ylabel="transmission", title="Modulator transfer curve"); ax[0].legend()
    for key, style in ((0, "-"), (1, ":"), (2, ":")):
        q = dict(p, mzm_cap=P["mzm_cap"][key], mzm_rs=P["mzm_rs"][key])
        ax[1].plot(f / 1e9, 20 * np.log10(np.abs(electrode_response(q, f))), style, color="C0")
    ax[1].axhline(-3, color="grey", lw=0.8)
    ax[1].set(xlabel="frequency (GHz)", ylabel="junction voltage (dB)", title="Electrode response (nominal and corners)", ylim=(-12, 3))
    for a in ax:
        a.grid(alpha=0.3)
    save("modulator.png")

    # 4. demultiplexer
    fo = np.linspace(-2.5, 2.5, 800) * p["awg_spacing"]
    plt.figure(figsize=(6.5, 4))
    for ch in (-1.5, -0.5, 0.5, 1.5):
        plt.plot(fo / 1e9, 10 * np.log10(awg_channel(p, fo, ch)), label="PD%d" % (ch + 2.5))
    plt.xlabel("optical frequency offset (GHz)"); plt.ylabel("transmission (dB)"); plt.title("Demultiplexer passbands (Gaussian model)")
    plt.legend(); plt.grid(alpha=0.3)
    save("demultiplexer.png")

    # 5. transmitter eye, back to back and after fibre, both bias slopes
    on = tx_on_power(p)
    cases = {}
    for chirp in (+1, -1):
        e = tx_field(p, chirp)
        b2b = eye_metrics(align(reference_receiver(p, np.abs(e) ** 2)))
        far = eye_metrics(align(reference_receiver(p, np.abs(fibre(p, e, p["fibre_length"])) ** 2)))
        cases[chirp] = (e, b2b, far)
    chirp = max(cases, key=lambda c: cases[c][2]["opening"])     # the bias slope is an operating choice
    e, b2b, far = cases[chirp]
    ref = eye_metrics(align(reference_receiver(p, np.abs(tx_field(p, ideal=True)) ** 2)))
    tdp = far["closure_db"] - ref["closure_db"]

    fig, ax = plt.subplots(1, 2, figsize=(11, 4.2))
    for a, m, title in ((ax[0], b2b, "back to back"), (ax[1], far, "after %.0f km of fibre" % (p["fibre_length"] / 1e3))):
        pts = m["points"].reshape(len(BITS), SPB, 2)
        for row_a, row_b in zip(pts[:-1], pts[1:]):             # two unit intervals so edges are visible
            a.plot(np.r_[row_a[:, 0], 1 + row_b[:, 0]] - 0.5, np.r_[row_a[:, 1], row_b[:, 1]], color="C0", lw=0.3, alpha=0.3)
        inner, top, bottom = mask_polygons()
        a.fill(inner[:, 0], inner[:, 1], color="C3", alpha=0.5)
        a.axhspan(top, 1.6, color="C3", alpha=0.5); a.axhspan(-0.6, bottom, color="C3", alpha=0.5)
        a.set(xlim=(0, 1), ylim=(-0.6, 1.6), xlabel="time (unit intervals)", ylabel="normalised power",
              title="Transmitter eye, %s: mask margin %s" % (title, "%.0f %%" % (100 * m["mask_margin"]) if m["mask_hits"] == 0 else "FAIL (%d hits)" % m["mask_hits"]))
    save("eye_transmitter.png")

    # 6. receiver: sensitivity and BER curves
    shape_ref = np.abs(tx_field(p, ideal=True)) ** 2
    shape_far = np.abs(fibre(p, e, p["fibre_length"])) ** 2
    shape_ref, shape_far = shape_ref / shape_ref.mean(), shape_far / shape_far.mean()
    sens_ref = sensitivity_oma(p, shape_ref, ref["oma"] / ref["avg"])
    sens_far = sensitivity_oma(p, shape_far, b2b["oma"] / b2b["avg"])
    plt.figure(figsize=(6.5, 4.2))
    for shape, ratio, sens, name in ((shape_ref, ref["oma"] / ref["avg"], sens_ref, "ideal transmitter"),
                                     (shape_far, b2b["oma"] / b2b["avg"], sens_far, "this transmitter after fibre")):
        avg = sens - 10 * np.log10(ratio) + np.linspace(-3, 3, 49)     # around the curve's own sensitivity, so it shows
        ber = np.array([receiver_ber(p, shape * watt(a)) for a in avg])
        plt.semilogy(avg + 10 * np.log10(ratio), np.maximum(ber, 1e-18), label=name)
    plt.axhline(1e-12, color="grey", lw=0.8); plt.axvline(LIMITS["rx_sens_oma_max"][0], color="C3", ls="--", label="802.3 sensitivity limit")
    plt.ylim(1e-16, 1e-2); plt.xlabel("received OMA at the chip connector (dBm)"); plt.ylabel("bit error ratio")
    plt.title("Receiver"); plt.legend(); plt.grid(alpha=0.3, which="both")
    save("ber.png")

    # 7. link budget (hot connector on the transmit side)
    on_hot = tx_on_power(p, hot=True)
    launch_avg, launch_oma = dbm(on_hot * b2b["avg"]), dbm(on_hot * b2b["oma"])
    stages = [("laser", dbm(p_laser)), ("amplifier", dbm(p_soa)), ("modulator on", dbm(p_soa) - p["mzm_loss"]),
              ("chip facet", dbm(p_soa) - p["mzm_loss"] - p["wg_loss"] * p["tx_path"]), ("fibre, peak", dbm(on_hot)),
              ("fibre, average", launch_avg), ("far end", launch_avg - LIMITS["channel_loss"][0]),
              ("photodiode", launch_avg - LIMITS["channel_loss"][0] - rx_loss(p))]
    plt.figure(figsize=(8, 4))
    plt.plot([s[1] for s in stages], "o-")
    plt.xticks(range(len(stages)), [s[0] for s in stages], rotation=25, ha="right")
    plt.ylabel("optical power (dBm)"); plt.title("Power through the link (%.1f dB channel)" % LIMITS["channel_loss"][0]); plt.grid(alpha=0.3)
    save("link_budget.png")

    # 8. tolerance run on the static figures
    rng = np.random.default_rng(1)
    runs = [static_figures({k: rng.uniform(v[1], v[2]) for k, v in P.items()}) for _ in range(3000)]
    mc = {k: np.array([r[k] for r in runs]) / (1e9 if k == "eo_bw" else 1) for k in runs[0]}
    fig, ax = plt.subplots(1, 4, figsize=(14, 3.6))
    for a, (key, title, lim) in zip(ax, (("launch_oma", "launch OMA (dBm)", LIMITS["launch_oma_min"][0]), ("er_db", "static extinction ratio (dB)", LIMITS["er_min"][0]),
                                         ("eo_bw", "electrode 3 dB bandwidth (GHz)", 0.7 * p["bit_rate"] / 1e9), ("rx_sens", "receiver sensitivity, OMA (dBm)", LIMITS["rx_sens_oma_max"][0]))):
        a.hist(mc[key], 40); a.axvline(lim, color="C3", ls="--"); a.set_title(title, fontsize=10)
    save("tolerance.png")
    yields = {"launch_oma": (mc["launch_oma"] >= LIMITS["launch_oma_min"][0]).mean(), "launch_avg_max": (mc["launch_avg"] <= LIMITS["launch_avg_max"][0]).mean(),
              "er": (mc["er_db"] >= LIMITS["er_min"][0]).mean(), "eo_bw": (mc["eo_bw"] >= 0.7 * p["bit_rate"] / 1e9).mean(),
              "rx_sens": (mc["rx_sens"] <= LIMITS["rx_sens_oma_max"][0]).mean()}

    # --- table ---------------------------------------------------------------
    L = {k: v[0] for k, v in LIMITS.items()}
    check("Laser power in the waveguide", dbm(p_laser), "dBm")
    check("Amplifier output", dbm(p_soa), "dBm")
    check("Electrode 3 dB bandwidth", eo_bandwidth(p) / 1e9, "GHz", low=0.7 * p["bit_rate"] / 1e9)
    check("Average launch power (hot connector)", launch_avg, "dBm", low=L["launch_avg_min"], high=L["launch_avg_max"])
    check("Launch OMA (hot connector)", launch_oma, "dBm", low=L["launch_oma_min"])
    check("Extinction ratio, back to back", b2b["er_db"], "dB", low=L["er_min"])
    check("Eye mask margin, back to back", 100 * b2b["mask_margin"], "%", low=0, fmt="%.0f")
    check("Eye mask margin after fibre (information)", 100 * far["mask_margin"], "%", fmt="%.0f")
    check("Dispersion and eye-closure penalty (TDP estimate)", tdp, "dB", high=L["tdp_max"])
    check("Laser noise referred to OMA", p["laser_rin"] + 20 * np.log10(b2b["avg"] / b2b["oma"]), "dB/Hz", high=L["rin_oma_max"], fmt="%.1f")
    check("Side-mode suppression (assumed, not simulated)", p["laser_smsr"], "dB", low=L["smsr_min"], fmt="%.0f")
    check("Fibre-to-photodiode loss, passive parts", rx_loss(p), "dB")
    check("Fibre-to-photodiode gain with the receive amplifier", p["rx_soa_gain"] - rx_loss(p), "dB")
    overload = (10 ** (LIMITS["rx_overload"][0] / 10) * 1e-3) * rx_gain(p) * p["pd_resp"] * 2e3
    check("Photocurrent swing at overload, amplifier at full gain (information)", overload, "mA")
    check("Receiver sensitivity, OMA, ideal transmitter", sens_ref, "dBm", high=L["rx_sens_oma_max"])
    check("Receiver sensitivity, OMA, this transmitter after fibre", sens_far, "dBm", high=L["rx_stressed_oma_max"])
    # The eye-closure figure above compares with an ideal transmitter; this one is the same transmitter with and
    # without the fibre, by error ratio. Negative: the fibre compresses the chirped pulses (bias slope chosen for it).
    shape_b2b = np.abs(e) ** 2
    sens_b2b = sensitivity_oma(p, shape_b2b / shape_b2b.mean(), b2b["oma"] / b2b["avg"])
    check("Sensitivity change from the fibre, same transmitter, by error ratio", sens_far - sens_b2b, "dB")
    check("Link margin over a %.1f dB channel" % L["channel_loss"], launch_oma - L["channel_loss"] - sens_far, "dB", low=0)

    sweep = swing_sweep()
    assert any(r[7] for r in sweep if r[0] == p["mzm_vpi"] and r[1] == p["drive_vpp"]), "the nominal point must meet its own limits in the sweep"

    with open(os.path.join(OUT, "summary.md"), "w", encoding="utf-8") as fh:
        fh.write("# Simulated performance against IEEE 802.3 Clause 52 per-lane limits\n\n")
        fh.write("Generated by `link_sim.py` from `demo_params.py`. Device values are assumptions, not foundry data.\n\n")
        fh.write("| Quantity | Value | Unit | Limit | Verdict |\n|---|---|---|---|---|\n")
        fh.writelines("| %s | %s | %s | %s | %s |\n" % r for r in rows)
        fh.write("\nThe eyes are deterministic: no noise or jitter is added, so the mask margins are upper bounds.\n")
        fh.write("\nBias slope: of the two quadrature points, the one with the wider eye after fibre is used (chirp = %+d in"
                 " `tx_field`); the other gives %s.\n" % (chirp, "a mask failure" if cases[-chirp][2]["mask_hits"] else "%.0f %% margin" % (100 * cases[-chirp][2]["mask_margin"])))
        fh.write("\n## Share of 3000 random parameter sets (uniform between each low and high) that meet a limit\n\n")
        fh.write("| Limit | Share |\n|---|---|\n")
        fh.writelines("| %s | %.0f %% |\n" % (k, 100 * v) for k, v in yields.items())
        fh.write("\n## Drive swing the limits need (sizes a modulator driver)\n\n"
                 "Single-ended swing at the modulator, all other values nominal, 40 km of fibre. \"Met\" means extinction,\n"
                 "launch amplitude, average power, eye mask and link margin all pass.\n\n"
                 "| Vpi (V) | Smallest swing that meets every limit (V) | Extinction there (dB) | Launch OMA there (dBm) | Link margin there (dB) |\n|---|---|---|---|---|\n")
        for vpi in sorted({r[0] for r in sweep}):
            met = [r for r in sweep if r[0] == vpi and r[7]]
            fh.write("| %g | %s |\n" % (vpi, "%.2f | %.1f | %.1f | %.1f" % (met[0][1], met[0][2], met[0][3], met[0][6]) if met else "none up to %.1f | - | - | -" % sweep[-1][1]))
        fh.write("\n| Vpi (V) | Swing (V) | Extinction (dB) | Launch OMA (dBm) | Average (dBm) | Mask hits | Link margin (dB) | Met |\n|---|---|---|---|---|---|---|---|\n")
        fh.writelines("| %g | %.2f | %.1f | %.1f | %.1f | %d | %.1f | %s |\n" % (r[:7] + ("yes" if r[7] else "no",)) for r in sweep)
        card = [r for r in sweep if r[1] == LINE_CARD_SWING]
        assert len(card) == 3 and all(r[7] for r in card), "the line card's driver must meet every limit at each assumed Vpi"
        fh.write("\n## With the line card\n\nIts driver gives at most %.1f V single-ended, less than the %.1f V of the nominal case above; cable and\n"
                 "board loss between the driver and the modulator come off that and are not in this table.\n\n"
                 "| Vpi (V) | Extinction (dB) | Launch OMA (dBm) | Link margin (dB) | Every limit met |\n|---|---|---|---|---|\n" % (LINE_CARD_SWING, p["drive_vpp"]))
        fh.writelines("| %g | %.1f | %.1f | %.1f | yes |\n" % (r[0], r[2], r[3], r[6]) for r in card)
        per_hour = 3600 * RATE / ((FRAME_BYTES + 12) * 8)                      # 12 bytes of gap between frames
        assert abs(frame_loss(1e-12) / (FRAME_BITS * 1e-12) - 1) < 1e-6 and frame_loss(1.0) == 1.0
        fh.write("\nThe line card has no error counter. The partner's frame counters give the error ratio: frames of %d bytes,\n"
                 "%d bits on the line each, %.2g an hour at full load.\n\n"
                 "| Bit error ratio | Share of frames lost | Frames lost an hour at full load |\n|---|---|---|\n" % (FRAME_BYTES - 8, FRAME_BITS, per_hour))
        fh.writelines("| %.0e | %.2g | %.2g |\n" % (b, frame_loss(b), frame_loss(b) * per_hour) for b in (1e-12, 1e-10, 1e-8, 1e-6, 1e-4))
        fh.write("\n## Parameters\n\n| Name | Nominal | Low | High | Unit | Source |\n|---|---|---|---|---|---|\n")
        fh.writelines("| %s | %g | %g | %g | %s | %s |\n" % ((k,) + v) for k, v in P.items())
        fh.write("\n## Limits\n\n| Name | Value | Unit | Source |\n|---|---|---|---|\n")
        fh.writelines("| %s | %s | %s | %s |\n" % ((k,) + v) for k, v in LIMITS.items())
    for r in rows:
        print("%-58s %9s %-6s %-22s %s" % r)
    print("yield:", {k: round(float(v), 3) for k, v in yields.items()})
    if any(r[4] == "FAIL" for r in rows):
        sys.exit("link_sim: a limit is not met, see the FAIL rows above")
    print("OK:", OUT)


if __name__ == "__main__":
    main()
