//! Multidimensional knapsack, `max p'x, Wx <= b` over binaries.
//!
//! - Relaxation by a dual simplex. Its row prices are the certified bound.
//! - Genetic search of Chu, Beasley, "A genetic algorithm for the
//!   multidimensional knapsack problem", J. Heuristics 4 (1998): uniform
//!   crossover, mutation and a repair by profit per priced weight.
//! - Tabu search of Vasquez, Hao, "A hybrid approach for the 0-1
//!   multidimensional knapsack problem", IJCAI 2001: swaps inside a hyperplane
//!   `sum x = k` near the relaxation of that hyperplane, looking for the least
//!   violation among points better than the incumbent.
//! - Tree search over the same hyperplanes with reduced cost fixing, after
//!   Vimont, Boussier, Vasquez, "Reduced costs propagation in an efficient
//!   implicit enumeration", J. Comb. Optim. 15 (2008).
//! - Most of the time goes to the same tree on small cores around a slowly moving
//!   point. Items with a small reduced cost are in the core more often, the core
//!   concept of Puchinger, Raidl, Pferschy, "The multidimensional knapsack problem:
//!   structure and algorithms", INFORMS J. Computing 22 (2010).
//!
//! Simplifications: tabu tenures are random instead of reverse elimination, and
//! the tree branches on the most fractional item with a relaxation per node
//! instead of enumerating by reduced costs only.
use super::{
    all_binary, binary_values, decimal_scale,
    lp::{Lp, Status},
    report, tree, Report, Trace,
};
use crate::{
    mps::Model,
    util::{Clock, Rng},
    Context, Outcome,
};
use serde_json::json;

pub fn fits(model: &Model) -> Result<(), String> {
    all_binary(model)?;
    if model.rows.is_empty() || model.rows.len() > 300 {
        return Err("the number of rows is not between 1 and 300".into());
    }
    for (i, row) in model.rows.iter().enumerate() {
        let capacity = model.row_upper[i];
        if model.row_lower[i] != f64::NEG_INFINITY || !(capacity >= 0.0 && capacity.is_finite()) {
            return Err(format!("row {i} is not a capacity"));
        }
        if row.iter().any(|e| e.1 < 0.0) {
            return Err(format!("row {i} has a negative weight"));
        }
        if decimal_scale(row.iter().map(|e| e.1).chain([capacity])).is_none() {
            return Err(format!("row {i} has weights that are not short decimals"));
        }
    }
    if model.rows.len() * model.cost.len() > 20_000_000 {
        return Err("the matrix is too large".into());
    }
    Ok(())
}

/// Nodes of the neighbourhood search per node of the whole tree. A count instead of a time
/// keeps equal seeds on equal paths.
const SHARE: usize = 20;

struct Items {
    m: usize,
    /// Column of the model per item.
    columns: Vec<usize>,
    profit: Vec<f64>,
    /// Integral weights, one item after the other.
    weight: Vec<f64>,
    capacity: Vec<f64>,
    whole: bool,
}

impl Items {
    fn n(&self) -> usize {
        self.profit.len()
    }
    fn of(&self, j: usize) -> &[f64] {
        &self.weight[j * self.m..(j + 1) * self.m]
    }
    fn step(&self) -> f64 {
        if self.whole { 1.0 } else { 1e-6 }
    }

    /// Relaxation over `items`, with `sum x = count` if that is given.
    fn relaxation(&self, items: &[usize], capacity: &[f64], count: Option<usize>) -> Lp {
        let m = self.m;
        let mut columns = Vec::with_capacity(items.len());
        for &j in items {
            // Rows are scaled by the capacity.
            let mut c: Vec<(usize, f64)> = (0..m)
                .filter(|&i| self.of(j)[i] != 0.0)
                .map(|i| (i, self.of(j)[i] / self.capacity[i].max(1.0)))
                .collect();
            if count.is_some() {
                c.push((m, 1.0));
            }
            columns.push(c);
        }
        let mut rhs: Vec<f64> = (0..m).map(|i| capacity[i] / self.capacity[i].max(1.0)).collect();
        rhs.extend(count.map(|k| k as f64));
        let mut equal = vec![false; m];
        equal.extend(count.map(|_| true));
        Lp::new(columns, items.iter().map(|&j| -self.profit[j]).collect(), vec![1.0; items.len()], rhs, &equal)
    }
}

struct Search<'a> {
    items: &'a Items,
    context: &'a Context,
    clock: Clock,
    rng: Rng,
    best: Vec<bool>,
    value: f64,
    /// Items by falling profit per priced weight.
    order: Vec<usize>,
    trace: Trace,
    offset: f64,
    nodes: usize,
}

impl Search<'_> {
    fn offer(&mut self, x: &[bool]) -> bool {
        let value: f64 = (0..x.len()).filter(|&j| x[j]).map(|j| self.items.profit[j]).sum();
        if value > self.value + 1e-9 {
            self.best = x.to_vec();
            self.value = value;
            self.trace.add(self.context, self.offset - value);
            return true;
        }
        false
    }

    /// Drops the least useful items until all rows hold, then adds what fits.
    fn repair(&self, x: &mut [bool]) {
        let m = self.items.m;
        let mut left = self.items.capacity.clone();
        for j in (0..x.len()).filter(|&j| x[j]) {
            for (l, w) in left.iter_mut().zip(self.items.of(j)) {
                *l -= w;
            }
        }
        for &j in self.order.iter().rev() {
            if left.iter().all(|&l| l >= 0.0) {
                break;
            }
            if x[j] {
                x[j] = false;
                for (l, w) in left.iter_mut().zip(self.items.of(j)) {
                    *l += w;
                }
            }
        }
        for &j in &self.order {
            if !x[j] && (0..m).all(|i| self.items.of(j)[i] <= left[i]) {
                x[j] = true;
                for (l, w) in left.iter_mut().zip(self.items.of(j)) {
                    *l -= w;
                }
            }
        }
    }

    fn genetic(&mut self, clock: &Clock, most: usize) {
        const POPULATION: usize = 100;
        let n = self.items.n();
        let value = |x: &[bool]| (0..n).filter(|&j| x[j]).map(|j| self.items.profit[j]).sum::<f64>();
        let mut people: Vec<(f64, Vec<bool>)> = Vec::new();
        for t in 0..4 * POPULATION {
            if people.len() == POPULATION || clock.over() {
                break;
            }
            let mut x: Vec<bool> = (0..n).map(|_| self.rng.below(2) == 0).collect();
            if t == 0 {
                x = self.best.clone();
            }
            self.repair(&mut x);
            if !people.iter().any(|p| p.1 == x) {
                people.push((value(&x), x));
            }
        }
        if people.len() < 4 {
            return;
        }
        let size = people.len();
        for step in 0..most {
            if step % 16 == 0 && clock.over() {
                break;
            }
            let mut parent = || {
                let (a, b) = (self.rng.below(size), self.rng.below(size));
                if people[a].0 >= people[b].0 { a } else { b }
            };
            let (a, b) = (parent(), parent());
            let mut bits = 0;
            let mut child: Vec<bool> = (0..n)
                .map(|j| {
                    if j % 64 == 0 {
                        bits = self.rng.next_u64();
                    }
                    let from = if bits >> (j % 64) & 1 == 0 { a } else { b };
                    people[from].1[j]
                })
                .collect();
            for _ in 0..2 {
                let j = self.rng.below(n);
                child[j] = !child[j];
            }
            self.repair(&mut child);
            let v = value(&child);
            if people.iter().any(|p| p.0 == v && p.1 == child) {
                continue;
            }
            let worst = (0..size).min_by(|&a, &b| people[a].0.total_cmp(&people[b].0)).unwrap_or(0);
            people[worst] = (v, child);
        }
        for (_, x) in people {
            self.offer(&x);
        }
    }

    /// Swaps at a fixed number of items, from the rounded relaxation `start`.
    fn tabu(&mut self, start: &[f64], count: usize, steps: usize, clock: &Clock) -> bool {
        let (items, m, n) = (self.items, self.items.m, self.items.n());
        let mut order: Vec<usize> = (0..n).collect();
        let noise: Vec<f64> = (0..n).map(|_| 0.3 * self.rng.unit()).collect();
        order.sort_by(|&a, &b| (start[b] + noise[b]).total_cmp(&(start[a] + noise[a])).then(a.cmp(&b)));
        let mut x = vec![false; n];
        let mut left = items.capacity.clone();
        let mut value = 0.0;
        for &j in &order[..count] {
            x[j] = true;
            value += items.profit[j];
            for (l, w) in left.iter_mut().zip(items.of(j)) {
                *l -= w;
            }
        }
        // Points far from the relaxation stay out.
        let far = (2.0 * m as f64).max(20.0);
        let away = |j: usize, x: bool| if x { 1.0 - start[j] } else { start[j] };
        let mut distance: f64 = (0..n).map(|j| away(j, x[j])).sum();
        let scale: Vec<f64> = items.capacity.iter().map(|b| 1.0 / b.max(1.0)).collect();
        let mut until = vec![0usize; n];
        let mut found = false;
        let mut base = vec![0.0; m];
        for step in 1..=steps {
            if clock.over() {
                break;
            }
            let mut pick: Option<(f64, f64, usize, usize)> = None;
            let mut fallback: Option<(f64, usize, usize)> = None;
            for a in (0..n).filter(|&j| x[j] && until[j] < step) {
                for i in 0..m {
                    base[i] = left[i] + items.of(a)[i];
                }
                let goal = self.value + items.step() - value + items.profit[a] - 1e-9;
                let room = far - distance + away(a, true) - away(a, false);
                for b in (0..n).filter(|&j| !x[j] && until[j] < step) {
                    if away(b, true) - away(b, false) > room {
                        continue;
                    }
                    let gain = items.profit[b] - items.profit[a];
                    if items.profit[b] < goal {
                        if pick.is_none() && fallback.is_none_or(|f| gain > f.0) {
                            fallback = Some((gain, a, b));
                        }
                        continue;
                    }
                    let limit = pick.map_or(f64::INFINITY, |p| p.0);
                    let mut over = 0.0;
                    for ((w, s), k) in items.of(b).iter().zip(&base).zip(&scale) {
                        over += (w - s).max(0.0) * k;
                    }
                    if over < limit || (over == limit && pick.is_some_and(|p| gain > p.1)) {
                        pick = Some((over, gain, a, b));
                    }
                }
            }
            let Some((a, b)) = pick.map(|p| (p.2, p.3)).or(fallback.map(|f| (f.1, f.2))) else { continue };
            (x[a], x[b]) = (false, true);
            value += items.profit[b] - items.profit[a];
            distance += away(a, false) - away(a, true) + away(b, true) - away(b, false);
            for i in 0..m {
                left[i] += items.of(a)[i] - items.of(b)[i];
            }
            until[a] = step + 7 + self.rng.below(10);
            until[b] = step + 3 + self.rng.below(5);
            if left.iter().all(|&l| l >= 0.0) {
                let mut full = x.clone();
                self.repair(&mut full);
                found |= self.offer(&full);
            }
        }
        found
    }

    /// Depth-first search on one hyperplane. True if it is closed.
    fn tree(&mut self, plane: &Plane, limit: usize) -> bool {
        let items = self.items;
        // Columns whose reduced cost exceeds the gap keep their value.
        let gap = plane.bound - (self.value + items.step()) + 1e-6;
        if gap < 0.0 {
            return true;
        }
        let mut capacity = items.capacity.clone();
        let mut count = plane.count;
        let mut base = vec![false; items.n()];
        let mut core = Vec::new();
        for j in 0..items.n() {
            if plane.reduced[j].abs() <= gap {
                core.push(j);
            } else if plane.x[j] > 0.5 {
                base[j] = true;
                if count == 0 {
                    return true;
                }
                count -= 1;
                for (c, w) in capacity.iter_mut().zip(items.of(j)) {
                    *c -= w;
                }
            }
        }
        if capacity.iter().any(|&c| c < 0.0) || count > core.len() {
            return true;
        }
        let root = items.relaxation(&core, &capacity, Some(count));
        let mut goal = self.value;
        let mut found = self.best.clone();
        self.enumerate(root, &core, &base, &mut goal, &mut found, limit)
    }

    /// Tree search over `core` on top of `base` for profits above `goal`. A better point raises
    /// `goal` and lands in `found`. True if nothing is left.
    fn enumerate(&mut self, root: Lp, core: &[usize], base: &[bool], goal: &mut f64, found: &mut Vec<bool>, limit: usize) -> bool {
        let items = self.items;
        let paid: f64 = (0..items.n()).filter(|&j| base[j]).map(|j| items.profit[j]).sum();
        let clock = self.clock;
        let cutoff = |goal: f64| paid - (goal + items.step()) + 1e-6;
        let mut nodes = 0;
        let closed = tree::search(root, cutoff(*goal), limit, &clock, &mut nodes, |x| {
            let mut full = base.to_vec();
            for (k, &j) in core.iter().enumerate() {
                full[j] = x[k] > 1.0 - 1e-6;
            }
            self.repair(&mut full);
            self.offer(&full);
            let value: f64 = (0..full.len()).filter(|&j| full[j]).map(|j| items.profit[j]).sum();
            if value > *goal + 1e-9 && *found != full {
                (*goal, *found) = (value, full);
            }
            cutoff(*goal)
        });
        self.nodes += nodes;
        closed
    }
}

/// Large neighbourhood search: a few items are free, the others keep their value, and the tree
/// solves what is left. Items with a small reduced cost are free more often.
struct Neighbourhood {
    x: Vec<bool>,
    value: f64,
    size: f64,
    failures: usize,
}

impl Search<'_> {
    fn neighbourhood(&mut self, h: &mut Neighbourhood, reduced: &[f64], scale: f64) {
        let items = self.items;
        let n = items.n();
        let mut keys: Vec<(f64, usize)> = (0..n)
            .map(|j| (-(1.0 - self.rng.unit()).ln() * (reduced[j].abs() / scale).min(30.0).exp(), j))
            .collect();
        keys.sort_unstable_by(|a, b| a.0.total_cmp(&b.0).then(a.1.cmp(&b.1)));
        let core: Vec<usize> = keys.iter().take(h.size as usize).map(|k| k.1).collect();
        let mut base = h.x.clone();
        for &j in &core {
            base[j] = false;
        }
        let mut capacity = items.capacity.clone();
        for j in (0..n).filter(|&j| base[j]) {
            for (c, w) in capacity.iter_mut().zip(items.of(j)) {
                *c -= w;
            }
        }
        let root = items.relaxation(&core, &capacity, None);
        // A slightly worse point is accepted, the point itself is not.
        let mut goal = h.value + (0.1 * scale * self.rng.unit().max(1e-9).ln()).floor();
        let start = goal;
        let mut found = h.x.clone();
        let best = self.value;
        let closed = self.enumerate(root, &core, &base, &mut goal, &mut found, 150);
        if goal > start {
            (h.x, h.value) = (found, goal);
        }
        if closed {
            h.size = (h.size * 1.02).min(n as f64);
        } else {
            h.size = (h.size * 0.95).max(10.0);
        }
        h.failures = if self.value > best + 1e-9 { 0 } else { h.failures + 1 };
    }
}

/// Relaxation of `sum x = count`.
struct Plane {
    count: usize,
    bound: f64,
    x: Vec<f64>,
    reduced: Vec<f64>,
    closed: bool,
}

pub fn run(model: &Model, context: &Context) -> Result<Outcome, String> {
    let m = model.rows.len();
    let mut dense = vec![0.0; model.cost.len() * m];
    let mut capacity = Vec::with_capacity(m);
    for (i, row) in model.rows.iter().enumerate() {
        let scale = decimal_scale(row.iter().map(|e| e.1).chain([model.row_upper[i]])).ok_or("weights are not short decimals")?;
        for &(j, a) in row {
            dense[j * m + i] += (a * scale).round();
        }
        capacity.push((model.row_upper[i] * scale).round());
    }
    // Items without profit or too heavy stay out.
    let columns: Vec<usize> = (0..model.cost.len())
        .filter(|&j| model.cost[j] < 0.0 && (0..m).all(|i| dense[j * m + i] <= capacity[i]))
        .collect();
    let items = Items {
        m,
        profit: columns.iter().map(|&j| -model.cost[j]).collect(),
        weight: columns.iter().flat_map(|&j| dense[j * m..(j + 1) * m].iter().copied()).collect(),
        whole: columns.iter().all(|&j| model.cost[j].fract() == 0.0),
        columns,
        capacity,
    };
    let n = items.n();
    let clock = context.clock.slice(1.0 - 0.02 / context.clock.left().max(0.04));
    let all: Vec<usize> = (0..n).collect();
    let mut lp = items.relaxation(&all, &items.capacity, None);
    let status = lp.solve(f64::INFINITY, 50_000, &clock);
    // Prices of the unscaled rows of the model. Any prices give a valid bound.
    let scaled = lp.prices();
    let prices: Vec<f64> = (0..m)
        .map(|i| {
            let scale = items.capacity[i].max(1.0) * if model.row_upper[i] > 0.0 { model.row_upper[i] / items.capacity[i] } else { 1.0 };
            (scaled[i] / scale).min(0.0)
        })
        .collect();
    let mut order = all.clone();
    let use_of = |j: usize| {
        let priced: f64 = (0..m).map(|i| -scaled[i].min(0.0) * items.of(j)[i] / items.capacity[i].max(1.0)).sum();
        items.profit[j] / priced.max(1e-12)
    };
    let worth: Vec<f64> = all.iter().map(|&j| use_of(j)).collect();
    order.sort_by(|&a, &b| worth[b].total_cmp(&worth[a]).then(a.cmp(&b)));
    let mut s = Search {
        items: &items,
        context,
        clock,
        rng: Rng::new(context.seed),
        best: vec![false; n],
        value: 0.0,
        order,
        trace: Trace::default(),
        offset: model.offset,
        nodes: 0,
    };
    s.trace.add(context, model.offset);
    let mut x = vec![false; n];
    s.repair(&mut x);
    s.offer(&x);
    let mut proved = n == 0;
    let mut planes = 0;
    if n > 0 && status == Status::Optimal {
        let mut x: Vec<bool> = lp.x().iter().map(|&v| v > 1.0 - 1e-6).collect();
        s.repair(&mut x);
        s.offer(&x);
        let reduced: Vec<f64> = (0..n).map(|j| lp.reduced(j)).collect();
        (proved, planes) = improve(&mut s, &lp.x(), &reduced);
    }
    let mut x = vec![false; model.cost.len()];
    for (k, &j) in items.columns.iter().enumerate() {
        x[j] = s.best[k];
    }
    let stats = json!({"rows": m, "items": n, "hyperplanes": planes, "tree_nodes": s.nodes, "proved": proved});
    let solution = Some((binary_values(&x), model.offset - s.value));
    Ok(report(model, Report { method: "mkp", solution, prices, trace: s.trace, stats }))
}

fn improve(s: &mut Search, relaxed: &[f64], reduced: &[f64]) -> (bool, usize) {
    let n = s.items.n();
    let total = s.clock;
    s.genetic(&total.slice(0.2), 5000);
    // Hyperplanes around the relaxation, both ways until the bound is no better than the incumbent.
    let middle = relaxed.iter().sum::<f64>();
    let all: Vec<usize> = (0..n).collect();
    let mut planes: Vec<Plane> = Vec::new();
    for up in [false, true] {
        let mut k = middle.floor() as i64 + i64::from(up);
        while (0..=n as i64).contains(&k) && !total.over() {
            let mut lp = s.items.relaxation(&all, &s.items.capacity, Some(k as usize));
            match lp.solve(-(s.value + s.items.step()) + 1e-6, 50_000, &total) {
                Status::Optimal => {}
                Status::Stopped => return (false, planes.len()),
                // The bound is concave in the count, so planes further out are no better.
                Status::Cut | Status::Infeasible => break,
            }
            let reduced = (0..n).map(|j| lp.reduced(j)).collect();
            planes.push(Plane { count: k as usize, bound: -lp.value, x: lp.x(), reduced, closed: false });
            k += if up { 1 } else { -1 };
        }
    }
    if total.over() || planes.is_empty() {
        return (!total.over(), planes.len());
    }
    planes.sort_by(|a, b| b.bound.total_cmp(&a.bound));
    let gap = (planes[0].bound - s.value).max(1.0);
    let mut h = Neighbourhood { x: s.best.clone(), value: s.value, size: 30.0, failures: 0 };
    let mut limit = 200;
    while !total.over() {
        let begun = s.nodes;
        let mut open = false;
        for p in &mut planes {
            if !p.closed && p.bound >= s.value + s.items.step() - 1e-6 {
                s.tabu(&p.x, p.count, limit / 4, &total);
                p.closed = s.tree(p, limit);
                open |= !p.closed;
            }
        }
        if !open {
            return (!total.over(), planes.len());
        }
        limit = limit * 3 / 2;
        // The neighbourhoods get most of the time, unless the tree is about to finish.
        let end = s.nodes + SHARE * (s.nodes - begun);
        while s.nodes < end && !total.over() {
            // Small scales keep to the undecided items, large ones reach the others too.
            let scale = gap * 0.003 * 200f64.powf(s.rng.unit());
            s.neighbourhood(&mut h, reduced, scale);
            if h.failures > 100 {
                let mut x = s.best.clone();
                if s.rng.below(2) == 0 {
                    x = (0..n).map(|j| relaxed[j] + 0.5 * (s.rng.unit() - 0.5) > 0.5).collect();
                    s.repair(&mut x);
                }
                h.value = (0..n).filter(|&j| x[j]).map(|j| s.items.profit[j]).sum();
                (h.x, h.failures) = (x, 0);
            }
        }
    }
    (false, planes.len())
}
