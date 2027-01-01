//! Certified branch and cut on the original model. The evidence is a priced tree, see `tools/tracks/check/tree.py`.
//!
//! The search itself works on a presolved model with tolerances, so nothing that it closes is a proof.
//! This part starts again with the value to prove. All data become integers first. Then
//! lemmas join the rows: bounds of columns that follow from a row, whole-number rows for them, claims of the
//! presolve (`library`), mixed-integer rounding cuts, whose split proof has one price vector on either side
//! (`cuts::Why`), and cover cuts (`lemmas`).
//! The tree uses floating point only to find prices and branching columns. Each node repeats the exact steps of
//! the checker, and it closes here exactly if it closes there.
//!
//! Simplifications: no conflict analysis or propagation below the root.
use super::branch::{self, End, Rules, Step};
use super::cuts::{strengthen, Cut, Source, Why};
use super::problem::{Problem, INF};
use super::simplex::{Basis, Simplex, Sparse, Status};
use super::structured::{base64, certify::{change, integer, natural}};
use crate::mps::Model;
use crate::util::Clock;
use serde_json::{json, Value};
use std::collections::HashMap;
use std::rc::Rc;

pub mod lemmas;
mod library;
use lemmas::{Claim, Prover};
use library::Library;

type Side = [Option<i64>; 2];

/// Largest number that enters the exact model.
const LARGE: i128 = 1 << 60;
/// Relative distance to the best value at which a proof ends if the costs have no common step.
const SLACK: f64 = 1e-7;
/// Columns whose loss is measured per node, the dual steps for each, and the observations that make it reliable.
const TRIALS: usize = 8;
const STEPS: usize = 100;
const RELIABLE: u32 = 4;
/// Sizes of the integer rows of the cuts, from short proofs to exact ones.
const GRAIN: [f64; 4] = [1048576.0, 134217728.0, 17179869184.0, 2199023255552.0];
/// Bytes of a proof of the optimum, and of one for a lower target.
const LONGEST: usize = 100 << 20;
const SHORT: usize = 1 << 22;
/// Share of the time for lower targets if the proof of the optimum fails, and how many there are at first.
const CLIMB: f64 = 0.2;
const STAIRS: f64 = 32.0;
/// Largest part of a bound, far enough below 128 bits for the sums.
const PART: f64 = 1e35;

/// The shortest decimal of a number as a whole number and a power of ten.
fn decimal(v: f64) -> Option<(i128, i32)> {
    if v == 0.0 {
        return Some((0, 0));
    }
    let text = format!("{v:e}");
    let (digits, power) = text.split_once('e')?;
    let (head, tail) = digits.split_once('.').unwrap_or((digits, ""));
    let mut whole: i128 = format!("{head}{tail}").parse().ok()?;
    let mut power = power.parse::<i32>().ok()? - tail.len() as i32;
    while whole % 10 == 0 {
        (whole, power) = (whole / 10, power + 1);
    }
    Some((whole, power))
}

/// Least number of decimal places that makes all values whole.
fn places(values: impl Iterator<Item = f64>) -> Option<i32> {
    let mut most = 0;
    for v in values {
        most = most.max(-decimal(v)?.1);
    }
    (most <= 12).then_some(most)
}

/// `v` times ten to the power `places`, which has to be whole.
fn whole(v: f64, places: i32) -> Option<i64> {
    let (d, power) = decimal(v)?;
    let out = d.checked_mul(10i128.checked_pow((power + places).try_into().ok()?)?)?;
    (out.abs() < LARGE).then_some(out as i64)
}

struct Row {
    entries: Vec<(u32, i64)>,
    /// Factor between the row of the program and this one.
    by: f64,
}

struct Lemma {
    form: usize,
    scale: i64,
    target: i64,
    proof: Vec<u8>,
    /// Rows with prices or splits.
    uses: Vec<usize>,
}

/// A bound of a column that a row with this single coefficient holds.
#[derive(Clone, Copy)]
struct Fact {
    row: usize,
    by: i64,
}

/// The integer model with its lemmas.
struct Exact {
    /// Units of the integer cost per unit of cost.
    unit: f64,
    cost: Vec<i64>,
    integer: Vec<bool>,
    /// Integer units per unit of a column.
    fine: Vec<f64>,
    bounds: Vec<Side>,
    rows: Vec<Row>,
    sides: Vec<Side>,
    columns: Vec<Vec<(u32, i64)>>,
    /// Rows of the model. The forms follow.
    own: usize,
    lemmas: Vec<Lemma>,
    facts: Vec<[Option<Fact>; 2]>,
    forms: HashMap<Vec<(usize, i64)>, usize>,
}

/// The product, `None` if it is too large.
fn times(a: i128, b: i64) -> Option<i128> {
    match i64::try_from(a) {
        Ok(a) => Some(i128::from(a) * i128::from(b)),
        Err(_) => a.checked_mul(i128::from(b)),
    }
}

/// Numbers beyond 64 bits are strings, since many readers of JSON would round them.
fn written(v: i128) -> Value {
    i64::try_from(v).map_or_else(|_| json!(v.to_string()), |v| json!(v))
}

fn put(prices: &mut Vec<(usize, i128)>, row: usize, by: i128) {
    if by != 0 {
        prices.push((row, by));
    }
}

impl Exact {
    fn new(model: &Model) -> Option<Self> {
        let n = model.cost.len();
        let finite = |v: f64| v.is_finite().then_some(v);
        let digits = places(model.cost.iter().copied())?;
        let mut cost = Vec::with_capacity(n);
        let (mut bounds, mut fine, mut shift) = (Vec::with_capacity(n), Vec::with_capacity(n), Vec::with_capacity(n));
        for j in 0..n {
            let (lo, hi) = (model.lower[j], model.upper[j]);
            let (lo, hi) = if model.integer[j] { (lo.ceil(), hi.floor()) } else { (lo, hi) };
            let k = places([lo, hi].into_iter().filter_map(finite))?;
            let end = |v: f64| finite(v).map_or(Some(None), |v| whole(v, k).map(Some));
            bounds.push([end(lo)?, end(hi)?]);
            fine.push(10f64.powi(k));
            shift.push(k);
        }
        // Costs and rows count per integer unit of the column.
        let digits = (0..n).map(|j| if model.cost[j] == 0.0 { 0 } else { decimal(model.cost[j]).map_or(99, |d| shift[j] - d.1) }).fold(digits, i32::max);
        if digits > 12 {
            return None;
        }
        for (j, k) in shift.iter().enumerate() {
            cost.push(whole(model.cost[j], digits - k)?);
        }
        let mut out = Self {
            unit: 10f64.powi(digits), cost, integer: model.integer.clone(), fine, bounds, rows: Vec::new(), sides: Vec::new(),
            columns: vec![Vec::new(); n], own: model.rows.len(), lemmas: Vec::new(), facts: vec![[None; 2]; n], forms: HashMap::new(),
        };
        for (i, row) in model.rows.iter().enumerate() {
            let ends = [model.row_lower[i], model.row_upper[i]];
            let mut most = places(ends.into_iter().filter_map(finite))?;
            for &(j, a) in row {
                most = most.max(shift[j] - decimal(a)?.1);
            }
            if most > 12 {
                return None;
            }
            let end = |v: f64| finite(v).map_or(Some(None), |v| whole(v, most).map(Some));
            let entries = row.iter().map(|&(j, a)| whole(a, most - shift[j]).map(|a| (j as u32, a))).collect::<Option<Vec<_>>>()?;
            out.push(Row { entries, by: 10f64.powi(most) }, [end(ends[0])?, end(ends[1])?]);
        }
        Some(out)
    }

    fn push(&mut self, row: Row, sides: Side) -> usize {
        let i = self.rows.len();
        for &(j, a) in &row.entries {
            self.columns[j as usize].push((i as u32, a));
        }
        self.rows.push(row);
        self.sides.push(sides);
        i
    }

    /// A row without sides, the same one for the same entries.
    fn form(&mut self, entries: Vec<(usize, i64)>, by: f64) -> usize {
        if let Some(&i) = self.forms.get(&entries) {
            return i;
        }
        let i = self.push(Row { entries: entries.iter().map(|&(j, a)| (j as u32, a)).collect(), by }, [None; 2]);
        self.forms.insert(entries, i);
        i
    }

    /// A row in the units of the program with its sides.
    fn floating(&self, i: usize) -> (Vec<(usize, f64)>, f64, f64) {
        let row = &self.rows[i];
        let entries = row.entries.iter().map(|&(j, a)| (j as usize, a as f64 / row.by * self.fine[j as usize])).collect();
        let [low, high] = self.sides[i].map(|s| s.map(|s| s as f64 / row.by));
        let (low, high) = if row.by > 0.0 { (low, high) } else { (high, low) };
        (entries, low.unwrap_or(-INF), high.unwrap_or(INF))
    }

    /// Best known bound of a column in its integer units: the one of the box, or that of a row.
    fn end(&self, j: usize, high: bool) -> f64 {
        let own = self.bounds[j][usize::from(high)].map(|v| v as f64);
        let fact = self.facts[j][usize::from(high)].and_then(|f| self.sides[f.row][0].map(|s| s as f64 / f.by as f64));
        let pick = if high { f64::min } else { f64::max };
        match (own, fact) {
            (Some(a), Some(b)) => pick(a, b),
            (a, b) => a.or(b).unwrap_or(if high { INF } else { -INF }),
        }
    }

    /// Least value of `r x_j` in a box, after prices on the rows that bound this column. `None` without a bound.
    fn least(&self, j: usize, r: i128, own: Side, sides: &[Side], prices: &mut Vec<(usize, i128)>) -> Option<(i128, i128)> {
        if r == 0 {
            return Some((0, 0));
        }
        let high = r < 0;
        let end = own[usize::from(high)];
        if let Some(f) = self.facts[j][usize::from(high)] {
            let side = i128::from(sides[f.row][0]?);
            let by = i128::from(f.by);
            let better = end.is_none_or(|e| i128::from(e) * by < side);
            if better {
                // With an open box the price goes a little too far, and the rest rests on the other end.
                let mut q = r / by;
                if end.is_none() && r % by != 0 {
                    q += 1;
                }
                let rest = r - q * by;
                let part = match (rest, end, own[usize::from(!high)]) {
                    (0, ..) => 0,
                    (_, Some(e), _) => rest * i128::from(e),
                    (_, None, Some(e)) => rest * i128::from(e),
                    _ => return None,
                };
                put(prices, f.row, q);
                return Some((q * side + part, rest));
            }
        }
        Some((r * i128::from(end?), r))
    }

    /// Exact least cost under prices, with more prices on bound rows where they help. For lemmas, over the whole box.
    fn value(&self, cost: &[(usize, i64)], scale: i64, prices: &mut Vec<(usize, i128)>, sides: &[Side], work: &mut Work) -> Option<i128> {
        let mut total = 0i128;
        for &(j, c) in cost {
            work.add(j, i128::from(c) * i128::from(scale));
        }
        for &(i, y) in prices.iter() {
            for &(j, a) in &self.rows[i].entries {
                work.add(j as usize, -(y * i128::from(a)));
            }
        }
        let mut fine = true;
        for (i, y) in prices.iter() {
            match sides[*i][usize::from(*y < 0)] {
                Some(s) => total += y * i128::from(s),
                None => fine = false,
            }
        }
        for j in std::mem::take(&mut work.list) {
            work.used[j] = false;
            let r = std::mem::take(&mut work.sum[j]);
            match self.least(j, r, self.bounds[j], sides, prices) {
                Some(v) if fine => total += v.0,
                _ => fine = false,
            }
        }
        fine.then_some(total)
    }

    /// Bounds of columns that rows imply, each as a lemma about a row with one entry.
    fn bound_columns(&mut self, clock: &Clock, work: &mut Work) {
        let most = 2 * self.own + 1000;
        for _ in 0..6 {
            let mut changed = false;
            for i in 0..self.own {
                if clock.over() || self.lemmas.len() > most {
                    return;
                }
                for top in [false, true] {
                    let Some(side) = self.sides[i][usize::from(top)] else { continue };
                    // sign * row >= sign * side
                    let sign = if top { -1.0 } else { 1.0 };
                    let (mut sum, mut open, mut last) = (0.0, 0, 0);
                    for &(j, a) in &self.rows[i].entries {
                        let a = sign * a as f64;
                        let v = self.end(j as usize, a > 0.0);
                        if v.is_finite() {
                            sum += a * v;
                        } else {
                            (open, last) = (open + 1, j);
                        }
                    }
                    if open > 1 {
                        continue;
                    }
                    let target = sign * side as f64;
                    for k in 0..self.rows[i].entries.len() {
                        let (j, a) = self.rows[i].entries[k];
                        let (a, j) = (sign * a as f64, j as usize);
                        if open == 1 && last as usize != j {
                            continue;
                        }
                        let high = a < 0.0;
                        let old = self.end(j, high);
                        let rest = if open == 1 { sum } else { sum - a * self.end(j, a > 0.0) };
                        // a x_j >= target - rest
                        let new = (target - rest) / a;
                        let gain = if high { old - new } else { new - old };
                        let width = self.end(j, true) - self.end(j, false);
                        let useful = gain == INF || if self.integer[j] { gain > 1.0 - 1e-6 } else { gain > 0.1 * width.max(1e-3) };
                        if useful && new.abs() < 1e12 && self.bound_column(i, top, j, high, work) {
                            changed = true;
                            if open == 1 {
                                break;
                            }
                            // The sum is out of date now, but what follows from it stays true.
                        }
                    }
                }
            }
            if !changed {
                break;
            }
        }
    }

    fn bound_column(&mut self, i: usize, top: bool, j: usize, high: bool, work: &mut Work) -> bool {
        let Some(&(_, a)) = self.rows[i].entries.iter().find(|e| e.0 as usize == j) else { return false };
        let sign = if high { -1 } else { 1 };
        let size = a.abs();
        // A whole column gets a whole bound.
        let (by, scale) = if self.integer[j] { (sign, size) } else { (sign * size, 1) };
        let cost = vec![(j, by)];
        let mut prices = vec![(i, if top { -1 } else { 1 })];
        let sides = std::mem::take(&mut self.sides);
        // The old bound of the same column must not take part, or it proves only itself.
        let old = self.facts[j][usize::from(high)].take();
        let target = self.value(&cost, scale, &mut prices, &sides, work);
        self.sides = sides;
        self.facts[j][usize::from(high)] = old;
        let Some(target) = target.filter(|t| t.abs() < LARGE).map(|t| t as i64) else { return false };
        let side = target.div_euclid(scale) + i64::from(target.rem_euclid(scale) > 0);
        let new = side as f64 / by as f64;
        let before = self.end(j, high);
        if if high { new >= before } else { new <= before } {
            return false;
        }
        let (mut proof, mut uses) = (Vec::new(), Vec::new());
        if !step(&mut proof, &mut prices, &mut uses) {
            return false;
        }
        let row = self.form(cost, 1.0);
        self.sides[row][0] = Some(self.sides[row][0].map_or(side, |s| s.max(side)));
        self.lemmas.push(Lemma { form: row - self.own, scale, target, proof, uses });
        self.facts[j][usize::from(high)] = Some(Fact { row, by });
        true
    }

    /// Cuts large coefficients of whole columns in one-sided rows. With `row <= b`, the largest activity `M` and
    /// `d = M - b`, a coefficient above `d` may fall to `d` if the side falls by the same at the bound of the column: away
    /// from that bound the row holds in any case. The proof goes through these columns one by one.
    fn tighten(&mut self, i: usize, work: &mut Work) -> Option<usize> {
        let (sign, side) = match self.sides[i] {
            [None, Some(b)] => (1, i128::from(b)),
            [Some(a), None] => (-1, -i128::from(a)),
            _ => return None,
        };
        let row: Vec<(usize, i64)> = self.rows[i].entries.iter().map(|&(j, a)| (j as usize, sign * a)).collect();
        let mut most = 0i128;
        for &(j, a) in &row {
            most += -self.least(j, -i128::from(a), self.bounds[j], &self.sides, &mut Vec::new())?.0;
        }
        let d = most - side;
        if d <= 0 {
            return None;
        }
        let large: Vec<(usize, bool, i64)> = row.iter()
            .filter(|&&(j, a)| self.integer[j] && i128::from(a).abs() > d && self.bounds[j][0] != self.bounds[j][1])
            .filter_map(|&(j, a)| self.bounds[j][usize::from(a > 0)].filter(|_| self.bounds[j][usize::from(a < 0)].is_some()).map(|b| (j, a > 0, b)))
            .filter(|&(j, high, b)| self.end(j, high) == b as f64)
            .collect();
        if large.is_empty() {
            return None;
        }
        let mut cost: Vec<(usize, i64)> = row.iter().map(|&(j, a)| {
            let cut = large.binary_search_by_key(&j, |l| l.0).is_ok();
            (j, if cut { -a.signum() * d as i64 } else { -a })
        }).collect();
        cost.sort_unstable();
        let kept: Vec<(usize, Side)> = large.iter().map(|l| (l.0, self.bounds[l.0])).collect();
        let (mut proof, mut uses) = (Vec::new(), Vec::new());
        let mut target: Option<i128> = None;
        let mut fine = true;
        for (k, &(j, high, b)) in large.iter().enumerate() {
            // The part away from the bound comes first. Each column before this one is settled.
            natural(&mut proof, 3 + 2 * (j - k) as u64 + u64::from(!high));
            let [Some(lo), Some(hi)] = self.bounds[j] else { unreachable!() };
            if hi - lo > 1 {
                natural(&mut proof, if high { hi - 1 - lo } else { 0 } as u64);
            }
            self.bounds[j] = if high { [Some(lo), Some(hi - 1)] } else { [Some(lo + 1), Some(hi)] };
            let mut prices = Vec::new();
            let value = self.value(&cost, 1, &mut prices, &self.sides, work);
            // Prices of the other part start from those of its parent, which has none.
            fine &= value.is_some() && step(&mut proof, &mut prices, &mut uses);
            target = target.map_or(value, |t| value.map(|v| v.min(t)));
            self.bounds[j] = [Some(b); 2];
        }
        let mut prices = vec![(i, -i128::from(sign))];
        let value = self.value(&cost, 1, &mut prices, &self.sides, work);
        fine &= value.is_some() && step(&mut proof, &mut prices, &mut uses);
        for (j, own) in kept {
            self.bounds[j] = own;
        }
        let target = target.zip(value).map(|(a, b)| a.min(b)).filter(|t| fine && t.abs() < LARGE)?;
        let by = -self.rows[i].by * sign as f64;
        let new = self.form(cost, by);
        self.sides[new][0] = Some(self.sides[new][0].map_or(target as i64, |s| s.max(target as i64)));
        self.lemmas.push(Lemma { form: new - self.own, scale: 1, target: target as i64, proof, uses });
        Some(new)
    }

    /// Adds a cut and what it stands on. Returns its row.
    fn learn(&mut self, why: &Rc<Why>, origin: &[usize], known: &mut HashMap<*const Why, Option<usize>>, work: &mut Work) -> Option<usize> {
        let key = Rc::as_ptr(why);
        if let Some(&row) = known.get(&key) {
            return row;
        }
        let mut sources = [Vec::new(), Vec::new()];
        let mut fine = true;
        for (list, side) in sources.iter_mut().zip(&why.sides) {
            for (source, by) in &side.0 {
                match source {
                    // The factor of a cut is negative, because its integer row has the other sign.
                    Source::Row(i) => list.push((origin[*i], by / self.rows[origin[*i]].by)),
                    Source::Exact(i) => list.push((*i, by / self.rows[*i].by)),
                    Source::Cut(w) => match self.learn(w, origin, known, work) {
                        Some(i) => list.push((i, by / self.rows[i].by)),
                        None => fine = false,
                    },
                }
            }
        }
        let row = if fine { self.add_cut(why, &sources, work) } else { None };
        known.insert(key, row);
        row
    }

    fn add_cut(&mut self, why: &Why, sources: &[Vec<(usize, f64)>; 2], work: &mut Work) -> Option<usize> {
        let limit = why.limit;
        // The integer units of whole columns are the columns themselves.
        let split = self.form(why.whole.clone(), 1.0);
        let top = why.row.iter().fold(0.0f64, |t, e| t.max((e.1 / self.fine[e.0]).abs()));
        let largest = sources.iter().flatten().fold(0.0f64, |t, e| t.max(e.1.abs())).max(why.sides[1].1.abs());
        let mut best: Option<(i64, f64, Vec<(usize, i64)>, Vec<u8>, Vec<usize>)> = None;
        for grain in GRAIN {
            // The integer row `form x >= target` is minus the cut.
            let size = grain / top;
            if size * largest > 1e17 {
                break;
            }
            let cost: Vec<(usize, i64)> = why.row.iter().map(|&(j, a)| (j, (-a / self.fine[j] * size).round() as i64)).filter(|e| e.1 != 0).collect();
            let (mut proof, mut uses) = (Vec::new(), vec![split]);
            natural(&mut proof, 2);
            natural(&mut proof, (split - self.own) as u64);
            integer(&mut proof, limit);
            let mut target: Option<i64> = None;
            let mut sides = std::mem::take(&mut self.sides);
            let own = sides[split];
            let mut fine = true;
            for (k, list) in sources.iter().enumerate() {
                let mut prices: HashMap<usize, f64> = HashMap::new();
                list.iter().for_each(|&(i, by)| *prices.entry(i).or_default() -= by * size);
                *prices.entry(split).or_default() -= why.sides[k].1 * size;
                sides[split] = own;
                let end = &mut sides[split][1 - k];
                let new = limit + k as i64;
                *end = Some(end.map_or(new, |e| if k == 0 { e.min(new) } else { e.max(new) }));
                let mut prices: Vec<(usize, i128)> = prices.into_iter().map(|(i, y)| (i, y.round() as i128))
                    .filter(|&(i, y)| y != 0 && sides[i][usize::from(y < 0)].is_some()).collect();
                prices.sort_unstable();
                let value = self.value(&cost, 1, &mut prices, &sides, work).filter(|v| v.abs() < LARGE);
                fine &= value.is_some() && step(&mut proof, &mut prices, &mut uses);
                if let Some(v) = value {
                    target = Some(target.map_or(v as i64, |t| t.min(v as i64)));
                }
            }
            sides[split] = own;
            self.sides = sides;
            let Some(target) = target.filter(|_| fine) else { continue };
            // What the cut lost, in its own units.
            let right = -(target as f64) / size;
            let better = best.as_ref().is_none_or(|b| right < -(b.0 as f64) / b.1 - 1e-9 * right.abs().max(1.0));
            if better {
                best = Some((target, size, cost, proof, uses));
            }
            let norm = why.row.iter().map(|e| e.1 * e.1).sum::<f64>().sqrt();
            if best.as_ref().is_some_and(|b| -(b.0 as f64) / b.1 - why.right < 1e-5 * norm) {
                break;
            }
        }
        let (target, size, cost, proof, uses) = best?;
        let row = self.form(cost, -size);
        self.sides[row][0] = Some(self.sides[row][0].map_or(target, |s| s.max(target)));
        self.lemmas.push(Lemma { form: row - self.own, scale: 1, target, proof, uses });
        Some(row)
    }
}

/// Sums over few columns.
struct Work {
    sum: Vec<i128>,
    used: Vec<bool>,
    list: Vec<usize>,
}

impl Work {
    fn add(&mut self, j: usize, v: i128) {
        if !std::mem::replace(&mut self.used[j], true) {
            self.list.push(j);
        }
        self.sum[j] += v;
    }
}

/// Writes prices from zero. False if one is too large.
fn step(proof: &mut Vec<u8>, prices: &mut Vec<(usize, i128)>, uses: &mut Vec<usize>) -> bool {
    prices.sort_unstable();
    let mut list: Vec<(usize, i64)> = Vec::with_capacity(prices.len());
    for &(i, y) in prices.iter() {
        if y.abs() >= LARGE {
            return false;
        }
        match list.last_mut() {
            Some(l) if l.0 == i => l.1 += y as i64,
            _ => list.push((i, y as i64)),
        }
    }
    list.retain(|e| e.1 != 0);
    uses.extend(list.iter().map(|e| e.0));
    change(proof, &list);
    true
}

#[derive(Clone)]
struct Node {
    /// Columns that are not settled, in the order of the checker.
    open: Vec<(u32, Option<i64>, Option<i64>)>,
    settled: Vec<(u32, i64)>,
    sides: Vec<Side>,
    paid: i128,
    prices: Vec<i128>,
    basis: Option<Rc<Basis>>,
    depth: u32,
    /// Column, direction, distance and value of the parent.
    from: Option<(usize, usize, f64, f64)>,
}

enum Next {
    Closed,
    /// Column, its value and the objective.
    Split(usize, f64, f64),
    /// A point below the target, or a program that rounding spoiled.
    Lost(&'static str),
    Paused,
}

struct Search {
    e: Exact,
    lp: Simplex,
    /// Exact row behind each row of the program and the factor of its price.
    back: Vec<(usize, f64)>,
    scale: i128,
    target: i128,
    /// Largest number of each exact row.
    sizes: Vec<f64>,
    /// Rows that ever had a price.
    used: Vec<bool>,
    proof: Vec<u8>,
    loss: Vec<[(f64, u32); 2]>,
    shown: Vec<(f64, f64)>,
    reduced: Vec<i128>,
    nodes: usize,
    /// Splits without help of the program.
    halved: usize,
    share: f64,
    longest: usize,
}

impl Search {
    fn reset(&mut self, target: i128) {
        self.target = target;
        (self.nodes, self.halved, self.share) = (0, 0, 0.0);
        self.proof.clear();
        self.used.fill(false);
    }

    /// The finished proof: target, steps and the rows with a price.
    fn take(&mut self) -> (i128, Vec<u8>, Vec<bool>) {
        (self.target, std::mem::take(&mut self.proof), self.used.clone())
    }

    /// Bounds of the node in the units of the program.
    fn sync(&mut self, node: &Node) {
        let mut set = |j: usize, lo: f64, hi: f64| {
            let f = self.e.fine[j];
            let now = (lo / f, hi / f);
            if self.shown[j] != now {
                self.shown[j] = now;
                self.lp.set_bounds(j, now.0, now.1);
            }
        };
        for &(j, v) in &node.settled {
            set(j as usize, v as f64, v as f64);
        }
        for &(j, lo, hi) in &node.open {
            let j = j as usize;
            let lo = self.e.end(j, false).max(lo.map_or(-INF, |v| v as f64));
            let hi = self.e.end(j, true).min(hi.map_or(INF, |v| v as f64));
            // Crossed bounds would hide the prices that show the conflict.
            set(j, lo.min(hi), hi);
        }
    }

    /// Exact bound of the node under prices, which may gain prices on bound rows. Leaves the reduced costs behind.
    fn value(&mut self, node: &Node, prices: &mut [i128]) -> Option<i128> {
        let old = prices.to_vec();
        self.bound(node, prices).or_else(|| {
            prices.copy_from_slice(&old);
            self.mend(node, prices)?;
            self.bound(node, prices)
        })
    }

    /// Moves prices a little so that no reduced cost asks for an open end of a column.
    fn mend(&self, node: &Node, prices: &mut [i128]) -> Option<()> {
        for _ in 0..10 {
            let mut fine = true;
            for &(j, lo, hi) in &node.open {
                let j = j as usize;
                if lo.is_some() && hi.is_some() {
                    continue;
                }
                let mut r = times(self.scale, self.e.cost[j])?;
                for &(i, a) in &self.e.columns[j] {
                    r = r.checked_sub(times(prices[i as usize], a)?)?;
                }
                let high = r < 0;
                if r == 0 || if high { hi } else { lo }.is_some() || self.e.facts[j][usize::from(high)].is_some() {
                    continue;
                }
                fine = false;
                let free = lo.is_none() && hi.is_none();
                let (_, i, new) = self.e.columns[j].iter().filter_map(|&(i, a)| {
                    let (i, a) = (i as usize, i128::from(a));
                    if free && r % a != 0 {
                        return None;
                    }
                    let by = (r.abs() + a.abs() - 1) / a.abs() * r.signum() * a.signum();
                    let new = prices[i] + by;
                    (new == 0 || node.sides[i][usize::from(new < 0)].is_some()).then(|| (self.e.rows[i].entries.len(), i, new))
                }).min()?;
                prices[i] = new;
            }
            if fine {
                return Some(());
            }
        }
        None
    }

    fn bound(&mut self, node: &Node, prices: &mut [i128]) -> Option<i128> {
        let mut bound = self.scale.checked_mul(node.paid)?;
        self.reduced.clear();
        let mut more = Vec::new();
        for &(j, lo, hi) in &node.open {
            let j = j as usize;
            let mut r = times(self.scale, self.e.cost[j])?;
            for &(i, a) in &self.e.columns[j] {
                r = r.checked_sub(times(prices[i as usize], a)?)?;
            }
            more.clear();
            let (part, rest) = self.e.least(j, r, [lo, hi], &node.sides, &mut more)?;
            // The price of the bound row is paid below with all others.
            let mut part = part;
            for &(i, q) in &more {
                part -= q * i128::from(node.sides[i][0]?);
                prices[i] = prices[i].checked_add(q)?;
            }
            bound = bound.checked_add(part)?;
            self.reduced.push(rest);
        }
        for (&y, side) in prices.iter().zip(&node.sides) {
            if y != 0 {
                bound = bound.checked_add(times(y, side[usize::from(y < 0)]?)?)?;
            }
        }
        Some(bound)
    }

    fn settle(e: &Exact, node: &mut Node, j: u32, v: i64) -> Option<()> {
        node.settled.push((j, v));
        if v != 0 {
            node.paid += i128::from(e.cost[j as usize]) * i128::from(v);
            for &(i, a) in &e.columns[j as usize] {
                for end in node.sides[i as usize].iter_mut().flatten() {
                    *end = i64::try_from(i128::from(*end) - i128::from(a) * i128::from(v)).ok()?;
                }
            }
        }
        Some(())
    }

    /// Prices of the program in the units of the proof. Those on bound rows are found again, since others help elsewhere.
    fn rounded(&self, y: &[f64], node: &Node) -> Option<Vec<i128>> {
        let mut prices = vec![0i128; node.sides.len()];
        for (&(i, by), y) in self.back.iter().zip(y) {
            let v = y * by * self.scale as f64;
            if v.is_nan() || v.abs() * self.sizes[i] > PART {
                return None;
            }
            let v = v.round() as i128;
            if v != 0 && node.sides[i][usize::from(v < 0)].is_some() {
                prices[i] = v;
            }
        }
        Some(prices)
    }

    /// New prices as a step of the proof, with all that the checker derives from them. True if the node is closed.
    /// Prices that neither close the node nor settle anything are not written.
    fn price(&mut self, node: &mut Node, y: &[f64], first: bool) -> Option<bool> {
        let mut prices = self.rounded(y, node)?;
        let bound = self.value(node, &mut prices)?;
        let gap = self.target - bound;
        let mut fresh = Vec::new();
        let mut tightened = first;
        if gap > 0 {
            for (&(j, mut lo, mut hi), &r) in node.open.iter().zip(&self.reduced) {
                if self.e.integer[j as usize] && r != 0 {
                    let room = i64::try_from((gap - 1) / r.abs()).unwrap_or(i64::MAX);
                    let wide = |a: Option<i64>, b: Option<i64>| a.zip(b).is_none_or(|(a, b)| b.saturating_sub(a) > room);
                    if wide(lo, hi) {
                        if r > 0 {
                            hi = lo.and_then(|a| a.checked_add(room)).or(hi);
                        } else {
                            lo = hi.and_then(|b| b.checked_sub(room)).or(lo);
                        }
                        tightened = true;
                    }
                }
                fresh.push((j, lo, hi));
            }
            if !tightened {
                return Some(false);
            }
        }
        let changed = prices.iter().zip(&node.prices).filter(|(a, b)| a != b).count();
        if changed * 2 > prices.len() {
            natural(&mut self.proof, 0);
            prices.iter().zip(&node.prices).for_each(|(a, b)| integer(&mut self.proof, a - b));
        } else {
            let list: Vec<(usize, i128)> = prices.iter().zip(&node.prices).enumerate().filter(|(_, (a, b))| a != b).map(|(i, (a, b))| (i, a - b)).collect();
            change(&mut self.proof, &list);
        }
        self.used.iter_mut().zip(&prices).for_each(|(u, p)| *u |= *p != 0);
        node.prices = prices;
        if gap <= 0 {
            return Some(true);
        }
        node.open.clear();
        for (j, lo, hi) in fresh {
            match (lo, hi) {
                (Some(a), Some(b)) if a == b => Self::settle(&self.e, node, j, a)?,
                _ => node.open.push((j, lo, hi)),
            }
        }
        Some(false)
    }

    fn goal(&self) -> f64 {
        self.target as f64 / self.scale as f64 / self.e.unit
    }

    /// Multiples of a ray that shows a conflict, on top of the prices, so that the bound passes the target.
    fn lifted(&self, mut y: Vec<f64>, ray: &[f64], extra: f64) -> Vec<f64> {
        // Prices on open sides are errors of the program. What is left still gives a bound.
        let clean = |y: Vec<f64>| -> Vec<f64> {
            self.back.iter().zip(y).map(|(&(i, by), y)| if self.e.sides[i][usize::from(y * by < 0.0)].is_some() { y } else { 0.0 }).collect()
        };
        let measure = |y: &[f64], cost: bool| {
            let mut size = vec![0.0f64; self.shown.len()];
            let (mut total, mut gross) = (0.0, 0.0f64);
            let mut reduced: Vec<f64> = (0..self.shown.len()).map(|j| if cost { self.e.cost[j] as f64 / self.e.unit * self.e.fine[j] } else { 0.0 }).collect();
            for (&(i, by), &y) in self.back.iter().zip(y) {
                if y != 0.0 {
                    let row = &self.e.rows[i];
                    let side = self.e.sides[i][usize::from(y * by < 0.0)];
                    let y = y * by / self.e.unit;
                    let part = side.map_or(-INF, |s| y * s as f64);
                    total += part;
                    gross += part.abs();
                    for &(j, a) in &row.entries {
                        let (j, part) = (j as usize, y * a as f64 * self.e.fine[j as usize]);
                        reduced[j] -= part;
                        size[j] = size[j].max(part.abs());
                    }
                }
            }
            for ((&r, &(lo, hi)), size) in reduced.iter().zip(&self.shown).zip(size) {
                let end = if r > 0.0 { lo } else { hi };
                if end.is_finite() {
                    total += r * end;
                    gross += (r * end).abs();
                } else if r.abs() > 1e-9 * size {
                    return (-INF, 0.0);
                }
            }
            (total, gross)
        };
        let other = clean(ray.iter().map(|v| -v).collect());
        let mut ray = clean(ray.to_vec());
        let mut a = measure(&ray, false);
        if a.0.is_nan() || a.0 <= 0.0 {
            a = measure(&other, false);
            ray = other;
        }
        y = clean(y);
        let mut base = measure(&y, true).0;
        if !base.is_finite() {
            y.fill(0.0);
            base = measure(&y, true).0;
        }
        // What is left of large numbers that cancel shows no conflict.
        if a.0 > 1e-11 * a.1 && a.0.is_finite() && base.is_finite() {
            let top = self.back.iter().zip(&ray).fold(1e-300f64, |t, (b, r)| t.max((b.1 * r).abs() * self.sizes[b.0])) * self.scale as f64;
            let t = (((self.goal() + extra - base) / a.0).max(0.0) * 1.01).min(0.4 * PART / top);
            y.iter_mut().zip(&ray).for_each(|(y, r)| *y += t * r);
        }
        y
    }

    fn explore(&mut self, node: &mut Node, extra: f64, clock: &Clock) -> Next {
        let mut extra = extra;
        for round in 0..12 {
            self.sync(node);
            if let (0, Some(basis)) = (round, &node.basis) {
                self.lp.set_basis(basis);
            }
            self.lp.cutoff = self.goal() + extra;
            let mut status = self.lp.solve(clock, 50_000);
            if status == Status::Limit && !clock.over() {
                self.lp.set_basis(&Basis::default());
                status = self.lp.solve(clock, 200_000);
            }
            if clock.over() {
                return Next::Paused;
            }
            if !matches!(status, Status::Optimal | Status::Infeasible) {
                return Next::Lost("the relaxation got stuck");
            }
            let mut y = self.lp.prices();
            if status == Status::Infeasible && !self.lp.ray.is_empty() {
                let ray = self.lp.ray.clone();
                y = self.lifted(y, &ray, extra);
            }
            let value = self.lp.objective();
            if let (Some((j, way, away, before)), Status::Optimal) = (node.from.take(), status) {
                let slot = &mut self.loss[j][way];
                (slot.0, slot.1) = (slot.0 + (value - before).max(0.0) / away, slot.1 + 1);
            }
            let before = (node.open.len(), node.settled.len());
            match self.price(node, &y, self.nodes == 1 && round == 0) {
                None => break,
                Some(true) => return Next::Closed,
                Some(false) => {}
            }
            if status == Status::Infeasible {
                extra *= 4.0;
                node.basis = None;
                continue;
            }
            // Columns that the exact step narrowed around another point ask for another solve.
            let off = |j: u32, lo: Option<i64>, hi: Option<i64>| {
                let v = self.lp.value(j as usize) * self.e.fine[j as usize];
                lo.is_some_and(|a| v < a as f64 - 1e-6) || hi.is_some_and(|b| v > b as f64 + 1e-6)
            };
            let moved = node.settled[before.1..].iter().any(|&(j, v)| off(j, Some(v), Some(v)))
                || node.open.iter().any(|&(j, lo, hi)| self.e.integer[j as usize] && off(j, lo, hi));
            if moved {
                node.basis = None;
                continue;
            }
            return self.choose(node, value, clock);
        }
        self.halve(node, "a node does not close")
    }

    /// Splits some column where the numbers of the program do not help. In the end all whole columns are settled.
    fn halve(&mut self, node: &mut Node, why: &'static str) -> Next {
        let mut best: Option<(f64, usize, f64)> = None;
        for &(j, lo, hi) in &node.open {
            let (true, Some(lo), Some(hi)) = (self.e.integer[j as usize], lo, hi) else { continue };
            let v = self.lp.value(j as usize);
            let (v, off) = if v.is_finite() { (v, (v - v.round()).abs()) } else { (lo as f64, 0.0) };
            if best.is_none_or(|b| off > b.0) {
                best = Some((off, j as usize, v.clamp(lo as f64, hi as f64 - 1.0).floor() + 0.5));
            }
        }
        self.halved += 1;
        node.basis = None;
        best.map_or(Next::Lost(why), |b| Next::Split(b.1, b.2, self.lp.objective()))
    }

    fn choose(&mut self, node: &mut Node, value: f64, clock: &Clock) -> Next {
        let need = (self.goal() - value).max(1e-9 * value.abs().max(1.0));
        let mut mean = [(0.0, 0.0); 2];
        for l in &self.loss {
            for (m, s) in mean.iter_mut().zip(l) {
                if s.1 > 0 {
                    *m = (m.0 + s.0 / f64::from(s.1), m.1 + 1.0);
                }
            }
        }
        let mean = mean.map(|m| if m.1 > 0.0 { m.0 / m.1 } else { 1.0 });
        let mut order: Vec<(f64, usize, f64)> = Vec::new();
        for &(j, lo, hi) in &node.open {
            let j = j as usize;
            let v = self.lp.value(j);
            if self.e.integer[j] && (v - v.round()).abs() > 1e-6 && lo.is_some() && hi.is_some() {
                let f = v - v.floor();
                let per = |w: usize| if self.loss[j][w].1 == 0 { mean[w] } else { self.loss[j][w].0 / f64::from(self.loss[j][w].1) };
                order.push((score(per(0) * f, per(1) * (1.0 - f), need), j, v));
            }
        }
        order.sort_by(|a, b| b.0.total_cmp(&a.0).then(a.1.cmp(&b.1)));
        let Some(&first) = order.first() else { return self.halve(node, "a point below the target") };
        let basis = self.lp.basis();
        let mut best = (f64::NEG_INFINITY, first.1, first.2);
        let mut trials = 0;
        for &(g, j, v) in &order {
            if trials >= TRIALS || self.loss[j].iter().all(|l| l.1 >= RELIABLE) {
                if g > best.0 {
                    best = (g, j, v);
                }
                if trials >= TRIALS {
                    break;
                }
                continue;
            }
            trials += 1;
            let (lo, hi) = self.shown[j];
            let mut gain = [0.0; 2];
            for (w, (a, b)) in [(lo, v.floor()), (v.ceil(), hi)].into_iter().enumerate() {
                let (status, bound) = self.lp.probe(clock, j, a, b, STEPS);
                gain[w] = if status == Status::Infeasible { need } else { (bound - value).clamp(0.0, need) };
                let away = if w == 0 { v - v.floor() } else { v.ceil() - v };
                let slot = &mut self.loss[j][w];
                (slot.0, slot.1) = (slot.0 + gain[w] / away, slot.1 + 1);
            }
            if clock.over() {
                return Next::Paused;
            }
            let s = score(gain[0], gain[1], need);
            if s > best.0 {
                best = (s, j, v);
            }
        }
        node.basis = Some(Rc::new(basis));
        Next::Split(best.1, best.2, value)
    }
}

/// The search as rules of the common tree search.
struct Walk<'a> {
    search: &'a mut Search,
    extra: f64,
    clock: &'a Clock,
    /// Value of the column that splits, and the objective before.
    last: (f64, f64),
}

#[cfg(test)]
impl Walk<'_> {
    /// Values that a node allows. Columns without whole values take no part.
    fn view(&self, node: &Node) -> Vec<(i64, i64)> {
        const FAR: i64 = 1 << 60;
        let mut out = vec![(0, 0); self.search.shown.len()];
        node.settled.iter().for_each(|&(j, v)| out[j as usize] = (v, v));
        for &(j, lo, hi) in node.open.iter().filter(|o| self.search.e.integer[o.0 as usize]) {
            out[j as usize] = (lo.unwrap_or(-FAR), hi.unwrap_or(FAR));
        }
        out
    }
}

impl Rules for Walk<'_> {
    type Node = Node;
    /// `Lost` or `Paused`.
    type Why = Next;

    fn explore(&mut self, node: &mut Node) -> Step<Next> {
        let s = &mut *self.search;
        s.nodes += 1;
        if s.proof.len() > s.longest {
            return Step::Stop(Next::Lost("too long"));
        }
        match s.explore(node, self.extra, self.clock) {
            Next::Closed => {
                s.share += 0.5f64.powi(node.depth as i32);
                Step::Closed
            }
            Next::Split(j, v, value) => {
                let place = node.open.iter().position(|o| o.0 as usize == j).unwrap();
                let (_, Some(lo), Some(hi)) = node.open[place] else { return Step::Stop(Next::Lost("no box")) };
                let k = (v.floor() as i64).clamp(lo, hi - 1);
                let up = v - v.floor() > 0.5;
                natural(&mut s.proof, 3 + 2 * place as u64 + u64::from(up));
                if hi - lo > 1 {
                    natural(&mut s.proof, (k - lo) as u64);
                }
                self.last = (v, value);
                Step::Split { column: j, at: k, up }
            }
            other => Step::Stop(other),
        }
    }

    fn range(&self, node: &Node, column: usize) -> Option<(i64, i64)> {
        let &(_, lo, hi) = node.open.iter().find(|o| o.0 as usize == column)?;
        lo.zip(hi)
    }

    fn split(&self, mut node: Node, column: usize, at: i64) -> Option<(Node, Node)> {
        let place = node.open.iter().position(|o| o.0 as usize == column)?;
        let (_, lo, hi) = node.open[place];
        let (v, value) = self.last;
        node.depth += 1;
        let part = |mut node: Node, a: i64, b: i64, way: usize| {
            node.from = Some((column, way, if way == 0 { v - v.floor() } else { v.ceil() - v }, value));
            if a == b {
                node.open.remove(place);
                Search::settle(&self.search.e, &mut node, column as u32, a)?;
            } else {
                node.open[place] = (column as u32, Some(a), Some(b));
            }
            Some(node)
        };
        Some((part(node.clone(), lo?, at, 0)?, part(node, at + 1, hi?, 1)?))
    }
}

fn score(down: f64, up: f64, need: f64) -> f64 {
    down.min(need).max(1e-6 * need) * up.min(need).max(1e-6 * need)
}

fn gcd(a: i64, b: i64) -> i64 {
    if b == 0 { a.abs() } else { gcd(b, a % b) }
}

/// The model without a presolve, with the bounds and rows that the lemmas gave.
fn problem(model: &Model, e: &Exact, origin: &[usize]) -> Problem {
    let n = model.cost.len();
    let end = |j: usize, high: bool| e.end(j, high) / e.fine[j];
    let mut lists = model.rows.clone();
    let (mut row_lo, mut row_hi) = (model.row_lower.clone(), model.row_upper.clone());
    // Rows behind those of the model are lemmas and never there yet, whatever their number is.
    let own = model.rows.len();
    for (i, &k) in origin.iter().enumerate().filter(|(i, k)| *i >= own || i != *k) {
        let row = e.floating(k);
        if i < lists.len() {
            (lists[i], row_lo[i], row_hi[i]) = row;
        } else {
            lists.push(row.0);
            row_lo.push(row.1);
            row_hi.push(row.2);
        }
    }
    let rows = Sparse::from_lists(lists.iter());
    Problem {
        n,
        m: origin.len(),
        cost: model.cost.clone(),
        integer: model.integer.clone(),
        whole: model.integer.clone(),
        lo: (0..n).map(|j| end(j, false)).collect(),
        hi: (0..n).map(|j| end(j, true)).collect(),
        cols: rows.transposed(n),
        rows,
        row_lo,
        row_hi,
        continuous: model.integer.iter().filter(|i| !**i).count(),
    }
}

/// Tries to close the root for the target that is set.
fn attempt(s: &mut Search, root: &Node, extra: f64, clock: &Clock) -> Next {
    let walk = Walk { search: s, extra, clock, last: (0.0, 0.0) };
    #[cfg(test)]
    let walk = branch::tests::Checked { rules: walk, view: Walk::view };
    let mut walk = walk;
    match branch::run(&mut walk, &mut vec![root.clone()]) {
        End::Closed => Next::Closed,
        End::Stopped(why) => why,
        End::Misfit => Next::Lost("numbers too large"),
    }
}

/// Tries to show that no point costs less than `best`, up to the step of the costs or a small share, if that is
/// `hopeful`. Otherwise it proves lower targets, first the bound of the root. Returns the evidence with its bound.
pub fn prove(model: &Model, best: Option<f64>, hopeful: bool, claims: &[Claim], clock: &Clock, stats: &mut Value) -> Option<(Value, f64)> {
    let begun = clock.elapsed();
    let n = model.cost.len();
    let mut note = |key: &str, v: Value| stats[key] = v;
    let Some(mut e) = Exact::new(model) else {
        note("status", json!("numbers with too many digits"));
        return None;
    };
    let mut work = Work { sum: vec![0; n], used: vec![false; n], list: Vec::new() };
    e.bound_columns(&clock.slice(0.1), &mut work);
    note("bounds", json!(e.lemmas.len()));
    let mut origin: Vec<usize> = (0..e.own).map(|i| if clock.over() { i } else { e.tighten(i, &mut work).unwrap_or(i) }).collect();
    note("tightened", json!(origin.iter().enumerate().filter(|(i, k)| i != *k).count()));
    let mut p = problem(model, &e, &origin);
    if (0..n).any(|j| p.lo[j] > p.hi[j]) {
        note("status", json!("crossed bounds"));
        return None;
    }
    let mut lp = Simplex::new(p.rows.clone(), &p.cost, &p.lo, &p.hi, &p.row_lo, &p.row_hi);
    if lp.solve(&clock.slice(0.4), usize::MAX) != Status::Optimal {
        note("status", json!("no relaxation in time"));
        return None;
    }
    // The step of the costs, if all of them are whole.
    let pure = (0..n).all(|j| e.cost[j] == 0 || e.integer[j]);
    let grain = if pure { e.cost.iter().fold(0, |g, &c| gcd(g, c)) } else { 0 };
    // Without a plan the targets may go as far as twice the relaxation, which no run gets to see.
    let best = best.unwrap_or(lp.objective() + lp.objective().abs().max(1.0) + model.offset);
    let goal = best - model.offset;
    // A step that rounding errors hide is none.
    let step = grain as f64 / e.unit;
    let whole = step > 1e-5 * goal.abs();
    let (goal, extra) = if whole {
        (((goal / step).round() - 1.0) * step + 1e-3 * step, 0.02 * step)
    } else {
        (goal - SLACK * goal.abs().max(1e-3), 0.2 * SLACK * goal.abs().max(1e-3))
    };
    let first = lp.objective();
    if first < goal + extra && !claims.is_empty() {
        let own = clock.slice(0.35);
        let mut library = Library::new(&e, claims, &origin);
        let mut rounds = 0;
        while !own.over() && lp.objective() < goal + extra {
            let list = lemmas::violated(claims, &|k| library.open(k), &lp.values());
            if list.is_empty() {
                break;
            }
            rounds += 1;
            let mut added = Vec::new();
            for k in list {
                if library.prove(&mut e, k, 0, &mut work, &own) {
                    let i = library.rows[k].unwrap();
                    if let [(j, _)] = claims[k].row[..] {
                        lp.set_bounds(j, e.end(j, false) / e.fine[j], e.end(j, true) / e.fine[j]);
                    } else {
                        added.push(e.floating(i));
                        origin.push(i);
                    }
                }
            }
            lp.append(&added);
            if lp.solve(&own, usize::MAX) != Status::Optimal {
                break;
            }
        }
        note("claims", json!([claims.len(), library.tried, library.proved, rounds]));
        // The program again, with the bounds that the lemmas gave.
        p = problem(model, &e, &origin);
        let basis = lp.basis();
        lp = Simplex::new(p.rows.clone(), &p.cost, &p.lo, &p.hi, &p.row_lo, &p.row_hi);
        lp.set_basis(&basis);
        if lp.solve(&clock.slice(0.5), usize::MAX) != Status::Optimal {
            note("status", json!("no relaxation in time"));
            return None;
        }
        note("claimed", json!([lp.objective() + model.offset, clock.elapsed() - begun]));
    }
    let mut cuts: Vec<Cut> = Vec::new();
    let mut known = HashMap::new();
    let mut judged = [0, 0];
    if lp.objective() < goal + extra {
        let own = clock.slice(0.3);
        let mut judge = |cut: &Cut, from: &[Source]| {
            judged[0] += 1;
            let mut rows = Vec::with_capacity(from.len());
            for s in from {
                rows.push(match s {
                    Source::Row(i) => origin[*i],
                    Source::Exact(i) => *i,
                    Source::Cut(w) => e.learn(w, &origin, &mut known, &mut work)?,
                });
            }
            rows.sort_unstable();
            rows.dedup();
            let claim = Claim { row: cut.row.iter().map(|&(j, a)| (j, -a)).collect(), right: -cut.rhs, split: None };
            let row = Prover::small(&e, &rows, &claim)?.prove(&mut e, &[&claim], &mut work, &own)[0]?;
            judged[1] += 1;
            let (entries, low, high) = e.floating(row);
            let sign = if high < INF { 1.0 } else { -1.0 };
            Some((row, entries.into_iter().map(|(j, a)| (j, sign * a)).collect(), if high < INF { high } else { -low }))
        };
        strengthen(&p, &mut lp, &mut cuts, &p.lo, &p.hi, goal + extra, 200, Some(&mut judge), None, &own, &own);
    }
    note("judged", json!(judged));
    let basis = lp.basis();
    let mut back: Vec<(usize, f64)> = origin.iter().map(|&i| (i, e.unit / e.rows[i].by)).collect();
    let mut rows = Vec::new();
    for c in &cuts {
        let row = c.exact.or_else(|| c.why.as_ref().and_then(|w| e.learn(w, &origin, &mut known, &mut work)));
        // The program gets the row with the rounded coefficients of the lemma, or its prices would not fit the exact model.
        // A row that could not be proved stays without a side, so that the basis keeps its shape.
        rows.push(row.map_or_else(|| (c.row.clone(), -INF, INF), |i| e.floating(i)));
        back.push(row.map_or((0, 0.0), |i| (i, e.unit / e.rows[i].by)));
    }
    note("cuts", json!([cuts.len(), rows.iter().filter(|r| r.1 > -INF || r.2 < INF).count()]));
    let mut lp = Simplex::new(p.rows.clone(), &p.cost, &p.lo, &p.hi, &p.row_lo, &p.row_hi);
    lp.append(&rows);
    lp.set_basis(&basis);
    if lp.solve(clock, usize::MAX) != Status::Optimal {
        note("status", json!("no relaxation in time"));
        return None;
    }
    note("root", json!([first + model.offset, lp.objective() + model.offset]));
    let y = lp.prices();
    let sizes: Vec<f64> = e.rows.iter().zip(&e.sides).map(|(r, s)| {
        r.entries.iter().map(|a| a.1).chain(s.iter().flatten().copied()).fold(1.0f64, |t, v| t.max((v as f64).abs()))
    }).collect();
    let peak = back.iter().zip(&y).fold(e.unit * goal.abs().max(1.0), |t, (b, y)| t.max((b.1 * y).abs() * sizes[b.0]));
    // Prices have to be fine enough for the largest activity, and all sums must fit 128 bits.
    // The reduced cost of a free column has to be zero exactly, so its rows need whole prices.
    let free = |j: u32| e.bounds[j as usize] == [None; 2];
    let base = e.rows[..e.own].iter().filter(|r| r.entries.iter().any(|a| free(a.0))).fold(1.0f64, |t, r| t.max(r.by));
    let base = if base <= 1e12 { base } else { 1.0 };
    let most = (1e-6 * PART / peak / base).log2().floor().clamp(0.0, 90.0);
    let root = Node {
        open: (0..n).map(|j| (j as u32, e.bounds[j][0], e.bounds[j][1])).collect(),
        settled: Vec::new(),
        sides: e.sides.clone(),
        paid: 0,
        prices: vec![0; e.sides.len()],
        basis: None,
        depth: 0,
        from: None,
    };
    let shown = p.lo.iter().copied().zip(p.hi.iter().copied()).collect();
    let mut s = Search {
        e, lp, back, scale: 1, target: 0, used: vec![false; sizes.len()], sizes, proof: Vec::new(), loss: vec![[(0.0, 0); 2]; n],
        shown, reduced: Vec::new(), nodes: 0, halved: 0, share: 0.0, longest: SHORT,
    };
    // The smallest scale that keeps the bound of the root. Larger prices leave less room at the nodes.
    let value = s.lp.objective();
    let mut best_scale = (-INF, 0.0);
    let mut k = 4.0f64.min(most);
    loop {
        s.scale = (base * k.exp2()) as i128;
        let mut prices = s.rounded(&y, &root);
        let kept = prices.as_mut().and_then(|p| s.value(&root, p)).map_or(-INF, |v| v as f64 / s.scale as f64 / s.e.unit);
        if kept > best_scale.0 + 0.01 * extra {
            best_scale = (kept, k);
        }
        if kept > value - 0.05 * extra || k >= most {
            break;
        }
        k = (k + 3.0).min(most);
    }
    let scale = base * best_scale.1.exp2();
    note("scale", json!(best_scale.1));
    note("lost", json!((value - best_scale.0) / extra));
    if (goal * s.e.unit * scale).abs() > PART {
        note("status", json!("numbers too large"));
        return None;
    }
    s.scale = scale as i128;
    // The prices of the root alone are a proof already.
    let mut found = None;
    let kept = s.rounded(&y, &root).and_then(|mut p| s.value(&root, &mut p));
    if let Some(target) = kept {
        s.reset(target);
        if s.price(&mut root.clone(), &y, true) == Some(true) {
            found = Some(s.take());
        }
    }
    let mut end = Next::Paused;
    if hopeful {
        let part = if found.is_some() { clock.slice(1.0 - CLIMB) } else { *clock };
        s.reset((goal * s.e.unit * scale).ceil() as i128);
        s.longest = LONGEST;
        end = attempt(&mut s, &root, extra, &part);
        note("nodes", json!([s.nodes, s.halved]));
        note("share", json!(s.share));
        note("bytes", json!(s.proof.len()));
    }
    let closed = matches!(end, Next::Closed);
    if closed {
        found = Some(s.take());
    } else if let Some(low) = kept.filter(|_| found.is_some()) {
        // Lower targets, one after the other, as long as there is time.
        s.longest = SHORT;
        let level = |v: f64| if whole { (v / step - 1e-3).ceil() * step } else { v };
        let mut at = level(low as f64 / scale / s.e.unit);
        let from = at;
        let high = if whole { level(goal) } else { goal };
        let mut by = (high - at) / STAIRS;
        let mut tried = 0;
        while at < high && !clock.over() {
            by = if whole { (by / step).ceil().max(1.0) * step } else { by }.min(high - at);
            tried += 1;
            let begun = clock.elapsed();
            let (goal, extra) = if whole { (at + by - step + 1e-3 * step, 0.02 * step) } else { (at + by, 0.01 * by) };
            s.reset((goal * s.e.unit * scale).ceil() as i128);
            if matches!(attempt(&mut s, &root, extra, &clock.slice(0.6)), Next::Closed) {
                found = Some(s.take());
                at += by;
                if clock.elapsed() - begun < 0.05 * clock.left() {
                    by *= 2.0;
                }
            } else if by > if whole { 1.5 * step } else { 0.01 * (high - at) } {
                by /= if whole { 2.0f64.min(by / step) } else { 2.0 };
                if whole {
                    by = (by / step).floor() * step;
                }
            } else {
                break;
            }
        }
        note("climb", json!({"from": from + model.offset, "to": at + model.offset, "targets": tried}));
    }
    note("status", json!(match end {
        Next::Closed => "closed",
        Next::Paused => "out of time",
        Next::Lost(why) => why,
        Next::Split(..) => unreachable!(),
    }));
    note("seconds", json!(clock.elapsed() - begun));
    let (target, proof, used) = found?;
    (s.target, s.proof, s.used) = (target, proof, used);
    // Lemmas that nothing rests on go, and their forms lose their entries, so that all numbers of rows stay.
    let mut needed = std::mem::take(&mut s.used);
    let mut kept = vec![false; s.e.lemmas.len()];
    for (l, kept) in s.e.lemmas.iter().zip(&mut kept).rev() {
        if needed[s.e.own + l.form] {
            *kept = true;
            l.uses.iter().for_each(|&i| needed[i] = true);
        }
    }
    note("lemmas", json!([kept.len(), kept.iter().filter(|k| **k).count()]));
    let forms: Vec<&[(u32, i64)]> = s.e.rows[s.e.own..].iter().zip(&needed[s.e.own..]).map(|(r, &n)| if n { &r.entries[..] } else { &[] }).collect();
    let lemmas: Vec<Value> = s.e.lemmas.iter().zip(&kept).filter(|l| *l.1).map(|l| l.0).map(|l| json!([l.form, l.scale, l.target, base64(&l.proof)])).collect();
    let tree = json!({"scale": written(s.scale), "target": written(s.target), "forms": forms, "lemmas": lemmas, "proof": base64(&s.proof)});
    // The checker takes the claim literally, so rounding must not raise it.
    let value = s.target as f64 / s.scale as f64 / s.e.unit;
    let bound = if closed && whole {
        best
    } else {
        // Costs in steps lift the bound to the next one, in whole numbers as in the checker.
        let steps = s.scale.checked_mul(i128::from(grain)).filter(|t| whole && *t > 0).map(|t| s.target.div_euclid(t) + i128::from(s.target.rem_euclid(t) > 0));
        let value = steps.map_or(value, |k| k as f64 * step);
        model.offset + value - 1e-14 * (value.abs() + model.offset.abs())
    };
    Some((json!({ "tree": tree }), bound))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{mip::{branch::tests::SEEN, tree::tests::random}, util::Rng};

    /// Every run goes through `Checked`, which tests the conditions of `TreeDriver.lean` at each node.
    #[test]
    fn small_optima_are_proved_with_faithful_rules() {
        let (mut rng, mut proved, mut tried, mut lower) = (Rng::new(17), 0, 0, 0);
        for _ in 0..1500 {
            let (model, best) = random(&mut rng);
            if best == INF {
                continue;
            }
            tried += 1;
            let mut stats = json!({});
            if let Some((_, bound)) = prove(&model, Some(best), true, &[], &Clock::new(20.0), &mut stats) {
                assert!(bound <= best + 1e-6, "{bound} {best}");
                if stats["status"] == json!("closed") {
                    assert!(bound >= best - 1e-3 * (1.0 + best.abs()), "{bound} {best}");
                    proved += 1;
                }
            }
            // Lower targets, with the best value, with a worse one and without any.
            for known in [Some(best), Some(best + 5.0), None] {
                let mut stats = json!({});
                if let Some((_, bound)) = prove(&model, known, false, &[], &Clock::new(0.02), &mut stats) {
                    assert!(bound <= best + 1e-6, "{bound} {best} {known:?} {stats}");
                    lower += 1;
                }
            }
            assert_ne!(stats["status"], json!("numbers too large"));
        }
        let [nodes, splits] = SEEN.get();
        assert!(tried > 300 && proved * 10 > tried * 9 && splits > 200, "{tried} {proved} {nodes} {splits}");
        assert!(lower > 2 * tried, "{lower} {tried}");
    }
}
