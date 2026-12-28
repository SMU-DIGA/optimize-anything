//! Fix, propagate and repair (Salvagnin, Roberti, Fischetti, "A fix-propagate-repair
//! heuristic for mixed integer programming", 2024).
//!
//! Integer columns are fixed one by one in the order of a ranking, each followed by
//! bound propagation. A failed value is replaced by the opposite one. When both
//! fail within the backtracking budget, the dive goes on without propagation and a
//! WalkSAT walk over violated rows repairs the point. Rankings and value rules take
//! turns. Continuous columns are completed by a linear program.
//!
//! Simplifications: there are no clique tables, the repair does not propagate, and a
//! dive has a budget of matrix entries after which it stops propagating.
use super::problem::{Completion, Pool, Problem, INF};
use super::state::{cheap, State};
use crate::util::{Clock, Rng};

/// Bounds with an undo trail and the activity range of every row.
pub struct Domain<'p> {
    p: &'p Problem,
    pub lo: Vec<f64>,
    pub hi: Vec<f64>,
    /// Finite parts and numbers of infinite terms of the least and the largest activity.
    least: Vec<(f64, u32)>,
    most: Vec<(f64, u32)>,
    /// Largest change that one column with finite bounds can cause.
    reach: Vec<f64>,
    /// Column, its old bounds, and the row that narrowed it.
    trail: Vec<(u32, f64, f64, u32)>,
    /// Row that is propagated now, and the one that failed last.
    cause: u32,
    failed: u32,
    queue: Vec<u32>,
    queued: Vec<bool>,
    pub work: usize,
}

impl<'p> Domain<'p> {
    pub fn new(p: &'p Problem) -> Self {
        let mut d = Self {
            p,
            lo: p.lo.clone(),
            hi: p.hi.clone(),
            least: vec![(0.0, 0); p.m],
            most: vec![(0.0, 0); p.m],
            reach: vec![0.0; p.m],
            trail: Vec::new(),
            cause: u32::MAX,
            failed: u32::MAX,
            queue: Vec::new(),
            queued: vec![false; p.m],
            work: 0,
        };
        for i in 0..p.m {
            d.sum(i);
            d.reach[i] = p.rows.at(i).map(|(j, a)| a.abs() * (p.hi[j] - p.lo[j])).filter(|r| r.is_finite()).fold(0.0, f64::max);
        }
        d
    }
    fn sum(&mut self, i: usize) {
        let (mut low, mut high, mut low_inf, mut high_inf) = (0.0, 0.0, 0, 0);
        for (j, a) in self.p.rows.at(i) {
            let (u, v) = if a > 0.0 { (self.lo[j], self.hi[j]) } else { (self.hi[j], self.lo[j]) };
            if u.is_finite() { low += a * u } else { low_inf += 1 }
            if v.is_finite() { high += a * v } else { high_inf += 1 }
        }
        (self.least[i], self.most[i]) = ((low, low_inf), (high, high_inf));
        self.work += self.p.rows.len(i);
    }
    pub fn mark(&self) -> usize {
        self.trail.len()
    }
    pub fn undo(&mut self, mark: usize) {
        while self.trail.len() > mark {
            if let Some((j, lo, hi, _)) = self.trail.pop() {
                self.replace(j as usize, lo, hi);
            }
        }
    }
    /// Sets bounds and the activity ranges, without a trail and without propagation.
    fn replace(&mut self, j: usize, lo: f64, hi: f64) {
        let shift = |s: &mut (f64, u32), a: f64, old: f64, new: f64| {
            if old != new {
                if old.is_finite() { s.0 -= a * old } else { s.1 -= 1 }
                if new.is_finite() { s.0 += a * new } else { s.1 += 1 }
            }
        };
        let (old_lo, old_hi) = (self.lo[j], self.hi[j]);
        self.work += self.p.cols.len(j);
        for (i, a) in self.p.cols.at(j) {
            let (down, up) = (&mut self.least[i], &mut self.most[i]);
            let (down, up) = if a > 0.0 { (down, up) } else { (up, down) };
            shift(down, a, old_lo, lo);
            shift(up, a, old_hi, hi);
            if (old_hi - old_lo).is_infinite() && (hi - lo).is_finite() {
                self.reach[i] = self.reach[i].max(a.abs() * (hi - lo));
            }
        }
        (self.lo[j], self.hi[j]) = (lo, hi);
    }
    fn set(&mut self, j: usize, lo: f64, hi: f64) {
        self.trail.push((j as u32, self.lo[j], self.hi[j], self.cause));
        self.replace(j, lo, hi);
        for (i, _) in self.p.cols.at(j) {
            if !self.queued[i] {
                self.queued[i] = true;
                self.queue.push(i as u32);
            }
        }
    }

    /// Columns that were narrowed after `mark`, with their old bounds and the row behind each step.
    pub fn moved(&self, mark: usize) -> impl Iterator<Item = &(u32, f64, f64, u32)> {
        self.trail[mark..].iter()
    }

    /// Rows that narrowed column `y`, or that led to the last contradiction, and the rows behind those.
    /// The second list has the columns among them that `narrow` was called for.
    pub fn behind(&self, y: Option<usize>) -> (Vec<usize>, Vec<u32>) {
        let mut wanted = std::collections::HashSet::new();
        let (mut rows, mut chosen) = (Vec::new(), Vec::new());
        let mut open = |i: u32, wanted: &mut std::collections::HashSet<u32>| {
            if i != u32::MAX && !rows.contains(&(i as usize)) {
                rows.push(i as usize);
                wanted.extend(self.p.rows.at(i as usize).map(|e| e.0 as u32));
            }
        };
        match y {
            Some(y) => drop(wanted.insert(y as u32)),
            None => open(self.failed, &mut wanted),
        }
        for &(j, _, _, row) in self.trail.iter().rev() {
            if wanted.contains(&j) {
                if row == u32::MAX {
                    chosen.push(j);
                }
                open(row, &mut wanted);
            }
        }
        (rows, chosen)
    }

    /// Fixes a column without propagation, for dives that gave up on consistency.
    pub fn force(&mut self, j: usize, v: f64) {
        self.replace(j, v, v);
    }

    /// Narrows column `j` and propagates. False on a conflict, which the caller undoes.
    pub fn narrow(&mut self, j: usize, lo: f64, hi: f64) -> bool {
        self.cause = u32::MAX;
        self.set(j, lo.max(self.lo[j]), hi.min(self.hi[j]));
        let mut ok = self.lo[j] <= self.hi[j];
        let mut next = 0;
        let budget = self.work + 40 * self.p.rows.index.len().max(1000);
        while ok && next < self.queue.len() {
            let i = self.queue[next] as usize;
            next += 1;
            self.queued[i] = false;
            self.cause = i as u32;
            ok = self.row(i);
            if !ok {
                self.failed = i as u32;
            }
            // Slow convergence on continuous chains is not worth its time.
            if self.work > budget {
                break;
            }
        }
        for &i in &self.queue {
            self.queued[i as usize] = false;
        }
        self.queue.clear();
        ok
    }

    fn row(&mut self, i: usize) -> bool {
        let p = self.p;
        let (a, b) = (p.row_lo[i], p.row_hi[i]);
        let slack = 1e-7 * a.abs().min(b.abs()).max(1.0);
        // Most rows are far from their sides and need no look at their entries.
        let idle = |d: &Self| {
            let ((low, low_inf), (high, high_inf)) = (d.least[i], d.most[i]);
            // A single infinite term gets a bound from the row that is of use only in this case.
            (b == INF || low_inf > 1 || low + (if low_inf == 0 { d.reach[i] } else { 0.0 }) <= b + 0.1 * slack)
                && (a == -INF || high_inf > 1 || high - (if high_inf == 0 { d.reach[i] } else { 0.0 }) >= a - 0.1 * slack)
        };
        self.work += 1;
        if idle(self) {
            return true;
        }
        self.sum(i);
        let ((low, low_inf), (high, high_inf)) = (self.least[i], self.most[i]);
        if (low_inf == 0 && low > b + slack) || (high_inf == 0 && high < a - slack) {
            return false;
        }
        let use_low = b < INF && low_inf <= 1 && !(high_inf == 0 && high <= b + slack);
        let use_high = a > -INF && high_inf <= 1 && !(low_inf == 0 && low >= a - slack);
        if !use_low && !use_high {
            return true;
        }
        self.work += p.rows.len(i);
        for (j, c) in p.rows.at(i) {
            let (lo, hi) = (self.lo[j], self.hi[j]);
            if lo == hi {
                continue;
            }
            let (mut new_lo, mut new_hi) = (lo, hi);
            let (u, v) = if c > 0.0 { (lo, hi) } else { (hi, lo) };
            let mut bound = |t: f64, upper: bool| {
                if upper {
                    new_hi = new_hi.min(if p.integer[j] { (t + 1e-6).floor() } else { t });
                } else {
                    new_lo = new_lo.max(if p.integer[j] { (t - 1e-6).ceil() } else { t });
                }
            };
            if use_low && (low_inf == 0 || !u.is_finite()) {
                let rest = if u.is_finite() { low - c * u } else { low };
                bound((b - rest) / c, c > 0.0);
            }
            if use_high && (high_inf == 0 || !v.is_finite()) {
                let rest = if v.is_finite() { high - c * v } else { high };
                bound((a - rest) / c, c < 0.0);
            }
            if new_lo > new_hi {
                if new_lo > new_hi + 1e-6 * new_hi.abs().max(1.0) {
                    return false;
                }
                let middle = new_lo.min(hi).max(lo);
                (new_lo, new_hi) = (middle, middle);
            }
            let gain = (new_lo - lo).max(hi - new_hi);
            let least = if p.integer[j] { 0.5 } else { 1e-3 * (hi - lo).clamp(1e-3, 1e9) };
            if gain > least {
                self.set(j, new_lo, new_hi);
            }
        }
        true
    }
}

/// Rows that block an increase and a decrease of each column.
pub fn locks(p: &Problem) -> Vec<(u32, u32)> {
    (0..p.n)
        .map(|j| {
            p.cols.at(j).fold((0, 0), |(up, down), (i, a)| {
                let (lo, hi) = (p.row_lo[i] > -INF, p.row_hi[i] < INF);
                let (u, d) = if a > 0.0 { (hi, lo) } else { (lo, hi) };
                (up + u32::from(u), down + u32::from(d))
            })
        })
        .collect()
}

/// Order of the integer columns. `guide` is a relaxation or an incumbent.
fn ranking(p: &Problem, rule: usize, locks: &[(u32, u32)], guide: Option<&[f64]>, rng: &mut Rng) -> Vec<u32> {
    let mut order: Vec<u32> = (0..p.n as u32).filter(|&j| p.integer[j as usize] && p.lo[j as usize] < p.hi[j as usize]).collect();
    rng.shuffle(&mut order);
    let key = |j: usize| -> f64 {
        let (up, down) = locks[j];
        let width = p.hi[j] - p.lo[j];
        match rule {
            0 => -f64::from(up + down),
            1 => -p.cost[j].abs(),
            2 => width.min(1e9) - 1e-3 * f64::from(up + down),
            3 => guide.map_or(0.0, |g| (g[j] - g[j].round()).abs()),
            4 => j as f64,
            5 => -(p.cols.len(j) as f64) * width.min(1e6),
            _ => 0.0,
        }
    };
    let mut keyed: Vec<(f64, u32)> = order.into_iter().map(|j| (key(j as usize), j)).collect();
    keyed.sort_by(|a, b| a.0.total_cmp(&b.0));
    keyed.into_iter().map(|e| e.1).collect()
}

fn choose(p: &Problem, rule: usize, j: usize, lo: f64, hi: f64, lock: (u32, u32), guide: Option<&[f64]>, rng: &mut Rng) -> f64 {
    let bound = |up: bool| {
        if up && hi.is_finite() {
            hi
        } else if !up && lo.is_finite() {
            lo
        } else {
            0.0f64.clamp(lo, hi)
        }
    };
    match (rule, guide) {
        (0, _) => cheap(p, j).clamp(lo, hi),
        (1, _) => bound(lock.0 < lock.1 || (lock.0 == lock.1 && p.cost[j] < 0.0)),
        (2, _) => bound(true),
        (3, Some(g)) => (g[j].floor() + f64::from(u8::from(rng.unit() < g[j] - g[j].floor()))).clamp(lo, hi),
        (3, None) => bound(false),
        _ => bound(rng.below(2) == 0),
    }
}

/// One dive. The second value tells whether propagation never failed for good.
pub fn dive(
    p: &Problem,
    order: &[u32],
    value: &mut dyn FnMut(usize, f64, f64) -> f64,
    clock: &Clock,
    mut backtracks: usize,
) -> (Vec<f64>, bool) {
    let mut d = Domain::new(p);
    let mut clean = true;
    let mut checked = 0;
    // Conflicts in a row that the opposite value solved. After a few it comes first.
    let mut wrong = 0;
    let budget = 20_000_000 + 30 * p.rows.index.len();
    for &j in order {
        let j = j as usize;
        if d.work > checked {
            if clock.over() {
                break;
            }
            checked = d.work + 200_000;
            if d.work > budget {
                (clean, backtracks) = (false, 0);
            }
        }
        let (lo, hi) = (d.lo[j], d.hi[j]);
        if lo == hi {
            continue;
        }
        let mut v = value(j, lo, hi).round().clamp(lo, hi);
        if wrong > 3 {
            v = if v == lo { lo + 1.0 } else if v == hi { hi - 1.0 } else { v };
        }
        if !clean && backtracks == 0 {
            d.force(j, v);
            continue;
        }
        let mark = d.mark();
        if d.narrow(j, v, v) {
            wrong -= usize::from(wrong > 0 && wrong < 4);
            continue;
        }
        d.undo(mark);
        // The failed value is a bound of the rest of the domain only at an end of it.
        let (a, b) = if v == lo { (lo + 1.0, hi) } else if v == hi { (lo, hi - 1.0) } else { (lo, v - 1.0) };
        let other = if v == lo { a } else { b };
        if d.narrow(j, other, other) {
            wrong = if wrong > 3 { 0 } else { wrong + 1 };
            continue;
        }
        d.undo(mark);
        clean = false;
        backtracks = backtracks.saturating_sub(1);
        d.force(j, v);
    }
    let x = (0..p.n)
        .map(|j| {
            let v = cheap(p, j).clamp(d.lo[j], d.hi[j].max(d.lo[j]));
            if p.integer[j] { v.round() } else { v }
        })
        .collect();
    (x, clean)
}

/// WalkSAT over violated rows with the least damage rule and a noise of a quarter.
pub fn repair(p: &Problem, x: Vec<f64>, steps: usize, clock: &Clock, rng: &mut Rng) -> (Vec<f64>, bool) {
    let mut s = State::new(p, x);
    let mut best = (s.violated.items.len(), s.x.clone());
    let mut tabu = vec![0usize; p.n];
    let mut quiet = 0;
    for step in 1..=steps {
        if s.violated.items.is_empty() {
            break;
        }
        if step % 64 == 0 && clock.over() {
            break;
        }
        let i = s.violated.pick(rng);
        let upper = s.activity[i] > p.row_hi[i];
        let side = if upper { p.row_hi[i] } else { p.row_lo[i] };
        let len = p.rows.len(i);
        if len == 0 {
            break;
        }
        let noise = rng.below(4) == 0;
        let mut pick: Option<(f64, usize, f64)> = None;
        let offset = rng.below(len);
        for k in 0..len.min(if noise { 8 } else { 100 }) {
            let e = p.rows.start[i] + (offset + k) % len;
            let (j, a) = (p.rows.index[e] as usize, p.rows.value[e]);
            let to = s.tight(i, j, a, side, upper);
            if (to - s.x[j]).abs() < 1e-9 || tabu[j] > step {
                continue;
            }
            let change = to - s.x[j];
            s.work += p.cols.len(j);
            let mut damage = 0.0;
            for (r, b) in p.cols.at(j) {
                let (old, new) = (s.excess(r, s.activity[r]), s.excess(r, s.activity[r] + b * change));
                damage += f64::from(u8::from(new > 0.0)) - f64::from(u8::from(old > 0.0));
            }
            if noise {
                damage = rng.unit();
            }
            if pick.is_none_or(|b| damage < b.0) {
                pick = Some((damage, j, to));
            }
        }
        if let Some((_, j, to)) = pick {
            s.apply(j, to);
            tabu[j] = step + 2 + rng.below(8);
        }
        quiet += 1;
        if s.violated.items.len() < best.0 {
            best = (s.violated.items.len(), s.x.clone());
            quiet = 0;
        } else if quiet > 5000 {
            s.reset(best.1.clone());
            quiet = 0;
        }
    }
    s.refresh();
    let done = s.violated.items.is_empty();
    (if done { s.x } else { best.1 }, done)
}

/// Dives with all rules in turn until the clock ends or `rounds` are over. Returns the last failed point.
pub fn rounds(
    p: &Problem,
    pool: &mut Pool,
    completion: &mut Option<Completion>,
    guide: Option<&[f64]>,
    rounds: std::ops::Range<usize>,
    clock: &Clock,
    rng: &mut Rng,
) -> Option<Vec<f64>> {
    let locks = locks(p);
    // Order rule and value rule. The first ones aim at a feasible point, the later ones at a cheap one.
    let mut plans = vec![(0, 1), (2, 0), (1, 0), (5, 1), (4, 0), (6, 1), (2, 2), (6, 0), (4, 1), (6, 4)];
    if guide.is_some() {
        plans.splice(0..0, [(3, 3), (6, 3), (1, 3)]);
    }
    let mut last = None;
    for round in rounds {
        if clock.over() {
            break;
        }
        let (by, with) = plans[round % plans.len()];
        let order = ranking(p, by, &locks, guide, rng);
        let mut noise = rng.clone();
        let mut value = |j: usize, lo: f64, hi: f64| choose(p, with, j, lo, hi, locks[j], guide, &mut noise);
        let (x, clean) = dive(p, &order, &mut value, clock, 20 + round.min(100));
        *rng = noise;
        let (mut x, mut done) = if clean && p.continuous > 0 {
            (x, false)
        } else {
            repair(p, x, 20_000 + 5_000 * round.min(40), clock, rng)
        };
        if let Some(c) = completion {
            let mut y = x.clone();
            if c.solve(p, &mut y, clock) {
                x = y;
            }
        }
        if !done {
            done = State::new(p, x.clone()).violated.items.is_empty();
        }
        if !done && clean && p.continuous > 0 {
            (x, done) = repair(p, x, 20_000, clock, rng);
        }
        if done {
            let mut s = State::new(p, x);
            pool.offer(&s.x, "fix-propagate-repair");
            s.lift(rng, &|| clock.over());
            s.refresh();
            if s.violated.items.is_empty() {
                pool.offer(&s.x, "fix-propagate-repair");
            }
        } else {
            last = Some(x);
        }
    }
    last
}
