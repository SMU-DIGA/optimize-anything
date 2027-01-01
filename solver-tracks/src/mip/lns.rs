//! Large neighbourhood search with branch and cut on the open part.
//!
//! Neighbourhoods: RENS around the relaxation (Berthold 2014), and around the incumbent
//! RINS (Danna, Rothberg, Le Pape 2005), random columns, and columns linked by common rows (as in Shaw 1998). Fixed columns leave the
//! problem, and a small tree with its own cuts searches the rest. The number of free
//! columns follows the outcome: it grows when a tree is exhausted and shrinks when it
//! hits its node limit.
use super::fix::Domain;
use super::presolve::presolve;
use super::problem::{Completion, Pool, Problem};
use super::tree::{Costs, Lift, Main, Part, Tools, Tree};
use crate::util::{Clock, Rng};

pub struct Memory {
    /// Free columns, one number per kind of neighbourhood: they get hard at very different sizes.
    free: [f64; 4],
    /// Share of the integer columns that a dive fixes before a tree takes over.
    pub rate: f64,
    round: usize,
    /// The kind that has just found a better plan. It gets another turn.
    stay: Option<usize>,
    /// Branching costs of the main tree.
    pub costs: Option<Costs>,
}

impl Memory {
    /// Neighbourhoods grow when their tree was exhausted and shrink otherwise.
    pub fn learn(&mut self, end: End) {
        self.rate = match end {
            End::Trivial => 0.75 * self.rate,
            End::Exhausted => 0.9 * self.rate,
            End::Limit => 1.0 - 0.8 * (1.0 - self.rate),
        }
        .clamp(0.2, 0.98);
    }

    pub fn new() -> Self {
        Self { free: [40.0; 4], rate: 0.7, round: 0, stay: None, costs: None }
    }
}

/// How a neighbourhood ended.
#[derive(Clone, Copy, PartialEq, Eq)]
pub enum End {
    /// Nothing to search was left, or the root alone settled it.
    Trivial,
    Exhausted,
    Limit,
}

/// Searches the part of the problem that the domain leaves open.
#[allow(clippy::too_many_arguments)]
pub fn search(
    p: &Problem,
    d: &Domain,
    pool: &mut Pool,
    completion: &mut Option<Completion>,
    nodes: usize,
    clock: &Clock,
    rng: &mut Rng,
    source: &'static str,
    costs: Option<&Costs>,
) -> End {
    let Some((part, kept)) = p.restrict(&d.lo, &d.hi) else { return End::Trivial };
    let shift = (0..p.n).filter(|&j| d.lo[j] >= d.hi[j]).map(|j| p.cost[j] * d.lo[j]).sum();
    let mut outer = Main { p, pool, completion, source };
    let mut sink = Part { outer: &mut outer, kept: &kept, point: d.lo.clone(), shift };
    let Ok(reduced) = presolve(&part.model(), clock) else { return End::Trivial };
    let Ok(mut small) = Problem::new(&reduced.model, clock) else { return End::Trivial };
    small.whole.iter_mut().zip(&reduced.implied).for_each(|(w, &i)| *w |= i);
    let mut tree = Tree::new(&small, true);
    if let Some(c) = costs {
        let origin: Vec<usize> = reduced.columns().iter().map(|&k| kept[k]).collect();
        tree.inherit(c, &origin);
    }
    let mut lift = Lift { outer: &mut sink, reduced: &reduced };
    tree.run(&mut Tools { sink: &mut lift, clock: *clock, rng, nodes });
    match (tree.done(), tree.nodes) {
        (true, 0 | 1) => End::Trivial,
        (true, _) => End::Exhausted,
        _ => End::Limit,
    }
}

/// RENS (Berthold 2014) for the first point: a part of the columns that are integral in
/// the relaxation is fixed, a tree searches the rest. A conflict only skips a column.
pub fn first(p: &Problem, root: &[f64], share: f64, pool: &mut Pool, completion: &mut Option<Completion>, clock: &Clock, rng: &mut Rng) {
    let mut d = Domain::new(p);
    let mut order: Vec<usize> =
        (0..p.n).filter(|&j| p.integer[j] && p.lo[j] < p.hi[j] && (root[j] - root[j].round()).abs() < 1e-7).collect();
    rng.shuffle(&mut order);
    order.truncate((order.len() as f64 * share) as usize);
    for j in order {
        let v = root[j].round().clamp(d.lo[j], d.hi[j]);
        let mark = d.mark();
        if !d.narrow(j, v, v) {
            d.undo(mark);
        }
    }
    search(p, &d, pool, completion, 2000, clock, rng, "rens", None);
}

/// One neighbourhood of the incumbent, `root` is a solution of the relaxation. Returns false when there is nothing to do.
pub fn round(
    p: &Problem,
    root: &[f64],
    memory: &mut Memory,
    pool: &mut Pool,
    completion: &mut Option<Completion>,
    clock: &Clock,
    rng: &mut Rng,
) -> bool {
    let Some(x) = pool.incumbent() else { return false };
    let mut d = Domain::new(p);
    let open: Vec<usize> = (0..p.n).filter(|&j| p.integer[j] && p.lo[j] < p.hi[j]).collect();
    if open.is_empty() {
        return false;
    }
    if memory.round == 0 {
        memory.free = [0.1 * open.len() as f64; 4].map(|v| v.max(40.0));
    }
    memory.round += 1;
    let kind = memory.stay.take().unwrap_or(memory.round % 4);
    let (before, begun) = (pool.top().map_or(f64::INFINITY, |b| b.objective), clock.elapsed());
    let want = (memory.free[kind].ceil() as usize).min(open.len());
    let mut free = vec![false; p.n];
    let mut count = 0;
    let mut add = |j: usize, free: &mut Vec<bool>| {
        if p.integer[j] && !free[j] {
            free[j] = true;
            count += 1;
        }
        count
    };
    match kind {
        // Columns where the relaxation disagrees, as many as fit, then random ones.
        0 => {
            let mut order: Vec<(f64, usize)> = open.iter().map(|&j| (-(x[j] - root[j]).abs() + 0.3 * rng.unit(), j)).collect();
            order.sort_by(|a, b| a.0.total_cmp(&b.0));
            for &(_, j) in order.iter().take(want) {
                add(j, &mut free);
            }
        }
        // Columns that the relaxation leaves fractional (RENS). The incumbent plays no part, so this
        // also works from a poor one.
        3 => {
            let mut order: Vec<(f64, usize)> = open.iter().map(|&j| (-(root[j] - root[j].round()).abs() + 0.1 * rng.unit(), j)).collect();
            order.sort_by(|a, b| a.0.total_cmp(&b.0));
            for &(_, j) in order.iter().take(want) {
                add(j, &mut free);
            }
        }
        // Rows around a random column.
        1 if p.m > 0 => {
            let mut queue = vec![open[rng.below(open.len())]];
            let mut next = 0;
            let mut seen = vec![false; p.m];
            'grow: while next < queue.len() {
                let j = queue[next];
                next += 1;
                let (start, len) = (p.cols.start[j], p.cols.len(j));
                for k in 0..len {
                    let i = p.cols.index[start + (k + next) % len] as usize;
                    if std::mem::replace(&mut seen[i], true) {
                        continue;
                    }
                    let (begin, size) = (p.rows.start[i], p.rows.len(i));
                    let shift = rng.below(size);
                    for e in 0..size.min(60) {
                        let c = p.rows.index[begin + (shift + e) % size] as usize;
                        if add(c, &mut free) >= want {
                            break 'grow;
                        }
                        queue.push(c);
                    }
                }
            }
        }
        _ => {
            for _ in 0..2 * want {
                if add(open[rng.below(open.len())], &mut free) >= want {
                    break;
                }
            }
        }
    }
    let mut fixed = true;
    for &j in &open {
        if !free[j] && d.lo[j] < d.hi[j] && kind == 3 {
            let v = root[j].round().clamp(d.lo[j], d.hi[j]);
            let mark = d.mark();
            if !d.narrow(j, v, v) {
                d.undo(mark);
            }
        } else if !free[j] && d.lo[j] < d.hi[j] {
            fixed &= d.narrow(j, x[j], x[j]);
            if !fixed {
                break;
            }
        }
    }
    if !fixed {
        // Rounding in the propagation can reject the incumbent. A smaller part is freed next time.
        memory.free[kind] = (memory.free[kind] * 0.9).max(5.0);
        return true;
    }
    // No neighbourhood may use up the turn of all the others.
    let cap = 0.015 * clock.limit();
    let end = search(p, &d, pool, completion, 300, &clock.slice(cap / clock.left().max(1e-9)), rng, "lns", memory.costs.as_ref());
    let slow = clock.elapsed() - begun > 0.9 * cap;
    if pool.top().is_some_and(|b| b.objective < before) {
        memory.stay = Some(kind);
    }
    memory.free[kind] = match end {
        End::Trivial => memory.free[kind] * 2.0,
        End::Exhausted => memory.free[kind] * 1.3,
        End::Limit => memory.free[kind] * if slow { 0.5 } else { 0.85 },
    }
    .clamp(8.0, open.len().max(8) as f64);
    true
}
