//! Violated subtour and comb inequalities for a fractional point.
//!
//! Every cut is a list of sets with `sum x(delta(S)) >= rhs`: one set with 2, or a handle and
//! `t` disjoint teeth, `t` odd, with `3t + 1`.
//!
//! Subtours: components, segments of the tour (Applegate, Bixby, Chvatal and Cook 2006), and exact
//! minimum cuts on the graph shrunk by the rules of Padberg and Rinaldi 1990. Combs: handles are
//! components and blocks of the fractional graph under several thresholds (Padberg and Hong 1980;
//! Applegate et al. 1995), sets grown from every city, and handles in use, improved by single
//! cities. The best teeth of a handle among short segments of the tour come from a
//! dynamic program over disjoint intervals with parity. This takes the place of the PQ-tree teething
//! of Applegate et al. and relies on a near-optimal tour. Blossoms take their teeth from edges.
use super::Problem;
use crate::util::{Clock, Rng};
use std::collections::HashSet;

/// Longest tooth as a segment of the tour.
const REACH: usize = 40;
const EPS: f64 = 1e-6;
/// Least violation of a comb.
const DEEP: f64 = 0.02;
/// Largest slack of a comb that single cities may still turn into a violation.
const NEAR: f64 = 0.3;

#[derive(Clone, Debug, PartialEq, Eq, Hash)]
pub struct Cut {
    pub sets: Vec<Vec<u32>>,
    pub rhs: i64,
}

/// The support of a point.
pub struct Graph {
    pub n: usize,
    start: Vec<usize>,
    to: Vec<(u32, f64)>,
}

impl Graph {
    pub fn new(n: usize, edges: &[(u32, u32, f64)]) -> Self {
        let mut start = vec![0usize; n + 1];
        for e in edges {
            start[e.0 as usize + 1] += 1;
            start[e.1 as usize + 1] += 1;
        }
        for i in 0..n {
            start[i + 1] += start[i];
        }
        let mut next = start.clone();
        let mut to = vec![(0, 0.0); 2 * edges.len()];
        for &(a, b, x) in edges {
            for (u, v) in [(a, b), (b, a)] {
                to[next[u as usize]] = (v, x);
                next[u as usize] += 1;
            }
        }
        Self { n, start, to }
    }

    pub fn at(&self, c: u32) -> &[(u32, f64)] {
        &self.to[self.start[c as usize]..self.start[c as usize + 1]]
    }

    fn components(&self, low: f64, high: f64) -> Vec<Vec<u32>> {
        let mut seen = vec![false; self.n];
        let mut out = Vec::new();
        for s in 0..self.n as u32 {
            if std::mem::replace(&mut seen[s as usize], true) {
                continue;
            }
            let mut part = vec![s];
            let mut i = 0;
            while i < part.len() {
                for &(o, x) in self.at(part[i]) {
                    if x > low && x < high && !std::mem::replace(&mut seen[o as usize], true) {
                        part.push(o);
                    }
                }
                i += 1;
            }
            out.push(part);
        }
        out
    }

    /// Vertex sets of the biconnected components with three or more cities.
    fn blocks(&self, low: f64, high: f64) -> Vec<Vec<u32>> {
        let n = self.n;
        let (mut depth, mut least) = (vec![0u32; n], vec![0u32; n]);
        let mut out = Vec::new();
        for s in 0..n as u32 {
            if depth[s as usize] > 0 {
                continue;
            }
            let mut time = 1;
            (depth[s as usize], least[s as usize]) = (1, 1);
            let mut path = vec![(s, 0usize)];
            let mut held = vec![s];
            while let Some(&(c, i)) = path.last() {
                let at = path.len() - 1;
                if let Some(&(o, x)) = self.at(c).get(i) {
                    path[at].1 += 1;
                    if x <= low || x >= high || at > 0 && path[at - 1].0 == o {
                        continue;
                    }
                    if depth[o as usize] == 0 {
                        time += 1;
                        (depth[o as usize], least[o as usize]) = (time, time);
                        path.push((o, 0));
                        held.push(o);
                    } else {
                        least[c as usize] = least[c as usize].min(depth[o as usize]);
                    }
                    continue;
                }
                path.pop();
                let Some(&(up, _)) = path.last() else { break };
                least[up as usize] = least[up as usize].min(least[c as usize]);
                if least[c as usize] >= depth[up as usize] {
                    let from = held.iter().rposition(|&v| v == c).unwrap_or(0);
                    let mut block = held.split_off(from);
                    block.push(up);
                    if block.len() > 2 {
                        out.push(block);
                    }
                }
            }
        }
        out
    }

    fn cut(&self, set: &[u32], inside: &[bool]) -> f64 {
        set.iter().map(|&c| self.at(c).iter().filter(|e| !inside[e.0 as usize]).map(|e| e.1).sum::<f64>()).sum()
    }
}

/// The smaller side of a set, sorted.
fn small(n: usize, mut set: Vec<u32>) -> Vec<u32> {
    if 2 * set.len() > n {
        let mut inside = vec![false; n];
        set.iter().for_each(|&c| inside[c as usize] = true);
        set = (0..n as u32).filter(|&c| !inside[c as usize]).collect();
    }
    set.sort_unstable();
    set
}

struct Finder<'a> {
    g: &'a Graph,
    found: Vec<(f64, Cut)>,
    known: HashSet<Cut>,
}

impl Finder<'_> {
    fn push(&mut self, violation: f64, cut: Cut) {
        if self.known.insert(cut.clone()) {
            self.found.push((violation, cut));
        }
    }

    fn subtour(&mut self, value: f64, set: Vec<u32>) {
        if set.len() > 1 && set.len() + 1 < self.g.n && value < 2.0 - 1e-3 {
            let set = small(self.g.n, set);
            self.push(2.0 - value, Cut { sets: vec![set], rhs: 2 });
        }
    }

    /// The most violated segment for every first city.
    fn segments(&mut self, tour: &[u32], pos: &[u32]) {
        let n = tour.len();
        for i in 0..n {
            let (mut value, mut best) = (0.0, (2.0 - 1e-2, 0));
            for j in i..n.min(i + n / 2 + 1) {
                for &(o, x) in self.g.at(tour[j]) {
                    let at = pos[o as usize] as usize;
                    value += if at >= i && at < j { -x } else { x };
                }
                if value < best.0 - EPS {
                    best = (value, j + 1);
                }
            }
            if best.1 > 0 {
                self.subtour(best.0, tour[i..best.1].to_vec());
            }
        }
    }

    /// Contracts edges that no minimum cut below 2 needs, then settles the others by flows with limit 2.
    fn minimum_cuts(&mut self, clock: &Clock) {
        let n = self.g.n;
        let mut s = Shrunk {
            near: (0..n as u32).map(|c| self.g.at(c).to_vec()).collect(),
            parts: (0..n as u32).map(|c| vec![c]).collect(),
            alive: vec![true; n],
            slot: vec![usize::MAX; n],
        };
        let mut queue: Vec<u32> = (0..n as u32).collect();
        let mut left = n;
        let mut flow = Flow { seen: vec![0; n], from: vec![(0, 0); n], stamp: 0 };
        let mut hub = 0u32;
        loop {
            while let Some(u) = queue.pop() {
                while s.alive[u as usize] && left > 2 {
                    let total: f64 = s.near[u as usize].iter().map(|e| e.1).sum();
                    let Some(&(v, _)) = s.near[u as usize].iter().find(|e| e.1 >= total / 2.0 - 1e-9 || e.1 >= 1.0 - 1e-9) else { break };
                    s.contract(u, v);
                    left -= 1;
                    let value = s.near[u as usize].iter().map(|e| e.1).sum();
                    self.subtour(value, s.parts[u as usize].clone());
                    queue.extend(s.near[u as usize].iter().map(|e| e.0));
                }
            }
            if left <= 2 || clock.over() {
                return;
            }
            if !s.alive[hub as usize] {
                hub = (0..n as u32).filter(|&c| s.alive[c as usize]).max_by_key(|&c| s.near[c as usize].len()).unwrap_or(0);
            }
            let Some(&(t, _)) = s.near[hub as usize].iter().max_by(|a, b| a.1.total_cmp(&b.1)) else { return };
            if let Some((value, side)) = flow.limited(&s.near, hub, t) {
                self.subtour(value, side.iter().flat_map(|&c| s.parts[c as usize].iter().copied()).collect());
            }
            s.contract(hub, t);
            left -= 1;
            let value = s.near[hub as usize].iter().map(|e| e.1).sum();
            self.subtour(value, s.parts[hub as usize].clone());
            queue.extend(s.near[hub as usize].iter().map(|e| e.0));
            queue.push(hub);
        }
    }
}

struct Shrunk {
    near: Vec<Vec<(u32, f64)>>,
    parts: Vec<Vec<u32>>,
    alive: Vec<bool>,
    slot: Vec<usize>,
}

impl Shrunk {
    fn contract(&mut self, u: u32, v: u32) {
        let (mut own, other) = (std::mem::take(&mut self.near[u as usize]), std::mem::take(&mut self.near[v as usize]));
        own.retain(|e| e.0 != v);
        own.iter().enumerate().for_each(|(i, e)| self.slot[e.0 as usize] = i);
        for (o, x) in other.into_iter().filter(|e| e.0 != u) {
            let list = &mut self.near[o as usize];
            let at = list.iter().position(|e| e.0 == v).unwrap_or(0);
            if self.slot[o as usize] < own.len() && own[self.slot[o as usize]].0 == o {
                own[self.slot[o as usize]].1 += x;
                list.swap_remove(at);
                list.iter_mut().filter(|e| e.0 == u).for_each(|e| e.1 += x);
            } else {
                self.slot[o as usize] = own.len();
                own.push((o, x));
                list[at].0 = u;
            }
        }
        own.iter().for_each(|e| self.slot[e.0 as usize] = usize::MAX);
        self.near[u as usize] = own;
        self.alive[v as usize] = false;
        let part = std::mem::take(&mut self.parts[v as usize]);
        self.parts[u as usize].extend(part);
    }
}

struct Flow {
    seen: Vec<u32>,
    from: Vec<(u32, usize)>,
    stamp: u32,
}

impl Flow {
    /// The value and the source side of a minimum cut below 2, by shortest augmenting paths.
    fn limited(&mut self, near: &[Vec<(u32, f64)>], s: u32, t: u32) -> Option<(f64, Vec<u32>)> {
        let mut sent: std::collections::HashMap<(u32, u32), f64> = std::collections::HashMap::new();
        let mut total = 0.0;
        loop {
            self.stamp += 1;
            self.seen[s as usize] = self.stamp;
            let mut order = vec![s];
            let mut i = 0;
            'search: while i < order.len() {
                let c = order[i];
                i += 1;
                for (k, &(o, x)) in near[c as usize].iter().enumerate() {
                    if self.seen[o as usize] != self.stamp && (sent.is_empty() || x - sent.get(&(c, o)).unwrap_or(&0.0) > EPS) {
                        self.seen[o as usize] = self.stamp;
                        self.from[o as usize] = (c, k);
                        order.push(o);
                        if o == t {
                            break 'search;
                        }
                    }
                }
            }
            if self.seen[t as usize] != self.stamp {
                return Some((total, order));
            }
            let mut step = f64::INFINITY;
            let mut c = t;
            while c != s {
                let (b, k) = self.from[c as usize];
                step = step.min(near[b as usize][k].1 - sent.get(&(b, c)).unwrap_or(&0.0));
                c = b;
            }
            c = t;
            while c != s {
                let b = self.from[c as usize].0;
                *sent.entry((b, c)).or_default() += step;
                *sent.entry((c, b)).or_default() -= step;
                c = b;
            }
            total += step;
            if total > 2.0 - 1e-3 {
                return None;
            }
        }
    }
}

/// Subtour inequalities, the most violated first.
pub fn subtours(g: &Graph, tour: &[u32], pos: &[u32], clock: &Clock) -> Vec<(f64, Cut)> {
    let mut f = Finder { g, found: Vec::new(), known: HashSet::new() };
    let parts = g.components(EPS, f64::INFINITY);
    if parts.len() > 1 {
        for part in parts {
            f.subtour(0.0, part);
        }
    }
    f.segments(tour, pos);
    if f.found.len() < 50 {
        f.minimum_cuts(clock);
    }
    f.found.sort_by(|a, b| b.0.total_cmp(&a.0));
    f.found
}

/// Tables for the teeth of any handle. Positions are those of the tour.
struct Teeth<'a> {
    g: &'a Graph,
    tour: &'a [u32],
    pos: &'a [u32],
    reach: usize,
    /// `3 - x(delta)` of the segment from a position with a length, less one.
    worth: Vec<f32>,
    /// Steps back from the first position of a segment to the next one with a larger worth and the
    /// same last position, zero if there is none. All between are worth no more and overlap more.
    jump: Vec<u8>,
    /// Best worth of a segment that contains a position and the next one.
    top: Vec<f32>,
    inside: Vec<bool>,
    /// Work space of the dynamic program.
    best: Vec<[f64; 2]>,
    step: Vec<[u32; 2]>,
    place: Vec<usize>,
}

impl<'a> Teeth<'a> {
    fn new(g: &'a Graph, tour: &'a [u32], pos: &'a [u32]) -> Self {
        let n = g.n;
        let reach = REACH.min(n / 3);
        let mut worth = vec![0f32; n * reach];
        let mut top = vec![0f32; n];
        for i in 0..n {
            let mut value = 0.0;
            for l in 0..reach {
                for &(o, x) in g.at(tour[(i + l) % n]) {
                    value += if (pos[o as usize] as usize + n - i) % n < l { -x } else { x };
                }
                worth[i * reach + l] = (3.0 - value) as f32;
            }
            let mut most = 0f32;
            for l in (1..reach).rev() {
                most = most.max(worth[i * reach + l]);
                let at = (i + l - 1) % n;
                top[at] = top[at].max(most);
            }
        }
        let mut jump = vec![0u8; n * reach];
        let mut stack: Vec<usize> = Vec::new();
        for r in 0..n {
            stack.clear();
            for l in (0..reach).rev() {
                let cell = (r + n - l) % n * reach + l;
                while stack.last().is_some_and(|&k| worth[(r + n - k) % n * reach + k] <= worth[cell] + 1e-6) {
                    stack.pop();
                }
                jump[cell] = stack.last().map_or(0, |&k| (k - l) as u8);
                stack.push(l);
            }
        }
        Self { g, tour, pos, reach, worth, jump, top, inside: vec![false; n], best: Vec::new(), step: Vec::new(), place: Vec::new() }
    }

    /// Violation of the best comb with this handle, negative for a slack one and `-INF` below `-NEAR` or
    /// without three ends. `inside` marks the handle.
    fn price(&mut self, handle: &[u32], teeth: Option<&mut Vec<(usize, usize)>>) -> f64 {
        let (n, reach) = (self.g.n, self.reach);
        let mut ends: Vec<usize> = Vec::new();
        for &c in handle {
            let at = self.pos[c as usize] as usize;
            if !self.inside[self.tour[if at + 1 == n { 0 } else { at + 1 }] as usize] {
                ends.push(at);
            }
            let back = if at == 0 { n - 1 } else { at - 1 };
            if !self.inside[self.tour[back] as usize] {
                ends.push(back);
            }
        }
        if ends.len() < 3 {
            return f64::NEG_INFINITY;
        }
        let need = self.g.cut(handle, &self.inside) - 1.0;
        if ends.iter().map(|&e| f64::from(self.top[e])).sum::<f64>() < need - NEAR {
            return f64::NEG_INFINITY;
        }
        ends.sort_unstable();
        // The line starts behind the widest gap. Teeth across its ends are not considered.
        let k = ends.len();
        let (gap, cut) = (0..k).map(|i| ((ends[(i + 1) % k] + n - ends[i] - 1) % n, i)).max().unwrap_or((0, 0));
        let origin = (ends[cut] + 1 + gap.saturating_sub(reach)) % n;
        let mut line: Vec<usize> = ends.iter().map(|&e| (e + n - origin) % n).collect();
        line.sort_unstable();
        // States belong to positions near an end, all others repeat the one before.
        self.place.clear();
        self.best.clear();
        self.step.clear();
        self.best.push([0.0, f64::NEG_INFINITY]);
        self.step.push([u32::MAX; 2]);
        self.place.push(usize::MAX);
        let mut next = 0;
        for (i, &e) in line.iter().enumerate() {
            let first = next.max(e.saturating_sub(reach));
            let last = (e + reach).min(n).min(line.get(i + 1).map_or(n, |&f| f + 1));
            for r in first..last {
                let mut state = self.best[self.best.len() - 1];
                let mut from = [u32::MAX; 2];
                if r > e {
                    let mut start = (r - e < reach).then_some(e);
                    while let Some(a) = start {
                        let cell = (origin + a) % n * reach + r - a;
                        let (w, back) = (f64::from(self.worth[cell]), self.jump[cell] as usize);
                        start = (back > 0 && back <= a).then(|| a - back);
                        if w <= 0.01 {
                            continue;
                        }
                        // The state before `a` lies `r - a` places above the previous one, or at the start of a run.
                        let mut q = self.best.len() - 1;
                        if a > 0 {
                            let back = r - a;
                            q = q.saturating_sub(back);
                            while self.place[q] != usize::MAX && self.place[q] >= a {
                                q -= 1;
                            }
                            while q + 1 < self.place.len() && self.place[q + 1] < a {
                                q += 1;
                            }
                        } else {
                            q = 0;
                        }
                        for odd in 0..2 {
                            let v = self.best[q][1 - odd] + w;
                            if v > state[odd] + 1e-9 {
                                (state[odd], from[odd]) = (v, a as u32);
                            }
                        }
                    }
                }
                self.best.push(state);
                self.step.push(from);
                self.place.push(r);
            }
            next = next.max(last);
        }
        let total = self.best[self.best.len() - 1][1];
        if total - need < -NEAR {
            return f64::NEG_INFINITY;
        }
        if let Some(out) = teeth {
            let (mut q, mut odd) = (self.best.len() - 1, 1);
            while q > 0 {
                let a = self.step[q][odd];
                if a == u32::MAX {
                    q -= 1;
                    continue;
                }
                let r = self.place[q];
                out.push(((origin + a as usize) % n, r - a as usize + 1));
                while self.place[q] != usize::MAX && self.place[q] >= a as usize {
                    q -= 1;
                }
                odd = 1 - odd;
            }
        }
        total - need
    }

    /// Change of the worth and number of the ends of a handle that has just taken in `c`.
    fn margin(&self, c: u32) -> (f64, i32) {
        let (n, at) = (self.g.n, self.pos[c as usize] as usize);
        let back = if at == 0 { n - 1 } else { at - 1 };
        let next = if at + 1 == n { 0 } else { at + 1 };
        let mut change = (0.0, 0);
        for (end, other) in [(at, next), (back, back)] {
            let sign = if self.inside[self.tour[other] as usize] { -1 } else { 1 };
            change.0 += f64::from(sign) * f64::from(self.top[end]);
            change.1 += sign;
        }
        change
    }

    fn mark(&mut self, set: &[u32], on: bool) {
        set.iter().for_each(|&c| self.inside[c as usize] = on);
    }

    fn comb(&mut self, handle: &[u32]) -> Option<(f64, Cut)> {
        let mut teeth = Vec::new();
        let violation = self.price(handle, Some(&mut teeth));
        if violation < DEEP || teeth.len() < 3 {
            return None;
        }
        let mut sets: Vec<Vec<u32>> = teeth
            .iter()
            .map(|&(a, l)| {
                let mut t: Vec<u32> = (a..a + l).map(|i| self.tour[i % self.g.n]).collect();
                t.sort_unstable();
                t
            })
            .collect();
        sets.sort();
        sets.insert(0, small(self.g.n, handle.to_vec()));
        Some((violation, Cut { rhs: 3 * teeth.len() as i64 + 1, sets }))
    }

    /// Adds or removes single cities as long as the violation grows.
    fn improve(&mut self, handle: &mut Vec<u32>, clock: &Clock) {
        let mut value = self.price(handle, None);
        for _ in 0..3 {
            let mut around: Vec<u32> = Vec::new();
            for &c in handle.iter() {
                let rim = around.len();
                around.extend(self.g.at(c).iter().map(|e| e.0).filter(|&o| !self.inside[o as usize]));
                if around.len() > rim {
                    around.push(c);
                }
            }
            around.sort_unstable();
            around.dedup();
            let before = value;
            for &c in &around {
                self.flip(handle, c);
                let v = self.price(handle, None);
                if v > value + 1e-3 {
                    value = v;
                } else {
                    self.flip(handle, c);
                }
            }
            if value <= before || clock.over() {
                break;
            }
        }
    }

    fn flip(&mut self, handle: &mut Vec<u32>, c: u32) {
        if std::mem::replace(&mut self.inside[c as usize], false) {
            handle.retain(|&h| h != c);
        } else {
            self.inside[c as usize] = true;
            handle.push(c);
        }
    }
}

/// The blossom with this handle whose teeth are the heavy edges that leave it.
fn blossom(g: &Graph, handle: &[u32], inside: &[bool], used: &mut [bool]) -> Option<(f64, Cut)> {
    let mut edges: Vec<(f64, u32, u32)> = Vec::new();
    let mut out = 0.0;
    for &c in handle {
        for &(o, x) in g.at(c).iter().filter(|e| !inside[e.0 as usize]) {
            out += x;
            edges.push((x, c, o));
        }
    }
    edges.sort_by(|a, b| b.0.total_cmp(&a.0));
    // A tooth `{c, o}` leaves `4 - 2x`, so it is worth `2x - 1`.
    let mut teeth: Vec<(f64, u32, u32)> = Vec::new();
    for e in edges {
        if !used[e.1 as usize] && !used[e.2 as usize] && (e.0 > 0.5 || teeth.len() % 2 == 0) {
            (used[e.1 as usize], used[e.2 as usize]) = (true, true);
            teeth.push(e);
        }
    }
    teeth.iter().for_each(|e| (used[e.1 as usize], used[e.2 as usize]) = (false, false));
    if teeth.len() % 2 == 0 {
        teeth.pop();
    }
    while teeth.len() > 3 && teeth[teeth.len() - 1].0 + teeth[teeth.len() - 2].0 < 1.0 {
        teeth.truncate(teeth.len() - 2);
    }
    let violation = teeth.iter().map(|e| 2.0 * e.0 - 1.0).sum::<f64>() - (out - 1.0);
    if teeth.len() < 3 || violation < DEEP {
        return None;
    }
    let mut sets: Vec<Vec<u32>> = teeth.iter().map(|e| vec![e.1.min(e.2), e.1.max(e.2)]).collect();
    sets.sort();
    sets.insert(0, small(g.n, handle.to_vec()));
    Some((violation, Cut { rhs: 3 * teeth.len() as i64 + 1, sets }))
}

/// Comb inequalities, the most violated first. `handles` are those in use, and at most `effort` are improved.
pub fn combs(p: &Problem, g: &Graph, tour: &[u32], pos: &[u32], handles: &[Vec<u32>], effort: usize, clock: &Clock) -> Vec<(f64, Cut)> {
    let n = p.n;
    if n < 6 {
        return Vec::new();
    }
    let mut f = Finder { g, found: Vec::new(), known: HashSet::new() };
    let mut t = Teeth::new(g, tour, pos);
    let mut used = vec![false; n];
    // Sets are known by the exclusive or of random numbers of their cities.
    let mut rng = Rng::new(n as u64);
    let code: Vec<u64> = (0..n).map(|_| rng.next_u64()).collect();
    let mut tried: HashSet<u64> = HashSet::new();
    let mut seeds: Vec<Vec<u32>> = handles.to_vec();
    for low in [1e-5, 0.1, 0.2, 0.3, 0.4] {
        for part in g.components(low, 1.0 - low).into_iter().chain(g.blocks(low, 1.0 - low)) {
            if part.len() > 2 && part.len() < n - 2 {
                seeds.push(small(n, part));
            }
        }
    }
    let mut good: Vec<(f64, Vec<u32>)> = Vec::new();
    let mut look = |t: &mut Teeth, f: &mut Finder, handle: &[u32]| {
        let value = t.price(handle, None);
        let teeth = if value < DEEP { None } else { t.comb(handle) };
        let blossom = blossom(g, handle, &t.inside, &mut used);
        let most = blossom.as_ref().map_or(value, |b| b.0.max(value));
        if most > -NEAR {
            good.push((most, handle.to_vec()));
        }
        for (v, cut) in [teeth, blossom].into_iter().flatten() {
            f.push(v, cut);
        }
    };
    for handle in seeds {
        if clock.over() {
            break;
        }
        if handle.len() > 2 && handle.len() < n - 2 && tried.insert(handle.iter().fold(0, |k, &c| k ^ code[c as usize])) {
            t.mark(&handle, true);
            look(&mut t, &mut f, &handle);
            t.mark(&handle, false);
        }
    }
    let easy = f.found.len();
    // Sets grown along fractional edges, always by the city with the most weight towards the set.
    let mut weight = vec![0f64; n];
    let enough = n / 20 + 10;
    for s in 0..n as u32 {
        if clock.over() || easy >= enough {
            break;
        }
        let mut handle = vec![s];
        let mut rim: Vec<u32> = Vec::new();
        t.inside[s as usize] = true;
        let mut last = s;
        let mut hash = code[s as usize];
        let degree = |c: u32| g.at(c).iter().map(|e| e.1).sum::<f64>();
        // Weight that leaves the handle, and what its teeth are worth at most.
        let mut out = degree(s);
        let (mut most, mut ends) = t.margin(s);
        for _ in 0..REACH {
            for &(o, x) in g.at(last) {
                if x < 1.0 - 1e-5 && !t.inside[o as usize] {
                    if weight[o as usize] == 0.0 {
                        rim.push(o);
                    }
                    weight[o as usize] += x;
                }
            }
            let Some((i, _)) = rim.iter().enumerate().max_by(|a, b| weight[*a.1 as usize].total_cmp(&weight[*b.1 as usize])) else { break };
            last = rim.swap_remove(i);
            weight[last as usize] = 0.0;
            out += degree(last) - 2.0 * g.at(last).iter().filter(|e| t.inside[e.0 as usize]).map(|e| e.1).sum::<f64>();
            t.inside[last as usize] = true;
            handle.push(last);
            hash ^= code[last as usize];
            let change = t.margin(last);
            (most, ends) = (most + change.0, ends + change.1);
            if handle.len() > 2 && 2 * handle.len() <= n && ends > 2 && most > out - 1.0 - if effort > 100 { NEAR } else { -DEEP } && tried.insert(hash) {
                look(&mut t, &mut f, &handle);
            }
        }
        rim.iter().for_each(|&o| weight[o as usize] = 0.0);
        t.mark(&handle, false);
    }
    let many = f.found.len() > 100;
    good.sort_by(|a, b| b.0.total_cmp(&a.0));
    for (_, mut handle) in good.into_iter().take(if many { 20 } else { effort }) {
        if clock.over() {
            break;
        }
        t.mark(&handle, true);
        t.improve(&mut handle, clock);
        if handle.len() > 2 {
            if let Some((v, cut)) = t.comb(&handle) {
                f.push(v, cut);
            }
        }
        t.mark(&handle, false);
    }
    f.found.sort_by(|a, b| b.0.total_cmp(&a.0));
    f.found
}

/// Sets whose border is crossed about three times: pairs of cities and segments of the tour.
pub fn branches(g: &Graph, tour: &[u32], pos: &[u32], limit: usize) -> Vec<Vec<u32>> {
    let n = g.n;
    let mut pairs: Vec<(f64, Vec<u32>)> = Vec::new();
    for a in 0..n as u32 {
        for &(b, x) in g.at(a).iter().filter(|e| e.0 > a && e.1 > 1e-5 && e.1 < 1.0 - 1e-5) {
            pairs.push(((x - 0.5).abs(), vec![a, b]));
        }
    }
    let t = Teeth::new(g, tour, pos);
    let mut long: Vec<(f64, usize, usize)> = Vec::new();
    for i in 0..n {
        for l in 2..t.reach {
            let off = f64::from(t.worth[i * t.reach + l]).abs();
            if off < 0.5 {
                long.push((off / 2.0, i, l + 1));
            }
        }
    }
    pairs.sort_by(|a, b| a.0.total_cmp(&b.0));
    pairs.truncate(limit.div_ceil(2));
    long.sort_by(|a, b| a.0.total_cmp(&b.0).then(b.2.cmp(&a.2)));
    let mut used = vec![0usize; n];
    for (_, i, l) in long {
        // Segments with the same first city are much alike.
        if pairs.len() >= limit {
            break;
        }
        if std::mem::replace(&mut used[i], 1) == 0 {
            pairs.push((0.0, small(n, (i..i + l).map(|k| tour[k % n]).collect())));
        }
    }
    pairs.into_iter().map(|p| p.1).collect()
}

/// A tour that follows heavy edges of the point, joined in the order of `tour`. Sets that the point
/// crosses twice tend to be segments of it, so it offers other teeth. `noise` varies it.
pub fn follow(g: &Graph, tour: &[u32], noise: f64, rng: &mut Rng) -> Vec<u32> {
    let n = g.n;
    let mut edges: Vec<(f64, u32, u32)> = Vec::new();
    for a in 0..n as u32 {
        edges.extend(g.at(a).iter().filter(|e| e.0 > a).map(|&(b, x)| (if x > 1.0 - 1e-6 { 2.0 } else { x + noise * rng.unit() }, a, b)));
    }
    edges.sort_by(|a, b| b.0.total_cmp(&a.0));
    let mut link = vec![[u32::MAX; 2]; n];
    let mut other: Vec<u32> = (0..n as u32).collect();
    for (_, a, b) in edges {
        let (la, lb) = (link[a as usize], link[b as usize]);
        if la[1] == u32::MAX && lb[1] == u32::MAX && other[a as usize] != b {
            link[a as usize][usize::from(la[0] != u32::MAX)] = b;
            link[b as usize][usize::from(lb[0] != u32::MAX)] = a;
            let (x, y) = (other[a as usize], other[b as usize]);
            (other[x as usize], other[y as usize]) = (y, x);
        }
    }
    let mut seen = vec![false; n];
    let mut out = Vec::with_capacity(n);
    // Fragments start at one of their ends, so inner cities wait.
    for &s in tour {
        if link[s as usize][1] != u32::MAX || seen[s as usize] {
            continue;
        }
        let (mut last, mut c) = (u32::MAX, s);
        loop {
            seen[c as usize] = true;
            out.push(c);
            let l = link[c as usize];
            let next = if l[0] == last { l[1] } else { l[0] };
            if next == u32::MAX || seen[next as usize] {
                break;
            }
            (last, c) = (c, next);
        }
    }
    out
}
