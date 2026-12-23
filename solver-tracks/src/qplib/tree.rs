//! Spatial branch and bound whose tree is a proof that the checker repeats.
//!
//! On a box every product `x_i*x_j` lies between its McCormick planes (McCormick 1976), a
//! square above its tangents and below its secant. The dual of that linear relaxation is a
//! Lagrangian of the rows. Its coefficients do not depend on the box, so the evidence of a
//! leaf is a row of prices and, for each product, how the two planes share its coefficient.
//! Whatever these numbers are, they give a valid bound, so rounding only costs strength.
//!
//! Splits lie on the digit grid of the multiparametric disaggregation (Teles, Castro and Matos
//! 2012): `lo + (hi - lo)*k/10^p` in the root box, with the coarsest digit that suits the node.
//! The variable is the one with the largest priced error of its products, where a vertex cover of
//! the products, whose digits would do for the disaggregation, counts for more.
//! A tightened bound is a split as well, whose other side is a leaf proved by
//! - interval arithmetic on one row (feasibility based tightening),
//! - the prices of the node (reduced costs) or of a program for one variable
//!   (optimality based tightening, Belotti et al. 2009), against the best known value.
//!
//! Products of a linear row and a bound (Sherali and Adams 1990) take part as further rows where
//! every product they need occurs in the model, for an equation where half of them do.
//!
//! Simplifications: every node builds its program anew and starts from the basis of its
//! parent. No strong branching, no convexity beyond single squares.
use super::model::{Model, INF};
use crate::mip::simplex::{Basis, Simplex, Sparse, Status};
use crate::util::Clock;
use serde_json::{json, Value};
use std::collections::{BTreeMap, BinaryHeap};
use std::rc::Rc;

/// Row index of the objective in the evidence.
const COST: usize = usize::MAX;
/// Entries that the checker has to visit at most, about 20 seconds.
const WORK: usize = 12_000_000;
const MARGIN: f64 = 1e-9;
/// Weight of a cover variable in the choice of a split.
const COVER: f64 = 6.0;

struct Form {
    lin: Vec<(usize, f64)>,
    quad: Vec<(usize, f64)>,
    lo: f64,
    hi: f64,
    constant: f64,
}

/// A bound factor `[row, side, variable, side]`.
type Factor = [usize; 4];

#[derive(Clone)]
struct Dual {
    /// 1, or 0 for a proof that nothing is feasible.
    cost: f64,
    y: Vec<(usize, f64)>,
    share: Vec<f64>,
    d: Vec<f64>,
    q: Vec<f64>,
    constant: f64,
}

enum Node {
    Open,
    Leaf(usize),
    Row(usize),
    Split(usize, f64, usize, usize),
}

struct Task {
    bound: f64,
    node: usize,
    depth: usize,
    lb: Vec<f64>,
    ub: Vec<f64>,
    dual: Option<usize>,
    basis: Option<Rc<Basis>>,
    changed: Option<usize>,
}
impl PartialEq for Task {
    fn eq(&self, o: &Self) -> bool {
        self.cmp(o).is_eq()
    }
}
impl Eq for Task {}
impl PartialOrd for Task {
    fn partial_cmp(&self, o: &Self) -> Option<std::cmp::Ordering> {
        Some(self.cmp(o))
    }
}
impl Ord for Task {
    fn cmp(&self, o: &Self) -> std::cmp::Ordering {
        o.bound.total_cmp(&self.bound).then(o.node.cmp(&self.node))
    }
}

fn short(v: f64) -> f64 {
    format!("{v:.9e}").parse().unwrap_or(0.0)
}

fn times(a: (f64, f64), b: (f64, f64)) -> (f64, f64) {
    let m = |x: f64, y: f64| if x == 0.0 || y == 0.0 { 0.0 } else { x * y };
    let v = [m(a.0, b.0), m(a.0, b.1), m(a.1, b.0), m(a.1, b.1)];
    (v.iter().copied().fold(INF, f64::min), v.iter().copied().fold(-INF, f64::max))
}

pub struct Tree<'a> {
    p: &'a Model,
    /// Model rows, then bound factors, then the objective.
    forms: Vec<Form>,
    factors: Vec<Factor>,
    pairs: Vec<(usize, usize)>,
    /// Whether the planes below and above a product can carry a price.
    sides: Vec<(bool, bool)>,
    at: Vec<Vec<usize>>,
    root: (Vec<f64>, Vec<f64>),
    /// Factors of products and integers. A cover alone would do, but gives larger trees.
    branch: Vec<bool>,
    nodes: Vec<Node>,
    duals: Vec<Dual>,
    open: BinaryHeap<Task>,
    /// Least value of the closed leaves.
    closed: f64,
    cutoff: f64,
    work: usize,
    pub solved: usize,
    failed: usize,
    first: f64,
    /// Products of the model itself. The others only occur in bound factors.
    own: usize,
    /// Whether a bound factor takes part, by row.
    active: Vec<bool>,
    /// Fixing these makes every product linear, so their splits count for more.
    cover: Vec<bool>,
}

/// Vertex cover of the graph of the products, largest degree first. Squares force their variable.
pub fn cover(n: usize, pairs: &[(usize, usize)], fixed: &dyn Fn(usize) -> bool) -> Vec<bool> {
    let mut taken: Vec<bool> = (0..n).map(fixed).collect();
    pairs.iter().filter(|p| p.0 == p.1).for_each(|p| taken[p.0] = true);
    loop {
        let mut degree = vec![0usize; n];
        pairs.iter().filter(|p| !taken[p.0] && !taken[p.1]).for_each(|p| {
            degree[p.0] += 1;
            degree[p.1] += 1;
        });
        match (0..n).max_by_key(|&j| (degree[j], std::cmp::Reverse(j))) {
            Some(j) if degree[j] > 0 => taken[j] = true,
            _ => return taken,
        }
    }
}

impl<'a> Tree<'a> {
    /// `None` when the relaxation is too large.
    pub fn new(p: &'a Model) -> Option<Self> {
        if p.rows.index.len() + 6 * (p.quad.len() + p.q.index.len() / 2) > 400_000 {
            return None;
        }
        let mut index: BTreeMap<(usize, usize), usize> = BTreeMap::new();
        let mut pairs = Vec::new();
        let mut key = |i: usize, j: usize| {
            let k = (i.min(j), i.max(j));
            *index.entry(k).or_insert_with(|| {
                pairs.push(k);
                pairs.len() - 1
            })
        };
        let gather = |lin: &mut dyn Iterator<Item = (usize, f64)>, quad: &mut dyn Iterator<Item = (usize, f64)>, lo, hi, constant| {
            let mut m = [BTreeMap::new(), BTreeMap::new()];
            lin.for_each(|(j, v)| *m[0].entry(j).or_insert(0.0) += v);
            quad.for_each(|(j, v)| *m[1].entry(j).or_insert(0.0) += v);
            let [lin, quad] = m.map(|m| m.into_iter().filter(|t| t.1 != 0.0).collect::<Vec<_>>());
            Form { lin, quad, lo, hi, constant }
        };
        let mut forms: Vec<Form> = (0..p.m)
            .map(|r| {
                let quad: Vec<(usize, f64)> = p.products(r).iter().map(|t| (key(t.i as usize, t.j as usize), t.v)).collect();
                gather(&mut p.rows.row(r), &mut quad.into_iter(), p.lo[r], p.hi[r], 0.0)
            })
            .collect();
        let mut quad: Vec<(usize, f64)> = (0..p.n).filter(|&j| p.qd[j] != 0.0).map(|j| (key(j, j), p.qd[j])).collect();
        for i in 0..p.n {
            quad.extend(p.q.row(i).filter(|t| t.0 < i).map(|(j, v)| (key(i, j), v)));
        }
        let cost = gather(&mut p.c.iter().copied().enumerate(), &mut quad.into_iter(), -INF, INF, p.constant);
        // Bound factors of linear rows. Only those of equations may bring new products, up to a limit.
        let mut partners = vec![Vec::new(); p.n];
        for &(i, j) in &pairs {
            partners[i].push(j);
            partners[j].push(i);
        }
        let mut factors = Vec::new();
        let room = 2 * p.m + 200;
        let own = pairs.len();
        let most = 2 * own;
        for r in 0..p.m {
            let f = &forms[r];
            if !f.quad.is_empty() || f.lin.len() < 2 || f.lin.len() > 60 || factors.len() > room {
                continue;
            }
            let mut near: Vec<usize> = f.lin.iter().flat_map(|t| partners[t.0].iter().copied()).collect();
            near.sort_unstable();
            near.dedup();
            for &j in &near {
                let missing = f.lin.iter().filter(|t| !index.contains_key(&(j.min(t.0), j.max(t.0)))).count();
                if missing > 0 && (f.lo != f.hi || 2 * missing > f.lin.len() || pairs.len() > most) {
                    continue;
                }
                for t in &f.lin {
                    let k = (j.min(t.0), j.max(t.0));
                    index.entry(k).or_insert_with(|| {
                        pairs.push(k);
                        pairs.len() - 1
                    });
                }
                if f.lo == f.hi {
                    let side = if p.lb[j].is_finite() { 0 } else { 1 };
                    if p.lb[j].is_finite() || p.ub[j].is_finite() {
                        factors.push([r, 0, j, side]);
                    }
                    continue;
                }
                for (a, side) in [f.lo, f.hi].into_iter().enumerate() {
                    for (b, bound) in [p.lb[j], p.ub[j]].into_iter().enumerate() {
                        if side.is_finite() && bound.is_finite() {
                            factors.push([r, a, j, b]);
                        }
                    }
                }
            }
        }
        for &[r, a, j, b] in &factors {
            let (side, bound) = ([p.lo[r], p.hi[r]][a], [p.lb[j], p.ub[j]][b]);
            let f = &forms[r];
            let mut lin: Vec<(usize, f64)> = f.lin.iter().map(|&(i, v)| (i, -bound * v)).collect();
            lin.push((j, -side));
            let quad: Vec<(usize, f64)> = f.lin.iter().map(|&(i, v)| (index[&(i.min(j), i.max(j))], v)).collect();
            let (lo, hi) = if f.lo == f.hi { (0.0, 0.0) } else if a == b { (0.0, INF) } else { (-INF, 0.0) };
            forms.push(gather(&mut lin.into_iter(), &mut quad.into_iter(), lo, hi, side * bound));
        }
        forms.push(cost);
        let mut sides = vec![(false, false); pairs.len()];
        for (r, f) in forms.iter().enumerate() {
            for &(k, v) in &f.quad {
                let (up, down) = (f.lo > -INF, f.hi < INF);
                let (low, high) = if r + 1 == forms.len() { (v > 0.0, v < 0.0) } else { (up && v < 0.0 || down && v > 0.0, up && v > 0.0 || down && v < 0.0) };
                sides[k] = (sides[k].0 || low, sides[k].1 || high);
            }
        }
        let mut at = vec![Vec::new(); p.n];
        for (r, f) in forms.iter().enumerate().take(p.m) {
            let mut seen: Vec<usize> = f.lin.iter().map(|t| t.0).chain(f.quad.iter().flat_map(|t| [pairs[t.0].0, pairs[t.0].1])).collect();
            seen.sort_unstable();
            seen.dedup();
            seen.into_iter().for_each(|j| at[j].push(r));
        }
        let mut branch = p.integer.clone();
        pairs.iter().for_each(|p| (branch[p.0], branch[p.1]) = (true, true));
        let cover = cover(p.n, &pairs, &|j| p.integer[j]);
        let active = vec![true; forms.len()];
        Some(Self {
            own, active, cover,
            p, forms, factors, pairs, sides, at, root: (p.lb.clone(), p.ub.clone()), branch, nodes: vec![Node::Open], duals: Vec::new(),
            open: BinaryHeap::new(), closed: INF, cutoff: INF, work: 0, solved: 0, failed: 0, first: -INF,
        })
    }

    fn cost(&self) -> &Form {
        &self.forms[self.forms.len() - 1]
    }

    /// Range of a row over a box.
    fn range(&self, f: &Form, lb: &[f64], ub: &[f64]) -> (f64, f64) {
        let mut t = (f.constant, f.constant);
        let mut size = f.constant.abs();
        let mut add = |v: (f64, f64)| {
            t = (t.0 + v.0, t.1 + v.1);
            size = size.max(if v.0.is_finite() { v.0.abs() } else { 0.0 }).max(if v.1.is_finite() { v.1.abs() } else { 0.0 });
        };
        for &(j, v) in &f.lin {
            add(times((v, v), (lb[j], ub[j])));
        }
        for &(k, v) in &f.quad {
            let (i, j) = self.pairs[k];
            let mut w = times((lb[i], ub[i]), (lb[j], ub[j]));
            if i == j {
                w.0 = if lb[i] <= 0.0 && ub[i] >= 0.0 { 0.0 } else { (lb[i] * lb[i]).min(ub[i] * ub[i]) };
            }
            add(times((v, v), w));
        }
        (t.0 - 1e-12 * size, t.1 + 1e-12 * size)
    }

    /// True when row `r` holds nowhere in the box, or the objective reaches the cutoff everywhere.
    fn empty(&self, r: usize, lb: &[f64], ub: &[f64]) -> bool {
        if r == COST {
            return self.range(self.cost(), lb, ub).0 >= self.cutoff && self.cutoff < INF;
        }
        let f = &self.forms[r];
        let (low, high) = self.range(f, lb, ub);
        let gap = |s: f64| MARGIN * s.abs().max(1.0);
        low > f.hi + gap(f.hi) || high < f.lo - gap(f.lo)
    }

    fn dual(&self, cost: f64, prices: &[f64], share: Vec<f64>) -> Dual {
        let last = self.forms.len() - 1;
        let top = prices[..last].iter().fold(0.0f64, |a, v| a.max(v.abs()));
        let mut out = Dual { cost, y: Vec::new(), share, d: vec![0.0; self.p.n], q: vec![0.0; self.pairs.len()], constant: cost * self.cost().constant };
        if cost != 0.0 {
            self.cost().lin.iter().for_each(|&(j, v)| out.d[j] += v);
            self.cost().quad.iter().for_each(|&(k, v)| out.q[k] += v);
        }
        for (r, &v) in prices[..last].iter().enumerate() {
            let f = &self.forms[r];
            let v = short(v);
            let side = if v > 0.0 { f.lo } else { f.hi };
            if v.abs() <= 1e-12 * top || !side.is_finite() {
                continue;
            }
            out.y.push((r, v));
            out.constant += v * (side - f.constant);
            f.lin.iter().for_each(|&(j, a)| out.d[j] -= v * a);
            f.quad.iter().for_each(|&(k, a)| out.q[k] -= v * a);
        }
        out
    }

    /// Least value of the Lagrangian over the box, slightly rounded down, and the reduced costs.
    fn value(&self, u: &Dual, lb: &[f64], ub: &[f64]) -> (f64, Vec<f64>) {
        let mut d = u.d.clone();
        let mut total = u.constant;
        let mut size = total.abs();
        let mut square = vec![0.0; self.p.n];
        for (k, &(i, j)) in self.pairs.iter().enumerate() {
            let q = u.q[k];
            if i == j {
                square[i] = q;
                continue;
            }
            for (part, high) in [(u.share[k], false), (1.0 - u.share[k], true)] {
                let v = q * part;
                if v == 0.0 {
                    continue;
                }
                let (a, b) = if q > 0.0 { if high { (ub[i], ub[j]) } else { (lb[i], lb[j]) } } else if high { (lb[i], ub[j]) } else { (ub[i], lb[j]) };
                if !a.is_finite() || !b.is_finite() {
                    return (-INF, d);
                }
                d[i] += v * b;
                d[j] += v * a;
                total -= v * a * b;
                size = size.max((v * a * b).abs());
            }
        }
        for j in 0..self.p.n {
            let (c, q) = (d[j], square[j]);
            if c == 0.0 && q == 0.0 {
                continue;
            }
            let f = |x: f64| if x == 0.0 { 0.0 } else { c * x + q * x * x };
            let (l, h) = (lb[j], ub[j]);
            // An exact zero may look like a tiny price where a bound is missing.
            let mut best = if l == -INF && (c > 0.0 || q < 0.0) || h == INF && (c < 0.0 || q < 0.0) { -INF } else { INF };
            if l.is_finite() { best = best.min(f(l)) }
            if h.is_finite() { best = best.min(f(h)) }
            if q > 0.0 {
                let v = -c / (2.0 * q);
                let around = if self.p.integer[j] { [v.floor(), v.ceil()] } else { [v, v] };
                around.iter().filter(|&&v| v > l && v < h).for_each(|&v| best = best.min(f(v)));
            } else if best == INF {
                best = -INF;
            }
            if best == -INF {
                return (-INF, d);
            }
            total += best;
            size = size.max(best.abs());
        }
        (total - 1e-12 * size, d)
    }

    /// Bound of a leaf in the units of the objective.
    fn worth(&self, u: &Dual, lb: &[f64], ub: &[f64]) -> f64 {
        let v = self.value(u, lb, ub).0;
        if u.cost != 0.0 { v } else if v > MARGIN { INF } else { -INF }
    }

    /// The relaxation. `elastic` adds columns that relax the rows of the model, `free` leaves the objective
    /// to the caller and turns its row into `cost <= cutoff`.
    fn program(&self, lb: &[f64], ub: &[f64], touch: &[f64], elastic: bool, free: bool) -> Simplex {
        let (n, k) = (self.p.n, self.pairs.len());
        let mut rows = Sparse { start: vec![0], ..Sparse::default() };
        let (mut lo, mut hi) = (Vec::new(), Vec::new());
        let (mut cl, mut cu) = (lb.to_vec(), ub.to_vec());
        let mut cost = vec![0.0; n + k];
        let last = self.forms.len() - 1;
        let mut live = vec![false; k];
        for (_, f) in self.forms.iter().enumerate().filter(|t| self.active[t.0]) {
            f.quad.iter().for_each(|t| live[t.0] = true);
        }
        for (k, &(i, j)) in self.pairs.iter().enumerate() {
            if !live[k] {
                cl.push(0.0);
                cu.push(0.0);
                continue;
            }
            let w = times((lb[i], ub[i]), (lb[j], ub[j]));
            let wide = 1.0 + (w.1 - w.0);
            cl.push(if wide.is_finite() { w.0 - wide } else { -INF });
            cu.push(if wide.is_finite() { w.1 + wide } else { INF });
        }
        let push = |rows: &mut Sparse, e: &[(usize, f64)]| {
            for &(j, v) in e.iter().filter(|t| t.1 != 0.0) {
                rows.index.push(j as u32);
                rows.value.push(v);
            }
            rows.start.push(rows.index.len());
        };
        for (r, f) in self.forms.iter().enumerate() {
            if r == last {
                if free {
                    let e: Vec<_> = f.lin.iter().copied().chain(f.quad.iter().map(|t| (n + t.0, t.1))).collect();
                    push(&mut rows, &e);
                    lo.push(-INF);
                    hi.push(self.cutoff - f.constant);
                } else {
                    push(&mut rows, &[]);
                    lo.push(-INF);
                    hi.push(INF);
                    if !elastic {
                        f.lin.iter().for_each(|&(j, v)| cost[j] = v);
                        f.quad.iter().for_each(|&(j, v)| cost[n + j] = v);
                    }
                }
                continue;
            }
            if !self.active[r] {
                push(&mut rows, &[]);
                lo.push(-INF);
                hi.push(INF);
                continue;
            }
            let mut e: Vec<_> = f.lin.iter().copied().chain(f.quad.iter().map(|t| (n + t.0, t.1))).collect();
            if elastic {
                let top = e.iter().fold(1e-9f64, |a, t| a.max(t.1.abs()));
                for (sign, used) in [(1.0, f.lo > -INF), (-1.0, f.hi < INF)] {
                    if used {
                        e.push((cost.len(), sign * top));
                        cost.push(1.0);
                        cl.push(0.0);
                        cu.push(INF);
                    }
                }
            }
            push(&mut rows, &e);
            lo.push(f.lo - f.constant);
            hi.push(f.hi - f.constant);
        }
        for (k, &(i, j)) in self.pairs.iter().enumerate() {
            let w = n + k;
            let mut plane = |a: f64, b: f64, c: f64, below: bool| {
                // w against a*x_i + b*x_j + c.
                if !live[k] {
                    // The row stays empty, so that a basis keeps its meaning.
                    push(&mut rows, &[]);
                    lo.push(-INF);
                    hi.push(INF);
                } else if a.is_finite() && b.is_finite() && c.is_finite() {
                    push(&mut rows, &if i == j { vec![(w, 1.0), (i, -a)] } else { vec![(w, 1.0), (i, -a), (j, -b)] });
                    lo.push(if below { c } else { -INF });
                    hi.push(if below { INF } else { c });
                } else {
                    push(&mut rows, &[(w, 1.0)]);
                    lo.push(-INF);
                    hi.push(INF);
                }
            };
            let (l, u) = ((lb[i], lb[j]), (ub[i], ub[j]));
            if i == j {
                if self.sides[k].0 {
                    let whole = self.p.integer[i];
                    for t in [l.0, touch[k], u.0] {
                        if whole {
                            let t = if t == u.0 { t - 1.0 } else { t.floor() };
                            plane(2.0 * t + 1.0, 0.0, -t * (t + 1.0), true);
                        } else {
                            plane(2.0 * t, 0.0, -t * t, true);
                        }
                    }
                }
                if self.sides[k].1 {
                    plane(l.0 + u.0, 0.0, -l.0 * u.0, false);
                }
                continue;
            }
            if self.sides[k].0 {
                plane(l.1, l.0, -l.0 * l.1, true);
                plane(u.1, u.0, -u.0 * u.1, true);
            }
            if self.sides[k].1 {
                plane(l.1, u.0, -u.0 * l.1, false);
                plane(u.1, l.0, -l.0 * u.1, false);
            }
        }
        Simplex::new(rows, &cost, &cl, &cu, &lo, &hi)
    }

    /// Shares of the planes from the prices behind the rows of the model.
    fn shares(&self, prices: &[f64]) -> Vec<f64> {
        let mut r = self.forms.len();
        let mut out = vec![1.0; self.pairs.len()];
        for (k, &(i, j)) in self.pairs.iter().enumerate() {
            if i == j {
                r += 3 * usize::from(self.sides[k].0) + usize::from(self.sides[k].1);
                continue;
            }
            let mut best = 0.0;
            for used in [self.sides[k].0, self.sides[k].1] {
                if used {
                    let (a, b) = (prices[r].abs(), prices[r + 1].abs());
                    if a + b > best {
                        best = a + b;
                        out[k] = if b <= 1e-9 * a { 1.0 } else if a <= 1e-9 * b { 0.0 } else { short(a / (a + b)) };
                    }
                    r += 2;
                }
            }
        }
        out
    }

    /// Exchanges the leaf `node` for a split. Returns the two new leaves.
    fn split(&mut self, node: usize, j: usize, v: f64) -> (usize, usize) {
        let k = self.nodes.len();
        self.nodes.push(Node::Open);
        self.nodes.push(Node::Open);
        self.nodes[node] = Node::Split(j, v, k, k + 1);
        (k, k + 1)
    }

    /// Cuts `x_j` beyond `v` off, which `leaf` proves. The rest of the node goes on under a new number.
    fn shave(&mut self, node: &mut usize, lb: &mut [f64], ub: &mut [f64], j: usize, upper: bool, v: f64, leaf: Node, worth: f64) {
        let whole = self.p.integer[j];
        let (low, high) = self.split(*node, j, if whole && !upper { v - 1.0 } else { v });
        let (keep, gone) = if upper { (low, high) } else { (high, low) };
        self.nodes[gone] = leaf;
        self.closed = self.closed.min(worth);
        self.work += self.p.n / 4 + 30;
        *node = keep;
        if upper { ub[j] = v } else { lb[j] = v }
    }

    /// The box beyond a new bound `v`.
    fn slab(&self, lb: &[f64], ub: &[f64], j: usize, upper: bool, v: f64) -> (Vec<f64>, Vec<f64>) {
        let (mut l, mut u) = (lb.to_vec(), ub.to_vec());
        let step = if self.p.integer[j] { 1.0 } else { 0.0 };
        if upper { l[j] = v + step } else { u[j] = v - step }
        (l, u)
    }

    /// A bound that is worth a split: rounded outwards, and clearly better than the present one.
    fn useful(&self, lb: &[f64], ub: &[f64], j: usize, upper: bool, v: f64, share: f64) -> Option<f64> {
        if !v.is_finite() {
            return None;
        }
        let (l, u) = (lb[j], ub[j]);
        let sign = if upper { 1.0 } else { -1.0 };
        let v = if self.p.integer[j] {
            let v = if upper { (v + 1e-6).floor() } else { (v - 1e-6).ceil() };
            if v < l || v > u { return None }
            v
        } else {
            let wide = if (u - l).is_finite() { u - l } else { v.abs().max(1.0) };
            // Few digits keep the evidence short.
            let grid = 10f64.powi((1e-4 * wide.max(1e-12)).log10().floor() as i32);
            let k = (v / grid * sign).ceil() * sign + sign;
            let v = if grid < 1.0 { k / (1.0 / grid).round() } else { k * grid };
            if v <= l || v >= u { return None }
            v
        };
        let gain = if upper { u - v } else { v - l };
        (gain == INF || gain > share * (u - l) && gain >= if self.p.integer[j] { 1.0 } else { 1e-7 }).then_some(v)
    }

    /// Tightens bounds with single rows. False when the box is empty, which closes the node.
    fn propagate(&mut self, node: &mut usize, lb: &mut [f64], ub: &mut [f64], seed: Option<usize>) -> bool {
        let mut queue: Vec<usize> = match seed {
            Some(j) => self.at[j].clone(),
            None => (0..self.p.m).collect(),
        };
        if self.cutoff < INF {
            queue.push(COST);
        }
        let mut queued: std::collections::HashSet<usize> = queue.iter().copied().collect();
        let mut head = 0;
        let most = 4 * self.p.m + 100;
        while head < queue.len() && head < most {
            let r = queue[head];
            head += 1;
            queued.remove(&r);
            let f = if r == COST { self.cost() } else { &self.forms[r] };
            let (lo, hi) = if r == COST { (-INF, self.cutoff) } else { (f.lo, f.hi) };
            if self.empty(r, lb, ub) {
                self.nodes[*node] = Node::Row(r);
                if r == COST {
                    self.closed = self.closed.min(self.range(self.cost(), lb, ub).0);
                }
                self.work += 30;
                return false;
            }
            // Range of the factor of each variable, and of all terms without it.
            let mut factor: BTreeMap<usize, (f64, f64)> = BTreeMap::new();
            let mut curved = Vec::new();
            for &(j, v) in &f.lin {
                factor.insert(j, (v, v));
            }
            for &(k, v) in &f.quad {
                let (i, j) = self.pairs[k];
                if i == j {
                    curved.push(i);
                    factor.entry(i).or_insert((0.0, 0.0));
                    continue;
                }
                for (a, b) in [(i, j), (j, i)] {
                    let t = times((v, v), (lb[b], ub[b]));
                    let e = factor.entry(a).or_insert((0.0, 0.0));
                    *e = (e.0 + t.0, e.1 + t.1);
                }
            }
            let mut found = Vec::new();
            if factor.len() <= 300 {
                for (&j, &c) in &factor {
                    if lb[j] >= ub[j] {
                        continue;
                    }
                    if curved.contains(&j) {
                        continue;
                    }
                    if c.0 <= 1e-12 && c.1 >= -1e-12 {
                        continue;
                    }
                    let (mut l, mut u) = (lb.to_vec(), Vec::new());
                    u.extend_from_slice(ub);
                    (l[j], u[j]) = (0.0, 0.0);
                    let rest = self.range(f, &l, &u);
                    let room = (lo - rest.1, hi - rest.0);
                    // x*c within room, c without zero.
                    let inv = if c.0 > 0.0 || c.1 < 0.0 { (1.0 / c.1, 1.0 / c.0) } else { continue };
                    let t = times((room.0, room.1), inv);
                    found.push((j, t));
                }
            }
            for (j, t) in found {
                for upper in [false, true] {
                    let v = if upper { t.1 } else { t.0 };
                    let Some(v) = self.useful(lb, ub, j, upper, v, 0.1) else { continue };
                    let (l, u) = self.slab(lb, ub, j, upper, v);
                    if !self.empty(r, &l, &u) {
                        continue;
                    }
                    let worth = if r == COST { self.range(self.cost(), &l, &u).0 } else { INF };
                    self.shave(node, lb, ub, j, upper, v, Node::Row(r), worth);
                    for &s in &self.at[j] {
                        if queued.insert(s) {
                            queue.push(s);
                        }
                    }
                }
            }
        }
        true
    }

    /// Bounds from the prices of the last program. True if one moved.
    fn reduce(&mut self, node: &mut usize, lb: &mut [f64], ub: &mut [f64], dual: usize, all: bool) -> bool {
        if self.cutoff == INF || self.duals[dual].cost == 0.0 {
            return false;
        }
        let (value, d) = self.value(&self.duals[dual], lb, ub);
        let room = self.cutoff - value;
        if !(room > 0.0 && value > -INF) {
            return false;
        }
        let mut moved = false;
        for j in 0..self.p.n {
            if !(all || self.branch[j]) || d[j].abs() < 1e-9 || lb[j] >= ub[j] {
                continue;
            }
            let upper = d[j] > 0.0;
            let v = if upper { lb[j] + room / d[j] } else { ub[j] + room / d[j] };
            let Some(v) = self.useful(lb, ub, j, upper, v, 0.1) else { continue };
            let (l, u) = self.slab(lb, ub, j, upper, v);
            let worth = self.worth(&self.duals[dual], &l, &u);
            if worth >= self.cutoff {
                self.shave(node, lb, ub, j, upper, v, Node::Leaf(dual), worth);
                self.work += self.pairs.len();
                moved = true;
            }
        }
        moved
    }

    fn keep(&mut self, u: Dual) -> usize {
        self.work += 3 * u.y.len() + u.y.iter().map(|t| self.forms[t.0].lin.len() + self.forms[t.0].quad.len()).sum::<usize>() + self.cost().quad.len();
        self.duals.push(u);
        self.duals.len() - 1
    }

    /// Least and largest value of the branching variables among the points below the cutoff.
    fn shrink(&mut self, node: &mut usize, lb: &mut [f64], ub: &mut [f64], clock: &Clock) -> bool {
        let touch = self.middle(lb, ub);
        let mut lp = self.program(lb, ub, &touch, false, true);
        let total = self.p.n + self.pairs.len();
        let last = self.forms.len() - 1;
        let mut moved = false;
        let mut order: Vec<usize> = (0..self.p.n).filter(|&j| self.branch[j] && ub[j] > lb[j]).collect();
        order.sort_by(|&a, &b| self.at[b].len().cmp(&self.at[a].len()));
        for j in order {
            for upper in [false, true] {
                if clock.over() || self.work > WORK / 4 {
                    return moved;
                }
                let mut cost = vec![0.0; total];
                cost[j] = if upper { -1.0 } else { 1.0 };
                lp.set_cost(&cost);
                if lp.solve(clock, 20_000) != Status::Optimal {
                    continue;
                }
                let end = lp.value(j);
                let Some(v) = self.useful(lb, ub, j, upper, end, 0.1) else { continue };
                let mut prices = lp.prices();
                let share = self.shares(&prices);
                let weight = -prices[last];
                let sound = if weight > 1e-9 { 1.0 } else { 0.0 };
                if sound == 1.0 {
                    prices.iter_mut().for_each(|v| *v /= weight);
                }
                let u = self.dual(sound, &prices, share);
                let (l, h) = self.slab(lb, ub, j, upper, v);
                let worth = self.worth(&u, &l, &h);
                if worth >= self.cutoff && worth > -INF {
                    let k = self.keep(u);
                    self.shave(node, lb, ub, j, upper, v, Node::Leaf(k), worth);
                    // Rows of the planes keep the old bounds, which stay valid.
                    lp.set_bounds(j, lb[j], ub[j]);
                    moved = true;
                }
            }
        }
        moved
    }

    fn middle(&self, lb: &[f64], ub: &[f64]) -> Vec<f64> {
        self.pairs.iter().map(|&(i, _)| if (ub[i] - lb[i]).is_finite() { 0.5 * (lb[i] + ub[i]) } else { 0f64.max(lb[i]).min(ub[i]) }).collect()
    }

    /// A point of the digit grid of the root box near `x`, away from the ends of the node.
    fn digit(&self, j: usize, x: f64, l: f64, u: f64) -> f64 {
        if self.p.integer[j] {
            return x.floor().max(l).min(u - 1.0);
        }
        let v = if (u - l).is_finite() {
            let wide = u - l;
            (0.6 * x + 0.4 * (0.5 * (l + u))).max(l + 0.15 * wide).min(u - 0.15 * wide)
        } else if l.is_finite() {
            x.max(l + 1.0)
        } else if u.is_finite() {
            x.min(u - 1.0)
        } else {
            x
        };
        let (a, b) = (self.root.0[j], self.root.1[j]);
        if !(b - a).is_finite() {
            return short(v);
        }
        let p = ((b - a) / (0.1 * (u - l))).log10().ceil().max(1.0) as i32;
        let cells = 10f64.powi(p);
        let y = short(a + (b - a) * ((v - a) / (b - a) * cells).round() / cells);
        if y > l && y < u { y } else { 0.5 * (l + u) }
    }

    /// `polish` turns the point of a relaxation into a feasible one and returns the best known value.
    pub fn run(&mut self, clock: &Clock, best: f64, polish: &mut dyn FnMut(&[f64], &Clock) -> f64) {
        let eps = |v: f64| if v < INF { v - 2e-7 * v.abs().max(1.0) } else { v };
        self.cutoff = eps(best);
        let (mut node, mut lb, mut ub) = (0, self.p.lb.clone(), self.p.ub.clone());
        if !self.propagate(&mut node, &mut lb, &mut ub, None) {
            return;
        }
        self.root = (lb.clone(), ub.clone());
        self.open.push(Task { bound: -INF, node, depth: 0, lb, ub, dual: None, basis: None, changed: None });
        let start = clock.elapsed();
        let mut spent = 0.0;
        while let Some(mut t) = self.open.pop() {
            if clock.over() || self.work > WORK || t.bound == -INF && self.nodes.len() > 20_000 {
                self.open.push(t);
                break;
            }
            self.cutoff = eps(best.min(polish(&[], clock)));
            if t.bound >= self.cutoff {
                self.finish(t);
                continue;
            }
            if t.depth > 0 && !self.propagate(&mut t.node, &mut t.lb, &mut t.ub, t.changed) {
                continue;
            }
            let mut point = None;
            let mut touch = self.middle(&t.lb, &t.ub);
            let mut rounds = if t.depth == 0 { 12 } else { 3 };
            let mut used = vec![false; self.forms.len()];
            let mut late = false;
            if t.depth == 0 && !self.factors.is_empty() {
                // Bound factors make the program harder, so a bound without them comes first.
                self.active[self.p.m..self.p.m + self.factors.len()].fill(false);
                late = true;
            }
            while rounds > 0 {
                rounds -= 1;
                let mut lp = self.program(&t.lb, &t.ub, &touch, false, false);
                if let Some(b) = &t.basis {
                    lp.set_basis(b);
                }
                let hard = t.depth == 0 && !late && !self.factors.is_empty() && self.active[self.p.m];
                let status = if hard { lp.solve(&clock.slice(0.6), usize::MAX) } else { lp.solve(clock, usize::MAX) };
                self.solved += 1;
                if hard && status == Status::Limit {
                    self.active[self.p.m..self.p.m + self.factors.len()].fill(false);
                    continue;
                }
                if status == Status::Infeasible {
                    let mut lp = self.program(&t.lb, &t.ub, &touch, true, false);
                    lp.solve(clock, usize::MAX);
                    let prices = lp.prices();
                    // Scaled so that rounding in the checker cannot hide the conflict.
                    let top = lp.objective().max(1e-12);
                    let prices: Vec<f64> = prices.iter().map(|v| v / top).collect();
                    let u = self.dual(0.0, &prices, self.shares(&prices));
                    if self.value(&u, &t.lb, &t.ub).0 > 1e-6 {
                        t.dual = Some(self.keep(u));
                        t.bound = INF;
                    } else {
                        self.failed += 1;
                    }
                    point = None;
                    break;
                }
                let x = lp.values();
                let prices = lp.prices();
                let u = self.dual(1.0, &prices, self.shares(&prices));
                let value = self.worth(&u, &t.lb, &t.ub);
                let better = value > t.bound;
                let gain = value - t.bound;
                let k = if better || t.dual.is_none() { self.keep(u) } else { t.dual.unwrap_or(0) };
                if better || t.dual.is_none() {
                    t.dual = Some(k);
                    t.bound = t.bound.max(value);
                }
                if status != Status::Optimal {
                    break;
                }
                t.basis = Some(Rc::new(lp.basis()));
                used.iter_mut().zip(&prices).for_each(|(u, v)| *u |= *v != 0.0);
                if std::mem::take(&mut late) {
                    self.active.fill(true);
                    self.first = t.bound;
                    continue;
                }
                point = Some(x);
                if t.depth == 0 && self.first == -INF {
                    self.first = t.bound;
                }
                if t.bound >= self.cutoff {
                    break;
                }
                let x = point.as_ref().map_or(&[][..], |x| &x[..]);
                if t.depth == 0 && self.cutoff == INF || t.depth == 0 && rounds == 11 || clock.elapsed() - start > 6.0 * spent {
                    let from = clock.elapsed();
                    self.cutoff = eps(best.min(polish(&x[..self.p.n], &clock.slice(0.1))));
                    spent += clock.elapsed() - from;
                }
                let mut again = self.reduce(&mut t.node, &mut t.lb, &mut t.ub, k, t.depth == 0);
                if again && !self.propagate(&mut t.node, &mut t.lb, &mut t.ub, None) {
                    t.bound = INF;
                    t.dual = None;
                    break;
                }
                if t.depth == 0 && self.cutoff < INF && rounds > 6 {
                    again |= self.shrink(&mut t.node, &mut t.lb, &mut t.ub, &clock.slice(0.15));
                }
                for (k, &(i, j)) in self.pairs.iter().enumerate() {
                    let miss = x[i] * x[i] - x[self.p.n + k];
                    if i == j && self.sides[k].0 && !self.p.integer[i] && miss > 1e-6 * x[i].abs().max(1.0) && gain > 1e-4 * value.abs().max(1.0) {
                        touch[k] = x[i];
                        again = true;
                    }
                }
                if !again {
                    break;
                }
            }
            if t.depth == 0 {
                // Factors without a price at the root only slow the nodes down.
                for r in self.p.m..self.p.m + self.factors.len() {
                    self.active[r] &= used[r];
                }
            }
            if t.bound == INF && t.dual.is_none() {
                continue;
            }
            if t.bound >= self.cutoff {
                self.finish(t);
                continue;
            }
            self.divide(t, point.as_deref());
        }
    }

    /// Closes a leaf.
    fn finish(&mut self, t: Task) {
        self.work += self.p.n + 2 * self.pairs.len();
        self.closed = self.closed.min(t.bound);
        self.nodes[t.node] = t.dual.map_or(Node::Open, Node::Leaf);
    }

    fn divide(&mut self, t: Task, x: Option<&[f64]>) {
        let p = self.p;
        let mut score = vec![0.0f64; p.n];
        let mut value = vec![0.0; p.n];
        for j in 0..p.n {
            let mid = if (t.ub[j] - t.lb[j]).is_finite() { 0.5 * (t.lb[j] + t.ub[j]) } else { 0f64.max(t.lb[j]).min(t.ub[j]) };
            value[j] = x.map_or(mid, |x| x[j]).max(t.lb[j]).min(t.ub[j]);
        }
        let q = t.dual.map(|k| &self.duals[k].q);
        let mut total = 0.0;
        for (k, &(i, j)) in self.pairs.iter().enumerate() {
            let live = q.is_some_and(|q| q[k] != 0.0);
            let miss = x.filter(|_| live || k < self.own).map_or(0.0, |x| (x[p.n + k] - value[i] * value[j]).abs());
            let v = miss * (q.map_or(0.0, |q| q[k].abs()) + 1e-4);
            total += v;
            score[i] += v;
            if i != j {
                score[j] += v;
            }
        }
        let open = |j: usize| t.ub[j] - t.lb[j] > if p.integer[j] { 0.5 } else { 1e-9 * t.lb[j].abs().max(1.0) };
        for j in (0..p.n).filter(|&j| p.integer[j]) {
            let part = (value[j] - value[j].round()).abs();
            score[j] += if part > 1e-6 { total.max(1e-6) * (0.5 + part) } else { 0.0 };
        }
        // Variables that have been split less often come first among similar ones.
        for j in (0..p.n).filter(|&j| !p.integer[j]) {
            let share = (t.ub[j] - t.lb[j]) / (self.root.1[j] - self.root.0[j]).max(1e-9);
            if share.is_finite() {
                score[j] *= share.sqrt();
            }
        }
        (0..p.n).filter(|&j| self.cover[j]).for_each(|j| score[j] *= COVER);
        let mut best = (0..p.n).filter(|&j| self.branch[j] && open(j)).max_by(|&a, &b| score[a].total_cmp(&score[b]));
        if best.is_none_or(|j| score[j] <= 0.0) {
            let wide = |j: usize| (t.ub[j] - t.lb[j]).min(1e30);
            best = (0..p.n).filter(|&j| self.branch[j] && open(j)).max_by(|&a, &b| wide(a).total_cmp(&wide(b)));
        }
        let Some(j) = best else { return self.finish(t) };
        let v = self.digit(j, value[j], t.lb[j], t.ub[j]);
        let (low, high) = self.split(t.node, j, v);
        let step = if p.integer[j] { 1.0 } else { 0.0 };
        self.work += 2 * (p.n + 2 * self.pairs.len());
        for (node, upper) in [(low, true), (high, false)] {
            let (mut lb, mut ub) = (t.lb.clone(), t.ub.clone());
            if upper { ub[j] = v } else { lb[j] = v + step }
            let bound = t.dual.map_or(-INF, |k| self.worth(&self.duals[k], &lb, &ub)).max(t.bound);
            self.open.push(Task { bound, node, depth: t.depth + 1, lb, ub, dual: t.dual, basis: t.basis.clone(), changed: Some(j) });
        }
    }

    pub fn stats(&self) -> Value {
        let number = |v: f64| if v.is_finite() { json!(v) } else { Value::Null };
        json!({"programs": self.solved, "nodes": self.nodes.len(), "open": self.open.len(), "failed": self.failed, "root": number(self.first),
            "factors": self.factors.len(), "products": self.pairs.len(), "work": self.work})
    }

    /// Bound of the minimised objective and the tree in preorder. `None` if some leaf has no bound.
    pub fn proof(&mut self) -> Option<(f64, Value)> {
        for t in std::mem::take(&mut self.open).into_vec() {
            self.finish(t);
        }
        let bound = self.closed;
        if !bound.is_finite() && bound < 0.0 {
            return None;
        }
        let mut number = vec![usize::MAX; self.duals.len()];
        let (mut duals, mut nodes, mut stack) = (Vec::new(), Vec::new(), vec![0usize]);
        while let Some(k) = stack.pop() {
            match self.nodes[k] {
                Node::Open => return None,
                Node::Row(r) => nodes.push(json!(["r", if r == COST { -1 } else { r as i64 }])),
                Node::Leaf(d) => {
                    if number[d] == usize::MAX {
                        number[d] = duals.len();
                        let u = &self.duals[d];
                        let share: Vec<Value> = (0..self.pairs.len())
                            .filter(|&k| u.share[k] != 1.0 && u.q[k] != 0.0)
                            .map(|k| json!([self.pairs[k].0, self.pairs[k].1, u.share[k]]))
                            .collect();
                        duals.push(json!({"cost": u.cost as i64, "rows": u.y, "shares": share}));
                    }
                    nodes.push(json!(["d", number[d]]));
                }
                Node::Split(j, v, a, b) => {
                    nodes.push(json!(["s", j, v]));
                    stack.push(b);
                    stack.push(a);
                }
            }
        }
        Some((bound, json!({"kind": "tree", "factors": self.factors, "duals": duals, "nodes": nodes})))
    }
}
