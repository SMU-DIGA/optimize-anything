//! Primal search for continuous and mixed models around the local solvers.
//!
//! Continuous models get multistart and basin hopping. With integers the search
//! dives from the relaxation: it fixes integers in batches with interval
//! propagation between the local solves (guided diving as in Berthold 2014, "Primal
//! MINLP heuristics in a nutshell"), completes every full fixing with a continuous
//! solve, and then runs large neighbourhood search that releases related integers of
//! the best point (RENS and RINS in spirit). Costs of switches are also spread over the
//! variables that they release, with a slope that follows the last solution (dynamic
//! slope scaling, Kim and Pardalos 1999; reweighted l1, Candès, Wakin and Boyd 2008). Jump search supplies integer points when
//! the dives fail.
use super::bounds::Propagator;
use super::jump::jump;
use super::model::{Model, INF};
use super::nlp::{interior, lagrangian, project, Nlp, Options, Point};
use super::Incumbent;
use crate::util::{Clock, Rng};

pub struct Mixed<'a, 'b> {
    pub p: &'a Model,
    pub lb: Vec<f64>,
    pub ub: Vec<f64>,
    pub best: &'a mut Incumbent<'b>,
    pub clock: Clock,
    pub rng: Rng,
    pub solves: usize,
    pub dives: usize,
    /// Cleared when the factor of the relaxation was too large.
    direct: bool,
    /// Least initial barrier parameter, and the attempts to raise it.
    heat: f64,
    retries: usize,
    ints: Vec<u32>,
    /// Least violated complete point while nothing is feasible: summed violation and point.
    pivot: Option<(f64, Vec<f64>)>,
}

/// Rounding bias of a dive.
#[derive(Clone, Copy)]
struct Style {
    /// Share of the open integers fixed between two local solves.
    batch: f64,
    /// Chance to round up is the fraction itself instead of a comparison with `level`.
    random: bool,
    /// Fraction from which a value is rounded up. Small levels suit variables that
    /// only switch something on.
    level: f64,
    /// Local solves between the batches at all.
    solves: bool,
    /// Variables that no row holds from one side go to the other side at once.
    safe: bool,
}

impl<'a, 'b> Mixed<'a, 'b> {
    pub fn new(p: &'a Model, lb: Vec<f64>, ub: Vec<f64>, best: &'a mut Incumbent<'b>, clock: Clock, rng: Rng) -> Self {
        let ints = (0..p.n).filter(|&j| p.integer[j] && lb[j] < ub[j]).map(|j| j as u32).collect();
        Self { p, lb, ub, best, clock, rng, solves: 0, dives: 0, direct: true, heat: 0.0, retries: 0, ints, pivot: None }
    }

    /// Local solution with the integers inside `[lb, ub]`. Continuous variables keep
    /// their original bounds, because propagated ones leave no interior.
    fn local(&mut self, lb: &[f64], ub: &[f64], x0: &[f64], options: Options, clock: &Clock) -> Option<(Vec<f64>, Point)> {
        let p = self.p;
        let l: Vec<f64> = (0..p.n).map(|j| if p.integer[j] { lb[j] } else { p.lb[j] }).collect();
        let u: Vec<f64> = (0..p.n).map(|j| if p.integer[j] { ub[j] } else { p.ub[j] }).collect();
        let q = Nlp::new(p, &l, &u, 1.0).ok()?;
        self.solves += 1;
        let mut x = l;
        if q.n() == 0 {
            return Some((x, Point { x: Vec::new(), miss: 0.0, converged: true }));
        }
        let mut x0: Vec<f64> = q.vars.iter().map(|&j| x0[j as usize]).collect();
        if options.warm {
            // First order steps on the rows alone find another basin than the barrier.
            if let Some(v) = lagrangian(&q.without_objective(), &x0, 12, &clock.slice(0.1)) {
                x0 = v.x;
            }
        }
        // Rounds that start from a good point ask for a small barrier term and keep it.
        let cold = options.mu >= 0.1;
        let first = Options { mu: if cold { options.mu.max(self.heat) } else { options.mu }, ..options };
        let mut point = if self.direct { interior(&q, &x0, first, clock) } else { None };
        // A start with a large barrier term crosses the box where the usual one gets stuck
        // in a corner. If that helps once, it becomes the rule.
        while cold && self.retries < 6 && self.heat < 1e10 && !clock.over() {
            if !point.as_ref().is_some_and(|v| !v.converged && (v.miss > 1e-5 || self.heat > 0.0)) {
                break;
            }
            self.retries += 1;
            let heat = (self.heat * 1e3).max(1e4);
            let Some(w) = interior(&q, &x0, Options { mu: heat, ..options }, clock) else { break };
            let cost = |v: &Point| q.value(&v.x);
            let old = point.as_ref().map_or((INF, INF), |v| (v.miss.max(1e-6), cost(v)));
            if (w.miss.max(1e-6), cost(&w)) >= old {
                break;
            }
            if w.miss < 1e-6 {
                self.heat = heat;
            }
            point = Some(w);
        }
        if point.is_none() {
            if clock.over() {
                return None;
            }
            self.direct = false;
            let mut v = lagrangian(&q, &x0, 200, &clock.slice(0.7))?;
            v.miss = project(&q, &mut v.x, clock);
            point = Some(v);
        }
        let mut point = point?;
        if point.miss > 1e-9 && point.miss < 1e-2 {
            point.miss = project(&q, &mut point.x, clock);
        }
        if self.direct && self.best.x.is_none() && point.miss > 5e-7 && point.miss < 0.1 {
            // Close to the rows but stuck. Without the objective the barrier can step back from the bounds.
            let calm = Options { mu: 1e-2, iterations: 60, tolerance: 1e-7, warm: false, ..options };
            if let Some(mut v) = interior(&q.without_objective(), &point.x, calm, clock) {
                if v.miss > 1e-9 && v.miss < 1e-2 {
                    v.miss = project(&q, &mut v.x, clock);
                }
                if v.miss < point.miss {
                    point = Point { converged: false, ..v };
                }
            }
        }
        q.vars.iter().zip(&point.x).for_each(|(&j, &v)| x[j as usize] = v);
        Some((x, point))
    }

    /// Fixes the integers at the rounding of `x` and solves for the rest.
    fn complete(&mut self, x: &[f64], clock: &Clock) -> bool {
        let p = self.p;
        let fixed: Vec<f64> = (0..p.n).map(|j| if p.integer[j] { x[j].round().max(self.lb[j]).min(self.ub[j]) } else { 0.0 }).collect();
        let x = if p.continuous_part() {
            match self.local(&fixed, &fixed, x, Options::default(), clock) {
                Some((x, _)) => x,
                None => return false,
            }
        } else {
            fixed
        };
        if self.best.offer(&x) {
            return true;
        }
        if self.best.x.is_none() {
            let total: f64 = (0..p.m).map(|r| p.excess(r, p.activity(r, &x))).sum();
            if self.pivot.as_ref().is_none_or(|v| total < v.0) {
                self.pivot = Some((total, x));
            }
        }
        false
    }

    /// Turns the point of a relaxation into a feasible one near it. True if it is the best so far.
    pub fn polish(&mut self, x: &[f64], clock: &Clock) -> bool {
        let mut x = x.to_vec();
        self.p.snap(&mut x);
        if !self.ints.is_empty() {
            return self.complete(&x, clock);
        }
        let (lb, ub) = (self.lb.clone(), self.ub.clone());
        let options = Options { mu: 1e-3, ..Options::default() };
        self.local(&lb, &ub, &x, options, clock).is_some_and(|(x, _)| self.best.offer(&x))
    }

    pub fn continuous(&mut self) {
        let p = self.p;
        let (lb, ub) = (self.lb.clone(), self.ub.clone());
        let middle = |j: usize| match (lb[j] > -INF, ub[j] < INF) {
            (true, true) if ub[j] - lb[j] < 1e4 => 0.5 * (lb[j] + ub[j]),
            (true, _) => lb[j].max(0.0),
            (_, true) => ub[j].min(0.0),
            _ => 0.0,
        };
        let mut x0: Vec<f64> = (0..p.n).map(middle).collect();
        if !p.quad.is_empty() {
            // Gradients of products vanish at zero, which is a poor place to linearise.
            for j in 0..p.n {
                if x0[j] == 0.0 {
                    x0[j] = (1e-2 * self.rng.normal()).max(lb[j]).min(ub[j]);
                }
            }
        }
        let mut round = 0usize;
        let mut failures = 0;
        while !self.clock.over() {
            let failing = round > 0 && self.best.x.is_none();
            let options = Options {
                mu: if round % 3 == 2 { 1e-3 } else { 0.1 },
                push: if failing { [1.0, 1e-2, 10.0][round % 3] } else { 1e-2 },
                warm: failing && round % 2 == 1,
                ..Options::default()
            };
            let clock = self.clock;
            let result = self.local(&lb, &ub, &x0, options, &clock);
            round += 1;
            if let Some((x, point)) = &result {
                self.best.offer(x);
                if p.convex && point.converged && point.miss < 1e-7 {
                    return;
                }
            }
            failures = if result.is_some() { 0 } else { failures + 1 };
            if failures > 20 {
                return;
            }
            let near = self.best.x.clone().filter(|_| self.rng.unit() < 0.5);
            let share = [0.05, 0.2, 0.5][self.rng.below(3)];
            for j in 0..p.n {
                let wide = (ub[j] - lb[j]).min(1e4);
                let r = &mut self.rng;
                x0[j] = match &near {
                    Some(x) if r.unit() > share => x[j],
                    Some(x) if wide < 1e4 => (x[j] + r.normal() * wide * 0.3).max(lb[j]).min(ub[j]),
                    Some(x) => x[j] + r.normal() * x[j].abs().max(1.0),
                    None if wide < 1e4 => lb[j] + wide * r.unit(),
                    None => middle(j) + r.normal() * 10f64.powi(r.below(4) as i32 - 1),
                };
            }
        }
    }

    /// Fixes all integers inside `[lb, ub]`, guided by `x`. The result is a point whose
    /// integers survived propagation, and whether they all did.
    fn dive(&mut self, mut lb: Vec<f64>, mut ub: Vec<f64>, mut x: Vec<f64>, style: Style, clock: &Clock) -> (Vec<f64>, bool) {
        let p = self.p;
        self.dives += 1;
        let mut prop = Propagator::new(p);
        let budget = 200_000 + 4 * p.n;
        let mut fine = true;
        let mut open: Vec<u32> = self.ints.iter().copied().filter(|&j| lb[j as usize] < ub[j as usize]).collect();
        let first = open.len().max(1);
        let free = if style.safe { self.free_sides() } else { Vec::new() };
        while !open.is_empty() && !clock.over() {
            // Closest to an integer first, with random ties so that repeated dives differ.
            let mut order: Vec<(f64, f64, u32)> = open
                .iter()
                .map(|&j| {
                    let v = x[j as usize].max(lb[j as usize]).min(ub[j as usize]);
                    let up = if style.random { v - v.floor() > self.rng.unit() } else { v - v.floor() >= style.level };
                    let to = match free.get(j as usize) {
                        Some(1) => ub[j as usize],
                        Some(2) => lb[j as usize],
                        _ if up => v.ceil(),
                        _ => v.floor(),
                    };
                    // Values away from the lower bound decide more, so they go first.
                    let rank = if to > v { (v - to).abs().min(style.level) } else { (v - to).abs() } + if to == p.lb[j as usize] { 0.12 } else { 0.0 };
                    (rank + 0.05 * self.rng.unit(), to, j)
                })
                .collect();
            order.sort_unstable_by(|a, b| a.0.total_cmp(&b.0));
            let many = if style.solves { ((first as f64 * style.batch) as usize).max(1) } else { order.len() };
            let mut done = 0;
            for &(_, to, j) in &order {
                let j = j as usize;
                if done >= many || clock.over() {
                    break;
                }
                if lb[j] == ub[j] {
                    continue;
                }
                let to = to.max(lb[j]).min(ub[j]);
                let mark = prop.trail.len();
                if !prop.fix(p, &mut lb, &mut ub, j, to, budget) {
                    prop.undo(&mut lb, &mut ub, mark);
                    let other = if to > lb[j] && (to >= ub[j] || x[j] < to) { to - 1.0 } else { to + 1.0 };
                    let mark = prop.trail.len();
                    let other = other.max(lb[j]).min(ub[j]);
                    if !prop.fix(p, &mut lb, &mut ub, j, other, budget) {
                        // Both values fail. Keep the guided one and let the end repair it.
                        prop.undo(&mut lb, &mut ub, mark);
                        lb[j] = to;
                        ub[j] = to;
                        fine = false;
                    }
                }
                done += 1;
            }
            open.retain(|&j| lb[j as usize] < ub[j as usize]);
            if !open.is_empty() && style.solves {
                let options = Options { mu: 1e-2, iterations: 60, tolerance: 1e-5, ..Options::default() };
                if let Some((y, _)) = self.local(&lb, &ub, &x, options, clock) {
                    x = y;
                } else {
                    fine = false;
                }
            }
        }
        for &j in &self.ints {
            let j = j as usize;
            x[j] = x[j].round().max(lb[j]).min(ub[j]);
        }
        for j in 0..p.n {
            if !p.integer[j] {
                x[j] = x[j].max(lb[j]).min(ub[j]);
            }
        }
        (x, fine)
    }

    /// 1 for integers that rows only hold from below, 2 for those held only from
    /// above, 0 otherwise. Rows with a free continuous variable hold nothing.
    fn free_sides(&self) -> Vec<u8> {
        let p = self.p;
        let loose: Vec<bool> = (0..p.m)
            .map(|r| p.rows.row(r).any(|(j, v)| v != 0.0 && !p.integer[j] && self.lb[j] == -INF && self.ub[j] == INF))
            .collect();
        let mut out = vec![0u8; p.n];
        for &j in &self.ints {
            let j = j as usize;
            let (mut up, mut down) = (p.uses_start[j + 1] > p.uses_start[j], p.uses_start[j + 1] > p.uses_start[j]);
            for (r, v) in p.cols.row(j).filter(|t| !loose[t.0]) {
                up |= if v > 0.0 { p.hi[r] < INF } else { p.lo[r] > -INF };
                down |= if v > 0.0 { p.lo[r] > -INF } else { p.hi[r] < INF };
            }
            out[j] = u8::from(down && !up) + 2 * u8::from(up && !down);
        }
        out
    }

    fn jump_from(&mut self, x: &[f64], clock: &Clock) -> Option<Vec<f64>> {
        let mut found = None;
        let best = &mut *self.best;
        let mut report = |x: &[f64]| {
            found = Some(x.to_vec());
            best.offer(x)
        };
        // Only the first feasible point matters here, the rest is left to the caller.
        jump(self.p, x, INF, true, clock, &mut self.rng, &mut report);
        found
    }

    pub fn search(&mut self) {
        if self.ints.is_empty() {
            return self.continuous();
        }
        let p = self.p;
        let (lb, ub) = (self.lb.clone(), self.ub.clone());
        let zero: Vec<f64> = (0..p.n).map(|j| if ub[j] - lb[j] < 1e4 { 0.5 * (lb[j] + ub[j]) } else { 0f64.max(lb[j]).min(ub[j]) }).collect();
        // Cheap fixings first, so that something exists on large models.
        let quick = Style { batch: 1.0, random: false, level: 0.5, solves: false, safe: false };
        let clock = self.clock.slice(0.25);
        let low: Vec<f64> = (0..p.n).map(|j| if p.integer[j] { lb[j].max(0f64.min(ub[j])) } else { zero[j] }).collect();
        let (x, fine) = self.dive(lb.clone(), ub.clone(), low, quick, &clock);
        if fine {
            self.complete(&x, &clock);
        }
        let clock = self.clock.slice(0.4);
        let relaxed = self.local(&lb, &ub, &zero, Options { tolerance: 1e-6, iterations: 150, ..Options::default() }, &clock).map_or(zero.clone(), |r| r.0);
        let started = self.clock.elapsed();
        let mut round = 0;
        while !self.clock.over() && (self.best.x.is_none() || round < 6) {
            let style = match if round < 2 { round } else { round - 1 } % 6 {
                0 => quick,
                1 if round == 2 => Style { batch: 1.0, random: false, level: 1e-3, solves: false, safe: true },
                1 => Style { batch: 1.0, random: false, level: 1e-3, solves: false, safe: false },
                2 => Style { batch: 0.25, random: false, level: 0.5, solves: true, safe: false },
                3 => Style { batch: 1.0, random: true, level: 0.5, solves: false, safe: false },
                4 => Style { batch: 0.25, random: false, level: 0.1, solves: true, safe: false },
                _ => Style { batch: 0.1, random: round > 7, level: 0.3, solves: true, safe: false },
            };
            round += 1;
            let clock = self.clock.slice(0.5);
            let (x, _) = self.dive(lb.clone(), ub.clone(), relaxed.clone(), style, &clock);
            if !self.complete(&x, &clock) && self.best.x.is_none() {
                let clock = self.clock.slice(0.05);
                if let Some(y) = self.jump_from(&x, &clock) {
                    let clock = self.clock.slice(0.5);
                    self.complete(&y, &clock);
                }
                if round > 3 {
                    for k in 0..10 {
                        if self.best.x.is_some() || self.clock.over() {
                            break;
                        }
                        let clock = self.clock.slice(0.3);
                        self.repair(k, &clock);
                    }
                }
            }
            if self.best.x.is_some() && self.clock.elapsed() - started > 0.3 * self.clock.limit() {
                break;
            }
        }
        let mut pairs = self.switches();
        if !pairs.is_empty() && self.direct {
            let from = self.best.x.clone().filter(|_| pairs.len() < self.ints.len()).unwrap_or(relaxed.clone());
            let clock = self.clock.slice(if pairs.len() == self.ints.len() { 0.3 } else { 0.1 });
            let before = self.best.value;
            self.slopes(&pairs, &from, 0.0, &clock);
            if self.best.value == before && pairs.len() < self.ints.len() {
                pairs.clear();
            }
        }
        self.neighbourhoods(&relaxed, &pairs);
    }

    /// Pairs of a costly binary and a nonnegative variable that is zero without it, from
    /// rows `s <= M b` and `s*(1 - b) = 0`.
    fn switches(&self) -> Vec<(usize, usize)> {
        let p = self.p;
        let mut out = Vec::new();
        for r in 0..p.m {
            let e: Vec<(usize, f64)> = p.rows.row(r).filter(|t| t.1 != 0.0).collect();
            let (s, b) = match (&e[..], p.products(r)) {
                (&[(i, a), (j, c)], []) => {
                    let ((b, vb), (s, vs)) = if p.integer[i] { ((i, a), (j, c)) } else { ((j, c), (i, a)) };
                    let side = if vs > 0.0 { p.hi[r] } else { p.lo[r] };
                    if vb * vs >= 0.0 || side != 0.0 {
                        continue;
                    }
                    (s, b)
                }
                (&[(s, a)], [t]) if t.v == -a && p.lo[r] == 0.0 && p.hi[r] == 0.0 => {
                    let (i, j) = (t.i as usize, t.j as usize);
                    if i != s && j != s {
                        continue;
                    }
                    (s, if i == s { j } else { i })
                }
                _ => continue,
            };
            if p.integer[b] && !p.integer[s] && p.c[b] > 0.0 && self.lb[b] == 0.0 && self.ub[b] == 1.0 && p.lb[s] == 0.0 {
                out.push((b, s));
            }
        }
        out
    }

    /// Slope scaling from the switched variables of `x`. Other integers stay as in `x`.
    fn slopes(&mut self, pairs: &[(usize, usize)], x: &[f64], noise: f64, clock: &Clock) {
        let p = self.p;
        let (mut lb, mut ub) = (self.lb.clone(), self.ub.clone());
        self.ints.iter().for_each(|&j| (lb[j as usize], ub[j as usize]) = (x[j as usize].round(), x[j as usize].round()));
        pairs.iter().for_each(|t| (lb[t.0], ub[t.0]) = (1.0, 1.0));
        let l: Vec<f64> = (0..p.n).map(|j| if p.integer[j] { lb[j] } else { p.lb[j] }).collect();
        let u: Vec<f64> = (0..p.n).map(|j| if p.integer[j] { ub[j] } else { p.ub[j] }).collect();
        let Ok(plain) = Nlp::new(p, &l, &u, 1.0) else { return };
        let mut at = vec![usize::MAX; p.n];
        plain.vars.iter().enumerate().for_each(|(k, &j)| at[j as usize] = k);
        let mut x = x.to_vec();
        let mut last = INF;
        for step in 0..12 {
            let mean = pairs.iter().map(|t| x[t.1]).sum::<f64>() / pairs.len() as f64;
            let least = mean.max(1e-6) * 0.5f64.powi(step) + 1e-6;
            let costs: Vec<(usize, f64)> = pairs
                .iter()
                .filter(|t| at[t.1] != usize::MAX)
                .map(|&(b, s)| (at[s], p.c[b] / (x[s].max(0.0) + least) * (1.0 + noise * (self.rng.unit() - 0.5))))
                .collect();
            let mut q = plain.clone();
            q.charge(&costs);
            let x0: Vec<f64> = q.vars.iter().map(|&j| x[j as usize]).collect();
            let options = Options { mu: 0.1f64.max(self.heat), iterations: 80, tolerance: 1e-7, ..Options::default() };
            self.solves += 1;
            let Some(point) = interior(&q, &x0, options, clock).filter(|v| v.miss < 1e-4) else { return };
            q.vars.iter().zip(&point.x).for_each(|(&j, &v)| x[j as usize] = v);
            let top = pairs.iter().map(|t| x[t.1]).fold(0.0, f64::max);
            let mut y = x.clone();
            self.ints.iter().for_each(|&j| y[j as usize] = lb[j as usize]);
            pairs.iter().for_each(|t| y[t.0] = 0.0);
            pairs.iter().filter(|t| x[t.1] > 1e-6 * top.max(1e-3)).for_each(|t| y[t.0] = 1.0);
            let cost: f64 = pairs.iter().map(|t| p.c[t.0] * y[t.0]).sum();
            // The same switches again end the scaling.
            if cost == last {
                return;
            }
            last = cost;
            self.complete(&y, clock);
            if clock.over() {
                return;
            }
        }
    }

    /// Collects integers over common rows, breadth first from `queue`.
    fn related(&mut self, mut queue: Vec<u32>, want: usize, round: usize, picked: &mut [usize], free: &mut Vec<u32>) {
        let p = self.p;
        let mut seen: std::collections::HashSet<u32> = queue.iter().copied().collect();
        let mut head = 0;
        while head < queue.len() && free.len() < want && head < 20_000 {
            let j = queue[head] as usize;
            head += 1;
            if p.integer[j] && picked[j] != round && self.lb[j] < self.ub[j] {
                picked[j] = round;
                free.push(j as u32);
            }
            let linear = p.cols.row(j).map(|t| t.0);
            let quad = p.uses[p.uses_start[j]..p.uses_start[j + 1]].iter().map(|&e| p.quad[e as usize].row as usize);
            let mut rows: Vec<usize> = linear.chain(quad).collect();
            self.rng.shuffle(&mut rows);
            for r in rows.into_iter().take(6) {
                let l = p.rows.len(r);
                let q = p.products(r);
                for _ in 0..(l + q.len()).min(12) {
                    let k = self.rng.below(l + q.len());
                    let i = if k < l { p.rows.index[p.rows.start[r] + k] } else if self.rng.unit() < 0.5 { q[k - l].i } else { q[k - l].j };
                    if seen.insert(i) {
                        queue.push(i);
                    }
                }
            }
        }
    }

    /// Tries to repair the least violated point by releasing integers next to a broken row.
    fn repair(&mut self, round: usize, clock: &Clock) {
        let p = self.p;
        let Some((_, x)) = self.pivot.clone() else { return };
        let broken: Vec<usize> = (0..p.m).filter(|&r| p.excess(r, p.activity(r, &x)) > 1e-7).collect();
        if broken.is_empty() {
            return;
        }
        let r = broken[self.rng.below(broken.len())];
        let mut queue: Vec<u32> = p.rows.row(r).map(|t| t.0 as u32).chain(p.products(r).iter().flat_map(|t| [t.i, t.j])).collect();
        self.rng.shuffle(&mut queue);
        let want = (2usize << self.rng.below(6)).min(self.ints.len());
        let mut picked = vec![0usize; p.n];
        let mut free = Vec::new();
        self.related(queue, want, round + 1, &mut picked, &mut free);
        let (mut lb, mut ub) = (self.lb.clone(), self.ub.clone());
        for &j in &self.ints {
            let j = j as usize;
            if picked[j] != round + 1 {
                (lb[j], ub[j]) = (x[j], x[j]);
            }
        }
        let options = Options { mu: 1e-2, iterations: 80, tolerance: 1e-6, ..Options::default() };
        let Some((y, _)) = self.local(&lb, &ub, &x, options, clock) else { return };
        let level = [0.5, 0.1, 1e-3][self.rng.below(3)];
        let style = Style { batch: 0.3, random: self.rng.unit() < 0.3, level, solves: self.rng.unit() < 0.5, safe: false };
        let (y, _) = self.dive(lb, ub, y, style, clock);
        self.complete(&y, clock);
    }

    /// Releases a set of integers around the best point and dives inside.
    fn neighbourhoods(&mut self, relaxed: &[f64], pairs: &[(usize, usize)]) {
        let p = self.p;
        let total = self.ints.len();
        let mut size = (total as f64 * 0.2).clamp(2.0, 200.0);
        let mut picked = vec![0usize; p.n];
        let mut round = 0usize;
        // How many switches one round turns off together.
        let mut drop = (total as f64 * 0.1).clamp(1.0, 500.0);
        let cheap: Vec<u32> = self.ints.iter().copied().filter(|&j| p.c[j as usize] != 0.0).collect();
        while !self.clock.over() {
            let Some(best) = self.best.x.clone() else { return };
            let before = self.best.value;
            round += 1;
            if !p.continuous_part() && round % 8 == 1 {
                // Without continuous variables single moves improve a point on their own.
                let clock = self.clock.slice(0.15);
                let report = &mut *self.best;
                jump(p, &best, before, false, &clock, &mut self.rng, &mut |x| report.offer(x));
                continue;
            }
            if !pairs.is_empty() && self.direct && self.rng.unit() < if pairs.len() == total { 0.4 } else { 0.1 } {
                let clock = self.clock.slice(0.2);
                // Around the best point, or from the relaxation when nothing else needs a value.
                let far = pairs.len() == total && self.rng.unit() < 0.5;
                self.slopes(pairs, if far { relaxed } else { &best }, 1.9, &clock);
                continue;
            }
            if !cheap.is_empty() && p.continuous_part() && self.rng.unit() < 0.3 {
                // Integers with a cost go to their cheap side in groups, those first
                // that the relaxation puts there as well.
                let side = |j: usize| if p.c[j] > 0.0 { self.lb[j] } else { self.ub[j] };
                let open: Vec<usize> = cheap.iter().map(|&j| j as usize).filter(|&j| best[j].round() != side(j) && side(j).is_finite()).collect();
                if !open.is_empty() {
                    let many = (drop * (0.5 + self.rng.unit())).ceil() as usize;
                    let (mut lb, mut ub) = (self.lb.clone(), self.ub.clone());
                    self.ints.iter().for_each(|&j| (lb[j as usize], ub[j as usize]) = (best[j as usize].round(), best[j as usize].round()));
                    for _ in 0..many.min(open.len()) {
                        let (a, b) = (open[self.rng.below(open.len())], open[self.rng.below(open.len())]);
                        let j = if (relaxed[a] - side(a)).abs() < (relaxed[b] - side(b)).abs() { a } else { b };
                        (lb[j], ub[j]) = (side(j), side(j));
                    }
                    let clock = self.clock.slice(0.3);
                    let mut prop = Propagator::new(p);
                    prop.push_all(p);
                    let good = prop.run(p, &mut lb.clone(), &mut ub.clone(), 2_000_000 + 4 * p.n) && {
                        let options = Options { mu: 1e-2, iterations: 100, ..Options::default() };
                        self.local(&lb, &ub, &best, options, &clock).is_some_and(|(x, _)| self.best.offer(&x))
                    };
                    drop = if good { (drop * 1.5).min(total as f64) } else { (drop * 0.8).max(1.0) };
                    continue;
                }
            }
            let mut want = ((size * (0.5 + self.rng.unit())) as usize).clamp(1, total);
            let mut free = Vec::new();
            let mode = self.rng.below(6);
            // Half of the rounds change one integer for sure and free a few related ones.
            let mut force = None;
            if mode > 2 {
                let mut j = self.ints[self.rng.below(total)] as usize;
                for _ in 0..8 {
                    // Prefer a change that the linear costs like.
                    let down = p.c[j] > 0.0 && best[j] > self.lb[j] || p.c[j] < 0.0 && best[j] < self.ub[j];
                    if down || mode == 5 {
                        break;
                    }
                    j = self.ints[self.rng.below(total)] as usize;
                }
                let up = if best[j] <= self.lb[j] { true } else if best[j] >= self.ub[j] { false } else { p.c[j] < 0.0 || p.c[j] == 0.0 && self.rng.unit() < 0.5 };
                force = Some((j, best[j].round() + if up { 1.0 } else { -1.0 }));
                want = (1usize << self.rng.below(5)).min(total);
                self.related(vec![j as u32], want, round, &mut picked, &mut free);
            }
            if mode == 0 {
                // Where the relaxation disagrees with the best point.
                free.extend(self.ints.iter().copied().filter(|&j| (relaxed[j as usize] - best[j as usize]).abs() > 0.1));
                self.rng.shuffle(&mut free);
                free.truncate(want);
            }
            free.iter().for_each(|&j| picked[j as usize] = round);
            if mode == 1 || mode < 3 && free.len() < want / 2 {
                let seed = self.ints[self.rng.below(total)];
                self.related(vec![seed], want, round, &mut picked, &mut free);
            }
            while free.len() < want.min(total) && (mode == 0 || mode == 2) {
                let j = self.ints[self.rng.below(total)];
                if picked[j as usize] != round {
                    picked[j as usize] = round;
                    free.push(j);
                } else if self.rng.unit() < 0.1 {
                    break;
                }
            }
            let (mut lb, mut ub) = (self.lb.clone(), self.ub.clone());
            for &j in &self.ints {
                let j = j as usize;
                if picked[j] != round {
                    lb[j] = best[j].round();
                    ub[j] = lb[j];
                }
            }
            let clock = self.clock.slice(0.3);
            let mut prop = Propagator::new(p);
            if let Some((j, v)) = force {
                (lb[j], ub[j]) = (v, v);
            }
            prop.push_all(p);
            if !prop.run(p, &mut lb, &mut ub, 2_000_000 + 4 * p.n) {
                continue;
            }
            let options = Options { mu: 1e-2, iterations: 80, tolerance: 1e-6, ..Options::default() };
            let Some((x, point)) = self.local(&lb, &ub, &best, options, &clock) else {
                if force.is_none() {
                    size = (size * 0.8).max(2.0);
                }
                continue;
            };
            if point.miss > 1e-4 && point.converged {
                continue;
            }
            // A local value that is no better ends the neighbourhood, convex or not.
            if point.converged && p.value(&x) >= before - 1e-7 * before.abs().max(1.0) {
                if force.is_none() {
                    size = (size * 1.1).min(total as f64);
                }
                continue;
            }
            if self.ints.iter().all(|&j| lb[j as usize] == ub[j as usize]) {
                self.best.offer(&x);
                continue;
            }
            let style = match self.rng.below(3) {
                0 => Style { batch: 1.0, random: false, level: 0.5, solves: false, safe: false },
                1 => Style { batch: 1.0, random: true, level: 0.5, solves: false, safe: false },
                _ => Style { batch: 0.25, random: false, level: 0.5, solves: true, safe: false },
            };
            let (y, fine) = self.dive(lb, ub, x, style, &clock);
            if fine {
                self.complete(&y, &clock);
            }
            if self.best.value < before {
                continue;
            }
            if force.is_none() {
                size = (size * 0.95).max(2.0);
            }
        }
    }
}
