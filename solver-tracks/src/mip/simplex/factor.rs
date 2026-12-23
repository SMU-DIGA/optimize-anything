//! LU factors of the basis: Markowitz pivoting, Forrest-Tomlin updates (Forrest and Tomlin
//! 1972, Suhl and Suhl 1993) and hypersparse solves (Gilbert and Peierls 1988, Hall and
//! McKinnon 2005).
//!
//! A basic column is known by its pivot row. So U is triangular under an order of the rows,
//! solves work in place, and an update only moves one row to the end of that order.
//!
//! The update, the row transformations and the switch between searches and scans follow
//! `util/HFactor.cpp`. Parts follow HiGHS 1.10.0, Copyright (c) 2024 HiGHS, MIT License; see
//! THIRD_PARTY.md.
use std::cell::RefCell;

const GONE: u32 = u32::MAX;
/// Smaller results count as zero.
const TINY: f64 = 1e-14;
/// Above this share of nonzeros a scan is cheaper than a search for them.
const DENSE: f64 = 0.1;

/// Dense values with the list of places that may be nonzero. `whole` means that the list is unknown.
#[derive(Clone, Debug, Default)]
pub struct Work {
    pub v: Vec<f64>,
    pub list: Vec<u32>,
    pub whole: bool,
    /// Usual share of nonzeros in the results.
    pub density: f64,
    /// Partial solves in a row that would have needed too much.
    missed: u32,
}

impl Work {
    pub fn new(m: usize) -> Self {
        Self { v: vec![0.0; m], ..Self::default() }
    }
    pub fn clear(&mut self) {
        if self.whole || self.list.len() * 4 > self.v.len() {
            self.v.fill(0.0);
        } else {
            for &i in &self.list {
                self.v[i as usize] = 0.0;
            }
        }
        self.list.clear();
        self.whole = false;
    }
    /// For right hand sides only: a place may be listed twice.
    #[inline]
    pub fn add(&mut self, i: usize, a: f64) {
        self.v[i] += a;
        self.list.push(i as u32);
    }
    pub fn copy(&mut self, other: &Work) {
        self.clear();
        for (i, a) in other.iter() {
            self.add(i, a);
        }
    }
    /// Entries of a result.
    #[inline]
    pub fn iter(&self) -> impl Iterator<Item = (usize, f64)> + '_ {
        self.list.iter().map(|&i| (i as usize, self.v[i as usize]))
    }
}

/// Lists that grow and shrink inside one arena.
#[derive(Clone, Debug, Default)]
struct Lists {
    start: Vec<usize>,
    len: Vec<u32>,
    room: Vec<u32>,
    index: Vec<u32>,
    value: Vec<f64>,
}

impl Lists {
    /// Empty lists, laid out in the given order. `len` tells how long each will be.
    fn reset(&mut self, order: &[u32], len: impl Fn(usize) -> u32, spare: u32) {
        let m = order.len();
        self.start.resize(m, 0);
        self.room.resize(m, 0);
        let mut total = 0;
        for &k in order {
            let (k, room) = (k as usize, len(k as usize) + spare);
            (self.start[k], self.room[k]) = (total, room);
            total += room as usize;
        }
        self.len.clear();
        self.len.resize(m, 0);
        // Old contents beyond the lengths do no harm.
        self.index.resize(total, 0);
        self.value.resize(total, 0.0);
    }
    /// The next entry of a list that has room.
    #[inline]
    fn fill(&mut self, k: usize, i: u32, a: f64) {
        let at = self.start[k] + self.len[k] as usize;
        (self.index[at], self.value[at]) = (i, a);
        self.len[k] += 1;
    }
    #[inline]
    fn range(&self, k: usize) -> std::ops::Range<usize> {
        self.start[k]..self.start[k] + self.len[k] as usize
    }
    fn push(&mut self, k: usize, i: u32, a: f64) {
        if self.len[k] == self.room[k] {
            let old = self.range(k);
            self.start[k] = self.index.len();
            self.room[k] = 2 * self.room[k] + 4;
            self.index.extend_from_within(old.clone());
            self.value.extend_from_within(old);
            self.index.resize(self.start[k] + self.room[k] as usize, 0);
            self.value.resize(self.start[k] + self.room[k] as usize, 0.0);
        }
        self.fill(k, i, a);
    }
    fn remove(&mut self, k: usize, i: u32) {
        let r = self.range(k);
        if let Some(at) = self.index[r.clone()].iter().position(|&x| x == i) {
            (self.index[r.start + at], self.value[r.start + at]) = (self.index[r.end - 1], self.value[r.end - 1]);
            self.len[k] -= 1;
        }
    }
}

#[derive(Clone, Debug, Default)]
struct Search {
    mark: Vec<bool>,
    stack: Vec<(u32, usize)>,
    found: Vec<u32>,
}

impl Search {
    /// Lists in `found` everything that `from` reaches, successors first.
    /// False if that is more than `limit`.
    fn reach(&mut self, links: &Lists, from: &[u32], limit: usize) -> bool {
        self.found.clear();
        self.stack.clear();
        for &s in from {
            if std::mem::replace(&mut self.mark[s as usize], true) {
                continue;
            }
            self.stack.push((s, links.start[s as usize]));
            while let Some(top) = self.stack.last_mut() {
                let end = links.start[top.0 as usize] + links.len[top.0 as usize] as usize;
                let mut next = GONE;
                while top.1 < end {
                    let c = links.index[top.1];
                    top.1 += 1;
                    if !std::mem::replace(&mut self.mark[c as usize], true) {
                        if links.len[c as usize] == 0 {
                            self.found.push(c);
                        } else {
                            next = c;
                            break;
                        }
                    }
                }
                if next == GONE {
                    self.found.push(top.0);
                    self.stack.pop();
                } else {
                    self.stack.push((next, links.start[next as usize]));
                }
                if self.stack.len() + self.found.len() > limit {
                    self.found.iter().chain(self.stack.iter().map(|e| &e.0)).for_each(|&i| self.mark[i as usize] = false);
                    return false;
                }
            }
        }
        self.found.iter().for_each(|&i| self.mark[i as usize] = false);
        true
    }
}

#[derive(Clone, Debug, Default)]
pub struct Factor {
    m: usize,
    /// Multipliers by pivot row, and the pivot rows by the row they reach.
    lower: Lists,
    lower_rows: Lists,
    /// Rows with entries in `lower` or `lower_rows`, in elimination order.
    lower_order: Vec<u32>,
    lower_rows_order: Vec<u32>,
    /// U without its diagonal, the entries of a column and of a row.
    upper: Lists,
    upper_rows: Lists,
    diagonal: Vec<f64>,
    /// Elimination order with gaps, and the place of every row in it.
    order: Vec<u32>,
    slot: Vec<u32>,
    /// Row transformations of the updates: `x[row] -= sum of value * x[index]`.
    eta_row: Vec<u32>,
    eta_start: Vec<usize>,
    eta_index: Vec<u32>,
    eta_value: Vec<f64>,
    /// Results before and after U that the next update needs.
    spike: Vec<(u32, f64)>,
    partial: Vec<(u32, f64)>,
    search: RefCell<Search>,
    /// Entries of the factors after `build`, of U now, and the work that updates have added so far.
    base: usize,
    fill: usize,
    wear: usize,
}

impl Factor {
    pub fn updates(&self) -> usize {
        self.eta_row.len()
    }

    /// True if new factors pay off, because the solves got more expensive or many updates have passed.
    pub fn stale(&self) -> bool {
        let k = self.updates();
        k >= 100 + (self.m / 100).min(400) || (k >= 50 && self.wear > 4 * (self.base + self.m))
    }

    /// Factors the columns. `Ok` has the pivot row of every column, `Err` the columns without
    /// a usable pivot, each with a row that is left over.
    pub fn build(&mut self, m: usize, columns: &dyn Fn(usize, &mut Vec<(u32, f64)>)) -> Result<Vec<u32>, Vec<(usize, usize)>> {
        self.m = m;
        self.eta_row.clear();
        self.eta_start.clear();
        self.eta_start.push(0);
        self.eta_index.clear();
        self.eta_value.clear();
        // Both factors in elimination order: entries, and where the ones of a pivot end. U names columns here.
        let mut pivots: Vec<(u32, u32, f64)> = Vec::with_capacity(m);
        let mut upper: Vec<(u32, f64)> = Vec::new();
        let mut lower: Vec<(u32, f64)> = Vec::new();
        let mut ends: Vec<(usize, usize)> = Vec::with_capacity(m);
        let mut entries = Vec::new();
        let mut col_start = Vec::with_capacity(m + 1);
        let mut row_start = vec![0usize; m + 2];
        col_start.push(0);
        for q in 0..m {
            columns(q, &mut entries);
            col_start.push(entries.len());
        }
        for e in &entries {
            row_start[e.0 as usize + 2] += 1;
        }
        for i in 0..m {
            row_start[i + 2] += row_start[i + 1];
        }
        let mut by_row = vec![(0u32, 0.0f64); entries.len()];
        for q in 0..m {
            for &(i, a) in &entries[col_start[q]..col_start[q + 1]] {
                let at = &mut row_start[i as usize + 1];
                by_row[*at] = (q as u32, a);
                *at += 1;
            }
        }
        let (mut row_done, mut col_done) = (vec![false; m], vec![false; m]);
        // Singletons need no elimination, so they are taken from the flat arrays first.
        let mut col_count: Vec<u32> = (0..m).map(|q| (col_start[q + 1] - col_start[q]) as u32).collect();
        let mut row_count = vec![0u32; m];
        let mut single_cols: Vec<u32> = (0..m as u32).filter(|&q| col_count[q as usize] == 1).collect();
        let mut single_rows: Vec<u32> = Vec::new();
        while let Some(q) = single_cols.pop() {
            let q = q as usize;
            let found = entries[col_start[q]..col_start[q + 1]].iter().find(|e| !row_done[e.0 as usize]);
            let Some(&(p, pivot)) = found.filter(|e| !col_done[q] && e.1.abs() > 1e-7) else { continue };
            let p = p as usize;
            (row_done[p], col_done[q]) = (true, true);
            for &(c, u) in &by_row[row_start[p]..row_start[p + 1]] {
                if !col_done[c as usize] {
                    upper.push((c, u));
                    col_count[c as usize] -= 1;
                    if col_count[c as usize] == 1 {
                        single_cols.push(c);
                    }
                }
            }
            pivots.push((p as u32, q as u32, pivot));
            ends.push((upper.len(), 0));
        }
        for i in (0..m).filter(|&i| !row_done[i]) {
            row_count[i] = by_row[row_start[i]..row_start[i + 1]].iter().filter(|e| !col_done[e.0 as usize]).count() as u32;
            if row_count[i] == 1 {
                single_rows.push(i as u32);
            }
        }
        while let Some(p) = single_rows.pop() {
            let p = p as usize;
            let found = by_row[row_start[p]..row_start[p + 1]].iter().find(|e| !col_done[e.0 as usize]);
            let Some(&(q, pivot)) = found.filter(|_| !row_done[p]) else { continue };
            let q = q as usize;
            let active = || entries[col_start[q]..col_start[q + 1]].iter().filter(|e| !row_done[e.0 as usize] && e.0 as usize != p);
            let top = active().fold(0.0f64, |t, e| t.max(e.1.abs()));
            if pivot.abs() < 1e-7 || pivot.abs() < 0.01 * top {
                continue;
            }
            let first = lower.len();
            lower.extend(active().map(|&(i, a)| (i, a / pivot)));
            (row_done[p], col_done[q]) = (true, true);
            for &(i, _) in &lower[first..] {
                row_count[i as usize] -= 1;
                if row_count[i as usize] == 1 {
                    single_rows.push(i);
                }
            }
            pivots.push((p as u32, q as u32, pivot));
            ends.push((upper.len(), lower.len()));
        }
        if pivots.len() < m {
            let (rows, cols): (Vec<_>, Vec<_>) = (0..m)
                .map(|k| {
                    let row = by_row[row_start[k]..row_start[k + 1]].iter().filter(|e| !row_done[k] && !col_done[e.0 as usize]).copied();
                    let col = entries[col_start[k]..col_start[k + 1]].iter().filter(|e| !col_done[k] && !row_done[e.0 as usize]).map(|e| e.0);
                    (row.collect::<Vec<_>>(), col.collect::<Vec<_>>())
                })
                .unzip();
            let mut kernel = Kernel { rows, cols, row_done, col_done, pivots, upper, lower, ends };
            kernel.eliminate(m);
            if kernel.pivots.len() < m {
                let left = (0..m).filter(|&i| !kernel.row_done[i]);
                return Err((0..m).filter(|&q| !kernel.col_done[q]).zip(left).collect());
            }
            Kernel { pivots, upper, lower, ends, .. } = kernel;
        }
        Ok(self.finish(m, &pivots, &mut upper, &lower, &ends))
    }

    /// Both factors by rows and by columns.
    fn finish(&mut self, m: usize, pivots: &[(u32, u32, f64)], upper: &mut [(u32, f64)], lower: &[(u32, f64)], ends: &[(usize, usize)]) -> Vec<u32> {
        let mut row_of = vec![0u32; m];
        self.order.clear();
        self.slot.resize(m, 0);
        self.diagonal.resize(m, 0.0);
        for (k, &(p, q, pivot)) in pivots.iter().enumerate() {
            row_of[q as usize] = p;
            self.order.push(p);
            self.slot[p as usize] = k as u32;
            self.diagonal[p as usize] = pivot;
        }
        upper.iter_mut().for_each(|e| e.0 = row_of[e.0 as usize]);
        let order = &self.order;
        // The entries of a pivot are a row of U and a column of L.
        let slot = &self.slot;
        let mut across_len = vec![0u32; m];
        let mut fill = |by: &mut Lists, across: &mut Lists, list: &[(u32, f64)], end: &dyn Fn(usize) -> usize, spare: u32| {
            let start = |k: usize| if k == 0 { 0 } else { end(k - 1) };
            across_len.fill(0);
            list.iter().for_each(|e| across_len[e.0 as usize] += 1);
            by.reset(order, |p| (end(slot[p] as usize) - start(slot[p] as usize)) as u32, spare);
            across.reset(order, |i| across_len[i], spare);
            let mut from = 0;
            for (k, &p) in order.iter().enumerate() {
                let to = end(k);
                for &(i, a) in &list[from..to] {
                    by.fill(p as usize, i, a);
                    across.fill(i as usize, p, a);
                }
                from = to;
            }
        };
        fill(&mut self.upper_rows, &mut self.upper, upper, &|k| ends[k].0, 4);
        if lower.is_empty() {
            // The basis is a permuted triangle.
            self.lower.reset(&[], |_| 0, 0);
            self.lower.len.resize(m, 0);
            self.lower_rows.clone_from(&self.lower);
        } else {
            fill(&mut self.lower, &mut self.lower_rows, lower, &|k| ends[k].1, 0);
        }
        let used = |lists: &Lists| order.iter().copied().filter(|&p| lists.len[p as usize] > 0).collect();
        self.lower_order = used(&self.lower);
        self.lower_rows_order = used(&self.lower_rows);
        self.search.get_mut().mark.resize(m, false);
        self.fill = upper.len();
        self.base = upper.len() + lower.len();
        self.wear = 0;
        row_of
    }

    /// Solves with one triangle. `order` is a valid order of all rows that have entries or a diagonal.
    fn triangle<'a>(&self, links: &Lists, diagonal: Option<&[f64]>, order: impl Iterator<Item = &'a u32>, x: &mut Work) {
        if diagonal.is_none() && !x.whole && x.list.iter().all(|&i| links.len[i as usize] == 0) {
            return;
        }
        let mut search = self.search.borrow_mut();
        let few = !x.whole && x.density < DENSE && x.list.len() * 10 < self.m.max(100);
        let sparse = few && search.reach(links, &x.list, self.m / 8 + 20);
        let step = |p: usize, v: &mut [f64]| {
            let mut t = v[p];
            if t.abs() < TINY {
                v[p] = 0.0;
                return false;
            }
            if let Some(d) = diagonal {
                t /= d[p];
                v[p] = t;
            }
            let r = links.range(p);
            for (&i, &a) in links.index[r.clone()].iter().zip(&links.value[r]) {
                v[i as usize] -= a * t;
            }
            true
        };
        x.list.clear();
        if sparse {
            for &p in search.found.iter().rev() {
                if step(p as usize, &mut x.v) {
                    x.list.push(p);
                }
            }
        } else {
            for &p in order {
                if p != GONE && step(p as usize, &mut x.v) {
                    x.list.push(p);
                }
            }
            // Rows without entries are not in the order of L.
            x.whole = diagonal.is_none();
        }
    }

    /// Solves `B y = x` in place, from rows to places of the basis.
    pub fn ftran(&self, x: &mut Work) {
        self.before_upper(x);
        self.after_lower(x);
    }

    /// The same for the entering column of the next `update`.
    pub fn ftran_entering(&mut self, x: &mut Work) {
        self.before_upper(x);
        self.spike.clear();
        if x.whole {
            self.spike.extend(x.v.iter().enumerate().filter(|e| e.1.abs() > TINY).map(|(i, &a)| (i as u32, a)));
        } else {
            let mark = &mut self.search.get_mut().mark;
            for &i in &x.list {
                if x.v[i as usize].abs() > TINY && !std::mem::replace(&mut mark[i as usize], true) {
                    self.spike.push((i, x.v[i as usize]));
                }
            }
            self.spike.iter().for_each(|e| mark[e.0 as usize] = false);
        }
        self.after_lower(x);
    }

    /// Solves `B y = x` in place, but only the places in `wanted` are sure to be right. A step needs
    /// the result only where the entering column has entries, and those often depend on a small
    /// part of U. The nonzeros of `x` need not be known afterwards.
    pub fn ftran_at(&self, x: &mut Work, wanted: &[u32]) {
        self.before_upper(x);
        let mut search = self.search.borrow_mut();
        let known = x.missed < 8 && wanted.len() * 10 < self.m.max(100) && search.reach(&self.upper_rows, wanted, self.m / 8 + 20);
        if !known {
            drop(search);
            // Try again now and then.
            x.missed = if x.missed < 100 { x.missed + 1 } else { 0 };
            return self.after_lower(x);
        }
        x.missed = 0;
        for &p in &search.found {
            let r = self.upper_rows.range(p as usize);
            let t: f64 = self.upper_rows.index[r.clone()].iter().zip(&self.upper_rows.value[r]).map(|(&j, a)| a * x.v[j as usize]).sum();
            x.v[p as usize] = (x.v[p as usize] - t) / self.diagonal[p as usize];
        }
        x.list.extend_from_slice(&search.found);
    }

    fn before_upper(&self, x: &mut Work) {
        self.triangle(&self.lower, None, self.lower_order.iter(), x);
        for (k, &p) in self.eta_row.iter().enumerate() {
            let r = self.eta_start[k]..self.eta_start[k + 1];
            let t: f64 = self.eta_index[r.clone()].iter().zip(&self.eta_value[r]).map(|(&i, a)| a * x.v[i as usize]).sum();
            if t != 0.0 {
                x.add(p as usize, -t);
            }
        }
    }

    fn after_lower(&self, x: &mut Work) {
        self.triangle(&self.upper, Some(&self.diagonal), self.order.iter().rev(), x);
        x.density = 0.9 * x.density + 0.1 * x.list.len() as f64 / self.m.max(1) as f64;
    }

    /// Solves `B' y = x` in place, from places of the basis to rows.
    pub fn btran(&self, x: &mut Work) {
        self.triangle(&self.upper_rows, Some(&self.diagonal), self.order.iter(), x);
        self.after_upper(x);
    }

    /// The same for the unit vector of the place that the next `update` replaces.
    pub fn btran_leaving(&mut self, x: &mut Work) {
        self.triangle(&self.upper_rows, Some(&self.diagonal), self.order.iter(), x);
        self.partial.clear();
        self.partial.extend(x.iter().map(|(i, a)| (i as u32, a)));
        self.after_upper(x);
    }

    fn after_upper(&self, x: &mut Work) {
        let mut mixed = false;
        for (k, &p) in self.eta_row.iter().enumerate().rev() {
            let t = x.v[p as usize];
            if t != 0.0 {
                mixed = true;
                let r = self.eta_start[k]..self.eta_start[k + 1];
                for (&i, a) in self.eta_index[r.clone()].iter().zip(&self.eta_value[r]) {
                    if x.v[i as usize] == 0.0 {
                        x.list.push(i);
                    }
                    x.v[i as usize] -= a * t;
                }
            }
        }
        self.triangle(&self.lower_rows, None, self.lower_rows_order.iter().rev(), x);
        if x.whole {
            x.list.clear();
            x.list.extend((0..self.m as u32).filter(|&i| x.v[i as usize] != 0.0));
            x.whole = false;
        } else if mixed {
            // A place that was cancelled and filled again may be listed twice.
            let mark = &mut self.search.borrow_mut().mark;
            x.list.retain(|&i| !std::mem::replace(&mut mark[i as usize], true));
            x.list.iter().for_each(|&i| mark[i as usize] = false);
        }
        x.density = 0.9 * x.density + 0.1 * x.list.len() as f64 / self.m.max(1) as f64;
    }

    /// Puts the column of the last `ftran_entering` at place `p`, the one of the last `btran_leaving`.
    /// `pivot` is the entry of the solved column there.
    pub fn update(&mut self, p: usize, pivot: f64) {
        let old = self.diagonal[p];
        for &(i, y) in &self.partial {
            let a = -y * old;
            if i as usize != p && a.abs() > TINY {
                self.eta_index.push(i);
                self.eta_value.push(a);
            }
        }
        self.eta_row.push(p as u32);
        self.eta_start.push(self.eta_index.len());
        self.fill -= (self.upper.len[p] + self.upper_rows.len[p]) as usize;
        for k in self.upper.range(p) {
            self.upper_rows.remove(self.upper.index[k] as usize, p as u32);
        }
        for k in self.upper_rows.range(p) {
            self.upper.remove(self.upper_rows.index[k] as usize, p as u32);
        }
        (self.upper.len[p], self.upper_rows.len[p]) = (0, 0);
        for &(i, a) in self.spike.iter().filter(|e| e.0 as usize != p) {
            self.upper.push(p, i, a);
            self.upper_rows.push(i as usize, p as u32, a);
        }
        self.fill += self.upper.len[p] as usize;
        self.diagonal[p] = pivot * old;
        self.order[self.slot[p] as usize] = GONE;
        self.slot[p] = self.order.len() as u32;
        self.order.push(p as u32);
        self.wear += self.eta_index.len() + self.fill.saturating_sub(self.base);
    }
}

/// What is left after the singletons, and both factors as far as they are done.
struct Kernel {
    /// Active entries, by row with values, by column without.
    rows: Vec<Vec<(u32, f64)>>,
    cols: Vec<Vec<u32>>,
    row_done: Vec<bool>,
    col_done: Vec<bool>,
    pivots: Vec<(u32, u32, f64)>,
    upper: Vec<(u32, f64)>,
    lower: Vec<(u32, f64)>,
    ends: Vec<(usize, usize)>,
}

impl Kernel {
    fn eliminate(&mut self, m: usize) {
        let Self { rows, cols, row_done, col_done, pivots, upper, lower, ends } = self;
        // Buckets hold stale entries. A popped entry counts only if its length still matches.
        let limit = 64.min(m) + 1;
        let mut col_bucket: Vec<Vec<u32>> = vec![Vec::new(); limit + 1];
        let mut row_bucket: Vec<Vec<u32>> = vec![Vec::new(); limit + 1];
        for k in (0..m).rev() {
            if !col_done[k] {
                col_bucket[cols[k].len().min(limit)].push(k as u32);
            }
            if !row_done[k] {
                row_bucket[rows[k].len().min(limit)].push(k as u32);
            }
        }
        let mut work = vec![0.0f64; m];
        let mut mark = vec![false; m];
        for _ in pivots.len()..m {
            let mut best: Option<(usize, usize, usize, f64)> = None;
            let mut tried = 0;
            'search: for size in 1..=limit {
                for side in 0..2 {
                    let bucket = if side == 0 { &mut col_bucket[size] } else { &mut row_bucket[size] };
                    let mut k = bucket.len();
                    while k > 0 {
                        k -= 1;
                        let (at, len) = (bucket[k] as usize, if side == 0 { cols[bucket[k] as usize].len() } else { rows[bucket[k] as usize].len() });
                        if (if side == 0 { col_done[at] } else { row_done[at] }) || len.min(limit) != size {
                            bucket.swap_remove(k);
                            k = k.min(bucket.len());
                            continue;
                        }
                        let mut offer = |i: usize, q: usize, a: f64, cost: usize, top: f64| {
                            let stable = a.abs() > 1e-9 && a.abs() >= 0.1 * top;
                            if stable && best.is_none_or(|b| cost < b.2 || (cost == b.2 && a.abs() > b.3.abs())) {
                                best = Some((i, q, cost, a));
                            }
                        };
                        if side == 0 {
                            for &i in &cols[at] {
                                let row = &rows[i as usize];
                                let (mut a, mut top) = (0.0, 0.0f64);
                                for e in row {
                                    top = top.max(e.1.abs());
                                    if e.0 as usize == at {
                                        a = e.1;
                                    }
                                }
                                offer(i as usize, at, a, (size - 1) * (row.len() - 1), top);
                            }
                        } else {
                            let top = rows[at].iter().fold(0.0f64, |t, e| t.max(e.1.abs()));
                            for &(q, a) in &rows[at] {
                                offer(at, q as usize, a, (size - 1) * (cols[q as usize].len() - 1), top);
                            }
                        }
                        tried += 1;
                        // Unstable singletons must not make every later search long.
                        let enough = best.is_some_and(|b| b.2 <= (size - 1) * (size - 1)) || (tried >= 4 && best.is_some());
                        if enough || tried >= 400 {
                            break 'search;
                        }
                    }
                }
            }
            let Some((p, q, _, pivot)) = best else { break };
            (row_done[p], col_done[q]) = (true, true);
            let mut row = std::mem::take(&mut rows[p]);
            row.retain(|e| e.0 as usize != q);
            for &(c, u) in &row {
                let c = c as usize;
                if let Some(at) = cols[c].iter().position(|&i| i as usize == p) {
                    cols[c].swap_remove(at);
                }
                work[c] = u;
            }
            for i in std::mem::take(&mut cols[q]) {
                let i = i as usize;
                let Some(at) = rows[i].iter().position(|e| e.0 as usize == q).filter(|_| i != p) else { continue };
                let factor = rows[i].swap_remove(at).1 / pivot;
                lower.push((i as u32, factor));
                let mut k = 0;
                while k < rows[i].len() {
                    let (c, a) = rows[i][k];
                    let u = work[c as usize];
                    if u != 0.0 {
                        mark[c as usize] = true;
                        let a = a - factor * u;
                        rows[i][k].1 = a;
                        if a.abs() < TINY {
                            rows[i].swap_remove(k);
                            let list = &mut cols[c as usize];
                            if let Some(at) = list.iter().position(|&r| r as usize == i) {
                                list.swap_remove(at);
                            }
                            continue;
                        }
                    }
                    k += 1;
                }
                for &(c, u) in &row {
                    if !std::mem::replace(&mut mark[c as usize], false) {
                        rows[i].push((c, -factor * u));
                        cols[c as usize].push(i as u32);
                    }
                }
                row_bucket[rows[i].len().min(limit)].push(i as u32);
            }
            for &(c, _) in &row {
                work[c as usize] = 0.0;
                col_bucket[cols[c as usize].len().min(limit)].push(c);
            }
            upper.extend_from_slice(&row);
            pivots.push((p as u32, q as u32, pivot));
            ends.push((upper.len(), lower.len()));
        }
    }
}
