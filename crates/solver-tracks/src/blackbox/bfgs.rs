//! Limited-memory BFGS (Liu and Nocedal 1989) with forward differences and bounds.
//! Simplified against L-BFGS-B (Byrd, Lu, Nocedal and Zhu 1995): the variables that the gradient
//! presses against a bound are fixed for the step, and the line search tests sufficient decrease
//! only. The memory is long, since evaluations cost more than arithmetic here.
//! A gradient costs D evaluations, so this pays in higher dimensions on smooth functions.
use super::linalg::dot;
use super::{Eval, HIGH, LOW};

/// Descends from `start` until the line search fails or the budget is over.
pub(crate) fn run(e: &mut Eval, start: &[f64]) {
    let n = start.len();
    let mut x = start.to_vec();
    let Some(mut y) = e.call(&mut x) else { return };
    let mut pairs: Vec<(Vec<f64>, Vec<f64>, f64)> = Vec::new();
    let mut last: Option<(Vec<f64>, Vec<f64>)> = None;
    let mut fresh = true;
    loop {
        let mut g = vec![0.0; n];
        for i in 0..n {
            let h = 1e-7 * if x[i] > 0.0 { -1.0 } else { 1.0 };
            let mut z = x.clone();
            z[i] += h;
            let step = z[i] - x[i];
            let Some(v) = e.call(&mut z) else { return };
            g[i] = (v - y) / step;
        }
        if !g.iter().all(|v| v.is_finite()) {
            return;
        }
        let mut push = None;
        if let Some((x0, g0)) = last.take() {
            let s: Vec<f64> = x.iter().zip(&x0).map(|(a, b)| a - b).collect();
            let q: Vec<f64> = g.iter().zip(&g0).map(|(a, b)| a - b).collect();
            let sq = dot(&s, &q);
            // Still nearly as steep: the step was too short to learn from, go on in its direction.
            if dot(&g, &s) < 0.9 * dot(&g0, &s) {
                push = Some(s.iter().map(|v| 2.0 * v).collect::<Vec<f64>>());
            }
            if sq > 1e-10 * (dot(&s, &s) * dot(&q, &q)).sqrt() {
                if pairs.len() == 100 {
                    pairs.remove(0);
                }
                pairs.push((s, q, sq));
            }
        }
        // Variables that the gradient presses against their bound stay there.
        let stuck: Vec<bool> = (0..n).map(|i| x[i] <= LOW && g[i] > 0.0 || x[i] >= HIGH && g[i] < 0.0).collect();
        let free: Vec<f64> = g.iter().zip(&stuck).map(|(&g, &s)| if s { 0.0 } else { g }).collect();
        let length = dot(&free, &free).sqrt();
        if length < 1e-12 {
            return;
        }
        let mut d: Vec<f64> = if pairs.is_empty() {
            free.iter().map(|g| -g / length).collect()
        } else {
            let mut d: Vec<f64> = free.iter().map(|v| -v).collect();
            let mut used = Vec::new();
            for (s, q, sq) in pairs.iter().rev() {
                let a = dot(s, &d) / sq;
                d.iter_mut().zip(q).for_each(|(d, q)| *d -= a * q);
                used.push(a);
            }
            let (_, q, sq) = &pairs[pairs.len() - 1];
            let scale = sq / dot(q, q);
            d.iter_mut().for_each(|d| *d *= scale);
            for ((s, q, sq), a) in pairs.iter().zip(used.iter().rev()) {
                let b = dot(q, &d) / sq;
                d.iter_mut().zip(s).for_each(|(d, s)| *d += (a - b) * s);
            }
            d.iter_mut().zip(&stuck).for_each(|(d, &s)| if s { *d = 0.0 });
            d
        };
        if let Some(p) = push {
            d = p.iter().zip(&stuck).map(|(&p, &s)| if s { 0.0 } else { p }).collect();
        }
        if dot(&d, &free) >= 0.0 {
            pairs.clear();
            d = free.iter().map(|g| -g / length).collect();
        }
        let slope = dot(&d, &free);
        // Backtracking by quadratic interpolation. The first steps may also grow.
        let (mut t, mut found) = (1.0f64, None);
        for _ in 0..25 {
            let mut z: Vec<f64> = x.iter().zip(&d).map(|(x, d)| (x + t * d).clamp(LOW, HIGH)).collect();
            if z == x {
                break;
            }
            let Some(v) = e.call(&mut z) else { return };
            let gain = dot(&free, &z.iter().zip(&x).map(|(a, b)| a - b).collect::<Vec<f64>>());
            if v < y + 1e-4 * gain {
                found = Some((z, v));
                if !(pairs.is_empty() && t < 8.0) {
                    break;
                }
                let mut w: Vec<f64> = x.iter().zip(&d).map(|(x, d)| (x + 2.0 * t * d).clamp(LOW, HIGH)).collect();
                let Some(u) = e.call(&mut w) else { return };
                if u < v {
                    found = Some((w, u));
                }
                break;
            }
            let guess = -slope * t * t / (2.0 * (v - y - slope * t));
            t = if guess.is_finite() { guess.clamp(0.1 * t, 0.5 * t) } else { 0.1 * t };
        }
        let Some((z, v)) = found else {
            // The curvature may be wrong. One more try along the gradient.
            if fresh || pairs.is_empty() {
                return;
            }
            pairs.clear();
            fresh = true;
            continue;
        };
        fresh = false;
        let done = y - v <= 1e-15 * y.abs().max(1e-300);
        last = Some((std::mem::replace(&mut x, z), g));
        y = v;
        if done {
            return;
        }
    }
}
