//! Capacitated vehicle routing in the CVRPLIB format, rounded EUC_2D, any number of routes.
//!
//! `hgs`: hybrid genetic search with SWAP* (Vidal 2022).
//! `sisr`: slack induction by string removals (Christiaens and Vanden Berghe 2020).
//! `auto`: one of the two. The population of `hgs` needs time that grows faster
//! than the number of customers, and `sisr` is better until it has it.
//!
//! Solution: one list per route with the node numbers of the input file, depot
//! left out. Evidence of a bound: `scale`, pairs `pi` of a node number and its
//! price, and `cuts` as pairs of a customer list and its price.
use crate::{util::Rng, Context, Outcome};
use serde_json::json;

mod bound;
mod hgs;
mod local;
mod sisr;

pub const METHODS: &[&str] = &["auto", "hgs", "sisr"];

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
    let mut section = String::new();
    for line in text.lines().map(str::trim).filter(|l| !l.is_empty()) {
        if line.starts_with(|c: char| c.is_ascii_alphabetic()) {
            section.clear();
            let (key, value) = line.split_once(':').map_or((line, ""), |p| (p.0.trim(), p.1.trim()));
            match key {
                "EOF" => break,
                "TYPE" if value != "CVRP" => return Err(format!("Unsupported TYPE {value}")),
                "EDGE_WEIGHT_TYPE" if value != "EUC_2D" => return Err(format!("Unsupported EDGE_WEIGHT_TYPE {value}")),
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
    for a in &xy {
        matrix.extend(xy.iter().map(|b: &[f64; 2]| {
            let (x, y) = (a[0] - b[0], a[1] - b[1]);
            ((x * x + y * y).sqrt() + 0.5) as i32
        }));
    }
    let label = order.iter().map(|&i| i as u32 + 1).collect();
    Ok(Problem { n: n - 1, capacity, demand, xy, matrix, label })
}

/// Best feasible routes so far with their improvement trace.
pub(crate) struct Best {
    cost: i64,
    routes: Vec<Vec<u32>>,
    trace: Vec<(f64, f64)>,
}

impl Best {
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
    let mut best = Best { cost: i64::MAX, routes: Vec::new(), trace: Vec::new() };
    best.offer(context.clock.elapsed(), p.cost(&single), &single);
    let mut stats = json!({});
    let mut proof = None;
    if p.n > 0 {
        // The rest of the time goes to the bound, which needs a good upper estimate.
        let clock = context.clock.slice(if p.n <= bound::LIMIT { 0.95 } else { 1.0 });
        let genetic = method == "hgs" || method == "auto" && (p.n * p.n) as f64 <= CROSSOVER * clock.left();
        stats = if genetic { hgs::run(&p, &clock, &mut rng, &mut best) } else { sisr::run(&p, &clock, &mut rng, &mut best) };
        stats["search"] = json!(if genetic { "hgs" } else { "sisr" });
        proof = bound::ascend(&p, best.cost, &context.clock);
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
