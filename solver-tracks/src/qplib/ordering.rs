//! Quadratic linear ordering.
//!
//! Three-variable rows `0 <= a + b - c <= 1` over all triangles of a complete graph
//! say that the variables orient the edges without cycles. The vertices are rebuilt
//! from the rows, several independent orders may occur in one model. The search is
//! iterated local search on insertions (Schiavinotto and Stützle 2004). A shift by one place is
//! one flip, so a whole insertion row costs quadratic time in its length for any
//! quadratic objective. Simplified: no crossover, a threshold accepts worse optima.
use super::binary::{Binary, Lookup, Report, State};
use crate::util::{Clock, Rng};
use std::collections::HashMap;

/// `edge[u][v]` is the variable of a pair and whether its value 1 puts `u` first.
pub struct Order {
    pub size: usize,
    edge: Vec<(u32, bool)>,
}

impl Order {
    pub fn at(&self, u: usize, v: usize) -> (usize, bool) {
        let (e, first) = self.edge[u * self.size + v];
        (e as usize, first)
    }
}

pub struct Orders(Vec<Order>);

/// Triangles by two of their variables: the third one and the variable with the odd sign.
pub type Triangles = HashMap<(u32, u32), (u32, u32)>;

pub fn detect(b: &Binary) -> Option<Orders> {
    let mut sides: HashMap<[u32; 3], (u32, u8)> = HashMap::new();
    if b.m() == 0 || b.m() % 2 != 0 {
        return None;
    }
    for r in 0..b.m() {
        let e: Vec<(u32, f64)> = b.row(r).collect();
        if e.len() != 3 || b.has_products(r) {
            return None;
        }
        let plus = e.iter().filter(|t| t.1 == 1.0).count();
        if plus + e.iter().filter(|t| t.1 == -1.0).count() != 3 || plus == 0 || plus == 3 {
            return None;
        }
        let odd = e.iter().find(|t| (t.1 == 1.0) == (plus == 1))?.0;
        // With the odd variable negative: at most 1 is one half of the pair, at least 0 the other.
        let (lo, hi) = if plus == 2 { b.sides(r) } else { (-b.sides(r).1, -b.sides(r).0) };
        let half = u8::from(hi < 2.0) * u8::from(hi >= 1.0) + 2 * u8::from(lo > -1.0) * u8::from(lo <= 0.0);
        let mut key = [e[0].0, e[1].0, e[2].0];
        key.sort_unstable();
        let entry = sides.entry(key).or_insert((odd, 0));
        if entry.0 != odd || half == 0 {
            return None;
        }
        entry.1 |= half;
    }
    if sides.values().any(|v| v.1 != 3) {
        return None;
    }
    let mut third: Triangles = HashMap::new();
    let mut near = vec![Vec::new(); b.n];
    let mut keys: Vec<_> = sides.iter().map(|(k, v)| (*k, v.0)).collect();
    keys.sort_unstable();
    for (k, odd) in keys {
        for (x, y, z) in [(0, 1, 2), (0, 2, 1), (1, 2, 0)] {
            third.insert((k[x], k[y]), (k[z], odd));
            third.insert((k[y], k[x]), (k[z], odd));
            near[k[z] as usize].push((k[x], k[y]));
        }
    }
    let mut seen = vec![false; b.n];
    let mut out = Vec::new();
    let mut triangles = 0;
    for root in 0..b.n {
        if seen[root] {
            continue;
        }
        let o = rebuild(root as u32, &near[root], &third)?;
        for u in 0..o.size {
            for v in 0..u {
                let e = o.at(u, v).0;
                if std::mem::replace(&mut seen[e], true) {
                    return None;
                }
            }
        }
        triangles += o.size * (o.size - 1) * (o.size - 2) / 6;
        out.push(o);
    }
    (triangles == sides.len()).then_some(Orders(out))
}

/// Labels the complete graph around the edge `root` = (0, 1) from its triangles `near`.
pub fn label(root: u32, near: &[(u32, u32)], third: &Triangles) -> Option<Order> {
    let k = near.len() + 2;
    if k < 3 {
        return None;
    }
    let mut o = Order { size: k, edge: vec![(u32::MAX, false); k * k] };
    let mut set = |u: usize, v: usize, e: u32| {
        o.edge[u * k + v].0 = e;
        o.edge[v * k + u].0 = e;
    };
    set(0, 1, root);
    let (p, _) = near[0];
    let mut spoke = vec![0u32, 0];
    for (i, &(a, b)) in near.iter().enumerate() {
        let swap = i > 0 && !third.contains_key(&(p, a));
        let (a, b) = if swap { (b, a) } else { (a, b) };
        set(0, i + 2, a);
        set(1, i + 2, b);
        spoke.push(a);
    }
    for u in 2..k {
        for v in 2..u {
            set(u, v, third.get(&(spoke[u], spoke[v]))?.0);
        }
    }
    Some(o)
}

fn rebuild(root: u32, near: &[(u32, u32)], third: &Triangles) -> Option<Order> {
    let mut o = label(root, near, third)?;
    let k = o.size;
    // Directions spread from (0, 1) over the triangles: the odd edge runs parallel to the path of the others.
    let mut known = vec![false; k * k];
    let fix = |o: &mut Order, known: &mut [bool], u: usize, v: usize, first: bool| {
        o.edge[u * k + v].1 = first;
        o.edge[v * k + u].1 = !first;
        known[u * k + v] = true;
        known[v * k + u] = true;
    };
    fix(&mut o, &mut known, 0, 1, true);
    let spread = |o: &mut Order, known: &mut [bool], u: usize, v: usize, w: usize| -> Option<bool> {
        // (u, v) is known. Path x-y-z with the odd edge x-z.
        let odd = third.get(&(o.at(u, v).0 as u32, o.at(v, w).0 as u32))?.1 as usize;
        let (x, y, z) = if o.at(u, v).0 == odd { (u, w, v) } else if o.at(v, w).0 == odd { (v, u, w) } else { (u, v, w) };
        let forward = if o.at(u, v).0 == odd { o.at(u, v).1 } else if o.at(v, w).0 == odd { !o.at(u, v).1 } else { o.at(u, v).1 };
        for (s, t) in [(x, y), (y, z), (x, z)] {
            if known[s * k + t] && o.at(s, t).1 != forward {
                return None;
            }
            fix(o, known, s, t, forward);
        }
        Some(true)
    };
    for v in 2..k {
        spread(&mut o, &mut known, 0, 1, v)?;
    }
    for u in 0..k {
        for v in 0..u {
            for w in 0..k {
                if w != u && w != v {
                    if !known[u * k + v] {
                        if w != 0 || v == 0 {
                            continue;
                        }
                        spread(&mut o, &mut known, 0, u, v)?;
                    }
                    spread(&mut o, &mut known, u, v, w)?;
                }
            }
        }
    }
    Some(o)
}

struct Walk<'a> {
    orders: &'a Orders,
    /// Vertices of every order from first to last.
    line: Vec<Vec<usize>>,
    q: Lookup<'a>,
    flips: Vec<usize>,
}

impl Walk<'_> {
    fn point(&self, n: usize) -> Vec<f64> {
        let mut x = vec![0.0; n];
        for (o, line) in self.orders.0.iter().zip(&self.line) {
            for i in 0..line.len() {
                for j in 0..i {
                    let (e, first) = o.at(line[j], line[i]);
                    x[e] = f64::from(u8::from(first));
                }
            }
        }
        x
    }
    /// Best new place of the vertex at `from` and its change of the objective.
    fn insertion(&mut self, s: &State, o: usize, from: usize) -> (usize, f64) {
        let line = &self.line[o];
        let mut best = (from, 0.0);
        for right in [true, false] {
            self.flips.clear();
            let mut total = 0.0;
            let mut to = from;
            while if right { to + 1 < line.len() } else { to > 0 } {
                to = if right { to + 1 } else { to - 1 };
                let e = self.orders.0[o].at(line[from], line[to]).0;
                total += s.gain[e] + self.flips.iter().map(|&f| self.q.get(e, f) * s.s[f]).sum::<f64>() * s.s[e];
                self.flips.push(e);
                if total < best.1 - 1e-9 {
                    best = (to, total);
                }
            }
        }
        best
    }
    fn shift(&mut self, s: &mut State, o: usize, from: usize, to: usize) {
        let v = self.line[o].remove(from);
        for k in from.min(to)..from.max(to) {
            s.flip(self.orders.0[o].at(v, self.line[o][k]).0);
        }
        self.line[o].insert(to, v);
    }
}

pub fn search(b: &Binary, orders: &Orders, clock: &Clock, rng: &mut Rng, report: Report) {
    let mut w = Walk { orders, line: orders.0.iter().map(|o| (0..o.size).collect()).collect(), q: Lookup::new(b), flips: Vec::new() };
    let total: usize = w.line.iter().map(Vec::len).sum();
    let mut best = f64::INFINITY;
    let skip = vec![true; b.m()];
    while !clock.over() {
        w.line.iter_mut().for_each(|l| rng.shuffle(l));
        let mut s = State::new(b, w.point(b.n), skip.clone(), vec![0.0; b.m()]);
        let mut home = (f64::INFINITY, w.line.clone());
        let mut stale = 0;
        while stale < 40 * total && !clock.over() {
            // Local search over all vertices until none has a better place.
            let mut calm = 0;
            while calm < total && !clock.over() {
                let o = rng.below(w.line.len());
                let from = rng.below(w.line[o].len());
                let (mut at, mut gain) = ((o, from), 0.0);
                let mut to = from;
                for k in 0..w.line[o].len() {
                    let f = (from + k) % w.line[o].len();
                    let (t, g) = w.insertion(&s, o, f);
                    calm += 1;
                    if g < gain {
                        (at, to, gain) = ((o, f), t, g);
                        break;
                    }
                }
                if gain < 0.0 {
                    w.shift(&mut s, at.0, at.1, to);
                    calm = 0;
                }
            }
            if s.value < best - 1e-9 {
                best = s.value;
                report(&b.full(&s.x));
            }
            if s.value < home.0 - 1e-9 {
                home = (s.value, w.line.clone());
                stale = 0;
            } else {
                stale += 1;
                // Threshold of a few thousandths, zero for most rounds.
                let room = if rng.unit() < 0.1 { 2e-3 * home.0.abs() } else { 0.0 };
                if s.value > home.0 + room {
                    w.line.clone_from(&home.1);
                    s.x = w.point(b.n);
                    s.refresh();
                }
            }
            for _ in 0..2 + rng.below(4) {
                let o = rng.below(w.line.len());
                let l = w.line[o].len();
                let (from, to) = (rng.below(l), rng.below(l));
                w.shift(&mut s, o, from, to);
            }
        }
    }
}
