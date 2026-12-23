//! Trust-region minimisation with quadratic interpolation models, in the manner of Powell,
//! "The NEWUOA software for unconstrained optimization without derivatives" (2006) and "The
//! BOBYQA algorithm for bound constrained optimization without derivatives" (2009).
//!
//! Kept: 2 D + 1 points, models by the least change of the Hessian in the Frobenius norm, two
//! radii, geometry steps from Lagrange functions. Simplified: the interpolation system is solved
//! anew in every iteration instead of updating its inverse, which is cheap enough up to the
//! dimensions used here, and there is no second model with the least Hessian itself.
use super::linalg::{dot, Lu};
use super::{Eval, HIGH, LOW};
use crate::util::Rng;

/// Interpolation system in the coordinates `(y - centre) / radius`.
struct Frame {
    lu: Lu,
    s: Vec<Vec<f64>>,
}

impl Frame {
    fn new(points: &[Vec<f64>], centre: &[f64], radius: f64) -> Option<Self> {
        let (m, n) = (points.len(), centre.len());
        let s: Vec<Vec<f64>> =
            points.iter().map(|p| p.iter().zip(centre).map(|(p, c)| (p - c) / radius).collect()).collect();
        let k = m + n + 1;
        let mut a = vec![0.0; k * k];
        for i in 0..m {
            for j in 0..m {
                a[i * k + j] = 0.5 * dot(&s[i], &s[j]).powi(2);
            }
            a[i * k + m] = 1.0;
            a[m * k + i] = 1.0;
            for j in 0..n {
                a[i * k + m + 1 + j] = s[i][j];
                a[(m + 1 + j) * k + i] = s[i][j];
            }
        }
        Some(Self { lu: Lu::new(a, k)?, s })
    }

    /// Gradient at the centre and Hessian of the least quadratic with the given values.
    fn quadratic(&self, values: &[f64]) -> (Vec<f64>, Vec<f64>) {
        let (m, n) = (self.s.len(), self.s[0].len());
        let mut rhs = values.to_vec();
        rhs.resize(m + n + 1, 0.0);
        let x = self.lu.solve(&rhs);
        let mut h = vec![0.0; n * n];
        for (s, &w) in self.s.iter().zip(&x) {
            for i in 0..n {
                let f = w * s[i];
                h[i * n..][..n].iter_mut().zip(s).for_each(|(h, v)| *h += f * v);
            }
        }
        (x[m + 1..].to_vec(), h)
    }

    /// Values of all Lagrange functions at a point.
    fn lagrange(&self, d: &[f64]) -> Vec<f64> {
        let mut w: Vec<f64> = self.s.iter().map(|s| 0.5 * dot(s, d).powi(2)).collect();
        w.push(1.0);
        w.extend_from_slice(d);
        let mut x = self.lu.solve(&w);
        x.truncate(self.s.len());
        x
    }
}

fn times(h: &[f64], v: &[f64]) -> Vec<f64> {
    h.chunks_exact(v.len()).map(|r| dot(r, v)).collect()
}

fn model(g: &[f64], h: &[f64], d: &[f64]) -> f64 {
    dot(g, d) + 0.5 * dot(d, &times(h, d))
}

/// Approximate minimiser of the quadratic within the ball and the bounds: conjugate gradients
/// that fix a variable at its bound and start again, then turns along the boundary of the ball.
fn step(g: &[f64], h: &[f64], low: &[f64], high: &[f64], radius: f64) -> Vec<f64> {
    let n = g.len();
    let mut d = vec![0.0; n];
    let mut free: Vec<bool> = (0..n).map(|i| !(low[i] >= 0.0 && g[i] > 0.0 || high[i] <= 0.0 && g[i] < 0.0)).collect();
    let mut r: Vec<f64> = g.iter().map(|v| -v).collect();
    let small = 1e-10 * dot(g, g).sqrt();
    let mut boundary = false;
    'restart: for _ in 0..=n {
        let mask = |r: &[f64], free: &[bool]| -> Vec<f64> {
            r.iter().zip(free).map(|(&r, &f)| if f { r } else { 0.0 }).collect()
        };
        let mut p = mask(&r, &free);
        let mut rr = dot(&p, &p);
        for _ in 0..n {
            if rr.sqrt() <= small || !rr.is_finite() {
                break 'restart;
            }
            let hp = times(h, &p);
            let (curve, pp, dp, dd) = (dot(&p, &hp), dot(&p, &p), dot(&d, &p), dot(&d, &d));
            let ball = (-dp + (dp * dp + pp * (radius * radius - dd).max(0.0)).sqrt()) / pp;
            let mut t = if curve > 0.0 { (rr / curve).min(ball) } else { ball };
            boundary = t >= ball;
            let mut hit = None;
            for i in (0..n).filter(|&i| p[i] != 0.0) {
                let room = ((if p[i] > 0.0 { high[i] } else { low[i] } - d[i]) / p[i]).max(0.0);
                if room < t {
                    t = room;
                    hit = Some(i);
                }
            }
            for i in 0..n {
                d[i] += t * p[i];
                r[i] -= t * hp[i];
            }
            if let Some(i) = hit {
                d[i] = if p[i] > 0.0 { high[i] } else { low[i] };
                free[i] = false;
                boundary = false;
                continue 'restart;
            }
            if boundary {
                break 'restart;
            }
            let q = mask(&r, &free);
            let next = dot(&q, &q);
            p.iter_mut().zip(&q).for_each(|(p, q)| *p = q + next / rr * *p);
            rr = next;
        }
        break;
    }
    if boundary {
        for _ in 0..n.min(12) {
            // Turn in the plane of the step and the part of the gradient across it.
            let inside: Vec<f64> = (0..n).map(|i| if free[i] { d[i] } else { 0.0 }).collect();
            let fixed: Vec<f64> = (0..n).map(|i| if free[i] { 0.0 } else { d[i] }).collect();
            let dd = dot(&inside, &inside);
            let mut s: Vec<f64> = (0..n).map(|i| if free[i] { r[i] } else { 0.0 }).collect();
            let along = dot(&s, &inside) / dd.max(1e-300);
            s.iter_mut().zip(&inside).for_each(|(s, d)| *s -= along * d);
            let length = dot(&s, &s).sqrt();
            if !(length > 1e-6 * dot(&r, &r).sqrt() && dd > 0.0) {
                break;
            }
            s.iter_mut().for_each(|s| *s *= dd.sqrt() / length);
            let (hd, hs, hf) = (times(h, &inside), times(h, &s), times(h, &fixed));
            let slope = |v: &[f64]| dot(g, v) + dot(&hf, v);
            let (gd, gs) = (slope(&inside), slope(&s));
            let (a, b, c) = (dot(&inside, &hd), dot(&inside, &hs), dot(&s, &hs));
            let value = |t: f64| {
                let (y, x) = t.sin_cos();
                x * gd + y * gs + 0.5 * (x * x * a + y * y * c) + x * y * b
            };
            let fits = |t: f64| {
                let (y, x) = t.sin_cos();
                (0..n).all(|i| !free[i] || (low[i]..=high[i]).contains(&(x * inside[i] + y * s[i])))
            };
            let best = (1..=40).map(|k| f64::from(k) * std::f64::consts::PI / 40.0 * 0.999).take_while(|&t| fits(t))
                .min_by(|&x, &y| value(x).total_cmp(&value(y)));
            let Some(mut t) = best.filter(|&t| value(t) < value(0.0)) else { break };
            let mut width = std::f64::consts::PI / 80.0;
            for _ in 0..12 {
                for u in [t - width, t + width] {
                    if u > 0.0 && fits(u) && value(u) < value(t) {
                        t = u;
                    }
                }
                width /= 2.0;
            }
            let gain = value(0.0) - value(t);
            let (y, x) = t.sin_cos();
            for i in (0..n).filter(|&i| free[i]) {
                d[i] = x * inside[i] + y * s[i];
            }
            let hd = times(h, &d);
            r = (0..n).map(|i| -g[i] - hd[i]).collect();
            if gain <= 1e-2 * model(g, h, &d).abs() {
                break;
            }
        }
    }
    (0..n).for_each(|i| d[i] = d[i].clamp(low[i], high[i]));
    d
}

fn gap(a: &[f64], b: &[f64]) -> f64 {
    a.iter().zip(b).map(|(a, b)| (a - b).powi(2)).sum::<f64>().sqrt()
}

/// Runs from `start` until the lower radius falls below `last`. False when the budget is over.
fn run(e: &mut Eval, start: &[f64], first: f64, last: f64) -> bool {
    let n = start.len();
    // The set grows with the evaluations up to a full quadratic in small dimensions. Larger sets
    // were slower and no better on the development functions.
    let most = ((n + 1) * (n + 2) / 2).min(70).max(2 * n + 1);
    let mut centre = start.to_vec();
    let (mut rho, mut delta) = (first, first);
    // A degenerate set is built again around the best point.
    for _ in 0..8 {
        let Some(y) = e.call(&mut centre) else { return false };
        let (mut points, mut values) = (vec![centre.clone()], vec![y]);
        for i in 0..2 * n {
            let mut x = points[0].clone();
            let (k, side) = (i % n, if i < n { 1.0 } else { -1.0 });
            x[k] += side * rho;
            if !(LOW..=HIGH).contains(&x[k]) {
                // Both points on the same side of the centre.
                x[k] = points[0][k] - side * 2.0 * rho;
            }
            let Some(y) = e.call(&mut x) else { return false };
            points.push(x);
            values.push(y);
        }
        let mut best = (0..values.len()).min_by(|&i, &j| values[i].total_cmp(&values[j])).unwrap_or(0);
        let mut y = values[best];
        let (mut g, mut h) = (vec![0.0; n], vec![0.0; n * n]);
        let mut at = points[best].clone();
        let mut fresh = true;
        let broken = loop {
            // Model around the best point: the old one plus the least change that interpolates.
            let radius = delta;
            let Some(frame) = Frame::new(&points, &at, radius) else { break true };
            if fresh {
                let rest: Vec<f64> = points.iter().zip(&values).map(|(p, v)| {
                    let d: Vec<f64> = p.iter().zip(&at).map(|(p, a)| p - a).collect();
                    (v - y - model(&g, &h, &d)).clamp(-1e200, 1e200)
                }).collect();
                let (dg, dh) = frame.quadratic(&rest);
                g.iter_mut().zip(&dg).for_each(|(g, d)| *g += d / radius);
                h.iter_mut().zip(&dh).for_each(|(h, d)| *h += d / radius / radius);
                if !g.iter().chain(&h).all(|v| v.is_finite()) {
                    break true;
                }
                fresh = false;
            }
            let low: Vec<f64> = at.iter().map(|x| LOW - x).collect();
            let high: Vec<f64> = at.iter().map(|x| HIGH - x).collect();
            let distance = |p: &[f64]| gap(p, &at);
            let d = step(&g, &h, &low, &high, delta);
            let length = dot(&d, &d).sqrt();
            let mut shrink = length < 0.5 * rho;
            let mut poor = shrink;
            if shrink {
                delta = (0.1 * delta).max(rho);
                if delta <= 1.5 * rho {
                    delta = rho;
                }
            } else {
                let expected = -model(&g, &h, &d);
                let mut x: Vec<f64> = at.iter().zip(&d).map(|(a, d)| a + d).collect();
                let Some(v) = e.call(&mut x) else { return false };
                let ratio = if expected > 0.0 { (y - v) / expected } else { -1.0 };
                delta = if ratio <= 0.1 { (0.5 * delta).min(length) }
                    else if ratio <= 0.7 { (0.5 * delta).max(length) }
                    else { (0.5 * delta).max(2.0 * length) }.min(HIGH - LOW);
                if delta <= 1.5 * rho {
                    delta = rho;
                }
                let scaled: Vec<f64> = d.iter().map(|d| d / radius).collect();
                let l = frame.lagrange(&scaled);
                let better = v < y;
                let score = |i: usize| {
                    let far = distance(&points[i]) / delta.max(rho);
                    l[i].abs() * far.max(1.0).powi(4)
                };
                let leave = (0..points.len()).filter(|&i| better || i != best).max_by(|&i, &j| score(i).total_cmp(&score(j)));
                let near = points.iter().map(|p| gap(p, &x)).fold(f64::INFINITY, f64::min);
                if points.len() < most && near > 0.1 * rho {
                    points.push(x.clone());
                    values.push(v);
                    fresh = true;
                    if better {
                        best = points.len() - 1;
                    }
                } else if let Some(leave) = leave.filter(|&i| l[i].abs() > 1e-6) {
                    points[leave] = x.clone();
                    values[leave] = v;
                    fresh = true;
                    if better {
                        best = leave;
                    }
                } else if better {
                    break true;
                }
                poor = ratio <= 0.1;
                shrink = poor && delta <= rho && length <= 2.0 * rho && ratio <= 0.0;
            }
            if fresh && values[best] < y {
                // Move the origin of the model to the new best point.
                let d: Vec<f64> = points[best].iter().zip(&at).map(|(p, a)| p - a).collect();
                g.iter_mut().zip(times(&h, &d)).for_each(|(g, v)| *g += v);
                at = points[best].clone();
                y = values[best];
                if !poor {
                    continue;
                }
            }
            if !poor {
                continue;
            }
            // The model was no help: improve the set where a point is far away.
            let distance = |p: &[f64]| gap(p, &at);
            let far = (0..points.len()).max_by(|&i, &j| distance(&points[i]).total_cmp(&distance(&points[j])));
            let far = far.filter(|&i| i != best && distance(&points[i]) > 2.0 * delta);
            if let Some(leave) = far {
                let reach = (0.1 * distance(&points[leave])).min(delta).max(rho);
                let Some(frame) = Frame::new(&points, &at, reach) else { break true };
                let mut unit = vec![0.0; points.len()];
                unit[leave] = 1.0;
                let (lg, lh) = frame.quadratic(&unit);
                let box_low: Vec<f64> = at.iter().map(|x| (LOW - x) / reach).collect();
                let box_high: Vec<f64> = at.iter().map(|x| (HIGH - x) / reach).collect();
                let minus = |v: &[f64]| v.iter().map(|x| -x).collect::<Vec<f64>>();
                let a = step(&lg, &lh, &box_low, &box_high, 1.0);
                let b = step(&minus(&lg), &minus(&lh), &box_low, &box_high, 1.0);
                let d = if model(&lg, &lh, &a).abs() > model(&lg, &lh, &b).abs() { a } else { b };
                if model(&lg, &lh, &d).abs() < 1e-8 {
                    break true;
                }
                let mut x: Vec<f64> = at.iter().zip(&d).map(|(a, d)| a + d * reach).collect();
                let Some(v) = e.call(&mut x) else { return false };
                points[leave] = x;
                values[leave] = v;
                fresh = true;
                if v < y {
                    let d: Vec<f64> = points[leave].iter().zip(&at).map(|(p, a)| p - a).collect();
                    g.iter_mut().zip(times(&h, &d)).for_each(|(g, v)| *g += v);
                    (best, y, at) = (leave, v, points[leave].clone());
                }
            } else if shrink {
                if rho <= last {
                    break false;
                }
                let next = if rho <= 16.0 * last { last } else if rho <= 250.0 * last { (rho * last).sqrt() } else { 0.1 * rho };
                delta = (0.5 * rho).max(next);
                rho = next;
            }
        };
        if !broken {
            return !e.over();
        }
        if values[best] <= e.best.1 {
            centre = at;
        } else {
            centre = e.best.0.clone();
        }
        rho = (rho * 0.5).max(last);
        delta = rho;
        if rho <= last {
            break;
        }
    }
    !e.over()
}

/// Local searches from the middle of the box and then from random points.
pub(crate) fn restarts(e: &mut Eval, rng: &mut Rng) {
    let mut start = vec![0.0; e.dimension];
    loop {
        let before = e.used;
        if !run(e, &start, 1.0, 1e-7) || e.used == before {
            return;
        }
        start.iter_mut().for_each(|x| *x = -4.0 + 8.0 * rng.unit());
    }
}
