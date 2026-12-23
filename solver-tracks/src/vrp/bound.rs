//! What the shared route pricing needs to know about a problem of this track.
//!
//! The limit on the duration of a route counts only without windows, where it ends the day. Leaving
//! it out otherwise makes more routes and a valid bound.
//! Without windows the position is the load. Backhaul loads then count on top of a full vehicle, so
//! that a route which has begun to collect cannot deliver any more.
use super::{Best, Problem, BARRED, EVER};
use crate::routes::{self, price::Graph, Bound, Task};
use crate::util::Clock;
use serde_json::Value;

/// The networks of all kinds of vehicles, empty when there is no bound for the problem.
pub fn graphs(p: &Problem) -> Vec<Graph> {
    let mixed = (0..p.nodes).any(|i| p.demand[i][1] > 0);
    let timed = p.timed && !mixed && p.clients().all(|i| p.demand[i][0] >= 0);
    let plain = !p.timed && p.clients().all(|i| (p.demand[i][0] > 0) != (p.demand[i][1] > 0));
    // Every kind has its own arcs, which are quadratic in number.
    if !(2..=routes::LIMIT).contains(&p.n()) || p.n() * p.n() * p.kinds.len() > 8_000_000 || !timed && !plain {
        return Vec::new();
    }
    let graphs: Vec<Graph> = (0..p.kinds.len()).map(|k| graph(p, k)).collect();
    if routes::fits(p.n(), &graphs) { graphs } else { Vec::new() }
}

fn graph(p: &Problem, k: usize) -> Graph {
    let kind = &p.kinds[k];
    let (n, depot, base) = (p.n(), kind.depot, p.depots - 1);
    let may = |c: usize| p.allowed[base + c] >> k & 1 == 1;
    let cost = |a: usize, b: usize| (p.d(a, b) < i64::from(BARRED)).then(|| kind.unit * p.d(a, b));
    let clip = |v: i64| v.clamp(0, 1 << 29) as i32;
    if p.timed {
        let free = p.window.iter().all(|w| *w == [0, EVER]);
        let day = p.duration.filter(|_| free).unwrap_or(EVER);
        let early = (0..=n).map(|c| if c == 0 { 0 } else { clip(p.window[base + c][0]) }).collect();
        let late = (0..=n).map(|c| if c == 0 { 0 } else { clip(p.window[base + c][1].min(day)) }).collect();
        let load = (0..=n).map(|c| if c == 0 { 0 } else { clip(p.demand[base + c][0]) }).collect();
        let go = |a: usize, b: usize| Some((p.service[a] + p.d(a, b), cost(a, b)?));
        return Graph::new(
            kind.vehicles.len(), kind.fixed, (early, late), clip(p.window[depot][1].min(day)), load, clip(kind.capacity),
            |c| may(c).then(|| go(depot, base + c)).flatten().map(|(s, v)| (p.window[depot][0] + s, v)),
            |a, b| (may(a) && may(b)).then(|| go(base + a, base + b)).flatten(),
            |c| go(base + c, depot),
        );
    }
    let q = kind.capacity;
    let load = |c: usize| p.demand[base + c][0] + p.demand[base + c][1];
    let collects = |c: usize| p.demand[base + c][1] > 0;
    let early = (0..=n).map(|c| if c == 0 { 0 } else { clip(load(c) + if collects(c) { q } else { 0 }) }).collect();
    let late = (0..=n).map(|c| if c == 0 { 0 } else { clip(if collects(c) { 2 * q } else { q }) }).collect();
    Graph::new(
        kind.vehicles.len(), kind.fixed, (early, late), clip(2 * q), vec![0; n + 1], 0,
        |c| if may(c) { Some((load(c), cost(depot, base + c)?)) } else { None },
        |a, b| if may(a) && may(b) { Some((load(b), cost(base + a, base + b)?)) } else { None },
        |c| Some((0, cost(base + c, depot)?)),
    )
}

pub fn ascend(p: &Problem, graphs: &[Graph], best: &Best, clock: &Clock) -> Option<(i64, Value, Value)> {
    let (n, base) = (p.n(), p.depots - 1);
    let near = (0..=n).map(|b| {
        if b == 0 {
            return Vec::new();
        }
        // A memory helps only for customers to which the vehicle could return.
        let b = base + b;
        let far = |a: usize| p.d(a, b) + p.d(b, a);
        let again = |a: usize| {
            let there = (p.window[a][0] + p.service[a] + p.d(a, b)).max(p.window[b][0]);
            far(a) < i64::from(BARRED) && (!p.timed || there <= p.window[b][1] && there + p.service[b] + p.d(b, a) <= p.window[a][1])
        };
        let mut list: Vec<usize> = p.clients().filter(|&a| a != b && again(a)).collect();
        list.sort_by_key(|&a| (far(a), a));
        list.truncate(12);
        list.into_iter().map(|a| (a - base) as u32).collect()
    }).collect();
    let local = |routes: &[super::Route]| routes.iter().filter(|r| !r.1.is_empty())
        .map(|(k, r)| (*k, r.iter().map(|&c| c - base as u32).collect::<Vec<u32>>())).collect::<Vec<_>>();
    let task = Task {
        n, graphs, near, pairs: false, cost: best.cost,
        prize: (0..=n).map(|c| if c == 0 { None } else { Some(p.prize[base + c]).filter(|&v| v > 0) }).collect(),
        loads: (0..=n).map(|c| if c == 0 { [0, 0] } else { p.demand[base + c] }).collect(),
        capacity: p.kinds.iter().map(|k| k.capacity).max().unwrap_or(0),
        plan: local(&best.routes), pool: local(&best.pool),
    };
    let found: Bound = routes::ascend(&task, clock)?;
    let evidence = found.evidence(|c| p.label[base + c as usize], p.kinds.iter().map(|k| k.vehicles[0]).collect());
    Some((found.value, evidence, found.stats))
}
