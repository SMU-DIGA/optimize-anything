//! CMA-ES with the default parameters and the active update of Hansen, "The CMA evolution
//! strategy: a tutorial" (2016), and the BIPOP restarts of Hansen, "Benchmarking a BI-population
//! CMA-ES on the BBOB-2009 function testbed" (2009).
//!
//! Simplified: points outside the box are moved onto it, and their rank carries a penalty for the
//! distance in units of the step size. The budget decides, so the stopping rules are few.
use super::linalg::{dot, eigen};
use super::{lq, Eval, HIGH, LOW};
use crate::util::Rng;

pub(crate) struct Cma {
    pub n: usize,
    pub lambda: usize,
    weights: Vec<f64>,
    mueff: f64,
    pub mean: Vec<f64>,
    pub sigma: f64,
    c: Vec<f64>,
    /// Eigenvectors as columns and square roots of the eigenvalues of `c`.
    pub b: Vec<f64>,
    pub d: Vec<f64>,
    ps: Vec<f64>,
    pc: Vec<f64>,
    generation: usize,
    decomposed: usize,
}

/// A sampled point with its place in the box.
#[derive(Clone)]
pub(crate) struct Point {
    pub x: Vec<f64>,
    pub inside: Vec<f64>,
    /// Squared distance to the box in units of the standard deviations.
    pub outside: f64,
}

impl Cma {
    pub fn new(mean: Vec<f64>, sigma: f64, lambda: usize) -> Self {
        let n = mean.len();
        let lambda = lambda.max(4);
        let raw: Vec<f64> = (0..lambda).map(|i| ((lambda as f64 + 1.0) / 2.0).ln() - ((i + 1) as f64).ln()).collect();
        let (up, down): (Vec<f64>, Vec<f64>) = raw.iter().partition(|&&w| w > 0.0);
        let effective = |w: &[f64]| w.iter().sum::<f64>().powi(2) / w.iter().map(|x| x * x).sum::<f64>().max(1e-300);
        let mueff = effective(&up);
        let nf = n as f64;
        let c1 = 2.0 / ((nf + 1.3).powi(2) + mueff);
        let cmu = Self::rate(nf, mueff, c1);
        // Total weight of the bad half, limited so that the matrix stays positive definite.
        let bad = (1.0 + c1 / cmu.max(1e-300)).min(1.0 + 2.0 * effective(&down) / (mueff + 2.0))
            .min((1.0 - c1 - cmu) / (nf * cmu.max(1e-300)));
        let (plus, minus) = (up.iter().sum::<f64>(), -down.iter().sum::<f64>());
        let weights = raw.iter().map(|&w| if w > 0.0 { w / plus } else { w * bad / minus }).collect();
        let mut unit = vec![0.0; n * n];
        (0..n).for_each(|i| unit[i * n + i] = 1.0);
        Self {
            n, lambda, weights, mueff, mean, sigma, c: unit.clone(), b: unit, d: vec![1.0; n], ps: vec![0.0; n],
            pc: vec![0.0; n], generation: 0, decomposed: 0,
        }
    }

    fn rate(n: f64, mueff: f64, c1: f64) -> f64 {
        (2.0 * (0.25 + mueff - 2.0 + 1.0 / mueff) / ((n + 2.0).powi(2) + mueff)).min(1.0 - c1)
    }

    pub fn point(&self, x: Vec<f64>) -> Point {
        let inside: Vec<f64> = x.iter().map(|v| v.clamp(LOW, HIGH)).collect();
        let outside = (0..self.n).map(|i| {
            let deviation = self.sigma * self.c[i * self.n + i].max(1e-300).sqrt();
            ((x[i] - inside[i]) / deviation).powi(2)
        }).sum();
        Point { x, inside, outside }
    }

    pub fn ask(&self, rng: &mut Rng) -> Point {
        let z: Vec<f64> = self.d.iter().map(|d| d * rng.normal()).collect();
        let x = (0..self.n).map(|i| self.mean[i] + self.sigma * dot(&self.b[i * self.n..][..self.n], &z)).collect();
        self.point(x)
    }

    /// Coordinates in which the search distribution is standard normal.
    pub fn whiten(&self, x: &[f64]) -> Vec<f64> {
        let n = self.n;
        let mut z = vec![0.0; n];
        for i in 0..n {
            let y = (x[i] - self.mean[i]) / self.sigma;
            z.iter_mut().zip(&self.b[i * n..][..n]).for_each(|(z, b)| *z += b * y);
        }
        z.iter_mut().zip(&self.d).for_each(|(z, d)| *z /= d);
        z
    }

    pub fn tell(&mut self, points: &[Point], values: &[f64]) {
        let (n, nf) = (self.n, self.n as f64);
        let mut rank: Vec<usize> = (0..points.len()).collect();
        rank.sort_by(|&i, &j| values[i].total_cmp(&values[j]));
        let quartile = |q: usize| values[rank[(rank.len() - 1) * q / 4]];
        let spread = (quartile(3) - quartile(1)).max(quartile(2).abs() * 1e-12).max(1e-300);
        let cost: Vec<f64> = values.iter().zip(points).map(|(v, p)| v + spread * p.outside / nf).collect();
        rank.sort_by(|&i, &j| cost[i].total_cmp(&cost[j]).then(i.cmp(&j)));
        let mueff = self.mueff;
        let cs = (mueff + 2.0) / (nf + mueff + 5.0);
        let ds = 1.0 + 2.0 * (((mueff - 1.0) / (nf + 1.0)).sqrt() - 1.0).max(0.0) + cs;
        let cc = (4.0 + mueff / nf) / (nf + 4.0 + 2.0 * mueff / nf);
        let c1 = 2.0 / ((nf + 1.3).powi(2) + mueff);
        let cmu = Self::rate(nf, mueff, c1);
        let expected = nf.sqrt() * (1.0 - 1.0 / (4.0 * nf) + 1.0 / (21.0 * nf * nf));
        let steps: Vec<Vec<f64>> = rank.iter()
            .map(|&i| points[i].x.iter().zip(&self.mean).map(|(x, m)| (x - m) / self.sigma).collect()).collect();
        let mut y = vec![0.0; n];
        for (s, &w) in steps.iter().zip(&self.weights).filter(|s| *s.1 > 0.0) {
            y.iter_mut().zip(s).for_each(|(y, s)| *y += w * s);
        }
        let root = |v: &[f64], b: &[f64], d: &[f64]| {
            let mut z = vec![0.0; n];
            for i in 0..n {
                z.iter_mut().zip(&b[i * n..][..n]).for_each(|(z, b)| *z += b * v[i]);
            }
            z.iter_mut().zip(d).for_each(|(z, d)| *z /= d);
            z
        };
        let z = root(&y, &self.b, &self.d);
        for i in 0..n {
            self.mean[i] += self.sigma * y[i];
            let step = dot(&self.b[i * n..][..n], &z);
            self.ps[i] = (1.0 - cs) * self.ps[i] + (cs * (2.0 - cs) * mueff).sqrt() * step;
        }
        self.generation += 1;
        let length = dot(&self.ps, &self.ps).sqrt();
        let calm = length / (1.0 - (1.0 - cs).powi(2 * self.generation.min(1 << 20) as i32)).sqrt()
            < (1.4 + 2.0 / (nf + 1.0)) * expected;
        let h = f64::from(u8::from(calm));
        for i in 0..n {
            self.pc[i] = (1.0 - cc) * self.pc[i] + h * (cc * (2.0 - cc) * mueff).sqrt() * y[i];
        }
        let total: f64 = self.weights.iter().sum();
        let keep = 1.0 + c1 * (1.0 - h) * cc * (2.0 - cc) - c1 - cmu * total;
        self.c.iter_mut().for_each(|c| *c *= keep);
        let add = |c: &mut [f64], v: &[f64], w: f64| {
            for i in 0..n {
                let f = w * v[i];
                c[i * n..][..n].iter_mut().zip(v).for_each(|(c, x)| *c += f * x);
            }
        };
        add(&mut self.c, &self.pc, c1);
        for (s, &w) in steps.iter().zip(&self.weights) {
            let w = if w >= 0.0 { w } else {
                let z = root(s, &self.b, &self.d);
                w * nf / dot(&z, &z).max(1e-300)
            };
            add(&mut self.c, s, cmu * w);
        }
        self.sigma *= ((cs / ds) * (length / expected - 1.0)).min(1.0).exp();
        if (self.generation - self.decomposed) as f64 > 1.0 / ((c1 + cmu) * nf * 10.0) {
            self.decomposed = self.generation;
            let (values, vectors) = eigen(self.c.clone(), n);
            let top = values.iter().copied().fold(0.0, f64::max);
            self.b = vectors;
            self.d = values.iter().map(|v| v.max(top * 1e-15).max(1e-300).sqrt()).collect();
        }
    }

    /// The distribution cannot make progress in double precision any more, or has blown up.
    pub fn degenerate(&self) -> bool {
        let (low, high) = self.d.iter().fold((f64::INFINITY, 0f64), |(a, b), &d| (a.min(d), b.max(d)));
        let size = self.sigma * high;
        !(size.is_finite() && size > 1e-11 && size < 1e4 && high < 1e7 * low)
            || self.mean.iter().any(|m| !m.is_finite())
    }
}

/// Best values of the last generations, to stop on a plateau.
pub(crate) struct History {
    best: Vec<f64>,
    span: usize,
}

impl History {
    pub fn new(n: usize, lambda: usize) -> Self {
        Self { best: Vec::new(), span: 10 + (30 * n).div_ceil(lambda) }
    }
    /// True when the last generations agree up to `1e-11` or the noise of double precision.
    pub fn flat(&mut self, values: &[f64]) -> bool {
        self.best.push(values.iter().copied().fold(f64::INFINITY, f64::min));
        let last = &self.best[self.best.len().saturating_sub(self.span)..];
        let range = |v: &[f64]| {
            v.iter().fold((f64::INFINITY, f64::NEG_INFINITY), |(a, b), &x| (a.min(x), b.max(x)))
        };
        let (a, b) = range(last);
        let (c, d) = range(values);
        last.len() == self.span && b.max(d) - a.min(c) <= 1e-11f64.max(1e-15 * a.abs())
    }
}

/// One run until it converges. False when the evaluations are over.
fn single(e: &mut Eval, rng: &mut Rng, mut s: Cma) -> bool {
    let mut history = History::new(s.n, s.lambda);
    loop {
        let mut points: Vec<Point> = (0..s.lambda).map(|_| s.ask(rng)).collect();
        let mut values = Vec::with_capacity(points.len());
        for p in &mut points {
            let Some(y) = e.call(&mut p.inside) else { return false };
            values.push(y);
        }
        s.tell(&points, &values);
        if history.flat(&values) || s.degenerate() {
            return !e.over();
        }
    }
}

/// Restarts with doubled populations next to restarts with small ones, equal shares of budget.
pub(crate) fn bipop(e: &mut Eval, rng: &mut Rng, model: bool) {
    let n = e.dimension;
    let base = 4 + (3.0 * (n as f64).ln()) as usize;
    let mut archive = model.then(lq::Archive::new);
    let random = |rng: &mut Rng| (0..n).map(|_| -4.0 + 8.0 * rng.unit()).collect::<Vec<f64>>();
    let (mut large, mut small, mut doubled) = (0, 0, 0);
    let mut go = match &mut archive {
        Some(a) => {
            // The middle of the box is worth one evaluation.
            let mean = if e.used == 0 { vec![0.0; n] } else { random(rng) };
            if e.used == 0 {
                let mut x = mean.clone();
                let Some(y) = e.call(&mut x) else { return };
                a.push((x, y));
            }
            lq::single(e, rng, Cma::new(mean, 2.0, base), a, 0)
        }
        None => {
            let s = Cma::new(random(rng), 2.0, base);
            single(e, rng, s)
        }
    };
    let mut run = |e: &mut Eval, rng: &mut Rng, s: Cma| match &mut archive {
        Some(a) => {
            let from = a.len();
            lq::single(e, rng, s, a, from)
        }
        None => single(e, rng, s),
    };
    while go {
        let before = e.used;
        let mean = random(rng);
        if small < large {
            let ratio = (1usize << doubled) as f64 / 2.0;
            let lambda = (base as f64 * ratio.max(1.0).powf(rng.unit().powi(2))) as usize;
            let sigma = 2.0 * 10f64.powf(-2.0 * rng.unit());
            go = run(e, rng, Cma::new(mean, sigma, lambda));
            small += e.used - before;
        } else {
            doubled = (doubled + 1).min(12);
            go = run(e, rng, Cma::new(mean, 2.0, base << doubled));
            large += e.used - before;
        }
        go &= e.used > before;
    }
}
