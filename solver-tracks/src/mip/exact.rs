//! Decimal arithmetic without rounding, and the repair of almost feasible points.
//!
//! Every input number is a short decimal and prints back from its `f64` as it was
//! written. A row is checked in those decimals, so "exact" here means the same as in
//! the checker. Overflow of the 128-bit mantissa counts as "not exact".
use super::problem::KEPT;
use super::simplex::Sparse;
use crate::mps::Model;
use serde_json::Value;
use std::collections::VecDeque;

const LIMIT: i128 = 1 << 53;

/// `m * 10^e`.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct Dec {
    m: i128,
    e: i32,
}

impl Dec {
    pub fn new(v: f64) -> Self {
        if v == v.trunc() && v.abs() < 1e15 {
            return Self { m: v as i128, e: 0 };
        }
        let text = format!("{v:e}");
        let (mantissa, exponent) = text.split_once('e').unwrap_or((&text, "0"));
        let places = mantissa.split_once('.').map_or(0, |p| p.1.len()) as i32;
        let digits: String = mantissa.chars().filter(|c| *c != '.').collect();
        Self { m: digits.parse().unwrap_or(0), e: exponent.parse::<i32>().unwrap_or(0) - places }.short()
    }
    fn short(mut self) -> Self {
        if self.m == 0 {
            return Self::default();
        }
        while self.e < 0 && self.m % 10 == 0 {
            self.m /= 10;
            self.e += 1;
        }
        self
    }
    fn lowered(self, e: i32) -> Option<i128> {
        self.m.checked_mul(10i128.checked_pow(u32::try_from(self.e - e).ok()?)?)
    }
    pub fn add(self, o: Self) -> Option<Self> {
        if self.m == 0 {
            return Some(o);
        }
        if o.m == 0 {
            return Some(self);
        }
        let e = self.e.min(o.e);
        Some(Self { m: self.lowered(e)?.checked_add(o.lowered(e)?)?, e })
    }
    pub fn neg(self) -> Self {
        Self { m: -self.m, e: self.e }
    }
    pub fn mul(self, o: Self) -> Option<Self> {
        Some(Self { m: self.m.checked_mul(o.m)?, e: self.e + o.e })
    }
    /// `self / o` if the quotient has few further digits.
    pub fn div(self, o: Self) -> Option<Self> {
        let (a, b) = (self.short(), o.short());
        let mut m = a.m;
        for k in 0..=18 {
            if b.m != 0 && m % b.m == 0 {
                return Some(Self { m: m / b.m, e: a.e - b.e - k }.short());
            }
            m = m.checked_mul(10)?;
        }
        None
    }
    pub fn sign(self) -> i32 {
        self.m.signum() as i32
    }
    pub fn float(self) -> f64 {
        if self.e == 0 {
            self.m as f64
        } else {
            format!("{}e{}", self.m, self.e).parse().unwrap_or(0.0)
        }
    }
    pub fn json(self) -> Value {
        let s = self.short();
        if s.e == 0 && s.m.abs() < LIMIT {
            return Value::from(s.m as i64);
        }
        if s.m.abs() < 1_000_000_000_000_000 {
            return Value::from(s.float());
        }
        Value::from(format!("{}e{}", s.m, s.e))
    }
}

/// A point with its largest row violation, zero when it is exactly feasible.
#[derive(Clone, Debug)]
pub struct Point {
    pub x: Vec<Dec>,
    pub objective: f64,
    pub violation: f64,
}

/// The original model with what the repeated checks need.
pub struct Exact<'a> {
    pub model: &'a Model,
    columns: Sparse,
    /// Rows whose coefficients are all whole. Small whole activities need no decimals.
    whole: Vec<bool>,
    continuous: bool,
}

impl<'a> Exact<'a> {
    pub fn new(model: &'a Model) -> Self {
        let n = model.cost.len();
        let mut lists = vec![Vec::new(); n];
        for (i, row) in model.rows.iter().enumerate() {
            for &(j, a) in row {
                if !model.integer[j] {
                    lists[j].push((i, a));
                }
            }
        }
        Self {
            model,
            columns: Sparse::from_lists(lists.iter()),
            whole: model.rows.iter().map(|r| r.iter().all(|e| e.1 == e.1.trunc() && e.1.abs() < 1e9)).collect(),
            continuous: model.integer.iter().any(|i| !i),
        }
    }

    fn activity(&self, i: usize, x: &[Dec], skip: usize) -> Option<Dec> {
        let mut sum = Dec::default();
        for &(j, a) in &self.model.rows[i] {
            if j != skip && x[j].m != 0 {
                sum = sum.add(Dec::new(a).mul(x[j])?)?;
            }
        }
        Some(sum)
    }

    /// Signed distance of row `i` to its sides, zero inside. `None` without exact arithmetic.
    fn miss(&self, i: usize, x: &[Dec], values: &[f64]) -> Option<f64> {
        let (lo, hi) = (self.model.row_lower[i], self.model.row_upper[i]);
        if self.whole[i] {
            let (mut sum, mut size, mut whole) = (0.0, 0.0, true);
            for &(j, a) in &self.model.rows[i] {
                sum += a * values[j];
                size += (a * values[j]).abs();
                whole &= x[j].e == 0;
            }
            if whole && size < LIMIT as f64 {
                return Some(if sum < lo { sum - lo } else if sum > hi { sum - hi } else { 0.0 });
            }
        }
        let sum = self.activity(i, x, usize::MAX)?;
        for side in [lo, hi] {
            if side.is_finite() {
                let away = sum.add(Dec::new(side).neg())?;
                if (away.sign() < 0 && side == lo) || (away.sign() > 0 && side == hi) {
                    return Some(away.float());
                }
            }
        }
        Some(0.0)
    }

    /// Nine decimals if they are as good as twelve, which hides the noise of the simplex method.
    fn round(v: f64) -> Dec {
        let size = v.abs().max(1.0).log10().ceil() as i32;
        let cut = |digits: i32, most: i32| {
            let places = (digits - size).clamp(0, most) as usize;
            format!("{v:.places$}").parse().unwrap_or(v)
        };
        let short: f64 = cut(12, 9);
        Dec::new(if (short - v).abs() <= 2e-12 * v.abs().max(1.0) { short } else { cut(15, 12) })
    }

    /// Rounds a nearly feasible point and moves continuous variables so that tight
    /// rows hold exactly where a triangular order of pivots exists. Returns `None`
    /// when a bound fails or a row stays outside the tolerance of the checker.
    pub fn repair(&self, point: &[f64]) -> Option<Point> {
        let m = self.model;
        let n = m.cost.len();
        let mut values: Vec<f64> = (0..n)
            .map(|j| {
                let v = point[j].clamp(m.lower[j], m.upper[j]);
                if m.integer[j] {
                    v.round()
                } else {
                    [m.lower[j], m.upper[j]].into_iter().find(|b| (b - v).abs() < 1e-8).unwrap_or(v)
                }
            })
            .collect();
        let mut x: Vec<Dec> = (0..n)
            .map(|j| {
                let v = Self::round(values[j]);
                // Whole values stay, and rounding must not step over a bound.
                if m.integer[j] || v.float() < m.lower[j] || v.float() > m.upper[j] {
                    Dec::new(values[j])
                } else {
                    v
                }
            })
            .collect();
        if !self.continuous {
            return self.judge(x, values);
        }
        for j in 0..n {
            values[j] = x[j].float();
        }
        let plain = (x.clone(), values.clone());
        self.pivot_rows(&mut x, &mut values);
        self.nudge(&mut x, &mut values);
        // The repair may close one row and open another.
        match self.judge(x, values) {
            Some(p) if p.violation <= KEPT => Some(p),
            other => match (other, self.judge(plain.0, plain.1)) {
                (Some(a), Some(b)) => Some(if b.violation < a.violation { b } else { a }),
                (a, b) => a.or(b),
            },
        }
    }

    /// The point if it is within its bounds and the row tolerance of the checker.
    fn judge(&self, x: Vec<Dec>, values: Vec<f64>) -> Option<Point> {
        let m = self.model;
        let n = m.cost.len();
        let mut worst = 0.0f64;
        for j in 0..n {
            if values[j] < m.lower[j] || values[j] > m.upper[j] || !values[j].is_finite() {
                return None;
            }
        }
        for i in 0..m.rows.len() {
            let miss = match self.miss(i, &x, &values) {
                Some(v) => v.abs(),
                None => {
                    let sum: f64 = m.rows[i].iter().map(|e| e.1 * values[e.0]).sum();
                    (m.row_lower[i] - sum).max(sum - m.row_upper[i]).max(1e-15)
                }
            };
            if miss > 0.0 {
                let side = if m.row_lower[i].is_finite() { m.row_lower[i] } else { m.row_upper[i] };
                let other = if m.row_upper[i].is_finite() { m.row_upper[i] } else { side };
                let size = m.sizes.get(i).copied().unwrap_or(f64::INFINITY);
                if miss > 0.99e-6 * side.abs().min(other.abs()).min(size).max(1.0) {
                    return None;
                }
                worst = worst.max(miss);
            }
        }
        Some(Point { objective: m.objective(&values), x, violation: worst })
    }

    /// Closes tiny violations by one continuous column whose other rows stay satisfied.
    fn nudge(&self, x: &mut [Dec], values: &mut [f64]) {
        let m = self.model;
        for (i, row) in m.rows.iter().enumerate() {
            let Some(miss) = self.miss(i, x, values).filter(|v| *v != 0.0 && v.abs() < 1e-4) else { continue };
            let equal = m.row_lower[i] == m.row_upper[i];
            let side = if miss < 0.0 { m.row_lower[i] } else { m.row_upper[i] };
            for &(j, a) in row.iter().filter(|e| !m.integer[e.0]) {
                let old = (x[j], values[j]);
                let new = if equal {
                    self.activity(i, x, j).and_then(|s| Dec::new(side).add(s.neg())).and_then(|r| r.div(Dec::new(a)))
                } else {
                    let step = -miss / a;
                    Some(Self::round(values[j] + step * 1.01 + step.signum() * 2e-9))
                };
                let Some(new) = new.filter(|v| v.short().m.abs() < 10i128.pow(22)) else { continue };
                let v = new.float();
                if v < m.lower[j] || v > m.upper[j] {
                    continue;
                }
                let before = self.columns.at(j).filter(|e| self.miss(e.0, x, values) != Some(0.0)).count();
                (x[j], values[j]) = (new, v);
                let after = self.columns.at(j).filter(|e| self.miss(e.0, x, values) != Some(0.0)).count();
                if after < before {
                    break;
                }
                (x[j], values[j]) = old;
            }
        }
    }

    fn pivot_rows(&self, x: &mut [Dec], values: &mut [f64]) {
        let m = self.model;
        let mut active: Vec<bool> = vec![false; m.rows.len()];
        let mut target = vec![0.0; m.rows.len()];
        for (i, row) in m.rows.iter().enumerate() {
            if row.iter().all(|e| m.integer[e.0]) {
                continue;
            }
            let sum: f64 = row.iter().map(|e| e.1 * values[e.0]).sum();
            let near = |side: f64| side.is_finite() && (side - sum).abs() <= 1e-7 * side.abs().max(1.0);
            let (lo, hi) = (m.row_lower[i], m.row_upper[i]);
            if lo == hi || near(lo) || near(hi) {
                active[i] = true;
                target[i] = if lo == hi || near(lo) { lo } else { hi };
            }
        }
        let inside = |j: usize, v: f64| v > m.lower[j] + 1e-6 && v < m.upper[j] - 1e-6;
        let nice = |a: f64| Dec::new(1.0).div(Dec::new(a)).is_some();
        let mut count: Vec<usize> = (0..m.cost.len())
            .map(|j| if m.integer[j] || !inside(j, values[j]) { 0 } else { self.columns.at(j).filter(|e| active[e.0]).count() })
            .collect();
        let mut open = active.clone();
        // A row with one movable column determines it, which may leave another row with one.
        let mut left: Vec<usize> = m.rows.iter().map(|r| r.iter().filter(|e| count[e.0] > 0).count()).collect();
        // Rows with a single continuous column come before those that the others leave behind.
        let mut queue: VecDeque<usize> = (0..m.rows.len()).filter(|&i| active[i] && left[i] == 1).collect();
        while let Some(i) = queue.pop_front() {
            let Some(j) = m.rows[i].iter().map(|e| e.0).find(|&j| count[j] > 0 && open[i]) else { continue };
            self.place(i, j, target[i], x, values);
            open[i] = false;
            count[j] = 0;
            for (r, _) in self.columns.at(j) {
                left[r] -= 1;
                if left[r] == 1 && open[r] {
                    queue.push_back(r);
                }
            }
        }
        for i in (0..m.rows.len()).filter(|&i| active[i] && !open[i]) {
            for e in &m.rows[i] {
                count[e.0] = count[e.0].saturating_sub(1);
            }
        }
        let mut order: Vec<(usize, usize)> = Vec::new();
        // Nice pivots first, so that quotients stay short.
        let mut queues = [Vec::new(), Vec::new()];
        let single = |j: usize, open: &[bool]| self.columns.at(j).find(|e| open[e.0]);
        for j in 0..m.cost.len() {
            if count[j] == 1 {
                if let Some((_, a)) = single(j, &open) {
                    queues[usize::from(!nice(a))].push(j);
                }
            }
        }
        let mut waiting: Vec<usize> = (0..m.rows.len()).filter(|&i| active[i]).collect();
        // Inequalities are given up first when no singleton is left. Redundant equalities hold anyway.
        waiting.sort_by_key(|&i| (m.row_lower[i] != m.row_upper[i], std::cmp::Reverse(m.rows[i].len())));
        loop {
            let (row, pivot) = if let Some(j) = queues[0].pop().or_else(|| queues[1].pop()) {
                match single(j, &open) {
                    Some((i, _)) if count[j] == 1 => (i, Some(j)),
                    _ => continue,
                }
            } else {
                match waiting.pop() {
                    Some(i) if open[i] => (i, None),
                    Some(_) => continue,
                    None => break,
                }
            };
            open[row] = false;
            if let Some(j) = pivot {
                order.push((row, j));
            }
            for &(k, _) in &m.rows[row] {
                if count[k] > 0 {
                    count[k] -= 1;
                    if count[k] == 1 {
                        if let Some((_, a)) = single(k, &open) {
                            queues[usize::from(!nice(a))].push(k);
                        }
                    }
                }
            }
        }
        for &(i, j) in order.iter().rev() {
            self.place(i, j, target[i], x, values);
        }
    }

    /// Gives column `j` the value that puts row `i` exactly on its target, if it is close and within bounds.
    fn place(&self, i: usize, j: usize, target: f64, x: &mut [Dec], values: &mut [f64]) {
        let m = self.model;
        let Some(a) = m.rows[i].iter().find(|e| e.0 == j).map(|e| e.1) else { return };
        let Some(rest) = self.activity(i, x, j).and_then(|s| Dec::new(target).add(s.neg())) else { return };
        let value = rest.div(Dec::new(a)).filter(|v| v.short().m.abs() < 10i128.pow(22)).unwrap_or_else(|| {
            // No short quotient. An inequality can round to its inner side.
            let v = rest.float() / a;
            let step = 1e-10 * v.abs().max(1.0);
            let inner = if m.row_lower[i] == m.row_upper[i] {
                0.0
            } else if (target == m.row_lower[i]) == (a > 0.0) {
                step
            } else {
                -step
            };
            Dec::new(format!("{:.13}", v + inner).parse().unwrap_or(v))
        });
        let v = value.float();
        if v >= m.lower[j] && v <= m.upper[j] && (v - values[j]).abs() <= 1e-6 + 1e-9 * v.abs() {
            x[j] = value;
            values[j] = v;
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn decimals() {
        for v in [0.1, -2.5e-7, 123456.789, 1e20, 3.0, 0.3] {
            assert_eq!(Dec::new(v).float(), v);
        }
        let third = Dec::new(0.1).mul(Dec::new(3.0)).unwrap();
        assert_eq!(third.add(Dec::new(0.3).neg()).unwrap().sign(), 0);
        assert_eq!(Dec::new(1.0).div(Dec::new(0.8)).unwrap().float(), 1.25);
        assert!(Dec::new(1.0).div(Dec::new(3.0)).is_none());
    }

    /// The flow stays below its capacity by 0.0044. The row of the capacity has no lower side, which is not near to anything.
    #[test]
    fn a_right_flow_is_not_moved_to_its_capacity() {
        let text = "NAME\nROWS\n N C\n L CAP\n E A\n E B\nCOLUMNS\n x C 1 CAP 1\n x A 1\n u A -1 B 1\n w A -1\n M1 'MARKER' 'INTORG'\n y C 5 CAP -25343396.36\n M2 'MARKER' 'INTEND'\nRHS\n R A 731280 B 24612116.3556\nBOUNDS\n UP B y 1\n UP B w 0\nENDATA\n";
        let m = crate::mps::parse(text.as_bytes()).unwrap();
        let p = Exact::new(&m).repair(&[25343396.3556, 24612116.3556, 0.0, 1.0]).unwrap();
        assert!(p.violation == 0.0 && p.x[0].float() == 25343396.3556, "{p:?}");
    }

    #[test]
    fn a_noisy_flow_becomes_exact() {
        let text = "NAME\nROWS\n N C\n E A\n E B\n E D\nCOLUMNS\n x C 1 A 1\n x B -1\n y A 1 D -1\n z B 1 D 1\nRHS\n R A 3.7\n R B -1.2\n R D -1.2\nENDATA\n";
        // x + y = 3.7, z - x = -1.2, z - y = -1.2 has the single solution x = y = 1.85.
        let m = crate::mps::parse(text.as_bytes()).unwrap();
        let e = Exact::new(&m);
        let p = e.repair(&[1.85 + 1e-10, 1.85, 0.65]).unwrap();
        assert_eq!(p.violation, 0.0, "{p:?}");
        assert!(e.repair(&[1.9, 1.85, 0.65]).is_none());
    }
}
