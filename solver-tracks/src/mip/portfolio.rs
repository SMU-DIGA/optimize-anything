//! Shares of the time for the methods of this module.
//!
//! Short feasibility rounds come first, then the root of the branch and cut, then dives,
//! neighbourhoods, exchanges, local search and the tree in turn. The slot of a part grows while it improves the
//! incumbent and shrinks to a third of the common size when it does not.
use super::bound::Relaxation;
use super::problem::{Completion, Pool, Problem};
use super::presolve::presolve;
use super::simplex::Status;
use super::state::State;
use super::tree::{Costs, Main, Part, Sink, Tools, Tree};
use super::{dive, exchange, fix, jump, lns, local, slope};
use crate::mps::Model;
use crate::util::{Clock, Rng};

fn value(pool: &Pool) -> f64 {
    pool.top().map_or(f64::INFINITY, |b| b.objective)
}

/// The tree, on the whole problem or, after a restart, on the columns that reduced costs left open.
struct Climb<'p> {
    tree: Tree<'p>,
    /// Open columns, a point with the values of the others, and their cost.
    frame: Option<(Vec<usize>, Vec<f64>, f64)>,
}

impl<'p> Climb<'p> {
    #[allow(clippy::too_many_arguments)]
    fn run(&mut self, p: &Problem, offset: f64, pool: &mut Pool, completion: &mut Option<Completion>, clock: Clock, nodes: usize, rng: &mut Rng) {
        let mut main = Main { p, pool, completion, source: "branch-and-cut" };
        let mut shift = 0.0;
        if let Some((kept, point, cost)) = &self.frame {
            shift = *cost;
            let mut part = Part { outer: &mut main, kept, point: point.clone(), shift };
            self.tree.run(&mut Tools { sink: &mut part, clock, rng, nodes });
        } else {
            self.tree.run(&mut Tools { sink: &mut main, clock, rng, nodes });
        }
        let stats = self.tree.stats(offset + shift);
        pool.publish(|b| drop(b.stats.insert("tree".into(), stats)));
    }

    /// Starts again from a smaller root when the incumbent has fixed enough. The old tree is lost, its bounds are not.
    fn restart(&mut self, p: &'p Problem, pool: &mut Pool, completion: &mut Option<Completion>) -> bool {
        let limit = Main { p, pool, completion, source: "" }.limit();
        let old = self.frame.as_ref().map_or(0.0, |f| f.2);
        if self.tree.nodes > 1000 {
            return false;
        }
        let Some((lo, hi)) = self.tree.shrunk(limit - old) else { return false };
        let (lo, hi) = match &self.frame {
            None => (lo, hi),
            Some((kept, point, _)) => {
                let (mut a, mut b) = (point.clone(), point.clone());
                for (k, &j) in kept.iter().enumerate() {
                    (a[j], b[j]) = (lo[k], hi[k]);
                }
                (a, b)
            }
        };
        let Some((part, kept)) = p.restrict(&lo, &hi) else { return false };
        let shift = (0..p.n).filter(|&j| lo[j] >= hi[j]).map(|j| p.cost[j] * lo[j]).sum();
        // Each restart drops a fifth of the columns, so what is never freed stays below a few copies.
        let costs = self.costs(p);
        let known = self.tree.bound() + old - shift;
        self.tree = Tree::new(Box::leak(Box::new(part)), false);
        self.tree.known = if known < f64::INFINITY { known } else { f64::NEG_INFINITY };
        self.tree.inherit(&costs, &kept);
        self.frame = Some((kept, lo, shift));
        true
    }

    /// What the tree knows about branching, on all columns.
    fn costs(&self, p: &Problem) -> Costs {
        match &self.frame {
            None => self.tree.costs().clone(),
            Some((kept, ..)) => self.tree.costs().spread(p.n, kept),
        }
    }

    /// Root solution on all columns.
    fn root(&self, p: &Problem) -> Option<Vec<f64>> {
        let root = self.tree.root();
        match &self.frame {
            _ if root.is_empty() => None,
            None => Some(root.to_vec()),
            Some((kept, point, _)) => {
                let mut x = point.clone();
                kept.iter().zip(root).for_each(|(&j, &v)| x[j] = v);
                debug_assert_eq!(x.len(), p.n);
                Some(x)
            }
        }
    }
}

const PARTS: [&str; 9] = ["dives", "neighbourhoods", "exchange", "local search", "tree", "start", "slope", "root", "rounding"];

/// Solution of the relaxation when its values are all that is needed: without integrality a presolve can
/// remove far more, but nothing in the tree could start from what is left.
fn values(small: &Model, clock: &Clock) -> Option<Vec<f64>> {
    let mut plain = small.clone();
    plain.integer.fill(false);
    let reduced = presolve(&plain, clock).ok()?;
    let mut lp = Relaxation::new(&reduced.model).lp;
    (lp.solve(clock, usize::MAX) == Status::Optimal).then(|| reduced.restore(&lp.values()))
}

/// The search for a first point on the original model. Presolve keeps one best point and may drop all the easy ones,
/// so the quick searches can succeed here where they fail on the reduced model.
pub struct Outside {
    p: Problem,
    completion: Option<Completion>,
    round: usize,
}

impl Outside {
    pub fn new(model: &Model, clock: &Clock) -> Option<Self> {
        let p = Problem::new(model, clock).ok()?;
        let mut completion = Completion::new(&p);
        if let Some(c) = &mut completion {
            c.spare(&p);
        }
        Some(Self { p, completion, round: 0 })
    }

    /// One quick look at the original model before the presolve.
    pub fn glance(&mut self, pool: &mut Pool, clock: &Clock, rng: &mut Rng) {
        let Self { p, completion, .. } = self;
        fix::rounds(p, pool, completion, None, 0..1, &clock.slice(0.5), rng);
        if pool.top().is_none() && !clock.over() {
            let (x, done) = jump::descend(p, jump::start(p, 0, rng), 20_000_000, clock, rng);
            if done {
                dive::finish(p, x, pool, completion, clock, rng, "jump");
            }
        }
    }

    /// True once there is a point.
    fn run(&mut self, pool: &mut Pool, clock: &Clock, rng: &mut Rng) -> bool {
        let Self { p, completion, round } = self;
        pool.outside(|pool| {
            while pool.top().is_none() && !clock.over() {
                let (k, share) = (*round / 2, clock.slice(0.5));
                if *round % 2 == 0 {
                    fix::rounds(p, pool, completion, None, 2 * k..2 * k + 2, &share, rng);
                } else {
                    let (x, _) = jump::descend(p, jump::start(p, k, rng), 100_000_000, &share, rng);
                    if !dive::finish(p, x.clone(), pool, completion, clock, rng, "jump") {
                        local::search(p, x, pool, completion, &clock.slice(0.5), rng);
                    }
                }
                *round += 1;
            }
            pool.top().is_some()
        })
    }
}

/// Carries a point of the original model over to the reduced one. False if there is no feasible point near it.
pub fn settle(p: &Problem, pool: &mut Pool, completion: &mut Option<Completion>, clock: &Clock, rng: &mut Rng) -> bool {
    let Some(mut x) = pool.projected() else { return false };
    let clean = |x: &[f64]| State::new(p, x.to_vec()).violated.items.is_empty();
    let inside = |x: &[f64]| (0..p.n).all(|j| x[j] >= p.lo[j] && x[j] <= p.hi[j] && (!p.integer[j] || x[j] == x[j].round()));
    for j in 0..p.n {
        x[j] = if p.integer[j] { x[j].round() } else { x[j] }.clamp(p.lo[j], p.hi[j]);
    }
    if !clean(&x) {
        (x, _) = fix::repair(p, x, 50_000, clock, rng);
        if let (false, Some(c)) = (clean(&x), completion.as_mut()) {
            c.solve(p, &mut x, clock);
        }
    }
    if !inside(&x) || !clean(&x) {
        return false;
    }
    // The repaired point may be the better one.
    pool.offer(&x, "fix-propagate-repair");
    pool.place(x);
    true
}

/// `small` is the model behind `p`, `model` the original one.
pub fn run(model: &Model, small: &Model, p: &Problem, pool: &mut Pool, completion: &mut Option<Completion>, clock: &Clock, rng: &mut Rng) {
    // Seconds per part, for the statistics.
    let mut spent = [0.0; 9];
    let mut mark = clock.elapsed();
    let mut lap = |k: usize, pool: &mut Pool| {
        let now = clock.elapsed();
        spent[k] += now - std::mem::replace(&mut mark, now);
        let list: serde_json::Map<_, _> = PARTS.iter().zip(&spent).map(|(n, &v)| (n.to_string(), v.into())).collect();
        pool.publish(|b| drop(b.stats.insert("seconds".into(), list.into())));
    };
    let mut x = pool.incumbent().unwrap_or_default();
    if x.is_empty() {
        // Short turns of all methods, each round twice as long, until there is a plan. They end after a quarter of the
        // time in any case: on some models only the later parts find a plan, and late.
        let phase = clock.slice(((0.23 * clock.limit() - clock.elapsed()) / clock.left().max(1e-9)).clamp(0.02, 1.0));
        for k in 0..5 {
            let share = |s: f64| phase.slice((s * f64::from(1u32 << k) * clock.left() / phase.left().max(1e-9)).min(1.0));
            if let Some(y) = fix::rounds(p, pool, completion, None, 2 * k..2 * k + 2, &share(0.01), rng) {
                x = y;
            }
            if pool.top().is_some() {
                break;
            }
            let (y, done) = jump::descend(p, jump::start(p, k, rng), 100_000_000 << k, &share(0.006), rng);
            if !(done || completion.is_some()) || !dive::finish(p, y.clone(), pool, completion, &share(0.006), rng, "jump") {
                local::search(p, y.clone(), pool, completion, &share(0.006), rng);
            }
            if x.is_empty() {
                x = y;
            }
            if pool.top().is_some() || phase.over() {
                break;
            }
        }
    }
    if pool.top().is_some() {
        // An early plan is often a poor one. All rules get a turn, and a walk from the best point.
        fix::rounds(p, pool, completion, None, 0..6, &clock.slice(0.05), rng);
        if let Some(y) = pool.incumbent() {
            // No longer than the search so far, so that an easy model does not wait for it.
            let share = (clock.elapsed() / clock.left().max(1e-9)).min(0.02);
            local::search(p, y, pool, completion, &clock.slice(share), rng);
        }
        x = pool.incumbent().unwrap_or(x);
    }
    let mut outside = None;
    // For runs that have no point after the first dive, and again after every full turn of all parts. Before that nothing
    // here costs any time.
    // Returns the search on the original model if its point has no counterpart on the reduced one.
    let mut first = |pool: &mut Pool, completion: &mut Option<Completion>, share: f64, rng: &mut Rng| -> Option<Outside> {
        if let Some(c) = completion.as_mut() {
            c.spare(p);
            if let Some(y) = c.resume(p, &clock.slice(share)) {
                dive::finish(p, y, pool, completion, &clock.slice(0.05), rng, "completion");
            }
        }
        if pool.top().is_some() || !pool.is_reduced() || clock.over() {
            return None;
        }
        if outside.is_none() {
            outside = Outside::new(model, clock);
        }
        let found = outside.as_mut()?.run(pool, &clock.slice(share), rng);
        if found && !settle(p, pool, completion, &clock.slice(0.05), rng) { outside.take() } else { None }
    };
    let away = |mut o: Outside, pool: &mut Pool, rng: &mut Rng| {
        pool.leave();
        run(model, model, &o.p, pool, &mut o.completion, clock, rng);
    };
    lap(5, pool);
    let begin = pool.incumbent().unwrap_or_else(|| jump::start(p, 0, rng));
    slope::run(p, &begin, 5, pool, completion, &clock.slice(0.4), rng);
    lap(6, pool);
    let offset = pool.offset;
    // The root of the tree comes first: its solution with cuts guides everything after it.
    let big = p.m > 400_000;
    let mut tree = (!big).then(|| Climb { tree: Tree::new(p, false), frame: None });
    let mut hint = None;
    let start = clock.elapsed();
    if let Some(t) = &mut tree {
        t.run(p, offset, pool, completion, clock.slice(0.15), 0, rng);
        if !t.tree.done() && t.tree.root().is_empty() {
            hint = values(small, &clock.slice(0.15));
            t.run(p, offset, pool, completion, clock.slice(0.25), 0, rng);
        }
    }
    let cost = clock.elapsed() - start;
    lap(7, pool);
    // The program of the original rows gives the bound that can be checked. It has to be cheap.
    if !big && cost < 0.05 * clock.left() {
        super::relax(model, &mut Relaxation::new(model), pool, &clock.slice(0.1));
    }
    // An unfinished root still gives values to round.
    let mut r = tree.as_ref().map(|t| {
        let root = t.tree.root().to_vec();
        let guide = if !root.is_empty() { root.clone() } else { hint.clone().unwrap_or_else(|| t.tree.lp.values()) };
        Relaxation { lp: t.tree.lp.clone(), status: Status::Optimal, root, guide, heat: vec![0.0; p.n] }
    });
    if let Some(r) = r.as_ref().filter(|r| r.guide.len() == p.n && !clock.over()) {
        fix::rounds(p, pool, completion, Some(&r.guide), 0..3, &clock.slice(0.1), rng);
    }
    lap(8, pool);
    let mut ready = r.as_ref().is_some_and(|r| !r.root.is_empty());
    let mut memory = lns::Memory::new();
    // Seconds per slot of dives, neighbourhoods, exchanges, local search and the tree.
    let unit = clock.left() / 14.0;
    let mut slots = [unit, 3.0 * unit, 0.5 * unit, 0.5 * unit, unit];
    let mut tried = false;
    let slot = |seconds: f64| clock.slice(seconds / clock.left().max(1e-9));
    let (mut round, mut plans) = (0, 4);
    let step = local::grain(p, 0.0);
    while clock.left() > 0.01 {
        for part in 0..5 {
            if pool.proven(step) || tree.as_ref().is_some_and(|t| t.tree.done()) {
                return;
            }
            let mut cut = false;
            let before = value(pool);
            let known = pool.top().is_some();
            // A dive that is cut off is lost, so it gets more time than the rest.
            let end = slot(match (known, part) {
                (true, _) => slots[part],
                (false, 0) => slots[0].max(3.0 * unit),
                _ => 0.7 * unit,
            });
            match (part, &mut r, completion.as_mut()) {
                (0, Some(r), _) if !ready => {
                    if let Some(t) = &mut tree {
                        t.run(p, offset, pool, completion, slot(3.0 * unit), 0, rng);
                        let root = t.tree.root().to_vec();
                        ready = !root.is_empty();
                        let guide = if ready { root.clone() } else { hint.clone().unwrap_or_else(|| t.tree.lp.values()) };
                        (r.lp, r.root, r.guide) = (t.tree.lp.clone(), root, guide);
                    }
                }
                (0, Some(r), _) if ready => {
                    let first = round;
                    while !end.over() && (round < first + 5 || !known) {
                        dive::round(p, r, round, &mut memory, pool, completion, &end, rng);
                        round += 1;
                        cut = round == first + 1 && end.over();
                        if !known && pool.top().is_some() {
                            break;
                        }
                    }
                }
                (1, Some(r), _) if r.guide.len() == p.n && pool.top().is_some() => {
                    while !end.over() && lns::round(p, &r.guide, &mut memory, pool, completion, &end, rng) {}
                }
                (2, _, Some(c)) if known => exchange::run(p, &x, pool, c, &end, rng),
                (3, ..) => local::search(p, x.clone(), pool, completion, &end, rng),
                (4, ..) => {
                    if let Some(t) = &mut tree {
                        if t.restart(p, pool, completion) {
                            t.run(p, offset, pool, completion, end, 0, rng);
                            if let (Some(r), Some(x)) = (&mut r, t.root(p)) {
                                r.guide = x;
                            }
                        }
                        t.run(p, offset, pool, completion, end, usize::MAX, rng);
                        memory.costs = Some(t.costs(p));
                    }
                }
                _ => {}
            }
            if !known && part == 1 || (!ready && part == 1) {
                // Without a point every rule of the dives without a program gets its turn.
                if let Some(y) = fix::rounds(p, pool, completion, None, plans..plans + 3, &end, rng) {
                    x = y;
                }
                plans += 3;
            }
            lap(part, pool);
            if !std::mem::replace(&mut tried, true) && pool.top().is_none() {
                // The last resort takes long on some models, so it does not wait for the other parts.
                if let Some(o) = first(pool, completion, 0.12, rng) {
                    return away(o, pool, rng);
                }
                lap(5, pool);
            }
            if let Some(y) = pool.incumbent() {
                x = y;
            }
            slots[part] = if cut {
                (slots[part] * 2.0).min(4.0 * unit)
            } else if value(pool) < before {
                (slots[part] * 1.5).clamp(unit, 3.0 * unit)
            } else {
                // Neighbourhoods adapt their size, so a failure says less about the next slot.
                (slots[part] * 0.5).max([unit / 8.0, 2.0 * unit, unit / 8.0, unit / 8.0, 0.7 * unit][part])
            };
        }
        if pool.top().is_none() {
            if let Some(o) = first(pool, completion, 0.25, rng) {
                return away(o, pool, rng);
            }
            x = pool.incumbent().unwrap_or(x);
            lap(5, pool);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::super::problem::{tests::random, Board};
    use super::*;
    use std::sync::{Arc, Mutex};

    #[test]
    fn a_plan_of_the_original_model_reaches_the_reduced_one() {
        let mut placed = 0;
        for seed in 0..60 {
            let (clock, mut rng) = (Clock::new(60.0), Rng::new(seed));
            let model = random(&mut rng);
            let Ok(reduced) = presolve(&model, &clock) else { continue };
            let small = reduced.model.clone();
            let Ok(p) = Problem::new(&small, &clock) else { continue };
            let mut pool = Pool::new(&model, clock, Arc::new(Mutex::new(Board::default())));
            pool.through(reduced);
            let offset = pool.offset;
            let mut outside = Outside::new(&model, &clock).unwrap();
            assert!(outside.run(&mut pool, &clock.slice(0.1), &mut rng), "seed {seed}");
            assert!(pool.is_reduced() && pool.offset == offset);
            let before = value(&pool);
            let mut completion = Completion::new(&p);
            if settle(&p, &mut pool, &mut completion, &clock.slice(0.1), &mut rng) {
                let x = pool.incumbent().unwrap();
                assert!(x.len() == p.n && State::new(&p, x).violated.items.is_empty());
                assert!(value(&pool) <= before);
                placed += 1;
            }
            pool.leave();
            assert_eq!(pool.incumbent().unwrap().len(), model.cost.len());
        }
        assert!(placed > 20, "{placed}");
    }
}
