//! Dual simplex iterations.
//!
//! The leaving row, the infeasibility list with a cutoff for sparse steps, the tolerances of the
//! ratio test, its work groups and the choice among them follow `simplex/HEkkDual.cpp`,
//! `simplex/HEkkDualRHS.cpp` and `simplex/HEkkDualRow.cpp`. Parts follow HiGHS 1.10.0, Copyright
//! (c) 2024 HiGHS, MIT License; see THIRD_PARTY.md.
use super::*;

/// Work space that lives as long as the program, so that a short solve allocates nothing.
#[derive(Clone, Debug, Default)]
pub struct Space {
    pub rho: Work,
    pub column: Work,
    pub tau: Work,
    pub flip: Work,
    /// Tableau row, dense and as a list.
    alpha: Vec<f64>,
    pub row: Vec<(u32, f64)>,
    /// Candidates of the ratio test with their positive entries and distances of the reduced costs
    /// to zero, and where each group ends.
    candidates: Vec<(u32, f64, f64)>,
    groups: Vec<usize>,
    misses: Misses,
}

impl Space {
    pub fn new(n: usize, m: usize) -> Self {
        let [rho, column, tau, flip] = [(); 4].map(|()| Work::new(m));
        let misses = Misses { square: vec![0.0; m], listed: vec![false; m], ..Misses::default() };
        Self { rho, column, tau, flip, alpha: vec![0.0; n], misses, ..Self::default() }
    }
}

/// Squared violations by position, and a list of the ones worth a look.
#[derive(Clone, Debug, Default)]
struct Misses {
    square: Vec<f64>,
    list: Vec<u32>,
    listed: Vec<bool>,
    /// Smaller scores are not in the list.
    cutoff: f64,
    /// Too many to list.
    all: bool,
    scores: Vec<f64>,
}

impl Misses {
    /// The list from scratch. With `few` changes per step a list of the best scores lasts for a while.
    fn collect(&mut self, weight: &[f64], few: bool) {
        self.listed.fill(false);
        self.list.clear();
        self.cutoff = 0.0;
        self.list.extend((0..self.square.len() as u32).filter(|&r| self.square[r as usize] > 0.0));
        let (m, count) = (self.square.len(), self.list.len());
        if few && count > 500.max(m / 100) {
            self.scores.clear();
            self.scores.extend(self.list.iter().map(|&r| self.square[r as usize] / weight[r as usize]));
            let top = self.scores.iter().fold(0.0f64, |t, &s| t.max(s));
            let keep = 500.max(count / 1000).min(count - 1);
            let at = *self.scores.select_nth_unstable_by(keep, |a, b| b.total_cmp(a)).1;
            self.cutoff = (0.99999 * top).min(1.00001 * at);
            self.list.retain(|&r| self.square[r as usize] >= self.cutoff * weight[r as usize]);
        }
        self.all = self.list.len() * 5 > m;
        if self.all {
            self.cutoff = 0.0;
        } else {
            self.list.iter().for_each(|&r| self.listed[r as usize] = true);
        }
    }

    #[inline]
    fn put(&mut self, r: usize, miss: f64, weight: f64) {
        self.square[r] = miss * miss;
        if !self.all && miss != 0.0 && miss * miss > self.cutoff * weight && !self.listed[r] {
            self.listed[r] = true;
            self.list.push(r as u32);
        }
    }

    /// Position with the largest squared violation per weight. The scan starts anywhere, so ties
    /// are broken at random.
    fn best(&mut self, weight: &[f64], few: bool, rng: &mut Rng) -> usize {
        for _ in 0..2 {
            let mut best = (NONE, 0.0);
            let mut look = |r: usize| {
                let s = self.square[r];
                if s > best.1 * weight[r] {
                    best = (r, s / weight[r]);
                }
            };
            if self.all {
                let start = rng.below(self.square.len());
                (start..self.square.len()).chain(0..start).for_each(&mut look);
            } else if !self.list.is_empty() {
                let (front, back) = self.list.split_at(rng.below(self.list.len()));
                back.iter().chain(front).for_each(|&r| look(r as usize));
            }
            if self.cutoff == 0.0 || best.1 > 0.99 * self.cutoff {
                return best.0;
            }
            self.collect(weight, few);
        }
        NONE
    }
}

/// Distance to zero with the Harris tolerance. The relative part makes sure that a large one passes
/// its own test.
#[inline]
fn relaxed(tight: f64) -> f64 {
    tight.max(0.0) * (1.0 + 1e-12) + DUAL
}

impl Simplex {
    /// Pivots until no basic variable violates a bound. Optimal means that for the work costs.
    /// After `perturb_at` iterations in all the costs are perturbed.
    pub(super) fn dual(&mut self, clock: &Clock, end: usize, perturb_at: &mut usize) -> Status {
        let mut space = std::mem::take(&mut self.space);
        let status = self.dual_steps(&mut space, clock, end, perturb_at);
        self.space = space;
        status
    }

    /// Violations of all positions from scratch.
    fn survey(&self, misses: &mut Misses, few: bool) {
        for r in 0..self.m {
            misses.square[r] = self.violation(r).powi(2);
        }
        misses.collect(&self.weight, few);
    }

    fn restart(&mut self, perturb: bool) {
        self.refactor();
        self.compute_dual();
        self.shift(perturb);
        self.compute_primal();
    }

    /// Objective of the present work costs and reduced costs.
    fn dual_objective(&self) -> f64 {
        (0..self.n + self.m).filter(|&j| self.place[j] == NONE).map(|j| self.d[j] * self.x[j]).sum()
    }

    fn dual_steps(&mut self, s: &mut Space, clock: &Clock, end: usize, perturb_at: &mut usize) -> Status {
        let goal = self.cutoff / self.cost_scale;
        let watch = goal < INF;
        let mut value = if watch { self.dual_objective() } else { 0.0 };
        let (mut check_at, mut wait) = (0, 5);
        let mut trouble = 0;
        self.survey(&mut s.misses, s.column.density < 0.05);
        loop {
            let late = self.iterations >= *perturb_at;
            if late || self.factor.stale() {
                if late {
                    *perturb_at = usize::MAX;
                }
                if self.factor.updates() > 0 {
                    self.refactor();
                }
                self.compute_dual();
                self.shift(late);
                self.compute_primal();
                self.survey(&mut s.misses, s.column.density < 0.05);
                value = if watch { self.dual_objective() } else { 0.0 };
            }
            if self.iterations >= end || clock.over() {
                return Status::Limit;
            }
            if watch && self.iterations >= check_at && value > goal {
                // Shifted costs do not count, so the bound is taken with the true ones.
                if self.true_bound() >= goal + 1e-9 * (1.0 + goal.abs()) {
                    return Status::Infeasible;
                }
                (check_at, wait) = (self.iterations + wait, 2 * wait);
            }
            // The row in `rho` tells the true weight. A row that was overrated goes back.
            let few = s.column.density < 0.05;
            let r = loop {
                let r = s.misses.best(&self.weight, few, &mut self.rng);
                if r == NONE {
                    return Status::Optimal;
                }
                s.rho.clear();
                s.rho.add(r, 1.0);
                self.factor.btran_leaving(&mut s.rho);
                let norm = s.rho.iter().map(|e| e.1 * e.1).sum::<f64>();
                if std::mem::replace(&mut self.weight[r], norm) >= 0.25 * norm {
                    break r;
                }
            };
            self.tableau_row(&s.rho, &mut s.alpha, &mut s.row);
            let delta = self.violation(r);
            let sign = delta.signum();
            let choice = self.choose(s, delta);
            let mut repeat = false;
            if choice.is_none() {
                // Flipping everything does not repair this row, so no point does.
                if self.contradicts(&s.rho, delta) {
                    self.ray = s.rho.v.iter().zip(&self.row_scale).map(|(v, r)| v * r).collect();
                    return Status::Infeasible;
                }
                repeat = true;
            }
            let mut pivot = (NONE, 0.0, 0.0);
            if let Some((q, b)) = choice {
                s.column.clear();
                self.column(q, 1.0, &mut s.column);
                self.factor.ftran_entering(&mut s.column);
                let a = s.column.v[r];
                pivot = (q, a, b);
                repeat = (a - b).abs() > 1e-7 * (1.0 + a.abs()) || a.abs() < PIVOT;
            }
            if repeat {
                trouble += 1;
                if trouble > 50 {
                    return Status::Limit;
                }
                if self.factor.updates() > 0 {
                    self.restart(false);
                    self.survey(&mut s.misses, few);
                    value = if watch { self.dual_objective() } else { 0.0 };
                    continue;
                }
                if pivot.1.abs() < 1e-9 {
                    // Nothing repairs this small violation. Other rows come first.
                    s.misses.square[r] = 0.0;
                    continue;
                }
            }
            let (q, a, b) = pivot;
            let mut theta = self.d[q] / b;
            if theta * sign <= 0.0 {
                // A step of zero with a cost shift keeps the entering reduced cost feasible.
                self.shifted |= self.d[q] != 0.0;
                self.work_cost[q] -= self.d[q];
                theta = 0.0;
            } else {
                self.flip(s, &mut value);
                for &(j, t) in &s.row {
                    self.d[j as usize] -= theta * t;
                }
            }
            let out = self.head[r];
            self.d[q] = 0.0;
            self.d[out] = -theta;
            let target = if sign < 0.0 { self.bl[r] } else { self.bu[r] };
            let miss = self.bx[r] - target;
            value += (theta * miss).abs();
            let step = miss / a;
            s.tau.copy(&s.rho);
            self.factor.ftran_at(&mut s.tau, &s.column.list);
            let w = self.weight[r];
            for &i in &s.column.list {
                let i = i as usize;
                let c = s.column.v[i];
                self.bx[i] -= step * c;
                let k = c / a;
                self.weight[i] = (self.weight[i] + k * (k * w - 2.0 * s.tau.v[i])).max(1e-4);
                s.misses.put(i, self.violation(i), self.weight[i]);
            }
            self.weight[r] = (w / (a * a)).max(1e-4);
            self.x[out] = target;
            self.bx[r] = self.x[q] + step;
            self.pivot(r, q, a);
            s.misses.put(r, self.violation(r), self.weight[r]);
        }
    }

    /// Moves the candidates before the chosen group to their other bounds.
    fn flip(&mut self, s: &mut Space, value: &mut f64) {
        if s.candidates.is_empty() {
            return;
        }
        s.flip.clear();
        for &(j, ..) in &s.candidates {
            let j = j as usize;
            let to = if self.side[j] > 0 { self.hi[j] } else { self.lo[j] };
            self.side[j] = -self.side[j];
            *value += self.d[j] * (to - self.x[j]);
            self.column(j, to - self.x[j], &mut s.flip);
            self.x[j] = to;
        }
        self.factor.ftran(&mut s.flip);
        for (i, t) in s.flip.iter() {
            self.bx[i] -= t;
            s.misses.put(i, self.violation(i), self.weight[i]);
        }
    }

    /// Row of the tableau from `rho`, for nonbasic variables that are not fixed.
    pub(super) fn tableau_row(&self, rho: &Work, alpha: &mut [f64], row: &mut Vec<(u32, f64)>) {
        row.clear();
        let work: usize = rho.list.iter().map(|&i| self.active_end[i as usize] - self.rows.start[i as usize]).sum();
        // A scan of all columns afterwards is cheaper than a list when most are hit.
        let scan = work * 10 > self.n;
        for (i, t) in rho.iter() {
            let r = self.rows.start[i]..self.active_end[i];
            let entries = self.rows.index[r.clone()].iter().zip(&self.rows.value[r]);
            if scan {
                entries.for_each(|(&j, a)| alpha[j as usize] += t * a);
            } else {
                for (&j, a) in entries {
                    let v = &mut alpha[j as usize];
                    if *v == 0.0 {
                        row.push((j, 0.0));
                    }
                    *v += t * a;
                    if *v == 0.0 {
                        *v = 1e-300;
                    }
                }
            }
        }
        if scan {
            for (j, v) in alpha.iter_mut().enumerate() {
                if *v != 0.0 {
                    if v.abs() > 1e-14 {
                        row.push((j as u32, *v));
                    }
                    *v = 0.0;
                }
            }
        } else {
            // Many sums cancel.
            row.retain_mut(|e| {
                e.1 = std::mem::take(&mut alpha[e.0 as usize]);
                e.1.abs() > 1e-14
            });
        }
        for (i, t) in rho.iter() {
            if self.side[self.n + i] != 0 {
                row.push(((self.n + i) as u32, -t));
            }
        }
    }

    /// Bound flipping ratio test. Returns the entering variable with its entry in the row and leaves
    /// the variables to flip in `candidates`. `None` if the row cannot be repaired.
    fn choose(&self, s: &mut Space, delta: f64) -> Option<(usize, f64)> {
        let updates = self.factor.updates();
        let least = if updates < 10 { 1e-9 } else if updates < 20 { 3e-8 } else { 1e-6 };
        let sign = delta.signum();
        let delta = delta.abs();
        let (list, groups) = (&mut s.candidates, &mut s.groups);
        // Half of the entries have the wrong sign at random, so each one is written and only the
        // count depends on it.
        list.resize(s.row.len(), (0, 0.0, 0.0));
        let mut count = 0;
        for &(j, t) in &s.row {
            let (side, d) = (self.side[j as usize], self.d[j as usize]);
            let (a, tight) = if side == 2 { (t.abs(), d.abs()) } else { (sign * t * f64::from(side), d * f64::from(side)) };
            list[count] = (j, a, tight);
            count += usize::from(a > least);
        }
        list.truncate(count);
        // A loop of its own, or the compiler brings the branch back.
        let mut bound = INF;
        for &(_, a, tight) in list.iter() {
            if relaxed(tight) < bound * a {
                bound = relaxed(tight) / a;
            }
        }
        // A wide first step leaves few candidates for the exact groups.
        let mut wide = 10.0 * bound + 1e-7;
        let mut span = 0.0;
        count = 0;
        loop {
            for i in count..list.len() {
                let (j, a, tight) = list[i];
                if tight <= wide * a {
                    list.swap(i, count);
                    count += 1;
                    span += (self.hi[j as usize] - self.lo[j as usize]) * a;
                }
            }
            if span >= delta || count == list.len() {
                break;
            }
            wide *= 10.0;
        }
        if count == 0 || span < delta - PRIMAL {
            return None;
        }
        list.truncate(count);
        groups.clear();
        groups.push(0);
        (count, span) = (0, 0.0);
        while count < list.len() && span < delta {
            let mut next = INF;
            for i in count..list.len() {
                let (j, a, tight) = list[i];
                if tight <= bound * a {
                    list.swap(i, count);
                    count += 1;
                    span += (self.hi[j as usize] - self.lo[j as usize]) * a;
                } else if relaxed(tight) < next * a {
                    next = relaxed(tight) / a;
                }
            }
            groups.push(count);
            bound = next;
        }
        // The last group whose largest entry is not small.
        let enough = (0.1 * list[..count].iter().fold(0.0f64, |t, e| t.max(e.1))).min(1.0);
        for g in (1..groups.len()).rev() {
            let mut best = (NONE, enough);
            for e in &list[groups[g - 1]..groups[g]] {
                if e.1 > best.1 || (e.1 == best.1 && (e.0 as usize) < best.0) {
                    best = (e.0 as usize, e.1);
                }
            }
            if best.0 != NONE {
                list.truncate(groups[g - 1]);
                let side = self.side[best.0];
                let entry = if side == 2 { s.row.iter().find(|e| e.0 as usize == best.0).map_or(0.0, |e| e.1) } else { best.1 * sign * f64::from(side) };
                return Some((best.0, entry));
            }
        }
        None
    }

    /// Farkas proof: the rows combined with any multipliers must allow zero. Holds whatever the
    /// errors of the factors are.
    fn contradicts(&self, rho: &Work, delta: f64) -> bool {
        let mut sum = vec![0.0; self.n];
        for (i, t) in rho.iter() {
            for (j, a) in self.rows.at(i) {
                sum[j] += t * a;
            }
        }
        // The basic variable at the violated position has coefficient one, others follow. With all
        // on their best sides the combination still misses zero by this gap.
        let (mut gap, mut size) = (0.0, 0.0f64);
        let logicals = rho.iter().map(|(i, t)| (self.n + i, -t));
        for (j, t) in sum.into_iter().enumerate().chain(logicals) {
            let bound = if (t < 0.0) == (delta > 0.0) { self.lo[j] } else { self.hi[j] };
            if t == 0.0 || (bound.abs() == INF && t.abs() < 1e-9) {
                continue;
            }
            gap += t * bound;
            size = size.max((t * bound).abs());
        }
        -delta.signum() * gap > PRIMAL.max(1e-12 * size)
    }

    /// Dual objective of the basis for the true costs.
    fn true_bound(&mut self) -> f64 {
        let mut y = std::mem::take(&mut self.prices);
        self.multipliers(&self.cost, &mut y);
        let mut d = vec![0.0; self.n + self.m];
        for j in (0..self.n + self.m).filter(|&j| self.place[j] == NONE) {
            d[j] = if j < self.n { self.cost[j] - self.cols.at(j).map(|(i, a)| a * y.v[i]).sum::<f64>() } else { y.v[j - self.n] };
        }
        self.prices = y;
        self.lagrangian(&d)
    }
}
