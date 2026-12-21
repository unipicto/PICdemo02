# User guide: quick start and command reference

For the evaluation set: the chip board with the chip mounted and bonded, and the controller board plugged
on top. Nothing here has been run on hardware yet (see `docs/bringup.md`, which comes first on a new set).

**Evaluation board notice.** This is a demonstrator for engineering evaluation, not a product. It has no
EMC or safety conformity assessment and comes with no warranty (`LICENSES.md`).
**Laser:** the chip emits invisible infrared light near 1550 nm, simulated at up to about 18 mW before the
facet, and has not been classified. Keep the fibre connected or the facet covered whenever a laser current
is on; never look into the facet or a fibre end. **Static:** the chip and the amplifier die are damaged by
static discharge; use a grounded wrist strap.

## Quick start

1. Plug the 12 V supply (3 A, 5.5 x 2.1 mm plug; the board wires the centre pin as positive, confirm against the jack you fit) into the controller. The probe runs from
   the board, so the supply must be on before USB works.
2. Connect a USB-C cable from the PC to the port marked **DEBUG**. The blue LED lights.
   A new set: load the probe firmware first (`docs/bringup.md` step B7).
3. Open a serial terminal on the port that appears (115 200 baud, 8N1). Switch on local echo: the board
   does not echo. End lines with Enter (CR, LF or both).
4. Type `status`. Reply: `Off`.
5. Set what you need, for example the first transmitter:
   ```
   set GAIN 80
   set SOA 60
   set MZT1 -3.5
   ```
   Each reply is `ok`. Nothing changes yet: set values take effect only while running.
6. `start`. The cooler brings the carrier to 25 °C (`status` says `Cooling`). Once it has held within
   about ±0.1 K for 2 s, the quiet rails switch on and the currents ramp up (full scale in about 1 s).
   `status` says `Running`; the green LED lights.
7. `read` gives one line with the photodiode currents, the thermistor, the bias read-backs and the cooler
   current. `MON` is the first transmitter's monitor photodiode.
8. `stop` switches everything off and keeps the set values; `start` brings them back.

The board's own port **TARGET** is a second serial port with the same commands. It cannot flash the
board. For scripted measurements use `tools/picdemo.py` (Python, see below).

## Commands

One command per line, lower case. Replies are one line.

| Command | What it does | Reply |
|---|---|---|
| `status` | Reports the state | `Off`, `Cooling`, `Running`, or `Fault(<cause>)` |
| `start` | From `Off`: cooler on, then rails and currents once the temperature holds | `ok`, or `refused: cooler limit not recognised` (the cooler limit the board is strapped to is neither 0.4 A nor 1.5 A: check the cooler cable) |
| `stop` | Everything off; set values kept. A fault stays latched | `ok` |
| `clear` | Leaves a fault for `Off` and sets every value back to zero: set them again on purpose | `ok` |
| `set <name> <value>` | Sets a current (mA) or a bias (V, negative). Takes effect while running, at the ramp rate | `ok`, or `refused: unknown channel`, `refused: above full scale`, `refused: wrong sign` |
| `read` | All read-out inputs and the cooler current; values at most 10 ms old | see below |
| `link` | Controller rev B: the line card's module, retimer and driver | see below |
| `ip` | Controller rev B: the network port's address | `<address> port 5025`, or `no address yet: no module or no cable` |
| anything else | | `?` |

On the network port, `start`, `clear` and `set` answer `refused: the network port is read-only without the NET jumper`
until that jumper is fitted (see Network port below).

### Channels for `set`

From `controller/channels.csv`, which the firmware is built from. Suffix `b`: the second transmitter.

| Name | Drives | Unit | Range |
|---|---|---|---|
| `GAIN`, `GAINb` | laser gain section | mA | 0 to 150 |
| `SOA`, `SOAb` | booster amplifier | mA | 0 to 150 |
| `DBRf`, `DBRfb` | front grating (wavelength) | mA | 0 to 50 |
| `DBRr`, `DBRrb` | rear grating (wavelength) | mA | 0 to 50 |
| `PHASE`, `PHASEb` | phase section (fine tuning) | mA | 0 to 20 |
| `RSOA` | receive amplifier on the chip | mA | 0 to 150 |
| `MZT1`, `MZT1b` | modulator DC bias | V | 0 to -8.1 |

Independently of the firmware, each current source is limited by its circuit to 135 % of its full scale.

### `read`

```
MON 1.000 mA, MONb 0.000 mA, PD2 0.000 mA, PD3 0.000 mA, PD4 0.000 mA, NTC 1.250 V, MZT2 -4.000 V, MZT2b -4.000 V, ITEC 0.050 A
```

| Field | Meaning |
|---|---|
| `MON`, `MONb` | monitor photodiode current of transmitter 1 and 2, mA |
| `PD2`, `PD3`, `PD4` | receiver photodiodes 2 to 4, read at DC, mA. PD1 is the fast lane: it feeds the amplifier die and the RF outputs, not the read-out |
| `NTC` | thermistor node: 1.25 V at 25 °C, lower is hotter (10 kΩ thermistor, B about 3950) |
| `MZT2`, `MZT2b` | modulator bias read-back, V; reads about 1 % low (input divider, not corrected) |
| `ITEC` | cooler current, A; positive out of TEC+ |

### `link`

Controller rev B with the line card (`linecard/`) on the LINE CARD header. One line, read from the card's bus
at most 0.2 s ago:

```
module: in, light yes, fault no, 35.0 C, tx 0.500 mW, rx 0.250 mW; to chip: lock, eye 0.62 UI 250 mV; from chip: lock, eye 0.62 UI 250 mV; driver on
```

| Field | Meaning |
|---|---|
| `module: in` / `none` | a pluggable module is in the cage |
| `light yes` / `no` | the module receives light from its fibre |
| `fault` | the module reports a transmitter fault |
| `35.0 C, tx, rx` | the module's own temperature, transmitted and received optical power. `no diagnostics`: the module does not offer them in calibrated units |
| `to chip` | data from the module toward the modulator: the retimer is locked to it, and the eye it sees, as a share of the bit period (UI) and in mV. `no lock`: no data, or not at 10.3125 Gb/s |
| `from chip` | the same for data from the chip's receiver toward the module |
| `driver` | `off`: the controller does not enable the card. `waiting`: its supply is rising. `on`: set up, checked and released. `no answer`: enabled for 2 s and still not set up |

Other answers: `no line card` (nothing answers on the header), `retimer: no answer`.

The card switches on by itself, last of all: in `Running`, once every set value has been reached. The modulator's
bias is one of them, and the card waits for it: while `MZT1` is zero the card stays off. Set `MZT1` before or
after `start`; the card comes on when the bias has arrived, and then stays on through a sweep, through zero too. `stop` or any fault takes the card's enable away with everything else. A locked eye is not an error
count: for the error ratio use the partner equipment's frame counters or an error detector
([application note 4](app_notes.md)).

### Faults

A fault switches every output off at once and latches. The red LED lights. Find the cause, then `clear`
and set the values again.

| Status | Cause | Check |
|---|---|---|
| `Fault(Thermistor)` | thermistor reading below 0.1 V or above 2.45 V: shorted or open | cooler cable to J13, thermistor bond |
| `Fault(TooHot)` | thermistor node below 0.76 V, about 45 °C | cooler polarity, heat sinking of the base plate |
| `Fault(Supply)` | 12 V input outside 10.8 to 13.2 V | the supply and its cable |
| `Fault(HostSilent)` | a network client started or set something and then sent nothing for 10 s; or no command for longer than the host watchdog time | network: keep the client talking (`picdemo.py <host>:5025 hold`). The host watchdog for the serial ports is off in the released firmware (`watchdog_ms: 0` in `firmware/src/lib.rs`) and can only be changed by rebuilding |
| `Off` without a `stop`, set values gone | the processor restarted: its watchdog reset it after a halt or a hang of more than 0.5 s, or the supply dipped | set the values and `start` again; if it happens twice, note what was running |

## Board facts

| | |
|---|---|
| Supply | 12 V ±10 % (outside: `Fault(Supply)`), up to 3 A; 5.5 x 2.1 mm barrel jack |
| USB | DEBUG: debug probe and serial port. TARGET: serial port. Both USB 2.0, USB-C. The USB identity is a development test ID (1209:0001) |
| LEDs | blue: probe running. Green: `Running`. Red: a fault is latched |
| Buttons | BOOTSEL and PROBE RESET: only to load the probe firmware |
| Headers | SWD (5-pin, 1.27 mm): external debug probe. UART (3-pin, 2.54 mm): the controller's serial lines. Cable header (2x5, 2.54 mm): cooler, thermistor and the cooler-limit link, to J13 on the chip board. NET WRITE (2-pin): fit a jumper to let network clients set values. LINE CARD (2x4): 12 V, a two-wire bus and two signals for the data-path card. RADIO (6-pin, not fitted) |
| Carrier temperature | 25 °C target, ±0.1 K window, fault at about 45 °C |
| Network | Ethernet, 10/100 Mbit/s, on a plug-in module at the west edge (jack outwards, as marked); address from DHCP or link-local, TCP port 5025, one client |
| Cooler | up to 1.5 A with the chip board on the five-wire cooler cable; 0.4 A with a four-wire cable, no cable or the stand-in front end |
| Firmware | `firmware/picdemo02-controller.hex`; flash with `probe-rs download --chip STM32G474CETx --binary-format hex firmware/picdemo02-controller.hex` |

Not given yet, because nothing has been measured: power consumption, warm-up time, optical output power,
wavelength. `results/summary.md` holds the simulated values.

## Scripted measurements

`tools/picdemo.py` speaks the commands above from Python:

```
python tools/picdemo.py COM5 status
python tools/picdemo.py COM5 li GAIN 0 120 5      # laser power curve: steps GAIN, logs MON, writes li_GAIN.csv
```

A sweep that stops part-way, on a fault or on Ctrl-C, still writes the rows it has read. See the file's header for
its use as a library.

## Network port

Controller rev B has an Ethernet port: TCP port 5025, one client at a time, the same commands. The board asks
the network for an address (DHCP) under the name `picdemo02`. On a cable straight to a PC, where nobody
answers, it gives itself a link-local address (169.254.x.y) after 10 s, as the PC does. `ip` on a serial port
shows the address. The digital
twin offers the same port, so scripts can be written before the board exists:

```
python twin.py --serve                            # the firmware and the board models, in real time, on localhost:5025
python tools/picdemo.py localhost:5025 status
python twin.py --serve --jumper                   # as a board with its NET jumper fitted
python tools/picdemo.py localhost:5025 li GAIN 0 120 5
```

- **Without the NET jumper** a network client can use `status`, `read`, `link` and `stop` only. Anyone on the network
  can watch, and can switch off, but cannot switch a laser on.
- **With the jumper** every command works. A client that starts or sets anything must then send a command at
  least every 10 s, on the same connection. If it goes away, the board switches everything off with
  `Fault(HostSilent)`; another connection that only reads does not prevent that, one that sets something
  takes the session over. Sweeps keep talking by themselves. For manual work run
  `python tools/picdemo.py <host>:5025 hold`: it keeps one connection open, takes your commands line by
  line and keeps the session alive between them. A mistyped or refused command is reported and the session
  goes on. The board serves one network client at a time, so while
  `hold` runs, no other network program gets through; the serial ports still do.
- The serial ports keep working as before and are never restricted. A `stop` from any port ends a network session.
- There is no password and no encryption. Use the port on a bench network only; see `SECURITY.md`.
