//! Cutting planes for the root of the branch and bound.
//!
//! Complemented mixed-integer rounding with bound substitution (Marchand and Wolsey,
//! "Aggregation and mixed integer rounding to solve MIPs", 2001) on two kinds of rows:
//! rows of the simplex tableau, which gives Gomory mixed-integer cuts that are derived
//! again from the original rows, and short chains of original rows that eliminate
//! continuous columns. Lifted cover cuts come from rows with binary columns (Balas 1975)
//! and from the same sums with continuous parts (Gu, Nemhauser, Savelsbergh, "Lifted flow
//! cover inequalities for mixed 0-1 integer programs", 1999).
//! The selection by efficacy and parallelism follows Achterberg, "Constraint integer
//! programming", 2007.
//!
//! Parts follow HiGHS 1.10.0, Copyright (c) 2024 HiGHS, MIT License; see THIRD_PARTY.md:
//! the mixed binary cover and the choice of scales (`HighsCutGeneration.cpp`), and the
//! walk along rows (`HighsPathSeparator.cpp`, also 1.16.1 for `walks`).
//!
//! Clique cuts come from `cliques`, sums of rows with halves from `parity`, and what single values imply from
//! `implied`. Jobs that exclude each other in time give theirs in `order`. Cuts that were found but not taken wait in a pool.
//!
//! Simplifications: all cuts are globally valid and only the root separates.
use super::cliques::Table;
use super::implied::{Fact, Implied};
use super::order::Orders;
use super::parity::{self, Line};
use super::problem::{Problem, INF};
use super::simplex::{Basis, Simplex, Status};
use crate::util::{Clock, Rng};
use std::rc::Rc;

/// `row * x <= rhs` for every feasible point.
#[derive(Clone, Debug)]
pub struct Cut {
    pub row: Vec<(usize, f64)>,
    pub rhs: f64,
    /// Distance that the last separated point was cut off by.
    pub depth: f64,
    /// Factor between the sum that gave it and the row.
    shrink: f64,
    /// How it follows, if the separator was asked to remember.
    pub why: Option<Rc<Why>>,
    /// Rows of the program that it was made of, for cuts without such a split.
    from: Vec<usize>,
    /// The row of the exact model that a judge gave it.
    pub exact: Option<usize>,
}

/// A row of the problem or a cut.
#[derive(Clone, Debug)]
pub enum Source {
    Row(usize),
    Cut(Rc<Why>),
    /// A row of the exact model.
    Exact(usize),
}

/// A split proof: with whole numbers `whole`, every point has `whole x <= limit` or `whole x >= limit + 1`, and
/// the cut follows on both sides from the listed rows with these multipliers and from the bounds of the
/// columns. A multiplier counts as in `cut = sum of multiplier * row + rest`, the last one of a side is that of `whole`.
#[derive(Debug)]
pub struct Why {
    pub row: Vec<(usize, f64)>,
    pub right: f64,
    pub whole: Vec<(usize, i64)>,
    pub limit: i64,
    pub sides: [(Vec<(Source, f64)>, f64); 2],
}

/// `x <= slope * y + base` or the same with `>=`, for an integer column `y`.
#[derive(Clone, Copy, Debug)]
struct Link {
    y: usize,
    slope: f64,
    base: f64,
    /// The row behind it and the coefficient of the column there.
    row: usize,
    by: f64,
}

/// Place that a column is measured from.
#[derive(Clone, Copy, Debug)]
enum Anchor {
    Lower,
    Upper,
    LinkLower(Link),
    LinkUpper(Link),
}

#[derive(Clone, Copy, Debug)]
struct Term {
    /// Column, or row of a slack from `n` on.
    j: usize,
    /// Coefficient of the shifted nonnegative variable.
    a: f64,
    value: f64,
    range: f64,
    whole: bool,
    anchor: Anchor,
}

/// Most rows in a chain.
const PATH: usize = 8;

/// Most rows in a walk, without those that only replace a column.
const WALK: usize = 6;
/// Walks without a cut, one after the other, after which the rest is not tried.
const TRIES: usize = 300;
/// Most columns in a row that a walk replaces by their equation.
const SWAPS: usize = 50;

/// What a row is for a walk, by the side that it touches.
#[derive(Clone, Copy, PartialEq)]
enum Role {
    Loose,
    Upper,
    Lower,
    Equation,
}

struct Cover {
    coefficients: Vec<f64>,
    rhs: f64,
    depth: f64,
}

/// Lifted cover of the binary terms of `sum <= rhs`. Everything else counts as continuous: it is
/// dropped with a positive coefficient and stays with a negative one.
fn mixed_cover(terms: &[Term], rhs: f64) -> Option<Cover> {
    let binary = |t: &Term| t.whole && t.range == 1.0;
    let mut room = rhs;
    // Coefficient and value after turning the binary terms to positive coefficients.
    let items: Vec<(f64, f64)> = terms
        .iter()
        .map(|t| {
            if binary(t) && t.a < 0.0 {
                room -= t.a;
                (-t.a, 1.0 - t.value)
            } else {
                (t.a, t.value)
            }
        })
        .collect();
    if room <= 1e-5 {
        return None;
    }
    let mut order: Vec<usize> = (0..terms.len()).filter(|&k| binary(&terms[k]) && items[k].1 > 1e-6).collect();
    let full = |k: usize| items[k].1 >= 1.0 - 1e-6;
    order.sort_by(|&a, &b| {
        let key = |k: usize| items[k].0 * items[k].1;
        full(b).cmp(&full(a)).then(key(b).total_cmp(&key(a))).then(items[b].0.total_cmp(&items[a].0)).then(a.cmp(&b))
    });
    let least = 1e-5f64.max(1e-6 * room);
    let (mut weight, mut size) = (0.0, 0);
    for &k in &order {
        weight += items[k].0;
        size += 1;
        if weight - room > least {
            break;
        }
    }
    let excess = weight - room;
    if excess <= least {
        return None;
    }
    let mut cover = order[..size].to_vec();
    cover.sort_by(|&a, &b| items[b].0.total_cmp(&items[a].0).then(a.cmp(&b)));
    let mut sums = Vec::new();
    let mut sum = 0.0;
    for &k in cover.iter().take_while(|&&k| items[k].0 > excess + 1e-9) {
        sum += items[k].0;
        sums.push(sum);
    }
    let last = *sums.last()?;
    let lift = |a: f64| {
        for (i, &s) in sums.iter().enumerate() {
            if a <= s - excess {
                return i as f64 * excess;
            }
            if a <= s {
                return (i + 1) as f64 * excess + a - s;
            }
        }
        sums.len() as f64 * excess + a - last
    };
    let mut right = -excess;
    let mut inside = vec![false; terms.len()];
    for &k in &cover {
        inside[k] = true;
        right += items[k].0.min(excess);
    }
    let (mut left, mut norm) = (0.0, 0.0);
    let mut coefficients = Vec::with_capacity(terms.len());
    for (k, t) in terms.iter().enumerate() {
        let (a, v) = items[k];
        let c = if !binary(t) {
            a.min(0.0)
        } else if inside[k] {
            a.min(excess)
        } else {
            lift(a)
        };
        left += c * v;
        norm += c * c;
        coefficients.push(c);
    }
    let depth = (left - right) / norm.max(1e-12).sqrt();
    if depth <= 1e-4 {
        return None;
    }
    for (c, t) in coefficients.iter_mut().zip(terms) {
        if binary(t) && t.a < 0.0 {
            right -= *c;
            *c = -*c;
        }
    }
    Some(Cover { coefficients, rhs: right, depth })
}

pub struct Separator<'p> {
    p: &'p Problem,
    lower: Vec<Vec<Link>>,
    upper: Vec<Vec<Link>>,
    /// Slacks of these rows are whole numbers.
    whole: Vec<bool>,
    /// Sum under construction and its support.
    sum: Vec<f64>,
    used: Vec<bool>,
    list: Vec<usize>,
    rng: Rng,
    /// Cuts keep their split proof. Those without one name their rows.
    proved: bool,
    /// Covers from the same sums as rounding cuts, if those have to be told apart.
    covers: Vec<Cut>,
    cliques: Table,
    implied: Option<Implied<'p>>,
    /// Not for cuts that need a proof, because these do not name their rows.
    orders: Option<Orders>,
    /// For the walks and for the chains: rounds without any cut in a row, and the round in which they are due again.
    rests: [(u32, usize); 2],
    /// Their rows are long and slow the program down, so they wait until the other cuts gain little.
    patient: bool,
}

/// Cuts in which each continuous column has an entry, as rows of the program.
type Crossing = Vec<Vec<(usize, f64)>>;

/// The rows of the program: those of the problem, then the cuts.
pub struct Rows<'a> {
    pub p: &'a Problem,
    pub cuts: &'a [Cut],
}

impl Rows<'_> {
    fn each(&self, i: usize, mut f: impl FnMut(usize, f64)) {
        if i < self.p.m {
            self.p.rows.at(i).for_each(|(j, a)| f(j, a));
        } else {
            self.cuts[i - self.p.m].row.iter().for_each(|&(j, a)| f(j, a));
        }
    }
    /// A variable bound, which every other row already uses.
    fn link(&self, i: usize) -> bool {
        i < self.p.m && self.p.rows.len(i) == 2 && self.p.rows.at(i).any(|(j, _)| !self.p.whole[j])
    }
    fn crossing(&self) -> Crossing {
        let mut by = vec![Vec::new(); self.p.n];
        for (k, c) in self.cuts.iter().enumerate() {
            c.row.iter().filter(|e| !self.p.whole[e.0]).for_each(|&(j, a)| by[j].push((self.p.m + k, a)));
        }
        by
    }
    fn sides(&self, i: usize) -> (f64, f64) {
        if i < self.p.m {
            (self.p.row_lo[i], self.p.row_hi[i])
        } else {
            (-INF, self.cuts[i - self.p.m].rhs)
        }
    }
    fn source(&self, i: usize) -> Option<Source> {
        if i < self.p.m {
            return Some(Source::Row(i));
        }
        let cut = &self.cuts[i - self.p.m];
        cut.exact.map(Source::Exact).or_else(|| cut.why.clone().map(Source::Cut))
    }
    fn activity(&self, i: usize, x: &[f64]) -> f64 {
        let mut sum = 0.0;
        self.each(i, |j, a| sum += a * x[j]);
        sum
    }
}

/// Least share of a unit that a right side must be away from a whole number, for tableau rows, whose
/// rounding errors are larger, and for sums of a few original rows. A demand of one unit on an arc
/// with a capacity of hundreds needs the second.
const AWAY: [f64; 2] = [0.005, 5e-4];

/// Largest cosine between two cuts of one round: at the start, and as long as the program is solved much faster
/// than cuts are found. More cuts per round save rounds then.
const PARALLEL: [f64; 2] = [0.1, 0.2];

/// Mixed-integer rounding function.
#[inline]
fn round_down(a: f64, f: f64) -> f64 {
    let low = (a + 1e-9).floor();
    low + ((a - low).max(0.0) - f).max(0.0) / (1.0 - f)
}

impl<'p> Separator<'p> {
    pub fn new(p: &'p Problem, proved: bool, lo: &[f64], hi: &[f64]) -> Self {
        let (mut lower, mut upper) = (vec![Vec::new(); p.n], vec![Vec::new(); p.n]);
        for i in 0..p.m {
            if p.rows.len(i) != 2 {
                continue;
            }
            let pair: Vec<(usize, f64)> = p.rows.at(i).collect();
            for (own, other) in [(pair[0], pair[1]), (pair[1], pair[0])] {
                let ((x, a), (y, b)) = (own, other);
                if p.whole[x] || !p.whole[y] || (b / a).abs() > 1e6 {
                    continue;
                }
                for (side, over) in [(p.row_hi[i], a > 0.0), (p.row_lo[i], a < 0.0)] {
                    if side.is_finite() {
                        let link = Link { y, slope: -b / a, base: side / a, row: i, by: a };
                        if over { upper[x].push(link) } else { lower[x].push(link) }
                    }
                }
            }
        }
        // At one a binary column allows no more than the own bound of the other column.
        let binary = |y: usize| p.lo[y] == 0.0 && p.hi[y] == 1.0;
        for x in 0..if proved { 0 } else { p.n } {
            for l in upper[x].iter_mut().filter(|l| binary(l.y) && l.base <= p.hi[x] && l.slope + l.base > p.hi[x] + 1e-9) {
                l.slope = p.hi[x] - l.base;
            }
            for l in lower[x].iter_mut().filter(|l| binary(l.y) && l.base >= p.lo[x] && l.slope + l.base < p.lo[x] - 1e-9) {
                l.slope = p.lo[x] - l.base;
            }
        }
        let whole = (0..p.m).map(|i| p.rows.at(i).all(|(j, a)| p.whole[j] && a == a.trunc() && a.abs() < 1e9)).collect();
        Self { p, lower, upper, whole, sum: vec![0.0; p.n], used: vec![false; p.n], list: Vec::new(), rng: Rng::new(p.n as u64), proved, covers: Vec::new(), cliques: Table::new(p, lo, hi), implied: Implied::new(p, lo, hi), orders: (!proved).then(|| Orders::new(p)), rests: [(0, 0); 2], patient: false }
    }

    fn add(&mut self, j: usize, a: f64) {
        if !std::mem::replace(&mut self.used[j], true) {
            self.list.push(j);
        }
        self.sum[j] += a;
    }

    fn clear(&mut self) {
        for &j in &self.list {
            self.sum[j] = 0.0;
            self.used[j] = false;
        }
        self.list.clear();
    }

    /// Rounding cut from the rows with the given multipliers, or `None` if `x` satisfies all that were tried.
    fn rounding(&mut self, rows: &Rows, weights: &[(usize, f64)], x: &[f64], activity: &[f64], lo: &[f64], hi: &[f64]) -> Option<Cut> {
        let p = self.p;
        self.clear();
        let mut rhs = 0.0;
        let mut terms: Vec<Term> = Vec::new();
        for &(i, y) in weights {
            let (a, b) = rows.sides(i);
            // The nearer side, whose slack is small or zero.
            let top = b < INF && (a == -INF || b - activity[i] <= activity[i] - a);
            let (side, slack) = if top { (b, b - activity[i]) } else { (a, activity[i] - a) };
            if !side.is_finite() {
                return None;
            }
            rows.each(i, |j, v| self.add(j, y * v));
            rhs += y * side;
            if a != b {
                terms.push(Term {
                    j: p.n + i,
                    a: if top { y } else { -y },
                    value: slack.max(0.0),
                    range: INF,
                    whole: i < p.m && self.whole[i] && side == side.trunc(),
                    anchor: if top { Anchor::Upper } else { Anchor::Lower },
                });
            }
        }
        let size = self.list.iter().fold(0.0f64, |t, &j| t.max(self.sum[j].abs()));
        let tiny = 1e-11 * size.max(1.0);
        // Continuous columns first, since their variable bounds change integer coefficients.
        let mut k = 0;
        while k < self.list.len() {
            let j = self.list[k];
            k += 1;
            let a = self.sum[j];
            if p.whole[j] || a.abs() <= tiny {
                continue;
            }
            // Nearest place on either side, variable bounds before simple ones.
            let (mut below, mut above) = ((INF, Anchor::Lower), (INF, Anchor::Upper));
            for link in &self.lower[j] {
                let gap = x[j] - link.slope * x[link.y] - link.base;
                if gap < below.0 - 1e-7 {
                    below = (gap, Anchor::LinkLower(*link));
                }
            }
            for link in &self.upper[j] {
                let gap = link.slope * x[link.y] + link.base - x[j];
                if gap < above.0 - 1e-7 {
                    above = (gap, Anchor::LinkUpper(*link));
                }
            }
            if lo[j] > -INF && x[j] - lo[j] < below.0 - 1e-7 {
                below = (x[j] - lo[j], Anchor::Lower);
            }
            if hi[j] < INF && hi[j] - x[j] < above.0 - 1e-7 {
                above = (hi[j] - x[j], Anchor::Upper);
            }
            // Between equal distances the side counts on which the rest of the column drops out.
            let best = if (below.0 - above.0).abs() <= 1e-6 {
                if a > 0.0 { below } else { above }
            } else if below.0 < above.0 {
                below
            } else {
                above
            };
            if best.0 == INF {
                return None;
            }
            let (gap, anchor) = best;
            let sign = match anchor {
                Anchor::Lower => {
                    rhs -= a * lo[j];
                    1.0
                }
                Anchor::Upper => {
                    rhs -= a * hi[j];
                    -1.0
                }
                Anchor::LinkLower(l) => {
                    rhs -= a * l.base;
                    self.add(l.y, a * l.slope);
                    1.0
                }
                Anchor::LinkUpper(l) => {
                    rhs -= a * l.base;
                    self.add(l.y, a * l.slope);
                    -1.0
                }
            };
            terms.push(Term { j, a: sign * a, value: gap.max(0.0), range: INF, whole: false, anchor });
        }
        for &j in &self.list {
            let a = self.sum[j];
            if !p.whole[j] || a == 0.0 {
                continue;
            }
            let near_low = lo[j] > -INF && (hi[j] == INF || x[j] - lo[j] <= hi[j] - x[j]);
            if !near_low && hi[j] == INF {
                return None;
            }
            let (base, sign, anchor) = if near_low { (lo[j], 1.0, Anchor::Lower) } else { (hi[j], -1.0, Anchor::Upper) };
            rhs -= a * base;
            if hi[j] > lo[j] {
                terms.push(Term { j, a: sign * a, value: (sign * (x[j] - base)).max(0.0), range: hi[j] - lo[j], whole: true, anchor });
            }
        }
        if !rhs.is_finite() || rhs.abs() > 1e9 * size.max(1.0) {
            return None;
        }
        let away = AWAY[usize::from(weights.len() <= PATH)];
        let cover = mixed_cover(&terms, rhs);
        let depth = |terms: &[Term], rhs: f64, delta: f64| -> f64 {
            let b = rhs / delta;
            let f = b - b.floor();
            if !(away..=1.0 - away).contains(&f) {
                return -INF;
            }
            let (mut left, mut norm) = (-b.floor(), 0.0);
            for t in terms {
                let c = if t.whole { round_down(t.a / delta, f) } else { (t.a / delta).min(0.0) / (1.0 - f) };
                left += c * t.value;
                norm += c * c;
            }
            left / norm.max(1e-12).sqrt()
        };
        let mut tried: Vec<f64> = Vec::new();
        let mut best = (1e-4f64, 0.0);
        if let Some(c) = cover.as_ref().filter(|_| !self.proved) {
            best.0 = best.0.max(c.depth);
        }
        let inner = |t: &Term| t.whole && t.value > 1e-6 && t.value < t.range - 1e-6;
        let mut order: Vec<&Term> = terms.iter().filter(|t| inner(t) && t.a.abs() > 1e-7 * size).collect();
        order.sort_by(|a, b| b.value.total_cmp(&a.value).then(a.j.cmp(&b.j)));
        for delta in order.iter().map(|t| t.a.abs()).chain([1.0]) {
            if tried.len() >= 12 {
                break;
            }
            if tried.iter().any(|d| (d - delta).abs() < 1e-9 * delta) {
                continue;
            }
            tried.push(delta);
            let v = depth(&terms, rhs, delta);
            if v > best.0 {
                best = (v, delta);
            }
        }
        if best.1 == 0.0 && !self.proved {
            let c = cover?;
            return self.expand(rows, &terms, &c.coefficients, c.rhs, x, lo, hi);
        }
        if let Some(mut cut) = cover.filter(|_| self.proved).and_then(|c| self.expand(rows, &terms, &c.coefficients, c.rhs, x, lo, hi)) {
            cut.from = weights.iter().map(|w| w.0).collect();
            for t in &terms {
                if let Anchor::LinkLower(l) | Anchor::LinkUpper(l) = t.anchor {
                    cut.from.push(l.row);
                }
            }
            self.covers.push(cut);
        }
        if best.1 == 0.0 {
            return None;
        }
        let start = best.1;
        for factor in [0.5, 0.25, 0.125, 2.0, 4.0, 8.0] {
            let v = depth(&terms, rhs, start * factor);
            if v > best.0 {
                best = (v, start * factor);
            }
        }
        // Measuring a column from its other bound can deepen the cut.
        let mut flips: Vec<(f64, usize)> = (0..terms.len())
            .filter(|&k| inner(&terms[k]) && terms[k].range < INF && terms[k].j < p.n)
            .map(|k| ((terms[k].value - 0.5 * terms[k].range).abs() / terms[k].range, k))
            .collect();
        flips.sort_by(|a, b| a.0.total_cmp(&b.0).then(a.1.cmp(&b.1)));
        for &(_, k) in flips.iter().take(12) {
            let old = terms[k];
            let moved = rhs - old.a * old.range;
            let anchor = if matches!(old.anchor, Anchor::Lower) { Anchor::Upper } else { Anchor::Lower };
            terms[k] = Term { a: -old.a, value: old.range - old.value, anchor, ..old };
            let v = depth(&terms, moved, best.1);
            if v > best.0 * 1.001 {
                best.0 = v;
                rhs = moved;
            } else {
                terms[k] = old;
            }
        }
        let b = rhs / best.1;
        let f = b - b.floor();
        let coefficients: Vec<f64> =
            terms.iter().map(|t| if t.whole { round_down(t.a / best.1, f) } else { (t.a / best.1).min(0.0) / (1.0 - f) }).collect();
        let mut cut = self.expand(rows, &terms, &coefficients, b.floor(), x, lo, hi)?;
        if self.proved {
            cut.why = Some(Rc::new(self.explain(rows, weights, &terms, &coefficients, best.1, b, &cut, lo, hi)?));
        }
        Some(cut)
    }

    /// The two sides of a rounding cut. With shifted columns `t`, whole coefficients `g`, the cut `c t <= F` and
    /// the sum `a t = b` with the fraction `f`: `c t - F = (c - g) t + (g t - F)` on the lower side, and
    /// `c t - F = (c - a/(1-f) + f/(1-f) g) t - f/(1-f) (g t - F - 1)` on the upper one, with no positive factor at `t`.
    #[allow(clippy::too_many_arguments)]
    fn explain(&mut self, rows: &Rows, weights: &[(usize, f64)], terms: &[Term], coefficients: &[f64], delta: f64, b: f64, cut: &Cut, lo: &[f64], hi: &[f64]) -> Option<Why> {
        let (p, f) = (self.p, b - b.floor());
        let source = |i: usize| rows.source(i);
        let scale = 1.0 / (1.0 - f);
        let mut sides: [(Vec<(Source, f64)>, f64); 2] = [(Vec::new(), cut.shrink), (Vec::new(), -f * scale * cut.shrink)];
        for &(i, w) in weights {
            let (a, b) = rows.sides(i);
            if a == b {
                sides[1].0.push((source(i)?, w / delta * scale * cut.shrink));
            }
        }
        self.clear();
        let mut limit = b.floor();
        for (t, &c) in terms.iter().zip(coefficients) {
            let a = t.a / delta;
            let g = if t.whole {
                let low = (a + 1e-9).floor();
                if a - low > f { low + 1.0 } else { low }
            } else {
                0.0
            };
            let rest = [(c - g).min(0.0), (c - a * scale + f * scale * g).min(0.0)];
            let link = match t.anchor {
                _ if t.j >= p.n => Some((t.j - p.n, if matches!(t.anchor, Anchor::Upper) { -1.0 } else { 1.0 })),
                Anchor::LinkLower(l) => Some((l.row, 1.0 / l.by)),
                Anchor::LinkUpper(l) => Some((l.row, -1.0 / l.by)),
                _ => None,
            };
            if let Some((i, by)) = link {
                for (side, r) in sides.iter_mut().zip(rest) {
                    if r != 0.0 {
                        side.0.push((source(i)?, r * by * cut.shrink));
                    }
                }
            }
            if g == 0.0 {
                continue;
            }
            if t.j >= p.n {
                let (i, top) = (t.j - p.n, matches!(t.anchor, Anchor::Upper));
                let sign = if top { -g } else { g };
                rows.each(i, |j, v| self.add(j, sign * v));
                limit -= if top { g * p.row_hi[i] } else { -g * p.row_lo[i] };
            } else if matches!(t.anchor, Anchor::Lower) {
                self.add(t.j, g);
                limit += g * lo[t.j];
            } else {
                self.add(t.j, -g);
                limit -= g * hi[t.j];
            }
        }
        let mut whole: Vec<(usize, i64)> = self.list.iter().map(|&j| (j, self.sum[j].round() as i64)).filter(|e| e.1 != 0).collect();
        whole.sort_unstable();
        let fits = limit.abs() < 1e15 && self.list.iter().all(|&j| self.sum[j].abs() < 1e12 && self.sum[j] == self.sum[j].round());
        fits.then(|| Why { row: cut.row.clone(), right: cut.rhs, whole, limit: limit.round() as i64, sides })
    }

    /// A cut on shifted variables becomes one on the columns.
    #[allow(clippy::too_many_arguments)]
    fn expand(&mut self, rows: &Rows, terms: &[Term], coefficients: &[f64], mut right: f64, x: &[f64], lo: &[f64], hi: &[f64]) -> Option<Cut> {
        let n = self.p.n;
        self.clear();
        for (t, &c) in terms.iter().zip(coefficients) {
            if c == 0.0 {
                continue;
            }
            if t.j >= n {
                let i = t.j - n;
                let (a, b) = rows.sides(i);
                let top = matches!(t.anchor, Anchor::Upper);
                let sign = if top { -c } else { c };
                rows.each(i, |j, v| self.add(j, sign * v));
                right += if top { -c * b } else { c * a };
                continue;
            }
            match t.anchor {
                Anchor::Lower => {
                    self.add(t.j, c);
                    right += c * lo[t.j];
                }
                Anchor::Upper => {
                    self.add(t.j, -c);
                    right -= c * hi[t.j];
                }
                Anchor::LinkLower(l) => {
                    self.add(t.j, c);
                    self.add(l.y, -c * l.slope);
                    right += c * l.base;
                }
                Anchor::LinkUpper(l) => {
                    self.add(t.j, -c);
                    self.add(l.y, c * l.slope);
                    right -= c * l.base;
                }
            }
        }
        self.finish(right, x, lo, hi)
    }

    /// Takes the sum as a cut. Tiny coefficients are moved to the right side at their worst.
    fn finish(&mut self, mut rhs: f64, x: &[f64], lo: &[f64], hi: &[f64]) -> Option<Cut> {
        let top = self.list.iter().fold(0.0f64, |t, &j| t.max(self.sum[j].abs()));
        let mut row = Vec::with_capacity(self.list.len());
        for &j in &self.list {
            let a = self.sum[j];
            if a.abs() > 1e-6 * top {
                row.push((j, a));
            } else if a != 0.0 {
                let end = if a > 0.0 { lo[j] } else { hi[j] };
                if !end.is_finite() || end.abs() > 1e6 {
                    return None;
                }
                rhs -= a * end;
            }
        }
        if row.is_empty() || row.len() > 1000 + self.p.n / 5 || !rhs.is_finite() {
            return None;
        }
        row.sort_unstable_by_key(|e| e.0);
        // A power of two keeps the digits.
        let scale = top.log2().round().exp2();
        row.iter_mut().for_each(|e| e.1 /= scale);
        rhs /= scale;
        rhs += 1e-9 * rhs.abs().max(1.0);
        let norm = row.iter().map(|e| e.1 * e.1).sum::<f64>().sqrt();
        let depth = (row.iter().map(|e| e.1 * x[e.0]).sum::<f64>() - rhs) / norm;
        (depth > 1e-4 && rhs.abs() < 1e8).then_some(Cut { row, rhs, depth, shrink: 1.0 / scale, why: None, from: Vec::new(), exact: None })
    }

    /// Lifted cover from one side of a row, with every column that is not binary at its best bound.
    fn cover(&mut self, i: usize, top: bool, x: &[f64], lo: &[f64], hi: &[f64]) -> Option<Cut> {
        let p = self.p;
        let sign = if top { 1.0 } else { -1.0 };
        let mut room = if top { p.row_hi[i] } else { -p.row_lo[i] };
        if room == INF {
            return None;
        }
        // (column, weight, value, complemented)
        let mut items: Vec<(usize, f64, f64, bool)> = Vec::new();
        for (j, a) in p.rows.at(i) {
            let a = sign * a;
            if p.whole[j] && lo[j] == 0.0 && hi[j] == 1.0 {
                if a > 0.0 {
                    items.push((j, a, x[j], false));
                } else {
                    room -= a;
                    items.push((j, -a, 1.0 - x[j], true));
                }
            } else {
                let end = if a > 0.0 { lo[j] } else { hi[j] };
                if !end.is_finite() {
                    return None;
                }
                room -= a * end;
            }
        }
        if room < 0.0 || items.len() < 2 || !items.iter().any(|t| t.2 > 1e-6 && t.2 < 1.0 - 1e-6) {
            return None;
        }
        let mut order: Vec<usize> = (0..items.len()).collect();
        order.sort_by(|&a, &b| ((1.0 - items[a].2) / items[a].1).total_cmp(&((1.0 - items[b].2) / items[b].1)).then(a.cmp(&b)));
        let slack = 1e-6 * room.max(1.0);
        let (mut cover, mut weight) = (Vec::new(), 0.0);
        for k in order {
            cover.push(k);
            weight += items[k].1;
            if weight > room + slack {
                break;
            }
        }
        if weight <= room + slack {
            return None;
        }
        // Items with small values leave first as long as the rest is still a cover.
        cover.sort_by(|&a, &b| items[a].2.total_cmp(&items[b].2).then(a.cmp(&b)));
        let mut k = 0;
        while k < cover.len() {
            let w = items[cover[k]].1;
            if weight - w > room + slack {
                weight -= w;
                cover.remove(k);
            } else {
                k += 1;
            }
        }
        let mut inside = vec![false; items.len()];
        cover.iter().for_each(|&k| inside[k] = true);
        let mut large: Vec<f64> = cover.iter().map(|&k| items[k].1).collect();
        large.sort_by(|a, b| b.total_cmp(a));
        self.clear();
        let mut rhs = cover.len() as f64 - 1.0;
        for (k, &(j, w, _, turned)) in items.iter().enumerate() {
            let c = if inside[k] {
                1.0
            } else {
                // As many as the largest cover items that this one outweighs together.
                let mut sum = 0.0;
                large.iter().take_while(|&&v| (sum += v, sum <= w + 1e-9 * w).1).count() as f64
            };
            if c > 0.0 {
                if turned {
                    self.add(j, -c);
                    rhs -= c;
                } else {
                    self.add(j, c);
                }
            }
        }
        let mut cut = self.finish(rhs, x, lo, hi)?;
        cut.from = vec![i];
        Some(cut)
    }

    /// Cuts that separate the present basic solution of `lp`.
    #[allow(clippy::too_many_arguments)]
    pub fn separate(&mut self, lp: &Simplex, cuts: &[Cut], x: &[f64], lo: &[f64], hi: &[f64], round: usize, clock: &Clock) -> Vec<Cut> {
        let p = self.p;
        let rows = Rows { p, cuts };
        let total = p.m + cuts.len();
        let activity: Vec<f64> = (0..total).map(|i| rows.activity(i, x)).collect();
        let mut found = Vec::new();
        let away = |j: usize| (x[j] - x[j].round()).abs();
        self.imply(x, lo, hi, &mut found, &clock.slice(0.3));
        for c in self.cliques.separate(x, self.proved, &clock.slice(0.3)) {
            self.clear();
            c.row.iter().for_each(|&(j, a)| self.add(j, a));
            if let Some(mut cut) = self.finish(c.rhs, x, lo, hi) {
                cut.from = c.from;
                for [a, b] in c.pairs {
                    let Some(t) = &mut self.implied else { break };
                    let rows = t.rows_behind(a.0, a.1, Some(b.0));
                    cut.from.extend(if rows.is_empty() { t.rows_behind(b.0, b.1, Some(a.0)) } else { rows });
                }
                cut.from.sort_unstable();
                cut.from.dedup();
                if self.proved { &mut self.covers } else { &mut found }.push(cut);
            }
        }
        for (row, rhs) in self.orders.as_ref().filter(|_| !self.patient).map_or(Vec::new(), |t| t.separate(x, lo, hi, &clock.slice(0.3))) {
            self.clear();
            row.iter().for_each(|&(j, a)| self.add(j, a));
            found.extend(self.finish(rhs, x, lo, hi));
        }
        for mut weights in self.odd_sums(&activity, x, lo, hi, &clock.slice(0.3)) {
            if clock.over() {
                break;
            }
            weights.iter_mut().for_each(|w| w.1 *= 0.5);
            for _ in 0..2 {
                found.extend(self.rounding(&rows, &weights, x, &activity, lo, hi));
                weights.iter_mut().for_each(|w| w.1 = -w.1);
            }
        }
        // Tableau rows of the most fractional columns.
        let mut basic: Vec<(f64, usize)> = (0..lp.rows())
            .filter(|&r| lp.basic(r) < p.n && p.whole[lp.basic(r)] && away(lp.basic(r)) > 1e-3)
            .map(|r| (-away(lp.basic(r)), r))
            .collect();
        basic.sort_by(|a, b| a.0.total_cmp(&b.0).then(a.1.cmp(&b.1)));
        for &(_, r) in basic.iter().take(if round == 0 { 400 } else { 150 }) {
            if clock.over() {
                break;
            }
            let mut weights = lp.multipliers_of(r);
            let top = weights.iter().fold(0.0f64, |t, w| t.max(w.1.abs()));
            weights.retain(|w| w.1.abs() > 1e-9 * top && w.1.abs() > 1e-11);
            if weights.len() > 2000 || top > 1e7 {
                continue;
            }
            for _ in 0..2 {
                found.extend(self.rounding(&rows, &weights, x, &activity, lo, hi));
                weights.iter_mut().for_each(|w| w.1 = -w.1);
            }
        }
        // Variable bounds that a tighter column bound made stronger than their rows.
        for j in 0..p.n {
            for (list, sign) in [(&self.upper[j], 1.0), (&self.lower[j], -1.0)] {
                for l in list {
                    let norm = (1.0 + l.slope * l.slope).sqrt();
                    let depth = sign * (x[j] - l.slope * x[l.y] - l.base) / norm;
                    if depth > 1e-4 {
                        let mut row = vec![(j, sign / norm), (l.y, -sign * l.slope / norm)];
                        row.sort_unstable_by_key(|e| e.0);
                        let cut = Cut { row, rhs: sign * l.base / norm, depth, shrink: 1.0, why: None, from: vec![l.row], exact: None };
                        if self.proved { &mut self.covers } else { &mut found }.push(cut);
                    }
                }
            }
        }
        if round >= self.rests[0].1 {
            let before = found.len();
            self.walks(&rows, x, &activity, lo, hi, &mut found, &clock.slice(0.6));
            self.rest(0, round, found.len() > before);
        }
        let (chains, mut linked) = (round >= self.rests[1].1, false);
        // Rows that are nearly tight, short ones first.
        let gap = |i: usize| (activity[i] - p.row_lo[i]).min(p.row_hi[i] - activity[i]).max(0.0);
        let mut order: Vec<(f64, usize)> = (0..p.m)
            .filter(|&i| p.rows.at(i).any(|(j, _)| p.whole[j] && away(j) > 1e-6) || p.rows.at(i).any(|(j, _)| !p.whole[j]))
            .map(|i| (gap(i) / (1.0 + activity[i].abs()) + 0.001 * p.rows.len(i) as f64 / p.n as f64, i))
            .filter(|e| e.0 < 0.3)
            .collect();
        order.sort_by(|a, b| a.0.total_cmp(&b.0).then(a.1.cmp(&b.1)));
        for &(_, i) in order.iter().take(3000) {
            if clock.over() {
                break;
            }
            for top in [true, false] {
                let cut = self.cover(i, top, x, lo, hi);
                if self.proved { self.covers.extend(cut) } else { found.extend(cut) }
            }
            if chains && !rows.link(i) {
                let before = found.len();
                self.chain(&rows, i, x, &activity, lo, hi, &mut found);
                linked |= found.len() > before;
            }
        }
        if chains {
            self.rest(1, round, linked);
        }
        found
    }

    /// A search without any cut pauses, longer each time.
    fn rest(&mut self, kind: usize, round: usize, useful: bool) {
        let fails = if useful { 0 } else { (self.rests[kind].0 + 1).min(4) };
        self.rests[kind] = (fails, round + (1 << fails));
    }

    /// Tries the values of new fractional columns and cuts `x` off with what they imply.
    fn imply(&mut self, x: &[f64], lo: &[f64], hi: &[f64], found: &mut Vec<Cut>, clock: &Clock) {
        let Some(mut t) = self.implied.take() else { return };
        let new = t.look(x, clock);
        let binary = |j: usize| self.p.whole[j] && lo[j] == 0.0 && hi[j] == 1.0;
        for part in t.facts[new..].chunk_by(|a, b| (a.x, a.one) == (b.x, b.one)) {
            let out = part.iter().filter(|f| binary(f.y as usize)).map(|f| (f.y as usize, f.upper));
            self.cliques.exclude(part[0].x as usize, part[0].one, out);
        }
        let mut rows: Vec<(Vec<(usize, f64)>, f64, Option<Fact>, (usize, bool))> = Vec::new();
        for &(j, one) in &t.fixed {
            let sign = if one { 1.0 } else { -1.0 };
            rows.push((vec![(j as usize, sign)], if one { 0.0 } else { -1.0 }, None, (j as usize, one)));
        }
        for &f in &t.facts {
            if x[f.x as usize] > 1e-6 && x[f.x as usize] < 1.0 - 1e-6 {
                rows.extend(t.step(f, lo, hi).map(|s| (s.row, s.rhs, Some(f), (f.x as usize, f.one))));
            }
        }
        for (row, rhs, fact, (j, one)) in rows {
            if row.iter().map(|&(j, a)| a * x[j]).sum::<f64>() <= rhs + 1e-6 {
                continue;
            }
            self.clear();
            row.iter().for_each(|&(j, a)| self.add(j, a));
            if let Some(mut cut) = self.finish(rhs, x, lo, hi) {
                if self.proved {
                    cut.from = t.rows_behind(j, one, fact.map(|f| f.y as usize));
                    self.covers.push(cut);
                } else {
                    found.push(cut);
                }
            }
        }
        self.implied = Some(t);
    }

    /// Sums of nearly tight rows with whole coefficients that a factor of one half makes interesting.
    fn odd_sums(&self, activity: &[f64], x: &[f64], lo: &[f64], hi: &[f64], clock: &Clock) -> Vec<Vec<(usize, f64)>> {
        let p = self.p;
        let up = |j: usize| hi[j] - x[j] < x[j] - lo[j];
        let value: Vec<f64> = (0..p.n).map(|j| (x[j] - lo[j]).min(hi[j] - x[j]).max(0.0)).collect();
        let mut lines = Vec::new();
        for (i, &at) in activity.iter().enumerate().take(p.m) {
            let top = p.row_hi[i] < INF && (p.row_lo[i] == -INF || p.row_hi[i] - at <= at - p.row_lo[i]);
            let side = if top { p.row_hi[i] } else { p.row_lo[i] };
            let slack = (side - at).abs();
            if slack > 0.9 || p.rows.len(i) > 1000 + p.n / 10 {
                continue;
            }
            // Columns between their bounds have to be whole, with whole coefficients after scaling.
            let inside = || p.rows.at(i).filter(|&(j, _)| value[j] > 1e-6);
            if inside().any(|(j, _)| !p.whole[j]) {
                continue;
            }
            let least = inside().map(|e| e.1.abs()).fold(INF, f64::min);
            let near = |v: f64| (v - v.round()).abs() < 1e-9 * v.abs().max(1.0) && v.abs() < 1e9;
            let shifted = side - p.rows.at(i).map(|(j, a)| a * if up(j) { hi[j] } else { lo[j] }).sum::<f64>();
            let fits = |s: f64| near(s * shifted) && inside().all(|(_, a)| near(s * a));
            let Some(scale) = [1.0, 1.0 / least].into_iter().find(|&s| s.is_finite() && fits(s)) else { continue };
            if slack * scale > 0.9 {
                continue;
            }
            let odd: Vec<u32> = inside().filter(|(_, a)| (scale * a).round() as i64 % 2 != 0).map(|e| e.0 as u32).collect();
            lines.push(Line { row: i, scale, odd, side: (scale * shifted).round() as i64 % 2 != 0, slack: slack * scale });
        }
        lines.iter_mut().for_each(|l| l.odd.sort_unstable());
        parity::halves(&lines, &value, clock)
    }

    /// Sums of tight rows that follow the continuous columns away from their bounds, from every tight row in both
    /// directions. A walk leaves a column through a row in which it has the other sign, as along the arcs of a
    /// network, and ends with its first cut. Columns that an equation alone determines are replaced at once.
    #[allow(clippy::too_many_arguments)]
    fn walks(&mut self, rows: &Rows, x: &[f64], activity: &[f64], lo: &[f64], hi: &[f64], found: &mut Vec<Cut>, clock: &Clock) {
        let (p, crossing) = (self.p, rows.crossing());
        let free: Vec<f64> = (0..p.n)
            .map(|j| {
                if p.whole[j] {
                    return 0.0;
                }
                let below = self.lower[j].iter().map(|l| x[j] - l.slope * x[l.y] - l.base);
                let above = self.upper[j].iter().map(|l| l.slope * x[l.y] + l.base - x[j]);
                let least = below.chain(above).fold((x[j] - lo[j]).min(hi[j] - x[j]), f64::min);
                if least > 1e-6 { least } else { 0.0 }
            })
            .collect();
        let mut role: Vec<Role> = activity
            .iter()
            .enumerate()
            .map(|(i, &at)| {
                let ((a, b), near) = (rows.sides(i), 1e-6 * at.abs().max(1.0));
                if a == b {
                    Role::Equation
                } else if b - at <= near {
                    Role::Upper
                } else if at - a <= near {
                    Role::Lower
                } else {
                    Role::Loose
                }
            })
            .collect();
        // The equation that determines a column, and its entry there.
        let mut given: Vec<Option<(usize, f64)>> = vec![None; p.n];
        for (i, role) in role.iter_mut().enumerate().take(p.m).filter(|(_, r)| **r == Role::Equation) {
            let mut inside = p.rows.at(i).filter(|e| free[e.0] > 0.0);
            if let (Some((j, a)), None) = (inside.next(), inside.next()) {
                if given[j].is_none() {
                    given[j] = Some((i, a));
                    *role = Role::Loose;
                }
            }
        }
        // Rows, read as `<=`, in which a column has a minus and a plus.
        let mut arcs: [Vec<Vec<(usize, f64)>>; 2] = [vec![Vec::new(); p.n], vec![Vec::new(); p.n]];
        for j in (0..p.n).filter(|&j| free[j] > 0.0 && given[j].is_none()) {
            for (r, a) in p.cols.at(j).chain(crossing[j].iter().copied()) {
                let (minus, plus) = match role[r] {
                    Role::Loose => (false, false),
                    Role::Equation => (true, true),
                    Role::Upper => (a < 0.0, a > 0.0),
                    Role::Lower => (a > 0.0, a < 0.0),
                };
                for (side, _) in [minus, plus].into_iter().enumerate().filter(|e| e.1) {
                    arcs[side][j].push((r, a));
                }
            }
        }
        let mut starts: Vec<usize> = (0..activity.len()).filter(|&i| role[i] != Role::Loose && !rows.link(i)).collect();
        self.rng.shuffle(&mut starts);
        // Entries of the free columns in the present sum.
        let (mut sum, mut seen, mut list) = (vec![0.0; p.n], vec![false; p.n], Vec::new());
        let (mut most, mut idle) = (found.len(), 0);
        for i in starts {
            idle = if found.len() > most { 0 } else { idle + 1 };
            most = found.len();
            if idle > TRIES {
                break;
            }
            let sign = if role[i] == Role::Lower { -1.0 } else { 1.0 };
            for first in [sign, -sign] {
                if clock.over() {
                    return;
                }
                let mut add = |r: usize, w: f64, sum: &mut Vec<f64>, list: &mut Vec<usize>| {
                    rows.each(r, |j, a| {
                        if free[j] == 0.0 {
                            return;
                        }
                        if !std::mem::replace(&mut seen[j], true) {
                            list.push(j);
                        }
                        let old = sum[j];
                        sum[j] += w * a;
                        if sum[j].abs() <= 1e-9 * old.abs().max(1e-3) {
                            sum[j] = 0.0;
                        }
                    });
                };
                let (mut weights, mut path, mut turns) = (vec![(i, first)], vec![i], false);
                add(i, first, &mut sum, &mut list);
                loop {
                    for _ in 0..SWAPS {
                        let open = |j: &usize| sum[*j] != 0.0 && given[*j].is_some_and(|g| weights.iter().all(|w| w.0 != g.0));
                        let Some((j, (r, a))) = list.iter().copied().find(open).and_then(|j| Some((j, given[j]?))) else { break };
                        let w = -sum[j] / a;
                        weights.push((r, w));
                        add(r, w, &mut sum, &mut list);
                        sum[j] = 0.0;
                    }
                    // The column farthest from its bounds among those with a minus and among those with a plus.
                    let mut best = [(0.0, usize::MAX); 2];
                    for &j in list.iter().filter(|&&j| sum[j] != 0.0 && given[j].is_none()) {
                        let side = usize::from(sum[j] > 0.0);
                        turns |= path.len() == 1 && arcs[1 - side][j].iter().any(|e| e.0 != i);
                        if free[j] > best[side].0 && arcs[side][j].iter().any(|e| !path.contains(&e.0)) {
                            best[side] = (free[j], j);
                        }
                    }
                    let before = found.len();
                    for _ in 0..2 {
                        found.extend(self.rounding(rows, &weights, x, activity, lo, hi));
                        weights.iter_mut().for_each(|w| w.1 = -w.1);
                    }
                    if found.len() > before || path.len() == WALK {
                        break;
                    }
                    let order = if best[0].0 >= best[1].0 - 1e-6 { [0, 1] } else { [1, 0] };
                    let next = order.into_iter().filter(|&s| best[s].0 > 0.0).find_map(|s| {
                        let (j, ways) = (best[s].1, &arcs[s][best[s].1]);
                        let skip = self.rng.below(ways.len());
                        let (b, a) = ways.split_at(skip);
                        a.iter().chain(b).map(|&(r, v)| (j, r, -sum[j] / v)).find(|e| !path.contains(&e.1) && (1e-6..1e6).contains(&e.2.abs()))
                    });
                    let Some((j, r, w)) = next else { break };
                    path.push(r);
                    match weights.iter_mut().find(|e| e.0 == r) {
                        Some(e) => e.1 += w,
                        None => weights.push((r, w)),
                    }
                    add(r, w, &mut sum, &mut list);
                    sum[j] = 0.0;
                }
                for j in list.drain(..) {
                    (sum[j], seen[j]) = (0.0, false);
                }
                // The other direction gives the same unless the walk could turn at its start.
                if !turns {
                    break;
                }
            }
        }
    }

    /// Starts at row `i` and adds rows that cancel a continuous column away from its bounds.
    #[allow(clippy::too_many_arguments)]
    fn chain(&mut self, rows: &Rows, i: usize, x: &[f64], activity: &[f64], lo: &[f64], hi: &[f64], found: &mut Vec<Cut>) {
        let p = self.p;
        let mut weights = vec![(i, 1.0)];
        let mut total: Vec<(usize, f64)> = p.rows.at(i).collect();
        for step in 1..=PATH {
            for _ in 0..2 {
                let cut = self.rounding(rows, &weights, x, activity, lo, hi);
                weights.iter_mut().for_each(|w| w.1 = -w.1);
                found.extend(cut);
            }
            if step == PATH {
                return;
            }
            // Continuous column with the largest distance from all of its bounds. Failing that, one that
            // only a variable bound holds, which walks along the arcs of a fixed charge network.
            let mut pick = (0.0, 0, 0.0);
            for &(j, a) in &total {
                if p.whole[j] || a.abs() < 1e-9 {
                    continue;
                }
                let simple = (x[j] - lo[j]).min(hi[j] - x[j]);
                let mut free = simple;
                for l in &self.lower[j] {
                    free = free.min(x[j] - l.slope * x[l.y] - l.base);
                }
                for l in &self.upper[j] {
                    free = free.min(l.slope * x[l.y] + l.base - x[j]);
                }
                let rank = if free > 1e-6 { 1.0 + free } else if simple > 1e-6 { simple / (1.0 + simple) } else { 0.0 };
                if rank > pick.0 {
                    pick = (rank, j, a);
                }
            }
            let (_, j, a) = pick;
            if a == 0.0 {
                return;
            }
            let mut next: Option<(f64, usize, f64)> = None;
            for (r, v) in p.cols.at(j).take(200) {
                if weights.iter().any(|w| w.0 == r) || p.rows.len(r) > 500 {
                    continue;
                }
                let gap = (activity[r] - p.row_lo[r]).min(p.row_hi[r] - activity[r]).max(0.0) / (1.0 + activity[r].abs());
                let score = gap + 0.001 * p.rows.len(r) as f64;
                if gap < 0.1 && next.is_none_or(|n| score < n.0) {
                    next = Some((score, r, v));
                }
            }
            let Some((_, r, v)) = next else { return };
            let k = -a / v;
            if !(1e-5..1e5).contains(&k.abs()) {
                return;
            }
            weights.push((r, k));
            for (c, v) in p.rows.at(r) {
                match total.iter_mut().find(|e| e.0 == c) {
                    Some(e) => e.1 += k * v,
                    None => total.push((c, k * v)),
                }
            }
            total.retain(|e| e.0 != j);
        }
    }
}

/// Deepest cuts first, without those that are nearly parallel to one already taken.
pub fn select(found: Vec<Cut>, most: usize) -> Vec<Cut> {
    split(found, most, PARALLEL[0]).0
}

/// The same with the cuts that were not taken.
fn split(mut found: Vec<Cut>, most: usize, parallel: f64) -> (Vec<Cut>, Vec<Cut>) {
    // Short cuts keep the program fast.
    let score = |c: &Cut| c.depth * (1.0 + 1.0 / (1.0 + c.row.len() as f64 / 20.0));
    found.sort_by(|a, b| score(b).total_cmp(&score(a)));
    let (mut taken, mut others): (Vec<Cut>, Vec<Cut>) = (Vec::new(), Vec::new());
    let mut norms: Vec<f64> = Vec::new();
    for cut in found {
        if taken.len() >= most {
            others.push(cut);
            continue;
        }
        let norm = cut.row.iter().map(|e| e.1 * e.1).sum::<f64>().sqrt();
        let near = taken.iter().zip(&norms).any(|(t, n)| {
            let (mut a, mut b, mut dot) = (0, 0, 0.0);
            while a < t.row.len() && b < cut.row.len() {
                match t.row[a].0.cmp(&cut.row[b].0) {
                    std::cmp::Ordering::Less => a += 1,
                    std::cmp::Ordering::Greater => b += 1,
                    std::cmp::Ordering::Equal => {
                        dot += t.row[a].1 * cut.row[b].1;
                        (a, b) = (a + 1, b + 1);
                    }
                }
            }
            dot > parallel * n * norm
        });
        if near {
            others.push(cut);
        } else {
            taken.push(cut);
            norms.push(norm);
        }
    }
    (taken, others)
}

/// Proves a cut without a split from the rows behind it. Returns its row in the exact model and the same for the program.
pub type Judge<'a> = dyn FnMut(&Cut, &[Source]) -> Option<(usize, Vec<(usize, f64)>, f64)> + 'a;

/// Most cuts that wait for another chance.
const POOL: usize = 20_000;
/// Least share of all the progress so far that a round has to add once the fair share of the time is over.
const WORTH: f64 = 0.05;
/// Most cuts per round that a judge has to look at.
const ASKED: usize = 60;

/// Rounds of cuts that the time has stopped, to go on with later.
pub struct Rest<'p> {
    separator: Separator<'p>,
    pool: Vec<(Cut, u32)>,
    idle: Vec<u32>,
    round: usize,
    stalled: usize,
    /// Present limit of `PARALLEL`.
    parallel: f64,
    first: f64,
    last: f64,
    /// Cuts of a solve that was cut off, and how far it came.
    half: Option<(Vec<Cut>, Basis)>,
}

/// Rounds of cuts until the bound stops moving. The cuts that stayed are in `cuts`. `limit` is the
/// value that a better point must stay below. Returns the last bound, `None` when no better point
/// exists. After `fair` only rounds that still gain keep it going, until `clock`. A solve that was cut off is taken back, so `lp` may have to be solved again.
/// With `rest` the state is left there if only the time was missing, and the next call goes on from it.
#[allow(clippy::too_many_arguments)]
pub fn strengthen<'p>(
    p: &'p Problem,
    lp: &mut Simplex,
    cuts: &mut Vec<Cut>,
    lo: &[f64],
    hi: &[f64],
    limit: f64,
    rounds: usize,
    mut judge: Option<&mut Judge>,
    rest: Option<&mut Option<Rest<'p>>>,
    fair: &Clock,
    clock: &Clock,
) -> Option<f64> {
        // Implied integers may have fractional bounds, which a rounding argument cannot start from.
    let snap = |v: &[f64], round: fn(f64) -> f64| -> Vec<f64> { v.iter().zip(&p.whole).map(|(&v, &w)| if w { round(v) } else { v }).collect() };
    let (lo, hi) = (&snap(lo, |v| (v - 1e-6).ceil())[..], &snap(hi, |v| (v + 1e-6).floor())[..]);
    let keeps = rest.is_some();
    let mut nowhere = None;
    let rest = rest.unwrap_or(&mut nowhere);
    let Rest { mut separator, mut pool, mut idle, round: begin, mut stalled, mut parallel, first, mut last, mut half } = match rest.take() {
        Some(r) => {
            // The bounds may have changed since.
            match lp.solve(clock, usize::MAX) {
                Status::Optimal => {}
                Status::Infeasible => return None,
                _ => {
                    let last = r.last;
                    *rest = Some(r).filter(|_| clock.over());
                    return Some(last);
                }
            }
            Rest { last: r.last.max(lp.floor()), ..r }
        }
        None => Rest {
            separator: Separator::new(p, judge.is_some(), lo, hi),
            pool: Vec::new(),
            idle: vec![0; cuts.len()],
            round: 0,
            stalled: 0,
            parallel: PARALLEL[0],
            first: lp.floor(),
            last: lp.floor(),
            half: None,
        },
    };
    let mut gained = INF;
    for round in begin..rounds {
        let x = lp.values();
        if last >= limit || !(0..p.n).any(|j| p.whole[j] && (x[j] - x[j].round()).abs() > 1e-6) {
            break;
        }
        if clock.over() || fair.over() && gained < WORTH * (last - first) {
            if keeps {
                *rest = Some(Rest { separator, pool, idle, round, stalled, parallel, first, last, half });
                return Some(last);
            }
            break;
        }
        // Seconds for finding cuts, unknown after a break.
        let mut finding = None;
        let (new, reached) = if let Some((new, basis)) = half.take() {
            (new, Some(basis))
        } else {
            separator.patient = stalled == 0;
            let start = clock.elapsed();
            let mut found = separator.separate(lp, cuts, &x, lo, hi, round, &clock.slice(0.5));
            // Cuts that were not taken before may cut off the new point as well.
            for (mut c, age) in std::mem::take(&mut pool) {
                c.depth = (c.row.iter().map(|&(j, a)| a * x[j]).sum::<f64>() - c.rhs) / c.row.iter().map(|e| e.1 * e.1).sum::<f64>().sqrt();
                if c.depth > 1e-4 {
                    found.push(c);
                } else if age < 10 {
                    pool.push((c, age + 1));
                }
            }
            finding = Some(clock.elapsed() - start);
            let (mut new, others) = split(found, 100 + p.m / 4, parallel);
            pool.extend(others.into_iter().map(|c| (c, 0)));
            pool.truncate(POOL);
            if let Some(judge) = &mut judge {
                let rows = Rows { p, cuts };
                let mut more = select(std::mem::take(&mut separator.covers), ASKED);
                more.retain_mut(|c| {
                    let from: Option<Vec<Source>> = c.from.iter().map(|&i| rows.source(i)).collect();
                    let given = from.filter(|_| !clock.over()).and_then(|f| judge(c, &f));
                    let Some((exact, row, rhs)) = given else { return false };
                    (c.row, c.rhs, c.exact) = (row, rhs, Some(exact));
                    true
                });
                new.extend(more);
            }
            if new.is_empty() {
                if separator.patient && separator.orders.as_ref().is_some_and(|t| !t.is_empty()) {
                    stalled = 1;
                    continue;
                }
                break;
            }
            (new, None)
        };
        // The state before, in case that the program becomes too hard.
        let (basis, old) = (lp.basis(), cuts.len());
        let rows: Vec<_> = new.iter().map(|c| (c.row.clone(), -INF, c.rhs)).collect();
        lp.append(&rows);
        cuts.extend(new);
        idle.resize(cuts.len(), 0);
        if let Some(reached) = reached {
            lp.set_basis(&reached);
        }
        let start = clock.elapsed();
        let status = lp.solve(clock, usize::MAX);
        let solving = clock.elapsed() - start;
        if finding.is_some_and(|f| stalled == 0 && 3.0 * solving < f) {
            parallel = (1.5 * parallel).min(PARALLEL[1]);
        } else if finding.is_some_and(|f| solving > f) {
            parallel = (parallel / 1.5).max(PARALLEL[0]);
        }
        if status == Status::Infeasible {
            return None;
        }
        if status != Status::Optimal {
            half = (keeps && clock.over()).then(|| (cuts[old..].to_vec(), lp.basis()));
            lp.set_basis(&basis);
            let keep: Vec<bool> = (0..lp.rows()).map(|i| i < p.m + old).collect();
            let kept = lp.retain_rows(&keep);
            retain(cuts, &mut idle, &kept[p.m..]);
            if half.is_some() {
                *rest = Some(Rest { separator, pool, idle, round, stalled, parallel, first, last, half });
            }
            return Some(last);
        }
        for k in 0..cuts.len() {
            idle[k] = if lp.is_basic(p.n + p.m + k) { idle[k] + 1 } else { 0 };
        }
        if idle.iter().any(|&k| k >= 3) {
            let keep: Vec<bool> = (0..lp.rows()).map(|i| i < p.m || idle[i - p.m] < 3).collect();
            let kept = lp.retain_rows(&keep);
            retain(cuts, &mut idle, &kept[p.m..]);
            if lp.solve(clock, usize::MAX) != Status::Optimal {
                if keeps && clock.over() {
                    *rest = Some(Rest { separator, pool, idle, round: round + 1, stalled, parallel, first, last, half });
                }
                return Some(last);
            }
        }
        let value = lp.floor();
        let gain = value - last;
        gained = gain;
        // Progress is measured against what the cuts gained so far.
        stalled = if gain > 0.02 * (value - first) + 1e-9 * value.abs().max(1.0) { 0 } else { stalled + 1 };
        last = value;
        if stalled >= 10 {
            break;
        }
    }
    // Only cuts that bind go into the tree.
    let keep: Vec<bool> = (0..lp.rows()).map(|i| i < p.m || !lp.is_basic(p.n + i)).collect();
    if keep.iter().any(|k| !k) {
        let kept = lp.retain_rows(&keep);
        retain(cuts, &mut idle, &kept[p.m..]);
    }
    Some(last)
}

fn retain(cuts: &mut Vec<Cut>, idle: &mut Vec<u32>, kept: &[bool]) {
    let mut k = 0;
    cuts.retain(|_| (kept[k], k += 1).0);
    k = 0;
    idle.retain(|_| (kept[k], k += 1).0);
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::mps::Model;

    /// Flows through arcs that share the capacity of a 0-1 column, so that sums of several rows give cuts.
    fn network(rng: &mut Rng) -> Model {
        let (arcs, flows, nodes) = (3 + rng.below(3), 2 + rng.below(2), 2 + rng.below(3));
        let n = arcs * (1 + flows);
        let (mut rows, mut row_lower, mut row_upper) = (Vec::new(), Vec::new(), Vec::new());
        for a in 0..arcs {
            let mut row: Vec<(usize, f64)> = (0..flows).map(|f| (arcs + a * flows + f, 1.0)).collect();
            row.insert(0, (a, -((3 + rng.below(12)) as f64)));
            rows.push(row);
            row_lower.push(-INF);
            row_upper.push(0.0);
        }
        // Every arc leaves one node and may enter another one.
        let ends: Vec<(usize, usize)> = (0..arcs).map(|_| (rng.below(nodes), rng.below(nodes + 1))).collect();
        for f in 0..flows {
            for v in 0..nodes {
                let row: Vec<(usize, f64)> = (0..arcs)
                    .map(|a| (arcs + a * flows + f, f64::from(u8::from(ends[a].0 == v)) - f64::from(u8::from(ends[a].1 == v))))
                    .filter(|e| e.1 != 0.0)
                    .collect();
                if row.is_empty() {
                    continue;
                }
                let need = rng.below(5) as f64;
                rows.push(row);
                row_lower.push(need);
                row_upper.push(if rng.below(2) == 0 { need } else { INF });
            }
        }
        let cost = (0..n).map(|j| if j < arcs { 5.0 + rng.below(20) as f64 } else { rng.below(3) as f64 }).collect();
        let integer = (0..n).map(|j| j < arcs).collect();
        let upper = (0..n).map(|j| if j < arcs { 1.0 } else { INF }).collect();
        Model { cost, integer, lower: vec![0.0; n], upper, rows, row_lower, row_upper, ..Model::default() }
    }

    /// Cuts for programs with continuous columns: with the cut as its cost, no choice of the whole columns gets beyond it.
    /// Later rounds build on the cuts of the earlier ones.
    #[test]
    fn cuts_keep_mixed_points() {
        let mut rng = Rng::new(8);
        // Facts, cuts, cuts from later rounds, and cuts from walks.
        let (mut implied, mut seen, mut later, mut walked) = (0, 0, 0, 0);
        for case in 0..2500 {
            let model = if case % 5 < 3 { super::super::tree::tests::random(&mut rng).0 } else { network(&mut rng) };
            let clock = Clock::new(20.0);
            let Ok(p) = Problem::new(&model, &clock) else { continue };
            let mut lp = Simplex::new(p.rows.clone(), &p.cost, &p.lo, &p.hi, &p.row_lo, &p.row_hi);
            if lp.solve(&clock, usize::MAX) != Status::Optimal {
                continue;
            }
            let mut separator = Separator::new(&p, false, &p.lo, &p.hi);
            let mut cuts: Vec<Cut> = Vec::new();
            for round in 0..4 {
                let x = lp.values();
                let mut found = separator.separate(&lp, &cuts, &x, &p.lo, &p.hi, round, &clock);
                let rows = Rows { p: &p, cuts: &cuts };
                let activity: Vec<f64> = (0..p.m + cuts.len()).map(|i| rows.activity(i, &x)).collect();
                let before = found.len();
                separator.walks(&rows, &x, &activity, &p.lo, &p.hi, &mut found, &clock);
                walked += found.len() - before;
                for cut in &found {
                    seen += 1;
                    later += usize::from(round > 0);
                    let mut cost = vec![0.0; p.n];
                    cut.row.iter().for_each(|&(j, a)| cost[j] = -a);
                    let mut one = Simplex::new(p.rows.clone(), &cost, &p.lo, &p.hi, &p.row_lo, &p.row_hi);
                    let whole: Vec<usize> = (0..p.n).filter(|&j| p.integer[j]).collect();
                    let mut v: Vec<f64> = whole.iter().map(|&j| p.lo[j]).collect();
                    'all: loop {
                        whole.iter().zip(&v).for_each(|(&j, &v)| one.set_bounds(j, v, v));
                        let status = one.solve(&clock, usize::MAX);
                        assert!(matches!(status, Status::Optimal | Status::Infeasible), "{case} {round} {cut:?}");
                        if status == Status::Optimal {
                            assert!(-one.objective() <= cut.rhs + 1e-6, "{case} {round} {cut:?} {:?} {}", one.values(), -one.objective());
                        }
                        for (k, &j) in whole.iter().enumerate() {
                            v[k] += 1.0;
                            if v[k] <= p.hi[j] {
                                continue 'all;
                            }
                            v[k] = p.lo[j];
                        }
                        break;
                    }
                }
                let new = select(found, 20);
                lp.append(&new.iter().map(|c| (c.row.clone(), -INF, c.rhs)).collect::<Vec<_>>());
                cuts.extend(new);
                if lp.solve(&clock, usize::MAX) != Status::Optimal {
                    break;
                }
            }
            implied += separator.implied.map_or(0, |t| t.facts.len());
        }
        assert!(implied > 100 && seen > 1000 && later > 1000 && walked > 1000, "{implied} {seen} {later} {walked}");
    }

    /// Stock that is carried over: what one period makes serves the later ones, so the cuts need sums of several balances.
    /// The walks alone close most of the gap to the best plan, which dynamic programming gives, and never pass it.
    #[test]
    fn walks_close_lot_sizing() {
        let mut rng = Rng::new(5);
        let (mut open, mut left) = (0.0, 0.0);
        for _ in 0..40 {
            let n = 6;
            let demand: Vec<f64> = (0..n).map(|_| 5.0 + rng.below(20) as f64).collect();
            let setup: Vec<f64> = (0..n).map(|_| 30.0 + rng.below(60) as f64).collect();
            let total: f64 = demand.iter().sum();
            // Columns: switches, amounts made, stock after each period.
            let mut m = Model { cost: setup.clone(), integer: (0..3 * n).map(|j| j < n).collect(), lower: vec![0.0; 3 * n], ..Model::default() };
            m.cost.extend((0..2 * n).map(|j| if j < n { 0.0 } else { 1.0 }));
            m.upper = (0..3 * n).map(|j| if j < n { 1.0 } else if j == 3 * n - 1 { 0.0 } else { INF }).collect();
            for t in 0..n {
                let mut balance = vec![(n + t, 1.0), (2 * n + t, -1.0)];
                if t > 0 {
                    balance.push((2 * n + t - 1, 1.0));
                }
                m.rows.push(balance);
                (m.row_lower.push(demand[t]), m.row_upper.push(demand[t]));
                m.rows.push(vec![(t, -total), (n + t, 1.0)]);
                (m.row_lower.push(-INF), m.row_upper.push(0.0));
            }
            let mut best = vec![0.0; n + 1];
            for t in (0..n).rev() {
                let mut held = 0.0;
                best[t] = INF;
                for end in t..n {
                    held += (end - t) as f64 * demand[end];
                    best[t] = f64::min(best[t], setup[t] + held + best[end + 1]);
                }
            }
            let clock = Clock::new(20.0);
            let p = Problem::new(&m, &clock).unwrap();
            let mut lp = Simplex::new(p.rows.clone(), &p.cost, &p.lo, &p.hi, &p.row_lo, &p.row_hi);
            assert_eq!(lp.solve(&clock, usize::MAX), Status::Optimal);
            let first = lp.objective();
            let mut separator = Separator::new(&p, false, &p.lo, &p.hi);
            let mut cuts: Vec<Cut> = Vec::new();
            for _ in 0..30 {
                let x = lp.values();
                let rows = Rows { p: &p, cuts: &cuts };
                let activity: Vec<f64> = (0..p.m + cuts.len()).map(|i| rows.activity(i, &x)).collect();
                let mut found = Vec::new();
                separator.walks(&rows, &x, &activity, &p.lo, &p.hi, &mut found, &clock);
                let new = select(found, 50);
                if new.is_empty() {
                    break;
                }
                lp.append(&new.iter().map(|c| (c.row.clone(), -INF, c.rhs)).collect::<Vec<_>>());
                cuts.extend(new);
                assert_eq!(lp.solve(&clock, usize::MAX), Status::Optimal);
            }
            assert!(lp.objective() <= best[0] + 1e-5, "{} {}", lp.objective(), best[0]);
            (open, left) = (open + best[0] - first, left + best[0] - lp.objective());
        }
        assert!(left < 0.15 * open, "{left} of {open}");
    }

    /// Every cut of every kind holds at all points of random programs with 0-1 columns, and each new kind occurs.
    #[test]
    fn cuts_keep_all_points() {
        let mut rng = Rng::new(3);
        let mut seen = [0; 4];
        for case in 0..1500 {
            let n = 6 + rng.below(6);
            // Pairs and small sets of values that exclude each other, equations with odd sides, or weights.
            let kind = case % 3;
            let (mut rows, mut row_lower, mut row_upper) = (Vec::new(), Vec::new(), Vec::new());
            for _ in 0..n + rng.below(2 * n) {
                let mut row: Vec<(usize, f64)> = (0..n).filter(|_| rng.unit() < 3.0 / n as f64).map(|j| (j, 1.0)).collect();
                if row.len() < 2 {
                    continue;
                }
                let mut b = [1.0, (row.len() / 2) as f64, 7.0][kind];
                for e in &mut row {
                    if kind == 2 {
                        e.1 = 1.0 + rng.below(7) as f64;
                    }
                    if rng.below(4) == 0 {
                        b -= e.1;
                        e.1 = -e.1;
                    }
                }
                rows.push(row);
                row_upper.push(b);
                row_lower.push(if kind == 1 && rng.below(4) == 0 { b } else { -INF });
            }
            let cost: Vec<f64> = (0..n).map(|_| rng.below(21) as f64 - 12.0).collect();
            let model = Model { cost, integer: vec![true; n], lower: vec![0.0; n], upper: vec![1.0; n], rows, row_lower, row_upper, ..Model::default() };
            let clock = Clock::new(20.0);
            let Ok(p) = Problem::new(&model, &clock) else { continue };
            let mut lp = Simplex::new(p.rows.clone(), &p.cost, &p.lo, &p.hi, &p.row_lo, &p.row_hi);
            if lp.solve(&clock, usize::MAX) != Status::Optimal {
                continue;
            }
            let x = lp.values();
            let fits = |v: &[f64]| (0..p.m).all(|i| {
                let sum: f64 = p.rows.at(i).map(|(j, a)| a * v[j]).sum();
                sum >= p.row_lo[i] - 1e-9 && sum <= p.row_hi[i] + 1e-9
            }) && (0..n).all(|j| p.lo[j] <= v[j] && v[j] <= p.hi[j]);
            let points: Vec<Vec<f64>> = (0..1u32 << n).map(|k| (0..n).map(|j| f64::from(k >> j & 1)).collect()).filter(|v: &Vec<f64>| fits(v)).collect();
            let mut separator = Separator::new(&p, false, &p.lo, &p.hi);
            seen[0] += separator.cliques.separate(&x, false, &clock).len();
            let rows = Rows { p: &p, cuts: &[] };
            let activity: Vec<f64> = (0..p.m).map(|i| rows.activity(i, &x)).collect();
            seen[1] += separator.odd_sums(&activity, &x, &p.lo, &p.hi, &clock).len();
            for cut in separator.separate(&lp, &[], &x, &p.lo, &p.hi, 0, &clock) {
                seen[2] += 1;
                for v in &points {
                    assert!(cut.row.iter().map(|&(j, a)| a * v[j]).sum::<f64>() <= cut.rhs + 1e-6, "{case} {cut:?} {v:?}");
                }
            }
            // The rows that a clique, an implication or a fixed column names are enough for it.
            let mut claims: Vec<(Vec<(usize, f64)>, f64, Vec<usize>)> = Vec::new();
            let mut t = separator.implied.take().unwrap();
            for c in separator.cliques.separate(&x, true, &clock) {
                let mut from = c.from;
                for [a, b] in c.pairs {
                    let rows = t.rows_behind(a.0, a.1, Some(b.0));
                    from.extend(if rows.is_empty() { t.rows_behind(b.0, b.1, Some(a.0)) } else { rows });
                }
                claims.push((c.row, c.rhs, from));
            }
            for f in t.facts.clone() {
                if let Some(s) = t.step(f, &p.lo, &p.hi) {
                    seen[3] += 1;
                    claims.push((s.row, s.rhs, t.rows_behind(f.x as usize, f.one, Some(f.y as usize))));
                }
            }
            for (j, one) in t.fixed.clone() {
                claims.push((vec![(j as usize, if one { 1.0 } else { -1.0 })], if one { 0.0 } else { -1.0 }, t.rows_behind(j as usize, one, None)));
            }
            for (row, rhs, from) in claims {
                assert!(!from.is_empty(), "{case} {row:?}");
                for v in (0..1u32 << n).map(|k| (0..n).map(|j| f64::from(k >> j & 1)).collect::<Vec<f64>>()) {
                    let inside = from.iter().all(|&i| {
                        let sum: f64 = p.rows.at(i).map(|(j, a)| a * v[j]).sum();
                        sum >= p.row_lo[i] - 1e-9 && sum <= p.row_hi[i] + 1e-9
                    });
                    assert!(!inside || row.iter().map(|&(j, a)| a * v[j]).sum::<f64>() <= rhs + 1e-9, "{case} {row:?} {rhs} {from:?}");
                }
            }
        }
        assert!(seen.iter().all(|&k| k > 100), "{seen:?}");
    }
}
