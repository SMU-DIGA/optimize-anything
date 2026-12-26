//! Multidimensional knapsack, `max p'x, Wx <= b` over binaries.
//!
//! - Relaxation by a dual simplex. Its row prices are the first certified bound.
//! - Proof of optimality by a depth-first tree with exact prices (`proof`), if its estimated size fits the time.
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
//!   structure and algorithms", INFORMS J. Computing 22 (2010). Half of these cores keep
//!   the number of items, and half free the items on which a member of a pool differs.
//! - A short tabu search across the capacities feeds that pool with varied points.
//!
//! - A second tree in `mkp/proof.rs` writes a certificate that the checker replays. A sample of random
//!   paths tells its size before. If it fits the time, it gets most of it. If not, the last part of the
//!   time goes to the proof of a higher target, which still improves the bound of the relaxation.
//!
//! Simplifications: tabu tenures are random instead of reverse elimination, and
//! the tree branches on the most fractional item with a relaxation per node
//! instead of enumerating by reduced costs only. That relaxation is a condensed
//! tableau which loses a column with every fixed item, so nodes are cheap.
mod proof;

use super::{
    all_binary, binary_values, certify, decimal_scale,
    lp::{Lp, Status},
    report, Report, Trace,
};
use crate::{
    mps::Model,
    util::{Clock, Rng},
    Context, Outcome,
};
use serde_json::{json, Value};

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
const SHARE: usize = 30;
/// Percent of the rounds that go to the evolutionary search instead of the neighbourhoods.
const EVOLVE: usize = 10;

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

    /// Greedy selection by profit per share of the capacities, or the best single item if that earns more. It earns at least
    /// `1 / 2 r` of the best selection for `r` rows with capacity, which is the second result (`KnapsackGreedy.lean`).
    fn safe(&self) -> (Vec<bool>, usize) {
        let rows: Vec<usize> = (0..self.m).filter(|&i| self.capacity[i] > 0.0).collect();
        let worth: Vec<f64> = (0..self.n())
            .map(|j| self.profit[j] / rows.iter().map(|&i| self.of(j)[i] / self.capacity[i]).sum::<f64>())
            .collect();
        let mut order: Vec<usize> = (0..self.n()).collect();
        order.sort_by(|&a, &b| worth[b].total_cmp(&worth[a]).then(a.cmp(&b)));
        let (mut x, mut left, mut sum) = (vec![false; self.n()], self.capacity.clone(), 0.0);
        for j in order {
            if self.of(j).iter().zip(&left).all(|(w, l)| w <= l) {
                left.iter_mut().zip(self.of(j)).for_each(|(l, w)| *l -= w);
                x[j] = true;
                sum += self.profit[j];
            }
        }
        if let Some(j) = (0..self.n()).max_by(|&a, &b| self.profit[a].total_cmp(&self.profit[b])).filter(|&j| self.profit[j] > sum) {
            x.fill(false);
            x[j] = true;
        }
        (x, rows.len())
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
        let root = Tableau::new(items, &core, &capacity, Some(count));
        let mut goal = self.value;
        let mut found = self.best.clone();
        self.enumerate(root, &core, &base, &mut goal, &mut found, limit)
    }

    /// Tree search over `core` on top of `base` for profits above `goal`. A better point raises
    /// `goal` and lands in `found`. True if nothing is left.
    fn enumerate(&mut self, root: Tableau, core: &[usize], base: &[bool], goal: &mut f64, found: &mut Vec<bool>, limit: usize) -> bool {
        let (items, m, n) = (self.items, self.items.m, self.items.n());
        let mut paid = 0.0;
        let mut free = items.capacity.clone();
        for j in (0..n).filter(|&j| base[j]) {
            paid += items.profit[j];
            for (l, w) in free.iter_mut().zip(items.of(j)) {
                *l -= w;
            }
        }
        // Items that may fill a point up, by falling worth.
        let fill: Vec<usize> = self.order.iter().copied().filter(|&j| !base[j]).collect();
        let clock = self.clock;
        let cutoff = |goal: f64| paid - (goal + items.step()) + 1e-6;
        let tightest = |left: &[f64]| {
            let share = |i: usize| left[i] / items.capacity[i].max(1.0);
            (0..m).min_by(|&a, &b| share(a).total_cmp(&share(b))).unwrap_or(0)
        };
        let mut left = vec![0.0; m];
        let mut inside = vec![false; n];
        let mut taken: Vec<usize> = Vec::new();
        let mut scratch = Scratch::default();
        let mut spare: Vec<Tableau> = Vec::new();
        // Children that are closed already stay as None, so the node count keeps its meaning.
        let mut stack = vec![Some(root)];
        let mut nodes = 0;
        while let Some(node) = stack.pop() {
            nodes += 1;
            if nodes > limit || (nodes % 16 == 0 && clock.over()) {
                self.nodes += nodes;
                return false;
            }
            let Some(mut lp) = node else { continue };
            match lp.solve(cutoff(*goal), &mut scratch, &clock) {
                Status::Infeasible | Status::Cut => {
                    spare.push(lp);
                    continue;
                }
                Status::Stopped => {
                    self.nodes += nodes;
                    return false;
                }
                Status::Optimal => {}
            }
            // The relaxed point is rounded down and filled up.
            lp.finish();
            left.copy_from_slice(&free);
            taken.clear();
            let mut value = paid;
            for (&j, &v) in core.iter().zip(&lp.x) {
                if v > 1.0 - 1e-6 {
                    taken.push(j);
                    inside[j] = true;
                    value += items.profit[j];
                    for (l, w) in left.iter_mut().zip(items.of(j)) {
                        *l -= w;
                    }
                }
            }
            let feasible = left.iter().all(|&l| l >= 0.0);
            if feasible {
                let mut tight = tightest(&left);
                for &j in &fill {
                    let w = items.of(j);
                    if w[tight] <= left[tight] && !inside[j] && w.iter().zip(&left).all(|(w, l)| w <= l) {
                        taken.push(j);
                        inside[j] = true;
                        value += items.profit[j];
                        for (l, w) in left.iter_mut().zip(w) {
                            *l -= w;
                        }
                        tight = tightest(&left);
                    }
                }
            }
            for &j in &taken {
                inside[j] = false;
            }
            if !feasible || value > *goal + 1e-9 || value > self.value + 1e-9 {
                let mut full = base.to_vec();
                for &j in &taken {
                    full[j] = true;
                }
                if !feasible {
                    self.repair(&mut full);
                    value = (0..n).filter(|&j| full[j]).map(|j| items.profit[j]).sum();
                }
                self.offer(&full);
                if value > *goal + 1e-9 && *found != full {
                    (*goal, *found) = (value, full);
                }
            }
            let gap = cutoff(*goal) - lp.value;
            let branch = if gap > 0.0 { lp.fractional() } else { None };
            let Some((k, near)) = branch else {
                spare.push(lp);
                continue;
            };
            // Moving these columns costs more than the gap in the whole subtree.
            lp.reduce(gap);
            // One row of this tableau often closes a child, which then needs no copy.
            let bar = cutoff(*goal);
            if lp.dead(k, 1.0 - near, bar, &mut scratch) {
                lp.fix(k, near);
                stack.push(None);
                stack.push(Some(lp));
                continue;
            }
            if lp.dead(k, near, bar, &mut scratch) {
                lp.fix(k, 1.0 - near);
                stack.push(Some(lp));
                stack.push(None);
                continue;
            }
            let mut other = match spare.pop() {
                Some(mut t) => {
                    t.copy(&lp);
                    t
                }
                None => lp.clone(),
            };
            other.fix(k, 1.0 - near);
            lp.fix(k, near);
            stack.push(Some(other));
            stack.push(Some(lp));
        }
        self.nodes += nodes;
        true
    }
}

#[derive(Default)]
struct Scratch {
    ratios: Vec<(f64, usize)>,
    row: Vec<f64>,
}

/// Sum of squares in lanes, which the compiler can vectorize.
#[inline(always)]
fn square(a: &[f64]) -> f64 {
    let mut sum = [0.0; 8];
    let parts = a.chunks_exact(8);
    let rest: f64 = parts.remainder().iter().map(|v| v * v).sum();
    for part in parts {
        for l in 0..8 {
            sum[l] += part[l] * part[l];
        }
    }
    rest + sum.iter().sum::<f64>()
}

/// Bounded dual simplex on the condensed tableau `basic + a * nonbasic = const` of a small
/// core, minimizing the negative profit. Only nonbasic columns that can still move are stored,
/// so the row for the ratio test is at hand and every fixed item makes the later pivots cheaper.
#[derive(Clone)]
struct Tableau {
    m: usize,
    /// Columns in use, of `stride` per row.
    n: usize,
    stride: usize,
    /// Structural variables. The slacks follow.
    size: usize,
    a: Vec<f64>,
    basic: Vec<f64>,
    basis: Vec<usize>,
    column: Vec<usize>,
    reduced: Vec<f64>,
    /// Values of the variables, those of basic ones after `finish`.
    x: Vec<f64>,
    lower: Vec<f64>,
    upper: Vec<f64>,
    value: f64,
}

impl Tableau {
    fn new(items: &Items, core: &[usize], capacity: &[f64], count: Option<usize>) -> Self {
        let size = core.len();
        let m = items.m + usize::from(count.is_some());
        let mut a = vec![1.0; m * size];
        let mut basic = Vec::with_capacity(m);
        for i in 0..items.m {
            // Rows are scaled by the capacity.
            let scale = 1.0 / items.capacity[i].max(1.0);
            let mut left = capacity[i];
            for (v, &j) in a[i * size..(i + 1) * size].iter_mut().zip(core) {
                *v = items.of(j)[i] * scale;
                left -= items.of(j)[i];
            }
            basic.push(left * scale);
        }
        let mut upper = vec![1.0; size];
        upper.resize(size + m, f64::INFINITY);
        if let Some(k) = count {
            basic.push(k as f64 - size as f64);
            upper[size + m - 1] = 0.0;
        }
        // Every item has a profit, so all of them start at one.
        let reduced: Vec<f64> = core.iter().map(|&j| -items.profit[j]).collect();
        let mut x = vec![1.0; size];
        x.resize(size + m, 0.0);
        Self {
            m,
            n: size,
            stride: size,
            size,
            a,
            basic,
            basis: (size..size + m).collect(),
            column: (0..size).collect(),
            value: reduced.iter().sum(),
            reduced,
            x,
            lower: vec![0.0; size + m],
            upper,
        }
    }

    /// Becomes a copy of `from`, a tableau of the same tree, without new memory.
    fn copy(&mut self, from: &Self) {
        self.n = from.n;
        self.value = from.value;
        for r in 0..self.m {
            let at = r * self.stride;
            self.a[at..at + from.n].copy_from_slice(&from.a[at..at + from.n]);
        }
        self.basic.copy_from_slice(&from.basic);
        self.basis.copy_from_slice(&from.basis);
        self.column.clone_from(&from.column);
        self.reduced.clone_from(&from.reduced);
        self.x.copy_from_slice(&from.x);
        self.lower.copy_from_slice(&from.lower);
        self.upper.copy_from_slice(&from.upper);
    }

    /// Takes a nonbasic column out. Its variable keeps its value.
    fn remove(&mut self, c: usize) {
        self.n -= 1;
        for r in 0..self.m {
            self.a[r * self.stride + c] = self.a[r * self.stride + self.n];
        }
        self.column.swap_remove(c);
        self.reduced.swap_remove(c);
    }

    /// Fixes a basic variable.
    fn fix(&mut self, j: usize, v: f64) {
        (self.lower[j], self.upper[j]) = (v, v);
    }

    /// Fixes the items whose reduced cost exceeds the gap.
    fn reduce(&mut self, gap: f64) {
        for c in (0..self.n).rev() {
            if self.column[c] < self.size && self.reduced[c].abs() > gap {
                self.remove(c);
            }
        }
    }

    fn finish(&mut self) {
        for (&j, &v) in self.basis.iter().zip(&self.basic) {
            self.x[j] = v;
        }
    }

    /// Most fractional item and its nearest value.
    fn fractional(&self) -> Option<(usize, f64)> {
        let mut pick: Option<(f64, usize, f64)> = None;
        for (&j, &v) in self.basis.iter().zip(&self.basic) {
            let away = (v - 0.5).abs();
            if j < self.size && away < 0.5 - 1e-6 && pick.is_none_or(|p| away < p.0) {
                pick = Some((away, j, v.round()));
            }
        }
        pick.map(|p| (p.1, p.2))
    }

    /// Ratio test for the basic variable of row `r` on its way to `bound`: the number of columns
    /// that flip, which come first in the ratios, the place of the entering one and the value
    /// after the step. None if the row cannot reach the bound.
    fn ratio(&self, r: usize, bound: f64, scratch: &mut Scratch) -> Option<(usize, usize, f64)> {
        const SELECT: usize = 8;
        let Scratch { ratios, row } = scratch;
        let sign = if self.basic[r] > bound { 1.0 } else { -1.0 };
        row.clear();
        row.extend_from_slice(&self.a[r * self.stride..r * self.stride + self.n]);
        ratios.clear();
        for (c, &v) in row.iter().enumerate() {
            let a = sign * v;
            let high = self.x[self.column[c]] > 0.5;
            if (!high && a > 1e-8) || (high && a < -1e-8) {
                ratios.push(((self.reduced[c] / a).max(0.0), c));
            }
        }
        let by = |p: &(f64, usize), q: &(f64, usize)| p.0.total_cmp(&q.0).then(p.1.cmp(&q.1));
        // Bounds flip as long as the row stays violated. Few do, so a full sort is rarely needed.
        let (mut ahead, mut moved) = (self.value, self.basic[r]);
        let mut slope = (moved - bound).abs();
        let mut k = 0;
        loop {
            if k < SELECT {
                let least = (k..ratios.len()).min_by(|&p, &q| by(&ratios[p], &ratios[q]))?;
                ratios.swap(k, least);
            } else if k == SELECT {
                ratios[k..].sort_unstable_by(by);
            }
            let c = ratios.get(k)?.1;
            slope -= if self.column[c] < self.size { row[c].abs() } else { f64::INFINITY };
            if slope <= 1e-7 {
                break;
            }
            let delta = 1.0 - 2.0 * self.x[self.column[c]];
            ahead += self.reduced[c] * delta;
            moved -= row[c] * delta;
            k += 1;
        }
        // Among nearly equal ratios the largest pivot is the safest.
        let mut pick = k;
        for q in k + 1..ratios.len() {
            if ratios[q].0 <= ratios[k].0 + 1e-12 && row[ratios[q].1].abs() > row[ratios[pick].1].abs() {
                pick = q;
            }
        }
        let q = ratios[pick].1;
        Some((k, pick, ahead + self.reduced[q] * (moved - bound) / row[q]))
    }

    /// True if one dual step shows that fixing the basic variable `j` at `v` leaves nothing.
    fn dead(&self, j: usize, v: f64, cutoff: f64, scratch: &mut Scratch) -> bool {
        let Some(r) = self.basis.iter().position(|&b| b == j) else { return false };
        self.ratio(r, v, scratch).is_none_or(|t| t.2 >= cutoff)
    }

    fn solve(&mut self, cutoff: f64, scratch: &mut Scratch, clock: &Clock) -> Status {
        let (m, stride) = (self.m, self.stride);
        for step in 0..5000 {
            if self.value >= cutoff {
                return Status::Cut;
            }
            if step % 64 == 63 && clock.over() {
                return Status::Stopped;
            }
            let n = self.n;
            let mut leave = None;
            let mut best = 0.0;
            for r in 0..m {
                let (j, v) = (self.basis[r], self.basic[r]);
                let away = (self.lower[j] - v).max(v - self.upper[j]);
                // The norm is at least one, so small violations need no norm.
                if away > 1e-7 && away * away > best {
                    let norm = 1.0 + square(&self.a[r * stride..r * stride + n]);
                    if away * away > best * norm {
                        (best, leave) = (away * away / norm, Some(r));
                    }
                }
            }
            let Some(r) = leave else { return Status::Optimal };
            let out = self.basis[r];
            let above = self.basic[r] > self.upper[out];
            let bound = if above { self.upper[out] } else { self.lower[out] };
            let Some((k, pick, ahead)) = self.ratio(r, bound, scratch) else { return Status::Infeasible };
            // A node that this step cuts saves the pivot.
            if ahead >= cutoff {
                return Status::Cut;
            }
            let Scratch { ratios, row } = &mut *scratch;
            let q = ratios[pick].1;
            for &(_, c) in &ratios[..k] {
                let j = self.column[c];
                let delta = 1.0 - 2.0 * self.x[j];
                self.x[j] += delta;
                self.value += self.reduced[c] * delta;
                for p in 0..m {
                    self.basic[p] -= self.a[p * stride + c] * delta;
                }
            }
            let into = self.column[q];
            let pivot = row[q];
            let theta = (self.basic[r] - bound) / pivot;
            self.value += self.reduced[q] * theta;
            for v in row.iter_mut() {
                *v /= pivot;
            }
            row[q] = 1.0 / pivot;
            for p in 0..m {
                let line = &mut self.a[p * stride..p * stride + n];
                if p == r {
                    line.copy_from_slice(row);
                    continue;
                }
                let f = line[q];
                if f != 0.0 {
                    self.basic[p] -= f * theta;
                    line[q] = 0.0;
                    for (v, w) in line.iter_mut().zip(row.iter()) {
                        *v -= f * w;
                    }
                }
            }
            let f = self.reduced[q];
            self.reduced[q] = 0.0;
            for (v, w) in self.reduced.iter_mut().zip(row.iter()) {
                *v -= f * w;
            }
            self.basic[r] = self.x[into] + theta;
            self.basis[r] = into;
            self.column[q] = out;
            self.x[out] = bound;
            if self.lower[out] == self.upper[out] {
                self.remove(q);
            }
        }
        Status::Stopped
    }
}

/// Large neighbourhood search: a few items are free, the others keep their value, and the tree
/// solves what is left. Items with a small reduced cost are free more often.
struct Neighbourhood {
    x: Vec<bool>,
    value: f64,
    /// Free items, without and with a fixed number of items.
    size: [f64; 2],
    failures: usize,
}

impl Search<'_> {
    /// With a `mate`, the items on which it differs from the point are free first, so the tree
    /// finds the best mixture of both.
    fn neighbourhood(&mut self, h: &mut Neighbourhood, mate: Option<&[bool]>, reduced: &[f64], scale: f64) {
        let items = self.items;
        let n = items.n();
        let mut core = self.core(reduced, scale, n);
        if let Some(mate) = mate {
            // A stable sort keeps the random order within both parts.
            core.sort_by_key(|&j| mate[j] == h.x[j]);
        }
        // Half of the neighbourhoods keep the number of items. Their relaxation is tighter, so
        // they have a size of their own.
        let kept = self.rng.below(2);
        core.truncate(h.size[kept] as usize);
        let count = (kept == 1).then(|| core.iter().filter(|&&j| h.x[j]).count());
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
        let root = Tableau::new(items, &core, &capacity, count);
        // A slightly worse point is accepted, the point itself is not.
        let mut goal = h.value + (0.1 * scale * self.rng.unit().max(1e-9).ln()).floor();
        let start = goal;
        let mut found = h.x.clone();
        let best = self.value;
        let closed = self.enumerate(root, &core, &base, &mut goal, &mut found, 800);
        if goal > start {
            (h.x, h.value) = (found, goal);
        }
        let size = &mut h.size[kept];
        *size = if closed { (*size * 1.02).min(n as f64) } else { (*size * 0.95).max(10.0) };
        h.failures = if self.value > best + 1e-9 { 0 } else { h.failures + 1 };
    }
}

/// Lanes of the violation kernel.
const LANES: usize = 4;

/// Weighted violation after an item with weights `w` goes into the free capacities `room`.
#[inline(always)]
fn violation(w: &[f32], room: &[f32], price: &[f32]) -> f32 {
    let mut sum = [0.0f32; LANES];
    for ((w, r), p) in w.chunks_exact(LANES).zip(room.chunks_exact(LANES)).zip(price.chunks_exact(LANES)) {
        for l in 0..LANES {
            let d = w[l] - r[l];
            sum[l] += (if d > 0.0 { d } else { 0.0 }) * p[l];
        }
    }
    sum.iter().sum()
}

/// Evolutionary search over good points. A child of two members keeps what they agree on and is
/// improved by a tabu search that may cross the capacities at a price.
struct Pool {
    members: Vec<(f64, Vec<bool>)>,
    /// Rounds since the last new member.
    idle: usize,
    /// Weights over the capacity, padded to full lanes. The last entry is the empty item.
    weight: Vec<f32>,
    /// Price of a violation per row, padded.
    price: Vec<f32>,
    width: usize,
}

impl Pool {
    const SIZE: usize = 12;

    fn new(items: &Items, prices: &[f64]) -> Self {
        let (m, n) = (items.m, items.n());
        let width = m.div_ceil(LANES) * LANES;
        let mut weight = vec![0.0f32; (n + 1) * width];
        for j in 0..n {
            for i in 0..m {
                weight[j * width + i] = (items.of(j)[i] / items.capacity[i].max(1.0)) as f32;
            }
        }
        // Rows without a price in the relaxation still need one here.
        let mean = prices.iter().take(m).map(|p| p.abs()).sum::<f64>() / m as f64;
        let mut price = vec![0.0f32; width];
        for i in 0..m {
            price[i] = (prices[i].abs() + mean).max(1e-6) as f32;
        }
        Self { members: Vec::new(), idle: 0, weight, price, width }
    }

    /// Takes a new point in place of the worst member, unless it is worse or known.
    fn join(&mut self, value: f64, x: Vec<bool>) {
        if self.members.iter().any(|p| p.0 == value && p.1 == x) {
            return;
        }
        if self.members.len() < Self::SIZE {
            self.members.push((value, x));
            self.idle = 0;
        } else if let Some(worst) = self.members.iter_mut().min_by(|a, b| a.0.total_cmp(&b.0)) {
            if value > worst.0 {
                *worst = (value, x);
                self.idle = 0;
            }
        }
    }
}

impl Search<'_> {
    /// One child, one tabu search, one replacement.
    fn evolve(&mut self, pool: &mut Pool, relaxed: &[f64], reduced: &[f64], scale: f64, steps: usize) {
        let n = self.items.n();
        let size = pool.members.len();
        let mut x: Vec<bool>;
        if size == 0 {
            x = self.best.clone();
        } else if size < Pool::SIZE {
            x = (0..n).map(|j| relaxed[j] + 0.8 * (self.rng.unit() - 0.5) > 0.5).collect();
        } else {
            let a = self.rng.below(size);
            let b = (a + 1 + self.rng.below(size - 1)) % size;
            x = pool.members[a].1.clone();
            for j in 0..n {
                if x[j] != pool.members[b].1[j] && self.rng.below(2) == 0 {
                    x[j] = !x[j];
                }
            }
        }
        let (value, x) = self.oscillate(pool, x, reduced, scale, steps);
        self.offer(&x);
        pool.idle += 1;
        pool.join(value, x);
        if pool.idle > 4 * Pool::SIZE {
            pool.members.clear();
            pool.idle = 0;
        }
    }

    /// Tabu search with single items and swaps on a random core. Violations have a price that
    /// rises outside and falls inside, so the path keeps crossing the boundary. Returns the best
    /// feasible point of the path.
    fn oscillate(&mut self, pool: &Pool, mut x: Vec<bool>, reduced: &[f64], scale: f64, steps: usize) -> (f64, Vec<bool>) {
        let (items, m, n, width) = (self.items, self.items.m, self.items.n(), pool.width);
        let of = |j: usize| &pool.weight[j * width..(j + 1) * width];
        let core = self.core(reduced, scale, (80 + m).min(n));
        let mut left = items.capacity.clone();
        let mut value = 0.0;
        for j in (0..n).filter(|&j| x[j]) {
            value += items.profit[j];
            for (l, w) in left.iter_mut().zip(items.of(j)) {
                *l -= w;
            }
        }
        let mut top = x.clone();
        self.repair(&mut top);
        let mut top_value: f64 = (0..n).filter(|&j| top[j]).map(|j| items.profit[j]).sum();
        let mut until = vec![0usize; n + 1];
        let mut factor = 1.0f32;
        let mut free = vec![0.0f32; width];
        let mut room = vec![0.0f32; width];
        let mut price = vec![0.0f32; width];
        let mut ins: Vec<(f32, usize)> = Vec::new();
        let mut outs: Vec<(f32, usize)> = Vec::new();
        let clock = self.clock;
        for step in 1..=steps {
            if step % 64 == 0 && clock.over() {
                break;
            }
            for i in 0..m {
                free[i] = (left[i] / items.capacity[i].max(1.0)) as f32;
            }
            for (p, q) in price.iter_mut().zip(&pool.price) {
                *p = q * factor;
            }
            ins.clear();
            outs.clear();
            // The empty item stands for a move of one item only.
            ins.push((0.0, n));
            outs.push((0.0, n));
            for &j in core.iter().filter(|&&j| until[j] < step) {
                if x[j] {
                    outs.push((items.profit[j] as f32, j));
                } else {
                    ins.push((items.profit[j] as f32, j));
                }
            }
            ins.sort_unstable_by(|a, b| b.0.total_cmp(&a.0).then(a.1.cmp(&b.1)));
            let mut pick = (f32::NEG_INFINITY, n, n);
            for &(lost, a) in &outs {
                for ((r, f), w) in room.iter_mut().zip(&free).zip(of(a)) {
                    *r = f + w;
                }
                for &(won, b) in &ins {
                    // The profit falls along the list, and a violation only costs.
                    if won - lost <= pick.0 {
                        break;
                    }
                    if a == n && b == n {
                        continue;
                    }
                    let score = won - lost - violation(of(b), &room, &price);
                    if score > pick.0 {
                        pick = (score, a, b);
                    }
                }
            }
            let (_, a, b) = pick;
            if a == n && b == n {
                continue;
            }
            if a < n {
                x[a] = false;
                value -= items.profit[a];
                until[a] = step + 7 + self.rng.below(10);
                for (l, w) in left.iter_mut().zip(items.of(a)) {
                    *l += w;
                }
            }
            if b < n {
                x[b] = true;
                value += items.profit[b];
                until[b] = step + 3 + self.rng.below(6);
                for (l, w) in left.iter_mut().zip(items.of(b)) {
                    *l -= w;
                }
            }
            if left.iter().all(|&l| l >= 0.0) {
                if value > top_value + 1e-9 {
                    top_value = value;
                    top.copy_from_slice(&x);
                }
                factor = (factor / 1.05).max(0.3);
            } else {
                factor = (factor * 1.05).min(100.0);
            }
        }
        (top_value, top)
    }

    /// Random items, those with a small reduced cost more often.
    fn core(&mut self, reduced: &[f64], scale: f64, size: usize) -> Vec<usize> {
        let mut keys: Vec<(f64, usize)> = (0..reduced.len())
            .map(|j| (-(1.0 - self.rng.unit()).ln() * (reduced[j].abs() / scale).min(30.0).exp(), j))
            .collect();
        keys.sort_unstable_by(|a, b| a.0.total_cmp(&b.0).then(a.1.cmp(&b.1)));
        keys.iter().take(size).map(|k| k.1).collect()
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
    // Everything later only replaces this selection by a better one, so its ratio stays.
    let (x, rows) = items.safe();
    s.offer(&x);
    let first = model.offset - all.iter().filter(|&&j| x[j]).map(|&j| items.profit[j]).sum::<f64>();
    let mut planes = 0;
    let mut prover = Certify::new(model, &items.columns);
    if !context.bound {
        prover.data = None;
    }
    if n > 0 && status == Status::Optimal {
        let mut x: Vec<bool> = lp.x().iter().map(|&v| v > 1.0 - 1e-6).collect();
        s.repair(&mut x);
        s.offer(&x);
        let reduced: Vec<f64> = (0..n).map(|j| lp.reduced(j)).collect();
        planes = improve(&mut s, &mut prover, &lp.x(), &reduced, &scaled);
    }
    let mut x = vec![false; model.cost.len()];
    for (k, &j) in items.columns.iter().enumerate() {
        x[j] = s.best[k];
    }
    let mut stats = json!({
        "rows": m, "items": n, "hyperplanes": planes, "tree_nodes": s.nodes, "proved": prover.closed,
        "proof_nodes": prover.nodes, "proof_estimate": prover.size, "proof_seconds": prover.seconds, "proof_bytes": prover.bytes,
    });
    if rows > 0 {
        // The share of the best profit, not a multiple of a cost.
        stats["guarantee"] = json!({"share": 0.5 / rows as f64, "first": first});
    }
    let mut tree = prover.tree.take().map(|(t, target)| (t, model.offset - (target - 1) as f64 / prover.unit));
    if n == 0 && context.bound {
        // Nothing fits, which the general search shows item by item.
        let mut found = Some((x.clone(), model.offset));
        tree = certify::prove(model, &mut found, &prices, &s.clock, &mut stats, |_, _| (), |x| certify::plain(model, x)).tree;
    }
    if tree.is_none() {
        let from = super::box_bound(model, &mut prices.clone());
        tree = certify::climb(model, (from, model.offset - s.value), &prices, context, &mut stats, |_, _, _| ());
    }
    let solution = Some((binary_values(&x), model.offset - s.value));
    Ok(report(model, Report { method: "mkp", solution, prices, tree, trace: s.trace, stats }))
}

/// Time and state of the certificate.
struct Certify {
    /// Integer data of the whole model, if it has any.
    data: Option<proof::Data>,
    /// Factor that makes the profits integral.
    unit: f64,
    columns: Vec<usize>,
    prover: Option<(i64, proof::Prover)>,
    /// Evidence and the target that no plan reaches.
    tree: Option<(Value, i64)>,
    closed: bool,
    /// Estimated and real number of nodes for the last target, and the time for all of them.
    size: f64,
    nodes: u64,
    bytes: usize,
    seconds: f64,
    /// Part of `seconds` that went into estimates.
    guessing: f64,
}

/// Longest certificate in bytes.
const LONGEST: usize = 1 << 28;
/// Random paths per estimate. The estimate is a median of heavy tails, so it is raised by `LOW`.
const PATHS: usize = 50;
const LOW: f64 = 2.5;
/// The first paths, which are enough when the proof is this many times out of reach.
const GLANCE: usize = 8;
const HOPELESS: f64 = 10.0;
/// Share of the time after which a proof that seems to fit gets the rest.
const ALONE: f64 = 0.25;
/// Most of the time that estimates may take while the search goes on.
const GUESSING: f64 = 0.1;
/// The same after an estimate that was this many times out of reach. A better plan will hardly change that.
const HARDLY: f64 = 0.02;
const REMOTE: f64 = 100.0;

impl Certify {
    fn new(model: &Model, columns: &[usize]) -> Self {
        let unit = decimal_scale(model.cost.iter().copied());
        let m = model.rows.len();
        let data = unit.and_then(|unit| {
            let mut weight = vec![0; model.cost.len() * m];
            let mut capacity = Vec::with_capacity(m);
            for (i, row) in model.rows.iter().enumerate() {
                let scale = decimal_scale(row.iter().map(|e| e.1).chain([model.row_upper[i]]))?;
                for &(j, a) in row {
                    weight[j * m + i] += (a * scale).round() as i64;
                }
                capacity.push((model.row_upper[i] * scale).round() as i64);
            }
            let profit = model.cost.iter().map(|c| (-c * unit).round() as i64).collect();
            Some(proof::Data { m, profit, weight, capacity })
        });
        Self {
            data, unit: unit.unwrap_or(1.0), columns: columns.to_vec(), prover: None, tree: None,
            closed: false, size: 0.0, nodes: 0, bytes: 0, seconds: 0.0, guessing: 0.0,
        }
    }

    /// The least profit that is better than `x`, in integers.
    fn target(&self, x: &[bool]) -> Option<i64> {
        let data = self.data.as_ref()?;
        Some(1 + self.columns.iter().zip(x).filter(|e| *e.1).map(|(&j, _)| data.profit[j]).sum::<i64>())
    }

    fn stale(&self, target: i64) -> bool {
        self.prover.as_ref().is_none_or(|p| p.0 != target)
    }

    /// Prepares the proof for `target`. Returns its estimated size in nodes, where `room` is what the time allows.
    fn prepare(&mut self, target: i64, room: f64, rng: &mut Rng, clock: &Clock) -> Option<f64> {
        if self.stale(target) {
            let begun = clock.elapsed();
            self.prover = None;
            let mut p = proof::Prover::new(self.data.as_ref()?, target, clock, LONGEST)?;
            self.size = LOW * p.estimate(GLANCE, rng, clock);
            if self.size < HOPELESS * room {
                self.size = LOW * p.estimate(PATHS, rng, clock);
            }
            self.prover = Some((target, p));
            self.seconds += clock.elapsed() - begun;
            self.guessing += clock.elapsed() - begun;
            self.nodes = 0;
        }
        Some(self.size)
    }

    /// Goes on with the prepared proof. A better plan comes back in items of the search.
    fn go_on(&mut self, clock: &Clock) -> Option<Vec<bool>> {
        let (target, mut p) = self.prover.take()?;
        let begun = clock.elapsed();
        let verdict = p.run(clock);
        self.seconds += clock.elapsed() - begun;
        (self.nodes, self.bytes) = (p.nodes, p.bytes());
        match verdict {
            proof::Verdict::Closed => {
                self.tree = Some((p.certificate(), target));
                None
            }
            proof::Verdict::Paused => {
                self.prover = Some((target, p));
                None
            }
            proof::Verdict::Better(x) => Some(self.columns.iter().map(|&j| x[j]).collect()),
            // Nothing more to gain from this kind of proof.
            proof::Verdict::Lost => {
                self.data = None;
                None
            }
        }
    }

    /// Proves the lowest target above the best plan that the rest of the time allows.
    fn bound(&mut self, best: i64, top: i64, rate: f64, rng: &mut Rng, clock: &Clock) {
        // Sizes fall quickly with the target.
        let (mut low, mut high) = (best, top + 1);
        while high - low > ((top - best) / 64).max(1) && !clock.over() {
            let middle = low + (high - low) / 2;
            match self.prepare(middle, rate * clock.left(), rng, clock) {
                Some(size) if size < rate * clock.left() * 0.5 => high = middle,
                Some(_) => low = middle,
                None => return,
            }
        }
        // The estimate may be too low, so a target that takes too long gives way to a higher one.
        for part in [0.6, 0.8, 1.0] {
            if high > top || clock.over() || self.prepare(high, rate * clock.left(), rng, clock).is_none() {
                return;
            }
            self.go_on(&clock.slice(part));
            if self.tree.is_some() || self.data.is_none() {
                return;
            }
            high += (high - best).max(4) / 4;
        }
    }
}

/// Share of the time for the bound if the proof of the optimum is out of reach.
const BOUND: f64 = 0.06;

fn improve(s: &mut Search, certify: &mut Certify, relaxed: &[f64], reduced: &[f64], prices: &[f64]) -> usize {
    let whole = s.clock;
    let nodes = s.nodes;
    // Nodes per second of the proof. Corrected as soon as there is a measurement.
    let mut rate = 2e5;
    let planes = search(s, certify, relaxed, reduced, prices, &mut rate);
    s.nodes = s.nodes.max(nodes);
    if certify.closed {
        return planes;
    }
    if let Some(target) = certify.target(&s.best) {
        let top = relaxed.iter().zip(&certify.columns).map(|(x, &j)| x * certify.data.as_ref().map_or(0.0, |d| d.profit[j] as f64)).sum::<f64>();
        certify.bound(target, top.floor() as i64, rate, &mut s.rng, &whole);
    }
    planes
}

/// Looks for plans, and proves the last one if that is within reach.
fn search(s: &mut Search, certify: &mut Certify, relaxed: &[f64], reduced: &[f64], prices: &[f64], rate: &mut f64) -> usize {
    let n = s.items.n();
    let whole = s.clock;
    let total = whole.slice(1.0 - BOUND);
    s.clock = total;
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
                Status::Stopped => return planes.len(),
                // The bound is concave in the count, so planes further out are no better.
                Status::Cut | Status::Infeasible => break,
            }
            let reduced = (0..n).map(|j| lp.reduced(j)).collect();
            planes.push(Plane { count: k as usize, bound: -lp.value, x: lp.x(), reduced, closed: false });
            k += if up { 1 } else { -1 };
        }
    }
    if total.over() {
        return planes.len();
    }
    planes.sort_by(|a, b| b.bound.total_cmp(&a.bound));
    let gap = planes.first().map_or(1.0, |p| (p.bound - s.value).max(1.0));
    let mut h = Neighbourhood { x: s.best.clone(), value: s.value, size: [30.0; 2], failures: 0 };
    let mut pool = Pool::new(s.items, prices);
    let mut limit = 200;
    let mut slice = 0.02 * whole.limit();
    while !total.over() {
        // The certificate first, if it fits the time.
        while let Some(target) = certify.target(&s.best) {
            // A new estimate waits until the earlier ones are a small part of the effort.
            let share = if certify.size > REMOTE * *rate * whole.left() { HARDLY } else { GUESSING };
            if certify.stale(target) && certify.guessing > share * whole.elapsed() {
                break;
            }
            let Some(size) = certify.prepare(target, *rate * whole.left(), &mut s.rng, &whole) else { break };
            let (left, before, begun) = (whole.left(), certify.nodes, whole.elapsed());
            if size / *rate > 3.0 * left || whole.over() {
                break;
            }
            // Sure cases get all they need, and likely ones after a while. The others take turns with the search.
            let sure = size / *rate < 0.2 * slice || (begun > ALONE * whole.limit() && (size - before as f64) / *rate < 0.8 * left);
            let clock = if sure { whole } else { whole.slice(slice / left) };
            slice *= 1.5;
            let better = certify.go_on(&clock);
            let spent = whole.elapsed() - begun;
            if certify.nodes > before + 10_000 && spent > 0.01 {
                *rate = (certify.nodes - before) as f64 / spent;
            }
            if certify.tree.is_some() {
                certify.closed = true;
                return planes.len();
            }
            match better {
                // A plan from the proof starts the next one at once.
                Some(x) => {
                    s.offer(&x);
                }
                None => break,
            }
        }
        let begun = s.nodes;
        let mut open = false;
        for p in &mut planes {
            if !p.closed && p.bound >= s.value + s.items.step() - 1e-6 {
                s.tabu(&p.x, p.count, limit / 30 + 5, &total);
                p.closed = s.tree(p, limit);
                open |= !p.closed;
            }
        }
        // The float tree is through, so the certificate is all that is missing, if one is wanted.
        if !open && certify.data.is_none() {
            return planes.len();
        }
        limit = limit * 3 / 2;
        // The neighbourhoods get most of the time, unless the tree is about to finish.
        let end = s.nodes + SHARE * (s.nodes - begun);
        while s.nodes < end && !total.over() {
            // Small scales keep to the undecided items, large ones reach the others too.
            let scale = gap * 0.003 * 200f64.powf(s.rng.unit());
            if s.rng.below(100) < EVOLVE {
                s.evolve(&mut pool, relaxed, reduced, scale, 1000);
                s.nodes += 500;
                continue;
            }
            let mate = if pool.members.is_empty() || s.rng.below(2) == 0 { None } else { Some(s.rng.below(pool.members.len())) };
            s.neighbourhood(&mut h, mate.map(|k| pool.members[k].1.as_slice()), reduced, scale);
            if h.failures > 100 {
                pool.join(h.value, h.x.clone());
                let mut x = s.best.clone();
                if s.rng.below(2) == 0 && !pool.members.is_empty() {
                    x = pool.members[s.rng.below(pool.members.len())].1.clone();
                } else if s.rng.below(2) == 0 {
                    x = (0..n).map(|j| relaxed[j] + 0.5 * (s.rng.unit() - 0.5) > 0.5).collect();
                    s.repair(&mut x);
                }
                h.value = (0..n).filter(|&j| x[j]).map(|j| s.items.profit[j]).sum();
                (h.x, h.failures) = (x, 0);
            }
        }
    }
    planes.len()
}

#[cfg(test)]
mod tests {
    use super::*;

    /// The share of `KnapsackGreedy.lean` against the best of all selections.
    #[test]
    fn greedy_stays_within_the_proved_share() {
        let mut rng = Rng::new(3);
        let mut worst = 1.0f64;
        for round in 0..2000 {
            let (m, n) = (1 + round % 4, 3 + rng.below(8));
            let capacity: Vec<f64> = (0..m).map(|_| 10.0 + rng.below(30) as f64).collect();
            let weight: Vec<f64> = (0..n * m).map(|k| rng.below(capacity[k % m] as usize + 1) as f64).collect();
            let profit: Vec<f64> = (0..n).map(|_| (1 + rng.below(50)) as f64).collect();
            let items = Items { m, columns: (0..n).collect(), profit, weight, capacity, whole: true };
            let value = |x: &dyn Fn(usize) -> bool| {
                let fits = (0..m).all(|i| (0..n).filter(|&j| x(j)).map(|j| items.of(j)[i]).sum::<f64>() <= items.capacity[i]);
                fits.then(|| (0..n).filter(|&j| x(j)).map(|j| items.profit[j]).sum::<f64>())
            };
            let best = (0u32..1 << n).filter_map(|s| value(&|j| s >> j & 1 == 1)).fold(0.0, f64::max);
            let (x, rows) = items.safe();
            let found = value(&|j| x[j]).unwrap();
            assert!(found <= best && found * 2.0 * rows as f64 >= best - 1e-9, "{found} {best} {rows}");
            worst = worst.min(found / best);
        }
        assert!(worst < 0.8);
    }
}
