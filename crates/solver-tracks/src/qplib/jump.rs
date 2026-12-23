//! Weighted jump search for any mix of variables (Luteberget and Sartor 2023,
//! "Feasibility Jump"), extended to quadratic rows. Along one coordinate the
//! weighted violation is a piecewise quadratic function, and its minimiser is
//! computed exactly from the sorted breakpoints of all rows. Simplified: moves are
//! sampled from violated rows instead of kept for every variable. The objective
//! joins as one more row that asks for a better value than the best known one.
use super::model::{Model, INF};
use crate::util::{Clock, Rng};

struct Search<'a> {
    p: &'a Model,
    x: Vec<f64>,
    act: Vec<f64>,
    value: f64,
    goal: f64,
    weight: Vec<f64>,
    violated: Vec<u32>,
    seat: Vec<u32>,
    /// Change of every touched row for a step `t` is `g*t + d*t*t`.
    touched: Vec<(u32, f64, f64)>,
    slot: Vec<u32>,
    events: Vec<(f64, f64, f64, f64)>,
}

/// Real roots of `g*t + d*t*t = c`.
fn roots(g: f64, d: f64, c: f64) -> [f64; 2] {
    if d == 0.0 {
        return if g == 0.0 { [INF; 2] } else { [c / g, INF] };
    }
    let disc = g * g + 4.0 * d * c;
    if disc < 0.0 {
        return [INF; 2];
    }
    let q = -0.5 * (g + disc.sqrt().copysign(g));
    let a = q / d;
    let b = if q == 0.0 { INF } else { -c / q };
    [a, b]
}

impl Search<'_> {
    fn miss(&self, r: usize, a: f64) -> f64 {
        let v = if r == self.p.m { a - self.goal } else { (self.p.lo[r] - a).max(a - self.p.hi[r]) };
        let side = if r == self.p.m { 1.0 } else if a < self.p.lo[r] { self.p.lo[r].abs().max(1.0) } else { self.p.hi[r].abs().max(1.0) };
        if v > 1e-9 * side { v } else { 0.0 }
    }
    fn level(&self, r: usize) -> f64 {
        if r == self.p.m { self.value } else { self.act[r] }
    }
    fn note(&mut self, r: usize) {
        let bad = self.miss(r, self.level(r)) > 0.0;
        if bad && self.seat[r] == u32::MAX {
            self.seat[r] = self.violated.len() as u32;
            self.violated.push(r as u32);
        } else if !bad && self.seat[r] != u32::MAX {
            let at = self.seat[r] as usize;
            self.violated.swap_remove(at);
            if let Some(&o) = self.violated.get(at) {
                self.seat[o as usize] = at as u32;
            }
            self.seat[r] = u32::MAX;
        }
    }
    fn refresh(&mut self) {
        self.value = self.p.value(&self.x);
        for r in 0..self.p.m {
            self.act[r] = self.p.activity(r, &self.x);
        }
        (0..=self.p.m).for_each(|r| self.note(r));
    }
    fn touch(&mut self, j: usize) {
        self.touched.clear();
        let p = self.p;
        let mut g = p.c[j] + 2.0 * p.qd[j] * self.x[j];
        if self.weight[p.m] > 0.0 {
            g += p.q.row(j).map(|(i, v)| v * self.x[i]).sum::<f64>();
        }
        self.touched.push((p.m as u32, g, p.qd[j]));
        for (r, v) in p.cols.row(j) {
            self.slot[r] = self.touched.len() as u32;
            self.touched.push((r as u32, v, 0.0));
        }
        for &e in &p.uses[p.uses_start[j]..p.uses_start[j + 1]] {
            let t = p.quad[e as usize];
            let r = t.row as usize;
            let k = self.slot[r] as usize;
            if k >= self.touched.len() || self.touched[k].0 != t.row {
                self.slot[r] = self.touched.len() as u32;
                self.touched.push((t.row, 0.0, 0.0));
            }
            let k = self.slot[r] as usize;
            if t.i == t.j {
                self.touched[k].1 += 2.0 * t.v * self.x[j];
                self.touched[k].2 += t.v;
            } else {
                let other = if t.i as usize == j { t.j } else { t.i } as usize;
                self.touched[k].1 += t.v * self.x[other];
            }
        }
    }
    /// Weighted change of the violation for a step of the touched variable.
    fn score(&self, t: f64) -> f64 {
        self.touched
            .iter()
            .map(|&(r, g, d)| {
                let r = r as usize;
                let a = self.level(r);
                self.weight[r] * (self.miss(r, a + g * t + d * t * t) - self.miss(r, a))
            })
            .sum()
    }
    /// Best step of variable `j` and its score. Needs `touch(j)`.
    fn step(&mut self, j: usize) -> (f64, f64) {
        let (l, u) = (self.p.lb[j] - self.x[j], self.p.ub[j] - self.x[j]);
        if self.p.integer[j] && self.p.ub[j] - self.p.lb[j] == 1.0 {
            let t = if self.x[j] > self.p.lb[j] { -1.0 } else { 1.0 };
            return (t, self.score(t));
        }
        // Pieces `a t^2 + b t + c` as differences at their breakpoints.
        let mut events = std::mem::take(&mut self.events);
        events.clear();
        let far = 1e9f64.max(self.x[j].abs() * 2.0);
        let (left, right) = (l.max(-far), u.min(far));
        let (mut a0, mut b0, mut c0) = (0.0, 0.0, 0.0);
        for &(r, g, d) in &self.touched {
            let r = r as usize;
            let w = self.weight[r];
            if w == 0.0 || (g == 0.0 && d == 0.0) {
                continue;
            }
            let level = self.level(r);
            let (lo, hi) = if r == self.p.m { (-INF, self.goal) } else { (self.p.lo[r], self.p.hi[r]) };
            let mut cut = [INF; 4];
            if lo > -INF {
                [cut[0], cut[1]] = roots(g, d, lo - level);
            }
            if hi < INF {
                [cut[2], cut[3]] = roots(g, d, hi - level);
            }
            cut.iter_mut().for_each(|t| if !(*t > left && *t < right) { *t = INF });
            cut.sort_unstable_by(f64::total_cmp);
            let mut old = (0.0, 0.0, 0.0);
            let mut from = left;
            for k in 0..5 {
                let to = if k < 4 { cut[k].min(right) } else { right };
                let mid = 0.5 * (from + to);
                let v = level + g * mid + d * mid * mid;
                let new = if v > hi { (w * d, w * g, w * (level - hi)) } else if v < lo { (-w * d, -w * g, w * (lo - level)) } else { (0.0, 0.0, 0.0) };
                let diff = (new.0 - old.0, new.1 - old.1, new.2 - old.2);
                if k == 0 {
                    a0 += diff.0;
                    b0 += diff.1;
                    c0 += diff.2;
                } else {
                    events.push((from, diff.0, diff.1, diff.2));
                }
                old = new;
                from = to;
                if to >= right {
                    break;
                }
            }
        }
        events.sort_unstable_by(|a, b| a.0.total_cmp(&b.0));
        let mut best = (0.0, f64::MAX);
        let mut from = left;
        for k in 0..=events.len() {
            let to = events.get(k).map_or(right, |e| e.0);
            let mut look = |t: f64| {
                let f = (a0 * t + b0) * t + c0;
                // Among equal values the shortest step wins.
                if f < best.1 - 1e-12 * (1.0 + best.1.abs()) || f <= best.1 && t.abs() < f64::abs(best.0) {
                    best = (t, f);
                }
            };
            look(from);
            look(to);
            if a0 > 0.0 {
                look((-0.5 * b0 / a0).max(from).min(to));
            }
            if from < 0.0 && to > 0.0 {
                look(0.0);
            }
            if let Some(e) = events.get(k) {
                a0 += e.1;
                b0 += e.2;
                c0 += e.3;
                from = to;
            }
        }
        self.events = events;
        let t = best.0;
        if self.p.integer[j] {
            let (a, b) = ((self.x[j] + t).floor() - self.x[j], (self.x[j] + t).ceil() - self.x[j]);
            return [a, b]
                .into_iter()
                .filter(|&t| t != 0.0 && t >= l && t <= u)
                .map(|t| (t, self.score(t)))
                .min_by(|a, b| a.1.total_cmp(&b.1))
                .unwrap_or((0.0, 0.0));
        }
        (t, self.score(t))
    }
    fn apply(&mut self, j: usize, t: f64) {
        self.x[j] = (self.x[j] + t).max(self.p.lb[j]).min(self.p.ub[j]);
        if self.p.integer[j] {
            self.x[j] = self.x[j].round();
        }
        for k in 0..self.touched.len() {
            let (r, g, d) = self.touched[k];
            let r = r as usize;
            let by = g * t + d * t * t;
            if r == self.p.m { self.value += by } else { self.act[r] += by }
            self.note(r);
        }
    }
}

/// Reports every feasible point that beats the best known objective `best`.
/// Returns after the first one with `once`.
#[allow(clippy::too_many_arguments)]
pub fn jump(p: &Model, start: &[f64], best: f64, once: bool, clock: &Clock, rng: &mut Rng, report: &mut dyn FnMut(&[f64]) -> bool) {
    let mut x = start.to_vec();
    p.snap(&mut x);
    let active: Vec<u32> = (0..p.n).filter(|&j| p.c[j] != 0.0 || p.qd[j] != 0.0 || p.q.len(j) > 0).map(|j| j as u32).collect();
    let better = |v: f64| v - (1e-4 * v.abs()).max(1e-6);
    let mut s = Search {
        p, x, act: vec![0.0; p.m], value: 0.0, goal: if best < INF { better(best) } else { INF }, weight: vec![1.0; p.m + 1], violated: Vec::new(),
        seat: vec![u32::MAX; p.m + 1], touched: Vec::new(), slot: vec![0; p.m + 1], events: Vec::new(),
    };
    // Rows of very different size start with comparable weights.
    for r in 0..p.m {
        let top = p.rows.row(r).map(|t| t.1.abs()).chain(p.products(r).iter().map(|t| t.v.abs())).fold(0.0, f64::max);
        s.weight[r] = if top > 0.0 { 1.0 / top } else { 1.0 };
    }
    let top = p.c.iter().chain(&p.qd).chain(&p.q.value).fold(0.0f64, |a, v| a.max(v.abs()));
    s.weight[p.m] = if top > 0.0 { 1.0 / top } else { 0.0 };
    let base = s.weight.clone();
    s.refresh();
    let mut until = vec![0u64; p.n];
    let mut now = 0u64;
    loop {
        now += 1;
        if now % 64 == 0 && clock.over() {
            return;
        }
        if now % 200_000 == 0 {
            s.refresh();
        }
        if s.violated.is_empty() {
            s.refresh();
            if s.violated.is_empty() {
                report(&s.x);
                if active.is_empty() || once {
                    return;
                }
                s.goal = better(s.value);
                s.note(p.m);
                continue;
            }
        }
        let mut pick = (usize::MAX, 0.0, -1e-12);
        // Least bad step for a walk out of a minimum that no weight can lift.
        let mut walk = (usize::MAX, 0.0, INF);
        for _ in 0..3 {
            let r = s.violated[rng.below(s.violated.len())] as usize;
            let (linear, products) = if r == p.m { (active.len(), 0) } else { (p.rows.len(r), p.products(r).len()) };
            if linear + products == 0 {
                continue;
            }
            let tries = (linear + 2 * products).min(10);
            let all = linear + 2 * products <= 10;
            for k in 0..tries {
                let k = if all { k } else { rng.below(linear + 2 * products) };
                let j = if r == p.m {
                    active[k] as usize
                } else if k < linear {
                    p.rows.index[p.rows.start[r] + k] as usize
                } else {
                    let t = p.products(r)[(k - linear) / 2];
                    (if (k - linear) % 2 == 0 { t.i } else { t.j }) as usize
                };
                if until[j] > now || p.lb[j] == p.ub[j] {
                    continue;
                }
                s.touch(j);
                let (t, f) = s.step(j);
                if t != 0.0 && f < pick.2 {
                    pick = (j, t, f);
                }
                if t != 0.0 && f < walk.2 && rng.unit() < 0.5 {
                    walk = (j, t, f);
                }
            }
        }
        let alone = s.violated.len() == 1 && s.violated[0] as usize == p.m;
        if pick.0 == usize::MAX && walk.0 != usize::MAX && rng.unit() < if alone { 0.5 } else { 0.05 } {
            pick = walk;
        }
        let (j, t, _) = pick;
        if j != usize::MAX {
            s.touch(j);
            s.apply(j, t);
            until[j] = now + 2 + rng.below(4) as u64;
        } else {
            for _ in 0..3.min(s.violated.len()) {
                let r = s.violated[rng.below(s.violated.len())] as usize;
                s.weight[r] += base[r];
            }
            if s.weight.iter().take(8).any(|w| *w > 1e12) {
                s.weight.clone_from(&base);
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::super::model::Product;
    use super::*;

    #[test]
    fn steps_reach_a_ring_from_its_centre() {
        // x + y <= 3 and 2 <= x^2 + y^2 <= 2.5, y integer. The gradient vanishes at the start.
        let quad = vec![Product { row: 1, i: 0, j: 0, v: 1.0 }, Product { row: 1, i: 1, j: 1, v: 1.0 }];
        let sides = [vec![-INF, 2.0], vec![3.0, 2.5], vec![-9.0; 2], vec![9.0; 2]];
        let p = Model::build(2, 2, 1.0, 0.0, vec![0.0; 2], vec![0.0; 2], &[], &[(0, 0, 1.0), (0, 1, 1.0)], quad, sides, vec![false, true]);
        let mut found = None;
        let mut keep = |x: &[f64]| found.replace(x.to_vec()).is_none();
        jump(&p, &[0.0; 2], INF, true, &Clock::new(1.0), &mut Rng::new(1), &mut keep);
        assert!(p.violation(&found.expect("a point on the ring")) < 1e-8);
    }

    #[test]
    fn roots_solve_their_equation() {
        let mut r = Rng::new(5);
        for _ in 0..1000 {
            let (g, d, c) = (r.normal(), if r.unit() < 0.3 { 0.0 } else { r.normal() }, r.normal());
            for t in roots(g, d, c).into_iter().filter(|t| t.is_finite()) {
                assert!((g * t + d * t * t - c).abs() < 1e-6 * (1.0 + t * t), "{g} {d} {c} {t}");
            }
        }
    }
}
