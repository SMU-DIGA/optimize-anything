//! Capacitated warehouse location with demand that may be split.
//!
//! - Beasley, "Lagrangean heuristics for location problems", EJOR 65 (1993):
//!   relaxed demand rows, one continuous knapsack per site, subgradient steps,
//!   and a warehouse set from every few multiplier vectors.
//! - Jacobsen, "Heuristics for the capacitated plant location model", EJOR 12
//!   (1983): local search that opens, closes and exchanges sites. Here a dual
//!   bound rejects most moves, the others get an exact transportation solution
//!   by successive shortest paths in the graph of open sites.
//!
//! The first certified bound is the relaxation of the model, solved as one
//! transportation problem. A branch and cut in `proof` then raises it to the cost of
//! the plan, up to 1e-7 of the value. The Lagrangian bound appears in `stats` only. Shares leave as decimals that satisfy every row exactly.
use super::{decimal_scale, dyadic, linear, report, Report, Trace};
use crate::{
    mps::Model,
    util::{Clock, Rng},
    Context, Outcome,
};
use serde_json::{json, Value};
use std::collections::HashMap;

mod proof;

/// Share of the time before the attempt at a proof.
const HEAD: f64 = 0.1;

struct Sites {
    /// Column of the opening decision, capacity row, cost and capacity per site.
    open: Vec<usize>,
    rows: Vec<usize>,
    fixed: Vec<f64>,
    capacity: Vec<i64>,
    /// Factor from the numbers of the model to the integral ones.
    scale: f64,
    /// Demand row, demand and arcs `(site, column, cost)` per customer. Shares without
    /// demand are in no capacity row, so their site is unknown.
    demand_rows: Vec<usize>,
    demand: Vec<i64>,
    arcs: Vec<Vec<(usize, usize, f64)>>,
    /// Cost per unit of demand, by customer and site. Infinite without an arc or without demand.
    unit: Vec<f64>,
    boxed: bool,
    /// Fewer open sites cannot hold the demand.
    least: usize,
}

fn build(model: &Model) -> Result<Sites, String> {
    linear(model)?;
    let n = model.cost.len();
    for j in 0..n {
        let binary = model.integer[j] && model.lower[j] == 0.0 && model.upper[j] == 1.0;
        let share = !model.integer[j] && model.lower[j] == 0.0 && model.upper[j] >= 1.0;
        if !binary && !share {
            return Err(format!("column {j} is neither binary nor a share"));
        }
    }
    let mut customer = vec![usize::MAX; n];
    let mut site = vec![(usize::MAX, 0.0); n];
    let (mut open, mut rows, mut capacity, mut demand_rows) = (vec![], vec![], vec![], vec![]);
    for (i, row) in model.rows.iter().enumerate() {
        let (low, high) = (model.row_lower[i], model.row_upper[i]);
        if low == 1.0 && high == 1.0 && row.iter().all(|e| e.1 == 1.0 && !model.integer[e.0]) {
            for &(j, _) in row {
                if customer[j] != usize::MAX {
                    return Err(format!("column {j} serves two customers"));
                }
                customer[j] = demand_rows.len();
            }
            demand_rows.push(i);
        } else if low == f64::NEG_INFINITY && high == 0.0 {
            let mut own = None;
            for &(j, a) in row {
                if model.integer[j] {
                    if own.is_some() || a >= 0.0 || site[j].0 != usize::MAX {
                        return Err(format!("row {i} does not have one warehouse of its own"));
                    }
                    own = Some((j, -a));
                } else if a <= 0.0 || site[j].0 != usize::MAX {
                    return Err(format!("row {i} has a share with an unexpected demand"));
                }
                site[j] = (rows.len(), a);
            }
            let (j, q) = own.ok_or_else(|| format!("row {i} has no warehouse"))?;
            open.push(j);
            capacity.push(q);
            rows.push(i);
        } else {
            return Err(format!("row {i} is neither a demand nor a capacity"));
        }
    }
    if demand_rows.is_empty() || rows.is_empty() {
        return Err("there are no customers or no warehouses".into());
    }
    if rows.len() > 2000 || rows.len() * demand_rows.len() > 20_000_000 {
        return Err("there are too many customers or warehouses".into());
    }
    let mut demand = vec![f64::NAN; demand_rows.len()];
    let mut arcs = vec![Vec::new(); demand_rows.len()];
    for j in 0..n {
        if model.integer[j] {
            if site[j].0 == usize::MAX {
                return Err(format!("column {j} has no capacity row"));
            }
            continue;
        }
        let k = customer[j];
        if k == usize::MAX {
            return Err(format!("column {j} belongs to no customer"));
        }
        if demand[k].is_nan() {
            demand[k] = site[j].1;
        }
        if demand[k] != site[j].1 {
            return Err(format!("customer of row {} has different demands", demand_rows[k]));
        }
        arcs[k].push((site[j].0, j, model.cost[j]));
    }
    let scale = decimal_scale(demand.iter().copied().filter(|d| !d.is_nan()).chain(capacity.iter().copied()))
        .ok_or("demands are not short decimals")?;
    let whole = |v: f64| (v * scale).round() as i64;
    let sites = rows.len();
    let demand: Vec<i64> = demand.iter().map(|&d| if d.is_nan() { 0 } else { whole(d) }).collect();
    let mut unit = vec![f64::INFINITY; demand.len() * sites];
    for (k, list) in arcs.iter().enumerate() {
        for &(i, _, c) in list {
            if demand[k] > 0 {
                let slot = &mut unit[k * sites + i];
                if slot.is_finite() {
                    return Err(format!("customer of row {} has two shares at one site", demand_rows[k]));
                }
                *slot = c / demand[k] as f64;
            }
        }
    }
    let mut size: Vec<i64> = capacity.iter().map(|&q| whole(q)).collect();
    size.sort_unstable_by(|a, b| b.cmp(a));
    let mut need: i64 = demand.iter().sum();
    let least = size.iter().take_while(|&&q| {
        let open = need > 0;
        need -= q;
        open
    }).count();
    Ok(Sites {
        least,
        fixed: open.iter().map(|&j| model.cost[j]).collect(),
        capacity: capacity.iter().map(|&q| whole(q)).collect(),
        boxed: model.upper.iter().all(|u| u.is_finite()),
        open,
        rows,
        scale,
        demand_rows,
        demand,
        arcs,
        unit,
    })
}

pub fn fits(model: &Model) -> Result<(), String> {
    build(model).map(|_| ())
}

/// Optimal flow for a set of open sites.
#[derive(Clone)]
struct Flow {
    open: Vec<usize>,
    /// `(place in open, amount)` per customer.
    amounts: Vec<Vec<(usize, i64)>>,
    load: Vec<i64>,
    /// Shipping cost without the fixed costs.
    cost: f64,
    /// Capacity price per open site.
    price: Vec<f64>,
}

impl Sites {
    fn n(&self) -> usize {
        self.demand.len()
    }

    /// Transportation problem by successive shortest paths. `extra` is a cost per unit and site.
    fn ship(&self, open: &[usize], extra: &[f64], clock: &Clock) -> Option<Flow> {
        let (k, all) = (open.len(), self.open.len());
        let unit = |j: usize, a: usize| self.unit[j * all + open[a]] + extra[open[a]];
        if open.iter().map(|&i| self.capacity[i]).sum::<i64>() < self.demand.iter().sum() {
            return None;
        }
        let mut amounts: Vec<Vec<(usize, i64)>> = vec![Vec::new(); self.n()];
        let mut load = vec![0i64; k];
        let mut inside: Vec<Vec<usize>> = vec![Vec::new(); k];
        for j in (0..self.n()).filter(|&j| self.demand[j] > 0) {
            let a = (0..k).min_by(|&a, &b| unit(j, a).total_cmp(&unit(j, b)))?;
            if !unit(j, a).is_finite() {
                return None;
            }
            amounts[j].push((a, self.demand[j]));
            load[a] += self.demand[j];
            inside[a].push(j);
        }
        // Cheapest way to send one unit of a customer from one site to another.
        let mut arcs = vec![(f64::INFINITY, 0usize); k * k];
        let scan = |arcs: &mut [(f64, usize)], inside: &[usize], a: usize| {
            let row = &mut arcs[a * k..(a + 1) * k];
            row.fill((f64::INFINITY, 0));
            for &j in inside {
                let from = unit(j, a);
                for (b, slot) in row.iter_mut().enumerate() {
                    let d = unit(j, b) - from;
                    if d < slot.0 {
                        *slot = (d, j);
                    }
                }
            }
        };
        for a in 0..k {
            scan(&mut arcs, &inside[a], a);
        }
        let room = |load: &[i64], a: usize| self.capacity[open[a]] - load[a];
        let mut price = vec![0.0; k];
        let mut next = vec![usize::MAX; k];
        loop {
            // Distance from every site to one with room, which is also the price of its capacity.
            for a in 0..k {
                price[a] = if room(&load, a) > 0 { 0.0 } else { f64::INFINITY };
                next[a] = usize::MAX;
            }
            for _ in 0..k {
                let mut changed = false;
                for a in 0..k {
                    for b in 0..k {
                        let d = arcs[a * k + b].0 + price[b];
                        if a != b && d < price[a] - 1e-11 * (1.0 + d.abs()) && room(&load, a) <= 0 {
                            (price[a], next[a]) = (d, b);
                            changed = true;
                        }
                    }
                }
                if !changed {
                    break;
                }
            }
            let Some(start) = (0..k).filter(|&a| room(&load, a) < 0).min_by(|&a, &b| price[a].total_cmp(&price[b])) else { break };
            if !price[start].is_finite() || clock.over() {
                return None;
            }
            let mut path = vec![start];
            let mut amount = -room(&load, start);
            let mut a = start;
            while next[a] != usize::MAX {
                let b = next[a];
                let j = arcs[a * k + b].1;
                amount = amount.min(amounts[j].iter().find(|e| e.0 == a).map_or(0, |e| e.1));
                path.push(b);
                a = b;
                if path.len() > k {
                    return None;
                }
            }
            amount = amount.min(room(&load, a));
            if amount <= 0 {
                return None;
            }
            for w in path.windows(2) {
                let (a, b) = (w[0], w[1]);
                let j = arcs[a * k + b].1;
                let list = &mut amounts[j];
                if let Some(p) = list.iter().position(|e| e.0 == a) {
                    list[p].1 -= amount;
                    if list[p].1 == 0 {
                        list.swap_remove(p);
                        inside[a].retain(|&i| i != j);
                    }
                }
                match list.iter_mut().find(|e| e.0 == b) {
                    Some(e) => e.1 += amount,
                    None => {
                        list.push((b, amount));
                        inside[b].push(j);
                    }
                }
            }
            load[start] -= amount;
            load[a] += amount;
            for &a in &path {
                scan(&mut arcs, &inside[a], a);
            }
        }
        // Without any room all distances are infinite, and zero prices are as valid as others.
        for p in &mut price {
            *p = if p.is_finite() { p.max(0.0) } else { 0.0 };
        }
        let mut cost = 0.0;
        for (j, list) in amounts.iter().enumerate() {
            cost += list.iter().map(|&(a, f)| unit(j, a) * f as f64).sum::<f64>();
        }
        Some(Flow { open: open.to_vec(), amounts, load, cost, price })
    }

    /// Cost of customers without demand. They take the cheapest site, which may be closed.
    fn idle(&self) -> f64 {
        let idle = self.arcs.iter().zip(&self.demand).filter(|e| *e.1 == 0);
        idle.map(|(arcs, _)| arcs.iter().map(|a| a.2).fold(f64::INFINITY, f64::min)).sum()
    }
}

struct Search<'a> {
    sites: &'a Sites,
    context: &'a Context,
    clock: Clock,
    rng: Rng,
    zero: Vec<f64>,
    best: Option<Flow>,
    value: f64,
    known: HashMap<Vec<bool>, f64>,
    trace: Trace,
    offset: f64,
    solved: usize,
    skipped: usize,
}

impl Search<'_> {
    /// Total cost of an open set, with its flow unless the value was known already.
    fn evaluate(&mut self, open: &[bool]) -> (f64, Option<Flow>) {
        if let Some(&v) = self.known.get(open) {
            return (v, None);
        }
        let list: Vec<usize> = (0..open.len()).filter(|&i| open[i]).collect();
        self.solved += 1;
        let flow = self.sites.ship(&list, &self.zero, &self.clock);
        let mut value = flow.as_ref().map_or(f64::INFINITY, |f| f.cost + list.iter().map(|&i| self.sites.fixed[i]).sum::<f64>());
        let better = value < self.value - 1e-9 * value.abs();
        if better && flow.as_ref().is_some_and(|f| shares(self.sites, f).is_none()) {
            // Without any spare capacity the shares can be fractions that no decimal hits.
            value = f64::INFINITY;
        }
        if self.known.len() < 500_000 {
            self.known.insert(open.to_vec(), value);
        }
        if better && value.is_finite() {
            self.value = value;
            self.best.clone_from(&flow);
            self.trace.add(self.context, value + self.offset);
        }
        (value, flow)
    }

    /// Opens, closes and exchanges sites until no such move helps.
    fn descend(&mut self, open: &mut Vec<bool>, usable: &[bool]) -> f64 {
        let sites = self.sites;
        let (n, all) = (sites.n(), sites.open.len());
        let (mut value, mut flow) = self.evaluate(open);
        let demand: i64 = sites.demand.iter().sum();
        while !self.clock.over() {
            let Some(f) = flow.take().or_else(|| {
                let list: Vec<usize> = (0..all).filter(|&i| open[i]).collect();
                sites.ship(&list, &self.zero, &self.clock)
            }) else {
                return value;
            };
            // Cheapest and second cheapest priced site per customer.
            let mut low = vec![(f64::INFINITY, usize::MAX, f64::INFINITY); n];
            for (a, &i) in f.open.iter().enumerate() {
                for (j, l) in low.iter_mut().enumerate() {
                    let c = sites.unit[j * all + i] + f.price[a];
                    if c < l.0 {
                        *l = (c, a, l.0);
                    } else if c < l.2 {
                        l.2 = c;
                    }
                }
            }
            let capacity: i64 = f.open.iter().map(|&i| sites.capacity[i]).sum();
            let rent: f64 = f.open.iter().zip(&f.price).map(|(&i, p)| sites.fixed[i] - p * sites.capacity[i] as f64).sum();
            let full: f64 = rent + low.iter().zip(&sites.demand).filter(|e| *e.1 > 0).map(|(l, &d)| l.0 * d as f64).sum::<f64>();
            let enter: Vec<usize> = (0..all).filter(|&i| !open[i] && usable[i]).collect();
            let mut moves: Vec<(f64, usize, usize)> = Vec::new();
            let mut gains: Vec<(f64, i64)> = Vec::new();
            for out in 0..=f.open.len() {
                if self.clock.over() {
                    return value;
                }
                // `out == len` closes nothing.
                let closes = out < f.open.len();
                let (mut base, mut left) = (full, capacity);
                if closes {
                    let i = f.open[out];
                    base -= sites.fixed[i] - f.price[out] * sites.capacity[i] as f64;
                    left -= sites.capacity[i];
                    for (l, &d) in low.iter().zip(&sites.demand) {
                        if l.1 == out && d > 0 {
                            base += (l.2 - l.0) * d as f64;
                        }
                    }
                    if left >= demand && base < value - 1e-9 * value.abs() {
                        moves.push((base, out, usize::MAX));
                    }
                }
                for &i in &enter {
                    if left + sites.capacity[i] < demand {
                        continue;
                    }
                    // Best saving through the new site is a continuous knapsack over its customers.
                    gains.clear();
                    let (mut save, mut used) = (0.0, 0i64);
                    for (j, l) in low.iter().enumerate() {
                        let g = if closes && l.1 == out { l.2 } else { l.0 } - sites.unit[j * all + i];
                        if g > 0.0 && sites.demand[j] > 0 {
                            gains.push((g, sites.demand[j]));
                            save += g * sites.demand[j] as f64;
                            used += sites.demand[j];
                        }
                    }
                    if used > sites.capacity[i] && save.is_finite() && base + sites.fixed[i] - save < value {
                        gains.sort_unstable_by(|a, b| b.0.total_cmp(&a.0));
                        let mut room = sites.capacity[i];
                        save = 0.0;
                        for &(g, d) in &gains {
                            let t = d.min(room);
                            save += g * t as f64;
                            room -= t;
                            if room == 0 {
                                break;
                            }
                        }
                    }
                    let bound = if save.is_finite() { base + sites.fixed[i] - save } else { f64::NEG_INFINITY };
                    if bound < value - 1e-9 * value.abs() {
                        moves.push((bound, out, i));
                    } else {
                        self.skipped += 1;
                    }
                }
            }
            moves.sort_unstable_by(|a, b| a.0.total_cmp(&b.0).then((a.1, a.2).cmp(&(b.1, b.2))));
            let mut better = false;
            for (_, out, enter) in moves {
                if self.clock.over() {
                    return value;
                }
                let mut next = open.clone();
                if out < f.open.len() {
                    next[f.open[out]] = false;
                }
                if enter != usize::MAX {
                    next[enter] = true;
                }
                let (v, g) = self.evaluate(&next);
                if v < value - 1e-9 * value.abs() {
                    (value, *open, flow) = (v, next, g);
                    better = true;
                    break;
                }
            }
            if !better {
                break;
            }
        }
        value
    }

    /// Lagrangian value of the demand prices, the reduced cost of every site and the subgradient.
    fn relax(&self, u: &[f64], fixed: Option<&[Option<bool>]>) -> (f64, Vec<f64>, Vec<f64>) {
        let sites = self.sites;
        let all = sites.open.len();
        let mut value: f64 = u.iter().zip(&sites.demand).map(|(u, &d)| u * d as f64).sum();
        let mut slack: Vec<f64> = sites.demand.iter().map(|&d| d as f64).collect();
        let mut reduced = Vec::with_capacity(all);
        let mut gains: Vec<(f64, usize)> = Vec::new();
        // Customers that each site would serve.
        let mut served: Vec<(usize, i64)> = Vec::new();
        let mut start = vec![0; all + 1];
        let state = |i: usize| fixed.and_then(|f| f[i]);
        for i in 0..all {
            let mut save = 0.0;
            if state(i) != Some(false) {
                gains.clear();
                gains.extend((0..u.len()).map(|j| (u[j] - sites.unit[j * all + i], j)).filter(|g| g.0 > 0.0));
                gains.sort_unstable_by(|a, b| b.0.total_cmp(&a.0));
                let mut room = sites.capacity[i];
                for &(g, j) in &gains {
                    let t = sites.demand[j].min(room);
                    save += g * t as f64;
                    room -= t;
                    served.push((j, t));
                    if room == 0 {
                        break;
                    }
                }
            }
            start[i + 1] = served.len();
            reduced.push(sites.fixed[i] - save);
        }
        let mut free: Vec<usize> = (0..all).filter(|&i| state(i).is_none()).collect();
        free.sort_unstable_by(|&a, &b| reduced[a].total_cmp(&reduced[b]));
        let taken = (0..all).filter(|&i| state(i) == Some(true)).count();
        // Too few sites cannot hold the demand, so the best others join and set a price for all.
        let missing = sites.least.saturating_sub(taken).min(free.len());
        let price = if missing > 0 { reduced[free[missing - 1]].max(0.0) } else { 0.0 };
        value += price * missing as f64;
        for (k, &i) in free.iter().enumerate() {
            let join = k < missing || reduced[i] < 0.0;
            reduced[i] -= price;
            if join {
                value += reduced[i];
                served[start[i]..start[i + 1]].iter().for_each(|&(j, t)| slack[j] -= t as f64);
            }
        }
        for i in (0..all).filter(|&i| state(i) == Some(true)) {
            value += reduced[i];
            served[start[i]..start[i + 1]].iter().for_each(|&(j, t)| slack[j] -= t as f64);
        }
        (value, reduced, slack)
    }
}

/// A share of one in the output, with `DIGITS` decimals.
const DIGITS: usize = 15;
const UNITS: i128 = 10i128.pow(DIGITS as u32);

/// Shares in units of 1/UNITS that satisfy all rows exactly, or nothing if that fails.
fn shares(sites: &Sites, flow: &Flow) -> Option<Vec<Vec<(usize, i128)>>> {
    let k = flow.open.len();
    let mut amounts = flow.amounts.clone();
    while cancel(sites, flow, &mut amounts) {}
    let mut out: Vec<Vec<(usize, i128)>> = amounts
        .iter()
        .map(|list| if list.len() == 1 { vec![(list[0].0, UNITS)] } else { Vec::new() })
        .collect();
    // Weight that is settled per site, in demand times UNITS.
    let mut settled = vec![0i128; k];
    let mut split: Vec<Vec<usize>> = vec![Vec::new(); k];
    for (j, list) in amounts.iter().enumerate() {
        if list.len() == 1 {
            settled[list[0].0] += i128::from(sites.demand[j]) * UNITS;
        }
        if list.len() > 1 {
            for e in list {
                split[e.0].push(j);
            }
        }
    }
    let room = |a: usize| i128::from(sites.capacity[flow.open[a]] - flow.load[a]);
    let mut roots: Vec<usize> = (0..k).filter(|&a| !split[a].is_empty()).collect();
    roots.sort_by_key(|&a| (-room(a), a));
    let mut seen = vec![false; k];
    for root in roots {
        if seen[root] {
            continue;
        }
        // The split customers form a forest. Leaves round down, the root has room for what is left.
        let mut order: Vec<(usize, usize)> = vec![(root, usize::MAX)];
        seen[root] = true;
        let mut at = 0;
        while at < order.len() {
            let (a, from) = order[at];
            at += 1;
            for &j in split[a].iter().filter(|&&j| j != from) {
                for e in &amounts[j] {
                    if e.0 != a {
                        if seen[e.0] {
                            return None;
                        }
                        seen[e.0] = true;
                        order.push((e.0, j));
                    }
                }
            }
        }
        for &(a, up) in order.iter().rev() {
            // Customers below this site have settled all their other shares.
            for &j in split[a].iter().filter(|&&j| j != up) {
                let rest = UNITS - out[j].iter().map(|e| e.1).sum::<i128>();
                out[j].push((a, rest));
                settled[a] += rest * i128::from(sites.demand[j]);
            }
            if up != usize::MAX {
                let d = i128::from(sites.demand[up]);
                let amount = amounts[up].iter().find(|e| e.0 == a).map_or(0, |e| i128::from(e.1));
                let most = (i128::from(sites.capacity[flow.open[a]]) * UNITS - settled[a]).max(0) / d;
                let share = (amount * UNITS / d).min(most);
                out[up].push((a, share));
                settled[a] += share * d;
            }
        }
    }
    // A component without any room exceeds its root by a hair. That goes to a site with room.
    for a in 0..k {
        let over = settled[a] - i128::from(sites.capacity[flow.open[a]]) * UNITS;
        if over <= 0 {
            continue;
        }
        let all = sites.open.len();
        let (j, b, t) = (0..out.len()).find_map(|j| {
            let own = out[j].iter().find(|e| e.0 == a)?.1;
            let d = i128::from(sites.demand[j]);
            let t = (over + d - 1) / d;
            let b = (0..k).find(|&b| {
                sites.unit[j * all + flow.open[b]].is_finite()
                    && settled[b] + t * d <= i128::from(sites.capacity[flow.open[b]]) * UNITS
            })?;
            (own >= t).then_some((j, b, t))
        })?;
        let d = i128::from(sites.demand[j]);
        for e in &mut out[j] {
            if e.0 == a {
                e.1 -= t;
            }
        }
        match out[j].iter_mut().find(|e| e.0 == b) {
            Some(e) => e.1 += t,
            None => out[j].push((b, t)),
        }
        settled[a] -= t * d;
        settled[b] += t * d;
    }
    let exact = (0..k).all(|a| settled[a] <= i128::from(sites.capacity[flow.open[a]]) * UNITS)
        && out.iter().zip(&sites.demand).all(|(list, &d)| {
            d == 0 || (list.iter().map(|e| e.1).sum::<i128>() == UNITS && list.iter().all(|e| e.1 >= 0))
        });
    exact.then_some(out)
}

/// Removes one cycle among split customers without raising the cost. False if there is none.
fn cancel(sites: &Sites, flow: &Flow, amounts: &mut [Vec<(usize, i64)>]) -> bool {
    let (k, all) = (flow.open.len(), sites.open.len());
    let mut split: Vec<Vec<usize>> = vec![Vec::new(); k];
    for (j, list) in amounts.iter().enumerate().filter(|e| e.1.len() > 1) {
        for e in list {
            split[e.0].push(j);
        }
    }
    let mut parent = vec![(usize::MAX, usize::MAX); k];
    let mut seen = vec![false; k];
    let mut used = vec![false; amounts.len()];
    for root in 0..k {
        if seen[root] {
            continue;
        }
        seen[root] = true;
        let mut stack = vec![root];
        while let Some(a) = stack.pop() {
            for &j in &split[a] {
                if used[j] {
                    continue;
                }
                used[j] = true;
                for e in &amounts[j] {
                    let b = e.0;
                    if b == a {
                        continue;
                    }
                    if !seen[b] {
                        seen[b] = true;
                        parent[b] = (a, j);
                        stack.push(b);
                        continue;
                    }
                    // Tree paths of both ends give a closed walk of moves (customer, from, to).
                    let climb = |mut v: usize| {
                        let mut path = vec![v];
                        while parent[v].0 != usize::MAX {
                            v = parent[v].0;
                            path.push(v);
                        }
                        path
                    };
                    let (pa, pb) = (climb(a), climb(b));
                    let Some(top) = pa.iter().copied().find(|v| pb.contains(v)) else { continue };
                    let mut moves = vec![(j, a, b)];
                    for &v in pb.iter().take_while(|&&v| v != top) {
                        moves.push((parent[v].1, v, parent[v].0));
                    }
                    let down: Vec<usize> = pa.iter().copied().take_while(|&v| v != top).collect();
                    for &v in down.iter().rev() {
                        moves.push((parent[v].1, parent[v].0, v));
                    }
                    let unit = |j: usize, a: usize| sites.unit[j * all + flow.open[a]];
                    let change: f64 = moves.iter().map(|&(j, a, b)| unit(j, b) - unit(j, a)).sum();
                    if change > 0.0 {
                        for m in &mut moves {
                            *m = (m.0, m.2, m.1);
                        }
                    }
                    let amount = |list: &[(usize, i64)], a: usize| list.iter().find(|e| e.0 == a).map_or(0, |e| e.1);
                    // One customer may appear twice in a row, then its middle site gains what it loses.
                    let mut need: HashMap<(usize, usize), i64> = HashMap::new();
                    for &(j, a, b) in &moves {
                        *need.entry((j, a)).or_default() -= 1;
                        *need.entry((j, b)).or_default() += 1;
                    }
                    let step = need.iter().filter(|e| *e.1 < 0).map(|(&(j, a), &c)| amount(&amounts[j], a) / -c).min().unwrap_or(0);
                    if step <= 0 {
                        return false;
                    }
                    for ((j, a), c) in need {
                        if let Some(e) = amounts[j].iter_mut().find(|e| e.0 == a) {
                            e.1 += c * step;
                        }
                        amounts[j].retain(|e| e.1 > 0);
                    }
                    return true;
                }
            }
        }
    }
    false
}

pub fn run(model: &Model, context: &Context) -> Result<Outcome, String> {
    let sites = build(model)?;
    let (n, all) = (sites.n(), sites.open.len());
    if let Some(j) = sites.arcs.iter().position(Vec::is_empty) {
        return Err(format!("customer of row {} has no site", sites.demand_rows[j]));
    }
    let keep = (0.02 + 1e-6 * model.cost.len() as f64) / context.clock.left().max(0.1);
    let clock = context.clock.slice(1.0 - keep);
    let everywhere: Vec<usize> = (0..all).collect();
    // The relaxation opens a site by the share of its capacity that is in use.
    let rent: Vec<f64> = (0..all)
        .map(|i| if sites.capacity[i] > 0 { sites.fixed[i].max(0.0) / sites.capacity[i] as f64 } else { 0.0 })
        .collect();
    let relaxed = sites.ship(&everywhere, &rent, &clock);
    if relaxed.is_none() && !clock.over() {
        return Err("the demand does not fit the capacity of all sites".into());
    }
    let mut prices = vec![0.0; model.rows.len()];
    let price: Vec<f64> = (0..all).map(|i| rent[i] + relaxed.as_ref().map_or(0.0, |f| f.price[i])).collect();
    for i in 0..all {
        prices[sites.rows[i]] = -dyadic(price[i] * sites.scale);
    }
    for (j, arcs) in sites.arcs.iter().enumerate() {
        let low = arcs
            .iter()
            .map(|&(i, _, c)| c - sites.rows.get(i).map_or(0.0, |&r| prices[r] * sites.demand[j] as f64 / sites.scale))
            .fold(f64::INFINITY, f64::min);
        prices[sites.demand_rows[j]] = if sites.boxed { low } else { low - 1e-9 * (1.0 + low.abs()) };
    }
    let relaxed_at = context.clock.elapsed();
    let offset = model.offset + sites.idle();
    let mut s = Search {
        sites: &sites,
        context,
        clock,
        rng: Rng::new(context.seed),
        zero: vec![0.0; all],
        best: None,
        value: f64::INFINITY,
        known: HashMap::new(),
        trace: Trace::default(),
        offset,
        solved: 0,
        skipped: 0,
    };
    s.clock = clock.slice(HEAD);
    let (mut strong, mut rounds, u) = improve(&mut s, relaxed.as_ref());
    s.clock = clock;
    let mut stats = json!({"sites": all, "customers": n, "relaxation_seconds": relaxed_at});
    let tree = lagrangian(&mut s, model, u, &clock, &mut stats);
    if tree.is_none() && !clock.over() {
        let more = improve(&mut s, relaxed.as_ref());
        (strong, rounds) = (strong.max(more.0), rounds + more.1);
    }
    let mut solution = None;
    if let Some((flow, out)) = s.best.as_ref().and_then(|f| shares(&sites, f).map(|o| (f, o))) {
        let mut text = vec![Value::from(0); model.cost.len()];
        let mut x = vec![0.0; model.cost.len()];
        for &i in &flow.open {
            text[sites.open[i]] = Value::from(1);
            x[sites.open[i]] = 1.0;
        }
        for j in 0..n {
            if sites.demand[j] == 0 {
                if let Some(a) = sites.arcs[j].iter().min_by(|a, b| a.2.total_cmp(&b.2)) {
                    text[a.1] = Value::from(1);
                    x[a.1] = 1.0;
                }
            }
            for &(a, share) in out[j].iter().filter(|e| e.1 > 0) {
                let Some(arc) = sites.arcs[j].iter().find(|c| c.0 == flow.open[a]) else { continue };
                x[arc.1] = share as f64 / UNITS as f64;
                text[arc.1] = if share == UNITS { Value::from(1) } else { Value::from(format!("0.{share:0DIGITS$}")) };
            }
        }
        solution = Some((text, model.objective(&x)));
    }
    for (key, value) in [
        ("rounds", json!(rounds)), ("transportation_problems", json!(s.solved)),
        ("moves_rejected_by_bound", json!(s.skipped)), ("lagrangian_bound", json!(strong + offset)),
    ] {
        stats[key] = value;
    }
    Ok(report(model, Report { method: "facility", solution, prices, tree, trace: s.trace, stats }))
}

/// Tries to prove the best plan optimal by Lagrangian branch and bound, for a part of the time.
fn lagrangian(s: &mut Search, model: &Model, mut u: Vec<f64>, clock: &Clock, stats: &mut Value) -> Option<(Value, f64)> {
    let sites = s.sites;
    let unit = decimal_scale(model.cost.iter().copied())?;
    // Costs of all sites and of the dearest shares bound every sum in the proof.
    let size: f64 = sites.fixed.iter().map(|c| c.abs()).sum::<f64>()
        + sites.arcs.iter().map(|a| a.iter().map(|e| e.2.abs()).fold(0.0, f64::max)).sum::<f64>();
    // Rounding has to stay far below the tolerance of the proof, and all sums below 2^53.
    let (most, wish) = (8e15 / (size * unit).max(1.0), 1e13 / (s.value.abs() * unit).max(1.0));
    if most < 1.0 {
        return None;
    }
    let scale = 1i64 << most.min(wish).max(1.0).log2().floor() as u32;
    let mut ratio = Vec::with_capacity(sites.rows.len());
    for &i in &sites.rows {
        let own = decimal_scale(model.rows[i].iter().map(|e| e.1))?;
        ratio.push((sites.scale / own).round() as i64);
    }
    let begun = clock.elapsed();
    let part = clock.slice(0.8);
    while s.value.is_finite() && !part.over() {
        let mut tree = proof::Tree::new(s, model, unit, scale);
        let verdict = tree.run(std::mem::take(&mut u), &part);
        stats["proof_nodes"] = json!(tree.nodes);
        stats["proof_lemmas"] = json!(tree.lemmas());
        stats["proof_seconds"] = json!(clock.elapsed() - begun);
        stats["proved"] = json!(matches!(verdict, proof::Verdict::Closed));
        match verdict {
            proof::Verdict::Closed => {
                let bound = tree.proved();
                let evidence = tree.certificate(model.rows.len(), scale, &ratio);
                return Some((evidence, model.offset + bound - 1e-14 * bound.abs()));
            }
            proof::Verdict::Better => u = tree.root(),
            proof::Verdict::Stopped => return None,
        }
    }
    None
}

fn improve(s: &mut Search, relaxed: Option<&Flow>) -> (f64, usize, Vec<f64>) {
    let sites = s.sites;
    let (n, all) = (sites.n(), sites.open.len());
    let total = s.clock;
    let demand: i64 = sites.demand.iter().sum();
    // Opens sites in the given order until the demand fits.
    let cover = |score: &[f64], must: &dyn Fn(usize) -> bool| {
        let mut order: Vec<usize> = (0..all).collect();
        order.sort_by(|&a, &b| score[a].total_cmp(&score[b]).then(a.cmp(&b)));
        let mut open = vec![false; all];
        let mut sum = 0;
        for i in order {
            if sum < demand || must(i) {
                open[i] = true;
                sum += sites.capacity[i];
            }
        }
        open
    };
    let mut usable = vec![true; all];
    let mut open = vec![true; all];
    if let Some(f) = relaxed {
        let used: Vec<f64> = (0..all).map(|i| -(f.load[i] as f64) / sites.capacity[i].max(1) as f64).collect();
        open = cover(&used, &|i| used[i] < -0.5);
    }
    s.descend(&mut open, &usable);
    if s.best.is_none() {
        s.descend(&mut vec![true; all], &usable);
    }
    // Lagrangian phase from the demand prices of the incumbent.
    let mut u: Vec<f64> = (0..n)
        .map(|j| {
            let list = s.best.as_ref().map_or(&[][..], |f| &f.open[..]);
            let near = list.iter().map(|&i| sites.unit[j * all + i]).fold(f64::INFINITY, f64::min);
            if sites.demand[j] > 0 && near.is_finite() { near } else { 0.0 }
        })
        .collect();
    let mut top = f64::NEG_INFINITY;
    let mut top_u = u.clone();
    let mut lambda = 1.0;
    let mut stale = 0;
    let phase = total.slice(0.4);
    let mut mean = vec![0.0; n];
    for step in 1..=3000 {
        if phase.over() || !s.value.is_finite() {
            break;
        }
        let (value, reduced, slack) = s.relax(&u, None);
        if value > top {
            stale = if value > top + 1e-5 * top.abs() { 0 } else { stale + 1 };
            top = value;
            top_u.clone_from(&u);
        } else {
            stale += 1;
        }
        // A site whose reduced cost exceeds the gap stays closed in every better solution.
        for i in 0..all {
            if reduced[i] > 0.0 && value + reduced[i] > s.value * (1.0 + 1e-9) {
                usable[i] = false;
            }
        }
        if top >= s.value * (1.0 - 1e-9) || lambda < 1e-3 {
            break;
        }
        if step % 10 == 0 {
            let mut open = cover(&reduced, &|i| reduced[i] < 0.0);
            if s.known.contains_key(&open) {
                // Seen before.
            } else if s.evaluate(&open).0 < s.value * 1.02 {
                s.descend(&mut open, &usable);
            }
        }
        if stale >= 20 {
            stale = 0;
            lambda *= 0.6;
            u.clone_from(&top_u);
        }
        for (m, g) in mean.iter_mut().zip(&slack) {
            *m = 0.3 * g + 0.7 * *m;
        }
        let norm: f64 = mean.iter().map(|g| g * g).sum();
        if norm < 1e-12 {
            break;
        }
        let length = lambda * (1.002 * s.value - value).max(0.0) / norm;
        for (v, g) in u.iter_mut().zip(&mean) {
            *v = (*v + length * g).max(0.0);
        }
    }
    // Iterated local search from the incumbent with a few random changes.
    let mut round = 0;
    let mut strength = 2;
    let (mut seen, mut idle) = (s.solved, 0);
    while !total.over() && top < s.value * (1.0 - 1e-9) && s.value.is_finite() {
        round += 1;
        let mut open = vec![false; all];
        if let Some(f) = &s.best {
            for &i in &f.open {
                open[i] = true;
            }
        }
        let choice: Vec<usize> = (0..all).filter(|&i| usable[i] || open[i]).collect();
        for _ in 0..strength {
            let i = choice[s.rng.below(choice.len())];
            open[i] = !open[i];
        }
        while (0..all).filter(|&i| open[i]).map(|i| sites.capacity[i]).sum::<i64>() < demand {
            open[s.rng.below(all)] = true;
        }
        let before = s.value;
        s.descend(&mut open, &usable);
        strength = if s.value < before { 2 } else { 2 + round % 5 };
        // Nothing new for a long time means that the reachable sets are used up.
        idle = if s.solved > seen { 0 } else { idle + 1 };
        seen = s.solved;
        if idle > 3000 {
            break;
        }
    }
    (top, round, top_u)
}
