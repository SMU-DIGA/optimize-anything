//! Feasibility Jump (Luteberget and Sartor, Mathematical Programming Computation 15, 2023).
//!
//! Every column has a jump value that minimises the weighted violation over that
//! column alone. The best of a sample of improving columns jumps. Without an improving
//! column the weights of the violated rows grow. As in the paper the scores of the
//! neighbours are updated for their old jump values, and those values are recomputed
//! only when a column is considered.
//!
//! Additions: a final lift pass, completion of continuous columns by a linear program,
//! and restarts from other starting points until the time is over.
use super::problem::{Completion, Pool, Problem, INF};
use super::state::{cheap, Set, State};
use crate::util::{Clock, Rng};

const SAMPLE: usize = 25;

struct Jumps<'p> {
    s: State<'p>,
    value: Vec<f64>,
    score: Vec<f64>,
    good: Set,
    binary: Vec<bool>,
    breaks: Vec<(f64, f64)>,
}

impl<'p> Jumps<'p> {
    fn new(p: &'p Problem, x: Vec<f64>) -> Self {
        let mut s = State::new(p, x);
        for i in 0..p.m {
            let top = p.rows.at(i).fold(0.0f64, |t, e| t.max(e.1.abs()));
            s.weight[i] = 1.0 / top.max(1e-9);
        }
        let binary = (0..p.n).map(|j| p.integer[j] && p.hi[j] - p.lo[j] == 1.0).collect();
        let mut out = Self { s, value: vec![0.0; p.n], score: vec![0.0; p.n], good: Set::new(p.n), binary, breaks: Vec::new() };
        for j in 0..p.n {
            out.jump(j);
        }
        out
    }

    /// Minimiser of the piecewise linear violation in column `j`, other than its present value.
    fn jump(&mut self, j: usize) {
        let p = self.s.p;
        let (lo, hi, x) = (p.lo[j], p.hi[j], self.s.x[j]);
        self.s.work += 2 * p.cols.len(j);
        if lo == hi {
            (self.value[j], self.score[j]) = (x, 0.0);
            return;
        }
        if self.binary[j] {
            self.value[j] = if x == lo { hi } else { lo };
        } else {
            // Slope changes of the violation as a function of the value.
            self.breaks.clear();
            let mut slope = 0.0;
            for (i, a) in p.cols.at(j) {
                let w = self.s.weight[i] * a.abs();
                let rest = self.s.activity[i] - a * x;
                let (mut low, mut high) = ((p.row_lo[i] - rest) / a, (p.row_hi[i] - rest) / a);
                if a < 0.0 {
                    (low, high) = (high, low);
                }
                if low > -INF {
                    slope -= w;
                    self.breaks.push((if p.integer[j] { (low - 1e-9).ceil() } else { low }, w));
                }
                if high < INF {
                    self.breaks.push((if p.integer[j] { (high + 1e-9).floor() } else { high }, w));
                }
            }
            self.breaks.sort_by(|a, b| a.0.total_cmp(&b.0));
            let mut best = if lo > -INF { lo } else { self.breaks.first().map_or(x, |b| b.0.min(hi)) };
            for &(v, w) in &self.breaks {
                if slope >= -1e-12 || v >= hi {
                    if slope < -1e-12 {
                        best = hi;
                    }
                    break;
                }
                slope += w;
                best = v.max(lo);
            }
            if slope < -1e-12 && hi < INF {
                best = hi;
            }
            self.value[j] = best;
        }
        let step = self.value[j] - x;
        let mut score = 0.0;
        if step != 0.0 {
            for (i, a) in p.cols.at(j) {
                let v = self.s.activity[i];
                score += self.s.weight[i] * (self.s.excess(i, v) - self.s.excess(i, v + a * step));
            }
        }
        self.score[j] = score;
        self.good.put(j, score > 1e-9);
    }

    fn weigh(&mut self, i: usize, j: usize, a: f64, weight: f64, activity: f64) {
        let step = self.value[j] - self.s.x[j];
        let gain = self.s.excess(i, activity) - self.s.excess(i, activity + a * step);
        self.score[j] += weight * gain;
    }

    fn go(&mut self, j: usize) {
        let p = self.s.p;
        let (from, to) = (self.s.x[j], self.value[j]);
        let step = to - from;
        for (i, b) in p.cols.at(j) {
            let old = self.s.activity[i];
            let new = old + b * step;
            self.s.work += p.rows.len(i);
            let w = self.s.weight[i];
            for (k, a) in p.rows.at(i) {
                if k != j {
                    self.weigh(i, k, a, -w, old);
                    self.weigh(i, k, a, w, new);
                    let good = self.score[k] > 1e-9;
                    self.good.put(k, good);
                }
            }
        }
        self.s.apply(j, to);
        self.jump(j);
    }

    fn bump(&mut self) {
        let p = self.s.p;
        for k in 0..self.s.violated.items.len() {
            let i = self.s.violated.items[k] as usize;
            let top = p.rows.at(i).fold(0.0f64, |t, e| t.max(e.1.abs())).max(1e-9);
            self.s.weight[i] += 1.0 / top;
            let v = self.s.activity[i];
            self.s.work += 2 * p.rows.len(i);
            for (j, a) in p.rows.at(i) {
                self.weigh(i, j, a, 1.0 / top, v);
                let good = self.score[j] > 1e-9;
                self.good.put(j, good);
            }
        }
    }

    fn pick(&mut self, rng: &mut Rng) -> Option<usize> {
        let mut best: Option<usize> = None;
        for _ in 0..SAMPLE.min(2 * self.good.items.len()) {
            if self.good.items.is_empty() {
                break;
            }
            let j = self.good.pick(rng);
            if !self.binary[j] {
                self.jump(j);
            }
            if self.score[j] > 1e-9 && best.is_none_or(|b| self.score[j] > self.score[b]) {
                best = Some(j);
            }
        }
        best
    }
}

/// Runs one descent. Returns the point with the fewest violated rows and whether it is feasible.
pub fn descend(p: &Problem, start: Vec<f64>, work: usize, clock: &Clock, rng: &mut Rng) -> (Vec<f64>, bool) {
    let mut f = Jumps::new(p, start);
    let mut least = (f.s.violated.items.len(), f.s.x.clone());
    let mut steps = 0usize;
    let mut checked = 0;
    let end = f.s.work.saturating_add(work);
    while !f.s.violated.items.is_empty() {
        if f.s.work >= checked {
            if clock.over() || f.s.work > end {
                return (least.1, false);
            }
            checked = f.s.work + 200_000;
        }
        steps += 1;
        match f.pick(rng) {
            Some(j) => f.go(j),
            None => {
                let count = f.s.violated.items.len();
                if count < least.0 {
                    least = (count, f.s.x.clone());
                }
                f.bump();
                if f.good.items.is_empty() && steps % 8 == 0 {
                    // Stale values hide moves of general columns next to violated rows.
                    let i = f.s.violated.pick(rng);
                    for (j, _) in p.rows.at(i) {
                        if !f.binary[j] {
                            f.jump(j);
                        }
                    }
                }
            }
        }
        if steps % 100_000 == 0 {
            f.s.refresh();
        }
    }
    f.s.refresh();
    let done = f.s.violated.items.is_empty();
    (f.s.x, done)
}

pub fn start(p: &Problem, round: usize, rng: &mut Rng) -> Vec<f64> {
    (0..p.n)
        .map(|j| {
            let (lo, hi) = (p.lo[j], p.hi[j]);
            match round % 3 {
                1 => 0.0f64.clamp(lo, hi),
                2 if lo.is_finite() && hi.is_finite() && rng.below(10) == 0 => {
                    if p.integer[j] {
                        lo + ((hi - lo + 1.0) * rng.unit()).floor().min(hi - lo)
                    } else {
                        lo + (hi - lo) * rng.unit()
                    }
                }
                _ => cheap(p, j),
            }
        })
        .collect()
}

pub fn run(p: &Problem, pool: &mut Pool, completion: &mut Option<Completion>, clock: &Clock, rng: &mut Rng) {
    let mut round = 0;
    let mut work = 200_000_000usize;
    while !clock.over() {
        let x = start(p, round, rng);
        let (mut x, done) = descend(p, x, work, clock, rng);
        if let Some(c) = completion {
            let mut y = x.clone();
            if c.solve(p, &mut y, clock) && State::new(p, y.clone()).violated.items.is_empty() {
                pool.offer(&y, "jump");
                x = y;
            }
        }
        if done {
            let mut s = State::new(p, x);
            if s.violated.items.is_empty() {
                pool.offer(&s.x, "jump");
                s.lift(rng, &|| clock.over());
                s.refresh();
                pool.offer(&s.x, "jump");
            }
        }
        round += 1;
        work = work.saturating_mul(2);
        if p.m == 0 {
            break;
        }
    }
}
