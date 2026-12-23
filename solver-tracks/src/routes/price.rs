//! Cheapest routes under reduced costs with a position that only grows along a route.
//!
//! The position is the time where there are windows, otherwise the load. Labels are processed in
//! cells of the position that no step stays inside, so a label meets every one that can dominate it.
//! Routes come from the ng-route relaxation (Baldacci, Mingozzi, Roberti 2011) and never turn
//! straight back. Every label carries a lower bound of its way home, taken from the same relaxation
//! without memory and load, which also prices walks alone. A run that ends early is still a proof:
//! no route costs less than the labels that are left with their way home. The checker repeats a run
//! with the same rules.
use super::ng::{Memory, SEEN};
use crate::util::Clock;
use std::collections::HashMap;

pub const FAR: i64 = i64::MAX / 4;
const NOBODY: u32 = u32::MAX;

#[derive(Clone, Copy, Debug)]
pub struct Arc {
    pub to: u32,
    /// Growth of the position. From the depot, the position itself.
    pub step: i32,
    pub cost: i64,
}

/// What one kind of vehicle may do. Customers are `1..=n`, 0 is its depot.
pub struct Graph {
    pub vehicles: i64,
    pub fixed: i64,
    pub first: Vec<Arc>,
    pub arcs: Vec<Vec<Arc>>,
    /// Way back to the depot, where there is one.
    pub back: Vec<Option<Arc>>,
    pub early: Vec<i32>,
    pub late: Vec<i32>,
    pub end: i32,
    /// Second resource, zeros when the position is the load.
    pub load: Vec<i32>,
    pub capacity: i32,
    /// Steps between all customers, only with requests.
    pub dense: Vec<i32>,
    /// Size of a cell of the position. Shorter steps have been stretched to it, see `stretch`.
    pub width: i32,
}

/// Integer prices.
#[derive(Clone)]
pub struct Whole {
    pub pi: Vec<i64>,
    /// Price of a vehicle by kind, at least zero.
    pub fleet: Vec<i64>,
    /// By cut: a crossing of a customer set, or a pair out of three customers.
    pub cut: Vec<i64>,
    /// What an arc earns from the sets it crosses, empty without any.
    pub fine: Vec<i64>,
    /// Triples of every customer by bit, and the price of every bit.
    pub member: Vec<u64>,
    pub triple: Vec<i64>,
}

#[derive(Clone, Copy)]
struct Label {
    cost: i64,
    bits: u64,
    pos: i32,
    load: i32,
    from: u32,
    open: u32,
    node: u16,
    memory: u16,
    /// The previous customer when the memory cannot hold it, otherwise zero.
    last: u16,
}

pub struct Found {
    /// The least reduced cost of any route, at most zero.
    pub least: i64,
    pub routes: Vec<(i64, Vec<u32>)>,
    pub labels: usize,
    pub work: usize,
    /// Whether every label was looked at. `least` holds for a full run in any case.
    pub complete: bool,
}

/// How much a run proves.
#[derive(Clone, Copy, PartialEq)]
pub enum Mode {
    /// Every label that costs more than an earlier one at the same customer is dropped. Finds routes, proves nothing.
    Quick,
    /// Ways home from the depot, without memory and load.
    Walks,
    Full,
}

/// Sets of requests on board, by number. Number 0 is the empty set.
#[derive(Default)]
struct Boards {
    number: HashMap<Vec<u16>, u32>,
    sets: Vec<Vec<u16>>,
}

impl Boards {
    fn clear(&mut self) {
        self.number.clear();
        self.sets.clear();
        self.intern(Vec::new());
    }
    fn intern(&mut self, set: Vec<u16>) -> u32 {
        if let Some(&k) = self.number.get(&set) {
            return k;
        }
        self.sets.push(set.clone());
        self.number.insert(set, self.sets.len() as u32 - 1);
        self.sets.len() as u32 - 1
    }
}

pub struct Pricer<'a> {
    n: usize,
    graphs: &'a [Graph],
    pub memory: Memory,
    /// Customers `2r - 1` and `2r` are pickup and delivery of a request.
    pairs: bool,
    /// Whether the load of a vehicle counts. Fewer labels remain when it does not.
    pub loaded: bool,
    /// Least way home by cell and customer, the next customer there, and the best with another next one.
    home: Vec<(i64, i64, u32)>,
    boards: Boards,
}

/// Wider cells are tried when the ways home of a kind look at more arcs than this.
const USUAL_WORK: usize = 20_000_000;

impl<'a> Pricer<'a> {
    pub fn new(n: usize, graphs: &'a [Graph], near: Vec<Vec<u32>>, pairs: bool) -> Self {
        Self { n, graphs, memory: Memory::new(n, near), pairs, loaded: true, home: Vec::new(), boards: Boards::default() }
    }

    /// Smaller neighbourhoods make a larger class of routes with fewer labels.
    pub fn shrink(&mut self, size: usize) {
        let mut near = self.memory.order.clone();
        near.iter_mut().for_each(|l| l.truncate(size));
        self.memory = Memory::new(self.n, near);
    }

    /// Returns the number of arcs looked at, or nothing when the time is over.
    fn ways_home(&mut self, k: usize, red: &[Vec<i64>], back: &[i64], clock: &Clock) -> Option<usize> {
        let (g, w, width) = (&self.graphs[k], self.n + 1, self.graphs[k].width);
        let shift = width.trailing_zeros();
        let cells = g.cells();
        self.home.clear();
        self.home.resize(cells * w, (FAR, FAR, 0));
        let mut work = 0;
        for c in (0..cells).rev() {
            if c % 16 == 0 && clock.over() {
                return None;
            }
            let low = c as i32 * width;
            for j in 1..w {
                if c + 1 < cells && low + width <= g.early[j] {
                    self.home[c * w + j] = self.home[(c + 1) * w + j];
                    continue;
                }
                let at = low.max(g.early[j]);
                if at > g.late[j] {
                    continue;
                }
                let (mut best, mut second, mut first) = (FAR, FAR, 0);
                if g.back[j].is_some_and(|b| at + b.step <= g.end) {
                    best = back[j];
                }
                work += g.arcs[j].len();
                for (a, &r) in g.arcs[j].iter().zip(&red[j]) {
                    let to = a.to as usize;
                    let then = (at + a.step).max(g.early[to]);
                    if then > g.late[to] {
                        continue;
                    }
                    let next = self.home[(then >> shift) as usize * w + to];
                    let cost = r + if next.2 as usize == j { next.1 } else { next.0 };
                    if cost < best {
                        (second, best, first) = (best, cost, a.to);
                    } else if cost < second {
                        second = cost;
                    }
                }
                self.home[c * w + j] = (best, second, first);
            }
        }
        Some(work)
    }

    /// The walk behind the way home of `j` from position `at` on.
    fn walk(&self, k: usize, mut j: usize, mut at: i32, red: &[Vec<i64>], back: &[i64]) -> Vec<u32> {
        let (g, w, width) = (&self.graphs[k], self.n + 1, self.graphs[k].width);
        let shift = width.trailing_zeros();
        let (mut route, mut before) = (vec![j as u32], 0);
        loop {
            let cell = (at >> shift) as usize;
            let known = self.home[cell * w + j];
            let cost = if before != 0 && known.2 as usize == before { known.1 } else { known.0 };
            at = (cell as i32 * width).max(g.early[j]);
            if g.back[j].is_some_and(|b| at + b.step <= g.end) && back[j] == cost {
                return route;
            }
            let next = g.arcs[j].iter().zip(&red[j]).find_map(|(a, &r)| {
                let to = a.to as usize;
                let then = (at + a.step).max(g.early[to]);
                if to == before || then > g.late[to] {
                    return None;
                }
                let next = self.home[(then >> shift) as usize * w + to];
                (cost == r + if next.2 as usize == j { next.1 } else { next.0 }).then_some((to, then))
            });
            let Some((to, then)) = next else { return Vec::new() };
            route.push(to as u32);
            (before, j, at) = (j, to, then);
        }
    }

    /// All prices are for costs times `scale`. `None` when there was no time for a proof.
    #[allow(clippy::too_many_arguments)]
    pub fn run(&mut self, k: usize, at: &Whole, scale: i64, mode: Mode, most: usize, limit: usize, clock: &Clock) -> Option<Found> {
        let quick = mode == Mode::Quick;
        // Quick runs look for real routes.
        let loaded = self.loaded || quick;
        let (g, w, width) = (&self.graphs[k], self.n + 1, self.graphs[k].width);
        let shift = width.trailing_zeros();
        let fine = |a: usize, b: usize| if at.fine.is_empty() { 0 } else { at.fine[a * w + b] };
        let red: Vec<Vec<i64>> = g.arcs.iter().enumerate()
            .map(|(i, l)| l.iter().map(|a| scale * a.cost - fine(i, a.to as usize) - at.pi[a.to as usize]).collect()).collect();
        let back: Vec<i64> = g.back.iter().enumerate().map(|(i, b)| b.map_or(FAR, |b| scale * b.cost - fine(i, 0))).collect();
        let mut work = self.ways_home(k, &red, &back, clock)?;
        let base = scale * g.fixed + at.fleet[k];
        if mode == Mode::Walks {
            let mut starts: Vec<(i64, usize, i32)> = g.first.iter().filter(|a| !self.pairs || a.to % 2 == 1).map(|a| {
                let to = a.to as usize;
                let home = self.home[(a.step >> shift) as usize * w + to].0;
                (base + scale * a.cost - fine(0, to) - at.pi[to] + home, to, a.step)
            }).filter(|s| s.0 < 0).collect();
            starts.sort_unstable();
            let least = starts.first().map_or(0, |s| s.0);
            let walks = starts.into_iter().map(|(cost, j, at)| (cost, self.walk(k, j, at, &red, &back)));
            return Some(Found { least, routes: spread(walks, w, most), labels: 0, work, complete: true });
        }
        let cells = g.cells();
        let mut waiting: Vec<Vec<Label>> = vec![Vec::new(); cells];
        self.boards.clear();
        for a in &g.first {
            let to = a.to as usize;
            let mut open = 0;
            if self.pairs {
                if to % 2 == 0 {
                    continue;
                }
                open = self.boards.intern(vec![a.to as u16]);
            }
            let cost = base + scale * a.cost - fine(0, to) - at.pi[to];
            let label = Label { cost, bits: at.member[to], pos: a.step, load: if loaded { g.load[to] } else { 0 }, from: NOBODY, open, node: to as u16, memory: 0, last: 0 };
            waiting[(a.step >> shift) as usize].push(label);
        }
        let mut labels: Vec<Label> = Vec::new();
        let mut known: Vec<Vec<u32>> = vec![Vec::new(); w];
        let mut single: HashMap<(u16, u32), i64> = HashMap::new();
        let mut ends: Vec<(i64, u32)> = Vec::new();
        // The least cost of what has not been looked at.
        let mut rest: Option<i64> = None;
        for c in 0..cells {
            if waiting[c].is_empty() {
                continue;
            }
            if rest.is_none() && clock.over() {
                rest = Some(0);
            }
            let mut group = std::mem::take(&mut waiting[c]);
            group.sort_unstable_by_key(|l| (l.pos, l.cost, l.memory, l.last, l.from));
            for l in group {
                let j = l.node as usize;
                if let Some(least) = &mut rest {
                    if !quick {
                        *least = (*least).min(l.cost + self.home[c * w + j].0);
                    }
                    continue;
                }
                if quick {
                    let s = single.entry((l.node, l.open)).or_insert(FAR);
                    if *s <= l.cost {
                        continue;
                    }
                    *s = l.cost;
                } else {
                    let list = &mut known[j];
                    let hit = list.iter().position(|&e| {
                        let e = &labels[e as usize];
                        if e.cost > l.cost || e.open != l.open || e.load > l.load || e.memory & !l.memory != 0 || (e.last != 0 && e.last != l.last) {
                            return false;
                        }
                        let (mut more, mut cost) = (e.bits & !l.bits, e.cost);
                        while more != 0 && cost <= l.cost {
                            cost += at.triple[more.trailing_zeros() as usize];
                            more &= more - 1;
                        }
                        cost <= l.cost
                    });
                    work += hit.map_or(list.len(), |h| h + 1);
                    if let Some(h) = hit {
                        // Labels that dominate once tend to do so again.
                        list.swap(h, h / 2);
                        continue;
                    }
                }
                let id = labels.len() as u32;
                labels.push(l);
                known[j].push(id);
                if l.open == 0 && g.back[j].is_some_and(|b| l.pos + b.step <= g.end) && l.cost + back[j] < 0 {
                    ends.push((l.cost + back[j], id));
                }
                let row = |to| self.memory.row(j, to);
                work += g.arcs[j].len();
                for (a, &r) in g.arcs[j].iter().zip(&red[j]) {
                    let to = a.to as usize;
                    let pos = (l.pos + a.step).max(g.early[to]);
                    let load = if loaded { l.load + g.load[to] } else { 0 };
                    if pos > g.late[to] || load > g.capacity || l.last as usize == to {
                        continue;
                    }
                    let mut cost = l.cost + r;
                    let cell = (pos >> shift) as usize;
                    if cost + self.home[cell * w + to].0 >= 0 {
                        continue;
                    }
                    let mut memory = self.memory.pass(row(to), l.memory);
                    if memory & SEEN != 0 {
                        continue;
                    }
                    if l.last != 0 {
                        memory |= self.memory.bit(to, l.last as usize);
                    }
                    let last = if self.memory.bit(to, j) == 0 { j as u16 } else { 0 };
                    let twice = l.bits & at.member[to];
                    let mut m = twice;
                    while m != 0 {
                        cost += at.triple[m.trailing_zeros() as usize];
                        m &= m - 1;
                    }
                    if twice != 0 && cost + self.home[cell * w + to].0 >= 0 {
                        continue;
                    }
                    let mut open = l.open;
                    if self.pairs {
                        let pickup = (a.to - 1 | 1) as u16;
                        let set = &self.boards.sets[l.open as usize];
                        let place = set.binary_search(&pickup);
                        let mut set = match (to % 2 == 1, place) {
                            (true, Err(_)) | (false, Ok(_)) => set.clone(),
                            _ => continue,
                        };
                        match place {
                            Err(p) => set.insert(p, pickup),
                            Ok(p) => drop(set.remove(p)),
                        }
                        // Distances are rounded, so a detour may win up to one unit per stop.
                        let slack = w as i32;
                        let late = |&r: &u16| {
                            let d = r as usize + 1;
                            to != d && pos + g.dense[to * w + d] > g.late[d] + slack
                        };
                        if set.iter().any(late) {
                            continue;
                        }
                        open = self.boards.intern(set);
                    }
                    waiting[cell].push(Label { cost, bits: l.bits ^ at.member[to], pos, load, from: id, open, node: to as u16, memory, last });
                }
                if work + labels.len() > limit {
                    rest = Some(0);
                }
            }
        }
        ends.sort_unstable();
        let least = ends.first().map_or(0, |e| e.0).min(rest.unwrap_or(0));
        let routes = ends.into_iter().map(|(cost, mut id)| {
            let mut route = Vec::new();
            while id != NOBODY {
                route.push(u32::from(labels[id as usize].node));
                id = labels[id as usize].from;
            }
            route.reverse();
            (cost, route)
        });
        Some(Found { least, routes: spread(routes, w, most), labels: labels.len(), work, complete: rest.is_none() })
    }
}

/// Many routes around the same customers help less than some for everyone.
fn spread(routes: impl Iterator<Item = (i64, Vec<u32>)>, w: usize, most: usize) -> Vec<(i64, Vec<u32>)> {
    let (mut used, mut chosen) = (vec![0u8; w], Vec::new());
    for (cost, route) in routes {
        if chosen.len() >= most {
            break;
        }
        if route.is_empty() || chosen.len() > 10 && route.iter().filter(|&&c| used[c as usize] >= 6).count() * 2 > route.len() {
            continue;
        }
        route.iter().for_each(|&c| used[c as usize] = used[c as usize].saturating_add(1));
        chosen.push((cost, route));
    }
    chosen
}

impl Graph {
    /// `first`, `step` and `back` return growth of the position and cost, or nothing for a forbidden arc.
    #[allow(clippy::too_many_arguments)]
    pub fn new(
        vehicles: usize, fixed: i64, (early, late): (Vec<i32>, Vec<i32>), end: i32, load: Vec<i32>, capacity: i32,
        first: impl Fn(usize) -> Option<(i64, i64)>, step: impl Fn(usize, usize) -> Option<(i64, i64)>, back: impl Fn(usize) -> Option<(i64, i64)>,
    ) -> Self {
        let n = early.len() - 1;
        let arc = |to: usize, (step, cost): (i64, i64)| Arc { to: to as u32, step: step.clamp(0, 1 << 29) as i32, cost };
        let start: Vec<Arc> = (1..=n).filter_map(|k| {
            let (at, cost) = first(k)?;
            let at = at.max(i64::from(early[k]));
            (at <= i64::from(late[k]) && load[k] <= capacity).then(|| arc(k, (at, cost)))
        }).collect();
        let mut arcs = vec![Vec::new()];
        arcs.extend((1..=n).map(|i| (1..=n).filter(|&k| k != i && load[i].saturating_add(load[k]) <= capacity).filter_map(|k| {
            let s = step(i, k)?;
            (i64::from(early[i]) + s.0 <= i64::from(late[k])).then(|| arc(k, s))
        }).collect()));
        let home = (0..=n).map(|i| if i == 0 { None } else { back(i).map(|b| arc(0, b)) }).collect();
        let mut g = Self { vehicles: vehicles as i64, fixed, first: start, arcs, back: home, early, late, end, load, capacity, dense: Vec::new(), width: 0 };
        g.stretch();
        g
    }

    pub fn cells(&self) -> usize {
        (self.late.iter().copied().max().unwrap_or(0) / self.width) as usize + 1
    }

    /// Whether a vehicle can drive this route, up to the stretch of the limits.
    pub fn allows(&self, route: &[u32], pairs: bool) -> bool {
        let find = |list: &[Arc], c: u32| list.iter().find(|a| a.to == c).copied();
        let mut seen = std::collections::HashSet::new();
        let Some(mut at) = find(&self.first, route[0]).map(|a| a.step) else { return false };
        let mut load = 0;
        for (i, &c) in route.iter().enumerate() {
            if i > 0 {
                let Some(a) = find(&self.arcs[route[i - 1] as usize], c) else { return false };
                at = (at + a.step).max(self.early[c as usize]);
            }
            load += self.load[c as usize];
            // A delivery follows its pickup.
            if at > self.late[c as usize] || load > self.capacity || !seen.insert(c) || pairs && c % 2 == 0 && !seen.contains(&(c - 1)) {
                return false;
            }
        }
        let last = route[route.len() - 1] as usize;
        (!pairs || route.iter().all(|&c| c % 2 == 0 || seen.contains(&(c + 1)))) && self.back[last].is_some_and(|b| at + b.step <= self.end)
    }

    /// Arcs that the ways home look at, at most.
    pub fn work(&self) -> usize {
        self.arcs.iter().enumerate().map(|(j, l)| ((self.late[j] - self.early[j]).max(0) / self.width + 2) as usize * l.len()).sum()
    }

    /// Chooses the width of a cell. A step must leave its cell, so shorter ones are stretched to the width.
    /// A route leaves every customer once and gains no more than what they lack together, and all
    /// limits move by that much. The checker does the same.
    fn stretch(&mut self) {
        let top = self.late.iter().copied().max().unwrap_or(0);
        let least: Vec<i64> = self.arcs.iter().filter_map(|l| l.iter().map(|a| i64::from(a.step)).min()).collect();
        let lack = |w: i32| least.iter().map(|&s| (i64::from(w) - s).max(0)).sum::<i64>();
        for (cells, loss) in [(256, i32::MAX), (256, 1000), (256, 200), (128, 50), (64, 20)] {
            // A power of two, for a shift in place of a division.
            let mut w = 1 << (top / cells).max(1).ilog2();
            while w > 1 && lack(w) > i64::from(top / loss) {
                w /= 2;
            }
            self.width = w;
            if self.work() <= USUAL_WORK {
                break;
            }
        }
        let slack = lack(self.width).min(1 << 29) as i32;
        self.late.iter_mut().for_each(|l| *l += slack);
        self.end += slack;
        self.arcs.iter_mut().flatten().for_each(|a| a.step = a.step.max(self.width));
    }
}
