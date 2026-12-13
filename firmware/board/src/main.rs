//! PICdemo01 controller firmware for the board's STM32G431CBT6.
//!
//! Everything that decides what may switch on lives in `picdemo01-control` and is tested on a PC.
//! This file only moves numbers: thermistor and supply readings in, converter codes and enable pins out,
//! and text commands from two serial ports (the board's own USB port and the debug probe's serial
//! port) to the controller. Pin names follow `controller/circuit.py`.
#![no_std]
#![no_main]

use core::cell::RefCell;
use core::sync::atomic::{AtomicBool, Ordering};

use embassy_executor::Spawner;
use embassy_futures::join::join3;
use embassy_stm32::adc::{Adc, AdcConfig, SampleTime};
use embassy_stm32::dac::{DacChannel, Value};
use embassy_stm32::gpio::{Level, Output, Speed};
use embassy_stm32::spi::{self, Spi};
use embassy_stm32::time::Hertz;
use embassy_stm32::usart::{self, BufferedUart};
use embassy_stm32::usb::{self, Driver};
use embassy_stm32::{bind_interrupts, peripherals, Config};
use embassy_sync::blocking_mutex::{raw::CriticalSectionRawMutex, Mutex};
use embassy_time::{Duration, Ticker};
use embassy_usb::class::cdc_acm::{CdcAcmClass, State};
use embedded_io_async::{Read, Write};
use panic_halt as _;
use picdemo01_control as ctl;

bind_interrupts!(struct Irqs {
    USB_LP => usb::InterruptHandler<peripherals::USB>;
    USART1 => usart::BufferedInterruptHandler<peripherals::USART1>;
});

const TICK_MS: u32 = 10;

static CONTROLLER: Mutex<CriticalSectionRawMutex, RefCell<ctl::Controller>> = Mutex::new(RefCell::new(ctl::Controller::new(ctl::BOARD)));
static HOST_SPOKE: AtomicBool = AtomicBool::new(false);
/// Latest read-out converter codes, in input order, and the cooler driver's ITEC pin in volts.
static READINGS: Mutex<CriticalSectionRawMutex, RefCell<([u16; 8], f32)>> = Mutex::new(RefCell::new(([0; 8], 1.5)));

/// The reply to one line, ending in CR LF.
struct Reply {
    buf: [u8; 256],
    len: usize,
}

impl core::fmt::Write for Reply {
    fn write_str(&mut self, s: &str) -> core::fmt::Result {
        let end = self.len + s.len();
        self.buf.get_mut(self.len..end).ok_or(core::fmt::Error)?.copy_from_slice(s.as_bytes());
        self.len = end;
        Ok(())
    }
}

/// One command line in, its reply out.
fn answer(line: &[u8], source: ctl::Source, out: &mut Reply) {
    use core::fmt::Write as _;
    out.len = 0;
    let _ = match core::str::from_utf8(line).ok().and_then(ctl::parse) {
        Some(cmd) => {
            HOST_SPOKE.store(true, Ordering::Relaxed);
            let read = cmd == ctl::Command::Read;
            match CONTROLLER.lock(|c| c.borrow_mut().reply(cmd, source)) {
                "ok" if read => {
                    let (codes, itec) = READINGS.lock(|r| *r.borrow());
                    ctl::write_readings(out, &codes, itec)
                }
                reply => out.write_str(reply),
            }
        }
        None => out.write_str("?"),
    };
    out.len = out.len.min(out.buf.len() - 2);
    let _ = out.write_str("\r\n");
}

/// Collects bytes into lines; a line longer than the buffer is answered with "?".
struct Lines {
    source: ctl::Source,
    buf: [u8; 64],
    len: usize,
    long: bool,
}

impl Lines {
    const fn new(source: ctl::Source) -> Self {
        Lines { source, buf: [0; 64], len: 0, long: false }
    }
    /// True when `b` ended a line and `out` holds its reply.
    fn push(&mut self, b: u8, out: &mut Reply) -> bool {
        if b != b'\r' && b != b'\n' {
            if self.len < self.buf.len() {
                self.buf[self.len] = b;
                self.len += 1;
            } else {
                self.long = true;
            }
            return false;
        }
        let done = self.len > 0 || self.long;
        match (self.len, self.long) {
            (0, false) => {}
            (_, true) => answer(b"\xff", self.source, out), // not text: answered with "?"
            (n, false) => answer(&self.buf[..n], self.source, out),
        }
        (self.len, self.long) = (0, false);
        done
    }
}

#[embassy_executor::main]
async fn main(_spawner: Spawner) {
    let mut config = Config::default();
    {
        use embassy_stm32::rcc::*;
        // No crystal on this board: 170 MHz from the internal 16 MHz oscillator; USB from the internal
        // 48 MHz oscillator, trimmed to the host's start-of-frame packets.
        config.rcc.pll = Some(Pll {
            source: PllSource::HSI,
            prediv: PllPreDiv::DIV4,
            mul: PllMul::MUL85,
            divp: None,
            divq: None,
            divr: Some(PllRDiv::DIV2),
        });
        config.rcc.sys = Sysclk::PLL1_R;
        config.rcc.boost = true;
        config.rcc.hsi48 = Some(Hsi48Config { sync_from_usb: true });
        config.rcc.mux.clk48sel = mux::Clk48sel::HSI48;
        config.rcc.mux.adc12sel = mux::Adcsel::SYS;
    }
    let p = embassy_stm32::init(config);

    // Enables first, held off; the board's pull resistors already hold them off while the chip starts.
    let mut en_vq = Output::new(p.PB12, Level::Low, Speed::Low);
    let mut tec_on = Output::new(p.PB13, Level::Low, Speed::Low);
    let mut led_ok = Output::new(p.PB14, Level::Low, Speed::Low);
    let mut led_fault = Output::new(p.PB15, Level::Low, Speed::Low);
    let mut cs_dac = [
        Output::new(p.PB0, Level::High, Speed::High),
        Output::new(p.PB1, Level::High, Speed::High),
        Output::new(p.PB2, Level::High, Speed::High),
        Output::new(p.PB10, Level::High, Speed::High),
    ];
    let mut cs_adc = Output::new(p.PB11, Level::High, Speed::High);

    // Both converters take SPI mode 1 (from memory: check against their data sheets at bring-up).
    let mut spi_config = spi::Config::default();
    spi_config.mode = spi::MODE_1;
    spi_config.frequency = Hertz(10_000_000);
    let mut spi = Spi::new_blocking(p.SPI1, p.PA5, p.PA7, p.PA6, spi_config);

    let mut tec_set = DacChannel::new_blocking(p.DAC1, p.PA4);
    tec_set.set(Value::Bit12Right(ctl::TEC_CENTRE));
    let mut adc = Adc::new(p.ADC1, AdcConfig::default());
    let mut vin_mon = p.PA1;

    let ntc_channel = ctl::READ.iter().position(|n| *n == "NTC").unwrap();
    let mut itec = p.PA0;

    let control = async {
        let mut ticker = Ticker::every(Duration::from_millis(TICK_MS as u64));
        loop {
            // Manual channel select, inputs 0 to 7, then one empty frame: each frame returns the result of
            // the input chosen in the frame before.
            let mut codes = [0u16; 8];
            for k in 0..9u16 {
                let command = if k < 8 { 0xC000 | k << 10 } else { 0 };
                let mut frame = [(command >> 8) as u8, command as u8, 0, 0];
                cs_adc.set_low();
                let _ = spi.blocking_transfer_in_place(&mut frame);
                cs_adc.set_high();
                if k > 0 {
                    codes[k as usize - 1] = u16::from_be_bytes([frame[2], frame[3]]);
                }
            }
            let itec_volts = adc.blocking_read(&mut itec, SampleTime::CYCLES247_5) as f32 * 3.3 / 4095.0;
            READINGS.lock(|r| *r.borrow_mut() = (codes, itec_volts));
            let raw = adc.blocking_read(&mut vin_mon, SampleTime::CYCLES247_5) as u32;
            let inputs = ctl::Inputs {
                ntc: codes[ntc_channel],
                supply_mv: (raw * 3300 * 11 / 4095) as u16, // 100 k over 10 k
                host_spoke: HOST_SPOKE.swap(false, Ordering::Relaxed),
                net_write: false, // this board revision has no network port
            };
            let (out, state) = CONTROLLER.lock(|c| {
                let mut c = c.borrow_mut();
                (*c.tick(&inputs, TICK_MS), c.state())
            });
            // Set values before enables, so that nothing switches on with a stale value behind it.
            for (i, code) in out.dac.iter().enumerate() {
                let mut frame = ctl::dac_frame((i % 4) as u8, *code);
                cs_dac[i / 4].set_low();
                let _ = spi.blocking_transfer_in_place(&mut frame);
                cs_dac[i / 4].set_high();
            }
            tec_set.set(Value::Bit12Right(out.tec_set));
            tec_on.set_level(out.tec_on.into());
            en_vq.set_level(out.en_vq.into());
            led_ok.set_level((state == ctl::State::Running).into());
            led_fault.set_level(matches!(state, ctl::State::Fault(_)).into());
            ticker.next().await;
        }
    };

    // The debug probe's serial port: pins 9 and 10.
    let mut uart_config = usart::Config::default();
    uart_config.baudrate = 115_200;
    let (mut tx_buf, mut rx_buf) = ([0u8; 128], [0u8; 64]);
    let mut uart = BufferedUart::new(p.USART1, p.PA10, p.PA9, &mut tx_buf, &mut rx_buf, Irqs, uart_config).unwrap();
    let probe_serial = async {
        let (mut lines, mut buf, mut reply) = (Lines::new(ctl::Source::Local), [0u8; 32], Reply { buf: [0; 256], len: 0 });
        loop {
            let Ok(n) = uart.read(&mut buf).await else { continue };
            for &b in &buf[..n] {
                if lines.push(b, &mut reply) {
                    let _ = uart.write_all(&reply.buf[..reply.len]).await;
                }
            }
        }
    };

    // The board's own USB port, a serial port with the same commands.
    // shortcut: pid.codes test IDs, for development only; a board that is handed out needs its own IDs.
    let mut usb_config = embassy_usb::Config::new(0x1209, 0x0001);
    usb_config.manufacturer = Some("PICdemo01");
    usb_config.product = Some("PICdemo01 controller");
    usb_config.self_powered = true; // VBUS only feeds the protection part
    usb_config.max_power = 0;
    let (mut config_descriptor, mut bos_descriptor, mut control_buf) = ([0; 256], [0; 256], [0; 64]);
    let mut state = State::new();
    let mut builder = embassy_usb::Builder::new(
        Driver::new(p.USB, Irqs, p.PA12, p.PA11),
        usb_config,
        &mut config_descriptor,
        &mut bos_descriptor,
        &mut [],
        &mut control_buf,
    );
    let mut class = CdcAcmClass::new(&mut builder, &mut state, 64);
    let mut usb = builder.build();
    let usb_serial = async {
        let (mut lines, mut buf, mut reply) = (Lines::new(ctl::Source::Local), [0u8; 64], Reply { buf: [0; 256], len: 0 });
        loop {
            class.wait_connection().await;
            while let Ok(n) = class.read_packet(&mut buf).await {
                for &b in &buf[..n] {
                    if lines.push(b, &mut reply) {
                        for packet in reply.buf[..reply.len].chunks(64) {
                            let _ = class.write_packet(packet).await;
                        }
                        if reply.len % 64 == 0 {
                            let _ = class.write_packet(&[]).await; // a full last packet needs an empty one after it
                        }
                    }
                }
            }
        }
    };

    join3(control, probe_serial, embassy_futures::join::join(usb.run(), usb_serial)).await;
}
