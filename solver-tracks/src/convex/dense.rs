//! Partial LDL' of a dense front without pivoting, column major, lower part.
//!
//! The same loops are compiled for three instruction sets and picked once at
//! run time. Entries above the diagonal are scratch space.
use crate::util::Clock;

#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Level {
    Base,
    Avx2,
    Avx512,
}

pub fn level() -> Level {
    #[cfg(target_arch = "x86_64")]
    {
        if is_x86_feature_detected!("avx512f") {
            return Level::Avx512;
        }
        if is_x86_feature_detected!("avx2") && is_x86_feature_detected!("fma") {
            return Level::Avx2;
        }
    }
    Level::Base
}

/// Every exact pivot of a quasi-definite matrix has the sign of its
/// regularisation and at least that size. One below half of it is rounding
/// error and is replaced by `least`.
pub struct Pivots<'a> {
    pub least: &'a [f64],
    pub changed: usize,
}

#[derive(Default)]
pub struct Pack {
    a: Vec<f64>,
    b: Vec<f64>,
}

const DEPTH: usize = 96;
const ROWS: usize = 192;

#[inline(always)]
fn fma<const F: bool>(a: f64, b: f64, c: f64) -> f64 {
    if F {
        a.mul_add(b, c)
    } else {
        a * b + c
    }
}

#[inline(always)]
fn axpy<const F: bool>(s: f64, x: &[f64], y: &mut [f64]) {
    for (y, x) in y.iter_mut().zip(x) {
        *y = fma::<F>(s, *x, *y);
    }
}

/// `c -= a * b'` for packed `a` (MR rows) and `b` (NR columns) of depth `k`.
#[inline(always)]
fn tile<const MR: usize, const NR: usize, const F: bool>(k: usize, a: &[f64], b: &[f64], c: &mut [f64], ld: usize, rows: usize, cols: usize) {
    let mut acc = [[0.0f64; MR]; NR];
    let (a, b) = (&a[..k * MR], &b[..k * NR]);
    for (x, y) in a.chunks_exact(MR).zip(b.chunks_exact(NR)) {
        for j in 0..NR {
            let s = y[j];
            for i in 0..MR {
                acc[j][i] = fma::<F>(x[i], s, acc[j][i]);
            }
        }
    }
    for (j, column) in acc.iter().enumerate().take(cols) {
        let c = &mut c[j * ld..j * ld + rows];
        if rows == MR {
            for i in 0..MR {
                c[i] -= column[i];
            }
        } else {
            for (c, v) in c.iter_mut().zip(column) {
                *c -= v;
            }
        }
    }
}

/// Subtracts `L D L'` of columns `k0..k1` from columns `c0..c1`, rows `c0..n`.
#[inline(always)]
fn update<const MR: usize, const NR: usize, const F: bool>(f: &mut [f64], n: usize, (k0, k1): (usize, usize), (c0, c1): (usize, usize), p: &mut Pack) {
    if c0 >= c1 {
        return;
    }
    let depth = k1 - k0;
    if n - c0 <= 2 * NR || depth < 4 {
        for k in k0..k1 {
            let (done, rest) = f.split_at_mut(c0 * n);
            let source = &done[k * n..k * n + n];
            let d = source[k];
            for j in c0..c1 {
                let s = -source[j] * d;
                if s != 0.0 {
                    let at = (j - c0) * n;
                    axpy::<F>(s, &source[j..], &mut rest[at + j..at + n]);
                }
            }
        }
        return;
    }
    let (high, wide) = (n - c0, c1 - c0);
    p.b.resize(wide.div_ceil(NR) * NR * depth, 0.0);
    for (u, block) in p.b.chunks_exact_mut(NR * depth).enumerate() {
        let from = c0 + u * NR;
        let rows = NR.min(c1 - from);
        for (k, out) in block.chunks_exact_mut(NR).enumerate() {
            out[rows..].fill(0.0);
            out[..rows].copy_from_slice(&f[(k0 + k) * n + from..][..rows]);
        }
    }
    p.a.resize(ROWS.div_ceil(MR) * MR * depth, 0.0);
    let chunk = ROWS / MR * MR;
    for top in (0..high).step_by(chunk) {
        let tall = chunk.min(high - top);
        for (t, block) in p.a.chunks_exact_mut(MR * depth).enumerate().take(tall.div_ceil(MR)) {
            let from = c0 + top + t * MR;
            let rows = MR.min(n - from);
            for (k, out) in block.chunks_exact_mut(MR).enumerate() {
                let column = &f[(k0 + k) * n..(k0 + k + 1) * n];
                let d = column[k0 + k];
                out[rows..].fill(0.0);
                for (o, v) in out[..rows].iter_mut().zip(&column[from..from + rows]) {
                    *o = v * d;
                }
            }
        }
        for (u, b) in p.b.chunks_exact(NR * depth).enumerate() {
            let left = u * NR;
            if left >= top + tall {
                break;
            }
            let first = left.saturating_sub(top) / MR;
            let cols = NR.min(wide - left);
            for t in first..tall.div_ceil(MR) {
                let row = top + t * MR;
                let rows = MR.min(high - row);
                let at = (c0 + left) * n + c0 + row;
                tile::<MR, NR, F>(depth, &p.a[t * MR * depth..], b, &mut f[at..], n, rows, cols);
            }
        }
    }
}

/// Factors columns `k0..k1` over all rows below. Earlier updates are applied.
#[inline(always)]
fn narrow<const F: bool>(f: &mut [f64], n: usize, k0: usize, k1: usize, v: &mut Pivots) {
    for k in k0..k1 {
        let (left, right) = f.split_at_mut((k + 1) * n);
        let own = &mut left[k * n..];
        let mut d = own[k];
        if !(d * v.least[k] > 0.5 * v.least[k] * v.least[k]) || !d.is_finite() {
            d = v.least[k];
            own[k] = d;
            v.changed += 1;
        }
        let inverse = 1.0 / d;
        for j in k + 1..k1 {
            let s = -own[j] * inverse;
            if s != 0.0 {
                let at = (j - k - 1) * n;
                axpy::<F>(s, &own[j..], &mut right[at + j..at + n]);
            }
        }
        for x in &mut own[k + 1..] {
            *x *= inverse;
        }
    }
}

#[inline(always)]
fn front<const MR: usize, const NR: usize, const F: bool>(f: &mut [f64], n: usize, nc: usize, v: &mut Pivots, p: &mut Pack, clock: &Clock) -> bool {
    const INNER: usize = 8;
    let mut k0 = 0;
    while k0 < nc {
        let k1 = (k0 + DEPTH).min(nc);
        let mut k = k0;
        while k < k1 {
            let e = (k + INNER).min(k1);
            narrow::<F>(f, n, k, e, v);
            // Binary-counter blocking keeps most panel work in the tile kernel.
            let mut span = INNER;
            let at = e - k0;
            while at % (2 * span) == 0 && e < k1 {
                span *= 2;
            }
            if e < k1 {
                update::<MR, NR, F>(f, n, (e - span, e), (e, (e + span).min(k1)), p);
            }
            k = e;
        }
        update::<MR, NR, F>(f, n, (k0, k1), (k1, n), p);
        k0 = k1;
        if n > 1000 && clock.over() {
            return false;
        }
    }
    true
}

#[cfg(target_arch = "x86_64")]
#[target_feature(enable = "avx512f,avx2,fma")]
fn front512(f: &mut [f64], n: usize, nc: usize, v: &mut Pivots, p: &mut Pack, clock: &Clock) -> bool {
    front::<24, 8, true>(f, n, nc, v, p, clock)
}

#[cfg(target_arch = "x86_64")]
#[target_feature(enable = "avx2,fma")]
fn front2(f: &mut [f64], n: usize, nc: usize, v: &mut Pivots, p: &mut Pack, clock: &Clock) -> bool {
    front::<12, 4, true>(f, n, nc, v, p, clock)
}

/// Eliminates the first `nc` of `n` columns. `false` when the clock ran out.
pub fn eliminate(at: Level, f: &mut [f64], n: usize, nc: usize, v: &mut Pivots, p: &mut Pack, clock: &Clock) -> bool {
    match at {
        #[cfg(target_arch = "x86_64")]
        // SAFETY: `level` returned this value only after detecting the features.
        Level::Avx512 => unsafe { front512(f, n, nc, v, p, clock) },
        #[cfg(target_arch = "x86_64")]
        // SAFETY: as above.
        Level::Avx2 => unsafe { front2(f, n, nc, v, p, clock) },
        _ => front::<4, 4, false>(f, n, nc, v, p, clock),
    }
}

#[inline(always)]
fn down<const F: bool>(l: &[f64], n: usize, nc: usize, x: &mut [f64]) {
    for k in 0..nc {
        let s = -x[k];
        if s != 0.0 {
            axpy::<F>(s, &l[k * n + k + 1..(k + 1) * n], &mut x[k + 1..n]);
        }
    }
}

#[inline(always)]
fn up<const F: bool>(l: &[f64], n: usize, nc: usize, x: &mut [f64]) {
    for k in (0..nc).rev() {
        let (a, b) = (&l[k * n + k + 1..(k + 1) * n], &x[k + 1..n]);
        let mut acc = [0.0f64; 8];
        let (ac, bc) = (a.chunks_exact(8), b.chunks_exact(8));
        let mut rest: f64 = ac.remainder().iter().zip(bc.remainder()).map(|(a, b)| a * b).sum();
        for (a, b) in ac.zip(bc) {
            for i in 0..8 {
                acc[i] = fma::<F>(a[i], b[i], acc[i]);
            }
        }
        rest += acc.iter().sum::<f64>();
        x[k] -= rest;
    }
}

#[cfg(target_arch = "x86_64")]
#[target_feature(enable = "avx2,fma")]
fn down2(l: &[f64], n: usize, nc: usize, x: &mut [f64]) {
    down::<true>(l, n, nc, x)
}

#[cfg(target_arch = "x86_64")]
#[target_feature(enable = "avx2,fma")]
fn up2(l: &[f64], n: usize, nc: usize, x: &mut [f64]) {
    up::<true>(l, n, nc, x)
}

/// `x[..nc] := L11^-1 x[..nc]` and `x[nc..] -= L21 x[..nc]`.
pub fn forward(at: Level, l: &[f64], n: usize, nc: usize, x: &mut [f64]) {
    #[cfg(target_arch = "x86_64")]
    if at != Level::Base {
        // SAFETY: both other levels imply AVX2 and FMA.
        return unsafe { down2(l, n, nc, x) };
    }
    down::<false>(l, n, nc, x)
}

/// `x[..nc] := L11^-T (x[..nc] - L21' x[nc..])`.
pub fn backward(at: Level, l: &[f64], n: usize, nc: usize, x: &mut [f64]) {
    #[cfg(target_arch = "x86_64")]
    if at != Level::Base {
        // SAFETY: both other levels imply AVX2 and FMA.
        return unsafe { up2(l, n, nc, x) };
    }
    up::<false>(l, n, nc, x)
}
