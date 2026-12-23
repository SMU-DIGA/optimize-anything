//! What the shared route pricing needs to know about requests with time windows.
use super::{Best, Problem};
use crate::routes::{self, price::Graph, Task};
use crate::util::Clock;
use serde_json::Value;

/// The network of the vehicles, if there is a bound for the problem.
pub fn graph(p: &Problem) -> Option<Graph> {
    let n = p.size() - 1;
    if !(2..=routes::LIMIT).contains(&n) || p.node.iter().any(|v| v.early < 0) {
        return None;
    }
    let step = |a: usize, b: usize| i64::from(p.node[a].service) + i64::from(p.d(a as u32, b as u32));
    let cost = |a: usize, b: usize| i64::from(p.d(a as u32, b as u32));
    let windows = (p.node.iter().map(|v| v.early).collect(), p.node.iter().map(|v| v.late).collect());
    let mut graph = Graph::new(
        p.vehicles, 0, windows, p.node[0].late, p.node.iter().map(|v| v.demand).collect(), p.capacity,
        |c| (c % 2 == 1).then(|| (i64::from(p.node[0].early) + step(0, c), cost(0, c))),
        // A vehicle does not collect what it has just delivered.
        |a, b| (a % 2 == 1 || b + 1 != a).then(|| (step(a, b), cost(a, b))),
        |c| (c % 2 == 0).then(|| (step(c, 0), cost(c, 0))),
    );
    graph.dense = (0..=n).flat_map(|a| (0..=n).map(move |b| (a, b))).map(|(a, b)| step(a, b).min(1 << 29) as i32).collect();
    routes::fits(n, std::slice::from_ref(&graph)).then_some(graph)
}

pub fn ascend(p: &Problem, graph: &Graph, best: &Best, clock: &Clock) -> Option<(i64, Value, Value)> {
    let n = p.size() - 1;
    let step = |a: usize, b: usize| i64::from(p.node[a].service) + i64::from(p.d(a as u32, b as u32));
    let near = (0..=n).map(|b| {
        if b == 0 {
            return Vec::new();
        }
        let again = |a: usize| {
            let there = (i64::from(p.node[a].early) + step(a, b)).max(i64::from(p.node[b].early));
            there <= i64::from(p.node[b].late) && there + step(b, a) <= i64::from(p.node[a].late)
        };
        // Pickups alone: a delivery cannot return without its pickup.
        let mut list: Vec<usize> = (1..=n).step_by(2).filter(|&a| a != b && again(a)).collect();
        list.sort_by_key(|&a| (p.d(a as u32, b as u32), a));
        list.truncate(12);
        list.into_iter().map(|a| a as u32).collect()
    }).collect();
    let task = Task {
        n, graphs: std::slice::from_ref(graph), near, pairs: true, cost: best.cost, prize: vec![None; n + 1], loads: Vec::new(), capacity: 0,
        plan: best.routes.iter().filter(|r| !r.is_empty()).map(|r| (0, r.clone())).collect(),
        pool: best.pool.iter().map(|r| (0, r.clone())).collect(),
    };
    let found = routes::ascend(&task, clock)?;
    let evidence = found.evidence(|c| p.label[c as usize], vec![1]);
    Some((found.value, evidence, found.stats))
}
