//! PDLP: restarted primal-dual hybrid gradient without any factorisation
//! (Applegate, Diaz, Hinder, Lu, Lubin, O'Donoghue and Schudy 2021), with
//! adaptive steps, primal weight updates and restarts to the average iterate.
//!
//! For a quadratic objective the gradient `Qx` enters the primal step as in
//! Condat (2013) and Vu (2013), and `Q` shortens the step. PDQP (Lu and Yang
//! 2023) also adds momentum to that gradient, which is left out. Restarts
//! follow the KKT error, not the normalised duality gap.
use super::form::{Errors, Point, Run, Scaled};
use crate::util::Clock;

const CHECK: usize = 40;

/// Point with its products, so that averages need no extra multiplications.
#[derive(Clone)]
struct Iterate {
    x: Vec<f64>,
    y: Vec<f64>,
    ax: Vec<f64>,
    qx: Vec<f64>,
    aty: Vec<f64>,
}

impl Iterate {
    fn new(s: &Scaled, x: Vec<f64>, y: Vec<f64>) -> Self {
        let p = &s.p;
        let mut t = Self { ax: vec![0.0; p.m], qx: vec![0.0; p.n], aty: vec![0.0; p.n], x, y };
        p.at.dots(&t.x, &mut t.ax);
        p.q.dots(&t.x, &mut t.qx);
        p.a.dots(&t.y, &mut t.aty);
        t
    }
    fn parts(&mut self) -> [&mut Vec<f64>; 5] {
        [&mut self.x, &mut self.y, &mut self.ax, &mut self.qx, &mut self.aty]
    }
    fn errors(&self, s: &Scaled) -> Errors {
        let r: Vec<f64> = (0..s.p.n).map(|j| self.qx[j] + s.p.c[j] - self.aty[j]).collect();
        s.errors(&self.x, &self.y, &self.ax, &r, self.x.iter().zip(&self.qx).map(|(a, b)| a * b).sum())
    }
}

/// Weighted KKT error in the scaled norms, the potential that restarts must reduce.
fn potential(s: &Scaled, t: &Iterate, weight: f64) -> f64 {
    let p = &s.p;
    let (mut row, mut col, mut low, mut high) = (0.0, 0.0, 0.0, 0.0);
    for i in 0..p.m {
        let out = (p.bl[i] - t.ax[i]).max(t.ax[i] - p.bu[i]).max(0.0);
        row += out * out;
        let side = if t.y[i] > 0.0 { p.bl[i] } else { p.bu[i] };
        if t.y[i] != 0.0 {
            low += t.y[i] * side;
        }
    }
    for j in 0..p.n {
        let r = t.qx[j] + p.c[j] - t.aty[j];
        let side = if r > 0.0 { p.l[j] } else { p.u[j] };
        if side.is_finite() {
            low += r * side;
        } else {
            col += r * r;
        }
        low -= 0.5 * t.x[j] * t.qx[j];
        high += t.x[j] * (p.c[j] + 0.5 * t.qx[j]);
    }
    (weight * row + col / weight + (high - low) * (high - low) / (1.0 + high.abs() + low.abs())).sqrt()
}

pub fn solve(s: &Scaled, clock: &Clock, goal: f64) -> Run {
    let p = &s.p;
    let (n, m) = (p.n, p.m);
    let mut run = Run::default();
    let norm = |v: &[f64]| v.iter().map(|v| v * v).sum::<f64>().sqrt();
    let inside = |v: f64, l: f64, u: f64| v.max(l).min(u);
    let x: Vec<f64> = (0..n).map(|j| inside(0.0, p.l[j], p.u[j])).collect();
    let mut now = Iterate::new(s, x, vec![0.0; m]);
    let sides: Vec<f64> = (0..m).map(|i| if p.bl[i].is_finite() { p.bl[i] } else { p.bu[i] }).collect();
    let (cn, bn) = (norm(&p.c), norm(&sides));
    let mut weight = if cn > 0.0 && bn > 0.0 { cn / bn } else { 1.0 };
    let top = p.a.val.iter().chain(&p.q.val).fold(0.0f64, |a, v| a.max(v.abs()));
    let mut step = if top > 0.0 { 1.0 / top } else { 1.0 };
    let mut origin = now.clone();
    let mut sum = Iterate::new(s, vec![0.0; n], vec![0.0; m]);
    let (mut total, mut length) = (0.0, 0usize);
    let (mut first, mut previous) = (potential(s, &now, weight), f64::INFINITY);
    let mut best = f64::INFINITY;
    let mut next = now.clone();
    loop {
        // One step of accepted length. A rejected trial costs one iteration too.
        loop {
            run.iterations += 1;
            let (tau, sigma) = (step / weight, step * weight);
            for j in 0..n {
                next.x[j] = inside(now.x[j] - tau * (now.qx[j] + p.c[j] - now.aty[j]), p.l[j], p.u[j]);
            }
            p.at.dots(&next.x, &mut next.ax);
            p.q.dots(&next.x, &mut next.qx);
            for i in 0..m {
                let t = now.y[i] / sigma - (2.0 * next.ax[i] - now.ax[i]);
                next.y[i] = sigma * (t - inside(t, -p.bu[i], -p.bl[i]));
            }
            p.a.dots(&next.y, &mut next.aty);
            let (mut dx, mut dy, mut cross, mut bend) = (0.0, 0.0, 0.0, 0.0);
            for j in 0..n {
                let d = next.x[j] - now.x[j];
                dx += d * d;
                cross += d * (next.aty[j] - now.aty[j]);
                bend += d * (next.qx[j] - now.qx[j]);
            }
            for i in 0..m {
                let d = next.y[i] - now.y[i];
                dy += d * d;
            }
            let hard = 2.0 * cross.abs() + bend.max(0.0);
            let limit = if hard > 0.0 { (weight * dx + dy / weight) / hard } else { f64::INFINITY };
            let used = step;
            let k = run.iterations as f64 + 1.0;
            step = ((1.0 - k.powf(-0.3)) * limit).min((1.0 + k.powf(-0.6)) * step).clamp(1e-12, 1e12);
            if used <= limit {
                std::mem::swap(&mut now, &mut next);
                for (a, b) in sum.parts().into_iter().zip(now.parts()) {
                    for (a, b) in a.iter_mut().zip(b.iter()) {
                        *a += used * b;
                    }
                }
                total += used;
                length += 1;
                break;
            }
            if clock.over() {
                break;
            }
        }
        let late = clock.over();
        if !(late || length % CHECK == 0) || length == 0 && !late {
            continue;
        }
        let mut average = sum.clone();
        for part in average.parts() {
            part.iter_mut().for_each(|v| *v /= if total > 0.0 { total } else { 1.0 });
        }
        for t in [&now, &average] {
            let e = t.errors(s);
            if e.merit() < best && total > 0.0 {
                best = e.merit();
                run.trace.push((clock.elapsed(), e.objective));
                run.point = Some((Point { x: t.x.clone(), y: t.y.clone() }, e));
            }
        }
        if best <= goal {
            run.finished = true;
            break;
        }
        if late {
            break;
        }
        let (a, b) = (potential(s, &now, weight), potential(s, &average, weight));
        let candidate = a.min(b);
        let restart = candidate <= 0.2 * first
            || (candidate <= 0.8 * first && candidate > previous)
            || length as f64 >= 0.36 * run.iterations as f64;
        previous = candidate;
        if restart {
            if b < a {
                // Products are taken afresh, so rounding errors do not pile up.
                now = Iterate::new(s, average.x, average.y);
            }
            let far = |a: &[f64], b: &[f64]| a.iter().zip(b).map(|(a, b)| (a - b) * (a - b)).sum::<f64>().sqrt();
            let (dx, dy) = (far(&now.x, &origin.x), far(&now.y, &origin.y));
            if dx > 1e-10 && dy > 1e-10 {
                weight = (0.5 * (dy / dx).ln() + 0.5 * weight.ln()).exp().clamp(1e-8, 1e8);
            }
            origin = now.clone();
            sum.parts().into_iter().for_each(|v| v.fill(0.0));
            (total, length) = (0.0, 0);
            first = potential(s, &now, weight);
            previous = f64::INFINITY;
        }
    }
    run
}
