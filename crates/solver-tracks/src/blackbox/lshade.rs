//! L-SHADE of Tanabe and Fukunaga, "Improving the search performance of SHADE using linear
//! population size reduction", CEC 2014, with the parameters of the paper.
//!
//! One deviation: the paper starts with 18 D members for 10000 D evaluations. Here the first
//! population is at most a twentieth of the budget, else a short run would never leave it.
use super::{Eval, HIGH, LOW};
use crate::util::Rng;

const MEMORY: usize = 6;

pub(crate) fn run(e: &mut Eval, rng: &mut Rng) {
    let n = e.dimension;
    let most = (18 * n).min(e.budget / 20).max(8);
    let least = 4;
    let mut crowd: Vec<(Vec<f64>, f64)> = Vec::with_capacity(most);
    for _ in 0..most {
        let mut x: Vec<f64> = (0..n).map(|_| LOW + (HIGH - LOW) * rng.unit()).collect();
        let Some(y) = e.call(&mut x) else { return };
        crowd.push((x, y));
    }
    let mut archive: Vec<Vec<f64>> = Vec::new();
    // Memory of crossover rates, negative for the terminal value, and of scale factors.
    let (mut rates, mut scales, mut slot) = ([0.5; MEMORY], [0.5; MEMORY], 0);
    loop {
        crowd.sort_by(|a, b| a.1.total_cmp(&b.1));
        let size = crowd.len();
        let top = ((size as f64 * 0.11).round() as usize).clamp(2, size);
        let mut won: Vec<(f64, f64, f64)> = Vec::new();
        let mut next = crowd.clone();
        for i in 0..size {
            let k = rng.below(MEMORY);
            let cr = if rates[k] < 0.0 { 0.0 } else { (rates[k] + 0.1 * rng.normal()).clamp(0.0, 1.0) };
            let f = loop {
                let f = scales[k] + 0.1 * (std::f64::consts::PI * (rng.unit() - 0.5)).tan();
                if f > 0.0 {
                    break f.min(1.0);
                }
            };
            let best = &crowd[rng.below(top)].0;
            let a = loop {
                let a = rng.below(size);
                if a != i {
                    break a;
                }
            };
            let b = loop {
                let b = rng.below(size + archive.len());
                if b != i && b != a {
                    break b;
                }
            };
            let other = if b < size { &crowd[b].0 } else { &archive[b - size] };
            let force = rng.below(n);
            let old = &crowd[i].0;
            let mut x: Vec<f64> = (0..n).map(|j| {
                if j != force && rng.unit() >= cr {
                    return old[j];
                }
                let v = old[j] + f * (best[j] - old[j]) + f * (crowd[a].0[j] - other[j]);
                // Halfway to the bound that was passed.
                if v < LOW { (LOW + old[j]) / 2.0 } else if v > HIGH { (HIGH + old[j]) / 2.0 } else { v }
            }).collect();
            let Some(y) = e.call(&mut x) else { return };
            if y <= crowd[i].1 {
                if y < crowd[i].1 {
                    won.push(((crowd[i].1 - y).min(1e300), cr, f));
                    archive.push(old.clone());
                }
                next[i] = (x, y);
            }
        }
        crowd = next;
        let total: f64 = won.iter().map(|w| w.0 / won.len() as f64).sum();
        if total > 0.0 {
            // Weighted Lehmer means, weights by improvement.
            let mean = |g: fn(&(f64, f64, f64)) -> f64| {
                let (a, b) = won.iter().fold((0.0, 0.0), |(a, b), w| (a + w.0 / total * g(w) * g(w), b + w.0 / total * g(w)));
                if b > 0.0 { a / b } else { 0.0 }
            };
            let terminal = rates[slot] < 0.0 || won.iter().all(|w| w.1 == 0.0);
            rates[slot] = if terminal { -1.0 } else { mean(|w| w.1) };
            scales[slot] = mean(|w| w.2).clamp(1e-3, 1.0);
            slot = (slot + 1) % MEMORY;
        }
        let done = e.used as f64 / e.budget.max(1) as f64;
        let want = (most as f64 + (least as f64 - most as f64) * done).round() as usize;
        crowd.sort_by(|a, b| a.1.total_cmp(&b.1));
        crowd.truncate(want.max(least));
        let room = (crowd.len() as f64 * 2.6) as usize;
        while archive.len() > room {
            let k = rng.below(archive.len());
            archive.swap_remove(k);
        }
    }
}
