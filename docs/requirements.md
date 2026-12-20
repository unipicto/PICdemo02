# Requirements and how each is verified

Every requirement, where the design meets it and what shows that it does. Status words:
**simulated** (a script in this repository shows it, on assumed values), **checked** (a rule check or test
passes on the design files), **open** (not met or not yet shown), **hardware** (only a measurement on a
built set can show it; the step in `docs/bringup.md` is named), **planned** (decided for the next
revision, not yet in the design files).

Optical limits are IEEE 802.3 Clause 52 (10GBASE-ER) values held in `demo_params.py` `LIMITS`, used as a
familiar reference set; the chip is not a 10GBASE-ER device. Their source column there says which agree
with secondary sources and which are recalled; none has yet been read from the standard itself.

## Link (per lane, 10.3125 GBd NRZ, 1550 nm)

| ID | Requirement | Met by | Verified by | Status |
|---|---|---|---|---|
| L1 | Average launch power -4.7 to 4.0 dBm | laser 80 mA, booster 60 mA, modulator, lens connector | `results/summary.md`: 1.16 dBm; 97 % of random parameter sets | simulated |
| L2 | Launch OMA at least -1.7 dBm | as L1 | summary: 3.03 dBm, 100 % of sets | simulated |
| L3 | Extinction ratio at least 3 dB | modulator drive 2.5 V peak to peak, bias at quadrature | summary: 8.88 dB | simulated |
| L4 | Transmitter eye mask, no hits | as L3 | summary: 78 % margin back to back, no noise or jitter (upper bound) | simulated |
| L5 | Dispersion penalty at most 3 dB over 40 km | bias slope with favourable chirp | summary: 0.48 dB (eye closure against an ideal transmitter); -0.50 dB by error ratio against itself | simulated |
| L6 | Laser noise at most -128 dB/Hz referred to OMA (limit recalled) | DBR laser | summary: -143.7 dB/Hz | simulated |
| L7 | Side-mode suppression at least 30 dB | DBR laser | assumed 40 dB, not simulated | open |
| L8 | Receiver sensitivity at most -14.1 dBm OMA at 1e-12 | receive amplifier on the chip, transimpedance amplifier die | summary: -19.10 dBm, 97 % of sets | simulated |
| L9 | Stressed sensitivity at most -11.3 dBm OMA | as L8 | summary: -19.48 dBm with this transmitter after fibre (not the standard's stressed-eye test) | simulated |
| L10 | Link margin at least 0 dB over a 10.9 dB channel | L1 to L8 | summary: 11.61 dB, with 2.1 dB facet mode mismatch at each end (`waveguide_sim.py`) | simulated |
| L11 | Electrode bandwidth at least 7.2 GHz (own criterion, 0.7 x bit rate) | 1 mm electrode, 50 ohm through line | summary: 8.04 GHz, only 49 % of sets, with an assumed 0.8 pF junction; `electrode_sim.py` solves 0.37 pF for the assumed stack, 15 GHz | simulated, marginal on the assumed value; the solved value passes |
| L12 | Receiver overload -1.0 dBm, damage 4.0 dBm, OMA minus TDP at least -2.1 dBm, average receive power -15.8 dBm, at least 5 dB channel loss on a loop-back | - | overload shown for information only; the rest not evaluated by `link_sim.py` | open; hardware C11 |
| L13 | Bit error ratio 1e-12 measured | external pattern generator and error detector | `docs/app_notes.md` note 2 | hardware C10, C12 |

## Chip and chip board

| ID | Requirement | Met by | Verified by | Status |
|---|---|---|---|---|
| C1 | Layout free of shorts; tracks off waveguides except the one declared crossing | `inp_blocks.py` | `klayout_check.py` (exits 1 otherwise) | checked |
| C2 | Chip board passes its rule check | `pcb/make_board.py`, `pcb/picdemo02.kicad_dru` | KiCad rule check, 0 violations; CI | checked |
| C3 | RF bond path: loss at most 1 dB, reflection at most -10 dB to 7.7 GHz | 11 ground wires, short RF wires | `results/bond_transition.txt`: 0.65 dB, -10.7 dB; one hop, run not fully settled | simulated, marginal |
| C4 | Wire bonds short enough for 25 µm gold wire (about 2.5 mm, workshop practice), loops below 0.2 mm | carrier and finger layout | `pcb/bonds.csv`; DC wires 1.9 to 2.4 mm | simulated, at the limit |
| C5 | Chip held at 25 °C by a cooler of 3 W at 30 K | the cooler in `pcb/bom.csv`, AlN carrier, thermistor on the carrier | `thermal_sim.py` (`results/thermal.txt`): 0.61 W into the cooler at the demo currents, 1.58 W at full scale, amplifier die included; cooler current 0.21 A and 0.42 A of 1.5 A with the hot side at 30 °C, 0.72 A and 0.98 A with the hot side 30 K above the cold face; at that 30 K the cooler takes at most 3.51 W inside the driver's 1.5 A and 3.0 V | simulated on data-sheet values that do not change with temperature: the cooler meets the rating and has margin. Not modelled: how far pedestal, joints and base plate lift the hot side. The driven sections run warmer than 25 °C (below) |

## Controller board

| ID | Requirement | Met by | Verified by | Status |
|---|---|---|---|---|
| B1 | 11 current sources, 150 / 50 / 20 mA full scale, 16-bit setting | `controller/circuit.py` | `results/spice.txt`: within 0.03 % | simulated (generic models) |
| B2 | Each source bounded to 135 % of full scale whatever the converter does | 2.5 V full scale by pin straps, sense resistors | spice: 134 % with the converter wrongly at 5 V | simulated |
| B3 | No current at switch-on; converters zero at power-on | quiet rails off until enabled; zero-reset converters (`controller/bom.csv`) | spice: at most 1.5 mA when the rail switches on | simulated; hardware B10, B14 |
| B4 | Cooler gives no current while its set-point pin floats | mixing resistors to 1.5 V | spice: CTLI 1.504 V 54 ms after the pin floats | simulated |
| B5 | Temperature held at the set point within ±0.01 K (`docs/hardware.md`) | cooler loop in firmware | twin: 24.989 to 25.011 °C; firmware "held" window is ±0.1 K | open: neither the twin nor the firmware window reaches ±0.01 K; loop not tuned; hardware C1 |
| B6 | Modulator bias 0 to -8.1 V, read back | bias amplifiers, read-out converter | not simulated; read-back about 1 % low | hardware B13, C5 |
| B7 | Photodiode read-out 1 µA to 2.5 mA, pad at -2.5 V | 1 kohm transimpedance stages | design calculation only | hardware C2 |
| B8 | Programming and debugging over one USB-C cable | on-board debug probe | `docs/controller.md`; probe firmware loading | hardware B7 |
| B9 | Board passes its rule check and matches its schematic | `controller/make_board.py`, autorouting | KiCad rule check with schematic parity, 0 violations; CI | checked; layout not reviewed by a person |
| B10 | Parts can be ordered | `controller/bom.csv`, `pcb/bom.csv` with part numbers or specifications | - | checked; three data-sheet checks listed in `docs/hardware.md` |

## Firmware

| ID | Requirement | Met by | Verified by | Status |
|---|---|---|---|---|
| F1 | Everything off after reset and until `start` | `firmware/src/lib.rs` | `cargo test` | checked |
| F2 | No laser current before the temperature has held for the settle time | state machine | `cargo test`; twin: Running after 9 s | checked, simulated |
| F3 | Rails on one step before any current; currents ramp at a bounded rate | state machine | `cargo test` | checked |
| F4 | Out-of-range or wrong-sign values refused | `set` | `cargo test` | checked |
| F5 | Any fault switches everything off, latches, and erases set values on `clear` | state machine | `cargo test`; twin: thermistor fault | checked, simulated |
| F6 | Host watchdog | `watchdog_ms` | `cargo test` | checked; off in the released build and not switchable by command |
| F7 | Runs on the board: SPI frames, converter commands, USB | `firmware/board/` | builds; frames from memory | hardware B8 to B13 |
| F8 | A halted or hung processor leaves nothing on: it is reset within 0.5 s and comes up off | the processor's independent watchdog, started first and reloaded once per control step (`firmware/board/src/main.rs`); pull resistors on the enables (`controller/circuit.py`) | builds; the watchdog's start and reload writes are in the image | hardware B15 |

## Use

| ID | Requirement | Met by | Status |
|---|---|---|---|
| U1 | Usable from a serial terminal with no other software | text commands, `docs/user_guide.md` | written, not run |
| U2 | Scriptable measurements | `tools/picdemo.py` | self-test against a fake board passes; not run on a board |
| U3 | Safety information before first use | `docs/user_guide.md`, `docs/bringup.md` | written; laser not classified |
| U4 | Every generated file reproducible | `build.sh` | checked locally; CI never run |

## Next revision: network, data path and optical connector

Decided on 2026-12-13 from the checks named in each row. The Status column says how far each has come; nothing is built.

| ID | Requirement | Met by | Verified by | Status |
|---|---|---|---|---|
| N1 | Commands and readings over Ethernet: the same text commands on a TCP port | Ethernet controller on its own serial bus (PB3, PB5, PB4; select PF1, interrupt PB6, reset PC15), not the converters' bus; line-card bus on PA15 and PB9, radio header on PA3 and PA2, two line-card signals on PA8 and PB7 (the rest through an expander on the line card), network-write jumper on PC13, cooler limit read on PF0, radio enable on PC14. The Ethernet circuit is a plug-in module on two socket strips; the processor is the 512 kB part of the same family, package and pin numbers | controller rev B: schematic equals `controller/circuit.py`, rule checks at zero, socket contacts checked against the module's drawing in `make_board.py`; board firmware built with the network stack: 99 kB of 512 kB flash, 13 kB static memory (108 kB of flash since the line card's task was added) | checked; never built, the network part of the board firmware never run |
| N2 | A network client can read but not set, until a jumper on the board is fitted; with it, the host watchdog runs for network sessions | `firmware/src/lib.rs` | `cargo test`: `the_network_port_only_reads_and_stops_without_the_jumper`, `a_network_session_must_keep_talking_whatever_the_local_ports_do`, `a_local_session_has_no_network_watchdog_until_the_network_sets_something`; watchdog 10 s | checked (logic, on a PC) |
| N3 | The digital twin offers the same port, so the network side is testable without a board | `twin.py --serve`, `tools/picdemo.py host:port` | `tools/picdemo.py --selftest` over a local socket; run by hand against the twin: read-only without the jumper, all off 10 s after the client left | checked |
| N4 | Radio: a header for a certified module, not fitted. A 2.4 GHz transmitter lies inside the receiver's 7.5 GHz band | controller rev B, RADIO header: 3.3 V, serial port, enable held low | - | checked; no firmware for it |
| D1 | Modulator drive 2.0 V single-ended into 50 ohm at the driver output. The smallest swing that meets every per-lane limit is 0.75 V at Vpi 2.5 V, 1.0 V at 4 V and 1.5 V at 6 V, the last with only 0.2 dB of extinction to spare and every other value nominal | a driver of the kind made for modulated lasers: single-ended, 50 ohm, 0.5 to 2 V by its data sheet, with its own retiming | `results/summary.md`, drive swing table; at 2.0 V the extinction is 4.3 to 12.5 dB | simulated; loss between driver and modulator not yet in the model |
| D2 | Ethernet traffic at 10.3125 GBd through a cage for a pluggable module and a retimer, with no processor in the path; the coaxial jacks stay for instruments | `linecard/circuit.py`: cage, two-channel retimer with a 25 MHz reference, modulator driver, three coaxial jacks; the retimer's amplitude is limited to 1.0 V toward the driver and 0.7 V toward the module, and its reset value is inside both | `./build.sh linecard`: KiCad's netlist equals the circuit file, electrical rule check 0 violations; board rule check with schematic comparison 0 violations, nothing unconnected | drawn (schematic and board); never built |
| D3 | Signal quality without instruments: retimer lock and eye contour. Error ratio: the partner's frame counters or an external detector (the small retimer has a pattern generator but no checker) | line card, `link` command: a task reads lock, eye width and height and the module's diagnostics from the card's bus five times a second | 22 firmware tests, three of them against a model of the card's bus; `results/twin.txt` | checked on a model; never run on a board |
| D4 | Cage supply 3.3 V at 1.2 A (copper modules are listed at up to 2.5 W, some higher), through the filter of the module specification; the driver's 2.5 V on only while the controller enables the card, and the module's transmitter off until the firmware releases it | `linecard/circuit.py`: 2 A converter from the controller's 12 V, loaded to 1.58 A, 17 mA inside the 80 % it is allowed; filter with 4.7 uH, 22 uF and 0.5 ohm damping per rail | asserts in the circuit file: load, 3.29 V and 2.49 V inside 5 % | drawn; never built |
| D5 | Partner equipment is a second set or a fixed-channel module: a standard 1550 nm module may transmit anywhere from 1530 to 1565 nm and only PD1 is a fast lane | `docs/app_notes.md`, note 5 | - | written; never run |
| D6 | The line card is the last thing on and falls with everything else: its enable comes in `Running` after every set value (the modulator bias among them) has arrived, and not while the bias `MZT1` is zero; driver and module transmitter are released only after the driver's registers read back | `firmware/src/lib.rs`: `lc_en` output, `Link::poll`; the enable pin alone removes the driver's supply | firmware tests: enable after the ramp, none without a bias, kept through a sweep (through zero too), gone on stop and on every fault; nothing released when the driver does not answer; the two expander pins never driven high | checked on a model |
| D7 | The line card's 10 Gb/s lines are 50 ohm by rule, never autorouted; the two lines of a pair equal within 0.5 mm | `linecard/make_board.py`: lines laid and locked before the router runs, chip board geometry, ground vias every 2 mm | the script asserts the pair lengths (worst 0.25 mm) and that the router left every fast line as laid; coupled impedance of the pairs not solved | checked (file); never built |
| O1 | Fibre side of the connector is a standard 12-fibre ribbon ferrule (250 um pitch); the five ports take positions 4 to 8 | `connector_sim.py` `standard_ferrule` | the fibre-side lens plate begins 0.35 mm east of the board edge, so plate and ferrule (wider than the notch) clear the board in plan view; in 3D (`pcb/assembly.py`) lens plate and ferrule touch neither board, carrier, cooler nor controller; ferrule body size recalled | checked |
| O2 | The ferrule's guide pins point away from the chip: towards it they would meet the notch walls by 0.48 mm | as O1 | as O1 | checked |
| O3 | Mating force never reaches the cooled carrier: the bulkhead adaptor sits on a bracket that stands on the base plate, and the ribbon from the ferrule to it has slack (83 mm of ribbon over 80 mm) | `pcb/assembly.py` | the script asserts 3 mm of slack, a bend radius of 30 mm or more (33 mm, with both ribbon ends held in line), that the bracket stands on the plate and that the fibre side touches neither board, carrier, cooler, chip nor controller; plug, adaptor and bracket sizes are recalled, not from the parts' drawings | checked (model); never built |
| O4 | A breakout cable to single-fibre connectors for partner modules: transmitter 1 on leg 6, receiver on leg 7, transmitter 2 on leg 8 (legs 4 and 5 are the alignment loop) | `pcb/bom.csv`, `connector_notes.md` | port map from `connector_sim.py`; valid for a straight-through cable, a reversed one gives 13 minus the number | specified; never built |

### Stand-in front end

A catalogue 10 Gb/s cooled transmitter (laser with electro-absorption modulator, LC socket) and a receiver with
amplifier (LC socket) on a board with the chip board's headers and jacks. It makes the controller, the firmware,
the line card and the network port carry real traffic before any chip exists. The chip itself stays simulated.
Figures are from one transmitter data sheet (2016) and one preliminary receiver data sheet (2010); both parts are
of a kind several makers offer. Limits are computed and asserted in `standin/limits.py`.

| ID | Requirement | Met by | Verified by | Status |
|---|---|---|---|---|
| S1 | The cooler limit is 0.40 A and 0.80 V unless a chip board is on the cooler cable (the part allows 0.6 A, 0.9 V; the chip's cooler needs 1.5 A, 3 V). A fifth position on the cooler header is a link: grounded on the chip board only, it switches a transistor that raises the limit; an open pin, a four-wire cable or no cable leaves the low limit | controller rev B, chip board rev C | `standin/limits.py`, which takes the divider values from `controller/circuit.py`; worst case without the chip board 0.43 A, 0.86 V | checked; never built |
| S2 | The firmware reads the cooler limit node and takes its set point and fault codes from it: 45 degC and too hot at 55 degC for the stand-in, 25 and 45 degC for the chip | `firmware/src/lib.rs` `profile`, `STANDIN`; pin PF0 | `cargo test`: `the_settings_follow_the_cooler_limit_and_an_unknown_limit_refuses_start`; `standin/limits.py` checks the two temperature codes against the firmware | checked (logic, on a PC); the board firmware reads the pin every step, never run on a board |
| S3 | Laser current cannot pass the part's 125 mA absolute maximum: 27 ohm in series lets the 5 V source reach 96 to 112 mA and no more (the part works up to 95 mA) | R1 on the stand-in board | `standin/limits.py`; the board script takes the value from it | drawn; never built |
| S4 | Modulator bias from 0 to about -0.9 V at up to 60 mA, and never beyond the -2.5 V absolute maximum with the 2.0 V drive of D1 on top: divider and two-transistor follower on the stand-in board, fed from the controller's bias output and the -3.3 V pin; the bias is read back on the existing read-back pin | stand-in board | `standin/limits.py`: -1.40 V at most unloaded (-2.40 V at the drive's peak), -0.96 V at full load. The follower's voltage drop is estimated | drawn; never built; set the bias with the read-back before the transmitter is fitted; not single-fault safe (a shorted follower puts -3.3 V on the part) |
| S5 | Thermistor current under 100 uA: 12 kohm in series on the stand-in board; 19 converter codes per kelvin at the set point | R2 on the stand-in board | `standin/limits.py` | drawn; never built |
| S6 | Monitor photodiode on the existing read-out (held at -2.5 V; the part allows 10 V) | stand-in board | data sheet | drawn; never built |
| S7 | Receiver supplied between ground and the -3.3 V pin (44 mA; 134 mA on that rail in all, of 250). Its body is then at -3.3 V and must not touch the transmitter's or the base plate | stand-in board; legend and assembly note on the board | `standin/limits.py` | drawn; never built; the cradle that holds and insulates the bodies is not drawn |
| S8 | Received power on a spare photodiode read-out from the receiver's signal-strength pin (0.44 A/W) | stand-in board | - | drawn; never built; current direction to confirm on the part |
| S10 | The stand-in board takes the controller and the three coaxial cables exactly as the chip board does, and leaves the cooler limit link open | `standin/make_board.py`, `standin/standin.kicad_pcb` | headers, holes and jacks are read from the chip board file and compared pad for pad; the script asserts that positions 9 and 10 of the cooler header carry no net; KiCad rule check: 0 violations, 0 unconnected | checked (file); never built |
| S11 | The three 10 Gb/s lines on the stand-in board are 50 ohm, laid by rule, and the receiver's two are equal in length | `standin/make_board.py` | same width and gap as the chip board (`cpw_fieldsolve.py`); the script asserts equal lengths (45.4 mm each); the bias feed at the modulator (bead and 4.7 uH) and the receiver's ground return through its bypass capacitors are not simulated | drawn; not simulated |
| S9 | Link with a standard 1550 nm 40 km module: launch -1.5 to +2 dBm, extinction 7.5 to 8.5 dB, receiver -17 dBm or better from 1260 to 1565 nm, so no wavelength restriction as in D5 | data sheets | - | written (`docs/app_notes.md`, note 5); not simulated; the 5 dB attenuator rule for short fibre stays |

Open before parts are ordered: whether the transmitter's 50 ohm termination is DC-coupled to ground (S4 assumes
the worse case), the pad pitch of both flex circuits, price and single-quantity supply.

## Known inconsistencies

- The digital twin runs the modulator at -3 V bias, the link summary at its own quadrature point, so the
  twin reports OMA 3.34 dBm and extinction 10.2 dB against 3.03 dBm and 8.88 dB in the summary.
- C5: the thermistor is on the carrier, so the loop holds the carrier, not the sections. At the demo
  currents the gain sections run at 30.0 °C and the amplifiers at 33.5 °C; at full scale the 50 µm front
  mirrors reach 59 °C (75 mW in 50 µm). Wavelength and threshold follow the section, not the thermistor;
  the twin's single temperature is the carrier's. Heat values are drive current times an assumed 1.5 V.
- Facet: `connector_sim.py` designs its lens for a round 1.5 µm mode at the chip facet; for the assumed
  stack `waveguide_sim.py` gives 1.27 x 0.51 µm. The 2.1 dB mismatch is in the link budget
  (`facet_mode`); a lens designed for a 0.85 µm spot would cut it to 0.9 dB.
- B5: the ±0.01 K requirement predates the firmware; either the requirement is relaxed to ±0.1 K (enough
  for a 0.1 nm/K laser: 0.01 nm) or the loop is tuned and the window tightened at bring-up.
