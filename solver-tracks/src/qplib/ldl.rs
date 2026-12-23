//! Sparse `LDL'` of a symmetric matrix without pivoting, for the KKT systems of
//! the interior point method.
//!
//! Ordering is approximate minimum degree (Amestoy, Davis and Duff 1996, in the
//! layout of CSparse). The factorisation is left-looking over supernodes (Chen,
//! Davis, Hager and Rajamanickam 2008) with one dense kernel. Pivots that vanish
//! are replaced by a small value of the expected sign, and the caller corrects
//! that by iterative refinement.

const NONE: usize = usize::MAX;

/// Minimum degree order of a graph given by the full pattern without diagonal.
fn amd(n: usize, start: &[usize], index: &[u32], stop: &dyn Fn() -> bool) -> Option<Vec<usize>> {
    if n == 0 {
        return Some(Vec::new());
    }
    const E: isize = -1;
    let flip = |i: isize| -i - 2;
    let nz = start[n];
    let mut cp: Vec<isize> = start.iter().map(|&p| p as isize).collect();
    let mut ci: Vec<isize> = index.iter().map(|&i| i as isize).collect();
    ci.resize(nz + nz / 5 + 2 * n + 1, 0);
    let dense = (16.0f64).max(10.0 * (n as f64).sqrt()).min(n as f64 - 2.0) as isize;
    let mut len: Vec<isize> = (0..n).map(|k| cp[k + 1] - cp[k]).chain([0]).collect();
    let mut nv = vec![1isize; n + 1];
    let mut next = vec![E; n + 1];
    let mut head = vec![E; n + 1];
    let mut elen = vec![0isize; n + 1];
    let mut degree = len.clone();
    let mut w = vec![1isize; n + 1];
    let mut hhead = vec![E; n + 1];
    let mut last = vec![E; n + 1];
    let ni = n as isize;
    let clear = |mark: isize, lemax: isize, w: &mut [isize]| -> isize {
        if mark < 2 || mark + lemax < 0 {
            for v in w[..n].iter_mut().filter(|v| **v != 0) {
                *v = 1;
            }
            return 2;
        }
        mark
    };
    let mut mark = clear(0, 0, &mut w);
    elen[n] = -2;
    cp[n] = E;
    w[n] = 0;
    let mut nel = 0isize;
    for i in 0..n {
        let d = degree[i];
        if d == 0 {
            elen[i] = -2;
            nel += 1;
            cp[i] = E;
            w[i] = 0;
        } else if d > dense {
            nv[i] = 0;
            elen[i] = E;
            nel += 1;
            cp[i] = flip(ni);
            nv[n] += 1;
        } else {
            if head[d as usize] != E {
                last[head[d as usize] as usize] = i as isize;
            }
            next[i] = head[d as usize];
            head[d as usize] = i as isize;
        }
    }
    let (mut mindeg, mut lemax, mut cnz) = (0usize, 0isize, nz as isize);
    let mut turns = 0usize;
    while nel < ni {
        turns += 1;
        if turns % 256 == 0 && stop() {
            return None;
        }
        while mindeg < n && head[mindeg] == E {
            mindeg += 1;
        }
        let k = head[mindeg] as usize;
        if next[k] != E {
            last[next[k] as usize] = E;
        }
        head[mindeg] = next[k];
        let elenk = elen[k];
        let mut nvk = nv[k];
        nel += nvk;
        if elenk > 0 && cnz + mindeg as isize >= ci.len() as isize {
            // Compress the storage of the quotient graph.
            for j in 0..n {
                let p = cp[j];
                if p >= 0 {
                    cp[j] = ci[p as usize];
                    ci[p as usize] = flip(j as isize);
                }
            }
            let (mut q, mut p) = (0usize, 0usize);
            while (p as isize) < cnz {
                let j = flip(ci[p]);
                p += 1;
                if j >= 0 {
                    ci[q] = cp[j as usize];
                    cp[j as usize] = q as isize;
                    q += 1;
                    for _ in 0..len[j as usize] - 1 {
                        ci[q] = ci[p];
                        q += 1;
                        p += 1;
                    }
                }
            }
            cnz = q as isize;
        }
        let mut dk = 0isize;
        nv[k] = -nvk;
        let mut p = cp[k];
        let pk1 = if elenk == 0 { p } else { cnz };
        let mut pk2 = pk1;
        for k1 in 1..=elenk + 1 {
            let (e, mut pj, ln);
            if k1 > elenk {
                e = k;
                pj = p;
                ln = len[k] - elenk;
            } else {
                e = ci[p as usize] as usize;
                p += 1;
                pj = cp[e];
                ln = len[e];
            }
            for _ in 0..ln {
                let i = ci[pj as usize] as usize;
                pj += 1;
                let nvi = nv[i];
                if nvi <= 0 {
                    continue;
                }
                dk += nvi;
                nv[i] = -nvi;
                ci[pk2 as usize] = i as isize;
                pk2 += 1;
                if next[i] != E {
                    last[next[i] as usize] = last[i];
                }
                if last[i] != E {
                    next[last[i] as usize] = next[i];
                } else {
                    head[degree[i] as usize] = next[i];
                }
            }
            if e != k {
                cp[e] = flip(k as isize);
                w[e] = 0;
            }
        }
        if elenk != 0 {
            cnz = pk2;
        }
        degree[k] = dk;
        cp[k] = pk1;
        len[k] = pk2 - pk1;
        elen[k] = -2;
        mark = clear(mark, lemax, &mut w);
        for pk in pk1..pk2 {
            let i = ci[pk as usize] as usize;
            let eln = elen[i];
            if eln <= 0 {
                continue;
            }
            let nvi = -nv[i];
            let wnvi = mark - nvi;
            for p in cp[i]..cp[i] + eln {
                let e = ci[p as usize] as usize;
                if w[e] >= mark {
                    w[e] -= nvi;
                } else if w[e] != 0 {
                    w[e] = degree[e] + wnvi;
                }
            }
        }
        for pk in pk1..pk2 {
            let i = ci[pk as usize] as usize;
            let p1 = cp[i];
            let p2 = p1 + elen[i] - 1;
            let mut pn = p1;
            let (mut h, mut d) = (0usize, 0isize);
            for p in p1..=p2 {
                let e = ci[p as usize] as usize;
                if w[e] != 0 {
                    let dext = w[e] - mark;
                    if dext > 0 {
                        d += dext;
                        ci[pn as usize] = e as isize;
                        pn += 1;
                        h = h.wrapping_add(e);
                    } else {
                        cp[e] = flip(k as isize);
                        w[e] = 0;
                    }
                }
            }
            elen[i] = pn - p1 + 1;
            let p3 = pn;
            let p4 = p1 + len[i];
            for p in p2 + 1..p4 {
                let j = ci[p as usize] as usize;
                let nvj = nv[j];
                if nvj <= 0 {
                    continue;
                }
                d += nvj;
                ci[pn as usize] = j as isize;
                pn += 1;
                h = h.wrapping_add(j);
            }
            if d == 0 {
                cp[i] = flip(k as isize);
                let nvi = -nv[i];
                dk -= nvi;
                nvk += nvi;
                nel += nvi;
                nv[i] = 0;
                elen[i] = E;
            } else {
                degree[i] = degree[i].min(d);
                ci[pn as usize] = ci[p3 as usize];
                ci[p3 as usize] = ci[p1 as usize];
                ci[p1 as usize] = k as isize;
                len[i] = pn - p1 + 1;
                let h = h % n;
                next[i] = hhead[h];
                hhead[h] = i as isize;
                last[i] = h as isize;
            }
        }
        degree[k] = dk;
        lemax = lemax.max(dk);
        mark = clear(mark + lemax, lemax, &mut w);
        for pk in pk1..pk2 {
            let i = ci[pk as usize] as usize;
            if nv[i] >= 0 {
                continue;
            }
            let h = last[i] as usize;
            let mut i = hhead[h];
            hhead[h] = E;
            while i != E && next[i as usize] != E {
                let iu = i as usize;
                let (ln, eln) = (len[iu], elen[iu]);
                for p in cp[iu] + 1..cp[iu] + ln {
                    w[ci[p as usize] as usize] = mark;
                }
                let mut jlast = iu;
                let mut j = next[iu];
                while j != E {
                    let ju = j as usize;
                    let same = len[ju] == ln
                        && elen[ju] == eln
                        && (cp[ju] + 1..cp[ju] + ln).all(|p| w[ci[p as usize] as usize] == mark);
                    if same {
                        cp[ju] = flip(i);
                        nv[iu] += nv[ju];
                        nv[ju] = 0;
                        elen[ju] = E;
                        j = next[ju];
                        next[jlast] = j;
                    } else {
                        jlast = ju;
                        j = next[ju];
                    }
                }
                i = next[iu];
                mark += 1;
            }
        }
        let mut p = pk1;
        for pk in pk1..pk2 {
            let i = ci[pk as usize] as usize;
            let nvi = -nv[i];
            if nvi <= 0 {
                continue;
            }
            nv[i] = nvi;
            let d = (degree[i] + dk - nvi).min(ni - nel - nvi).max(0);
            if head[d as usize] != E {
                last[head[d as usize] as usize] = i as isize;
            }
            next[i] = head[d as usize];
            last[i] = E;
            head[d as usize] = i as isize;
            mindeg = mindeg.min(d as usize);
            degree[i] = d;
            ci[p as usize] = i as isize;
            p += 1;
        }
        nv[k] = nvk;
        len[k] = p - pk1;
        if len[k] == 0 {
            cp[k] = E;
            w[k] = 0;
        }
        if elenk != 0 {
            cnz = p;
        }
    }
    // Postorder of the assembly tree.
    for v in &mut cp[..n] {
        *v = flip(*v);
    }
    head.fill(E);
    for j in (0..=n).rev().filter(|&j| nv[j] <= 0) {
        next[j] = head[cp[j] as usize];
        head[cp[j] as usize] = j as isize;
    }
    for e in (0..=n).rev().filter(|&e| nv[e] > 0) {
        if cp[e] != E {
            next[e] = head[cp[e] as usize];
            head[cp[e] as usize] = e as isize;
        }
    }
    let mut order = Vec::with_capacity(n + 1);
    let mut stack = Vec::new();
    for root in (0..=n).filter(|&i| cp[i] == E) {
        stack.push(root);
        while let Some(&top) = stack.last() {
            let child = head[top];
            if child == E {
                order.push(top);
                stack.pop();
            } else {
                head[top] = next[child as usize];
                stack.push(child as usize);
            }
        }
    }
    order.retain(|&i| i != n);
    Some(order)
}

pub struct Ldl {
    n: usize,
    /// Position of every original index in the elimination order.
    place: Vec<usize>,
    /// First column of every supernode, and one past the last.
    first: Vec<usize>,
    of: Vec<usize>,
    row_start: Vec<usize>,
    rows: Vec<u32>,
    data_start: Vec<usize>,
    data: Vec<f64>,
    pub d: Vec<f64>,
    /// Target of every input entry in `data`.
    target: Vec<usize>,
    pub flops: f64,
}

/// `c[i] -= sum_k a[i + k*la] * b[k]` for one column of the update.
#[inline(always)]
fn column(c: &mut [f64], a: &[f64], la: usize, b: &[f64]) {
    let n = c.len();
    let mut k = 0;
    while k + 4 <= b.len() {
        let (b0, b1, b2, b3) = (b[k], b[k + 1], b[k + 2], b[k + 3]);
        let a0 = &a[k * la..k * la + n];
        let a1 = &a[(k + 1) * la..(k + 1) * la + n];
        let a2 = &a[(k + 2) * la..(k + 2) * la + n];
        let a3 = &a[(k + 3) * la..(k + 3) * la + n];
        for i in 0..n {
            c[i] -= a0[i] * b0 + a1[i] * b1 + a2[i] * b2 + a3[i] * b3;
        }
        k += 4;
    }
    while k < b.len() {
        let (bk, ak) = (b[k], &a[k * la..k * la + n]);
        for i in 0..n {
            c[i] -= ak[i] * bk;
        }
        k += 1;
    }
}

/// Lower part of `C -= L D L'` for the rows `p..` of a descendant panel, `wide` columns.
#[inline(always)]
fn update(c: &mut [f64], panel: &[f64], lead: usize, p: usize, wide: usize, d: &[f64], b: &mut [f64]) {
    let high = lead - p;
    for j in 0..wide {
        for (k, dk) in d.iter().enumerate() {
            b[k] = panel[p + j + k * lead] * dk;
        }
        column(&mut c[j * high + j..(j + 1) * high], &panel[p + j..], lead, &b[..d.len()]);
    }
}

#[cfg(target_arch = "x86_64")]
#[target_feature(enable = "avx2,fma")]
unsafe fn update_wide(c: &mut [f64], panel: &[f64], lead: usize, p: usize, wide: usize, d: &[f64], b: &mut [f64]) {
    update(c, panel, lead, p, wide, d, b)
}

fn kernel(c: &mut [f64], panel: &[f64], lead: usize, p: usize, wide: usize, d: &[f64], b: &mut [f64]) {
    #[cfg(target_arch = "x86_64")]
    if std::is_x86_feature_detected!("avx2") && std::is_x86_feature_detected!("fma") {
        // SAFETY: the features were detected and the body is safe code.
        return unsafe { update_wide(c, panel, lead, p, wide, d, b) };
    }
    update(c, panel, lead, p, wide, d, b)
}

impl Ldl {
    /// Analyses the pattern of the entries `(i, j)`. Every diagonal must be present.
    /// Returns nothing when the factor
    /// would exceed `limit` numbers or `stop` says so.
    pub fn new(n: usize, entries: &[(u32, u32)], limit: usize, stop: &dyn Fn() -> bool) -> Option<Self> {
        // Full pattern without duplicates.
        let mut start = vec![0usize; n + 1];
        for &(i, j) in entries.iter().filter(|e| e.0 != e.1) {
            start[i as usize + 1] += 1;
            start[j as usize + 1] += 1;
        }
        for i in 0..n {
            start[i + 1] += start[i];
        }
        let mut next = start.clone();
        let mut index = vec![0u32; start[n]];
        for &(i, j) in entries.iter().filter(|e| e.0 != e.1) {
            for (a, b) in [(i, j), (j, i)] {
                index[next[a as usize]] = b;
                next[a as usize] += 1;
            }
        }
        let mut seen = vec![NONE; n];
        let (mut kept, mut from) = (0, 0);
        for i in 0..n {
            let to = start[i + 1];
            for p in from..to {
                let j = index[p];
                if seen[j as usize] != i {
                    seen[j as usize] = i;
                    index[kept] = j;
                    kept += 1;
                }
            }
            from = to;
            start[i + 1] = kept;
        }
        index.truncate(kept);
        let order = amd(n, &start, &index, stop)?;
        let mut place = vec![0usize; n];
        order.iter().enumerate().for_each(|(k, &i)| place[i] = k);
        // Elimination tree and column counts by row subtrees.
        let mut parent = vec![NONE; n];
        let mut mark = vec![NONE; n];
        let mut count = vec![1usize; n];
        let mut total = n;
        for k in 0..n {
            mark[k] = k;
            for &j in &index[start[order[k]]..start[order[k] + 1]] {
                let mut i = place[j as usize];
                while i < k && mark[i] != k {
                    if parent[i] == NONE {
                        parent[i] = k;
                    }
                    count[i] += 1;
                    total += 1;
                    mark[i] = k;
                    i = parent[i];
                }
            }
            if total > limit {
                return None;
            }
        }
        // Postorder of the elimination tree, so that chains are contiguous.
        let mut head = vec![NONE; n + 1];
        let mut link = vec![NONE; n];
        for k in (0..n).rev() {
            let p = parent[k].min(n);
            link[k] = head[p];
            head[p] = k;
        }
        let mut post = Vec::with_capacity(n);
        let mut stack = Vec::new();
        let mut root = head[n];
        while root != NONE {
            stack.push(root);
            while let Some(&top) = stack.last() {
                let c = head[top];
                if c == NONE {
                    post.push(top);
                    stack.pop();
                } else {
                    head[top] = link[c];
                    stack.push(c);
                }
            }
            root = link[root];
        }
        let mut rank = vec![0usize; n];
        post.iter().enumerate().for_each(|(k, &i)| rank[i] = k);
        let order: Vec<usize> = post.iter().map(|&i| order[i]).collect();
        let parent: Vec<usize> = post.iter().map(|&i| if parent[i] == NONE { NONE } else { rank[parent[i]] }).collect();
        let count: Vec<usize> = post.iter().map(|&i| count[i]).collect();
        order.iter().enumerate().for_each(|(k, &i)| place[i] = k);
        // Supernodes: a chain in the tree whose columns nest, with a little padding.
        let mut children = vec![0u32; n];
        parent.iter().filter(|&&p| p != NONE).for_each(|&p| children[p] += 1);
        let mut first = vec![0usize];
        let mut padding = 0usize;
        for k in 1..n {
            let f = *first.last().unwrap();
            let wide = k - f;
            let miss = (count[k] + 1).saturating_sub(count[k - 1]);
            let fits = parent[k - 1] == k && wide < 128;
            let grow = padding + miss * wide;
            let full = (wide + 1) * (count[k] + wide);
            if fits && (miss == 0 && children[k] == 1 || grow * 8 < full || wide < 4 && grow < 16) {
                padding = grow;
            } else {
                first.push(k);
                padding = 0;
            }
        }
        if n > 0 {
            first.push(n);
        }
        let blocks = first.len() - 1;
        let mut of = vec![0usize; n];
        for s in 0..blocks {
            of[first[s]..first[s + 1]].fill(s);
        }
        // Row structure: own columns, then the union of the children and the matrix.
        let mut child = vec![Vec::new(); blocks];
        let mut row_start = vec![0usize];
        let mut rows: Vec<u32> = Vec::with_capacity(total / 2);
        let mut data_start = vec![0usize];
        let mut flops = 0.0;
        mark.fill(NONE);
        for s in 0..blocks {
            let (f, l) = (first[s], first[s + 1]);
            let base = rows.len();
            for k in f..l {
                mark[k] = s;
                rows.push(k as u32);
            }
            for k in f..l {
                for &j in &index[start[order[k]]..start[order[k] + 1]] {
                    let i = place[j as usize];
                    if i >= l && mark[i] != s {
                        mark[i] = s;
                        rows.push(i as u32);
                    }
                }
            }
            for &c in &child[s] {
                let c: usize = c;
                for p in row_start[c] + first[c + 1] - first[c]..row_start[c + 1] {
                    let i = rows[p] as usize;
                    if i >= l && mark[i] != s {
                        mark[i] = s;
                        rows.push(i as u32);
                    }
                }
            }
            rows[base + l - f..].sort_unstable();
            if let Some(&i) = rows.get(base + l - f) {
                child[of[i as usize]].push(s);
            }
            let high = rows.len() - base;
            row_start.push(rows.len());
            data_start.push(data_start[s] + high * (l - f));
            flops += (l - f) as f64 * (high * high) as f64;
            if data_start[s + 1] > limit * 2 {
                return None;
            }
        }
        let target = entries
            .iter()
            .map(|&(i, j)| {
                let (a, b) = (place[i as usize], place[j as usize]);
                let (row, col) = (a.max(b), a.min(b));
                let s = of[col];
                let r = &rows[row_start[s]..row_start[s + 1]];
                let at = if row < first[s + 1] { row - first[s] } else { r.partition_point(|&v| (v as usize) < row) };
                data_start[s] + (col - first[s]) * r.len() + at
            })
            .collect();
        let data = vec![0.0; *data_start.last().unwrap()];
        Some(Self { n, place, first, of, row_start, rows, data_start, data, d: vec![0.0; n], target, flops })
    }

    /// Factors the matrix with one value per entry of `new`. `positive[i]` is the
    /// expected sign of pivot `i`. Returns the number of negative pivots, or
    /// nothing when `stop` says so between two supernodes or a pivot is not finite.
    pub fn factor(&mut self, values: &[f64], positive: &[bool], stop: &dyn Fn() -> bool) -> Option<usize> {
        self.data.fill(0.0);
        for (&t, &v) in self.target.iter().zip(values) {
            self.data[t] += v;
        }
        let blocks = self.first.len() - 1;
        let mut sign = vec![true; self.n];
        for i in 0..self.n {
            sign[self.place[i]] = positive[i];
        }
        // Lists of finished supernodes by the block of their next unused row.
        let mut head = vec![NONE; blocks];
        let mut link = vec![NONE; blocks];
        let mut used = vec![0usize; blocks];
        let mut map = vec![0usize; self.n];
        let mut work = Vec::new();
        let mut b = vec![0.0; 256];
        let mut negative = 0;
        for s in 0..blocks {
            if s % 32 == 0 && stop() {
                return None;
            }
            let (f, l) = (self.first[s], self.first[s + 1]);
            let wide = l - f;
            let rows = &self.rows[self.row_start[s]..self.row_start[s + 1]];
            let high = rows.len();
            rows.iter().enumerate().for_each(|(k, &r)| map[r as usize] = k);
            let (done, rest) = self.data.split_at_mut(self.data_start[s]);
            let own = &mut rest[..high * wide];
            let mut next = head[s];
            while next != NONE {
                let c = next;
                next = link[c];
                let r = &self.rows[self.row_start[c]..self.row_start[c + 1]];
                let (lead, p) = (r.len(), used[c]);
                let many = r[p..].partition_point(|&v| (v as usize) < l);
                let size = lead - p;
                if work.len() < size * many {
                    work.resize(size * many, 0.0);
                }
                let panel = &done[self.data_start[c]..self.data_start[c + 1]];
                let dc = &self.d[self.first[c]..self.first[c + 1]];
                let area = &mut work[..size * many];
                area.fill(0.0);
                kernel(area, panel, lead, p, many, dc, &mut b);
                for j in 0..many {
                    let col = &mut own[(r[p + j] as usize - f) * high..][..high];
                    for i in j..size {
                        col[map[r[p + i] as usize]] += area[j * size + i];
                    }
                }
                used[c] = p + many;
                if used[c] < lead {
                    let t = self.of[r[used[c]] as usize];
                    link[c] = head[t];
                    head[t] = c;
                }
            }
            // Dense factorisation of the panel, column by column inside narrow blocks.
            let mut block = 0;
            while block < wide {
                let end = (block + 16).min(wide);
                for j in block..end {
                    let mut pivot = own[j * high + j];
                    if !pivot.is_finite() {
                        return None;
                    }
                    if pivot.abs() < 1e-14 {
                        pivot = if sign[f + j] { 1e-8 } else { -1e-8 };
                    }
                    negative += usize::from(pivot < 0.0);
                    self.d[f + j] = pivot;
                    let (left, right) = own.split_at_mut((j + 1) * high);
                    let col = &mut left[j * high..];
                    col[j] = 1.0;
                    for v in &mut col[j + 1..] {
                        *v /= pivot;
                    }
                    for t in j + 1..end {
                        let factor = col[t] * pivot;
                        if factor != 0.0 {
                            let other = &mut right[(t - j - 1) * high..(t - j) * high];
                            for i in t..high {
                                other[i] -= factor * col[i];
                            }
                        }
                    }
                }
                if end < wide {
                    // The rest of the panel gets the whole narrow block at once.
                    let size = high - end;
                    let many = wide - end;
                    if work.len() < size * many {
                        work.resize(size * many, 0.0);
                    }
                    let area = &mut work[..size * many];
                    area.fill(0.0);
                    kernel(area, &own[block * high..end * high], high, end, many, &self.d[f + block..f + end], &mut b);
                    for j in 0..many {
                        let col = &mut own[(end + j) * high + end..(end + j + 1) * high];
                        for i in j..size {
                            col[i] += area[j * size + i];
                        }
                    }
                }
                block = end;
            }
            if high > wide {
                used[s] = wide;
                let t = self.of[rows[wide] as usize];
                link[s] = head[t];
                head[t] = s;
            }
        }
        Some(negative)
    }

    pub fn solve(&self, x: &mut [f64], work: &mut Vec<f64>) {
        work.clear();
        work.resize(self.n, 0.0);
        for i in 0..self.n {
            work[self.place[i]] = x[i];
        }
        let blocks = self.first.len() - 1;
        for s in 0..blocks {
            let (f, wide) = (self.first[s], self.first[s + 1] - self.first[s]);
            let rows = &self.rows[self.row_start[s]..self.row_start[s + 1]];
            let high = rows.len();
            for j in 0..wide {
                let v = work[f + j];
                if v != 0.0 {
                    let col = &self.data[self.data_start[s] + j * high..][..high];
                    for i in j + 1..high {
                        work[rows[i] as usize] -= col[i] * v;
                    }
                }
            }
        }
        work.iter_mut().zip(&self.d).for_each(|(v, d)| *v /= d);
        for s in (0..blocks).rev() {
            let (f, wide) = (self.first[s], self.first[s + 1] - self.first[s]);
            let rows = &self.rows[self.row_start[s]..self.row_start[s + 1]];
            let high = rows.len();
            for j in (0..wide).rev() {
                let col = &self.data[self.data_start[s] + j * high..][..high];
                let sum: f64 = (j + 1..high).map(|i| col[i] * work[rows[i] as usize]).sum();
                work[f + j] -= sum;
            }
        }
        for i in 0..self.n {
            x[i] = work[self.place[i]];
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::util::Rng;

    #[test]
    fn solves_random_indefinite_systems() {
        let mut r = Rng::new(3);
        for round in 0..60 {
            let n = 1 + r.below(120);
            let mut entries: Vec<(u32, u32)> = (0..n as u32).map(|i| (i, i)).collect();
            for _ in 0..r.below(4 * n) {
                entries.push((r.below(n) as u32, r.below(n) as u32));
            }
            if round % 5 == 0 {
                (1..n as u32).for_each(|i| entries.push((i, 0)));
            }
            let positive: Vec<bool> = (0..n).map(|_| r.unit() < 0.6).collect();
            let mut values: Vec<f64> = entries.iter().map(|_| r.normal()).collect();
            for i in 0..n {
                values[i] = if positive[i] { 60.0 } else { -60.0 };
            }
            let want: Vec<f64> = (0..n).map(|_| r.normal()).collect();
            let mut x = vec![0.0; n];
            for (&(i, j), v) in entries.iter().zip(&values) {
                x[i as usize] += v * want[j as usize];
                if i != j {
                    x[j as usize] += v * want[i as usize];
                }
            }
            let mut f = Ldl::new(n, &entries, 1 << 20, &|| false).unwrap();
            f.factor(&values, &positive, &|| false).unwrap();
            f.solve(&mut x, &mut Vec::new());
            for i in 0..n {
                assert!((x[i] - want[i]).abs() < 1e-6, "{round} {n} {i} {} {}", x[i], want[i]);
            }
        }
    }
}
