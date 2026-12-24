//! Hybrid genetic search HGS-CVRP (Vidal, Computers & Operations Research 2022):
//! giant tours, OX crossover, the linear Split of Vidal 2016, local search with
//! SWAP*, adaptive overload penalty, repair, and survival by a biased fitness of
//! cost rank and broken-pairs diversity.
//!
//! Simplifications: integer penalties, no duration limits, fewer random first
//! individuals when they would take more than 5 % of the time, and Split puts the
//! customers beyond the last available route into that route, which the local
//! search then repairs. The published version splits again with a fleet limit.
use super::{local::Local, sisr, Best, Problem};
use crate::util::{Clock, Rng};
use serde_json::{json, Value};
use std::collections::VecDeque;

const GRANULAR: usize = 20;
const MINIMUM: usize = 25;
const GENERATION: usize = 40;
const ELITE: usize = 4;
const CLOSE: usize = 5;
const TARGET: f64 = 0.2; // share of feasible local optima
const PATIENCE: usize = 20_000;
const OPENING: f64 = 0.05; // largest share of the time for the random first individuals

/// How `mix` brings string removals into the population.
#[derive(Clone, Copy)]
pub struct Mix {
    /// Members that come from annealing runs of their own, and the share of the time for all of them.
    pub starts: usize,
    pub share: f64,
    /// Probability that a new individual is a shaken feasible member and not a child of two.
    pub shaken: f64,
    /// Steps of a shake per customer, and its first temperature over the last one.
    pub steps: f64,
    pub heat: f64,
}

struct Individual {
    giant: Vec<u32>,
    routes: Vec<Vec<u32>>,
    next: Vec<u32>,
    prev: Vec<u32>,
    cost: i64,
    excess: i64,
    /// Broken-pairs distance to the others of its population, nearest first, with their ids.
    close: Vec<(f64, u64)>,
    id: u64,
    fitness: f64,
}

impl Individual {
    fn new(p: &Problem, routes: Vec<Vec<u32>>, id: u64) -> Self {
        let (mut next, mut prev) = (vec![0; p.n + 1], vec![0; p.n + 1]);
        let mut excess = 0;
        for r in &routes {
            excess += (r.iter().map(|&c| p.demand[c as usize]).sum::<i64>() - p.capacity).max(0);
            for w in r.windows(2) {
                next[w[0] as usize] = w[1];
                prev[w[1] as usize] = w[0];
            }
        }
        let cost = p.cost(&routes);
        Individual { giant: routes.concat(), routes, next, prev, cost, excess, close: Vec::new(), id, fitness: 0.0 }
    }

    fn penalised(&self, penalty: i64) -> i64 {
        self.cost + penalty * self.excess
    }

    fn distance(&self, o: &Self) -> f64 {
        let mut broken = 0;
        for c in 1..self.next.len() {
            let (a, b) = (self.next[c], self.prev[c]);
            broken += usize::from(a != o.next[c] && a != o.prev[c]);
            broken += usize::from(b == 0 && o.prev[c] != 0 && o.next[c] != 0);
        }
        broken as f64 / (self.next.len() - 1) as f64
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
    fn add(&mut self, mut new: Individual, penalty: i64) {
        for o in &mut self.0 {
            let d = new.distance(o);
            for (list, id) in [(&mut o.close, new.id), (&mut new.close, o.id)] {
                let at = list.partition_point(|c| c.0 < d);
                list.insert(at, (d, id));
            }
        }
        let value = new.penalised(penalty);
        let at = self.0.partition_point(|o| o.penalised(penalty) < value);
        self.0.insert(at, new);
        if self.0.len() > MINIMUM + GENERATION {
            while self.0.len() > MINIMUM {
                self.rate();
                // Clones go first, then the worst fitness. The best individual always stays.
                let worst = (1..self.0.len()).max_by(|&a, &b| {
                    let key = |i: usize| (self.0[i].crowding() <= 0.0, self.0[i].fitness);
                    let (x, y) = (key(a), key(b));
                    x.0.cmp(&y.0).then(x.1.total_cmp(&y.1))
                });
                let gone = self.0.remove(worst.unwrap_or(0)).id;
                self.0.iter_mut().for_each(|o| o.close.retain(|c| c.1 != gone));
            }
        }
    }

    fn rate(&mut self) {
        let size = self.0.len();
        let mut order: Vec<(f64, usize)> = self.0.iter().enumerate().map(|(i, o)| (-o.crowding(), i)).collect();
        order.sort_by(|a, b| a.0.total_cmp(&b.0).then(a.1.cmp(&b.1)));
        let last = (size.max(2) - 1) as f64;
        for (rank, &(_, i)) in order.iter().enumerate() {
            let weight = if size <= ELITE { 0.0 } else { 1.0 - ELITE as f64 / size as f64 };
            self.0[i].fitness = i as f64 / last + weight * rank as f64 / last;
        }
    }

    fn sort(&mut self, penalty: i64) {
        self.0.sort_by_key(|o| o.penalised(penalty));
    }
}

/// Splits a giant tour into routes of least cost with penalised overload. The queue holds the undominated predecessors
/// (Vidal 2016), so the time is linear.
fn split(p: &Problem, giant: &[u32], fleet: usize, penalty: i64) -> Vec<Vec<u32>> {
    let n = giant.len();
    let (mut load, mut path) = (vec![0i64; n + 1], vec![0i64; n + 1]);
    for i in 1..=n {
        let c = giant[i - 1] as usize;
        load[i] = load[i - 1] + p.demand[c];
        path[i] = path[i - 1] + if i > 1 { p.d(giant[i - 2] as usize, c) } else { 0 };
    }
    let home = |i: usize| p.d(0, giant[i - 1] as usize);
    // Cost of a route over positions i + 1 ..= j.
    let route = |i: usize, j: usize| {
        home(i + 1) + path[j] - path[i + 1] + home(j) + penalty * (load[j] - load[i] - p.capacity).max(0)
    };
    let mut value = vec![0i64; n + 1];
    let mut from = vec![0usize; n + 1];
    let start = |value: &[i64], i: usize| value[i] + home(i + 1) - path[i + 1];
    let mut queue = VecDeque::from([0usize]);
    for j in 1..=n {
        let front = queue[0];
        (value[j], from[j]) = (value[front] + route(front, j), front);
        if j == n {
            break;
        }
        // j replaces a predecessor that is no better even without any penalty, and
        // is left out when the last one stays better with the penalty of its larger load.
        let mine = start(&value, j);
        let last = queue[queue.len() - 1];
        if start(&value, last) + penalty * (load[j] - load[last]) > mine {
            while queue.back().is_some_and(|&b| start(&value, b) >= mine) {
                queue.pop_back();
            }
            queue.push_back(j);
        }
        while queue.len() > 1 {
            let (a, b) = (queue[0], queue[1]);
            if value[a] + route(a, j + 1) >= value[b] + route(b, j + 1) {
                queue.pop_front();
            } else {
                break;
            }
        }
    }
    let mut routes = Vec::new();
    let mut j = n;
    while j > 0 {
        routes.push(giant[from[j]..j].to_vec());
        j = from[j];
    }
    routes.reverse();
    if routes.len() > fleet {
        let rest = routes.split_off(fleet).concat();
        routes[fleet - 1].extend(rest);
    }
    routes
}

/// Order crossover on the giant tours.
fn crossover(a: &[u32], b: &[u32], rng: &mut Rng) -> Vec<u32> {
    let n = a.len();
    let (start, len) = (rng.below(n), 1 + rng.below(n));
    let mut child = vec![0; n];
    let mut used = vec![false; n + 1];
    for i in (start..start + len).map(|i| i % n) {
        child[i] = a[i];
        used[a[i] as usize] = true;
    }
    let end = start + len;
    let mut at = end;
    for i in 0..n {
        let c = b[(end + i) % n];
        if !used[c as usize] {
            child[at % n] = c;
            at += 1;
        }
    }
    child
}

/// What a run leaves to the next one on the same problem.
#[derive(Default)]
pub struct Memory {
    good: Population,
    bad: Population,
    penalty: i64,
    fresh: usize,
    id: u64,
}

pub fn run(p: &Problem, clock: &Clock, rng: &mut Rng, best: &mut Best, memory: &mut Memory, mix: Option<Mix>) -> Value {
    let n = p.n;
    let near = p.nearest(GRANULAR);
    // Symmetric granular neighbourhoods, as in the published code.
    let mut both: Vec<Vec<u32>> = near.clone();
    for (a, list) in near.iter().enumerate() {
        for &b in list {
            if !both[b as usize].contains(&(a as u32)) {
                both[b as usize].push(a as u32);
            }
        }
    }
    let total: i64 = p.demand.iter().sum();
    let fleet = ((1.3 * total as f64 / p.capacity.max(1) as f64).ceil() as usize + 3).min(n);
    let widest = (0..=n).map(|c| p.d(0, c)).max().unwrap_or(1);
    let heaviest = p.demand.iter().copied().max().unwrap_or(1).max(1);
    let Memory { mut good, mut bad, mut penalty, mut fresh, mut id } = std::mem::take(memory);
    if penalty == 0 {
        penalty = (widest / heaviest).clamp(1, 1000);
    }
    let mut local = Local::new(p, &both, fleet, penalty);
    let mut history: VecDeque<bool> = VecDeque::from(vec![true, false, false, false, false].repeat(20));
    let (mut rounds, mut stale, mut restarts) = (0usize, 0usize, 0usize);
    let stop = || clock.over();
    let mut opening = clock.slice(OPENING);
    let ground = mix.map(|_| sisr::Ground::new(p));
    let (mut shakes, mut wins) = (0usize, 0usize);
    if let Some(m) = mix.filter(|_| id == 0) {
        let whole = clock.slice(m.share);
        for k in 0..m.starts {
            let single: Vec<Vec<u32>> = (1..=n as u32).map(|c| vec![c]).collect();
            let mut own = Best::new(p.cost(&single), &single);
            sisr::run(p, &whole.slice(1.0 / (m.starts - k) as f64), rng, &mut own);
            best.offer(clock.elapsed(), own.cost, &own.routes);
            best.keep(&own.routes);
            id += 1;
            good.add(Individual::new(p, own.routes, id), penalty);
        }
        opening = clock.slice(OPENING);
    }
    while !clock.over() {
        let mut shaken = None;
        if let (Some(m), Some(ground)) = (mix, &ground) {
            if fresh >= 4 && good.0.len() > 1 && rng.unit() < m.shaken {
                good.rate();
                let (a, b) = (rng.below(good.0.len()), rng.below(good.0.len()));
                let i = if good.0[a].fitness < good.0[b].fitness { a } else { b };
                let routes = good.0[i].routes.clone();
                shaken = Some(sisr::shake(p, ground, &routes, (m.steps * n as f64) as usize, m.heat, rng));
            }
        }
        let is_shaken = shaken.is_some();
        let giant = if is_shaken {
            Vec::new()
        } else if fresh < 4 * MINIMUM && (fresh < 4 || !opening.over()) {
            fresh += 1;
            let mut g: Vec<u32> = (1..=n as u32).collect();
            rng.shuffle(&mut g);
            g
        } else {
            good.rate();
            bad.rate();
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
            let (a, b) = (first.giant.clone(), second.giant.clone());
            crossover(&a, &b, rng)
        };
        local.penalty = penalty;
        match shaken {
            // The local search has a fixed fleet, so rare plans with more routes go through Split.
            Some(routes) if routes.len() <= fleet => local.load(&routes),
            Some(routes) => local.load(&split(p, &routes.concat(), fleet, penalty)),
            None => local.load(&split(p, &giant, fleet, penalty)),
        }
        local.run(rng, &stop);
        id += 1;
        let new = Individual::new(p, local.routes(), id);
        let feasible = new.excess == 0;
        history.pop_front();
        history.push_back(feasible);
        let mut improved = feasible && best.offer(clock.elapsed(), new.cost, &new.routes);
        if feasible {
            best.keep(&new.routes);
            good.add(new, penalty);
        } else {
            let routes = (rng.below(2) == 0).then(|| new.routes.clone());
            bad.add(new, penalty);
            if let Some(routes) = routes.filter(|_| !clock.over()) {
                local.penalty = penalty * 10;
                local.load(&routes);
                local.run(rng, &stop);
                id += 1;
                let new = Individual::new(p, local.routes(), id);
                if new.excess == 0 {
                    improved |= best.offer(clock.elapsed(), new.cost, &new.routes);
                    good.add(new, penalty);
                }
            }
        }
        shakes += usize::from(is_shaken);
        wins += usize::from(is_shaken && improved);
        rounds += 1;
        stale = if improved { 0 } else { stale + 1 };
        if rounds % 100 == 0 {
            let share = history.iter().filter(|&&f| f).count() as f64 / history.len() as f64;
            if share < TARGET - 0.05 {
                penalty = (penalty * 6 / 5 + 1).min(100_000);
            } else if share > TARGET + 0.05 {
                penalty = (penalty * 17 / 20).max(1);
            }
            bad.sort(penalty);
        }
        if stale >= PATIENCE {
            (good, bad) = Default::default();
            (stale, fresh) = (0, 0);
            opening = clock.slice(OPENING);
            restarts += 1;
        }
    }
    *memory = Memory { good, bad, penalty, fresh, id };
    json!({"iterations": rounds, "restarts": restarts, "penalty": penalty, "shakes": shakes, "wins": wins})
}

#[cfg(test)]
pub(super) fn split_cost(p: &Problem, giant: &[u32], penalty: i64) -> i64 {
    let routes = split(p, giant, giant.len(), penalty);
    routes.iter().map(|r| Individual::new(p, vec![r.clone()], 0).penalised(penalty)).sum()
}
