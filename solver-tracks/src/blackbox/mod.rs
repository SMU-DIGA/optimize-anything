//! Black-box minimisation in the box [-5, 5]^D with few evaluations, by ask and tell.
//!
//! - `cma-es`: BIPOP-CMA-ES with active covariance update (Hansen 2009, Hansen 2016), see `cma`.
//! - `lq-cma-es`: CMA-ES with a global linear-quadratic surrogate (Hansen 2019), see `lq`.
//! - `trust`: trust-region interpolation models in the manner of NEWUOA and BOBYQA
//!   (Powell 2006, 2009), see `trust`.
//! - `lshade`: differential evolution (Tanabe and Fukunaga 2014), see `lshade`.
//! - `bfgs`: quasi-Newton descents with forward differences, see `bfgs`.
//! - `hybrid`: `lq-cma-es`, after one `bfgs` descent where a full quadratic model is expensive.
//!   Portfolios of this kind go back to HCMA of Loshchilov, Schoenauer and Sebag (2013).
mod bfgs;
mod cma;
mod linalg;
mod lq;
mod lshade;
mod trust;

use crate::util::{Clock, Rng};
use crate::Context;
use std::io::{BufRead, Write};

pub const METHODS: &[&str] = &["hybrid", "lq-cma-es", "trust", "bfgs", "cma-es", "lshade"];
pub const LOW: f64 = -5.0;
pub const HIGH: f64 = 5.0;

/// The objective behind a budget. `None` means stop. All points are moved into the box.
pub struct Eval<'a> {
    f: &'a mut dyn FnMut(&[f64]) -> Option<f64>,
    pub dimension: usize,
    pub budget: usize,
    pub used: usize,
    pub best: (Vec<f64>, f64),
    clock: Clock,
    closed: bool,
}

impl<'a> Eval<'a> {
    pub fn new(f: &'a mut dyn FnMut(&[f64]) -> Option<f64>, dimension: usize, budget: usize, clock: Clock) -> Self {
        let best = (vec![0.0; dimension], f64::INFINITY);
        Self { f, dimension, budget, used: 0, best, clock, closed: false }
    }
    pub fn over(&self) -> bool {
        self.closed || self.used >= self.budget || self.clock.over()
    }
    /// Moves `x` into the box and evaluates it. A value that is not a number counts as worst.
    pub fn call(&mut self, x: &mut [f64]) -> Option<f64> {
        if self.over() {
            return None;
        }
        x.iter_mut().for_each(|v| *v = if v.is_nan() { 0.0 } else { v.clamp(LOW, HIGH) });
        let Some(y) = (self.f)(x) else {
            self.closed = true;
            return None;
        };
        self.used += 1;
        let y = if y.is_nan() { f64::MAX } else { y.clamp(-f64::MAX, f64::MAX) };
        if y < self.best.1 || self.best.1.is_infinite() {
            self.best = (x.to_vec(), y);
        }
        Some(y)
    }
}

/// Runs a method until the budget, the time or the evaluator ends.
pub fn minimise(e: &mut Eval, method: &str, rng: &mut Rng) -> Result<(), String> {
    match method {
        "cma-es" => cma::bipop(e, rng, false),
        "lq-cma-es" => cma::bipop(e, rng, true),
        "lshade" => lshade::run(e, rng),
        "trust" => trust::restarts(e, rng),
        "bfgs" => descents(e, rng),
        "hybrid" => hybrid(e, rng),
        _ => return Err(format!("Unknown method. Known: {}", METHODS.join(", "))),
    }
    Ok(())
}

/// The surrogate method needs a full quadratic model early. Where that would take too much of the
/// budget, a quasi-Newton descent goes first and leaves the rest when it has converged. The factor
/// comes from development runs in 2 to 40 dimensions.
fn hybrid(e: &mut Eval, rng: &mut Rng) {
    let n = e.dimension;
    if 12 * (n + 1) * (n + 2) / 2 > e.budget {
        bfgs::run(e, &vec![0.0; n]);
    }
    cma::bipop(e, rng, true);
}

/// Descents from the middle of the box and then from random points.
fn descents(e: &mut Eval, rng: &mut Rng) {
    let mut start = vec![0.0; e.dimension];
    while !e.over() {
        bfgs::run(e, &start);
        start.iter_mut().for_each(|x| *x = -4.0 + 8.0 * rng.unit());
    }
}

pub fn ask_tell(dimension: usize, budget: usize, context: &Context) -> Result<(), String> {
    if dimension == 0 || dimension > 1000 {
        return Err("The dimension must be between 1 and 1000".into());
    }
    let (mut input, mut output) = (std::io::stdin().lock(), std::io::stdout().lock());
    let mut problem = None;
    let mut ask = |x: &[f64]| {
        let text: Vec<String> = x.iter().map(|v| format!("{v:.16e}")).collect();
        // A closed pipe is the evaluator's way to stop.
        writeln!(output, "{}", text.join(" ")).and_then(|()| output.flush()).ok()?;
        let mut line = String::new();
        input.read_line(&mut line).ok()?;
        if line.trim().is_empty() {
            return None;
        }
        let value = line.trim().parse();
        if value.is_err() {
            problem = Some("The evaluator sent something that is not a number".to_string());
        }
        value.ok()
    };
    let mut e = Eval::new(&mut ask, dimension, budget, context.clock);
    minimise(&mut e, context.method.as_deref().unwrap_or(METHODS[0]), &mut Rng::new(context.seed))?;
    problem.map_or(Ok(()), Err)
}

#[cfg(test)]
pub(crate) mod tests {
    use super::*;

    pub fn solve(method: &str, n: usize, budget: usize, mut f: impl FnMut(&[f64]) -> f64) -> (f64, usize) {
        let mut count = 0;
        let mut g = |x: &[f64]| {
            assert!(x.len() == n && x.iter().all(|v| (LOW..=HIGH).contains(v)));
            count += 1;
            Some(f(x))
        };
        let mut e = Eval::new(&mut g, n, budget, Clock::new(20.0));
        minimise(&mut e, method, &mut Rng::new(1)).unwrap();
        let best = e.best.1;
        assert!(count <= budget);
        (best, count)
    }

    #[test]
    fn sphere_ellipsoid_and_corner() {
        let sphere = |x: &[f64]| x.iter().map(|v| (v - 1.3) * (v - 1.3)).sum::<f64>();
        let ellipsoid = |x: &[f64]| {
            let n = x.len() as f64;
            x.iter().enumerate().map(|(i, v)| 1e4f64.powf(i as f64 / (n - 1.0)) * (v + 0.7).powi(2)).sum::<f64>()
        };
        let slope = |x: &[f64]| x.iter().enumerate().map(|(i, v)| (i + 1) as f64 * (5.0 - v)).sum::<f64>();
        for method in ["hybrid", "lq-cma-es", "trust", "cma-es"] {
            assert!(solve(method, 5, 2000, sphere).0 < 1e-8, "{method}");
            assert!(solve(method, 5, 3000, ellipsoid).0 < 1e-8, "{method}");
            assert!(solve(method, 5, 2000, slope).0 < 1e-6, "{method}");
        }
        assert!(solve("lshade", 5, 5000, sphere).0 < 1e-6);
    }

    #[test]
    fn odd_objectives_and_budgets() {
        for method in METHODS {
            for n in [1, 2, 3] {
                for budget in [0, 1, 2, 7, 150] {
                    solve(method, n, budget, |_| 1.0);
                    solve(method, n, budget, |_| f64::NAN);
                    solve(method, n, budget, |x| if x[0] > 0.0 { f64::INFINITY } else { -1e300 * x[0] });
                    solve(method, n, budget, |x| x[0].floor());
                }
            }
            // The evaluator may stop at any time.
            let mut left = 40;
            let mut f = |x: &[f64]| {
                left -= 1;
                (left > 0).then(|| x[0] * x[0])
            };
            let mut e = Eval::new(&mut f, 3, 1000, Clock::new(5.0));
            minimise(&mut e, method, &mut Rng::new(2)).unwrap();
            assert!(e.used == 39);
        }
        assert!(minimise(&mut Eval::new(&mut |_| None, 1, 1, Clock::new(1.0)), "x", &mut Rng::new(1)).is_err());
    }
}
