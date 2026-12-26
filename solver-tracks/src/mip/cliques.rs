//! Clique inequalities: of a set of 0-1 values that exclude each other in pairs, at most one holds.
//!
//! The pairs come from single rows, where two values exclude each other if they use more than half of the
//! room each, or if the lighter one does not fit beside any of the heavier ones. A cut needs a set whose
//! pairs come from different rows. A search by weight with a limit on its steps finds violated sets (Bron and
//! Kerbosch, "Algorithm 457", 1973, with a bound by weight), and values that are zero now are added as long
//! as they exclude the whole set.
use super::problem::Problem;
use crate::util::Clock;

/// A value of a binary column: `2 j + v`.
type Literal = u32;

/// Sets of values that exclude each other, each from one row.
pub struct Table {
    sets: Vec<Vec<Literal>>,
    /// Row behind each set.
    row: Vec<u32>,
    /// Sets that contain a value.
    of: Vec<Vec<u32>>,
    /// Values that a value excludes for other reasons.
    pairs: Vec<Vec<Literal>>,
}

/// A violated set and the rows behind its pairs.
pub struct Found {
    pub row: Vec<(usize, f64)>,
    pub rhs: f64,
    pub from: Vec<usize>,
    /// Pairs that no single row excludes, as columns with their values.
    pub pairs: Vec<[(usize, bool); 2]>,
}

/// Most values that one search looks at, sets that it returns, and work for one call in list entries.
const WIDTH: usize = 6000;
const MOST: usize = 400;
const TICKS: usize = 30_000_000;
/// Sets that one row gives beyond that of its heaviest values.
const TAILS: usize = 50;

fn value(l: Literal, x: &[f64]) -> f64 {
    let v = x[l as usize / 2];
    if l % 2 == 1 { v } else { 1.0 - v }
}

struct Search<'a> {
    words: usize,
    /// Neighbours of each candidate as bits.
    near: &'a [u64],
    weight: &'a [f64],
    ticks: usize,
    limit: usize,
    best: (f64, Vec<u32>),
}

impl Search<'_> {
    /// Extends `set`, whose weight is `sum`, by the candidates in `open`, heaviest first.
    fn extend(&mut self, set: &mut Vec<u32>, sum: f64, open: &[u32]) {
        if sum > self.best.0 + 1e-9 {
            self.best = (sum, set.clone());
        }
        let mut left: f64 = open.iter().map(|&k| self.weight[k as usize]).sum();
        for (at, &k) in open.iter().enumerate() {
            if sum + left <= self.best.0 + 1e-9 || self.ticks > self.limit {
                return;
            }
            left -= self.weight[k as usize];
            let bits = &self.near[k as usize * self.words..][..self.words];
            let next: Vec<u32> = open[at + 1..].iter().copied().filter(|&o| bits[o as usize / 64] >> (o % 64) & 1 == 1).collect();
            self.ticks += open.len() - at;
            set.push(k);
            self.extend(set, sum + self.weight[k as usize], &next);
            set.pop();
        }
    }
}

impl Table {
    pub fn new(p: &Problem, lo: &[f64], hi: &[f64]) -> Self {
        let mut t = Self { sets: Vec::new(), row: Vec::new(), of: vec![Vec::new(); 2 * p.n], pairs: vec![Vec::new(); 2 * p.n] };
        let binary = |j: usize| p.whole[j] && lo[j] == 0.0 && hi[j] == 1.0;
        let mut items: Vec<(f64, Literal)> = Vec::new();
        for i in 0..p.m {
            if p.rows.len(i) < 2 {
                continue;
            }
            for (side, sign) in [(p.row_hi[i], 1.0), (p.row_lo[i], -1.0)] {
                if !side.is_finite() {
                    continue;
                }
                let mut room = sign * side;
                items.clear();
                for (j, a) in p.rows.at(i) {
                    let a = sign * a;
                    room -= (a * lo[j]).min(a * hi[j]);
                    if binary(j) {
                        items.push((a.abs(), 2 * j as u32 + u32::from(a > 0.0)));
                    }
                }
                if !room.is_finite() || room < 0.0 || items.len() < 2 {
                    continue;
                }
                let slack = 1e-6 * room.max(1.0);
                items.sort_unstable_by(|a, b| b.0.total_cmp(&a.0).then(a.1.cmp(&b.1)));
                // A value that is alone too heavy never holds and says nothing here.
                items.retain(|e| e.0 <= room + slack);
                let mut head = items.len().min(1);
                while head < items.len() && items[head - 1].0 + items[head].0 > room + slack {
                    head += 1;
                }
                if head >= 2 {
                    t.add(items[..head].iter().map(|e| e.1).collect(), i);
                }
                // A lighter value still excludes the heaviest ones.
                let mut heavy = head;
                for k in head..items.len().min(head + TAILS) {
                    while heavy > 0 && items[heavy - 1].0 + items[k].0 <= room + slack {
                        heavy -= 1;
                    }
                    if heavy == 0 {
                        break;
                    }
                    t.add(items[..heavy].iter().chain([&items[k]]).map(|e| e.1).collect(), i);
                }
            }
        }
        t
    }

    fn add(&mut self, set: Vec<Literal>, row: usize) {
        for &l in &set {
            self.of[l as usize].push(self.sets.len() as u32);
        }
        self.sets.push(set);
        self.row.push(row as u32);
    }

    /// Adds pairs with the same first value that no row has.
    pub fn exclude(&mut self, x: usize, one: bool, others: impl Iterator<Item = (usize, bool)>) {
        let l = 2 * x + usize::from(one);
        let mut known: std::collections::HashSet<Literal> = self.of[l].iter().flat_map(|&s| self.sets[s as usize].iter().copied()).collect();
        known.extend(&self.pairs[l]);
        for (y, v) in others {
            let o = 2 * y as u32 + u32::from(v);
            if y != x && known.insert(o) {
                self.pairs[l].push(o);
                self.pairs[o as usize].push(l as u32);
            }
        }
    }

    /// Sets that `x` violates by more than a little. `why` asks for the rows behind them.
    pub fn separate(&self, x: &[f64], why: bool, clock: &Clock) -> Vec<Found> {
        // A value that holds already keeps its partners at zero, so only the others matter.
        let mut wanted: Vec<(f64, Literal)> = (0..self.of.len() as u32)
            .filter(|&l| self.of[l as usize].len() + self.pairs[l as usize].len() > 1)
            .map(|l| (value(l, x), l))
            .filter(|e| e.0 > 1e-4 && e.0 < 1.0 - 1e-6)
            .collect();
        wanted.sort_unstable_by(|a, b| b.0.total_cmp(&a.0).then(a.1.cmp(&b.1)));
        wanted.truncate(WIDTH);
        let count = wanted.len();
        if count < 3 {
            return Vec::new();
        }
        let mut place = vec![u32::MAX; self.of.len()];
        for (k, e) in wanted.iter().enumerate() {
            place[e.1 as usize] = k as u32;
        }
        let words = count.div_ceil(64);
        let mut near = vec![0u64; count * words];
        let mut ticks = 0;
        for (k, &(_, l)) in wanted.iter().enumerate() {
            let bits = &mut near[k * words..][..words];
            for set in self.of[l as usize].iter().map(|&s| &self.sets[s as usize]).chain([&self.pairs[l as usize]]) {
                ticks += set.len();
                for &o in set {
                    let at = place[o as usize];
                    if at != u32::MAX && at as usize != k {
                        bits[at as usize / 64] |= 1 << (at % 64);
                    }
                }
            }
            if ticks > 4 * TICKS || k % 64 == 0 && clock.over() {
                return Vec::new();
            }
        }
        let weight: Vec<f64> = wanted.iter().map(|e| e.0).collect();
        let mut out: Vec<Found> = Vec::new();
        let mut used = vec![0u8; count];
        let mut stamp = vec![0u32; self.of.len()];
        let mut now = 0;
        ticks = 0;
        for start in 0..count {
            if out.len() >= MOST || ticks > TICKS || clock.over() {
                break;
            }
            // Values that are in two cuts of this round leave the start to others.
            if used[start] > 1 {
                continue;
            }
            let bits = &near[start * words..][..words];
            let open: Vec<u32> = (0..count as u32).filter(|&o| bits[o as usize / 64] >> (o % 64) & 1 == 1).collect();
            ticks += count / 8;
            let mut search = Search { words, near: &near, weight: &weight, ticks: 0, limit: 20_000 + 20 * open.len(), best: (1.0 + 1e-3, Vec::new()) };
            search.extend(&mut vec![start as u32], weight[start], &open);
            ticks += search.ticks;
            let set = search.best.1;
            if set.len() < 3 {
                continue;
            }
            set.iter().for_each(|&k| used[k as usize] += 1);
            let mut set: Vec<Literal> = set.iter().map(|&k| wanted[k as usize].1).collect();
            if !why {
                ticks += self.lift(&mut set, &mut stamp, &mut now);
            }
            set.sort_unstable();
            let (from, pairs) = if why { self.rows_behind(&set) } else { Default::default() };
            let rhs = 1.0 - set.iter().filter(|&&l| l % 2 == 0).count() as f64;
            let row = set.iter().map(|&l| (l as usize / 2, if l % 2 == 1 { 1.0 } else { -1.0 })).collect();
            out.push(Found { row, rhs, from, pairs });
        }
        out
    }

    /// Adds values that exclude all of `set` and each other.
    fn lift(&self, set: &mut Vec<Literal>, stamp: &mut [u32], now: &mut u32) -> usize {
        let degree = |l: Literal| self.of[l as usize].iter().map(|&s| self.sets[s as usize].len()).sum::<usize>() + self.pairs[l as usize].len();
        let mut ticks = 0;
        let start = set.iter().copied().min_by_key(|&l| (degree(l), l)).unwrap_or(0);
        let near = |l: Literal| self.of[l as usize].iter().flat_map(|&s| self.sets[s as usize].iter()).chain(&self.pairs[l as usize]).copied();
        *now += 1;
        set.iter().for_each(|&l| stamp[l as usize] = *now);
        let mut open: Vec<Literal> = Vec::new();
        for l in near(start) {
            ticks += 1;
            if stamp[l as usize] != *now {
                stamp[l as usize] = *now;
                // The other value of a member would only fix columns.
                if !set.contains(&(l ^ 1)) {
                    open.push(l);
                }
            }
        }
        let mut at = 0;
        let members = set.clone();
        while !open.is_empty() && ticks < 2_000_000 {
            let l = if at < members.len() {
                at += 1;
                members[at - 1]
            } else {
                let l = open.pop().unwrap();
                set.push(l);
                l
            };
            if l == start {
                continue;
            }
            *now += 1;
            for o in near(l) {
                ticks += 1;
                stamp[o as usize] = *now;
            }
            open.retain(|&o| stamp[o as usize] == *now && o != l);
        }
        ticks
    }

    /// Rows whose sets hold the pairs of the given set, and the pairs that no row has.
    fn rows_behind(&self, set: &[Literal]) -> (Vec<usize>, Vec<[(usize, bool); 2]>) {
        let mut missing: Vec<(Literal, Literal)> = Vec::new();
        for (k, &a) in set.iter().enumerate() {
            missing.extend(set[k + 1..].iter().map(|&b| (a, b)));
        }
        let (mut rows, mut pairs) = (Vec::new(), Vec::new());
        while let Some(&(a, b)) = missing.first() {
            let holds = |s: &u32, a: Literal, b: Literal| self.sets[*s as usize].contains(&a) && self.sets[*s as usize].contains(&b);
            let most = self.of[a as usize].iter().filter(|s| holds(s, a, b)).max_by_key(|s| missing.iter().filter(|e| holds(s, e.0, e.1)).count());
            let Some(s) = most else {
                pairs.push([a, b].map(|l| (l as usize / 2, l % 2 == 1)));
                missing.swap_remove(0);
                continue;
            };
            rows.push(self.row[*s as usize] as usize);
            missing.retain(|e| !holds(s, e.0, e.1));
        }
        rows.sort_unstable();
        rows.dedup();
        (rows, pairs)
    }
}
