//! Genetic search with localized edge assembly crossover (Nagata and Kobayashi,
//! INFORMS Journal on Computing 2013). Parents A and B differ in edges that
//! split into cycles alternating between A and B. A child is A with one such
//! cycle exchanged, and the subtours this leaves are merged at least cost.
//! The best of up to 30 children replaces A, judged by gain per loss of edge entropy.
//!
//! Simplifications: the population starts from Lin-Kernighan tours and is sized
//! by the time left, and the second stage with larger edge sets (Block2) is left
//! out. A population that has converged is replaced by a new and larger one, which
//! only the best tour so far joins.
//! When the time does not suffice for a population, the iterated search runs alone.
use super::{
    neighbours::{greedy, Near},
    search::Search,
    Problem, Trace,
};
use crate::util::{Clock, Rng};
use serde_json::{json, Value};

const CHILDREN: usize = 30;
/// Size of the first population. Each further one is twice as large, up to `LARGEST`.
const FIRST: usize = 50;
const LARGEST: usize = 300;
const SMALLEST: usize = 30;

type Edge = (u32, u32);

/// How often every edge occurs in the population.
struct Counts {
    rows: Vec<Vec<(u32, u32)>>,
    size: f64,
}

impl Counts {
    fn new(n: usize, tours: &[Vec<u32>]) -> Self {
        let mut c = Counts { rows: vec![Vec::with_capacity(6); n], size: tours.len() as f64 };
        for t in tours {
            for i in 0..n {
                c.change((t[i], t[(i + 1) % n]), 1);
            }
        }
        c
    }

    fn change(&mut self, (a, b): Edge, by: i32) {
        for (x, y) in [(a, b), (b, a)] {
            let row = &mut self.rows[x as usize];
            match row.iter().position(|e| e.0 == y) {
                Some(i) if row[i].1 as i32 + by <= 0 => {
                    row.swap_remove(i);
                }
                Some(i) => row[i].1 = (row[i].1 as i32 + by) as u32,
                None => row.push((y, by.max(0) as u32)),
            }
        }
    }

    /// Change of the edge entropy when the count of an edge moves by one.
    fn entropy(&self, (a, b): Edge, by: f64) -> f64 {
        let count = self.rows[a as usize].iter().find(|e| e.0 == b).map_or(0.0, |e| f64::from(e.1));
        let h = |x: f64| if x <= 0.0 { 0.0 } else { -x / self.size * (x / self.size).ln() };
        h(count + by) - h(count)
    }
}

/// Buffers for the children of one parent.
struct Assembly<'a> {
    p: &'a Problem,
    near: &'a Near,
    tour: Vec<u32>,
    pos: Vec<u32>,
    link: Vec<[u32; 2]>,
    touched: Vec<(u32, [u32; 2])>,
    minus: Vec<Edge>,
    plus: Vec<Edge>,
    gain: i64,
    cuts: Vec<u32>,
    group: Vec<u32>,
}

impl<'a> Assembly<'a> {
    fn new(p: &'a Problem, near: &'a Near) -> Self {
        Assembly {
            p,
            near,
            tour: Vec::new(),
            pos: vec![0; p.n],
            link: vec![[0; 2]; p.n],
            touched: Vec::new(),
            minus: Vec::new(),
            plus: Vec::new(),
            gain: 0,
            cuts: Vec::new(),
            group: Vec::new(),
        }
    }

    fn parent(&mut self, tour: &[u32]) {
        let n = tour.len();
        self.tour.clear();
        self.tour.extend_from_slice(tour);
        for (i, &c) in tour.iter().enumerate() {
            self.pos[c as usize] = i as u32;
            self.link[c as usize] = [tour[if i == 0 { n - 1 } else { i - 1 }], tour[if i + 1 == n { 0 } else { i + 1 }]];
        }
    }

    /// Replaces the edges `(a, b)` and `(c, d)` by `(a, c)` and `(b, d)`.
    fn exchange(&mut self, a: u32, b: u32, c: u32, d: u32) {
        for (x, old, new) in [(a, b, c), (b, a, d), (c, d, a), (d, c, b)] {
            self.relink(x, old, new);
        }
        self.minus.extend([(a, b), (c, d)]);
        self.plus.extend([(a, c), (b, d)]);
        self.gain += self.p.d(a, b) + self.p.d(c, d) - self.p.d(a, c) - self.p.d(b, d);
    }

    fn relink(&mut self, c: u32, old: u32, new: u32) {
        let l = &mut self.link[c as usize];
        self.touched.push((c, *l));
        l[usize::from(l[0] != old)] = new;
    }

    fn undo(&mut self) {
        while let Some((c, l)) = self.touched.pop() {
            self.link[c as usize] = l;
        }
    }

    fn segment(&self, c: u32) -> usize {
        let s = self.cuts.partition_point(|&at| at < self.pos[c as usize]);
        if s == self.cuts.len() { 0 } else { s }
    }

    /// Applies one alternating cycle `c0 A c1 B c2 A ...` and merges the subtours.
    /// False when some subtour has no candidate edge that leaves it.
    fn child(&mut self, cycle: &[u32]) -> bool {
        let (n, m) = (self.p.n, cycle.len());
        self.touched.clear();
        self.minus.clear();
        self.plus.clear();
        self.cuts.clear();
        self.gain = 0;
        for i in (0..m).step_by(2) {
            let (a, b, c) = (cycle[i], cycle[i + 1], cycle[(i + 2) % m]);
            self.minus.push((a, b));
            self.plus.push((b, c));
            self.gain += self.p.d(a, b) - self.p.d(b, c);
            let (x, y) = (self.pos[a as usize], self.pos[b as usize]);
            let (low, high) = (x.min(y), x.max(y));
            self.cuts.push(if low == 0 && high as usize == n - 1 { high } else { low });
        }
        // The same city may appear twice, so old edges are looked up by their end.
        for i in (0..m).step_by(2) {
            let (a, b) = (cycle[i], cycle[i + 1]);
            self.relink(a, b, cycle[(i + m - 1) % m]);
            self.relink(b, a, cycle[(i + 2) % m]);
        }
        self.cuts.sort_unstable();
        // Segment s covers the positions after cut s - 1 up to cut s, and segment 0 wraps around.
        let k = self.cuts.len();
        self.group.clear();
        self.group.resize(k, u32::MAX);
        let mut groups: Vec<(usize, u32)> = Vec::new();
        for s in 0..k {
            if self.group[s] != u32::MAX {
                continue;
            }
            let id = groups.len() as u32;
            let mut size = 0;
            let first = self.tour[self.cuts[s] as usize];
            // Leave the segment at its later end and jump from segment to segment.
            let (mut r, mut end) = (s, first);
            let mut inner = self.inner(r, end, true);
            loop {
                self.group[r] = id;
                size += self.size(r);
                let l = self.link[end as usize];
                let next = if self.size(r) == 1 {
                    // A lone city has two new edges. Leave by the one not used to enter.
                    if inner == l[0] { l[1] } else { l[0] }
                } else if l[0] == inner {
                    l[1]
                } else {
                    l[0]
                };
                r = self.segment(next);
                if self.group[r] != u32::MAX {
                    break;
                }
                let late = self.tour[self.cuts[r] as usize];
                let early = self.early(r);
                let came = end;
                end = if next == late { early } else { late };
                inner = if self.size(r) == 1 { came } else { self.inner(r, end, end == late) };
            }
            groups.push((size, first));
        }
        while groups.iter().filter(|g| g.0 > 0).count() > 1 {
            let Some(u) = (0..groups.len()).filter(|&g| groups[g].0 > 0).min_by_key(|&g| (groups[g].0, g)) else { break };
            let mut best: Option<(i64, [u32; 4], u32)> = None;
            let start = groups[u].1;
            let (mut last, mut c) = (self.link[start as usize][0], start);
            loop {
                let after = if self.link[c as usize][0] == last { self.link[c as usize][1] } else { self.link[c as usize][0] };
                for (o, d) in self.near.row(c) {
                    let g = self.group[self.segment(o)];
                    if g as usize == u {
                        continue;
                    }
                    for a in [last, after] {
                        let base = self.p.d(c, a) - d;
                        if self.p.is_fixed(c, a) || best.is_some_and(|b| base + i64::from(i32::MAX) < b.0) {
                            continue;
                        }
                        for b in self.link[o as usize] {
                            let gain = base + self.p.d(o, b) - self.p.d(a, b);
                            if best.is_none_or(|x| gain > x.0) && !self.p.is_fixed(o, b) {
                                best = Some((gain, [c, a, o, b], g));
                            }
                        }
                    }
                }
                (last, c) = (c, after);
                if c == start {
                    break;
                }
            }
            let Some((_, [a, b, c, d], g)) = best else { return false };
            self.exchange(a, b, c, d);
            groups[g as usize].0 += groups[u].0;
            groups[u].0 = 0;
            self.group.iter_mut().filter(|x| **x as usize == u).for_each(|x| *x = g);
        }
        true
    }

    fn early(&self, r: usize) -> u32 {
        let before = self.cuts[if r == 0 { self.cuts.len() - 1 } else { r - 1 }] as usize + 1;
        self.tour[if before == self.tour.len() { 0 } else { before }]
    }

    fn size(&self, r: usize) -> usize {
        let n = self.tour.len();
        let before = self.cuts[if r == 0 { self.cuts.len() - 1 } else { r - 1 }] as usize;
        let size = (self.cuts[r] as usize + n - before) % n;
        if size == 0 { n } else { size }
    }

    /// The neighbour of an end inside its segment. For a lone city, one of its new neighbours.
    fn inner(&self, r: usize, end: u32, late: bool) -> u32 {
        if self.size(r) == 1 {
            return self.link[end as usize][0];
        }
        let (n, i) = (self.tour.len(), self.pos[end as usize] as usize);
        self.tour[if late { (i + n - 1) % n } else { (i + 1) % n }]
    }

    /// The tour described by the links.
    fn write(&self, tour: &mut Vec<u32>) {
        tour.clear();
        let (mut last, mut c) = (self.link[0][0], 0);
        for _ in 0..self.p.n {
            tour.push(c);
            let l = self.link[c as usize];
            (last, c) = (c, if l[0] == last { l[1] } else { l[0] });
        }
    }
}

/// Splits the edges in which two tours differ into alternating cycles, each
/// listed from the start of an edge of the first tour.
fn cycles(a: &Assembly, other: &[u32], rng: &mut Rng, out: &mut Vec<Vec<u32>>) {
    let n = other.len();
    out.clear();
    let mut links = [vec![[u32::MAX; 2]; n], vec![[u32::MAX; 2]; n]];
    let mut starts = Vec::new();
    for i in 0..n {
        let c = other[i];
        let theirs = [other[if i == 0 { n - 1 } else { i - 1 }], other[if i + 1 == n { 0 } else { i + 1 }]];
        let ours = a.link[c as usize];
        for (t, (l, o)) in [(ours, theirs), (theirs, ours)].into_iter().enumerate() {
            for (j, x) in l.into_iter().enumerate() {
                if !o.contains(&x) {
                    links[t][c as usize][j] = x;
                }
            }
        }
        if links[0][c as usize] != [u32::MAX; 2] {
            starts.push(c);
        }
    }
    rng.shuffle(&mut starts);
    let mut seen = vec![[u32::MAX; 2]; n];
    let mut path: Vec<u32> = Vec::new();
    for &s in &starts {
        while links[0][s as usize] != [u32::MAX; 2] {
            path.push(s);
            seen[s as usize][0] = 0;
            while let Some(&c) = path.last() {
                let t = (path.len() - 1) % 2;
                let l = links[t][c as usize];
                let j = if l[0] == u32::MAX || l[1] != u32::MAX && rng.below(2) == 0 { 1 } else { 0 };
                let next = l[j];
                if next == u32::MAX {
                    break; // only at the start, once all its edges are used
                }
                links[t][c as usize][j] = u32::MAX;
                let back = &mut links[t][next as usize];
                back[usize::from(back[0] != c)] = u32::MAX;
                let side = path.len() % 2;
                let from = seen[next as usize][side];
                if from == u32::MAX {
                    seen[next as usize][side] = path.len() as u32;
                    path.push(next);
                    continue;
                }
                let mut cycle = path.split_off(from as usize);
                for (i, &x) in cycle.iter().enumerate() {
                    seen[x as usize][(from as usize + i) % 2] = u32::MAX;
                }
                if from % 2 == 1 {
                    cycle.rotate_left(1);
                }
                out.push(cycle);
                if from == 0 && links[0][next as usize] == [u32::MAX; 2] {
                    break;
                }
                seen[next as usize][side] = from;
                path.push(next);
            }
            path.iter().enumerate().for_each(|(i, &x)| seen[x as usize][i % 2] = u32::MAX);
            path.clear();
        }
    }
}

/// What the calls for one instance have done so far.
#[derive(Default)]
pub struct Log {
    kicks: u64,
    generations: u64,
    /// Sizes of all populations.
    sizes: Vec<usize>,
}

impl Log {
    pub fn stats(&self) -> Value {
        json!({"kicks": self.kicks, "generations": self.generations, "populations": self.sizes.len(), "largest": self.sizes.iter().max()})
    }
}

/// Stops at the end of `turn` and, with `settle`, after the second or a later population that finds
/// nothing better. Populations are sized by the time left on `clock`.
#[allow(clippy::too_many_arguments)]
pub fn run(p: &Problem, near: &Near, search: &mut Search, target: i64, clock: &Clock, turn: &Clock, settle: bool, rng: &mut Rng, trace: &mut Trace, log: &mut Log) {
    let n = p.n;
    let mut best = (search.length, search.tour.clone());
    let mut wanted = (FIRST << log.sizes.len().min(8)).min(LARGEST);
    let mut settled = false;
    let mut assembly = Assembly::new(p, near);
    let mut found = Vec::new();
    while !turn.over() && best.0 > target && !settled {
        // A population takes at most 40 % of the time left.
        let part = clock.slice(0.4);
        let before = best.0;
        let opened = clock.elapsed();
        let mut tours: Vec<Vec<u32>> = if log.sizes.is_empty() { Vec::new() } else { vec![best.1.clone()] };
        while tours.len() < wanted && !part.over() {
            let Ok(tour) = greedy(p, near, Some(rng)) else { break };
            search.tour = tour;
            search.adopt();
            if !search.descend(near, &part) {
                break;
            }
            log.kicks += search.iterate(near, &part, target, n as u64 / 10, rng, trace);
            if search.length < best.0 {
                best = (search.length, search.tour.clone());
                trace.push(clock.elapsed(), best.0);
            }
            tours.push(search.tour.clone());
            // Give up early when the first tour shows that the time will not suffice.
            if (clock.elapsed() - opened) * SMALLEST.saturating_sub(tours.len()) as f64 > part.left() * tours.len() as f64 {
                break;
            }
        }
        if tours.len() < SMALLEST {
            break;
        }
        log.sizes.push(tours.len());
        let size = tours.len();
        let mut lengths: Vec<i64> = tours.iter().map(|t| p.length(t)).collect();
        let mut counts = Counts::new(n, &tours);
        let mut order: Vec<usize> = (0..size).collect();
        let mut idle = 0;
        while idle < 5 && best.0 > target && !turn.over() {
            log.generations += 1;
            idle += 1;
            rng.shuffle(&mut order);
            for i in 0..size {
                if turn.over() {
                    break;
                }
                let (a, b) = (order[i], order[(i + 1) % size]);
                assembly.parent(&tours[a]);
                cycles(&assembly, &tours[b], rng, &mut found);
                rng.shuffle(&mut found);
                let mut chosen: Option<(f64, usize)> = None;
                for (j, cycle) in found.iter().take(CHILDREN).enumerate() {
                    if assembly.child(cycle) && assembly.gain > 0 {
                        let change = assembly.minus.iter().map(|&e| counts.entropy(e, -1.0)).sum::<f64>()
                            + assembly.plus.iter().map(|&e| counts.entropy(e, 1.0)).sum::<f64>();
                        let score = assembly.gain as f64 / (-change).max(1e-9);
                        if chosen.is_none_or(|c| score > c.0) {
                            chosen = Some((score, j));
                        }
                    }
                    assembly.undo();
                }
                if let Some((_, j)) = chosen {
                    assembly.child(&found[j]);
                    assembly.plus.iter().for_each(|&e| counts.change(e, 1));
                    assembly.minus.iter().for_each(|&e| counts.change(e, -1));
                    assembly.write(&mut tours[a]);
                    lengths[a] -= assembly.gain;
                    debug_assert_eq!(lengths[a], p.length(&tours[a]));
                    idle = 0;
                    if lengths[a] < best.0 {
                        best = (lengths[a], tours[a].clone());
                        trace.push(clock.elapsed(), best.0);
                    }
                }
            }
        }
        wanted = (2 * wanted).min(LARGEST);
        settled = settle && log.sizes.len() > 1 && best.0 == before;
    }
    search.tour = best.1;
    search.adopt();
    if best.0 > target && !settled {
        log.kicks += search.iterate(near, turn, target, u64::MAX, rng, trace);
    }
}
