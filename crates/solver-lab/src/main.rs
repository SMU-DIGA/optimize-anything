//! Experimental policy host, never the production CLI's solver selection.
use prototype_api::optimization::{self, OptimizationResult, Problem};
use prototype_api::{Bundle, SolveEnvelope, UnifiedSolveResult};
use solver_core::{solve_lp_with_rule, Model, PivotRule, DEFAULT_LP_ITERATIONS};
use std::io::Read;
use std::process::ExitCode;

const USAGE: &str = "oa-solver-lab [--rule bland|dantzig] solve PROBLEM.json --json [--iterations N]\n\nDevelopment only. Rules affect continuous LPs; other families use production dispatch.\nSupports legacy LP/MIP JSON and tagged quadratic, polynomial and combinatorial problems.\nEvery returned claim still requires the external frozen oa-check-all verifier.";

fn run() -> Result<bool, String> {
    let args: Vec<String> = std::env::args().skip(1).collect();
    if args.as_slice() == ["--help"] || args.as_slice() == ["-h"] {
        println!("{USAGE}");
        return Ok(true);
    }
    let mut rule = PivotRule::Bland;
    let mut iterations = DEFAULT_LP_ITERATIONS;
    let mut operands = Vec::new();
    let mut json = false;
    let mut seen_rule = false;
    let mut seen_iterations = false;
    let mut index = 0;
    while index < args.len() {
        match args[index].as_str() {
            "--rule" if !seen_rule => {
                index += 1;
                rule = match args.get(index).map(String::as_str) {
                    Some("bland") => PivotRule::Bland,
                    Some("dantzig") => PivotRule::Dantzig,
                    _ => return Err("--rule requires bland or dantzig".into()),
                };
                seen_rule = true;
            }
            "--iterations" if !seen_iterations => {
                index += 1;
                iterations = args
                    .get(index)
                    .and_then(|s| s.parse::<usize>().ok())
                    .filter(|n| *n <= 100_000)
                    .ok_or("--iterations requires 0..100000")?;
                seen_iterations = true;
            }
            "--json" if !json => json = true,
            value if value.starts_with('-') => {
                return Err(format!("Unknown or repeated option: {value}"))
            }
            value => operands.push(value),
        }
        index += 1;
    }
    if operands.len() != 2 || operands[0] != "solve" || !json {
        return Err(USAGE.into());
    }
    let file = std::fs::File::open(operands[1]).map_err(|e| e.to_string())?;
    let mut bytes = Vec::new();
    file.take(8 * 1024 * 1024 + 1)
        .read_to_end(&mut bytes)
        .map_err(|e| e.to_string())?;
    if bytes.len() > 8 * 1024 * 1024 {
        return Err("Model exceeds 8 MiB".into());
    }
    let problem: Problem = serde_json::from_slice(&bytes).map_err(|e| e.to_string())?;
    let envelope: OptimizationResult = match &problem {
        Problem::Linear(model) => solve_linear(model, iterations, rule, seen_iterations)?.into(),
        Problem::Extended(_) => {
            if seen_iterations {
                return Err("--iterations applies only to LP policy experiments".into());
            }
            optimization::validate_problem(&problem)?;
            optimization::solve_problem(&problem)
        }
    };
    let accepted = envelope
        .verification
        .as_ref()
        .is_some_and(|report| report.accepted);
    println!(
        "{}",
        serde_json::to_string(&envelope).map_err(|e| e.to_string())?
    );
    Ok(accepted)
}

fn solve_linear(
    model: &Model,
    iterations: usize,
    rule: PivotRule,
    seen_iterations: bool,
) -> Result<SolveEnvelope, String> {
    solver_core::validate_model_shape_and_numbers(model).map_err(|e| e.to_string())?;
    let envelope = if solver_checker::has_discrete(model) {
        if seen_iterations {
            return Err("--iterations applies only to LP policy experiments".into());
        }
        prototype_api::solve_model(model)
    } else {
        let result = solve_lp_with_rule(model, iterations, rule);
        let mut bundle = Bundle::new(model);
        let verification = if let Some(certificate) = &result.certificate {
            bundle.schema_version = 1;
            bundle.certificate = Some(certificate.clone());
            Some(solver_checker::verify(model, certificate))
        } else if let Some(certificate) = &result.infeasibility_certificate {
            bundle.infeasibility_certificate = Some(certificate.clone());
            Some(solver_checker::verify_infeasibility(model, certificate))
        } else {
            None
        };
        let bundle = verification.as_ref().map(|_| bundle);
        SolveEnvelope {
            result: UnifiedSolveResult::Lp(result),
            verification,
            bundle,
        }
    };
    Ok(envelope)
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
