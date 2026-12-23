//! Presolve of an MPS file for checks with other solvers.
//!
//!     presolve IN SECONDS                        statistics only
//!     presolve IN SECONDS write OUT              reduced model as MPS with columns C0.., rows R0..
//!     presolve IN SECONDS restore VALUES OUT     values of the reduced columns, one per line, to a result for the checker
//!
//! With `RELAX` in the environment the integrality of the input is dropped first.
//! `restore` runs the presolve again, which gives the same model unless the time limit was hit.
use solver_tracks::mip::{exact::Exact, presolve::presolve};
use solver_tracks::mps::Model;
use solver_tracks::util::Clock;
use std::fmt::Write;

fn text(m: &Model) -> String {
    let mut s = String::from("NAME REDUCED\nROWS\n N OBJ\n");
    let (mut sides, mut ranges, mut bounds) = (String::new(), String::new(), String::new());
    if m.offset != 0.0 {
        let _ = writeln!(sides, " RHS OBJ {}", -m.offset);
    }
    for i in 0..m.rows.len() {
        let (lo, hi) = (m.row_lower[i], m.row_upper[i]);
        let (kind, side) = if lo == hi {
            ('E', lo)
        } else if hi.is_finite() {
            ('L', hi)
        } else {
            ('G', lo)
        };
        let _ = writeln!(s, " {kind} R{i}");
        if side != 0.0 {
            let _ = writeln!(sides, " RHS R{i} {side}");
        }
        if lo < hi && lo.is_finite() && hi.is_finite() {
            let _ = writeln!(ranges, " RNG R{i} {}", hi - lo);
        }
    }
    s.push_str("COLUMNS\n");
    for (j, column) in m.by_column().iter().enumerate() {
        if m.integer[j] {
            let _ = writeln!(s, " M{j} 'MARKER' 'INTORG'");
        }
        let _ = writeln!(s, " C{j} OBJ {}", m.cost[j]);
        for (i, a) in column {
            let _ = writeln!(s, " C{j} R{i} {a}");
        }
        if m.integer[j] {
            let _ = writeln!(s, " E{j} 'MARKER' 'INTEND'");
        }
        let (lo, hi) = (m.lower[j], m.upper[j]);
        let _ = if lo.is_finite() { writeln!(bounds, " LO B C{j} {lo}") } else { writeln!(bounds, " MI B C{j}") };
        let _ = if hi.is_finite() { writeln!(bounds, " UP B C{j} {hi}") } else { writeln!(bounds, " PL B C{j}") };
    }
    s + "RHS\n" + &sides + "RANGES\n" + &ranges + "BOUNDS\n" + &bounds + "ENDATA\n"
}

fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let mut model = solver_tracks::mps::parse(&std::fs::read(&args[0]).unwrap()).unwrap();
    if std::env::var_os("RELAX").is_some() {
        model.integer.fill(false);
    }
    let clock = Clock::new(args[1].parse().unwrap());
    let reduced = match presolve(&model, &clock) {
        Ok(r) => r,
        Err(e) => return println!("{{\"infeasible\": \"{e}\"}}"),
    };
    match args.get(2).map(String::as_str) {
        Some("write") => std::fs::write(&args[3], text(&reduced.model)).unwrap(),
        Some("restore") => {
            let x: Vec<f64> = std::fs::read_to_string(&args[3]).unwrap().lines().map(|v| v.parse().unwrap()).collect();
            let back = reduced.restore(&x);
            // The way there and back again, for the rate of `project`.
            let again = reduced.project(&back).map(|y| reduced.model.objective(&y));
            let point = Exact::new(&model).repair(&back);
            let solution: Option<Vec<_>> = point.as_ref().map(|p| p.x.iter().map(|v| v.json()).collect());
            let out = serde_json::json!({"solution": solution, "reduced": reduced.model.objective(&x), "restored": model.objective(&back),
                "violation": point.map(|p| p.violation), "projected": again});
            std::fs::write(&args[4], out.to_string()).unwrap();
        }
        _ => {}
    }
    println!("{}", reduced.stats);
}
