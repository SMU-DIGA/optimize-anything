//! Convex quadratic and linear programs in QPS and MPS form.
//!
//! `solution` holds x in column order. `evidence.row_prices` holds one
//! multiplier per row with `Qx + c - A'y` as reduced costs: a positive price
//! belongs to the lower side of its row, a negative one to the upper side.
//! `evidence.point` is the x at which the objective is linearised for the bound,
//! if that is not the solution.
//!
//! - `ipm`: interior point method, see `ipm.rs`. It hands over to
//!   `pdhg` when the factor would not fit in the time or memory.
//! - `admm`: operator splitting with polishing, see `admm.rs`. It hands over to
//!   `pdhg` in the same case.
//! - `pdhg`: restarted primal-dual gradient without a factor, see `pdhg.rs`.
mod admm;
mod dense;
mod form;
mod ipm;
mod kkt;
mod ldl;
mod order;
mod pdhg;

use crate::{mps, Context, Outcome};
use form::{Point, Presolve, Scaled};
use serde_json::json;

/// Error at which the methods stop, relative as in `form::Errors`.
const GOAL: f64 = 1e-10;

pub const METHODS: &[&str] = &["ipm", "admm", "pdhg"];

pub fn run(data: &[u8], context: &Context) -> Result<Outcome, String> {
    let model = mps::parse(data)?;
    if !model.sizes.is_empty() {
        return Err("Indicator rows need integer columns".into());
    }
    if model.integer.iter().any(|&b| b) {
        return Err("Integer columns are not supported".into());
    }
    let clock = context.clock;
    let presolved = Presolve::new(&model)?;
    drop(model);
    let method = context.method.as_deref().unwrap_or(METHODS[0]);
    let mut scaled = Scaled::new(presolved.p.clone(), 12, method == "pdhg");
    let t0 = clock.elapsed();
    let mut used = method;
    let r = match method {
        "ipm" => ipm::solve(&scaled, &clock, GOAL),
        "admm" => admm::solve(&scaled, &clock, GOAL),
        _ => Ok(pdhg::solve(&scaled, &clock, GOAL)),
    };
    let r = r.unwrap_or_else(|_| {
        used = "pdhg";
        scaled = Scaled::new(presolved.p.clone(), 12, true);
        pdhg::solve(&scaled, &clock, GOAL)
    });
    let point = match &r.point {
        Some((p, _)) => scaled.unscale(p),
        None => Point { x: vec![0.0; scaled.p.n], y: vec![0.0; scaled.p.m] },
    };
    let full = presolved.restore(&point);
    let mut evidence = json!({"row_prices": full.y});
    if let Some(p) = &r.witness {
        let p = presolved.restore(&scaled.unscale(p));
        evidence = json!({"row_prices": p.y, "point": p.x});
    }
    Ok(Outcome {
        method: method.into(),
        objective: Some(presolved.original().objective(&full.x)),
        bound: None,
        solution: json!(full.x),
        evidence,
        trace: r.trace,
        stats: json!({"used": used, "iterations": r.iterations, "nnz": r.nnz, "flops": r.flops, "setup": t0, "finished": r.finished, "errors": format!("{:?}", r.point.map(|p| p.1)), "n": scaled.p.n, "m": scaled.p.m}),
    })
}
