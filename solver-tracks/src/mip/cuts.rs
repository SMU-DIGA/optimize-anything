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
//! walk along rows (`HighsPathSeparator.cpp`).
//!
//! Simplifications: no clique, zero-half or implied bound separators. All
//! cuts are globally valid and only the root separates.
use super::problem::{Problem, INF};
use super::simplex::{Simplex, Status};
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
}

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

/// Largest cosine between two cuts of one round.
const PARALLEL: f64 = 0.5;

/// Mixed-integer rounding function.
#[inline]
fn round_down(a: f64, f: f64) -> f64 {
    let low = (a + 1e-9).floor();
    low + ((a - low).max(0.0) - f).max(0.0) / (1.0 - f)
}

impl<'p> Separator<'p> {
    pub fn new(p: &'p Problem, proved: bool) -> Self {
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
        Self { p, lower, upper, whole, sum: vec![0.0; p.n], used: vec![false; p.n], list: Vec::new(), rng: Rng::new(p.n as u64), proved, covers: Vec::new() }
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
            if p.rows.len(i) == 2 && p.rows.at(i).any(|(j, _)| !p.whole[j]) {
                // A variable bound, which every other row already uses.
                continue;
            }
            self.chain(&rows, i, 0.0, x, &activity, lo, hi, &mut found);
            // Another way through the rows, because the widest one repeats itself.
            self.chain(&rows, i, 1.0, x, &activity, lo, hi, &mut found);
        }
        found
    }

    /// Starts at row `i` and adds rows that cancel a continuous column away from its bounds.
    /// `chance` above zero mixes the order of the columns.
    #[allow(clippy::too_many_arguments)]
    fn chain(&mut self, rows: &Rows, i: usize, chance: f64, x: &[f64], activity: &[f64], lo: &[f64], hi: &[f64], found: &mut Vec<Cut>) {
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
                let rank = rank * (1.0 - chance * self.rng.unit());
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
pub fn select(mut found: Vec<Cut>, most: usize) -> Vec<Cut> {
    // Short cuts keep the program fast.
    let score = |c: &Cut| c.depth * (1.0 + 1.0 / (1.0 + c.row.len() as f64 / 20.0));
    found.sort_by(|a, b| score(b).total_cmp(&score(a)));
    let mut taken: Vec<Cut> = Vec::new();
    let mut norms: Vec<f64> = Vec::new();
    for cut in found {
        if taken.len() >= most {
            break;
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
            dot > PARALLEL * n * norm
        });
        if !near {
            taken.push(cut);
            norms.push(norm);
        }
    }
    taken
}

/// Proves a cut without a split from the rows behind it. Returns its row in the exact model and the same for the program.
pub type Judge<'a> = dyn FnMut(&Cut, &[Source]) -> Option<(usize, Vec<(usize, f64)>, f64)> + 'a;

/// Most cuts per round that a judge has to look at.
const ASKED: usize = 60;

/// Rounds of cuts until the bound stops moving. The cuts that stayed are in `cuts`. `limit` is the
/// value that a better point must stay below. Returns the last bound, `None` when no better point
/// exists. A solve that was cut off is taken back, so `lp` may have to be solved again.
#[allow(clippy::too_many_arguments)]
pub fn strengthen(
    p: &Problem,
    lp: &mut Simplex,
    cuts: &mut Vec<Cut>,
    lo: &[f64],
    hi: &[f64],
    limit: f64,
    rounds: usize,
    mut judge: Option<&mut Judge>,
    clock: &Clock,
) -> Option<f64> {
    let mut separator = Separator::new(p, judge.is_some());
    // Implied integers may have fractional bounds, which a rounding argument cannot start from.
    let snap = |v: &[f64], round: fn(f64) -> f64| -> Vec<f64> { v.iter().zip(&p.whole).map(|(&v, &w)| if w { round(v) } else { v }).collect() };
    let (lo, hi) = (&snap(lo, |v| (v - 1e-6).ceil())[..], &snap(hi, |v| (v + 1e-6).floor())[..]);
    let mut idle: Vec<u32> = vec![0; cuts.len()];
    let mut last = lp.objective();
    let first = last;
    let mut stalled = 0;
    for round in 0..rounds {
        let x = lp.values();
        if clock.over() || last >= limit || !(0..p.n).any(|j| p.whole[j] && (x[j] - x[j].round()).abs() > 1e-6) {
            break;
        }
        let found = separator.separate(lp, cuts, &x, lo, hi, round, &clock.slice(0.5));
        let mut new = select(found, 100 + p.m / 4);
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
            break;
        }
        // The state before, in case that the program becomes too hard.
        let (basis, old) = (lp.basis(), cuts.len());
        let rows: Vec<_> = new.iter().map(|c| (c.row.clone(), -INF, c.rhs)).collect();
        lp.append(&rows);
        cuts.extend(new);
        idle.resize(cuts.len(), 0);
        let status = lp.solve(clock, usize::MAX);
        if status == Status::Infeasible {
            return None;
        }
        if status != Status::Optimal {
            lp.set_basis(&basis);
            let keep: Vec<bool> = (0..lp.rows()).map(|i| i < p.m + old).collect();
            let kept = lp.retain_rows(&keep);
            retain(cuts, &mut idle, &kept[p.m..]);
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
                return Some(last);
            }
        }
        let value = lp.objective();
        let gain = value - last;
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
