//! Dense dual simplex for `min c'x, Ax {<=,=} b` with finite boxes, for at most a few hundred rows.
//!
//! The slack basis is dual feasible once every boxed column sits at the side its
//! reduced cost asks for, so no first phase is needed and a branch keeps the
//! basis usable. Rows are chosen by dual steepest edge, the ratio test flips
//! bounds (Maros 2003). The basis inverse is explicit. Basic values follow each step
//! and are computed anew from time to time and before every verdict.
use crate::util::Clock;

const TOL: f64 = 1e-7;
const PIVOT: f64 = 1e-8;

#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Status {
    Optimal,
    Infeasible,
    /// The dual objective passed the cutoff.
    Cut,
    Stopped,
}

#[derive(Clone, Copy, PartialEq)]
enum At {
    Lower,
    Upper,
    Basic,
}

#[derive(Clone)]
pub struct Lp {
    m: usize,
    n: usize,
    /// Structural columns followed by the slacks.
    columns: std::rc::Rc<Vec<Vec<(usize, f64)>>>,
    cost: std::rc::Rc<Vec<f64>>,
    rhs: std::rc::Rc<Vec<f64>>,
    lower: Vec<f64>,
    upper: Vec<f64>,
    at: Vec<At>,
    basis: Vec<usize>,
    inverse: Vec<f64>,
    basic: Vec<f64>,
    reduced: Vec<f64>,
    pub value: f64,
    pivots: usize,
    /// Row, direction, slope and last ratio of the step that found no feasible point.
    ray: (usize, f64, f64, f64),
}

impl Lp {
    /// Columns hold `(row, value)`. Every box must be finite.
    pub fn new(mut columns: Vec<Vec<(usize, f64)>>, mut cost: Vec<f64>, upper: Vec<f64>, rhs: Vec<f64>, equal: &[bool]) -> Self {
        let (m, n) = (rhs.len(), columns.len());
        columns.extend((0..m).map(|i| vec![(i, 1.0)]));
        cost.resize(n + m, 0.0);
        let mut hi = upper;
        hi.extend(equal.iter().map(|&e| if e { 0.0 } else { f64::INFINITY }));
        let at = (0..n + m)
            .map(|j| if j >= n { At::Basic } else if cost[j] < 0.0 { At::Upper } else { At::Lower })
            .collect();
        let mut inverse = vec![0.0; m * m];
        for i in 0..m {
            inverse[i * m + i] = 1.0;
        }
        Self {
            m,
            n,
            reduced: cost.clone(),
            columns: std::rc::Rc::new(columns),
            cost: std::rc::Rc::new(cost),
            rhs: std::rc::Rc::new(rhs),
            lower: vec![0.0; n + m],
            upper: hi,
            at,
            basis: (n..n + m).collect(),
            inverse,
            basic: vec![0.0; m],
            value: f64::NEG_INFINITY,
            pivots: 0,
            ray: (0, 1.0, 1.0, 0.0),
        }
    }

    /// Adds rows `sum a x <= b` whose slacks start in the basis.
    pub fn add(&mut self, rows: &[(Vec<(usize, f64)>, f64)]) {
        let (old, m) = (self.m, self.m + rows.len());
        let columns = std::rc::Rc::make_mut(&mut self.columns);
        let mut inverse = vec![0.0; m * m];
        for r in 0..old {
            inverse[r * m..r * m + old].copy_from_slice(&self.inverse[r * old..(r + 1) * old]);
        }
        for (k, (row, _)) in rows.iter().enumerate() {
            let r = old + k;
            inverse[r * m + r] = 1.0;
            for (p, &j) in self.basis[..old].iter().enumerate() {
                // Rows are short, so a search is good enough.
                if let Some(&(_, a)) = row.iter().find(|e| e.0 == j) {
                    for i in 0..old {
                        inverse[r * m + i] -= a * self.inverse[p * old + i];
                    }
                }
            }
            for &(j, a) in row {
                columns[j].push((r, a));
            }
            columns.push(vec![(r, 1.0)]);
            self.basis.push(self.n + r);
            self.at.push(At::Basic);
            self.lower.push(0.0);
            self.upper.push(f64::INFINITY);
            self.reduced.push(0.0);
            self.basic.push(0.0);
        }
        std::rc::Rc::make_mut(&mut self.cost).resize(self.n + m, 0.0);
        std::rc::Rc::make_mut(&mut self.rhs).extend(rows.iter().map(|r| r.1));
        self.inverse = inverse;
        self.m = m;
    }

    pub fn fix(&mut self, j: usize, v: f64) {
        (self.lower[j], self.upper[j]) = (v, v);
    }

    pub fn range(&self, j: usize) -> (f64, f64) {
        (self.lower[j], self.upper[j])
    }

    fn side(&self, j: usize) -> f64 {
        if self.at[j] == At::Upper { self.upper[j] } else { self.lower[j] }
    }

    /// Structural values of the last solve.
    pub fn x(&self) -> Vec<f64> {
        let mut x: Vec<f64> = (0..self.n).map(|j| self.side(j)).collect();
        for (r, &j) in self.basis.iter().enumerate() {
            if j < self.n {
                x[j] = self.basic[r];
            }
        }
        x
    }

    /// Price per row. `<=` rows have prices of at most zero.
    pub fn prices(&self) -> Vec<f64> {
        self.reduced[self.n..].iter().map(|d| -d).collect()
    }

    /// Prices whose bound reaches `goal`, after `solve` found the rows infeasible.
    pub fn closing(&self, goal: f64) -> Vec<f64> {
        let (r, sign, slope, last) = self.ray;
        let t = sign * last.max((goal - self.value) / slope);
        let row = &self.inverse[r * self.m..(r + 1) * self.m];
        self.prices().iter().zip(row).map(|(y, a)| y + t * a).collect()
    }

    pub fn reduced(&self, j: usize) -> f64 {
        if self.at[j] == At::Basic { 0.0 } else { self.reduced[j] }
    }

    fn refresh(&mut self) {
        let m = self.m;
        let mut left = self.rhs.to_vec();
        let mut value = 0.0;
        for j in 0..self.n + m {
            if self.at[j] != At::Basic {
                let x = self.side(j);
                if x != 0.0 {
                    value += self.cost[j] * x;
                    for &(i, a) in &self.columns[j] {
                        left[i] -= a * x;
                    }
                }
            }
        }
        for r in 0..m {
            let row = &self.inverse[r * m..(r + 1) * m];
            self.basic[r] = row.iter().zip(&left).map(|(a, b)| a * b).sum();
            value += self.cost[self.basis[r]] * self.basic[r];
        }
        self.value = value;
    }

    /// Inverts the basis again. False if it is singular to working accuracy.
    fn invert(&mut self) -> bool {
        let m = self.m;
        let mut b = vec![0.0; m * m];
        for (r, &j) in self.basis.iter().enumerate() {
            for &(i, a) in &self.columns[j] {
                b[i * m + r] = a;
            }
        }
        let mut inv = vec![0.0; m * m];
        for i in 0..m {
            inv[i * m + i] = 1.0;
        }
        for c in 0..m {
            let p = (c..m).max_by(|&p, &q| b[p * m + c].abs().total_cmp(&b[q * m + c].abs())).unwrap_or(c);
            let pivot = b[p * m + c];
            if pivot.abs() < 1e-11 {
                return false;
            }
            if p != c {
                for k in 0..m {
                    b.swap(p * m + k, c * m + k);
                    inv.swap(p * m + k, c * m + k);
                }
            }
            for k in 0..m {
                b[c * m + k] /= pivot;
                inv[c * m + k] /= pivot;
            }
            for r in 0..m {
                let f = b[r * m + c];
                if r != c && f != 0.0 {
                    let (from, to) = pair(&mut b, c, r, m);
                    axpy(to, from, -f);
                    let (from, to) = pair(&mut inv, c, r, m);
                    axpy(to, from, -f);
                }
            }
        }
        self.inverse = inv;
        let mut y = vec![0.0; m];
        for (r, &j) in self.basis.iter().enumerate() {
            axpy(&mut y, &self.inverse[r * m..(r + 1) * m], self.cost[j]);
        }
        for j in 0..self.n + m {
            let d = self.cost[j] - self.columns[j].iter().map(|&(i, a)| a * y[i]).sum::<f64>();
            self.reduced[j] = if self.at[j] == At::Basic { 0.0 } else { d };
            self.settle(j);
        }
        true
    }

    /// Puts a nonbasic boxed column on the side its reduced cost asks for.
    fn settle(&mut self, j: usize) {
        if self.at[j] != At::Basic && self.upper[j].is_finite() {
            if self.reduced[j] > 0.0 {
                self.at[j] = At::Lower;
            } else if self.reduced[j] < 0.0 {
                self.at[j] = At::Upper;
            }
        }
    }

    pub fn solve(&mut self, cutoff: f64, limit: usize, clock: &Clock) -> Status {
        let (m, total) = (self.m, self.n + self.m);
        let mut alpha = vec![0.0; total];
        let mut order: Vec<(f64, usize)> = Vec::new();
        self.refresh();
        let mut fresh = true;
        let mut norm: Vec<f64> = (0..m).map(|r| square(&self.inverse[r * m..(r + 1) * m])).collect();
        // Settled columns never enter. Slacks stay for the prices.
        let live: Vec<usize> = (0..total).filter(|&j| j >= self.n || self.lower[j] < self.upper[j]).collect();
        let mut column = vec![0.0; m];
        let mut moved = vec![0.0; m];
        for step in 0..limit {
            if self.value >= cutoff {
                if fresh {
                    return Status::Cut;
                }
                self.refresh();
                fresh = true;
                if self.value >= cutoff {
                    return Status::Cut;
                }
            }
            if step % 16 == 15 && clock.over() {
                return Status::Stopped;
            }
            let mut leave = None;
            let mut best = 0.0;
            for r in 0..m {
                let (j, v) = (self.basis[r], self.basic[r]);
                let away = (self.lower[j] - v).max(v - self.upper[j]);
                if away > TOL * (1.0 + v.abs()) {
                    let score = away * away / norm[r];
                    if score > best {
                        (best, leave) = (score, Some(r));
                    }
                }
            }
            let Some(r) = leave else {
                if fresh {
                    return Status::Optimal;
                }
                self.refresh();
                fresh = true;
                continue;
            };
            let out = self.basis[r];
            let above = self.basic[r] > self.upper[out];
            let sign = if above { 1.0 } else { -1.0 };
            let mut slope = if above { self.basic[r] - self.upper[out] } else { self.lower[out] - self.basic[r] };
            order.clear();
            {
                let row = &self.inverse[r * m..(r + 1) * m];
                for &j in &live {
                    if self.at[j] == At::Basic {
                        continue;
                    }
                    let a = sign * self.columns[j].iter().map(|&(i, a)| a * row[i]).sum::<f64>();
                    alpha[j] = a;
                    if self.lower[j] < self.upper[j]
                        && ((self.at[j] == At::Lower && a > PIVOT) || (self.at[j] == At::Upper && a < -PIVOT))
                    {
                        order.push(((self.reduced[j] / a).max(0.0), j));
                    }
                }
            }
            order.sort_unstable_by(|p, q| p.0.total_cmp(&q.0).then(p.1.cmp(&q.1)));
            let mut enter = None;
            let mut flips = 0;
            let (mut gain, mut reached) = (0.0, 0.0);
            for (k, &(ratio, j)) in order.iter().enumerate() {
                gain += slope * (ratio - reached);
                reached = ratio;
                slope -= alpha[j].abs() * (self.upper[j] - self.lower[j]);
                // An exact fit still enters, or the row would look infeasible.
                if slope <= TOL {
                    enter = Some(k);
                    break;
                }
                flips = k + 1;
            }
            let Some(k) = enter else {
                if !fresh {
                    self.refresh();
                    fresh = true;
                    continue;
                }
                self.ray = (r, sign, slope, order.last().map_or(0.0, |e| e.0));
                return Status::Infeasible;
            };
            // Among nearly equal ratios the largest pivot is the safest.
            let mut pick = k;
            for q in k + 1..order.len() {
                if order[q].0 > order[k].0 + 1e-12 {
                    break;
                }
                if alpha[order[q].1].abs() > alpha[order[pick].1].abs() {
                    pick = q;
                }
            }
            moved.fill(0.0);
            for &(_, j) in &order[..flips] {
                let by = if self.at[j] == At::Lower { self.upper[j] - self.lower[j] } else { self.lower[j] - self.upper[j] };
                self.at[j] = if self.at[j] == At::Lower { At::Upper } else { At::Lower };
                for &(i, a) in &self.columns[j] {
                    moved[i] += a * by;
                }
            }
            for (i, &d) in moved.iter().enumerate().filter(|e| *e.1 != 0.0) {
                for p in 0..m {
                    self.basic[p] -= d * self.inverse[p * m + i];
                }
            }
            let (ratio, q) = order[pick];
            for &j in &live {
                if self.at[j] != At::Basic {
                    self.reduced[j] -= ratio * alpha[j];
                }
            }
            for (p, c) in column.iter_mut().enumerate() {
                let row = &self.inverse[p * m..(p + 1) * m];
                *c = self.columns[q].iter().map(|&(i, a)| a * row[i]).sum();
            }
            let pivot = column[r];
            let goal = if above { self.upper[out] } else { self.lower[out] };
            let stride = (self.basic[r] - goal) / pivot;
            for (v, c) in self.basic.iter_mut().zip(&column) {
                *v -= stride * c;
            }
            self.basic[r] = self.side(q) + stride;
            self.value += gain;
            for v in &mut self.inverse[r * m..(r + 1) * m] {
                *v /= pivot;
            }
            norm[r] /= pivot * pivot;
            for (p, &f) in column.iter().enumerate() {
                if p != r && f != 0.0 {
                    let (from, to) = pair(&mut self.inverse, r, p, m);
                    axpy(to, from, -f);
                    norm[p] = square(to);
                }
            }
            self.basis[r] = q;
            self.at[q] = At::Basic;
            self.reduced[q] = 0.0;
            self.at[out] = if above { At::Upper } else { At::Lower };
            self.reduced[out] = -sign * ratio;
            self.pivots += 1;
            fresh = false;
            if self.pivots % 128 == 0 || pivot.abs() < 1e-6 {
                if !self.invert() {
                    return Status::Stopped;
                }
                for (r, v) in norm.iter_mut().enumerate() {
                    *v = square(&self.inverse[r * m..(r + 1) * m]);
                }
            }
            if self.pivots % 32 == 0 || pivot.abs() < 1e-6 {
                self.refresh();
                fresh = true;
            }
        }
        self.refresh();
        Status::Stopped
    }
}

fn square(row: &[f64]) -> f64 {
    let mut sum = [0.0; 8];
    let parts = row.chunks_exact(8);
    let rest: f64 = parts.remainder().iter().map(|a| a * a).sum();
    for part in parts {
        for (s, a) in sum.iter_mut().zip(part) {
            *s += a * a;
        }
    }
    rest + sum.iter().sum::<f64>()
}

fn axpy(to: &mut [f64], from: &[f64], f: f64) {
    for (a, b) in to.iter_mut().zip(from) {
        *a += f * b;
    }
}

/// Rows `from` and `to` of a square matrix, `from != to`.
fn pair(a: &mut [f64], from: usize, to: usize, m: usize) -> (&[f64], &mut [f64]) {
    if from < to {
        let (x, y) = a.split_at_mut(to * m);
        (&x[from * m..(from + 1) * m], &mut y[..m])
    } else {
        let (x, y) = a.split_at_mut(from * m);
        (&y[..m], &mut x[to * m..(to + 1) * m])
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::util::Rng;

    /// The bound of the prices meets the primal value of a feasible point exactly at the optimum.
    #[test]
    fn primal_meets_dual() {
        let mut rng = Rng::new(5);
        for round in 0..60 {
            let (m, n) = (1 + rng.below(6), 3 + rng.below(20));
            let equal: Vec<bool> = (0..m).map(|_| rng.below(4) == 0).collect();
            let columns: Vec<Vec<(usize, f64)>> =
                (0..n).map(|_| (0..m).map(|i| (i, rng.below(9) as f64)).collect()).collect();
            let cost: Vec<f64> = (0..n).map(|_| rng.below(21) as f64 - 14.0).collect();
            // The right side comes from an inner point, so the problem is feasible.
            let rhs: Vec<f64> = (0..m).map(|i| columns.iter().map(|c| 0.4 * c[i].1).sum()).collect();
            let mut lp = Lp::new(columns.clone(), cost.clone(), vec![1.0; n], rhs.clone(), &equal);
            assert_eq!(lp.solve(f64::INFINITY, 10_000, &Clock::new(9.0)), Status::Optimal, "round {round}");
            let (x, y) = (lp.x(), lp.prices());
            for i in 0..m {
                let left: f64 = columns.iter().zip(&x).map(|(c, v)| c[i].1 * v).sum();
                assert!(left < rhs[i] + 1e-5 && (!equal[i] || left > rhs[i] - 1e-5));
                assert!(equal[i] || y[i] <= 1e-9);
            }
            assert!(x.iter().all(|v| (-1e-6..1.0 + 1e-6).contains(v)));
            let primal: f64 = cost.iter().zip(&x).map(|(c, v)| c * v).sum();
            let dual = (0..n).map(|j| (cost[j] - columns[j].iter().map(|&(i, a)| a * y[i]).sum::<f64>()).min(0.0)).sum::<f64>()
                + y.iter().zip(&rhs).map(|(a, b)| a * b).sum::<f64>();
            assert!((primal - dual).abs() < 1e-5 && (primal - lp.value).abs() < 1e-5, "{primal} {dual} {}", lp.value);
        }
    }
}
