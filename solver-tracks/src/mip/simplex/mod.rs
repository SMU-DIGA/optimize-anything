//! Bounded dual and primal simplex on sparse data.
//!
//! Dual simplex with steepest edge weights (Forrest and Goldfarb 1992), a bound flipping
//! ratio test with a Harris tolerance (Maros 2003) and cost perturbation in `dual.rs`. A
//! Devex primal phase in `primal.rs` removes shifts and perturbation. The basis is a
//! Markowitz LU with Forrest-Tomlin updates in `factor.rs`. Rows are `A x - s = 0` with a
//! bounded logical `s` for each.
//!
//! A solve after an optimal one goes on from its values, reduced costs, weights and factors,
//! so a changed bound costs one triangular solve and the pivots. A basis carries its weights.
//!
//! Simplifications: no presolve, one pricing rule, large temporary bounds instead of a first
//! phase for dual infeasible starts.
//!
//! The check of old factors before the last answer, the cost perturbation, the partition of the
//! rows and the exact dual objective follow `simplex/HEkk.cpp`, `simplex/HEkkDual.cpp` and
//! `util/HighsSparseMatrix.cpp`. Parts follow HiGHS 1.10.0, Copyright (c) 2024 HiGHS, MIT
//! License; see THIRD_PARTY.md.
mod dual;
mod factor;
mod primal;
#[cfg(test)]
mod tests;

use crate::util::{Clock, Rng};
use factor::{Factor, Work};

const NONE: usize = usize::MAX;
/// Allowed violation of a bound, in original units where the scale is moderate.
const PRIMAL: f64 = 1e-7;
/// Allowed wrong sign of a reduced cost, where the largest cost is near one. Costs of very
/// different size need this for six digits of the objective.
const DUAL: f64 = 1e-9;
const PIVOT: f64 = 1e-7;
const INF: f64 = f64::INFINITY;
/// Least perturbation of a cost, relative to one plus its size.
const PERTURB: f64 = 5e-6;
/// Pivots before the costs are perturbed, where they are not from the start.
const PATIENCE: usize = 1000;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Status {
    Optimal,
    /// No feasible point, or none below `cutoff`.
    Infeasible,
    Unbounded,
    /// Out of time or iterations. `feasible` tells whether the point can be used.
    Limit,
}

/// Compressed columns or rows.
#[derive(Clone, Debug, Default)]
pub struct Sparse {
    pub start: Vec<usize>,
    pub index: Vec<u32>,
    pub value: Vec<f64>,
}

impl Sparse {
    pub fn at(&self, k: usize) -> impl Iterator<Item = (usize, f64)> + '_ {
        let r = self.start[k]..self.start[k + 1];
        self.index[r.clone()].iter().map(|&i| i as usize).zip(self.value[r].iter().copied())
    }
    pub fn len(&self, k: usize) -> usize {
        self.start[k + 1] - self.start[k]
    }
    pub fn count(&self) -> usize {
        self.start.len() - 1
    }
    pub fn from_lists<'a>(lists: impl Iterator<Item = &'a Vec<(usize, f64)>>) -> Self {
        let mut s = Self { start: vec![0], ..Self::default() };
        for list in lists {
            for &(j, a) in list {
                s.index.push(j as u32);
                s.value.push(a);
            }
            s.start.push(s.index.len());
        }
        s
    }
    pub fn transposed(&self, width: usize) -> Self {
        let mut start = vec![0usize; width + 1];
        for &j in &self.index {
            start[j as usize + 1] += 1;
        }
        for j in 0..width {
            start[j + 1] += start[j];
        }
        let mut next = start.clone();
        let (mut index, mut value) = (vec![0u32; self.index.len()], vec![0.0; self.index.len()]);
        for i in 0..self.count() {
            for (j, a) in self.at(i) {
                index[next[j]] = i as u32;
                value[next[j]] = a;
                next[j] += 1;
            }
        }
        Self { start, index, value }
    }
}

/// State of every variable, structural ones first, then the logicals of the rows. The weights
/// of the basic ones come along and only save time, so they do not count in a comparison.
#[derive(Clone, Debug, Default)]
pub struct Basis {
    state: Vec<u8>,
    weight: Vec<f32>,
}

impl PartialEq for Basis {
    fn eq(&self, other: &Self) -> bool {
        self.state == other.state
    }
}
impl Eq for Basis {}

impl Basis {
    /// The same basis after `count` new structural variables, nonbasic at their lower bound, behind the first `n`.
    pub fn widened(mut self, n: usize, count: usize) -> Self {
        self.state.splice(n..n, std::iter::repeat_n(LOWER, count));
        self
    }
    /// Whether structural variable `j` rests at its lower bound.
    pub fn rests(&self, j: usize) -> bool {
        self.state[j] == LOWER
    }
    /// The same basis without the structural variables for which `keep` is false. They must rest at a bound.
    pub fn narrowed(mut self, keep: &[bool]) -> Self {
        let mut j = 0;
        self.state.retain(|_| (keep.get(j).copied().unwrap_or(true), j += 1).0);
        self
    }
}

const LOWER: u8 = 0;
const UPPER: u8 = 1;
const BASIC: u8 = 2;

#[derive(Clone, Debug)]
pub struct Simplex {
    n: usize,
    m: usize,
    cols: Sparse,
    /// The entries of active columns come first in every row, up to `active_end`.
    rows: Sparse,
    active_end: Vec<usize>,
    /// Structural columns that are nonbasic and not fixed. Only those take part in pricing.
    active: Vec<bool>,
    col_scale: Vec<f64>,
    row_scale: Vec<f64>,
    cost_scale: f64,
    /// The smallest scaled cost that is not zero.
    least: f64,
    floor: f64,
    cost: Vec<f64>,
    work_cost: Vec<f64>,
    lo: Vec<f64>,
    hi: Vec<f64>,
    x: Vec<f64>,
    d: Vec<f64>,
    /// Where a nonbasic variable may go: up 1, down -1, both ways 2. Zero for fixed and basic ones.
    side: Vec<i8>,
    head: Vec<usize>,
    /// Position in the basis or `NONE`.
    place: Vec<usize>,
    /// Squared norms of the rows of the inverse.
    weight: Vec<f64>,
    /// Value, bounds and tolerance of the basic variables by position.
    bx: Vec<f64>,
    bl: Vec<f64>,
    bu: Vec<f64>,
    slack: Vec<f64>,
    factor: Factor,
    /// The factors belong to the basis.
    factored: bool,
    /// Values and reduced costs are those of an optimum, up to the bounds in `changed`.
    ready: bool,
    /// Reduced costs belong to the basis and the true costs, those of fixed columns included.
    priced: bool,
    /// `work_cost` differs from `cost`.
    shifted: bool,
    changed: Vec<u32>,
    prices: Work,
    full: Work,
    space: dual::Space,
    pub iterations: usize,
    pub feasible: bool,
    /// A solve ends as `Infeasible` once the dual objective proves that no point is below this value.
    /// It can still end as `Optimal` with an objective at or slightly above it.
    pub cutoff: f64,
    /// Row multipliers that show that no point exists, up to their sign. Empty unless a solve just found so.
    pub ray: Vec<f64>,
    rng: Rng,
}

/// Power of two that brings the geometric mean of the extremes near one.
fn power(low: f64, high: f64) -> f64 {
    if high > 0.0 {
        (1.0 / (low * high).sqrt()).log2().round().exp2()
    } else {
        1.0
    }
}

impl Simplex {
    /// Columns of `rows` are the structural variables. The first bounds are those of the columns, then of the rows.
    pub fn new(mut rows: Sparse, cost: &[f64], lo: &[f64], hi: &[f64], row_lo: &[f64], row_hi: &[f64]) -> Self {
        let (n, m) = (cost.len(), rows.count());
        let (mut col_scale, mut row_scale) = (vec![1.0f64; n], vec![1.0f64; m]);
        for _ in 0..3 {
            let mut range = vec![(INF, 0.0f64); n];
            for i in 0..m {
                let (mut low, mut high) = (INF, 0.0f64);
                for (j, a) in rows.at(i) {
                    let a = a.abs() * col_scale[j];
                    (low, high) = (low.min(a), high.max(a));
                }
                row_scale[i] = power(low, high);
                for (j, a) in rows.at(i) {
                    let a = a.abs() * row_scale[i];
                    range[j] = (range[j].0.min(a), range[j].1.max(a));
                }
            }
            for j in 0..n {
                col_scale[j] = power(range[j].0, range[j].1);
            }
        }
        for i in 0..m {
            for k in rows.start[i]..rows.start[i + 1] {
                rows.value[k] *= row_scale[i] * col_scale[rows.index[k] as usize];
            }
        }
        let zeros = || vec![0.0; n + m];
        let mut s = Self {
            n,
            m,
            cols: rows.transposed(n),
            active_end: rows.start[..m].to_vec(),
            rows,
            active: vec![false; n],
            col_scale,
            row_scale,
            cost_scale: 1.0,
            least: INF,
            floor: -INF,
            cost: zeros(),
            work_cost: zeros(),
            lo: zeros(),
            hi: zeros(),
            x: zeros(),
            d: zeros(),
            side: vec![0; n + m],
            head: (n..n + m).collect(),
            place: (0..n + m).map(|j| if j < n { NONE } else { j - n }).collect(),
            weight: vec![1.0; m],
            bx: Vec::new(),
            bl: Vec::new(),
            bu: Vec::new(),
            slack: Vec::new(),
            factor: Factor::default(),
            factored: false,
            ready: false,
            priced: false,
            shifted: false,
            changed: Vec::new(),
            prices: Work::default(),
            full: Work::default(),
            space: dual::Space::default(),
            iterations: 0,
            feasible: false,
            cutoff: INF,
            ray: Vec::new(),
            rng: Rng::new(7),
        };
        s.resize();
        s.set_cost(cost);
        for j in 0..n {
            s.set_bounds(j, lo[j], hi[j]);
        }
        for i in 0..m {
            s.set_bounds(n + i, row_lo[i], row_hi[i]);
        }
        s
    }

    /// Fits the arrays by position and the work space to a new number of rows.
    fn resize(&mut self) {
        let m = self.m;
        for list in [&mut self.bx, &mut self.bl, &mut self.bu, &mut self.slack] {
            list.resize(m, 0.0);
        }
        (self.prices, self.full) = (Work::new(m), Work::new(m));
        self.space = dual::Space::new(self.n, m);
        (self.factored, self.ready, self.priced) = (false, false, false);
    }

    pub fn rows(&self) -> usize {
        self.m
    }

    pub fn basis(&self) -> Basis {
        let state = |j: usize| if self.place[j] != NONE { BASIC } else if self.x[j] == self.hi[j] && self.lo[j] < self.hi[j] { UPPER } else { LOWER };
        Basis {
            state: (0..self.n + self.m).map(state).collect(),
            weight: self.place.iter().filter(|&&r| r != NONE).map(|&r| self.weight[r] as f32).collect(),
        }
    }

    /// Takes over a basis. Rows that it does not know yet get a basic logical. A wrong number of
    /// basic variables is repaired with logicals. Factors stay if the basic variables are the same.
    pub fn set_basis(&mut self, basis: &Basis) {
        let total = self.n + self.m;
        let mut weights = basis.weight.iter();
        let mut basic = Vec::with_capacity(self.m);
        let mut weight = Vec::with_capacity(self.m);
        for j in 0..total {
            let state = basis.state.get(j).copied().unwrap_or(BASIC);
            let known = if state == BASIC { weights.next().map_or(1.0, |&w| f64::from(w)) } else { 1.0 };
            if state == BASIC && basic.len() < self.m {
                basic.push(j);
                weight.push(known);
            } else if state == UPPER && self.hi[j] < INF {
                self.x[j] = self.hi[j];
            } else {
                self.x[j] = if self.lo[j] > -INF { self.lo[j] } else if self.hi[j] < INF { self.hi[j] } else { 0.0 };
            }
        }
        if basic.len() < self.m {
            let mut inside = vec![false; total];
            basic.iter().for_each(|&j| inside[j] = true);
            let missing = self.m - basic.len();
            basic.extend((self.n..total).filter(|&j| !inside[j]).take(missing));
            weight.resize(self.m, 1.0);
        }
        if self.factored && basic.iter().all(|&j| self.place[j] != NONE) {
            basic.iter().zip(&weight).for_each(|(&j, &w)| self.weight[self.place[j]] = w);
        } else {
            self.place.fill(NONE);
            basic.iter().enumerate().for_each(|(r, &j)| self.place[j] = r);
            (self.head, self.weight) = (basic, weight);
            self.factored = false;
        }
        (self.ready, self.priced) = (false, false);
    }

    /// Adds rows `lo <= a x <= hi` below the others. Their logicals enter the basis.
    pub fn append(&mut self, added: &[(Vec<(usize, f64)>, f64, f64)]) {
        for (row, lo, hi) in added {
            let (mut low, mut high) = (INF, 0.0f64);
            for &(j, a) in row {
                let a = a.abs() * self.col_scale[j];
                (low, high) = (low.min(a), high.max(a));
            }
            let scale = power(low, high);
            for &(j, a) in row {
                self.rows.index.push(j as u32);
                self.rows.value.push(a * scale * self.col_scale[j]);
            }
            self.rows.start.push(self.rows.index.len());
            self.row_scale.push(scale);
            let j = self.n + self.m;
            for list in [&mut self.cost, &mut self.work_cost, &mut self.x, &mut self.d] {
                list.push(0.0);
            }
            self.lo.push(lo * scale);
            self.hi.push(hi * scale);
            self.side.push(0);
            self.place.push(self.m);
            self.head.push(j);
            self.weight.push(1.0);
            self.m += 1;
        }
        self.cols = self.rows.transposed(self.n);
        self.partition();
        self.resize();
    }

    /// Drops the rows for which `keep` is false. Only rows with a basic logical may go, others stay.
    /// Returns what was kept.
    pub fn retain_rows(&mut self, keep: &[bool]) -> Vec<bool> {
        let kept: Vec<bool> = (0..self.m).map(|i| keep[i] || self.place[self.n + i] == NONE).collect();
        let n = self.n;
        let stays = |j: usize| j < n || kept[j - n];
        let mut basis = self.basis();
        let mut basic = (0..n + self.m).filter(|&j| self.place[j] != NONE);
        basis.weight.retain(|_| basic.next().is_some_and(stays));
        let mut rows = Sparse { start: vec![0], ..Sparse::default() };
        for i in (0..self.m).filter(|&i| kept[i]) {
            let r = self.rows.start[i]..self.rows.start[i + 1];
            rows.index.extend_from_slice(&self.rows.index[r.clone()]);
            rows.value.extend_from_slice(&self.rows.value[r]);
            rows.start.push(rows.index.len());
        }
        for list in [&mut self.cost, &mut self.work_cost, &mut self.x, &mut self.d, &mut self.lo, &mut self.hi] {
            let mut j = 0;
            list.retain(|_| (stays(j), j += 1).0);
        }
        let mut j = 0;
        self.side.retain(|_| (stays(j), j += 1).0);
        let mut j = 0;
        basis.state.retain(|_| (stays(j), j += 1).0);
        let mut i = 0;
        self.row_scale.retain(|_| (kept[i], i += 1).0);
        self.rows = rows;
        self.cols = self.rows.transposed(n);
        self.m = self.row_scale.len();
        self.place.truncate(n + self.m);
        self.partition();
        self.resize();
        self.set_basis(&basis);
        kept
    }

    /// The variable that is basic at place `r`.
    pub fn basic(&self, r: usize) -> usize {
        self.head[r]
    }

    /// Row multipliers `y` in the units of the original rows. The sum of `y[i] * row i` is the tableau
    /// row of place `r`, with coefficient 1 for its basic variable. Needs a basis just solved.
    pub fn multipliers_of(&self, r: usize) -> Vec<(usize, f64)> {
        let mut rho = Work::new(self.m);
        rho.add(r, 1.0);
        self.factor.btran(&mut rho);
        let own = self.scale(self.head[r]);
        rho.iter().map(|(i, v)| (i, v * self.row_scale[i] * own)).collect()
    }

    fn scale(&self, j: usize) -> f64 {
        if j < self.n {
            self.col_scale[j]
        } else {
            1.0 / self.row_scale[j - self.n]
        }
    }
    pub fn set_bounds(&mut self, j: usize, lo: f64, hi: f64) {
        let s = self.scale(j);
        let (lo, hi) = (lo / s, hi / s);
        if lo != self.lo[j] || hi != self.hi[j] {
            (self.lo[j], self.hi[j]) = (lo, hi);
            if self.ready {
                self.changed.push(j as u32);
            }
        }
    }
    /// The largest scaled cost becomes one, so that the dual tolerance means the same everywhere.
    pub fn set_cost(&mut self, cost: &[f64]) {
        let top = (0..self.n).fold(0.0f64, |t, j| t.max((cost[j] * self.col_scale[j]).abs()));
        self.cost_scale = if top > 0.0 { top.log2().round().exp2() } else { 1.0 };
        for j in 0..self.n {
            self.cost[j] = cost[j] * self.col_scale[j] / self.cost_scale;
        }
        self.least = self.cost.iter().filter(|c| **c != 0.0).fold(INF, |t, c| t.min(c.abs()));
        (self.ready, self.priced, self.shifted) = (false, false, true);
    }
    pub fn value(&self, j: usize) -> f64 {
        self.x[j] * self.scale(j)
    }
    pub fn is_basic(&self, j: usize) -> bool {
        self.place[j] != NONE
    }
    /// For the true costs after `Optimal`, `Unbounded` and `Limit`, without a meaning after `Infeasible`.
    pub fn reduced_cost(&self, j: usize) -> f64 {
        self.d[j] * self.cost_scale / self.scale(j)
    }
    pub fn values(&self) -> Vec<f64> {
        (0..self.n).map(|j| self.value(j)).collect()
    }
    pub fn objective(&self) -> f64 {
        (0..self.n).map(|j| self.x[j] * self.cost[j]).sum::<f64>() * self.cost_scale
    }
    /// Row prices for the true costs. Positive prices act on the lower side.
    pub fn prices(&self) -> Vec<f64> {
        let mut y = Work::new(self.m);
        self.multipliers(&self.cost, &mut y);
        y.v.iter().zip(&self.row_scale).map(|(v, s)| v * s * self.cost_scale).collect()
    }

    /// Lower bound on the objective of every point within the present bounds, from the reduced costs
    /// of the last solve. `-INF` after `Infeasible` and where a reduced cost asks for an infinite bound.
    /// Bounds may have changed since the solve, so this prices a branch without a pivot.
    pub fn dual_bound(&self) -> f64 {
        if self.priced {
            self.lagrangian(&self.d) * self.cost_scale
        } else {
            -INF
        }
    }

    /// After `Optimal`: a reduced cost within the tolerance pulls towards an infinite bound and is
    /// not small beside the smallest cost. The dual bound does not see it.
    fn vague(&self) -> bool {
        let least = (1e-6 * self.least).max(1e-14);
        least < DUAL && self.priced && (0..self.n + self.m).any(|j| {
            let d = self.d[j];
            self.place[j] == NONE && (d > least && self.lo[j] == -INF || d < -least && self.hi[j] == INF)
        })
    }

    /// After `Optimal`: the objective, or the bound from the reduced costs where the two do not agree.
    pub fn floor(&self) -> f64 {
        self.floor
    }

    /// Dual objective for reduced costs `d` of the true costs. Signs within the tolerance count as zero
    /// where the bound is infinite.
    fn lagrangian(&self, d: &[f64]) -> f64 {
        let mut total = 0.0;
        for (j, &d) in d.iter().enumerate() {
            if d != 0.0 && self.place[j] == NONE {
                let bound = if d > 0.0 { self.lo[j] } else { self.hi[j] };
                if bound.abs() < INF {
                    total += d * bound;
                } else if d.abs() > DUAL {
                    return -INF;
                }
            }
        }
        total
    }

    /// Strong branching: at most `iterations` dual pivots after a change of the bounds of `j`. Returns the
    /// status and a valid lower bound on the objective of that branch, `INF` if it is infeasible or
    /// reaches `cutoff`. Bounds, basis, point and factors are those from before afterwards, and
    /// `iterations` keeps counting. Meant for a program that has just been solved.
    pub fn probe(&mut self, clock: &Clock, j: usize, lo: f64, hi: f64, iterations: usize) -> (Status, f64) {
        if !self.ready || !self.changed.is_empty() {
            let status = self.solve(clock, usize::MAX);
            if status != Status::Optimal {
                return (status, if status == Status::Infeasible { INF } else { self.dual_bound() });
            }
        }
        let floor = self.dual_bound();
        let own = (self.lo[j], self.hi[j]);
        let lists = [&self.x, &self.d, &self.weight, &self.bx, &self.bl, &self.bu, &self.slack].map(Vec::clone);
        let (side, head, place, factor) = (self.side.clone(), self.head.clone(), self.place.clone(), self.factor.clone());
        self.set_bounds(j, lo, hi);
        let status = self.solve(clock, iterations);
        // The parent's bound holds as well.
        let bound = if status == Status::Infeasible { INF } else { self.dual_bound().max(floor) };
        (self.lo[j], self.hi[j]) = own;
        [self.x, self.d, self.weight, self.bx, self.bl, self.bu, self.slack] = lists;
        (self.side, self.head, self.place, self.factor) = (side, head, place, factor);
        self.work_cost.clone_from(&self.cost);
        self.changed.clear();
        (self.factored, self.ready, self.priced, self.shifted, self.feasible) = (true, true, true, false, true);
        self.align();
        (status, bound)
    }

    fn multipliers(&self, cost: &[f64], y: &mut Work) {
        y.clear();
        for (q, &j) in self.head.iter().enumerate() {
            if cost[j] != 0.0 {
                y.add(q, cost[j]);
            }
        }
        self.factor.btran(y);
    }

    /// New factors. Positions change with the pivot rows, weights and values go along.
    fn refactor(&mut self) {
        let m = self.m;
        for _ in 0..5 {
            let (cols, head, n) = (&self.cols, &self.head, self.n);
            let built = self.factor.build(m, &|q, out| {
                let j = head[q];
                if j < n {
                    out.extend(cols.at(j).map(|(i, a)| (i as u32, a)));
                } else {
                    out.push(((j - n) as u32, -1.0));
                }
            });
            match built {
                Ok(row_of) => {
                    let old = (self.head.clone(), self.weight.clone(), self.bx.clone());
                    for (q, &r) in row_of.iter().enumerate() {
                        let r = r as usize;
                        (self.head[r], self.weight[r], self.bx[r]) = (old.0[q], old.1[q], old.2[q]);
                        self.place[old.0[q]] = r;
                    }
                    break;
                }
                // Dependent columns leave for the logicals of the rows without a pivot.
                Err(bad) => {
                    for (q, i) in bad {
                        let (old, new) = (self.head[q], self.n + i);
                        if self.place[new] == NONE {
                            self.place[old] = NONE;
                            (self.head[q], self.place[new], self.weight[q]) = (new, q, 1.0);
                            self.x[old] = self.rest(old);
                            self.turn(old);
                            self.turn(new);
                        }
                    }
                }
            }
        }
        self.factored = true;
        for r in 0..m {
            self.load(r);
        }
    }

    /// Bounds of the variable at position `r`.
    fn load(&mut self, r: usize) {
        let j = self.head[r];
        (self.bl[r], self.bu[r]) = (self.lo[j], self.hi[j]);
        self.slack[r] = PRIMAL / self.scale(j).clamp(1.0, 100.0);
    }

    /// Signed violation of the bounds at position `r`, zero within the tolerance.
    #[inline]
    fn violation(&self, r: usize) -> f64 {
        let (x, lo, hi, slack) = (self.bx[r], self.bl[r], self.bu[r], self.slack[r]);
        if x < lo - slack {
            x - lo
        } else if x > hi + slack {
            x - hi
        } else {
            0.0
        }
    }

    /// The bound where a nonbasic variable belongs by its reduced cost.
    fn rest(&self, j: usize) -> f64 {
        let (lo, hi, d, x) = (self.lo[j], self.hi[j], self.d[j], self.x[j]);
        if lo == -INF && hi == INF {
            0.0
        } else if lo == -INF || (hi < INF && (d < -DUAL || (d <= DUAL && (x - hi).abs() < (x - lo).abs()))) {
            hi
        } else {
            lo
        }
    }

    fn side_of(&self, j: usize) -> i8 {
        let (lo, hi) = (self.lo[j], self.hi[j]);
        if self.place[j] != NONE || lo == hi {
            0
        } else if lo == -INF && hi == INF {
            2
        } else if self.x[j] == hi {
            -1
        } else {
            1
        }
    }

    /// Sets `side` and keeps the partition of the rows in step.
    fn turn(&mut self, j: usize) {
        self.side[j] = self.side_of(j);
        if j < self.n && self.active[j] != (self.side[j] != 0) {
            self.toggle(j);
        }
    }

    fn toggle(&mut self, j: usize) {
        self.active[j] = !self.active[j];
        for k in self.cols.start[j]..self.cols.start[j + 1] {
            let i = self.cols.index[k] as usize;
            let end = self.active_end[i];
            let (part, to) = if self.active[j] { (end..self.rows.start[i + 1], end) } else { (self.rows.start[i]..end, end - 1) };
            let at = part.start + self.rows.index[part].iter().position(|&c| c as usize == j).unwrap_or(0);
            self.rows.index.swap(at, to);
            self.rows.value.swap(at, to);
            self.active_end[i] = if self.active[j] { end + 1 } else { end - 1 };
        }
    }

    /// The partition from scratch, for rows in any order.
    fn partition(&mut self) {
        self.active_end.clear();
        for i in 0..self.m {
            let mut end = self.rows.start[i];
            for k in self.rows.start[i]..self.rows.start[i + 1] {
                if self.active[self.rows.index[k] as usize] {
                    self.rows.index.swap(k, end);
                    self.rows.value.swap(k, end);
                    end += 1;
                }
            }
            self.active_end.push(end);
        }
    }

    /// The partition after many changes of `side`.
    fn align(&mut self) {
        let wrong: Vec<usize> = (0..self.n).filter(|&j| self.active[j] != (self.side[j] != 0)).collect();
        if wrong.len() * 8 > self.n {
            wrong.iter().for_each(|&j| self.active[j] = !self.active[j]);
            self.partition();
        } else {
            wrong.into_iter().for_each(|j| self.toggle(j));
        }
    }

    /// Nonbasic variables go to the bound that suits their reduced cost, basic ones follow.
    fn compute_primal(&mut self) {
        for j in 0..self.n + self.m {
            if self.place[j] == NONE {
                self.x[j] = self.rest(j);
            }
            self.side[j] = self.side_of(j);
        }
        self.align();
        self.settle();
    }

    /// Basic values from the nonbasic ones as they stand.
    fn settle(&mut self) {
        let mut b = std::mem::take(&mut self.full);
        b.clear();
        for j in 0..self.n + self.m {
            if self.place[j] == NONE && self.x[j] != 0.0 {
                self.column(j, -self.x[j], &mut b);
                // The list would only cost time.
                b.list.clear();
            }
        }
        b.whole = true;
        self.factor.ftran(&mut b);
        self.bx.copy_from_slice(&b.v);
        self.full = b;
    }

    fn compute_dual(&mut self) {
        let mut y = std::mem::take(&mut self.prices);
        self.multipliers(&self.work_cost, &mut y);
        for j in 0..self.n {
            self.d[j] = if self.place[j] != NONE { 0.0 } else { self.work_cost[j] - self.cols.at(j).map(|(i, a)| a * y.v[i]).sum::<f64>() };
        }
        for i in 0..self.m {
            let j = self.n + i;
            self.d[j] = if self.place[j] != NONE { 0.0 } else { self.work_cost[j] + y.v[i] };
        }
        self.prices = y;
        self.priced = !self.shifted;
    }

    /// Largest residual of the basic values and of the prices, after `settle` and `compute_dual`.
    fn residual(&mut self) -> f64 {
        self.publish();
        let mut worst = 0.0f64;
        for i in 0..self.m {
            let (mut sum, mut size) = (-self.x[self.n + i], 1.0 + self.x[self.n + i].abs());
            for (j, a) in self.rows.at(i) {
                let t = a * self.x[j];
                sum += t;
                size = f64::max(size, t.abs());
            }
            worst = worst.max(sum.abs() / size);
        }
        for &j in &self.head {
            let sum = if j < self.n { self.cols.at(j).map(|(i, a)| a * self.prices.v[i]).sum() } else { -self.prices.v[j - self.n] };
            worst = worst.max((self.work_cost[j] - sum).abs());
        }
        worst
    }

    /// Copies the basic values to where `value` finds them.
    fn publish(&mut self) {
        for (r, &j) in self.head.iter().enumerate() {
            self.x[j] = self.bx[r];
        }
    }

    /// Shifts costs so that every nonbasic variable that cannot flip is dual feasible. With `perturb`
    /// all reduced costs move away from zero by a random amount, which breaks ties.
    fn shift(&mut self, perturb: bool) {
        for j in 0..self.n + self.m {
            let (lo, hi) = (self.lo[j], self.hi[j]);
            if self.place[j] != NONE || lo == hi {
                continue;
            }
            let old = self.d[j];
            let mut d = old;
            if lo == -INF && hi == INF {
                d = 0.0;
            } else {
                if perturb {
                    let size = (1.0 + self.rng.unit()) * PERTURB * (1.0 + self.work_cost[j].abs());
                    d += if hi == INF || (lo > -INF && d >= 0.0) { size } else { -size };
                }
                if hi == INF && d < 0.0 {
                    d = (1.0 + self.rng.unit()) * DUAL;
                } else if lo == -INF && d > 0.0 {
                    d = -(1.0 + self.rng.unit()) * DUAL;
                }
            }
            if d != old {
                self.shifted = true;
                self.work_cost[j] += d - old;
                self.d[j] = d;
            }
        }
        self.priced = !self.shifted;
    }

    /// The true costs again.
    fn unshift(&mut self) {
        if self.shifted {
            self.work_cost.clone_from(&self.cost);
            self.shifted = false;
        }
        self.compute_dual();
    }

    /// Wide temporary bounds for columns whose cost pulls them to an infinite one.
    fn enclose(&mut self) -> Vec<(usize, f64, f64)> {
        let mut boxed = Vec::new();
        for j in 0..self.n + self.m {
            let (lo, hi, d) = (self.lo[j], self.hi[j], self.d[j]);
            if self.place[j] != NONE || !((d < -DUAL && hi == INF) || (d > DUAL && lo == -INF)) {
                continue;
            }
            boxed.push((j, lo, hi));
            let base = if lo > -INF { lo } else if hi < INF { hi } else { 0.0 };
            let width = 1e4 * (1.0 + base.abs());
            if hi == INF {
                self.hi[j] = base + width;
            }
            if lo == -INF {
                self.lo[j] = base - width;
            }
        }
        boxed
    }

    /// Adds `scale` times column `j`.
    fn column(&self, j: usize, scale: f64, out: &mut Work) {
        if j < self.n {
            for (i, a) in self.cols.at(j) {
                out.add(i, a * scale);
            }
        } else {
            out.add(j - self.n, -scale);
        }
    }

    /// Entry `q` replaces the variable at position `r`, which rests at its present `x`.
    fn pivot(&mut self, r: usize, q: usize, a: f64) {
        self.factor.update(r, a);
        let out = std::mem::replace(&mut self.head[r], q);
        self.place[out] = NONE;
        self.place[q] = r;
        self.load(r);
        self.turn(out);
        self.turn(q);
        self.priced = false;
        self.iterations += 1;
    }

    /// Applies changed bounds to an optimal basis. False if a reduced cost no longer fits.
    fn follow(&mut self) -> bool {
        let mut b = std::mem::take(&mut self.space.flip);
        b.clear();
        let mut fits = true;
        for j in std::mem::take(&mut self.changed) {
            let j = j as usize;
            if self.place[j] != NONE {
                self.load(self.place[j]);
                continue;
            }
            let (to, d) = (self.rest(j), self.d[j]);
            fits &= !((d < -DUAL && self.hi[j] == INF) || (d > DUAL && self.lo[j] == -INF));
            if to != self.x[j] {
                self.column(j, self.x[j] - to, &mut b);
                self.x[j] = to;
            }
            self.turn(j);
        }
        if !b.list.is_empty() {
            self.factor.ftran(&mut b);
            for (r, t) in b.iter() {
                self.bx[r] += t;
            }
        }
        self.space.flip = b;
        fits
    }

    /// Stops as `Limit` at the deadline or after `max_iterations` more pivots.
    pub fn solve(&mut self, clock: &Clock, max_iterations: usize) -> Status {
        self.feasible = false;
        self.ray.clear();
        let empty = |s: &Self, j: usize| s.lo[j] > s.hi[j] + 1e-12;
        let crossed = if self.ready { self.changed.iter().any(|&j| empty(self, j as usize)) } else { (0..self.n + self.m).any(|j| empty(self, j)) };
        if crossed {
            self.priced = false;
            self.ready = false;
            self.changed.clear();
            return Status::Infeasible;
        }
        let end = self.iterations.saturating_add(max_iterations);
        let mut status = self.run(clock, end);
        // The largest cost sets the scale, so costs that are far smaller can vanish in the tolerance.
        for turn in 0.. {
            if status != Status::Optimal {
                break;
            }
            self.publish();
            let (value, bound) = (self.objective(), self.dual_bound());
            let loose = self.priced && value - bound > 1e-6 * value.abs().max(1.0);
            self.floor = if loose { bound } else { value };
            if turn == 2 || !loose && !self.vague() {
                break;
            }
            self.cost_scale /= 1024.0;
            self.cost.iter_mut().for_each(|c| *c *= 1024.0);
            self.least *= 1024.0;
            (self.ready, self.priced, self.shifted) = (false, false, true);
            status = self.run(clock, end);
        }
        if status == Status::Limit {
            self.unshift();
        }
        self.publish();
        self.changed.clear();
        self.ready = status == Status::Optimal;
        status
    }

    fn run(&mut self, clock: &Clock, end: usize) -> Status {
        let mut boxed = Vec::new();
        let mut perturb_at = self.iterations + PATIENCE.max(self.m / 4);
        if !self.factored {
            self.refactor();
            self.ready = false;
        }
        if !self.ready || !self.follow() {
            self.changed.clear();
            for r in 0..self.m {
                self.load(r);
            }
            self.unshift();
            boxed = self.enclose();
            // Perturbed costs lead warm starts astray, and programs where most costs are zero as well.
            let cold = self.head.iter().all(|&j| j >= self.n);
            let costly = self.cost.iter().filter(|&&c| c != 0.0).count() * 10 > self.n;
            self.shift(cold && costly);
            if cold && costly {
                perturb_at = usize::MAX;
            }
            self.compute_primal();
        }
        for round in 0..30 {
            let before = self.iterations;
            let status = self.dual(clock, end, &mut perturb_at);
            let open = !boxed.is_empty();
            for (j, lo, hi) in boxed.drain(..) {
                (self.lo[j], self.hi[j]) = (lo, hi);
                if self.place[j] != NONE {
                    self.load(self.place[j]);
                } else {
                    self.side[j] = if lo == -INF && hi == INF { 2 } else if lo > -INF { 1 } else { -1 };
                }
            }
            if status == Status::Infeasible && open {
                // The boxes may be the reason.
                self.compute_dual();
                self.shift(true);
                self.compute_primal();
                continue;
            }
            if status != Status::Optimal {
                return status;
            }
            if self.shifted || self.iterations > before || !self.priced {
                self.unshift();
                self.settle();
                if self.factor.updates() > 0 && self.residual() > 1e-9 {
                    self.refactor();
                    self.compute_dual();
                    self.settle();
                }
            }
            // Violations that no step repairs may stay a little larger.
            let loose = if round > 3 { 10.0 } else { 1.0 };
            if (0..self.m).all(|r| self.violation(r).abs() <= loose * self.slack[r]) {
                self.feasible = true;
                match self.primal(clock, end) {
                    // A nonbasic variable may still rest at a temporary bound, which no basis can tell.
                    Some(Status::Optimal) if open && (0..self.n + self.m).any(|j| self.place[j] == NONE && self.x[j] != self.rest(j)) => {}
                    Some(status) => return status,
                    None => self.compute_dual(),
                }
                self.feasible = false;
            }
            self.shift(round > 5);
            self.compute_primal();
        }
        Status::Limit
    }
}
