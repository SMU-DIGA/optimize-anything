//! Proof that no plan of a multidimensional knapsack earns `target` or more.
//!
//! The number of chosen items is split first: every count whose relaxation reaches the target gets a tree
//! of its own, and one price vector closes all smaller counts and one all larger ones. A node solves the
//! relaxation by a bounded dual simplex, rounds the prices to integers and repeats their bound in exact
//! integer arithmetic. Only this exact bound closes a node or settles an item, so rounding errors of
//! the simplex cost time and never a wrong claim. The branching item is the fractional one whose
//! two children lose most in one dual step.
//!
//! The steps are written in the format of `tools/tracks/check/tree.py`, which replays them.
use crate::util::{Clock, Rng};
use serde_json::{json, Value};

/// Integer data of all columns of the model.
#[derive(Clone)]
pub struct Data {
    pub m: usize,
    pub profit: Vec<i64>,
    /// One item after the other.
    pub weight: Vec<i64>,
    pub capacity: Vec<i64>,
}

impl Data {
    pub fn n(&self) -> usize {
        self.profit.len()
    }
    #[inline(always)]
    fn of(&self, j: usize) -> &[i64] {
        &self.weight[j * self.m..(j + 1) * self.m]
    }
}

pub enum Verdict {
    /// Every node is closed.
    Closed,
    /// A plan that reaches the target.
    Better(Vec<bool>),
    /// The clock ran out. Another call goes on from here.
    Paused,
    /// The certificate is too long or the numbers are too hard.
    Lost,
}

const LANES: usize = 8;
const NEVER: f64 = f64::INFINITY;

/// `basic + a t = value of the basic` for nonbasic `t`, all at zero. An item at one is
/// stored as its complement, so reduced costs stay nonnegative. The last row counts the items.
#[derive(Clone, Default)]
struct Tableau {
    m: usize,
    n: usize,
    stride: usize,
    /// Items. The slacks follow.
    size: usize,
    a: Vec<f64>,
    cost: Vec<f64>,
    /// Infinite for the column that may not enter.
    block: Vec<f64>,
    column: Vec<u32>,
    basis: Vec<u32>,
    basic: Vec<f64>,
    lower: Vec<f64>,
    upper: Vec<f64>,
    /// Complemented items.
    flip: Vec<bool>,
    value: f64,
}

#[derive(PartialEq, Clone, Copy)]
enum Status {
    Optimal,
    /// The bound passed the cutoff. The prices are in the scratch.
    Cut,
    Stuck,
}

#[derive(Default)]
struct Scratch {
    ratio: Vec<f64>,
    row: Vec<f64>,
    flips: Vec<u32>,
    prices: Vec<f64>,
}

#[inline(always)]
fn square(a: &[f64]) -> f64 {
    let mut sum = [0.0; LANES];
    for part in a.chunks_exact(LANES) {
        for l in 0..LANES {
            sum[l] += part[l] * part[l];
        }
    }
    sum.iter().sum()
}

/// Place of the least value. The length is a multiple of the lanes.
#[inline(always)]
fn least(a: &[f64]) -> (f64, usize) {
    let mut best = [NEVER; LANES];
    for part in a.chunks_exact(LANES) {
        for l in 0..LANES {
            best[l] = if part[l] < best[l] { part[l] } else { best[l] };
        }
    }
    let low = best.iter().fold(NEVER, |a, &b| if b < a { b } else { a });
    (low, if low < NEVER { a.iter().position(|&v| v == low).unwrap_or(0) } else { 0 })
}

impl Tableau {
    fn new(data: &Data, counted: &[bool], left: &[i64], gone: &[bool], count: usize) -> Self {
        let items: Vec<usize> = (0..data.n()).filter(|&j| !gone[j]).collect();
        let (n, m, size) = (items.len(), data.m + 1, data.n());
        let stride = n.next_multiple_of(LANES).max(LANES);
        let mut t = Self { m, n, stride, size, a: vec![0.0; m * stride], ..Self::default() };
        t.flip = data.profit.iter().map(|&p| p > 0).collect();
        t.column = items.iter().map(|&j| j as u32).collect();
        t.cost = vec![0.0; stride];
        t.block = vec![NEVER; stride];
        for (c, &j) in items.iter().enumerate() {
            t.cost[c] = data.profit[j].abs() as f64;
            t.block[c] = 0.0;
            if t.flip[j] {
                t.value -= data.profit[j] as f64;
            }
        }
        for i in 0..data.m {
            // Rows are scaled by the capacity.
            let scale = 1.0 / data.capacity[i].max(1) as f64;
            let mut room = left[i];
            for (c, &j) in items.iter().enumerate() {
                let w = data.of(j)[i];
                room -= if t.flip[j] { w } else { 0 };
                t.a[i * stride + c] = if t.flip[j] { -scale } else { scale } * w as f64;
            }
            t.basic.push(room as f64 * scale);
        }
        let mut room = count as f64;
        for (c, &j) in items.iter().enumerate() {
            if counted[j] {
                room -= 1.0;
                t.a[data.m * stride + c] = -1.0;
            }
        }
        t.basic.push(room);
        t.basis = (size as u32..(size + m) as u32).collect();
        t.lower = vec![0.0; m];
        t.upper = vec![NEVER; m];
        t.upper[m - 1] = 0.0;
        t
    }

    fn copy(&mut self, from: &Self) {
        (self.m, self.n, self.stride, self.size, self.value) = (from.m, from.n, from.stride, from.size, from.value);
        self.a.resize(from.a.len(), 0.0);
        self.cost.resize(from.stride, 0.0);
        self.block.resize(from.stride, NEVER);
        let used = from.n.next_multiple_of(LANES);
        for r in 0..self.m {
            let at = r * self.stride;
            self.a[at..at + used].copy_from_slice(&from.a[at..at + used]);
        }
        self.cost[..used].copy_from_slice(&from.cost[..used]);
        self.block[..used].copy_from_slice(&from.block[..used]);
        self.column.clone_from(&from.column);
        self.basis.clone_from(&from.basis);
        self.basic.clone_from(&from.basic);
        self.lower.clone_from(&from.lower);
        self.upper.clone_from(&from.upper);
        self.flip.clone_from(&from.flip);
    }

    /// Columns up to the next full lane. Those past the end are zero and blocked.
    #[inline(always)]
    fn used(&self) -> usize {
        self.n.next_multiple_of(LANES)
    }

    #[inline(always)]
    fn remove(&mut self, c: usize) {
        self.n -= 1;
        let last = self.n;
        for r in 0..self.m {
            let line = &mut self.a[r * self.stride..(r + 1) * self.stride];
            line[c] = line[last];
            line[last] = 0.0;
        }
        self.cost[c] = self.cost[last];
        self.cost[last] = 0.0;
        self.block[c] = self.block[last];
        self.block[last] = NEVER;
        self.column.swap_remove(c);
    }

    /// Moves a nonbasic item to its other bound.
    #[inline(always)]
    fn turn(&mut self, c: usize) {
        for r in 0..self.m {
            let v = &mut self.a[r * self.stride + c];
            self.basic[r] -= *v;
            *v = -*v;
        }
        self.value += self.cost[c];
        self.cost[c] = -self.cost[c];
        let j = self.column[c] as usize;
        self.flip[j] = !self.flip[j];
    }

    /// Settles items at the values in `known`, where a negative one means open. True if a basic one is among them.
    #[inline(always)]
    fn settle(&mut self, known: &[i8]) -> bool {
        for c in (0..self.n).rev() {
            let j = self.column[c] as usize;
            if j < self.size && known[j] >= 0 {
                if self.flip[j] != (known[j] == 1) {
                    self.turn(c);
                }
                self.remove(c);
            }
        }
        let mut basic = false;
        for r in 0..self.m {
            let j = self.basis[r] as usize;
            if j < self.size && known[j] >= 0 && self.lower[r] != self.upper[r] {
                self.fix(r, f64::from(known[j]));
                basic = true;
            }
        }
        basic
    }

    #[inline(always)]
    fn fix(&mut self, r: usize, v: f64) {
        let v = if self.flip[self.basis[r] as usize] { 1.0 - v } else { v };
        (self.lower[r], self.upper[r]) = (v, v);
    }

    /// Value of the item in row `r`.
    #[inline(always)]
    fn item(&self, r: usize) -> f64 {
        if self.flip[self.basis[r] as usize] { 1.0 - self.basic[r] } else { self.basic[r] }
    }

    /// One dual step that takes row `r` to `bound`: entering column and the value after the step. The
    /// columns that change their bound on the way are in the scratch. None if the row cannot get there.
    #[inline(always)]
    fn step(&self, r: usize, bound: f64, s: &mut Scratch) -> Option<(usize, f64)> {
        let used = self.used();
        let line = &self.a[r * self.stride..r * self.stride + used];
        let sign = if self.basic[r] > bound { 1.0 } else { -1.0 };
        s.ratio.resize(used, 0.0);
        s.flips.clear();
        for (((q, &a), &d), &b) in s.ratio.iter_mut().zip(line).zip(&self.cost[..used]).zip(&self.block[..used]) {
            let a = sign * a;
            let v = d / a + b;
            *q = if a > 1e-8 { v } else { NEVER };
        }
        let mut excess = (self.basic[r] - bound).abs();
        let mut value = self.value;
        loop {
            let (low, c) = least(&s.ratio);
            if low == NEVER {
                return None;
            }
            let a = line[c].abs();
            if self.column[c] as usize >= self.size || excess - a <= 1e-7 {
                return Some((c, value + self.cost[c] * excess / a));
            }
            excess -= a;
            value += self.cost[c];
            s.flips.push(c as u32);
            s.ratio[c] = NEVER;
        }
    }

    /// Prices of the rows, the capacities unscaled by the caller.
    #[inline(always)]
    fn prices(&self, out: &mut Vec<f64>) {
        out.clear();
        out.resize(self.m, 0.0);
        for (&j, &d) in self.column.iter().zip(&self.cost) {
            if j as usize >= self.size {
                out[j as usize - self.size] = d;
            }
        }
    }

    /// Prices after a dual step of signed length `t` in row `r`.
    #[inline(always)]
    fn ahead(&self, r: usize, t: f64, s: &mut Scratch) {
        self.prices(&mut s.prices);
        for (&j, &a) in self.column.iter().zip(&self.a[r * self.stride..]) {
            if j as usize >= self.size {
                s.prices[j as usize - self.size] -= t * a;
            }
        }
        let out = self.basis[r] as usize;
        if out >= self.size {
            s.prices[out - self.size] -= t;
        }
    }

    /// Prices on the ray of a row that cannot reach its bound, just past the cutoff.
    fn beyond(&self, r: usize, bound: f64, cutoff: f64, s: &mut Scratch) {
        let sign = if self.basic[r] > bound { 1.0 } else { -1.0 };
        let line = &self.a[r * self.stride..r * self.stride + self.n];
        let mut stops: Vec<(f64, f64)> = (0..self.n)
            .filter(|&c| sign * line[c] > 1e-8 && self.block[c] == 0.0)
            .map(|c| (self.cost[c] / line[c].abs(), line[c].abs()))
            .collect();
        stops.sort_unstable_by(|p, q| p.0.total_cmp(&q.0));
        let mut slope = (self.basic[r] - bound).abs();
        let (mut at, mut value) = (0.0, self.value);
        for &(t, a) in &stops {
            if value + slope * (t - at) >= cutoff {
                break;
            }
            value += slope * (t - at);
            at = t;
            slope -= a;
        }
        let t = at + (cutoff - value).max(0.0) / slope.max(1e-9) * 1.02;
        self.ahead(r, sign * t, s);
    }

    /// True if one dual step closes the node in which row `r` is at `bound`. The prices are in the scratch then.
    /// Otherwise the loss of that step.
    #[inline(always)]
    fn probe(&self, r: usize, bound: f64, cutoff: f64, s: &mut Scratch) -> Option<f64> {
        match self.step(r, bound, s) {
            None => {
                self.beyond(r, bound, cutoff, s);
                None
            }
            Some((q, value)) if value >= cutoff => {
                self.ahead(r, self.cost[q] / self.a[r * self.stride + q], s);
                None
            }
            Some((_, value)) => Some(value - self.value),
        }
    }

    #[inline(always)]
    fn solve(&mut self, cutoff: f64, s: &mut Scratch) -> Status {
        let (m, stride) = (self.m, self.stride);
        for _ in 0..5000 {
            if self.value >= cutoff {
                self.prices(&mut s.prices);
                return Status::Cut;
            }
            let used = self.used();
            let (mut leave, mut best) = (None, 0.0);
            for r in 0..m {
                let away = (self.lower[r] - self.basic[r]).max(self.basic[r] - self.upper[r]);
                // The norm is at least one, so small violations need none.
                if away > 1e-7 && away * away > best {
                    let norm = 1.0 + square(&self.a[r * stride..r * stride + used]);
                    if away * away > best * norm {
                        (best, leave) = (away * away / norm, Some(r));
                    }
                }
            }
            let Some(r) = leave else {
                self.prices(&mut s.prices);
                return Status::Optimal;
            };
            let above = self.basic[r] > self.upper[r];
            let bound = if above { self.upper[r] } else { self.lower[r] };
            let Some((q, value)) = self.step(r, bound, s) else {
                self.beyond(r, bound, cutoff, s);
                return Status::Cut;
            };
            if value >= cutoff {
                self.ahead(r, self.cost[q] / self.a[r * stride + q], s);
                return Status::Cut;
            }
            for k in 0..s.flips.len() {
                self.turn(s.flips[k] as usize);
            }
            let out = self.basis[r] as usize;
            let into = self.column[q];
            let pivot = self.a[r * stride + q];
            let theta = (self.basic[r] - bound) / pivot;
            // An item that leaves at one is complemented. The count keeps its sign.
            let turned = out < self.size && bound > 0.5;
            let unit = if turned { -1.0 } else { 1.0 } / pivot;
            s.row.clear();
            s.row.extend(self.a[r * stride..r * stride + used].iter().map(|v| v / pivot));
            s.row[q] = unit;
            for p in 0..m {
                let line = &mut self.a[p * stride..p * stride + used];
                if p == r {
                    line.copy_from_slice(&s.row);
                    continue;
                }
                let f = line[q];
                if f != 0.0 {
                    self.basic[p] -= f * theta;
                    line[q] = 0.0;
                    for (v, w) in line.iter_mut().zip(&s.row) {
                        *v -= f * w;
                    }
                }
            }
            let f = self.cost[q];
            self.value += f * theta;
            self.cost[q] = 0.0;
            for (v, w) in self.cost[..used].iter_mut().zip(&s.row) {
                *v -= f * w;
            }
            let settled = self.lower[r] == self.upper[r];
            self.basic[r] = theta;
            self.basis[r] = into;
            (self.lower[r], self.upper[r]) = (0.0, if (into as usize) < self.size { 1.0 } else { NEVER });
            if turned {
                self.flip[out] = !self.flip[out];
            }
            self.column[q] = out as u32;
            if out == self.size + m - 1 {
                self.block[q] = NEVER;
            } else {
                self.block[q] = 0.0;
                if settled {
                    self.remove(q);
                }
            }
        }
        Status::Stuck
    }
}

/// What the checker knows at a node.
#[derive(Clone, Default)]
struct State {
    /// Open items in input order.
    free: Vec<u32>,
    /// Scaled reduced profits under the prices, one per open item.
    reduced: Vec<i64>,
    left: Vec<i64>,
    /// Items that are still to be counted.
    rest: i64,
    paid: i64,
    /// Scaled prices of the capacities and of the count.
    prices: Vec<i64>,
    gap: i64,
}

#[derive(Default)]
struct Level {
    lp: Tableau,
    state: State,
    /// The other half of the split below: place, item and value.
    other: Option<(usize, usize, bool)>,
    share: f64,
}

enum Outcome {
    Closed,
    Split,
    Better(Vec<bool>),
    Lost,
}

pub struct Prover {
    data: Data,
    counted: Vec<bool>,
    heavy: Vec<bool>,
    target: i64,
    scale: i64,
    cutoff: f64,
    /// Factor from a scaled price to an integer, and the largest integer that is safe, per row.
    unit: Vec<f64>,
    most: Vec<f64>,
    levels: Vec<Level>,
    depth: Option<usize>,
    /// Ranges of the count. The second value is the count of the relaxation, the third the sign of the price.
    sections: Vec<(usize, usize, i64)>,
    section: usize,
    scratch: Scratch,
    known: Vec<i8>,
    proof: Vec<u8>,
    pub nodes: u64,
    pub done: f64,
    most_bytes: usize,
}

fn put(out: &mut Vec<u8>, mut v: u64) {
    while v >= 128 {
        out.push(v as u8 | 128);
        v >>= 7;
    }
    out.push(v as u8);
}

fn signed(v: i64) -> u64 {
    ((v << 1) ^ (v >> 63)) as u64
}

impl Prover {
    /// None if the numbers are too large for exact 64-bit arithmetic.
    pub fn new(data: &Data, target: i64, clock: &Clock, most_bytes: usize) -> Option<Self> {
        const SAFE: i64 = 1 << 60;
        let (n, m) = (data.n(), data.m);
        let sum = data.profit.iter().try_fold(1i64, |s, p| s.checked_add(p.checked_abs()?))?;
        let mut scale = 1i64 << 12;
        while scale.checked_mul(sum.max(target.abs())).is_none_or(|v| v > SAFE / 4) {
            scale /= 2;
            if scale < 16 {
                return None;
            }
        }
        let heavy: Vec<bool> = (0..n).map(|j| data.of(j).iter().zip(&data.capacity).any(|(w, b)| w > b)).collect();
        let counted: Vec<bool> = (0..n).map(|j| !heavy[j] && data.profit[j] > 0).collect();
        let mut unit = Vec::new();
        let mut most = Vec::new();
        for i in 0..m {
            let load = (0..n).try_fold(data.capacity[i] + 1, |s, j| s.checked_add(data.of(j)[i]))?;
            unit.push(scale as f64 / data.capacity[i].max(1) as f64);
            most.push((SAFE / 4 / (m as i64 + 1) / load) as f64);
        }
        unit.push(scale as f64);
        most.push((SAFE / 4 / (m as i64 + 1) / (n as i64 + 1)) as f64);
        let mut p = Self {
            counted, heavy, target, scale,
            cutoff: 0.02 - target as f64,
            unit, most,
            levels: Vec::new(),
            depth: None,
            sections: Vec::new(),
            section: 0,
            scratch: Scratch::default(),
            known: vec![-1; n],
            proof: Vec::new(),
            nodes: 0,
            done: 0.0,
            most_bytes,
            data: data.clone(),
        };
        p.plan(clock)?;
        p.exclude_heavy()?;
        Some(p)
    }

    fn relaxation(&self, count: usize) -> Tableau {
        Tableau::new(&self.data, &self.counted, &self.data.capacity, &self.heavy, count)
    }

    /// Finds the counts whose relaxation reaches the target.
    fn plan(&mut self, clock: &Clock) -> Option<()> {
        let n = self.counted.iter().filter(|&&c| c).count();
        let mut known = vec![f64::NAN; n + 2];
        let mut value = |p: &mut Self, k: usize| {
            if known[k].is_nan() {
                let mut lp = p.relaxation(k);
                known[k] = match lp.solve(1e30, &mut p.scratch) {
                    Status::Optimal => -lp.value,
                    _ => f64::NEG_INFINITY,
                };
            }
            known[k]
        };
        // The bound is concave in the count. Counts that cannot be reached are the large ones.
        let (mut a, mut b) = (0, n);
        while a < b {
            if clock.over() {
                return None;
            }
            let c = (a + b) / 2;
            let (u, v) = (value(self, c), value(self, c + 1));
            if u >= v { b = c } else { a = c + 1 }
        }
        let enough = -self.cutoff;
        let (mut low, mut high) = (a, a);
        while low > 0 && value(self, low - 1) >= enough {
            low -= 1;
        }
        while high < n && value(self, high + 1) >= enough {
            high += 1;
        }
        if clock.over() {
            return None;
        }
        if low > 0 {
            self.sections.push((low - 1, low - 1, 1));
        }
        self.sections.extend((low..=high).map(|k| (k, k, 0)));
        if high < n {
            self.sections.push((n, high + 1, -1));
        }
        Some(())
    }

    /// An item that does not fit alone is taken out by the price of the row that it overloads.
    fn exclude_heavy(&mut self) -> Option<()> {
        let n = self.data.n();
        let worth: i64 = self.data.profit.iter().map(|p| p.max(&0)).sum();
        let mut place = 0;
        for j in 0..n {
            if !self.heavy[j] {
                place += 1;
                continue;
            }
            let i = (0..self.data.m).find(|&i| self.data.of(j)[i] > self.data.capacity[i])?;
            put(&mut self.proof, 3 + 2 * place + 1);
            put(&mut self.proof, 1);
            put(&mut self.proof, 1);
            put(&mut self.proof, i as u64);
            put(&mut self.proof, signed(-(2 * self.scale).checked_mul(worth.max(1))?));
        }
        Some(())
    }

    /// Repeats the bound of the prices in the scratch exactly. True if it closes the node.
    #[inline(always)]
    fn price(&self, s: &mut State) -> bool {
        let m = self.data.m;
        s.prices.clear();
        for i in 0..m {
            s.prices.push((self.scratch.prices[i].max(0.0) * self.unit[i]).min(self.most[i]).round() as i64);
        }
        let sign = self.sections[self.section].2;
        let count = (self.scratch.prices[m] * self.unit[m]).clamp(-self.most[m], self.most[m]).round() as i64;
        let count = if sign * count < 0 { 0 } else { count };
        s.prices.push(count);
        let mut bound = self.scale * s.paid + count * s.rest;
        for (y, l) in s.prices.iter().zip(&s.left) {
            bound += y * l;
        }
        s.reduced.clear();
        for &j in &s.free {
            let j = j as usize;
            let mut used = 0;
            for (w, y) in self.data.of(j).iter().zip(&s.prices[..m]) {
                used += w * y;
            }
            let r = self.scale * self.data.profit[j] - used - if self.counted[j] { count } else { 0 };
            s.reduced.push(r);
            bound += r.max(0);
        }
        s.gap = bound - self.scale * self.target;
        s.gap < 0
    }

    #[inline(always)]
    fn write_prices(proof: &mut Vec<u8>, old: &[i64], new: &[i64]) {
        proof.push(0);
        // The checker minimizes, where prices of upper sides are negative.
        for (a, b) in old.iter().zip(new) {
            put(proof, signed(a - b));
        }
    }

    #[inline(always)]
    fn take(&self, s: &mut State, j: usize) {
        s.paid += self.data.profit[j];
        s.rest -= i64::from(self.counted[j]);
        for (l, w) in s.left.iter_mut().zip(self.data.of(j)) {
            *l -= w;
        }
    }

    /// Settles the items whose reduced profit exceeds the gap. True if the relaxation has to be solved again.
    #[inline(always)]
    fn tighten(&mut self, d: usize) -> bool {
        let mut s = std::mem::take(&mut self.levels[d].state);
        let mut k = 0;
        for i in 0..s.free.len() {
            let (j, r) = (s.free[i] as usize, s.reduced[i]);
            if r.abs() > s.gap {
                self.known[j] = i8::from(r > 0);
                if r > 0 {
                    self.take(&mut s, j);
                }
            } else {
                self.known[j] = -1;
                (s.free[k], s.reduced[k]) = (s.free[i], r);
                k += 1;
            }
        }
        let any = k < s.free.len();
        s.free.truncate(k);
        s.reduced.truncate(k);
        self.levels[d].state = s;
        any && self.levels[d].lp.settle(&self.known)
    }

    /// `to` becomes the half of `from` in which the item at `place` has the value `one`.
    #[inline(always)]
    fn enter(&self, from: &State, to: &mut State, place: usize, one: bool) {
        to.free.clear();
        to.free.extend_from_slice(&from.free[..place]);
        to.free.extend_from_slice(&from.free[place + 1..]);
        to.left.clone_from(&from.left);
        (to.rest, to.paid) = (from.rest, from.paid);
        to.prices.clone_from(&from.prices);
        if one {
            self.take(to, from.free[place] as usize);
        }
    }

    #[inline(always)]
    fn leave(&mut self, d: usize, place: usize, one: bool) {
        let mut s = std::mem::take(&mut self.levels[d].state);
        let j = s.free.remove(place) as usize;
        s.reduced.remove(place);
        if one {
            self.take(&mut s, j);
        }
        self.levels[d].state = s;
        self.pin(d, j, one);
    }

    #[inline(always)]
    fn pin(&mut self, d: usize, j: usize, one: bool) {
        let lp = &mut self.levels[d].lp;
        if let Some(r) = lp.basis.iter().position(|&b| b as usize == j) {
            lp.fix(r, f64::from(u8::from(one)));
        } else {
            self.known[j] = i8::from(one);
            // Only this item is new, all others that are known have left the tableau.
            let c = lp.column.iter().position(|&b| b as usize == j);
            if let Some(c) = c {
                if lp.flip[j] != one {
                    lp.turn(c);
                }
                lp.remove(c);
            }
        }
    }

    fn write_split(&mut self, place: usize, one: bool) {
        put(&mut self.proof, 3 + 2 * place as u64 + u64::from(one));
    }

    /// The items of an integral relaxation, if they are a plan that reaches the target.
    fn plan_of(&self, d: usize) -> Option<Vec<bool>> {
        let lp = &self.levels[d].lp;
        // Items keep the bound at which they left the tableau.
        let mut x: Vec<bool> = (0..self.data.n()).map(|j| !self.heavy[j] && lp.flip[j]).collect();
        for r in 0..lp.m {
            if (lp.basis[r] as usize) < lp.size {
                x[lp.basis[r] as usize] = lp.item(r) > 0.5;
            }
        }
        let load = |i: usize| (0..x.len()).filter(|&j| x[j]).map(|j| self.data.of(j)[i]).sum::<i64>();
        let value: i64 = (0..x.len()).filter(|&j| x[j]).map(|j| self.data.profit[j]).sum();
        (value >= self.target && (0..self.data.m).all(|i| load(i) <= self.data.capacity[i])).then_some(x)
    }

    #[inline(always)]
    fn expand(&mut self, d: usize) -> Outcome {
        loop {
            self.nodes += 1;
            let mut cutoff = self.cutoff;
            loop {
                let status = self.levels[d].lp.solve(cutoff, &mut self.scratch);
                let mut s = std::mem::take(&mut self.levels[d].state);
                let old = std::mem::take(&mut s.prices);
                let closed = self.price(&mut s);
                if closed || status != Status::Cut {
                    Self::write_prices(&mut self.proof, &old, &s.prices);
                    self.levels[d].state = s;
                    if closed {
                        return Outcome::Closed;
                    }
                    break;
                }
                // Rounding spoiled the bound. Go on a little further.
                s.prices = old;
                self.levels[d].state = s;
                if cutoff > 1e17 {
                    return Outcome::Lost;
                }
                cutoff += (cutoff - self.cutoff) * 9.0 + 2.0;
            }
            if self.tighten(d) {
                continue;
            }
            let mut pick: Option<(f64, usize, bool)> = None;
            let mut dead = None;
            let lp = &self.levels[d].lp;
            for r in 0..lp.m {
                if lp.basis[r] as usize >= lp.size || (lp.basic[r] - 0.5).abs() > 0.5 - 1e-6 {
                    continue;
                }
                let Some(a) = lp.probe(r, 0.0, self.cutoff, &mut self.scratch) else {
                    dead = Some((r, 0.0));
                    break;
                };
                let Some(b) = lp.probe(r, 1.0, self.cutoff, &mut self.scratch) else {
                    dead = Some((r, 1.0));
                    break;
                };
                let score = 5.0 * a.min(b) + a.max(b);
                if pick.is_none_or(|p| score > p.0) {
                    // The half that loses more is closed sooner.
                    pick = Some((score, r, b > a));
                }
            }
            let (r, value) = match (dead, pick) {
                (Some(p), _) => p,
                (None, Some((_, r, up))) => (r, f64::from(u8::from(up))),
                (None, None) => {
                    if let Some(x) = self.plan_of(d) {
                        return Outcome::Better(x);
                    }
                    // An integral point that fails the exact test. Split on any open item.
                    if self.levels[d].state.free.is_empty() {
                        return Outcome::Lost;
                    }
                    self.split(d, 0, true);
                    return Outcome::Split;
                }
            };
            let j = lp.basis[r] as usize;
            let one = if lp.flip[j] { value == 0.0 } else { value == 1.0 };
            let Some(place) = self.levels[d].state.free.iter().position(|&k| k as usize == j) else {
                return Outcome::Lost;
            };
            if dead.is_some() {
                self.room(d + 1);
                let mut child = std::mem::take(&mut self.levels[d + 1].state);
                self.enter(&self.levels[d].state, &mut child, place, one);
                if self.price(&mut child) {
                    self.write_split(place, one);
                    Self::write_prices(&mut self.proof, &self.levels[d].state.prices, &child.prices);
                    self.levels[d + 1].state = child;
                    self.leave(d, place, !one);
                    continue;
                }
                self.levels[d + 1].state = child;
            }
            self.split(d, place, one);
            return Outcome::Split;
        }
    }

    fn room(&mut self, d: usize) {
        while self.levels.len() <= d {
            self.levels.push(Level::default());
        }
    }

    /// Opens one half of the split at the next level and keeps the other for later.
    #[inline(always)]
    fn split(&mut self, d: usize, place: usize, one: bool) {
        self.room(d + 1);
        self.write_split(place, one);
        let j = self.levels[d].state.free[place] as usize;
        let (a, b) = self.levels.split_at_mut(d + 1);
        b[0].lp.copy(&a[d].lp);
        a[d].share *= 0.5;
        b[0].share = a[d].share;
        a[d].other = Some((place, j, !one));
        let mut child = std::mem::take(&mut self.levels[d + 1].state);
        self.enter(&self.levels[d].state, &mut child, place, one);
        self.levels[d + 1].state = child;
        self.pin(d + 1, j, one);
    }

    /// Number of nodes of the whole tree after Knuth, "Estimating the efficiency of backtrack programs" (1975):
    /// random paths, where every node stands for all nodes of its depth. Few long paths carry most of the
    /// weight, so the estimate tends to be low. Leaves the prover at the start.
    #[inline(always)]
    fn sample(&mut self, paths: usize, rng: &mut Rng, clock: &Clock) -> f64 {
        let kept = self.proof.len();
        let mut total = 0.0;
        for k in 0..self.sections.len() {
            let mut sum = 0.0;
            let mut taken = 0;
            while taken < paths && !(clock.over() && taken > 0) {
                taken += 1;
                self.section = k;
                self.open_section();
                let mut weight = 1.0;
                loop {
                    sum += weight;
                    if !matches!(self.expand(0), Outcome::Split) {
                        break;
                    }
                    weight *= 2.0;
                    let other = self.levels[0].other.take();
                    match other {
                        Some((place, _, one)) if rng.below(2) == 0 => self.leave(0, place, one),
                        _ => self.levels.swap(0, 1),
                    }
                }
                self.proof.truncate(kept);
            }
            total += sum / taken as f64;
        }
        self.section = 0;
        self.depth = None;
        self.nodes = 0;
        total
    }

    pub fn estimate(&mut self, paths: usize, rng: &mut Rng, clock: &Clock) -> f64 {
        self.sample(paths, rng, clock)
    }

    fn open_section(&mut self) {
        let (to, count, _) = self.sections[self.section];
        if self.section + 1 < self.sections.len() {
            put(&mut self.proof, 2);
            put(&mut self.proof, 0);
            put(&mut self.proof, signed(to as i64));
        }
        self.room(0);
        self.levels[0].lp = self.relaxation(count);
        self.levels[0].share = 1.0 / self.sections.len() as f64;
        self.levels[0].state = State {
            free: (0..self.data.n() as u32).filter(|&j| !self.heavy[j as usize]).collect(),
            left: self.data.capacity.clone(),
            rest: count as i64,
            prices: vec![0; self.data.m + 1],
            ..State::default()
        };
        self.depth = Some(0);
    }

    #[inline(always)]
    fn work(&mut self, clock: &Clock) -> Verdict {
        let mut turns = 0u32;
        while self.section < self.sections.len() {
            turns += 1;
            if turns % 64 == 0 && clock.over() {
                return Verdict::Paused;
            }
            if self.proof.len() > self.most_bytes {
                return Verdict::Lost;
            }
            let Some(d) = self.depth else {
                self.open_section();
                continue;
            };
            match self.expand(d) {
                Outcome::Split => self.depth = Some(d + 1),
                Outcome::Better(x) => return Verdict::Better(x),
                Outcome::Lost => return Verdict::Lost,
                Outcome::Closed => {
                    self.done += self.levels[d].share;
                    let mut d = d;
                    loop {
                        if d == 0 {
                            self.depth = None;
                            self.section += 1;
                            break;
                        }
                        d -= 1;
                        if let Some((place, _, one)) = self.levels[d].other.take() {
                            self.leave(d, place, one);
                            self.depth = Some(d);
                            break;
                        }
                    }
                }
            }
        }
        Verdict::Closed
    }

    #[cfg(target_arch = "x86_64")]
    #[target_feature(enable = "avx512f,avx512dq,avx512vl,avx2,fma")]
    fn work512(&mut self, clock: &Clock) -> Verdict {
        self.work(clock)
    }

    #[cfg(target_arch = "x86_64")]
    #[target_feature(enable = "avx2,fma")]
    fn work2(&mut self, clock: &Clock) -> Verdict {
        self.work(clock)
    }

    /// Goes on until the proof is complete or the clock is over.
    pub fn run(&mut self, clock: &Clock) -> Verdict {
        #[cfg(target_arch = "x86_64")]
        {
            use std::arch::is_x86_feature_detected as has;
            if has!("avx512f") && has!("avx512dq") && has!("avx512vl") && has!("avx2") && has!("fma") {
                // SAFETY: the features were detected just now.
                return unsafe { self.work512(clock) };
            }
            if has!("avx2") && has!("fma") {
                // SAFETY: as above.
                return unsafe { self.work2(clock) };
            }
        }
        self.work(clock)
    }

    pub fn bytes(&self) -> usize {
        self.proof.len()
    }

    /// Evidence for the checker, valid after `Closed`. No plan costs less than `1 - target`.
    pub fn certificate(&self) -> Value {
        let form: Vec<Value> = (0..self.data.n()).filter(|&j| self.counted[j]).map(|j| json!([j, 1])).collect();
        json!({
            "scale": self.scale, "target": 1 - self.scale * self.target, "forms": [form],
            "proof": super::super::base64(&self.proof),
        })
    }
}
