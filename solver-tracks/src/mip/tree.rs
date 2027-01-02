//! Branch and cut on the presolved problem.
//!
//! Cuts at the root (`cuts`), then plunges with warm dual simplex solves: a plunge goes
//! down to a leaf, turns to open siblings while they look better than those higher up,
//! and leaves the rest to a queue. The next node is the one with the least mean of
//! bound and estimate, every tenth one that with the least bound. The branching column
//! comes from pseudocosts that strong branching makes reliable first (Achterberg, Koch,
//! Martin, "Branching rules revisited", 2005). Reduced costs fix columns at every node,
//! those of the root again after each new incumbent.
//!
//! Parts follow HiGHS 1.10.0, Copyright (c) 2024 HiGHS, MIT License; see THIRD_PARTY.md:
//! plunging and node order (`HighsSearch.cpp`, `HighsMipSolver.cpp`), the score of a
//! column (`HighsPseudocost.h`) and reduced cost fixing (`HighsRedcostFixing.cpp`).
//!
//! Simplifications: no conflict analysis, symmetry or cuts below the root. Bounds are floating point statements, so they are reported as unchecked. `certify` repeats the search with evidence.
use super::cuts::{strengthen, Cut, Rest};
use super::dive::finish;
use super::fix::Domain;
use super::local::grain;
use super::presolve::Reduced;
use super::problem::{Completion, Pool, Problem, INF};
use super::simplex::{Basis, Simplex, Status};
use crate::util::{Clock, Rng};
use serde_json::{json, Value};
use std::collections::{BTreeSet, HashMap};
use std::rc::Rc;

/// Distance from a whole number that still counts as one.
const WHOLE: f64 = 1e-6;
/// Observations per side that make a pseudocost reliable, and the most rounds of cuts, for the whole
/// problem and for a neighbourhood, which gets no strong branching at all.
const RELIABLE: [f64; 2] = [8.0, 0.0];
const ROUNDS: [usize; 2] = [200, 10];
/// Share of the time of the call that the cuts of the root may take.
const CUTTING: f64 = 0.4;
/// The same while the cuts still gain.
const LONGER: f64 = 0.8;
/// A new root pays when less than this share of the integer columns is still open.
const SHRUNK: f64 = 0.8;
/// Bytes of stored bases before nodes go to the queue without one.
const MEMORY: usize = 1 << 30;

/// Total order of numbers that are never NaN.
#[derive(Clone, Copy, PartialEq)]
struct Key(f64);
impl Eq for Key {}
impl PartialOrd for Key {
    fn partial_cmp(&self, other: &Self) -> Option<std::cmp::Ordering> {
        Some(self.cmp(other))
    }
}
impl Ord for Key {
    fn cmp(&self, other: &Self) -> std::cmp::Ordering {
        self.0.total_cmp(&other.0)
    }
}

/// Column and its bounds after a decision.
type Step = (usize, f64, f64);

/// How a node came from its parent: objective there, column, side (1 is up), distance to the new bound.
type Origin = Option<(f64, usize, usize, f64)>;

struct Node {
    path: Vec<Step>,
    bound: f64,
    guess: f64,
    basis: Option<Rc<Basis>>,
    origin: Origin,
}

/// Open sibling on the way down.
struct Side {
    mark: usize,
    /// Length of the path above the decision.
    depth: usize,
    step: Step,
    bound: f64,
    guess: f64,
    basis: Rc<Basis>,
    origin: Origin,
    /// Scores of this side and of the one taken first.
    score: f64,
    first: f64,
}

/// Nodes by bound and by the mean of bound and estimate.
#[derive(Default)]
struct Queue {
    nodes: HashMap<u64, Node>,
    by_bound: BTreeSet<(Key, u64)>,
    by_guess: BTreeSet<(Key, u64)>,
    next: u64,
}

impl Queue {
    fn push(&mut self, node: Node) {
        let id = self.next;
        self.next += 1;
        self.by_bound.insert((Key(node.bound), id));
        self.by_guess.insert((Key(0.5 * node.bound + 0.5 * node.guess), id));
        self.nodes.insert(id, node);
    }
    fn take(&mut self, id: u64) -> Option<Node> {
        let node = self.nodes.remove(&id)?;
        self.by_bound.remove(&(Key(node.bound), id));
        self.by_guess.remove(&(Key(0.5 * node.bound + 0.5 * node.guess), id));
        Some(node)
    }
    fn pop(&mut self, least_bound: bool) -> Option<Node> {
        let id = if least_bound { self.by_bound.first() } else { self.by_guess.first() }?.1;
        self.take(id)
    }
    fn prune(&mut self, limit: f64) {
        while let Some(&(Key(v), id)) = self.by_bound.last() {
            if v < limit {
                break;
            }
            self.take(id);
        }
    }
    fn bound(&self) -> f64 {
        self.by_bound.first().map_or(INF, |e| e.0 .0)
    }
}

/// Running mean.
#[derive(Clone, Copy, Default)]
struct Mean {
    value: f64,
    count: f64,
}

impl Mean {
    fn add(&mut self, v: f64) {
        self.count += 1.0;
        self.value += (v - self.value) / self.count;
    }
}

/// What branching on the columns did so far, down and up.
#[derive(Clone)]
pub struct Costs {
    gain: Vec<[Mean; 2]>,
    inferred: Vec<[Mean; 2]>,
    dead: Vec<[f64; 2]>,
    all_gain: Mean,
    all_inferred: Mean,
    all_dead: f64,
}

impl Costs {
    fn new(n: usize) -> Self {
        Self {
            gain: vec![Default::default(); n],
            inferred: vec![Default::default(); n],
            dead: vec![[0.0; 2]; n],
            all_gain: Mean::default(),
            all_inferred: Mean::default(),
            all_dead: 0.0,
        }
    }
    /// The same for a problem with `n` columns, of which these are the `kept` ones.
    pub fn spread(&self, n: usize, kept: &[usize]) -> Self {
        let mut all = Self { all_gain: self.all_gain, all_inferred: self.all_inferred, all_dead: self.all_dead, ..Self::new(n) };
        for (k, &j) in kept.iter().enumerate() {
            (all.gain[j], all.inferred[j], all.dead[j]) = (self.gain[k], self.inferred[k], self.dead[k]);
        }
        all
    }
    fn learn(&mut self, origin: Origin, value: f64) {
        if let Some((old, j, side, distance)) = origin {
            let v = (value - old).max(0.0) / distance.max(1e-6);
            self.gain[j][side].add(v);
            self.all_gain.add(v);
        }
    }
    fn infer(&mut self, j: usize, side: usize, count: usize) {
        self.inferred[j][side].add(count as f64);
        self.all_inferred.add(count as f64);
    }
    fn kill(&mut self, j: usize, side: usize) {
        self.dead[j][side] += 1.0;
        self.all_dead += 1.0;
    }
    /// Expected gain over the given distance.
    fn expect(&self, j: usize, side: usize, distance: f64) -> f64 {
        let g = self.gain[j][side];
        distance * if g.count > 0.0 { g.value } else { self.all_gain.value }
    }
    fn reliable(&self, j: usize, least: f64) -> bool {
        self.gain[j].iter().all(|g| g.count >= least)
    }
    fn deadly(&self, j: usize, side: usize) -> f64 {
        self.dead[j][side] / (self.dead[j][side] + self.gain[j][side].count).max(1.0)
    }
    /// Mostly the product of the gains, with inferences and cutoffs for ties.
    fn score(&self, j: usize, gains: [f64; 2]) -> f64 {
        let map = |s: f64| 1.0 - 1.0 / (1.0 + s);
        let product = |v: [f64; 2], mean: f64| map(v[0].max(1e-6) * v[1].max(1e-6) / (mean * mean).max(1e-6));
        let dead = self.all_dead / (self.all_dead + self.all_gain.count).max(1.0);
        product(gains, self.all_gain.value)
            + 1e-4 * product([self.deadly(j, 0), self.deadly(j, 1)], dead)
            + 1e-4 * product([self.inferred[j][0].value, self.inferred[j][1].value], self.all_inferred.value)
    }
    fn score_side(&self, j: usize, side: usize, distance: f64) -> f64 {
        let map = |s: f64| 1.0 - 1.0 / (1.0 + s);
        let dead = self.all_dead / (self.all_dead + self.all_gain.count).max(1.0);
        map(self.expect(j, side, distance) / self.all_gain.value.max(1e-6))
            + 1e-4 * map(self.deadly(j, side) / dead.max(1e-6))
            + 1e-4 * map(self.inferred[j][side].value / self.all_inferred.value.max(1e-6))
    }
}

enum Fate {
    /// No better point below.
    Closed,
    Open(f64),
    /// Out of time.
    Stop,
}

enum Choice {
    Split { j: usize, v: f64, bounds: [f64; 2] },
    /// The bounds of the node became narrower, it has to be solved again.
    Again,
    Whole,
    Closed,
    Stop,
}

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
enum Stage {
    Root,
    Cuts,
    Search,
    Done,
}

/// Where solutions go and where the value to beat comes from.
pub trait Sink {
    /// Points are of use only below this value, in the objective of the tree.
    fn limit(&self) -> f64;
    /// Takes a point with whole integers. False if it is no plan.
    fn offer(&mut self, x: Vec<f64>, clock: &Clock, rng: &mut Rng) -> bool;
}

/// The pool, for a tree on the whole problem.
pub struct Main<'a, 'm> {
    pub p: &'a Problem,
    pub pool: &'a mut Pool<'m>,
    pub completion: &'a mut Option<Completion>,
    pub source: &'static str,
}

impl Sink for Main<'_, '_> {
    fn limit(&self) -> f64 {
        let offset = self.pool.offset;
        self.pool.top().map_or(INF, |b| {
            let v = b.objective - offset;
            // The presolve can leave a large constant that cancels most of the value. A share of the value alone may
            // then be more than all that is left to gain, so the smaller of the two sets the step.
            let grain = grain(self.p, v.abs().min(b.objective.abs()));
            // A point that is better by one unit has to stay below in spite of the tolerances of the program.
            let (grain, slack) = if grain == 1.0 {
                (1.0, (1e-6 * v.abs().max(1.0)).min(0.5))
            } else {
                // Below the second term the digits of the value end.
                let grain = grain.max(1e-10 * v.abs());
                (grain, (1e-9 * v.abs().max(1.0)).min(0.01 * grain))
            };
            v - grain + slack
        })
    }
    fn offer(&mut self, x: Vec<f64>, clock: &Clock, rng: &mut Rng) -> bool {
        finish(self.p, x, self.pool, self.completion, clock, rng, self.source)
    }
}

/// A tree on the columns `kept`, with the others at their values in `point`.
pub struct Part<'a> {
    pub outer: &'a mut dyn Sink,
    pub kept: &'a [usize],
    pub point: Vec<f64>,
    /// Cost of the fixed columns.
    pub shift: f64,
}

/// The problem behind a presolve, for a tree on the reduced one.
pub struct Lift<'a> {
    pub outer: &'a mut dyn Sink,
    pub reduced: &'a Reduced,
}

impl Sink for Lift<'_> {
    fn limit(&self) -> f64 {
        self.outer.limit() - self.reduced.model.offset
    }
    fn offer(&mut self, x: Vec<f64>, clock: &Clock, rng: &mut Rng) -> bool {
        self.outer.offer(self.reduced.restore(&x), clock, rng)
    }
}

impl Sink for Part<'_> {
    fn limit(&self) -> f64 {
        self.outer.limit() - self.shift
    }
    fn offer(&mut self, x: Vec<f64>, clock: &Clock, rng: &mut Rng) -> bool {
        let mut full = self.point.clone();
        self.kept.iter().zip(x).for_each(|(&j, v)| full[j] = v);
        self.outer.offer(full, clock, rng)
    }
}

/// What the search needs from outside in every call.
pub struct Tools<'a> {
    pub sink: &'a mut dyn Sink,
    pub clock: Clock,
    pub rng: &'a mut Rng,
    /// The call ends once the tree has this many nodes.
    pub nodes: usize,
}

pub struct Tree<'p> {
    p: &'p Problem,
    pub lp: Simplex,
    d: Domain<'p>,
    /// Index of the settings for a neighbourhood.
    light: usize,
    /// Changes of the domain below this mark hold everywhere.
    base: usize,
    /// Bounds that the program has at present.
    shown: Vec<(f64, f64)>,
    cuts: Vec<Cut>,
    /// Rounds of cuts that are not finished.
    rest: Option<Rest<'p>>,
    queue: Queue,
    costs: Costs,
    stage: Stage,
    /// Values, reduced costs and objective of the root with its cuts.
    root: Vec<f64>,
    root_cost: Vec<f64>,
    root_value: f64,
    /// Objective of the root without cuts.
    first_value: f64,
    /// Bound from an earlier tree on the same problem.
    pub known: f64,
    /// Incumbent value that the root was last used against.
    fixed_for: f64,
    /// Least bound of nodes given up because of numerical trouble.
    dropped: f64,
    pub nodes: usize,
    leaves: usize,
    /// Iterations spent on nodes and on strong branching.
    spent: usize,
    probed: usize,
}

impl<'p> Tree<'p> {
    pub fn new(p: &'p Problem, light: bool) -> Self {
        let lp = Simplex::new(p.rows.clone(), &p.cost, &p.lo, &p.hi, &p.row_lo, &p.row_hi);
        Self {
            p,
            lp,
            d: Domain::new(p),
            light: usize::from(light),
            base: 0,
            shown: p.lo.iter().copied().zip(p.hi.iter().copied()).collect(),
            cuts: Vec::new(),
            rest: None,
            queue: Queue::default(),
            costs: Costs::new(p.n),
            stage: Stage::Root,
            root: Vec::new(),
            root_cost: Vec::new(),
            root_value: -INF,
            first_value: -INF,
            known: -INF,
            fixed_for: INF,
            dropped: INF,
            nodes: 0,
            leaves: 0,
            spent: 0,
            probed: 0,
        }
    }

    /// Solution of the root with its cuts, empty before.
    pub fn root(&self) -> &[f64] {
        &self.root
    }
    pub fn done(&self) -> bool {
        self.stage == Stage::Done
    }
    /// No point is better than this, up to rounding errors. Without the offset of the model.
    pub fn bound(&self) -> f64 {
        match self.stage {
            Stage::Root => -INF,
            Stage::Cuts => self.first_value.max(self.root_value),
            _ => self.queue.bound().min(self.dropped),
        }
        .max(self.known)
    }
    pub fn stats(&self, offset: f64) -> Value {
        let number = |v: f64| if v.is_finite() { json!(v + offset) } else { Value::Null };
        json!({"stage": format!("{:?}", self.stage), "nodes": self.nodes, "open": self.queue.nodes.len(), "cuts": self.cuts.len(),
            "root": number(self.first_value), "root_with_cuts": number(self.root_value), "unchecked_bound": number(self.bound()),
            "iterations": self.lp.iterations, "strong_branching": self.probed})
    }

    fn sync(&mut self) {
        for j in 0..self.p.n {
            let now = (self.d.lo[j], self.d.hi[j]);
            if self.shown[j] != now {
                self.shown[j] = now;
                self.lp.set_bounds(j, now.0, now.1);
            }
        }
    }

    /// Goes on with the search until it is finished or the clock ends. False when the program is too hard for the time.
    pub fn run(&mut self, tools: &mut Tools) -> bool {
        let clock = tools.clock;
        if self.stage == Stage::Root {
            match self.lp.solve(&clock, usize::MAX) {
                Status::Optimal => {}
                Status::Infeasible => {
                    self.stage = Stage::Done;
                    return true;
                }
                _ => return false,
            }
            self.first_value = self.lp.floor();
            self.root = self.lp.values();
            self.stage = Stage::Cuts;
        }
        if self.stage == Stage::Cuts {
            let limit = tools.sink.limit();
            let goes_on = self.rest.is_some();
            if goes_on || self.root_value == -INF {
                // Reduced costs may have narrowed the columns in between.
                self.sync();
                let (fair, longer) = if goes_on { (clock.slice(0.9), clock.slice(0.9)) } else { (clock.slice(CUTTING), clock.slice(LONGER)) };
                // A neighbourhood gets one pass only.
                let rest = (self.light == 0).then_some(&mut self.rest);
                match strengthen(self.p, &mut self.lp, &mut self.cuts, &self.d.lo, &self.d.hi, limit, ROUNDS[self.light], None, rest, &fair, &longer) {
                    None => {
                        self.stage = Stage::Done;
                        return true;
                    }
                    Some(value) => self.root_value = value,
                }
            }
            match self.lp.solve(&clock, usize::MAX) {
                Status::Optimal => {}
                Status::Infeasible => {
                    self.stage = Stage::Done;
                    return true;
                }
                _ => return false,
            }
            self.root_value = self.lp.floor();
            self.root = self.lp.values();
            self.root_cost = (0..self.p.n).map(|j| if self.lp.is_basic(j) { 0.0 } else { self.lp.reduced_cost(j) }).collect();
            if self.rest.is_some() {
                // The cuts still gain, so there is no branching yet.
                return true;
            }
            let basis = Some(Rc::new(self.lp.basis()));
            self.queue.push(Node { path: Vec::new(), bound: self.root_value, guess: self.root_value, basis, origin: None });
            self.stage = Stage::Search;
        }
        while self.stage == Stage::Search && !clock.over() && self.nodes < tools.nodes {
            self.lp.cutoff = tools.sink.limit();
            self.queue.prune(self.lp.cutoff);
            let Some(node) = self.queue.pop(self.leaves % 10 == 9) else {
                self.stage = Stage::Done;
                break;
            };
            self.leaves += 1;
            self.plunge(node, tools);
        }
        true
    }

    /// Bounds that hold for every better point, if they fix enough of the integer columns to
    /// make a new root worthwhile.
    pub fn shrunk(&mut self, limit: f64) -> Option<(Vec<f64>, Vec<f64>)> {
        let rooted = self.stage == Stage::Search || self.stage == Stage::Cuts && !self.root.is_empty() && !self.root_cost.is_empty();
        if !rooted || limit >= self.fixed_for {
            return None;
        }
        if !self.fix_root(limit) {
            self.stage = Stage::Done;
            return None;
        }
        let open = |lo: &[f64], hi: &[f64]| (0..self.p.n).filter(|&j| self.p.integer[j] && lo[j] < hi[j]).count() as f64;
        let (before, now) = (open(&self.p.lo, &self.p.hi), open(&self.d.lo, &self.d.hi));
        (now < SHRUNK * before).then(|| (self.d.lo.clone(), self.d.hi.clone()))
    }

    pub fn costs(&self) -> &Costs {
        &self.costs
    }

    /// Starts with the branching costs of a larger problem, counted as one observation each.
    pub fn inherit(&mut self, from: &Costs, kept: &[usize]) {
        let once = |m: Mean| Mean { value: m.value, count: m.count.min(1.0) };
        for (k, &j) in kept.iter().enumerate() {
            self.costs.gain[k] = from.gain[j].map(once);
            self.costs.inferred[k] = from.inferred[j].map(once);
        }
        self.costs.all_gain = once(from.all_gain);
        self.costs.all_inferred = once(from.all_inferred);
    }

    /// Reduced costs of the root against a new incumbent. False if nothing is left.
    fn fix_root(&mut self, limit: f64) -> bool {
        self.d.undo(self.base);
        if limit >= self.fixed_for {
            return true;
        }
        self.fixed_for = limit;
        let (value, costs) = (self.root_value, std::mem::take(&mut self.root_cost));
        let ok = self.fix(&costs, value, limit).is_some();
        self.root_cost = costs;
        self.base = self.d.mark();
        ok
    }

    /// Narrows integer columns whose reduced cost would lift the objective over the limit. `None` on a conflict.
    fn fix(&mut self, costs: &[f64], value: f64, limit: f64) -> Option<bool> {
        let gap = limit - value;
        if gap == INF {
            return Some(false);
        }
        let mut changed = false;
        let least = 1e-6 * gap.max(1e-3);
        for (j, &c) in costs.iter().enumerate() {
            let (lo, hi) = (self.d.lo[j], self.d.hi[j]);
            if c.abs() <= least || !self.p.integer[j] || c.abs() * (hi - lo) <= gap {
                continue;
            }
            // The cost belongs to the bounds that the program was solved with.
            let (a, b) = self.shown[j];
            let (from, to) = if c > 0.0 { (lo, (a + gap / c + 1e-6).floor()) } else { ((b + gap / c - 1e-6).ceil(), hi) };
            if (from > lo || to < hi) && (from > to || !self.d.narrow(j, from, to)) {
                return None;
            }
            changed |= from > lo || to < hi;
        }
        Some(changed)
    }

    /// Solves the present node.
    fn evaluate(&mut self, bound: f64, tools: &mut Tools) -> Fate {
        let limit = self.lp.cutoff;
        let average = self.spent / self.nodes.max(1);
        for round in 0..5 {
            self.sync();
            let before = self.lp.iterations;
            let mut status = self.lp.solve(&tools.clock, (10 * average).max(10_000));
            if status == Status::Limit && !tools.clock.over() {
                // Another basis may avoid the trouble.
                self.lp.set_basis(&Basis::default());
                status = self.lp.solve(&tools.clock, 100_000);
            }
            self.spent += self.lp.iterations - before;
            match status {
                Status::Optimal => {}
                Status::Infeasible => return Fate::Closed,
                _ if tools.clock.over() => return Fate::Stop,
                _ => {
                    self.dropped = self.dropped.min(bound);
                    return Fate::Closed;
                }
            }
            let value = self.lp.floor();
            if value >= limit {
                return Fate::Closed;
            }
            let costs: Vec<f64> = (0..self.p.n).map(|j| if self.lp.is_basic(j) { 0.0 } else { self.lp.reduced_cost(j) }).collect();
            match self.fix(&costs, value, limit) {
                None => return Fate::Closed,
                Some(true) if round < 4 => {
                    // Solve again only if the point has left the domain.
                    let left = |j: usize| {
                        let v = self.lp.value(j);
                        let e = 1e-7 * v.abs().max(1.0);
                        v < self.d.lo[j] - e || v > self.d.hi[j] + e
                    };
                    if (0..self.p.n).any(left) {
                        continue;
                    }
                }
                _ => {}
            }
            return Fate::Open(value);
        }
        Fate::Closed
    }

    /// Solves one side of a branching for a few iterations. `None` if it is closed.
    fn probe(&mut self, step: Step, side: usize, basis: &Basis, iterations: usize, tools: &mut Tools) -> Option<(f64, bool)> {
        let mark = self.d.mark();
        let open = self.d.narrow(step.0, step.1, step.2);
        let mut result = None;
        if open {
            self.costs.infer(step.0, side, self.d.mark() - mark - 1);
            self.sync();
            let before = self.lp.iterations;
            let status = self.lp.solve(&tools.clock, iterations);
            self.probed += self.lp.iterations - before;
            let value = if status == Status::Optimal { self.lp.floor() } else { self.lp.objective() };
            if status != Status::Infeasible && !(status == Status::Optimal && value >= self.lp.cutoff) {
                result = Some((value, status == Status::Optimal));
            }
            if status == Status::Optimal && result.is_some() {
                self.look(tools);
            }
            self.lp.set_basis(basis);
        }
        self.d.undo(mark);
        if result.is_none() {
            self.costs.kill(step.0, side);
        }
        result
    }

    /// Offers the present solution if it is whole. True if it became a plan.
    fn look(&mut self, tools: &mut Tools) -> bool {
        let mut x = self.lp.values();
        for (v, _) in x.iter_mut().zip(&self.p.integer).filter(|e| *e.1) {
            if (*v - v.round()).abs() > WHOLE {
                return false;
            }
            *v = v.round();
        }
        tools.sink.offer(x, &tools.clock, tools.rng)
    }

    /// The column that is furthest from a whole number after all, for a solution that is whole only nearly and was refused.
    fn nearly(&self) -> Option<(usize, f64)> {
        (0..self.p.n)
            .filter(|&j| self.p.integer[j] && self.d.lo[j] < self.d.hi[j])
            .map(|j| (j, self.lp.value(j)))
            .filter(|&(j, v)| v.floor() >= self.d.lo[j] && v.ceil() <= self.d.hi[j] && (v - v.round()).abs() > 1e-12)
            .max_by(|a, b| (a.1 - a.1.round()).abs().total_cmp(&(b.1 - b.1.round()).abs()))
    }

    /// Column to branch on. Sides closed by strong branching narrow the node, which `path` records.
    fn select(&mut self, value: f64, path: &mut Vec<Step>, tools: &mut Tools) -> Choice {
        let mut open: Vec<(f64, usize, f64)> = Vec::new();
        for j in 0..self.p.n {
            if !self.p.integer[j] || self.d.lo[j] == self.d.hi[j] {
                continue;
            }
            let v = self.lp.value(j);
            if (v - v.round()).abs() > WHOLE {
                let f = v - v.floor();
                let gains = [self.costs.expect(j, 0, f), self.costs.expect(j, 1, 1.0 - f)];
                // The fraction decides between columns that are still unknown.
                let score = self.costs.score(j, gains) + 1e-3 * f.min(1.0 - f) + 1e-9 * tools.rng.unit();
                open.push((score, j, v));
            }
        }
        if open.is_empty() {
            return Choice::Whole;
        }
        open.sort_by(|a, b| b.0.total_cmp(&a.0));
        // Strong branching may take a share of the work, and reliability falls when it does.
        let budget = 20_000 + self.spent / 2;
        let least = RELIABLE[self.light] * (2.0 - 2.0 * self.probed as f64 / budget as f64).clamp(0.0, 1.0);
        let iterations = (2 * self.spent / self.nodes.max(1)).clamp(50, 500);
        let mut best: Option<(f64, usize, f64, [f64; 2])> = None;
        let mut basis: Option<Basis> = None;
        let mut misses = 0;
        let mut narrowed = false;
        for &(score, j, v) in open.iter().take(100) {
            let mut bounds = [value; 2];
            let mut score = score;
            if !self.costs.reliable(j, least) {
                if misses >= 8 {
                    continue;
                }
                let f = v - v.floor();
                let sides = [(j, self.d.lo[j], v.floor()), (j, v.ceil(), self.d.hi[j])];
                if sides[0].2 < sides[0].1 || sides[1].1 > sides[1].2 {
                    continue;
                }
                let basis = &*basis.get_or_insert_with(|| self.lp.basis());
                let mut gains = [INF; 2];
                for side in 0..2 {
                    if let Some((w, solved)) = self.probe(sides[side], side, basis, iterations, tools) {
                        let w = w.max(value);
                        self.costs.learn(Some((value, j, side, [f, 1.0 - f][side])), w);
                        gains[side] = w - value;
                        if solved {
                            bounds[side] = w;
                        }
                    }
                    if tools.clock.over() {
                        return Choice::Stop;
                    }
                }
                match (gains[0] == INF, gains[1] == INF) {
                    (true, true) => return Choice::Closed,
                    (false, false) => {}
                    (down, _) => {
                        let step = if down { sides[1] } else { sides[0] };
                        path.push(step);
                        if !self.d.narrow(step.0, step.1, step.2) {
                            return Choice::Closed;
                        }
                        narrowed = true;
                        // More of them may follow, but the solution is out of date.
                        misses += 1;
                        if misses >= 4 {
                            break;
                        }
                        continue;
                    }
                }
                score = self.costs.score(j, gains);
                misses += 1;
            }
            if best.is_none_or(|b| score > b.0) {
                misses = 0;
                best = Some((score, j, v, bounds));
            }
        }
        if narrowed {
            return Choice::Again;
        }
        if basis.is_some() {
            self.sync();
        }
        let (_, j, v, bounds) = best.unwrap_or((0.0, open[0].1, open[0].2, [value; 2]));
        Choice::Split { j, v, bounds }
    }

    /// Bound plus the least expected loss of making every column whole.
    fn guess(&self, value: f64) -> f64 {
        let mut sum = value;
        for j in 0..self.p.n {
            if self.p.integer[j] && self.d.lo[j] < self.d.hi[j] {
                let v = self.lp.value(j);
                let f = v - v.floor();
                if f.min(1.0 - f) > WHOLE {
                    sum += self.costs.expect(j, 0, f).min(self.costs.expect(j, 1, 1.0 - f));
                }
            }
        }
        sum
    }

    fn store(&mut self, path: Vec<Step>, bound: f64, guess: f64, basis: Option<Rc<Basis>>, origin: Origin) {
        let room = self.queue.nodes.len() * (self.p.n + self.p.m + self.cuts.len()) < MEMORY;
        self.queue.push(Node { path, bound, guess, basis: basis.filter(|_| room), origin });
    }

    /// Follows a node down to its leaves until the siblings look worse than the queue.
    fn plunge(&mut self, node: Node, tools: &mut Tools) {
        if !self.fix_root(self.lp.cutoff) {
            // Nothing better exists, except below nodes that were given up.
            self.queue.prune(-INF);
            return;
        }
        let Node { mut path, mut bound, mut guess, basis, mut origin } = node;
        for &(j, lo, hi) in &path {
            if lo > self.d.hi[j] || hi < self.d.lo[j] || !self.d.narrow(j, lo, hi) {
                return;
            }
        }
        if let Some(basis) = &basis {
            self.lp.set_basis(basis);
        }
        let mut sides: Vec<Side> = Vec::new();
        let mut visited = 0;
        loop {
            visited += 1;
            self.nodes += 1;
            let mut stop = false;
            let mut down = false;
            // Strong branching can narrow the node many times before it is split. Each time there is less left,
            // and the node must not be given up without a verdict.
            loop {
                match self.evaluate(bound, tools) {
                    Fate::Closed => {
                        if let Some((_, j, side, _)) = origin.take() {
                            self.costs.kill(j, side);
                        }
                        break;
                    }
                    Fate::Stop => {
                        stop = true;
                        break;
                    }
                    Fate::Open(value) => {
                        self.costs.learn(origin.take(), value);
                        bound = bound.max(value);
                        match self.select(value, &mut path, tools) {
                            Choice::Closed => break,
                            Choice::Again => continue,
                            Choice::Stop => {
                                stop = true;
                                break;
                            }
                            Choice::Whole => {
                                let taken = self.look(tools);
                                self.renew(tools);
                                // The plan may cost more than the node promises: with large numbers in a row, a little less than
                                // a whole number is enough to break it, and the rest of the plan had to change.
                                let near = if taken { 1e-6 * value.abs().max(1.0) } else { 0.0 };
                                if value >= self.lp.cutoff - near {
                                    break;
                                }
                                if let Some((j, v)) = self.nearly() {
                                    down = self.split(j, v, value, [value; 2], guess, &mut path, &mut sides, &mut bound, &mut origin);
                                    // So small a step teaches nothing about the column.
                                    origin = None;
                                    if let Some(s) = sides.last_mut() {
                                        s.origin = None;
                                    }
                                } else {
                                    self.dropped = self.dropped.min(bound);
                                }
                                break;
                            }
                            Choice::Split { j, v, bounds } => {
                                self.renew(tools);
                                guess = self.guess(value);
                                down = self.split(j, v, value, bounds, guess, &mut path, &mut sides, &mut bound, &mut origin);
                                break;
                            }
                        }
                    }
                }
            }
            if stop {
                self.store(path.clone(), bound, guess, None, None);
                for s in sides {
                    path.truncate(s.depth);
                    let mut path = path.clone();
                    path.push(s.step);
                    self.store(path, s.bound, s.guess, Some(s.basis), s.origin);
                }
                return;
            }
            if down {
                continue;
            }
            loop {
                let Some(s) = sides.pop() else { return };
                self.d.undo(s.mark);
                path.truncate(s.depth);
                if s.bound >= self.lp.cutoff {
                    continue;
                }
                path.push(s.step);
                // An open side higher up that promises more than this one goes first.
                let better = sides.last().is_some_and(|a| a.score - a.first > s.score + 1e-6);
                if visited >= 100 || better {
                    self.store(path.clone(), s.bound, s.guess, Some(s.basis), s.origin);
                    continue;
                }
                let (j, lo, hi) = s.step;
                let mark = self.d.mark();
                if lo > self.d.hi[j] || hi < self.d.lo[j] || !self.d.narrow(j, lo, hi) {
                    if let Some((_, j, side, _)) = s.origin {
                        self.costs.kill(j, side);
                    }
                    continue;
                }
                if let Some((_, j, side, _)) = s.origin {
                    self.costs.infer(j, side, self.d.mark() - mark - 1);
                }
                self.lp.set_basis(&s.basis);
                (bound, guess, origin) = (s.bound, s.guess, s.origin);
                break;
            }
        }
    }

    /// The limit after a possible new incumbent.
    fn renew(&mut self, tools: &Tools) {
        self.lp.cutoff = tools.sink.limit();
    }

    /// Takes the side with more consequences that is nearer to the root solution. False if it is closed at once.
    #[allow(clippy::too_many_arguments)]
    fn split(
        &mut self,
        j: usize,
        v: f64,
        value: f64,
        bounds: [f64; 2],
        guess: f64,
        path: &mut Vec<Step>,
        sides: &mut Vec<Side>,
        bound: &mut f64,
        origin: &mut Origin,
    ) -> bool {
        let f = v - v.floor();
        let root = self.root[j].clamp(v.floor(), v.ceil());
        let weight = |side: usize, shift: f64| (self.costs.inferred[j][side].value + 1e-9) * (1.0 + shift);
        let up = usize::from(weight(1, v - root) + 1e-9 >= weight(0, root - v));
        let distance = [f, 1.0 - f];
        let steps = [(j, self.d.lo[j], v.floor()), (j, v.ceil(), self.d.hi[j])];
        let expect = [self.costs.expect(j, 0, f), self.costs.expect(j, 1, 1.0 - f)];
        // The estimate counts the cheaper side of this column.
        let rest = guess - expect[0].min(expect[1]);
        let other = 1 - up;
        let score = |side: usize| self.costs.score_side(j, side, distance[side]);
        sides.push(Side {
            mark: self.d.mark(),
            depth: path.len(),
            step: steps[other],
            bound: bound.max(bounds[other]),
            guess: rest + expect[other],
            basis: Rc::new(self.lp.basis()),
            origin: Some((value, j, other, distance[other])),
            score: score(other),
            first: score(up),
        });
        path.push(steps[up]);
        *bound = bound.max(bounds[up]);
        *origin = Some((value, j, up, distance[up]));
        if *bound >= self.lp.cutoff {
            return false;
        }
        let mark = self.d.mark();
        let open = self.d.narrow(j, steps[up].1, steps[up].2);
        if open {
            self.costs.infer(j, up, self.d.mark() - mark - 1);
        } else {
            self.costs.kill(j, up);
        }
        open
    }
}

#[cfg(test)]
pub(super) mod tests {
    use super::*;
    use crate::mps::Model;
    use std::sync::{Arc, Mutex};

    /// Random programs with small integer boxes, and the best value by enumeration. The continuous
    /// part is solved by the simplex method for every choice of the integers.
    pub fn random(rng: &mut Rng) -> (Model, f64) {
        let whole = 2 + rng.below(4);
        let n = whole + rng.below(4);
        let m = 1 + rng.below(5);
        let integer: Vec<bool> = (0..n).map(|j| j < whole).collect();
        let lower: Vec<f64> = (0..n).map(|j| if j < whole { -(rng.below(2) as f64) } else { 0.0 }).collect();
        let upper: Vec<f64> = (0..n).map(|j| if j < whole { 1.0 + rng.below(3) as f64 } else { 1.0 + rng.below(9) as f64 }).collect();
        let cost: Vec<f64> = (0..n).map(|_| rng.below(21) as f64 - 14.0).collect();
        let (mut rows, mut row_lower, mut row_upper) = (Vec::new(), Vec::new(), Vec::new());
        for i in 0..m {
            let mut row: Vec<(usize, f64)> =
                (0..n).map(|j| (j, if rng.unit() < 0.7 { rng.below(15) as f64 - 3.0 } else { 0.0 })).filter(|e| e.1 != 0.0).collect();
            if i == 0 && n > whole {
                // A variable upper bound.
                row = vec![(whole, 1.0), (0, -(1.0 + rng.below(6) as f64))];
            }
            let b = rng.below(25) as f64;
            let (lo, hi) = match rng.below(5) {
                0 => (-3.0, b),
                1 => (-b, f64::INFINITY),
                _ => (f64::NEG_INFINITY, b),
            };
            rows.push(row);
            row_lower.push(lo);
            row_upper.push(hi);
        }
        let model = Model { cost, integer, lower, upper, rows, row_lower, row_upper, ..Model::default() };
        let clock = Clock::new(1e5);
        let (mut lo, mut hi) = (model.lower.clone(), model.upper.clone());
        let mut lp = Simplex::new(super::super::simplex::Sparse::from_lists(model.rows.iter()), &model.cost, &lo, &hi, &model.row_lower, &model.row_upper);
        let mut best = INF;
        let mut x: Vec<f64> = model.lower[..whole].to_vec();
        'all: loop {
            for j in 0..whole {
                (lo[j], hi[j]) = (x[j], x[j]);
                lp.set_bounds(j, x[j], x[j]);
            }
            match lp.solve(&clock, 100_000) {
                Status::Optimal => best = best.min(lp.objective()),
                s => assert_eq!(s, Status::Infeasible),
            }
            for j in 0..whole {
                x[j] += 1.0;
                if x[j] <= model.upper[j] {
                    continue 'all;
                }
                x[j] = model.lower[j];
            }
            return (model, best);
        }
    }

    #[test]
    fn finds_the_optimum() {
        let mut rng = Rng::new(5);
        let (mut feasible, mut cut) = (0, 0);
        for case in 0..3000 {
            let (model, best) = random(&mut rng);
            let clock = Clock::new(20.0);
            let Ok(p) = Problem::new(&model, &clock) else {
                assert_eq!(best, INF, "{case}");
                continue;
            };
            let mut pool = Pool::new(&model, clock, Arc::new(Mutex::new(Default::default())));
            let mut completion = Completion::new(&p);
            let mut tree = Tree::new(&p, case % 3 == 0);
            let mut inner = Rng::new(case);
            let mut sink = Main { p: &p, pool: &mut pool, completion: &mut completion, source: "test" };
            tree.run(&mut Tools { sink: &mut sink, clock, rng: &mut inner, nodes: usize::MAX });
            assert!(tree.done(), "{case}");
            // Values like one third exist only within the tolerance.
            let found = [&pool.best, &pool.loose].iter().filter_map(|b| b.as_ref()).fold(INF, |v, b| v.min(b.objective));
            cut += usize::from(tree.root_value > tree.first_value + 1e-6);
            if best == INF {
                assert_eq!(found, INF, "{case}");
            } else {
                feasible += 1;
                assert!((found - best).abs() <= 1e-4 * best.abs().max(1.0), "{case}: {found} instead of {best}, {}", tree.stats(0.0));
                assert!(tree.root_value <= best + 1e-6 || tree.stage == Stage::Done, "{case}");
            }
        }
        assert!(feasible > 1500 && cut > 300, "{feasible} {cut}");
    }

    /// The same optimum when the time of each call ends somewhere in the root.
    #[test]
    fn goes_on_with_the_cuts() {
        let mut rng = Rng::new(7);
        let mut stopped = 0;
        for case in 0..1500 {
            let (model, best) = random(&mut rng);
            let clock = Clock::new(20.0);
            let Ok(p) = Problem::new(&model, &clock) else { continue };
            let mut pool = Pool::new(&model, clock, Arc::new(Mutex::new(Default::default())));
            let mut completion = Completion::new(&p);
            let mut tree = Tree::new(&p, false);
            let mut inner = Rng::new(case);
            let mut seconds = 1e-5;
            while !tree.done() {
                let mut sink = Main { p: &p, pool: &mut pool, completion: &mut completion, source: "test" };
                tree.run(&mut Tools { sink: &mut sink, clock: clock.slice(seconds / 20.0), rng: &mut inner, nodes: usize::MAX });
                assert!(tree.root_value <= best + 1e-6 || tree.done(), "{case}: {} above {best}", tree.root_value);
                stopped += usize::from(tree.rest.is_some());
                seconds *= 1.2;
            }
            let found = [&pool.best, &pool.loose].iter().filter_map(|b| b.as_ref()).fold(INF, |v, b| v.min(b.objective));
            assert!(found == best || (found - best).abs() <= 1e-4 * best.abs().max(1.0), "{case}: {found} instead of {best}");
        }
        assert!(stopped > 300, "{stopped}");
    }

    /// A large constant that cancels most of the objective, as the presolve can leave it, must not hide better points.
    #[test]
    fn finds_the_optimum_beside_a_large_constant() {
        let mut rng = Rng::new(6);
        let mut feasible = 0;
        for case in 0..1000 {
            let (mut model, best) = random(&mut rng);
            if best == INF {
                continue;
            }
            feasible += 1;
            let shift = [1e5, 1e6, 5e7][case % 3];
            model.cost.push(-shift);
            model.integer.push(false);
            model.lower.push(1.0);
            model.upper.push(1.0);
            model.offset += shift;
            let clock = Clock::new(20.0);
            let p = Problem::new(&model, &clock).unwrap();
            let mut pool = Pool::new(&model, clock, Arc::new(Mutex::new(Default::default())));
            let mut completion = Completion::new(&p);
            let mut tree = Tree::new(&p, false);
            let mut sink = Main { p: &p, pool: &mut pool, completion: &mut completion, source: "test" };
            tree.run(&mut Tools { sink: &mut sink, clock, rng: &mut Rng::new(case as u64), nodes: usize::MAX });
            assert!(tree.done(), "{case}");
            let found = [&pool.best, &pool.loose].iter().filter_map(|b| b.as_ref()).fold(INF, |v, b| v.min(b.objective));
            assert!((found - best).abs() <= 1e-4 * best.abs().max(1.0) + 1e-9 * shift, "{case}: {found} instead of {best}");
        }
        assert!(feasible > 500, "{feasible}");
    }

    /// `x <= M y` with so large a number that a tiny share of `y` lets `x` through. The program is whole nearly, the plan
    /// must pay for `y` nevertheless, and the bound must not end above it.
    #[test]
    fn pays_for_a_switch_with_a_large_number() {
        for big in [1e6, 1e7, 1e8] {
            for rest in [0.5, 3.0, 40.0] {
                let model = Model {
                    cost: vec![1.0, 10.0, 30.0],
                    integer: vec![false, true, false],
                    lower: vec![0.0; 3],
                    upper: vec![1e9, 1.0, 1e9],
                    columns: ["x", "y", "z"].map(String::from).to_vec(),
                    rows: vec![vec![(0, 1.0), (1, -big)], vec![(0, 1.0), (2, 1.0)]],
                    row_lower: vec![-INF, rest],
                    row_upper: vec![0.0, INF],
                    row_names: vec!["switch".into(), "need".into()],
                    ..Default::default()
                };
                let best = (rest + 10.0).min(30.0 * rest);
                let clock = Clock::new(20.0);
                let p = Problem::new(&model, &clock).unwrap();
                let mut pool = Pool::new(&model, clock, Arc::new(Mutex::new(Default::default())));
                let mut completion = Completion::new(&p);
                let mut tree = Tree::new(&p, false);
                let mut sink = Main { p: &p, pool: &mut pool, completion: &mut completion, source: "test" };
                tree.run(&mut Tools { sink: &mut sink, clock, rng: &mut Rng::new(1), nodes: usize::MAX });
                let found = pool.top().unwrap();
                assert!(tree.done() && found.violation <= crate::mip::problem::KEPT, "{big} {rest}");
                assert!((found.objective - best).abs() <= 1e-4 * best, "{big} {rest}: {} instead of {best}", found.objective);
            }
        }
    }

    /// Strong branching rules out `y = 1` in each of 120 blocks, four of them at a time.
    #[test]
    fn keeps_a_node_that_is_narrowed_many_times() {
        let mut model = Model::default();
        for _ in 0..120 {
            let j = model.cost.len();
            model.cost.extend([-1.0, 0.0, 0.0, 0.0]);
            model.integer.extend([true, false, false, false]);
            model.lower.extend([0.0; 4]);
            model.upper.extend([1.0; 4]);
            for (a, b) in [(1, 2), (2, 3), (1, 3)] {
                model.rows.push(vec![(j + a, 1.0), (j + b, 1.0)]);
                model.row_lower.push(f64::NEG_INFINITY);
                model.row_upper.push(1.0);
            }
            model.rows.push(vec![(j, -1.6), (j + 1, 1.0), (j + 2, 1.0), (j + 3, 1.0)]);
            model.row_lower.push(0.0);
            model.row_upper.push(f64::INFINITY);
        }
        let clock = Clock::new(20.0);
        let p = Problem::new(&model, &clock).unwrap();
        let mut pool = Pool::new(&model, clock, Arc::new(Mutex::new(Default::default())));
        let mut tree = Tree::new(&p, false);
        // No cuts, which would settle the columns first.
        tree.root_value = 0.0;
        let mut sink = Main { p: &p, pool: &mut pool, completion: &mut None, source: "test" };
        tree.run(&mut Tools { sink: &mut sink, clock, rng: &mut Rng::new(1), nodes: usize::MAX });
        assert!(tree.done());
        assert_eq!(pool.top().map(|b| b.objective), Some(0.0));
    }
}
