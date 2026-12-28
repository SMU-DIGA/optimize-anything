//! Pickup and delivery with time windows, VRPLIB files of type PDPTW.
//!
//! Distances are 1000 times the Euclidean ones, rounded to the nearest integer, and the times of
//! the file count 1000 each. Travel time equals distance. A vehicle leaves the depot at its
//! earliest time, may wait for a window to open, must start the service within the window and
//! return by the latest time of the depot. A delivery follows its pickup on the same route. At
//! most `VEHICLES` routes have a customer. The objective is the total distance.
use crate::input::{exact, File};
use crate::timed::{Network, Terms, MOST_CUSTOMERS};
use crate::{charge, integer, list, Checked};
use serde_json::Value;
use std::collections::HashSet;

pub const SCALE: i64 = 1000;

#[derive(Clone, Copy)]
struct Node {
    demand: i64,
    early: i64,
    late: i64,
    service: i64,
    /// The other end of the request.
    other: usize,
}

/// Nodes count from 0 here and from 1 in the file.
pub struct Problem {
    vehicles: i64,
    capacity: i64,
    depot: usize,
    points: Vec<[i64; 2]>,
    rows: Vec<Node>,
}

impl Problem {
    pub fn read(raw: &[u8]) -> Result<Self, String> {
        let file = File::read(raw)?;
        let known = ["NAME", "COMMENT", "TYPE", "DIMENSION", "VEHICLES", "CAPACITY", "EDGE_WEIGHT_TYPE"];
        let sections = ["NODE_COORD_SECTION", "PICKUP_AND_DELIVERY_SECTION", "DEPOT_SECTION"];
        if file.value("TYPE")? != "PDPTW" || file.value("EDGE_WEIGHT_TYPE")? != "EUC_2D" || file.head.keys().any(|k| !known.contains(k))
            || file.sections.keys().any(|k| !sections.contains(k)) {
            return Err("Not a plain PDPTW input with EUC_2D distances".into());
        }
        let n = usize::try_from(file.number("DIMENSION")?).ok().filter(|n| (1..=20_000).contains(n)).ok_or("Invalid DIMENSION")?;
        // Rows of integers by node.
        let table = |key: &str, width: usize| -> Result<Vec<Vec<i64>>, String> {
            let data = file.section(key)?.iter().map(|t| t.parse::<i64>().ok().filter(|v| v.abs() <= 1_000_000_000_000).ok_or(format!("Invalid number in {key}")))
                .collect::<Result<Vec<_>, _>>()?;
            let mut rows = vec![Vec::new(); n];
            if data.len() != n * (width + 1) {
                return Err(format!("{key} does not match the dimension"));
            }
            for row in data.chunks(width + 1) {
                let at = usize::try_from(row[0] - 1).ok().filter(|&at| at < n && rows[at].is_empty()).ok_or(format!("Wrong node number in {key}"))?;
                rows[at] = row[1..].to_vec();
            }
            Ok(rows)
        };
        let points: Vec<[i64; 2]> = table("NODE_COORD_SECTION", 2)?.iter().map(|p| [p[0], p[1]]).collect();
        let depot = match file.section("DEPOT_SECTION")? {
            [one, "-1"] => one.parse::<usize>().ok().filter(|d| (1..=n).contains(d)).ok_or("Invalid depot")? - 1,
            _ => return Err("Expected one depot".into()),
        };
        let table = table("PICKUP_AND_DELIVERY_SECTION", 6)?;
        let mut rows = Vec::with_capacity(n);
        for (v, r) in table.iter().enumerate() {
            let (demand, service, pickup, delivery) = (r[0], r[3], r[4], r[5]);
            if service < 0 || points[v].iter().any(|c| c.abs() > 1_000_000_000) {
                return Err("A negative service time, or a point out of range".into());
            }
            let mut node = Node { demand, early: SCALE * r[1], late: SCALE * r[2], service: SCALE * service, other: v };
            if v == depot {
                if demand != 0 || pickup != 0 || delivery != 0 || service != 0 {
                    return Err("The depot has a request or a service time".into());
                }
            } else {
                let number = pickup + delivery;
                node.other = usize::try_from(number - 1).ok().filter(|&o| (pickup == 0) != (delivery == 0) && o < n && o != depot && o != v)
                    .ok_or("A node is neither a pickup nor a delivery")?;
                let (back, own) = (&table[node.other], v as i64 + 1);
                let mirrored = if pickup != 0 { [0, own] } else { [own, 0] };
                if back[4..] != mirrored || demand != -back[0] || (demand > 0) != (delivery != 0) {
                    return Err("A request is inconsistent".into());
                }
            }
            rows.push(node);
        }
        Ok(Self { vehicles: file.number("VEHICLES")?, capacity: file.number("CAPACITY")?, depot, points, rows })
    }

    fn d(&self, a: usize, b: usize) -> i64 {
        exact(self.points[a], self.points[b], 0, SCALE, true)
    }

    fn cost(&self, routes: &Value) -> Result<i64, String> {
        let (mut seen, mut total, mut used) = (vec![false; self.rows.len()], 0, 0);
        seen[self.depot] = true;
        for route in list(routes)? {
            let route = list(route)?;
            used += i64::from(!route.is_empty());
            let (mut last, mut load, mut time, mut aboard) = (self.depot, 0, self.rows[self.depot].early, HashSet::new());
            for v in route {
                let v = usize::try_from(integer(v)? - 1).ok().filter(|&v| v < seen.len()).ok_or("Unknown node")?;
                if std::mem::replace(&mut seen[v], true) {
                    return Err("A node is visited twice".into());
                }
                let (node, leg) = (self.rows[v], self.d(last, v));
                total += leg;
                time = (time + leg).max(node.early);
                if time > node.late {
                    return Err("A node is reached after its window".into());
                }
                time += node.service;
                load += node.demand;
                if load > self.capacity {
                    return Err("A load exceeds the capacity".into());
                }
                if node.demand > 0 {
                    aboard.insert(v);
                } else if !aboard.remove(&node.other) {
                    return Err("A delivery without its pickup before it on the same route".into());
                }
                last = v;
            }
            if !aboard.is_empty() {
                return Err("A pickup without its delivery on the same route".into());
            }
            let leg = self.d(last, self.depot);
            total += leg;
            if last != self.depot && time + leg > self.rows[self.depot].late {
                return Err("A route returns after the depot closes".into());
            }
        }
        if seen.contains(&false) {
            return Err("A node is not visited".into());
        }
        if used > self.vehicles {
            return Err("More routes than vehicles".into());
        }
        Ok(total)
    }

    pub fn check(&self, solution: &Value, evidence: &Value) -> Result<Checked, String> {
        let objective = if solution.is_null() { None } else { Some(self.cost(solution)?) };
        if evidence.is_null() {
            return Ok(Checked { objective, bound: None, bound_kind: None });
        }
        if evidence["kind"] != "route-prices" || !(2..=MOST_CUSTOMERS + 1).contains(&self.rows.len()) {
            return Err("Unknown evidence, or too many customers".into());
        }
        let bound = self.route_bound(evidence)?;
        if objective.is_some_and(|o| bound > o) {
            return Err("The bound exceeds the cost of the routes".into());
        }
        Ok(Checked { objective, bound: Some(bound), bound_kind: Some("route-prices") })
    }

    fn route_bound(&self, evidence: &Value) -> Result<i64, String> {
        // Every pickup stands at an even place, its delivery follows.
        let order: Vec<usize> = (0..self.rows.len()).filter(|&v| self.rows[v].demand > 0).flat_map(|v| [v, self.rows[v].other]).collect();
        let labels: Vec<i64> = order.iter().map(|&v| v as i64 + 1).collect();
        let terms = Terms::read(evidence, &labels, |_| Err("Capacity cuts do not hold for requests".into()))?;
        let [vehicle] = &list(&evidence["fleet"])?[..] else { return Err("Expected one kind of vehicles".into()) };
        let (price, width) = (charge(&vehicle[1])?, integer(&vehicle[2])?);
        let n = order.len();
        let (begin, end) = (self.rows[self.depot].early, self.rows[self.depot].late);
        let of = |f: fn(&Node) -> i64| order.iter().map(|&v| f(&self.rows[v])).collect::<Vec<i64>>();
        let (load, early, late, service) = (of(|r| r.demand), of(|r| r.early), of(|r| r.late), of(|r| r.service));
        if begin < 0 || self.vehicles < 0 || early.iter().any(|&e| e < 0) {
            return Err("Negative times or vehicles".into());
        }
        let step = |i: usize, k: usize| service[i] + self.d(order[i], order[k]);
        let (mut first, mut arcs, mut back) = (Vec::new(), Vec::with_capacity(n), Vec::with_capacity(n));
        for i in 0..n {
            let out = self.d(self.depot, order[i]);
            if i % 2 == 0 && begin + out <= late[i] && load[i] <= self.capacity {
                first.push((i, (begin + out).max(early[i]), terms.arc(out, n, i)?));
            }
            let mut links = Vec::new();
            // A vehicle does not collect what it has just delivered.
            for k in (0..n).filter(|&k| k != i && !(i % 2 == 1 && k == i - 1) && load[i] + load[k] <= self.capacity) {
                let grows = step(i, k);
                if early[i] + grows <= late[k] {
                    links.push((k, grows, terms.arc(grows - service[i], i, k)?));
                }
            }
            arcs.push(links);
            back.push(if i % 2 == 1 { Some((service[i] + out, terms.arc(out, i, n)?)) } else { None });
        }
        let limits = late.clone();
        let load = if evidence["loads"] == false { vec![0; n] } else { load.clone() };
        let net = Network { base: price, first, arcs, back, early: early.clone(), late: limits, end, load, capacity: self.capacity };
        terms.no_cheap_route(net, width, Some(&step), &mut 0)?;
        crate::ceiling(terms.total - i128::from(price) * i128::from(self.vehicles), terms.scale)
    }
}
