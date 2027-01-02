//! Search model shared by the methods: light presolve, sparse views and the pool of results.
use super::exact::{Exact, Point};
use super::presolve::Reduced;
use super::simplex::{Basis, Simplex, Sparse, Status};
use crate::mps::Model;
use crate::util::Clock;
use serde_json::{Map, Value};
use std::sync::{Arc, Mutex};

pub const INF: f64 = f64::INFINITY;
/// Row tolerance of the search, relative to the larger of 1 and the side.
pub const TOL: f64 = 1e-9;
/// Most that a plan may violate a row by, whatever the size of the side is. The checker allows this share of the side, which is
/// as much as one unit where a large number switches a row off.
pub const KEPT: f64 = 1e-6;

/// `row_lo <= rows x <= row_hi` with tightened bounds. Columns keep their input order.
#[derive(Clone, Debug)]
pub struct Problem {
    pub n: usize,
    pub m: usize,
    pub cost: Vec<f64>,
    pub integer: Vec<bool>,
    /// Integer, or whole in some best solution for any choice of the integers. For cuts.
    pub whole: Vec<bool>,
    pub lo: Vec<f64>,
    pub hi: Vec<f64>,
    pub rows: Sparse,
    pub cols: Sparse,
    pub row_lo: Vec<f64>,
    pub row_hi: Vec<f64>,
    pub continuous: usize,
}

fn gcd(a: u64, b: u64) -> u64 {
    if b == 0 {
        a
    } else {
        gcd(b, a % b)
    }
}

/// Finite part and number of infinite terms of the least activity.
pub fn least(rows: &Sparse, i: usize, lo: &[f64], hi: &[f64]) -> (f64, usize) {
    let (mut sum, mut inf) = (0.0, 0);
    for (j, a) in rows.at(i) {
        let v = if a > 0.0 { lo[j] } else { hi[j] };
        if v.is_finite() {
            sum += a * v;
        } else {
            inf += 1;
        }
    }
    (sum, inf)
}

impl Problem {
    /// Bound tightening by row activity, singleton rows, whole-number rows. `Err` proves infeasibility up to rounding.
    pub fn new(model: &Model, clock: &Clock) -> Result<Self, String> {
        let n = model.cost.len();
        let (mut lo, mut hi) = (model.lower.clone(), model.upper.clone());
        for j in 0..n {
            if model.integer[j] {
                (lo[j], hi[j]) = (lo[j].ceil(), hi[j].floor());
            }
        }
        let mut rows = Sparse { start: vec![0], ..Sparse::default() };
        let (mut row_lo, mut row_hi) = (Vec::new(), Vec::new());
        for (i, row) in model.rows.iter().enumerate() {
            let (mut a, mut b) = (model.row_lower[i], model.row_upper[i]);
            if a == -INF && b == INF {
                continue;
            }
            if let [(j, v)] = row[..] {
                let (p, q) = if v > 0.0 { (a / v, b / v) } else { (b / v, a / v) };
                let (p, q) = if model.integer[j] { ((p - 1e-9).ceil(), (q + 1e-9).floor()) } else { (p, q) };
                (lo[j], hi[j]) = (lo[j].max(p), hi[j].min(q));
                continue;
            }
            let mut unit = 1.0;
            if !row.is_empty() && row.iter().all(|e| model.integer[e.0] && e.1 == e.1.trunc() && e.1.abs() < 1e12) {
                let g = row.iter().fold(0u64, |g, e| gcd(e.1.abs() as u64, g)).max(1);
                unit = g as f64;
                (a, b) = ((a / unit - 1e-9).ceil(), (b / unit + 1e-9).floor());
            }
            for &(j, v) in row {
                rows.index.push(j as u32);
                rows.value.push(v / unit);
            }
            rows.start.push(rows.index.len());
            row_lo.push(a);
            row_hi.push(b);
        }
        let mut p = Self {
            n,
            m: row_lo.len(),
            cost: model.cost.clone(),
            integer: model.integer.clone(),
            whole: model.integer.clone(),
            lo,
            hi,
            cols: Sparse::default(),
            rows,
            row_lo,
            row_hi,
            continuous: model.integer.iter().filter(|i| !**i).count(),
        };
        for _ in 0..5 {
            if clock.over() || !p.tighten()? {
                break;
            }
        }
        for j in 0..n {
            if p.lo[j] > p.hi[j] {
                if p.lo[j] > p.hi[j] + 1e-6 * p.hi[j].abs().max(1.0) {
                    return Err("Infeasible bounds".into());
                }
                p.hi[j] = p.lo[j];
            }
        }
        p.drop_redundant();
        p.cols = p.rows.transposed(n);
        Ok(p)
    }

    fn tighten(&mut self) -> Result<bool, String> {
        let mut changed = 0;
        for i in 0..self.m {
            for side in [1.0, -1.0] {
                // side * row <= limit
                let limit = if side > 0.0 { self.row_hi[i] } else { -self.row_lo[i] };
                if limit == INF {
                    continue;
                }
                let (lo, hi) = if side > 0.0 { (&self.lo, &self.hi) } else { (&self.hi, &self.lo) };
                let (sum, inf) = least(&self.rows, i, lo, hi);
                let sum = side * sum;
                if inf > 1 {
                    continue;
                }
                if inf == 0 && sum > limit + 1e-6 * limit.abs().max(1.0) {
                    return Err("Infeasible rows".into());
                }
                for k in self.rows.start[i]..self.rows.start[i + 1] {
                    let (j, a) = (self.rows.index[k] as usize, side * self.rows.value[k]);
                    let own = if a > 0.0 { self.lo[j] } else { self.hi[j] };
                    if inf == 1 && own.is_finite() {
                        continue;
                    }
                    let rest = if own.is_finite() { sum - a * own } else { sum };
                    let mut v = (limit - rest) / a;
                    if self.integer[j] {
                        v = if a > 0.0 { (v + 1e-6).floor() } else { (v - 1e-6).ceil() };
                    }
                    let old = if a > 0.0 { self.hi[j] } else { self.lo[j] };
                    let gain = if a > 0.0 { old - v } else { v - old };
                    // Continuous bounds move only when it pays, and huge ones only add rounding errors.
                    let width = (self.hi[j] - self.lo[j]).min(1e30);
                    if !(gain > if self.integer[j] { 0.5 } else { 1e-3 * width.max(1e-3) }) || v.abs() > 1e8 {
                        continue;
                    }
                    if a > 0.0 {
                        self.hi[j] = v.max(self.lo[j]);
                    } else {
                        self.lo[j] = v.min(self.hi[j]);
                    }
                    changed += 1;
                }
            }
        }
        Ok(changed > 0)
    }

    fn drop_redundant(&mut self) {
        let (mut rows, mut row_lo, mut row_hi) = (Sparse { start: vec![0], ..Sparse::default() }, Vec::new(), Vec::new());
        for i in 0..self.m {
            let (low, a) = least(&self.rows, i, &self.lo, &self.hi);
            let (high, b) = least(&self.rows, i, &self.hi, &self.lo);
            let (free_lo, free_hi) = (a == 0 && low >= self.row_lo[i], b == 0 && high <= self.row_hi[i]);
            if (self.row_lo[i] == -INF || free_lo) && (self.row_hi[i] == INF || free_hi) {
                continue;
            }
            for (j, v) in self.rows.at(i) {
                rows.index.push(j as u32);
                rows.value.push(v);
            }
            rows.start.push(rows.index.len());
            // An implied equality side is dropped only when the other side is not an equality.
            let equal = self.row_lo[i] == self.row_hi[i];
            row_lo.push(if free_lo && !equal { -INF } else { self.row_lo[i] });
            row_hi.push(if free_hi && !equal { INF } else { self.row_hi[i] });
        }
        self.m = row_lo.len();
        (self.rows, self.row_lo, self.row_hi) = (rows, row_lo, row_hi);
    }

    /// Back in the form of an input, for the presolve.
    pub fn model(&self) -> Model {
        Model {
            cost: self.cost.clone(),
            integer: self.integer.clone(),
            lower: self.lo.clone(),
            upper: self.hi.clone(),
            rows: (0..self.m).map(|i| self.rows.at(i).collect()).collect(),
            row_lower: self.row_lo.clone(),
            row_upper: self.row_hi.clone(),
            ..Model::default()
        }
    }

    /// The problem on the columns that the bounds leave open, and their numbers. Rows with one open
    /// column become bounds. `None` when a row cannot hold.
    pub fn restrict(&self, lo: &[f64], hi: &[f64]) -> Option<(Self, Vec<usize>)> {
        let kept: Vec<usize> = (0..self.n).filter(|&j| lo[j] < hi[j]).collect();
        let mut place = vec![usize::MAX; self.n];
        kept.iter().enumerate().for_each(|(k, &j)| place[j] = k);
        let pick = |v: &[f64]| kept.iter().map(|&j| v[j]).collect::<Vec<f64>>();
        let (mut lower, mut upper) = (pick(lo), pick(hi));
        let mut rows = Sparse { start: vec![0], ..Sparse::default() };
        let (mut row_lo, mut row_hi) = (Vec::new(), Vec::new());
        for i in 0..self.m {
            let begin = rows.index.len();
            let mut fixed = 0.0;
            for (j, a) in self.rows.at(i) {
                if place[j] == usize::MAX {
                    fixed += a * lo[j];
                } else {
                    rows.index.push(place[j] as u32);
                    rows.value.push(a);
                }
            }
            let (a, b) = (self.row_lo[i] - fixed, self.row_hi[i] - fixed);
            match rows.index.len() - begin {
                0 if a > 1e-6 * self.row_lo[i].abs().max(1.0) || b < -1e-6 * self.row_hi[i].abs().max(1.0) => return None,
                0 => continue,
                1 => {
                    let (k, v) = (rows.index[begin] as usize, rows.value[begin]);
                    let (p, q) = if v > 0.0 { (a / v, b / v) } else { (b / v, a / v) };
                    let (p, q) = if self.integer[kept[k]] { ((p - 1e-6).ceil(), (q + 1e-6).floor()) } else { (p, q) };
                    (lower[k], upper[k]) = (lower[k].max(p), upper[k].min(q));
                    rows.index.truncate(begin);
                    rows.value.truncate(begin);
                    if lower[k] > upper[k] {
                        if lower[k] > upper[k] + 1e-7 * upper[k].abs().max(1.0) {
                            return None;
                        }
                        lower[k] = upper[k];
                    }
                    continue;
                }
                _ => {}
            }
            rows.start.push(rows.index.len());
            row_lo.push(a);
            row_hi.push(b);
        }
        let integer: Vec<bool> = kept.iter().map(|&j| self.integer[j]).collect();
        let mut p = Self {
            n: kept.len(),
            m: row_lo.len(),
            cost: pick(&self.cost),
            continuous: integer.iter().filter(|i| !**i).count(),
            integer,
            whole: kept.iter().map(|&j| self.whole[j]).collect(),
            lo: lower,
            hi: upper,
            rows,
            cols: Sparse::default(),
            row_lo,
            row_hi,
        };
        p.drop_redundant();
        p.cols = p.rows.transposed(p.n);
        Some((p, kept))
    }

    pub fn objective(&self, x: &[f64]) -> f64 {
        self.cost.iter().zip(x).map(|(c, v)| c * v).sum()
    }
}

/// Continuous part of the model for fixed integers, kept warm between calls.
///
/// A row with one continuous column is a bound once the integers are fixed, which
/// removes the variable upper bounds of fixed charge models from the basis.
#[derive(Clone)]
pub struct Completion {
    columns: Vec<usize>,
    place: Vec<usize>,
    rows: Vec<usize>,
    /// Row, continuous column by number, coefficient.
    single: Vec<(usize, usize, f64)>,
    /// Entry of `single` behind the lower and the upper bound of a column.
    source: Vec<[usize; 2]>,
    /// Rows without a continuous column.
    whole: Vec<usize>,
    /// A point whose program was cut off by the clock, and how far it came.
    open: Option<(Vec<f64>, Basis)>,
    /// Costs to put back. Until there is a plan any feasible point will do, and without costs it comes sooner.
    spared: Option<Vec<f64>>,
    lp: Simplex,
}

impl Completion {
    /// `None` when there is nothing to solve or the basis would be too large.
    pub fn new(p: &Problem) -> Option<Self> {
        if p.continuous == 0 {
            return None;
        }
        let mut place = vec![usize::MAX; p.n];
        let columns: Vec<usize> = (0..p.n).filter(|&j| !p.integer[j]).collect();
        for (k, &j) in columns.iter().enumerate() {
            place[j] = k;
        }
        let (mut rows, mut single, mut lists, mut whole) = (Vec::new(), Vec::new(), Vec::new(), Vec::new());
        for i in 0..p.m {
            let list: Vec<(usize, f64)> = p.rows.at(i).filter(|e| !p.integer[e.0]).map(|(j, a)| (place[j], a)).collect();
            match list[..] {
                [] => whole.push(i),
                [(k, a)] => single.push((i, k, a)),
                _ => {
                    rows.push(i);
                    lists.push(list);
                }
            }
        }
        if rows.len() > 60_000 {
            return None;
        }
        let pick = |v: &[f64]| columns.iter().map(|&j| v[j]).collect::<Vec<f64>>();
        let sides = |v: &[f64]| rows.iter().map(|&i| v[i]).collect::<Vec<f64>>();
        let lp = Simplex::new(
            Sparse::from_lists(lists.iter()),
            &pick(&p.cost),
            &pick(&p.lo),
            &pick(&p.hi),
            &sides(&p.row_lo),
            &sides(&p.row_hi),
        );
        let source = vec![[usize::MAX; 2]; columns.len()];
        Some(Self { columns, place, rows, single, source, whole, open: None, spared: None, lp })
    }

    /// Costs of the integer columns less the price of their rows after the last solve.
    pub fn reduced(&self, p: &Problem) -> Vec<f64> {
        let mut out = p.cost.clone();
        let mut charge = |i: usize, y: f64| {
            if y != 0.0 {
                for (j, a) in p.rows.at(i) {
                    out[j] -= y * a;
                }
            }
        };
        for (&i, y) in self.rows.iter().zip(self.lp.prices()) {
            charge(i, y);
        }
        for (k, source) in self.source.iter().enumerate() {
            let d = if self.lp.is_basic(k) { 0.0 } else { self.lp.reduced_cost(k) };
            let from = source[usize::from(d < 0.0)];
            if let (true, Some(&(i, _, a))) = (d != 0.0, self.single.get(from)) {
                charge(i, d / a);
            }
        }
        out
    }

    /// `solve` with other costs for this call.
    pub fn solve_priced(&mut self, p: &Problem, x: &mut [f64], cost: &[f64], clock: &Clock) -> bool {
        let pick = |c: &[f64]| self.columns.iter().map(|&j| c[j]).collect::<Vec<f64>>();
        let (other, own) = (pick(cost), pick(&p.cost));
        self.lp.set_cost(&other);
        let done = self.solve(p, x, clock);
        self.lp.set_cost(&own);
        done
    }

    /// Leaves out the costs until the first feasible point.
    pub fn spare(&mut self, p: &Problem) {
        let cost: Vec<f64> = self.columns.iter().map(|&j| p.cost[j]).collect();
        if self.spared.is_none() && cost.iter().any(|&c| c != 0.0) {
            self.lp.set_cost(&vec![0.0; cost.len()]);
            self.spared = Some(cost);
        }
    }

    /// Whether only the continuous part can still be wrong.
    fn sound(&self, p: &Problem, x: &[f64]) -> bool {
        let fits = |&i: &usize| {
            let (sum, slack) = (p.rows.at(i).map(|(j, a)| a * x[j]).sum::<f64>(), 1e-6);
            sum >= p.row_lo[i] - slack && sum <= p.row_hi[i] + slack
        };
        (0..p.n).all(|j| !p.integer[j] || (x[j] - x[j].round()).abs() < 1e-9) && self.whole.iter().all(fits)
    }

    /// Goes on with the point whose program was cut off, where it stopped. A program that is longer than every
    /// slice of the time would never end otherwise.
    pub fn resume(&mut self, p: &Problem, clock: &Clock) -> Option<Vec<f64>> {
        let (mut x, basis) = self.open.take()?;
        self.lp.set_basis(&basis);
        self.solve(p, &mut x, clock).then_some(x)
    }

    /// Best continuous values for the integers of `x`, written into `x`. False without a feasible point.
    pub fn solve(&mut self, p: &Problem, x: &mut [f64], clock: &Clock) -> bool {
        let fixed = |i: usize| p.rows.at(i).filter(|e| self.place[e.0] == usize::MAX).map(|(j, a)| a * x[j]).sum::<f64>();
        let mut bounds: Vec<[f64; 2]> = self.columns.iter().map(|&j| [p.lo[j], p.hi[j]]).collect();
        self.source.fill([usize::MAX; 2]);
        for (e, &(i, k, a)) in self.single.iter().enumerate() {
            let rest = fixed(i);
            let (mut lo, mut hi) = ((p.row_lo[i] - rest) / a, (p.row_hi[i] - rest) / a);
            if a < 0.0 {
                (lo, hi) = (hi, lo);
            }
            if lo > bounds[k][0] {
                (bounds[k][0], self.source[k][0]) = (lo, e);
            }
            if hi < bounds[k][1] {
                (bounds[k][1], self.source[k][1]) = (hi, e);
            }
        }
        for (k, b) in bounds.iter_mut().enumerate() {
            if b[0] > b[1] {
                if b[0] > b[1] + 1e-9 * b[1].abs().max(1.0) {
                    return false;
                }
                b[1] = b[0];
            }
            self.lp.set_bounds(k, b[0], b[1]);
        }
        for (k, &i) in self.rows.iter().enumerate() {
            let rest = fixed(i);
            self.lp.set_bounds(self.columns.len() + k, p.row_lo[i] - rest, p.row_hi[i] - rest);
        }
        let mut status = self.lp.solve(clock, usize::MAX);
        if status == Status::Optimal {
            if let Some(cost) = self.spared.take() {
                let first: Vec<f64> = (0..self.columns.len()).map(|k| self.lp.value(k)).collect();
                self.lp.set_cost(&cost);
                status = self.lp.solve(clock, usize::MAX);
                if !self.lp.feasible {
                    for (&j, v) in self.columns.iter().zip(first) {
                        x[j] = v.clamp(p.lo[j], p.hi[j]);
                    }
                    return true;
                }
            }
        }
        if status == Status::Infeasible || !self.lp.feasible {
            if status == Status::Limit && self.open.is_none() && self.sound(p, x) {
                self.open = Some((x.to_vec(), self.lp.basis()));
            }
            return false;
        }
        for (k, &j) in self.columns.iter().enumerate() {
            x[j] = self.lp.value(k).clamp(p.lo[j], p.hi[j]);
        }
        true
    }
}

/// What the caller can read while the search is still running.
#[derive(Clone, Debug, Default)]
pub struct Board {
    pub point: Option<Arc<Point>>,
    pub trace: Vec<(f64, f64)>,
    pub source: &'static str,
    pub bound: Option<f64>,
    pub evidence: Value,
    pub stats: Map<String, Value>,
}

/// Best points of a run. A point within `KEPT` is reported when it is better than the exact one. What only the checker
/// accepts is no plan for the search and is reported only when there is nothing else.
pub struct Pool<'a> {
    pub exact: Exact<'a>,
    pub clock: Clock,
    pub best: Option<Arc<Point>>,
    pub loose: Option<Arc<Point>>,
    pub wide: Option<Arc<Point>>,
    /// The search runs on this reduced model, `exact` stays with the original one.
    lift: Option<Reduced>,
    /// The incumbent in the space of the search.
    near: Option<Vec<f64>>,
    /// Constant of the objective in the space of the search.
    pub offset: f64,
    /// Points that failed the check in the original model.
    pub rejected: usize,
    /// Best bound so far, to stop at a proven optimum.
    pub floor: f64,
    /// Value of an answer that the search does not know.
    kept: Option<f64>,
    board: Arc<Mutex<Board>>,
}

impl<'a> Pool<'a> {
    pub fn new(model: &'a Model, clock: Clock, board: Arc<Mutex<Board>>) -> Self {
        Self {
            exact: Exact::new(model),
            clock,
            best: None,
            loose: None,
            wide: None,
            lift: None,
            near: None,
            offset: model.offset,
            rejected: 0,
            floor: -INF,
            kept: None,
            board,
        }
    }

    /// Points come from the reduced model from now on.
    pub fn through(&mut self, reduced: Reduced) {
        self.offset = reduced.model.offset;
        self.lift = Some(reduced);
    }

    /// Runs `search` on the original model instead of the reduced one.
    pub fn outside<T>(&mut self, search: impl FnOnce(&mut Self) -> T) -> T {
        let (lift, offset) = (self.lift.take(), std::mem::replace(&mut self.offset, self.exact.model.offset));
        let out = search(self);
        (self.lift, self.offset) = (lift, offset);
        out
    }

    pub fn is_reduced(&self) -> bool {
        self.lift.is_some()
    }

    /// The incumbent of the original model in the reduced one, where it need not be feasible.
    pub fn projected(&self) -> Option<Vec<f64>> {
        let x: Vec<f64> = self.top()?.x.iter().map(|v| v.float()).collect();
        self.lift.as_ref().map(|r| r.place(&x))
    }

    /// From here on the search takes place on the original model.
    pub fn leave(&mut self) {
        (self.lift, self.near) = (None, None);
        self.offset = self.exact.model.offset;
    }

    /// The incumbent as a feasible point of the reduced model.
    pub fn place(&mut self, x: Vec<f64>) {
        self.near = Some(x);
    }

    /// The search goes on without its incumbent, which stays the answer until there is a better one.
    pub fn forget(&mut self) {
        self.kept = self.top().map(|b| b.objective);
        (self.best, self.loose, self.near) = (None, None, None);
    }

    pub fn publish(&self, change: impl FnOnce(&mut Board)) {
        if let Ok(mut board) = self.board.lock() {
            change(&mut board);
        }
    }

    /// Takes a point that the search holds for feasible. True if it was accepted as a plan.
    pub fn offer(&mut self, x: &[f64], source: &'static str) -> bool {
        let full = self.lift.as_ref().map(|r| r.restore(x));
        let Some(point) = self.exact.repair(full.as_deref().unwrap_or(x)) else {
            self.rejected += 1;
            return false;
        };
        if point.violation > KEPT {
            if self.wide.as_ref().is_none_or(|b| point.objective < b.objective) {
                let point = Arc::new(point);
                self.wide = Some(point.clone());
                if self.top().is_none() && self.kept.is_none() {
                    self.publish(|b| {
                        b.stats.insert("large_violation".into(), point.violation.into());
                        b.source = source;
                        b.point = Some(point);
                    });
                }
            }
            return false;
        }
        let strict = point.violation == 0.0;
        let slot = if strict { &mut self.best } else { &mut self.loose };
        if slot.as_ref().is_none_or(|b| point.objective < b.objective) {
            let (point, now) = (Arc::new(point), self.clock.elapsed());
            *slot = Some(point.clone());
            let shown = self.top().is_some_and(|t| Arc::ptr_eq(t, &point));
            if shown && full.is_some() {
                self.near = Some(x.to_vec());
            }
            let news = self.kept.is_none_or(|k| point.objective < k);
            self.publish(|b| {
                if strict && news {
                    b.stats.insert("exact_objective".into(), point.objective.into());
                }
                if shown && news {
                    b.stats.remove("large_violation");
                    b.trace.push((now, point.objective));
                    b.source = source;
                    b.point = Some(point);
                }
            });
        }
        true
    }

    /// The answer: the better of the exact point and the one within `KEPT`. The exact one also wins when it is worse
    /// by no more than the tolerance of the checker.
    pub fn top(&self) -> Option<&Arc<Point>> {
        match (&self.best, &self.loose) {
            (Some(b), Some(l)) if l.objective < b.objective - 1e-6 * b.objective.abs().max(1.0) => Some(l),
            (Some(b), _) => Some(b),
            (None, l) => l.as_ref(),
        }
    }

    /// True when no better point can exist. `grain` is the least possible difference of two values.
    pub fn proven(&self, grain: f64) -> bool {
        let rest = 1e-9 * self.floor.abs().max(1.0);
        self.top().is_some_and(|b| b.objective <= self.floor + rest || (grain == 1.0 && b.objective - 1.0 < self.floor - rest))
    }

    /// Incumbent in floating point.
    pub fn incumbent(&self) -> Option<Vec<f64>> {
        if self.near.is_some() {
            return self.near.clone();
        }
        self.top().map(|p| p.x.iter().map(|v| v.float()).collect())
    }
}

#[cfg(test)]
pub mod tests {
    use super::*;
    use crate::util::Rng;

    /// A row with a side of a million: the checker allows one unit, a plan only `KEPT`.
    #[test]
    fn a_large_side_gives_no_room_to_a_plan() {
        let text = "NAME\nROWS\n N C\n L A\nCOLUMNS\n M1 'MARKER' 'INTORG'\n y C -1 A 0.5\n M2 'MARKER' 'INTEND'\nRHS\n R A 1000000\nBOUNDS\n UP B y 3000000\nENDATA\n";
        let m = crate::mps::parse(text.as_bytes()).unwrap();
        let board = Arc::new(Mutex::new(Board::default()));
        let mut pool = Pool::new(&m, Clock::new(9.0), board.clone());
        // Too much by half a unit: nothing better is known, so it is the answer, with a mark.
        assert!(!pool.offer(&[2_000_001.0], "test") && pool.top().is_none());
        assert!(board.lock().unwrap().point.is_some() && board.lock().unwrap().stats.contains_key("large_violation"));
        assert!(board.lock().unwrap().trace.is_empty());
        // A plan takes its place although its value is worse, and the other does not come back.
        assert!(pool.offer(&[1_999_990.0], "test") && !pool.offer(&[2_000_001.0], "test"));
        let b = board.lock().unwrap();
        assert!(b.point.as_ref().unwrap().objective == -1_999_990.0 && !b.stats.contains_key("large_violation") && b.trace.len() == 1);
    }

    /// Flows from three sources through arcs that an integer column opens, with room for all.
    pub fn random(rng: &mut Rng) -> Model {
        let mut m = Model::default();
        let sinks = 4 + rng.below(12);
        for i in 0..sinks {
            m.rows.push(Vec::new());
            let need = 1.0 + rng.below(9) as f64;
            (m.row_lower.push(need), m.row_upper.push(need));
            m.row_names.push(format!("need{i}"));
        }
        for s in 0..3 {
            let mut room = Vec::new();
            for i in 0..sinks {
                let j = m.cost.len();
                m.columns.push(format!("x{j}"));
                m.cost.push(1.0 + rng.below(20) as f64);
                (m.lower.push(0.0), m.upper.push(INF), m.integer.push(false));
                m.rows[i].push((j, 1.0));
                room.push((j, 1.0));
            }
            let j = m.cost.len();
            m.columns.push(format!("open{s}"));
            (m.cost.push(5.0), m.lower.push(0.0), m.upper.push(1.0), m.integer.push(true));
            room.push((j, -5.0 * sinks as f64));
            m.rows.push(room);
            (m.row_lower.push(-INF), m.row_upper.push(0.0), m.row_names.push(format!("room{s}")));
        }
        m
    }

    fn cost(p: &Problem, x: &[f64]) -> f64 {
        p.cost.iter().zip(x).map(|(c, v)| c * v).sum()
    }

    #[test]
    fn sparing_and_resuming_keep_the_optimum() {
        let mut rng = Rng::new(3);
        for _ in 0..200 {
            let model = random(&mut rng);
            let clock = Clock::new(60.0);
            let p = Problem::new(&model, &clock).unwrap();
            let open: Vec<f64> = (0..p.n).map(|j| if p.integer[j] { 1.0 } else { 0.0 }).collect();
            let (mut plain, mut spared, mut cut) = (Completion::new(&p).unwrap(), Completion::new(&p).unwrap(), Completion::new(&p).unwrap());
            let (mut a, mut b, mut c) = (open.clone(), open.clone(), open.clone());
            assert!(plain.solve(&p, &mut a, &clock));
            spared.spare(&p);
            assert!(spared.solve(&p, &mut b, &clock) && spared.spared.is_none());
            assert!((cost(&p, &a) - cost(&p, &b)).abs() < 1e-6);
            // No time at all: the point is kept and finished later.
            assert!(!cut.solve(&p, &mut c, &Clock::new(0.0)));
            assert!(cut.open.is_some());
            let c = cut.resume(&p, &clock).unwrap();
            assert!((cost(&p, &a) - cost(&p, &c)).abs() < 1e-6);
            assert!(cut.open.is_none() && cut.resume(&p, &clock).is_none());
            // With everything closed there is no plan, and nothing to go on with.
            assert!(!cut.solve(&p, &mut vec![0.0; p.n], &clock) && cut.open.is_none());
        }
    }
}
