//! Vehicle routing with time windows, several depots, vehicle types, optional clients and backhaul.
//!
//! `hgs`: hybrid genetic search on penalised time-window segments (Vidal et al. 2013, Wouda et al. 2024).
//! `sisr`: slack induction by string removals (Christiaens and Vanden Berghe 2020).
//! `auto`: `sisr` for most of the time, then `hgs` with its result in the first population.
//! The more clients per second, the larger the share of `sisr`.
//!
//! The TYPE of the input fixes the units of distances, times, prizes and costs:
//! VRPTW, CVRPTW, PCVRPTW `floor(10 d)` with times and prizes times 10; MDVRPTW,
//! SDVRPTW, HFVRP `round(1000 d)` with times and fixed costs times 1000; VRPB `round(d)`.
//! Travel times equal distances. A route is free to start late, and its duration
//! counts from the start. In VRPB linehaul precedes backhaul and a route does not
//! begin with backhaul. A client with a positive prize is optional.
//!
//! With EDGE_WEIGHT_TYPE EXPLICIT and a symmetric FULL_MATRIX, distances and times count as given.
//!
//! Solution: a list of `[vehicle number, [node numbers]]` as in the input.
use crate::{util::Rng, Context, Outcome};
use serde_json::json;
use std::collections::HashMap;

mod bound;
mod hgs;
mod local;
mod sisr;

pub const METHODS: &[&str] = &["auto", "hgs", "sisr"];

/// Arcs that may not be used. Larger than any cost of a VRPB solution, small enough for sums of a few.
pub(crate) const BARRED: i32 = 100_000_000;
/// No time restriction.
const EVER: i64 = 1 << 28;
/// Share of the time that `auto` gives to `sisr` before `hgs`, by squared clients per second.
const PHASES: [(f64, f64); 2] = [(20_000.0, 0.6), (60_000.0, 0.8)];
/// The distance matrix is quadratic in memory.
const LARGEST: usize = 10_000;
/// Share of the time for the bound, after the search.
const BOUND: f64 = 0.25;
const MOST_POOL: usize = 20_000;

/// Vehicles that differ in nothing.
#[derive(Clone, Debug, PartialEq)]
pub(crate) struct Kind {
    capacity: i64,
    depot: usize,
    fixed: i64,
    unit: i64,
    vehicles: Vec<u32>,
}

/// Nodes `0..depots` are the depots, the clients follow in input order.
pub(crate) struct Problem {
    nodes: usize,
    depots: usize,
    kinds: Vec<Kind>,
    /// Bit k is set when kind k may visit the node.
    allowed: Vec<u64>,
    /// Kinds of each depot.
    at_depot: Vec<u64>,
    /// Linehaul and backhaul load. They never share the vehicle.
    demand: Vec<[i64; 2]>,
    xy: Vec<[f64; 2]>,
    service: Vec<i64>,
    window: Vec<[i64; 2]>,
    timed: bool,
    duration: Option<i64>,
    /// Zero for clients that must be visited.
    prize: Vec<i64>,
    matrix: Vec<i32>,
    /// The transposed matrix, only when it differs.
    turned: Option<Vec<i32>>,
    label: Vec<u32>,
}

/// Vehicle kind and clients of a route.
pub(crate) type Route = (usize, Vec<u32>);

impl Problem {
    #[inline]
    fn d(&self, a: usize, b: usize) -> i64 {
        i64::from(self.matrix[a * self.nodes + b])
    }
    fn row(&self, a: usize) -> &[i32] {
        &self.matrix[a * self.nodes..][..self.nodes]
    }
    /// Distances from every node to `a`.
    fn column(&self, a: usize) -> &[i32] {
        &self.turned.as_ref().unwrap_or(&self.matrix)[a * self.nodes..][..self.nodes]
    }
    fn clients(&self) -> std::ops::Range<usize> {
        self.depots..self.nodes
    }
    fn n(&self) -> usize {
        self.nodes - self.depots
    }

    fn length(&self, depot: usize, route: &[u32]) -> i64 {
        let mut last = depot;
        let mut sum = 0;
        for &c in route {
            sum += self.d(last, c as usize);
            last = c as usize;
        }
        sum + self.d(last, depot)
    }

    /// Objective of routes without regard to feasibility.
    fn cost(&self, routes: &[Route]) -> i64 {
        let mut sum: i64 = self.prize.iter().sum();
        for (k, r) in routes.iter().filter(|r| !r.1.is_empty()) {
            let kind = &self.kinds[*k];
            sum += kind.fixed + kind.unit * self.length(kind.depot, r) - r.iter().map(|&c| self.prize[c as usize]).sum::<i64>();
        }
        sum
    }

    /// The `k` clients with the least `weight(a, b)` for every client `a`, least first.
    fn nearest(&self, k: usize, weight: impl Fn(usize, usize) -> i64) -> Vec<Vec<u32>> {
        let mut lists = vec![Vec::new(); self.depots];
        for a in self.clients() {
            let mut l: Vec<(i64, u32)> = self.clients().filter(|&b| b != a).map(|b| (weight(a, b), b as u32)).collect();
            if l.len() > k {
                l.select_nth_unstable(k);
                l.truncate(k);
            }
            l.sort_unstable();
            lists.push(l.into_iter().map(|e| e.1).collect());
        }
        lists
    }
}

impl Problem {
    /// Proximity of Vidal et al. 2013: distance, unavoidable waiting and unavoidable lateness, less any prize of `b`.
    fn proximity(&self, a: usize, b: usize) -> i64 {
        let one = |a: usize, b: usize| {
            let d = self.d(a, b);
            if !self.timed {
                return d;
            }
            let ready = self.window[a][0] + self.service[a] + d;
            let last = self.window[a][1] + self.service[a] + d;
            d + (self.window[b][0] - last).max(0) / 5 + (ready - self.window[b][1]).max(0)
        };
        let unit = self.kinds.iter().map(|k| k.unit).min().unwrap_or(1).max(1);
        one(a, b).min(one(b, a)) - self.prize[b] / unit
    }
}

struct Input<'a> {
    head: HashMap<&'a str, &'a str>,
    sections: HashMap<&'a str, Vec<Vec<f64>>>,
}

impl Input<'_> {
    fn count(&self, key: &str) -> Result<Option<usize>, String> {
        self.head.get(key).map(|v| v.parse().map_err(|_| format!("Invalid {key}"))).transpose()
    }
    fn number(&self, key: &str) -> Result<Option<f64>, String> {
        let parse = |v: &&str| v.parse().ok().filter(|v: &f64| v.abs() < 1e9).ok_or(format!("Invalid {key}"));
        self.head.get(key).map(parse).transpose()
    }
    /// The columns behind the number `1..=count` of every row.
    fn table(&self, key: &str, count: usize, width: Option<usize>) -> Result<Option<Vec<Vec<f64>>>, String> {
        let Some(rows) = self.sections.get(key) else { return Ok(None) };
        let mut out = vec![None; count];
        for r in rows {
            if width.is_some_and(|w| r.len() != w + 1) || r[0].fract() != 0.0 || r[0] < 1.0 || r[0] > count as f64 {
                return Err(format!("Malformed {key}"));
            }
            out[r[0] as usize - 1] = Some(r[1..].to_vec());
        }
        out.into_iter().collect::<Option<Vec<_>>>().map(Some).ok_or(format!("{key} does not match its dimension"))
    }
}

fn split(text: &str) -> Result<Input<'_>, String> {
    const HEAD: [&str; 10] =
        ["EDGE_WEIGHT_FORMAT", "NAME", "COMMENT", "TYPE", "DIMENSION", "VEHICLES", "CAPACITY", "SERVICE_TIME", "EDGE_WEIGHT_TYPE", "VEHICLES_MAX_DURATION"];
    const SECTIONS: [&str; 13] = [
        "EDGE_WEIGHT_SECTION",
        "NODE_COORD_SECTION", "DEMAND_SECTION", "BACKHAUL_SECTION", "SERVICE_TIME_SECTION", "TIME_WINDOW_SECTION", "PRIZE_SECTION",
        "CAPACITY_SECTION", "VEHICLES_DEPOT_SECTION", "VEHICLES_FIXED_COST_SECTION", "VEHICLES_UNIT_DISTANCE_COST_SECTION",
        "VEHICLES_ALLOWED_CLIENTS_SECTION", "DEPOT_SECTION",
    ];
    let mut input = Input { head: HashMap::new(), sections: HashMap::new() };
    let mut section = "";
    for line in text.lines().map(str::trim).filter(|l| !l.is_empty()) {
        if line == "EOF" {
            break;
        }
        if line.starts_with(|c: char| c.is_ascii_alphabetic()) {
            if let Some((key, value)) = line.split_once(':') {
                let key = key.trim();
                if !HEAD.contains(&key) {
                    return Err(format!("Unsupported field {key}"));
                }
                input.head.insert(key, value.trim());
                section = "";
            } else {
                if !SECTIONS.contains(&line) {
                    return Err(format!("Unsupported section {line}"));
                }
                section = line;
                input.sections.insert(line, Vec::new());
            }
            continue;
        }
        let row = line.split_whitespace().map(|t| t.parse().ok().filter(|v: &f64| v.abs() < 1e9)).collect::<Option<Vec<f64>>>();
        let rows = input.sections.get_mut(section).ok_or("Data outside a section")?;
        rows.push(row.ok_or(format!("Invalid number in {section}"))?);
    }
    Ok(input)
}

fn parse(data: &[u8]) -> Result<Problem, String> {
    let input = split(std::str::from_utf8(data).map_err(|_| "Input is not UTF-8 text")?)?;
    let kind = *input.head.get("TYPE").ok_or("No TYPE")?;
    let (scale, nearest) = match kind {
        "VRPTW" | "CVRPTW" | "PCVRPTW" => (10.0, false),
        "MDVRPTW" | "SDVRPTW" | "HFVRP" => (1000.0, true),
        "VRPB" => (1.0, true),
        _ => return Err(format!("Unsupported TYPE {kind}")),
    };
    let explicit = match input.head.get("EDGE_WEIGHT_TYPE") {
        Some(&"EUC_2D") => false,
        Some(&"EXPLICIT") if input.head.get("EDGE_WEIGHT_FORMAT") == Some(&"FULL_MATRIX") => true,
        _ => return Err("Unsupported EDGE_WEIGHT_TYPE or EDGE_WEIGHT_FORMAT".into()),
    };
    let scale = if explicit { 1.0 } else { scale };
    let nodes = input.count("DIMENSION")?.filter(|n| (1..=LARGEST).contains(n)).ok_or(format!("DIMENSION must lie in 1..={LARGEST}"))?;
    let whole = |v: f64| {
        let r = v.round();
        if (v - r).abs() < 1e-6 { Ok(r as i64) } else { Err("A value is not whole after scaling") }
    };
    let mut depots: Vec<f64> = input.sections.get("DEPOT_SECTION").map_or(vec![1.0], |s| s.concat());
    depots.truncate(depots.iter().position(|&v| v == -1.0).unwrap_or(depots.len()));
    if depots.is_empty() || depots.iter().any(|&v| v.fract() != 0.0 || v < 1.0 || v > nodes as f64) {
        return Err("Invalid depots".into());
    }
    let mut order: Vec<usize> = depots.iter().map(|&v| v as usize - 1).collect();
    let depots = order.len();
    let rest: Vec<usize> = (0..nodes).filter(|i| !order.contains(i)).collect();
    order.extend(rest);
    if (1..depots).any(|i| order[..i].contains(&order[i])) {
        return Err("A depot is listed twice".into());
    }
    let mut place = vec![0; nodes];
    order.iter().enumerate().for_each(|(i, &v)| place[v] = i);
    let weights = input.sections.get("EDGE_WEIGHT_SECTION").filter(|_| explicit).map_or(Vec::new(), |s| s.concat());
    let points = if explicit {
        crate::util::fitted(nodes, &weights)?.iter().map(|q| q.to_vec()).collect()
    } else {
        input.table("NODE_COORD_SECTION", nodes, Some(2))?.ok_or("No NODE_COORD_SECTION")?
    };
    let xy: Vec<[f64; 2]> = order.iter().map(|&v| [points[v][0], points[v][1]]).collect();
    let column = |key: &str, factor: f64| -> Result<Option<Vec<i64>>, String> {
        let Some(t) = input.table(key, nodes, Some(1))? else { return Ok(None) };
        let values = order.iter().map(|&v| whole(t[v][0] * factor).map_err(String::from)).collect::<Result<Vec<_>, _>>()?;
        if values.iter().any(|&v| v < 0) {
            return Err(format!("Negative value in {key}"));
        }
        Ok(Some(values))
    };
    let line = column("DEMAND_SECTION", 1.0)?.ok_or("No DEMAND_SECTION")?;
    let back = column("BACKHAUL_SECTION", 1.0)?.unwrap_or(vec![0; nodes]);
    let prize = column("PRIZE_SECTION", scale)?.unwrap_or(vec![0; nodes]);
    let service = match column("SERVICE_TIME_SECTION", scale)? {
        Some(s) => s,
        None => {
            let all = whole(scale * input.number("SERVICE_TIME")?.unwrap_or(0.0))?;
            (0..nodes).map(|i| if i < depots { 0 } else { all }).collect()
        }
    };
    let windows = input.table("TIME_WINDOW_SECTION", nodes, Some(2))?;
    let duration = input.number("VEHICLES_MAX_DURATION")?.map(|v| whole(v * scale)).transpose()?;
    let timed = windows.is_some() || duration.is_some();
    let window = match windows {
        Some(w) => order.iter().map(|&v| Ok([whole(w[v][0] * scale)?, whole(w[v][1] * scale)?])).collect::<Result<Vec<_>, &str>>()?,
        None => vec![[0, EVER]; nodes],
    };
    if window.iter().any(|w| w[0] < 0 || w[1] > EVER) || service.iter().any(|&s| s < 0 || s > EVER) {
        return Err("A time is out of range".into());
    }

    let fleet = input.count("VEHICLES")?.unwrap_or(nodes - depots);
    if fleet > 1_000_000 {
        return Err("Too many vehicles".into());
    }
    let per_vehicle = |key: &str| input.table(key, fleet, Some(1));
    let (loads, homes) = (per_vehicle("CAPACITY_SECTION")?, per_vehicle("VEHICLES_DEPOT_SECTION")?);
    let (fixed, unit) = (per_vehicle("VEHICLES_FIXED_COST_SECTION")?, per_vehicle("VEHICLES_UNIT_DISTANCE_COST_SECTION")?);
    let mut lists = input.table("VEHICLES_ALLOWED_CLIENTS_SECTION", fleet, None)?;
    let all = input.number("CAPACITY")?;
    if all.is_some() == loads.is_some() {
        return Err("Expected one kind of capacity".into());
    }
    let mut kinds: Vec<Kind> = Vec::new();
    let mut allowed = vec![0u64; nodes];
    let mut known: HashMap<(i64, usize, i64, i64, Vec<u64>), usize> = HashMap::new();
    for v in 0..fleet {
        let value = |t: &Option<Vec<Vec<f64>>>, other: f64| t.as_ref().map_or(other, |t| t[v][0]);
        let home = value(&homes, order[0] as f64 + 1.0);
        if home.fract() != 0.0 || home < 1.0 || home > nodes as f64 || place[home as usize - 1] >= depots {
            return Err("A vehicle has no depot".into());
        }
        let (capacity, depot) = (whole(value(&loads, all.unwrap_or(0.0)))?, place[home as usize - 1]);
        let (fixed, unit) = (whole(value(&fixed, 0.0) * scale)?, whole(value(&unit, 1.0))?);
        if fixed < 0 || unit < 0 {
            return Err("Negative vehicle cost".into());
        }
        let list: Vec<u64> = lists.as_mut().map_or(Vec::new(), |l| l[v].iter().map(|&c| c as u64).collect());
        if list.iter().any(|&c| c < 1 || c > nodes as u64) {
            return Err("Invalid allowed client".into());
        }
        let key = (capacity, depot, fixed, unit, list);
        let k = *known.entry(key).or_insert_with_key(|key| {
            kinds.push(Kind { capacity, depot, fixed, unit, vehicles: Vec::new() });
            let bit = 1u64.checked_shl(kinds.len() as u32 - 1).unwrap_or(0);
            if lists.is_some() {
                key.4.iter().for_each(|&c| allowed[place[c as usize - 1]] |= bit);
            } else {
                allowed.iter_mut().for_each(|a| *a |= bit);
            }
            kinds.len() - 1
        });
        kinds[k].vehicles.push(v as u32 + 1);
    }
    if kinds.is_empty() && nodes > depots {
        return Err("No vehicles".into());
    }
    if kinds.len() > 64 {
        return Err("More than 64 different vehicles".into());
    }
    let mut at_depot = vec![0u64; depots];
    kinds.iter().enumerate().for_each(|(k, kind)| at_depot[kind.depot] |= 1 << k);

    let mut matrix = Vec::with_capacity(nodes * nodes);
    for &a in order.iter().filter(|_| explicit) {
        matrix.extend(order.iter().map(|&b| weights[a * nodes + b] as i32));
    }
    for a in xy.iter().filter(|_| !explicit) {
        for b in &xy {
            // The square is exact for whole coordinates, and its root is rounded once.
            let r = (scale * scale * ((a[0] - b[0]).powi(2) + (a[1] - b[1]).powi(2))).sqrt();
            let r = if nearest { (r + 0.5).floor() } else { r.floor() };
            if r >= f64::from(BARRED) / 2.0 {
                return Err("The coordinates are too far apart".into());
            }
            matrix.push(r as i32);
        }
    }
    let demand: Vec<[i64; 2]> = line.iter().zip(&back).map(|(&a, &b)| [a, b]).collect();
    let mut turned = None;
    if kind == "VRPB" {
        for a in 0..nodes {
            for b in depots..nodes {
                if back[b] > 0 && a < depots || a >= depots && back[a] > 0 && back[b] == 0 {
                    matrix[a * nodes + b] = BARRED;
                }
            }
        }
        turned = Some((0..nodes * nodes).map(|i| matrix[i % nodes * nodes + i / nodes]).collect());
    }
    let label = order.iter().map(|&i| i as u32 + 1).collect();
    Ok(Problem { nodes, depots, kinds, allowed, at_depot, demand, xy, service, window, timed, duration, prize, matrix, turned, label })
}

/// Best feasible routes so far with their improvement trace.
pub(crate) struct Best {
    cost: i64,
    routes: Vec<Route>,
    /// Routes of earlier plans, for the bound.
    pool: Vec<Route>,
    trace: Vec<(f64, f64)>,
}

impl Best {
    fn offer(&mut self, seconds: f64, cost: i64, routes: impl Iterator<Item = Route>) -> bool {
        if cost >= self.cost {
            return false;
        }
        self.cost = cost;
        let old = std::mem::replace(&mut self.routes, routes.filter(|r| !r.1.is_empty()).collect());
        if self.pool.len() > MOST_POOL {
            self.pool.drain(..MOST_POOL / 2);
        }
        self.pool.extend(old);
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
    let mut best = Best { cost: i64::MAX, routes: Vec::new(), pool: Vec::new(), trace: Vec::new() };
    let mut stats = json!({});
    let graphs = bound::graphs(&p);
    let bounded = !graphs.is_empty();
    if p.n() > 0 {
        let clock = if bounded { context.clock.slice(1.0 - BOUND) } else { context.clock };
        let pace = (p.n() * p.n()) as f64 / clock.left().max(1e-9);
        let share = match method {
            "sisr" => 1.0,
            "hgs" => 0.05,
            _ => PHASES.iter().find(|s| pace <= s.0).map_or(1.0, |s| s.1),
        };
        stats["sisr"] = sisr::run(&p, &clock.slice(share), &mut rng, &mut best);
        if share < 1.0 {
            stats["hgs"] = hgs::run(&p, &clock, &mut rng, &mut best);
        }
    } else {
        best.cost = 0;
    }
    if best.cost == i64::MAX {
        return Err("No feasible solution found within the limit".into());
    }
    let mut proved = (None, serde_json::Value::Null);
    if bounded {
        if let Some((value, evidence, how)) = bound::ascend(&p, &graphs, &best, &context.clock) {
            proved = (Some(value as f64), evidence);
            stats["bound"] = how;
        }
    }
    let mut free: Vec<_> = p.kinds.iter().map(|k| k.vehicles.iter()).collect();
    let mut routes = Vec::new();
    for (k, r) in &best.routes {
        let vehicle = free[*k].next().ok_or("More routes than vehicles")?;
        routes.push(json!([vehicle, r.iter().map(|&c| p.label[c as usize]).collect::<Vec<_>>()]));
    }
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
