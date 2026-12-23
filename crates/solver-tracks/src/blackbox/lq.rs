//! Surrogate-assisted CMA-ES of Hansen, "A global surrogate assisted CMA-ES", GECCO 2019.
//!
//! A linear, separable quadratic or full quadratic model is fitted to the best and latest
//! evaluations. Each generation evaluates the candidates that the model likes best, a growing
//! number until model and truth agree in rank (Kendall), and the model ranks the rest.
//! Deviations: the regression runs in the coordinates of the search distribution, and a large
//! model is only refitted after some new data, up to seven percent in 40 dimensions.
use super::cma::{Cma, History, Point};
use super::linalg::{dot, least_squares, Lu};
use super::{Eval, HIGH, LOW};
use crate::util::Rng;


/// Every evaluation of the method so far, in order. It outlives restarts.
pub(crate) type Archive = Vec<(Vec<f64>, f64)>;

#[derive(Clone, Copy, PartialEq)]
enum Kind {
    Linear,
    Separable,
    Full,
}

struct Model {
    kind: Kind,
    coefficients: Vec<f64>,
    /// Frame of the regression: `z = D^-1 B' (x - mean) / sigma`.
    mean: Vec<f64>,
    scale: Vec<f64>,
    b: Vec<f64>,
    data: usize,
}

/// Number of coefficients.
fn size(kind: Kind, n: usize) -> usize {
    match kind {
        Kind::Linear => n + 1,
        Kind::Separable => 2 * n + 1,
        Kind::Full => (n + 1) * (n + 2) / 2,
    }
}

fn features(kind: Kind, z: &[f64], out: &mut Vec<f64>) {
    out.push(1.0);
    out.extend_from_slice(z);
    if kind != Kind::Linear {
        out.extend(z.iter().map(|v| v * v));
    }
    if kind == Kind::Full {
        for i in 1..z.len() {
            out.extend(z[..i].iter().map(|v| v * z[i]));
        }
    }
}

impl Model {
    fn fit(archive: &Archive, s: &Cma, from: usize) -> Option<Self> {
        let n = s.n;
        let points = &archive[from..];
        let enough = |k: Kind| points.len() as f64 >= 1.1 * size(k, n) as f64;
        // Beyond this dimension a full model costs more than it can bring.
        let kind = if n <= 40 && enough(Kind::Full) {
            Kind::Full
        } else if enough(Kind::Separable) {
            Kind::Separable
        } else if enough(Kind::Linear) {
            Kind::Linear
        } else {
            return None;
        };
        let p = size(kind, n);
        // More old data than this slowed the search down in curved valleys.
        let keep = (13 * p / 10).max(s.lambda + p / 2).min(points.len());
        let mut chosen: Vec<&(Vec<f64>, f64)> = points[points.len() - keep..].iter().collect();
        chosen.sort_by(|a, b| a.1.total_cmp(&b.1));
        let low = chosen[0].1;
        let (mut rows, mut rhs) = (Vec::with_capacity(keep * p), Vec::with_capacity(keep));
        for (i, (x, y)) in chosen.iter().enumerate() {
            // Weights fall from 20 for the best to 1 for the worst.
            let w = (20.0 - 19.0 * i as f64 / (keep.max(2) - 1) as f64).sqrt();
            let at = rows.len();
            features(kind, &s.whiten(x), &mut rows);
            rows[at..].iter_mut().for_each(|v| *v *= w);
            rhs.push(w * (y - low));
        }
        let coefficients = least_squares(&rows, &rhs, p)?;
        Some(Self {
            kind, coefficients, mean: s.mean.clone(), scale: s.d.iter().map(|d| d * s.sigma).collect(),
            b: s.b.clone(), data: archive.len(),
        })
    }

    fn value(&self, x: &[f64]) -> f64 {
        let n = x.len();
        let mut z = vec![0.0; n];
        for i in 0..n {
            let y = x[i] - self.mean[i];
            z.iter_mut().zip(&self.b[i * n..][..n]).for_each(|(z, b)| *z += b * y);
        }
        z.iter_mut().zip(&self.scale).for_each(|(z, d)| *z /= d);
        let mut f = Vec::with_capacity(self.coefficients.len());
        features(self.kind, &z, &mut f);
        dot(&f, &self.coefficients)
    }

    /// Stationary point, when the model is a quadratic with one.
    fn optimum(&self) -> Option<Vec<f64>> {
        let n = self.mean.len();
        if self.kind == Kind::Linear {
            return None;
        }
        let c = &self.coefficients;
        let mut h = vec![0.0; n * n];
        let mut at = 2 * n + 1;
        for i in 0..n {
            h[i * n + i] = 2.0 * c[n + 1 + i];
            if self.kind == Kind::Full {
                for j in 0..i {
                    h[i * n + j] = c[at];
                    h[j * n + i] = c[at];
                    at += 1;
                }
            }
        }
        let g: Vec<f64> = c[1..=n].iter().map(|v| -v).collect();
        let z: Vec<f64> = Lu::new(h, n)?.solve(&g).iter().zip(&self.scale).map(|(z, s)| z * s).collect();
        let x: Vec<f64> = (0..n).map(|i| self.mean[i] + dot(&self.b[i * n..][..n], &z)).collect();
        x.iter().all(|v| v.is_finite()).then_some(x)
    }
}

/// Kendall's rank correlation.
fn kendall(pairs: &[(f64, f64)]) -> f64 {
    let mut s = 0i64;
    for (i, a) in pairs.iter().enumerate() {
        for b in &pairs[..i] {
            let order = |x: f64, y: f64| i64::from(x > y) - i64::from(x < y);
            s += order(a.0, b.0) * order(a.1, b.1);
        }
    }
    let n = pairs.len() as i64;
    if n < 2 { 0.0 } else { 2.0 * s as f64 / (n * (n - 1)) as f64 }
}

/// One run until it converges. The models use the archive from entry `from` on, a restart looks at
/// another region. False when the evaluations are over.
pub(crate) fn single(e: &mut Eval, rng: &mut Rng, mut s: Cma, archive: &mut Archive, from: usize) -> bool {
    let mut history = History::new(s.n, s.lambda);
    let mut model: Option<Model> = None;
    let mut inject: Option<Vec<f64>> = None;
    loop {
        let mut points: Vec<Point> = (0..s.lambda).map(|_| s.ask(rng)).collect();
        if let Some(x) = inject.take() {
            // The optimum of the model, not farther away than a sample may be (Hansen 2011).
            let z = s.whiten(&x);
            let nf = s.n as f64;
            let length = dot(&z, &z).sqrt();
            let limit = nf.sqrt() + 2.0 * nf / (nf + 2.0);
            let f = (limit / length.max(1e-300)).min(1.0);
            points[0] = s.point(x.iter().zip(&s.mean).map(|(x, m)| m + f * (x - m)).collect());
        }
        let refit = |archive: &Archive, s: &Cma, old: Option<Model>| {
            let fresh = old.as_ref().map_or(usize::MAX, |m| archive.len() - m.data);
            let wait = old.as_ref().map_or(0, |m| m.coefficients.len().pow(2) / 12_000);
            if fresh > wait { Model::fit(archive, s, from) } else { old }
        };
        let mut truth: Vec<Option<f64>> = vec![None; points.len()];
        let mut done = 0;
        let mut want = 1 + points.len() / 50;
        model = refit(archive, &s, model);
        loop {
            let mut order: Vec<usize> = (0..points.len()).filter(|&i| truth[i].is_none()).collect();
            if let Some(m) = &model {
                let guess: Vec<f64> = points.iter().map(|p| m.value(&p.inside)).collect();
                order.sort_by(|&i, &j| guess[i].total_cmp(&guess[j]));
            } else {
                want = points.len();
            }
            for &i in order.iter().take(want - done) {
                let Some(y) = e.call(&mut points[i].inside) else { return false };
                archive.push((points[i].inside.clone(), y));
                truth[i] = Some(y);
                done += 1;
            }
            model = refit(archive, &s, model);
            if done == points.len() {
                break;
            }
            let Some(m) = &model else { continue };
            let last = 15.max((1.2 * done as f64).min(0.75 * s.lambda as f64) as usize);
            let tail = &archive[archive.len().saturating_sub(last).max(from)..];
            let pairs: Vec<(f64, f64)> = tail.iter().map(|(x, y)| (m.value(x), *y)).collect();
            if kendall(&pairs) >= 0.85 {
                break;
            }
            want = (done + done.div_ceil(2)).min(points.len());
        }
        let values: Vec<f64> = match (&model, done == points.len()) {
            (Some(m), false) => points.iter().map(|p| m.value(&p.inside)).collect(),
            _ => truth.iter().map(|y| y.unwrap_or(f64::MAX)).collect(),
        };
        s.tell(&points, &values);
        inject = model.as_ref().and_then(Model::optimum);
        if let Some(x) = &mut inject {
            x.iter_mut().for_each(|v| *v = v.clamp(LOW, HIGH));
        }
        let seen: Vec<f64> = truth.into_iter().flatten().collect();
        if history.flat(&seen) || s.degenerate() {
            return !e.over();
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn model_recovers_a_quadratic() {
        let mut rng = Rng::new(8);
        let s = Cma::new(vec![0.5; 4], 0.7, 8);
        let f = |x: &[f64]| 3.0 + (x[0] - 1.0).powi(2) + 10.0 * (x[1] + x[2]).powi(2) + (x[2] - 0.5).powi(2) + x[3] * x[3];
        let mut archive = Archive::default();
        for _ in 0..40 {
            let x = s.ask(&mut rng).inside;
            archive.push((x.clone(), f(&x)));
        }
        let x = Model::fit(&archive, &s, 0).unwrap().optimum().unwrap();
        let want = [1.0, -0.5, 0.5, 0.0];
        assert!(x.iter().zip(want).all(|(x, y)| (x - y).abs() < 1e-6), "{x:?}");
        assert_eq!(kendall(&[(1.0, 2.0), (2.0, 3.0), (3.0, 4.0)]), 1.0);
    }
}
