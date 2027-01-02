//! Point with row activities, violated rows and row weights. Shared by the local searches.
use super::problem::{Problem, INF, KEPT, TOL};
use crate::util::Rng;

const NONE: u32 = u32::MAX;
/// No column moves beyond this. Two rows can drive columns without a bound up in turn, each time further, until the
/// numbers overflow and every row seems to hold.
const END: f64 = 1e15;

/// Indices with constant-time insertion and removal.
#[derive(Clone, Debug, Default)]
pub struct Set {
    pub items: Vec<u32>,
    place: Vec<u32>,
}

impl Set {
    pub fn new(n: usize) -> Self {
        Self { items: Vec::new(), place: vec![NONE; n] }
    }
    pub fn put(&mut self, i: usize, inside: bool) {
        let at = self.place[i];
        if inside && at == NONE {
            self.place[i] = self.items.len() as u32;
            self.items.push(i as u32);
        } else if !inside && at != NONE {
            self.items.swap_remove(at as usize);
            if let Some(&moved) = self.items.get(at as usize) {
                self.place[moved as usize] = at;
            }
            self.place[i] = NONE;
        }
    }
    pub fn pick(&self, rng: &mut Rng) -> usize {
        self.items[rng.below(self.items.len())] as usize
    }
}

pub struct State<'p> {
    pub p: &'p Problem,
    pub x: Vec<f64>,
    pub activity: Vec<f64>,
    pub violated: Set,
    /// Columns that could still move towards a better cost.
    pub costly: Set,
    pub weight: Vec<f64>,
    pub objective: f64,
    slack: Vec<f64>,
    /// Matrix entries read, a clock that does not depend on the machine.
    pub work: usize,
}

impl<'p> State<'p> {
    pub fn new(p: &'p Problem, x: Vec<f64>) -> Self {
        let side = |v: f64| if v.is_finite() { v.abs() } else { 0.0 };
        // A plan has to keep each row to `KEPT`, as far as the digits of a large side go.
        let slack = (0..p.m)
            .map(|i| {
                let size = side(p.row_lo[i]).max(side(p.row_hi[i])).max(1.0);
                (TOL * size).min(0.5 * KEPT).max(1e-14 * size)
            })
            .collect();
        let mut s = Self {
            p,
            x: Vec::new(),
            activity: vec![0.0; p.m],
            violated: Set::new(p.m),
            costly: Set::new(p.n),
            weight: vec![1.0; p.m],
            objective: 0.0,
            slack,
            work: 0,
        };
        s.reset(x);
        s
    }

    pub fn reset(&mut self, x: Vec<f64>) {
        self.x = x;
        for (j, v) in self.x.iter_mut().enumerate() {
            *v = v.clamp(self.p.lo[j], self.p.hi[j]);
        }
        self.refresh();
    }

    /// Activities from scratch, which removes accumulated rounding errors.
    pub fn refresh(&mut self) {
        for i in 0..self.p.m {
            self.activity[i] = self.p.rows.at(i).map(|(j, a)| a * self.x[j]).sum();
            self.violated.put(i, self.excess(i, self.activity[i]) > 0.0);
        }
        self.objective = self.p.objective(&self.x);
        for j in 0..self.p.n {
            self.price(j);
        }
        self.work += self.p.rows.index.len();
    }

    /// Distance of an activity to the sides of row `i`, zero within the tolerance.
    #[inline]
    pub fn excess(&self, i: usize, activity: f64) -> f64 {
        let away = (self.p.row_lo[i] - activity).max(activity - self.p.row_hi[i]);
        if away > self.slack[i] {
            away
        } else {
            0.0
        }
    }

    fn price(&mut self, j: usize) {
        let c = self.p.cost[j];
        self.costly.put(j, (c > 0.0 && self.x[j] > self.p.lo[j]) || (c < 0.0 && self.x[j] < self.p.hi[j]));
    }

    pub fn apply(&mut self, j: usize, to: f64) {
        let step = to - self.x[j];
        self.x[j] = to;
        self.price(j);
        self.objective += self.p.cost[j] * step;
        self.work += self.p.cols.len(j);
        for (i, a) in self.p.cols.at(j) {
            let v = self.activity[i] + a * step;
            self.activity[i] = v;
            let bad = self.excess(i, v) > 0.0;
            self.violated.put(i, bad);
        }
    }

    /// Value of column `j` that brings the activity of row `i` to `side`, rounded inwards.
    /// `upper` tells that `side` is a largest activity.
    pub fn tight(&self, i: usize, j: usize, a: f64, side: f64, upper: bool) -> f64 {
        let mut v = self.x[j] + (side - self.activity[i]) / a;
        if self.p.integer[j] {
            v = if upper == (a > 0.0) { (v + 1e-9).floor() } else { (v - 1e-9).ceil() };
        }
        if v.abs() > END {
            return self.x[j];
        }
        v.clamp(self.p.lo[j], self.p.hi[j])
    }

    /// Farthest value of column `j` towards `up` that keeps every satisfied row satisfied.
    pub fn room(&mut self, j: usize, up: bool) -> f64 {
        let p = self.p;
        let sign = if up { 1.0 } else { -1.0 };
        let mut step = if up { p.hi[j] - self.x[j] } else { self.x[j] - p.lo[j] };
        self.work += p.cols.len(j);
        for (i, a) in p.cols.at(j) {
            let a = a * sign;
            let left = if a > 0.0 { p.row_hi[i] - self.activity[i] } else { self.activity[i] - p.row_lo[i] };
            if left < INF {
                step = step.min((left.max(0.0) + if p.integer[j] { self.slack[i] } else { 0.0 }) / a.abs());
            }
            if step <= 0.0 {
                return self.x[j];
            }
        }
        if p.integer[j] {
            step = step.floor();
        }
        if step > END {
            return self.x[j];
        }
        (self.x[j] + sign * step).clamp(p.lo[j], p.hi[j])
    }

    /// Lift moves: each column with a cost goes as far as the rows allow. True if the objective fell.
    pub fn lift(&mut self, rng: &mut Rng, stop: &dyn Fn() -> bool) -> bool {
        let mut order = self.costly.items.clone();
        rng.shuffle(&mut order);
        // Large costs first, with ties and near ties in random order.
        order.sort_by_key(|&j| std::cmp::Reverse(self.p.cost[j as usize].abs().log2().round() as i64));
        let mut any = false;
        for round in 0..20 {
            let mut moved = false;
            for (k, &j) in order.iter().enumerate() {
                if k % 256 == 0 && stop() {
                    return any;
                }
                let j = j as usize;
                let to = self.room(j, self.p.cost[j] < 0.0);
                if (to - self.x[j]).abs() > 1e-9 {
                    self.apply(j, to);
                    moved = true;
                }
            }
            any |= moved;
            if !moved || round == 19 {
                break;
            }
        }
        any
    }
}

/// Bound with the better cost, or the finite one nearest to zero.
pub fn cheap(p: &Problem, j: usize) -> f64 {
    let (lo, hi) = (p.lo[j], p.hi[j]);
    let want = if p.cost[j] < 0.0 { hi } else if p.cost[j] > 0.0 { lo } else { 0.0 };
    if want.is_finite() {
        want.clamp(lo, hi)
    } else {
        0.0f64.clamp(lo, hi)
    }
}
