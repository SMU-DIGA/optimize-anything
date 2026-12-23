//! The regularised system `[Q + D, A'; A, -E]` with positive diagonals D and E.
use super::form::Qp;
use super::ldl::{Ldl, Stop};
use crate::util::Clock;

pub struct Kkt {
    pub ldl: Ldl,
    n: usize,
    diagonal: Vec<f64>,
    q: Vec<f64>,
}

impl Kkt {
    pub fn new(p: &Qp, cap: usize, clock: &Clock) -> Result<Self, Stop> {
        let (n, m) = (p.n, p.m);
        let mut ptr = vec![0usize];
        let (mut idx, mut val) = (Vec::new(), Vec::new());
        let mut q = vec![0.0; n];
        for j in 0..n {
            for (i, v) in p.q.of(j) {
                if i == j {
                    q[j] = v;
                } else {
                    idx.push(i as u32);
                    val.push(v);
                }
            }
            for (i, v) in p.a.of(j) {
                idx.push((n + i) as u32);
                val.push(v);
            }
            ptr.push(idx.len());
        }
        for i in 0..m {
            for (j, v) in p.at.of(i) {
                idx.push(j as u32);
                val.push(v);
            }
            ptr.push(idx.len());
        }
        let sign: Vec<f64> = (0..n + m).map(|i| if i < n { 1.0 } else { -1.0 }).collect();
        Ok(Self { ldl: Ldl::new(&ptr, &idx, &val, &sign, cap, clock)?, n, diagonal: vec![0.0; n + m], q })
    }

    /// Adds `reg.0` to Q + D and `reg.1` to E.
    pub fn factor(&mut self, d: &[f64], e: &[f64], reg: (f64, f64), clock: &Clock) -> Result<(), Stop> {
        for j in 0..self.n {
            self.diagonal[j] = self.q[j] + d[j] + reg.0;
        }
        for (o, e) in self.diagonal[self.n..].iter_mut().zip(e) {
            *o = -e - reg.1;
        }
        self.ldl.factor(&self.diagonal, reg, clock)
    }

    pub fn solve(&mut self, b: &mut [f64]) {
        self.ldl.solve(b)
    }

    /// Solves the system without regularisation: GMRES preconditioned by the
    /// regularised factor, so that the few directions which the proximal term
    /// holds back need no long refinement.
    pub fn refined(&mut self, p: &Qp, d: &[f64], e: &[f64], b: &[f64], rounds: usize) -> Vec<f64> {
        let size = b.len();
        let mut v = b.to_vec();
        self.solve(&mut v);
        let scale = b.iter().fold(0.0f64, |a, v| a.max(v.abs()));
        let mut r = vec![0.0; size];
        let error = residual(p, d, e, &v, b, &mut r);
        if error <= 1e-13 * scale || !error.is_finite() {
            return v;
        }
        let norm = |v: &[f64]| v.iter().map(|v| v * v).sum::<f64>().sqrt();
        let beta = norm(&r);
        let zero = vec![0.0; size];
        let mut basis = vec![r.iter().map(|v| v / beta).collect::<Vec<f64>>()];
        let mut images: Vec<Vec<f64>> = Vec::new();
        // Upper triangle after Givens rotations, one column per step.
        let mut h: Vec<Vec<f64>> = Vec::new();
        let (mut turns, mut g) = (Vec::<(f64, f64)>::new(), vec![beta]);
        for k in 0..rounds {
            let mut z = basis[k].clone();
            self.solve(&mut z);
            let mut w = vec![0.0; size];
            residual(p, d, e, &z, &zero, &mut w);
            for v in &mut w {
                *v = -*v;
            }
            let mut column = Vec::with_capacity(k + 1);
            for q in &basis {
                let t: f64 = q.iter().zip(&w).map(|(a, b)| a * b).sum();
                for (w, q) in w.iter_mut().zip(q) {
                    *w -= t * q;
                }
                column.push(t);
            }
            let rest = norm(&w);
            for (i, &(c, s)) in turns.iter().enumerate() {
                (column[i], column[i + 1]) = (c * column[i] + s * column[i + 1], c * column[i + 1] - s * column[i]);
            }
            let t = column[k].hypot(rest);
            if !(t > 0.0) || !t.is_finite() {
                break;
            }
            let (c, s) = (column[k] / t, rest / t);
            column[k] = t;
            turns.push((c, s));
            h.push(column);
            images.push(z);
            let last = g[k];
            g[k] = c * last;
            g.push(-s * last);
            if (s * last).abs() <= 1e-13 * scale || rest <= 1e-14 * t {
                break;
            }
            basis.push(w.iter().map(|v| v / rest).collect());
        }
        let steps = images.len();
        let mut t = g[..steps].to_vec();
        for i in (0..steps).rev() {
            for j in i + 1..steps {
                t[i] -= h[j][i] * t[j];
            }
            t[i] /= h[i][i];
        }
        let mut better = v.clone();
        for (z, t) in images.iter().zip(&t) {
            for (o, z) in better.iter_mut().zip(z) {
                *o += t * z;
            }
        }
        if residual(p, d, e, &better, b, &mut r) < error {
            better
        } else {
            v
        }
    }
}

/// `out = b - [Q + D, A'; A, -E] v`, and its largest entry.
pub fn residual(p: &Qp, d: &[f64], e: &[f64], v: &[f64], b: &[f64], out: &mut [f64]) -> f64 {
    let (x, t) = v.split_at(p.n);
    let mut top = 0.0f64;
    for j in 0..p.n {
        out[j] = b[j] - p.q.dot(j, x) - d[j] * x[j] - p.a.dot(j, t);
        top = top.max(out[j].abs());
    }
    for i in 0..p.m {
        out[p.n + i] = b[p.n + i] - p.at.dot(i, x) + e[i] * t[i];
        top = top.max(out[p.n + i].abs());
    }
    top
}
