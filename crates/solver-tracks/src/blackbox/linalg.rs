//! Small dense linear algebra, row by row in flat vectors.

/// Eigenvalues and eigenvectors (columns of `v`) of a symmetric matrix, cyclic Jacobi.
pub(crate) fn eigen(mut a: Vec<f64>, n: usize) -> (Vec<f64>, Vec<f64>) {
    let mut v = vec![0.0; n * n];
    (0..n).for_each(|i| v[i * n + i] = 1.0);
    for _ in 0..40 {
        let off: f64 = (0..n).map(|i| (0..i).map(|j| a[i * n + j].powi(2)).sum::<f64>()).sum();
        let diagonal: f64 = (0..n).map(|i| a[i * n + i].powi(2)).sum();
        if off.is_nan() || off <= 1e-30 * diagonal {
            break;
        }
        for p in 0..n {
            for q in p + 1..n {
                let x = a[p * n + q];
                if x.abs() < 1e-300 {
                    continue;
                }
                let theta = (a[q * n + q] - a[p * n + p]) / (2.0 * x);
                let t = theta.signum() / (theta.abs() + (theta * theta + 1.0).sqrt());
                let c = 1.0 / (t * t + 1.0).sqrt();
                let s = t * c;
                // `v` is kept transposed here, so that all inner loops run along rows.
                for m in [&mut a, &mut v] {
                    let (up, down) = m.split_at_mut(q * n);
                    for (x, y) in up[p * n..(p + 1) * n].iter_mut().zip(&mut down[..n]) {
                        (*x, *y) = (c * *x - s * *y, s * *x + c * *y);
                    }
                }
                for k in 0..n {
                    let (x, y) = (a[k * n + p], a[k * n + q]);
                    a[k * n + p] = c * x - s * y;
                    a[k * n + q] = s * x + c * y;
                }
            }
        }
    }
    let values = (0..n).map(|i| a[i * n + i]).collect();
    let mut t = vec![0.0; n * n];
    for i in 0..n {
        for j in 0..n {
            t[i * n + j] = v[j * n + i];
        }
    }
    (values, t)
}

/// LU factors with partial pivoting, in place.
pub(crate) struct Lu {
    a: Vec<f64>,
    row: Vec<usize>,
    n: usize,
}

impl Lu {
    pub fn new(mut a: Vec<f64>, n: usize) -> Option<Self> {
        let mut row: Vec<usize> = (0..n).collect();
        for k in 0..n {
            let p = (k..n).max_by(|&i, &j| a[i * n + k].abs().total_cmp(&a[j * n + k].abs()))?;
            let pivot = a[p * n + k];
            if !(pivot.abs() > 1e-13 && pivot.is_finite()) {
                return None;
            }
            if p != k {
                row.swap(p, k);
                (0..n).for_each(|j| a.swap(p * n + j, k * n + j));
            }
            let (up, down) = a.split_at_mut((k + 1) * n);
            let top = &up[k * n..];
            for r in down.chunks_exact_mut(n) {
                let f = r[k] / pivot;
                r[k] = f;
                if f != 0.0 {
                    r[k + 1..].iter_mut().zip(&top[k + 1..n]).for_each(|(x, y)| *x -= f * y);
                }
            }
        }
        Some(Self { a, row, n })
    }

    pub fn solve(&self, b: &[f64]) -> Vec<f64> {
        let n = self.n;
        let mut x: Vec<f64> = self.row.iter().map(|&i| b[i]).collect();
        for i in 0..n {
            x[i] -= dot(&self.a[i * n..i * n + i], &x[..i]);
        }
        for i in (0..n).rev() {
            x[i] = (x[i] - dot(&self.a[i * n + i + 1..(i + 1) * n], &x[i + 1..])) / self.a[i * n + i];
        }
        x
    }
}

/// Least squares by normal equations with scaled columns, a tiny ridge and one refinement.
/// `rows` holds the weighted equations, `p` columns each.
pub(crate) fn least_squares(rows: &[f64], rhs: &[f64], p: usize) -> Option<Vec<f64>> {
    let mut scale = vec![0f64; p];
    for r in rows.chunks_exact(p) {
        scale.iter_mut().zip(r).for_each(|(s, x)| *s += x * x);
    }
    scale.iter_mut().for_each(|s| *s = if *s > 0.0 { 1.0 / s.sqrt() } else { 1.0 });
    let scaled: Vec<f64> = rows.chunks_exact(p).flat_map(|r| r.iter().zip(&scale).map(|(x, s)| x * s)).collect();
    let mut g = vec![0.0; p * p];
    // Four equations at a time save most of the memory traffic.
    let mut blocks = scaled.chunks_exact(4 * p);
    for block in &mut blocks {
        let (a, rest) = block.split_at(p);
        let (b, rest) = rest.split_at(p);
        let (c, d) = rest.split_at(p);
        for i in 0..p {
            let f = [a[i], b[i], c[i], d[i]];
            let columns = a.iter().zip(b).zip(c.iter().zip(d));
            for (g, ((a, b), (c, d))) in g[i * p..i * p + i + 1].iter_mut().zip(columns) {
                *g += f[0] * a + f[1] * b + f[2] * c + f[3] * d;
            }
        }
    }
    for r in blocks.remainder().chunks_exact(p) {
        for i in 0..p {
            let f = r[i];
            g[i * p..i * p + i + 1].iter_mut().zip(r).for_each(|(g, x)| *g += f * x);
        }
    }
    (0..p).for_each(|i| g[i * p + i] += 1e-12);
    for i in 0..p {
        for j in 0..=i {
            let (up, down) = g.split_at_mut(i * p);
            let s = if i == j { dot(&down[..j], &down[..j]) } else { dot(&down[..j], &up[j * p..j * p + j]) };
            if i == j {
                let d = down[i] - s;
                if !(d > 0.0 && d.is_finite()) {
                    return None;
                }
                down[i] = d.sqrt();
            } else {
                down[j] = (down[j] - s) / up[j * p + j];
            }
        }
    }
    let solve = |mut b: Vec<f64>| {
        for i in 0..p {
            b[i] = (b[i] - dot(&g[i * p..i * p + i], &b[..i])) / g[i * p + i];
        }
        for i in (0..p).rev() {
            b[i] /= g[i * p + i];
            let x = b[i];
            b[..i].iter_mut().zip(&g[i * p..i * p + i]).for_each(|(b, l)| *b -= x * l);
        }
        b
    };
    let gather = |r: &[f64]| {
        let mut b = vec![0.0; p];
        for (row, &y) in scaled.chunks_exact(p).zip(r) {
            b.iter_mut().zip(row).for_each(|(b, x)| *b += y * x);
        }
        b
    };
    let mut x = solve(gather(rhs));
    let rest: Vec<f64> = scaled.chunks_exact(p).zip(rhs).map(|(row, y)| y - dot(row, &x)).collect();
    x.iter_mut().zip(solve(gather(&rest))).for_each(|(x, d)| *x += d);
    x.iter_mut().zip(&scale).for_each(|(x, s)| *x *= s);
    x.iter().all(|v| v.is_finite()).then_some(x)
}

pub(crate) fn dot(a: &[f64], b: &[f64]) -> f64 {
    // Four partial sums let the compiler use vector registers.
    let mut s = [0.0; 4];
    let (x, y) = (a.chunks_exact(4), b.chunks_exact(4));
    let rest: f64 = x.remainder().iter().zip(y.remainder()).map(|(a, b)| a * b).sum();
    for (a, b) in x.zip(y) {
        (0..4).for_each(|i| s[i] += a[i] * b[i]);
    }
    s.iter().sum::<f64>() + rest
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::util::Rng;

    #[test]
    fn factors_reproduce_the_matrix() {
        let mut rng = Rng::new(4);
        for n in [1, 2, 7, 20] {
            let b: Vec<f64> = (0..n * n).map(|_| rng.normal()).collect();
            let a: Vec<f64> = (0..n * n).map(|k| dot(&b[k / n * n..][..n], &b[k % n * n..][..n])).collect();
            let (values, v) = eigen(a.clone(), n);
            for i in 0..n {
                for j in 0..n {
                    let x: f64 = (0..n).map(|k| v[i * n + k] * values[k] * v[j * n + k]).sum();
                    assert!((x - a[i * n + j]).abs() < 1e-9);
                }
            }
            let want: Vec<f64> = (0..n).map(|_| rng.normal()).collect();
            let rhs: Vec<f64> = b.chunks_exact(n).map(|r| dot(r, &want)).collect();
            for x in [Lu::new(b.clone(), n).unwrap().solve(&rhs), least_squares(&b, &rhs, n).unwrap()] {
                assert!(x.iter().zip(&want).all(|(x, y)| (x - y).abs() < 1e-4), "{n}");
            }
        }
        assert!(Lu::new(vec![0.0; 4], 2).is_none());
    }
}
