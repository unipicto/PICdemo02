"""Single source of every number the demonstrator simulation uses.

Each entry: name -> (nominal, low, high, unit, source).
"assumed" means a textbook InP value chosen BEFORE the pass/fail run and not tuned
afterwards: demofab is a teaching PDK and gives no device data. "layout" means
read from inp_blocks.py; "802.3" means IEEE Std 802.3 Clause 52 (10GBASE-E).
"""

P = {
    # --- system -----------------------------------------------------------
    "bit_rate":        (10.3125e9, 10.3125e9, 10.3125e9, "Bd", "802.3 Table 52-16, +-100 ppm"),
    "wavelength":      (1550e-9, 1530e-9, 1565e-9, "m", "802.3 Table 52-16 range"),
    "fibre_length":    (40e3, 30e3, 40e3, "m", "802.3: 30 km, 40 km engineered link"),
    "fibre_dispersion": (18e-6, 16e-6, 20e-6, "s/m^2", "assumed, standard single-mode fibre at 1550 nm (18 ps/nm/km)"),
    # --- DBR laser --------------------------------------------------------
    "laser_threshold": (15e-3, 10e-3, 25e-3, "A", "assumed"),
    "laser_slope":     (0.12, 0.08, 0.16, "W/A", "assumed, into the waveguide"),
    "laser_current":   (80e-3, 80e-3, 80e-3, "A", "operating point (PCB driver setting)"),
    "laser_rin":       (-140.0, -150.0, -132.0, "dB/Hz", "assumed"),
    "laser_smsr":      (40.0, 35.0, 50.0, "dB", "assumed"),
    "dbr_tuning":      (6e-9, 4e-9, 8e-9, "m", "assumed, at 50 mA into the rear grating"),
    # --- booster amplifier (300 um) ----------------------------------------
    "soa_gain":        (8.0, 5.0, 11.0, "dB", "assumed small-signal gain at 60 mA"),
    "soa_psat":        (10.0, 8.0, 12.0, "dBm", "assumed output saturation power"),
    "soa_current":     (60e-3, 60e-3, 60e-3, "A", "operating point (PCB driver setting)"),
    # --- Mach-Zehnder modulator (1 mm lumped electrode, single-arm drive) --
    "mzm_vpi":         (4.0, 2.5, 6.0, "V", "assumed, 1 mm InP phase shifter"),
    "mzm_loss":        (4.0, 3.0, 6.0, "dB", "assumed, two couplers and doped arms"),
    "mzm_static_er":   (25.0, 20.0, 30.0, "dB", "assumed arm imbalance"),
    "mzm_cap":         (0.8e-12, 0.5e-12, 1.2e-12, "F", "assumed, p-i-n junction of a 1 mm electrode"),
    "mzm_rs":          (10.0, 5.0, 20.0, "ohm", "assumed series resistance"),
    "drive_vpp":       (2.5, 2.5, 2.5, "V", "PCB driver output swing at the modulator"),
    "drive_rise":      (30e-12, 25e-12, 40e-12, "s", "assumed driver 20-80 % rise time"),
    "bond_l":          (1.0e-9, 0.8e-9, 1.3e-9, "H", "pcb/bonds.csv: chip to carrier and carrier to board in series, two wires each, at an assumed 1 nH/mm"),
    "z0":              (50.0, 48.0, 52.0, "ohm", "cpw_fieldsolve.py: feed solved to 50.0 ohm"),
    # --- passive chip paths -------------------------------------------------
    "wg_loss":         (2.0e2, 1.0e2, 4.0e2, "dB/m", "assumed (2 dB/cm deep waveguide)"),
    "tx_path":         (3.0e-3, 3.0e-3, 3.0e-3, "m", "layout, modulator to facet, longer channel"),
    "rx_path":         (5.2e-3, 5.2e-3, 5.2e-3, "m", "layout, facet to AWG"),
    "awg_loss":        (3.0, 2.0, 5.0, "dB", "assumed centre-channel insertion loss"),
    "awg_spacing":     (400e9, 400e9, 400e9, "Hz", "assumed: demofab's awg1x4 states none"),
    "awg_xtalk":       (-25.0, -30.0, -20.0, "dB", "assumed adjacent-channel floor"),
    "facet_mode":      (2.1, 0.9, 2.1, "dB", "waveguide_sim.py: chip mode 1.27 x 0.51 um into the connector's round 1.5 um spot; 0.9 dB with a lens for a 0.85 um spot"),
    "facet_align":     (0.5, 0.2, 1.0, "dB", "assumed lens-to-chip placement loss (1 dB at 0.72 um, connector_sim.py)"),
    # --- receiver -----------------------------------------------------------
    "pd_resp":         (0.8, 0.6, 0.9, "A/W", "assumed"),
    "pd_dark":         (10e-9, 1e-9, 100e-9, "A", "assumed"),
    "tia_noise":       (9e-12, 9e-12, 14e-12, "A/rtHz", "amplifier datasheet (see docs/hardware.md): 0.9 uA typical, 1.4 uA maximum, over 10 GHz"),
    "rx_soa_gain":     (8.0, 5.0, 11.0, "dB", "assumed, same 300 um amplifier as the booster"),
    "rx_soa_nf":       (7.0, 6.0, 9.0, "dB", "assumed noise figure"),
    "rx_pre_path":     (1.0e-3, 1.0e-3, 1.0e-3, "m", "layout, facet to the receive amplifier"),
    "rx_bandwidth":    (7.5e9, 7.5e9, 7.5e9, "Hz", "802.3 52.9.7 reference receiver: 4th-order Bessel-Thomson"),
}

# Limits the results are compared with. The chip is not a 10GBASE-ER device (two
# transmitters and a wavelength-demultiplexing receiver); the clause is used as a
# well-known per-lane reference. Entries marked "recalled" were not re-read from the
# published standard in this project: confirm them against IEEE Std 802.3 before
# relying on a margin.
# Status on 2026-12-11: the standard's Clause 52 text has still not been read. A summary of Tables 52-15 to
# 52-18 compiled from secondary sources (module datasheets, a national test procedure, an industry
# association page) agrees with every figure marked "secondary" below; RIN, the eye mask and the error
# ratio were not in it and stay as recalled. Secondary sources are not the standard: check before relying on a margin.
LIMITS = {
    "launch_avg_max":  (4.0, "dBm", "Table 52-16, agrees with secondary sources"),
    "launch_avg_min":  (-4.7, "dBm", "Table 52-16, agrees with secondary sources"),
    "launch_oma_min":  (-1.7, "dBm", "Table 52-16, agrees with secondary sources"),
    "er_min":          (3.0, "dB", "Table 52-16, agrees with secondary sources"),
    "rin_oma_max":     (-128.0, "dB/Hz", "Table 52-16, recalled"),
    "smsr_min":        (30.0, "dB", "Table 52-16, agrees with secondary sources"),
    "tdp_max":         (3.0, "dB", "Table 52-16, agrees with secondary sources"),
    "mask":            ((0.25, 0.40, 0.45, 0.25, 0.28, 0.40), "UI / normalised", "Table 52-16 {X1,X2,X3,Y1,Y2,Y3}, recalled"),
    "rx_sens_oma_max": (-14.1, "dBm", "Table 52-17, agrees with secondary sources"),
    "rx_stressed_oma_max": (-11.3, "dBm", "Table 52-17, agrees with secondary sources"),
    "rx_avg_min":      (-15.8, "dBm", "Table 52-17 (informative), agrees with secondary sources"),
    "rx_overload":     (-1.0, "dBm", "Table 52-17, agrees with secondary sources"),
    "channel_loss":    (10.9, "dB", "Table 52-18 channel insertion loss, agrees with secondary sources"),
    "ber":             (1e-12, "", "Clause 52"),
    "oma_minus_tdp_min": (-2.1, "dBm", "Table 52-16, from secondary sources only"),
    "channel_loss_min": (5.0, "dB", "Table 52-18, from secondary sources only: a short loop-back needs at least 5 dB of attenuation"),
    "rx_damage":       (4.0, "dBm", "Table 52-17, from secondary sources only"),
}


# The cooler in pcb/bom.csv, from its data-sheet table for a 27 degC hot side in vacuum (three sellers print three
# tables; this is the weakest): largest temperature difference (K), current (A) and voltage (V). The ideal
# single-stage relations below turn them into the twin's three cooler values; those give the table's largest heat
# (7.1 W) back as 7.3 W, and its curve point of 2.99 W at 1.4 A and 28 K as 2.97 W.
# shortcut: the three values do not change with temperature, take the maker's curves before a cooler is ordered
TEC_TH, TEC_DT, TEC_I, TEC_U = 300.0, 68.0, 2.3, 5.2

# The board around the chip, for the digital twin (twin.py): value, unit, source. Kept apart from P so the
# link simulation's corners and tolerance runs are not changed by them.
TWIN = {
    "ambient":         (30.0, "degC", "assumed: heat sink plate and air"),
    "heat_capacity":   (0.6, "J/K", "assumed: carrier, chip and the cooler's cold plate"),
    "leak":            (0.02, "W/K", "assumed: carrier to air"),
    "tec_seebeck":     (round(TEC_U / TEC_TH, 4), "V/K", "cooler data sheet: Umax / Th"),
    "tec_resistance":  (round(TEC_U * (TEC_TH - TEC_DT) / (TEC_I * TEC_TH), 2), "ohm", "cooler data sheet: Umax (Th - dTmax) / (Imax Th)"),
    "tec_conductance": (round(TEC_U * TEC_I * (TEC_TH - TEC_DT) / (2 * TEC_TH * TEC_DT), 3), "W/K", "cooler data sheet: Umax Imax (Th - dTmax) / (2 Th dTmax)"),
    "tec_limit":       (1.5, "A", "controller/circuit.py: driver current limit"),
    "tec_vlimit":      (3.0, "V", "controller/circuit.py: driver voltage limit, with the chip board on the cooler cable"),
    "ntc_r25":         (10e3, "ohm", "controller/circuit.py: 10 k thermistor"),
    "ntc_beta":        (3950.0, "K", "assumed, as in the firmware's limits"),
    "diode_voltage":   (1.5, "V", "assumed forward voltage of every driven section, for its heat"),
    "threshold_t0":    (60.0, "K", "assumed characteristic temperature of the laser threshold"),
    "wavelength_drift": (0.1e-9, "m/K", "assumed, typical for an InP DBR laser"),
    "mon_tap":         (0.05, "", "assumed fraction of the laser power that reaches the MON photodiode"),
}


def nominal():
    return {k: v[0] for k, v in P.items()}

    return {k: v[0] for k, v in P.items()}
