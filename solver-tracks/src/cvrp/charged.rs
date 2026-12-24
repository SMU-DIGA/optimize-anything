//! Pricing with subset-row cuts on three customers (Jepsen, Petersen, Spoorendonk, Pisinger 2008)
//! of limited memory (Pecin, Pessoa, Poggi, Uchoa 2017), and the list of all routes that a better
//! plan can use (Baldacci, Christofides, Mingozzi 2008).
//!
//! A route pays the price of a triple for every second visit to it. The count starts again
//! whenever the route leaves the memory of the triple, which lets more partial routes be compared
//! and only makes the cut weaker.
use super::price::{Found, Pricer, FAR, NOBODY, SEEN};
use crate::util::Clock;

const WORDS: usize = 4;
/// One bit per priced triple.
pub const MOST_TRIPLES: usize = 64 * WORDS;
/// Largest number of customers for the list of routes.
pub const MOST_LISTED: usize = 64 * WORDS;
const CLASSES: usize = 24;
/// Pairs of halves that the checker can look at as well.
const MOST_LOOKS: usize = 1_000_000_000;
pub type Bits = [u64; WORDS];

#[inline]
fn bits(b: &Bits) -> impl Iterator<Item = usize> + '_ {
    b.iter().enumerate().flat_map(|(w, &b)| {
        std::iter::successors((b != 0).then_some(b), |b| Some(b & (b - 1)).filter(|b| *b != 0)).map(move |b| 64 * w + b.trailing_zeros() as usize)
    })
}

/// Prices of triples, and by customer the triples with it and those that remember it.
#[derive(Clone)]
pub struct Charges {
    pub price: Vec<i64>,
    pub member: Vec<Bits>,
    pub keep: Vec<Bits>,
}

impl Charges {
    pub fn new(n: usize) -> Self {
        Self { price: Vec::new(), member: vec![[0; WORDS]; n + 1], keep: vec![[0; WORDS]; n + 1] }
    }

    pub fn add(&mut self, inside: &[bool], memory: &[bool], price: i64) {
        let (w, b) = (self.price.len() / 64, self.price.len() % 64);
        for c in 0..inside.len() {
            self.member[c][w] |= u64::from(inside[c]) << b;
            self.keep[c][w] |= u64::from(memory[c]) << b;
        }
        self.price.push(price);
    }

    /// State after a visit to `k`, and what the visit costs.
    #[inline]
    fn visit(&self, state: &Bits, k: usize) -> (Bits, i64) {
        let (mut next, mut both) = ([0; WORDS], [0; WORDS]);
        let mut any = 0;
        for w in 0..WORDS {
            let kept = state[w] & self.keep[k][w];
            both[w] = kept & self.member[k][w];
            any |= both[w];
            next[w] = kept ^ self.member[k][w];
        }
        (next, if any == 0 { 0 } else { self.sum(&both) })
    }

    #[inline]
    fn sum(&self, b: &Bits) -> i64 {
        bits(b).map(|t| self.price[t]).sum()
    }

    /// Price of the triples that `a` has open and `b` has not, or that both have open.
    #[inline]
    fn beyond(&self, a: &Bits, b: &Bits, both: bool) -> i64 {
        let mut sum = 0;
        for w in 0..WORDS {
            let mut m = if both { a[w] & b[w] } else { a[w] & !b[w] };
            while m != 0 {
                sum += self.price[64 * w + m.trailing_zeros() as usize];
                m &= m - 1;
            }
        }
        sum
    }
}

struct Label {
    cost: i64,
    state: Bits,
    from: u32,
    load: u32,
    node: u16,
    memory: u16,
}

/// Labels of one customer with one memory that still matter for others, cheapest first.
#[derive(Clone, Default)]
struct Bucket {
    memory: usize,
    labels: Vec<(i64, Bits)>,
}

/// A partial route without repetition.
struct Path {
    cost: i64,
    set: Bits,
    state: Bits,
    from: u32,
    real: i32,
    load: u32,
    node: u16,
}

/// An elementary route. `real` is its length.
pub struct Listed {
    pub set: Bits,
    pub real: i64,
    pub route: Vec<u32>,
}

pub enum List {
    Done(Vec<Listed>),
    TooMany,
}

fn trace(route: &mut Vec<u32>, mut id: u32, step: impl Fn(usize) -> (u16, u32)) {
    while id != NOBODY {
        let (node, from) = step(id as usize);
        route.push(u32::from(node));
        id = from;
    }
}

impl Pricer<'_> {
    /// Partial routes that go on from loads up to `reach`, without those that no way home brings down
    /// to `gap`. `None` when there are more than `limit` or the time is over.
    #[allow(clippy::too_many_arguments)]
    fn grow(&mut self, edge: &[i64], gain: &[i64], ch: &Charges, quick: bool, reach: usize, gap: i64, limit: usize, clock: &Clock) -> Option<Vec<Label>> {
        let (n, w, top) = (self.p.n, self.p.n + 1, self.capacity);
        let size = self.memory.size;
        let full = (1usize << size) - 1;
        self.low.fill(FAR);
        // Least cost plus all open triples, for the same memories as `low`.
        let mut sure = vec![FAR; self.low.len()];
        if !quick {
            self.ways_home(edge, gain);
        }
        let mut labels: Vec<Label> = Vec::new();
        let mut waiting: Vec<Vec<Label>> = (0..=top).map(|_| Vec::new()).collect();
        let mut known: Vec<Vec<Bucket>> = vec![Vec::new(); w];
        let mut single = vec![FAR; w];
        for k in 1..=n {
            let (state, _) = ch.visit(&[0; WORDS], k);
            waiting[self.demand[k]].push(Label { cost: edge[k] - gain[k], state, from: NOBODY, load: self.demand[k] as u32, node: k as u16, memory: 0 });
        }
        let all: Vec<u32> = (1..=n as u32).collect();
        for load in 1..=top {
            if load % 16 == 0 && clock.over() {
                return None;
            }
            let mut group = std::mem::take(&mut waiting[load]);
            group.sort_unstable_by_key(|l| (l.node, l.cost, l.memory));
            for l in group {
                let (j, m) = (l.node as usize, l.memory as usize);
                let slot = (j << size) + m;
                if sure[slot] <= l.cost || quick && single[j] <= l.cost {
                    continue;
                }
                if self.low[slot] <= l.cost && known[j].iter().filter(|b| b.memory & !m == 0).any(|b| {
                    b.labels.iter().take_while(|o| o.0 <= l.cost).any(|o| o.0 + ch.beyond(&o.1, &l.state, false) <= l.cost)
                }) {
                    continue;
                }
                single[j] = single[j].min(l.cost);
                let id = labels.len() as u32;
                let certain = l.cost + ch.sum(&l.state);
                let free = full & !m;
                let mut more = free;
                loop {
                    let s = (j << size) + (m | more);
                    self.low[s] = self.low[s].min(l.cost);
                    sure[s] = sure[s].min(certain);
                    if more == 0 {
                        break;
                    }
                    more = (more - 1) & free;
                }
                let place = known[j].iter().position(|b| b.memory == m).unwrap_or_else(|| {
                    known[j].push(Bucket { memory: m, labels: Vec::new() });
                    known[j].len() - 1
                });
                let bucket = &mut known[j][place].labels;
                // Later partial routes load at least as much, so this one makes some of the others needless.
                bucket.retain(|o| o.0 < l.cost || l.cost + ch.beyond(&l.state, &o.1, false) > o.0);
                let at = bucket.partition_point(|o| o.0 <= l.cost);
                bucket.insert(at, (l.cost, l.state));
                if load <= reach {
                    for &k in if quick { &self.links[j] } else { &all } {
                        let k = k as usize;
                        let q = load + self.demand[k];
                        if q > top || k == j {
                            continue;
                        }
                        let step = l.cost + edge[j * w + k] - gain[k];
                        if !quick && step + self.home[q * w + k] > gap {
                            continue;
                        }
                        let memory = self.memory.pass(self.memory.row(j, k), l.memory);
                        if memory & SEEN != 0 {
                            continue;
                        }
                        let (state, fee) = ch.visit(&l.state, k);
                        let cost = step + fee;
                        if !quick && cost + self.home[q * w + k] > gap || sure[(k << size) + memory as usize] <= cost {
                            continue;
                        }
                        waiting[q].push(Label { cost, state, from: id, load: q as u32, node: k as u16, memory });
                    }
                }
                labels.push(l);
                if labels.len() > limit {
                    return None;
                }
            }
        }
        Some(labels)
    }

    /// Like `run`, with the prices of triples. `None` also when there are more than `limit` partial routes.
    #[allow(clippy::too_many_arguments)]
    pub fn run_charged(&mut self, edge: &[i64], gain: &[i64], ch: &Charges, quick: bool, most: usize, limit: usize, clock: &Clock) -> Option<Found> {
        let (w, top) = (self.p.n + 1, self.capacity);
        let middle = top / 2;
        let labels = self.grow(edge, gain, ch, quick, middle, -1, limit, clock)?;
        // Second halves by customer, cheapest first.
        let mut known: Vec<Vec<(i64, u32)>> = vec![Vec::new(); w];
        for (id, l) in labels.iter().enumerate().filter(|l| l.1.load as usize <= middle) {
            known[l.node as usize].push((l.cost, id as u32));
        }
        known.iter_mut().for_each(|k| k.sort_unstable());
        let mut joins: Vec<(i64, u32, u32)> = labels.iter().enumerate()
            .map(|(id, l)| (l.cost + edge[l.node as usize], id as u32, NOBODY)).filter(|j| j.0 < 0).collect();
        // First halves end at the customer that takes them past the middle. The others may follow in reverse.
        let mut least_half = vec![FAR; (top + 1) * w];
        for l in labels.iter().filter(|l| l.load as usize <= middle) {
            let c = &mut least_half[l.load as usize * w + l.node as usize];
            *c = (*c).min(l.cost);
        }
        for i in w..least_half.len() {
            least_half[i] = least_half[i].min(least_half[i - w]);
        }
        for (id, l) in labels.iter().enumerate().filter(|l| l.1.load as usize > middle) {
            if id % 1024 == 0 && clock.over() {
                return None;
            }
            let (i, rest) = (l.node as usize, top - l.load as usize);
            let mut best = (0i64, NOBODY);
            for j in (1..w).filter(|&j| j != i) {
                let base = l.cost + edge[i * w + j];
                if base + least_half[rest * w + j] >= best.0 {
                    continue;
                }
                let m = self.memory.pass(self.memory.row(i, j), l.memory);
                if m & SEEN != 0 {
                    continue;
                }
                for &(cost, other) in &known[j] {
                    if base + cost >= best.0 {
                        break;
                    }
                    let o = &labels[other as usize];
                    if o.load as usize <= rest && o.memory & m == 0 {
                        let sum = base + cost + ch.beyond(&l.state, &o.state, true);
                        if sum < best.0 {
                            best = (sum, other);
                        }
                    }
                }
            }
            if best.1 != NOBODY {
                joins.push((best.0, id as u32, best.1));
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
            let step = |id: usize| (labels[id].node, labels[id].from);
            trace(&mut route, a, step);
            route.reverse();
            trace(&mut route, b, step);
            // Many routes around the same customers help less than some for everyone.
            if routes.len() > 10 && route.iter().filter(|&&c| used[c as usize] >= 6).count() * 2 > route.len() {
                continue;
            }
            route.iter().for_each(|&c| used[c as usize] = used[c as usize].saturating_add(1));
            routes.push((cost, route));
        }
        Some(Found { least, routes, labels: labels.len() })
    }

    /// Sharper `home` for routes up to `gap`: the ends are partial routes as in pricing, not walks.
    /// Keeps the walks when there are too many.
    fn routes_home(&mut self, edge: &[i64], gain: &[i64], ch: &Charges, gap: i64, most: usize, clock: &Clock) -> Option<()> {
        let (w, top) = (self.p.n + 1, self.capacity);
        let Some(labels) = self.grow(edge, gain, ch, false, top, gap, most, clock) else {
            return (!clock.over()).then_some(());
        };
        // Least cost by load and first customer of the end.
        let mut least = vec![FAR; (top + 1) * w];
        for l in &labels {
            let c = &mut least[l.load as usize * w + l.node as usize];
            *c = (*c).min(l.cost);
        }
        for i in w..least.len() {
            least[i] = least[i].min(least[i - w]);
        }
        for q in 0..=top {
            let row = &least[(top - q) * w..][..w];
            for j in 1..w {
                let way = &edge[j * w..][..w];
                let end = (1..w).filter(|&k| k != j).map(|k| way[k] + row[k]).min().unwrap_or(FAR).min(edge[j]);
                let h = &mut self.home[q * w + j];
                *h = (*h).max(end);
            }
        }
        Some(())
    }

    /// All routes without repetition of a reduced cost up to `gap`, the shortest one for every set of
    /// customers. `None` when the time is over.
    pub fn list(&mut self, edge: &[i64], gain: &[i64], ch: &Charges, gap: i64, most: usize, clock: &Clock) -> Option<List> {
        let (n, w, top) = (self.p.n, self.p.n + 1, self.capacity);
        let middle = top / 2;
        self.routes_home(edge, gain, ch, gap, most, clock)?;
        let mut paths: Vec<Path> = Vec::new();
        let mut waiting: Vec<Vec<Path>> = (0..=top).map(|_| Vec::new()).collect();
        let mut half: Vec<Vec<u32>> = vec![Vec::new(); w];
        let one = |k: usize| {
            let mut s = [0; WORDS];
            s[(k - 1) / 64] = 1u64 << ((k - 1) % 64);
            s
        };
        for k in 1..=n {
            let cost = edge[k] - gain[k];
            let q = self.demand[k];
            if cost + self.home[q * w + k] <= gap {
                let (state, _) = ch.visit(&[0; WORDS], k);
                waiting[q].push(Path { cost, set: one(k), state, from: NOBODY, real: self.p.d(0, k) as i32, load: q as u32, node: k as u16 });
            }
        }
        let mut pending = 0usize;
        for load in 1..=top {
            let mut group = std::mem::take(&mut waiting[load]);
            pending -= pending.min(group.len());
            group.sort_unstable_by(|a, b| (a.node, a.set, a.real, a.cost).cmp(&(b.node, b.set, b.real, b.cost)));
            // The shortest order of a set is enough. Among orders of the same length, one that costs more or has
            // more triples open can go: with prices for branches, the length does not decide the reduced cost.
            let (mut kept, mut run) = (Vec::<Path>::with_capacity(group.len()), 0);
            for l in group {
                if kept.get(run).is_some_and(|f| f.node != l.node || f.set != l.set) {
                    run = kept.len();
                }
                if kept.get(run).is_none_or(|f| f.real == l.real) && !kept[run..].iter().any(|k| k.cost + ch.beyond(&k.state, &l.state, false) <= l.cost) {
                    kept.push(l);
                }
            }
            let group = kept;
            if paths.len() + group.len() > most || pending > 4 * most {
                return Some(List::TooMany);
            }
            for l in group {
                let id = paths.len() as u32;
                if id % 4096 == 0 && clock.over() {
                    return None;
                }
                let j = l.node as usize;
                if load <= middle {
                    half[j].push(id);
                    for k in 1..=n {
                        let q = load + self.demand[k];
                        if q > top || l.set[(k - 1) / 64] >> ((k - 1) % 64) & 1 == 1 {
                            continue;
                        }
                        let step = l.cost + edge[j * w + k] - gain[k];
                        if step + self.home[q * w + k] > gap {
                            continue;
                        }
                        let (state, fee) = ch.visit(&l.state, k);
                        if step + fee + self.home[q * w + k] > gap {
                            continue;
                        }
                        let mut set = l.set;
                        set[(k - 1) / 64] |= 1u64 << ((k - 1) % 64);
                        pending += 1;
                        waiting[q].push(Path { cost: step + fee, set, state, from: id, real: l.real + self.p.d(j, k) as i32, load: q as u32, node: k as u16 });
                    }
                }
                paths.push(l);
            }
        }
        for h in &mut half {
            h.sort_unstable_by_key(|&i| paths[i as usize].cost);
        }
        // Second halves by the largest load that they may have, in some classes, so that few looks fail for it.
        let class = |rest: usize| (rest.min(middle) * CLASSES).div_ceil(middle.max(1)).min(CLASSES);
        let halves: Vec<Vec<Vec<u32>>> = (0..=CLASSES).map(|c| half.iter().map(|h| {
            h.iter().copied().filter(|&i| paths[i as usize].load as usize * CLASSES <= c * middle).collect()
        }).collect()).collect();
        let mut found: Vec<(Bits, i32, u32, u32)> = Vec::new();
        let mut looks = 0usize;
        for (id, l) in paths.iter().enumerate() {
            if id % 1024 == 0 && clock.over() {
                return None;
            }
            let i = l.node as usize;
            if l.cost + edge[i] <= gap {
                found.push((l.set, l.real + self.p.d(i, 0) as i32, id as u32, NOBODY));
            }
            if l.load as usize <= middle {
                continue;
            }
            let rest = top - l.load as usize;
            let lists = &halves[class(rest)];
            for j in (1..w).filter(|&j| j != i) {
                let base = l.cost + edge[i * w + j];
                for &other in &lists[j] {
                    let o = &paths[other as usize];
                    if base + o.cost > gap {
                        break;
                    }
                    looks += 1;
                    if o.load as usize <= rest && (0..WORDS).all(|w| o.set[w] & l.set[w] == 0) && base + o.cost + ch.beyond(&l.state, &o.state, true) <= gap {
                        let set = std::array::from_fn(|w| o.set[w] | l.set[w]);
                        found.push((set, l.real + self.p.d(i, j) as i32 + o.real, id as u32, other));
                    }
                }
            }
            if found.len() > 2 * most || looks > MOST_LOOKS {
                return Some(List::TooMany);
            }
        }
        found.sort_unstable();
        found.dedup_by(|b, a| a.0 == b.0);
        let step = |id: usize| (paths[id].node, paths[id].from);
        Some(List::Done(found.into_iter().map(|(set, real, a, b)| {
            let mut route = Vec::new();
            trace(&mut route, a, step);
            route.reverse();
            trace(&mut route, b, step);
            Listed { set, real: i64::from(real), route }
        }).collect()))
    }
}
