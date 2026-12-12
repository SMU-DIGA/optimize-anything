//! Frozen replay host for every evidence family. Never runs a candidate solver.
use prototype_api::optimization::{verify_evidence_details, EvidenceBundle};
use std::{
    fs::File,
    io::{self, Read},
    process::ExitCode,
};

fn run() -> Result<bool, String> {
    let args: Vec<String> = std::env::args().skip(1).collect();
    if args.len() > 1 {
        return Err("Usage: oa-check-all [BUNDLE.json|-]; defaults to stdin".into());
    }
    if args
        .first()
        .is_some_and(|arg| arg == "--help" || arg == "-h")
    {
        println!("Usage: oa-check-all [BUNDLE.json|-]\nIndependently replays legacy LP/MIP and advanced QP/polynomial/combinatorial evidence.\nAccepted JSON includes independently recomputed solution/objective/global_bound/absolute_gap when applicable.");
        return Ok(true);
    }
    let input: Box<dyn Read> = match args.first().map(String::as_str) {
        None | Some("-") => Box::new(io::stdin()),
        Some(path) => Box::new(File::open(path).map_err(|error| error.to_string())?),
    };
    let mut bytes = Vec::new();
    input
        .take(8 * 1024 * 1024 + 1)
        .read_to_end(&mut bytes)
        .map_err(|error| error.to_string())?;
    if bytes.len() > 8 * 1024 * 1024 {
        return Err("Evidence bundle exceeds 8 MiB".into());
    }
    let bundle: EvidenceBundle =
        serde_json::from_slice(&bytes).map_err(|error| error.to_string())?;
    let result = verify_evidence_details(&bundle)?;
    println!(
        "{}",
        serde_json::to_string(&result).map_err(|error| error.to_string())?
    );
    Ok(result.verification.accepted)
}

fn main() -> ExitCode {
    match run() {
        Ok(true) => ExitCode::SUCCESS,
        Ok(false) => ExitCode::from(1),
        Err(error) => {
            eprintln!("{error}");
            ExitCode::from(1)
        }
    }
}
