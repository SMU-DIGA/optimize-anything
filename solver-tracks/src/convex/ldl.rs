//! Sparse LDL' of a quasi-definite matrix (Vanderbei 1995) by the multifrontal
//! method (Duff and Reid 1983) with relaxed supernodes. The pivot order is
//! fixed, so the symbolic part is done once and only the diagonal changes.
use super::dense::{self, Level, Pack, Pivots};
use super::order::amd;
use crate::util::Clock;

const NONE: u32 = u32::MAX;

pub struct Ldl {
    n: usize,
    /// Position in the pivot order to original index.
    perm: Vec<u32>,
    sign: Vec<f64>,
    /// Strict lower part in pivot order.
    ptr: Vec<usize>,
    idx: Vec<u32>,
    val: Vec<f64>,
    /// First column of every supernode, then `n`.
    first: Vec<u32>,
    parent: Vec<u32>,
    row_ptr: Vec<usize>,
    rows: Vec<u32>,
    panel: Vec<usize>,
    l: Vec<f64>,
    d: Vec<f64>,
    level: Level,
    pub nnz: usize,
    pub flops: f64,
    pub largest: usize,
    pub changed: usize,
    stack: Vec<f64>,
    front: Vec<f64>,
    pack: Pack,
    work: Vec<f64>,
}

/// Why no factorisation is available.
#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Stop {
    Clock,
    Fill,
}

fn postorder(parent: &[u32]) -> Vec<u32> {
    let n = parent.len();
    let (mut head, mut next) = (vec![NONE; n], vec![NONE; n]);
    for j in (0..n).rev() {
        if parent[j] != NONE {
            let p = parent[j] as usize;
            next[j] = head[p];
            head[p] = j as u32;
        }
    }
    let (mut out, mut stack) = (Vec::with_capacity(n), Vec::new());
    for root in (0..n).filter(|&j| parent[j] == NONE) {
        stack.push(root as u32);
        while let Some(&j) = stack.last() {
            let c = head[j as usize];
            if c == NONE {
                out.push(j);
                stack.pop();
            } else {
                head[j as usize] = next[c as usize];
                stack.push(c);
            }
        }
    }
    out
}

impl Ldl {
    /// `ptr, idx, val` hold the full symmetric matrix by columns without its
    /// diagonal. `cap` limits the entries of L.
    pub fn new(ptr: &[usize], idx: &[u32], val: &[f64], sign: &[f64], cap: usize, clock: &Clock) -> Result<Self, Stop> {
        let n = sign.len();
        let mut order = amd(ptr, idx, clock).ok_or(Stop::Clock)?;
        let mut inverse = vec![0u32; n];
        let mut parent = vec![NONE; n];
        // Elimination tree (Liu 1990), then the same tree in postorder.
        for pass in 0..2 {
            for (k, &i) in order.iter().enumerate() {
                inverse[i as usize] = k as u32;
            }
            let mut root = vec![NONE; n];
            parent.fill(NONE);
            for k in 0..n {
                let i = order[k] as usize;
                for &r in &idx[ptr[i]..ptr[i + 1]] {
                    let mut j = inverse[r as usize];
                    while (j as usize) < k {
                        let up = root[j as usize];
                        root[j as usize] = k as u32;
                        if up == NONE {
                            parent[j as usize] = k as u32;
                            break;
                        }
                        j = up;
                    }
                }
            }
            if pass == 0 {
                order = postorder(&parent).iter().map(|&k| order[k as usize]).collect();
            }
        }
        // Column counts by walking the row subtrees.
        let mut count = vec![1usize; n];
        let mut seen = vec![NONE; n];
        let mut nnz = n;
        for k in 0..n {
            seen[k] = k as u32;
            let i = order[k] as usize;
            for &r in &idx[ptr[i]..ptr[i + 1]] {
                let mut j = inverse[r as usize] as usize;
                while j < k && seen[j] != k as u32 {
                    seen[j] = k as u32;
                    count[j] += 1;
                    nnz += 1;
                    j = parent[j] as usize;
                }
            }
            if nnz > cap {
                return Err(Stop::Fill);
            }
            if k % 4096 == 0 && clock.over() {
                return Err(Stop::Clock);
            }
        }
        // Supernodes, merged with the preceding child while that adds few zeros.
        let mut first: Vec<u32> = Vec::new();
        let mut zeros: Vec<f64> = Vec::new();
        for j in 0..n {
            first.push(j as u32);
            zeros.push(0.0);
            while first.len() > 1 {
                let s = first.len() - 1;
                let (a, b) = (first[s - 1] as usize, first[s] as usize);
                let (na, nb) = (b - a, j + 1 - b);
                if parent[b - 1] != b as u32 {
                    break;
                }
                // Rows below the merged node are those of its top part.
                let tall = count[b] + na;
                let extra: usize = (a..b).map(|c| tall - (c - a) - count[c]).sum();
                let grown = zeros[s - 1].max(0.0) + zeros[s] + extra as f64;
                let width = na + nb;
                let area = (width * tall) as f64 - (width * (width - 1) / 2) as f64;
                let share = grown / area;
                let ok = extra == 0
                    || width <= 4
                    || (width <= 16 && share < 0.6)
                    || (width <= 48 && share < 0.15)
                    || share < 0.05;
                // Column b is still open while later columns may join it.
                if !ok || nb > 1 && extra > 0 && width > 48 {
                    break;
                }
                first.pop();
                zeros.pop();
                *zeros.last_mut().unwrap() += extra as f64;
                for c in a..b {
                    count[c] = tall - (c - a);
                }
            }
        }
        first.push(n as u32);
        let blocks = first.len() - 1;
        let mut of = vec![0u32; n];
        for s in 0..blocks {
            for j in first[s]..first[s + 1] {
                of[j as usize] = s as u32;
            }
        }
        let mut lower = vec![0usize; n + 1];
        for k in 0..n {
            let i = order[k] as usize;
            lower[k + 1] = lower[k] + idx[ptr[i]..ptr[i + 1]].iter().filter(|&&r| inverse[r as usize] > k as u32).count();
        }
        let (mut li, mut lv) = (Vec::with_capacity(lower[n]), Vec::with_capacity(lower[n]));
        for &i in &order {
            let k = inverse[i as usize];
            for t in ptr[i as usize]..ptr[i as usize + 1] {
                let r = inverse[idx[t] as usize];
                if r > k {
                    li.push(r);
                    lv.push(val[t]);
                }
            }
        }
        let (mut row_ptr, mut rows) = (vec![0usize], Vec::new());
        let mut above = vec![NONE; blocks];
        let mut children: Vec<Vec<u32>> = vec![Vec::new(); blocks];
        seen.fill(NONE);
        let (mut panel, mut flops, mut largest, mut total) = (vec![0usize], 0.0, 0, 0usize);
        for s in 0..blocks {
            let (a, b) = (first[s], first[s + 1]);
            let start = rows.len();
            for j in a..b {
                rows.push(j);
                seen[j as usize] = s as u32;
            }
            for &r in &li[lower[a as usize]..lower[b as usize]] {
                if seen[r as usize] != s as u32 {
                    seen[r as usize] = s as u32;
                    rows.push(r);
                }
            }
            for &c in &children[s] {
                let c = c as usize;
                for t in row_ptr[c] + (first[c + 1] - first[c]) as usize..row_ptr[c + 1] {
                    let r = rows[t];
                    if seen[r as usize] != s as u32 {
                        seen[r as usize] = s as u32;
                        rows.push(r);
                    }
                }
            }
            let wide = (b - a) as usize;
            rows[start + wide..].sort_unstable();
            let tall = rows.len() - start;
            if tall > wide {
                above[s] = of[rows[start + wide] as usize];
                children[above[s] as usize].push(s as u32);
            }
            row_ptr.push(rows.len());
            total += tall * wide;
            if total > 2 * cap {
                return Err(Stop::Fill);
            }
            panel.push(total);
            largest = largest.max(tall);
            flops += (tall - wide..tall).map(|h| (h * h) as f64).sum::<f64>();
        }
        Ok(Self {
            n,
            sign: order.iter().map(|&i| sign[i as usize]).collect(),
            perm: order,
            ptr: lower,
            idx: li,
            val: lv,
            first,
            parent: above,
            row_ptr,
            rows,
            panel,
            l: Vec::new(),
            d: vec![0.0; n],
            level: dense::level(),
            nnz: total,
            flops,
            largest,
            changed: 0,
            stack: Vec::new(),
            front: Vec::new(),
            pack: Pack::default(),
            work: vec![0.0; n],
        })
    }

    /// Factors the matrix with this diagonal, whose positive and negative parts
    /// include a regularisation of size `least`. The old factor is lost on `Err`.
    pub fn factor(&mut self, diagonal: &[f64], least: (f64, f64), clock: &Clock) -> Result<(), Stop> {
        let blocks = self.first.len() - 1;
        if self.l.is_empty() {
            self.l = vec![0.0; self.nnz];
            self.front = vec![0.0; self.largest * self.largest];
        }
        self.stack.clear();
        let least: Vec<f64> = self.sign.iter().map(|&s| if s > 0.0 { least.0 } else { -least.1 }).collect();
        self.changed = 0;
        let mut waiting: Vec<(u32, usize)> = Vec::new();
        let mut place = vec![0u32; self.n];
        for s in 0..blocks {
            if s % 256 == 0 && clock.over() {
                return Err(Stop::Clock);
            }
            let (a, b) = (self.first[s] as usize, self.first[s + 1] as usize);
            let rows = &self.rows[self.row_ptr[s]..self.row_ptr[s + 1]];
            let (n, nc) = (rows.len(), b - a);
            let f = &mut self.front[..n * n];
            for j in 0..n {
                f[j * n + j..(j + 1) * n].fill(0.0);
            }
            for (k, &r) in rows.iter().enumerate() {
                place[r as usize] = k as u32;
            }
            for j in a..b {
                let column = &mut f[(j - a) * n..(j - a + 1) * n];
                column[j - a] = diagonal[self.perm[j] as usize];
                for t in self.ptr[j]..self.ptr[j + 1] {
                    column[place[self.idx[t] as usize] as usize] += self.val[t];
                }
            }
            while let Some(&(c, at)) = waiting.last() {
                let c = c as usize;
                if self.parent[c] as usize != s {
                    break;
                }
                waiting.pop();
                let below = &self.rows[self.row_ptr[c] + (self.first[c + 1] - self.first[c]) as usize..self.row_ptr[c + 1]];
                let m = below.len();
                let mut from = at;
                for (j, &r) in below.iter().enumerate() {
                    let column = &mut f[place[r as usize] as usize * n..][..n];
                    for (&q, v) in below[j..].iter().zip(&self.stack[from..from + m - j]) {
                        column[place[q as usize] as usize] += v;
                    }
                    from += m - j;
                }
                self.stack.truncate(at);
            }
            let mut pivots = Pivots { least: &least[a..b], changed: 0 };
            if !dense::eliminate(self.level, f, n, nc, &mut pivots, &mut self.pack, clock) {
                return Err(Stop::Clock);
            }
            self.changed += pivots.changed;
            for j in 0..nc {
                self.d[a + j] = f[j * n + j];
            }
            self.l[self.panel[s]..self.panel[s + 1]].copy_from_slice(&f[..n * nc]);
            if n > nc {
                waiting.push((s as u32, self.stack.len()));
                for j in nc..n {
                    self.stack.extend_from_slice(&f[j * n + j..(j + 1) * n]);
                }
            }
        }
        Ok(())
    }

    /// Solves in place with the last factor.
    pub fn solve(&mut self, b: &mut [f64]) {
        let blocks = self.first.len() - 1;
        let mut x = std::mem::take(&mut self.work);
        for (x, &i) in x.iter_mut().zip(&self.perm) {
            *x = b[i as usize];
        }
        let mut t = vec![0.0; self.largest];
        for s in 0..blocks {
            let (a, e) = (self.first[s] as usize, self.first[s + 1] as usize);
            let rows = &self.rows[self.row_ptr[s]..self.row_ptr[s + 1]];
            let (n, nc) = (rows.len(), e - a);
            let l = &self.l[self.panel[s]..self.panel[s + 1]];
            if n == nc {
                dense::forward(self.level, l, n, nc, &mut x[a..e]);
                continue;
            }
            t[..nc].copy_from_slice(&x[a..e]);
            t[nc..n].fill(0.0);
            dense::forward(self.level, l, n, nc, &mut t[..n]);
            x[a..e].copy_from_slice(&t[..nc]);
            for (&r, v) in rows[nc..].iter().zip(&t[nc..n]) {
                x[r as usize] += v;
            }
        }
        for (x, d) in x.iter_mut().zip(&self.d) {
            *x /= d;
        }
        for s in (0..blocks).rev() {
            let (a, e) = (self.first[s] as usize, self.first[s + 1] as usize);
            let rows = &self.rows[self.row_ptr[s]..self.row_ptr[s + 1]];
            let (n, nc) = (rows.len(), e - a);
            let l = &self.l[self.panel[s]..self.panel[s + 1]];
            for (v, &r) in t[..n].iter_mut().zip(rows) {
                *v = x[r as usize];
            }
            dense::backward(self.level, l, n, nc, &mut t[..n]);
            x[a..e].copy_from_slice(&t[..nc]);
        }
        for (x, &i) in x.iter().zip(&self.perm) {
            b[i as usize] = *x;
        }
        self.work = x;
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::util::Rng;

    fn residual(n: usize, density: f64, seed: u64, level: dense::Level) -> f64 {
        let mut r = Rng::new(seed);
        let half = n / 2;
        let mut full = vec![0.0; n * n];
        for i in 0..n {
            for j in 0..i {
                if r.unit() < density {
                    // Only the block between both signs may be large.
                    let scale = if i >= half && j < half { 1.0 } else { 0.5 / n as f64 };
                    let v = scale * r.normal();
                    (full[i * n + j], full[j * n + i]) = (v, v);
                }
            }
        }
        let (mut ptr, mut idx, mut val) = (vec![0], Vec::new(), Vec::new());
        for j in 0..n {
            for i in 0..n {
                if full[j * n + i] != 0.0 {
                    idx.push(i as u32);
                    val.push(full[j * n + i]);
                }
            }
            ptr.push(idx.len());
        }
        let sign: Vec<f64> = (0..n).map(|i| if i < half { 1.0 } else { -1.0 }).collect();
        let diagonal: Vec<f64> = sign.iter().map(|s| s * (1.0 + r.unit())).collect();
        let clock = Clock::new(100.0);
        let mut f = Ldl::new(&ptr, &idx, &val, &sign, usize::MAX / 4, &clock).unwrap();
        f.level = level;
        f.factor(&diagonal, (1e-9, 1e-9), &clock).unwrap();
        assert_eq!(f.changed, 0);
        let b: Vec<f64> = (0..n).map(|_| r.normal()).collect();
        let mut x = b.clone();
        f.solve(&mut x);
        (0..n)
            .map(|i| {
                let s: f64 = (0..n).map(|j| full[i * n + j] * x[j]).sum();
                (s + diagonal[i] * x[i] - b[i]).abs()
            })
            .fold(0.0, f64::max)
    }

    #[test]
    fn solves_random_systems() {
        for (k, &(n, density)) in [(1, 0.0), (2, 1.0), (30, 0.1), (90, 0.03), (200, 0.02), (300, 0.3), (430, 1.0)].iter().enumerate() {
            for level in [dense::Level::Base, dense::Level::Avx2, dense::Level::Avx512] {
                if level as u8 <= dense::level() as u8 {
                    let e = residual(n, density, k as u64, level);
                    assert!(e < 1e-9, "{n} {density} {level:?}: {e}");
                }
            }
        }
    }
}
