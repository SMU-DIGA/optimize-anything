//! Pickup and delivery with time windows in the VRPLIB format of type PDPTW,
//! least total distance with a limited fleet.
//!
//! `sisr`: slack induction by string removals (Christiaens and Vanden Berghe 2020)
//! with a set covering over the routes seen (Curtois et al. 2018, Sartori and Buriol 2020).
//! `auto`: the same, as no size or time limit was found where another method is better.
//!
//! Distances are 1000 times the Euclidean ones, rounded to the nearest integer.
//! The times of the file count 1000 each, and travel time equals distance.
//!
//! Solution: one list per route with the node numbers of the input file, depot left out.
use crate::{util::Rng, Context, Outcome};
use serde_json::json;

mod bound;
mod pool;
mod route;
mod sisr;

pub const METHODS: &[&str] = &["auto", "sisr"];

const SCALE: i64 = 1000;
/// The distance matrix is quadratic in memory.
const LARGEST: usize = 5000;
/// Share of the time for the bound, after the search.
const BOUND: f64 = 0.25;
const MOST_POOL: usize = 20_000;
/// Times stay below this, so that the sum of a few of them fits into `i32`.
const HORIZON: i64 = 500_000_000;
/// A detour of three distances stays below `route::NEVER`.
const FARTHEST: i64 = 130_000_000;

#[derive(Clone, Copy, Debug, PartialEq)]
pub(crate) struct Node {
    demand: i32,
    early: i32,
    late: i32,
    service: i32,
}

/// Node 0 is the depot. Request `r` has pickup `2r + 1` and delivery `2r + 2`.
pub(crate) struct Problem {
    requests: usize,
    vehicles: usize,
    capacity: i32,
    node: Vec<Node>,
    matrix: Vec<i32>,
    label: Vec<u32>,
}

#[inline]
fn request(node: u32) -> usize {
    (node as usize - 1) / 2
}

#[inline]
fn partner(node: u32) -> u32 {
    ((node - 1) ^ 1) + 1
}

/// 1000 times the root of `square`, to the nearest integer.
fn thousandfold(square: i64) -> i64 {
    let value = 4 * SCALE as i128 * SCALE as i128 * square as i128;
    let mut root = (value as f64).sqrt() as i128;
    while root * root > value {
        root -= 1;
    }
    while (root + 1) * (root + 1) <= value {
        root += 1;
    }
    ((root + 1) / 2) as i64
}

impl Problem {
    fn size(&self) -> usize {
        self.node.len()
    }

    #[inline]
    fn d(&self, a: u32, b: u32) -> i32 {
        self.matrix[a as usize * self.size() + b as usize]
    }

    #[inline]
    fn row(&self, a: u32) -> &[i32] {
        &self.matrix[a as usize * self.size()..][..self.size()]
    }

    /// The `k` nearest nodes of every node without depot and partner, nearest first. Entry 0 stays empty.
    fn nearest(&self, k: usize) -> Vec<Vec<u32>> {
        let mut lists = vec![Vec::new()];
        for a in 1..self.size() as u32 {
            let mut l: Vec<u32> = (1..self.size() as u32).filter(|&b| b != a && b != partner(a)).collect();
            l.sort_unstable_by_key(|&b| (self.d(a, b), b));
            l.truncate(k);
            lists.push(l);
        }
        lists
    }

    fn cost(&self, routes: &[Vec<u32>]) -> i64 {
        let leg = |a: u32, b: u32| i64::from(self.d(a, b));
        let inner = |r: &[u32]| r.windows(2).map(|w| leg(w[0], w[1])).sum::<i64>();
        routes.iter().filter(|r| !r.is_empty()).map(|r| leg(0, r[0]) + inner(r) + leg(r[r.len() - 1], 0)).sum()
    }
}

fn parse(data: &[u8]) -> Result<Problem, String> {
    let text = std::str::from_utf8(data).map_err(|_| "Input is not UTF-8 text")?;
    let (mut n, mut capacity, mut vehicles) = (0usize, -1i64, 0usize);
    let (mut coordinates, mut table, mut depots) = (Vec::new(), Vec::new(), Vec::new());
    let mut section = String::new();
    for line in text.lines().map(str::trim).filter(|l| !l.is_empty()) {
        if line.starts_with(|c: char| c.is_ascii_alphabetic()) {
            section.clear();
            let (key, value) = line.split_once(':').map_or((line, ""), |p| (p.0.trim(), p.1.trim()));
            match key {
                "EOF" => break,
                "NAME" | "COMMENT" => {}
                "TYPE" if value != "PDPTW" => return Err(format!("Unsupported TYPE {value}")),
                "EDGE_WEIGHT_TYPE" if value != "EUC_2D" => return Err(format!("Unsupported EDGE_WEIGHT_TYPE {value}")),
                "TYPE" | "EDGE_WEIGHT_TYPE" => {}
                "DIMENSION" => n = value.parse().map_err(|_| "Invalid DIMENSION")?,
                "CAPACITY" => capacity = value.parse().map_err(|_| "Invalid CAPACITY")?,
                "VEHICLES" => vehicles = value.parse().map_err(|_| "Invalid VEHICLES")?,
                "NODE_COORD_SECTION" | "PICKUP_AND_DELIVERY_SECTION" | "DEPOT_SECTION" => section = key.into(),
                _ => return Err(format!("Unsupported entry {key}")),
            }
            continue;
        }
        let target = match section.as_str() {
            "NODE_COORD_SECTION" => &mut coordinates,
            "PICKUP_AND_DELIVERY_SECTION" => &mut table,
            "DEPOT_SECTION" => &mut depots,
            _ => return Err("Data outside a section".into()),
        };
        for token in line.split_whitespace() {
            let v: i64 = token.parse().map_err(|_| format!("Only integers are supported, not {token}"))?;
            if v.abs() > 1_000_000_000 {
                return Err(format!("Number out of range {token}"));
            }
            target.push(v);
        }
    }
    if n == 0 || n > LARGEST {
        return Err(format!("DIMENSION must lie in 1..={LARGEST}"));
    }
    if !(0..=1_000_000_000).contains(&capacity) || coordinates.len() != 3 * n || table.len() != 7 * n {
        return Err("Missing CAPACITY, or sections that do not match DIMENSION".into());
    }
    let [depot, -1] = depots[..] else { return Err("Exactly one depot is supported".into()) };
    let index = |v: i64| (v >= 1 && v <= n as i64).then(|| v as usize - 1).ok_or("Invalid node number");
    let (mut points, mut rows) = (vec![None; n], vec![None; n]);
    for r in coordinates.chunks(3) {
        points[index(r[0])?] = Some([r[1], r[2]]);
    }
    for r in table.chunks(7) {
        rows[index(r[0])?] = Some(&r[1..]);
    }
    let depot = index(depot)?;
    let points = points.into_iter().collect::<Option<Vec<_>>>().ok_or("A node has no coordinates")?;
    let rows = rows.into_iter().collect::<Option<Vec<_>>>().ok_or("A node has no request")?;
    if rows[depot][0] != 0 || rows[depot][3..].iter().any(|&v| v != 0) {
        return Err("The depot has a request or a service time".into());
    }
    let mut order = vec![depot];
    for (i, r) in rows.iter().enumerate().filter(|&(i, r)| i != depot && r[4] == 0) {
        let j = index(r[5])?;
        let back = rows[j];
        if j == i || j == depot || back[4] != i as i64 + 1 || back[5] != 0 || r[0] <= 0 || back[0] != -r[0] {
            return Err(format!("The request of node {} is inconsistent", i + 1));
        }
        order.extend([i, j]);
    }
    if order.len() != n {
        return Err("A delivery has no pickup".into());
    }
    let mut matrix = Vec::with_capacity(n * n);
    for &a in &order {
        for &b in &order {
            let (x, y) = (points[a][0] - points[b][0], points[a][1] - points[b][1]);
            let d = if x.abs().max(y.abs()) > FARTHEST / SCALE { i64::MAX } else { thousandfold(x * x + y * y) };
            if d > FARTHEST {
                return Err("Distance out of range".into());
            }
            matrix.push(d as i32);
        }
    }
    let mut node = Vec::with_capacity(n);
    for &i in &order {
        let r = rows[i];
        if r[3] < 0 || r[1..4].iter().any(|v| v.abs() * SCALE > HORIZON) {
            return Err("Time out of range".into());
        }
        let [early, late, service] = [r[1], r[2], r[3]].map(|v| (v * SCALE) as i32);
        node.push(Node { demand: r[0] as i32, early, late, service });
    }
    let label = order.iter().map(|&i| i as u32 + 1).collect();
    Ok(Problem { requests: n / 2, vehicles, capacity: capacity as i32, node, matrix, label })
}

/// Best feasible routes so far with their improvement trace.
pub(crate) struct Best {
    cost: i64,
    routes: Vec<Vec<u32>>,
    /// Routes of earlier plans, for the bound.
    pool: Vec<Vec<u32>>,
    trace: Vec<(f64, f64)>,
}

impl Best {
    fn offer(&mut self, seconds: f64, cost: i64, routes: Vec<Vec<u32>>) {
        if cost >= self.cost {
            return;
        }
        if self.pool.len() > MOST_POOL {
            self.pool.drain(..MOST_POOL / 2);
        }
        self.pool.extend(std::mem::replace(&mut self.routes, routes));
        self.cost = cost;
        if self.trace.last().is_some_and(|l| seconds < l.0 + 0.02) {
            self.trace.pop();
        }
        self.trace.push((seconds, cost as f64));
    }
}

pub fn run(data: &[u8], context: &Context) -> Result<Outcome, String> {
    let method = context.method.as_deref().unwrap_or(METHODS[0]);
    let p = parse(data)?;
    let mut rng = Rng::new(context.seed);
    let mut best = Best { cost: i64::MAX, routes: Vec::new(), pool: Vec::new(), trace: Vec::new() };
    let mut stats = json!({});
    let graph = if p.requests > 0 { bound::graph(&p) } else { None };
    if p.requests == 0 {
        best.offer(context.clock.elapsed(), 0, Vec::new());
    } else {
        let clock = if graph.is_some() { context.clock.slice(1.0 - BOUND) } else { context.clock };
        stats = sisr::run(&p, &clock, &mut rng, &mut best)?;
    }
    if best.cost == i64::MAX {
        return Err("No feasible routes for the fleet found within the limit".into());
    }
    let mut proved = (None, serde_json::Value::Null);
    if let Some(graph) = &graph {
        if let Some((value, evidence, how)) = bound::ascend(&p, graph, &best, &context.clock) {
            proved = (Some(value as f64), evidence);
            stats["bound"] = how;
        }
    }
    let routes: Vec<Vec<u32>> =
        best.routes.iter().map(|r| r.iter().map(|&v| p.label[v as usize]).collect()).collect();
    Ok(Outcome {
        method: method.into(),
        objective: Some(p.cost(&best.routes) as f64),
        bound: proved.0,
        evidence: proved.1,
        solution: json!(routes),
        trace: best.trace,
        stats,
        ..Outcome::default()
    })
}

#[cfg(test)]
mod tests;
