//! Slope scaling for fixed charges (Kim and Pardalos, Operations Research Letters 24,
//! 1999; Crainic, Gendron, Hernu, Journal of Heuristics 10, 2004).
//!
//! A priced integer column that only opens room for continuous ones is replaced by a
//! linear cost on them. The first slope is the one of the linear relaxation, later
//! ones spread the charge over the flow of the last solution. Every solution opens
//! the columns that its flow needs. The program has no rows for the charges, so it is
//! much smaller than the full relaxation.
//!
//! Simplification: other integer columns keep the values of the starting point, and
//! the search restarts near the best slopes instead of using a frequency memory.
use super::dive::finish;
use super::problem::{Completion, Pool, Problem};
use crate::util::{Clock, Rng};

/// `flow <= room * integer + rest`, where the flow is a positive sum of continuous columns.
struct Link {
    flow: Vec<(usize, f64)>,
    integer: usize,
    room: f64,
    rest: f64,
}

impl Link {
    fn amount(&self, x: &[f64]) -> f64 {
        self.flow.iter().map(|&(j, a)| a * x[j]).sum()
    }
}

fn links(p: &Problem) -> Vec<Link> {
    let mut out = Vec::new();
    for i in 0..p.m {
        let mut whole = p.rows.at(i).filter(|e| p.integer[e.0]);
        let (Some((integer, b)), None) = (whole.next(), whole.next()) else { continue };
        if p.cost[integer] <= 0.0 || !p.hi[integer].is_finite() {
            continue;
        }
        // Signs are turned so that the integer column opens room below an upper side.
        let sign = if b < 0.0 { 1.0 } else { -1.0 };
        let side = if b < 0.0 { p.row_hi[i] } else { -p.row_lo[i] };
        let flow: Vec<(usize, f64)> = p.rows.at(i).filter(|e| !p.integer[e.0]).map(|(j, a)| (j, sign * a)).collect();
        if side.is_finite() && !flow.is_empty() && flow.iter().all(|&(j, a)| a > 0.0 && p.lo[j] >= 0.0) {
            out.push(Link { flow, integer, room: b.abs(), rest: side });
        }
    }
    out
}

/// Runs until the slopes settled `restarts` times or the clock ends. `start` gives the integer columns without a charge.
pub fn run(
    p: &Problem,
    start: &[f64],
    mut restarts: usize,
    pool: &mut Pool,
    completion: &mut Option<Completion>,
    clock: &Clock,
    rng: &mut Rng,
) {
    let links = links(p);
    if links.is_empty() {
        return;
    }
    let Some(fresh) = completion.clone() else { return };
    let mut linked = vec![false; p.n];
    let mut x = start.to_vec();
    for l in &links {
        linked[l.integer] = true;
        x[l.integer] = p.hi[l.integer];
    }
    let mut slope: Vec<f64> = links.iter().map(|l| p.cost[l.integer] / l.room).collect();
    let mut last = f64::INFINITY;
    let mut best = (f64::INFINITY, slope.clone());
    let mut quiet = 0;
    while restarts > 0 && !clock.over() {
        let mut cost = p.cost.clone();
        for (l, s) in links.iter().zip(&slope) {
            l.flow.iter().for_each(|&(j, a)| cost[j] += s * a);
        }
        let mut y = x.clone();
        // The slack basis suits the dual method for any slopes, and beat a warm start.
        if !fresh.clone().solve_priced(p, &mut y, &cost, clock) {
            return;
        }
        for j in (0..p.n).filter(|&j| linked[j]) {
            y[j] = p.lo[j];
        }
        for l in &links {
            let need = ((l.amount(&y) - l.rest) / l.room - 1e-9).ceil();
            y[l.integer] = y[l.integer].max(need).min(p.hi[l.integer]);
        }
        let value = p.objective(&y);
        for (l, s) in links.iter().zip(slope.iter_mut()) {
            let flow = l.amount(&y) - l.rest.max(0.0);
            if flow > 1e-9 {
                *s = p.cost[l.integer] * y[l.integer] / flow;
            }
        }
        if value < best.0 {
            best = (value, slope.clone());
        }
        finish(p, y, pool, completion, clock, rng, "slope");
        quiet = if value < last - 1e-9 * last.abs() { 0 } else { quiet + 1 };
        last = last.min(value);
        if quiet > 3 {
            // The slopes settled. Others near the best ones lead to other flows.
            restarts -= 1;
            quiet = 0;
            last = f64::INFINITY;
            let spread = [0.1, 0.3, 0.6][rng.below(3)];
            for (s, b) in slope.iter_mut().zip(&best.1) {
                *s = b * (1.0 + spread * (2.0 * rng.unit() - 1.0));
            }
        }
    }
}
