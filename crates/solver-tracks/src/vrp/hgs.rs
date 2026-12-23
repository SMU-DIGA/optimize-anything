//! Hybrid genetic search in the manner of Vidal et al. 2013 (Computers &
//! Operations Research 40(1)) and PyVRP (Wouda, Lan and Kool, INFORMS Journal on
//! Computing 2024): penalised load, time warp and duration, a selective route
//! exchange crossover (Nagata, Bräysy and Dullaert 2010), local search, repair, and
//! survival by a biased fitness of cost rank and broken-pairs diversity.
//!
//! Simplifications: the exchanged routes are those around a random client and the
//! routes of the other parent that share most clients with them, no SWAP*, integer
//! penalties, and the result of `sisr` is a member of the first population.
use super::{local::Local, Best, Problem, Route, BARRED};
use crate::util::{Clock, Rng};
use serde_json::{json, Value};
use std::collections::VecDeque;

const GRANULAR: usize = 30;
const MINIMUM: usize = 25;
const GENERATION: usize = 40;
const ELITE: usize = 4;
const CLOSE: usize = 5;
const TARGET: f64 = 0.4; // share of local optima that respect one restriction
const PERIOD: usize = 50; // children between two changes of the penalties
const PATIENCE: usize = 20_000;
const OPENING: f64 = 0.1; // largest share of the time for the random first individuals

struct Individual {
    routes: Vec<Route>,
    next: Vec<u32>,
    prev: Vec<u32>,
    cost: i64,
    excess: (i64, i64),
    /// Broken-pairs distance to the others of its population, nearest first, with their ids.
    close: Vec<(f64, u64)>,
    id: u64,
    fitness: f64,
}

impl Individual {
    fn new(p: &Problem, local: &Local, id: u64) -> Self {
        let routes = local.routes();
        let (mut next, mut prev) = (vec![u32::MAX; p.nodes], vec![u32::MAX; p.nodes]);
        for (k, r) in &routes {
            let depot = p.kinds[*k].depot as u32;
            let mut last = depot;
            for &c in r {
                prev[c as usize] = last;
                if last != depot {
                    next[last as usize] = c;
                }
                last = c;
            }
            next[last as usize] = depot;
        }
        let missing = p.clients().any(|c| p.prize[c] == 0 && next[c] == u32::MAX);
        let mut cost = p.cost(&routes);
        if missing {
            cost += i64::from(BARRED) * 1000;
        }
        let excess = local.excess();
        let excess = (excess.0 + i64::from(missing || p.turned.is_some() && cost >= i64::from(BARRED)), excess.1);
        Individual { routes, next, prev, cost, excess, close: Vec::new(), id, fitness: 0.0 }
    }

    fn feasible(&self) -> bool {
        self.excess == (0, 0)
    }

    fn penalised(&self, price: (i64, i64)) -> i64 {
        self.cost + price.0 * self.excess.0 + price.1 * self.excess.1
    }

    fn distance(&self, o: &Self, p: &Problem) -> f64 {
        let broken: usize = p.clients().map(|c| usize::from(self.next[c] != o.next[c]) + usize::from(self.prev[c] != o.prev[c])).sum();
        broken as f64 / (2 * p.n()) as f64
    }

    fn crowding(&self) -> f64 {
        let k = self.close.len().min(CLOSE);
        self.close[..k].iter().map(|c| c.0).sum::<f64>() / k.max(1) as f64
    }
}

/// Members in order of penalised cost.
#[derive(Default)]
struct Population(Vec<Individual>);

impl Population {
    fn add(&mut self, p: &Problem, mut new: Individual, price: (i64, i64)) {
        for o in &mut self.0 {
            let d = new.distance(o, p);
            for (list, id) in [(&mut o.close, new.id), (&mut new.close, o.id)] {
                let at = list.partition_point(|c| c.0 < d);
                list.insert(at, (d, id));
            }
        }
        let value = new.penalised(price);
        let at = self.0.partition_point(|o| o.penalised(price) < value);
        self.0.insert(at, new);
        if self.0.len() > MINIMUM + GENERATION {
            while self.0.len() > MINIMUM {
                self.rate();
                // Clones go first, then the worst fitness. The best individual always stays.
                let worst = (1..self.0.len()).max_by(|&a, &b| {
                    let key = |i: usize| (self.0[i].close[0].0 <= 0.0, self.0[i].fitness);
                    let (x, y) = (key(a), key(b));
                    x.0.cmp(&y.0).then(x.1.total_cmp(&y.1))
                });
                let gone = self.0.remove(worst.unwrap_or(0)).id;
                self.0.iter_mut().for_each(|o| o.close.retain(|c| c.1 != gone));
            }
        }
        self.rate();
    }

    fn rate(&mut self) {
        let size = self.0.len();
        let mut order: Vec<(f64, usize)> = self.0.iter().enumerate().map(|(i, o)| (-o.crowding(), i)).collect();
        order.sort_by(|a, b| a.0.total_cmp(&b.0).then(a.1.cmp(&b.1)));
        let last = (size.max(2) - 1) as f64;
        let weight = if size <= ELITE { 0.0 } else { 1.0 - ELITE as f64 / size as f64 };
        for (rank, &(_, i)) in order.iter().enumerate() {
            self.0[i].fitness = i as f64 / last + weight * rank as f64 / last;
        }
    }
}

/// Clients in random order, cut into routes that the vehicles can carry.
pub(super) fn scatter(p: &Problem, slots: &[usize], rng: &mut Rng) -> Vec<Route> {
    let mut order: Vec<u32> = p.clients().map(|c| c as u32).collect();
    rng.shuffle(&mut order);
    let mut vehicles: Vec<usize> = slots.iter().enumerate().flat_map(|(k, &s)| std::iter::repeat_n(k, s)).collect();
    rng.shuffle(&mut vehicles);
    let mut routes = Vec::new();
    let mut load = [0; 2];
    let mut at = 0;
    routes.push((vehicles[0], Vec::new()));
    for c in order {
        let k = vehicles[at];
        let q = p.demand[c as usize];
        if p.allowed[c as usize] >> k & 1 == 0 {
            continue; // the local search finds a place
        }
        if (load[0] + q[0]).max(load[1] + q[1]) > p.kinds[k].capacity && at + 1 < vehicles.len() {
            at += 1;
            load = [0; 2];
            routes.push((vehicles[at], Vec::new()));
            if p.allowed[c as usize] >> vehicles[at] & 1 == 0 {
                continue;
            }
        }
        load = [load[0] + q[0], load[1] + q[1]];
        routes[at].1.push(c);
    }
    if p.turned.is_some() {
        routes.iter_mut().for_each(|r| r.1.sort_by_key(|&c| p.demand[c as usize][1] > 0));
    }
    routes
}

/// `a` with the routes around a random client replaced by similar routes of `b`,
/// and the number of unchanged routes, which come first.
fn exchange(p: &Problem, near: &[Vec<u32>], slots: &[usize], a: &Individual, b: &Individual, rng: &mut Rng) -> (Vec<Route>, usize) {
    let owner = |i: &Individual| {
        let mut of = vec![u32::MAX; p.nodes];
        i.routes.iter().enumerate().for_each(|(r, route)| route.1.iter().for_each(|&c| of[c as usize] = r as u32));
        of
    };
    let (in_a, in_b) = (owner(a), owner(b));
    let count = 1 + rng.below((a.routes.len().min(b.routes.len()) / 2).max(1));
    let mut gone = vec![false; a.routes.len()];
    let mut taken = Vec::new();
    let mut frontier = vec![(p.depots + rng.below(p.n())) as u32];
    let mut next = 0;
    // Routes of near clients, and of clients near to those, until enough are found.
    while taken.len() < count && next < frontier.len() && next < 60 {
        let c = frontier[next];
        next += 1;
        for &o in std::iter::once(&c).chain(near[c as usize].iter().take(15)) {
            let r = in_a[o as usize];
            if r != u32::MAX && taken.len() < count && !std::mem::replace(&mut gone[r as usize], true) {
                taken.push(r as usize);
                frontier.extend(a.routes[r as usize].1.iter().take(3));
            }
        }
    }
    let mut shared = vec![0u32; b.routes.len()];
    let mut size = 0;
    for &r in &taken {
        for &c in &a.routes[r].1 {
            size += 1;
            if in_b[c as usize] != u32::MAX {
                shared[in_b[c as usize] as usize] += 1;
            }
        }
    }
    let mut used = vec![0; p.kinds.len()];
    let mut kept = vec![false; p.nodes];
    let mut child: Vec<Route> = Vec::new();
    for (_, route) in a.routes.iter().enumerate().filter(|r| !gone[r.0]) {
        used[route.0] += 1;
        route.1.iter().for_each(|&c| kept[c as usize] = true);
        child.push(route.clone());
    }
    let unchanged = child.len();
    let mut order: Vec<usize> = (0..b.routes.len()).filter(|&r| shared[r] > 0).collect();
    order.sort_by_key(|&r| std::cmp::Reverse((u64::from(shared[r]) << 32) / b.routes[r].1.len() as u64 * u64::from(shared[r])));
    let mut covered = 0;
    for &r in order.iter().take(taken.len()) {
        let (k, route) = &b.routes[r];
        if used[*k] >= slots[*k] || covered >= size {
            continue;
        }
        let rest: Vec<u32> = route.iter().copied().filter(|&c| !std::mem::replace(&mut kept[c as usize], true)).collect();
        covered += rest.len();
        if !rest.is_empty() {
            used[*k] += 1;
            child.push((*k, rest));
        }
    }
    (child, unchanged)
}

pub fn run(p: &Problem, clock: &Clock, rng: &mut Rng, best: &mut Best) -> Value {
    let near = p.nearest(GRANULAR, |a, b| p.proximity(a, b));
    let mut both: Vec<Vec<u32>> = near.clone();
    for (a, list) in near.iter().enumerate() {
        for &b in list {
            if !both[b as usize].contains(&(a as u32)) {
                both[b as usize].push(a as u32);
            }
        }
    }
    let load = (0..2).map(|i| p.demand.iter().map(|q| q[i]).sum::<i64>()).max().unwrap_or(0) as f64;
    let mut known = vec![0; p.kinds.len()];
    best.routes.iter().for_each(|r| known[r.0] += 1);
    let total: usize = known.iter().sum();
    let slots: Vec<usize> = p.kinds.iter().zip(&known).map(|(k, &used)| {
        let need = (1.3 * load / k.capacity.max(1) as f64).ceil() as usize + 3;
        let some = if total > 0 { (used * 5 / 4 + 5).max(need.min(total)) } else { need };
        some.min(p.n()).min(k.vehicles.len())
    }).collect();
    let mut local = Local::new(p, &both, &slots);
    let arcs: i64 = p.clients().map(|c| near[c].first().map_or(0, |&o| p.d(c, o as usize).min(p.d(o as usize, c)))).sum::<i64>() / p.n() as i64;
    let unit = p.kinds.iter().map(|k| k.unit).max().unwrap_or(1).max(1);
    let mean = (p.demand.iter().map(|q| q[0].max(q[1])).sum::<i64>() / p.n() as i64).max(1);
    let mut price = ((3 * arcs * unit / mean).max(1), unit);
    let (mut good, mut bad) = (Population::default(), Population::default());
    let mut history = [VecDeque::from([false; 100]), VecDeque::from([false; 100])];
    history.iter_mut().for_each(|h| (0..100).for_each(|i| h[i] = (i as f64) < TARGET * 100.0));
    let (mut rounds, mut stale, mut fresh, mut restarts, mut id) = (0usize, 0usize, 0usize, 0usize, 0u64);
    let stop = || clock.over();
    let mut opening = clock.slice(OPENING);
    let mut given = (!best.routes.is_empty()).then(|| best.routes.clone());
    while !clock.over() {
        let (child, kept) = if let Some(routes) = given.take() {
            (routes, 0)
        } else if good.0.len() + bad.0.len() < 2 || fresh < MINIMUM && !opening.over() {
            fresh += 1;
            (scatter(p, &slots, rng), 0)
        } else {
            let mut pick = || {
                let mut one = || {
                    let i = rng.below(good.0.len() + bad.0.len());
                    good.0.get(i).unwrap_or_else(|| &bad.0[i - good.0.len()])
                };
                let (a, b) = (one(), one());
                if a.fitness < b.fitness { a } else { b }
            };
            let first = pick();
            let mut second = pick();
            for _ in 0..20 {
                if second.id != first.id {
                    break;
                }
                second = pick();
            }
            exchange(p, &near, &slots, first, second, rng)
        };
        (local.load_price, local.time_price) = price;
        local.load(&child, |r| r >= kept);
        local.complete(rng);
        local.run(rng, &stop);
        id += 1;
        let new = Individual::new(p, &local, id);
        for (h, fits) in history.iter_mut().zip([new.excess.0 == 0, new.excess.1 == 0]) {
            h.pop_front();
            h.push_back(fits);
        }
        let mut improved = false;
        if new.feasible() {
            improved = best.offer(clock.elapsed(), new.cost, new.routes.iter().cloned());
            good.add(p, new, price);
        } else {
            let routes = (rng.below(2) == 0).then(|| new.routes.clone());
            bad.add(p, new, price);
            let broken = local.late_or_full();
            if let Some(routes) = routes.filter(|_| !clock.over()) {
                (local.load_price, local.time_price) = (price.0 * 12, price.1 * 12);
                local.load(&routes, |r| broken[r]);
                local.complete(rng);
                local.run(rng, &stop);
                id += 1;
                let new = Individual::new(p, &local, id);
                if new.feasible() {
                    improved = best.offer(clock.elapsed(), new.cost, new.routes.iter().cloned());
                    good.add(p, new, price);
                }
            }
        }
        rounds += 1;
        stale = if improved { 0 } else { stale + 1 };
        if rounds % PERIOD == 0 {
            for (value, h) in [&mut price.0, &mut price.1].into_iter().zip(&history) {
                let share = h.iter().filter(|&&f| f).count() as f64 / h.len() as f64;
                if share < TARGET - 0.05 {
                    *value = (*value * 6 / 5 + 1).min(1 << 36);
                } else if share > TARGET + 0.05 {
                    *value = (*value * 17 / 20).max(1);
                }
            }
            bad.0.sort_by_key(|o| o.penalised(price));
            bad.rate();
        }
        if stale >= PATIENCE {
            (good, bad) = Default::default();
            (stale, fresh) = (0, 0);
            opening = clock.slice(OPENING);
            restarts += 1;
        }
    }
    json!({"iterations": rounds, "restarts": restarts, "load_price": price.0, "time_price": price.1, "good": good.0.len()})
}
