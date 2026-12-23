//! Lagrangian lower bound with degree prices and capacity cuts, in the manner of
//! the K-tree relaxation of Fisher (Operations Research 1994).
//!
//! Every solution is a connected multigraph on all nodes with at least
//! `n + k` edges, where `k` is the least number of routes. Each customer has
//! degree two (price `pi`), and at least `2 * ceil(load(S) / capacity)` edges
//! leave a set S of customers (price `y >= 0`). The cheapest such multigraph
//! under reduced costs is a minimum spanning tree plus its cheapest further
//! edges: `k` of them and all others of negative cost. Depot edges count twice.
//! Prices are integers for costs multiplied by `scale`, so the checker repeats
//! the calculation exactly.
use super::Problem;
use crate::util::Clock;
use serde_json::{json, Value};

/// Largest instance with a bound. The checker needs quadratic time.
pub const LIMIT: usize = 1500;
pub const SCALE: i64 = 100;
const NEAR: usize = 12;
const WORDS: usize = 8;
const MOST_CUTS: usize = 64 * WORDS;

struct Cut {
    set: Vec<u32>,
    need: i64,
    price: i64,
    idle: u32,
}

struct Tree {
    value: i64,
    degree: Vec<i32>,
    /// Chosen edges between customers.
    inner: Vec<(u32, u32)>,
}

struct Prices<'a> {
    p: &'a Problem,
    scale: i64,
    routes: usize,
    pi: Vec<i64>,
    cuts: Vec<Cut>,
    /// Degree price plus the prices of all cuts around a customer. For the depot, the price of cut 0.
    node: Vec<i64>,
    /// The cuts around every customer as bits, cut 0 left out.
    member: Vec<[u64; WORDS]>,
}

impl Prices<'_> {
    /// Reduced cost. An edge inside a cut does not leave it, so it gets the price of both ends back.
    #[inline]
    fn weight(&self, a: usize, b: usize) -> i64 {
        let mut inside = 0;
        for (w, (x, y)) in self.member[a].iter().zip(&self.member[b]).enumerate() {
            let mut bits = x & y;
            while bits != 0 {
                inside += self.cuts[64 * w + bits.trailing_zeros() as usize].price;
                bits &= bits - 1;
            }
        }
        self.scale * self.p.d(a, b) - self.node[a] - self.node[b] + 2 * inside
    }

    /// Brings `node` and `member` in line with the prices and cuts.
    fn update(&mut self) {
        self.node.clone_from(&self.pi);
        self.member.fill([0; WORDS]);
        self.node[0] = self.cuts[0].price; // exactly the depot edges leave the set of all customers
        for (i, c) in self.cuts.iter().enumerate().skip(1).filter(|c| c.1.price > 0) {
            for &a in &c.set {
                self.node[a as usize] += c.price;
                self.member[a as usize][i / 64] |= 1 << (i % 64);
            }
        }
    }

    /// Value of the relaxation over the given edges `(weight, a, b)`, `a < b`.
    /// `None` when they do not connect all nodes.
    fn relax(&self, edges: &mut [(i64, u32, u32)]) -> Option<Tree> {
        let n = self.p.n;
        for e in edges.iter_mut() {
            e.0 = self.weight(e.1 as usize, e.2 as usize);
        }
        edges.sort_unstable();
        let mut root: Vec<u32> = (0..=n as u32).collect();
        let find = |root: &mut Vec<u32>, mut c: u32| {
            while root[c as usize] != c {
                root[c as usize] = root[root[c as usize] as usize];
                c = root[c as usize];
            }
            c
        };
        let mut t = Tree { value: 0, degree: vec![0; n + 1], inner: Vec::new() };
        let take = |t: &mut Tree, &(w, a, b): &(i64, u32, u32)| {
            t.value += w;
            t.degree[a as usize] += 1;
            t.degree[b as usize] += 1;
            if a > 0 {
                t.inner.push((a, b));
            }
        };
        let (mut missing, mut extra) = (n, self.routes);
        for e in edges.iter() {
            let (x, y) = (find(&mut root, e.1), find(&mut root, e.2));
            let mut copies = if e.1 == 0 { 2 } else { 1 };
            if x != y {
                root[x as usize] = y;
                missing -= 1;
                copies -= 1;
                take(&mut t, e);
            }
            for _ in 0..copies {
                if extra > 0 || e.0 < 0 {
                    extra = extra.saturating_sub(1);
                    take(&mut t, e);
                }
            }
            if missing == 0 && extra == 0 && e.0 >= 0 {
                break;
            }
        }
        if missing > 0 {
            return None;
        }
        t.value += 2 * self.pi.iter().sum::<i64>() + self.cuts.iter().map(|c| c.price * c.need).sum::<i64>();
        Some(t)
    }

    fn save(&self, value: i64) -> Saved {
        let cuts = self.cuts.iter().filter(|c| c.price > 0).map(|c| (c.set.clone(), c.need, c.price));
        (value, self.pi.clone(), cuts.collect())
    }

    fn restore(&mut self, saved: &Saved) {
        self.cuts.iter_mut().for_each(|c| c.price = 0);
        self.pi.clone_from(&saved.1);
        for (set, need, price) in &saved.2 {
            match self.cuts.iter_mut().find(|c| c.set == *set) {
                Some(c) => c.price = *price,
                None => self.cuts.push(Cut { set: set.clone(), need: *need, price: *price, idle: 0 }),
            }
        }
        if self.cuts.len() > MOST_CUTS {
            let mut i = 1;
            self.cuts.retain(|c| {
                i += 1;
                i == 2 || c.price > 0
            });
        }
    }

    /// Edges that may matter among all pairs: a minimum spanning tree (Prim) and
    /// the cheapest others.
    fn all_edges(&self) -> Vec<(i64, u32, u32)> {
        let n = self.p.n;
        let mut key = vec![(i64::MAX, 0u32); n + 1];
        let mut inside = vec![false; n + 1];
        let mut edges = Vec::new();
        let mut last = 0;
        for _ in 0..n {
            inside[last] = true;
            let mut best = (i64::MAX, 0);
            for c in 0..=n {
                if !inside[c] {
                    key[c] = key[c].min((self.weight(last, c), last as u32));
                    best = best.min((key[c].0, c));
                }
            }
            last = best.1;
            edges.push((0, key[last].1.min(last as u32), key[last].1.max(last as u32)));
        }
        // All of negative weight, and enough others to supply the k extra edges besides the tree.
        let mut others: Vec<(i64, u32, u32)> = Vec::with_capacity(n * (n + 1) / 2);
        for a in 0..n {
            others.extend((a + 1..=n).map(|b| (self.weight(a, b), a as u32, b as u32)));
        }
        let enough = (n + self.routes).min(others.len() - 1);
        others.select_nth_unstable(enough);
        let limit = others[enough].0.max(0);
        edges.extend(others.into_iter().filter(|e| e.0 <= limit).map(|e| (0, e.1, e.2)));
        edges.sort_unstable();
        edges.dedup();
        edges
    }

    /// Adds violated capacity cuts for the parts that hang together without the depot.
    fn separate(&mut self, t: &Tree) {
        let p = self.p;
        let n = p.n;
        let mut next: Vec<Vec<u32>> = vec![Vec::new(); n + 1];
        for &(a, b) in &t.inner {
            next[a as usize].push(b);
            next[b as usize].push(a);
        }
        let mut sets: Vec<Vec<u32>> = Vec::new();
        let mut seen = vec![false; n + 1];
        for s in 1..=n {
            if std::mem::replace(&mut seen[s], true) {
                continue;
            }
            let mut part = vec![s as u32];
            let mut i = 0;
            while i < part.len() {
                for &b in &next[part[i] as usize] {
                    if !std::mem::replace(&mut seen[b as usize], true) {
                        part.push(b);
                    }
                }
                i += 1;
            }
            sets.push(part);
        }
        for mut set in sets {
            if set.len() < 2 || set.len() == n || self.cuts.len() >= MOST_CUTS {
                continue;
            }
            let need = 2 * -(-set.iter().map(|&c| p.demand[c as usize]).sum::<i64>()).div_euclid(p.capacity);
            // All edges between customers stay inside a part, so the rest are depot edges.
            let leaving: i64 = set.iter().map(|&c| i64::from(t.degree[c as usize]) - next[c as usize].len() as i64).sum();
            set.sort_unstable();
            if leaving < need && self.cuts.iter().all(|c| c.set != set) {
                self.cuts.push(Cut { set, need, price: 0, idle: 0 });
            }
        }
    }
}

pub type Saved = (i64, Vec<i64>, Vec<(Vec<u32>, i64, i64)>);

/// Most rounds between two looks at the edges that the restricted relaxation leaves out.
const PRICING: usize = 50;
/// Rounds with degree prices alone.
const WARM: usize = 50;

/// Subgradient ascent. Returns the bound and its evidence.
pub fn ascend(p: &Problem, upper: i64, clock: &Clock) -> Option<(i64, Value)> {
    prices(p, upper, clock).map(|s| evidence(p, &s))
}

pub fn evidence(p: &Problem, (value, pi, cuts): &Saved) -> (i64, Value) {
    let bound = value.div_euclid(SCALE) + i64::from(value.rem_euclid(SCALE) > 0);
    let cuts: Vec<Value> = cuts.iter().map(|c| json!([c.0.iter().map(|&a| p.label[a as usize]).collect::<Vec<_>>(), c.2])).collect();
    let pi: Vec<(u32, i64)> = (1..=p.n).map(|c| (p.label[c], pi[c])).collect();
    (bound, json!({"scale": SCALE, "pi": pi, "cuts": cuts}))
}

/// Value, degree prices and priced cuts `(set, edges needed, price)`, all for costs multiplied by `SCALE`.
pub fn prices(p: &Problem, upper: i64, clock: &Clock) -> Option<Saved> {
    let n = p.n;
    if !(3..=LIMIT).contains(&n) || p.capacity == 0 {
        return None;
    }
    let total: i64 = p.demand.iter().sum();
    let routes = -(-total).div_euclid(p.capacity) as usize;
    let scale = SCALE;
    let mut s = Prices { p, scale, routes, pi: vec![0; n + 1], cuts: Vec::new(), node: vec![0; n + 1], member: vec![[0; WORDS]; n + 1] };
    // The depot has at least 2k edges. This is the cut around all customers.
    s.cuts.push(Cut { set: (1..=n as u32).collect(), need: 2 * routes as i64, price: 0, idle: 0 });
    let mut edges: Vec<(i64, u32, u32)> = (1..=n as u32).map(|c| (0, 0, c)).collect();
    for (a, list) in p.nearest(NEAR).iter().enumerate() {
        edges.extend(list.iter().map(|&b| (0, b.min(a as u32), b.max(a as u32))));
    }
    edges.sort_unstable();
    edges.dedup();
    // Value, prices and priced cuts of the best point for the current edges, and of
    // the best point whose value was confirmed on all edges.
    let mut best: Option<Saved> = None;
    let mut proved: Option<Saved> = None;
    let (mut lambda, mut stall) = (0.1f64, 0);
    let goal = scale * upper;
    let (mut period, mut due) = (4, 4);
    let mut drift = vec![0.0; n + 1];
    for round in 1.. {
        let last = clock.over() || lambda < 0.001;
        if last {
            if let Some(b) = &best {
                s.restore(b);
            }
        }
        s.update();
        let exact = last || round >= due;
        let t = if exact {
            let mut all = s.all_edges();
            let t = s.relax(&mut all);
            all.truncate(3 * n);
            edges.extend(all);
            edges.sort_unstable_by_key(|e| (e.1, e.2));
            edges.dedup_by_key(|e| (e.1, e.2));
            t
        } else {
            s.relax(&mut edges)
        }?;
        if exact {
            if proved.as_ref().is_none_or(|b| t.value > b.0) {
                proved = Some(s.save(t.value));
            }
            // Look again soon while the left-out edges make a difference.
            let claimed = best.as_ref().map_or(t.value, |b| b.0);
            period = if claimed - t.value > goal / 50 { (period / 2).max(2) } else { (2 * period).min(PRICING) };
            due = round + period;
            best = proved.clone();
            if last {
                break;
            }
        } else if best.as_ref().is_none_or(|b| t.value > b.0) {
            (best, stall) = (Some(s.save(t.value)), 0);
        } else {
            stall += 1;
            if stall > 15 {
                (lambda, stall) = (lambda * 0.6, 0);
                if let Some(b) = &best {
                    s.restore(b);
                    continue;
                }
            }
        }
        let top = best.as_ref().map_or(t.value, |b| b.0);
        // Points far from the best one suggest cuts that hardly matter.
        if round > WARM && t.value > top - goal / 20 {
            s.separate(&t);
        }
        // Missing edges across every cut: the need, less the degrees inside, plus twice the inner edges.
        let mut mark = vec![false; n + 1];
        let mut slack = Vec::with_capacity(s.cuts.len());
        for c in &s.cuts {
            c.set.iter().for_each(|&a| mark[a as usize] = true);
            let degrees: i64 = c.set.iter().map(|&a| i64::from(t.degree[a as usize])).sum();
            let inner = t.inner.iter().filter(|e| mark[e.0 as usize] && mark[e.1 as usize]).count() as i64;
            slack.push(c.need - degrees + 2 * inner);
            c.set.iter().for_each(|&a| mark[a as usize] = false);
        }
        let mut norm: i64 = (1..=n).map(|c| i64::from(2 - t.degree[c]).pow(2)).sum();
        norm += s.cuts.iter().zip(&slack).filter(|(c, &x)| x > 0 || c.price > 0).map(|(_, x)| x * x).sum::<i64>();
        if norm == 0 {
            lambda = 0.0;
            continue;
        }
        for c in 1..=n {
            drift[c] = 0.4 * drift[c] + 0.6 * f64::from(2 - t.degree[c]);
        }
        let step = lambda * (goal - top).max(scale) as f64 / norm as f64;
        for c in 1..=n {
            let by = (step * drift[c]).round() as i64;
            s.pi[c] += by;
        }
        for i in 0..s.cuts.len() {
            let price = (s.cuts[i].price + (step * slack[i] as f64).round() as i64).clamp(0, 10_000_000);
            s.cuts[i].idle = if price > 0 { 0 } else { s.cuts[i].idle + 1 };
            s.cuts[i].price = price;
        }
        let mut i = 1;
        while i < s.cuts.len() {
            if s.cuts[i].idle > 20 {
                s.cuts.swap_remove(i);
            } else {
                i += 1;
            }
        }
    }
    proved
}
