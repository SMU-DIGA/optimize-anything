//! Sparse storage, presolve, equilibration and error measures shared by the methods.
use crate::mps::Model;

/// Compressed columns, or rows of the transpose.
#[derive(Clone, Default)]
pub struct Sparse {
    pub ptr: Vec<usize>,
    pub idx: Vec<u32>,
    pub val: Vec<f64>,
}

impl Sparse {
    /// Duplicates are summed and the inner index ascends.
    pub fn new(outer: usize, inner: usize, entries: &[(usize, usize, f64)]) -> Self {
        let mut first = vec![0usize; inner + 1];
        for e in entries {
            first[e.1 + 1] += 1;
        }
        for i in 0..inner {
            first[i + 1] += first[i];
        }
        let mut by_inner = vec![0u32; entries.len()];
        for (k, e) in entries.iter().enumerate() {
            by_inner[first[e.1]] = k as u32;
            first[e.1] += 1;
        }
        let mut ptr = vec![0usize; outer + 1];
        for e in entries {
            ptr[e.0 + 1] += 1;
        }
        for i in 0..outer {
            ptr[i + 1] += ptr[i];
        }
        let mut at = ptr.clone();
        let mut out = Self { ptr: vec![0], idx: Vec::new(), val: Vec::new() };
        let (mut idx, mut val) = (vec![0u32; entries.len()], vec![0.0; entries.len()]);
        for &k in &by_inner {
            let e = entries[k as usize];
            (idx[at[e.0]], val[at[e.0]]) = (e.1 as u32, e.2);
            at[e.0] += 1;
        }
        for j in 0..outer {
            let start = out.idx.len();
            for k in ptr[j]..ptr[j + 1] {
                if out.idx.len() > start && out.idx[out.idx.len() - 1] == idx[k] {
                    *out.val.last_mut().unwrap() += val[k];
                } else {
                    out.idx.push(idx[k]);
                    out.val.push(val[k]);
                }
            }
            out.ptr.push(out.idx.len());
        }
        out
    }
    pub fn len(&self) -> usize {
        self.ptr.len() - 1
    }
    pub fn of(&self, j: usize) -> impl Iterator<Item = (usize, f64)> + '_ {
        let r = self.ptr[j]..self.ptr[j + 1];
        self.idx[r.clone()].iter().map(|&i| i as usize).zip(self.val[r].iter().copied())
    }
    pub fn dot(&self, j: usize, x: &[f64]) -> f64 {
        self.of(j).map(|(i, v)| v * x[i]).sum()
    }
    /// One inner product per outer index.
    pub fn dots(&self, x: &[f64], out: &mut [f64]) {
        for (j, o) in out.iter_mut().enumerate() {
            *o = self.dot(j, x);
        }
    }
    pub fn turned(&self, inner: usize) -> Self {
        let mut ptr = vec![0usize; inner + 1];
        for &i in &self.idx {
            ptr[i as usize + 1] += 1;
        }
        for i in 0..inner {
            ptr[i + 1] += ptr[i];
        }
        let mut at = ptr.clone();
        let (mut idx, mut val) = (vec![0u32; self.idx.len()], vec![0.0; self.idx.len()]);
        for j in 0..self.len() {
            for (i, v) in self.of(j) {
                (idx[at[i]], val[at[i]]) = (j as u32, v);
                at[i] += 1;
            }
        }
        Self { ptr, idx, val }
    }
}

/// Minimise `1/2 x'Qx + c'x` with `l <= x <= u` and `bl <= Ax <= bu`.
#[derive(Clone, Default)]
pub struct Qp {
    pub n: usize,
    pub m: usize,
    pub q: Sparse,
    /// A by columns and by rows.
    pub a: Sparse,
    pub at: Sparse,
    pub c: Vec<f64>,
    pub offset: f64,
    pub l: Vec<f64>,
    pub u: Vec<f64>,
    pub bl: Vec<f64>,
    pub bu: Vec<f64>,
}

impl Qp {
    pub fn objective(&self, x: &[f64]) -> f64 {
        let mut total = self.offset;
        for j in 0..self.n {
            total += x[j] * (self.c[j] + 0.5 * self.q.dot(j, x));
        }
        total
    }
    /// `Qx + c - A'y`
    pub fn reduced(&self, x: &[f64], y: &[f64]) -> Vec<f64> {
        (0..self.n).map(|j| self.c[j] + self.q.dot(j, x) - self.a.dot(j, y)).collect()
    }
}

pub struct Point {
    pub x: Vec<f64>,
    pub y: Vec<f64>,
}

/// Errors of a primal and dual pair in the units of the original data.
#[derive(Clone, Copy, Debug)]
pub struct Errors {
    /// Largest row violation over `max(1, |side|)`, as the checker measures it,
    /// and largest bound violation.
    pub primal: f64,
    /// Largest reduced cost without a finite bound to carry it, over `1 + max |c|`.
    pub dual: f64,
    pub gap: f64,
    pub objective: f64,
}

impl Errors {
    pub fn merit(&self) -> f64 {
        let e = self.primal.max(self.dual).max(self.gap);
        if e.is_nan() {
            f64::INFINITY
        } else {
            e
        }
    }
}

/// What a method returns for the scaled problem.
#[derive(Default)]
pub struct Run {
    /// Pair for the exact lower bound, if another one than `point` suits it better.
    pub witness: Option<Point>,
    pub point: Option<(Point, Errors)>,
    pub iterations: usize,
    pub factors: usize,
    pub finished: bool,
    /// Time and objective whenever the best point changed.
    pub trace: Vec<(f64, f64)>,
    pub nnz: usize,
    pub flops: f64,
}

/// The equilibrated problem. `x = cols * scaled x`, `y = rows * scaled y / cost`.
pub struct Scaled {
    pub p: Qp,
    pub cols: Vec<f64>,
    pub rows: Vec<f64>,
    pub cost: f64,
    /// `1 + max |c|` and the unscaled row sides.
    norm: f64,
    sides: Vec<(f64, f64)>,
}

fn unit(v: f64) -> f64 {
    if v > 0.0 {
        1.0 / v.sqrt()
    } else {
        1.0
    }
}

impl Scaled {
    /// Ruiz equilibration (2001) of `[Q A'; A 0]` in the maximum norm. Factors
    /// are powers of two, so scaling the data adds no rounding error.
    /// `balance` adds the step sizes of Pock and Chambolle (2011) for first-order methods.
    pub fn new(mut p: Qp, rounds: usize, balance: bool) -> Self {
        let (mut cols, mut rows) = (vec![1.0; p.n], vec![1.0; p.m]);
        let norm = 1.0 + p.c.iter().fold(0.0f64, |a, v| a.max(v.abs()));
        let sides = p.bl.iter().copied().zip(p.bu.iter().copied()).collect();
        for _ in 0..rounds {
            let (mut cn, mut rn) = (vec![0.0f64; p.n], vec![0.0f64; p.m]);
            for j in 0..p.n {
                for (i, v) in p.a.of(j) {
                    let v = (v * cols[j] * rows[i]).abs();
                    cn[j] = cn[j].max(v);
                    rn[i] = rn[i].max(v);
                }
                for (i, v) in p.q.of(j) {
                    cn[j] = cn[j].max((v * cols[j] * cols[i]).abs());
                }
            }
            for (s, v) in cols.iter_mut().zip(&cn).chain(rows.iter_mut().zip(&rn)) {
                *s *= unit(*v);
            }
        }
        if balance {
            let (mut cn, mut rn) = (vec![0.0f64; p.n], vec![0.0f64; p.m]);
            for j in 0..p.n {
                for (i, v) in p.a.of(j) {
                    let v = (v * cols[j] * rows[i]).abs();
                    cn[j] += v;
                    rn[i] += v;
                }
                cn[j] += p.q.of(j).map(|(i, v)| (v * cols[j] * cols[i]).abs()).sum::<f64>();
            }
            for (s, v) in cols.iter_mut().zip(&cn).chain(rows.iter_mut().zip(&rn)) {
                *s *= unit(*v);
            }
        }
        for s in cols.iter_mut().chain(&mut rows) {
            *s = s.clamp(1e-12, 1e12).log2().round().exp2();
        }
        for j in 0..p.n {
            for k in p.a.ptr[j]..p.a.ptr[j + 1] {
                p.a.val[k] *= cols[j] * rows[p.a.idx[k] as usize];
            }
            for k in p.q.ptr[j]..p.q.ptr[j + 1] {
                p.q.val[k] *= cols[j] * cols[p.q.idx[k] as usize];
            }
            p.c[j] *= cols[j];
            p.l[j] /= cols[j];
            p.u[j] /= cols[j];
        }
        for i in 0..p.m {
            for k in p.at.ptr[i]..p.at.ptr[i + 1] {
                p.at.val[k] *= rows[i] * cols[p.at.idx[k] as usize];
            }
            p.bl[i] *= rows[i];
            p.bu[i] *= rows[i];
        }
        let top = p.c.iter().chain(&p.q.val).fold(0.0f64, |a, v| a.max(v.abs()));
        let cost = if top > 0.0 { (1.0 / top).log2().round().exp2() } else { 1.0 };
        for v in p.c.iter_mut().chain(&mut p.q.val) {
            *v *= cost;
        }
        p.offset *= cost;
        Self { p, cols, rows, cost, norm, sides }
    }

    /// Errors of a scaled point, given `Ax` and the reduced cost `Qx + c - A'y`.
    pub fn errors(&self, x: &[f64], y: &[f64], ax: &[f64], r: &[f64], xqx: f64) -> Errors {
        let p = &self.p;
        let (mut primal, mut dual) = (0.0f64, 0.0f64);
        for i in 0..p.m {
            let v = ax[i] / self.rows[i];
            let (lo, hi) = self.sides[i];
            let below = if lo.is_finite() { (lo - v) / lo.abs().max(1.0) } else { 0.0 };
            let above = if hi.is_finite() { (v - hi) / hi.abs().max(1.0) } else { 0.0 };
            primal = primal.max(below).max(above);
            if v.is_nan() {
                primal = f64::INFINITY;
            }
        }
        // Dual objective of the pair with multipliers without a finite side cut off.
        let mut low = -0.5 * xqx;
        for i in 0..p.m {
            let side = if y[i] > 0.0 { p.bl[i] } else { p.bu[i] };
            if side.is_finite() {
                low += y[i] * side;
            } else {
                dual = dual.max(y[i].abs() * self.rows[i] / self.cost);
            }
        }
        let mut high = 0.5 * xqx;
        for j in 0..p.n {
            let out = (p.l[j] - x[j]).max(x[j] - p.u[j]);
            if out > 0.0 {
                primal = primal.max(out * self.cols[j]);
            }
            let side = if r[j] > 0.0 { p.l[j] } else { p.u[j] };
            high += p.c[j] * x[j];
            // A tiny price on a huge box end is an error of the price.
            if side.is_finite() && (side - x[j]).abs() * r[j].abs() <= 1e-3 * (1.0 + high.abs()) {
                low += r[j] * side;
            } else {
                low += r[j] * x[j];
                dual = dual.max(r[j].abs() / self.cols[j] / self.cost);
            }
        }
        let (low, high) = (low / self.cost, high / self.cost);
        Errors {
            primal,
            dual: dual / self.norm,
            gap: (high - low).abs() / (1.0 + high.abs().max(low.abs())),
            objective: high + p.offset / self.cost,
        }
    }

    pub fn measure(&self, x: &[f64], y: &[f64]) -> Errors {
        let p = &self.p;
        let mut ax = vec![0.0; p.m];
        p.at.dots(x, &mut ax);
        let r = p.reduced(x, y);
        let xqx = (0..p.n).map(|j| x[j] * p.q.dot(j, x)).sum();
        self.errors(x, y, &ax, &r, xqx)
    }

    /// Columns whose reduced cost meets an infinite bound or is within rounding
    /// error of doing so. Free columns are left out, no choice of prices helps them.
    pub fn exposed(&self, y: &[f64], r: &[f64]) -> usize {
        let p = &self.p;
        (0..p.n)
            .filter(|&j| {
                let (low, high) = (p.l[j].is_finite(), p.u[j].is_finite());
                let size = || r[j].abs() + 2.0 * p.a.of(j).map(|(i, v)| (v * y[i]).abs()).sum::<f64>();
                low != high && (if low { r[j] } else { -r[j] }) <= 1e-15 * size()
            })
            .count()
    }

    pub fn unscale(&self, s: &Point) -> Point {
        Point {
            x: s.x.iter().zip(&self.cols).map(|(v, s)| v * s).collect(),
            y: s.y.iter().zip(&self.rows).map(|(v, s)| v * s / self.cost).collect(),
        }
    }
}

const NONE: u32 = u32::MAX;

/// Removes free and empty rows, turns singleton rows into bounds and
/// substitutes fixed columns, until nothing changes. Row prices are recovered.
pub struct Presolve {
    pub p: Qp,
    full: Qp,
    /// Kept columns and rows in the original numbering.
    cols: Vec<u32>,
    rows: Vec<u32>,
    value: Vec<f64>,
    /// Singleton rows in the order of removal: row, column, coefficient.
    singles: Vec<(u32, u32, f64)>,
    /// Row that supplies the bound of a column.
    low: Vec<u32>,
    high: Vec<u32>,
}

/// Bounds of this size stand for infinity in common solvers.
const HUGE: f64 = 1e20;

impl Presolve {
    pub fn new(model: &Model) -> Result<Self, String> {
        let (n, m) = (model.cost.len(), model.rows.len());
        if n >= u32::MAX as usize / 4 || m >= u32::MAX as usize / 4 {
            return Err("Too many rows or columns".into());
        }
        let entries: Vec<(usize, usize, f64)> =
            model.rows.iter().enumerate().flat_map(|(i, r)| r.iter().map(move |&(j, v)| (j, i, v))).collect();
        let a = Sparse::new(n, m, &entries);
        let finite = |v: &f64| if v.abs() >= HUGE { f64::INFINITY.copysign(*v) } else { *v };
        let full = Qp {
            n,
            m,
            q: Sparse::new(n, n, &model.quadratic),
            at: a.turned(m),
            a,
            c: model.cost.clone(),
            offset: model.offset,
            l: model.lower.iter().map(finite).collect(),
            u: model.upper.iter().map(finite).collect(),
            bl: model.row_lower.iter().map(finite).collect(),
            bu: model.row_upper.iter().map(finite).collect(),
        };
        let (mut low, mut high) = (vec![NONE; n], vec![NONE; n]);
        let (mut l, mut u) = (full.l.clone(), full.u.clone());
        let mut value = vec![f64::NAN; n];
        let mut left: Vec<usize> = (0..m).map(|i| full.at.ptr[i + 1] - full.at.ptr[i]).collect();
        let mut shift = vec![0.0; m];
        let mut gone = vec![false; m];
        let mut singles = Vec::new();
        let mut queue: Vec<usize> = (0..m).rev().filter(|&i| left[i] <= 1).collect();
        for i in 0..m {
            gone[i] = full.bl[i] == f64::NEG_INFINITY && full.bu[i] == f64::INFINITY;
        }
        let mut fixed: Vec<usize> = (0..n).filter(|&j| l[j] == u[j]).collect();
        loop {
            if let Some(j) = fixed.pop() {
                if value[j].is_nan() {
                    value[j] = l[j];
                    for (i, v) in full.a.of(j) {
                        shift[i] += v * value[j];
                        left[i] -= 1;
                        if left[i] == 1 && !gone[i] {
                            queue.push(i);
                        }
                    }
                }
                continue;
            }
            let Some(i) = queue.pop() else { break };
            if gone[i] || left[i] == 0 {
                continue;
            }
            let Some((j, v)) = full.at.of(i).find(|&(j, _)| value[j].is_nan()) else { continue };
            if v.abs() < 1e-9 {
                continue;
            }
            let (mut a, mut b) = ((full.bl[i] - shift[i]) / v, (full.bu[i] - shift[i]) / v);
            if v < 0.0 {
                (a, b) = (b, a);
            }
            // Crossing sides beyond rounding stay in the problem.
            let slack = 1e-9 * (1.0 + a.abs().min(b.abs()));
            if a > u[j] + slack || b < l[j] - slack {
                continue;
            }
            gone[i] = true;
            singles.push((i as u32, j as u32, v));
            if a > l[j] {
                (l[j], low[j]) = (a.min(u[j]), i as u32);
            }
            if b < u[j] {
                (u[j], high[j]) = (b.max(l[j]), i as u32);
            }
            if l[j] == u[j] {
                fixed.push(j);
            }
        }
        for i in 0..m {
            gone[i] |= left[i] == 0;
        }
        let cols: Vec<u32> = (0..n as u32).filter(|&j| value[j as usize].is_nan()).collect();
        let rows: Vec<u32> = (0..m as u32).filter(|&i| !gone[i as usize]).collect();
        let (mut newc, mut newr) = (vec![NONE; n], vec![NONE; m]);
        for (k, &j) in cols.iter().enumerate() {
            newc[j as usize] = k as u32;
        }
        for (k, &i) in rows.iter().enumerate() {
            newr[i as usize] = k as u32;
        }
        let take = |s: &Sparse, outer: &[u32], inner: &[u32]| {
            let mut t = Sparse { ptr: vec![0], idx: Vec::new(), val: Vec::new() };
            for &j in outer {
                for (i, v) in s.of(j as usize) {
                    if inner[i] != NONE && v != 0.0 {
                        t.idx.push(inner[i]);
                        t.val.push(v);
                    }
                }
                t.ptr.push(t.idx.len());
            }
            t
        };
        let known: Vec<f64> = value.iter().map(|v| if v.is_nan() { 0.0 } else { *v }).collect();
        let pick = |v: &[f64], at: &[u32]| at.iter().map(|&j| v[j as usize]).collect::<Vec<f64>>();
        let a = take(&full.a, &cols, &newr);
        let p = Qp {
            n: cols.len(),
            m: rows.len(),
            q: take(&full.q, &cols, &newc),
            at: take(&full.at, &rows, &newc),
            a,
            c: cols.iter().map(|&j| full.c[j as usize] + full.q.dot(j as usize, &known)).collect(),
            offset: full.objective(&known),
            l: pick(&l, &cols),
            u: pick(&u, &cols),
            bl: rows.iter().map(|&i| full.bl[i as usize] - shift[i as usize]).collect(),
            bu: rows.iter().map(|&i| full.bu[i as usize] - shift[i as usize]).collect(),
        };
        Ok(Self { p, full, cols, rows, value, singles, low, high })
    }

    /// A point of the original problem, inside its column bounds.
    pub fn restore(&self, s: &Point) -> Point {
        let mut x = self.value.clone();
        for (&j, v) in self.cols.iter().zip(&s.x) {
            x[j as usize] = *v;
        }
        for (j, v) in x.iter_mut().enumerate() {
            let v0 = if v.is_finite() { *v } else { 0.0 };
            *v = v0.max(self.full.l[j]).min(self.full.u[j]) + 0.0;
        }
        let mut y = vec![0.0; self.full.m];
        for (&i, v) in self.rows.iter().zip(&s.y) {
            y[i as usize] = if v.is_finite() { *v } else { 0.0 };
        }
        for &(i, j, v) in self.singles.iter().rev() {
            let j = j as usize;
            if self.low[j] != i && self.high[j] != i {
                continue;
            }
            let r = self.full.c[j] + self.full.q.dot(j, &x) - self.full.a.dot(j, &y);
            if (r > 0.0 && self.low[j] == i) || (r < 0.0 && self.high[j] == i) {
                y[i as usize] = r / v;
            }
        }
        for i in 0..self.full.m {
            if (y[i] > 0.0 && self.full.bl[i].is_infinite()) || (y[i] < 0.0 && self.full.bu[i].is_infinite()) {
                y[i] = 0.0;
            }
        }
        Point { x, y }
    }

    pub fn original(&self) -> &Qp {
        &self.full
    }
}
