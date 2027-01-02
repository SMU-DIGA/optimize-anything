//! Linear relaxation, guided dives and neighbourhoods of the incumbent.
//!
//! Diving with propagation and warm dual simplex (survey in Berthold, "Primal
//! heuristics for mixed integer programs", 2006). Each round fixes the most integral
//! part of the columns, propagates and solves again. RINS (Danna, Rothberg, Le Pape
//! 2005) fixes the columns where incumbent and relaxation agree, RENS-like dives
//! start from the relaxation alone.
//!
//! Most dives stop at a share of fixed columns and leave the rest to a small tree, as
//! the neighbourhoods of HiGHS do (`HighsPrimalHeuristics.cpp`, idea only).
use super::bound::Relaxation;
use super::fix::{locks, repair, Domain};
use super::{lns, local};
use super::problem::{Completion, Pool, Problem};
use super::simplex::Status;
use super::state::State;
use crate::util::{Clock, Rng};

/// Offers a point after lifting it. The continuous part is completed when needed. True if it became a plan.
pub fn finish(p: &Problem, mut x: Vec<f64>, pool: &mut Pool, completion: &mut Option<Completion>, clock: &Clock, rng: &mut Rng, source: &'static str) -> bool {
    let mut s = State::new(p, x.clone());
    if !s.violated.items.is_empty() {
        // The repair in decimals may close what is left by the tolerance of the program.
        if s.violated.items.len() < 1000 && pool.offer(&x, source) {
            return true;
        }
        if let Some(c) = completion {
            if c.solve(p, &mut x, clock) {
                s.reset(x.clone());
            }
        }
    }
    if !s.violated.items.is_empty() {
        return pool.offer(&x, source);
    }
    let mut taken = pool.offer(&s.x, source);
    if !taken && completion.as_mut().is_some_and(|c| c.solve(p, &mut x, clock)) {
        // Exact values of the other columns may close the rows that the point only nearly keeps.
        taken = pool.offer(&x, source);
        s.reset(x);
    }
    if s.lift(rng, &|| clock.over()) {
        s.refresh();
        let mut x = s.x.clone();
        if completion.as_mut().is_some_and(|c| c.solve(p, &mut x, clock)) {
            s.reset(x);
        }
        taken |= pool.offer(&s.x, source);
    }
    taken
}

pub struct Plan<'a> {
    /// Columns fixed first where this point agrees with the relaxation.
    pub incumbent: Option<&'a [f64]>,
    /// Share of the open columns fixed per round.
    pub share: f64,
    /// Fractions go to the side that no row blocks, if there is one.
    pub safe: Option<&'a [(u32, u32)]>,
    /// A tree takes over once this share of the integer columns is fixed.
    pub stop: Option<f64>,
    /// Chance that a column is rounded by its fraction instead of to the nearest value.
    pub random: f64,
}

/// One dive. Returns a point that still violates rows when it failed. Bounds of the program are left changed.
#[allow(clippy::too_many_arguments)]
pub fn dive(
    p: &Problem,
    r: &mut Relaxation,
    plan: &Plan,
    memory: &mut lns::Memory,
    pool: &mut Pool,
    completion: &mut Option<Completion>,
    clock: &Clock,
    rng: &mut Rng,
) -> Option<Vec<f64>> {
    let mut d = Domain::new(p);
    let mut failures = 0usize;
    let mut x: Vec<f64> = r.root.clone();
    // Trail marks at the start of the rounds that still hold.
    let mut stack: Vec<usize> = Vec::new();
    let mut agree = plan.incumbent;
    let total = (0..p.n).filter(|&j| p.integer[j] && p.lo[j] < p.hi[j]).count() as f64;
    loop {
        let random = if failures > 0 { plan.random.max(0.2) } else { plan.random };
        let mut open: Vec<(f64, u32, f64)> = Vec::new();
        let mut fractional = 0;
        for j in 0..p.n {
            if p.integer[j] && d.lo[j] < d.hi[j] {
                let v = x[j].clamp(d.lo[j], d.hi[j]);
                let near = v.round();
                let whole = (v - near).abs() < 1e-7;
                fractional += usize::from(!whole);
                let side = plan.safe.filter(|_| !whole).map_or((1, 1), |l| l[j]);
                let to = if side.0 == 0 {
                    v.ceil()
                } else if side.1 == 0 {
                    v.floor()
                } else if !whole && rng.unit() < random { v.floor() + f64::from(u8::from(rng.unit() < v - v.floor())) } else { near };
                // Columns away from their lower bound come first, because a zero says less.
                let zero = if to == d.lo[j] { 0.4 } else { 0.0 };
                open.push(((v - to).abs() + zero + 1e-6 * rng.unit() - 0.5 * r.heat[j], j as u32, to));
            }
        }
        if open.is_empty() {
            break;
        }
        if clock.over() {
            return None;
        }
        if plan.stop.is_some_and(|s| open.len() as f64 <= (1.0 - s) * total) {
            let end = lns::search(p, &d, pool, completion, 200, clock, rng, "dive+tree", memory.costs.as_ref());
            memory.learn(end);
            return None;
        }
        let share = (plan.share / (1.0 + 0.4 * failures as f64)).max(0.02);
        let mut count = ((open.len() as f64 * share).ceil() as usize).max(1);
        if let Some(y) = agree.take() {
            open.retain(|e| (y[e.1 as usize] - r.root[e.1 as usize]).abs() < 1e-6);
            count = open.len();
        } else if fractional == 0 {
            count = open.len();
        }
        let order = |a: &(f64, u32, f64), b: &(f64, u32, f64)| a.0.total_cmp(&b.0);
        if count < open.len() {
            open.select_nth_unstable_by(count, order);
            open.truncate(count);
        }
        open.sort_unstable_by(order);
        let start = d.mark();
        let mut marks = Vec::new();
        let mut failed = false;
        for &(_, j, to) in &open {
            let j = j as usize;
            if d.lo[j] == d.hi[j] {
                continue;
            }
            let v = to.clamp(d.lo[j], d.hi[j]);
            let here = d.mark();
            marks.push(here);
            if d.narrow(j, v, v) {
                continue;
            }
            d.undo(here);
            let (lo, hi) = if v > d.lo[j] { (d.lo[j], v - 1.0) } else { (v + 1.0, d.hi[j]) };
            if !d.narrow(j, lo, hi) {
                // The domain was empty before this column. Half of the batch is kept, and
                // the column comes earlier next time, as in weighted degree rules.
                r.heat[j] += 1.0;
                let keep = marks.len() / 2;
                d.undo(marks[keep]);
                failed = keep == 0;
                break;
            }
        }
        let mut status = Status::Infeasible;
        if !failed {
            for j in 0..p.n {
                r.lp.set_bounds(j, d.lo[j], d.hi[j]);
            }
            status = r.lp.solve(clock, usize::MAX);
        }
        if status == Status::Infeasible {
            failures += 1;
            if failures > 25 {
                // Rounds what is left and hands the point to the walk.
                let y: Vec<f64> = (0..p.n).map(|j| if p.integer[j] { x[j].round() } else { x[j] }.clamp(d.lo[j], d.hi[j])).collect();
                let (y, _) = repair(p, y, 20_000, clock, rng);
                return if finish(p, y.clone(), pool, completion, clock, rng, "dive+walk") { None } else { Some(y) };
            }
            // Back over more rounds each time. The solution of the program there is not
            // recomputed, the last one still serves as a guide.
            let mut back = start;
            for _ in 0..failures.div_ceil(2) {
                back = stack.pop().unwrap_or(back);
            }
            d.undo(back);
            continue;
        }
        if status == Status::Limit && !r.lp.feasible {
            return None;
        }
        stack.push(start);
        x = r.lp.values();
    }
    for j in 0..p.n {
        x[j] = if p.integer[j] { d.lo[j] } else { x[j].clamp(p.lo[j], p.hi[j]) };
    }
    if finish(p, x.clone(), pool, completion, clock, rng, "dive") {
        None
    } else {
        Some(x)
    }
}

/// One dive and, if it fails, a local search from where it ended.
#[allow(clippy::too_many_arguments)]
pub fn round(p: &Problem, r: &mut Relaxation, round: usize, memory: &mut lns::Memory, pool: &mut Pool, completion: &mut Option<Completion>, clock: &Clock, rng: &mut Rng) {
    let known = pool.incumbent();
    let share = [0.1, 0.2, 0.05, 0.1, 0.03][round % 5];
    let near = round % 2 == 1;
    let locks = locks(p);
    if round == 0 {
        // Plain rounding away from the rows (simple rounding), then the continuous part.
        let x = (0..p.n)
            .map(|j| {
                let v = r.root[j].clamp(p.lo[j], p.hi[j]);
                match (p.integer[j], locks[j]) {
                    (false, _) => v,
                    (_, (0, _)) => (v - 1e-7).ceil(),
                    (_, (_, 0)) => (v + 1e-7).floor(),
                    _ => v.round(),
                }
            })
            .collect();
        finish(p, x, pool, completion, clock, rng, "rounding");
    }
    if known.is_none() && round % 3 == 2 {
        let share = [0.9, 0.6, 1.0, 0.3][round / 3 % 4];
        return lns::first(p, &r.root, share, pool, completion, &clock.slice(0.5), rng);
    }
    let safe = Some(locks.as_slice()).filter(|_| round % 3 != 1);
    // Every fourth dive goes down to a leaf on its own.
    let stop = (round % 4 != 3).then_some(memory.rate);
    let plan = Plan { stop, incumbent: known.as_deref().filter(|_| near), share, safe, random: if round < 2 { 0.0 } else { 0.2 } };
    if let Some(x) = dive(p, r, &plan, memory, pool, completion, clock, rng) {
        local::search(p, x, pool, completion, &clock.slice(0.2), rng);
    }
}
