# Application notes

Three ways to use the evaluation set. None has been run on hardware yet: the expected values are the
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
temperature will drift.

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
   ./build.sh controller        # tests again, then writes firmware/picdemo01-controller.hex
   probe-rs download --chip STM32G431CBTx --binary-format hex firmware/picdemo01-controller.hex
   ```
5. On the board, compare `read` and `status` over the same sequence with the twin's table.

The twin's board values are assumed (`demo_params.py` `TWIN`). Once a set has been measured, put the
measured values there and the twin becomes a model of that set.
