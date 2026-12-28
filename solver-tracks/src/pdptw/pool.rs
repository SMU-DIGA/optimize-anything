//! Recombination of the routes of good solutions by set covering, as in Curtois,
//! Landa-Silva, Qu and Laesanklang (2018) and Sartori and Buriol (2020). The branch and cut of `mip` solves it.
use super::{request, Problem};
use crate::{mip, mps::Model, util::Clock, Context};
use std::collections::HashMap;

struct Seen {
    cost: i64,
    stamp: u64,
    nodes: Vec<u32>,
}

/// Routes by a hash of their set of requests, the cheapest order of each.
pub(crate) struct Pool {
    key: Vec<u64>,
    routes: HashMap<u64, Seen>,
    stamp: u64,
    limit: usize,
}

impl Pool {
    /// Between `limit` and twice as many routes are kept.
    pub fn new(key: Vec<u64>, limit: usize) -> Self {
        Self { key, routes: HashMap::new(), stamp: 0, limit }
    }

    pub fn add(&mut self, cost: i64, nodes: impl Iterator<Item = u32> + Clone) {
        let key = nodes.clone().filter(|v| v % 2 == 1).fold(0u64, |h, v| h.wrapping_add(self.key[request(v)]));
        self.stamp += 1;
        let seen = self.routes.entry(key).or_insert(Seen { cost: i64::MAX, stamp: 0, nodes: Vec::new() });
        seen.stamp = self.stamp;
        if cost < seen.cost {
            (seen.cost, seen.nodes) = (cost, nodes.collect());
        }
        if self.routes.len() > 2 * self.limit {
            self.shrink();
        }
    }

    /// Keeps the routes that were seen last.
    fn shrink(&mut self) {
        if self.routes.len() > self.limit {
            let mut stamps: Vec<u64> = self.routes.values().map(|s| s.stamp).collect();
            stamps.sort_unstable_by(|a, b| b.cmp(a));
            let least = stamps[self.limit - 1];
            self.routes.retain(|_, s| s.stamp >= least);
        }
    }

    /// The cheapest cover of all requests that is found, with every request served once.
    pub fn combine(&mut self, p: &Problem, clock: Clock, seed: u64) -> Option<Vec<Vec<u32>>> {
        self.shrink();
        let mut list: Vec<&Seen> = self.routes.values().collect();
        list.sort_unstable_by_key(|s| s.stamp);
        let mut rows = vec![Vec::new(); p.requests];
        for (j, s) in list.iter().enumerate() {
            s.nodes.iter().filter(|&v| v % 2 == 1).for_each(|&v| rows[request(v)].push((j, 1.0)));
        }
        rows.push((0..list.len()).map(|j| (j, 1.0)).collect());
        let (mut least, mut most) = (vec![1.0; p.requests], vec![f64::INFINITY; p.requests]);
        least.push(0.0);
        most.push(p.vehicles as f64);
        let model = Model {
            columns: (0..list.len()).map(|j| format!("x{j}")).collect(),
            row_names: (0..rows.len()).map(|i| format!("r{i}")).collect(),
            cost: list.iter().map(|s| s.cost as f64).collect(),
            offset: 0.0,
            integer: vec![true; list.len()],
            lower: vec![0.0; list.len()],
            upper: vec![1.0; list.len()],
            rows,
            row_lower: least,
            row_upper: most,
            quadratic: Vec::new(),
            sizes: Vec::new(),
        };
        let found = mip::solve(model, &Context { clock, seed, method: Some("branch-and-cut".into()), bound: true }).ok()?;
        let x = found.solution.as_array()?;
        let mut routes: Vec<Vec<u32>> =
            list.iter().zip(x).filter(|(_, v)| v.as_f64().is_some_and(|v| v > 0.5)).map(|(s, _)| s.nodes.clone()).collect();
        // A request on several routes stays where leaving saves least.
        for r in 0..p.requests {
            let without = |t: &[u32]| t.iter().copied().filter(|&v| request(v) != r).collect::<Vec<_>>();
            let on = (0..routes.len()).filter(|&k| routes[k].contains(&(2 * r as u32 + 1)));
            let saving = |k: usize| p.cost(&routes[k..=k]) - p.cost(&[without(&routes[k])]);
            let mut on: Vec<(i64, usize)> = on.map(|k| (saving(k), k)).collect();
            if on.is_empty() {
                return None;
            }
            on.sort_unstable();
            for &(_, k) in &on[1..] {
                routes[k] = without(&routes[k]);
            }
        }
        routes.retain(|r| !r.is_empty());
        Some(routes)
    }
}
