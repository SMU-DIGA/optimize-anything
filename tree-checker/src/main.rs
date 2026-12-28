//! `tree-checker MODEL PROOF` replays a priced search tree and prints `accepted` or the reason why not.
#![forbid(unsafe_code)]
use std::process::ExitCode;

fn main() -> ExitCode {
    let paths: Vec<String> = std::env::args().skip(1).collect();
    let run = || -> Result<u64, String> {
        let [model, proof] = &paths[..] else { return Err("usage: tree-checker MODEL PROOF".into()) };
        let text = std::fs::read_to_string(model).map_err(|e| e.to_string())?;
        let proof = std::fs::read(proof).map_err(|e| e.to_string())?;
        tree_checker::accept(&text, &proof)
    };
    match run() {
        Ok(count) => {
            println!("accepted {count} price steps");
            ExitCode::SUCCESS
        }
        Err(reason) => {
            eprintln!("refused: {reason}");
            ExitCode::FAILURE
        }
    }
}
