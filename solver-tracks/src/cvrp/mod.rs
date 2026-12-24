//! Capacitated vehicle routing in the CVRPLIB format, any number of routes. Distances are rounded
//! EUC_2D, or `EXPLICIT` as a symmetric `FULL_MATRIX`, for which points in the plane are fitted to
//! the distances. The searches use the points only to choose routes that lie close together.
//!
//! `hgs`: hybrid genetic search with SWAP* (Vidal 2022).
//! `sisr`: slack induction by string removals (Christiaens and Vanden Berghe 2020).
//! `mix`: the population of `hgs` begins with annealed plans of `sisr`, and some of its
//! new individuals are shaken members and not children.
//! `auto`: `hgs` or `sisr`. The population of `hgs` needs time that grows faster
//! than the number of customers, and `sisr` is better until it has it.
//!
//! Solution: one list per route with the node numbers of the input file, depot
//! left out. Evidence of a bound: `scale`, pairs `pi` of a node number and its
//! price, and `cuts` as pairs of a customer list and its price. Bounds from route
//! prices (`routes.rs`) also have `kind` and `near`, the neighbours of every node.
use crate::{util::{Clock, Rng}, Context, Outcome};
use serde_json::json;
use std::collections::HashSet;

mod bound;
mod charged;
mod hgs;
mod local;
mod pool;
mod price;
mod routes;
mod sisr;

pub const METHODS: &[&str] = &["auto", "hgs", "sisr", "mix"];

/// Node 0 is the depot, nodes `1..=n` are the customers in input order.
pub(crate) struct Problem {
    n: usize,
    capacity: i64,
    demand: Vec<i64>,
    xy: Vec<[f64; 2]>,
    matrix: Vec<i32>,
    label: Vec<u32>,
}

/// `auto` prefers the genetic search up to this many squared customers per second.
const CROSSOVER: f64 = 7000.0;
/// Shares of the time that is left for the first search and then for the bound.
const FIRST: f64 = 0.15;
const PRICING: f64 = 0.35;
/// The share for the bound where a proof is in reach, and up to how many customers that is.
const PROVING: f64 = 0.6;
const PROVABLE: usize = 250;
const MIX: hgs::Mix = hgs::Mix { starts: 8, share: 0.4, shaken: 0.3, steps: 1.0, heat: 5.0 };
/// The distance matrix is quadratic in memory.
const LARGEST: usize = 10_000;

impl Problem {
    #[inline]
    fn d(&self, a: usize, b: usize) -> i64 {
        i64::from(self.matrix[a * (self.n + 1) + b])
    }

    fn cost(&self, routes: &[Vec<u32>]) -> i64 {
        routes.iter().map(|r| self.route_cost(r)).sum()
    }

    fn route_cost(&self, route: &[u32]) -> i64 {
        let mut last = 0;
        let mut sum = 0;
        for &c in route {
            sum += self.d(last, c as usize);
            last = c as usize;
        }
        sum + self.d(last, 0)
    }

    /// The `k` nearest customers of every customer, nearest first. Entry 0 stays empty.
    fn nearest(&self, k: usize) -> Vec<Vec<u32>> {
        let mut lists = vec![Vec::new()];
        for a in 1..=self.n {
            let mut l: Vec<u32> = (1..=self.n as u32).filter(|&b| b as usize != a).collect();
            let key = |&b: &u32| (self.d(a, b as usize), b);
            if l.len() > k {
                l.select_nth_unstable_by_key(k, key);
                l.truncate(k);
            }
            l.sort_unstable_by_key(key);
            lists.push(l);
        }
        lists
    }
}

fn parse(data: &[u8]) -> Result<Problem, String> {
    let text = std::str::from_utf8(data).map_err(|_| "Input is not UTF-8 text")?;
    let (mut n, mut capacity) = (0usize, -1i64);
    let (mut coordinates, mut demands, mut depots) = (Vec::new(), Vec::new(), Vec::new());
    let (mut explicit, mut weights) = (false, Vec::new());
    let mut section = String::new();
    for line in text.lines().map(str::trim).filter(|l| !l.is_empty()) {
        if line.starts_with(|c: char| c.is_ascii_alphabetic()) {
            section.clear();
            let (key, value) = line.split_once(':').map_or((line, ""), |p| (p.0.trim(), p.1.trim()));
            match key {
                "EOF" => break,
                "TYPE" if value != "CVRP" => return Err(format!("Unsupported TYPE {value}")),
                "EDGE_WEIGHT_TYPE" if value == "EXPLICIT" => explicit = true,
                "EDGE_WEIGHT_TYPE" if value != "EUC_2D" => return Err(format!("Unsupported EDGE_WEIGHT_TYPE {value}")),
                "EDGE_WEIGHT_FORMAT" if value != "FULL_MATRIX" => return Err(format!("Unsupported EDGE_WEIGHT_FORMAT {value}")),
                "DISTANCE" | "SERVICE_TIME" | "VEHICLES" => return Err(format!("Unsupported restriction {key}")),
                "DIMENSION" => n = value.parse().map_err(|_| "Invalid DIMENSION")?,
                "CAPACITY" => capacity = value.parse().map_err(|_| "Invalid CAPACITY")?,
                _ if key.ends_with("_SECTION") => section = key.into(),
                _ => {}
            }
            continue;
        }
        let target = match section.as_str() {
            "NODE_COORD_SECTION" => &mut coordinates,
            "DEMAND_SECTION" => &mut demands,
            "DEPOT_SECTION" => &mut depots,
            "EDGE_WEIGHT_SECTION" => &mut weights,
            _ => continue,
        };
        for token in line.split_whitespace() {
            let v: f64 = token.parse().map_err(|_| format!("Invalid number {token}"))?;
            if v.is_nan() || v.abs() > 2e8 {
                return Err(format!("Number out of range {token}"));
            }
            target.push(v);
        }
    }
    if n == 0 || n > LARGEST {
        return Err(format!("DIMENSION must lie in 1..={LARGEST}"));
    }
    if explicit {
        coordinates = fitted(n, &weights)?.iter().enumerate().flat_map(|(i, q)| [i as f64 + 1.0, q[0], q[1]]).collect();
    }
    if capacity < 0 || coordinates.len() != 3 * n || demands.len() != 2 * n {
        return Err("Missing CAPACITY, or sections that do not match DIMENSION".into());
    }
    depots.truncate(depots.iter().position(|&v| v == -1.0).unwrap_or(depots.len()));
    let [depot] = depots[..] else { return Err("Exactly one depot is supported".into()) };
    let index = |v: f64| (v.fract() == 0.0 && v >= 1.0 && v <= n as f64).then(|| v as usize - 1).ok_or("Invalid node number");
    let (mut points, mut loads) = (vec![None; n], vec![None; n]);
    for r in coordinates.chunks(3) {
        points[index(r[0])?] = Some([r[1], r[2]]);
    }
    for r in demands.chunks(2) {
        if r[1].fract() != 0.0 || r[1] < 0.0 {
            return Err("Demands must be non-negative integers".into());
        }
        loads[index(r[0])?] = Some(r[1] as i64);
    }
    let depot = index(depot)?;
    let order: Vec<usize> = std::iter::once(depot).chain((0..n).filter(|&i| i != depot)).collect();
    let xy = order.iter().map(|&i| points[i]).collect::<Option<Vec<_>>>().ok_or("A node has no coordinates")?;
    let demand = order.iter().map(|&i| loads[i]).collect::<Option<Vec<_>>>().ok_or("A node has no demand")?;
    if demand[0] != 0 {
        return Err("The depot has a demand".into());
    }
    if demand.iter().any(|&q| q > capacity) {
        return Err("A demand exceeds the capacity".into());
    }
    let mut matrix = Vec::with_capacity(n * n);
    for &a in order.iter().filter(|_| explicit) {
        matrix.extend(order.iter().map(|&b| weights[a * n + b] as i32));
    }
    for a in xy.iter().filter(|_| !explicit) {
        matrix.extend(xy.iter().map(|b: &[f64; 2]| {
            let (x, y) = (a[0] - b[0], a[1] - b[1]);
            ((x * x + y * y).sqrt() + 0.5) as i32
        }));
    }
    let label = order.iter().map(|&i| i as u32 + 1).collect();
    Ok(Problem { n: n - 1, capacity, demand, xy, matrix, label })
}

/// Points in the plane whose distances come close to a matrix, by classical scaling (Torgerson 1952):
/// the two largest eigenvectors of the centred squares, found by repeated multiplication.
fn fitted(n: usize, weights: &[f64]) -> Result<Vec<[f64; 2]>, String> {
    if weights.len() != n * n || n > 2000 {
        return Err("The matrix of distances does not match DIMENSION, or has more than 2000 rows".into());
    }
    if (0..n).any(|i| (0..n).any(|j| {
        let d = weights[i * n + j];
        d.fract() != 0.0 || !(0.0..=1e8).contains(&d) || d != weights[j * n + i] || i == j && d != 0.0
    })) {
        return Err("Distances must be symmetric integers from 0 to 100000000 with zeros on the diagonal".into());
    }
    let mean: Vec<f64> = weights.chunks(n).map(|r| r.iter().map(|d| d * d).sum::<f64>() / n as f64).collect();
    let all = mean.iter().sum::<f64>() / n as f64;
    let mut form: Vec<f64> = (0..n * n).map(|k| -0.5 * (weights[k] * weights[k] - mean[k / n] - mean[k % n] + all)).collect();
    let (mut points, mut rng) = (vec![[0.0; 2]; n], Rng::new(1));
    for axis in 0..2 {
        let mut v: Vec<f64> = (0..n).map(|_| rng.unit() - 0.5).collect();
        let mut size = 0.0;
        for _ in 0..60 {
            let next: Vec<f64> = form.chunks(n).map(|r| r.iter().zip(&v).map(|(a, b)| a * b).sum()).collect();
            size = next.iter().map(|x| x * x).sum::<f64>().sqrt();
            if size < 1e-9 {
                break;
            }
            v = next.iter().map(|x| x / size).collect();
        }
        let value: f64 = form.chunks(n).zip(&v).map(|(r, a)| a * r.iter().zip(&v).map(|(x, b)| x * b).sum::<f64>()).sum();
        if size < 1e-9 || value <= 0.0 {
            break;
        }
        for i in 0..n {
            points[i][axis] = v[i] * value.sqrt();
            for j in 0..n {
                form[i * n + j] -= value * v[i] * v[j];
            }
        }
    }
    Ok(points)
}

/// Best feasible routes so far with their improvement trace.
pub(crate) struct Best {
    cost: i64,
    routes: Vec<Vec<u32>>,
    trace: Vec<(f64, f64)>,
    /// Routes of many good plans, one per customer set, the newest last. They start the column generation.
    pool: Vec<Vec<u32>>,
    pooled: HashSet<u64>,
}

impl Best {
    fn new(cost: i64, routes: &[Vec<u32>]) -> Self {
        Self { cost, routes: routes.to_vec(), trace: Vec::new(), pool: Vec::new(), pooled: HashSet::new() }
    }

    fn keep(&mut self, routes: &[Vec<u32>]) {
        if self.pool.len() > 200_000 {
            return;
        }
        for r in routes.iter().filter(|r| !r.is_empty()) {
            if self.pooled.insert(r.iter().fold(0, |h, &c| h ^ Rng::new(u64::from(c)).next_u64())) {
                self.pool.push(r.clone());
            }
        }
    }

    fn offer(&mut self, seconds: f64, cost: i64, routes: &[Vec<u32>]) -> bool {
        if cost >= self.cost {
            return false;
        }
        self.cost = cost;
        self.routes = routes.iter().filter(|r| !r.is_empty()).cloned().collect();
        if self.trace.last().is_some_and(|l| seconds < l.0 + 0.02) {
            self.trace.pop();
        }
        self.trace.push((seconds, cost as f64));
        true
    }
}

pub fn run(data: &[u8], context: &Context) -> Result<Outcome, String> {
    let method = context.method.as_deref().unwrap_or(METHODS[0]);
    let p = parse(data)?;
    let mut rng = Rng::new(context.seed);
    let single: Vec<Vec<u32>> = (1..=p.n as u32).map(|c| vec![c]).collect();
    let mut best = Best { cost: i64::MAX, routes: Vec::new(), trace: Vec::new(), pool: Vec::new(), pooled: HashSet::new() };
    best.offer(context.clock.elapsed(), p.cost(&single), &single);
    let mut stats = json!({});
    let mut proof = None;
    if p.n > 0 {
        let mix = (method == "mix").then_some(MIX);
        let genetic = method == "hgs" || mix.is_some() || method == "auto" && (p.n * p.n) as f64 <= CROSSOVER * 0.6 * context.clock.left();
        let mut memory = hgs::Memory::default();
        let mut search = |clock: &Clock, best: &mut Best| {
            let mut s = if genetic { hgs::run(&p, clock, &mut rng, best, &mut memory, mix) } else { sisr::run(&p, clock, &mut rng, best) };
            s["search"] = json!(if mix.is_some() { "mix" } else if genetic { "hgs" } else { "sisr" });
            s
        };
        let mut priced = None;
        if context.bound && p.n <= routes::LIMIT {
            // A short search gives the routes that the bound starts from. The bound comes in between
            // because it may prove that nothing is left to do.
            search(&context.clock.slice(FIRST), &mut best);
            priced = routes::ascend(&p, &mut best, &context.clock.slice(if p.n <= PROVABLE { PROVING } else { PRICING }));
        }
        if priced.as_ref().is_none_or(|b| b.value < best.cost) {
            let last = if context.bound && priced.is_none() && p.n <= bound::LIMIT { 0.95 } else { 1.0 };
            stats = search(&context.clock.slice(last), &mut best);
        }
        proof = match priced {
            Some(b) => {
                stats["bound"] = b.stats;
                Some((b.value, b.evidence))
            }
            None if context.bound => bound::ascend(&p, best.cost, &context.clock),
            None => None,
        };
    }
    let routes: Vec<Vec<u32>> =
        best.routes.iter().map(|r| r.iter().map(|&c| p.label[c as usize]).collect()).collect();
    let mut outcome = Outcome {
        method: method.into(),
        objective: Some(p.cost(&best.routes) as f64),
        solution: json!(routes),
        trace: best.trace,
        stats,
        ..Outcome::default()
    };
    if let Some((bound, evidence)) = proof {
        (outcome.bound, outcome.evidence) = (Some(bound as f64), evidence);
    }
    Ok(outcome)
}

#[cfg(test)]
mod tests;
