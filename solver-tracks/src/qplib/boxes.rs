//! Coordinate tabu search for quadratic objectives over a finite box.
//!
//! A move takes one variable to its exact minimiser along the coordinate, or, when
//! tabu search has to climb, to the best other end of its interval. Local optima of
//! nonconvex box problems have most variables at a bound, so this walks over
//! vertices like the one-flip search for binary models (Glover, Lü and Hao 2010).
use super::model::Model;
use crate::util::{Clock, Rng};

pub fn vertex(p: &Model, clock: &Clock, rng: &mut Rng, report: &mut dyn FnMut(&[f64]) -> bool) {
    let n = p.n;
    let mut best = f64::INFINITY;
    let mut top: Option<Vec<f64>> = None;
    while !clock.over() {
        let mut x: Vec<f64> = match &top {
            Some(t) if rng.unit() < 0.7 => t.clone(),
            _ => (0..n).map(|j| if rng.unit() < 0.5 { p.lb[j] } else { p.ub[j] }).collect(),
        };
        if top.is_some() {
            for _ in 0..2 + rng.below(n / 5 + 1) {
                let j = rng.below(n);
                x[j] = p.lb[j] + p.ub[j] - x[j];
            }
        }
        let mut g: Vec<f64> = (0..n).map(|i| p.c[i] + 2.0 * p.qd[i] * x[i] + p.q.row(i).map(|(j, v)| v * x[j]).sum::<f64>()).collect();
        let mut value = p.value(&x);
        let mut until = vec![0usize; n];
        let (mut local, mut last, mut now) = (f64::INFINITY, 0usize, 0usize);
        while now - last < (20 * n).max(500) {
            now += 1;
            if now % 32 == 0 && clock.over() {
                break;
            }
            let (mut pick, mut low, mut to) = (n, f64::INFINITY, 0.0);
            for j in 0..n {
                let d = p.qd[j];
                let f = |t: f64| g[j] * t + d * t * t;
                let mut look = |v: f64| {
                    let t = v - x[j];
                    let step = f(t);
                    if t.abs() > 1e-9 && step < low && (until[j] <= now || value + step < local - 1e-9) {
                        (pick, low, to) = (j, step, v);
                    }
                };
                look(p.lb[j]);
                look(p.ub[j]);
                if d > 0.0 {
                    let v = x[j] - g[j] / (2.0 * d);
                    let v = if p.integer[j] { v.round() } else { v };
                    look(v.max(p.lb[j]).min(p.ub[j]));
                }
            }
            if pick == n {
                until.fill(0);
                last = last.saturating_sub(1);
                continue;
            }
            let t = to - x[pick];
            value += low;
            x[pick] = to;
            g[pick] += 2.0 * p.qd[pick] * t;
            p.q.row(pick).for_each(|(j, v)| g[j] += v * t);
            until[pick] = now + (n / 20).clamp(3, 30) + rng.below(6);
            if value < local - 1e-9 * (1.0 + value.abs()) {
                (local, last) = (value, now);
                if local < best {
                    best = local;
                    report(&x);
                    top = Some(x.clone());
                }
            }
        }
    }
}
