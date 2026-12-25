//! Lagrangian branch and bound over the open sites that writes a priced tree.
//!
//! The rows `share <= open` join the model as lemmas. With them, a price `u` per unit of
//! demand gives row prices that prove the whole Lagrangian bound, integrality of the sites
//! included: the critical price of a site's knapsack goes to its capacity row, and what a
//! share still gains goes to its lemma. No linear program is solved. Nodes improve `u` by
//! subgradient steps with averaged directions (Volume, Barahona and Anbil 2000), and leaves
//! take it from the transportation problem (Beasley 1988).
use super::super::certify::{change, natural, Cut};
use super::Search;
use crate::{mps::Model, util::Clock};
use serde_json::{json, Value};

const STEPS: usize = 150;
/// Relative distance to the cost of the plan at which the proof stops.
const SLACK: f64 = 1e-7;

/// Integral data in the scale of the certificate.
struct Exact {
    /// Cost of a site and of a share by customer and site, or `NONE`.
    fixed: Vec<i64>,
    share: Vec<i64>,
    demand: Vec<i64>,
    capacity: Vec<i64>,
    factor: f64,
}

const NONE: i64 = i64::MAX;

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
    demand: Vec<i64>,
    site: Vec<i64>,
    count: i64,
    lemma: Vec<(u32, i64)>,
}

pub struct Tree<'a, 'b> {
    s: &'a mut Search<'b>,
    exact: Exact,
    target: i64,
    /// Lemma of a pair of customer and site, or `u32::MAX`.
    lemma: Vec<u32>,
    pairs: Vec<(usize, usize)>,
    columns: Vec<u32>,
    /// Cost of the customers without demand. It is part of the target.
    idle: Vec<i64>,
    steps: Vec<Step>,
    start: Vec<f64>,
    pub nodes: usize,
}

/// Steps keep whole prices until all lemmas are known, because rows are numbered by then only.
enum Step {
    Price(Vec<(Row, i64)>),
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
    Stopped,
}

impl<'a, 'b> Tree<'a, 'b> {
    /// `unit` makes all costs integral.
    pub fn new(s: &'a mut Search<'b>, model: &Model, unit: f64, scale: i64) -> Self {
        let sites = s.sites;
        let whole = |c: f64| (c * unit).round() as i64 * scale;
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
            demand: sites.demand.clone(),
            capacity: sites.capacity.clone(),
            factor,
        };
        let idle: Vec<i64> = sites.arcs.iter().zip(&sites.demand)
            .map(|(arcs, &d)| if d > 0 { 0 } else { arcs.iter().map(|a| whole(a.2)).min().unwrap_or(0) })
            .collect();
        let goal = s.value - s.value.abs() * SLACK;
        Self {
            lemma: vec![u32::MAX; sites.n() * all], pairs: Vec::new(), columns, steps: Vec::new(), start: Vec::new(), nodes: 0,
            target: (goal * factor).floor() as i64 + idle.iter().sum::<i64>(), idle, s, exact,
        }
    }

    pub fn run(&mut self, u: Vec<f64>, clock: &Clock) -> Verdict {
        let (n, all) = (self.s.sites.n(), self.exact.fixed.len());
        let prices = Prices { demand: vec![0; n], site: vec![0; all], count: 0, lemma: Vec::new() };
        let mut stack = vec![Node { fixed: vec![None; all], u, prices }];
        while let Some(mut node) = stack.pop() {
            if clock.over() {
                return Verdict::Stopped;
            }
            self.nodes += 1;
            let (value, opened) = self.improve(&mut node, clock);
            if self.nodes == 1 {
                self.start.clone_from(&node.u);
            }
            let mut closed = self.write(&mut node);
            if !closed && value >= self.goal() {
                // Rounding took the last bit away. A few more steps give room.
                self.improve(&mut node, clock);
                closed = self.write(&mut node);
            }
            if closed {
                continue;
            }
            let pick = (0..all)
                .filter(|&i| node.fixed[i].is_none())
                .min_by(|&a, &b| (opened[a] - 0.5).abs().total_cmp(&(opened[b] - 0.5).abs()));
            let Some(i) = pick else {
                // All sites are decided, so the transportation problem has the last word.
                let open: Vec<bool> = node.fixed.iter().map(|f| *f == Some(true)).collect();
                match self.leaf(&mut node, &open) {
                    Some(true) => continue,
                    Some(false) => return Verdict::Better,
                    None => return Verdict::Stopped,
                }
            };
            let up = opened[i] > 0.5;
            let column = self.s.sites.open[i];
            let before = (0..all).filter(|&k| node.fixed[k].is_some() && self.s.sites.open[k] < column).count();
            self.steps.push(Step::Split(column - before, up));
            let mut other = node.clone();
            other.fixed[i] = Some(!up);
            node.fixed[i] = Some(up);
            stack.push(other);
            stack.push(node);
        }
        Verdict::Closed
    }

    /// Whether the exact prices of the transportation problem close a node without free sites.
    fn leaf(&mut self, node: &mut Node, open: &[bool]) -> Option<bool> {
        let sites = self.s.sites;
        let all = open.len();
        let before = self.s.value;
        if self.s.evaluate(open).0 < before {
            return Some(false);
        }
        let list: Vec<usize> = (0..all).filter(|&i| open[i]).collect();
        if let Some(flow) = sites.ship(&list, &self.s.zero, &self.s.clock) {
            for (j, u) in node.u.iter_mut().enumerate().filter(|e| sites.demand[e.0] > 0) {
                *u = flow.open.iter().enumerate().map(|(a, &i)| sites.unit[j * all + i] + flow.price[a]).fold(f64::INFINITY, f64::min);
            }
            return self.write(node).then_some(true);
        }
        self.flood(node);
        self.write(node).then_some(true)
    }

    /// Target without the customers that have no demand, in units of cost.
    fn goal(&self) -> f64 {
        (self.target - self.idle.iter().sum::<i64>()) as f64 / self.exact.factor
    }

    /// Raises all prices until the lack of capacity closes the node.
    fn flood(&self, node: &mut Node) {
        let mut by = 1e-3 * (1.0 + node.u.iter().copied().fold(0.0, f64::max));
        for _ in 0..40 {
            node.u.iter_mut().for_each(|u| *u += by);
            if self.bound(node).0 >= self.target {
                return;
            }
            by *= 2.0;
        }
    }

    /// Improves the multipliers. Returns the bound and how often each site was open.
    fn improve(&mut self, node: &mut Node, clock: &Clock) -> (f64, Vec<f64>) {
        let all = self.exact.fixed.len();
        let room: i64 = (0..all).filter(|&i| node.fixed[i] != Some(false)).map(|i| self.exact.capacity[i]).sum();
        let mut opened = vec![0.5; all];
        if room < self.exact.demand.iter().sum() {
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

    /// Exact bound of the multipliers, the reduced cost of the free sites, and the prices.
    fn bound(&self, node: &Node) -> (i64, Vec<i64>, Prices) {
        let e = &self.exact;
        let (n, all) = (node.u.len(), e.fixed.len());
        let demand: Vec<i64> = node.u.iter().zip(&e.demand).zip(&self.idle).map(|((u, &d), idle)| (u * d as f64 * e.factor).round() as i64 + idle).collect();
        let mut bound: i64 = demand.iter().sum();
        let mut prices = Prices { demand, site: vec![0; all], count: 0, lemma: Vec::new() };
        let mut reduced = vec![0; all];
        let mut gains: Vec<(f64, i64, usize)> = Vec::new();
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
            let mut room = e.capacity[i];
            for g in &gains {
                room -= e.demand[g.2];
                if room < 0 {
                    prices.site[i] = g.0.floor() as i64;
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
        let mut free: Vec<i64> = (0..all).filter(|&i| node.fixed[i].is_none()).map(|i| reduced[i]).collect();
        free.sort_unstable();
        prices.count = if missing > 0 { free.get(missing - 1).map_or(0, |&r| r.max(0)) } else { 0 };
        bound += prices.count * missing as i64;
        for i in (0..all).filter(|&i| node.fixed[i].is_none()) {
            reduced[i] -= prices.count;
            bound += reduced[i].min(0);
        }
        prices.lemma.sort_unstable();
        (bound, reduced, prices)
    }

    /// Writes the prices of the node. True if they close it, otherwise sites may get decided.
    fn write(&mut self, node: &mut Node) -> bool {
        let (bound, reduced, prices) = self.bound(node);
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
    pub fn certificate(&self, rows: usize, scale: i64, ratio: &[i64]) -> Value {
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
                    let mut list: Vec<(usize, i64)> = list.iter().map(|&(row, d)| match row {
                        Row::Demand(j) => (sites.demand_rows[j], d),
                        Row::Site(i) => (sites.rows[i], d * ratio[i]),
                        Row::Count => (rows, d),
                        Row::Lemma(k) => (rows + 1 + k as usize, d),
                    }).collect();
                    list.sort_unstable();
                    change(&mut proof, &list);
                }
                Step::Split(place, up) => natural(&mut proof, 3 + 2 * *place as u64 + u64::from(*up)),
            }
        }
        json!({"scale": scale, "target": self.target, "forms": forms, "lemmas": lemmas, "proof": super::super::base64(&proof)})
    }

    /// At least `least` sites open, since fewer are too small for the demand.
    fn count(&self, ratio: &[i64]) -> Cut {
        let (sites, e) = (self.s.sites, &self.exact);
        let mut size = e.capacity.clone();
        size.sort_unstable_by(|a, b| b.cmp(a));
        let scale = size.get(sites.least.wrapping_sub(1)).copied().unwrap_or(1).max(1);
        let target = e.demand.iter().sum::<i64>() + size.iter().map(|&q| (scale - q).min(0)).sum::<i64>();
        let mut list: Vec<(usize, i64)> = sites.demand_rows.iter().zip(&e.demand).filter(|p| *p.1 > 0).map(|(&r, &d)| (r, d)).collect();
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
