//! Lagrangian branch and bound over the open sites that writes a priced tree.
//!
//! The rows `share <= open` join the model as lemmas. With them, a price `u` per unit of
//! demand gives row prices that prove the whole Lagrangian bound, integrality of the sites
//! included: the critical price of a site's knapsack goes to its capacity row, and what a
//! share still gains goes to its lemma. No linear program is solved. Nodes improve `u` by
//! subgradient steps with averaged directions (Volume, Barahona and Anbil 2000), and leaves
//! take it from the transportation problem (Beasley 1988).
//!
//! The bound can meet the cost of the plan exactly. An optimal flow without cycles splits few
//! customers, and the prices of its sites differ by costs over the demand of these. The scale of
//! the certificate is a multiple of the denominators, so the prices of that flow are integers.
use super::super::super::branch::{self, End};
use super::super::certify::{change, natural, Cut};
use super::{Flow, Search, Sites};
use crate::{mps::Model, util::Clock};
use serde_json::{json, Value};

const STEPS: usize = 150;
/// Relative distance to the cost of the plan at which the proof stops.
const SLACK: f64 = 1e-7;

/// Integral data in the scale of the certificate.
struct Exact {
    /// Cost of a site and of a share by customer and site, or `NONE`.
    fixed: Vec<i128>,
    share: Vec<i128>,
    demand: Vec<i128>,
    capacity: Vec<i128>,
    factor: f64,
}

const NONE: i128 = i128::MAX;

fn gcd(a: i128, b: i128) -> i128 {
    if b == 0 { a.abs() } else { gcd(b, a % b) }
}

/// A multiple of `d` that makes the prices of a flow without cycles integral. With `tight`, customers
/// that could move to another site at no cost count as split.
pub fn denominator(sites: &Sites, flow: &Flow, unit: f64, tight: bool, mut d: i128) -> i128 {
    let all = sites.open.len();
    for (j, list) in flow.amounts.iter().enumerate().filter(|e| !e.1.is_empty()) {
        let demand = i128::from(sites.demand[j]);
        let cost = |a: usize| sites.unit[j * all + flow.open[a]];
        let whole = |a: usize| (cost(a) * sites.demand[j] as f64 * unit).round() as i128;
        let from = list[0].0;
        let near = |a: usize| {
            let (x, y) = (cost(from) + flow.price[from], cost(a) + flow.price[a]);
            (x - y).abs() <= 1e-9 * (1.0 + x.abs())
        };
        for a in (0..flow.open.len()).filter(|&a| a != from && (list.iter().any(|e| e.0 == a) || tight && near(a))) {
            let own = demand / gcd(demand, whole(a) - whole(from));
            d = (d / gcd(d, own)).saturating_mul(own).min(1 << 100);
        }
    }
    d
}

/// The multiple of `divisor` next to `wish` by powers of two, if one fits below `largest`.
pub fn scale(divisor: i128, wish: f64, largest: i128) -> Option<i128> {
    let mut scale = Some(divisor).filter(|&d| d <= largest)?;
    while scale <= largest / 2 && (scale as f64) < wish {
        scale *= 2;
    }
    Some(scale)
}

#[derive(Clone)]
struct Node {
    /// Decision per site.
    fixed: Vec<Option<bool>>,
    u: Vec<f64>,
    prices: Prices,
}

/// Prices of the demand rows, of the capacity rows with the sign turned, and of the lemmas.
#[derive(Clone)]
struct Prices {
    demand: Vec<i128>,
    site: Vec<i128>,
    count: i128,
    lemma: Vec<(u32, i128)>,
}

pub struct Tree<'a, 'b> {
    s: &'a mut Search<'b>,
    exact: Exact,
    target: i128,
    /// Set if the bound has to meet the cost of the plan: what the scale is a multiple of.
    divisor: Option<i128>,
    /// Open sites of the plan and its demand prices.
    plan: Option<(Vec<bool>, Vec<i128>)>,
    /// Lemma of a pair of customer and site, or `u32::MAX`.
    lemma: Vec<u32>,
    pairs: Vec<(usize, usize)>,
    columns: Vec<u32>,
    /// Cost of the customers without demand. It is part of the target.
    idle: Vec<i128>,
    steps: Vec<Step>,
    start: Vec<f64>,
    unit: f64,
    pub nodes: usize,
}

/// Steps keep whole prices until all lemmas are known, because rows are numbered by then only.
enum Step {
    Price(Vec<(Row, i128)>),
    /// Place among the open columns, and whether the upper part comes first.
    Split(usize, bool),
}

#[derive(Clone, Copy)]
enum Row {
    Demand(usize),
    Site(usize),
    Count,
    Lemma(u32),
}

pub enum Verdict {
    Closed,
    Better,
    /// The scale has to be a multiple of this.
    Finer(i128),
    Stopped,
}

/// The search as rules of the common tree search.
struct Walk<'t, 'a, 'b> {
    tree: &'t mut Tree<'a, 'b>,
    clock: &'t Clock,
}

impl branch::Rules for Walk<'_, '_, '_> {
    type Node = Node;
    type Why = Verdict;

    fn explore(&mut self, node: &mut Node) -> branch::Step<Verdict> {
        self.tree.explore(node, self.clock)
    }

    fn range(&self, node: &Node, site: usize) -> Option<(i64, i64)> {
        node.fixed.get(site)?.is_none().then_some((0, 1))
    }

    fn split(&self, node: Node, site: usize, _: i64) -> Option<(Node, Node)> {
        let (mut shut, mut open) = (node.clone(), node);
        (shut.fixed[site], open.fixed[site]) = (Some(false), Some(true));
        Some((shut, open))
    }
}

impl<'a, 'b> Tree<'a, 'b> {
    /// `unit` makes all costs integral.
    pub fn new(s: &'a mut Search<'b>, model: &Model, unit: f64, scale: i128, divisor: Option<i128>) -> Self {
        let sites = s.sites;
        let whole = |c: f64| (c * unit).round() as i128 * scale;
        let all = sites.open.len();
        let factor = unit * scale as f64;
        let mut share = vec![NONE; sites.n() * all];
        let mut columns = vec![u32::MAX; share.len()];
        for (k, arcs) in sites.arcs.iter().enumerate().filter(|e| sites.demand[e.0] > 0) {
            for &(i, j, _) in arcs {
                share[k * all + i] = whole(model.cost[j]);
                columns[k * all + i] = j as u32;
            }
        }
        let exact = Exact {
            fixed: sites.open.iter().map(|&j| whole(model.cost[j])).collect(),
            share,
            demand: sites.demand.iter().map(|&d| d.into()).collect(),
            capacity: sites.capacity.iter().map(|&q| q.into()).collect(),
            factor,
        };
        let idle: Vec<i128> = sites.arcs.iter().zip(&sites.demand)
            .map(|(arcs, &d)| if d > 0 { 0 } else { arcs.iter().map(|a| whole(a.2)).min().unwrap_or(0) })
            .collect();
        let goal = s.value - s.value.abs() * SLACK;
        let mut tree = Self {
            lemma: vec![u32::MAX; sites.n() * all], pairs: Vec::new(), columns, steps: Vec::new(), start: Vec::new(), nodes: 0,
            target: (goal * factor).floor() as i128 + idle.iter().sum::<i128>(), idle, s, exact, divisor, plan: None, unit,
        };
        if let Some((flow, (cost, demand))) = tree.s.best.as_ref().filter(|_| divisor.is_some()).and_then(|f| Some((f, tree.meet(f)?))) {
            let open = (0..all).map(|i| flow.open.contains(&i)).collect();
            (tree.target, tree.plan) = (cost, Some((open, demand)));
        }
        tree
    }

    /// Cost of an optimal flow without cycles, and demand prices whose bound is the same number.
    /// Nothing if the scale is too coarse for that.
    fn meet(&self, flow: &Flow) -> Option<(i128, Vec<i128>)> {
        let e = &self.exact;
        let (k, all) = (flow.open.len(), e.fixed.len());
        let cost = |j: usize, a: usize| e.share[j * all + flow.open[a]];
        let served = || flow.amounts.iter().enumerate().filter(|l| !l.1.is_empty());
        // Split customers tie the prices of their sites. Each tree of ties has one free number.
        let mut ties = vec![Vec::new(); k];
        for (j, list) in served() {
            for w in list.windows(2) {
                let (a, b) = (w[0].0, w[1].0);
                let by = cost(j, a) - cost(j, b);
                if by % e.demand[j] != 0 {
                    return None;
                }
                ties[a].push((b, by / e.demand[j]));
                ties[b].push((a, -by / e.demand[j]));
            }
        }
        let mut group = vec![usize::MAX; k];
        let mut price = vec![0; k];
        // Base price per group. Capacity that is left over has no price.
        let mut base: Vec<Option<i128>> = Vec::new();
        for root in 0..k {
            if group[root] != usize::MAX {
                continue;
            }
            group[root] = base.len();
            base.push(None);
            let mut stack = vec![root];
            while let Some(a) = stack.pop() {
                if flow.load[a] < self.s.sites.capacity[flow.open[a]] {
                    base[group[a]] = Some(-price[a]);
                }
                for &(b, by) in &ties[a] {
                    if group[b] == usize::MAX {
                        (group[b], price[b]) = (group[a], price[a] + by);
                        stack.push(b);
                    }
                }
            }
        }
        // The price of a site exceeds that of another by no more than the move of a customer costs.
        let mut most = vec![NONE; k * k];
        for (j, list) in served() {
            for &(a, _) in list {
                for b in (0..k).filter(|&b| cost(j, b) != NONE) {
                    let by = (cost(j, b) - cost(j, a)).div_euclid(e.demand[j]);
                    most[a * k + b] = most[a * k + b].min(by);
                }
            }
        }
        // Lowers the bases of some groups until they respect the others. None if that never ends.
        let settle = |base: &mut [Option<i128>], some: &dyn Fn(usize) -> bool| {
            for _ in 0..=base.len() {
                let mut changed = false;
                for a in (0..k).filter(|&a| some(group[a])) {
                    for b in (0..k).filter(|&b| group[b] != group[a] && most[a * k + b] != NONE) {
                        let Some(other) = base[group[b]] else { continue };
                        let high = other + price[b] + most[a * k + b] - price[a];
                        if base[group[a]].is_none_or(|v| v > high) {
                            (base[group[a]], changed) = (Some(high), true);
                        }
                    }
                }
                if !changed {
                    return Some(());
                }
            }
            None
        };
        settle(&mut base, &|_| true)?;
        // Full sites whose customers reach no spare capacity may all get dearer together.
        let full: Vec<bool> = base.iter().map(Option::is_none).collect();
        if full.contains(&true) {
            base.iter_mut().filter(|b| b.is_none()).for_each(|b| *b = Some(0));
            settle(&mut base, &|g| full[g])?;
            let mut rise = 0;
            for a in (0..k).filter(|&a| full[group[a]]) {
                let own = base[group[a]]? + price[a];
                rise = rise.max(-own);
                for b in (0..k).filter(|&b| !full[group[b]] && most[b * k + a] != NONE) {
                    rise = rise.max(base[group[b]]? + price[b] - most[b * k + a] - own);
                }
            }
            base.iter_mut().zip(&full).filter(|e| *e.1).for_each(|(b, _)| *b = b.map(|v| v + rise));
        }
        for (p, &g) in price.iter_mut().zip(&group) {
            *p += base[g]?;
        }
        let mut total: i128 = self.idle.iter().sum::<i128>() + flow.open.iter().map(|&i| e.fixed[i]).sum::<i128>();
        let mut bound = total - flow.open.iter().zip(&price).map(|(&i, p)| p * e.capacity[i]).sum::<i128>();
        let mut demand = self.idle.clone();
        for (j, list) in served() {
            demand[j] = (0..k).filter(|&a| cost(j, a) != NONE).map(|a| cost(j, a) + e.demand[j] * price[a]).min()?;
            bound += demand[j];
            let first = cost(j, list[0].0);
            let rest: i128 = list.iter().map(|&(a, w)| (cost(j, a) - first) / e.demand[j] * i128::from(w)).sum();
            total += first + rest;
        }
        // Equality proves both sides, whatever went on above.
        (bound == total && price.iter().all(|p| *p >= 0)).then_some((total, demand))
    }

    /// Takes the bound of the prices `u` as the target, so that one node without splits is the whole proof.
    pub fn settle(&mut self, u: &[f64]) {
        let (n, all) = (u.len(), self.exact.fixed.len());
        let prices = Prices { demand: vec![0; n], site: vec![0; all], count: 0, lemma: Vec::new() };
        let mut node = Node { fixed: vec![None; all], u: u.to_vec(), prices };
        self.target = self.bound(&node, self.rounded(u)).0;
        self.write(&mut node);
        self.nodes = 1;
    }

    pub fn run(&mut self, u: Vec<f64>, clock: &Clock) -> Verdict {
        let (n, all) = (self.s.sites.n(), self.exact.fixed.len());
        self.start.clone_from(&u);
        if self.divisor.is_some() && self.plan.is_none() {
            let finer = self.s.best.as_ref().map_or(1, |f| self.finer(f));
            return self.refine(finer);
        }
        let prices = Prices { demand: vec![0; n], site: vec![0; all], count: 0, lemma: Vec::new() };
        let mut stack = vec![Node { fixed: vec![None; all], u, prices }];
        let walk = Walk { tree: self, clock };
        #[cfg(test)]
        let walk = branch::tests::Checked {
            rules: walk,
            view: |_: &Walk, node: &Node| node.fixed.iter().map(|f| f.map_or((0, 1), |v| (i64::from(v), i64::from(v)))).collect(),
        };
        let mut walk = walk;
        match branch::run(&mut walk, &mut stack) {
            End::Closed => Verdict::Closed,
            End::Stopped(why) => why,
            End::Misfit => Verdict::Stopped,
        }
    }

    /// Closes a node, splits it at a site, or finds a reason to stop.
    fn explore(&mut self, node: &mut Node, clock: &Clock) -> branch::Step<Verdict> {
        if clock.over() {
            return branch::Step::Stop(Verdict::Stopped);
        }
        self.nodes += 1;
        let all = self.exact.fixed.len();
        let (value, opened) = self.improve(node, clock);
        if self.nodes == 1 {
            self.start.clone_from(&node.u);
        }
        let mut closed = self.write(node);
        if !closed && value >= self.goal() {
            // Rounding took the last bit away. A few more steps give room.
            self.improve(node, clock);
            closed = self.write(node);
        }
        if !closed {
            // The prices of the plan suit all nodes that contain it.
            let own = self.plan.as_ref().filter(|p| p.0.iter().zip(&node.fixed).all(|(o, f)| f.is_none_or(|f| f == *o)));
            if let Some(demand) = own.map(|p| p.1.clone()) {
                closed = self.put(node, demand);
            }
        }
        if closed {
            return branch::Step::Closed;
        }
        let pick = (0..all)
            .filter(|&i| node.fixed[i].is_none())
            .min_by(|&a, &b| (opened[a] - 0.5).abs().total_cmp(&(opened[b] - 0.5).abs()));
        let Some(i) = pick else {
            // All sites are decided, so the transportation problem has the last word.
            let open: Vec<bool> = node.fixed.iter().map(|f| *f == Some(true)).collect();
            return match self.leaf(node, &open) {
                Verdict::Closed => branch::Step::Closed,
                other => branch::Step::Stop(other),
            };
        };
        let up = opened[i] > 0.5;
        let column = self.s.sites.open[i];
        let before = (0..all).filter(|&k| node.fixed[k].is_some() && self.s.sites.open[k] < column).count();
        self.steps.push(Step::Split(column - before, up));
        branch::Step::Split { column: i, at: 0, up }
    }

    /// What the scale has to be a multiple of for the prices of another flow.
    fn finer(&self, flow: &Flow) -> i128 {
        let unit = self.unit;
        let d = denominator(self.s.sites, flow, unit, false, self.divisor.unwrap_or(1));
        if Some(d) == self.divisor { denominator(self.s.sites, flow, unit, true, d) } else { d }
    }

    fn refine(&self, d: i128) -> Verdict {
        if Some(d) == self.divisor { Verdict::Stopped } else { Verdict::Finer(d) }
    }

    /// Closes a node without free sites by the prices of the transportation problem.
    fn leaf(&mut self, node: &mut Node, open: &[bool]) -> Verdict {
        let sites = self.s.sites;
        let all = open.len();
        let before = self.s.value;
        if self.s.evaluate(open).0 < before {
            return Verdict::Better;
        }
        let list: Vec<usize> = (0..all).filter(|&i| open[i]).collect();
        if let Some(mut flow) = sites.ship(&list, &self.s.zero, &self.s.clock) {
            for (j, u) in node.u.iter_mut().enumerate().filter(|e| sites.demand[e.0] > 0) {
                *u = flow.open.iter().enumerate().map(|(a, &i)| sites.unit[j * all + i] + flow.price[a]).fold(f64::INFINITY, f64::min);
            }
            if self.write(node) {
                return Verdict::Closed;
            }
            if self.divisor.is_none() {
                return Verdict::Stopped;
            }
            // Almost the same cost as the plan, so only exact prices can tell.
            flow.untangle(sites);
            let Some((cost, demand)) = self.meet(&flow) else { return self.refine(self.finer(&flow)) };
            if cost < self.target {
                self.s.value = flow.cost + list.iter().map(|&i| sites.fixed[i]).sum::<f64>();
                self.s.best = Some(flow);
                return Verdict::Better;
            }
            return if self.put(node, demand) { Verdict::Closed } else { Verdict::Stopped };
        }
        self.flood(node);
        if self.write(node) { Verdict::Closed } else { Verdict::Stopped }
    }

    /// Target without the customers that have no demand, in units of cost.
    fn goal(&self) -> f64 {
        (self.target - self.idle.iter().sum::<i128>()) as f64 / self.exact.factor
    }

    /// Raises all prices until the lack of capacity closes the node.
    fn flood(&self, node: &mut Node) {
        let mut by = 1e-3 * (1.0 + node.u.iter().copied().fold(0.0, f64::max));
        for _ in 0..40 {
            node.u.iter_mut().for_each(|u| *u += by);
            if self.bound(node, self.rounded(&node.u)).0 >= self.target {
                return;
            }
            by *= 2.0;
        }
    }

    /// Improves the multipliers. Returns the bound and how often each site was open.
    fn improve(&mut self, node: &mut Node, clock: &Clock) -> (f64, Vec<f64>) {
        let all = self.exact.fixed.len();
        let room: i128 = (0..all).filter(|&i| node.fixed[i] != Some(false)).map(|i| self.exact.capacity[i]).sum();
        let mut opened = vec![0.5; all];
        if room < self.exact.demand.iter().sum::<i128>() {
            self.flood(node);
            return (f64::INFINITY, opened);
        }
        let goal = self.goal();
        let mut best = (f64::NEG_INFINITY, node.u.clone());
        let mut u = node.u.clone();
        let mut mean = vec![0.0; u.len()];
        let (mut lambda, mut stale) = (if self.nodes == 1 { 1.0 } else { 0.3 }, 0);
        for step in 0..if self.nodes == 1 { 10 * STEPS } else { STEPS } {
            if step % 16 == 0 && clock.over() {
                break;
            }
            let (value, reduced, slack) = self.s.relax(&u, Some(&node.fixed));
            for (o, d) in opened.iter_mut().zip(&reduced) {
                *o = if step == 0 { f64::from(*d <= 0.0) } else { 0.9 * *o + 0.1 * f64::from(*d <= 0.0) };
            }
            if value > best.0 {
                stale = if value > best.0 + 1e-5 * value.abs() { 0 } else { stale + 1 };
                best = (value, u.clone());
            } else {
                stale += 1;
            }
            if best.0 > goal * (1.0 + 1e-9) || lambda < 2e-3 {
                break;
            }
            if stale >= 10 {
                stale = 0;
                lambda *= 0.6;
                u.clone_from(&best.1);
            }
            for (m, g) in mean.iter_mut().zip(&slack) {
                *m = if step == 0 { *g } else { 0.3 * g + 0.7 * *m };
            }
            let norm: f64 = mean.iter().map(|g| g * g).sum();
            if norm < 1e-12 {
                break;
            }
            let length = lambda * (goal * 1.001 - value).max(1e-6 * goal.abs()) / norm;
            for (v, g) in u.iter_mut().zip(&mean) {
                *v = (*v + length * g).max(0.0);
            }
        }
        node.u = best.1;
        (best.0, opened)
    }

    fn rounded(&self, u: &[f64]) -> Vec<i128> {
        let e = &self.exact;
        u.iter().zip(&e.demand).zip(&self.idle).map(|((u, &d), idle)| (u * d as f64 * e.factor).round() as i128 + idle).collect()
    }

    /// Exact bound of the demand prices, the reduced cost of the free sites, and all prices.
    fn bound(&self, node: &Node, demand: Vec<i128>) -> (i128, Vec<i128>, Prices) {
        let e = &self.exact;
        let (n, all) = (demand.len(), e.fixed.len());
        let mut bound: i128 = demand.iter().sum();
        let mut prices = Prices { demand, site: vec![0; all], count: 0, lemma: Vec::new() };
        let mut reduced = vec![0; all];
        // Gain per unit of demand, gain and customer.
        let mut gains: Vec<(f64, i128, usize)> = Vec::new();
        for i in 0..all {
            gains.clear();
            for j in 0..n {
                let c = e.share[j * all + i];
                if c != NONE && prices.demand[j] > c {
                    let g = prices.demand[j] - c;
                    gains.push((g as f64 / e.demand[j] as f64, g, j));
                }
            }
            if node.fixed[i] == Some(false) {
                prices.site[i] = gains.iter().map(|g| (g.1 + e.demand[g.2] - 1) / e.demand[g.2]).max().unwrap_or(0);
                continue;
            }
            gains.sort_unstable_by(|a, b| b.0.total_cmp(&a.0));
            // The ratios are rounded, so neighbors may still have to change places.
            for k in 1..gains.len() {
                let mut at = k;
                while at > 0 && gains[at].1 * e.demand[gains[at - 1].2] > gains[at - 1].1 * e.demand[gains[at].2] {
                    gains.swap(at - 1, at);
                    at -= 1;
                }
            }
            let mut room = e.capacity[i];
            for g in &gains {
                room -= e.demand[g.2];
                if room < 0 {
                    // The best price is this ratio, and among integers one of its neighbors.
                    let low = g.1 / e.demand[g.2];
                    let loss = |p: i128| p * e.capacity[i] + gains.iter().map(|g| (g.1 - p * e.demand[g.2]).max(0)).sum::<i128>();
                    prices.site[i] = if g.1 % e.demand[g.2] != 0 && loss(low + 1) < loss(low) { low + 1 } else { low };
                    break;
                }
            }
            let mut r = e.fixed[i] - prices.site[i] * e.capacity[i];
            for &(_, g, j) in &gains {
                let w = g - prices.site[i] * e.demand[j];
                if w > 0 {
                    r -= w;
                    prices.lemma.push(((j * all + i) as u32, w));
                }
            }
            if node.fixed[i].is_some() {
                bound += r;
            } else {
                reduced[i] = r;
            }
        }
        let missing = self.s.sites.least.saturating_sub(node.fixed.iter().filter(|f| **f == Some(true)).count());
        let mut free: Vec<i128> = (0..all).filter(|&i| node.fixed[i].is_none()).map(|i| reduced[i]).collect();
        free.sort_unstable();
        prices.count = if missing > 0 { free.get(missing - 1).map_or(0, |&r| r.max(0)) } else { 0 };
        bound += prices.count * missing as i128;
        for i in (0..all).filter(|&i| node.fixed[i].is_none()) {
            reduced[i] -= prices.count;
            bound += reduced[i].min(0);
        }
        prices.lemma.sort_unstable();
        (bound, reduced, prices)
    }

    /// Writes the prices of the node. True if they close it, otherwise sites may get decided.
    fn write(&mut self, node: &mut Node) -> bool {
        self.put(node, self.rounded(&node.u))
    }

    fn put(&mut self, node: &mut Node, demand: Vec<i128>) -> bool {
        let (bound, reduced, prices) = self.bound(node, demand);
        let mut change = Vec::new();
        let old = std::mem::replace(&mut node.prices, prices);
        let new = &node.prices;
        change.extend((0..old.demand.len()).map(|j| (Row::Demand(j), new.demand[j] - old.demand[j])));
        change.extend((0..old.site.len()).map(|i| (Row::Site(i), old.site[i] - new.site[i])));
        change.push((Row::Count, new.count - old.count));
        let (mut a, mut b) = (old.lemma.iter().peekable(), new.lemma.iter().peekable());
        loop {
            let pair = match (a.peek(), b.peek()) {
                (None, None) => break,
                (Some(x), Some(y)) => x.0.min(y.0),
                (Some(x), None) => x.0,
                (None, Some(y)) => y.0,
            };
            let before = a.next_if(|e| e.0 == pair).map_or(0, |e| e.1);
            let after = b.next_if(|e| e.0 == pair).map_or(0, |e| e.1);
            let slot = &mut self.lemma[pair as usize];
            if *slot == u32::MAX {
                *slot = self.pairs.len() as u32;
                let all = self.exact.fixed.len();
                self.pairs.push((pair as usize / all, pair as usize % all));
            }
            change.push((Row::Lemma(*slot), after - before));
        }
        change.retain(|e| e.1 != 0);
        self.steps.push(Step::Price(change));
        let gap = self.target - bound;
        if gap <= 0 {
            return true;
        }
        for (f, r) in node.fixed.iter_mut().zip(reduced) {
            if f.is_none() && r.abs() >= gap {
                *f = Some(r < 0);
            }
        }
        false
    }

    /// The evidence, once the tree is closed. Settled sites are replayed for the places of the splits.
    /// `ratio` turns a price of a site into one of its row in the integral model.
    pub fn certificate(&self, rows: usize, scale: i128, ratio: &[i64]) -> Value {
        let sites = self.s.sites;
        let all = sites.open.len();
        let pairs = self.pairs.iter()
            .map(|&(k, i)| Cut::strong(sites.open[i], self.columns[k * all + i] as usize, sites.rows[i], sites.demand_rows[k]));
        let cuts: Vec<Cut> = std::iter::once(self.count(ratio)).chain(pairs).collect();
        let forms: Vec<&Vec<(usize, i64)>> = cuts.iter().map(|c| &c.row).collect();
        let lemmas: Vec<Value> = cuts.iter().enumerate().map(|(f, c)| json!([f, c.scale, c.target, super::super::base64(&c.proof)])).collect();
        let mut proof = Vec::new();
        for step in &self.steps {
            match step {
                Step::Price(list) => {
                    let mut list = list.iter().map(|&(row, d)| {
                        let (row, d) = match row {
                            Row::Demand(j) => (sites.demand_rows[j], d),
                            Row::Site(i) => (sites.rows[i], d * i128::from(ratio[i])),
                            Row::Count => (rows, d),
                            Row::Lemma(k) => (rows + 1 + k as usize, d),
                        };
                        (row, d)
                    }).collect::<Vec<_>>();
                    list.sort_unstable();
                    change(&mut proof, &list);
                }
                Step::Split(place, up) => natural(&mut proof, 3 + 2 * *place as u64 + u64::from(*up)),
            }
        }
        // Many readers of JSON would round longer numbers.
        let number = |v: i128| i64::try_from(v).map_or_else(|_| json!(v.to_string()), |v| json!(v));
        json!({"scale": number(scale), "target": number(self.target), "forms": forms, "lemmas": lemmas, "proof": super::super::base64(&proof)})
    }

    /// At least `least` sites open, since fewer are too small for the demand.
    fn count(&self, ratio: &[i64]) -> Cut {
        let sites = self.s.sites;
        let mut size = sites.capacity.clone();
        size.sort_unstable_by(|a, b| b.cmp(a));
        let scale = size.get(sites.least.wrapping_sub(1)).copied().unwrap_or(1).max(1);
        let target = sites.demand.iter().sum::<i64>() + size.iter().map(|&q| (scale - q).min(0)).sum::<i64>();
        let mut list: Vec<(usize, i64)> = sites.demand_rows.iter().zip(&sites.demand).filter(|p| *p.1 > 0).map(|(&r, &d)| (r, d)).collect();
        list.extend(sites.rows.iter().zip(ratio).map(|(&r, &k)| (r, -k)));
        list.sort_unstable();
        let mut proof = Vec::new();
        change(&mut proof, &list);
        Cut { row: sites.open.iter().map(|&j| (j, 1)).collect(), low: sites.least as i64, scale, target, proof }
    }

    pub fn lemmas(&self) -> usize {
        self.pairs.len()
    }

    /// Multipliers of the root, a good start for the next tree.
    pub fn root(&self) -> Vec<f64> {
        self.start.clone()
    }

    /// The bound that the closed tree proves.
    pub fn proved(&self) -> f64 {
        self.target as f64 / self.exact.factor
    }
}
