//! Control logic of the PICdemo01 controller board.
//!
//! Everything that decides what the hardware may do is here and runs on a PC under `cargo test`:
//! the order things switch on, the limits, and what happens on a fault. The part that talks to the
//! pins (SPI, ADC, USB serial) only copies [`Outputs`] to the hardware and fills [`Inputs`].
//!
//! Order: reset -> everything off -> `start` -> cooler on at zero current -> temperature held inside
//! the window for `settle_ms` -> quiet rails on -> currents ramp to their set values.
//! Any fault: all converter outputs to zero, quiet rails off, cooler off, until `clear`.
//!
//! Commands from the network port may only read and stop until a jumper on the board is fitted. With it, a
//! network client that starts or sets anything must keep talking, or everything goes off.
#![cfg_attr(not(test), no_std)]

pub struct Channel {
    pub name: &'static str,
    /// Output of the set-point converters, 0 to 15 (four parts of four).
    pub index: usize,
    /// Value at full converter code (mA or V).
    pub full_scale: f32,
    /// mA or V at the load per volt at the converter output.
    pub per_volt: f32,
}
include!(concat!(env!("OUT_DIR"), "/channels.rs"));

/// The converters' full scale. It is set by two pin straps on the board (reference / 2, gain 2).
pub const DAC_FULL_SCALE_V: f32 = 2.5;
/// Register writes sent to each set-point converter after reset: none. In particular the GAIN register
/// (0x04) is never written, so firmware cannot double the full scale.
pub const DAC_INIT: &[(u8, u16)] = &[];
pub const DAC_GAIN_REGISTER: u8 = 0x04;
/// 24-bit write frame for one output of a four-channel converter. Unverified on hardware: check the
/// register address (0x08 + output) against the converter's data sheet at bring-up.
pub fn dac_frame(output: u8, code: u16) -> [u8; 3] {
    [0x08 + (output & 3), (code >> 8) as u8, code as u8]
}

/// Cooler set-point pin: 12-bit, 3.3 V. The driver gives no current at 1.5 V on its control input, and the
/// mixing resistors put that pin at 1.5 V when this output is at 1.5 V or floating.
pub const TEC_CENTRE: u16 = (1.5 / 3.3 * 4095.0) as u16;
pub const TEC_MAX_STEP: i32 = 1024;

#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Fault {
    /// Thermistor reading outside the range a connected thermistor can give.
    Thermistor,
    TooHot,
    /// 12 V input outside 10.8 to 13.2 V.
    Supply,
    /// No command from the host for longer than `watchdog_ms`, or none from the network client that started
    /// or set something for longer than `net_watchdog_ms`.
    HostSilent,
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub enum State {
    Off,
    /// Cooler running, lasers off, waiting for the temperature to hold.
    Cooling,
    Running,
    Fault(Fault),
}

/// Where a command line came from: the board's own serial ports, or the network port.
#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Source {
    Local,
    Network,
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Refused {
    UnknownChannel,
    AboveFullScale,
    WrongSign,
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Outputs {
    pub dac: [u16; 16],
    /// Enable of the three quiet 5 V rails that feed the current sources.
    pub en_vq: bool,
    pub tec_on: bool,
    pub tec_set: u16,
}

impl Outputs {
    pub const OFF: Outputs = Outputs { dac: [0; 16], en_vq: false, tec_on: false, tec_set: TEC_CENTRE };
}

#[derive(Clone, Copy, Debug)]
pub struct Inputs {
    /// Thermistor node, converter code. A 10 k thermistor to ground from 2.5 V through 10 k: a lower code is hotter.
    pub ntc: u16,
    pub supply_mv: u16,
    /// A valid command arrived since the last tick.
    pub host_spoke: bool,
    /// The network-write jumper is fitted: network clients may start, set and clear.
    pub net_write: bool,
}

#[derive(Clone, Copy, Debug)]
pub struct Config {
    pub ntc_target: u16,
    /// Half width of the "temperature is held" window, in converter codes.
    pub ntc_window: u16,
    /// Below this code the chip is too hot.
    pub ntc_hot: u16,
    /// Outside these codes the thermistor is shorted or open.
    pub ntc_short: u16,
    pub ntc_open: u16,
    pub settle_ms: u32,
    /// Largest change of a converter code per millisecond.
    pub slew_per_ms: u16,
    /// 0 switches the host watchdog off.
    pub watchdog_ms: u32,
    /// A network client that has started or set anything must send a command at least this often.
    pub net_watchdog_ms: u32,
    /// Cooler loop: set-point counts per code of error, and per code-second, both times 1/256.
    pub kp_256: i32,
    pub ki_256: i32,
}

// Read-out converter at its reset range, +/-2.5 x 4.096 V: code 32768 is 0 V, one code is 0.3125 mV.
// The thermistor node is 2.5 V across 10 k fixed and the 10 k thermistor, so 25 degC reads 1.25 V.
// Estimates for a thermistor with B about 3950 (about 88 codes per kelvin near 25 degC): check at bring-up.
/// Read-out converter code for a voltage.
pub const fn adc_code(v: f32) -> u16 {
    (32768.0 + v / 0.0003125) as u16
}
/// The settings the board runs with (and the digital twin).
pub const BOARD: Config = Config {
    ntc_target: adc_code(1.25), // 25 degC
    ntc_window: 10,          // about +/-0.1 K
    ntc_hot: adc_code(0.76),    // about 45 degC
    ntc_short: adc_code(0.1),
    ntc_open: adc_code(2.45),
    settle_ms: 2_000,
    slew_per_ms: 65, // full scale in about 1 s
    watchdog_ms: 0,  // off: a host that wants it must be in the loop all the time
    net_watchdog_ms: 10_000,
    kp_256: 512,     // cooler loop gains: not tuned on hardware
    ki_256: 256,
};

/// Settings for the stand-in front end (catalogue transmitter and receiver in place of the chip): 12 k in series
/// with a B 3900 thermistor, so a shorted thermistor reads 1.36 V and an open one 2.5 V. The two temperature codes
/// are checked against `standin/limits.py`.
pub const STANDIN: Config = Config {
    ntc_target: 37_737, // 45 degC, 19 codes per kelvin
    ntc_window: 6,      // about +/-0.3 K
    ntc_hot: 37_571,    // 55 degC
    ntc_short: adc_code(1.40),
    kp_256: 2048, // four times the chip's, for a quarter of the codes per kelvin: not tuned on hardware
    ki_256: 1024,
    ..BOARD
};

/// The settings that fit the cooler limit the hardware is strapped to, from the limit node in mV: about 750 mV
/// with a chip board on the cooler cable (1.5 A), about 200 mV without (0.4 A). Any other reading: none.
pub fn profile(limit_mv: u16) -> Option<Config> {
    match limit_mv {
        150..=250 => Some(STANDIN),
        650..=850 => Some(BOARD),
        _ => None,
    }
}

pub struct Controller {
    pub cfg: Config,
    /// False while the cooler limit could not be recognised: `start` is refused.
    ready: bool,
    net_write: bool,
    /// A network client started or set something: it has to keep talking.
    net_armed: bool,
    net_fed: bool,
    net_silent_ms: u32,
    state: State,
    target: [u16; 16],
    out: Outputs,
    held_ms: u32,
    silent_ms: u32,
    integral: i32,
}

fn code(ch: &Channel, value: f32) -> Result<u16, Refused> {
    if value != 0.0 && (value < 0.0) != (ch.full_scale < 0.0) {
        return Err(Refused::WrongSign);
    }
    let fraction = value / ch.per_volt / DAC_FULL_SCALE_V;
    if fraction > 1.0 {
        return Err(Refused::AboveFullScale);
    }
    Ok((fraction * 65535.0) as u16)
}

impl Controller {
    pub const fn new(cfg: Config) -> Self {
        Controller { cfg, ready: true, net_write: false, net_armed: false, net_fed: false, net_silent_ms: 0, state: State::Off, target: [0; 16], out: Outputs::OFF, held_ms: 0, silent_ms: 0, integral: 0 }
    }

    pub fn state(&self) -> State {
        self.state
    }

    pub fn outputs(&self) -> &Outputs {
        &self.out
    }

    /// Set a current (mA) or a bias (V, negative) by its pad name. Takes effect once running, at the slew rate.
    pub fn set(&mut self, name: &str, value: f32) -> Result<(), Refused> {
        let ch = SOURCES.iter().chain(BIAS).find(|c| c.name == name).ok_or(Refused::UnknownChannel)?;
        self.target[ch.index] = code(ch, value)?;
        Ok(())
    }

    /// Take the settings for the hardware found (see [`profile`]). Only while off; with none, `start` is refused.
    pub fn configure(&mut self, cfg: Option<Config>) {
        if self.state == State::Off {
            self.ready = cfg.is_some();
            self.cfg = cfg.unwrap_or(self.cfg);
        }
    }

    pub fn start(&mut self) {
        if self.state == State::Off && self.ready {
            self.state = State::Cooling;
        }
    }

    /// Everything off, set values kept.
    pub fn stop(&mut self) {
        if !matches!(self.state, State::Fault(_)) {
            self.state = State::Off;
        }
        self.shut();
    }

    /// Leave a fault. Set values are cleared: the operator sets them again on purpose.
    pub fn clear(&mut self) {
        if matches!(self.state, State::Fault(_)) {
            self.state = State::Off;
            self.target = [0; 16];
        }
    }

    fn shut(&mut self) {
        self.out = Outputs::OFF;
        self.net_armed = false;
        self.held_ms = 0;
        self.integral = 0;
    }

    fn check(&self, inp: &Inputs) -> Option<Fault> {
        if inp.ntc < self.cfg.ntc_short || inp.ntc > self.cfg.ntc_open {
            Some(Fault::Thermistor)
        } else if inp.ntc < self.cfg.ntc_hot {
            Some(Fault::TooHot)
        } else if inp.supply_mv < 10_800 || inp.supply_mv > 13_200 {
            Some(Fault::Supply)
        } else if (self.cfg.watchdog_ms != 0 && self.silent_ms > self.cfg.watchdog_ms) || (self.net_armed && self.net_silent_ms > self.cfg.net_watchdog_ms) {
            Some(Fault::HostSilent)
        } else {
            None
        }
    }

    /// A new network connection. Until it sets something itself, its commands do not keep an armed session alive:
    /// a client that only watches must not hold the outputs on after the one that set them has gone.
    pub fn net_opened(&mut self) {
        self.net_fed = false;
    }

    /// Carries out a command and gives its one-line reply (`read` is answered by the caller, which has the readings).
    pub fn reply(&mut self, cmd: Command, source: Source) -> &'static str {
        let network = source == Source::Network;
        if network {
            let sets = matches!(cmd, Command::Start | Command::Clear | Command::Set(..));
            if !self.net_write && sets {
                return "refused: the network port is read-only without the NET jumper";
            }
            self.net_fed |= sets;
            if self.net_fed {
                self.net_silent_ms = 0;
            }
        }
        match cmd {
            Command::Start if !self.ready => return "refused: cooler limit not recognised",
            Command::Start => {
                if self.state == State::Off {
                    self.net_armed = network;
                }
                self.start()
            }
            Command::Stop => self.stop(),
            Command::Clear => self.clear(),
            Command::Read => {}
            Command::Set(name, value) => match self.set(name, value) {
                Ok(()) => self.net_armed |= network && matches!(self.state, State::Cooling | State::Running),
                Err(Refused::UnknownChannel) => return "refused: unknown channel",
                Err(Refused::AboveFullScale) => return "refused: above full scale",
                Err(Refused::WrongSign) => return "refused: wrong sign",
            },
            Command::Status => {
                return match self.state() {
                    State::Off => "Off",
                    State::Cooling => "Cooling",
                    State::Running => "Running",
                    State::Fault(Fault::Thermistor) => "Fault(Thermistor)",
                    State::Fault(Fault::TooHot) => "Fault(TooHot)",
                    State::Fault(Fault::Supply) => "Fault(Supply)",
                    State::Fault(Fault::HostSilent) => "Fault(HostSilent)",
                }
            }
        }
        "ok"
    }

    /// Call at a fixed rate with fresh readings; copy the result to the hardware.
    pub fn tick(&mut self, inp: &Inputs, dt_ms: u32) -> &Outputs {
        self.silent_ms = if inp.host_spoke { 0 } else { self.silent_ms.saturating_add(dt_ms) };
        self.net_silent_ms = self.net_silent_ms.saturating_add(dt_ms);
        self.net_write = inp.net_write;
        if self.state == State::Off || matches!(self.state, State::Fault(_)) {
            self.shut();
            return &self.out;
        }
        if let Some(fault) = self.check(inp) {
            self.state = State::Fault(fault);
            self.shut();
            return &self.out;
        }
        // cooler: the first tick only switches the driver on, with the set-point still at zero current
        if !self.out.tec_on {
            self.out.tec_on = true;
        } else {
            let err = self.cfg.ntc_target as i32 - inp.ntc as i32; // positive: too hot, cool
            self.integral = (self.integral + err * self.cfg.ki_256 * dt_ms as i32 / 1000).clamp(-TEC_MAX_STEP * 256, TEC_MAX_STEP * 256);
            let step = ((err * self.cfg.kp_256 + self.integral) / 256).clamp(-TEC_MAX_STEP, TEC_MAX_STEP);
            self.out.tec_set = (TEC_CENTRE as i32 + step) as u16;
        }
        let held = (inp.ntc as i32 - self.cfg.ntc_target as i32).unsigned_abs() <= self.cfg.ntc_window as u32;
        self.held_ms = if held { self.held_ms.saturating_add(dt_ms) } else { 0 };
        match self.state {
            State::Cooling if self.held_ms >= self.cfg.settle_ms => {
                self.state = State::Running;
                self.out.en_vq = true; // rails first; the currents start from zero on the next tick
            }
            State::Running => {
                let step = (self.cfg.slew_per_ms as u32 * dt_ms).min(65535) as u16;
                for (now, want) in self.out.dac.iter_mut().zip(self.target) {
                    *now = if *now < want { now.saturating_add(step).min(want) } else { now.saturating_sub(step).max(want) };
                }
            }
            _ => {}
        }
        &self.out
    }
}

#[derive(Debug, PartialEq)]
pub enum Command<'a> {
    Start,
    Stop,
    Clear,
    Status,
    /// All read-out inputs and the cooler current, in physical units.
    Read,
    Set(&'a str, f32),
}

/// One text line from the host: `start`, `stop`, `clear`, `status`, `set GAIN 80` (mA), `set MZT1 -3.5` (V).
pub fn parse(line: &str) -> Option<Command<'_>> {
    let mut words = line.split_ascii_whitespace();
    let command = match (words.next()?, words.next(), words.next()) {
        ("start", None, _) => Command::Start,
        ("stop", None, _) => Command::Stop,
        ("clear", None, _) => Command::Clear,
        ("status", None, _) => Command::Status,
        ("read", None, _) => Command::Read,
        ("set", Some(name), Some(value)) => Command::Set(name, value.parse().ok().filter(|v: &f32| v.is_finite())?),
        _ => return None,
    };
    if words.next().is_some() { None } else { Some(command) }
}

/// Read-out converter at its reset range, +/-2.5 x 4.096 V: code 32768 is 0 V.
pub fn adc_volts(code: u16) -> f32 {
    (code as f32 - 32768.0) * 0.0003125
}

/// One line for `read`: photodiode currents in mA (amplifier output = -2.5 V - I x 1 kohm), the thermistor
/// node and the bias read-backs in V, and the cooler current in A from the driver's ITEC pin
/// (1.5 V + 8 x 50 mohm x I; positive is current out of TEC+).
pub fn write_readings(w: &mut impl core::fmt::Write, codes: &[u16; 8], itec_volts: f32) -> core::fmt::Result {
    for (name, code) in READ.iter().zip(codes) {
        let v = adc_volts(*code);
        if *name == "NTC" || name.starts_with("MZT") {
            write!(w, "{name} {v:.3} V, ")?;
        } else {
            write!(w, "{name} {:.3} mA, ", -2.5 - v)?;
        }
    }
    write!(w, "ITEC {:.3} A", (itec_volts - 1.5) / 0.4)
}

#[cfg(test)]
mod tests {
    use super::*;

    const CFG: Config = Config { ntc_target: 40_000, ntc_window: 50, ntc_hot: 36_000, ntc_short: 33_500, ntc_open: 40_700,
                                 settle_ms: 2_000, slew_per_ms: 20, watchdog_ms: 0, net_watchdog_ms: 10_000, kp_256: 512, ki_256: 256 };
    const GOOD: Inputs = Inputs { ntc: 40_000, supply_mv: 12_000, host_spoke: false, net_write: false };

    fn running() -> Controller {
        let mut c = Controller::new(CFG);
        c.start();
        for _ in 0..300 {
            c.tick(&GOOD, 10);
        }
        assert_eq!(c.state(), State::Running);
        c
    }

    const JUMPER: Inputs = Inputs { net_write: true, ..GOOD };

    #[test]
    fn the_network_port_only_reads_and_stops_without_the_jumper() {
        let mut c = running();
        for line in ["start", "clear", "set GAIN 10"] {
            assert!(c.reply(parse(line).unwrap(), Source::Network).starts_with("refused"), "{line}");
        }
        assert_eq!(c.reply(Command::Status, Source::Network), "Running");
        assert_eq!(c.reply(Command::Read, Source::Network), "ok");
        assert_eq!(c.reply(Command::Stop, Source::Network), "ok");
        assert_eq!(c.state(), State::Off);
        c.tick(&JUMPER, 10);
        assert_eq!(c.reply(Command::Set("GAIN", 10.0), Source::Network), "ok");
        assert_eq!(c.reply(Command::Start, Source::Network), "ok");
        assert_eq!(c.state(), State::Cooling);
    }

    #[test]
    fn a_network_session_must_keep_talking_whatever_the_local_ports_do() {
        let mut c = Controller::new(CFG);
        for _ in 0..6_000 {
            c.tick(&JUMPER, 10); // a minute of silence before anybody connects
        }
        c.reply(Command::Start, Source::Network);
        let local = Inputs { host_spoke: true, ..JUMPER }; // somebody polls `read` on the USB port all the time
        for k in 0..900 {
            c.tick(&local, 10);
            if k % 100 == 0 {
                c.reply(Command::Status, Source::Network);
            }
        }
        assert_eq!(c.state(), State::Running);
        for _ in 0..1_002 {
            c.tick(&local, 10);
        }
        assert_eq!(c.state(), State::Fault(Fault::HostSilent));
        assert_eq!(*c.outputs(), Outputs::OFF);
    }

    #[test]
    fn a_later_connection_keeps_the_session_alive_only_once_it_sets_something() {
        for takes_over in [false, true] {
            let mut c = Controller::new(CFG);
            c.tick(&JUMPER, 10);
            c.reply(Command::Start, Source::Network);
            c.net_opened(); // the client that started has gone; another connects and polls
            if takes_over {
                c.reply(Command::Set("GAIN", 10.0), Source::Network);
            }
            for k in 0..1_002 {
                c.tick(&JUMPER, 10);
                if k % 100 == 0 {
                    c.reply(Command::Status, Source::Network);
                }
            }
            assert_eq!(c.state() == State::Fault(Fault::HostSilent), !takes_over);
        }
    }

    #[test]
    fn a_local_session_has_no_network_watchdog_until_the_network_sets_something() {
        let mut c = running();
        for _ in 0..3_000 {
            c.tick(&JUMPER, 10);
        }
        assert_eq!(c.state(), State::Running);
        c.reply(Command::Status, Source::Network); // reading does not take the session over
        for _ in 0..1_500 {
            c.tick(&JUMPER, 10);
        }
        assert_eq!(c.state(), State::Running);
        c.reply(Command::Set("GAIN", 20.0), Source::Network);
        for _ in 0..1_002 {
            c.tick(&JUMPER, 10);
        }
        assert_eq!(c.state(), State::Fault(Fault::HostSilent));
    }

    #[test]
    fn the_settings_follow_the_cooler_limit_and_an_unknown_limit_refuses_start() {
        assert_eq!(profile(750).unwrap().ntc_target, BOARD.ntc_target);
        assert_eq!(profile(200).unwrap().ntc_target, STANDIN.ntc_target);
        assert!([0, 100, 450, 1_500, 3_300].iter().all(|mv| profile(*mv).is_none()));
        for cfg in [BOARD, STANDIN] {
            assert!(cfg.ntc_short < cfg.ntc_hot && cfg.ntc_hot < cfg.ntc_target && cfg.ntc_target < cfg.ntc_open);
        }
        let mut c = Controller::new(CFG);
        c.configure(None);
        assert_eq!(c.reply(Command::Start, Source::Local), "refused: cooler limit not recognised");
        c.start();
        assert_eq!(c.state(), State::Off);
        c.configure(profile(200));
        assert_eq!(c.reply(Command::Start, Source::Local), "ok");
        c.configure(profile(750)); // a board swapped while running changes nothing until it is off
        assert_eq!(c.cfg.ntc_target, STANDIN.ntc_target);
    }

    #[test]
    fn tables_match_the_board() {
        assert_eq!(SOURCES.len(), 11);
        assert_eq!(BIAS.len(), 2);
        assert_eq!(READ.len(), 8);
        let mut used = [false; 16];
        for ch in SOURCES.iter().chain(BIAS) {
            assert!(!used[ch.index], "{} shares a converter output", ch.name);
            used[ch.index] = true;
            // full converter code is the full scale, to 2 %
            assert!((ch.per_volt * DAC_FULL_SCALE_V / ch.full_scale - 1.0).abs() < 0.02, "{}", ch.name);
        }
    }

    #[test]
    fn everything_is_off_after_reset_and_stays_off_until_started() {
        let mut c = Controller::new(CFG);
        assert_eq!(*c.outputs(), Outputs::OFF);
        c.set("GAIN", 100.0).unwrap();
        for _ in 0..1000 {
            assert_eq!(*c.tick(&GOOD, 10), Outputs::OFF);
        }
    }

    #[test]
    fn the_converter_gain_is_never_written() {
        assert!(DAC_INIT.iter().all(|(register, _)| *register != DAC_GAIN_REGISTER));
        assert_eq!(dac_frame(2, 0xABCD), [0x0A, 0xAB, 0xCD]);
    }

    #[test]
    fn cooler_is_enabled_at_zero_current_then_regulates() {
        let mut c = Controller::new(CFG);
        c.start();
        let warm = Inputs { ntc: 39_000, ..GOOD };
        let first = *c.tick(&warm, 10);
        assert!(first.tec_on && first.tec_set == TEC_CENTRE);
        assert!(c.tick(&warm, 10).tec_set > TEC_CENTRE, "too hot must ask for cooling");
        let cold = Inputs { ntc: 40_600, ..GOOD };
        for _ in 0..2000 {
            c.tick(&cold, 10);
        }
        assert!(c.outputs().tec_set < TEC_CENTRE && c.outputs().tec_set >= TEC_CENTRE - TEC_MAX_STEP as u16);
    }

    #[test]
    fn no_laser_current_before_the_temperature_has_held() {
        let mut c = Controller::new(CFG);
        c.set("GAIN", 100.0).unwrap();
        c.start();
        let off_target = Inputs { ntc: 39_900, ..GOOD };
        for _ in 0..1000 {
            let o = c.tick(&off_target, 10);
            assert!(!o.en_vq && o.dac == [0; 16]);
        }
        for i in 0..199 {
            let o = *c.tick(&GOOD, 10);
            assert!(!o.en_vq && o.dac == [0; 16], "tick {i}");
        }
        let o = *c.tick(&GOOD, 10);
        assert!(o.en_vq && o.dac == [0; 16], "rails come on one tick before any current");
        assert!(c.tick(&GOOD, 10).dac[0] > 0);
    }

    #[test]
    fn currents_ramp_and_stop_at_the_set_value() {
        let mut c = running();
        c.set("GAIN", 75.0).unwrap();
        let want = (75.0 / 150.0 * 65535.0) as i32;
        let mut last = 0;
        for _ in 0..1000 {
            let now = c.tick(&GOOD, 10).dac[0];
            assert!(now - last <= 200, "slew");
            last = now;
        }
        assert!((last as i32 - want).abs() <= 450, "{last} against {want}"); // the table's full scale is rounded to 2 %
    }

    #[test]
    fn values_beyond_the_hardware_range_are_refused() {
        let mut c = running();
        assert_eq!(c.set("GAIN", 160.0), Err(Refused::AboveFullScale));
        assert_eq!(c.set("PHASE", 25.0), Err(Refused::AboveFullScale));
        assert_eq!(c.set("GAIN", -1.0), Err(Refused::WrongSign));
        assert_eq!(c.set("MZT1", 2.0), Err(Refused::WrongSign));
        assert_eq!(c.set("MZT1", -9.0), Err(Refused::AboveFullScale));
        assert_eq!(c.set("TERM", 1.0), Err(Refused::UnknownChannel));
        assert!(c.set("MZT1", -4.0).is_ok());
    }

    #[test]
    fn every_fault_switches_everything_off_and_latches() {
        for (bad, fault) in [(Inputs { ntc: 35_000, ..GOOD }, Fault::TooHot), (Inputs { ntc: 65_000, ..GOOD }, Fault::Thermistor),
                             (Inputs { ntc: 100, ..GOOD }, Fault::Thermistor), (Inputs { supply_mv: 9_000, ..GOOD }, Fault::Supply),
                             (Inputs { supply_mv: 14_000, ..GOOD }, Fault::Supply)] {
            let mut c = running();
            c.set("SOA", 120.0).unwrap();
            for _ in 0..500 {
                c.tick(&GOOD, 10);
            }
            assert!(c.outputs().dac[1] > 0);
            assert_eq!(*c.tick(&bad, 10), Outputs::OFF, "{fault:?}");
            assert_eq!(c.state(), State::Fault(fault));
            c.start();
            c.stop();
            for _ in 0..500 {
                assert_eq!(*c.tick(&GOOD, 10), Outputs::OFF, "a fault must latch");
            }
            c.clear();
            c.start();
            for _ in 0..600 {
                c.tick(&GOOD, 10);
            }
            assert_eq!(c.outputs().dac, [0; 16], "set values do not survive a fault");
        }
    }

    #[test]
    fn a_silent_host_trips_the_watchdog_when_it_is_on() {
        let mut c = Controller::new(Config { watchdog_ms: 1_000, ..CFG });
        c.start();
        let talking = Inputs { host_spoke: true, ..GOOD };
        for _ in 0..500 {
            c.tick(&talking, 10);
        }
        assert_eq!(c.state(), State::Running);
        for _ in 0..101 {
            c.tick(&GOOD, 10);
        }
        assert_eq!(c.state(), State::Fault(Fault::HostSilent));
        assert_eq!(*c.outputs(), Outputs::OFF);
    }

    #[test]
    fn converters_are_at_zero_whenever_the_rails_are_off() {
        // the converters are powered before the current-source rails: a random walk through commands and readings must never show a code without the rail
        let mut seed = 12345u32;
        let mut next = move |n: u32| { seed = seed.wrapping_mul(1664525).wrapping_add(1013904223); (seed >> 8) % n };
        let mut c = Controller::new(Config { watchdog_ms: 500, ..CFG });
        for _ in 0..200_000 {
            match next(40) {
                0 => c.start(),
                1 => c.stop(),
                2 => c.clear(),
                3 => { let _ = c.set(SOURCES[next(11) as usize].name, next(170) as f32); }
                _ => {}
            }
            let inp = Inputs { ntc: if next(300) == 0 { next(65_536) as u16 } else { 40_000 + next(40) as u16 }, supply_mv: 12_000, host_spoke: next(20) != 0, net_write: next(2) == 0 };
            let o = *c.tick(&inp, 10);
            assert!(o.en_vq || o.dac == [0; 16]);
            assert!(o.tec_on || o.tec_set == TEC_CENTRE);
            assert!(o.dac.iter().zip(0..).all(|(code, i)| *code == 0 || SOURCES.iter().chain(BIAS).any(|ch| ch.index == i)));
        }
        assert!(c.state() != State::Cooling || !c.outputs().en_vq);
    }

    #[test]
    fn commands() {
        assert_eq!(parse("start"), Some(Command::Start));
        assert_eq!(parse("read"), Some(Command::Read));
        assert_eq!(parse(" set GAIN 80 \r\n"), Some(Command::Set("GAIN", 80.0)));
        assert_eq!(parse("set MZT1 -3.5"), Some(Command::Set("MZT1", -3.5)));
        for bad in ["", "set", "set GAIN", "set GAIN x", "set GAIN nan", "set GAIN 1 2", "start now", "reboot"] {
            assert_eq!(parse(bad), None, "{bad:?}");
        }
    }

    #[test]
    fn readings_are_in_physical_units() {
        let code = |v: f32| (32768.0 + v / 0.0003125) as u16;
        let mut codes = [code(-2.5); 8];
        codes[0] = code(-3.5); // MON: 1 mA
        codes[5] = code(1.25); // NTC
        codes[6] = code(-4.0); // MZT2
        let mut line = String::new();
        write_readings(&mut line, &codes, 1.9).unwrap();
        assert!(line.starts_with("MON 1.000 mA, MONb 0.000 mA, "), "{line}");
        assert!(line.contains("NTC 1.250 V, MZT2 -4.000 V, "), "{line}");
        assert!(line.ends_with("ITEC 1.000 A"), "{line}");
    }

    #[test]
    fn the_longest_reading_fits_the_reply_buffer() {
        // board/src/main.rs keeps 254 bytes for a reply before CR LF; every value at the end of its range
        let mut longest = 0;
        for codes in [[0u16; 8], [65535u16; 8]] {
            for itec in [0.0, 3.3] {
                let mut line = String::new();
                write_readings(&mut line, &codes, itec).unwrap();
                longest = longest.max(line.len());
            }
        }
        println!("longest read reply: {longest} characters");
        assert!(longest <= 254, "{longest}");
    }
}
