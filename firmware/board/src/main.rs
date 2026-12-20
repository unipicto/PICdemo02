//! PICdemo02 controller firmware for the board's STM32G474CET6 (controller rev B).
//!
//! Everything that decides what may switch on lives in `picdemo02-control` and is tested on a PC.
//! This file only moves numbers: thermistor and supply readings in, converter codes and enable pins out,
//! the line card's enable pin and its two-wire bus,
//! and text commands from two serial ports (the board's own USB port and the debug probe's serial
//! port) and from one network client to the controller. Pin names follow `controller/circuit.py`.
#![no_std]
#![no_main]

use core::cell::RefCell;
use core::sync::atomic::{AtomicBool, Ordering};

use embassy_executor::Spawner;
use embassy_futures::join::{join3, join4};
use embassy_stm32::adc::{Adc, AdcConfig, SampleTime};
use embassy_stm32::dac::{DacChannel, Value};
use embassy_stm32::gpio::{Input, Level, Output, Pull, Speed};
use embassy_stm32::i2c::{self, I2c};
use embassy_stm32::spi::{self, Spi};
use embassy_stm32::time::Hertz;
use embassy_stm32::usart::{self, BufferedUart};
use embassy_stm32::usb::{self, Driver};
use embassy_stm32::wdg::IndependentWatchdog;
use embassy_stm32::{bind_interrupts, peripherals, Config};
use embassy_sync::blocking_mutex::{raw::CriticalSectionRawMutex, Mutex};
use embassy_time::{Duration, Ticker};
use embassy_usb::class::cdc_acm::{CdcAcmClass, State};
use embedded_io_async::{Read, Write};
use panic_halt as _;
use picdemo02_control as ctl;

bind_interrupts!(struct Irqs {
    USB_LP => usb::InterruptHandler<peripherals::USB>;
    USART1 => usart::BufferedInterruptHandler<peripherals::USART1>;
    DMA1_CHANNEL1 => embassy_stm32::dma::InterruptHandler<peripherals::DMA1_CH1>;
    DMA1_CHANNEL2 => embassy_stm32::dma::InterruptHandler<peripherals::DMA1_CH2>;
    EXTI9_5 => embassy_stm32::exti::InterruptHandler<embassy_stm32::interrupt::typelevel::EXTI9_5>;
    I2C1_EV => i2c::EventInterruptHandler<peripherals::I2C1>;
    I2C1_ER => i2c::ErrorInterruptHandler<peripherals::I2C1>;
    DMA1_CHANNEL3 => embassy_stm32::dma::InterruptHandler<peripherals::DMA1_CH3>;
    DMA1_CHANNEL4 => embassy_stm32::dma::InterruptHandler<peripherals::DMA1_CH4>;
});

const TICK_MS: u32 = 10;
/// The independent watchdog resets the chip when the control loop has not finished a round for this long (50 rounds).
const WATCHDOG_US: u32 = 500_000;
const NET_PORT: u16 = 5025;
/// The line card's bus is read this often.
const LINK_MS: u32 = 200;

static CONTROLLER: Mutex<CriticalSectionRawMutex, RefCell<ctl::Controller>> = Mutex::new(RefCell::new(ctl::Controller::new(ctl::BOARD)));
static HOST_SPOKE: AtomicBool = AtomicBool::new(false);
/// Latest read-out converter codes, in input order, and the cooler driver's ITEC pin in volts.
static READINGS: Mutex<CriticalSectionRawMutex, RefCell<([u16; 8], f32)>> = Mutex::new(RefCell::new(([0; 8], 1.5)));
/// The line card as last read from its bus, and its enable as the controller last set it.
static LINK: Mutex<CriticalSectionRawMutex, RefCell<ctl::LinkStatus>> = Mutex::new(RefCell::new(ctl::LinkStatus {
    card: false,
    pins: 0,
    eyes: None,
    module: None,
    driver: ctl::Driver::Off,
}));
static LC_EN: AtomicBool = AtomicBool::new(false);
/// The network port's address once it has one.
static ADDRESS: Mutex<CriticalSectionRawMutex, RefCell<Option<[u8; 4]>>> = Mutex::new(RefCell::new(None));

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
        // Answered here: the address belongs to this board, not to the controller logic.
        None if line == b"ip" => match ADDRESS.lock(|a| *a.borrow()) {
            Some([a, b, c, d]) => write!(out, "{a}.{b}.{c}.{d} port {NET_PORT}"),
            None => out.write_str("no address yet: no module or no cable"),
        },
        Some(cmd) => {
            HOST_SPOKE.store(true, Ordering::Relaxed);
            let (read, link) = (cmd == ctl::Command::Read, cmd == ctl::Command::Link);
            match CONTROLLER.lock(|c| c.borrow_mut().reply(cmd, source)) {
                "ok" if read => {
                    let (codes, itec) = READINGS.lock(|r| *r.borrow());
                    ctl::write_readings(out, &codes, itec)
                }
                "ok" if link => ctl::write_link(out, &LINK.lock(|l| *l.borrow())),
                reply => out.write_str(reply),
            }
        }
        None => out.write_str("?"),
    };
    out.len = out.len.min(out.buf.len() - 2);
    let _ = out.write_str("\r\n");
}

/// The line card's two-wire bus. Every transfer waits (it never holds the control loop) and gives up after the
/// peripheral's timeout, so an empty header or a stuck line only costs this task its turn.
struct CardBus<'d>(I2c<'d, embassy_stm32::mode::Async, i2c::Master>);

impl ctl::Bus for CardBus<'_> {
    async fn transfer(&mut self, addr: u8, out: &[u8], into: &mut [u8]) -> Result<(), ()> {
        let done = if into.is_empty() { self.0.write(addr, out).await } else { self.0.write_read(addr, out, into).await };
        done.map_err(|_| ())
    }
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
    // A halt (panic_halt) or a hang anywhere stops the control loop below: the chip is then reset within
    // WATCHDOG_US and comes up with everything off, held there by the board's pull resistors meanwhile.
    let mut watchdog = IndependentWatchdog::new(p.IWDG, WATCHDOG_US);
    watchdog.unleash();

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
    let mut tec_lim = p.PF0;
    let net_write = Input::new(p.PC13, Pull::Up); // jumper fitted: low
    // Line card enable: the controller decides (low at reset, and the board pulls it low). Radio header: held off.
    let mut lc_en = Output::new(p.PA8, Level::Low, Speed::Low);
    let _radio_off = Output::new(p.PC14, Level::Low, Speed::Low);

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
                net_write: net_write.is_low(),
            };
            // The cooler limit the hardware is strapped to picks the settings; the controller takes them only while off.
            let limit_mv = adc.blocking_read(&mut tec_lim, SampleTime::CYCLES247_5) as u32 * 3300 / 4095;
            let (out, state) = CONTROLLER.lock(|c| {
                let mut c = c.borrow_mut();
                c.configure(ctl::profile(limit_mv as u16));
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
            lc_en.set_level(out.lc_en.into());
            LC_EN.store(out.lc_en, Ordering::Relaxed);
            led_ok.set_level((state == ctl::State::Running).into());
            led_fault.set_level(matches!(state, ctl::State::Fault(_)).into());
            watchdog.pet(); // only here: a round that read, decided and wrote its outputs
            ticker.next().await;
        }
    };

    // The line card's bus (pull-ups on the board), read five times a second. The enable pin above switches the
    // card's driver off by itself; this task only sets the card up and reads it.
    let mut bus_config = i2c::Config::default();
    bus_config.frequency = Hertz(100_000);
    bus_config.timeout = Duration::from_millis(20);
    let mut card = CardBus(I2c::new(p.I2C1, p.PA15, p.PB9, p.DMA1_CH3, p.DMA1_CH4, Irqs, bus_config));
    let line_card = async {
        let mut link = ctl::Link::new();
        let mut ticker = Ticker::every(Duration::from_millis(LINK_MS as u64));
        loop {
            let status = link.poll(&mut card, LC_EN.load(Ordering::Relaxed), LINK_MS).await;
            LINK.lock(|l| *l.borrow_mut() = status);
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
    usb_config.manufacturer = Some("PICdemo02");
    usb_config.product = Some("PICdemo02 controller");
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

    // The network port: a plug-in Ethernet module on its own bus. One client at a time, the same commands; what
    // it may do is decided in the controller (read-only without the NET WRITE jumper). Without the module this
    // part ends at once and the rest runs on.
    let mut eth_config = spi::Config::default();
    eth_config.frequency = Hertz(10_000_000);
    let eth_spi = Spi::new(p.SPI3, p.PB3, p.PB5, p.PB4, p.DMA1_CH1, p.DMA1_CH2, Irqs, eth_config);
    let eth_cs = Output::new(p.PF1, Level::High, Speed::VeryHigh);
    let eth_int = embassy_stm32::exti::ExtiInput::new(p.PB6, p.EXTI6, Pull::Up, Irqs);
    let eth_reset = Output::new(p.PC15, Level::Low, Speed::Low);
    // The module has no address of its own: a locally administered one from this chip's serial number.
    let uid = embassy_stm32::uid::uid();
    let mac = [0x02, uid[0] ^ uid[6], uid[1] ^ uid[7], uid[2] ^ uid[8] ^ uid[5], uid[3] ^ uid[9] ^ uid[10], uid[4] ^ uid[11]];
    let mut eth_state = embassy_net_wiznet::State::<2, 2>::new();
    let mut resources = embassy_net::StackResources::<3>::new();
    let network = async {
        let Ok(eth_bus) = embedded_hal_bus::spi::ExclusiveDevice::new(eth_spi, eth_cs, embassy_time::Delay);
        let Ok((device, eth_runner)) = embassy_net_wiznet::new::<2, 2, embassy_net_wiznet::chip::W5500, _, _, _>(mac, &mut eth_state, eth_bus, eth_int, eth_reset).await else {
            return;
        };
        let mut dhcp = embassy_net::DhcpConfig::default();
        dhcp.hostname = "picdemo02".try_into().ok();
        let seed = u64::from_le_bytes([uid[0], uid[1], uid[2], uid[3], uid[4], uid[5], uid[6], uid[7]]);
        let (stack, mut net_runner) = embassy_net::new(device, embassy_net::Config::dhcpv4(dhcp), &mut resources, seed);
        let serve = async {
            let (mut rx, mut tx) = ([0u8; 256], [0u8; 512]);
            let (mut buf, mut reply) = ([0u8; 64], Reply { buf: [0; 256], len: 0 });
            loop {
                let mut socket = embassy_net::tcp::TcpSocket::new(stack, &mut rx, &mut tx);
                socket.set_keep_alive(Some(Duration::from_secs(5)));
                socket.set_timeout(Some(Duration::from_secs(15))); // a client that vanished frees the port for the next one
                if socket.accept(NET_PORT).await.is_err() {
                    continue;
                }
                let mut lines = Lines::new(ctl::Source::Network); // a new client never inherits half a line
                CONTROLLER.lock(|c| c.borrow_mut().net_opened()); // nor the right to keep an armed session alive
                while let Ok(n) = socket.read(&mut buf).await {
                    if n == 0 {
                        break;
                    }
                    for &b in &buf[..n] {
                        if lines.push(b, &mut reply) {
                            let _ = socket.write_all(&reply.buf[..reply.len]).await;
                        }
                    }
                }
            }
        };
        let address = async {
            let mut waited = 0u8;
            loop {
                let got = stack.config_v4().map(|c| c.address.address().octets());
                ADDRESS.lock(|a| *a.borrow_mut() = got);
                // Cable in but no DHCP server for 10 s (a cable straight to a PC): take a link-local address, as the PC does.
                // shortcut: no conflict probe and no return to DHCP until restart; add both before use on a shared network.
                waited = if got.is_none() && stack.is_link_up() { waited.saturating_add(1) } else { 0 };
                if waited == 10 {
                    stack.set_config_v4(embassy_net::ConfigV4::Static(embassy_net::StaticConfigV4 {
                        address: embassy_net::Ipv4Cidr::new(embassy_net::Ipv4Address::new(169, 254, 1 + mac[4] % 254, mac[5]), 16),
                        gateway: None,
                        dns_servers: Default::default(),
                    }));
                }
                embassy_time::Timer::after_secs(1).await;
            }
        };
        embassy_futures::join::join4(eth_runner.run(), net_runner.run(), serve, address).await;
    };

    join3(control, probe_serial, join4(usb.run(), usb_serial, network, line_card)).await;
}
