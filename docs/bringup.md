# Assembly, bring-up and test

Status: written from the design files. Nothing here has been run on hardware. The last column names
where each limit comes from. "judgement" marks a limit that is ordinary workshop practice or an
estimate, not derived from a file here: replace it with your assembly house's own figure. Limits marked
"802.3" are the 10GBASE-ER figures held in `demo_params.py`; several of those are recalled values that
still need checking against the standard's text.

The controller firmware (`firmware/picdemo02-controller.hex`) is built but has never run on a board:
expect to find faults in it at B8 to B13. `read` gives the photodiode currents
(MON for step C2), the thermistor node, the bias read-backs and the cooler current.

Safety: the chip emits invisible infrared light near 1550 nm, simulated at up to about 18 mW before
the facet. It has not been classified: have the set-up classified under the laser safety standard that
applies to you before the first switch-on. Keep the fibre connected or the facet
covered whenever a laser current is on, and never look into the facet or a fibre end through a lens.
The chip and the amplifier die are damaged by static discharge: grounded wrist strap, grounded tools.

## 1. Assembly

| Step | What | Pass limit | Source |
|---|---|---|---|
| A1 | Solder all parts of the chip board and the controller board (reflow), then the through-hole connectors. | Visual: no bridges on the 0.4 mm and 0.5 mm pitch parts. | `pcb/fab/`, `controller/fab/` position files |
| A2 | Before the chip is fitted: power the controller alone from 12 V. | Section 2, steps B1 to B6 all pass. | this document |
| A3 | Solder the carrier to the cold plate of the cooler. The solder must melt below the cooler's own joints (230 °C) and stay solid through the later steps (epoxy cure in A4 and A5, wire bonding in A7); the alloy is not chosen yet. The carrier's west end lies flush with the cold plate's west end; its facet end then stands 0.9 mm clear of the plate, over the terminal pads, which point east. How the leads are fitted and where they run is open: settle it on the maker's drawing before this step. Glue the thermistor to its pad on the carrier with thermally conductive epoxy. | Thermistor reads 9 to 11 kΩ at room temperature (22 to 27 °C). Carrier flush with the cold plate at the west end within 0.1 mm. | `controller/circuit.py` (10 kΩ thermistor); `pcb/assembly.py` and the cooler's data sheet (plate sizes, joint temperature); ranges: judgement |
| A4 | Die-attach the chip to the carrier with electrically conductive epoxy, facet to the east, flush with the carrier edge. | Facet overhang 0 to 50 µm; chip rotation below 0.2°. | `pcb/make_carrier.py` (carrier ends 50 µm short of the facet); rotation: judgement |
| A5 | Die-attach the receive amplifier on its island (island and die back are at VEE). | Die inside the island outline on `pcb/carrier/carrier.png`. | `pcb/make_carrier.py` |
| A6 | Seat the carrier and cooler in the board notch, the cooler's hot plate on the pedestal's boss, joined with soft solder or an elastic, thermally conductive adhesive (the data sheet advises against a rigid joint to copper or aluminium); carrier top level with the board top. | Step between carrier top and board top below 0.1 mm. Cooler clear of the notch walls on all three sides. | `pcb/make_carrier.py` (surfaces assumed level), `pcb/assembly.py` (boss, 0.2 mm to the walls); 0.1 mm: judgement |
| A7 | Wire-bond all 63 positions of `pcb/drawings/bond_diagram.pdf` with 25 µm gold wire; first bond on the higher surface. The red positions take two wires side by side. | Every wire present; loop height below 0.2 mm on the RF wires; no wire longer than 2.5 mm; no wire touches a neighbour. Pull test on 5 sample wires: above 3 gram-force. | `pcb/bonds.csv`, `pcb/bond_diagram.py`; loop height and pull force: judgement |
| A8 | Wire the thermistor and the cooler leads to J13 on the chip board. Use a five-wire cable to the controller: the fifth wire tells it that this cooler may take 1.5 A. | Cooler resistance 1.4 to 2.0 Ω between its two pins, read at once: a meter's direct current heats one plate and the reading climbs. No short to ground; fifth position 0 Ω to ground. | cooler data sheet: 1.66 Ω with alternating current at 27 °C; range: judgement |
| A9 | Plug the controller onto the headers; fit the two M3 spacers. | All five header rows seated; nothing touches the bond wires or the fibre. | `controller/make_board.py`, `pcb/assembly.py` |
| A10 | Align the lensed fibre to the facet with the transmitter running (section 3, step C6), then fix it. | Coupling loss below 1.0 dB from the best value found while scanning. | `demo_params.py` `facet_align` |

Known weak points of the assembly, to watch on the first unit:

- The 22 DC wires from the chip to the board fingers are 1.9 to 2.4 mm long (they span the carrier).
  That is at the limit for 25 µm wire. If they sag, add relay pads on the carrier in the next revision.
- The amplifier die's bond pads are not drawn; place its wires from the die's own data sheet.
- Do not leave out any ground wire, also not one that looks redundant. The field solution
  (`results/bond_transition.png`) shows the carrier's ground resonating near 5 GHz when only two of its
  11 ground wires to the board are fitted.
- The chip thickness is assumed to be 0.35 mm. Measure it; the RF wire lengths depend on it.

## 2. Controller alone (no chip board plugged in)

Supply: 12 V, current limit 0.5 A for these steps. All voltages against GND.

| Step | Measure | Pass limit | Source |
|---|---|---|---|
| B1 | Supply current after switch-on, nothing enabled. | Below 150 mA. | estimate from `controller/circuit.py`; record the real value |
| B2 | +3V3 rail. | 3.20 to 3.40 V. | `controller/circuit.py` |
| B3 | V5 and V6 (switching regulators), +5VA. | 4.75 to 5.25 V, 5.7 to 6.3 V, 4.9 to 5.1 V. | `controller/circuit.py` |
| B4 | VNEG and VEE. | VNEG between −12 and −9.5 V; VEE −3.4 to −3.2 V. | `controller/circuit.py` (VEE −3.29 V nominal) |
| B5 | VQA, VQB, VQC with nothing enabled. | Each below 0.1 V (the rails are off until the firmware enables them). | `controller/circuit.py` (`EN_VQ` pulled down) |
| B6 | Cooler output pins with nothing enabled. | Below 10 mV between TEC+ and TEC−. | `controller/circuit.py` (`TEC_ON` pulled down) |
| B7 | Load the debug probe: hold BOOTSEL, press and release PROBE RESET, release BOOTSEL; a storage drive appears on the "USB DEBUG" port; copy the probe firmware file onto it. | The probe's blue LED lights; the PC lists a debug probe and a serial port. | `docs/controller.md` |
| B8 | Flash `firmware/picdemo02-controller.hex` through the probe; open the serial port at 115 200 baud. | `status` answers `Off`. | `firmware/` |
| B9 | With a 10 kΩ resistor in place of the thermistor, a 2.2 Ω, 5 W resistor in place of the cooler and the fifth position of the cooler header linked to ground (as the chip board does; without the link the controller takes the stand-in front end's settings, 0.4 A and a 45 °C target, and stays in `Cooling`): `start`. | State goes to `Cooling`, then `Running` after 2 s; resistor current below 0.2 A; VQA, VQB, VQC rise to 4.9 to 5.1 V. | `firmware/src/lib.rs` |
| B10 | Each current source into a dummy load (a silicon diode in series with 10 Ω from the source pin to GND): set 10 %, 50 % and 100 % of full scale. | Measured current within ±2 % of the set value ±0.2 mA. Copper shared with the load adds at most 0.02 % (`PHASEb`), and no source carries an offset from the other sources' currents along its rail (`docs/controller.md`). | `controller/channels.csv`; tolerance: judgement (1 % resistors) |
| B11 | Hardware current bound: set full scale, then short the 10 Ω of the dummy load. | Current never above 135 % of full scale (203 mA, 68 mA, 27 mA). | `controller/circuit.py` |
| B12 | Remove the 10 kΩ thermistor stand-in while running. | All currents at zero and rails off within 20 ms; `status` answers `Fault(Thermistor)`. | `firmware/src/lib.rs` (one control tick); 20 ms: judgement |
| B13 | Bias outputs MZT1, MZT1b at −2, −4 and −8 V set. | Within ±1 % ±20 mV. | `controller/channels.csv`; tolerance: judgement |
| B14 | Switch the 12 V supply off and on ten times with the dummy loads fitted, oscilloscope on GAIN. | No current pulse above 5 mA at switch-on or switch-off. | judgement; not simulated: this is the check of the switch-on behaviour |
| B15 | Watchdog: while `Running` with the dummy loads fitted, halt the processor through the probe and leave it halted. From memory: the watchdog counts on during a halt unless the debug tool freezes it. If nothing happens, flash a build without the `watchdog.pet()` line instead: it must restart every 0.5 s and never leave `Off`. | All currents at zero and rails off within 1 s; `status` then answers `Off`. | `firmware/board/src/main.rs` (`WATCHDOG_US`, 0.5 s); 1 s: judgement |

Do not plug the controller onto a chip board until B1 to B14 pass.

## 3. With the chip

Supply current limit 2 A. Thermistor target 25 °C.

| Step | Measure | Pass limit | Source |
|---|---|---|---|
| C1 | `start`; temperature settles. | Within ±0.1 °C of target in under 60 s; cooler current below 1.5 A; on this board the reading is up to 16 % above the true current (`docs/controller.md`). | `controller/circuit.py` (driver limit 1.5 A); settling: judgement, the loop is not simulated |
| C2 | Laser 1 (GAIN) from 0 to 100 mA in 2 mA steps, light measured on MON and with a power meter at the facet (large-area detector). | Threshold 10 to 25 mA; slope 0.08 to 0.16 W/A before the fibre; forward voltage below 2.0 V at 80 mA. | `demo_params.py` `laser_threshold`, `laser_slope` |
| C3 | Spectrum at GAIN 80 mA, SOA 60 mA. | Wavelength 1530 to 1565 nm; side-mode suppression above 30 dB. | `demo_params.py` `wavelength`, 802.3 `smsr_min` |
| C4 | Tuning: DBRr 0 to 50 mA. | Wavelength moves 4 to 8 nm; side-mode suppression stays above 30 dB between mode hops. | `demo_params.py` `dbr_tuning` |
| C5 | Modulator: bias MZT1 from 0 to −8 V, no RF. | Extinction above 20 dB; half-wave voltage 2.5 to 6 V. | `demo_params.py` `mzm_static_er`, `mzm_vpi` |
| C6 | Fibre alignment, then average power in the fibre. | −4.7 to +4.0 dBm. | 802.3 `launch_avg_min`, `launch_avg_max` |
| C7 | RF path, before any data: network analyser on RF in with RF out terminated in 50 Ω. | Reflection below −10 dB to 7.7 GHz; no dip in transmission deeper than 1 dB. | `pcb/bond_fieldcheck.py`, `results/bond_transition.txt`: the model puts this at the limit, so expect it to be marginal |
| C8 | 10.3125 Gb/s, 2.5 V peak-to-peak into RF in, modulator at its half-power point. Eye through the reference receiver filter. | Extinction above 3.0 dB; modulation amplitude above −1.7 dBm; no hits on the eye mask. | 802.3 `er_min`, `launch_oma_min`, `mask` |
| C9 | Relative intensity noise. | Below −128 dB/Hz. | 802.3 `rin_oma_max` |
| C10 | Receiver: bit error ratio against received power, test pattern PRBS 2^31 − 1, RX P and RX N into the error detector. | Sensitivity at 10^−12 better than −14.1 dBm modulation amplitude. | 802.3 `rx_sens_oma_max`; see the result in `results/summary.md` before expecting this to pass |
| C11 | Receiver overload. | Error ratio below 10^−12 at −1.0 dBm average. | 802.3 `rx_overload`; the model keeps the amplifier inside its rated input (1.64 of 2.5 mA), reduce RSOA if it fails |
| C12 | Loop the transmitter through 40 km of fibre, or an attenuator set to 10.9 dB, into the receiver. | Error ratio below 10^−12 over 10 minutes. | 802.3 `channel_loss`, `ber` |
| C13 | Second transmitter (GAINb and the "b" pads): repeat C2 to C9. | Same limits. | same |

Record every measured value beside its limit. A value outside a limit that carries the word
"assumed" in `demo_params.py` is a finding about the assumption, not necessarily a faulty unit:
put the measured value into `demo_params.py` and re-run `link_sim.py`.

## 4. Programming and debugging in use

- "USB DEBUG": the on-board probe. It gives single-wire debug access and a serial port to the
  controller's processor. It is powered from the board, so the 12 V supply must be on.
- "USB TARGET": the controller's own USB port (a second serial port to the same command set).
- Full reference: `docs/user_guide.md`. Commands, one per line: `start`, `stop`, `clear`, `status`, `read`, `set <pad> <value>` with currents in mA
  and bias in volts (negative), for example `set GAIN 80`, `set MZT1 -3.5`.
- After any fault the outputs stay off until `clear`; the set values are erased and must be sent again.
