//! Linear relaxation of the original model, for a bound with row prices.
//!
//! The model is not presolved here, because the checker only knows the original rows
//! and column bounds. Prices of an unfinished solve still give a valid, weaker bound.
use super::problem::INF;
use super::simplex::{Simplex, Sparse, Status};
use crate::mps::Model;
use crate::util::Clock;
use serde_json::{json, Value};

#[derive(Clone)]
pub struct Relaxation {
    pub lp: Simplex,
    pub status: Status,
    /// Values of the last point, empty when no primal feasible one was reached.
    pub root: Vec<f64>,
    /// The last point in any case.
    pub guide: Vec<f64>,
    /// Conflicts of the columns in dives.
    pub heat: Vec<f64>,
}

impl Relaxation {
    pub fn new(model: &Model) -> Self {
        let rows = Sparse::from_lists(model.rows.iter());
        let lp = Simplex::new(rows, &model.cost, &model.lower, &model.upper, &model.row_lower, &model.row_upper);
        Self { lp, status: Status::Limit, root: Vec::new(), guide: Vec::new(), heat: vec![0.0; model.cost.len()] }
    }

    /// Goes on from the last basis.
    pub fn solve(&mut self, clock: &Clock) {
        self.status = self.lp.solve(clock, usize::MAX);
        self.guide = self.lp.values();
        if self.lp.feasible {
            self.root.clone_from(&self.guide);
        }
    }
}

/// Reduced costs below this are rounding errors of an exact zero, because prices have ten decimals.
const ZERO: f64 = 1e-13;

fn short(v: f64) -> f64 {
    format!("{v:.10}").parse().unwrap_or(0.0)
}

/// Moves prices a little where a column without the needed bound has a reduced cost of the wrong sign.
fn mend(model: &Model, y: &mut [f64]) {
    let columns = model.by_column();
    for _ in 0..20 {
        let mut changed = false;
        for (j, column) in columns.iter().enumerate() {
            if model.lower[j].is_finite() && model.upper[j].is_finite() {
                continue;
            }
            let d = model.cost[j] - column.iter().map(|&(i, a)| y[i] * a).sum::<f64>();
            let bad = d.abs() > ZERO && if d < 0.0 { model.upper[j] == INF } else { model.lower[j] == -INF };
            let free = model.lower[j] == -INF && model.upper[j] == INF;
            if !bad || d.abs() > 1e-3 || free {
                continue;
            }
            let target = -d.signum() * 2e-9 * (1.0 + model.cost[j].abs());
            let fit = |&&(i, a): &&(usize, f64)| {
                let v = y[i] - (target - d) / a;
                if v > 0.0 { model.row_lower[i].is_finite() } else { model.row_upper[i].is_finite() }
            };
            if let Some(&(i, a)) = column.iter().filter(fit).min_by_key(|e| model.rows[e.0].len()) {
                y[i] = short(y[i] - (target - d) / a);
                changed = true;
            }
        }
        if !changed {
            break;
        }
    }
}

/// Lagrangian bound of the prices after dropping those on an infinite side. `None` if a column is unbounded.
pub fn lagrangian(model: &Model, y: &mut [f64]) -> Option<f64> {
    let mut reduced = model.cost.clone();
    let mut total = model.offset;
    for (i, price) in y.iter_mut().enumerate() {
        let side = if *price > 0.0 { model.row_lower[i] } else { model.row_upper[i] };
        if price.abs() < 1e-11 || !side.is_finite() {
            *price = 0.0;
            continue;
        }
        total += *price * side;
        for &(j, a) in &model.rows[i] {
            reduced[j] -= *price * a;
        }
    }
    for (j, &d) in reduced.iter().enumerate() {
        let side = if d > 0.0 { model.lower[j] } else { model.upper[j] };
        if side.is_finite() {
            total += d * side;
        } else if d.abs() > ZERO {
            return None;
        }
    }
    Some(total)
}

/// Bound and evidence, or nothing.
///
/// Optimal prices leave many reduced costs at zero, and rounding turns some of them
/// against an infinite bound. If small corrections fail, the program is solved again
/// from the same basis with slightly lower costs there, which leaves a margin.
pub fn prove(model: &Model, relaxation: &mut Relaxation, clock: &Clock) -> (Option<f64>, Value) {
    if relaxation.status == Status::Infeasible || relaxation.status == Status::Unbounded {
        return (None, Value::Null);
    }
    let read = |lp: &Simplex| {
        let mut y = lp.prices();
        y.iter_mut().for_each(|v| *v = short(*v));
        mend(model, &mut y);
        let bound = lagrangian(model, &mut y).filter(|b| *b > -INF);
        (bound, bound.map_or(Value::Null, |_| json!({ "row_prices": y })))
    };
    let first = read(&relaxation.lp);
    if first.0.is_some() || relaxation.status != Status::Optimal {
        return first;
    }
    let shifted: Vec<f64> = (0..model.cost.len())
        .map(|j| {
            let margin = 1e-6 * (1.0 + model.cost[j].abs());
            let c = model.cost[j];
            match (model.lower[j].is_finite(), model.upper[j].is_finite()) {
                (true, false) => c - margin,
                (false, true) => c + margin,
                _ => c,
            }
        })
        .collect();
    relaxation.lp.set_cost(&shifted);
    let status = relaxation.lp.solve(clock, 20_000);
    let second = if status == Status::Optimal { read(&relaxation.lp) } else { first };
    relaxation.lp.set_cost(&model.cost);
    second
}
