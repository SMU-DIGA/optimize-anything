//! QPLIB text format (Furini et al. 2019) and evaluation of a model.
//!
//! The file states `1/2 x'Qx + c'x + q0`. An entry `i j v` adds `v/2*x_i*x_j` once,
//! on and off the diagonal: `Q` is not mirrored. Only this reading reproduces the
//! published objective values. Every stored value here is the coefficient of its
//! monomial. The objective is always minimised, `sign` is -1 for a model that
//! maximises.
use crate::util::Clock;

pub const INF: f64 = f64::INFINITY;

#[derive(Clone, Debug, Default)]
pub struct Model {
    pub n: usize,
    pub m: usize,
    pub sign: f64,
    pub constant: f64,
    pub c: Vec<f64>,
    /// Coefficients of the squares in the objective.
    pub qd: Vec<f64>,
    /// Off-diagonal objective terms, stored from both sides.
    pub q: Csr,
    pub rows: Csr,
    pub cols: Csr,
    /// Products of the quadratic rows, grouped by row.
    pub quad_start: Vec<usize>,
    pub quad: Vec<Product>,
    /// Positions in `quad` that contain a variable, grouped by variable.
    pub uses: Vec<u32>,
    pub uses_start: Vec<usize>,
    pub lo: Vec<f64>,
    pub hi: Vec<f64>,
    pub lb: Vec<f64>,
    pub ub: Vec<f64>,
    pub integer: Vec<bool>,
    /// The problem type of the file promises a convex continuous relaxation.
    pub convex: bool,
}

#[derive(Clone, Copy, Debug)]
pub struct Product {
    pub row: u32,
    pub i: u32,
    pub j: u32,
    pub v: f64,
}

#[derive(Clone, Debug, Default)]
pub struct Csr {
    pub start: Vec<usize>,
    pub index: Vec<u32>,
    pub value: Vec<f64>,
}

impl Csr {
    /// Counting sort of `(row, column, value)`. Input order is kept within a row.
    pub fn new(n: usize, items: impl Iterator<Item = (u32, u32, f64)> + Clone) -> Self {
        let mut start = vec![0usize; n + 1];
        for (i, _, _) in items.clone() {
            start[i as usize + 1] += 1;
        }
        for i in 0..n {
            start[i + 1] += start[i];
        }
        let mut next = start.clone();
        let mut index = vec![0u32; start[n]];
        let mut value = vec![0.0; start[n]];
        for (i, j, v) in items {
            let p = next[i as usize];
            index[p] = j;
            value[p] = v;
            next[i as usize] += 1;
        }
        Self { start, index, value }
    }
    pub fn row(&self, i: usize) -> impl Iterator<Item = (usize, f64)> + '_ {
        let r = self.start[i]..self.start[i + 1];
        self.index[r.clone()].iter().zip(&self.value[r]).map(|(&j, &v)| (j as usize, v))
    }
    pub fn len(&self, i: usize) -> usize {
        self.start[i + 1] - self.start[i]
    }
}

struct Tokens<'a> {
    data: &'a [u8],
    at: usize,
}

impl<'a> Tokens<'a> {
    fn next(&mut self) -> Result<&'a [u8], String> {
        let d = self.data;
        loop {
            while self.at < d.len() && d[self.at].is_ascii_whitespace() {
                self.at += 1;
            }
            if self.at < d.len() && matches!(d[self.at], b'#' | b'!' | b'%') {
                while self.at < d.len() && d[self.at] != b'\n' {
                    self.at += 1;
                }
                continue;
            }
            break;
        }
        let begin = self.at;
        while self.at < d.len() && !d[self.at].is_ascii_whitespace() && d[self.at] != b'#' {
            self.at += 1;
        }
        if begin == self.at {
            return Err("Unexpected end of the QPLIB file".into());
        }
        Ok(&d[begin..self.at])
    }
    fn count(&mut self) -> Result<usize, String> {
        let t = self.next()?;
        let mut v = 0usize;
        for &b in t {
            if !b.is_ascii_digit() || v > 1 << 40 {
                return Err(self.wrong("count", t));
            }
            v = v * 10 + usize::from(b - b'0');
        }
        Ok(v)
    }
    /// One-based index below or equal to `n`, returned zero-based.
    fn index(&mut self, n: usize) -> Result<usize, String> {
        match self.count()? {
            v if v >= 1 && v <= n => Ok(v - 1),
            v => Err(format!("Index {v} outside 1..{n}")),
        }
    }
    fn number(&mut self) -> Result<f64, String> {
        let t = self.next()?;
        // Fortran writes D for the exponent.
        let text = std::str::from_utf8(t).unwrap_or("");
        text.parse::<f64>()
            .or_else(|_| text.replace(['D', 'd'], "e").parse::<f64>())
            .ok()
            .filter(|v| !v.is_nan())
            .ok_or_else(|| self.wrong("number", t))
    }
    fn wrong(&self, what: &str, t: &[u8]) -> String {
        format!("Invalid {what} {:?} at byte {}", String::from_utf8_lossy(&t[..t.len().min(40)]), self.at)
    }
    /// A default value followed by its exceptions.
    fn section(&mut self, n: usize) -> Result<Vec<f64>, String> {
        let mut v = vec![self.number()?; n];
        for _ in 0..self.count()? {
            let i = self.index(n)?;
            v[i] = self.number()?;
        }
        Ok(v)
    }
}

impl Model {
    pub fn parse(data: &[u8], clock: &Clock) -> Result<Self, String> {
        // The name may be anything, so the whole first line is skipped.
        let first = data.iter().position(|&b| b == b'\n').ok_or("Empty QPLIB file")?;
        let mut t = Tokens { data, at: first };
        let code = t.next()?.to_ascii_uppercase();
        if code.len() != 3
            || !b"LDCQ".contains(&code[0])
            || !b"CBMIG".contains(&code[1])
            || !b"NBLDCQ".contains(&code[2])
        {
            return Err("Unknown QPLIB problem type".into());
        }
        let sign = match t.next()?.to_ascii_lowercase().as_slice() {
            b"minimize" | b"minimise" | b"min" => 1.0,
            b"maximize" | b"maximise" | b"max" => -1.0,
            _ => return Err("Unknown objective sense".into()),
        };
        let n = t.count()?;
        let m = if b"NB".contains(&code[2]) { 0 } else { t.count()? };
        if n == 0 || n > data.len() || m > data.len() {
            return Err("Implausible model size".into());
        }
        let late = |k: usize| if k % 65_536 == 0 && clock.over() { Err("Time limit reached while reading the input") } else { Ok(()) };
        let mut qd = vec![0.0; n];
        let mut off = Vec::new();
        if code[0] != b'L' {
            for k in 0..t.count()? {
                late(k)?;
                let (i, j, v) = (t.index(n)?, t.index(n)?, sign * t.number()?);
                if i == j {
                    qd[i] += v / 2.0;
                } else {
                    off.push((i as u32, j as u32, v / 2.0));
                }
            }
        }
        let c = t.section(n)?.into_iter().map(|v| sign * v).collect();
        let constant = sign * t.number()?;
        let mut quad = Vec::new();
        let mut linear = Vec::new();
        if m > 0 {
            if b"DCQ".contains(&code[2]) {
                for k in 0..t.count()? {
                    late(k)?;
                    let (r, i, j, v) = (t.index(m)?, t.index(n)?, t.index(n)?, t.number()?);
                    quad.push(Product { row: r as u32, i: i as u32, j: j as u32, v: v / 2.0 });
                }
                quad.sort_by_key(|p| p.row);
            }
            for k in 0..t.count()? {
                late(k)?;
                linear.push((t.index(m)? as u32, t.index(n)? as u32, t.number()?));
            }
        }
        let infinity = t.number()?.abs();
        let open = |v: &mut f64| {
            if v.abs() >= infinity {
                *v = INF.copysign(*v);
            }
        };
        let (mut lo, mut hi) = (Vec::new(), Vec::new());
        if m > 0 {
            lo = t.section(m)?;
            hi = t.section(m)?;
        }
        let (mut lb, mut ub) = (vec![0.0; n], vec![1.0; n]);
        if code[1] != b'B' {
            lb = t.section(n)?;
            ub = t.section(n)?;
        }
        [&mut lo, &mut hi, &mut lb, &mut ub].into_iter().flatten().for_each(open);
        let mut integer = vec![code[1] != b'C'; n];
        if b"MG".contains(&code[1]) {
            for (j, v) in t.section(n)?.into_iter().enumerate() {
                integer[j] = v != 0.0;
                if v == 2.0 {
                    lb[j] = lb[j].max(0.0);
                    ub[j] = ub[j].min(1.0);
                }
            }
        }
        for j in (0..n).filter(|&j| integer[j]) {
            lb[j] = lb[j].ceil();
            ub[j] = ub[j].floor();
        }
        let mut p = Self::build(n, m, sign, constant, c, qd, &off, &linear, quad, [lo, hi, lb, ub], integer);
        p.convex = code[0] != b'Q' && code[2] != b'Q';
        Ok(p)
    }

    #[allow(clippy::too_many_arguments)]
    pub fn build(
        n: usize, m: usize, sign: f64, constant: f64, c: Vec<f64>, qd: Vec<f64>, off: &[(u32, u32, f64)],
        linear: &[(u32, u32, f64)], quad: Vec<Product>, [lo, hi, lb, ub]: [Vec<f64>; 4], integer: Vec<bool>,
    ) -> Self {
        let q = Csr::new(n, off.iter().copied().chain(off.iter().map(|&(i, j, v)| (j, i, v))));
        let rows = Csr::new(m, linear.iter().copied());
        let cols = Csr::new(n, linear.iter().map(|&(r, j, v)| (j, r, v)));
        let mut quad_start = vec![0usize; m + 1];
        for p in &quad {
            quad_start[p.row as usize + 1] += 1;
        }
        for r in 0..m {
            quad_start[r + 1] += quad_start[r];
        }
        let both = quad.iter().enumerate().flat_map(|(e, p)| {
            std::iter::once((p.i, e as u32, 0.0)).chain((p.i != p.j).then_some((p.j, e as u32, 0.0)))
        });
        let uses = Csr::new(n, both);
        Self {
            n, m, sign, constant, c, qd, q, rows, cols, quad_start, quad, uses: uses.index, uses_start: uses.start,
            lo, hi, lb, ub, integer, convex: false,
        }
    }

    /// Objective to minimise, with the constant.
    pub fn value(&self, x: &[f64]) -> f64 {
        let mut total = self.constant;
        for i in 0..self.n {
            if x[i] != 0.0 {
                let cross: f64 = self.q.row(i).map(|(j, v)| v * x[j]).sum();
                total += x[i] * (self.c[i] + self.qd[i] * x[i] + 0.5 * cross);
            }
        }
        total
    }
    pub fn products(&self, r: usize) -> &[Product] {
        &self.quad[self.quad_start[r]..self.quad_start[r + 1]]
    }
    pub fn activity(&self, r: usize, x: &[f64]) -> f64 {
        self.rows.row(r).map(|(j, v)| v * x[j]).sum::<f64>()
            + self.products(r).iter().map(|p| p.v * x[p.i as usize] * x[p.j as usize]).sum::<f64>()
    }
    /// Violation of a row relative to `max(1, |side|)`, the measure of the checker.
    pub fn excess(&self, r: usize, a: f64) -> f64 {
        let low = if self.lo[r] > -INF { (self.lo[r] - a) / self.lo[r].abs().max(1.0) } else { 0.0 };
        let high = if self.hi[r] < INF { (a - self.hi[r]) / self.hi[r].abs().max(1.0) } else { 0.0 };
        low.max(high).max(0.0)
    }
    /// The activity, with twice the working precision where large terms cancel. That
    /// would otherwise hide a violation that the exact checker sees.
    fn sharp(&self, r: usize, x: &[f64]) -> f64 {
        let linear = self.rows.row(r).map(|(j, v)| (v * x[j]).abs()).fold(0.0, f64::max);
        let top = self.products(r).iter().map(|p| (p.v * x[p.i as usize] * x[p.j as usize]).abs()).fold(linear, f64::max);
        if top < 1e6 || top.is_nan() {
            return self.activity(r, x);
        }
        let (mut sum, mut rest) = (0.0f64, 0.0f64);
        let mut add = |v: f64, x: f64, y: f64| {
            let xy = x * y;
            let low = x.mul_add(y, -xy);
            let t = v * xy;
            let error = v.mul_add(xy, -t) + v * low;
            let s = sum + t;
            let b = s - sum;
            rest += (sum - (s - b)) + (t - b) + error;
            sum = s;
        };
        self.rows.row(r).for_each(|(j, v)| add(v, x[j], 1.0));
        self.products(r).iter().for_each(|p| add(p.v, x[p.i as usize], x[p.j as usize]));
        sum + rest
    }
    /// Largest relative row violation. Bounds and integrality are not looked at.
    pub fn violation(&self, x: &[f64]) -> f64 {
        (0..self.m).map(|r| self.excess(r, self.sharp(r, x))).fold(0.0, |a, v| if v >= a { v } else if v.is_nan() { INF } else { a })
    }
    pub fn pure_binary(&self) -> bool {
        (0..self.n).all(|j| self.integer[j] && self.lb[j] >= 0.0 && self.ub[j] <= 1.0)
    }
    pub fn continuous_part(&self) -> bool {
        self.integer.contains(&false)
    }
    /// Clamps to the bounds and rounds the integers. Free of NaN afterwards.
    pub fn snap(&self, x: &mut [f64]) {
        for j in 0..self.n {
            let v = if x[j].is_finite() { x[j] } else { 0.0 };
            let v = if self.integer[j] { v.round() } else { v };
            x[j] = v.max(self.lb[j]).min(self.ub[j]);
        }
    }
}
