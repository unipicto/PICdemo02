# Application notes

Five ways to use the evaluation set. None has been run on hardware yet: the expected values are the
simulation's, on assumed device values (`results/summary.md`, `results/twin.txt`). Read the safety notice
in `docs/user_guide.md` first. Connector names are the board's silkscreen labels.

## Note 1: Laser power curve and wavelength tuning

**Goal:** threshold, slope and tuning range of transmitter 1, the first measurements on a new chip.

**Equipment:** the evaluation set; an optical power meter with a large-area detector (or the lensed fibre
into a power meter); for tuning, an optical spectrum analyser at 0.02 nm resolution or better.

1. `start` with all values at zero and wait for `Running` (the carrier settles at 25 °C).
2. Power curve with the monitor photodiode, logged by the script:
   ```
   python tools/picdemo.py COM5 li GAIN 0 100 2
   ```
   `li_GAIN.csv` holds every reading at each step. The script ends with the current at zero and the board
   stopped. Note the power meter reading at each step by hand, or extend `li()` with your meter.
3. Threshold: where the MON current starts to rise linearly. Expected 10 to 25 mA (assumed 15 mA).
   Slope before the fibre: 0.08 to 0.16 W/A (assumed 0.12 W/A). The twin gives MON 312 µA at 80 mA.
4. Booster: set `GAIN 80`, sweep `SOA` from 0 to 100 mA the same way. Below transparency the booster
   absorbs, so the output rises steeply over the first tens of mA.
5. Tuning: `GAIN 80`, `SOA 60`, then step `DBRr` from 0 to 50 mA in 2 mA steps, reading the peak
   wavelength on the spectrum analyser. Expect a staircase: smooth tuning with mode hops; about 6 nm in
   total (assumed). `PHASE` (0 to 20 mA) shifts the cavity mode between hops; `DBRf` moves the front grating
   with the rear to stay on one mode. The carrier temperature also tunes: about 0.1 nm per kelvin.
6. Repeat with the `b` channels for transmitter 2.

**Watch:** `ITEC` rises with every milliamp; if it reaches 1.5 A the cooler is at its limit and the
temperature will drift. On a warm base plate the driver's 3 V limit comes first: from a difference of about
22 K between the cooler's two sides the current stops below 1.5 A (1.42 A at 30 K, `results/thermal.txt`).

## Note 2: Bit error ratio over a fibre link

**Goal:** the transmitter and receiver working as a link at 10.3125 Gb/s, against the 802.3 reference
limits.

**Equipment:** pattern generator with a driver amplifier (2.5 V peak to peak into 50 ohm, PRBS 2^31-1);
error detector; two 50 ohm terminations; DC blocks; a variable optical attenuator; 40 km of standard
single-mode fibre (optional); an optical tap and power meter.

```
pattern generator -> driver -> DC block -> RF_in        RF_out -> 50 ohm
                                         chip transmitter -> fibre -> 40 km (optional) -> attenuator -> tap
                                                                                                       |
error detector <- DC block <- RX_P, RX_N <- chip receiver <------------------- fibre (receive port) <--+
```

1. Terminate `RF_out` in 50 ohm before any RF is applied: the modulator electrode is a through line.
2. Transmitter at `GAIN 80`, `SOA 60`; `RSOA 60` for the receive amplifier.
3. Bias: sweep `MZT1` from 0 to -8 V with no RF and log MON (`li` with `MZT1`, negative steps:
   `python tools/picdemo.py COM5 li MZT1 0 -8 -0.2`). Set the bias at the half-power point on the slope
   that gives the better eye after the fibre. On the other slope the same fibre costs about 6 dB
   (`README.md`, results table).
4. Never connect the transmitter straight into the receiver: a loop-back needs at least 5 dB of
   attenuation (overload -1 dBm, damage 4 dBm average).
5. Step the attenuator down until errors appear, then record the error ratio against the received
   average power at the tap. Convert to modulation amplitude with the measured extinction ratio:
   OMA = 2 x P_avg x (ER - 1) / (ER + 1), ER as a linear ratio.
6. Expected: sensitivity about -19 dBm OMA at 1e-12 (802.3 limit -14.1 dBm); with 40 km of fibre about
   the same or slightly better (pulse compression, see the README). Only PD1 is a fast lane; PD2 to PD4
   show DC power on `read`, which helps align the receive fibre.

## Note 3: Try a firmware change in the digital twin before flashing it

**Goal:** change the control code (a new limit, a different ramp, loop gains) and see what it does to the
start-up and the fault response before it runs on a board.

1. Edit `firmware/src/lib.rs`, for example the cooler loop gains `kp_256`, `ki_256` in `BOARD`.
2. `cargo test` in `firmware/`: the 22 tests must still pass. They encode the safety order (nothing before
   `start`, no current before the temperature holds, every fault switches everything off).
3. `python twin.py`: the same code runs against the board and chip models through a scripted session
   (start-up from 30 °C, running, a thermistor fault, `clear`). Compare `results/twin.txt` and
   `results/twin.png` with the committed versions (`git diff results/twin.txt`): time to `Running`,
   temperature band, cooler current.
4. Only then build and flash:
   ```
   ./build.sh controller        # tests again, then writes firmware/picdemo02-controller.hex
   probe-rs download --chip STM32G474CETx --binary-format hex firmware/picdemo02-controller.hex
   ```
5. On the board, compare `read` and `status` over the same sequence with the twin's table.

The twin's board values are assumed (`demo_params.py` `TWIN`). Once a set has been measured, put the
measured values there and the twin becomes a model of that set.

## Note 4: Lock and eye of the 10 Gb/s path with no instruments

**Goal:** see that data passes through the chip at 10.3125 Gb/s without a pattern generator, a driver
amplifier or an error detector. The line card (`linecard/`) replaces all three for this purpose; it does not
count errors.

**Equipment:** line card on the controller's LINE CARD header (8-way ribbon cable); three coaxial cables; a
50 ohm termination; a 10 Gb/s pluggable module in the cage and something that sends it 10 Gb/s Ethernet (a
switch port or a PC's port: an idle Ethernet port sends continuously, which is all the retimer needs); an
optical attenuator.

```
Ethernet port <-> module in the cage -> retimer A -> driver -> TX jack -> RF_in        RF_out -> 50 ohm
                                                                 chip transmitter -> attenuator (5 dB or more)
                                                                                                  |
                  module in the cage <- retimer B <- RX_P, RX_N jacks <- chip receiver <----------+
```

1. Cables as drawn. Terminate `RF_out` before anything else: the modulator electrode is a through line.
2. `link` before `start`. Expect `module: in`, `light yes` and `to chip: lock` once the partner sends, and
   `driver off`. `no line card`: the ribbon cable or the 12 V.
3. Set the values of note 2 (steps 2 and 3), the bias `MZT1` included, then `start`. The card switches on by
   itself once the controller is `Running` and every value has arrived: `driver waiting`, then `driver on`
   within about a second. `driver no answer`: the card's 2.5 V or its driver.
4. Loop the light: chip transmitter, attenuator, chip receive port (never without the attenuator: note 2,
   step 4). `from chip: lock` with an eye width and height means the retimer recovers the data that went
   through modulator, fibre, photodiode and amplifier. The partner's port, which now receives its own data
   back, should show its link as up.
5. Move the bias or the attenuator and watch the eye numbers: `python tools/picdemo.py COM5 hold`, then
   `link` as often as wanted. Over the network port the same works from another computer.
6. What the numbers are: the eye the retimer sees at its own input after its equaliser, width as a share of
   the 97 ps bit, height in mV. A wide eye is a good sign and a closing one an early warning. It is not an
   error ratio: for that use note 5 (frame counters) or note 2 (error detector).
7. Lock and an open eye in both directions, but the partner's port stays down: the data comes back inverted.
   The retimer does not mind; 10 Gb/s Ethernet does. The modulator inverts on one of its two bias slopes and
   the sign of the receiver's amplifier is not known, so this is found here, on the bench. Swap the `RX_P` and
   `RX_N` cables at the line card and look again.

No expected values: the eye depends on the real chip and cables. The simulation's eye
(`results/summary.md`) is at the photodiode, before the amplifier and the retimer.

Without a chip: put the stand-in board (`standin/`) in place of the chip board and follow the same steps with
its catalogue transmitter and receiver. An electrical loop with no front end at all is not possible through the
firmware: the driver is enabled only in `Running`, which needs a thermistor and a cooler on the cable. If the
TX jack is looped to a receive jack on the bench, put 10 dB between them: the retimer's input takes at most
1.6 V.

## Note 5: Ethernet traffic through the chip

**Goal:** real frames through the optical path, with a count of the ones lost.

**Equipment:** as note 4, with computers that can send and count: two with 10 Gb/s ports, or one port and a
switch. The line rate is fixed at 10 Gb/s Ethernet (10.3125 GBd); a 1 Gb/s port will not work.

**Which partner works.** Only PD1 is a fast lane, and it sits behind the wavelength demultiplexer: it sees one
channel of four.

| Far end | Works | Why |
|---|---|---|
| A second PICdemo02 set | yes | the two transmitters are tuned to each other's PD1 channel (note 1) |
| A fixed-channel (DWDM) module on PD1's channel | yes | its wavelength is known and stays |
| A standard 1550 nm module | not reliably | it may transmit anywhere from 1530 to 1565 nm and miss the channel |
| A standard 1550 nm module, with the stand-in board in place of the chip | yes | the catalogue receiver takes 1260 to 1565 nm |

```
computer A <-> module, line card A <-> chip A  ==== fibre, attenuator ====  chip B <-> line card B, module <-> computer B
```

1. Bring each end up as in note 4 until `link` shows lock in both directions and `driver on`.
2. Attenuate so that the receiver gets less than -1 dBm on average (overload; damage at 4 dBm). Start with
   10 dB in front of each chip receiver. A module launches up to about +2 dBm, the chip about +1 dBm in the
   simulation.
3. Give the two computers addresses on one network and send traffic, for example with `iperf3`. The frames
   pass module, retimer, driver, modulator, fibre, photodiode, amplifier, retimer and module; nothing in the
   set looks at them.
4. Count: each computer's interface statistics show received frames and frames with a bad checksum. Lost
   frames against the error ratio are in `results/summary.md` (drive swing section): at full load an error
   ratio of 1e-12 costs about 37 frames an hour, 1e-10 about 3 700.
5. Step the attenuation up and note where frames begin to fail, with `link` (eye, module power) and `read`
   (photodiode currents) alongside. The controller's network port carries these commands while the data flows:
   no command passes through the data path and no frame through the controller.

If one direction locks with an open eye and still carries no frames, it is inverted (note 4, step 7). Between
two sets, swap `RX_P` and `RX_N` at the card that receives that direction. Toward a module there is no cable
to swap for what the chip transmits: use the other bias slope (note 2, step 3; over 40 km of fibre it costs
about 6 dB). The retimer and the driver each have a polarity bit, but the firmware has no command for them.

Limits of this note: a frame count resolves error ratios down to about 1e-12 in an hour of full load (37 lost frames); below
that, note 2's error detector is the tool. Nothing here has been run.
