// The channel tables come from controller/channels.csv, which controller/circuit.py writes: one source of truth for hardware and firmware.
use std::{env, fs, path::Path};

fn main() {
    let csv = "../controller/channels.csv";
    println!("cargo:rerun-if-changed={csv}");
    let text = fs::read_to_string(csv).expect("controller/channels.csv: run controller/circuit.py first");
    let (mut sources, mut bias, mut read) = (String::new(), String::new(), String::new());
    for line in text.lines().skip(1) {
        let f: Vec<&str> = line.trim().split(',').collect();
        match f[1] {
            k if k.starts_with("source_") => sources += &format!(
                "Channel {{ name: \"{}\", index: {}, full_scale: {}_f32, per_volt: {}_f32 }},\n", f[0], f[2], f[3], f[5]),
            "bias" => bias += &format!("Channel {{ name: \"{}\", index: {}, full_scale: {}_f32, per_volt: {}_f32 }},\n", f[0], f[2], f[3], f[5]),
            "read" => read += &format!("\"{}\",\n", f[0]),
            other => panic!("unknown kind {other}"),
        }
    }
    let out = format!("/// Laser, amplifier and tuning currents: mA.\npub const SOURCES: &[Channel] = &[\n{sources}];\n\
                       /// Modulator bias: V (negative).\npub const BIAS: &[Channel] = &[\n{bias}];\n\
                       /// Read-out converter inputs, in channel order.\npub const READ: &[&str] = &[\n{read}];\n");
    fs::write(Path::new(&env::var("OUT_DIR").unwrap()).join("channels.rs"), out).unwrap();

    // The line card's bus addresses and expander pins, from linecard/bus.csv, which linecard/circuit.py writes.
    let csv = "../linecard/bus.csv";
    println!("cargo:rerun-if-changed={csv}");
    let text = fs::read_to_string(csv).expect("linecard/bus.csv: run linecard/circuit.py first");
    let mut card = String::new();
    for line in text.lines().skip(1) {
        let f: Vec<&str> = line.trim().split(',').collect();
        card += &match f[1] {
            "address" => format!("/// Bus address, 7 bit.\npub const {}: u8 = {};\n", f[0], f[2]),
            "pin" => format!("/// Expander pin, as a bit of its registers.\npub const {}: u8 = 1 << {};\n", f[0], f[2]),
            other => panic!("unknown kind {other}"),
        };
    }
    fs::write(Path::new(&env::var("OUT_DIR").unwrap()).join("card.rs"), card).unwrap();
}
