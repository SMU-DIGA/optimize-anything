//! Exchange search on the integer columns, with the continuous part solved exactly.
//!
//! The row prices of the completed point give reduced costs for the integer columns,
//! as in the subproblem of Benders decomposition (1962). A short tournament prefers
//! changes with a promising reduced cost, broken pure integer rows are repaired by
//! one or two further changes, and a warm simplex evaluates the result. Worse points are
//! accepted with the threshold rule of Dueck and Scheuer (1990) at a small level.
use super::problem::{Completion, Pool, Problem};
use super::state::State;
use crate::util::{Clock, Rng};

pub fn run(p: &Problem, start: &[f64], pool: &mut Pool, completion: &mut Completion, clock: &Clock, rng: &mut Rng) {
    let open: Vec<u32> = (0..p.n as u32).filter(|&j| p.integer[j as usize] && p.lo[j as usize] < p.hi[j as usize]).collect();
    if open.is_empty() {
        return;
    }
    let pure: Vec<bool> = (0..p.m).map(|i| p.rows.at(i).all(|e| p.integer[e.0])).collect();
    let mut x = start.to_vec();
    if !completion.solve(p, &mut x, clock) {
        return;
    }
    let mut current = p.objective(&x);
    let mut best = current;
    let mut reduced = completion.reduced(p);
    let mut s = State::new(p, x.clone());
    let mut tabu = vec![0usize; p.n];
    let mut step = 0;
    while !clock.over() {
        step += 1;
        let mut changed: Vec<(usize, f64)> = Vec::new();
        let mut pick: Option<(f64, usize, f64)> = None;
        for _ in 0..1 + rng.below(24) {
            let j = open[rng.below(open.len())] as usize;
            if tabu[j] > step {
                continue;
            }
            let up = s.x[j] < p.hi[j] && (s.x[j] <= p.lo[j] || reduced[j] < 0.0);
            let to = if up { s.x[j] + 1.0 } else { s.x[j] - 1.0 };
            let gain = reduced[j] * (to - s.x[j]);
            if pick.is_none_or(|b| gain < b.0) {
                pick = Some((gain, j, to));
            }
        }
        let Some((_, j, to)) = pick else { continue };
        changed.push((j, s.x[j]));
        s.apply(j, to);
        for _ in 0..3 {
            let broken = s.violated.items.iter().map(|&i| i as usize).find(|&i| pure[i]);
            let Some(i) = broken else { break };
            let upper = s.activity[i] > p.row_hi[i];
            let side = if upper { p.row_hi[i] } else { p.row_lo[i] };
            let mut pick: Option<(f64, usize, f64)> = None;
            let (len, offset) = (p.rows.len(i), rng.below(p.rows.len(i)));
            let tries = 1 + rng.below(40);
            for k in 0..len.min(300) {
                let e = p.rows.start[i] + (offset + k) % len;
                let (c, a) = (p.rows.index[e] as usize, p.rows.value[e]);
                let to = s.tight(i, c, a, side, upper);
                if to == s.x[c] || changed.iter().any(|h| h.0 == c) {
                    continue;
                }
                let gain = reduced[c] * (to - s.x[c]);
                if pick.is_none_or(|b| gain < b.0) {
                    pick = Some((gain, c, to));
                }
                if k > tries && pick.is_some() {
                    break;
                }
            }
            let Some((_, c, to)) = pick else { break };
            changed.push((c, s.x[c]));
            s.apply(c, to);
        }
        let mut accepted = false;
        if !s.violated.items.iter().any(|&i| pure[i as usize]) {
            let mut y = s.x.clone();
            if completion.solve(p, &mut y, clock) {
                let value = p.objective(&y);
                let slack = 2e-4 * current.abs() * rng.unit();
                if value < current + slack {
                    accepted = true;
                    current = value;
                    s.reset(y);
                    reduced = completion.reduced(p);
                    if value < best - 1e-7 * best.abs().max(1.0) && s.violated.items.is_empty() {
                        best = value;
                        pool.offer(&s.x, "exchange");
                    }
                }
            }
        }
        for &(c, old) in changed.iter().rev() {
            tabu[c] = step + 2 + rng.below(10);
            if !accepted {
                s.apply(c, old);
            }
        }
    }
}
