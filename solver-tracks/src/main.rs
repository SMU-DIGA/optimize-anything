//! `oa-tracks TRACK INPUT [--time S] [--seed N] [--method M] [--bound yes|no]` writes one JSON proposal.
//! `oa-tracks blackbox --dimension D --budget B` minimises by ask and tell on stdin and stdout.
use solver_tracks::{tracks, util::Clock, Context};
use std::io::Write;

const USAGE: &str = "oa-tracks TRACK INPUT [--time SECONDS] [--seed N] [--method NAME] [--bound yes|no] [--until limit|quiet]\n\
oa-tracks blackbox --dimension D --budget EVALUATIONS [--seed N] [--method NAME] [--bound yes|no]\n\
oa-tracks list";

fn fail(message: &str) -> ! {
    eprintln!("{message}");
    std::process::exit(2)
}

fn number<T: std::str::FromStr>(name: &str, value: &str) -> T {
    value.parse().unwrap_or_else(|_| fail(&format!("Invalid value for {name}")))
}

fn main() {
    let mut args = std::env::args().skip(1);
    let mut words = Vec::new();
    let (mut time, mut seed, mut method) = (30.0f64, 1u64, None);
    let (mut bound, mut quiet) = (true, false);
    let (mut dimension, mut budget) = (0usize, 0usize);
    while let Some(arg) = args.next() {
        if !arg.starts_with("--") {
            words.push(arg);
            continue;
        }
        let value = args.next().unwrap_or_else(|| fail(USAGE));
        match arg.as_str() {
            "--time" => time = number(&arg, &value),
            "--seed" => seed = number(&arg, &value),
            "--dimension" => dimension = number(&arg, &value),
            "--budget" => budget = number(&arg, &value),
            "--method" => method = Some(value),
            // Stops once the search has found nothing better for long, where the track supports it.
            "--until" => quiet = match value.as_str() {
                "limit" => false,
                "quiet" => true,
                _ => fail(USAGE),
            },
            "--bound" => bound = match value.as_str() {
                "yes" => true,
                "no" => false,
                _ => fail(USAGE),
            },
            _ => fail(USAGE),
        }
    }
    if !(time > 0.0 && time.is_finite()) {
        fail("Invalid --time");
    }
    let clock = Clock::new(time);
    let context = Context { clock: if quiet { clock.until_quiet() } else { clock }, seed, method, bound };
    let names: Vec<&str> = words.iter().map(String::as_str).collect();
    match names[..] {
        ["list"] => {
            for (name, methods, _) in tracks() {
                println!("{name}: {}", methods.join(", "));
            }
            #[cfg(feature = "blackbox")]
            println!("blackbox: {}", solver_tracks::blackbox::METHODS.join(", "));
        }
        #[cfg(feature = "blackbox")]
        ["blackbox"] => {
            if let Err(e) = solver_tracks::blackbox::ask_tell(dimension, budget, &context) {
                fail(&e);
            }
        }
        [track, input] => {
            let Some((_, methods, run)) = tracks().into_iter().find(|t| t.0 == track) else {
                fail("Unknown track. See oa-tracks list.")
            };
            if context.method.as_deref().is_some_and(|m| !methods.contains(&m)) {
                fail(&format!("Unknown method. Known: {}", methods.join(", ")));
            }
            let data = std::fs::read(input).unwrap_or_else(|e| fail(&format!("{input}: {e}")));
            let outcome = run(&data, &context).unwrap_or_else(|e| fail(&e));
            let mut text = outcome.json().to_string();
            text.push('\n');
            if let Err(e) = std::io::stdout().write_all(text.as_bytes()) {
                fail(&e.to_string());
            }
        }
        _ => fail(USAGE),
    }
    let _ = (dimension, budget);
}
