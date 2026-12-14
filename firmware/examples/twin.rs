//! The firmware's control logic, stepped by a model of the board (`twin.py`): the firmware half of the digital twin.
//! It runs `Controller` with the board's own settings (`BOARD`), one line in, one line out:
//!   `cmd <text>`            -> `reply <text>`, as the serial ports answer
//!   `net <text>`            -> `reply <text>`, as the network port answers
//! A model of the line card (`CardModel`: card fitted, module in, light on) sits on the bus, so `link` answers too.
//!   `readings <cmd|net> <8 read-out codes> <cooler pin volts>` -> `reply <the line `read` gives>`
//!   `tick <ntc> <supply_mv> [1: network-write jumper fitted]` -> `out <state> <tec_on> <en_vq> <tec_set> <16 set-point codes>`, after one 10 ms step
use picdemo02_control::{at_once, parse, write_link, write_readings, CardModel, Command, Controller, Inputs, Link, LinkStatus, Source, BOARD};
use std::io::{self, BufRead, Write};

fn main() {
    let mut c = Controller::new(BOARD);
    let mut spoke = false;
    let (mut card, mut link, mut status, mut ticks) = (CardModel::new(), Link::new(), LinkStatus::default(), 0u32);
    let mut out = io::BufWriter::new(io::stdout().lock());
    for line in io::stdin().lock().lines() {
        let line = line.unwrap();
        let source = |word: &str| match word {
            "cmd" => Some(Source::Local),
            "net" => Some(Source::Network),
            _ => None,
        };
        if line == "opened" {
            c.net_opened();
            writeln!(out, "reply ok").unwrap();
        } else if let Some(args) = line.strip_prefix("readings ") {
            let mut words = args.split_whitespace();
            spoke = true;
            c.reply(Command::Read, source(words.next().unwrap()).unwrap());
            let codes: [u16; 8] = std::array::from_fn(|_| words.next().unwrap().parse().unwrap());
            let mut readings = String::new();
            write_readings(&mut readings, &codes, words.next().unwrap().parse().unwrap()).unwrap();
            writeln!(out, "reply {readings}").unwrap();
        } else if let Some((from, text)) = line.split_once(' ').and_then(|(word, text)| Some((source(word)?, text))) {
            let mut text_out = String::new();
            let reply = match parse(text) {
                Some(cmd) => {
                    spoke = true;
                    let is_link = cmd == Command::Link;
                    match c.reply(cmd, from) {
                        "ok" if is_link => {
                            write_link(&mut text_out, &status).unwrap();
                            text_out.as_str()
                        }
                        reply => reply,
                    }
                }
                None => "?",
            };
            writeln!(out, "reply {reply}").unwrap();
        } else if let Some(args) = line.strip_prefix("tick ") {
            let v: Vec<u16> = args.split_whitespace().map(|w| w.parse().unwrap()).collect();
            let o = *c.tick(&Inputs { ntc: v[0], supply_mv: v[1], host_spoke: spoke, net_write: v.get(2) == Some(&1) }, 10);
            spoke = false;
            ticks += 1;
            if ticks % 20 == 0 {
                // the card's bus, five times a second as on the board
                card.power(o.lc_en);
                status = at_once(link.poll(&mut card, o.lc_en, 200));
            }
            let codes: Vec<String> = o.dac.iter().map(u16::to_string).collect();
            writeln!(out, "out {:?} {} {} {} {}", c.state(), o.tec_on as u8, o.en_vq as u8, o.tec_set, codes.join(" ")).unwrap();
        } else {
            panic!("unknown line {line:?}");
        }
        out.flush().unwrap();
    }
}
