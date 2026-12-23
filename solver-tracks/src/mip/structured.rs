//! Methods for four structured integer programs, recognised from rows and bounds.
//!
//! | Method | Problem | Papers |
//! |---|---|---|
//! | `set-cover` | `min c'x, Ax >= 1` over binaries | Caprara, Fischetti, Toth 1999; Barahona, Anbil 2000; Gao, Weise, Li 2015 |
//! | `mkp` | `min -p'x, Wx <= b` over binaries | Chu, Beasley 1998; Vasquez, Hao 2001; Vimont, Boussier, Vasquez 2008 |
//! | `gap` | one option per job within agent capacities | Yagiura, Ibaraki, Glover 2004, 2006 |
//! | `facility` | capacitated warehouses, demand may be split | Beasley 1993; Jacobsen 1983 |
//!
//! `structured` picks the method after detection. Bounds are Lagrangian: the
//! evidence holds one price per row, and the checker recomputes the box bound.
//! Details and simplifications are in the module comments of the four files.
mod cover;
mod facility;
mod gap;
mod lp;
mod mkp;
mod tree;

use crate::{mps::Model, Context, Outcome};
use serde_json::{json, Value};

pub const METHODS: &[&str] = &["structured", "set-cover", "mkp", "gap", "facility"];

type Fits = fn(&Model) -> Result<(), String>;
type Solve = fn(&Model, &Context) -> Result<Outcome, String>;
const SHAPES: [(&str, Fits, Solve); 4] = [
    ("set-cover", cover::fits, cover::run),
    ("mkp", mkp::fits, mkp::run),
    ("gap", gap::fits, gap::run),
    ("facility", facility::fits, facility::run),
];

/// Method that fits the model, if any.
pub fn detect(model: &Model) -> Option<&'static str> {
    SHAPES.iter().find(|s| s.1(model).is_ok()).map(|s| s.0)
}

pub fn run(model: &Model, context: &Context) -> Result<Outcome, String> {
    let wanted = context.method.as_deref().unwrap_or("structured");
    let mut reasons = Vec::new();
    for (name, fits, solve) in SHAPES {
        if wanted == name || wanted == "structured" {
            match fits(model) {
                Ok(()) => return solve(model, context),
                Err(e) => reasons.push(format!("not {name}: {e}")),
            }
        }
    }
    if reasons.is_empty() {
        return Err(format!("Unknown structured method {wanted}"));
    }
    Err(reasons.join("; "))
}

/// Best values so far with their times.
#[derive(Default)]
struct Trace(Vec<(f64, f64)>);

impl Trace {
    fn add(&mut self, context: &Context, value: f64) {
        self.0.push((context.clock.elapsed(), value));
    }
}

fn linear(model: &Model) -> Result<(), String> {
    if model.quadratic.is_empty() { Ok(()) } else { Err("the objective is quadratic".into()) }
}

fn all_binary(model: &Model) -> Result<(), String> {
    linear(model)?;
    match (0..model.cost.len()).find(|&j| !(model.integer[j] && model.lower[j] == 0.0 && model.upper[j] == 1.0)) {
        Some(j) => Err(format!("column {j} is not binary")),
        None => Ok(()),
    }
}

/// Lagrangian box bound of row prices. Prices of the wrong sign for a one-sided row are dropped.
/// The result is lowered a little, so that rounding cannot push the claim above the exact value.
fn box_bound(model: &Model, prices: &mut [f64]) -> f64 {
    let mut reduced = model.cost.clone();
    let (mut bound, mut size) = (model.offset, model.offset.abs());
    for (i, y) in prices.iter_mut().enumerate() {
        let side = if *y > 0.0 { model.row_lower[i] } else { model.row_upper[i] };
        if *y == 0.0 || !y.is_finite() || !side.is_finite() {
            *y = 0.0;
            continue;
        }
        bound += *y * side;
        size += (*y * side).abs();
        for &(j, a) in &model.rows[i] {
            reduced[j] -= *y * a;
        }
    }
    for (j, &d) in reduced.iter().enumerate() {
        // Prices of continuous unbounded columns are the caller's duty.
        let x = if d > 0.0 { model.lower[j] } else { model.upper[j] };
        if d != 0.0 {
            bound += d * x;
            size += (d * x).abs();
        }
    }
    bound - 1e-12 * size.max(1.0)
}

/// Rounds to a multiple of 2^-20, which keeps sums over integral data exact and the text short.
fn dyadic(v: f64) -> f64 {
    const UNIT: f64 = 1_048_576.0;
    (v * UNIT).round() / UNIT
}

/// Power of ten that turns every value into an integer below 2^40, if there is a small one.
fn decimal_scale(values: impl Iterator<Item = f64> + Clone) -> Option<f64> {
    [1.0, 10.0, 100.0, 1e3, 1e4, 1e5, 1e6].into_iter().find(|&s| {
        values.clone().all(|v| {
            let t = (v * s).round();
            t.abs() < 1e12 && t / s == v
        })
    })
}

struct Report {
    method: &'static str,
    /// Solution text and its objective.
    solution: Option<(Vec<Value>, f64)>,
    prices: Vec<f64>,
    trace: Trace,
    stats: Value,
}

fn report(model: &Model, mut r: Report) -> Outcome {
    let bound = box_bound(model, &mut r.prices);
    let priced = bound.is_finite();
    let (solution, objective) = match r.solution {
        Some((values, v)) => (Value::Array(values), Some(v)),
        None => (Value::Null, None),
    };
    Outcome {
        method: r.method.into(),
        objective,
        bound: priced.then_some(bound),
        solution,
        evidence: if priced { json!({"row_prices": r.prices}) } else { Value::Null },
        trace: r.trace.0,
        stats: r.stats,
    }
}

fn binary_values(x: &[bool]) -> Vec<Value> {
    x.iter().map(|&v| Value::from(u8::from(v))).collect()
}

#[cfg(test)]
mod tests {
    use super::*;

    fn model(rows: &str, entries: &str, sides: &str) -> Model {
        let text = format!(
            "NAME T\nROWS\n N C\n{rows}COLUMNS\n M 'MARKER' 'INTORG'\n{entries} N 'MARKER' 'INTEND'\nRHS\n{sides}ENDATA\n"
        );
        crate::mps::parse(text.as_bytes()).unwrap()
    }

    #[test]
    fn shapes_come_from_rows_only() {
        assert_eq!(detect(&model(" G A\n", " x C 2 A 1\n y C 1 A 1\n", " R A 1\n")), Some("set-cover"));
        assert_eq!(detect(&model(" G A\n", " x C 2 A 1\n y C 1 A 2\n", " R A 1\n")), None);
        assert_eq!(detect(&model(" L A\n", " x C -2 A 3\n y C -1 A 2\n", " R A 4\n")), Some("mkp"));
        assert_eq!(detect(&model(" L A\n", " x C -2 A 3\n y C -1 A 2\n", " R A -4\n")), None);
        let gap = model(" E A\n L B\n L D\n", " x C 1 A 1\n x B 3\n y C 2 A 1\n y D 3\n", " R A 1 B 3\n R D 3\n");
        assert_eq!(detect(&gap), Some("gap"));
    }

    #[test]
    fn wrong_signed_prices_are_dropped() {
        let m = model(" G A\n", " x C 2 A 1\n y C 3 A 1\n", " R A 1\n");
        let mut y = vec![2.0];
        assert!((box_bound(&m, &mut y) - 2.0).abs() < 1e-9);
        let mut y = vec![-1.0];
        assert!(box_bound(&m, &mut y).abs() < 1e-9 && y == [0.0]);
    }
}
