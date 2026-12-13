//! The firmware's control logic, stepped by a model of the board (`twin.py`): the firmware half of the digital twin.
//! It runs `Controller` with the board's own settings (`BOARD`), one line in, one line out:
//!   `cmd <text>`            -> `reply <text>`, as the serial ports answer
//!   `net <text>`            -> `reply <text>`, as the network port answers
//!   `readings <cmd|net> <8 read-out codes> <cooler pin volts>` -> `reply <the line `read` gives>`
//!   `tick <ntc> <supply_mv> [1: network-write jumper fitted]` -> `out <state> <tec_on> <en_vq> <tec_set> <16 set-point codes>`, after one 10 ms step
use picdemo01_control::{parse, write_readings, Command, Controller, Inputs, Source, BOARD};
use std::io::{self, BufRead, Write};

fn main() {
    let mut c = Controller::new(BOARD);
    let mut spoke = false;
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
            let reply = match parse(text) {
                Some(cmd) => {
                    spoke = true;
                    c.reply(cmd, from)
                }
                None => "?",
            };
            writeln!(out, "reply {reply}").unwrap();
        } else if let Some(args) = line.strip_prefix("tick ") {
            let v: Vec<u16> = args.split_whitespace().map(|w| w.parse().unwrap()).collect();
            let o = *c.tick(&Inputs { ntc: v[0], supply_mv: v[1], host_spoke: spoke, net_write: v.get(2) == Some(&1) }, 10);
            spoke = false;
            let codes: Vec<String> = o.dac.iter().map(u16::to_string).collect();
            writeln!(out, "out {:?} {} {} {} {}", c.state(), o.tec_on as u8, o.en_vq as u8, o.tec_set, codes.join(" ")).unwrap();
        } else {
            panic!("unknown line {line:?}");
        }
        out.flush().unwrap();
    }
}
