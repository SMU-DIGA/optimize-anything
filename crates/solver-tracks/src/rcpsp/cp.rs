//! Fixpoint of precedence and time-table propagation on start time windows.
use super::Instance;

/// Windows of the start times.
#[derive(Clone, Debug, Default)]
pub(crate) struct Windows {
    pub est: Vec<i32>,
    pub lst: Vec<i32>,
}

impl Windows {
    pub fn new(inst: &Instance, end: i32) -> Self {
        Self { est: inst.head.clone(), lst: inst.tail.iter().map(|&t| end - t).collect() }
    }
    pub fn empty(&self) -> bool {
        self.est.iter().zip(&self.lst).any(|(a, b)| a > b)
    }
    pub fn fixed(&self) -> bool {
        self.est == self.lst
    }
}

pub(crate) struct Engine {
    pub dur: Vec<i32>,
    /// Packed as in `sgs`: a guard bit on top of every lane.
    words: usize,
    guard: u64,
    full: Vec<u64>,
    need: Vec<u64>,
    free: Vec<u64>,
}

impl Engine {
    pub fn new(inst: &Instance) -> Self {
        let cap: Vec<i64> = inst.cap.iter().zip(&inst.req).map(|(&c, row)| {
            c.min(row.iter().fold(0i64, |a, &q| a.saturating_add(q)))
        }).collect();
        let width = if cap.iter().all(|&c| c < 1 << 15) { 16 } else if cap.iter().all(|&c| c < 1 << 31) { 32 } else { 64 };
        let lanes = 64 / width;
        let words = cap.len().div_ceil(lanes).max(1);
        let guard = (0..lanes).fold(0u64, |g, l| g | 1 << (l * width + width - 1));
        let (mut full, mut need) = (vec![guard; words], vec![0u64; words * inst.n]);
        for (r, &c) in cap.iter().enumerate() {
            full[r / lanes] |= (c as u64) << (r % lanes * width);
            for j in 0..inst.n {
                need[j * words + r / lanes] |= (inst.req[r][j] as u64) << (r % lanes * width);
            }
        }
        Self { dur: inst.dur.clone(), words, guard, full, need, free: Vec::new() }
    }

    /// Tightens the windows. `arcs` in an order close to topological. False on a contradiction.
    pub fn tighten(&mut self, arcs: &[(u32, u32)], x: &mut Windows, end: i32) -> bool {
        let w = self.words;
        loop {
            loop {
                let mut moved = false;
                for &(i, j) in arcs {
                    let (i, j) = (i as usize, j as usize);
                    let t = x.est[i] + self.dur[i];
                    if t > x.est[j] {
                        x.est[j] = t;
                        if t > x.lst[j] {
                            return false;
                        }
                        moved = true;
                    }
                }
                for &(i, j) in arcs.iter().rev() {
                    let (i, j) = (i as usize, j as usize);
                    let t = x.lst[j] - self.dur[i];
                    if t < x.lst[i] {
                        x.lst[i] = t;
                        if t < x.est[i] {
                            return false;
                        }
                        moved = true;
                    }
                }
                if !moved {
                    break;
                }
            }
            if x.empty() {
                return false;
            }
            let size = end.max(0) as usize * w;
            if w == 1 {
                self.free.clear();
                self.free.resize(size, self.full[0]);
            } else {
                self.free.resize(size, 0);
                self.free.chunks_exact_mut(w).for_each(|c| c.copy_from_slice(&self.full));
            }
            for j in 0..self.dur.len() {
                if !self.shift(x, j, false) {
                    return false;
                }
            }
            let mut moved = false;
            for j in 0..self.dur.len() {
                let d = self.dur[j] as usize;
                if d == 0 || x.est[j] == x.lst[j] || self.need[j * w..(j + 1) * w].iter().all(|&q| q == 0) {
                    continue;
                }
                self.shift(x, j, true);
                let (from, last) = (x.est[j] as usize, x.lst[j] as usize);
                let (mut a, mut b) = (from, last);
                while let Some(u) = self.clash(j, a, d, true) {
                    a = u + 1;
                    if a > last {
                        return false;
                    }
                }
                while let Some(u) = self.clash(j, b, d, false) {
                    // The window still holds `a`, so this ends there at the latest.
                    b = u.saturating_sub(d);
                }
                // The own compulsory part goes back in its old form.
                self.shift(x, j, false);
                if a > from || b < last {
                    x.est[j] = a as i32;
                    x.lst[j] = b as i32;
                    moved = true;
                }
            }
            if !moved {
                return true;
            }
        }
    }

    /// Removes or adds back the compulsory part of a job. False when it does not fit.
    fn shift(&mut self, x: &Windows, j: usize, add: bool) -> bool {
        let w = self.words;
        let (a, b) = (x.lst[j], x.est[j] + self.dur[j]);
        if a >= b {
            return true;
        }
        let need = &self.need[j * w..(j + 1) * w];
        let mut fits = true;
        for f in self.free[a as usize * w..b as usize * w].chunks_exact_mut(w) {
            for (f, &q) in f.iter_mut().zip(need) {
                if add {
                    *f += q;
                } else {
                    *f -= q;
                    fits &= *f & self.guard == self.guard;
                }
            }
            if !fits {
                return false;
            }
        }
        true
    }

    /// Last or first time unit at which the job does not fit when it starts at `t`.
    fn clash(&self, j: usize, t: usize, d: usize, last: bool) -> Option<usize> {
        let (w, guard) = (self.words, self.guard);
        let need = &self.need[j * w..(j + 1) * w];
        let slots = &self.free[t * w..(t + d) * w];
        let found = if w == 1 {
            let q = need[0];
            let bad = |&f: &u64| (f - q) & guard != guard;
            if last { slots.iter().rposition(bad) } else { slots.iter().position(bad) }
        } else {
            let bad = |f: &[u64]| f.iter().zip(need).any(|(&f, &q)| (f - q) & guard != guard);
            let mut slots = slots.chunks_exact(w);
            if last { slots.rposition(bad) } else { slots.position(bad) }
        };
        found.map(|u| t + u)
    }
}

/// Precedence arcs in topological order.
pub(crate) fn arcs(inst: &Instance) -> Vec<(u32, u32)> {
    inst.topo.iter().flat_map(|&i| inst.succ[i].iter().map(move |&j| (i as u32, j as u32))).collect()
}
