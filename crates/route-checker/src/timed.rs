//! Exact proof that no route costs less than the prices it collects, for routes with times.
//!
//! A plan pays for its routes, and it costs at least
//!
//! the prices of all customers + 2*need*y for every customer set - the prices of all vehicles
//! - z for every triple
//!
//! if every route costs at least the prices of its customers, plus y for each crossing of a set,
//! less the price of its vehicle and z for every two visits to a triple. A plan visits every
//! customer once, crosses a set at least 2*need times, uses at most the vehicles there are, and
//! has at most one route with two or three customers of a triple.
//!
//! `no_cheap_route` proves the condition for a larger class of routes. They may return to a
//! customer after one whose neighbours do not include it, but never straight from the next
//! customer. The position on a route is the time or the load. It must grow by at least `width`
//! with every step, so that partial routes are complete once their cell of that width is reached.
//! Shorter steps are stretched to the width. A route leaves a customer once and gains no more than
//! what the shortest steps of all customers lack together, so with all limits moved by that much
//! every real route stays among those examined.
use crate::{charge, integer, list, price, set::Set, within, INF};
use serde_json::Value;
use std::collections::{HashMap, HashSet};

const SLOW: &str = "The evidence takes too long to check";
const WORK_LIMIT: u64 = 20_000_000_000;
const LABEL_LIMIT: usize = 6_000_000;
const TABLE_LIMIT: i64 = 20_000_000;
const FAR: i64 = INF / 2;
pub const MOST_CUSTOMERS: usize = 1000;
type Triples = Set<8>;
const MOST_TRIPLES: usize = 512;
/// A next customer, the growth of the position and the cost.
pub type Arc = (usize, i64, i64);

/// Everything about the routes of one kind of vehicle but neighbours and triples. Costs are reduced.
pub struct Network {
    pub base: i64,
    pub first: Vec<Arc>,
    pub arcs: Vec<Vec<Arc>>,
    /// Growth and cost of the way back.
    pub back: Vec<Option<(i64, i64)>>,
    pub early: Vec<i64>,
    pub late: Vec<i64>,
    pub end: i64,
    pub load: Vec<i64>,
    pub capacity: i64,
}

/// Prices by place in the list of customers.
pub struct Terms {
    pub scale: i64,
    pub pi: Vec<i64>,
    /// What an arc earns from sets, `n + 1` to a row with the depot last.
    pub crossing: Vec<i64>,
    /// The bound without the vehicles.
    pub total: i128,
    near: Vec<Vec<usize>>,
    member: Vec<Triples>,
    triple: Vec<i64>,
}

impl Terms {
    pub fn read(evidence: &Value, customers: &[i64], need: impl Fn(&[usize]) -> Result<i64, String>) -> Result<Self, String> {
        let n = customers.len();
        let place: HashMap<i64, usize> = customers.iter().enumerate().map(|(i, &v)| (v, i)).collect();
        let at = |v: &Value| place.get(&integer(v)?).copied().ok_or_else(|| "Unknown customer".to_string());
        let members = |listed: &Value| -> Result<Vec<usize>, String> {
            let chosen = list(listed)?.iter().map(at).collect::<Result<Vec<_>, _>>()?;
            if chosen.is_empty() || chosen.iter().collect::<HashSet<_>>().len() != chosen.len() {
                return Err("Malformed set of customers".into());
            }
            Ok(chosen)
        };
        let (mut pi, mut near) = (vec![None; n], vec![None; n]);
        for row in list(&evidence["pi"])? {
            if pi[at(&row[0])?].replace(price(&row[1])?).is_some() {
                return Err("A customer has two prices".into());
            }
        }
        for row in list(&evidence["near"])? {
            near[at(&row[0])?] = Some(list(&row[1])?.iter().map(at).collect::<Result<Vec<_>, _>>()?);
        }
        let pi = pi.into_iter().collect::<Option<Vec<i64>>>().ok_or("A customer has no price")?;
        let near = near.into_iter().collect::<Option<Vec<Vec<usize>>>>().ok_or("A customer has no neighbours")?;
        let mut total: i128 = pi.iter().map(|&x| i128::from(x)).sum();
        let mut crossing = vec![0i64; (n + 1) * (n + 1)];
        let cuts = list(&evidence["cuts"])?;
        if cuts.len() > 5000 {
            return Err("Too many cuts".into());
        }
        for row in cuts {
            let (chosen, y) = (members(&row[0])?, charge(&row[1])?);
            total += 2 * i128::from(y) * i128::from(need(&chosen)?);
            let mut inside = vec![false; n + 1];
            chosen.iter().for_each(|&i| inside[i] = true);
            for (i, row) in crossing.chunks_mut(n + 1).enumerate() {
                let side = inside[i];
                row.iter_mut().zip(&inside).for_each(|(c, &other)| *c += if other == side { 0 } else { y });
            }
        }
        let (mut member, mut triple) = (vec![Triples::EMPTY; n], Vec::new());
        for row in list(&evidence["triples"])? {
            let (chosen, y) = (members(&row[0])?, charge(&row[1])?);
            if chosen.len() != 3 || triple.len() == MOST_TRIPLES {
                return Err("Malformed triple".into());
            }
            chosen.iter().for_each(|&i| member[i] = member[i].with(triple.len()));
            triple.push(y);
            total -= i128::from(y);
        }
        Ok(Self { scale: crate::scale(evidence)?, pi, crossing, total, near, member, triple })
    }

    /// Reduced cost of an arc of the real length `length`. The depot has the number `n`.
    pub fn arc(&self, length: i64, from: usize, to: usize) -> Result<i64, String> {
        let n = self.pi.len();
        let price = if to == n { 0 } else { self.pi[to] };
        within(i128::from(self.scale) * i128::from(length) - i128::from(self.crossing[from * (n + 1) + to]) - i128::from(price))
    }

    /// With `step`, even customers are pickups of the delivery after them, and `step(i, k)` is the
    /// growth from any customer to any other. `work` adds up over the kinds of vehicles.
    pub fn no_cheap_route(&self, net: Network, width: i64, step: Option<&dyn Fn(usize, usize) -> i64>, work: &mut u64) -> Result<(), String> {
        match self.pi.len() {
            0..=128 => self.search::<2>(net, width, step, work),
            129..=256 => self.search::<4>(net, width, step, work),
            257..=512 => self.search::<8>(net, width, step, work),
            513..=1024 => self.search::<16>(net, width, step, work),
            _ => Err("Too many customers".into()),
        }
    }

    fn search<const W: usize>(&self, mut net: Network, width: i64, step: Option<&dyn Fn(usize, usize) -> i64>, work: &mut u64) -> Result<(), String> {
        let n = self.pi.len();
        // Positions stay far below the overflow of 64 bits.
        const LAST: i64 = 1 << 50;
        if !(1..=LAST).contains(&width) {
            return Err("The width of a cell must be positive".into());
        }
        let longest = net.arcs.iter().flatten().map(|a| a.1).chain(net.back.iter().flatten().map(|b| b.0)).chain(net.late.iter().copied()).chain([net.end]);
        if longest.into_iter().any(|v| v > LAST) || net.arcs.iter().flatten().any(|a| a.1 < 0) || net.early.iter().any(|&e| e < 0) {
            return Err("A time is out of range".into());
        }
        let slack: i64 = net.arcs.iter().filter_map(|l| l.iter().map(|a| a.1).min()).map(|g| (width - g).max(0)).sum();
        if slack > 0 {
            net.arcs.iter_mut().flatten().for_each(|a| a.1 = a.1.max(width));
            net.late.iter_mut().for_each(|v| *v += slack);
            net.end += slack;
        }
        let Network { base, first, arcs, back, early, late, end, load, capacity } = net;
        let cells = late.iter().max().copied().unwrap_or(0).max(0) / width + 1;
        if cells.saturating_mul(n as i64) > TABLE_LIMIT {
            return Err(SLOW.into());
        }
        let cells = cells as usize;
        let cell = |position: i64| (position / width) as usize;
        // Least cost of an end from a position in the cell or later, the next customer there, and the least with another next one.
        const NONE: u32 = u32::MAX;
        let mut home = vec![(INF, INF, NONE); cells * n];
        for c in (0..cells).rev() {
            let low = c as i64 * width;
            for j in 0..n {
                if c + 1 < cells && low + width <= early[j] {
                    home[c * n + j] = home[(c + 1) * n + j];
                    continue;
                }
                let at = low.max(early[j]);
                if at > late[j] {
                    continue;
                }
                let (mut best, mut second, mut after) = (INF, INF, NONE);
                if let Some((grows, cost)) = back[j].filter(|b| at + b.0 <= end) {
                    debug_assert!(grows >= 0);
                    best = cost;
                }
                *work += arcs[j].len() as u64;
                for &(k, grows, cost) in &arcs[j] {
                    let then = at + grows;
                    if then > late[k] {
                        continue;
                    }
                    let (a, b, turn) = home[cell(then.max(early[k])) * n + k];
                    let rest = if turn == j as u32 { b } else { a };
                    if rest >= FAR {
                        continue;
                    }
                    let value = cost + rest;
                    if value < best {
                        (second, best, after) = (best, value, k as u32);
                    } else if value < second {
                        second = value;
                    }
                }
                home[c * n + j] = (best, second, after);
            }
            if *work > WORK_LIMIT {
                return Err(SLOW.into());
            }
        }
        let near: Vec<Set<W>> = self.near.iter().map(|l| l.iter().fold(Set::EMPTY, |s, &c| s.with(c))).collect();
        #[derive(Clone, Copy)]
        struct Label<const W: usize> {
            at: i64,
            cost: i64,
            load: i64,
            j: usize,
            memory: Set<W>,
            odd: Triples,
            aboard: Set<W>,
        }
        let mut waiting: Vec<Vec<Label<W>>> = (0..cells).map(|_| Vec::new()).collect();
        for &(k, at, cost) in &first {
            if step.is_none() || k % 2 == 0 {
                let aboard = if step.is_none() { Set::EMPTY } else { Set::one(k) };
                waiting[cell(at)].push(Label { at, cost: base + cost, load: load[k], j: k, memory: Set::one(k), odd: self.member[k], aboard });
            }
        }
        type Known<const W: usize> = HashMap<Set<W>, Vec<(i64, i64, Set<W>, Triples)>>;
        let mut known: Vec<Known<W>> = (0..n).map(|_| HashMap::new()).collect();
        let (detour, mut kept) = (n as i64 + 1, 0);
        for c in 0..cells {
            let mut group = std::mem::take(&mut waiting[c]);
            group.sort_unstable_by_key(|l| (l.at, l.cost, l.load, l.j));
            for l in group {
                let j = l.j;
                // Drop it when an earlier one costs no more even if it pays for more triples, loads no more,
                // has the same requests on board and remembers no customer that this one forgot.
                let same = known[j].entry(l.aboard).or_default();
                let dropped = same.iter().any(|(cost, load, memory, odd)| {
                    *work += 1;
                    *cost <= l.cost && *load <= l.load && memory.part_of(&l.memory) && cost + odd.minus(&l.odd).sum(&self.triple) <= l.cost
                });
                if dropped {
                    continue;
                }
                same.push((l.cost, l.load, l.memory, l.odd));
                kept += 1;
                if l.aboard.is_empty() && back[j].is_some_and(|b| l.at + b.0 <= end && l.cost + b.1 < 0) {
                    return Err("A route costs less than its prices".into());
                }
                *work += arcs[j].len() as u64;
                if *work > WORK_LIMIT || kept > LABEL_LIMIT {
                    return Err(SLOW.into());
                }
                for &(k, grows, cost) in &arcs[j] {
                    let then = l.at + grows;
                    if then > late[k] || l.load + load[k] > capacity || l.memory.holds(k) {
                        continue;
                    }
                    let then = then.max(early[k]);
                    let rest = home[cell(then) * n + k].0;
                    if rest >= FAR || l.cost + cost + rest >= 0 {
                        continue;
                    }
                    let cost = l.cost + cost + l.odd.and(&self.member[k]).sum(&self.triple);
                    if cost + rest >= 0 {
                        continue;
                    }
                    let mut aboard = l.aboard;
                    if let Some(step) = step {
                        if aboard.holds(k & !1) == (k % 2 == 0) {
                            continue;
                        }
                        aboard = aboard.odd(&Set::one(k & !1));
                        // Rounded distances break the triangle inequality by one unit per stop at most.
                        if aboard.members().iter().any(|&p| then + step(k, p + 1) > late[p + 1] + detour) {
                            continue;
                        }
                    }
                    waiting[cell(then)].push(Label {
                        at: then, cost, load: l.load + load[k], j: k,
                        memory: l.memory.and(&near[k].with(j)).with(k), odd: l.odd.odd(&self.member[k]), aboard,
                    });
                }
            }
        }
        Ok(())
    }
}
