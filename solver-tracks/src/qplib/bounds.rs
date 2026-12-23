//! Interval propagation over linear and quadratic rows, and the interval bound of
//! the objective that the checker recomputes.
use super::model::{Model, INF};

/// `[a, b] * [c, d]` with `0 * inf = 0`.
fn times(a: (f64, f64), b: (f64, f64)) -> (f64, f64) {
    let m = |x: f64, y: f64| if x == 0.0 || y == 0.0 { 0.0 } else { x * y };
    let v = [m(a.0, b.0), m(a.0, b.1), m(a.1, b.0), m(a.1, b.1)];
    (v.iter().copied().fold(INF, f64::min), v.iter().copied().fold(-INF, f64::max))
}

pub struct Propagator {
    queued: Vec<bool>,
    queue: Vec<u32>,
    /// Changed bounds as `(variable, lb, ub)`, for undoing a trial.
    pub trail: Vec<(u32, f64, f64)>,
}

impl Propagator {
    pub fn new(p: &Model) -> Self {
        Self { queued: vec![false; p.m], queue: Vec::new(), trail: Vec::new() }
    }
    pub fn push_all(&mut self, p: &Model) {
        (0..p.m).for_each(|r| self.push(r));
    }
    fn push(&mut self, r: usize) {
        if !self.queued[r] {
            self.queued[r] = true;
            self.queue.push(r as u32);
        }
    }
    pub fn touch(&mut self, p: &Model, j: usize) {
        for (r, _) in p.cols.row(j) {
            self.push(r);
        }
        for &e in &p.uses[p.uses_start[j]..p.uses_start[j + 1]] {
            self.push(p.quad[e as usize].row as usize);
        }
    }
    pub fn undo(&mut self, lb: &mut [f64], ub: &mut [f64], to: usize) {
        while self.trail.len() > to {
            let (j, l, u) = self.trail.pop().unwrap_or_default();
            (lb[j as usize], ub[j as usize]) = (l, u);
        }
    }
    pub fn fix(&mut self, p: &Model, lb: &mut [f64], ub: &mut [f64], j: usize, v: f64, budget: usize) -> bool {
        self.trail.push((j as u32, lb[j], ub[j]));
        lb[j] = v;
        ub[j] = v;
        self.touch(p, j);
        self.run(p, lb, ub, budget)
    }
    /// Intersects the bounds of `j` with `[l, u]`. False when nothing is left.
    fn narrow(&mut self, p: &Model, lb: &mut [f64], ub: &mut [f64], j: usize, l: f64, u: f64) -> bool {
        let (old_l, old_u) = (lb[j], ub[j]);
        let (mut l, mut u) = (l, u);
        if p.integer[j] {
            l = (l - 1e-6).ceil();
            u = (u + 1e-6).floor();
        } else {
            // Continuous bounds move only for a clear gain and stay a little loose.
            let give = |v: f64| 1e-7 * v.abs().max(1.0);
            l -= give(l);
            u += give(u);
            let wide = old_u - old_l;
            let step = if wide == INF { 0.0 } else { 0.05 * wide };
            if !(old_l == -INF && l > -INF) && l < old_l + step.max(1e-6) {
                l = old_l;
            }
            if !(old_u == INF && u < INF) && u > old_u - step.max(1e-6) {
                u = old_u;
            }
        }
        let (l, u) = (l.max(old_l), u.min(old_u));
        if l > u {
            return l - u <= 1e-6 * l.abs().max(1.0) && !p.integer[j];
        }
        if l > old_l || u < old_u {
            self.trail.push((j as u32, old_l, old_u));
            lb[j] = l;
            ub[j] = u;
            self.touch(p, j);
        }
        true
    }
    /// Works off the queue. False when some row cannot be satisfied any more.
    pub fn run(&mut self, p: &Model, lb: &mut [f64], ub: &mut [f64], mut budget: usize) -> bool {
        let mut fine = true;
        let mut head = 0;
        while head < self.queue.len() {
            let r = self.queue[head] as usize;
            head += 1;
            self.queued[r] = false;
            let size = p.rows.len(r) + 2 * p.products(r).len();
            if !fine || budget < size {
                continue;
            }
            budget -= size;
            fine = self.row(p, lb, ub, r);
        }
        self.queue.clear();
        fine
    }
    fn row(&mut self, p: &Model, lb: &mut [f64], ub: &mut [f64], r: usize) -> bool {
        let term = |v: f64, l: f64, u: f64| if v >= 0.0 { times((v, v), (l, u)) } else { times((v, v), (l, u)) };
        let product = |lb: &[f64], ub: &[f64], i: usize, j: usize, v: f64| {
            let t = if i == j {
                let (a, b) = (lb[i] * lb[i], ub[i] * ub[i]);
                (if lb[i] <= 0.0 && ub[i] >= 0.0 { 0.0 } else { a.min(b) }, a.max(b))
            } else {
                times((lb[i], ub[i]), (lb[j], ub[j]))
            };
            times((v, v), t)
        };
        let (mut low, mut high, mut low_open, mut high_open) = (0.0, 0.0, 0usize, 0usize);
        let mut add = |t: (f64, f64)| {
            if t.0 == -INF { low_open += 1 } else { low += t.0 }
            if t.1 == INF { high_open += 1 } else { high += t.1 }
        };
        for (j, v) in p.rows.row(r) {
            add(term(v, lb[j], ub[j]));
        }
        for t in p.products(r) {
            add(product(lb, ub, t.i as usize, t.j as usize, t.v));
        }
        let (lo, hi) = (p.lo[r], p.hi[r]);
        let slack = |s: f64| 1e-6 * s.abs().max(1.0);
        if low_open == 0 && hi < INF && low > hi + slack(hi) || high_open == 0 && lo > -INF && high < lo - slack(lo) {
            return false;
        }
        if (low_open > 1 || hi == INF) && (high_open > 1 || lo == -INF) {
            return true;
        }
        if low_open == 0 && low >= lo && high_open == 0 && high <= hi {
            return true;
        }
        // Range left for one term once all others are at their extremes.
        let room = |t: (f64, f64)| {
            let most = if hi == INF || low_open > usize::from(t.0 == -INF) { INF } else { hi - if t.0 == -INF { low } else { low - t.0 } };
            let least = if lo == -INF || high_open > usize::from(t.1 == INF) { -INF } else { lo - if t.1 == INF { high } else { high - t.1 } };
            (least, most)
        };
        for (j, v) in p.rows.row(r) {
            if v == 0.0 || lb[j] == ub[j] {
                continue;
            }
            // The sums belong to the bounds before this row was visited, so they stay valid.
            let (least, most) = room(term(v, lb[j], ub[j]));
            let (l, u) = if v > 0.0 { (least / v, most / v) } else { (most / v, least / v) };
            if !self.narrow(p, lb, ub, j, l, u) {
                return false;
            }
        }
        for t in p.products(r) {
            let (i, j) = (t.i as usize, t.j as usize);
            if t.v == 0.0 || lb[i] == ub[i] && lb[j] == ub[j] {
                continue;
            }
            let (least, most) = room(product(lb, ub, i, j, t.v));
            let (least, most) = if t.v > 0.0 { (least / t.v, most / t.v) } else { (most / t.v, least / t.v) };
            if i == j {
                if most < 0.0 && most < -1e-9 {
                    return false;
                }
                let top = most.max(0.0).sqrt();
                if !self.narrow(p, lb, ub, i, -top, top) {
                    return false;
                }
                continue;
            }
            for (a, b) in [(i, j), (j, i)] {
                if lb[a] == ub[a] {
                    continue;
                }
                let (l, u) = (lb[b], ub[b]);
                if l > 1e-9 || u < -1e-9 {
                    let by = |v: f64| if v == INF || v == -INF { 0.0 } else { 1.0 / v };
                    let (inv_a, inv_b) = (by(l), by(u));
                    let t = times((least, most), (inv_a.min(inv_b), inv_a.max(inv_b)));
                    if !self.narrow(p, lb, ub, a, t.0, t.1) {
                        return false;
                    }
                } else if (least > 1e-6 || most < -1e-6) && p.integer[a] {
                    // The product must not vanish, so an integer factor leaves zero.
                    let (l, u) = (if lb[a] == 0.0 { 1.0 } else { lb[a] }, if ub[a] == 0.0 { -1.0 } else { ub[a] });
                    if !self.narrow(p, lb, ub, a, l, u) {
                        return false;
                    }
                }
            }
        }
        true
    }
}

/// Lower bound of the minimised objective over the box: a product is shared in
/// halves, then every variable is minimised alone.
pub fn interval(p: &Model) -> Option<f64> {
    let mut total = p.constant;
    for j in 0..p.n {
        let (mut low, mut high) = (p.c[j], p.c[j]);
        for (i, v) in p.q.row(j) {
            if !p.lb[i].is_finite() || !p.ub[i].is_finite() {
                return None;
            }
            let (a, b) = (v / 2.0 * p.lb[i], v / 2.0 * p.ub[i]);
            low += a.min(b);
            high += a.max(b);
        }
        let d = p.qd[j];
        if low == 0.0 && high == 0.0 && d == 0.0 {
            continue;
        }
        let (l, u) = (p.lb[j], p.ub[j]);
        if !l.is_finite() || !u.is_finite() {
            return None;
        }
        let f = |x: f64| d * x * x + (low * x).min(high * x);
        let mut best = f(l).min(f(u));
        if d == 0.0 || d > 0.0 && !p.integer[j] || p.integer[j] && u - l > 1.0 {
            for x in [0.0, -low / (2.0 * d), -high / (2.0 * d)] {
                if x > l && x < u {
                    best = best.min(f(x));
                }
            }
        }
        total += best;
    }
    total.is_finite().then_some(total)
}
