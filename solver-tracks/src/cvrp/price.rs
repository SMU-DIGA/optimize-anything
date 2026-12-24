//! Cheapest routes under reduced costs over the ng-route relaxation (Baldacci,
//! Mingozzi, Roberti 2011). A path may return to a customer once it has passed one
//! whose neighbourhood does not hold that customer.
//!
//! Labels grow to half the capacity and are joined there, which is enough because
//! distances are symmetric. `low[j][S]` is the least cost of a path to `j` that
//! remembers a subset of `S`, so dominance and joins take one look each.
use super::Problem;
use crate::util::Clock;

pub(super) const FAR: i64 = i64::MAX / 4;
/// Marks a memory that already holds the next customer.
pub(super) const SEEN: u16 = 1 << 15;
pub(super) const NOBODY: u32 = u32::MAX;
const LINKS: usize = 30;

struct Label {
    cost: i64,
    from: u32,
    node: u16,
    memory: u16,
}

/// Neighbourhoods and what is left of a memory after a step.
pub struct Memory {
    n: usize,
    pub(super) size: usize,
    half: usize,
    pub near: Vec<Vec<u32>>,
    /// By next customer, last customer and half of the memory.
    step: Vec<u16>,
}

impl Memory {
    pub fn new(p: &Problem, size: usize) -> Self {
        let n = p.n;
        let mut near = p.nearest(size);
        near.iter_mut().for_each(|l| l.sort_unstable());
        let size = near.iter().map(Vec::len).max().unwrap_or(0);
        let half = size.div_ceil(2);
        let width = 2 << half;
        let mut step = vec![0u16; (n + 1) * (n + 1) * width];
        for to in 1..=n {
            for at in 1..=n {
                let bit = |c: u32| {
                    if c as usize == to { SEEN } else { near[to].iter().position(|&x| x == c).map_or(0, |k| 1 << k) }
                };
                let own = bit(at as u32);
                let bits: Vec<u16> = near[at].iter().map(|&c| bit(c)).collect();
                let row = &mut step[((to * (n + 1)) + at) * width..][..width];
                for (part, bits) in [bits.get(..half.min(bits.len())).unwrap_or(&[]), bits.get(half..).unwrap_or(&[])].iter().enumerate() {
                    for m in 0..1usize << half {
                        let sum = bits.iter().enumerate().filter(|(k, _)| m >> k & 1 == 1).fold(0, |s, (_, b)| s | b);
                        row[(part << half) + m] = sum | if part == 0 { own } else { 0 };
                    }
                }
            }
        }
        Self { n, size, half, near, step }
    }

    #[inline]
    pub(super) fn row(&self, at: usize, to: usize) -> &[u16] {
        let width = 2 << self.half;
        &self.step[(to * (self.n + 1) + at) * width..][..width]
    }

    #[inline]
    pub(super) fn pass(&self, row: &[u16], memory: u16) -> u16 {
        let m = memory as usize;
        row[m & ((1 << self.half) - 1)] | row[(1 << self.half) + (m >> self.half)]
    }
}

pub struct Found {
    /// The least reduced cost of any route, at most zero.
    pub least: i64,
    /// Routes of negative reduced cost with that cost, cheapest first.
    pub routes: Vec<(i64, Vec<u32>)>,
    pub labels: usize,
}

/// Least reduced costs. `edge` is a symmetric matrix over the depot and the customers, `gain` the
/// price of a customer. Loads are in units of the greatest common divisor of the demands.
pub struct Pricer<'a> {
    pub p: &'a Problem,
    pub memory: Memory,
    pub(super) demand: Vec<usize>,
    pub(super) capacity: usize,
    pub(super) low: Vec<i64>,
    who: Vec<u32>,
    /// Steps that quick pricing tries, and its best partial route by load and customer.
    pub(super) links: Vec<Vec<u32>>,
    cell: Vec<(i64, u32, u16)>,
    /// By load and last customer, the least cost of a way home that keeps the rest of the capacity.
    pub(super) home: Vec<i64>,
}

impl<'a> Pricer<'a> {
    pub fn new(p: &'a Problem, size: usize) -> Self {
        let gcd = p.demand.iter().fold(0i64, |a, &b| {
            let (mut a, mut b) = (a, b);
            while b != 0 {
                (a, b) = (b, a % b);
            }
            a
        });
        let demand: Vec<usize> = p.demand.iter().map(|&q| (q / gcd.max(1)) as usize).collect();
        let capacity = (p.capacity / gcd.max(1)) as usize;
        let memory = Memory::new(p, size);
        let states = (p.n + 1) << memory.size;
        Self { p, demand, capacity, low: vec![FAR; states], who: vec![NOBODY; states], links: p.nearest(LINKS), cell: Vec::new(), home: Vec::new(), memory }
    }

    /// `home[q][j]`: least cost from `j` back to the depot with at most `capacity - q` more load, over
    /// all walks that turn straight back to a customer only from one without it as a neighbour, as
    /// ng-routes do. The checker uses the same bounds, so both look at the same routes.
    pub(super) fn ways_home(&mut self, edge: &[i64], gain: &[i64]) {
        let w = self.p.n + 1;
        let top = self.capacity;
        self.home.clear();
        self.home.resize((top + 1) * w, FAR);
        let mut close = vec![false; w * w];
        for (k, l) in self.memory.near.iter().enumerate() {
            l.iter().for_each(|&j| close[k * w + j as usize] = true);
        }
        // Best and second-best continuation with a different next customer, by remaining capacity.
        let mut best = vec![(FAR, 0u32, FAR); (top + 1) * w];
        for rest in 0..=top {
            for j in 1..w {
                let mut b = if rest > 0 { best[(rest - 1) * w + j] } else { (edge[j], 0u32, FAR) };
                let row = &edge[j * w..][..w];
                for k in 1..w {
                    let q = self.demand[k];
                    if q > rest || k == j {
                        continue;
                    }
                    let next = best[(rest - q) * w + k];
                    let tail = if next.1 as usize == j && close[k * w + j] { next.2 } else { next.0 };
                    let cost = row[k] - gain[k] + tail;
                    if cost < b.0 {
                        if b.1 as usize != k {
                            b.2 = b.0;
                        }
                        (b.0, b.1) = (cost, k as u32);
                    } else if cost < b.2 && b.1 as usize != k {
                        b.2 = cost;
                    }
                }
                best[rest * w + j] = b;
                self.home[(top - rest) * w + j] = b.0;
            }
        }
    }

    /// `quick` keeps one label per customer and load, which finds routes but proves nothing.
    /// `None` when time runs out.
    pub fn run(&mut self, edge: &[i64], gain: &[i64], quick: bool, most: usize, clock: &Clock) -> Option<Found> {
        let (n, w, top) = (self.p.n, self.p.n + 1, self.capacity);
        let size = self.memory.size;
        let full = (1u16 << size) - 1;
        let middle = top / 2;
        self.low.fill(FAR);
        self.who.fill(NOBODY);
        self.cell.clear();
        if quick {
            self.cell.resize((top + 1) * w, (FAR, NOBODY, 0));
        } else {
            self.ways_home(edge, gain);
        }
        let mut labels: Vec<Label> = Vec::new();
        let mut start = vec![0usize; top + 2];
        let mut single = vec![FAR; w];
        // Cost and both halves. The second one is `NOBODY` for a route that ends at its first half.
        let mut joins: Vec<(i64, u32, u32)> = Vec::new();
        let mut group: Vec<(i64, u32, u16)> = Vec::new();
        for load in 1..=top {
            start[load] = labels.len();
            if load % 16 == 0 && clock.over() {
                return None;
            }
            for j in 1..=n {
                let q = self.demand[j];
                if q > load || load - q > middle {
                    continue;
                }
                let before = load - q;
                group.clear();
                if before == 0 {
                    group.push((edge[j] - gain[j], NOBODY, 0));
                }
                let known = if quick || before == 0 { 0..0 } else { start[before]..start[before + 1] };
                if quick && self.cell[load * w + j].0 < FAR {
                    group.push(self.cell[load * w + j]);
                }
                let limit = if quick { 0 } else { -self.home[load * w + j] };
                let low = &self.low[j << size..][..1 << size];
                let row = &edge[j * w..][..w];
                for id in known {
                    let l = &labels[id];
                    let i = l.node as usize;
                    let cost = l.cost + row[i] - gain[j];
                    if cost >= limit {
                        continue;
                    }
                    let m = self.memory.pass(self.memory.row(i, j), l.memory);
                    if m & SEEN != 0 || low[m as usize] <= cost {
                        continue;
                    }
                    group.push((cost, id as u32, m));
                }
                group.sort_unstable();
                for &(cost, from, memory) in &group {
                    let low = &mut self.low[j << size..][..1 << size];
                    if low[memory as usize] <= cost || quick && single[j] <= cost {
                        continue;
                    }
                    single[j] = single[j].min(cost);
                    let id = labels.len() as u32;
                    labels.push(Label { cost, from, node: j as u16, memory });
                    let who = &mut self.who[j << size..][..1 << size];
                    let free = full & !memory;
                    let mut more = free;
                    loop {
                        let s = (memory | more) as usize;
                        if cost < low[s] {
                            (low[s], who[s]) = (cost, id);
                        }
                        if more == 0 {
                            break;
                        }
                        more = (more - 1) & free;
                    }
                    if quick && load <= middle {
                        for &k in &self.links[j] {
                            let k = k as usize;
                            let (next, cost) = (load + self.demand[k], cost + edge[j * w + k] - gain[k]);
                            if next <= top && cost < self.cell[next * w + k].0 {
                                let m = self.memory.pass(self.memory.row(j, k), memory);
                                if m & SEEN == 0 {
                                    self.cell[next * w + k] = (cost, id, m);
                                }
                            }
                        }
                    }
                    if cost + edge[j] < 0 {
                        joins.push((cost + edge[j], id, NOBODY));
                    }
                }
            }
            start[load + 1] = labels.len();
            let other = top - load;
            if other >= 1 && other <= middle && other <= load {
                for id in start[other]..start[other + 1] {
                    self.join(&labels, id, edge, quick, &mut joins);
                }
            }
        }
        joins.sort_unstable();
        let least = joins.first().map_or(0, |j| j.0);
        let mut used = vec![0u8; w];
        let mut routes = Vec::new();
        for &(cost, a, b) in &joins {
            if routes.len() >= most {
                break;
            }
            let mut route = Vec::new();
            for (half, turn) in [(a, true), (b, false)] {
                let from = route.len();
                let mut id = half;
                while id != NOBODY {
                    route.push(u32::from(labels[id as usize].node));
                    id = labels[id as usize].from;
                }
                if turn {
                    route[from..].reverse();
                }
            }
            // Many routes around the same customers help less than some for everyone.
            if routes.len() > 10 && route.iter().filter(|&&c| used[c as usize] >= 6).count() * 2 > route.len() {
                continue;
            }
            route.iter().for_each(|&c| used[c as usize] = used[c as usize].saturating_add(1));
            routes.push((cost, route));
        }
        Some(Found { least, routes, labels: labels.len() })
    }

    /// Best partner of a label among all paths so far, for every last customer.
    fn join(&self, labels: &[Label], id: usize, edge: &[i64], quick: bool, joins: &mut Vec<(i64, u32, u32)>) {
        let (w, size) = (self.p.n + 1, self.memory.size);
        let full = (1u16 << size) - 1;
        let l = &labels[id];
        let j = l.node as usize;
        let row = &edge[j * w..][..w];
        let mut best = (0, NOBODY);
        let few = if quick { &self.links[j][..] } else { &[] };
        let all = if quick { 1..1 } else { 1..w };
        for i in few.iter().map(|&i| i as usize).chain(all.filter(|&i| i != j)) {
            let bound = l.cost + row[i];
            if bound + self.low[(i << size) + full as usize] >= best.0 {
                continue;
            }
            let m = self.memory.pass(self.memory.row(j, i), l.memory);
            if m & SEEN != 0 {
                continue;
            }
            let s = (i << size) + (full & !m) as usize;
            if bound + self.low[s] < best.0 {
                best = (bound + self.low[s], self.who[s]);
            }
        }
        if best.1 != NOBODY {
            joins.push((best.0, best.1, id as u32));
        }
    }
}
