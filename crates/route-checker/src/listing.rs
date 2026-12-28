//! Exact proofs about all vehicle routes under given prices, and about plans of listed routes.
//!
//! The reduced cost of a route is its length less the prices of its customers, less y for every
//! crossing of a priced customer set, plus z for every second visit to a priced triple. The count
//! of a triple starts again when the route leaves the memory of the triple, so it never exceeds
//! half the visits, and a plan pays z at most once. With no route below zero, the prices bound
//! every plan. The Lean files `RouteBound`, `RoutePricing` and `RouteList` prove these rules.
//!
//! `least` works on a class of routes that contains all real ones: a route may return to a
//! customer once it has forgotten it. `listed` finds all real routes up to a reduced cost. Orders
//! of the same length can differ in reduced cost when a branch has a price, so a partial route is
//! only dropped for one that is shorter, or as long and no worse in its cost and open triples.
//!
//! A route is split at the customer that takes its load past half the capacity. Distances are
//! symmetric, so the rest is a partial route from the depot as well.
use crate::{charge, integer, list, scale, set::Set, within, INF};
use serde_json::Value;
use std::collections::{HashMap, HashSet};

/// Looks at pairs of partial routes and steps. More would take minutes.
const WORK_LIMIT: u64 = 60_000_000_000;
const LABEL_LIMIT: usize = 6_000_000;
const TABLE_LIMIT: usize = 8_000_000;
const CLASSES: usize = 24;
const FAR: i64 = INF / 2;
/// Triples by bit.
pub type Triples = Set<4>;
pub const MOST_TRIPLES: usize = 256;
/// Neighbours of a customer and itself, by bit of the memory.
pub const MOST_NEAR: usize = 63;

const SLOW: &str = "The evidence takes too long to check";

/// Customers are `0..n`. `edge` is symmetric and `out` leads to the depot, both without `price`.
pub struct Pricing {
    n: usize,
    capacity: usize,
    load: Vec<usize>,
    out: Vec<i64>,
    edge: Vec<i64>,
    price: Vec<i64>,
    /// The customers that `j` remembers, itself last, and the place of every customer in that list.
    near: Vec<Vec<usize>>,
    place: Vec<u8>,
    member: Vec<Triples>,
    keep: Vec<Triples>,
    charge: Vec<i64>,
    step: Vec<i64>,
    /// `home[r * n + j]`: least cost of an end after `j` that loads at most `r` more.
    home: Vec<i64>,
    work: u64,
}

#[derive(Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
struct Label {
    cost: i64,
    at: usize,
    memory: u64,
    state: Triples,
}

struct Bucket {
    memory: u64,
    low: i64,
    paid: i64,
    labels: Vec<(i64, Triples)>,
}

/// A partial route up to half the capacity, for `join`.
#[derive(Clone, Copy)]
struct Half<P> {
    cost: i64,
    load: usize,
    rest: P,
}

impl Pricing {
    #[allow(clippy::too_many_arguments)]
    pub fn new(
        capacity: usize, load: Vec<usize>, out: Vec<i64>, edge: Vec<i64>, price: Vec<i64>, mut near: Vec<Vec<usize>>,
        member: Vec<Triples>, keep: Vec<Triples>, charge: Vec<i64>,
    ) -> Result<Self, String> {
        let n = load.len();
        if (capacity + 1).saturating_mul(n) > TABLE_LIMIT {
            return Err(SLOW.into());
        }
        let mut place = vec![u8::MAX; n * n];
        for (j, l) in near.iter_mut().enumerate() {
            l.retain(|&c| c != j);
            l.push(j);
            if l.len() > MOST_NEAR {
                return Err("Too many neighbours".into());
            }
            for (k, &c) in l.iter().enumerate() {
                place[j * n + c] = k as u8;
            }
        }
        let mut step = Vec::with_capacity(n * n);
        for row in edge.chunks(n) {
            step.extend(row.iter().zip(&price).map(|(e, p)| e - p));
        }
        for &v in step.iter().chain(&out).chain(&edge) {
            within(i128::from(v))?;
        }
        let mut p = Self { n, capacity, load, out, edge, price, near, place, member, keep, charge, step, home: Vec::new(), work: 0 };
        p.ways_home();
        Ok(p)
    }

    fn spend(&mut self, amount: usize) -> Result<(), String> {
        self.work += amount as u64;
        if self.work > WORK_LIMIT { Err(SLOW.into()) } else { Ok(()) }
    }

    /// Price of a set of triples.
    fn fee(&self, state: &Triples) -> i64 {
        let mut sum = 0;
        for (w, &word) in state.0.iter().enumerate() {
            let mut rest = word;
            while rest != 0 {
                sum += self.charge[64 * w + rest.trailing_zeros() as usize];
                rest &= rest - 1;
            }
        }
        sum
    }

    fn recalls(&self, j: usize, c: usize) -> bool {
        self.place[j * self.n + c] != u8::MAX
    }

    /// An end turns straight back to a customer only from one without it as a neighbour.
    fn ways_home(&mut self) {
        let n = self.n;
        let mut home = self.out.clone();
        let mut other = vec![INF; n];
        let mut after = vec![usize::MAX; n];
        home.reserve(n * self.capacity);
        for r in 1..=self.capacity {
            let (mut best, mut second, mut first) = (home[(r - 1) * n..].to_vec(), other[(r - 1) * n..].to_vec(), after[(r - 1) * n..].to_vec());
            let fits: Vec<usize> = (0..n).filter(|&k| self.load[k] <= r).collect();
            // The best end after every next customer, the customer it turns to, and the best with another one.
            let ends: Vec<(i64, usize, i64)> = fits.iter().map(|&k| {
                let at = (r - self.load[k]) * n + k;
                (home[at], after[at], other[at])
            }).collect();
            for j in 0..n {
                let row = &self.step[j * n..(j + 1) * n];
                for (&k, &(end, turn, rest)) in fits.iter().zip(&ends) {
                    if k == j {
                        continue;
                    }
                    let end = if turn == j && self.recalls(k, j) { rest } else { end };
                    if end >= FAR {
                        continue;
                    }
                    let value = row[k] + end;
                    if value < best[j] {
                        if first[j] != k {
                            second[j] = best[j];
                        }
                        (best[j], first[j]) = (value, k);
                    } else if value < second[j] && k != first[j] {
                        second[j] = value;
                    }
                }
            }
            home.append(&mut best);
            other.append(&mut second);
            after.append(&mut first);
        }
        self.work += (self.capacity * n * n / 20) as u64;
        self.home = home;
    }

    /// Next customers with the cost up to which a step to them can still end at `gap`, best first.
    fn steps(&self, j: usize, rest: usize, gap: i64) -> Vec<(i64, usize)> {
        let row = &self.step[j * self.n..];
        let mut out: Vec<(i64, usize)> = (0..self.n).filter(|&k| k != j && self.load[k] <= rest)
            .map(|k| (gap - row[k] - self.home[(rest - self.load[k]) * self.n + k], k)).collect();
        out.sort_unstable_by(|a, b| b.cmp(a));
        out
    }

    /// What `k` still remembers of the memory at `j`, and `k` itself.
    fn pass(&self, j: usize, memory: u64, k: usize) -> u64 {
        let (mut rest, mut out) = (memory, 1 << (self.near[k].len() - 1));
        while rest != 0 {
            let at = self.place[k * self.n + self.near[j][rest.trailing_zeros() as usize]];
            if at != u8::MAX {
                out |= 1 << at;
            }
            rest &= rest - 1;
        }
        out
    }

    /// Partial routes by load. They go on from loads up to `reach`.
    ///
    /// One is dropped when no end brings it down to `gap`, or when another one to the same customer
    /// costs no more even after paying for all triples that only it has open, loads no more and
    /// remembers no customer that it forgot.
    fn grow(&mut self, reach: usize, gap: i64) -> Result<Vec<Vec<Label>>, String> {
        let n = self.n;
        let mut waiting: Vec<Vec<Label>> = vec![Vec::new(); self.capacity + 1];
        for j in 0..n {
            waiting[self.load[j]].push(Label { cost: self.out[j] - self.price[j], at: j, memory: 1 << (self.near[j].len() - 1), state: self.member[j] });
        }
        let mut buckets: Vec<Vec<Bucket>> = (0..n).map(|_| Vec::new()).collect();
        // By customer and memory the buckets whose memory is part of it.
        let mut below: Vec<HashMap<u64, Vec<usize>>> = vec![HashMap::new(); n];
        let (mut out, mut seen) = (Vec::with_capacity(self.capacity + 1), 0);
        for q in 0..=self.capacity {
            let mut group = std::mem::take(&mut waiting[q]);
            group.sort_unstable();
            let (mut kept, mut looks) = (Vec::new(), group.len());
            let mut table: HashMap<usize, Vec<(i64, usize)>> = HashMap::new();
            for l in group {
                let j = l.at;
                let mine = &mut buckets[j];
                let parts = below[j].entry(l.memory)
                    .or_insert_with(|| (0..mine.len()).filter(|&b| mine[b].memory & !l.memory == 0).collect());
                looks += parts.len();
                let dropped = parts.iter().any(|&b| mine[b].paid <= l.cost) || parts.iter().any(|&b| {
                    let b = &mine[b];
                    b.low <= l.cost && b.labels.iter().take_while(|o| o.0 <= l.cost).any(|(cost, state)| {
                        looks += 1;
                        cost + self.fee(&minus(state, &l.state)) <= l.cost
                    })
                });
                if dropped {
                    continue;
                }
                let own = match mine.iter().position(|b| b.memory == l.memory) {
                    Some(b) => b,
                    None => {
                        mine.push(Bucket { memory: l.memory, low: INF, paid: INF, labels: Vec::new() });
                        for (m, b) in below[j].iter_mut().filter(|(m, _)| l.memory & !**m == 0) {
                            debug_assert!(l.memory & !m == 0);
                            b.push(mine.len() - 1);
                        }
                        mine.len() - 1
                    }
                };
                let paid = l.cost + self.fee(&l.state);
                let own = &mut mine[own];
                // Later partial routes load at least as much, so this one makes some of the others needless.
                if own.labels.last().is_some_and(|o| o.0 >= l.cost) {
                    own.labels.retain(|(cost, state)| *cost < l.cost || l.cost + self.fee(&minus(&l.state, state)) > *cost);
                }
                let at = own.labels.partition_point(|o| *o <= (l.cost, l.state));
                own.labels.insert(at, (l.cost, l.state));
                (own.low, own.paid) = (own.low.min(l.cost), own.paid.min(paid));
                kept.push(l);
                if q > reach {
                    continue;
                }
                let next = table.entry(j).or_insert_with(|| self.steps(j, self.capacity - q, gap));
                for &(limit, k) in next.iter() {
                    if l.cost > limit {
                        break;
                    }
                    let known = self.place[j * n + k];
                    if known != u8::MAX && l.memory >> known & 1 == 1 {
                        continue;
                    }
                    let row = self.step[j * n + k];
                    let still = both(&l.state, &self.keep[k]);
                    let twice = both(&still, &self.member[k]);
                    let more = self.fee(&twice);
                    if l.cost + more > limit {
                        continue;
                    }
                    waiting[q + self.load[k]].push(Label { cost: l.cost + row + more, at: k, memory: self.pass(j, l.memory, k), state: odd(&still, &self.member[k]) });
                }
            }
            seen += kept.len();
            self.spend(looks)?;
            if seen > LABEL_LIMIT {
                return Err(SLOW.into());
            }
            out.push(kept);
        }
        Ok(out)
    }

    /// Calls `found` with pairs of partial routes whose cost, without triples, is up to `gap`.
    ///
    /// `first` has (load, last customer, cost, rest), `half` the ones up to half the capacity by
    /// customer. Those wait in lists for some limits of the load.
    fn join<P: Copy>(
        &mut self, first: &[(usize, usize, i64, P)], half: &[(usize, usize, i64, P)], gap: i64,
        mut found: impl FnMut(&Self, usize, usize, i64, &P, &P),
    ) -> Result<(), String> {
        let (n, middle) = (self.n, self.capacity / 2);
        let mut limits: Vec<usize> = (1..=CLASSES).map(|c| middle * c / CLASSES).collect();
        limits.dedup();
        let mut table: Vec<Vec<Vec<Half<P>>>> = limits.iter().map(|_| (0..n).map(|_| Vec::new()).collect()).collect();
        for &(load, j, cost, rest) in half {
            for (lists, _) in table.iter_mut().zip(&limits).filter(|(_, &limit)| load <= limit) {
                lists[j].push(Half { cost, load, rest });
            }
        }
        table.iter_mut().flatten().for_each(|l| l.sort_by_key(|h| (h.cost, h.load)));
        let mut orders: HashMap<(usize, usize), Vec<(i64, usize)>> = HashMap::new();
        for &(load, i, cost, ref own) in first {
            let rest = self.capacity - load;
            let c = limits.partition_point(|&limit| limit < rest.min(middle));
            let order = orders.entry((i, c)).or_insert_with(|| {
                let mut o: Vec<(i64, usize)> = (0..n).filter(|&j| j != i)
                    .filter_map(|j| Some((self.edge[i * n + j] + table[c][j].first()?.cost, j))).collect();
                o.sort_unstable();
                o
            });
            let mut looks = 1;
            for &(v, j) in order.iter() {
                if cost + v > gap {
                    break;
                }
                let base = cost + self.edge[i * n + j];
                for other in &table[c][j] {
                    looks += 1;
                    if base + other.cost > gap {
                        break;
                    }
                    if other.load <= rest {
                        found(self, i, j, base + other.cost, own, &other.rest);
                    }
                }
            }
            self.spend(looks)?;
        }
        Ok(())
    }

    /// The least reduced cost of any route, or zero if none is below.
    pub fn least(&mut self) -> Result<i64, String> {
        let middle = self.capacity / 2;
        let labels = self.grow(middle, -1)?;
        let mut best = labels.iter().flatten().map(|l| l.cost + self.out[l.at]).min().unwrap_or(0).min(0);
        let flat = |from: usize, to: usize| labels[from..to].iter().enumerate()
            .flat_map(move |(q, g)| g.iter().map(move |l| (from + q, l.at, l.cost, (l.memory, l.state)))).collect::<Vec<_>>();
        let (half, late) = (flat(0, middle + 1), flat(middle + 1, labels.len()));
        self.join(&late, &half, -1, |p, i, j, cost, a, b| {
            if cost < best && p.apart(i, a.0, j, b.0) {
                best = best.min(cost + p.fee(&both(&a.1, &b.1)));
            }
        })?;
        Ok(best)
    }

    /// Whether two memories share no customer.
    fn apart(&self, i: usize, a: u64, j: usize, b: u64) -> bool {
        let mut rest = b;
        while rest != 0 {
            let at = self.place[i * self.n + self.near[j][rest.trailing_zeros() as usize]];
            if at != u8::MAX && a >> at & 1 == 1 {
                return false;
            }
            rest &= rest - 1;
        }
        true
    }

    /// Sharper `home` for routes up to `gap`: ends are partial routes of `grow`, not walks.
    fn routes_home(&mut self, gap: i64) -> Result<(), String> {
        let n = self.n;
        let mut least = vec![INF; n];
        for (r, group) in self.grow(self.capacity, gap)?.into_iter().enumerate() {
            for l in group {
                least[l.at] = least[l.at].min(l.cost);
            }
            for j in 0..n {
                let way = (0..n).filter(|&k| k != j && least[k] < FAR).map(|k| self.edge[j * n + k] + least[k]).min();
                let sharp = way.map_or(self.out[j], |w| w.min(self.out[j]));
                self.home[r * n + j] = self.home[r * n + j].max(sharp);
            }
        }
        Ok(())
    }

    /// Shortest length by customers of all routes with a reduced cost up to `gap`.
    /// `real` and `back` are the lengths between customers and to the depot.
    pub fn listed<const W: usize>(&mut self, gap: i64, real: &[i64], back: &[i64]) -> Result<HashMap<Set<W>, i64>, String> {
        type Ways<const W: usize> = HashMap<(usize, Set<W>), Vec<(i64, i64, Triples)>>;
        self.routes_home(gap)?;
        let (n, middle) = (self.n, self.capacity / 2);
        let mut waiting: Vec<Ways<W>> = (0..=self.capacity).map(|_| HashMap::new()).collect();
        let offer = |p: &Self, ways: &mut Ways<W>, key: (usize, Set<W>), length: i64, cost: i64, state: Triples| {
            let old = ways.entry(key).or_default();
            if old.first().is_none_or(|o| length < o.0) {
                *old = vec![(length, cost, state)];
            } else if length == old[0].0 && old.iter().all(|(_, c, s)| c + p.fee(&minus(s, &state)) > cost) {
                old.retain(|(_, c, s)| cost + p.fee(&minus(&state, s)) > *c);
                old.push((length, cost, state));
            }
        };
        for j in 0..n {
            let cost = self.out[j] - self.price[j];
            if cost + self.home[(self.capacity - self.load[j]) * n + j] <= gap {
                offer(self, &mut waiting[self.load[j]], (j, Set::one(j)), back[j], cost, self.member[j]);
            }
        }
        let mut found: HashMap<Set<W>, i64> = HashMap::new();
        let shorter = |found: &mut HashMap<Set<W>, i64>, visited: Set<W>, length: i64| {
            let old = found.entry(visited).or_insert(INF);
            *old = (*old).min(length);
        };
        let (mut half, mut late, mut seen) = (Vec::new(), Vec::new(), 0);
        for q in 0..=self.capacity {
            let group = std::mem::take(&mut waiting[q]);
            let mut table: HashMap<usize, Vec<(i64, usize)>> = HashMap::new();
            let mut looks = 0;
            for ((j, visited), ways) in group {
                for (length, cost, state) in ways {
                    seen += 1;
                    looks += 1;
                    if cost + self.out[j] <= gap {
                        shorter(&mut found, visited, length + back[j]);
                    }
                    let entry = (q, j, cost, (visited, state, length));
                    if q > middle {
                        late.push(entry);
                        continue;
                    }
                    half.push(entry);
                    let next = table.entry(j).or_insert_with(|| self.steps(j, self.capacity - q, gap));
                    for &(limit, k) in next.iter() {
                        if cost > limit {
                            break;
                        }
                        if visited.holds(k) {
                            continue;
                        }
                        let still = both(&state, &self.keep[k]);
                        let more = self.fee(&both(&still, &self.member[k]));
                        if cost + more <= limit {
                            offer(self, &mut waiting[q + self.load[k]], (k, visited.with(k)), length + real[j * n + k],
                                cost + more + self.step[j * n + k], odd(&still, &self.member[k]));
                        }
                    }
                }
            }
            self.spend(looks)?;
            if seen > LABEL_LIMIT {
                return Err(SLOW.into());
            }
        }
        self.join(&late, &half, gap, |p, i, j, cost, a, b| {
            if !a.0.meets(&b.0) && cost + p.fee(&both(&a.1, &b.1)) <= gap {
                shorter(&mut found, a.0.union(&b.0), a.2 + real[i * n + j] + b.2);
            }
        })?;
        Ok(found)
    }
}

fn both(a: &Triples, b: &Triples) -> Triples {
    Set(std::array::from_fn(|w| a.0[w] & b.0[w]))
}
fn minus(a: &Triples, b: &Triples) -> Triples {
    Set(std::array::from_fn(|w| a.0[w] & !b.0[w]))
}
fn odd(a: &Triples, b: &Triples) -> Triples {
    Set(std::array::from_fn(|w| a.0[w] ^ b.0[w]))
}

/// A cut of `pool_bound`.
enum Cut<const W: usize> {
    /// At least so many routes touch the set.
    Touch(Set<W>, i64),
    /// Customers, their numerators and the denominator: the rounded sums of all routes add up to
    /// no more than the rounded total, as every customer has one route.
    Rank(Vec<usize>, Vec<i64>, i64),
}

/// Least cost of a plan of listed routes, or `upper` if that is less.
///
/// `need(members)` is the least number of routes for a set. The steps form a tree. Prices of a step
/// bound all plans with its routes, provided that none costs less than its price, and routes beyond
/// the gap to `upper` go. A pair of customers splits the plans into those with both in one route and
/// the others. `place` turns the numbers of the evidence into customers.
pub fn pool_bound<const W: usize>(
    found: &HashMap<Set<W>, i64>, n: usize, need: impl Fn(&[usize]) -> i64, upper: i64, evidence: &Value,
    place: impl Fn(&Value) -> Result<usize, String>,
) -> Result<i64, String> {
    let scale = scale(evidence)?;
    let mut cuts = Vec::new();
    for c in list(&evidence["cuts"])? {
        let c = list(c)?;
        let members = list(c.first().ok_or("Malformed cut")?)?.iter().map(&place).collect::<Result<Vec<_>, _>>()?;
        if members.is_empty() || members.iter().collect::<HashSet<_>>().len() != members.len() {
            return Err("Malformed cut".into());
        }
        match &c[..] {
            [_] => cuts.push(Cut::Touch(members.iter().fold(Set::EMPTY, |s, &c| s.with(c)), need(&members))),
            [_, weights, whole] => {
                let weights = list(weights)?.iter().map(integer).collect::<Result<Vec<_>, _>>()?;
                let whole = integer(whole)?;
                if weights.len() != members.len() || whole < 1 || members.len() > 12 || weights.iter().any(|w| !(0..=1 << 20).contains(w)) {
                    return Err("Malformed cut".into());
                }
                cuts.push(Cut::Rank(members, weights, whole));
            }
            _ => return Err("Malformed cut".into()),
        }
    }
    let goal = within(i128::from(upper - 1) * i128::from(scale))?;
    let steps = list(&evidence["steps"])?;
    let mut routes = Vec::with_capacity(found.len());
    for (visited, &length) in found {
        routes.push((within(i128::from(length) * i128::from(scale))?, *visited, visited.members()));
    }
    let (mut todo, mut used, mut low) = (vec![(0i64, (0..routes.len()).collect::<Vec<usize>>(), -INF)], HashSet::new(), INF);
    while let Some((number, mut mine, mut value)) = todo.pop() {
        let step = usize::try_from(number).ok().and_then(|k| steps.get(k)).filter(|_| used.insert(number)).ok_or("The steps are no tree")?;
        if let Some(pi) = step.get("pi") {
            let mut price = vec![None; n];
            for row in list(pi)? {
                if price[place(&row[0])?].replace(crate::price(&row[1])?).is_some() {
                    return Err("Malformed prices".into());
                }
            }
            let price = price.into_iter().collect::<Option<Vec<i64>>>().ok_or("Malformed prices")?;
            let mut total: i128 = price.iter().map(|&x| i128::from(x)).sum();
            let (mut touch, mut rank) = (Vec::new(), Vec::new());
            for row in list(&step["cuts"])? {
                let cut = usize::try_from(integer(&row[0])?).ok().and_then(|i| cuts.get(i)).ok_or("Unknown cut")?;
                let y = charge(&row[1])?;
                match cut {
                    Cut::Touch(set, size) => {
                        touch.push((*set, y));
                        total += i128::from(y) * i128::from(*size);
                    }
                    Cut::Rank(members, weights, whole) => {
                        total -= i128::from(y) * i128::from(weights.iter().sum::<i64>() / whole);
                        rank.push((members, weights, whole, y));
                    }
                }
            }
            let total = within(total)?;
            let gap = goal - total;
            let mut kept = Vec::new();
            for r in mine {
                let (length, visited, members) = &routes[r];
                let mut cost = length - members.iter().map(|&c| price[c]).sum::<i64>();
                cost -= touch.iter().filter(|(set, _)| visited.meets(set)).map(|t| t.1).sum::<i64>();
                // The other cuts only add to the cost.
                if cost < 0 || cost <= gap {
                    for (members, weights, whole, y) in &rank {
                        let sum: i64 = members.iter().zip(*weights).filter(|(&c, _)| visited.holds(c)).map(|(_, w)| w).sum();
                        cost += y * (sum / **whole);
                    }
                    if cost < 0 {
                        return Err("A route costs less than its prices".into());
                    }
                    if cost <= gap {
                        kept.push(r);
                    }
                }
            }
            (mine, value) = (kept, value.max(total));
        }
        let empty = Vec::new();
        let next = step.get("next").map_or(Ok(&empty), list)?;
        if let Some(pair) = step.get("pair") {
            let [a, b] = &list(pair)?[..] else { return Err("Malformed split".into()) };
            let ([one, two], a, b) = (&next[..], place(a)?, place(b)?) else { return Err("Malformed split".into()) };
            if a == b {
                return Err("Malformed split".into());
            }
            let has = |r: &usize, c: usize| routes[*r].1.holds(c);
            let together = mine.iter().copied().filter(|r| has(r, a) == has(r, b)).collect();
            mine.retain(|r| !(has(r, a) && has(r, b)));
            todo.push((integer(one)?, together, value));
            todo.push((integer(two)?, mine, value));
        } else if let [one] = &next[..] {
            todo.push((integer(one)?, mine, value));
        } else if !next.is_empty() {
            return Err("Malformed step".into());
        } else if !mine.is_empty() {
            low = low.min(value);
        }
    }
    if low > goal {
        return Ok(upper);
    }
    if low == -INF {
        return Err("A leaf has no prices".into());
    }
    crate::ceiling(i128::from(low), scale)
}
