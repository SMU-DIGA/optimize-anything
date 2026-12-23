//! Large neighbourhood search after Godard, Laborie and Nuijten, "Randomized large neighborhood
//! search for cumulative scheduling", ICAPS 2005.
//!
//! The best schedule becomes a partial order schedule (Policella et al. 2004): every unit of a
//! resource passes along a chain of jobs. Jobs of a time window are relaxed, all chains stay among
//! the others, and a short tree search looks for a schedule within the target length.
//! Simplified: branching sets start times in time order with postponement (Le Pape et al. 1994)
//! below precedence and time-table propagation only, and the window size adapts by a fixed rule.
use super::cp::{self, Engine, Windows};
use super::sgs::Shop;
use super::{Best, Instance};
use crate::util::{Clock, Rng};

struct Search<'a> {
    engine: &'a mut Engine,
    arcs: &'a [(u32, u32)],
    end: i32,
    fails: usize,
    noise: &'a [i32],
}

impl Search<'_> {
    /// Schedules in time order. A postponed job waits until its earliest start moves.
    fn go(&mut self, x: &Windows, wait: &[i32], clock: &Clock) -> Option<Vec<i32>> {
        let mut wait = wait.to_vec();
        loop {
            let next = (0..x.est.len()).filter(|&j| x.est[j] < x.lst[j] && wait[j] < x.est[j])
                .min_by_key(|&j| (x.est[j], x.lst[j] + self.noise[j], j));
            let Some(j) = next else {
                // Only postponed jobs are left: no schedule here unless every start is fixed.
                if x.fixed() {
                    return Some(x.est.clone());
                }
                self.fails = self.fails.saturating_sub(1);
                return None;
            };
            let mut child = x.clone();
            child.lst[j] = child.est[j];
            if self.engine.tighten(self.arcs, &mut child, self.end) {
                let found = self.go(&child, &wait, clock);
                if found.is_some() {
                    return found;
                }
            } else {
                self.fails = self.fails.saturating_sub(1);
            }
            if self.fails == 0 || clock.over() {
                return None;
            }
            wait[j] = x.est[j];
        }
    }
}

/// Chains of the resource units among the jobs that stay, as precedence arcs.
fn chains(inst: &Instance, start: &[i32], order: &[usize], loose: &[bool], rng: &mut Rng, out: &mut Vec<(u32, u32)>) {
    for (row, &cap) in inst.req.iter().zip(&inst.cap) {
        if row.iter().fold(0i64, |a, &q| a.saturating_add(q)) <= cap {
            continue;
        }
        if cap > 512 {
            // Too many units to follow: keep the time order instead.
            for &i in order.iter().filter(|&&i| row[i] > 0 && !loose[i]) {
                let after = order.iter().filter(|&&j| row[j] > 0 && !loose[j] && start[j] >= start[i] + inst.dur[i]);
                out.extend(after.map(|&j| (i as u32, j as u32)));
            }
            continue;
        }
        // Last job of every unit, over all jobs and over the staying ones.
        let mut units = vec![(usize::MAX, usize::MAX); cap as usize];
        let shift = rng.below(units.len());
        for &j in order.iter().filter(|&&j| row[j] > 0) {
            let mut left = row[j];
            // Units of the same earlier job first gives fewer arcs.
            let mut favourite = usize::MAX;
            for pass in 0..2 {
                for u in 0..units.len() {
                    if left == 0 {
                        break;
                    }
                    let unit = &mut units[(u + shift) % cap as usize];
                    let ready = unit.0 == usize::MAX || (unit.0 != j && start[unit.0] + inst.dur[unit.0] <= start[j]);
                    if !ready || (pass == 0 && favourite != usize::MAX && favourite != unit.0) {
                        continue;
                    }
                    favourite = unit.0;
                    unit.0 = j;
                    if !loose[j] {
                        if unit.1 != usize::MAX {
                            out.push((unit.1 as u32, j as u32));
                        }
                        unit.1 = j;
                    }
                    left -= 1;
                }
            }
        }
    }
}

pub(crate) fn run(shop: &mut Shop, rng: &mut Rng, best: &mut Best, clock: &Clock) {
    let inst = shop.forward.inst.clone();
    let mirror = shop.backward.inst.clone();
    let n = inst.n;
    let mut engine = Engine::new(&inst);
    let base = [cp::arcs(&inst), cp::arcs(&mirror)];
    let (mut now, mut order) = (best.start.clone(), Vec::new());
    let mut size = (n as f64 * 0.15).clamp(5.0, 20.0);
    let (mut arcs, mut noise) = (Vec::new(), vec![0; n]);
    let mut idle = 0;
    while !best.optimal() && !clock.over() {
        // Every other round looks at the project backwards.
        let back = rng.below(2) == 1;
        let side = if back { &mirror } else { &inst };
        let length = inst.makespan(&now);
        let start: Vec<i32> =
            if back { (0..n).map(|j| length - now[j] - inst.dur[j]).collect() } else { now.clone() };
        shop.order(&now, &mut order);
        if back {
            order.reverse();
            // Keys of the forward order do not sort the mirrored starts.
            order.sort_by_key(|&j| start[j]);
        }
        let count = (size as usize).min(n);
        let from = rng.below(n + count) as i64 - count as i64;
        let mut loose = vec![false; n];
        for (i, &j) in order.iter().enumerate() {
            let inside = (from..from + count as i64).contains(&(i as i64));
            loose[j] = inside || rng.below(n) < count / 8;
        }
        arcs.clear();
        chains(side, &start, &order, &loose, rng, &mut arcs);
        arcs.extend_from_slice(&base[usize::from(back)]);
        let mut place = vec![0u32; n];
        order.iter().enumerate().for_each(|(i, &j)| place[j] = i as u32);
        arcs.sort_unstable_by_key(|&(i, j)| (place[i as usize], place[j as usize]));
        arcs.dedup();
        noise.iter_mut().for_each(|x| *x = rng.below(8) as i32);
        // Schedules of equal length are accepted, they move the search along a plateau.
        let end = if rng.below(3) == 0 { length } else { length - 1 };
        let mut x = Windows::new(side, end);
        let mut found = None;
        let mut search = Search { engine: &mut engine, arcs: &arcs, end, fails: 40, noise: &noise };
        if search.engine.tighten(search.arcs, &mut x, end) {
            found = search.go(&x, &vec![-1; n], clock);
        }
        let exhausted = found.is_none() && search.fails > 0;
        best.schedules += 1;
        size = (if exhausted { size * 1.01 } else if found.is_none() { size * 0.995 } else { size })
            .clamp(4.0, (n as f64 * 0.7).max(4.0));
        idle += 1;
        if let Some(mut s) = found {
            if back {
                (0..n).for_each(|j| s[j] = end - s[j] - inst.dur[j]);
            }
            let next = shop.justify(&mut s);
            if next < length {
                idle = 0;
            }
            if next <= length && inst.feasible(&s) {
                now = s;
                best.offer(&inst, &now, clock);
            }
        }
        if idle > 4000 {
            // Stuck: go on from a perturbed schedule.
            idle = 0;
            shop.order(&now, &mut order);
            for _ in 0..n {
                let i = 1 + rng.below(n.max(2) - 1);
                if i < n && inst.succ[order[i - 1]].binary_search(&order[i]).is_err() {
                    order.swap(i - 1, i);
                }
            }
            shop.decode(&order, false, &mut now);
            shop.justify(&mut now);
        }
    }
}
