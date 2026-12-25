# Changelog

Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Versions follow
[Semantic Versioning](https://semver.org/): a change to a result in `results/` or to a
board's copper is at least a minor version.

## [Unreleased]

The open items of 0.4.0 are worked off in copper. Three boards changed: the controller, the line card and the stand-in
board keep their revision letters, and their fabrication files, 3D models, renders and rule check reports are new.
No board was routed anew: `controller/touchup.py` was run on the committed boards. No result in `results/` and no
firmware changed. Nothing was built or measured.

### Added

- `controller/touchup.py`, run at the end of each board's routing and on the committed boards. For each current
  source it gives the feedback tap, and the reference resistor on the rail side, a track of its own to the sense
  resistor's pad. A tap that finds no way there may join the load's track close to the pad; failing that the
  load's track is laid anew. Where the rail passes through a reference resistor's pad, the rail is led past the
  pad first. The cooler driver's two sense pins are treated like a reference resistor, and their tracks get no
  pour. The script also widens supply tracks in place, drills vias larger and lays narrow pours over what is
  still thin. KiCad's rule check judges every step, a change it objects to is stepped back, and the board file is
  put back if a finding remains that is not from the script.
- `controller/check_supply.py` judges the feedback tap and the rail: it fails where copper shared with a load adds
  more than 0.1 % to a sense resistor on the tap's side, or moves a source by more than 0.1 % of full scale on
  the rail's side, or where either cannot be traced. On the board of 0.4.0 it finds 9 taps and 5 rails.
  Copper of one net that lies closer than the 0.15 mm gap rule without touching counts as joined, at the point
  that hurts most: the rule check holds that gap between nets only, and a fabricator may close it.
- `controller/check_supply.py` judges the cooler driver's two sense pins. It finds them on the board, as the IC
  pins on either net of a resistor whose value is given in milliohms. With the resistor's pad taken away, a pin's
  copper must hold no other pad, and no other copper of its net, pours included, may lie within 0.15 mm of it;
  a pin with no track to the pad fails too. Both pins pass on the committed board. Tried by hand: the board
  before the cooler change fails on both pins and on nothing else; of the two new routings named under Open,
  the first fails on both pins and the second, touched up with the pins in the script, passes on both. The
  line card and the stand-in board have no such resistor and no such row.
  Every run also tries the row itself: on each pin that passes, a track to another pad of the net, a loose stub
  0.1 mm beside the pin's track and a pour over it are put on the board in memory, one at a time, and the run
  stops unless each is found. With the pour test, the close-copper test or the walk over pads taken out of the
  script, it stops.
- `EXPORT=1 ./build.sh controller` writes the controller's fabrication files from the board as it is. The supply
  check and the fit check now run in every controller build from one place.

### Fixed

- `check_supply.py` traced a current source's tap without regard to the copper layer: a track that passes under a
  surface pad on the other side counted as joined to it. On the board of 0.4.0 three sources read up to 0.02 % low
  (`SOA` 0.79 %, is 0.81 %). Vias now join the layers, and a pad joins only what lies on its own side.
- `controller/relay.py` could lay two vias of one net on the same spot where two re-laid stretches met. The rule
  check reports that, and `touchup.py` then stops. Seen on a routing run of PICdemo01's controller, which shares
  the script; no committed board has such a via. Tried on that run's routing, rebuilt from the router's
  session file: the released script lays the two vias again, the corrected one lays one and leaves nothing
  unconnected. One new routing run of this controller with the corrected script ended with the rule check at
  zero; whether two re-laid stretches met in that run was not looked at.

### Changed

- Controller, current sources, sense side: tap and load leave the sense resistor's pad on tracks of their own on
  10 of 11 sources. The copper they shared added up to 0.86 % to the sense resistor and now adds nothing, except
  0.02 % on `PHASEb`, whose pad is boxed in and whose tap joins the load's track 4.3 mm from the pad. Three load
  tracks were laid anew at 0.15 mm; `GAIN`'s is 77 mm through 6 vias and brings its tracks to 0.66 ohm of the
  1.0 ohm allowed (was 0.42).
- Controller, current sources, rail side: all 11 reference resistors have a track of their own to the sense
  resistor's pad. The rail between the two moved a source by up to 0.22 % of full scale with what the other
  sources drew, and now by 0.00 %. At five of them the rail ran through the resistor's pad and was led past it
  on 8 to 24 mm of new 0.5 mm track.
- Controller, cooler and converters: `TEC_LX1`, `TEC_LX2`, `TEC_CS` and the 6.5 V converter's switch node read
  0.80 mm and 5 K (were 0.50 to 0.60 mm, 8 to 11 K). The 12 V input's single via is of 0.6 mm drill, 9 K (was
  0.4 mm, 17 K). The check requires 0.8 mm on the four nets.
- Controller, cooler current: the driver reads the cooler's current across a 50 mohm resistor, between its pins
  `CS` and `OS1`. Each pin has a track of its own to its pad of the resistor, with no pour on it and no other
  copper of its net within 0.15 mm. Before, both pins tapped their nets some way from the pads, with 4.3 and
  3.6 mohm of track that carries the cooler's current in between: 16 % on top of the resistor counted along
  tracks (21 % on the board of 0.4.0), up to 24 % with pours and close copper taken as joined. The cooler's
  current, its limit and its reading were scaled by that: a true 1.2 to 1.3 A read as 1.5 A, and the limit acted there.
  The narrow pours over thin stretches are 15 (were 17).
- Line card: the converter's switch node reads 0.80 mm and 6 K, its two vias of 0.40 mm drill 8 K (were 0.60 mm,
  9 K and 13 K); its row requires the class width of 0.8 mm again. The 2.5 V rail's narrowest stretch is 0.20 mm
  (was 0.15 mm).
- Stand-in board: the via on `TEC+` is of 0.35 mm drill, 9 K (was 0.25 mm, 15 K).
- `README.md` says who did the work: designed by an AI agent under the author's direction, who set the goals and the review gates.

### Open

- The rule check holds the 0.15 mm gap between nets only. Inside a net the board has 220 closer places (180 on
  the board of 0.4.0). The supply check counts them as joined for the current sources and for the cooler's
  sense pins.
- The self-check of the sense-pin row places its faults itself. The earlier boards that had the fault were run
  by hand (see Added) and are in no test.
- The stand-in board's via on `TEC-` stays at 0.25 mm drill, 15 K at 1.5 A; the line card's 2.5 V rail stays under
  its 0.5 mm class at three fine-pitch pins (1 K at 0.2 A).
- The controller's routing chain was run twice end to end on copies. Both runs ended with the rule check at
  zero, and neither gave a board that passes the supply check. First run, before the cooler's sense pins were
  in `touchup.py`: the current sources passed, `TEC_CS` came out 0.60 mm wide where 0.8 mm is asked. Second
  run, with both scripts as they are: `TEC_CS` 0.80 mm and both sense pins on tracks of their own, but a
  stretch of the rail `VQB` stayed 0.15 mm wide where 0.5 mm is asked, one tap adds 0.19 % and one rail reads
  -0.11 % (0.1 % allowed). A run is a different board every time: the chain has not yet been shown to give a
  board that passes.
  The line card's and the stand-in board's chains passed with the version before and were not run again; the
  script leaves both committed boards as they are.
- The pictures and the video under `images/` were not rendered again; they show the boards before this change.

## [0.4.0] - 2026-12-22

The supply check no longer works from a list kept by hand. A reader's question after 0.3.1, whether the thin supply
tracks had become a rule that runs every time, led to a look at what the rule covers. No board's copper changed.
`results/spice.txt` gains two rows; no figure in it changed: by the rule above that makes this a minor version.
The firmware did not change: its crates stay at 0.3.1 and `firmware/picdemo02-controller.hex` is the image of 0.3.1.

### Added

- `controller/check_supply.py` takes what it must judge from the design: every net the board's project file puts in a
  supply class needs a row or a stated reason. It fails on a net without a row, on a class that names no net and on a
  project file that names no supply class. `check_supply.py controller --drop VNEG` must fail; the workflow runs it.
- The controller's 11 current sources, which are in no class, are found on the board by their sense nets and judged:
  heat, and the resistance of the tracks from the sense resistor to the chip board's bond finger, 0.31 to 0.69 ohm
  against an allowance of 1.0 ohm. `controller/spice_check.py` reaches full scale with that 1.0 ohm in series.
- The same check for the line card and the stand-in board (`check_supply.py linecard`, `check_supply.py standin`), in
  their builds and in the workflow. Neither had one. Both pass; `docs/controller.md` lists what it reads, among it a
  2.5 V rail that narrows to 0.15 mm under its 0.5 mm class (1 K at 0.2 A).
- An inner pour of a net counts as a joint between the vias that touch it: the line card's 3.3 V rail is one.

### Fixed

- `check_supply.py` rounded its readings up by one 0.05 mm step. `TEC_LX1` read 0.60 mm and 8 K and is 0.50 mm and
  11 K; `TEC_LX2` read 0.80 mm and is 0.60 mm; the 6.5 V converter's switch node read 0.60 mm and is 0.50 mm. All
  still pass. A reading can now be one step under the copper, never over.
- Three supply nets of the controller were never measured (`VQB`, `VQC`, `VNEG`), and the current sources' rail was
  measured to the amplifiers' supply pins, not to the sense resistors that carry its current. Each rail is now judged
  at the sum of its sources' full scale, and the two converters' switch nodes and the feed to the regulators at
  their currents. All pass on the committed board.

### Open

- The current sources' feedback is tapped 7 to 25 mm along the track that carries the load current, so that copper
  adds to the sense resistor: the set current is up to 0.84 % low on the 150 mA sources, inside the 2 % of bring-up
  step B10 and eight times the resistor's 0.1 %. Reported by the check, not judged; the remedy needs a new routing run.
- The line card's switch node is 0.60 mm wide under its 0.8 mm class. Its row judges heat only (9 K, two vias in
  series at 13 K); widening it needs a new layout of that node.

## [0.3.1] - 2026-12-21

The supply check gains currents and temperature rise; a review of the whole repository then brought the fixes
below: two in the firmware, the rest in the checks and the tools.
No board's copper and no result in `results/` changed. The firmware changed, so its crates are 0.3.1 and
`firmware/picdemo02-controller.hex` is built from this source. Nothing was run on a board.

### Added

- `controller/check_supply.py` holds a worst-case current for the cooler paths, the 12 V input, the feed to
  the two converters and the line card's feed, and estimates the temperature rise of the track at its measured width and of every via the
  whole current must pass (IPC-2221; 35 µm copper and 18 µm plating assumed). It fails above 20 K. The
  committed board passes: tracks at most 12 K; vias at most 17 K, on the single via of the 12 V input at an
  estimated 2.2 A. No board's copper changed.
- The supply check runs in every `./build.sh controller`, not only after a routing run, and as a step of the
  `check` workflow.

### Changed

- `docs/controller.md`: the supply table gains current, rise and vias. It no longer says the whole cooler
  path is 0.8 mm: `TEC_CS` is 0.5 mm.

### Fixed

- Firmware: the processor's independent watchdog now runs (0.5 s, reloaded once per control step). Before, a
  halt or a hang left the enables and set values as they were, with nothing watching the temperature. A reset
  brings everything up off, and the pull resistors hold the enables off meanwhile. Never run on a board:
  bring-up step B15 is new.
- Firmware: the line card's enable waits for a modulator bias other than zero on `MZT1`. Before, `start` with
  no bias set enabled the driver at once, and so did a bias sweep that begins at zero. Once on, the card stays
  on through a sweep, through zero too. 23 tests, one of them new.
- `firmware/picdemo02-controller.hex` is rebuilt from this source; it is no longer the image released with 0.2.0.
  The firmware crates go from 0.2.0 to 0.3.1.
- Checks that reported a problem and still ended as a success now stop the build: `./build.sh fields` (its
  exit status was thrown away), `thermal_sim.py` on FAIL, `electrode_sim.py` on CHECK, `controller/spice_check.py`
  on "check" and `link_sim.py` on a FAIL row (the workflow's text search for FAIL is gone). No result changed.
- `controller/fit_check.py` runs in the `check` workflow and in every board and controller build, not only after a
  routing run. A signal pin tied to ground passes only for the two absorber pins (`circuit.ABSORBERS`).
- `controller/check_supply.py`: the zone at a pad where width is not judged shrinks where source and load are
  closer than 3 mm; before, the two zones met on `TEC_LX1` and hid the copper between the pads. That net now
  reads 0.60 mm and 8 K, was 0.80 mm and 5 K (it still passes; the copper is unchanged). A path with a current
  that is not joined on the outer layers now fails; before, it was only printed.
- `tools/picdemo.py`: a sweep that stops part-way, on a fault or on Ctrl-C, writes the rows it has read. Before,
  the file was written only after the last step, so a fault lost the whole run. The self-test covers it.
- `tools/picdemo.py hold`: a mistyped or refused command is reported and the session goes on. Before, it ended
  the session, which stops the board.
- `inp_blocks.py` refuses to build unless `cpw_fieldsolve.EPS` is the value for InP. The solver takes its
  substrate from that one setting, which is changed to size the board and carrier lines; left changed, the chip's
  feed would have been solved for the wrong material and its own 50 ohm check would still have passed.
- `./build.sh images` stops when the export of the 3D parts fails. FreeCAD ends as a success when its script
  raises, so the renders went on with the parts of the build before.

## [0.3.0] - 2026-12-16

The cooler is a catalogue part now, with its values in the thermal simulation, the twin and the 3D assembly.
No board's copper and no firmware changed: the firmware crates stay at 0.2.0 and
`firmware/picdemo02-controller.hex` is the image released with 0.2.0.

### Changed
- Cooler: a catalogue part in place of the assumed one (`pcb/bom.csv`): 42 couples, cold plate 4.1 x 7.3 mm, 0.9 mm high. The parts list asked for "about 8 x 8 mm", which does not fit the 4.6 mm notch.
- Results changed (`results/thermal.*`, `results/twin.*`): the twin's three cooler values now come from the part's data sheet (`demo_params.py`). Cooler current 0.21 A and 0.42 A at the demo currents and at full scale (was 0.30 A and 0.62 A); in the twin run 0.13 A steady (was 0.18 A), running after 7.94 s (was 8.99 s), temperature 24.989 to 25.011 °C. Section temperatures move by 0.1 K at most.
- `thermal_sim.py`: the cold plate lies under 7.3 mm of the carrier's 8.2 mm; each case gives the cooler's voltage and its current with the hot side 30 K above the cold face; a new section checks requirement C5 against both driver limits: 3.51 W at 30 K inside 1.5 A and 3.0 V. The assumed cooler took 2.2 W there, so it did not meet C5's 3 W.
- 3D assembly (`pcb/assembly.py`): the cooler as two plates, 84 pellets and two terminal pads, pads to the east; the pedestal has a boss, because a 0.9 mm cooler ends inside the board's thickness. Clearances to the notch walls, under the board and over the pads are asserted. Four stack pictures rendered again; the cooler is hidden inside the notch in all of them, so hero, social preview and video are unchanged.
- Bring-up A3, A6 and A8: solder below the cooler's own 230 °C joints, a soft joint to the pedestal, resistance 1.4 to 2.0 Ω. Requirement C5 and the parts table in `docs/hardware.md` follow. `docs/app_notes.md`: the driver's 3 V limit comes before 1.5 A once the cooler's two sides are about 22 K apart.
- Open: the cooler's lead exit (pads under the carrier's facet end), the hot side's rise over the base plate, price and delivery.

### Added
- Picture `images/stack_cooler.png`: pedestal, cooler, carrier and chip lifted apart, with labels (`images/render_stack.py` mode `cooler`, `images/stack_post.py`). The cooler is hidden in every other view; the README's close-up caption now says so.
- Zenodo DOI for all versions (https://doi.org/10.5281/zenodo.25247386) in the README badge, how-to-cite and `CITATION.cff`.

## [0.2.0] - 2026-12-15

The first version of PICdemo02. PICdemo02 continues PICdemo01 0.1.1
(https://github.com/unipicto/PICdemo01); the entries for 0.1.1 and earlier below are PICdemo01's.

### Changed
- Project name PICdemo02: titles, links, citation, the controller's USB name and its network host name (`picdemo02`); chip board files `pcb/picdemo02.*`, firmware image `firmware/picdemo02-controller.hex`, crates `picdemo02-control` and `picdemo02-board` at 0.2.0; the name on every board's silkscreen and title block. All four boards regenerated, the controller routed again.

### Added
- 3D assembly (`pcb/assembly.py`): the line card on four posts on the base plate, now 302 x 166 mm; envelope blocks for the module cage with a module, the Ethernet module and the USB-C shells, which have no model in KiCad's library; all in the clash check. The card's position is an arrangement; cables between the boards are not drawn.
- Pictures (`./build.sh images`): the three boards with the fibre connector and its ribbon; two new views, `images/stack_ports.png` and `images/stack_network.png`; hero, social preview and video on a dark teal sheet with scenes for the network port, the data path and the fibre connector. The pictures before this showed PICdemo01's boards.
- `SECURITY.md`: scope, supported versions and private reporting through GitHub.
- `link_sim.py`: drive swing table in `results/summary.md`; the driver requirement is 2.0 V single-ended (1.5 V is the bare minimum at the highest assumed Vpi).
- `connector_sim.py`: fit check of a standard 12-fibre ribbon ferrule on the fibre side.
- `docs/requirements.md`: planned rows for a network port, a 10 Gb/s data path and a standard optical connector.
- Firmware: commands carry their source. The network port only reads and stops until a jumper is fitted; with it, a network client that starts or sets anything must send a command every 10 s or everything switches off. Settings for the stand-in front end, chosen from the cooler limit the hardware is strapped to. No change for the serial ports.
- `twin.py --serve`: the firmware and the board models in real time behind a local TCP port, answering as the network port will.
- `tools/picdemo.py`: network addresses (`host:5025`), `hold`, a keep-alive during long sweep steps.
- Controller rev B: network port on a plug-in Ethernet module, NET WRITE jumper, 512 kB processor, cooler limit of 0.4 A that rises to 1.5 A only with the chip board on the cooler cable, LINE CARD and RADIO headers; status lights and debug headers at the west edge. Board firmware: TCP port 5025 with an address from DHCP or link-local, the `ip` command, settings taken from the cooler limit. The router is now run with its neck width at the board's minimum track width, wide nets kept wide up to the pin, a settings profile of its own and no usage statistics. The build now stops when the 3D assembly check fails; before, it reported success. Optical connector: the fibre side ends in a standard multi-fibre bulkhead adaptor on a bracket on the base plate, with a slack ribbon to the 12-fibre ferrule, a breakout cable and its leg numbers; modelled and interference-checked in `pcb/assembly.py`. Network watchdog: only the connection that set something keeps a session alive, and `picdemo.py hold` is now one interactive session; the earlier advice to run `hold` in a second window could not work, because the board serves one network client.
- Chip board rev C: fifth position on the cooler header, grounded, as the link that raises the controller's cooler limit.
- Line card, rev A, schematic (`linecard/circuit.py`): cage for a pluggable module, two-channel retimer, single-ended modulator driver, supplies from the controller's 12 V; off until the controller enables it.
- Line card board (`linecard/make_board.py`): 84 x 44 mm, four layers; the 10 Gb/s lines laid by rule with ground vias beside them, the rest routed; rule check with schematic comparison at zero. `standin/make_board.py`'s routing step is now a function both boards call.
- Firmware: the line card's enable as a controller output (last on, off with everything else) and the `link` command (module, retimer lock and eye, driver). The twin carries a model of the card's bus. Bus addresses and expander pins come from `linecard/bus.csv`.
- `docs/app_notes.md`: note 4 (lock and eye with no instruments) and note 5 (Ethernet traffic through the chip). Block diagram with the network port and the line card.
- `link_sim.py`: every limit checked at the 2.0 V the line card's driver can give; table from bit error ratio to lost frames.
- `controller/make_schematic.py` draws any board that has a `circuit.py` (`make_schematic.py linecard`); symbols missing from KiCad's library come from the board's own symbol file.
- Stand-in front end board, rev A (`standin/make_board.py`): a catalogue cooled transmitter and a receiver on the chip board's headers and jacks; rule check clean, never built.
- `standin/limits.py`, `docs/requirements.md` rows S1 to S9: a stand-in front end from catalogue parts and the limits that keep the controller inside their ratings.

### Removed
- `pcb/assembly.f3d` and `pcb/drawings/fusion_assembly.png`: the Autodesk Fusion archive and its view showed the rev A assembly. `pcb/assembly.step` and `pcb/assembly.FCStd` are the 3D files; `pcb/fusion_import.py` makes a Fusion archive from the STEP file.

## [0.1.1] - 2026-12-12

### Fixed
- Zenodo archiving: `.zenodo.json` gives Zenodo one licence for the record (it rejected the
  three-licence list in `CITATION.cff`, so v0.1.0 got no DOI). No design or result changed.

## [0.1.0] - 2026-12-12

Simulated design only: nothing has been fabricated or measured.

### Chip
- InP transceiver layout in Nazca with the demo PDK: two tunable DBR-laser transmitters
  (booster amplifier, Mach-Zehnder modulator, monitor photodiode) and a receiver with an
  amplifier before a four-channel demultiplexer (rev B). KLayout checks for shorts and
  waveguide crossings.

### Simulations
- RF feed: 2D field solution of the coplanar lines; 3D field solution (openEMS) of one
  board-to-carrier bond hop.
- Chip-to-fibre connector model; 10 Gb/s link model with eye diagrams, bit-error curves,
  link budget and a tolerance (Monte Carlo) run, checked against IEEE 802.3 Clause 52 limits.
- Finite-element checks: heat in chip, die and carrier; waveguide modes, bend loss and the
  facet mode mismatch (now in the link budget); junction capacitance of the modulator electrode.
- Circuit checks with ngspice: one current source and the cooler set-point.
- Digital twin: the firmware control logic in the loop with board and chip models.

### Boards
- Chip board rev B with a thin-film carrier and bond list (63 bonds); rule check at zero.
- Controller board rev A: generated 22-page schematic, on-board USB-C programmer and debugger,
  autorouted layout with rule and parity checks at zero, fabrication files. Not reviewed by a
  person.
- 3D assembly of both boards; parts lists with part numbers.

### Firmware
- Embassy (Rust) firmware for the controller's processor: current sources, cooler loop,
  readings, fault shut-off, serial commands. Tests run on a PC; never run on a board.

### Documents
- User guide, requirements with traceability, hardware notes, bring-up procedure,
  application notes; 3D chip view, board renders and a portrait video.
