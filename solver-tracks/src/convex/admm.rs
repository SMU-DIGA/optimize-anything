//! OSQP: operator splitting with one factorisation for many iterations
//! (Stellato, Banjac, Goulart, Bemporad and Boyd 2020), with step sizes per
//! row, adaptive `rho` and solution polishing.
//!
//! Column bounds are not extra rows here. Their penalty goes to the diagonal
//! of the same quasi-definite system that the interior point method uses.
//! `rho` changes after iteration counts, not times, so runs are repeatable.
use super::form::{Point, Run, Scaled};
use super::ipm::{seconds, CAP};
use super::kkt::Kkt;
use super::ldl::Stop;
use crate::util::Clock;

const SIGMA: f64 = 1e-6;
const RELAX: f64 = 1.6;
const CHECK: usize = 25;

struct Work<'a> {
    s: &'a Scaled,
    k: Kkt,
    /// Penalties of the columns and rows over `rho`, 0 for a free column.
    cols: Vec<f64>,
    rows: Vec<f64>,
}

impl Work<'_> {
    fn factor(&mut self, rho: f64, clock: &Clock) -> Result<(), Stop> {
        let d: Vec<f64> = self.cols.iter().map(|w| w * rho).collect();
        let e: Vec<f64> = self.rows.iter().map(|w| 1.0 / (w * rho)).collect();
        // The factor wants a positive share of the diagonal as its safeguard.
        let share = 0.5 * e.iter().copied().fold(1.0, f64::min);
        let e: Vec<f64> = e.iter().map(|v| v - share).collect();
        self.k.factor(&d, &e, (SIGMA, share), clock)
    }

    /// Solves for the point whose active sides are those that the prices name.
    fn polish(&mut self, x: &[f64], y: &[f64], w: &[f64], clock: &Clock) -> Result<Point, Stop> {
        let p = &self.s.p;
        const OUT: f64 = 1e16;
        let mut start = Point { x: x.to_vec(), y: y.to_vec() };
        let (mut d, mut e) = (vec![0.0; p.n], vec![0.0; p.m]);
        let mut rhs = vec![0.0; p.n + p.m];
        for j in 0..p.n {
            // A price beyond the distance to the side marks an active side.
            if p.l[j] == p.u[j] || x[j] - p.l[j] < w[j] || p.u[j] - x[j] < -w[j] {
                start.x[j] = if x[j] - p.l[j] < w[j] { p.l[j] } else { p.u[j] };
                d[j] = OUT;
            }
        }
        for i in 0..p.m {
            let v = p.at.dot(i, x);
            let side = if p.bl[i] == p.bu[i] || v - p.bl[i] < y[i] {
                p.bl[i]
            } else if p.bu[i] - v < -y[i] {
                p.bu[i]
            } else {
                (start.y[i], e[i]) = (0.0, OUT);
                continue;
            };
            rhs[p.n + i] = side - p.at.dot(i, &start.x);
        }
        for (j, r) in p.reduced(&start.x, &start.y).into_iter().enumerate() {
            rhs[j] = if d[j] == 0.0 { -r } else { 0.0 };
        }
        self.k.factor(&d, &e, (1e-7, 1e-7), clock)?;
        let t = self.k.refined(p, &d, &e, &rhs, 10);
        for (x, t) in start.x.iter_mut().zip(&t) {
            *x += t;
        }
        for (y, t) in start.y.iter_mut().zip(&t[p.n..]) {
            *y -= t;
        }
        for i in 0..p.m {
            if e[i] != 0.0 {
                start.y[i] = 0.0;
            }
        }
        Ok(start)
    }
}

/// Starts at the point of the box nearest to zero.
pub fn solve(s: &Scaled, clock: &Clock, goal: f64) -> Result<Run, Stop> {
    let p = &s.p;
    let (n, m) = (p.n, p.m);
    let k = Kkt::new(p, CAP, clock)?;
    let (nnz, flops) = (k.ldl.nnz, k.ldl.flops);
    let mut run = Run { nnz, flops, ..Run::default() };
    if 2.0 * seconds(flops, nnz) > clock.left() {
        return Err(Stop::Fill);
    }
    let weight = |l: f64, u: f64| {
        if l == u {
            1e3
        } else if l.is_finite() || u.is_finite() {
            1.0
        } else {
            0.0
        }
    };
    let mut k = Work {
        s,
        k,
        cols: (0..n).map(|j| weight(p.l[j], p.u[j])).collect(),
        rows: (0..m).map(|i| weight(p.bl[i], p.bu[i])).collect(),
    };
    let mut rho = 0.1;
    let inside = |v: f64, l: f64, u: f64| v.max(l).min(u);
    // `w` and `y` are prices in the sign of the checker, `v` and `z` lie in the box and the rows.
    let mut x: Vec<f64> = (0..n).map(|j| inside(0.0, p.l[j], p.u[j])).collect();
    let mut y = vec![0.0; m];
    let mut w = vec![0.0; n];
    let mut v = x.clone();
    let mut z: Vec<f64> = (0..m).map(|i| inside(p.at.dot(i, &x), p.bl[i], p.bu[i])).collect();
    if k.factor(rho, clock).is_err() {
        return Ok(run);
    }
    run.factors = 1;
    // Work of a new factor in units of iterations.
    let patience = ((flops / nnz.max(1) as f64 / 8.0) as usize).clamp(CHECK, 2000).div_ceil(CHECK) * CHECK;
    let (mut best, mut polished, mut wait, mut last) = (f64::INFINITY, f64::INFINITY, patience, 0);
    let mut b = vec![0.0; n + m];
    loop {
        for j in 0..n {
            b[j] = SIGMA * x[j] - p.c[j] + rho * k.cols[j] * v[j] + w[j];
        }
        for i in 0..m {
            b[n + i] = z[i] + y[i] / (rho * k.rows[i]);
        }
        k.k.solve(&mut b);
        for j in 0..n {
            let r = rho * k.cols[j];
            x[j] = RELAX * b[j] + (1.0 - RELAX) * x[j];
            if r > 0.0 {
                let t = RELAX * b[j] + (1.0 - RELAX) * v[j];
                v[j] = inside(t - w[j] / r, p.l[j], p.u[j]);
                w[j] -= r * (t - v[j]);
            } else {
                v[j] = x[j];
            }
        }
        for i in 0..m {
            let r = rho * k.rows[i];
            let t = z[i] + RELAX * (b[n + i] + y[i]) / r;
            z[i] = inside(t - y[i] / r, p.bl[i], p.bu[i]);
            y[i] -= r * (t - z[i]);
        }
        run.iterations += 1;
        let late = clock.over();
        if run.iterations % CHECK != 0 && !late {
            continue;
        }
        let errors = s.measure(&v, &y);
        let merit = errors.merit();
        let mut keep = |point: Point, errors: super::form::Errors, best: &mut f64| {
            if errors.merit() < *best {
                *best = errors.merit();
                run.trace.push((clock.elapsed(), errors.objective));
                run.point = Some((point, errors));
            }
        };
        keep(Point { x: v.clone(), y: y.clone() }, errors, &mut best);
        if late {
            break;
        }
        if best <= goal || !merit.is_finite() {
            run.finished = true;
            break;
        }
        let mut refactor = false;
        if merit < 0.1 * polished && merit < 1e-2 {
            polished = merit;
            let Ok(point) = k.polish(&v, &y, &w, clock) else { break };
            let errors = s.measure(&point.x, &point.y);
            keep(point, errors, &mut best);
            refactor = true;
        }
        if run.iterations >= last + wait {
            last = run.iterations;
            let (mut gap, mut rough, mut size, mut slope) = (0.0f64, 0.0f64, 1e-10f64, 1e-10f64);
            for i in 0..m {
                let a = p.at.dot(i, &x);
                gap = gap.max((a - z[i]).abs());
                size = size.max(a.abs()).max(z[i].abs());
            }
            for j in 0..n {
                gap = gap.max((x[j] - v[j]).abs());
                size = size.max(x[j].abs());
                let (q, a) = (p.q.dot(j, &x), p.a.dot(j, &y));
                rough = rough.max((q + p.c[j] - a - w[j]).abs());
                slope = slope.max(q.abs()).max(a.abs()).max(p.c[j].abs()).max(w[j].abs());
            }
            let next = (rho * ((gap / size) / (rough / slope).max(1e-300)).sqrt()).clamp(1e-6, 1e6);
            if next > 5.0 * rho || next < 0.2 * rho {
                rho = next;
                refactor = true;
                wait = (wait * 5 / 4).div_ceil(CHECK) * CHECK;
            }
        }
        if refactor {
            if k.factor(rho, clock).is_err() {
                break;
            }
            run.factors += 1;
        }
    }
    Ok(run)
}
