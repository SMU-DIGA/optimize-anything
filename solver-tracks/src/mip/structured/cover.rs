//! Weighted set covering, up to about a million columns.
//!
//! - Caprara, Fischetti, Toth, "A heuristic method for the set covering problem",
//!   Operations Research 47 (1999): multipliers from a small core with periodic
//!   pricing of all columns, greedy covers from many multiplier vectors, column
//!   fixing, and refixing of the best columns of the incumbent.
//! - Barahona, Anbil, "The volume algorithm: producing primal solutions with a
//!   subgradient method", Math. Programming 87 (2000), in place of the plain
//!   subgradient steps. Its bound gets close to the linear relaxation, and its
//!   primal estimate says which columns to fix.
//! - Gao, Weise, Li, "An efficient local search heuristic with row weighting for
//!   the unicost set covering problem", EJOR 246 (2015), with gain per unit of
//!   cost, first weights from the multipliers, and as many additions per step as
//!   the cost of the incumbent allows. It takes turns with the dives.
//!
//! Simplifications: redundant columns leave a greedy cover by decreasing cost
//! instead of by enumeration, and fixing works on one working set chosen after
//! the first ascent instead of pricing all columns again after every step.
use super::{advice::Net, all_binary, binary_values, certify, dyadic, report, Report, Trace};
use crate::{
    mps::Model,
    util::{Clock, Rng},
    Context, Outcome,
};
use serde_json::{json, Value};
use std::{cmp::Reverse, collections::BinaryHeap};

pub fn fits(model: &Model) -> Result<(), String> {
    all_binary(model)?;
    if model.rows.is_empty() {
        return Err("there are no rows".into());
    }
    for (i, row) in model.rows.iter().enumerate() {
        if model.row_lower[i] != 1.0 || model.row_upper[i] != f64::INFINITY || row.iter().any(|e| e.1 != 1.0) {
            return Err(format!("row {i} is not a sum of columns that is at least one"));
        }
    }
    Ok(())
}

/// Columns by rows and rows by columns, both in compressed form.
struct Part {
    /// Column and row numbers of the enclosing problem.
    columns: Vec<u32>,
    rows: Vec<u32>,
    cost: Vec<f64>,
    start: Vec<u32>,
    items: Vec<u32>,
    row_start: Vec<u32>,
    row_items: Vec<u32>,
}

impl Part {
    fn m(&self) -> usize {
        self.rows.len()
    }
    fn n(&self) -> usize {
        self.cost.len()
    }
    fn col(&self, j: usize) -> &[u32] {
        &self.items[self.start[j] as usize..self.start[j + 1] as usize]
    }
    fn row(&self, i: usize) -> &[u32] {
        &self.row_items[self.row_start[i] as usize..self.row_start[i + 1] as usize]
    }

    /// Fills the row index from the column index.
    fn index(&mut self) {
        let mut start = vec![0u32; self.m() + 1];
        for &i in &self.items {
            start[i as usize + 1] += 1;
        }
        for i in 0..self.m() {
            start[i + 1] += start[i];
        }
        let mut next = start.clone();
        let mut out = vec![0u32; self.items.len()];
        for j in 0..self.n() {
            for &i in &self.items[self.start[j] as usize..self.start[j + 1] as usize] {
                out[next[i as usize] as usize] = j as u32;
                next[i as usize] += 1;
            }
        }
        (self.row_start, self.row_items) = (start, out);
    }

    /// The given columns on the rows that are not covered yet. Columns without such a row vanish.
    fn restrict(&self, columns: impl Iterator<Item = usize>, covered: &[bool]) -> Part {
        let mut map = vec![u32::MAX; self.m()];
        let mut part = Part {
            columns: Vec::new(),
            rows: Vec::new(),
            cost: Vec::new(),
            start: vec![0],
            items: Vec::new(),
            row_start: Vec::new(),
            row_items: Vec::new(),
        };
        for i in 0..self.m() {
            if !covered[i] {
                map[i] = part.rows.len() as u32;
                part.rows.push(self.rows[i]);
            }
        }
        for j in columns {
            let before = part.items.len();
            part.items.extend(self.col(j).iter().map(|&i| map[i as usize]).filter(|&i| i != u32::MAX));
            if part.items.len() > before {
                part.columns.push(self.columns[j]);
                part.cost.push(self.cost[j]);
                part.start.push(part.items.len() as u32);
            }
        }
        part.index();
        part
    }

    /// Reduced costs, Lagrangian value and subgradient at `u`.
    fn relax(&self, u: &[f64], reduced: &mut Vec<f64>, slack: &mut Vec<i32>) -> f64 {
        slack.clear();
        slack.resize(self.m(), 1);
        reduced.clear();
        let mut value: f64 = u.iter().sum();
        for j in 0..self.n() {
            let rows = self.col(j);
            let d = self.cost[j] - rows.iter().map(|&i| u[i as usize]).sum::<f64>();
            reduced.push(d);
            if d < 0.0 {
                value += d;
                for &i in rows {
                    slack[i as usize] -= 1;
                }
            }
        }
        value
    }

    /// Greedy cover by reduced cost per newly covered row, redundant columns removed.
    fn greedy(&self, u: &[f64], reduced: &[f64], limit: usize) -> Vec<u32> {
        let score = |gamma: f64, mu: usize| if gamma > 0.0 { gamma / mu as f64 } else { gamma * mu as f64 };
        let mut count = vec![0u32; self.m()];
        let mut left = self.m();
        // Scores only get worse while rows are covered, so a stale entry can be refreshed when it surfaces.
        let first: Vec<Reverse<(Key, u32)>> =
            (0..self.n()).map(|j| Reverse((Key(score(reduced[j], self.col(j).len())), j as u32))).collect();
        let mut heap = BinaryHeap::from(first);
        let mut chosen: Vec<u32> = Vec::new();
        while left > 0 && chosen.len() < limit {
            let Some(Reverse((Key(old), j))) = heap.pop() else { break };
            let (mut gamma, mut mu) = (self.cost[j as usize], 0);
            for &i in self.col(j as usize) {
                if count[i as usize] == 0 {
                    gamma -= u[i as usize];
                    mu += 1;
                }
            }
            if mu == 0 {
                continue;
            }
            let now = score(gamma, mu);
            if now > old + 1e-9 {
                heap.push(Reverse((Key(now), j)));
                continue;
            }
            for &i in self.col(j as usize) {
                left -= usize::from(count[i as usize] == 0);
                count[i as usize] += 1;
            }
            chosen.push(j);
        }
        if left == 0 {
            self.prune(&mut chosen, &mut count);
        }
        chosen
    }

    fn prune(&self, chosen: &mut Vec<u32>, count: &mut [u32]) {
        chosen.sort_by(|&a, &b| self.cost[b as usize].total_cmp(&self.cost[a as usize]).then(a.cmp(&b)));
        chosen.retain(|&j| {
            let needed = self.col(j as usize).iter().any(|&i| count[i as usize] < 2);
            if !needed {
                for &i in self.col(j as usize) {
                    count[i as usize] -= 1;
                }
            }
            needed
        });
    }

    fn value(&self, chosen: &[u32]) -> f64 {
        chosen.iter().map(|&j| self.cost[j as usize]).sum()
    }
}

#[derive(PartialEq, PartialOrd)]
struct Key(f64);
impl Eq for Key {}
#[allow(clippy::derive_ord_xor_partial_ord)]
impl Ord for Key {
    fn cmp(&self, other: &Self) -> std::cmp::Ordering {
        self.0.total_cmp(&other.0)
    }
}

/// Share of a column in the averaged relaxation from which a dive fixes it.
const WHOLE: f64 = 0.95;
const HALF: f64 = 0.5;
/// Share of the time before the attempt at a proof, and the most rows for its dense relaxation.
const HEAD: f64 = 0.1;
const MOST_ROWS: usize = 600;
/// Matrix entries per second on a common machine. It only sets how phases share the time limit.
const SPEED: f64 = 2.5e8;

struct Search<'a> {
    all: &'a Part,
    context: &'a Context,
    clock: Clock,
    rng: Rng,
    integral: bool,
    /// Incumbent as columns of `all`.
    best: Vec<u32>,
    value: f64,
    /// Multipliers with the best bound over all columns.
    prices: Vec<f64>,
    bound: f64,
    shift: f64,
    trace: Trace,
    /// Matrix entries read so far. Phases share the effort by this count and not by
    /// the clock, so that equal seeds follow equal paths up to the deadline.
    work: f64,
}

impl Search<'_> {
    fn offer(&mut self, columns: Vec<u32>, value: f64) -> bool {
        if value < self.value - 1e-9 {
            (self.best, self.value) = (columns, value);
            self.trace.add(self.context, value + self.shift);
            return true;
        }
        false
    }

    /// A partial cover with this bound cannot lead to a better incumbent.
    fn hopeless(&self, bound: f64) -> bool {
        bound >= self.value - if self.integral { 1.0 - 1e-6 } else { 1e-9 }
    }

    /// Exact reduced costs of every column. Keeps the multipliers if their bound is the best.
    fn price(&mut self, u: &[f64]) -> (Vec<f64>, f64) {
        self.work += self.all.items.len() as f64;
        let mut reduced = Vec::with_capacity(self.all.n());
        let mut value: f64 = u.iter().sum();
        for j in 0..self.all.n() {
            let d = self.all.cost[j] - self.all.col(j).iter().map(|&i| u[i as usize]).sum::<f64>();
            value += d.min(0.0);
            reduced.push(d);
        }
        if value > self.bound {
            self.bound = value;
            self.prices = u.to_vec();
        }
        (reduced, value)
    }

    /// Columns with a small reduced cost and the `per_row` cheapest ones of every row.
    fn select(&self, reduced: &[f64], cut: f64, most: usize, per_row: usize, also: &[u32]) -> Part {
        let (m, n) = (self.all.m(), self.all.n());
        if n <= 2500.max(2 * m).min(60_000) {
            return self.all.restrict(0..n, &vec![false; m]);
        }
        let mut keep = vec![false; n];
        for &j in also {
            keep[j as usize] = true;
        }
        let mut low: Vec<u32> = (0..n as u32).filter(|&j| reduced[j as usize] < cut).collect();
        if low.len() > most {
            low.select_nth_unstable_by(most, |&a, &b| reduced[a as usize].total_cmp(&reduced[b as usize]));
            low.truncate(most);
        }
        for &j in &low {
            keep[j as usize] = true;
        }
        // The kept entries of a row are unsorted, their worst one sits in front.
        let mut top = vec![(f64::INFINITY, u32::MAX); m * per_row];
        for (j, &d) in reduced.iter().enumerate() {
            for &i in self.all.col(j) {
                let slot = i as usize * per_row;
                if d < top[slot].0 {
                    let row = &mut top[slot..slot + per_row];
                    row[0] = (d, j as u32);
                    let worst = (0..per_row).max_by(|&a, &b| row[a].0.total_cmp(&row[b].0)).unwrap_or(0);
                    row.swap(0, worst);
                }
            }
        }
        for &(_, j) in &top {
            if j != u32::MAX {
                keep[j as usize] = true;
            }
        }
        self.all.restrict((0..n).filter(|&j| keep[j]), &vec![false; m])
    }

    /// First phase: multipliers for the whole problem by core and pricing.
    fn ascend(&mut self, start: Vec<f64>, budget: f64) {
        let end = self.work + budget;
        let (m, n) = (self.all.m(), self.all.n());
        let (reduced, exact) = self.price(&start);
        let mut core = self.select(&reduced, 0.1, 5 * m, 5, &[]);
        let whole = core.n() == n;
        let (mut reduced, mut slack) = (Vec::new(), Vec::new());
        core.relax(&start, &mut reduced, &mut slack);
        let mut v = Volume::new(start, exact, &slack);
        let (mut period, mut next) = (10usize, 10usize);
        let (mut mark, mut stale) = (self.bound, 0);
        for step in 1.. {
            let u = v.point(self.value);
            let value = core.relax(&u, &mut reduced, &mut slack);
            if step == 1 || step % 50 == 0 {
                let cover = core.greedy(&u, &reduced, usize::MAX);
                let total = core.value(&cover);
                self.offer(cover.iter().map(|&j| core.columns[j as usize]).collect(), total);
            }
            v.learn(u, value, &slack);
            self.work += core.items.len() as f64;
            if self.work > end || self.clock.over() {
                break;
            }
            if step == next {
                let (full, exact) = self.price(&v.center);
                if self.hopeless(self.bound) {
                    break;
                }
                let error = (v.value - exact) / self.value.max(1.0);
                period = match error {
                    e if e <= 1e-6 => period * 10,
                    e if e <= 0.02 => period * 3,
                    e if e <= 0.2 => period,
                    _ => 10,
                }
                .min(100);
                next += period;
                if self.bound > mark + 5e-5 * self.value.abs() {
                    (mark, stale) = (self.bound, 0);
                } else {
                    stale += period;
                    if stale >= 1000 {
                        break;
                    }
                }
                if !whole {
                    // Columns outside the core made the value too high. The core then only grows,
                    // and the ascent goes back to the best multipliers with an exact value.
                    let missed = exact < v.value - 1e-6 * v.value.abs();
                    core = self.select(&full, 0.1, 5 * m, 5, if missed { &core.columns } else { &[] });
                    if missed {
                        v.center.clone_from(&self.prices);
                    }
                    v.value = self.bound;
                }
            }
        }
        self.price(&v.center);
    }

    /// The three phases on `part` with `fixed` columns already chosen: ascend, greedy covers, fix.
    fn dive(&mut self, mut part: Part, mut fixed: Vec<u32>, mut u: Vec<f64>, budget: f64) -> bool {
        let clock = self.clock;
        let end = self.work + budget;
        let mut improved = false;
        let mut paid = 0.0;
        for &j in &fixed {
            paid += self.all.cost[j as usize];
        }
        let (mut reduced, mut slack) = (Vec::new(), Vec::new());
        let mut lambda: f64 = 0.02;
        for round in 0.. {
            if part.m() == 0 || clock.over() {
                break;
            }
            let begun = self.work;
            let size = part.items.len() as f64;
            let value = part.relax(&u, &mut reduced, &mut slack);
            let mut v = Volume::new(u, value, &slack);
            v.lambda = lambda;
            // The same average of the Lagrangian solutions is close to a solution of the relaxation.
            let mut primal: Vec<f64> = reduced.iter().map(|&d| f64::from(u8::from(d < 0.0))).collect();
            let mut last = f64::NEG_INFINITY;
            for step in 1..=if round == 0 { 100 } else { 300 } {
                let point = v.point(self.value - paid);
                let value = part.relax(&point, &mut reduced, &mut slack);
                let a = v.learn(point, value, &slack);
                self.work += size;
                for (x, &d) in primal.iter_mut().zip(&reduced) {
                    *x += a * (f64::from(u8::from(d < 0.0)) - *x);
                }
                if step % 25 == 0 {
                    if self.hopeless(paid + v.value) || clock.over() || v.value < last + 2e-4 * v.value.abs() {
                        break;
                    }
                    last = v.value;
                }
            }
            if self.hopeless(paid + v.value) {
                return improved;
            }
            lambda = v.lambda.max(1e-3);
            let (mut top, mut top_value) = (v.center, v.value);
            u = top.clone();
            for _ in 0..if round == 0 { 60 } else { 20 } {
                let value = part.relax(&u, &mut reduced, &mut slack);
                if value > top_value {
                    top_value = value;
                    top.clone_from(&u);
                }
                let cover = part.greedy(&u, &reduced, usize::MAX);
                let total = paid + part.value(&cover);
                self.work += 3.0 * size;
                if total < self.value - 1e-9 {
                    let whole = fixed.iter().copied().chain(cover.iter().map(|&j| part.columns[j as usize])).collect();
                    improved |= self.offer(whole, total);
                }
                if self.hopeless(paid + top_value) || clock.over() {
                    return improved;
                }
                step_along(&mut u, &slack, 0.05 * (self.value - paid - value).max(1e-3 * self.value.abs()));
            }
            // Fix the columns the relaxation wants whole or nearly so, or a few greedy ones if there are none.
            // Enough of them leave per round to reach a full cover within the budget. Rounds get cheaper.
            let rounds = 1.5 * (end - self.work) / (self.work - begun);
            let open = self.best.len() as f64 * part.m() as f64 / self.all.m() as f64;
            let share = (self.all.m() / 200).max((open / rounds.max(1.0)) as usize).max(1);
            let mut order: Vec<usize> = (0..part.n()).filter(|&j| primal[j] > HALF).collect();
            order.sort_by(|&a, &b| primal[b].total_cmp(&primal[a]).then(a.cmp(&b)));
            if order.is_empty() {
                part.relax(&top, &mut reduced, &mut slack);
                order = part.greedy(&top, &reduced, share).into_iter().map(|j| j as usize).collect();
                order.truncate(share);
            }
            let mut take: Vec<usize> = Vec::new();
            let mut covered = vec![false; part.m()];
            for j in order {
                if (take.len() < share || primal[j] > WHOLE) && part.col(j).iter().any(|&i| !covered[i as usize]) {
                    take.push(j);
                    for &i in part.col(j) {
                        covered[i as usize] = true;
                    }
                }
            }
            for &j in &take {
                paid += part.cost[j];
                fixed.push(part.columns[j]);
            }
            let next = part.restrict(0..part.n(), &covered);
            u = (0..part.m()).filter(|&i| !covered[i]).map(|i| top[i]).collect();
            part = next;
        }
        if part.m() == 0 {
            improved |= self.tidy(fixed);
        }
        improved
    }

    fn tidy(&mut self, mut columns: Vec<u32>) -> bool {
        let mut count = vec![0u32; self.all.m()];
        for &j in &columns {
            for &i in self.all.col(j as usize) {
                count[i as usize] += 1;
            }
        }
        self.all.prune(&mut columns, &mut count);
        let value = self.all.value(&columns);
        self.offer(columns, value)
    }

    /// Fixes the columns of the incumbent with the smallest share of the gap until `share` of the rows are covered.
    fn refix(&self, share: f64) -> (Vec<u32>, Vec<bool>) {
        let m = self.all.m();
        let mut count = vec![0u32; m];
        for &j in &self.best {
            for &i in self.all.col(j as usize) {
                count[i as usize] += 1;
            }
        }
        let mut order: Vec<(f64, u32)> = self
            .best
            .iter()
            .map(|&j| {
                let rows = self.all.col(j as usize);
                let d = self.all.cost[j as usize] - rows.iter().map(|&i| self.prices[i as usize]).sum::<f64>();
                let shared: f64 = rows
                    .iter()
                    .map(|&i| self.prices[i as usize] * f64::from(count[i as usize] - 1) / f64::from(count[i as usize]))
                    .sum();
                (d.max(0.0) + shared, j)
            })
            .collect();
        order.sort_by(|a, b| a.0.total_cmp(&b.0).then(a.1.cmp(&b.1)));
        let mut covered = vec![false; m];
        let mut done = 0;
        let mut fixed = Vec::new();
        for (_, j) in order {
            if done as f64 >= share * m as f64 {
                break;
            }
            fixed.push(j);
            for &i in self.all.col(j as usize) {
                done += usize::from(!covered[i as usize]);
                covered[i as usize] = true;
            }
        }
        (fixed, covered)
    }

    /// Row weighting local search on a working set that covers every row. It goes on from its
    /// last state, or from the incumbent if a dive has improved that.
    fn weigh(&mut self, s: &mut Weights, budget: f64) -> bool {
        let end = s.work + budget;
        let part = s.part;
        if self.value < s.seen - 1e-9 {
            while let Some(&j) = s.chosen.last() {
                s.flip(j as usize);
            }
            for j in &self.best {
                match s.local.get(j) {
                    Some(&k) => s.flip(k as usize),
                    None => return false,
                }
            }
        }
        let mut improved = false;
        let mut tabu = usize::MAX;
        for round in 1u64.. {
            s.step += 1;
            let step = s.step;
            while s.open.is_empty() {
                if s.total < self.value - 1e-9 {
                    improved |= self.offer(s.chosen.iter().map(|&j| part.columns[j as usize]).collect(), s.total);
                }
                let Some(j) = s.cheapest(usize::MAX, &mut self.rng) else { break };
                s.flip(j);
            }
            if s.open.is_empty() || s.work > end || (round % 32 == 0 && self.clock.over()) {
                break;
            }
            if let Some(j) = s.cheapest(tabu, &mut self.rng) {
                s.flip(j);
            }
            // Columns come in as long as the cost stays below the incumbent.
            tabu = usize::MAX;
            while !s.open.is_empty() {
                let i = s.open[self.rng.below(s.open.len())] as usize;
                let mut pick: Option<(f64, u64, usize)> = None;
                for &j in part.row(i) {
                    let j = j as usize;
                    // A column may return only after the cover of one of its rows has changed.
                    if s.moved[j] + WAIT > step && !part.col(j).iter().any(|&i| s.touched[i as usize] > s.moved[j]) {
                        continue;
                    }
                    let gain = s.score[j] as f64 / part.cost[j];
                    if pick.is_none_or(|(g, t, _)| gain > g || (gain == g && s.moved[j] < t)) {
                        pick = Some((gain, s.moved[j], j));
                    }
                }
                let Some((_, _, j)) = pick else { break };
                if s.total + part.cost[j] > self.value - 1e-9 {
                    break;
                }
                s.flip(j);
                tabu = j;
                s.raise();
            }
        }
        s.seen = self.value;
        improved
    }
}

/// Volume algorithm: steps from the best multipliers along an
/// average of the subgradients, which approximates the slack of a primal solution.
struct Volume {
    center: Vec<f64>,
    value: f64,
    mean: Vec<f64>,
    lambda: f64,
    alpha: f64,
    failures: usize,
    steps: usize,
    mark: f64,
}

impl Volume {
    fn new(center: Vec<f64>, value: f64, slack: &[i32]) -> Self {
        let mean = slack.iter().map(|&g| f64::from(g)).collect();
        Self { center, value, mean, lambda: 0.1, alpha: 0.1, failures: 0, steps: 0, mark: value }
    }

    fn point(&self, upper: f64) -> Vec<f64> {
        let target = upper.min(self.value + 0.05 * self.value.abs().max(1.0)).max(self.value + 1e-3 * self.value.abs());
        let norm: f64 =
            self.center.iter().zip(&self.mean).filter(|(&u, &g)| u > 0.0 || g > 0.0).map(|(_, g)| g * g).sum();
        let length = self.lambda * (target - self.value) / norm.max(1e-9);
        self.center.iter().zip(&self.mean).map(|(u, g)| (u + length * g).max(0.0)).collect()
    }

    fn learn(&mut self, u: Vec<f64>, value: f64, slack: &[i32]) -> f64 {
        let (mut dot, mut square, mut mean) = (0.0, 0.0, 0.0);
        for (v, &g) in self.mean.iter().zip(slack) {
            let g = f64::from(g);
            dot += v * g;
            square += g * g;
            mean += v * v;
        }
        // Weight of the new subgradient with the shortest average, kept inside a range.
        let spread = square + mean - 2.0 * dot;
        let best = if spread > 1e-9 { (mean - dot) / spread } else { self.alpha };
        let a = best.clamp(self.alpha / 10.0, self.alpha);
        for (v, &g) in self.mean.iter_mut().zip(slack) {
            *v += a * (f64::from(g) - *v);
        }
        if value > self.value {
            (self.center, self.value) = (u, value);
            self.failures = 0;
            if dot > 0.0 {
                self.lambda = (self.lambda * 1.1).min(2.0);
            }
        } else {
            self.failures += 1;
            if self.failures >= 20 {
                self.failures = 0;
                self.lambda = (self.lambda * 0.66).max(1e-4);
            }
        }
        self.steps += 1;
        if self.steps % 100 == 0 {
            if self.value < self.mark + 0.01 * self.value.abs() && self.alpha > 0.005 {
                self.alpha *= 0.5;
            }
            self.mark = self.value;
        }
        a
    }
}

/// Steps after which a column may move again even if nothing around it has changed.
const WAIT: u64 = 50;

struct Weights<'a> {
    part: &'a Part,
    local: std::collections::HashMap<u32, u32>,
    /// Incumbent value at the end of the last walk.
    seen: f64,
    step: u64,
    work: f64,
    weight: Vec<i64>,
    count: Vec<u32>,
    /// Sum of the chosen columns of a row, which names the column once only one is left.
    sum: Vec<u64>,
    /// Weight a column would cover anew, or the weight that only it covers once chosen.
    score: Vec<i64>,
    place: Vec<u32>,
    chosen: Vec<u32>,
    open: Vec<u32>,
    hole: Vec<u32>,
    touched: Vec<u64>,
    moved: Vec<u64>,
    total: f64,
}

impl<'a> Weights<'a> {
    /// Weights start in proportion to the multipliers, which already say what a row is worth.
    fn new(part: &'a Part, prices: &[f64]) -> Self {
        let (m, n) = (part.m(), part.n());
        let mean = prices.iter().sum::<f64>() / m as f64;
        let k = if part.cost.iter().all(|&c| c == part.cost[0]) { 0.0 } else { 10.0 };
        let weight: Vec<i64> = prices.iter().map(|u| 1 + (k * u / mean.max(1e-9)) as i64).collect();
        Self {
            part,
            local: part.columns.iter().enumerate().map(|(k, &j)| (j, k as u32)).collect(),
            seen: f64::INFINITY,
            step: 0,
            work: 0.0,
            count: vec![0; m],
            sum: vec![0; m],
            // Every column starts outside, where all rows would be new.
            score: (0..n).map(|j| part.col(j).iter().map(|&i| weight[i as usize]).sum()).collect(),
            weight,
            place: vec![u32::MAX; n],
            chosen: Vec::new(),
            open: (0..m as u32).collect(),
            hole: (0..m as u32).collect(),
            touched: vec![0; m],
            moved: vec![0; n],
            total: 0.0,
        }
    }

    fn flip(&mut self, j: usize) {
        let (part, step) = (self.part, self.step);
        self.moved[j] = step;
        if self.place[j] == u32::MAX {
            self.place[j] = self.chosen.len() as u32;
            self.chosen.push(j as u32);
            self.total += part.cost[j];
            for &i in part.col(j) {
                let i = i as usize;
                let w = self.weight[i];
                self.count[i] += 1;
                if self.count[i] == 1 {
                    self.work += part.row(i).len() as f64;
                    for &k in part.row(i) {
                        self.score[k as usize] -= w;
                    }
                    self.score[j] += w;
                    let (hole, last) = (self.hole[i], self.open[self.open.len() - 1]);
                    self.open.swap_remove(hole as usize);
                    self.hole[last as usize] = hole;
                } else if self.count[i] == 2 {
                    self.score[self.sum[i] as usize] -= w;
                }
                self.sum[i] += j as u64;
                self.touched[i] = step;
            }
        } else {
            let place = self.place[j] as usize;
            self.chosen.swap_remove(place);
            if let Some(&k) = self.chosen.get(place) {
                self.place[k as usize] = place as u32;
            }
            self.place[j] = u32::MAX;
            self.total -= part.cost[j];
            for &i in part.col(j) {
                let i = i as usize;
                let w = self.weight[i];
                self.count[i] -= 1;
                self.sum[i] -= j as u64;
                if self.count[i] == 0 {
                    self.score[j] -= w;
                    self.work += part.row(i).len() as f64;
                    for &k in part.row(i) {
                        self.score[k as usize] += w;
                    }
                    self.hole[i] = self.open.len() as u32;
                    self.open.push(i as u32);
                } else if self.count[i] == 1 {
                    self.score[self.sum[i] as usize] += w;
                }
                self.touched[i] = step;
            }
        }
    }

    /// Chosen column with the least lost weight per cost, the longest unmoved among equals.
    fn cheapest(&mut self, tabu: usize, rng: &mut Rng) -> Option<usize> {
        const SAMPLE: usize = 400;
        let k = self.chosen.len();
        let (from, len) = if k > 2 * SAMPLE { (rng.below(k), SAMPLE) } else { (0, k) };
        self.work += len as f64;
        let mut pick: Option<(f64, u64, usize)> = None;
        for t in 0..len {
            let j = self.chosen[(from + t) % k] as usize;
            let loss = self.score[j] as f64 / self.part.cost[j];
            if j != tabu && pick.is_none_or(|(l, t, _)| loss < l || (loss == l && self.moved[j] < t)) {
                pick = Some((loss, self.moved[j], j));
            }
        }
        pick.map(|p| p.2)
    }

    fn raise(&mut self) {
        for &i in &self.open {
            self.weight[i as usize] += 1;
            for &k in self.part.row(i as usize) {
                self.score[k as usize] += 1;
            }
        }
    }
}


fn step_along(u: &mut [f64], slack: &[i32], length: f64) {
    let norm: f64 = u.iter().zip(slack).filter(|(&v, &g)| v > 0.0 || g > 0).map(|(_, &g)| f64::from(g * g)).sum();
    if norm > 0.0 {
        for (v, &g) in u.iter_mut().zip(slack) {
            *v = (*v + length / norm * f64::from(g)).max(0.0);
        }
    }
}

/// Time kept back for the output and for giving back memory.
fn reserve(columns: usize, seconds: f64) -> f64 {
    (0.02 + 0.35e-6 * columns as f64).min(0.3 * seconds)
}

pub fn run(model: &Model, context: &Context) -> Result<Outcome, String> {
    let n = model.cost.len();
    // Columns that cost nothing are bought at once and their rows disappear.
    let mut x: Vec<bool> = model.cost.iter().map(|&c| c <= 0.0).collect();
    let shift = model.offset + (0..n).filter(|&j| x[j]).map(|j| model.cost[j]).sum::<f64>();
    let mut kept = Vec::new();
    let mut start = vec![0u32; n + 1];
    for (i, row) in model.rows.iter().enumerate() {
        if row.is_empty() {
            return Err(format!("row {i} has no column, so there is no cover"));
        }
        if !row.iter().any(|e| x[e.0]) {
            kept.push(i as u32);
            for e in row {
                start[e.0 + 1] += 1;
            }
        }
    }
    for j in 0..n {
        start[j + 1] += start[j];
    }
    let mut next = start.clone();
    let mut items = vec![0u32; start[n] as usize];
    for (k, &i) in kept.iter().enumerate() {
        for e in &model.rows[i as usize] {
            items[next[e.0] as usize] = k as u32;
            next[e.0] += 1;
        }
    }
    let all = Part {
        columns: Vec::new(),
        rows: (0..kept.len() as u32).collect(),
        cost: model.cost.clone(),
        start,
        items,
        row_start: Vec::new(),
        row_items: Vec::new(),
    };
    let all = Part { columns: (0..n as u32).collect(), ..all };
    let left = context.clock.left();
    let clock = context.clock.slice(1.0 - reserve(n, context.clock.limit()) / left.max(1e-3));
    let mut s = Search {
        all: &all,
        context,
        clock,
        rng: Rng::new(context.seed),
        integral: model.cost.iter().all(|c| c.fract() == 0.0),
        best: Vec::new(),
        value: f64::INFINITY,
        prices: vec![0.0; kept.len()],
        bound: 0.0,
        shift,
        trace: Trace::default(),
        work: 0.0,
    };
    let mut stats = json!({});
    let mut tree = None;
    if kept.is_empty() {
        s.value = 0.0;
        s.trace.add(context, shift);
    } else {
        // The plain greedy cover comes first, whatever the clock says. It costs at most `H(d)` times the best cover, where
        // `d` is the most rows of a column (`GreedyCover.lean`), and everything after it only replaces it by a cheaper one.
        let first = all.greedy(&vec![0.0; kept.len()], &all.cost, usize::MAX);
        let value = all.value(&first);
        s.offer(first, value);
        stats = improve(&mut s, model, &kept, &mut tree);
        let most = (0..n).filter(|&j| !x[j]).map(|j| all.col(j).len()).max().unwrap_or(0);
        stats["guarantee"] = json!({"factor": (1..=most).map(|k| 1.0 / k as f64).sum::<f64>(), "first": value + shift});
    }
    for &j in &s.best {
        x[j as usize] = true;
    }
    let mut prices = vec![0.0; model.rows.len()];
    for (k, &i) in kept.iter().enumerate() {
        prices[i as usize] = dyadic(s.prices[k]).max(0.0);
    }
    if tree.is_none() && kept.len() <= MOST_ROWS && !s.hopeless(s.bound) {
        let known = (s.bound + shift, s.value + shift);
        tree = certify::climb(model, known, &prices, context, &mut stats, |c, _, _| c.advice = Net::trained());
    }
    let solution = s.value.is_finite().then(|| (binary_values(&x), s.value + shift));
    Ok(report(model, Report { method: "set-cover", solution, prices, tree, trace: s.trace, stats }))
}

/// Tries to prove the best cover optimal. A better cover goes to the search.
fn certify(s: &mut Search, model: &Model, kept: &[u32], stats: &mut Value) -> Option<(Value, f64)> {
    let mut x: Vec<bool> = model.cost.iter().map(|&c| c <= 0.0).collect();
    for &j in &s.best {
        x[j as usize] = true;
    }
    let mut prices = vec![0.0; model.rows.len()];
    for (k, &i) in kept.iter().enumerate() {
        prices[i as usize] = s.prices[k];
    }
    let mut found = Some((x, s.value + s.shift));
    let proof = certify::prove(model, &mut found, &prices, &s.clock, stats, |c, _| c.advice = Net::trained(), |x| certify::plain(model, x));
    let (x, value) = found?;
    if value < s.value + s.shift - 1e-9 {
        let columns = (0..model.cost.len() as u32).filter(|&j| x[j as usize] && model.cost[j as usize] > 0.0).collect();
        s.offer(columns, value - s.shift);
    }
    proof.tree
}

fn improve(s: &mut Search, model: &Model, kept: &[u32], tree: &mut Option<(Value, f64)>) -> Value {
    let (m, n) = (s.all.m(), s.all.n());
    let mut u = vec![f64::INFINITY; m];
    for j in 0..n {
        let rows = s.all.col(j);
        for &i in rows {
            u[i as usize] = u[i as usize].min(s.all.cost[j] / rows.len() as f64);
        }
    }
    let limit = SPEED * s.context.clock.limit();
    let reading = s.context.clock.elapsed();
    s.ascend(u, 0.4 * limit);
    let u = s.prices.clone();
    let ascent = s.context.clock.elapsed();
    let (reduced, _) = s.price(&u);
    // No column with a reduced cost above the gap can improve the incumbent, whose own columns stay.
    let cut = s.value - s.bound;
    let mut near: Vec<f64> = reduced.iter().map(|&d| if d >= cut { f64::INFINITY } else { d }).collect();
    for &j in &s.best {
        near[j as usize] = f64::NEG_INFINITY;
    }
    let useful = near.iter().filter(|&&d| d < f64::INFINITY).count();
    let work = if useful <= 12 * m { s.select(&near, f64::MAX, n, 1, &[]) } else { s.select(&near, 0.05, 10 * m, 12, &[]) };
    let mut share: f64 = 0.0;
    let (mut dives, mut walks, mut dived, mut walked) = (0, 0, 0, 0);
    let mut dive_work = 0.0;
    let mut walker = Weights::new(&work, &s.prices);
    let mut walk_time = 0.0;
    // Rows of the working set are rows of the whole, so multipliers carry over.
    let mut proof = json!({});
    let mut tried = kept.len() > MOST_ROWS || !s.context.bound;
    while !s.clock.over() && !s.hopeless(s.bound) {
        if !tried && dives > 0 && s.context.clock.elapsed() > HEAD * s.context.clock.limit() {
            tried = true;
            *tree = certify(s, model, kept, &mut proof);
            if tree.is_some() {
                break;
            }
            s.clock = certify::room(s.context, &s.clock);
        }
        let begun = s.work;
        let (fixed, covered) = if dives == 0 { (Vec::new(), vec![false; m]) } else { s.refix(share) };
        let part = work.restrict(0..work.n(), &covered);
        let start: Vec<f64> = (0..m)
            .filter(|&i| !covered[i])
            .map(|i| s.prices[i] * if dives == 0 { 1.0 } else { 0.9 + 0.2 * s.rng.unit() })
            .collect();
        let better = s.dive(part, fixed, start, 0.3 * limit);
        dives += 1;
        dived += usize::from(better);
        share = if better || share == 0.0 || share > 0.9 { 0.3 } else { share * 1.1 };
        dive_work += s.work - begun + work.items.len() as f64;
        // Both searches share the effort by their successes.
        let due = dive_work * (1 + walked) as f64 / (1 + dived) as f64 - walker.work;
        if (dives == 1 || due > 0.002 * limit) && !s.clock.over() && !s.hopeless(s.bound) {
            let begun = s.context.clock.elapsed();
            let whole = s.clock;
            if !tried {
                s.clock = whole.slice(HEAD);
            }
            let better = s.weigh(&mut walker, due.max(0.002 * limit).min(0.3 * limit));
            s.clock = whole;
            walks += 1;
            walked += usize::from(better);
            walk_time += s.context.clock.elapsed() - begun;
        }
    }
    json!({
        "rows": m, "columns": n, "working_columns": work.n(), "start_seconds": reading, "ascent_seconds": ascent - reading,
        "dives": dives, "improving_dives": dived, "walks": walks, "walk_steps": walker.step, "walk_seconds": walk_time, "improving_walks": walked,
        "proved": s.hopeless(s.bound) || tree.is_some(), "certificate": proof,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    fn part(m: usize, columns: &[(f64, Vec<u32>)]) -> Part {
        let mut start = vec![0];
        for c in columns {
            start.push(start[start.len() - 1] + c.1.len() as u32);
        }
        Part {
            columns: (0..columns.len() as u32).collect(),
            rows: (0..m as u32).collect(),
            cost: columns.iter().map(|c| c.0).collect(),
            start,
            items: columns.iter().flat_map(|c| c.1.clone()).collect(),
            row_start: Vec::new(),
            row_items: Vec::new(),
        }
    }

    fn plain(p: &Part) -> f64 {
        p.value(&p.greedy(&vec![0.0; p.m()], &p.cost, usize::MAX))
    }

    /// The factor of `GreedyCover.lean` against the best of all covers.
    #[test]
    fn greedy_stays_within_the_proved_factor() {
        let mut rng = Rng::new(7);
        let mut worst = 1.0f64;
        for _ in 0..2000 {
            let m = 2 + rng.below(6);
            let mut columns: Vec<(f64, Vec<u32>)> = (0..2 + rng.below(8))
                .map(|_| (1.0 + rng.below(20) as f64, (0..m as u32).filter(|_| rng.below(3) == 0).collect()))
                .collect();
            columns.push((25.0, (0..m as u32).collect()));
            let p = part(m, &columns);
            let masks: Vec<u32> = columns.iter().map(|c| c.1.iter().map(|i| 1 << i).sum()).collect();
            let best = (0u32..1 << columns.len())
                .filter(|s| (0..columns.len()).filter(|j| s >> j & 1 == 1).fold(0, |a, j| a | masks[j]) == (1 << m) - 1)
                .map(|s| (0..columns.len()).filter(|j| s >> j & 1 == 1).map(|j| columns[j].0).sum::<f64>())
                .fold(f64::INFINITY, f64::min);
            let factor: f64 = (1..=columns.iter().map(|c| c.1.len()).max().unwrap()).map(|k| 1.0 / k as f64).sum();
            let found = plain(&p);
            assert!(found >= best && found <= factor * best + 1e-9, "{found} {best} {factor}");
            worst = worst.max(found / best);
        }
        assert!(worst > 1.2);
    }

    /// Single rows for 1, 1/2, ..., 1/m against all rows for a little more than one: no better factor is possible.
    #[test]
    fn the_factor_is_reached() {
        let m = 12u32;
        let mut columns: Vec<(f64, Vec<u32>)> = (0..m).map(|i| (1.0 / f64::from(i + 1), vec![i])).collect();
        columns.push((1.001, (0..m).collect()));
        let factor: f64 = (1..=m).map(|k| 1.0 / f64::from(k)).sum();
        assert!((plain(&part(m as usize, &columns)) - factor).abs() < 1e-9);
    }
}
