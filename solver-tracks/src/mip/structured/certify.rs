//! Branch and bound over a program with columns in [0, 1] that writes a priced tree, the evidence of `tools/tracks/check/tree.py`.
//!
//! The relaxation runs in floating point. Its prices are rounded to integers and
//! everything that the certificate claims is computed again in exact arithmetic:
//! the bound of a node, the columns that its reduced costs settle, and the sides
//! that are left. A node therefore closes here exactly if it closes in the checker.
//! Branching follows pseudo costs that start from a few dual simplex steps
//! (Achterberg, Koch, Martin, "Branching rules revisited", 2005).
//!
//! Rows that the relaxation misses join the root as lemmas, each with a proof of its own.
use super::{
    decimal_scale,
    lp::{Lp, Status},
};
use super::super::branch::{self, End, Rules, Step};
use super::advice::{Net, FACTS};
use crate::{mps::Model, util::Clock, Context};
use serde_json::{json, Value};

/// Columns whose loss is measured per node, and the dual steps for each.
const TRIALS: usize = 8;
const STEPS: usize = 25;

pub enum Verdict {
    /// The certificate is complete.
    Closed,
    /// A feasible point below the target.
    Better(Vec<bool>),
    /// The time is over, `run` may go on later.
    Paused,
    /// Rounding spoiled a node, or the certificate is too long.
    Lost,
}

/// `row x >= low` for all feasible points, by a priced tree whose cost is the row.
pub struct Cut {
    pub row: Vec<(usize, i64)>,
    pub low: i64,
    pub scale: i64,
    pub target: i64,
    pub proof: Vec<u8>,
}

impl Cut {
    /// `share <= open`, where `capacity` ties the shares of a site to its opening and the shares of
    /// a customer add up to one in row `demand`. Coefficients of the site's row are integers from one on.
    pub fn strong(open: usize, share: usize, capacity: usize, demand: usize) -> Self {
        let mut proof = Vec::new();
        natural(&mut proof, 3 + 2 * open as u64);
        for row in [capacity, demand] {
            price_one(&mut proof, row, -1);
        }
        Self { row: vec![(open, 1), (share, -1)], low: 0, scale: 1, target: 0, proof }
    }
}

/// Writes changes `(row, by)`, sorted by row.
pub fn change<T: Into<i128> + Copy>(proof: &mut Vec<u8>, list: &[(usize, T)]) {
    natural(proof, 1);
    natural(proof, list.len() as u64);
    let mut next = 0;
    for &(row, by) in list {
        natural(proof, (row - next) as u64);
        integer(proof, by);
        next = row + 1;
    }
}

fn price_one(proof: &mut Vec<u8>, row: usize, by: i64) {
    change(proof, &[(row, by)]);
}

struct Column {
    cost: i64,
    whole: bool,
    rows: Vec<(u32, i64)>,
}

#[derive(Clone)]
struct Node {
    lp: Lp,
    /// Columns in the order of the checker.
    open: Vec<u32>,
    fixed: Vec<(u32, bool)>,
    sides: Vec<[Option<i64>; 2]>,
    paid: i64,
    prices: Vec<i64>,
    depth: u32,
    /// Column, direction, distance and value of the parent, for the pseudo costs.
    from: Option<(usize, usize, f64, f64)>,
}

pub struct Certifier {
    columns: Vec<Column>,
    /// Integral units per unit of cost.
    unit: f64,
    scale: i64,
    target: i64,
    /// Price of an integral row per price of its row in the relaxation.
    back: Vec<f64>,
    /// Place of a column in the relaxation.
    place: Vec<u32>,
    stack: Vec<Node>,
    proof: Vec<u8>,
    most: usize,
    /// Sum and number of losses per unit, down and up.
    loss: Vec<[(f64, u32); 2]>,
    pub nodes: u64,
    /// Share of the tree that is closed, with half of a node in each child.
    pub share: f64,
    reduced: Vec<i64>,
    /// Sides of all rows before any column is settled.
    whole: Vec<[Option<i64>; 2]>,
    cuts: Vec<Cut>,
    /// Bound of the root with the cuts, in integral units.
    floor: f64,
    /// All columns and thereby all costs are integral.
    pure: bool,
    /// Picks the columns to split instead of trial solves.
    pub advice: Option<&'static Net>,
    #[cfg(feature = "learn")]
    logged: usize,
}

pub fn natural(out: &mut Vec<u8>, v: u64) {
    long(out, v.into());
}

fn long(out: &mut Vec<u8>, mut v: u128) {
    while v > 127 {
        out.push(v as u8 | 128);
        v >>= 7;
    }
    out.push(v as u8);
}

pub fn integer(out: &mut Vec<u8>, v: impl Into<i128>) {
    let v = v.into();
    long(out, ((v << 1) ^ (v >> 127)) as u128);
}

fn gcd(a: i64, b: i64) -> i64 {
    if b == 0 { a.abs() } else { gcd(b, a % b) }
}

impl Certifier {
    /// Wants to show that no point costs less than `value`, by the prices of the root as a start.
    /// `None` if the data are no short decimals or too large for the exact sums.
    pub fn new(model: &Model, value: f64, prices: &[f64], most: usize) -> Option<Self> {
        let n = model.cost.len();
        let unit = decimal_scale(model.cost.iter().copied())?;
        let mut columns: Vec<Column> =
            model.cost.iter().zip(&model.integer).map(|(c, &whole)| Column { cost: (c * unit).round() as i64, whole, rows: Vec::new() }).collect();
        if (0..n).any(|j| model.lower[j] != 0.0 || model.upper[j] != 1.0) {
            return None;
        }
        let pure = model.integer.iter().all(|&w| w);
        let mut sides = Vec::with_capacity(model.rows.len());
        let mut size = 1.0f64;
        let mut multiple = Vec::with_capacity(model.rows.len());
        for (i, row) in model.rows.iter().enumerate() {
            let ends = [model.row_lower[i], model.row_upper[i]];
            let s = decimal_scale(row.iter().map(|e| e.1).chain(ends.into_iter().filter(|v| v.is_finite())))?;
            for &(j, a) in row {
                columns[j].rows.push((i as u32, (a * s).round() as i64));
                size = size.max((a * s).abs());
            }
            sides.push(ends.map(|v| v.is_finite().then(|| (v * s).round() as i64)));
            size = ends.iter().filter(|v| v.is_finite()).fold(size, |m, v| m.max((v * s).abs()));
            multiple.push(s);
        }
        let step = columns.iter().fold(0, |g, c| gcd(g, c.cost)).max(1);
        // Rounding a price by half a step moves the bound by at most half of the largest side per row.
        let bits = if pure { 12 } else { 20 } + (size / 16.0).max(1.0).log2().ceil() as u32;
        let paid: f64 = columns.iter().map(|c| c.cost.abs() as f64).sum();
        let room = (1e17 / paid.max(1.0)).log2().floor();
        if room < 0.0 {
            return None;
        }
        let scale = 1i64 << bits.min(if pure { 24 } else { 32 }).min(room as u32);
        if size * paid * scale as f64 > 1e24 {
            return None;
        }
        // Without integral costs the bound stops just below the value.
        let target = if pure {
            scale * ((value * unit).round() as i64 - step) + 1
        } else {
            ((value - value.abs() * SLACK) * unit * scale as f64).floor() as i64
        };
        let start = prices.iter().zip(&multiple).map(|(y, s)| (y * unit / s * scale as f64).round() as i64).collect();
        let mut c = Self {
            columns, unit, scale, target, back: Vec::new(), place: vec![u32::MAX; n], stack: Vec::new(), proof: Vec::new(),
            advice: None,
            #[cfg(feature = "learn")]
            logged: 0,
            most, loss: vec![[(0.0, 0); 2]; n], nodes: 0, share: 0.0, reduced: Vec::new(), whole: sides.clone(),
            cuts: Vec::new(), floor: f64::NEG_INFINITY, pure,
        };
        c.root(start, sides)?;
        Some(c)
    }

    /// Settles what the first prices decide and builds the relaxation over the rest.
    fn root(&mut self, mut prices: Vec<i64>, sides: Vec<[Option<i64>; 2]>) -> Option<()> {
        let m = sides.len();
        let lp = Lp::new(vec![], vec![], vec![], vec![], &[]);
        let open = (0..self.columns.len() as u32).collect();
        let mut node = Node { lp, open, fixed: vec![], sides, paid: 0, prices: vec![0; m], depth: 0, from: None };
        for (y, side) in prices.iter_mut().zip(&node.sides) {
            if side[usize::from(*y < 0)].is_none() {
                *y = 0;
            }
        }
        if self.price(&mut node, prices)? {
            self.share = 1.0;
            return Some(());
        }
        // Rows of the relaxation are at most their side or equal to it.
        let mut size = vec![0i64; m];
        for &j in &node.open {
            for &(i, a) in &self.columns[j as usize].rows {
                size[i as usize] = size[i as usize].max(a.abs());
            }
        }
        let mut turn = vec![0.0; m];
        let (mut rhs, mut equal) = (Vec::with_capacity(m), Vec::with_capacity(m));
        for (i, side) in node.sides.iter().enumerate() {
            let s = 1.0 / size[i].max(1) as f64;
            let (sign, end) = match *side {
                [Some(a), Some(b)] if a == b => (1.0, a),
                [None, Some(b)] => (1.0, b),
                [Some(a), None] => (-1.0, a),
                _ => return None,
            };
            turn[i] = sign * s;
            rhs.push(sign * s * end as f64);
            equal.push(side[0].is_some() && side[1].is_some());
        }
        let columns: Vec<Vec<(usize, f64)>> = node.open.iter()
            .map(|&j| self.columns[j as usize].rows.iter().map(|&(i, a)| (i as usize, a as f64 * turn[i as usize])).collect())
            .collect();
        let cost = node.open.iter().map(|&j| self.columns[j as usize].cost as f64).collect();
        for (k, &j) in node.open.iter().enumerate() {
            self.place[j as usize] = k as u32;
        }
        node.lp = Lp::new(columns, cost, vec![1.0; node.open.len()], rhs, &equal);
        self.back = turn;
        self.stack.push(node);
        Some(())
    }

    /// Solves the root again and again with the rows that `separate` finds for its point, which has
    /// a value for every column. Rows with a price in the end stay, up to `most` in all.
    /// `known` are rows from an earlier attempt.
    pub fn cut(&mut self, most: usize, known: Vec<Cut>, clock: &Clock, mut separate: impl FnMut(&[f64]) -> Vec<Cut>) {
        let Some(mut node) = self.stack.pop() else { return };
        let old = self.back.len();
        let mut lp = node.lp.clone();
        let rows: Vec<_> = known.iter().map(|c| self.relaxed(&node, c)).collect();
        lp.add(&rows);
        let mut found = known;
        let (mut last, mut idle) = (f64::NEG_INFINITY, 0);
        while !clock.over() {
            if lp.solve(self.cutoff(&node) + self.shift(&node), 20_000, clock) != Status::Optimal {
                break;
            }
            // Little progress several times in a row means that the tree does the rest better.
            idle = if lp.value > last + 1e-3 * (self.cutoff(&node) - last).abs() { 0 } else { idle + 1 };
            last = lp.value;
            self.floor = last - self.shift(&node) + node.paid as f64;
            if idle > 5 {
                break;
            }
            let mut x = vec![0.0; self.columns.len()];
            for &(j, up) in &node.fixed {
                x[j as usize] = f64::from(up);
            }
            let point = lp.x();
            for (j, &k) in self.place.iter().enumerate() {
                if k != u32::MAX {
                    x[j] = point[k as usize];
                }
            }
            let mut cuts = separate(&x);
            cuts.truncate(most.saturating_mul(2).saturating_sub(old + found.len()));
            if cuts.is_empty() {
                break;
            }
            let rows: Vec<_> = cuts.iter().map(|c| self.relaxed(&node, c)).collect();
            lp.add(&rows);
            found.extend(cuts);
        }
        let prices = lp.prices();
        let mut kept: Vec<(f64, Cut)> = found.into_iter().zip(&prices[old..]).map(|(c, y)| (y.abs(), c)).filter(|e| e.0 > 1e-9).collect();
        kept.sort_by(|a, b| b.0.total_cmp(&a.0));
        kept.truncate(most.saturating_sub(old));
        let rows: Vec<_> = kept.iter().map(|e| self.relaxed(&node, &e.1)).collect();
        node.lp.add(&rows);
        for (_, cut) in kept {
            let r = self.whole.len();
            let mut low = cut.low;
            for &(j, a) in &cut.row {
                self.columns[j].rows.push((r as u32, a));
                low -= node.fixed.iter().filter(|f| f.1 && f.0 as usize == j).count() as i64 * a;
            }
            self.whole.push([Some(cut.low), None]);
            node.sides.push([Some(low), None]);
            node.prices.push(0);
            self.back.push(-1.0);
            self.cuts.push(cut);
        }
        self.stack.push(node);
    }

    /// The cut as `row <= side` over the columns of the relaxation.
    fn relaxed(&self, node: &Node, cut: &Cut) -> (Vec<(usize, f64)>, f64) {
        let mut side = -cut.low;
        let mut row = Vec::with_capacity(cut.row.len());
        for &(j, a) in &cut.row {
            match self.place[j] {
                u32::MAX => side += node.fixed.iter().filter(|f| f.1 && f.0 as usize == j).count() as i64 * a,
                k => row.push((k as usize, -a as f64)),
            }
        }
        (row, side as f64)
    }

    fn settle(columns: &[Column], node: &mut Node, j: u32, up: bool) {
        node.fixed.push((j, up));
        if up {
            let c = &columns[j as usize];
            node.paid += c.cost;
            for &(i, a) in &c.rows {
                for end in node.sides[i as usize].iter_mut().flatten() {
                    *end -= a;
                }
            }
        }
    }

    /// Writes new prices, and returns whether they close the node. If not, columns are settled.
    fn price(&mut self, node: &mut Node, prices: Vec<i64>) -> Option<bool> {
        let changed = prices.iter().zip(&node.prices).filter(|(a, b)| a != b).count();
        // Rows may still join at the root, so only the later nodes write whole vectors.
        if changed * 2 > prices.len() && self.nodes > 1 {
            natural(&mut self.proof, 0);
            for (a, b) in prices.iter().zip(&node.prices) {
                integer(&mut self.proof, a - b);
            }
        } else {
            natural(&mut self.proof, 1);
            natural(&mut self.proof, changed as u64);
            let mut next = 0;
            for (i, (a, b)) in prices.iter().zip(&node.prices).enumerate() {
                if a != b {
                    natural(&mut self.proof, (i - next) as u64);
                    integer(&mut self.proof, a - b);
                    next = i + 1;
                }
            }
        }
        node.prices = prices;
        let gap = i64::try_from(i128::from(self.target) - self.value(node)?).ok()?;
        if gap <= 0 {
            return Some(true);
        }
        let open = std::mem::take(&mut node.open);
        for (&j, &r) in open.iter().zip(&self.reduced) {
            if r.abs() >= gap && self.columns[j as usize].whole {
                Self::settle(&self.columns, node, j, r < 0);
                let k = self.place[j as usize];
                if k != u32::MAX {
                    node.lp.fix(k as usize, f64::from(r < 0));
                }
            } else {
                node.open.push(j);
            }
        }
        Some(false)
    }

    /// Exact bound under the prices of the node. Leaves the reduced costs behind.
    fn value(&mut self, node: &Node) -> Option<i128> {
        let mut bound = i128::from(self.scale) * i128::from(node.paid);
        for (&y, side) in node.prices.iter().zip(&node.sides) {
            if y != 0 {
                bound += i128::from(y) * i128::from(side[usize::from(y < 0)]?);
            }
        }
        self.reduced.clear();
        for &j in &node.open {
            let c = &self.columns[j as usize];
            let mut r = i128::from(self.scale) * i128::from(c.cost);
            for &(i, a) in &c.rows {
                r -= i128::from(node.prices[i as usize]) * i128::from(a);
            }
            bound += r.min(0);
            self.reduced.push(i64::try_from(r).ok()?);
        }
        Some(bound)
    }

    fn rounded(&self, node: &Node, prices: &[f64]) -> Vec<i64> {
        let s = self.scale as f64;
        prices.iter().zip(&self.back).zip(&node.sides).map(|((y, back), side)| {
            let v = (y * back * s).round() as i64;
            if side[usize::from(v < 0)].is_none() { 0 } else { v }
        }).collect()
    }

    /// Target of the relaxation of a node, in units of integral cost.
    fn cutoff(&self, node: &Node) -> f64 {
        self.target as f64 / self.scale as f64 - node.paid as f64
    }

    pub fn run(&mut self, clock: &Clock) -> Verdict {
        let mut stack = std::mem::take(&mut self.stack);
        let walk = Walk { certifier: self, clock, last: (0.0, 0.0) };
        #[cfg(test)]
        let walk = branch::tests::Checked {
            rules: walk,
            view: |w: &Walk, node: &Node| {
                let mut out = vec![(0, 1); w.certifier.columns.len()];
                node.fixed.iter().for_each(|&(j, up)| out[j as usize] = (i64::from(up), i64::from(up)));
                assert!(node.open.iter().all(|&j| out[j as usize] == (0, 1)));
                out
            },
        };
        let mut walk = walk;
        let end = branch::run(&mut walk, &mut stack);
        self.stack = stack;
        match end {
            End::Closed => Verdict::Closed,
            End::Stopped(why) => why,
            End::Misfit => Verdict::Lost,
        }
    }

    /// `None` if the relaxation got stuck. New prices are valid steps even then.
    fn explore(&mut self, node: &mut Node, clock: &Clock) -> Option<Next> {
        let mut extra = 0.02;
        for _ in 0..12 {
            // Settled columns leave the relaxation as a constant.
            let shift = self.shift(node);
            let cutoff = self.cutoff(node) + shift + extra;
            let status = node.lp.solve(cutoff, 20_000, clock);
            let prices = match status {
                Status::Stopped => return None,
                Status::Infeasible => node.lp.closing(cutoff + extra),
                _ => node.lp.prices(),
            };
            if let (Some((j, way, away, before)), true) = (node.from.take(), status != Status::Infeasible) {
                let gain = (node.lp.value - before).max(0.0) / away;
                let slot = &mut self.loss[j][way];
                (slot.0, slot.1) = (slot.0 + gain, slot.1 + 1);
            }
            let prices = self.rounded(node, &prices);
            let before = node.open.len();
            let Some(closed) = self.price(node, prices) else {
                self.most = 0;
                return None;
            };
            if closed {
                return Some(Next::Closed);
            }
            if status != Status::Optimal {
                extra *= 4.0;
                continue;
            }
            let x = node.lp.x();
            // Columns that the exact step settled against the relaxed point ask for another solve.
            let moved = node.open.len() < before && node.fixed.iter().any(|&(j, up)| {
                let k = self.place[j as usize];
                k != u32::MAX && (x[k as usize] - f64::from(up)).abs() > 1e-6
            });
            if moved {
                continue;
            }
            return self.choose(node, &x, clock);
        }
        None
    }

    /// Cost of the settled columns that are still part of the relaxation.
    fn shift(&self, node: &Node) -> f64 {
        node.fixed.iter().filter(|f| f.1 && self.place[f.0 as usize] != u32::MAX)
            .map(|f| self.columns[f.0 as usize].cost as f64).sum()
    }

    fn choose(&mut self, node: &mut Node, x: &[f64], clock: &Clock) -> Option<Next> {
        let value = node.lp.value;
        let need = (self.cutoff(node) + self.shift(node) - value).max(1e-6);
        let mut split: Vec<(f64, usize, f64)> = node.open.iter()
            .map(|&j| (j as usize, x[self.place[j as usize] as usize]))
            .filter(|&(j, v)| self.columns[j].whole && v > 1e-6 && v < 1.0 - 1e-6)
            .map(|(j, v)| ((v - 0.5).abs(), j, v))
            .collect();
        if split.is_empty() {
            let mut point = vec![false; self.columns.len()];
            for &(j, up) in &node.fixed {
                point[j as usize] = up;
            }
            for &j in &node.open {
                point[j as usize] = x[self.place[j as usize] as usize] > 0.5;
            }
            // With shares the caller has to find out what the open sites are worth.
            return (!self.pure || self.feasible(&point)).then_some(Next::Better(point));
        }
        split.sort_by(|a, b| a.0.total_cmp(&b.0).then(a.1.cmp(&b.1)));
        let mean = [0, 1].map(|w| {
            let (s, k) = self.loss.iter().filter(|l| l[w].1 > 0).fold((0.0, 0u32), |t, l| (t.0 + l[w].0 / f64::from(l[w].1), t.1 + 1));
            if k == 0 { 1.0 } else { s / f64::from(k) }
        });
        let guess = |loss: &[(f64, u32); 2], v: f64| {
            let per = |w: usize| if loss[w].1 == 0 { mean[w] } else { loss[w].0 / f64::from(loss[w].1) };
            score(per(0) * v, per(1) * (1.0 - v), need)
        };
        #[cfg(feature = "learn")]
        self.log(node, &split, &mean, need, clock);
        if let Some(net) = self.advice {
            let best = self.facts(node, &split, &mean, need).iter().zip(&split).map(|(f, &(_, j, v))| {
                let [down, up] = net.gains(f);
                (score(down * need, up * need, need), j, v)
            }).max_by(|a, b| a.0.total_cmp(&b.0).then(b.1.cmp(&a.1)))?;
            return Some(Next::Split(best.1, best.2, value));
        }
        let mut order: Vec<(f64, usize, f64)> = split.iter().map(|&(_, j, v)| (guess(&self.loss[j], v), j, v)).collect();
        order.sort_by(|a, b| b.0.total_cmp(&a.0).then(a.1.cmp(&b.1)));
        let mut best = (f64::NEG_INFINITY, order[0].1, order[0].2);
        let mut trials = 0;
        for &(g, j, v) in &order {
            let sure = self.loss[j][0].1.min(self.loss[j][1].1) >= 4;
            if sure || trials >= TRIALS {
                if g > best.0 {
                    best = (g, j, v);
                }
                if trials >= TRIALS {
                    break;
                }
                continue;
            }
            trials += 1;
            let k = self.place[j] as usize;
            let mut gain = [0.0; 2];
            for (w, g) in gain.iter_mut().enumerate() {
                let mut lp = node.lp.clone();
                lp.fix(k, w as f64);
                let status = lp.solve(value + need, STEPS, clock);
                *g = if status == Status::Infeasible { need } else { (lp.value - value).clamp(0.0, need) };
                let away = if w == 0 { v } else { 1.0 - v };
                let slot = &mut self.loss[j][w];
                (slot.0, slot.1) = (slot.0 + *g / away, slot.1 + 1);
            }
            let s = score(gain[0], gain[1], need);
            if s > best.0 {
                best = (s, j, v);
            }
        }
        Some(Next::Split(best.1, best.2, value))
    }

    /// Numbers without a unit about each column that may be split.
    fn facts(&self, node: &Node, split: &[(f64, usize, f64)], mean: &[f64; 2], need: f64) -> Vec<[f64; FACTS]> {
        let mut busy = vec![0u32; node.sides.len()];
        for &(_, j, _) in split {
            self.columns[j].rows.iter().for_each(|r| busy[r.0 as usize] += 1);
        }
        let unit = self.scale as f64;
        let many = (split.len() as f64).ln();
        split.iter().map(|&(_, j, v)| {
            let c = &self.columns[j];
            let loss = &self.loss[j];
            let per = [0, 1].map(|w| if loss[w].1 == 0 { mean[w] } else { loss[w].0 / f64::from(loss[w].1) });
            let part = |x: f64| (x / need).min(4.0) / 4.0;
            let (mut live, mut priced, mut top, mut total, mut low, mut sum, mut lone) = (0.0f64, 0.0f64, 0.0f64, 0.0f64, f64::INFINITY, 0.0, 0.0);
            for &(i, a) in &c.rows {
                let i = i as usize;
                if node.sides[i].iter().all(Option::is_none) {
                    continue;
                }
                live += 1.0;
                let pay = (node.prices[i] as f64 * a as f64 / unit).abs();
                if pay > 1e-9 {
                    priced += 1.0;
                    total += pay;
                    top = top.max(pay);
                    let k = f64::from(busy[i]);
                    low = low.min(k);
                    sum += pay * k;
                    lone += pay / k;
                }
            }
            let total = total.max(1e-9);
            // The point, the average losses so far and how often they were seen, the cost, and the rows that are left:
            // how many, how the prices spread over them, and how many other columns compete for them.
            [
                v, (v - 0.5).abs(), part(per[0] * v), part(per[1] * (1.0 - v)),
                f64::from(loss[0].1.min(8)) / 8.0, f64::from(loss[1].1.min(8)) / 8.0,
                part(c.cost as f64), (1.0 + live).ln(), (1.0 + priced).ln(), top / total,
                if low.is_finite() { (low / 10.0).min(2.0) } else { 0.0 }, (sum / total / 10.0).min(3.0), lone / total, many / 5.0,
            ]
        }).collect()
    }

    /// Writes the facts, the guess of the average losses and the true gains of all columns, to train the network.
    #[cfg(feature = "learn")]
    fn log(&mut self, node: &Node, split: &[(f64, usize, f64)], mean: &[f64; 2], need: f64, clock: &Clock) {
        use std::io::Write;
        const MOST: usize = 40;
        let Ok(path) = std::env::var("OA_LEARN") else { return };
        let every = std::env::var("OA_LEARN_EVERY").ok().and_then(|v| v.parse().ok()).unwrap_or(1);
        if self.nodes % every != 0 || self.logged >= MOST {
            return;
        }
        self.logged += 1;
        let value = node.lp.value;
        let mut text = String::new();
        for (f, &(_, j, _)) in self.facts(node, split, mean, need).iter().zip(split) {
            let gain = [0.0, 1.0].map(|w| {
                let mut lp = node.lp.clone();
                lp.fix(self.place[j] as usize, w);
                let status = lp.solve(value + need, 20_000, clock);
                if status == Status::Infeasible { 1.0 } else { ((lp.value - value) / need).clamp(0.0, 1.0) }
            });
            f.iter().chain(&gain).for_each(|x| text += &format!("{x:.6} "));
            text.push('\n');
        }
        text.push('\n');
        if let Ok(mut file) = std::fs::OpenOptions::new().create(true).append(true).open(path) {
            let _ = file.write_all(text.as_bytes());
        }
    }

    fn feasible(&self, x: &[bool]) -> bool {
        let (mut left, mut paid) = (self.whole.clone(), 0);
        for c in self.columns.iter().zip(x).filter(|e| *e.1).map(|e| e.0) {
            paid += c.cost;
            for &(i, a) in &c.rows {
                for end in left[i as usize].iter_mut().flatten() {
                    *end -= a;
                }
            }
        }
        i128::from(paid) * i128::from(self.scale) < i128::from(self.target)
            && left.iter().all(|s| s[0].is_none_or(|a| a <= 0) && s[1].is_none_or(|b| b >= 0))
    }

    /// The value that the closed tree proves, and the evidence.
    pub fn certificate(&self, offset: f64) -> (Value, f64) {
        let forms: Vec<&Vec<(usize, i64)>> = self.cuts.iter().map(|c| &c.row).collect();
        let lemmas: Vec<Value> = self.cuts.iter().enumerate().map(|(f, c)| json!([f, c.scale, c.target, super::base64(&c.proof)])).collect();
        let tree = json!({"scale": self.scale, "target": self.target, "forms": forms, "lemmas": lemmas, "proof": super::base64(&self.proof)});
        if !self.pure {
            // The checker takes the claim literally, so rounding must not raise it.
            let value = self.target as f64 / self.scale as f64 / self.unit;
            return (tree, offset + value - 1e-14 * value.abs());
        }
        // All costs are multiples of the unit, so the bound may be rounded up.
        let whole = self.target.div_euclid(self.scale) + i64::from(self.target.rem_euclid(self.scale) > 0);
        (tree, offset + whole as f64 / self.unit)
    }
}

/// The search as rules of the common tree search.
struct Walk<'a> {
    certifier: &'a mut Certifier,
    clock: &'a Clock,
    /// Value of the column that splits, and the objective before.
    last: (f64, f64),
}

impl Rules for Walk<'_> {
    type Node = Node;
    type Why = Verdict;

    fn explore(&mut self, node: &mut Node) -> Step<Verdict> {
        let c = &mut *self.certifier;
        if self.clock.over() {
            return Step::Stop(Verdict::Paused);
        }
        if c.proof.len() > c.most {
            return Step::Stop(Verdict::Lost);
        }
        c.nodes += 1;
        match c.explore(node, self.clock) {
            None => Step::Stop(if self.clock.over() && c.most > 0 { Verdict::Paused } else { Verdict::Lost }),
            Some(Next::Closed) => {
                c.share += 0.5f64.powi(node.depth as i32);
                Step::Closed
            }
            Some(Next::Better(x)) => Step::Stop(Verdict::Better(x)),
            Some(Next::Split(j, x, value)) => {
                let place = node.open.iter().position(|&o| o as usize == j).unwrap();
                let up = x > 0.5;
                natural(&mut c.proof, 3 + 2 * place as u64 + u64::from(up));
                self.last = (x, value);
                Step::Split { column: j, at: 0, up }
            }
        }
    }

    fn range(&self, node: &Node, column: usize) -> Option<(i64, i64)> {
        node.open.iter().any(|&o| o as usize == column).then_some((0, 1))
    }

    fn split(&self, mut node: Node, column: usize, _: i64) -> Option<(Node, Node)> {
        let (c, (x, value)) = (&*self.certifier, self.last);
        node.open.retain(|&o| o as usize != column);
        node.depth += 1;
        let part = |mut node: Node, up: bool| {
            Certifier::settle(&c.columns, &mut node, column as u32, up);
            node.lp.fix(c.place[column] as usize, f64::from(up));
            node.from = Some((column, usize::from(up), if up { 1.0 - x } else { x }, value));
            node
        };
        Some((part(node.clone(), false), part(node, true)))
    }
}

enum Next {
    Closed,
    Better(Vec<bool>),
    Split(usize, f64, f64),
}

fn score(down: f64, up: f64, need: f64) -> f64 {
    let (a, b) = (down.min(need), up.min(need));
    a.max(1e-6 * need) * b.max(1e-6 * need)
}

/// Relative distance to the value at which the proof stops if costs are not integral.
const SLACK: f64 = 1e-7;
/// Share of the time limit before a proof may be given up.
const FAIR: f64 = 0.3;

/// Evidence with its bound, and whether that bound is the best value.
pub struct Proof {
    pub tree: Option<(Value, f64)>,
    pub best: bool,
}

/// Tries to prove that `best` is optimal, or finds better points and goes on from them.
/// `cut` may add rows to the root, and `value` is the cost of a point with these integral columns.
/// Gives up early when the share of the tree that is done says that the time is far too short.
pub fn prove(
    model: &Model,
    best: &mut Option<(Vec<bool>, f64)>,
    prices: &[f64],
    clock: &Clock,
    stats: &mut Value,
    mut cut: impl FnMut(&mut Certifier, Vec<Cut>),
    mut worth: impl FnMut(&[bool]) -> f64,
) -> Proof {
    const LONGEST: usize = 1 << 28;
    let begun = clock.elapsed();
    let mut nodes = 0;
    let mut known = Vec::new();
    let (mut out, mut weaker) = (None, None);
    'better: while let Some((x, value)) = best {
        let Some(mut c) = Certifier::new(model, *value - model.offset, prices, LONGEST) else { break };
        let started = clock.elapsed();
        cut(&mut c, std::mem::take(&mut known));
        stats["proof_lemmas"] = json!(c.cuts.len());
        loop {
            let verdict = c.run(&clock.slice(0.1));
            let used = clock.elapsed() - started;
            stats["proof_share"] = json!(c.share);
            match verdict {
                Verdict::Closed => out = Some(c.certificate(model.offset)),
                Verdict::Better(point) => {
                    nodes += c.nodes;
                    known = std::mem::take(&mut c.cuts);
                    let new = worth(&point);
                    if new < *value {
                        (*x, *value) = (point, new);
                        continue 'better;
                    }
                    break 'better;
                }
                // The first leaves say little, so a proof gets a fair part of the time in any case.
                Verdict::Paused if !clock.over() && (used < FAIR * clock.limit() || used * (1.0 - c.share) < 10.0 * c.share * clock.left()) => continue,
                _ => {}
            }
            nodes += c.nodes;
            stats["proof_bytes"] = json!(c.proof.len());
            // Without a proof of the optimum, the rows of the root still raise the bound.
            let floor = ((c.floor - 1e-6) / c.unit).ceil();
            if out.is_none() && c.pure && c.unit == 1.0 && floor.is_finite() {
                weaker = Certifier::new(model, floor, prices, LONGEST).and_then(|mut w| {
                    w.cut(usize::MAX, std::mem::take(&mut c.cuts), clock, |_| Vec::new());
                    matches!(w.run(clock), Verdict::Closed).then(|| w.certificate(model.offset))
                });
            }
            break 'better;
        }
    }
    stats["proof_nodes"] = json!(nodes);
    stats["proof_seconds"] = json!(clock.elapsed() - begun);
    stats["proved"] = json!(out.is_some());
    Proof { best: out.is_some(), tree: out.or(weaker) }
}

/// Cost of a point whose columns are all integral.
/// Share of the time of the search that may go into a better bound afterwards, and seconds that are always fine.
const CLIMB: f64 = 0.2;
const MOMENT: f64 = 0.05;

/// The clock of a search after a proof has failed, which leaves room for `climb`. Without a wish for a proof
/// that only runs in time that nobody asked for.
pub fn room(context: &Context, clock: &Clock) -> Clock {
    let kept = CLIMB / (1.0 + CLIMB) * context.clock.limit();
    if context.bound { clock.slice(1.0 - kept / clock.left().max(1e-9)) } else { *clock }
}

/// Raises a bound without reaching for the optimum: proves that no point costs less than a target, and then
/// takes a higher one until the time is over. Only for integral costs. `from` is a known bound and `value` the
/// cost of the best point, both with the offset. `cut` prepares the root as in `prove`.
pub fn climb(
    model: &Model,
    (from, value): (f64, f64),
    prices: &[f64],
    context: &Context,
    stats: &mut Value,
    mut cut: impl FnMut(&mut Certifier, Vec<Cut>, &Clock),
) -> Option<(Value, f64)> {
    const LONGEST: usize = 1 << 21;
    let whole = |v: &f64| v.fract() == 0.0;
    if !from.is_finite() || !value.is_finite() || !model.integer.iter().all(|&w| w) || !model.cost.iter().all(whole) {
        return None;
    }
    let used = context.clock.elapsed();
    // A search that fell silent has stopped its own clock.
    let clock = Clock::new((CLIMB * used).max(MOMENT).min(0.98 * context.clock.limit() - used));
    let (low, high) = ((from - model.offset - 1e-9 * from.abs()).ceil(), (value - model.offset).round());
    if low >= high {
        return None;
    }
    let (mut out, mut at, mut step) = (None, low, ((high - low) / 64.0).ceil().max(1.0));
    let mut tried = 0;
    let mut known = Vec::new();
    while at < high && !clock.over() {
        step = step.min(high - at);
        tried += 1;
        let begun = clock.elapsed();
        let part = clock.slice(0.6);
        let Some(mut c) = Certifier::new(model, at + step, prices, LONGEST) else { break };
        cut(&mut c, std::mem::take(&mut known), &part);
        if matches!(c.run(&part), Verdict::Closed) {
            out = Some(c.certificate(model.offset));
            at += step;
            // The effort grows quickly with the target, so only cheap steps get longer.
            if clock.elapsed() - begun < 0.05 * clock.left() {
                step *= 2.0;
            }
        } else if step > 1.0 {
            step = (step / 2.0).floor();
        } else {
            break;
        }
        known = c.cuts;
    }
    stats["climb"] = json!({"targets": tried, "from": low + model.offset, "to": at + model.offset, "seconds": clock.elapsed()});
    out
}

pub fn plain(model: &Model, x: &[bool]) -> f64 {
    model.offset + x.iter().zip(&model.cost).filter(|e| *e.0).map(|e| e.1).sum::<f64>()
}
