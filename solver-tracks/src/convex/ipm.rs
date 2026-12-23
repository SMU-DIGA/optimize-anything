//! Infeasible primal-dual interior point method: Mehrotra (1992) predictor and
//! corrector with multiple centrality correctors (Gondzio 1996), on the
//! regularised quasi-definite system (Vanderbei 1995; Friedlander and Orban
//! 2012), solved by GMRES (Saad and Schultz 1986) with the factor as
//! preconditioner.
//!
//! Every row has a slack `s = Ax` with the bounds of the row. Bound slacks are
//! iterates of their own, so no strictly interior start is needed. Linear
//! programs take separate primal and dual steps, quadratic ones a common step.
//! Infeasible and unbounded inputs are not detected; they end without progress.
use super::form::{Point, Run, Scaled};
use super::kkt::Kkt;
use super::ldl::Stop;
use crate::util::Clock;
use std::rc::Rc;

/// Lower limits of the slacks and prices of the first and later starts, in
/// units of the scaled problem.
const STARTS: [(f64, f64); 4] = [(1e-4, 1e-4), (1e2, 1e2), (1.0, 1e4), (1e2, 1e6)];
/// A run that ends below this error is not repeated.
const ENOUGH: f64 = 1e-7;
/// After so many steps in a row below `SHORT` the proximal terms stay in the
/// direction, until the error is below `NEAR`.
const SLOW: usize = 6;
const SHORT: f64 = 0.3;
const NEAR: f64 = 1e-2;

/// Entries of L that still fit in memory without harm to others on the host.
pub const CAP: usize = 400_000_000;
/// Floating-point operations per second assumed before the first measurement.
const SPEED: f64 = 1.5e10;

pub fn seconds(flops: f64, nnz: usize) -> f64 {
    flops / SPEED + nnz as f64 / 4e8
}

struct Bounds {
    lo: Vec<f64>,
    hi: Vec<f64>,
    /// Rows with one value have no slack of their own.
    equal: Vec<bool>,
}

#[derive(Clone)]
struct State {
    w: Vec<f64>,
    y: Vec<f64>,
    sl: Vec<f64>,
    su: Vec<f64>,
    zl: Vec<f64>,
    zu: Vec<f64>,
}

struct Residuals {
    /// Stationarity of columns and row slacks.
    g: Vec<f64>,
    row: Vec<f64>,
    lo: Vec<f64>,
    hi: Vec<f64>,
}

struct System<'a> {
    s: &'a Scaled,
    k: Kkt,
    b: Rc<Bounds>,
    d: Vec<f64>,
    e: Vec<f64>,
    /// Keeps the regularisation in the solution. This tames directions along which
    /// the objective is nearly flat, but costs accuracy.
    proximal: bool,
}

impl System<'_> {
    /// The regularisation is a proximal term, so it follows the size of the
    /// point: `ratio` is the size of the prices over that of the columns.
    fn factor(&mut self, reg: f64, ratio: f64, clock: &Clock) -> Result<(), Stop> {
        self.k.factor(&self.d, &self.e, (reg * ratio, reg / ratio), clock)
    }

    fn solve(&mut self, b: &[f64]) -> Vec<f64> {
        if self.proximal {
            let mut v = b.to_vec();
            self.k.solve(&mut v);
            return v;
        }
        self.k.refined(&self.s.p, &self.d, &self.e, b, 8)
    }

    fn residuals(&self, v: &State) -> (Residuals, Vec<f64>, Vec<f64>, f64) {
        let p = &self.s.p;
        let (n, m) = (p.n, p.m);
        let mut ax = vec![0.0; m];
        p.at.dots(&v.w[..n], &mut ax);
        let mut g = vec![0.0; n + m];
        let mut reduced = vec![0.0; n];
        let mut xqx = 0.0;
        for j in 0..n {
            let qx = p.q.dot(j, &v.w);
            xqx += qx * v.w[j];
            reduced[j] = qx + p.c[j] - p.a.dot(j, &v.y);
            g[j] = reduced[j] - v.zl[j] + v.zu[j];
        }
        for i in 0..m {
            if !self.b.equal[i] {
                g[n + i] = v.y[i] - v.zl[n + i] + v.zu[n + i];
            }
        }
        let gap = |has: f64, r: f64| if has.is_finite() { r } else { 0.0 };
        let r = Residuals {
            g,
            row: (0..m).map(|i| v.w[n + i] - ax[i]).collect(),
            lo: (0..n + m).map(|k| gap(self.b.lo[k], v.w[k] - self.b.lo[k] - v.sl[k])).collect(),
            hi: (0..n + m).map(|k| gap(self.b.hi[k], self.b.hi[k] - v.w[k] - v.su[k])).collect(),
        };
        (r, ax, reduced, xqx)
    }

    /// Newton direction for the complementarity targets `cl`, `cu`.
    fn direction(&mut self, v: &State, r: Option<&Residuals>, cl: &[f64], cu: &[f64]) -> State {
        let (n, m) = (self.s.p.n, self.s.p.m);
        let zero = vec![0.0; n + m];
        let (g, row, lo, hi): (&[f64], &[f64], &[f64], &[f64]) = match r {
            Some(r) => (&r.g, &r.row, &r.lo, &r.hi),
            None => (&zero, &zero[..m], &zero, &zero),
        };
        let bounds = self.b.clone();
        let (has_l, has_u) = (&bounds.lo, &bounds.hi);
        let mut rhs: Vec<f64> = (0..n + m)
            .map(|k| {
                let mut t = -g[k];
                if has_l[k].is_finite() {
                    t += (cl[k] - v.zl[k] * lo[k]) / v.sl[k];
                }
                if has_u[k].is_finite() {
                    t -= (cu[k] - v.zu[k] * hi[k]) / v.su[k];
                }
                t
            })
            .collect();
        let slack: Vec<f64> = rhs[n..].to_vec();
        for i in 0..m {
            rhs[n + i] = if self.b.equal[i] { row[i] } else { row[i] + slack[i] * self.e[i] };
        }
        let t = self.solve(&rhs);
        let mut out = State { w: t.clone(), y: t[n..].iter().map(|v| -v).collect(), sl: zero.clone(), su: zero.clone(), zl: zero.clone(), zu: zero.clone() };
        for i in 0..m {
            out.w[n + i] = if self.b.equal[i] {
                0.0
            } else if self.e[i] < 1.0 {
                (slack[i] + t[n + i]) * self.e[i]
            } else {
                self.s.p.at.dot(i, &t) - row[i]
            };
        }
        for k in 0..n + m {
            if has_l[k].is_finite() {
                out.sl[k] = out.w[k] + lo[k];
                out.zl[k] = (cl[k] - v.zl[k] * out.sl[k]) / v.sl[k];
            }
            if has_u[k].is_finite() {
                out.su[k] = hi[k] - out.w[k];
                out.zu[k] = (cu[k] - v.zu[k] * out.su[k]) / v.su[k];
            }
        }
        out
    }
}

/// Largest steps that keep slacks and multipliers nonnegative, at most 1.
fn reach(v: &State, d: &State, b: &Bounds) -> (f64, f64) {
    let (mut p, mut q) = (1.0f64, 1.0f64);
    for k in 0..v.w.len() {
        for (has, s, ds, z, dz) in [(b.lo[k], v.sl[k], d.sl[k], v.zl[k], d.zl[k]), (b.hi[k], v.su[k], d.su[k], v.zu[k], d.zu[k])] {
            if has.is_finite() {
                if ds < 0.0 {
                    p = p.min(-s / ds);
                }
                if dz < 0.0 {
                    q = q.min(-z / dz);
                }
            }
        }
    }
    (p, q)
}

fn add(v: &mut State, d: &State, p: f64, q: f64) {
    for (v, d, a) in [(&mut v.w, &d.w, p), (&mut v.sl, &d.sl, p), (&mut v.su, &d.su, p), (&mut v.y, &d.y, q), (&mut v.zl, &d.zl, q), (&mut v.zu, &d.zu, q)] {
        for (v, d) in v.iter_mut().zip(d) {
            *v += a * d;
        }
    }
}

fn complement(v: &State, b: &Bounds) -> (f64, usize) {
    let (mut sum, mut count) = (0.0, 0);
    for k in 0..v.w.len() {
        if b.lo[k].is_finite() {
            sum += v.sl[k] * v.zl[k];
            count += 1;
        }
        if b.hi[k].is_finite() {
            sum += v.su[k] * v.zu[k];
            count += 1;
        }
    }
    (sum, count)
}

/// Mehrotra's start: least-norm points, moved until slacks and prices are at
/// least `floor`.
fn start(y: &mut System, floor: (f64, f64), clock: &Clock) -> Result<State, Stop> {
    let s = y.s;
    let (n, m) = (s.p.n, s.p.m);
    let bounded = |k: usize, b: &Bounds| b.lo[k].is_finite() || b.hi[k].is_finite();
    for k in 0..n + m {
        let v = if bounded(k, &y.b) { 1.0 } else { 1e-6 };
        if k < n {
            y.d[k] = v;
        } else {
            y.e[k - n] = if y.b.equal[k - n] { 0.0 } else { 1.0 };
        }
    }
    y.factor(1e-8, 1.0, clock)?;
    let near = |k: usize, b: &Bounds| 0.0f64.max(b.lo[k]).min(b.hi[k]);
    let mut rhs = vec![0.0; n + m];
    for j in 0..n {
        rhs[j] = y.d[j] * near(j, &y.b) - s.p.c[j];
    }
    for i in 0..m {
        rhs[n + i] = if y.b.equal[i] { s.p.bl[i] } else { near(n + i, &y.b) };
    }
    let v = y.solve(&rhs);
    let mut w = v[..n].to_vec();
    w.extend((0..m).map(|i| if y.b.equal[i] { s.p.bl[i] } else { s.p.at.dot(i, &v) }));
    let mut rhs = vec![0.0; n + m];
    for j in 0..n {
        rhs[j] = s.p.c[j] + s.p.q.dot(j, &w);
    }
    let prices = y.solve(&rhs)[n..].to_vec();
    let reduced = s.p.reduced(&w[..n], &prices);
    let mut v = State { w, y: prices, sl: vec![0.0; n + m], su: vec![0.0; n + m], zl: vec![0.0; n + m], zu: vec![0.0; n + m] };
    let (mut dp, mut dd) = (0.0f64, 0.0f64);
    for k in 0..n + m {
        let z = if k < n { reduced[k] } else { v.y[k - n] };
        let (l, u) = (y.b.lo[k].is_finite(), y.b.hi[k].is_finite());
        if l {
            v.sl[k] = v.w[k] - y.b.lo[k];
            v.zl[k] = if u { 0.5 * z } else { z };
            dp = dp.max(-1.5 * v.sl[k]);
            dd = dd.max(-1.5 * v.zl[k]);
        }
        if u {
            v.su[k] = y.b.hi[k] - v.w[k];
            v.zu[k] = if l { -0.5 * z } else { -z };
            dp = dp.max(-1.5 * v.su[k]);
            dd = dd.max(-1.5 * v.zu[k]);
        }
    }
    let shift = |v: &mut State, b: &Bounds, dp: f64, dd: f64| {
        for k in 0..n + m {
            if b.lo[k].is_finite() {
                v.sl[k] += dp;
                v.zl[k] += dd;
            }
            if b.hi[k].is_finite() {
                v.su[k] += dp;
                v.zu[k] += dd;
            }
        }
    };
    shift(&mut v, &y.b, dp, dd);
    let (sum, _) = complement(&v, &y.b);
    let slack: f64 = v.sl.iter().chain(&v.su).sum();
    let price: f64 = v.zl.iter().chain(&v.zu).sum();
    let more = |a: f64, b: f64| if b > 0.0 && a > 0.0 { 0.5 * a / b } else { 0.0 };
    shift(&mut v, &y.b, more(sum, price).max(floor.0), more(sum, slack).max(floor.1));
    Ok(v)
}

/// `Err` means that nothing was found: no time for the first factor, or a factor
/// too expensive for a useful number of iterations.
pub fn solve(s: &Scaled, clock: &Clock, goal: f64) -> Result<Run, Stop> {
    let p = &s.p;
    let (n, m) = (p.n, p.m);
    let k = Kkt::new(p, CAP, clock)?;
    let (nnz, flops) = (k.ldl.nnz, k.ldl.flops);
    let mut run = Run { nnz, flops, ..Run::default() };
    // With fewer iterations a first-order method gets further.
    if 16.0 * seconds(flops, nnz) > clock.left() {
        return Err(Stop::Fill);
    }
    let equal: Vec<bool> = (0..m).map(|i| p.bl[i] == p.bu[i]).collect();
    let side = |v: &[f64], free: f64| v.iter().zip(&equal).map(|(v, &e)| if e { free } else { *v }).collect::<Vec<f64>>();
    let b = Rc::new(Bounds {
        lo: p.l.iter().copied().chain(side(&p.bl, f64::NEG_INFINITY)).collect(),
        hi: p.u.iter().copied().chain(side(&p.bu, f64::INFINITY)).collect(),
        equal: equal.clone(),
    });
    let mut y = System { s, k, b, d: vec![0.0; n], e: vec![0.0; m], proximal: false };
    let linear = p.q.val.iter().all(|&v| v == 0.0);
    let correctors = match flops / nnz.max(1) as f64 {
        r if r > 500.0 => 3,
        r if r > 100.0 => 2,
        _ => 1,
    };
    let mut best = f64::INFINITY;
    let mut witness = (usize::MAX, f64::INFINITY);
    // Prices that must grow by orders of magnitude keep the steps short, so a
    // stalled run starts again from larger slacks and prices.
    for (round, floor) in STARTS.into_iter().enumerate() {
        let patience = if round == 0 { 4 } else { 8 };
        let Ok(mut v) = start(&mut y, floor, clock) else { break };
        let (mut least, mut top, mut stale, mut short, mut careful) = (f64::INFINITY, f64::INFINITY, 0, 0, false);
        let (mut reg, mut slow) = (1e-8f64, 0);
        y.proximal = false;
        loop {
            let (r, ax, reduced, xqx) = y.residuals(&v);
            let errors = s.errors(&v.w[..n], &v.y, &ax, &reduced, xqx);
            let merit = errors.merit();
            run.trace.push((clock.elapsed(), errors.objective));
            if merit < 0.9 * top {
                (top, stale) = (merit, 0);
            }
            if merit < best {
                best = merit;
                run.point = Some((Point { x: v.w[..n].to_vec(), y: v.y.clone() }, errors));
            }
            // Late points lie on the boundary up to rounding. An earlier one can have
            // all reduced costs on the right side at the price of a larger gap.
            if merit < 1e-6 {
                let score = (s.exposed(&v.y, &reduced), merit);
                if score.0 < witness.0 || (score.0 == witness.0 && score.1 < witness.1) {
                    witness = score;
                    run.witness = Some(Point { x: v.w[..n].to_vec(), y: v.y.clone() });
                }
            }
            let (sum, count) = complement(&v, &y.b);
            if merit > 0.9 * top && (sum > 0.9 * least || top < 1e-7) {
                stale += 1;
            }
            least = least.min(sum);
            let done = best <= goal || stale > 10 || (stale > 3 && best < 1e-8) || short > patience;
            if done || !sum.is_finite() || run.iterations >= 1000 || clock.over() {
                break;
            }
            run.iterations += 1;
            let mu = if count > 0 { sum / count as f64 } else { 0.0 };
            let curve = |k: usize, v: &State, b: &Bounds| {
                let low = if b.lo[k].is_finite() { v.zl[k] / v.sl[k] } else { 0.0 };
                low + if b.hi[k].is_finite() { v.zu[k] / v.su[k] } else { 0.0 }
            };
            for j in 0..n {
                y.d[j] = curve(j, &v, &y.b).min(1e20);
            }
            for i in 0..m {
                y.e[i] = if equal[i] { 0.0 } else { 1.0 / curve(n + i, &v, &y.b).max(1e-20) };
            }
            let size = |v: &[f64]| v.iter().fold(1.0f64, |a, v| a.max(v.abs()));
            let ratio = (size(&v.y) / size(&v.w[..n])).clamp(1e-6, 1e6);
            y.proximal = slow >= SLOW && merit > NEAR;
            if y.factor(if y.proximal { reg.max(1e-7) } else { reg }, ratio, clock).is_err() {
                break;
            }
            run.factors += 1;
            let product = |v: &State| -> (Vec<f64>, Vec<f64>) {
                (v.sl.iter().zip(&v.zl).map(|(a, b)| -a * b).collect(), v.su.iter().zip(&v.zu).map(|(a, b)| -a * b).collect())
            };
            let (mut cl, mut cu) = product(&v);
            let steps = |v: &State, d: &State, b: &Bounds| {
                let (a, c) = reach(v, d, b);
                if linear {
                    (a, c)
                } else {
                    (a.min(c), a.min(c))
                }
            };
            let mut d;
            if count == 0 {
                d = y.direction(&v, Some(&r), &cl, &cu);
            } else {
                let affine = y.direction(&v, Some(&r), &cl, &cu);
                let (a, c) = steps(&v, &affine, &y.b);
                let mut after = 0.0;
                for k in 0..n + m {
                    after += (v.sl[k] + a * affine.sl[k]) * (v.zl[k] + c * affine.zl[k]);
                    after += (v.su[k] + a * affine.su[k]) * (v.zu[k] + c * affine.zu[k]);
                }
                let ratio = (after / sum).clamp(0.0, 1.0);
                let sigma = if careful { 0.5 } else { (ratio * ratio * ratio).max(1e-6) };
                let target = sigma * mu;
                for k in 0..n + m {
                    cl[k] = if y.b.lo[k].is_finite() { target - affine.sl[k] * affine.zl[k] } else { 0.0 };
                    cu[k] = if y.b.hi[k].is_finite() { target - affine.su[k] * affine.zu[k] } else { 0.0 };
                }
                // The corrector gets the weight that allows the longest step
                // (Colombo and Gondzio 2008).
                let bounds = y.b.clone();
                let weigh = |d: &State, extra: &State, from: f64| -> (State, f64) {
                    let (mut best, mut out) = (-1.0, d.clone());
                    for t in 0..9 {
                        let weight = 1.0 - (1.0 - from) * t as f64 / 8.0;
                        let mut trial = d.clone();
                        add(&mut trial, extra, weight, weight);
                        let (a, c) = steps(&v, &trial, &bounds);
                        if a.min(c) + 0.1 * a.max(c) > best + 0.01 {
                            (best, out) = (a.min(c) + 0.1 * a.max(c), trial);
                        }
                        if a.min(c) > 0.9 {
                            break;
                        }
                    }
                    (out, best)
                };
                let extra = y.direction(&v, None, &cl, &cu);
                let mut reached;
                (d, reached) = weigh(&affine, &extra, (a * c).min(0.9));
                for _ in 0..correctors {
                    let (a, c) = steps(&v, &d, &y.b);
                    if a.min(c) > 0.95 {
                        break;
                    }
                    let (ta, tc) = ((1.08 * a + 0.08).min(1.0), (1.08 * c + 0.08).min(1.0));
                    let fix = |s: f64, ds: f64, z: f64, dz: f64| {
                        let t = (s + ta * ds) * (z + tc * dz);
                        let near = t.clamp(0.1 * target, 10.0 * target);
                        (near - t).max(-10.0 * target)
                    };
                    let el: Vec<f64> = (0..n + m).map(|k| fix(v.sl[k], d.sl[k], v.zl[k], d.zl[k])).collect();
                    let eu: Vec<f64> = (0..n + m).map(|k| fix(v.su[k], d.su[k], v.zu[k], d.zu[k])).collect();
                    let extra = y.direction(&v, None, &el, &eu);
                    let (trial, next) = weigh(&d, &extra, 0.1);
                    if next < reached + 0.02 {
                        break;
                    }
                    (d, reached) = (trial, next);
                }
            }
            let (mut a, mut c) = steps(&v, &d, &y.b);
            if !linear {
                // Different steps leave `(a - c) Q dx` in the dual residual.
                let (p1, d1) = reach(&v, &d, &y.b);
                let bend = (0..n).map(|j| p.q.dot(j, &d.w).abs()).fold(0.0, f64::max) * (p1 - d1).abs();
                let now = r.g.iter().fold(0.0f64, |a, v| a.max(v.abs()));
                if bend <= (now * 0.1f64.max(0.5 * p1.min(d1))).max(0.01 * mu) {
                    (a, c) = (p1, d1);
                }
            }
            let keep = |t: f64| if t < 1.0 { t * 0.9f64.max(1.0 - mu).min(0.9995) } else { 1.0 };
            (a, c) = (keep(a), keep(c));
            if slow < SLOW {
                slow = if a.min(c) < SHORT && merit > NEAR { slow + 1 } else { 0 };
                if slow == SLOW {
                    short = 0;
                }
            }
            careful = a.min(c) < 0.1 && !careful;
            short = if a.min(c) < 0.1 { short + 1 } else { short / 2 };
            if a.max(c) < 1e-4 {
                reg = (reg * 10.0f64).min(1e-5);
            } else if a.min(c) > 0.5 {
                reg = (reg * 0.3).max(1e-8);
            }
            add(&mut v, &d, a, c);
        }
        if best <= ENOUGH || (best <= 1e-6 && short == 0) || clock.over() || run.iterations >= 1000 {
            break;
        }
    }
    run.finished = !clock.over();
    Ok(run)
}
