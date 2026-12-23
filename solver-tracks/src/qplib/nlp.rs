//! Continuous local solvers for the part of a model that is not fixed.
//!
//! `interior` is a primal-dual interior point method with a filter line search
//! and inertia correction (Wächter and Biegler 2006). Simplified: a monotone
//! barrier parameter, one second-order correction, and a restoration that takes
//! regularised Gauss-Newton steps on the row violation instead of solving a
//! second barrier problem. `lagrangian` is a bound constrained augmented
//! Lagrangian (Conn, Gould and Toint 1991) with projected L-BFGS steps for models
//! whose factor is too large.
use super::ldl::Ldl;
use super::model::{Model, INF};
use crate::util::Clock;

/// A quadratic model over the free variables only, always minimised.
#[derive(Clone, Debug, Default)]
pub struct Nlp {
    pub vars: Vec<u32>,
    pub lb: Vec<f64>,
    pub ub: Vec<f64>,
    c: Vec<f64>,
    constant: f64,
    quad: Vec<(u32, u32, f64)>,
    start: Vec<usize>,
    lin: Vec<(u32, f64)>,
    quad_start: Vec<usize>,
    rquad: Vec<(u32, u32, f64)>,
    lo: Vec<f64>,
    hi: Vec<f64>,
}

impl Nlp {
    /// Substitutes the fixed variables. Fails on a row that they violate alone.
    /// `weight` scales the objective, zero asks for a feasible point.
    pub fn new(model: &Model, lb: &[f64], ub: &[f64], weight: f64) -> Result<Self, usize> {
        let mut at = vec![u32::MAX; model.n];
        let mut p = Self { start: vec![0], quad_start: vec![0], constant: weight * model.constant, ..Self::default() };
        for j in 0..model.n {
            if lb[j] < ub[j] {
                at[j] = p.vars.len() as u32;
                p.vars.push(j as u32);
                p.lb.push(lb[j]);
                p.ub.push(ub[j]);
            }
        }
        p.c = vec![0.0; p.vars.len()];
        if weight != 0.0 {
            for i in 0..model.n {
                let (a, xi) = (at[i], lb[i]);
                if a == u32::MAX {
                    p.constant += weight * xi * (model.c[i] + model.qd[i] * xi);
                } else {
                    p.c[a as usize] += weight * model.c[i];
                    if model.qd[i] != 0.0 {
                        p.quad.push((a, a, weight * model.qd[i]));
                    }
                }
                for (j, v) in model.q.row(i).filter(|t| t.0 < i) {
                    let (b, xj, v) = (at[j], lb[j], weight * v);
                    match (a != u32::MAX, b != u32::MAX) {
                        (true, true) => p.quad.push((a, b, v)),
                        (true, false) => p.c[a as usize] += v * xj,
                        (false, true) => p.c[b as usize] += v * xi,
                        _ => p.constant += v * xi * xj,
                    }
                }
            }
        }
        let mut slot = vec![0usize; p.vars.len()];
        for r in 0..model.m {
            let base = p.lin.len();
            let mut fixed = 0.0;
            let mut add = |lin: &mut Vec<(u32, f64)>, a: u32, v: f64| {
                let s = &mut slot[a as usize];
                if *s > base && *s <= lin.len() && lin[*s - 1].0 == a {
                    lin[*s - 1].1 += v;
                } else {
                    lin.push((a, v));
                    *s = lin.len();
                }
            };
            for (j, v) in model.rows.row(r) {
                if at[j] == u32::MAX {
                    fixed += v * lb[j];
                } else {
                    add(&mut p.lin, at[j], v);
                }
            }
            for t in model.products(r) {
                let (i, j) = (t.i as usize, t.j as usize);
                match (at[i] != u32::MAX, at[j] != u32::MAX) {
                    (true, true) => p.rquad.push((at[i], at[j], t.v)),
                    (true, false) => add(&mut p.lin, at[i], t.v * lb[j]),
                    (false, true) => add(&mut p.lin, at[j], t.v * lb[i]),
                    _ => fixed += t.v * lb[i] * lb[j],
                }
            }
            let quads = *p.quad_start.last().unwrap();
            if p.lin[base..].iter().all(|t| t.1 == 0.0) && p.rquad.len() == quads {
                p.lin.truncate(base);
                if model.excess(r, fixed) > 1e-9 {
                    return Err(r);
                }
                continue;
            }
            if model.lo[r] == -INF && model.hi[r] == INF {
                p.lin.truncate(base);
                p.rquad.truncate(quads);
                continue;
            }
            let (mut lo, mut hi) = (model.lo[r] - fixed, model.hi[r] - fixed);
            // A little slack keeps inequality rows exact after rounding errors.
            let give = |side: f64| if side.is_finite() { 2e-9 * side.abs().max(1.0) } else { 0.0 };
            let (gl, gh) = (give(model.lo[r]), give(model.hi[r]));
            if hi - lo > 1e3 * (gl + gh) {
                lo += gl;
                hi -= gh;
            }
            p.start.push(p.lin.len());
            p.quad_start.push(p.rquad.len());
            p.lo.push(lo);
            p.hi.push(hi);
        }
        Ok(p)
    }
    /// Adds linear costs, given by the position of the variables in `vars`.
    pub fn charge(&mut self, costs: &[(usize, f64)]) {
        costs.iter().for_each(|&(k, v)| self.c[k] += v);
    }
    /// The same rows without an objective.
    pub fn without_objective(&self) -> Self {
        Self { c: vec![0.0; self.n()], quad: Vec::new(), constant: 0.0, ..self.clone() }
    }
    pub fn n(&self) -> usize {
        self.vars.len()
    }
    pub fn m(&self) -> usize {
        self.lo.len()
    }
    pub fn value(&self, x: &[f64]) -> f64 {
        self.constant
            + self.c.iter().zip(x).map(|(c, x)| c * x).sum::<f64>()
            + self.quad.iter().map(|&(i, j, v)| v * x[i as usize] * x[j as usize]).sum::<f64>()
    }
    fn gradient(&self, x: &[f64], g: &mut [f64]) {
        g.copy_from_slice(&self.c);
        for &(i, j, v) in &self.quad {
            g[i as usize] += v * x[j as usize];
            g[j as usize] += v * x[i as usize];
        }
    }
    fn activities(&self, x: &[f64], a: &mut [f64]) {
        for (r, a) in a.iter_mut().enumerate() {
            let l: f64 = self.lin[self.start[r]..self.start[r + 1]].iter().map(|&(j, v)| v * x[j as usize]).sum();
            let q: f64 = self.rquad[self.quad_start[r]..self.quad_start[r + 1]]
                .iter()
                .map(|&(i, j, v)| v * x[i as usize] * x[j as usize])
                .sum();
            *a = l + q;
        }
    }
    /// `out += J(x)' y`.
    fn pull(&self, x: &[f64], y: &[f64], out: &mut [f64]) {
        for (r, &yr) in y.iter().enumerate() {
            if yr != 0.0 {
                for &(j, v) in &self.lin[self.start[r]..self.start[r + 1]] {
                    out[j as usize] += v * yr;
                }
                for &(i, j, v) in &self.rquad[self.quad_start[r]..self.quad_start[r + 1]] {
                    out[i as usize] += yr * v * x[j as usize];
                    out[j as usize] += yr * v * x[i as usize];
                }
            }
        }
    }
    /// The same problem in `x/k`.
    fn stretched(&self, k: &[f64]) -> Self {
        let mut p = self.clone();
        let k = |j: u32| k[j as usize];
        for j in 0..self.n() {
            p.c[j] *= k(j as u32);
            p.lb[j] /= k(j as u32);
            p.ub[j] /= k(j as u32);
        }
        p.quad.iter_mut().chain(&mut p.rquad).for_each(|t| t.2 *= k(t.0) * k(t.1));
        p.lin.iter_mut().for_each(|t| t.1 *= k(t.0));
        p
    }
    /// Satisfies violated inequality rows with a variable of their own that is open
    /// towards the right side, such as the `t` of `x^2 <= t`.
    fn relieve(&self, x: &mut [f64]) {
        let mut uses = vec![0u32; self.n()];
        self.lin.iter().for_each(|t| uses[t.0 as usize] += 1);
        self.rquad.iter().for_each(|t| (uses[t.0 as usize], uses[t.1 as usize]) = (uses[t.0 as usize] + 1, uses[t.1 as usize] + 1));
        let mut a = vec![0.0; self.m()];
        self.activities(x, &mut a);
        for r in 0..self.m() {
            let miss = self.miss(r, a[r]);
            if miss == 0.0 || self.lo[r] == self.hi[r] {
                continue;
            }
            let side = if a[r] < self.lo[r] { 1.0 } else { -1.0 };
            let lin = self.lin[self.start[r]..self.start[r + 1]].iter().map(|&(j, v)| (j as usize, v));
            let quad = self.rquad[self.quad_start[r]..self.quad_start[r + 1]].iter().filter(|t| t.0 != t.1).flat_map(|&(i, j, v)| {
                [(i as usize, v * x[j as usize]), (j as usize, v * x[i as usize])]
            });
            let open = |j: usize, v: f64| uses[j] == 1 && if side * v > 0.0 { self.ub[j] == INF } else { v != 0.0 && self.lb[j] == -INF };
            if let Some((j, v)) = lin.chain(quad).find(|&(j, v)| open(j, v)) {
                x[j] += side * (1.1 * miss + 0.1) / v;
            }
        }
    }
    fn miss(&self, r: usize, a: f64) -> f64 {
        (self.lo[r] - a).max(a - self.hi[r]).max(0.0)
    }
    /// Scales the objective and the rows by their gradients at `x`. Returns the row factors.
    fn scaled(&self, x: &[f64]) -> (Self, f64, Vec<f64>) {
        let mut p = self.clone();
        let mut g = vec![0.0; self.n()];
        self.gradient(x, &mut g);
        let top = g.iter().fold(0.0f64, |a, v| a.max(v.abs()));
        let sf = (100.0 / top.max(100.0)).max(1e-8);
        p.c.iter_mut().for_each(|v| *v *= sf);
        p.quad.iter_mut().for_each(|t| t.2 *= sf);
        p.constant *= sf;
        let mut sr = vec![1.0; self.m()];
        for r in 0..self.m() {
            let mut top = 0.0f64;
            for &(_, v) in &self.lin[self.start[r]..self.start[r + 1]] {
                top = top.max(v.abs());
            }
            for &(i, j, v) in &self.rquad[self.quad_start[r]..self.quad_start[r + 1]] {
                top = top.max((v * x[i as usize]).abs()).max((v * x[j as usize]).abs());
            }
            let s = if top > 0.0 { (10.0 / top).clamp(1e-8, 1.0) } else { 1.0 };
            sr[r] = s;
            p.lin[self.start[r]..self.start[r + 1]].iter_mut().for_each(|t| t.1 *= s);
            p.rquad[self.quad_start[r]..self.quad_start[r + 1]].iter_mut().for_each(|t| t.2 *= s);
            p.lo[r] *= s;
            p.hi[r] *= s;
        }
        (p, sf, sr)
    }
}

#[derive(Clone, Debug)]
pub struct Point {
    pub x: Vec<f64>,
    /// Largest absolute row violation.
    pub miss: f64,
    pub converged: bool,
}

#[derive(Clone, Copy, Debug)]
pub struct Options {
    pub mu: f64,
    pub iterations: usize,
    pub tolerance: f64,
    /// Most numbers of a factor.
    pub fill: usize,
    /// Least distance of the start to its bounds, relative to `max(1, |bound|)`.
    pub push: f64,
    /// Start from the result of first order steps on the rows.
    pub warm: bool,
}

impl Default for Options {
    fn default() -> Self {
        Self { mu: 0.1, iterations: 300, tolerance: 1e-8, fill: 60_000_000, push: 1e-2, warm: false }
    }
}

/// Moves `v` strictly inside `[l, u]`.
fn inside(v: f64, l: f64, u: f64, k: f64) -> f64 {
    let (a, b) = (k * l.abs().max(1.0), k * u.abs().max(1.0));
    if l > -INF && u < INF {
        let part = k.min(0.1) * (u - l);
        let (a, b) = (a.min(part), b.min(part));
        v.max(l + a).min(u - b)
    } else if l > -INF {
        v.max(l + a)
    } else if u < INF {
        v.min(u - b)
    } else {
        v
    }
}

/// Bounded quantities of the barrier: the variables and the slacks of inequality rows.
struct Barrier {
    v: Vec<f64>,
    l: Vec<f64>,
    u: Vec<f64>,
    zl: Vec<f64>,
    zu: Vec<f64>,
}

impl Barrier {
    fn new(v: Vec<f64>, l: Vec<f64>, u: Vec<f64>, mu: f64) -> Self {
        let z = |gap: f64| if gap.is_finite() { (mu / gap).clamp(1e-6, 1e3) } else { 0.0 };
        let zl = v.iter().zip(&l).map(|(v, l)| z(v - l)).collect();
        let zu = v.iter().zip(&u).map(|(v, u)| z(u - v)).collect();
        Self { v, l, u, zl, zu }
    }
    fn sigma(&self, i: usize) -> f64 {
        self.zl[i] / (self.v[i] - self.l[i]) + self.zu[i] / (self.u[i] - self.v[i])
    }
    /// Gradient of the barrier terms alone.
    fn slope(&self, i: usize, mu: f64) -> f64 {
        mu / (self.u[i] - self.v[i]) - mu / (self.v[i] - self.l[i])
    }
    fn log(&self, i: usize, v: f64) -> f64 {
        let part = |gap: f64| if gap == INF { 0.0 } else { gap.ln() };
        part(v - self.l[i]) + part(self.u[i] - v)
    }
    /// Largest steps for the values and the multipliers.
    fn steps(&self, d: &[f64], mu: f64, tau: f64) -> (f64, f64) {
        let (mut a, mut b) = (1.0f64, 1.0f64);
        for i in 0..d.len() {
            let (gl, gu) = (self.v[i] - self.l[i], self.u[i] - self.v[i]);
            if d[i] < 0.0 {
                a = a.min(-tau * gl / d[i]);
            } else if d[i] > 0.0 {
                a = a.min(tau * gu / d[i]);
            }
            let (dl, du) = self.dual(i, d[i], mu);
            if dl < 0.0 {
                b = b.min(-tau * self.zl[i] / dl);
            }
            if du < 0.0 {
                b = b.min(-tau * self.zu[i] / du);
            }
        }
        (a, b)
    }
    fn dual(&self, i: usize, d: f64, mu: f64) -> (f64, f64) {
        let (gl, gu) = (self.v[i] - self.l[i], self.u[i] - self.v[i]);
        (mu / gl - self.zl[i] - self.zl[i] / gl * d, mu / gu - self.zu[i] + self.zu[i] / gu * d)
    }
    fn advance(&mut self, d: &[f64], a: f64, b: f64, mu: f64) {
        for i in 0..d.len() {
            let (dl, du) = self.dual(i, d[i], mu);
            let v = self.v[i] + a * d[i];
            // Rounding must not put a value on its bound.
            let v = if v <= self.l[i] || v >= self.u[i] { inside(v, self.l[i], self.u[i], 1e-14).clamp(self.l[i], self.u[i]) } else { v };
            self.v[i] = if v > self.l[i] && v < self.u[i] { v } else { self.v[i] };
            let clip = |z: f64, gap: f64| if gap == INF { 0.0 } else { z.clamp(mu / gap * 1e-10, mu / gap * 1e10) };
            self.zl[i] = clip(self.zl[i] + b * dl, self.v[i] - self.l[i]);
            self.zu[i] = clip(self.zu[i] + b * du, self.u[i] - self.v[i]);
        }
    }
    fn complementarity(&self, mu: f64) -> f64 {
        let part = |z: f64, gap: f64| if gap == INF { 0.0 } else { (z * gap - mu).abs() };
        (0..self.v.len()).map(|i| part(self.zl[i], self.v[i] - self.l[i]).max(part(self.zu[i], self.u[i] - self.v[i]))).fold(0.0, f64::max)
    }
}

/// `None` when the factor is too large or there was no time for a single step.
pub fn interior(original: &Nlp, x0: &[f64], options: Options, clock: &Clock) -> Option<Point> {
    let (n, m) = (original.n(), original.m());
    let mut start: Vec<f64> = (0..n).map(|j| inside(if x0[j].is_finite() { x0[j] } else { 0.0 }, original.lb[j], original.ub[j], options.push)).collect();
    original.relieve(&mut start);
    // Variables of a very large size get a unit of their own, a power of two.
    let size: Vec<f64> = start.iter().map(|v| if v.abs() > 1e3 { v.abs().log2().floor().min(100.0).exp2() } else { 1.0 }).collect();
    let real = original;
    let stretched = size.iter().any(|&k| k != 1.0).then(|| original.stretched(&size));
    let original = stretched.as_ref().unwrap_or(original);
    start.iter_mut().zip(&size).for_each(|(v, k)| *v /= k);
    let (p, _, sr) = original.scaled(&start);
    let mut entries: Vec<(u32, u32)> = (0..(n + m) as u32).map(|i| (i, i)).collect();
    entries.extend(p.quad.iter().map(|t| (t.0, t.1)));
    entries.extend(p.rquad.iter().map(|t| (t.0, t.1)));
    for r in 0..m {
        entries.extend(p.lin[p.start[r]..p.start[r + 1]].iter().map(|t| ((n + r) as u32, t.0)));
    }
    for r in 0..m {
        for t in &p.rquad[p.quad_start[r]..p.quad_start[r + 1]] {
            entries.push(((n + r) as u32, t.0));
            entries.push(((n + r) as u32, t.1));
        }
    }
    if clock.over() {
        return None;
    }
    let mut ldl = Ldl::new(n + m, &entries, options.fill, &|| clock.over())?;
    // A factor that leaves no room for a few iterations is useless here.
    if ldl.flops / 8e9 * 15.0 > clock.left() {
        return None;
    }
    let positive: Vec<bool> = (0..n + m).map(|i| i < n).collect();
    let mut values = vec![0.0; entries.len()];
    let stop = || clock.over();

    let mut mu = options.mu;
    let mut a = vec![0.0; m];
    p.activities(&start, &mut a);
    let ineq: Vec<usize> = (0..m).filter(|&r| p.lo[r] == -INF || p.hi[r] - p.lo[r] > 1e-10 * p.lo[r].abs().max(1.0)).collect();
    let mut slot = vec![usize::MAX; m];
    ineq.iter().enumerate().for_each(|(k, &r)| slot[r] = k);
    let sides: Vec<f64> = (0..m).map(|r| 0.5 * (p.lo[r] + p.hi[r])).collect();
    let mut x = Barrier::new(start, p.lb.clone(), p.ub.clone(), mu);
    let sl: Vec<f64> = ineq.iter().map(|&r| p.lo[r]).collect();
    let su: Vec<f64> = ineq.iter().map(|&r| p.hi[r]).collect();
    let mut s = Barrier::new(ineq.iter().enumerate().map(|(k, &r)| inside(a[r], sl[k], su[k], 1e-2)).collect(), sl, su, mu);
    let mut y = vec![0.0; m];
    let mut filter: Vec<(f64, f64)> = Vec::new();
    let mut g = vec![0.0; n];
    let mut dual = vec![0.0; n];
    let mut work = Vec::new();
    let mut shift = 0.0f64;
    let mut best: Option<(f64, f64, Vec<f64>)> = None;
    let mut converged = false;
    let mut iterations = 0;
    let mut stuck = 0;
    let mut calm = (INF, 0usize);
    let gap = |a: &[f64], s: &[f64], r: usize| if slot[r] == usize::MAX { a[r] - sides[r] } else { a[r] - s[slot[r]] };
    let theta = |a: &[f64], s: &[f64]| (0..m).map(|r| gap(a, s, r).abs()).sum::<f64>();
    let phi = |x: &Barrier, s: &Barrier, vx: &[f64], vs: &[f64], mu: f64| {
        let logs = (0..n).map(|i| x.log(i, vx[i])).sum::<f64>() + (0..vs.len()).map(|i| s.log(i, vs[i])).sum::<f64>();
        p.value(vx) - mu * logs
    };
    let theta0 = theta(&a, &s.v).max(1.0 + m as f64);
    while iterations < options.iterations && !clock.over() {
        iterations += 1;
        p.gradient(&x.v, &mut g);
        // `a` always belongs to the current point.
        let broken = (0..m).map(|r| p.miss(r, a[r]) / sr[r]).fold(0.0, f64::max);
        let value = p.value(&x.v);
        let better = match &best {
            None => true,
            Some((bm, bv, _)) => (broken.max(1e-8), value) < (bm.max(1e-8), *bv),
        };
        if better {
            best = Some((broken, value, x.v.clone()));
        }
        dual.copy_from_slice(&g);
        p.pull(&x.v, &y, &mut dual);
        let big = (y.iter().map(|v| v.abs()).sum::<f64>()
            + x.zl.iter().chain(&x.zu).chain(&s.zl).chain(&s.zu).sum::<f64>())
            / (m + 2 * n + 2 * s.v.len()).max(1) as f64;
        let sd = (big / 100.0).max(1.0);
        let mut e_dual = (0..n).map(|i| (dual[i] - x.zl[i] + x.zu[i]).abs()).fold(0.0, f64::max);
        for (k, &r) in ineq.iter().enumerate() {
            e_dual = e_dual.max((-y[r] - s.zl[k] + s.zu[k]).abs());
        }
        let e_primal = (0..m).map(|r| gap(&a, &s.v, r).abs()).fold(0.0, f64::max);
        let error = |mu: f64| (e_dual / sd).max(e_primal).max(x.complementarity(mu).max(s.complementarity(mu)) / sd);
        if error(0.0) < options.tolerance {
            converged = true;
            break;
        }
        if !e_dual.is_finite() || !e_primal.is_finite() {
            break;
        }
        // A run whose violation stays while the barrier waits has found an infeasible stationary point.
        if e_primal < 0.8 * calm.0 {
            calm = (e_primal, iterations);
        }
        if iterations > calm.1 + 50 && e_primal > 1e-6 {
            break;
        }
        while mu > options.tolerance / 10.0 && error(mu) < 10.0 * mu {
            calm.1 = iterations;
            mu = (options.tolerance / 10.0).max((0.2 * mu).min(mu.powf(1.5)));
            filter.clear();
        }
        let tau = (1.0 - mu).max(0.99);
        // Values of the KKT matrix, in the order of `entries`.
        let fill = |values: &mut [f64], shift: f64, hessian: bool, x: &Barrier, s: &Barrier, y: &[f64]| {
            for i in 0..n {
                values[i] = x.sigma(i) + shift;
            }
            for r in 0..m {
                values[n + r] = if slot[r] == usize::MAX { -1e-9 } else { -1.0 / (s.sigma(slot[r]) + shift).max(1e-20) - 1e-12 };
            }
            let mut e = n + m;
            for &(i, j, v) in &p.quad {
                values[e] = if !hessian { 0.0 } else if i == j { 2.0 * v } else { v };
                e += 1;
            }
            for r in 0..m {
                for &(i, j, v) in &p.rquad[p.quad_start[r]..p.quad_start[r + 1]] {
                    values[e] = if !hessian { 0.0 } else if i == j { 2.0 * v * y[r] } else { v * y[r] };
                    e += 1;
                }
            }
            for &(_, v) in &p.lin {
                values[e] = v;
                e += 1;
            }
            for &(i, j, v) in &p.rquad {
                values[e] = v * x.v[j as usize];
                values[e + 1] = v * x.v[i as usize];
                e += 2;
            }
        };
        let solve = |ldl: &Ldl, values: &[f64], rhs: &[f64], work: &mut Vec<f64>| {
            let mut d = rhs.to_vec();
            ldl.solve(&mut d, work);
            let top = rhs.iter().fold(0.0f64, |a, v| a.max(v.abs())).max(1e-300);
            for _ in 0..3 {
                let mut rest = rhs.to_vec();
                for (&(i, j), &v) in entries.iter().zip(values) {
                    rest[i as usize] -= v * d[j as usize];
                    if i != j {
                        rest[j as usize] -= v * d[i as usize];
                    }
                }
                if rest.iter().fold(0.0f64, |a, v| a.max(v.abs())) < 1e-10 * top {
                    break;
                }
                ldl.solve(&mut rest, work);
                d.iter_mut().zip(&rest).for_each(|(d, r)| *d += r);
            }
            d
        };
        let mut found = false;
        let mut tries = 0;
        let mut trial = 0.0;
        while tries < 25 {
            fill(&mut values, trial, true, &x, &s, &y);
            match ldl.factor(&values, &positive, &stop) {
                Some(k) if k == m => {
                    found = true;
                    break;
                }
                None if clock.over() => break,
                _ => {}
            }
            trial = if trial == 0.0 { if shift == 0.0 { 1e-4 } else { (shift / 3.0).max(1e-12) } } else if shift == 0.0 { trial * 50.0 } else { trial * 8.0 };
            tries += 1;
        }
        if !found {
            break;
        }
        if trial > 0.0 {
            shift = trial;
        }
        let slack_rhs = |k: usize, r: usize, s: &Barrier| (s.slope(k, mu) - y[r]) / (s.sigma(k) + trial).max(1e-20);
        let mut rhs = vec![0.0; n + m];
        for i in 0..n {
            rhs[i] = -(dual[i] + x.slope(i, mu));
        }
        for r in 0..m {
            rhs[n + r] = -gap(&a, &s.v, r) - if slot[r] == usize::MAX { 0.0 } else { slack_rhs(slot[r], r, &s) };
        }
        let split = |d: &[f64], s: &Barrier| -> Vec<f64> {
            ineq.iter().enumerate().map(|(k, &r)| (d[n + r] - (s.slope(k, mu) - y[r])) / (s.sigma(k) + trial).max(1e-20)).collect()
        };
        let mut d = solve(&ldl, &values, &rhs, &mut work);
        let mut ds = split(&d, &s);
        if d.iter().any(|v| !v.is_finite()) {
            break;
        }
        let (ax, bx) = x.steps(&d[..n], mu, tau);
        let (as_, bs) = s.steps(&ds, mu, tau);
        let (top, mut bstep) = (ax.min(as_), bx.min(bs));
        let slope = (0..n).map(|i| (g[i] + x.slope(i, mu)) * d[i]).sum::<f64>()
            + (0..ds.len()).map(|k| s.slope(k, mu) * ds[k]).sum::<f64>();
        let (th, ph) = (theta(&a, &s.v), phi(&x, &s, &x.v, &s.v, mu));
        let accept = |t: f64, f: f64, alpha: f64, filter: &[(f64, f64)]| -> (bool, bool) {
            if !t.is_finite() || !f.is_finite() || t > 1e4 * theta0 {
                return (false, false);
            }
            let noise = 1e-13 * ph.abs();
            if filter.iter().any(|&(ft, ff)| t >= ft && f >= ff) {
                return (false, false);
            }
            let switching = slope < 0.0 && alpha * (-slope).powf(2.3) > th.powf(1.1) && th <= 1e-4 * theta0;
            if switching {
                (f <= ph + 1e-8 * alpha * slope + noise, true)
            } else {
                (t <= (1.0 - 1e-5 * (10.0 * alpha).min(1.0)) * th || f <= ph - 1e-5 * th + noise * f64::from(u8::from(th < 1e-9)), false)
            }
        };
        let mut alpha = top;
        let mut accepted = false;
        let mut vx = vec![0.0; n];
        let mut vs = vec![0.0; ds.len()];
        let mut va = vec![0.0; m];
        let mut augment = false;
        let place = |d: &[f64], ds: &[f64], alpha: f64, vx: &mut [f64], vs: &mut [f64], va: &mut [f64]| {
            (0..n).for_each(|i| vx[i] = x.v[i] + alpha * d[i]);
            (0..vs.len()).for_each(|k| vs[k] = s.v[k] + alpha * ds[k]);
            p.activities(vx, va);
        };
        for step in 0..28 {
            place(&d, &ds, alpha, &mut vx, &mut vs, &mut va);
            let t = theta(&va, &vs);
            let (ok, armijo) = accept(t, phi(&x, &s, &vx, &vs, mu), alpha, &filter);
            if ok {
                accepted = true;
                augment = !armijo;
                break;
            }
            if step == 0 && t >= th {
                // Second-order correction with the same factor.
                let mut again = rhs.clone();
                for r in 0..m {
                    again[n + r] = -(alpha * gap(&a, &s.v, r) + gap(&va, &vs, r)) - if slot[r] == usize::MAX { 0.0 } else { slack_rhs(slot[r], r, &s) };
                }
                let e = solve(&ldl, &values, &again, &mut work);
                let es = split(&e, &s);
                if e.iter().all(|v| v.is_finite()) {
                    let (ax, bx) = x.steps(&e[..n], mu, tau);
                    let (as_, bs) = s.steps(&es, mu, tau);
                    let at = ax.min(as_);
                    place(&e, &es, at, &mut vx, &mut vs, &mut va);
                    let (ok, armijo) = accept(theta(&va, &vs), phi(&x, &s, &vx, &vs, mu), at, &filter);
                    if ok {
                        (d, ds, alpha, bstep) = (e, es, at, bx.min(bs));
                        accepted = true;
                        augment = !armijo;
                        break;
                    }
                }
            }
            alpha *= 0.5;
            if clock.over() {
                break;
            }
        }
        if accepted {
            stuck = 0;
            if augment {
                filter.push(((1.0 - 1e-5) * th, ph - 1e-5 * th));
            }
            for r in 0..m {
                y[r] += alpha * d[n + r];
            }
            if y.iter().any(|v| v.abs() > 1e9) {
                y.fill(0.0);
            }
            x.advance(&d[..n], alpha, bstep, mu);
            s.advance(&ds, alpha, bstep, mu);
            p.activities(&x.v, &mut a);
            continue;
        }
        if clock.over() {
            break;
        }
        stuck += 1;
        if th < 1e-9 * m.max(1) as f64 || stuck > 4 {
            if mu > options.tolerance && stuck <= 4 {
                mu = (0.2 * mu).max(options.tolerance / 10.0);
                filter.clear();
                continue;
            }
            break;
        }
        // Restoration: damped least-squares steps on the violation inside the bounds.
        filter.push((th * (1.0 - 1e-5), ph - 1e-5 * th));
        let (goal, mut now) = (0.5 * th, th);
        let mut damp = mu.sqrt().max(1e-6);
        for _ in 0..40 {
            if now <= goal || clock.over() {
                break;
            }
            fill(&mut values, damp, false, &x, &s, &y);
            if ldl.factor(&values, &positive, &stop).is_none() {
                break;
            }
            let mut rhs = vec![0.0; n + m];
            (0..m).for_each(|r| rhs[n + r] = -gap(&a, &s.v, r));
            let d = solve(&ldl, &values, &rhs, &mut work);
            let ds: Vec<f64> = ineq.iter().enumerate().map(|(k, &r)| d[n + r] / (s.sigma(k) + damp)).collect();
            if d.iter().any(|v| !v.is_finite()) {
                break;
            }
            let mut alpha = x.steps(&d[..n], mu, tau).0.min(s.steps(&ds, mu, tau).0);
            let mut moved = false;
            for _ in 0..12 {
                (0..n).for_each(|i| vx[i] = x.v[i] + alpha * d[i]);
                (0..vs.len()).for_each(|k| vs[k] = s.v[k] + alpha * ds[k]);
                p.activities(&vx, &mut va);
                let t = theta(&va, &vs);
                if t < (1.0 - 1e-4 * alpha) * now {
                    moved = true;
                    now = t;
                    break;
                }
                alpha *= 0.5;
            }
            if !moved {
                if damp > 1e4 {
                    break;
                }
                damp *= 100.0;
                continue;
            }
            damp = (damp / 5.0).max(1e-8);
            x.advance(&d[..n], alpha, 0.0, mu);
            s.advance(&ds, alpha, 0.0, mu);
            p.activities(&x.v, &mut a);
        }
        if now > 0.999 * th {
            break;
        }
        y.fill(0.0);
        for (b, k) in [(&mut x, n), (&mut s, ineq.len())] {
            for i in 0..k {
                b.zl[i] = if b.l[i] == -INF { 0.0 } else { mu / (b.v[i] - b.l[i]) };
                b.zu[i] = if b.u[i] == INF { 0.0 } else { mu / (b.u[i] - b.v[i]) };
            }
        }
    }
    let (_, _, mut v) = best?;
    v.iter_mut().zip(&size).for_each(|(v, k)| *v *= k);
    let mut a = vec![0.0; m];
    real.activities(&v, &mut a);
    let miss = (0..m).map(|r| real.miss(r, a[r])).fold(0.0, f64::max);
    Some(Point { x: v, miss, converged })
}

/// Projected L-BFGS on the augmented Lagrangian. Needs memory for the terms only.
pub fn lagrangian(original: &Nlp, x0: &[f64], rounds: i32, clock: &Clock) -> Option<Point> {
    let (n, m) = (original.n(), original.m());
    let clamp = |v: f64, j: usize| (if v.is_finite() { v } else { 0.0 }).max(original.lb[j]).min(original.ub[j]);
    let mut x: Vec<f64> = (0..n).map(|j| clamp(x0[j], j)).collect();
    let (p, _, sr) = original.scaled(&x);
    let mut y = vec![0.0; m];
    let mut a = vec![0.0; m];
    let mut t = vec![0.0; m];
    let mut rho = 10.0;
    let mut best: Option<(f64, f64, Vec<f64>)> = None;
    let mut last = INF;
    let mut converged = false;
    // Value and gradient of f + rho/2 dist(a + y/rho, [lo, hi])^2.
    let mut both = |x: &[f64], g: &mut [f64], a: &mut [f64], y: &[f64], rho: f64| -> f64 {
        p.gradient(x, g);
        p.activities(x, a);
        let mut f = p.value(x);
        for r in 0..m {
            let v = a[r] + y[r] / rho;
            let e = if v < p.lo[r] { v - p.lo[r] } else if v > p.hi[r] { v - p.hi[r] } else { 0.0 };
            t[r] = rho * e;
            f += 0.5 * rho * e * e;
        }
        p.pull(x, &t, g);
        f
    };
    let mut g = vec![0.0; n];
    for outer in 0..rounds {
        let mut f = both(&x, &mut g, &mut a, &y, rho);
        let mut pairs: Vec<(Vec<f64>, Vec<f64>, f64)> = Vec::new();
        let goal = (1e-2 * 0.3f64.powi(outer)).max(1e-8);
        for _ in 0..if m == 0 { 100_000 } else { 400 } {
            if clock.over() {
                break;
            }
            let free: Vec<bool> = (0..n).map(|j| !(x[j] <= p.lb[j] && g[j] > 0.0 || x[j] >= p.ub[j] && g[j] < 0.0)).collect();
            let size = (0..n).filter(|&j| free[j]).map(|j| (x[j] - (x[j] - g[j]).max(p.lb[j]).min(p.ub[j])).abs()).fold(0.0, f64::max);
            if size < goal {
                break;
            }
            let mut d: Vec<f64> = (0..n).map(|j| if free[j] { -g[j] } else { 0.0 }).collect();
            let mut coef = Vec::new();
            for (s, z, r) in pairs.iter().rev() {
                let c = r * s.iter().zip(&d).map(|(a, b)| a * b).sum::<f64>();
                d.iter_mut().zip(z).for_each(|(d, z)| *d -= c * z);
                coef.push(c);
            }
            if let Some((_, z, r)) = pairs.last() {
                let k = 1.0 / (r * z.iter().map(|v| v * v).sum::<f64>());
                d.iter_mut().for_each(|v| *v *= k);
            } else {
                let k = 1.0 / g.iter().fold(1.0f64, |a, v| a.max(v.abs()));
                d.iter_mut().for_each(|v| *v *= k);
            }
            for ((s, z, r), c) in pairs.iter().zip(coef.iter().rev()) {
                let b = r * z.iter().zip(&d).map(|(a, b)| a * b).sum::<f64>();
                d.iter_mut().zip(s).for_each(|(d, s)| *d += (c - b) * s);
            }
            (0..n).for_each(|j| if !free[j] { d[j] = 0.0 });
            if d.iter().zip(&g).map(|(d, g)| d * g).sum::<f64>() >= 0.0 {
                pairs.clear();
                (0..n).for_each(|j| d[j] = if free[j] { -g[j] } else { 0.0 });
            }
            let mut step = 1.0;
            let mut next = (Vec::new(), vec![0.0; n], f);
            let mut moved = false;
            for _ in 0..30 {
                let v: Vec<f64> = (0..n).map(|j| (x[j] + step * d[j]).max(p.lb[j]).min(p.ub[j])).collect();
                let down: f64 = (0..n).map(|j| g[j] * (v[j] - x[j])).sum();
                let fv = both(&v, &mut next.1, &mut a, &y, rho);
                if fv <= f + 1e-4 * down.min(0.0) && fv.is_finite() && v != x {
                    next.0 = v;
                    next.2 = fv;
                    moved = true;
                    break;
                }
                if clock.over() {
                    break;
                }
                step *= 0.4;
            }
            if !moved {
                if pairs.is_empty() {
                    break;
                }
                pairs.clear();
                continue;
            }
            let s: Vec<f64> = (0..n).map(|j| next.0[j] - x[j]).collect();
            let z: Vec<f64> = (0..n).map(|j| next.1[j] - g[j]).collect();
            let sz: f64 = s.iter().zip(&z).map(|(a, b)| a * b).sum();
            if sz > 1e-12 * z.iter().map(|v| v * v).sum::<f64>().max(1e-300) {
                if pairs.len() == 8 {
                    pairs.remove(0);
                }
                pairs.push((s, z, 1.0 / sz));
            }
            (x, g, f) = next;
        }
        p.activities(&x, &mut a);
        let miss = (0..m).map(|r| p.miss(r, a[r]) / sr[r]).fold(0.0, f64::max);
        let value = p.value(&x);
        if best.as_ref().is_none_or(|b| (miss.max(1e-8), value) < (b.0.max(1e-8), b.1)) {
            best = Some((miss, value, x.clone()));
        }
        if miss < 1e-9 && goal <= 1e-7 {
            converged = true;
        }
        if clock.over() || converged || m == 0 {
            break;
        }
        for r in 0..m {
            let v = a[r] + y[r] / rho;
            y[r] = rho * if v < p.lo[r] { v - p.lo[r] } else if v > p.hi[r] { v - p.hi[r] } else { 0.0 };
        }
        if miss > 0.3 * last {
            rho = (rho * 5.0).min(1e10);
        }
        last = miss;
    }
    let (_, _, v) = best?;
    original.activities(&v, &mut a);
    let miss = (0..m).map(|r| original.miss(r, a[r])).fold(0.0, f64::max);
    Some(Point { x: v, miss, converged })
}

/// Nearest point on the violated and the equality rows by Gauss-Newton steps, with
/// the variables at their bounds clamped. The inner systems use conjugate gradients.
pub fn project(p: &Nlp, x: &mut [f64], clock: &Clock) -> f64 {
    let (n, m) = (p.n(), p.m());
    let mut a = vec![0.0; m];
    let worst = |a: &[f64]| (0..m).map(|r| p.miss(r, a[r])).fold(0.0, f64::max);
    p.activities(x, &mut a);
    let mut miss = worst(&a);
    for _ in 0..12 {
        if miss < 1e-12 || clock.over() {
            break;
        }
        // Equality rows always take part, or fixing one row would break another.
        let gap: Vec<f64> = (0..m).map(|r| if a[r] < p.lo[r] { p.lo[r] - a[r] } else if a[r] > p.hi[r] { p.hi[r] - a[r] } else { 0.0 }).collect();
        let on: Vec<bool> = (0..m).map(|r| gap[r] != 0.0 || p.hi[r] - p.lo[r] < 1e-9 * p.lo[r].abs().max(1.0)).collect();
        let free: Vec<f64> = (0..n).map(|j| if p.ub[j] - x[j] > 1e-9 && x[j] - p.lb[j] > 1e-9 { 1.0 } else { 1e-6 }).collect();
        let push = |v: &[f64], out: &mut [f64]| {
            for r in 0..m {
                out[r] = if on[r] {
                    p.lin[p.start[r]..p.start[r + 1]].iter().map(|&(j, c)| c * v[j as usize]).sum::<f64>()
                        + p.rquad[p.quad_start[r]..p.quad_start[r + 1]]
                            .iter()
                            .map(|&(i, j, c)| c * (x[j as usize] * v[i as usize] + x[i as usize] * v[j as usize]))
                            .sum::<f64>()
                } else {
                    0.0
                };
            }
        };
        let mut lambda = vec![0.0; m];
        let mut res = gap.clone();
        let mut dir = res.clone();
        let mut size: f64 = res.iter().map(|v| v * v).sum();
        let first = size;
        let mut out = vec![0.0; m];
        let mut v = vec![0.0; n];
        for _ in 0..2000 {
            if size <= first * 1e-20 || clock.over() {
                break;
            }
            v.fill(0.0);
            p.pull(x, &dir, &mut v);
            v.iter_mut().zip(&free).for_each(|(v, f)| *v *= f);
            push(&v, &mut out);
            let curve: f64 = out.iter().zip(&dir).map(|(a, b)| a * b).sum();
            if curve <= 0.0 {
                break;
            }
            let k = size / curve;
            for r in 0..m {
                lambda[r] += k * dir[r];
                res[r] -= k * out[r];
            }
            let new: f64 = res.iter().map(|v| v * v).sum();
            for r in 0..m {
                dir[r] = res[r] + new / size * dir[r];
            }
            size = new;
        }
        v.fill(0.0);
        p.pull(x, &lambda, &mut v);
        let next: Vec<f64> = (0..n).map(|j| (x[j] + free[j] * v[j]).max(p.lb[j]).min(p.ub[j])).collect();
        p.activities(&next, &mut a);
        let new = worst(&a);
        if !(new < miss) {
            break;
        }
        miss = new;
        x.copy_from_slice(&next);
    }
    miss
}
