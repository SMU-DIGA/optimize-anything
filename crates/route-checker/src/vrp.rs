//! Vehicle routes with time windows, several depots, kinds of vehicles, optional customers and backhaul.
//!
//! The TYPE of the input fixes the units of distances, times and costs:
//!
//! - VRPTW, CVRPTW, PCVRPTW: `floor(10*d)`, times and prizes times 10
//! - MDVRPTW, SDVRPTW, HFVRP: `round(1000*d)`, times and fixed costs times 1000
//! - VRPB: `round(d)`
//!
//! Travel time equals distance. A solution is a list of `[vehicle, [node, ...]]`. A vehicle drives
//! at most one route, from its depot and back. Waiting is free, the start is free within the
//! window of the depot, and the time from start to return is at most the maximum duration.
//! Customers with a positive prize are optional. In VRPB no delivery follows a collection, no
//! route begins with a collection, and both loads respect the capacity on their own.
use crate::input::{exact, Decimal, File};
use crate::timed::{Network, Terms, MOST_CUSTOMERS};
use crate::{integer, list, within, Checked};
use serde_json::Value;
use std::collections::{BTreeMap, BTreeSet, HashMap, HashSet};

const HEAD: [&str; 9] = ["NAME", "COMMENT", "TYPE", "DIMENSION", "VEHICLES", "CAPACITY", "SERVICE_TIME", "EDGE_WEIGHT_TYPE", "VEHICLES_MAX_DURATION"];
const SECTIONS: [&str; 12] = [
    "NODE_COORD_SECTION", "DEMAND_SECTION", "BACKHAUL_SECTION", "SERVICE_TIME_SECTION", "TIME_WINDOW_SECTION", "PRIZE_SECTION", "CAPACITY_SECTION",
    "VEHICLES_DEPOT_SECTION", "VEHICLES_FIXED_COST_SECTION", "VEHICLES_UNIT_DISTANCE_COST_SECTION", "VEHICLES_ALLOWED_CLIENTS_SECTION", "DEPOT_SECTION",
];

/// Units of the objective for one of the file, and whether distances are rounded to the nearest one.
pub fn units(kind: &str) -> Result<(i64, bool), String> {
    match kind {
        "VRPTW" | "CVRPTW" | "PCVRPTW" => Ok((10, false)),
        "MDVRPTW" | "SDVRPTW" | "HFVRP" => Ok((1000, true)),
        "VRPB" => Ok((1, true)),
        _ => Err(format!("Unsupported TYPE {kind}")),
    }
}

/// Vehicles that differ in nothing have the same key.
#[derive(Clone, PartialEq, Eq, PartialOrd, Ord)]
struct Vehicle {
    capacity: i64,
    depot: usize,
    fixed: i64,
    unit: i64,
    allowed: Option<BTreeSet<usize>>,
}

/// Nodes count from 0 here and from 1 in the file.
pub struct Problem {
    scale: i64,
    nearest: bool,
    backhaul_last: bool,
    /// Distances that were given instead of points.
    matrix: Option<Vec<i64>>,
    points: Vec<[i64; 2]>,
    digits: u32,
    clients: Vec<usize>,
    is_client: Vec<bool>,
    demand: Vec<i64>,
    backhaul: Vec<i64>,
    prize: Vec<i64>,
    service: Vec<i64>,
    windows: Option<Vec<(i64, i64)>>,
    duration: Option<i64>,
    fleet: Vec<Vehicle>,
}

/// Rows `number values...` for the numbers `1..=count`, each once.
fn table(file: &File, key: &str, count: usize, width: usize) -> Result<Option<Vec<Vec<Decimal>>>, String> {
    let Some(data) = file.sections.get(key) else { return Ok(None) };
    if data.len() != count * (width + 1) {
        return Err(format!("{key} does not match its dimension"));
    }
    let mut rows = vec![Vec::new(); count];
    for row in data.chunks(width + 1) {
        let at = usize::try_from(Decimal::read(row[0])?.times(1)?).ok().filter(|at| (1..=count).contains(at)).ok_or("Wrong number in a section")?;
        if !rows[at - 1].is_empty() {
            return Err(format!("{key} has a number twice"));
        }
        rows[at - 1] = row[1..].iter().map(|t| Decimal::read(t)).collect::<Result<_, _>>()?;
    }
    Ok(Some(rows))
}

/// One value for each number, scaled, or the same for all.
fn column(file: &File, key: &str, count: usize, scale: i64, default: i64) -> Result<Vec<i64>, String> {
    match table(file, key, count, 1)? {
        Some(rows) => rows.iter().map(|r| r[0].times(scale)).collect(),
        None => Ok(vec![default; count]),
    }
}

impl Problem {
    pub fn read(raw: &[u8]) -> Result<Self, String> {
        let file = File::read(raw)?;
        if let Some(key) = file.head.keys().find(|k| !HEAD.contains(k)).or(file.sections.keys().find(|k| !SECTIONS.contains(k))) {
            return Err(format!("Unsupported field {key}"));
        }
        if file.repeated || file.value("EDGE_WEIGHT_TYPE")? != "EUC_2D" {
            return Err("A repeated field or an unsupported EDGE_WEIGHT_TYPE".into());
        }
        let kind = file.value("TYPE")?;
        let (scale, nearest) = units(kind)?;
        let count = |key: &str, least: usize| usize::try_from(file.number(key)?).ok().filter(|n| (least..=20_000).contains(n)).ok_or(format!("Invalid {key}"));
        let n = count("DIMENSION", 1)?;
        let node = |v: i64| usize::try_from(v - 1).ok().filter(|&v| v < n).ok_or("Unknown node");
        let mut depots = Vec::new();
        for t in file.sections.get("DEPOT_SECTION").map_or(&["1"][..], Vec::as_slice) {
            match Decimal::read(t)?.times(1)? {
                -1 => break,
                v => depots.push(node(v)?),
            }
        }
        let mut is_client = vec![true; n];
        if depots.is_empty() || depots.iter().any(|&d| !std::mem::replace(&mut is_client[d], false)) {
            return Err("Invalid depots".into());
        }
        let clients: Vec<usize> = (0..n).filter(|&v| is_client[v]).collect();
        let points = table(&file, "NODE_COORD_SECTION", n, 2)?.ok_or("The input has no coordinates")?;
        let digits = points.iter().flatten().map(|c| c.digits()).max().unwrap_or(0);
        if digits > 9 {
            return Err("Coordinates have too many digits".into());
        }
        let points = points.iter().map(|p| Ok([p[0].shifted(digits)?, p[1].shifted(digits)?])).collect::<Result<Vec<_>, String>>()?;
        let mut service = match file.head.get("SERVICE_TIME") {
            _ if file.sections.contains_key("SERVICE_TIME_SECTION") => column(&file, "SERVICE_TIME_SECTION", n, scale, 0)?,
            Some(t) => vec![Decimal::read(t)?.times(scale)?; n],
            None => vec![0; n],
        };
        if !file.sections.contains_key("SERVICE_TIME_SECTION") {
            depots.iter().for_each(|&d| service[d] = 0);
        }
        let windows = match table(&file, "TIME_WINDOW_SECTION", n, 2)? {
            Some(rows) => Some(rows.iter().map(|w| Ok((w[0].times(scale)?, w[1].times(scale)?))).collect::<Result<Vec<_>, String>>()?),
            None => None,
        };
        let vehicles = if file.head.contains_key("VEHICLES") { count("VEHICLES", 0)? } else { clients.len() };
        if file.head.contains_key("CAPACITY") == file.sections.contains_key("CAPACITY_SECTION") {
            return Err("Expected one kind of capacity".into());
        }
        let capacity = match file.head.get("CAPACITY") {
            Some(q) => vec![Decimal::read(q)?.times(1)?; vehicles],
            None => column(&file, "CAPACITY_SECTION", vehicles, 1, 0)?,
        };
        let depot = column(&file, "VEHICLES_DEPOT_SECTION", vehicles, 1, depots[0] as i64 + 1)?;
        let fixed = column(&file, "VEHICLES_FIXED_COST_SECTION", vehicles, scale, 0)?;
        let unit = column(&file, "VEHICLES_UNIT_DISTANCE_COST_SECTION", vehicles, 1, 1)?;
        let mut allowed = vec![None; vehicles];
        if file.sections.contains_key("VEHICLES_ALLOWED_CLIENTS_SECTION") {
            for row in &file.allowed {
                let row = row.iter().map(|t| Decimal::read(t)?.times(1)).collect::<Result<Vec<_>, _>>()?;
                let k = usize::try_from(row[0] - 1).ok().filter(|&k| k < vehicles).ok_or("Unknown vehicle")?;
                allowed[k] = Some(row[1..].iter().filter_map(|&v| node(v).ok()).collect::<BTreeSet<_>>());
            }
            if allowed.contains(&None) {
                return Err("Allowed clients do not match the vehicles".into());
            }
        }
        let demand = column(&file, "DEMAND_SECTION", n, 1, 0)?;
        if !file.sections.contains_key("DEMAND_SECTION") {
            return Err("The input has no demands".into());
        }
        let fleet = allowed.into_iter().enumerate().map(|(k, allowed)| {
            let depot = node(depot[k])?;
            if is_client[depot] || unit[k].abs() > 1_000_000_000 {
                return Err("A vehicle has no depot or its costs are out of range".to_string());
            }
            Ok(Vehicle { capacity: capacity[k], depot, fixed: fixed[k], unit: unit[k], allowed })
        }).collect::<Result<Vec<_>, _>>()?;
        Ok(Self {
            matrix: None, scale, nearest, backhaul_last: kind == "VRPB", points, digits, clients, is_client, demand,
            backhaul: column(&file, "BACKHAUL_SECTION", n, 1, 0)?, prize: column(&file, "PRIZE_SECTION", n, scale, 0)?,
            service, windows, duration: file.head.get("VEHICLES_MAX_DURATION").map(|t| Decimal::read(t)?.times(scale)).transpose()?, fleet,
        })
    }

    /// Equal vehicles at node 0, which has no demand. `windows` hold the earliest and the latest
    /// start of the service, and for the depot the earliest start and the latest return. Distances
    /// are the travel times. In solutions and evidence the nodes and vehicles are numbered from 1.
    pub fn matrix(
        capacity: i64, demand: &[i64], distance: &[Vec<i64>], vehicles: usize, windows: Option<&[[i64; 2]]>, service: Option<&[i64]>,
    ) -> Result<Self, String> {
        let n = demand.len();
        if demand.first() != Some(&0) || demand.iter().any(|q| *q < 0) || distance.len() != n || distance.iter().any(|r| r.len() != n) || vehicles > 20_000
            || windows.is_some_and(|w| w.len() != n) || service.is_some_and(|s| s.len() != n || s[0] != 0 || s.iter().any(|t| *t < 0)) {
            return Err("The parts of the model do not fit together".into());
        }
        if (0..n).any(|i| distance[i][i] != 0 || (0..n).any(|j| distance[i][j] != distance[j][i] || !(0..=1_000_000_000).contains(&distance[i][j]))) {
            return Err("Expected a symmetric matrix of distances".into());
        }
        Ok(Self {
            scale: 1, nearest: true, backhaul_last: false, matrix: Some(distance.concat()), points: Vec::new(), digits: 0,
            clients: (1..n).collect(), is_client: (0..n).map(|v| v > 0).collect(), demand: demand.to_vec(), backhaul: vec![0; n], prize: vec![0; n],
            service: service.map_or(vec![0; n], <[i64]>::to_vec), windows: windows.map(|w| w.iter().map(|w| (w[0], w[1])).collect()), duration: None,
            fleet: vec![Vehicle { capacity, depot: 0, fixed: 0, unit: 1, allowed: None }; vehicles],
        })
    }

    fn d(&self, a: usize, b: usize) -> i64 {
        if let Some(m) = &self.matrix {
            return m[a * self.is_client.len() + b];
        }
        exact(self.points[a], self.points[b], self.digits, self.scale, self.nearest)
    }

    /// Least time from start to return, or None when a window is missed.
    ///
    /// The earliest arrival at the end is found forwards, then the latest start that keeps it
    /// backwards. A later start than that delays the return by as much.
    fn time(&self, path: &[usize]) -> Option<i64> {
        let window = |v: usize| self.windows.as_ref().map(|w| w[v]);
        let mut now = window(path[0]).map_or(0, |w| w.0);
        for leg in path.windows(2) {
            now += self.service[leg[0]] + self.d(leg[0], leg[1]);
            if let Some((early, late)) = window(leg[1]) {
                now = now.max(early);
                if now > late {
                    return None;
                }
            }
        }
        let mut start = now;
        for leg in path.windows(2).rev() {
            start -= self.service[leg[0]] + self.d(leg[0], leg[1]);
            if let Some((_, late)) = window(leg[0]) {
                start = start.min(late);
            }
        }
        Some(now - start)
    }

    fn cost(&self, routes: &Value) -> Result<i64, String> {
        let (mut used, mut seen, mut total) = (HashSet::new(), vec![false; self.is_client.len()], 0i128);
        for route in list(routes)? {
            let [k, stops] = &list(route)?[..] else { return Err("Expected [vehicle, [node, ...]]".into()) };
            let k = usize::try_from(integer(k)? - 1).ok().filter(|&k| used.insert(k)).ok_or("A vehicle is used twice")?;
            let vehicle = self.fleet.get(k).ok_or("Unknown vehicle")?;
            let mut path = vec![vehicle.depot];
            for v in list(stops)? {
                let v = usize::try_from(integer(v)? - 1).ok().filter(|&v| v < seen.len() && self.is_client[v]).ok_or("A node is no client")?;
                if std::mem::replace(&mut seen[v], true) {
                    return Err("A client is visited twice".into());
                }
                if vehicle.allowed.as_ref().is_some_and(|a| !a.contains(&v)) {
                    return Err("A vehicle visits a client that it may not visit".into());
                }
                path.push(v);
            }
            let stops = &path[1..];
            if stops.is_empty() {
                return Err("An empty route".into());
            }
            let load = |q: &[i64]| stops.iter().map(|&v| i128::from(q[v])).sum::<i128>();
            if load(&self.demand).max(load(&self.backhaul)) > i128::from(vehicle.capacity) {
                return Err("A route exceeds the capacity".into());
            }
            if self.backhaul_last && (self.backhaul[stops[0]] > 0 || stops.windows(2).any(|w| self.backhaul[w[0]] > 0 && self.backhaul[w[1]] <= 0)) {
                return Err("Backhaul before linehaul".into());
            }
            path.push(vehicle.depot);
            if self.windows.is_some() || self.duration.is_some() {
                let time = self.time(&path).ok_or("A route misses a time window")?;
                if self.duration.is_some_and(|d| time > d) {
                    return Err("A route exceeds the maximum duration".into());
                }
            }
            let length: i128 = path.windows(2).map(|w| i128::from(self.d(w[0], w[1]))).sum();
            total += i128::from(vehicle.fixed) + i128::from(vehicle.unit) * length;
        }
        for &v in self.clients.iter().filter(|&&v| !seen[v]) {
            if self.prize[v] <= 0 {
                return Err("A client that must be visited is missing".into());
            }
            total += i128::from(self.prize[v]);
        }
        i64::try_from(total).map_err(|_| "The cost is too large".to_string())
    }

    pub fn check(&self, solution: &Value, evidence: &Value) -> Result<Checked, String> {
        let objective = if solution.is_null() { None } else { Some(self.cost(solution)?) };
        if evidence.is_null() {
            return Ok(Checked { objective, bound: None, bound_kind: None });
        }
        if evidence["kind"] != "route-prices" || self.clients.len() > MOST_CUSTOMERS {
            return Err("Unknown evidence, or too many clients".into());
        }
        let bound = self.route_bound(evidence)?;
        if objective.is_some_and(|o| bound > o) {
            return Err("The bound exceeds the cost of the routes".into());
        }
        Ok(Checked { objective, bound: Some(bound), bound_kind: Some("route-prices") })
    }

    fn route_bound(&self, evidence: &Value) -> Result<i64, String> {
        let largest = i128::from(self.fleet.iter().map(|k| k.capacity).max().unwrap_or(0));
        let need = |members: &[usize]| {
            let nodes: Vec<usize> = members.iter().map(|&i| self.clients[i]).collect();
            if largest < 1 || nodes.iter().any(|&v| self.prize[v] > 0 || self.demand[v] < 0 || self.backhaul[v] < 0) {
                return Err("A cut has a client that is optional or without demand".to_string());
            }
            let routes = |q: &[i64]| -(-nodes.iter().map(|&v| i128::from(q[v])).sum::<i128>()).div_euclid(largest);
            i64::try_from(routes(&self.demand).max(routes(&self.backhaul))).map_err(|_| "Demands are too large".to_string())
        };
        let labels: Vec<i64> = self.clients.iter().map(|&v| v as i64 + 1).collect();
        let terms = Terms::read(evidence, &labels, need)?;
        for (&v, &x) in self.clients.iter().zip(&terms.pi) {
            if self.prize[v] > 0 && i128::from(x) > i128::from(terms.scale) * i128::from(self.prize[v]) {
                return Err("A client is priced above its prize".into());
            }
        }
        let mut prices = HashMap::new();
        for row in list(&evidence["fleet"])? {
            prices.insert(integer(&row[0])?, (crate::charge(&row[1])?, integer(&row[2])?));
        }
        let mut groups: BTreeMap<&Vehicle, Vec<i64>> = BTreeMap::new();
        self.fleet.iter().enumerate().for_each(|(k, v)| groups.entry(v).or_default().push(k as i64 + 1));
        let (mut total, mut work) = (terms.total, 0);
        for (vehicle, numbers) in groups {
            let &(price, width) = numbers.iter().find_map(|k| prices.get(k)).ok_or("A kind of vehicle has no price")?;
            total -= i128::from(price) * numbers.len() as i128;
            let mut net = self.network(vehicle, &terms)?;
            net.base += price;
            if evidence["loads"] == false {
                net.load.fill(0);
            }
            terms.no_cheap_route(net, width, None, &mut work)?;
        }
        crate::ceiling(total, terms.scale)
    }

    /// The routes of one kind of vehicle.
    ///
    /// The position is the time when there are windows or a maximum duration. With windows the
    /// duration is ignored, without them it ends the day. Otherwise the position is the load, and a
    /// vehicle that has begun to collect counts as full of linehaul, which keeps it from delivering.
    fn network(&self, vehicle: &Vehicle, terms: &Terms) -> Result<Network, String> {
        let (v, n) = (&self.clients, self.clients.len());
        let timed = self.windows.is_some() || self.duration.is_some();
        let of = |q: &[i64]| v.iter().map(|&c| q[c]).collect::<Vec<i64>>();
        let small = |q: &[i64]| q.iter().all(|x| (0..=1 << 40).contains(x));
        let collects: Vec<bool> = v.iter().map(|&c| self.backhaul[c] > 0).collect();
        let (early, late, load, size, capacity, begin, end);
        if timed {
            if self.backhaul.iter().any(|&q| q != 0) {
                return Err("No bound for backhaul with time windows".into());
            }
            let window = |c: usize| self.windows.as_ref().map_or((0, self.duration.unwrap_or(0)), |w| w[c]);
            (early, late) = v.iter().map(|&c| window(c)).unzip::<i64, i64, Vec<_>, Vec<_>>();
            (begin, end) = window(vehicle.depot);
            (load, size, capacity) = (of(&self.demand), Vec::new(), vehicle.capacity);
            if !small(&early) || begin < 0 || !small(&self.service) || !small(&load) {
                return Err("Times or demands are out of range".into());
            }
        } else {
            let (q, b) = (of(&self.demand), of(&self.backhaul));
            if !small(&q) || !small(&b) || q.iter().zip(&b).any(|(q, b)| (*q > 0) == (*b > 0)) || !(0..=1 << 40).contains(&vehicle.capacity) {
                return Err("Every client needs one kind of demand".into());
            }
            size = q.iter().zip(&b).map(|(q, b)| q + b).collect::<Vec<i64>>();
            early = size.iter().zip(&collects).map(|(s, &c)| s + if c { vehicle.capacity } else { 0 }).collect();
            late = collects.iter().map(|&c| vehicle.capacity * if c { 2 } else { 1 }).collect();
            (load, capacity, begin, end) = (vec![0; n], 0, 0, 2 * vehicle.capacity);
        }
        let ok: Vec<bool> = v.iter().map(|c| vehicle.allowed.as_ref().is_none_or(|a| a.contains(c))).collect();
        let pay = |length: i64| within(i128::from(vehicle.unit) * i128::from(length));
        let (mut first, mut arcs, mut back) = (Vec::new(), Vec::with_capacity(n), Vec::with_capacity(n));
        for i in 0..n {
            let mut links = Vec::new();
            let (out, home) = (self.d(vehicle.depot, v[i]), self.d(v[i], vehicle.depot));
            if ok[i] {
                let at = if timed { (begin + self.service[vehicle.depot] + out).max(early[i]) } else { early[i] };
                if at <= late[i] && load[i] <= capacity && (timed || !collects[i]) {
                    first.push((i, at, terms.arc(pay(out)?, n, i)?));
                }
                for k in (0..n).filter(|&k| k != i && ok[k] && load[i] + load[k] <= capacity) {
                    let length = self.d(v[i], v[k]);
                    let grows = if timed { self.service[v[i]] + length } else { size[k] };
                    if early[i] + grows <= late[k] {
                        links.push((k, grows, terms.arc(pay(length)?, i, k)?));
                    }
                }
            }
            arcs.push(links);
            back.push(Some((if timed { self.service[v[i]] + home } else { 0 }, terms.arc(pay(home)?, i, n)?)));
        }
        let base = within(i128::from(terms.scale) * i128::from(vehicle.fixed))?;
        Ok(Network { base, first, arcs, back, early, late, end, load, capacity })
    }
}
