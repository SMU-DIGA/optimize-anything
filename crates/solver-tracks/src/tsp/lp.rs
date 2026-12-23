//! Lower bound by linear programming over subtour and comb inequalities (Dantzig, Fulkerson and
//! Johnson 1954; Padberg and Rinaldi 1991; Applegate, Bixby, Chvatal and Cook 2006).
//!
//! The program holds a few edges per city. Costs are shifted by the prices of the 1-tree ascent, so
//! the first basis is already close to its bound. Every few rounds all edges are priced and those
//! of negative reduced cost enter. The evidence comes from the duals, rounded to integers:
//! `scale * bound` is the right-hand sides times their prices plus every negative reduced cost,
//! which counts because an edge is used at most once.
use super::{
    cuts::{self, Cut, Graph},
    neighbours::Near,
    Problem, NONE,
};
use crate::{
    mip::simplex::{Simplex, Sparse, Status},
    util::{Clock, Rng},
};
use std::{
    collections::{HashMap, HashSet},
    rc::Rc,
};

/// Integer prices of the cities and cuts, and the bound they prove.
#[derive(Clone, Debug, Default)]
pub struct Dual {
    pub bound: i64,
    pub scale: i64,
    pub pi: Vec<i64>,
    pub cuts: Vec<(Rc<Cut>, i64)>,
    /// Prices of the branches from the root on.
    pub own: Vec<i64>,
}

/// Row of a cut. One that has served as a branch keeps its relief column.
struct Row {
    cut: Rc<Cut>,
    idle: u32,
    branch: bool,
    side: Side,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Side {
    /// A plain cut.
    Free,
    /// A tour crosses the border of the set twice, or at least four times.
    Two,
    Four,
}

impl Row {
    fn new(cut: Rc<Cut>, branch: bool) -> Self {
        Self { cut, idle: 0, branch, side: Side::Free }
    }

    fn range(&self) -> (f64, f64) {
        match self.side {
            Side::Free => (self.cut.rhs as f64, f64::INFINITY),
            Side::Two => (2.0, 2.0),
            Side::Four => (4.0, f64::INFINITY),
        }
    }
}

type Edge = (u32, u32);
/// One set and the side taken.
pub type Branch = (Rc<Cut>, Side);

fn key(a: u32, b: u32) -> Edge {
    (a.min(b), a.max(b))
}

pub struct Program<'a> {
    p: &'a Problem,
    lp: Simplex,
    /// Edge of every column, `(NONE, NONE)` for a place that is still free.
    edges: Vec<Edge>,
    column: HashMap<Edge, usize>,
    /// Columns at every city.
    at: Vec<Vec<u32>>,
    /// Costs in the program are `d(a, b) - shift[a] - shift[b]`.
    shift: Vec<f64>,
    rows: Vec<Row>,
    scale: i64,
    /// Cost of a star edge and of relief.
    penalty: f64,
    pub upper: i64,
    pub tour: Vec<u32>,
    pos: Vec<u32>,
    keep: HashSet<Edge>,
    pricing: f64,
    priced: bool,
    pub rounds: usize,
    rng: Rng,
    mark: Vec<u32>,
    stamp: u32,
}

const EMPTY: Edge = (NONE, NONE);
/// Takes up what branches forbid, at a high cost. Together with the star edges `(c, NONE)`, which
/// leave every set around `c`, it keeps all programs of a tree feasible.
const RELIEF: Edge = (NONE, 0);

impl<'a> Program<'a> {
    /// `pi` with `scale` are the prices of an ascent, `tour` is the best one known.
    pub fn new(p: &'a Problem, near: &Near, pi: &[i64], scale: i64, tour: &[u32]) -> Self {
        let n = p.n;
        let upper = p.length(tour);
        let average = (upper / n as i64).abs().max(1);
        let mut s = Self {
            p,
            lp: Simplex::new(Sparse { start: vec![0], ..Sparse::default() }, &[], &[], &[], &[], &[]),
            edges: Vec::new(),
            column: HashMap::new(),
            at: vec![Vec::new(); n],
            shift: pi.iter().map(|&v| -v as f64 / scale as f64).collect(),
            rows: Vec::new(),
            scale: (10_000_000 / average).clamp(1, 100_000),
            penalty: 0.0,
            upper,
            tour: tour.to_vec(),
            pos: vec![0; n],
            keep: HashSet::new(),
            pricing: 0.0,
            priced: false,
            rounds: 0,
            rng: Rng::new(n as u64),
            mark: vec![0; n],
            stamp: 0,
        };
        s.adopt();
        for (a, l) in p.fixed.iter().enumerate() {
            s.keep.extend(l.iter().filter(|&&b| b != NONE).map(|&b| key(a as u32, b)));
        }
        let mut edges: Vec<Edge> = s.keep.iter().copied().collect();
        for c in 0..n as u32 {
            let mut row: Vec<(i64, u32)> = near.row(c).map(|(o, d)| (d * scale + pi[c as usize] + pi[o as usize], o)).collect();
            row.sort_unstable();
            edges.extend(row.iter().take(5).map(|&(_, o)| key(c, o)));
        }
        edges.sort_unstable();
        edges.dedup();
        s.edges = vec![EMPTY; edges.len() + 4 * n + 100];
        for (j, e) in edges.into_iter().enumerate() {
            s.place(j, e);
        }
        s.rebuild(None);
        s
    }

    fn adopt(&mut self) {
        let n = self.p.n;
        for i in 0..n {
            self.pos[self.tour[i] as usize] = i as u32;
            self.keep.insert(key(self.tour[i], self.tour[(i + 1) % n]));
        }
    }

    /// Columns that keep every branch feasible.
    pub fn open(&mut self, penalty: f64) {
        self.penalty = penalty;
        let new: Vec<Edge> = (0..self.p.n as u32).map(|c| (c, NONE)).chain([RELIEF]).filter(|e| !self.column.contains_key(e)).collect();
        self.add(&new);
    }

    /// Weight on the columns that no tour has.
    fn false_weight(&self) -> f64 {
        self.edges.iter().enumerate().filter(|(_, e)| (e.0 == NONE) != (e.1 == NONE)).map(|(j, _)| self.lp.value(j)).sum()
    }

    fn place(&mut self, j: usize, e: Edge) {
        self.edges[j] = e;
        self.column.insert(e, j);
        for c in [e.0, e.1] {
            if c != NONE && e != RELIEF {
                self.at[c as usize].push(j as u32);
            }
        }
    }

    /// Coefficients count how many sets of the cut an edge leaves.
    fn row(&mut self, cut: &Cut, branch: bool) -> Vec<(usize, f64)> {
        let mut out: Vec<(usize, f64)> = Vec::new();
        for set in &cut.sets {
            self.stamp += 1;
            set.iter().for_each(|&c| self.mark[c as usize] = self.stamp);
            for &c in set {
                for &j in &self.at[c as usize] {
                    let (a, b) = self.edges[j as usize];
                    let other = a ^ b ^ c;
                    if other == NONE || self.mark[other as usize] != self.stamp {
                        out.push((j as usize, 1.0));
                    }
                }
            }
        }
        if let (true, Some(&j)) = (branch, self.column.get(&RELIEF)) {
            out.push((j, -1.0));
        }
        out.sort_unstable_by_key(|e| e.0);
        out.dedup_by(|b, a| a.0 == b.0 && (a.1 += b.1, true).1);
        out
    }

    /// The simplex takes no new columns. A new program has them at places that were free, so that
    /// the old basis still fits.
    fn rebuild(&mut self, basis: Option<&crate::mip::simplex::Basis>) {
        let n = self.p.n;
        let mut rows: Vec<Vec<(usize, f64)>> = self.at.iter().map(|l| l.iter().map(|&j| (j as usize, 1.0)).collect()).collect();
        let own = std::mem::take(&mut self.rows);
        rows.extend(own.iter().map(|r| self.row(&r.cut, r.branch)));
        self.rows = own;
        let m = self.edges.len();
        let (mut cost, mut lo, mut hi) = (vec![0.0; m], vec![0.0; m], vec![0.0; m]);
        for (j, &(a, b)) in self.edges.iter().enumerate().filter(|e| *e.1 != EMPTY) {
            if a == NONE || b == NONE {
                (cost[j], hi[j]) = (self.penalty - if a == NONE { 0.0 } else { self.shift[a as usize] }, f64::INFINITY);
                continue;
            }
            cost[j] = self.p.d(a, b) as f64 - self.shift[a as usize] - self.shift[b as usize];
            (lo[j], hi[j]) = (f64::from(u8::from(self.p.is_fixed(a, b))), 1.0);
        }
        let (low, high): (Vec<f64>, Vec<f64>) = (0..n).map(|_| (2.0, 2.0)).chain(self.rows.iter().map(Row::range)).unzip();
        self.lp = Simplex::new(Sparse::from_lists(rows.iter()), &cost, &lo, &hi, &low, &high);
        if let Some(b) = basis {
            self.lp.set_basis(b);
        }
    }

    /// Adds columns, in the place of those with a large reduced cost once no free place is left.
    fn add(&mut self, new: &[Edge]) {
        let mut free: Vec<usize> = (0..self.edges.len()).rev().filter(|&j| self.edges[j] == EMPTY).collect();
        if free.len() < new.len() {
            let mut rest: Vec<(f64, usize)> = (0..self.edges.len())
                .filter(|&j| self.edges[j].0 != NONE && self.edges[j].1 != NONE && !self.lp.is_basic(j) && self.lp.value(j) == 0.0 && !self.keep.contains(&self.edges[j]))
                .map(|j| (self.lp.reduced_cost(j), j))
                .collect();
            rest.sort_by(|a, b| b.0.total_cmp(&a.0));
            rest.truncate((rest.len() / 2).max(new.len()));
            for (_, j) in rest {
                let e = std::mem::replace(&mut self.edges[j], EMPTY);
                self.column.remove(&e);
                for c in [e.0, e.1] {
                    self.at[c as usize].retain(|&k| k as usize != j);
                }
                free.push(j);
            }
        }
        for (&e, j) in new.iter().zip(free) {
            self.place(j, e);
        }
        let basis = self.lp.basis();
        self.rebuild(Some(&basis));
    }

    /// Exact bound of the present duals over the complete graph, and the edges outside the
    /// program that have a negative reduced cost, the worst first.
    fn price(&self, path: &[Branch]) -> (Dual, Vec<Edge>) {
        let (p, n, scale) = (self.p, self.p.n, self.scale);
        let y = self.lp.prices();
        let whole = |v: f64| (v * scale as f64).round() as i64;
        let pi: Vec<i64> = (0..n).map(|c| whole(y[c] + self.shift[c])).collect();
        let mut total: i64 = 2 * pi.iter().sum::<i64>();
        let mut reach = pi.clone();
        let mut member: Vec<Vec<u32>> = vec![Vec::new(); n];
        let mut worth = Vec::new();
        let mut used = Vec::new();
        let mut own = vec![0; path.len()];
        for (k, row) in self.rows.iter().enumerate() {
            let price = whole(y[n + k]);
            if price == 0 || price < 0 && row.side != Side::Two {
                continue;
            }
            total += price * row.range().0 as i64;
            for set in &row.cut.sets {
                for &c in set {
                    reach[c as usize] += price.max(0);
                    member[c as usize].push(worth.len() as u32);
                }
                worth.push(price);
            }
            if row.side == Side::Free {
                used.push((row.cut.clone(), price));
            } else if let Some(i) = path.iter().position(|b| b.0 == row.cut) {
                own[i] = price;
            }
        }
        let mut new = Vec::new();
        for a in 0..n as u32 {
            for b in a + 1..n as u32 {
                let least = scale * p.d(a, b) - reach[a as usize] - reach[b as usize];
                let fixed = p.is_fixed(a, b);
                if least >= 0 && !fixed {
                    continue;
                }
                let (l, r) = (&member[a as usize], &member[b as usize]);
                let (mut i, mut j, mut cost) = (0, 0, least);
                while i < l.len() || j < r.len() {
                    let (s, t) = (l.get(i).copied().unwrap_or(NONE), r.get(j).copied().unwrap_or(NONE));
                    let price = worth[s.min(t) as usize];
                    if (s == t) == (price > 0) {
                        cost += if price > 0 { 2 * price } else { -price };
                    }
                    (i, j) = (i + usize::from(s <= t), j + usize::from(t <= s));
                }
                if cost < 0 || fixed {
                    total += cost;
                    if (cost as f64) < -1e-6 * scale as f64 - 3.0 && !self.column.contains_key(&(a, b)) {
                        new.push((cost, (a, b)));
                    }
                }
            }
        }
        new.sort_unstable();
        let bound = total.div_euclid(scale) + i64::from(total.rem_euclid(scale) > 0);
        // A city in need of edges could take all places.
        let mut taken = vec![0u8; n];
        new.retain(|&(_, (a, b))| {
            let few = taken[a as usize].min(taken[b as usize]) < 3;
            taken[a as usize] = taken[a as usize].saturating_add(1);
            taken[b as usize] = taken[b as usize].saturating_add(1);
            few
        });
        (Dual { bound, scale, pi, cuts: used, own }, new.into_iter().map(|e| e.1).collect())
    }

    /// Sets the rows of a path of branches and frees all others.
    pub fn enter(&mut self, path: &[Branch]) {
        let missing: Vec<Rc<Cut>> = path.iter().filter(|b| !self.rows.iter().any(|r| r.branch && r.cut == b.0)).map(|b| b.0.clone()).collect();
        self.append(missing.into_iter().map(|c| Row::new(c, true)).collect());
        let first = self.edges.len() + self.p.n;
        for (k, row) in self.rows.iter_mut().enumerate().filter(|r| r.1.branch) {
            row.side = path.iter().find(|b| b.0 == row.cut).map_or(Side::Free, |b| b.1);
            let (lo, hi) = row.range();
            self.lp.set_bounds(first + k, lo, hi);
        }
    }

    fn append(&mut self, new: Vec<Row>) {
        if new.is_empty() {
            return;
        }
        let rows: Vec<_> = new.iter().map(|r| (self.row(&r.cut, r.branch), r.range().0, r.range().1)).collect();
        self.rows.extend(new);
        self.lp.append(&rows);
    }

    /// Rows that stay slack go.
    fn clean(&mut self) {
        let (n, first) = (self.p.n, self.edges.len() + self.p.n);
        let mut stays = vec![true; n];
        for (k, row) in self.rows.iter_mut().enumerate() {
            let slack = self.lp.value(first + k) - row.range().0;
            row.idle = if slack > 1e-3 && self.lp.is_basic(first + k) && row.side == Side::Free { row.idle + 1 } else { 0 };
            stays.push(row.idle < 3);
        }
        if stays.iter().filter(|s| !**s).count() * 20 > self.rows.len() {
            let mut kept = self.lp.retain_rows(&stays).into_iter().skip(n);
            self.rows.retain(|_| kept.next().unwrap_or(true));
        }
    }

    /// Handles in use with a tooth moved in or out.
    fn shifted(&self) -> Vec<Vec<u32>> {
        let mut out = Vec::new();
        for row in self.rows.iter().filter(|r| r.cut.sets.len() > 1 && r.idle == 0) {
            let handle = &row.cut.sets[0];
            for tooth in &row.cut.sets[1..] {
                let mut wide = handle.clone();
                wide.extend(tooth.iter().filter(|c| handle.binary_search(c).is_err()));
                wide.sort_unstable();
                out.push(wide);
                out.push(handle.iter().copied().filter(|c| !tooth.contains(c)).collect());
            }
        }
        out.sort();
        out.dedup();
        out
    }

    fn support(&self) -> Graph {
        let value = |(j, e): (usize, &Edge)| (e.0, e.1, if e.0 == NONE || e.1 == NONE { 0.0 } else { self.lp.value(j) });
        let x: Vec<(u32, u32, f64)> = self.edges.iter().enumerate().map(value).filter(|e| e.2 > 1e-7).collect();
        Graph::new(self.p.n, &x)
    }

    /// Cutting planes until `upper` is proven, no cut is found, progress ends or time is over.
    /// Raises `best` and returns the last value of the program.
    pub fn tighten(&mut self, path: &[Branch], patience: usize, best: &mut Dual, clock: &Clock) -> f64 {
        let n = self.p.n;
        let constant = 2.0 * self.shift.iter().sum::<f64>();
        let (mut since, mut wait) = (0, 10);
        let effort = if path.is_empty() { 300 } else { 30 };
        // The root closes with prices over all edges, for nothing else gives it a bound.
        let late = if path.is_empty() { 0.15 * clock.left() } else { 0.0 };
        let mut history: Vec<f64> = Vec::new();
        loop {
            let status = self.lp.solve(clock, usize::MAX);
            let value = self.lp.objective() + constant;
            self.rounds += 1;
            since += 1;
            history.push(value);
            let goal = self.upper as f64 - 1.0;
            let ending = status != Status::Optimal || clock.left() < 2.0 * self.pricing;
            let k = history.len();
            let stuck = k > patience.min(k) && value - history[k - 1 - patience] < 0.03 * (goal - value).max(0.0);
            let mut added: Vec<(f64, Cut)> = Vec::new();
            let mut due = since >= wait;
            if !ending && !stuck && value < goal + 1e-6 && clock.left() > late {
                let g = self.support();
                added = cuts::subtours(&g, &self.tour, &self.pos, clock);
                added.truncate(n / 4 + 50);
                // Combs on too few columns would be lost effort.
                due |= !self.priced && added.is_empty();
                if added.len() < 40 && !due {
                    let mut handles: Vec<Vec<u32>> = self.rows.iter().filter(|r| r.cut.sets.len() > 1).map(|r| r.cut.sets[0].clone()).collect();
                    handles.sort();
                    handles.dedup();
                    let mut more = cuts::combs(self.p, &g, &self.tour, &self.pos, &handles, effort, clock);
                    // Other tours and handles, where the best tour offers little.
                    for noise in [0.0, 0.3, 0.6] {
                        if !path.is_empty() || more.len() >= n / 40 + 5 || clock.over() {
                            break;
                        }
                        if noise == 0.0 {
                            handles = self.shifted();
                        }
                        let tour = cuts::follow(&g, &self.tour, noise, &mut self.rng);
                        let mut pos = vec![0; n];
                        tour.iter().enumerate().for_each(|(i, &c)| pos[c as usize] = i as u32);
                        let known: HashSet<Cut> = more.iter().map(|c| c.1.clone()).collect();
                        more.extend(cuts::combs(self.p, &g, &tour, &pos, &handles, effort, clock).into_iter().filter(|c| !known.contains(&c.1)));
                    }
                    more.truncate(n / 8 + 50);
                    added.extend(more);
                }
            }
            if added.is_empty() || due {
                since = 0;
                let start = clock.elapsed();
                let (dual, new) = self.price(path);
                self.pricing = clock.elapsed() - start;
                self.priced = true;
                wait = if new.len() > 50 { 3 } else { 10 };
                if dual.bound > best.bound || best.pi.is_empty() {
                    *best = dual;
                }
                if best.bound >= self.upper || ending {
                    return value;
                }
                if !new.is_empty() {
                    self.add(&new[..new.len().min(2 * n + 100)]);
                    history.clear();
                    continue;
                }
                if added.is_empty() {
                    if !stuck && self.false_weight() > 1e-6 && self.penalty < 1e9 {
                        let penalty = 4.0 * self.penalty;
                        self.open(penalty);
                        history.clear();
                        continue;
                    }
                    return value;
                }
            }
            self.clean();
            self.append(added.into_iter().map(|(_, c)| Row::new(Rc::new(c), false)).collect());
        }
    }

    /// A shorter tour if the last point is one.
    pub fn round(&mut self) -> bool {
        let n = self.p.n;
        if self.false_weight() > 1e-6 {
            return false;
        }
        let g = self.support();
        let mut tour = vec![0u32];
        let mut last = NONE;
        while tour.len() <= n {
            let c = tour[tour.len() - 1];
            let mut next = g.at(c).iter().filter(|e| e.1 > 1.0 - 1e-6 && e.0 != last);
            let Some(&(o, _)) = next.next() else { return false };
            if o == 0 {
                break;
            }
            last = c;
            tour.push(o);
        }
        if tour.len() != n || self.p.length(&tour) >= self.upper {
            return false;
        }
        (self.upper, self.tour) = (self.p.length(&tour), tour);
        self.adopt();
        true
    }

    /// Adds rows of possible branches, which cut nothing off, and prices both sides of each by
    /// strong branching. Returns the best one with the gains of its sides.
    pub fn choose(&mut self, limit: usize, value: f64, clock: &Clock) -> Option<(Rc<Cut>, [f64; 2])> {
        let g = self.support();
        let sets = cuts::branches(&g, &self.tour, &self.pos, limit);
        let old = |s: &Self, set: &Vec<u32>| s.rows.iter().position(|r| r.branch && r.cut.sets[0] == *set);
        let mut new = Vec::new();
        for set in &sets {
            if old(self, set).is_none() {
                new.push(Row::new(Rc::new(Cut { sets: vec![set.clone()], rhs: 2 }), true));
            }
        }
        self.append(new);
        if self.lp.solve(clock, usize::MAX) != Status::Optimal {
            return None;
        }
        let constant = 2.0 * self.shift.iter().sum::<f64>();
        let goal = self.upper as f64 - 1.0 - value;
        // All with few pivots, then the most promising ones with more.
        let mut ranked: Vec<(f64, usize, [f64; 2])> =
            sets.iter().filter_map(|s| old(self, s)).filter(|&k| self.rows[k].side == Side::Free).map(|k| (0.0, k, [0.0; 2])).collect();
        for (count, pivots) in [(usize::MAX, 10), (5, 50)] {
            ranked.truncate(count);
            let mut top = 0.0f64;
            for (score, k, gains) in &mut ranked {
                let j = self.edges.len() + self.p.n + *k;
                let mut gain = |lo, hi| (self.lp.probe(clock, j, lo, hi, pivots).1 + constant - value).clamp(0.0, goal.max(1e-3));
                let first = gain(2.0, 2.0);
                // The other side cannot make up for a poor first one.
                if first.max(1e-4) * goal.max(1e-3) <= top && count < usize::MAX {
                    *score = 0.0;
                    continue;
                }
                *gains = [first, gain(4.0, f64::INFINITY)];
                *score = gains[0].max(1e-4) * gains[1].max(1e-4);
                top = top.max(*score);
                if clock.over() {
                    break;
                }
            }
            ranked.sort_by(|a, b| b.0.total_cmp(&a.0));
        }
        ranked.first().map(|b| (self.rows[b.1].cut.clone(), b.2))
    }
}
