# Demo hardware: requirements, architecture and bill of materials

Status, stated plainly. Nothing has been built.

- **Chip board rev C** (`pcb/`): laid out, rule check at zero, drawings and 3D assembly.
- **Carrier** (`pcb/carrier/`): thin-film layout and bond list (`pcb/bonds.csv`, `pcb/drawings/bond_diagram.pdf`).
- **Controller board rev B** (`controller/`): circuit as data, generated 23-page schematic whose netlist KiCad
  confirms pin by pin, electrical rule check at zero. Layout: see `docs/controller.md` for how far the routing got.
- **Stand-in front end rev A** (`standin/`): a catalogue transmitter and receiver on the chip board's headers and jacks; laid out, rule check at zero, supply paths judged (`docs/controller.md`).
- **Line card rev A** (`linecard/`): the 10 Gb/s data path (module cage, retimer, modulator driver); circuit as data, generated schematic and board, rule check at zero, supply paths judged (`docs/controller.md`).
- **Firmware** (`firmware/`): the control logic with tests that run on a PC, and the program for the controller's processor (`firmware/board/`, built, never run on a board).
- **Procedures**: `docs/bringup.md`.

All electrical requirements below are derived from `demo_params.py` and
`results/summary.md`. Part numbers appear only in the bills of materials. Pin-outs and key
figures of the controller parts were checked against the manufacturers' data sheets where the
sheet could be fetched; `docs/controller.md` lists what could not be checked.
**Check every part against its current data sheet and availability before ordering.**

## What the board has to do

| Function | Requirement | Derived from |
|---|---|---|
| Laser gain current, 2 channels | 0 to 150 mA, 16-bit setting, hardware-bounded at 135 % of full scale | operating point 80 mA |
| Amplifier current, 3 channels (2 boosters, 1 receive) | 0 to 150 mA, same circuit | operating point 60 mA |
| Grating and phase tuning, 6 channels | 0 to 50 mA (front, rear grating), 0 to 20 mA (phase) | tuning curve to 50 mA |
| Modulator arm bias, 2 channels | 0 to -8.1 V, 16-bit, on one end of each bias electrode; the other end is read back | transfer curve, Vπ 2.5 to 6 V |
| Modulator RF drive, 2 channels | 2.5 V peak to peak into 50 Ω, 3 dB bandwidth at least 7.5 GHz, from an external pattern generator and driver amplifier | drive swing, bit rate |
| RF termination, 2 channels | external 50 Ω load on each "RF out" connector (the electrode is a through line) | electrode model |
| Slow photodiode read-out, 5 inputs (2 monitors, receiver photodiodes 2 to 4) | 1 µA to 2.5 mA, pad held at -2.5 V; the absorbers are grounded, the test photodiode is for a probe station | launch power |
| Fast receiver, 1 lane (PD1) | transimpedance amplifier die on the carrier, input noise at most 14 pA/√Hz, 7.5 GHz; PD2 to PD4 are read at DC | receiver model |
| Temperature control | 25 to 45 °C set point, ±0.01 K, 1.5 A bidirectional | chip heat 0.5 W at the demo currents, 1.5 W at full scale (`results/thermal.txt`) |
| Track-resistance test R1-R2 | on a probe station, 4-wire; not driven by the controller | layout |
| Host link | USB, text commands; no signal processing of the 10 Gb/s data on the board | - |

## Controller: microcontroller, DSP or DSC

The 10.3125 Gb/s data never passes through the controller: NRZ needs no equaliser or
decoder here, and the pattern generator and error detector are external instruments.
The controller only sets currents and voltages and closes three kinds of slow loops
(temperature, modulator quadrature, laser power), all below 1 kHz.

| Option | Fit |
|---|---|
| Stand-alone DSP | Not needed: no data-rate signal processing on the board. |
| Digital signal controller | Suits the control loops, but its strength (fast PWM power stages) is unused. |
| **32-bit mixed-signal microcontroller with FPU and DSP instructions** | **Chosen.** Covers the loops, has the converters on chip and USB, one free toolchain. |

## Architecture

- **Two boards.** The chip board carries only what must sit beside the chip: bond fingers, RF lines,
  connectors. The controller plugs onto its pin headers from above, so the chip board stays small
  and can be re-used with other drive electronics.
- **Carrier:** aluminium nitride, 8.2 x 4.2 x 0.635 mm, gold on top and back, in a notch of the chip
  board on a thermoelectric cooler. It carries the chip, the receive amplifier die, a thermistor and
  four 50 ohm coplanar lines from the modulator pads to its edge. The east edge is open for the
  ferrule and its seven-lens array.
- **Bonding:** 38 chip pads (`pads.csv`), 63 bond positions. RF: chip to carrier line (0.66 to 0.74 mm),
  carrier line to board finger (0.97 mm), two wires side by side each. DC: straight from chip to board
  finger, 1.9 to 2.4 mm.
- **RF lines:** grounded coplanar waveguide on the board's outer layer to edge-launch connectors.
- **Stack-up (both boards):** 4 layers, 1.6 mm, outer dielectric 0.2 mm, standard FR-4; gold finish
  suitable for wire bonding on the chip board.
- **Power:** one 12 V input on the controller; three separately regulated quiet rails for the current
  sources, a logic rail, negative rails for bias and the receive amplifier, and the cooler driver on
  its own branch.

## Bill of materials

Chip board: `pcb/bom.csv` (from `pcb/make_bom.py`) lists the placed parts and the parts mounted with the chip.
Controller: `controller/bom.csv` is exported from the schematic and is the list to order from: 71 lines,
each with a `Part` column holding the manufacturer part number for active parts and connectors and a
specification for resistors and capacitors (the table is `PART` in `controller/circuit.py`). Still to confirm
against the data sheets: the inductors' saturation current, the crystal's load capacitance and the barrel
jack's pins. Its main parts:

| Qty | Function | Key specification | Part |
|---|---|---|---|
| 1 | Controller | Arm Cortex-M4F, 512 kB flash, 12-bit converters, USB, LQFP-48 | STM32G474CET6 |
| 1 | Network port | plug-in Ethernet module (controller chip, transformer and jack) on two 6-pin socket strips, serial bus | WIZ850io |
| 1 | On-board debug probe | dual-core microcontroller running an open debug-probe firmware, QFN-56 | RP2040 |
| 1 | Probe program memory | 16 Mbit serial flash | W25Q16JV |
| 4 | Set-point converters | 4 channels, 16 bit, SPI, 2.5 V full scale by pin straps | DAC80504 |
| 1 | Read-out converter | 8 channels, 16 bit, +/-10 V inputs | ADS8688 |
| 11 | Current-source amplifiers | dual zero-drift op-amp, 10 uV offset | OPA2333 |
| 11 + 11 | Current-source transistors | P-channel pass, N-channel mirror | AO3401A, BSS138 |
| 3 | Quiet 5 V rails | 500 mA, very low noise | LT3045 |
| 1 | Cooler driver | bidirectional, 1.5 A limit | MAX1968 |
| 2 | Switching regulators | 12 V to 5 V and 6 V | TPS54202 |
| 1 + 1 | Negative rails | about -11 V and -3.3 V | LT1054, LM27761 |
| 2 | Bias and photodiode amplifiers | quad op-amp on +/- rails | TL074 |
| 2 | References | 2.5 V shunt | LM4040-2.5 |
| 2 | USB protection | 2-line array | USBLC6-2SC6 |
| 2 | USB connectors | Type-C receptacle, USB 2.0 | generic 16-pin |
| 5 | Sockets onto the chip board | 1.27 mm, 1 x 9, 1 x 9, 1 x 5, 1 x 5, 1 x 1 | generic; the mating height must be chosen |

Parts that are not on either board:

| Qty | Function | Key specification | Part |
|---|---|---|---|
| 1 | Receive amplifier | 10 Gb/s limiting transimpedance amplifier, bare die | ONET8551T |
| 1 | Carrier | as above | custom, `pcb/carrier/carrier.gds` |
| 1 | Thermoelectric cooler | 42 couples, cold plate 4.1 x 7.3 mm, 0.9 mm high; 3.5 W at a 30 K difference inside 1.5 A and 3 V | 1MD04-042-03 |
| 1 | Thermistor | 10 kohm NTC, 1 %, 0402 | generic |

## Chip board, rev C (`pcb/`)

A 34 x 60 mm, 4-layer board generated by `pcb/make_board.py` from `pads.csv`, so it follows the chip layout.

| Item | Value |
|---|---|
| Chip site | notch open to the east edge for carrier and cooler; ferrule points east |
| Bond fingers | 43, 0.2 x 1.0 mm on 0.45 mm pitch (0.35 mm at the east end), on three sides of the notch |
| RF | 6 grounded coplanar lines (2 modulators in and out, receiver P and N), width 0.33 mm, gap 0.25 mm over 0.2 mm dielectric, to edge connectors |
| DC | every net on 1.27 mm pin headers (J4, J5, J8, J9, J12) with ground pins; the controller's sockets mate with these |
| Cooler, thermistor | J13, 2 x 5 header, 2.54 mm; the thermistor is wired by hand to it. The fifth position is grounded: it tells the controller that this board is on the cable, which raises its cooler limit from 0.4 A to 1.5 A |
| Design rules | track and gap 0.15 mm, via 0.5/0.25 mm, copper to edge 0.3 mm |
| Rule check | KiCad 10: 0 violations, 0 unconnected (`pcb/drc.rpt`) |

Files: `picdemo02.kicad_pcb`, `fab/` (Gerber, drill, placement), `drawings/` (fabrication, assembly,
bond diagram, renders), `picdemo02.step`, `assembly.step` and `assembly.FCStd` (board, chip, carrier,
the cooler with its two plates, pellets and terminal pads, optical connector with its bracket, pedestal and base plate as plain blocks, the controller board plugged on top
and the line card beside them; interference-checked by `pcb/assembly.py`). The controller's sockets rest on the header plastic, which
puts its bottom face 7.1 mm above the chip board's bottom (from the two KiCad connector models: header
body 1.0 mm, socket 4.49 mm; not checked against a part's drawing). Two 5.5 mm spacers on the shared
holes and four posts from the base plate at the controller's corners hold it; the base plate is
302 x 166 mm: it carries the three boards and, 146 mm east of the chip board, the bracket of the optical
connector. The line card stands on four posts south-east of the chip board, at the chip board's height and turned
so that its three coaxial jacks face west and its module cage opens east, beside the fibre adaptor. That is an
arrangement, not a requirement: the cables between the boards are not drawn and their lengths not checked. The
card's TX and RX_N jacks lie 25 and 45 mm south of the chip board's RF_in and RX_N jacks, room for a plug and one
quarter turn of 15 mm radius; the RX_P jack is on the chip board's north edge, so that cable has to pass around
the board. The 8-way ribbon cable to the controller's LINE CARD header spans 197 mm in a straight line, and that
line crosses the fibre ribbon: it has to be led around the fibre, so it will be longer. Module cage, module, Ethernet module and USB-C shells are envelope blocks, because KiCad's library has
no models for them: sizes from the footprints, the module standard and the Ethernet module's data sheet, with the
jack's depth and width and the module's width assumed. Every header pin is inside its socket and nothing else touches; the check
fails if the controller is lowered, so it does look.

Limits of rev C, stated plainly:

- **RF bond path.** The promise made for the carrier was wires under 0.5 mm. That is not met: each RF
  path has two hops of 0.66 to 0.74 mm and 0.97 mm. By the 1 nH/mm rule with double wires that is about
  1.0 nH in series, which the link simulation uses (`demo_params.py` `bond_l`).
- **3D field check** of the board line, the 0.97 mm hop and the carrier line: `pcb/bond_fieldcheck.py`,
  results in `results/bond_transition.txt` and `.png`. The board line alone solves to
  50.4 ohm. For the hop with all 11 ground wires of the bond list, up to 7.7 GHz: loss at most 0.65 dB
  (limit 1 dB) and reflection at most -10.7 dB (limit -10 dB): inside both limits, the reflection only
  just. The hop acts like about 0.59 nH (the rule of thumb gave 0.58 nH). With only the line's own two
  ground wires the carrier's ground resonates near 5 GHz and the path fails outright: **every ground
  wire in the bond list is part of the RF path.** The runs stop at a step limit before the carrier's
  resonances have died away, so read the result as "at the limit", not as a margin. Not modelled: the chip-side hop, the chip, the cooler under the carrier.
- **One fast receive lane only:** PD1 goes to the amplifier die; PD2 to PD4 are DC read-outs.
- **Amplifier overload:** at full receive-amplifier gain and the overload power the photocurrent swing is
  1.64 mA, inside the die's 2.5 mA rating (it was over before the facet mode mismatch was counted).
- The PD1 wire to the amplifier is 0.60 mm (about 0.6 nH); the target was 0.5 nH.
- Each ground finger reaches the ground planes through one via.
- The chip thickness (0.35 mm) is assumed; the amplifier die's pads are not drawn.
- The 50 ohm width assumes relative permittivity 4.3 and ignores solder mask; a board maker's
  impedance service should adjust it.
- The 3D blocks are nominal sizes, not supplier models.
- No Autodesk Fusion file of the assembly is included. `pcb/assembly.step` and `pcb/assembly.FCStd` are the 3D
  files; `pcb/fusion_import.py` makes a Fusion archive from the STEP file.
- The pictures in `images/` show the current assembly without the cables between the boards and without bond wires.

## Stand-in front end, rev A (`standin/`)

A second board with the chip board's outline, headers, holes and jacks, so the same controller plugs on and the
same cables fit. In place of the chip it carries two catalogue parts: a cooled 10 Gb/s transmitter (laser with
electro-absorption modulator, cooler, thermistor and monitor photodiode in one can) and a receiver with its
amplifier. It exists so that the controller, the firmware, the network port and a 10 Gb/s data path can be
used with real light before any chip is made. Nothing of it is built.

| Controller signal | On the stand-in board |
|---|---|
| Laser current source 1 (`GAIN`) | 27 Ω, 1 W in series, then the laser |
| Modulator bias 1 (`MZT1`), read-back (`MZT2`) | divider and a two-transistor follower to -3.3 V; through a ferrite bead and 4.7 µH to the modulator; read back through 1 kΩ |
| `RF_in` jack | 50 Ω line, 100 nF, modulator |
| Cooler header | cooler and, through 12 kΩ, the thermistor; the limit link stays open, so the controller holds 0.4 A |
| Monitor read-out (`MON`) | the transmitter's monitor photodiode |
| -3.3 V pin (`VEE`) | the receiver's supply, behind a ferrite bead: the receiver sits between ground and -3.3 V |
| Read-out `PD2` | the receiver's signal-strength pin |
| `RX_P`, `RX_N` jacks | the receiver's two outputs, 100 nF each, equal 50 Ω lines |

- **Generated** by `standin/make_board.py`: it reads headers, holes and jacks from the chip board file, takes
  the four limiting resistors from `standin/limits.py`, lays the three 10 Gb/s lines by rule and leaves the
  slow nets to the router. KiCad's rule check finds 0 violations and nothing unconnected.
- **The two optical parts** solder by their flexible circuits to pad rows at the east edge and lie beyond it.
  The transmitter's pad table is from its outline drawing; the receiver's pad order is from the labels on its
  drawing. Which way round each flex lies was not readable from either sheet: the board's legend names the
  pads in order, to be compared with the part in hand before soldering. The positions of the transmitter's
  two side pads are read off its drawing and may be off by a few tenths of a millimetre.
- **Not drawn:** the cradle that holds the two bodies on the base plate. The receiver's body is at -3.3 V
  and must be insulated from it.
- **Not simulated:** the bias feed at the modulator and the receiver's ground return (its ground pads reach
  the board's ground only through two 100 nF capacitors). Both shape the eye at 10 Gb/s.
- **Not single-fault safe:** a shorted follower puts -3.3 V on a modulator rated for -2.5 V.

`standin/bom.csv` lists the parts; fabrication files are in `standin/fab/`, drawings in `standin/drawings/`.

## Line card, rev A (`linecard/`)

The 10 Gb/s data path as a board of its own, beside the set. A pluggable module in its cage takes Ethernet from a
switch, a PC or a second set, by fibre or copper cable. A two-channel retimer cleans the data in both
directions; a modulator driver gives the 2 V swing the chip's modulator needs. Three coaxial cables go to the
chip board (or the stand-in board), an 8-way ribbon cable to the controller's LINE CARD header. No processor
touches the data. Nothing of it is built.

| Connection | On the line card |
|---|---|
| Cage | module receive pair to retimer channel A; retimer channel B to the module's transmit pair; 3.3 V through the filter of the module specification (4.7 µH, 22 µF with 0.47 Ω, 0.1 µF per rail) |
| `TX to RF_in` jack | retimer channel A, driver, 100 nF, 50 Ω line: to `RF_in` of the chip board. `RF_out` there still needs its 50 Ω load |
| `RX_P`, `RX_N` jacks | from the chip board's two receiver jacks, 100 nF each, to retimer channel B |
| Header pins 1 to 4 | 12 V and ground from the controller: a 2 A converter makes 3.3 V (loaded to 1.58 A), a low-noise regulator 2.5 V for the driver |
| Header pins 5, 6 | two-wire bus: driver 0x08 (behind two level-shifting transistors), retimer 0x18, port expander 0x20, module 0x50 and 0x51 |
| Header pin 7 | enable: the 2.5 V regulator. Low (pulled low on both boards) means no supply at the driver |
| Header pin 8 | the expander's interrupt; the firmware does not use it |
| Expander pins | in: module fault, module loss of signal, module absent, retimer loss of signal. Out: module transmit disable, driver disable; both held high by resistors, only ever pulled low |

- **Generated** like the controller: `linecard/circuit.py` is the netlist as data, `controller/make_schematic.py
  linecard` draws it (KiCad's netlist equals the circuit file; electrical rule check 0 violations), and
  `linecard/make_board.py` places the 76 parts on 84 x 44 mm, four layers (layer 2 ground, layer 3 the 3.3 V).
  KiCad's rule check, with the comparison against the schematic, finds 0 violations and nothing unconnected.
- **The 10 Gb/s lines are laid by the script, not by the router:** all on the top layer, 0.33 mm wide with a
  0.25 mm gap to ground on both sides (the chip board's 50 Ω geometry, `cpw_fieldsolve.py`), 46 ground vias
  every 2 mm along them, narrowed to the pad width for the last millimetre at the two chips. Lengths: cage to
  retimer 7.6 mm, retimer to driver 8.4 mm, jacks to retimer 26.5 mm, driver to jack 18.5 mm. The two lines of
  each pair differ by at most 0.25 mm, under 2 ps (the script fails above 0.5 mm). The router lays the slow nets.
- **Polarity:** the pins of cage, retimer and driver face each other in an order that would cross each pair of
  the path to the chip once. Both pairs are swapped in the netlist instead, so no line crosses and the two
  inversions cancel. Inside the retimer that channel is inverted, which matters only for its built-in pattern
  generator. Not counted: the modulator inverts on one of its two bias slopes, and the sign of the receiver's
  amplifier die is not known. The retimer locks on inverted data all the same; 10 Gb/s Ethernet does not accept
  it (application note 4, step 7). Both chips have a polarity bit (retimer: channel register 0x1F, bit 7;
  driver: register 10, bit 5); the firmware has no command for them.
- **Switch-on order** is the firmware's (`docs/user_guide.md`, `link`): enable last, driver registers written
  and read back, then the two disable pins released.
- **Assumed, not found in the data sheets:** that the driver's exposed pad is ground; where its loop-filter
  capacitor returns (drawn to ground); the values of the supply feed at its output (bead and 4.7 µH).
- **Not solved:** where the two lines of a pair run side by side, at the pad pitch of cage and chips, they are
  treated as two separate 50 Ω lines; their coupled impedance was not computed. The driver's output feed is not simulated.
- **Tight or plain:** the 3.3 V converter is 17 mA inside the 80 % it is allowed, with a module that draws the
  full 1.2 A. Its layout is the router's, not arranged for a short switching loop. The cage has no heat sink.
  The two level-shifting transistors are not needed (the driver's bus pins tolerate 3.3 V by its data sheet);
  they stay for this revision. While the card is not enabled, the expander's own 100 kΩ pull-up feeds about
  30 µA through the driver's disable pull-up into the unpowered 2.5 V rail.
- **Not reviewed by a person,** like the controller board. The render shows no cage: KiCad has no 3D model for it.

`linecard/bom.csv` lists the parts; fabrication files are in `linecard/fab/`, drawings in `linecard/drawings/`.

## Free CAD tools

- **Board:** KiCad. It is free and open, has an impedance calculator and length tuning
  for the coplanar lines, a 3D viewer with STEP export, and writes Gerber, drill,
  position and drawing files directly.
- **3D assembly:** the STEP file from KiCad, with carrier, cooler, lens ferrule and base
  plate added by a FreeCAD script (`pcb/assembly.py`). The neutral STEP result can be
  imported into Autodesk Fusion with `pcb/fusion_import.py`, sent through Fusion's MCP
  server or pasted into its script editor; it saves a native archive, which is not kept
  in the repository. Fusion is not free for commercial use; the STEP and FreeCAD files
  are the open route.

## Known gaps

- The receive path was redesigned (amplifier before the demultiplexer); the simulated sensitivity now
  passes (`results/summary.md`), on assumed device values.
- Thermal: `thermal_sim.py` solves chip, amplifier die and carrier in 3D on the cooler's cold plate, held at one
  temperature, with an assumed ridge shape, perfect solder joints and heat = drive current x 1.5 V. The cooler is
  the part in the parts list, as three data-sheet values that do not change with temperature, with its hot side at
  30 °C or 30 K above the cold face; how far pedestal, joints and base plate lift the hot side is not modelled.
- Cooler: chosen from data sheets, not bought; price, stock and delivery are not checked. Its leads are not drawn:
  the terminal pads lie under the carrier's facet end with 0.6 mm of room, and how the leads leave has to be
  settled on the maker's drawing. Pellet layout and pad size in the 3D model are drawn, not taken from it.
- Waveguides (`waveguide_sim.py`) and the modulator junction (`electrode_sim.py`) use a
  generic InP stack, as the demo PDK publishes none; no bond pads in the junction capacitance.
- Circuit simulation covers one 150 mA and one 20 mA current source, their switch-on, and the cooler
  set-point network, with generic part models (`controller/spice_check.py`); not the cooler driver's own
  current loop, the supply falling, or the bias amplifiers.
- The reference limits are not yet checked against the standard's text. Most agree with a summary from secondary sources (module datasheets, a test procedure); RIN, the eye mask and the error ratio are still from memory.
