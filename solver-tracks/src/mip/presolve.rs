//! Presolve with a primal postsolve.
//!
//! The collection follows Achterberg, Bixby, Gu, Rothberg and Weninger, "Presolve
//! reductions in mixed integer programming" (INFORMS J. Comput. 2020). Substitution of
//! free columns, slacks and bounds on duals go back to Andersen and Andersen, "Presolving
//! in linear programming" (1995), coefficient tightening and probing to Savelsbergh,
//! "Preprocessing and probing techniques for mixed integer programming problems" (1994),
//! dominated columns to Gamrath, Koch, Martin, Miltenberger and Weninger, "Progress in
//! presolving for mixed integer programming" (2015).
//!
//! Every step turns the current model into one with the same optimal value and records
//! how a point is carried back, so steps can be mixed freely. Bounds of continuous columns
//! that only follow from rows are used in arguments but never written into the model.
//!
//! Parts follow HiGHS 1.10.0 (`HPresolve.cpp`), Copyright (c) 2024 HiGHS, MIT License; see
//! THIRD_PARTY.md
//!
//! Rows and columns are lists with lazy deletion: an entry is dead when the other end is.
mod probing;

use super::certify::lemmas::Claim;
use super::problem::INF;
use crate::mps::Model;
use crate::util::Clock;
use serde_json::{json, Map, Value};
use std::collections::{BTreeMap, HashMap};

type Entries = Vec<(u32, f64)>;
type Done = Result<(), String>;

/// Largest multiplier of a row or column in a substitution.
const GROWTH: f64 = 1e3;
/// Slack for "implied by", far below the tolerance of the checker.
const TIGHT: f64 = 1e-11;
const FEASIBLE: f64 = 1e-6;
/// Slack when a bound is rounded to a whole number. Models with margins of 1e-6 on purpose exist,
/// and what passes here by its slack may later fail in the original model by as much.
const WHOLE: f64 = 1e-8;
/// Size of the numbers added to an activity since it was last summed, above which it is summed again.
/// Their rounding errors stay far below the tolerances then.
const NOISE: f64 = 1e4;
/// An entry that shrinks to a share between these two when rows are added consists of the last digits of the data.
/// Below it is a rounding error and above it a number like others.
const CRUMBS: [f64; 2] = [1e-11, 1e-6];
/// Least size of a dual value that counts as nonzero.
const DUAL: f64 = 1e-6;

pub struct Reduced {
    /// The reduced model in the form of the input, offset included.
    pub model: Model,
    /// Sizes before and after, counts per reduction.
    pub stats: Value,
    /// Continuous columns of `model` that are whole in some optimal solution.
    pub implied: Vec<bool>,
    steps: Vec<Step>,
    /// Input column behind each reduced one.
    columns: Vec<u32>,
    width: usize,
}

/// What is needed to give removed columns a value. Undone in reverse order.
enum Step {
    Fix { j: u32, value: f64 },
    /// `x_j = base + terms x`.
    Substitute { j: u32, base: f64, terms: Entries },
    /// `lo <= a x_j + rest x <= hi` with `x_j` in its box, any such value will do.
    Slack { j: u32, a: f64, lo: f64, hi: f64, low: f64, high: f64, whole: bool, rest: Entries },
    /// `x_j` goes as far down (or up) as the rows ask, each given by its coefficient, side and other entries.
    Push { j: u32, up: bool, start: f64, whole: bool, rows: Vec<(f64, f64, Entries)> },
    /// A bound and a row that the model had on the way. Only claims need them.
    /// `split` is a column whose two values both give the bound, or `u32::MAX`.
    Bound { j: u32, up: bool, v: f64, split: u32 },
    Row { entries: Entries, lo: f64, hi: f64 },
    /// The column stands for `(x_j - base) / step`.
    Scale { j: u32, step: f64, base: f64 },
    /// The column `k` stands for `x_k + s x_j`.
    Merge { j: u32, k: u32, s: f64, low: [f64; 2], high: [f64; 2], whole: [bool; 2] },
}

/// Sum without the digits that are rounding errors, so that decimals stay short and zero is zero.
fn plus(a: f64, b: f64) -> f64 {
    let (v, size) = (a + b, a.abs() + b.abs());
    if (v - v.round()).abs() <= 1e-14 * size {
        return v.round();
    }
    let places = 13 - size.log10().ceil() as i32;
    if (0..=15).contains(&places) {
        let scale = 10f64.powi(places);
        (v * scale).round() / scale
    } else {
        v
    }
}

fn is_whole(v: f64) -> bool {
    (v - v.round()).abs() <= 1e-9
}

/// Whole or infinite.
fn whole_side(v: f64) -> bool {
    v.is_infinite() || is_whole(v)
}

fn size(v: f64) -> f64 {
    v.abs().max(1.0)
}

fn gcd(a: u64, b: u64) -> u64 {
    if b == 0 {
        a
    } else {
        gcd(b, a % b)
    }
}

/// Largest number found of which all coefficients are multiples. An empty row has none.
fn unit(row: &[(u32, f64)]) -> Option<f64> {
    if row.is_empty() {
        return None;
    }
    let least = row.iter().map(|e| e.1.abs()).fold(INF, f64::min);
    if row.iter().all(|e| is_whole(e.1 / least)) {
        return Some(least);
    }
    for scale in [1.0, 10.0, 100.0, 1e3, 1e4, 1e5, 1e6] {
        if row.iter().all(|e| (e.1 * scale).abs() < 1e12 && is_whole(e.1 * scale)) {
            let g = row.iter().fold(0, |g, e| gcd((e.1 * scale).abs().round() as u64, g));
            return Some(g as f64 / scale);
        }
    }
    None
}

fn dot(row: &[(u32, f64)], x: &[f64]) -> f64 {
    row.iter().map(|e| e.1 * x[e.0 as usize]).sum()
}

fn mix(mut z: u64) -> u64 {
    z = z.wrapping_mul(0x9e37_79b9_7f4a_7c15);
    z = (z ^ (z >> 30)).wrapping_mul(0xbf58_476d_1ce4_e5b9);
    z ^ (z >> 29)
}

/// Finite part and number of infinite terms.
#[derive(Clone, Copy, Default)]
struct Sum {
    finite: f64,
    infinite: u32,
}

impl Sum {
    fn add(&mut self, v: f64) {
        if v.is_finite() {
            self.finite += v;
        } else {
            self.infinite += 1;
        }
    }
    fn sub(&mut self, v: f64) {
        if v.is_finite() {
            self.finite -= v;
        } else {
            self.infinite -= 1;
        }
    }
    /// The sum without one of its terms, if that is finite.
    fn without(self, term: f64) -> Option<f64> {
        match (self.infinite, term.is_finite()) {
            (0, _) => Some(self.finite - term),
            (1, false) => Some(self.finite),
            _ => None,
        }
    }
    fn value(self) -> Option<f64> {
        (self.infinite == 0).then_some(self.finite)
    }
}

/// Smallest and largest value of `a x` for `x` in `[lo, hi]`.
fn span(a: f64, lo: f64, hi: f64) -> (f64, f64) {
    if a > 0.0 {
        (a * lo, a * hi)
    } else {
        (a * hi, a * lo)
    }
}

/// Side at which every optimal solution has a row.
#[derive(Clone, Copy, PartialEq)]
enum Side {
    Open,
    Low,
    High,
}

struct Work {
    cost: Vec<f64>,
    offset: f64,
    integer: Vec<bool>,
    /// Integer, or whole in some optimal solution.
    whole: Vec<bool>,
    lo: Vec<f64>,
    hi: Vec<f64>,
    rows: Vec<Entries>,
    cols: Vec<Entries>,
    row_lo: Vec<f64>,
    row_hi: Vec<f64>,
    row_on: Vec<bool>,
    col_on: Vec<bool>,
    /// Live entries.
    row_len: Vec<u32>,
    col_len: Vec<u32>,
    /// Least and largest activity, and the size of the numbers added since they were summed afresh.
    least: Vec<Sum>,
    most: Vec<Sum>,
    noise: Vec<f64>,
    row_queue: Vec<u32>,
    col_queue: Vec<u32>,
    row_waits: Vec<bool>,
    col_waits: Vec<bool>,
    /// Zero outside of the function that uses it.
    mark: Vec<f64>,
    /// The column that probing tries, for the claims.
    split: u32,
    /// How often probing has tried a column.
    tried: Vec<u32>,
    steps: Vec<Step>,
    counts: Map<String, Value>,
    /// Removed rows and columns and other changes, to see whether another round pays.
    changes: usize,
    /// Entries visited by steps that are not linear by themselves, and their limit.
    ticks: usize,
    limit: usize,
    clock: Clock,
    /// Whether bounds on row prices may be used, and whether they have changed anything.
    prices: bool,
    priced: bool,
}

impl Work {
    fn new(model: &Model, clock: Clock) -> Self {
        let (n, m) = (model.cost.len(), model.rows.len());
        let mut mark = vec![0.0; n.max(m)];
        let mut rows: Vec<Entries> = Vec::with_capacity(m);
        let mut col_len = vec![0u32; n];
        for row in &model.rows {
            let mut list: Entries = Vec::with_capacity(row.len());
            for &(j, a) in row {
                mark[j] += a;
            }
            for &(j, _) in row {
                let v = std::mem::take(&mut mark[j]);
                if v != 0.0 {
                    list.push((j as u32, v));
                    col_len[j] += 1;
                }
            }
            rows.push(list);
        }
        let mut cols: Vec<Entries> = col_len.iter().map(|&k| Vec::with_capacity(k as usize)).collect();
        for (i, row) in rows.iter().enumerate() {
            for &(j, a) in row {
                cols[j as usize].push((i as u32, a));
            }
        }
        let count: usize = rows.iter().map(Vec::len).sum();
        let bound = |v: &[f64], up: bool| -> Vec<f64> {
            v.iter()
                .zip(&model.integer)
                .map(|(&b, &i)| match (i, up) {
                    (false, _) => b,
                    (true, true) => b.floor(),
                    (true, false) => b.ceil(),
                })
                .collect()
        };
        Self {
            cost: model.cost.clone(),
            offset: model.offset,
            integer: model.integer.clone(),
            whole: model.integer.clone(),
            lo: bound(&model.lower, false),
            hi: bound(&model.upper, true),
            row_lo: model.row_lower.clone(),
            row_hi: model.row_upper.clone(),
            row_on: vec![true; m],
            col_on: vec![true; n],
            row_len: rows.iter().map(|r| r.len() as u32).collect(),
            col_len,
            least: vec![Sum::default(); m],
            most: vec![Sum::default(); m],
            noise: vec![INF; m],
            row_queue: (0..m as u32).collect(),
            col_queue: (0..n as u32).collect(),
            row_waits: vec![true; m],
            col_waits: vec![true; n],
            mark,
            split: u32::MAX,
            tried: vec![0; n],
            steps: Vec::new(),
            counts: Map::new(),
            changes: 0,
            ticks: 0,
            limit: 50 * count + 50_000_000,
            clock,
            prices: true,
            priced: false,
            rows,
            cols,
        }
    }

    fn count(&mut self, what: &str) {
        self.changes += 1;
        if let Some(v) = self.counts.get_mut(what) {
            *v = json!(v.as_u64().unwrap_or(0) + 1);
        } else {
            self.counts.insert(what.into(), json!(1));
        }
    }

    fn touch_row(&mut self, i: usize) {
        if !self.row_waits[i] && self.row_on[i] {
            self.row_waits[i] = true;
            self.row_queue.push(i as u32);
        }
    }

    fn touch_col(&mut self, j: usize) {
        if !self.col_waits[j] && self.col_on[j] {
            self.col_waits[j] = true;
            self.col_queue.push(j as u32);
        }
    }

    /// Drops dead entries.
    fn clean_row(&mut self, i: usize) {
        if self.rows[i].len() != self.row_len[i] as usize {
            let on = &self.col_on;
            self.rows[i].retain(|e| on[e.0 as usize]);
        }
    }

    fn clean_col(&mut self, j: usize) {
        if self.cols[j].len() != self.col_len[j] as usize {
            let on = &self.row_on;
            self.cols[j].retain(|e| on[e.0 as usize]);
        }
    }

    fn span(&self, j: usize, a: f64) -> (f64, f64) {
        span(a, self.lo[j], self.hi[j])
    }

    /// Sums the activities again when rounding may show.
    fn refresh(&mut self, i: usize) {
        if self.noise[i] < NOISE {
            return;
        }
        self.clean_row(i);
        let (mut least, mut most) = (Sum::default(), Sum::default());
        for &(j, a) in &self.rows[i] {
            let (p, q) = self.span(j as usize, a);
            least.add(p);
            most.add(q);
        }
        (self.least[i], self.most[i], self.noise[i]) = (least, most, 0.0);
    }

    /// Range of the activity of row `i` without column `j`.
    fn rest(&mut self, i: usize, j: usize, a: f64) -> (Option<f64>, Option<f64>) {
        self.refresh(i);
        let (p, q) = self.span(j, a);
        (self.least[i].without(p), self.most[i].without(q))
    }

    /// Bounds of `x_j` that row `i` and the other columns imply.
    fn implied_by(&mut self, i: usize, j: usize, a: f64) -> (f64, f64) {
        let (least, most) = self.rest(i, j, a);
        let above = least.map_or(INF, |v| self.row_hi[i] - v) / a;
        let below = most.map_or(-INF, |v| self.row_lo[i] - v) / a;
        if a > 0.0 {
            (below, above)
        } else {
            (above, below)
        }
    }

    /// Best bounds from all rows but `skip`.
    fn implied(&mut self, j: usize, skip: usize) -> (f64, f64) {
        self.clean_col(j);
        let (mut lo, mut hi) = (-INF, INF);
        for k in 0..self.cols[j].len() {
            let (i, a) = self.cols[j][k];
            if i as usize != skip {
                let (p, q) = self.implied_by(i as usize, j, a);
                (lo, hi) = (lo.max(p), hi.min(q));
            }
        }
        if self.integer[j] {
            (lo, hi) = ((lo - WHOLE).ceil(), (hi + WHOLE).floor());
        }
        (lo, hi)
    }

    /// Whether each bound of `x_j` follows from the rows.
    fn free(&mut self, j: usize) -> (bool, bool) {
        let (p, q) = self.implied(j, usize::MAX);
        let (lo, hi) = (self.lo[j], self.hi[j]);
        (lo == -INF || p >= lo - TIGHT * size(lo), hi == INF || q <= hi + TIGHT * size(hi))
    }

    fn set_bound(&mut self, j: usize, up: bool, mut v: f64) -> Done {
        if self.whole[j] {
            v = if up { (v + WHOLE).floor() } else { (v - WHOLE).ceil() };
        }
        let (old, other) = if up { (self.hi[j], self.lo[j]) } else { (self.lo[j], self.hi[j]) };
        if v.is_nan() || if up { v >= old } else { v <= old } {
            return Ok(());
        }
        if if up { v < other } else { v > other } {
            if (v - other).abs() > FEASIBLE * size(other) {
                return Err("Infeasible bounds".into());
            }
            v = other;
        }
        self.clean_col(j);
        for k in 0..self.cols[j].len() {
            let (i, a) = self.cols[j][k];
            let i = i as usize;
            // A row that waits for a fresh sum has nothing to update.
            if self.noise[i] < INF {
                let sum = if (a > 0.0) == up { &mut self.most[i] } else { &mut self.least[i] };
                sum.sub(a * old);
                sum.add(a * v);
                self.noise[i] += a.abs() * (v.abs() + if old.is_finite() { old.abs() } else { 0.0 });
            }
            self.touch_row(i);
        }
        if up {
            self.hi[j] = v;
        } else {
            self.lo[j] = v;
        }
        self.touch_col(j);
        if self.whole[j] {
            self.steps.push(Step::Bound { j: j as u32, up, v, split: self.split });
        }
        Ok(())
    }

    fn remove_row(&mut self, i: usize) {
        self.clean_row(i);
        self.row_on[i] = false;
        for (j, _) in std::mem::take(&mut self.rows[i]) {
            self.col_len[j as usize] -= 1;
            self.touch_col(j as usize);
        }
        self.row_len[i] = 0;
        self.changes += 1;
    }

    /// Takes a column out of all rows. The caller has moved its value elsewhere.
    fn remove_col(&mut self, j: usize) {
        self.clean_col(j);
        self.col_on[j] = false;
        for (i, a) in std::mem::take(&mut self.cols[j]) {
            let i = i as usize;
            self.row_len[i] -= 1;
            if self.noise[i] < INF {
                let (p, q) = self.span(j, a);
                self.least[i].sub(p);
                self.most[i].sub(q);
                self.noise[i] += [p, q].iter().filter(|v| v.is_finite()).map(|v| v.abs()).sum::<f64>();
            }
            self.touch_row(i);
        }
        self.col_len[j] = 0;
        self.changes += 1;
    }

    fn fix(&mut self, j: usize, value: f64) {
        self.clean_col(j);
        if value != 0.0 {
            for k in 0..self.cols[j].len() {
                let (i, a) = self.cols[j][k];
                self.shift_sides(i as usize, -a * value);
            }
            self.offset += self.cost[j] * value;
        }
        self.steps.push(Step::Fix { j: j as u32, value });
        self.remove_col(j);
    }

    fn shift_sides(&mut self, i: usize, by: f64) {
        let equal = self.row_lo[i] == self.row_hi[i];
        self.row_lo[i] = plus(self.row_lo[i], by);
        self.row_hi[i] = if equal { self.row_lo[i] } else { plus(self.row_hi[i], by) };
    }

    /// Rows that stop the column from going down and up.
    fn locks(&self, j: usize) -> (usize, usize) {
        let (mut down, mut up) = (0, 0);
        for &(i, a) in &self.cols[j] {
            let (below, above) = (self.row_lo[i as usize] > -INF, self.row_hi[i as usize] < INF);
            down += usize::from(if a > 0.0 { below } else { above });
            up += usize::from(if a > 0.0 { above } else { below });
        }
        (down, up)
    }

    fn row_pass(&mut self, i: usize) -> Done {
        self.noise[i] = INF;
        self.refresh(i);
        let (lo, hi) = (self.row_lo[i], self.row_hi[i]);
        let (least, most) = (self.least[i].value().unwrap_or(-INF), self.most[i].value().unwrap_or(INF));
        if least > hi + FEASIBLE * size(hi) || most < lo - FEASIBLE * size(lo) || lo > hi + FEASIBLE * size(hi) {
            return Err("Infeasible rows".into());
        }
        if self.row_len[i] == 0 {
            self.remove_row(i);
            return Ok(());
        }
        if self.row_len[i] == 1 {
            let (j, a) = self.rows[i][0];
            self.remove_row(i);
            self.count("singleton_rows");
            let (p, q) = if a > 0.0 { (lo / a, hi / a) } else { (hi / a, lo / a) };
            self.set_bound(j as usize, false, p)?;
            return self.set_bound(j as usize, true, q);
        }
        for (forced, down) in [(least >= hi - 1e-9 * size(hi), true), (most <= lo + 1e-9 * size(lo), false)] {
            if forced {
                let row = std::mem::take(&mut self.rows[i]);
                self.rows[i].clone_from(&row);
                self.remove_row(i);
                self.count("forcing_rows");
                for (j, a) in row {
                    let j = j as usize;
                    let v = if (a > 0.0) == down { self.lo[j] } else { self.hi[j] };
                    self.set_bound(j, false, v)?;
                    self.set_bound(j, true, v)?;
                }
                return Ok(());
            }
        }
        let free_lo = lo == -INF || least >= lo - TIGHT * size(lo);
        let free_hi = hi == INF || most <= hi + TIGHT * size(hi);
        if free_lo && free_hi {
            self.remove_row(i);
            self.count("redundant_rows");
            return Ok(());
        }
        if (free_lo && lo > -INF) || (free_hi && hi < INF) {
            if free_lo {
                self.row_lo[i] = -INF;
            } else {
                self.row_hi[i] = INF;
            }
            for k in 0..self.rows[i].len() {
                self.touch_col(self.rows[i][k].0 as usize);
            }
        }
        if self.rows[i].iter().all(|e| self.whole[e.0 as usize]) {
            self.round_sides(i)?;
        }
        self.tighten_bounds(i)?;
        if self.row_lo[i] == self.row_hi[i] {
            if self.row_len[i] == 2 {
                self.doubleton(i)?;
            }
        } else {
            self.tighten_coefficients(i);
        }
        Ok(())
    }

    /// The activity of a row of whole numbers is a multiple of the unit of its coefficients.
    fn round_sides(&mut self, i: usize) -> Done {
        let Some(g) = unit(&self.rows[i]) else { return Ok(()) };
        let (p, q) = ((self.row_lo[i] / g - WHOLE).ceil() * g, (self.row_hi[i] / g + WHOLE).floor() * g);
        if p > q + 0.5 * g {
            return Err("Infeasible whole-number row".into());
        }
        if p > self.row_lo[i] + 1e-9 || q < self.row_hi[i] - 1e-9 {
            (self.row_lo[i], self.row_hi[i]) = (p.max(self.row_lo[i]), q.min(self.row_hi[i]));
            self.count("rounded_sides");
        }
        if self.row_lo[i] == self.row_hi[i] {
            self.change_steps(i, g)?;
        }
        Ok(())
    }

    /// If all but one coefficient of an equation share a divisor, the last column moves in steps of it.
    fn change_steps(&mut self, i: usize, unit: f64) -> Done {
        let whole: Vec<u64> = self.rows[i].iter().map(|e| (e.1 / unit).abs().round() as u64).collect();
        let mut after = vec![0; whole.len() + 1];
        for k in (0..whole.len()).rev() {
            after[k] = gcd(whole[k], after[k + 1]);
        }
        let mut before = 0;
        let mut found = None;
        for (k, &a) in whole.iter().enumerate() {
            let others = gcd(before, after[k + 1]);
            if (2..=1000).contains(&others) && a % others != 0 {
                found = Some((k, others));
            }
            before = gcd(before, a);
        }
        let Some((k, divisor)) = found else { return Ok(()) };
        let (j, a) = self.rows[i][k];
        let (j, step) = (j as usize, divisor as f64);
        let (a, side) = ((a / unit).round(), (self.row_lo[i] / unit).round());
        let Some(base) = (0..divisor).map(|b| b as f64).find(|b| (a * b - side) % step == 0.0) else {
            return Err("Infeasible whole-number equation".into());
        };
        self.clean_col(j);
        if side.abs() > 1e12 || self.cols[j].iter().any(|e| (e.1 * step).abs() > 1e7) {
            return Ok(());
        }
        for at in 0..self.cols[j].len() {
            let (r, v) = self.cols[j][at];
            self.cols[j][at].1 = v * step;
            let r = r as usize;
            self.ticks += self.rows[r].len();
            if let Some(e) = self.rows[r].iter_mut().find(|e| e.0 as usize == j) {
                e.1 = v * step;
            }
            self.shift_sides(r, -v * base);
            self.noise[r] = INF;
            self.touch_row(r);
        }
        self.offset += self.cost[j] * base;
        self.cost[j] *= step;
        (self.lo[j], self.hi[j]) = (((self.lo[j] - base) / step - WHOLE).ceil(), ((self.hi[j] - base) / step + WHOLE).floor());
        self.steps.push(Step::Scale { j: j as u32, step, base });
        self.count("scaled_columns");
        self.touch_col(j);
        if self.lo[j] > self.hi[j] {
            return Err("Infeasible whole-number equation".into());
        }
        self.refresh(i);
        Ok(())
    }

    /// Bounds of integer columns from the activity of a row.
    fn tighten_bounds(&mut self, i: usize) -> Done {
        if self.least[i].infinite > 1 && self.most[i].infinite > 1 {
            return Ok(());
        }
        let row = std::mem::take(&mut self.rows[i]);
        let mut done = Ok(());
        for &(j, a) in &row {
            let j = j as usize;
            if !self.whole[j] || self.lo[j] == self.hi[j] {
                continue;
            }
            // Read directly, since the row is away and cannot be summed again.
            let (p, q) = self.span(j, a);
            let above = self.least[i].without(p).map_or(INF, |v| self.row_hi[i] - v) / a;
            let below = self.most[i].without(q).map_or(-INF, |v| self.row_lo[i] - v) / a;
            let (low, high) = if a > 0.0 { (below, above) } else { (above, below) };
            let before = (self.lo[j], self.hi[j]);
            // Far bounds only add rounding errors.
            if low.abs() < 1e8 {
                done = self.set_bound(j, false, low);
            }
            if high.abs() < 1e8 && done.is_ok() {
                done = self.set_bound(j, true, high);
            }
            if done.is_err() {
                break;
            }
            if before != (self.lo[j], self.hi[j]) {
                self.count("tightened_bounds");
            }
        }
        self.rows[i] = row;
        done
    }

    /// Changes one entry in both lists.
    fn set_entry(&mut self, i: usize, j: usize, v: f64) {
        self.ticks += self.rows[i].len() + self.cols[j].len();
        if let Some(e) = self.rows[i].iter_mut().find(|e| e.0 as usize == j) {
            e.1 = v;
        }
        if let Some(e) = self.cols[j].iter_mut().find(|e| e.0 as usize == i) {
            e.1 = v;
        }
        self.noise[i] = INF;
        self.touch_col(j);
    }

    /// Lowers the coefficient of an integer column in a one-sided row that is redundant
    /// unless the column is at its bound. The relaxation gets tighter, whole points stay.
    fn tighten_coefficients(&mut self, i: usize) {
        if self.row_lo[i] > -INF && self.row_hi[i] < INF || self.ticks > self.limit {
            return;
        }
        // Written as side * row <= limit.
        let side = if self.row_hi[i] < INF { 1.0 } else { -1.0 };
        let old = if side > 0.0 { self.row_hi[i] } else { -self.row_lo[i] };
        let mut limit = old;
        self.clean_row(i);
        if !self.rows[i].iter().any(|e| self.whole[e.0 as usize]) {
            return;
        }
        let row = self.rows[i].clone();
        // Bounds of continuous columns may come from other rows, which stay in the model.
        let mut most = 0.0;
        for &(j, a) in &row {
            let (j, a) = (j as usize, side * a);
            let mut v = if a > 0.0 { self.hi[j] } else { self.lo[j] };
            if !self.whole[j] && self.cols[j].len() < 50 {
                self.ticks += self.cols[j].len();
                let (p, q) = self.implied(j, i);
                let better = if a > 0.0 { q + TIGHT * q.abs() } else { p - TIGHT * p.abs() };
                if better.abs() < 1e7 && a * better < a * v - 1e-6 {
                    v = better;
                }
            }
            most += a * v;
            if most == INF {
                return;
            }
        }
        for &(j, a) in &row {
            let (j, a) = (j as usize, side * a);
            // Room of the row when the column is one step away from its bound.
            let spare = plus(plus(limit, a.abs()), -most);
            if !self.whole[j] || self.lo[j] == self.hi[j] || spare <= 1e-6 * a.abs() || a.abs() <= spare || limit >= most {
                continue;
            }
            let (new, bound) = if a > 0.0 { (plus(a, -spare), self.hi[j]) } else { (plus(a, spare), self.lo[j]) };
            if new.abs() < 1e-4 {
                continue;
            }
            let change = (a - new) * bound;
            limit = plus(limit, -change);
            most -= change;
            self.set_entry(i, j, side * new);
            self.count("tightened_coefficients");
        }
        if limit != old {
            if side > 0.0 {
                self.row_hi[i] = limit;
            } else {
                self.row_lo[i] = -limit;
            }
            self.note(i);
        }
    }

    /// Remembers a row as it is now.
    fn note(&mut self, i: usize) {
        self.clean_row(i);
        if self.rows[i].len() < 100 {
            self.steps.push(Step::Row { entries: self.rows[i].clone(), lo: self.row_lo[i], hi: self.row_hi[i] });
        }
    }

    fn doubleton(&mut self, i: usize) -> Done {
        self.clean_row(i);
        let [(x, a), (y, b)] = self.rows[i][..] else { return Ok(()) };
        let side = self.row_lo[i];
        let fits = |w: &Self, x: u32, a: f64, y: u32, b: f64| {
            let (x, y) = (x as usize, y as usize);
            // Whole ratios bring no rounding, so they may be larger.
            let ratio = (b / a).abs();
            let most = if ratio == ratio.round() { 100.0 * GROWTH } else { GROWTH };
            (1.0 / GROWTH..=most).contains(&ratio)
                && (!w.integer[x] || (w.whole[y] && is_whole(b / a) && is_whole(side / a)))
        };
        let (first, second) = (fits(self, x, a, y, b), fits(self, y, b, x, a));
        let short = self.col_len[x as usize] <= self.col_len[y as usize];
        let (x, a, y, b) = match (first, second) {
            (true, true) if short => (x, a, y, b),
            (true, false) => (x, a, y, b),
            (_, true) => (y, b, x, a),
            _ => return Ok(()),
        };
        let (x, y) = (x as usize, y as usize);
        self.clean_col(x);
        if self.cols[x].iter().any(|e| (e.1 / a).abs() > GROWTH) || self.ticks > self.limit {
            return Ok(());
        }
        // The bounds of x go to y.
        let (p, q) = ((side - a * self.lo[x]) / b, (side - a * self.hi[x]) / b);
        self.set_bound(y, false, p.min(q))?;
        self.set_bound(y, true, p.max(q))?;
        self.integer[y] |= self.integer[x];
        self.count("doubleton_equations");
        self.substitute(x, i, a);
        Ok(())
    }

    /// Adds `factor` times a row with entries `pivot` and equal sides `base` to row `r`.
    fn add_row(&mut self, r: usize, pivot: &[(u32, f64)], factor: f64, base: f64) {
        self.clean_row(r);
        let mut row = std::mem::take(&mut self.rows[r]);
        self.ticks += row.len() + pivot.len();
        for &(k, b) in pivot {
            self.mark[k as usize] = b;
        }
        let mut gone = false;
        for e in &mut row {
            let k = e.0 as usize;
            if self.mark[k] == 0.0 {
                continue;
            }
            let new = plus(e.1, factor * self.mark[k]);
            self.mark[k] = 0.0;
            self.ticks += self.cols[k].len();
            if new.abs() < 1e-9 || new.abs() < CRUMBS[0] * e.1.abs() {
                e.1 = 0.0;
                gone = true;
                self.clean_col(k);
                self.cols[k].retain(|e| e.0 as usize != r);
                self.col_len[k] = self.cols[k].len() as u32;
            } else {
                e.1 = new;
                if let Some(e) = self.cols[k].iter_mut().find(|e| e.0 as usize == r) {
                    e.1 = new;
                }
            }
            self.touch_col(k);
        }
        if gone {
            row.retain(|e| e.1 != 0.0);
        }
        for &(k, b) in pivot {
            if std::mem::take(&mut self.mark[k as usize]) != 0.0 {
                row.push((k, factor * b));
                self.cols[k as usize].push((r as u32, factor * b));
                self.col_len[k as usize] += 1;
                self.touch_col(k as usize);
            }
        }
        self.row_len[r] = row.len() as u32;
        self.rows[r] = row;
        self.noise[r] = INF;
        if base != 0.0 {
            self.shift_sides(r, factor * base);
        }
        self.touch_row(r);
    }

    /// Eliminates column `j` with the equation `i`, where it has coefficient `a`. Its bounds must be implied.
    fn substitute(&mut self, j: usize, i: usize, a: f64) {
        self.clean_row(i);
        self.clean_col(j);
        let base = self.row_lo[i];
        let pivot = self.rows[i].clone();
        for (r, v) in self.cols[j].clone() {
            if r as usize != i {
                self.add_row(r as usize, &pivot, -v / a, base);
            }
        }
        let price = self.cost[j] / a;
        let mut terms = Vec::with_capacity(pivot.len());
        for &(k, b) in pivot.iter().filter(|e| e.0 as usize != j) {
            if price != 0.0 {
                self.cost[k as usize] = plus(self.cost[k as usize], -price * b);
            }
            terms.push((k, -b / a));
        }
        self.offset += price * base;
        self.steps.push(Step::Substitute { j: j as u32, base: base / a, terms });
        self.remove_row(i);
        self.remove_col(j);
    }

    fn col_pass(&mut self, j: usize) -> Done {
        self.clean_col(j);
        let (lo, hi, c) = (self.lo[j], self.hi[j], self.cost[j]);
        if lo > hi {
            return Err("Infeasible bounds".into());
        }
        if hi - lo <= 1e-10 {
            self.count("fixed_columns");
            self.fix(j, lo);
            return Ok(());
        }
        let (down, up) = self.locks(j);
        for (blocked, dir, bound, other) in [(down, -1.0, lo, hi), (up, 1.0, hi, lo)] {
            // Going this way never hurts.
            if blocked > 0 || dir * c > 0.0 {
                continue;
            }
            if c == 0.0 && self.col_len[j] == 0 {
                self.fix(j, pick(lo, hi, false));
            } else if bound.is_finite() {
                self.count("dual_fixed");
                self.fix(j, bound);
            } else if c == 0.0 {
                let start = if other.is_finite() { other } else { 0.0 };
                self.push_out(j, dir > 0.0, start);
            }
            // Otherwise the model is unbounded or infeasible, which is not for presolve to say.
            return Ok(());
        }
        if self.col_len[j] == 1 {
            self.singleton(j);
        }
        Ok(())
    }

    /// A column without cost and without bound satisfies all its rows when it moves far enough.
    fn push_out(&mut self, j: usize, up: bool, start: f64) {
        let column = self.cols[j].clone();
        let mut rows = Vec::with_capacity(column.len());
        for (i, a) in column {
            let i = i as usize;
            self.clean_row(i);
            let rest: Entries = self.rows[i].iter().filter(|e| e.0 as usize != j).copied().collect();
            rows.push((a, if (a > 0.0) == up { self.row_lo[i] } else { self.row_hi[i] }, rest));
            self.remove_row(i);
        }
        self.count("pushed_columns");
        self.steps.push(Step::Push { j: j as u32, up, start, whole: self.integer[j], rows });
        self.remove_col(j);
    }

    /// A column in one row becomes part of its sides.
    fn singleton(&mut self, j: usize) {
        let (i, a) = self.cols[j][0];
        let (i, c) = (i as usize, self.cost[j]);
        if self.ticks > self.limit {
            return;
        }
        let equal = self.row_lo[i] == self.row_hi[i];
        let mut side = self.row_lo[i];
        if c != 0.0 && !equal {
            // The cost pulls the column until the row is tight, unless its own bound comes first.
            let (p, q) = self.free(j);
            if !(if c > 0.0 { p } else { q }) {
                return;
            }
            side = if c * a > 0.0 { self.row_lo[i] } else { self.row_hi[i] };
        }
        self.clean_row(i);
        self.ticks += self.rows[i].len();
        let whole = self.integer[j];
        if (c != 0.0 || whole) && self.rows[i].iter().any(|e| (e.1 / a).abs() > GROWTH) {
            return;
        }
        if whole {
            let sides = if c != 0.0 { [side; 2] } else { [self.row_lo[i], self.row_hi[i]] };
            let fits = |e: &(u32, f64)| self.whole[e.0 as usize] && is_whole(e.1 / a);
            if !sides.iter().all(|s| whole_side(s / a)) || !self.rows[i].iter().all(fits) {
                return;
            }
            self.make_integer(i);
        }
        let rest: Entries = self.rows[i].iter().filter(|e| e.0 as usize != j).copied().collect();
        if c != 0.0 {
            (self.row_lo[i], self.row_hi[i]) = (side, side);
            for &(k, b) in &rest {
                self.cost[k as usize] = plus(self.cost[k as usize], -c / a * b);
                self.touch_col(k as usize);
            }
            self.offset += c / a * side;
        }
        let (low, high) = self.span(j, a);
        let (lo, hi) = (self.row_lo[i], self.row_hi[i]);
        self.steps.push(Step::Slack { j: j as u32, a, lo, hi, low: self.lo[j], high: self.hi[j], whole, rest });
        (self.row_lo[i], self.row_hi[i]) = (plus(lo, -high), plus(hi, -low));
        self.count("slack_columns");
        self.remove_col(j);
        for k in 0..self.rows[i].len() {
            self.touch_col(self.rows[i][k].0 as usize);
        }
    }

    /// An integer column leaves with this row, so what it is computed from must be whole for sure.
    fn make_integer(&mut self, i: usize) {
        for k in 0..self.rows[i].len() {
            self.integer[self.rows[i][k].0 as usize] = true;
        }
    }

    /// Cheap reductions until few are left.
    fn settle(&mut self) -> Done {
        for round in 0..40 {
            let before = self.changes;
            for (k, i) in std::mem::take(&mut self.row_queue).into_iter().enumerate() {
                self.row_waits[i as usize] = false;
                if k % 256 == 0 && self.clock.over() {
                    return Ok(());
                }
                if self.row_on[i as usize] {
                    self.row_pass(i as usize)?;
                }
            }
            for (k, j) in std::mem::take(&mut self.col_queue).into_iter().enumerate() {
                self.col_waits[j as usize] = false;
                if k % 256 == 0 && self.clock.over() {
                    return Ok(());
                }
                if self.col_on[j as usize] {
                    self.col_pass(j as usize)?;
                }
            }
            let few = round > 8 && self.changes - before < (self.rows.len() + self.cols.len()) / 2000;
            if few || self.row_queue.is_empty() && self.col_queue.is_empty() {
                break;
            }
        }
        Ok(())
    }

    /// Drops rows that hold because of bounds that other rows imply for continuous columns.
    /// The source of a bound uses written bounds only and must still be there when its bound is used.
    fn covered_rows(&mut self) {
        const NONE: u32 = u32::MAX;
        let n = self.cols.len();
        let mut low: Vec<(f64, u32)> = self.lo.iter().map(|&v| (v, NONE)).collect();
        let mut high: Vec<(f64, u32)> = self.hi.iter().map(|&v| (v, NONE)).collect();
        if (0..n).all(|j| self.whole[j] || !self.col_on[j]) {
            return;
        }
        for i in 0..self.rows.len() {
            self.clean_row(i);
            self.refresh(i);
            if self.least[i].infinite > 1 && self.most[i].infinite > 1 {
                continue;
            }
            for k in 0..self.rows[i].len() {
                let (j, a) = self.rows[i][k];
                let j = j as usize;
                if self.whole[j] {
                    continue;
                }
                let (p, q) = self.implied_by(i, j, a);
                if p.abs() < 1e8 && p > low[j].0 + 1e-6 * size(p) {
                    low[j] = (p - TIGHT * size(p), i as u32);
                }
                if q.abs() < 1e8 && q < high[j].0 - 1e-6 * size(q) {
                    high[j] = (q + TIGHT * size(q), i as u32);
                }
            }
        }
        for i in 0..self.rows.len() {
            if !self.row_on[i] || !self.rows[i].iter().any(|e| low[e.0 as usize].1 != NONE || high[e.0 as usize].1 != NONE) {
                continue;
            }
            let (mut least, mut most) = (0.0, 0.0);
            for &(j, a) in &self.rows[i] {
                let j = j as usize;
                let live = |(v, from): (f64, u32), own: f64| {
                    if from != NONE && from as usize != i && self.row_on[from as usize] { v } else { own }
                };
                let (p, q) = span(a, live(low[j], self.lo[j]), live(high[j], self.hi[j]));
                (least, most) = (least + p, most + q);
            }
            let (lo, hi) = (self.row_lo[i], self.row_hi[i]);
            if least >= lo - TIGHT * size(lo) && most <= hi + TIGHT * size(hi) {
                self.remove_row(i);
                self.count("covered_rows");
            }
        }
    }

    /// Continuous columns that are whole whenever, or without loss as soon as, the integer ones are.
    fn implied_integers(&mut self) -> Done {
        let m = self.rows.len();
        let mut others = vec![0u32; m];
        for i in 0..m {
            if self.row_on[i] {
                self.clean_row(i);
                others[i] = self.rows[i].iter().filter(|e| !self.whole[e.0 as usize]).count() as u32;
            }
        }
        // Rows in which the column is the only one that may be fractional and has whole breakpoints.
        let mut good = vec![0u32; self.cols.len()];
        let mut stack: Vec<usize> = (0..m).filter(|&i| others[i] == 1).collect();
        while let Some(i) = stack.pop() {
            let Some(&(j, a)) = self.rows[i].iter().find(|e| !self.whole[e.0 as usize]) else { continue };
            let j = j as usize;
            let (lo, hi) = (self.row_lo[i], self.row_hi[i]);
            if !whole_side(lo / a) || !whole_side(hi / a) || !self.rows[i].iter().all(|e| is_whole(e.1 / a)) {
                continue;
            }
            good[j] += 1;
            let settled = good[j] == self.col_len[j] && whole_side(self.lo[j]) && whole_side(self.hi[j]);
            if lo == hi || settled {
                self.whole[j] = true;
                self.count("implied_integers");
                self.set_bound(j, false, self.lo[j])?;
                self.set_bound(j, true, self.hi[j])?;
                self.clean_col(j);
                self.touch_col(j);
                for k in 0..self.cols[j].len() {
                    let r = self.cols[j][k].0 as usize;
                    others[r] -= 1;
                    self.touch_row(r);
                    if others[r] == 1 {
                        stack.push(r);
                    }
                }
            }
        }
        Ok(())
    }

    /// Bounds on the row prices from the continuous columns, whose reduced costs have a known
    /// sign where a bound is missing or never reached. Fixes columns whose reduced cost cannot
    /// be zero, and returns for each row the side on which every optimal solution has it.
    fn dual_bounds(&mut self) -> Vec<Side> {
        let m = self.rows.len();
        let mut tight = vec![Side::Open; m];
        if !self.prices {
            return tight;
        }
        let mut price: Vec<[f64; 2]> = (0..m)
            .map(|i| [if self.row_hi[i] == INF { 0.0 } else { -INF }, if self.row_lo[i] == -INF { 0.0 } else { INF }])
            .collect();
        let mut signs: Vec<(usize, bool, bool)> = Vec::new();
        for j in 0..self.cols.len() {
            if !self.col_on[j] || self.integer[j] {
                continue;
            }
            let (p, q) = self.implied(j, usize::MAX);
            // Never reached, or reached in the only row of the column, which then holds it.
            let margin = |b: f64| if self.col_len[j] == 1 { -TIGHT } else { FEASIBLE } * size(b);
            let no_lo = self.lo[j] == -INF || p > self.lo[j] + margin(self.lo[j]);
            let no_hi = self.hi[j] == INF || q < self.hi[j] - margin(self.hi[j]);
            if no_lo || no_hi {
                signs.push((j, no_lo, no_hi));
            }
        }
        if signs.is_empty() {
            return tight;
        }
        for _ in 0..5 {
            let mut changed = 0;
            for &(j, no_lo, no_hi) in &signs {
                let (mut least, mut most) = (Sum::default(), Sum::default());
                for &(i, a) in &self.cols[j] {
                    let (p, q) = span(a, price[i as usize][0], price[i as usize][1]);
                    least.add(p);
                    most.add(q);
                }
                let c = self.cost[j];
                for &(i, a) in &self.cols[j] {
                    let y = &mut price[i as usize];
                    let (p, q) = span(a, y[0], y[1]);
                    // The sum of a y is at most c without an upper bound and at least c without a lower one.
                    let above = if no_hi { least.without(p).map_or(INF, |v| c - v) } else { INF } / a;
                    let below = if no_lo { most.without(q).map_or(-INF, |v| c - v) } else { -INF } / a;
                    let (low, high) = if a > 0.0 { (below, above) } else { (above, below) };
                    let step = |v: f64| 1e-3 * size(v);
                    if low.abs() < 1e9 && low > y[0] + step(low) {
                        y[0] = low - 1e-9 * size(low);
                        changed += 1;
                    }
                    if high.abs() < 1e9 && high < y[1] - step(high) {
                        y[1] = high + 1e-9 * size(high);
                        changed += 1;
                    }
                    if y[0] > y[1] {
                        // No dual solution: unbounded or infeasible. Leave it alone.
                        return tight;
                    }
                }
            }
            if changed == 0 || self.clock.over() {
                break;
            }
        }
        for i in 0..m {
            if self.row_on[i] && self.row_lo[i] != self.row_hi[i] {
                if price[i][0] > DUAL {
                    tight[i] = Side::Low;
                } else if price[i][1] < -DUAL {
                    tight[i] = Side::High;
                }
            }
        }
        for j in 0..self.cols.len() {
            if !self.col_on[j] {
                continue;
            }
            self.clean_col(j);
            let (mut least, mut most) = (Sum::default(), Sum::default());
            for &(i, a) in &self.cols[j] {
                let (p, q) = span(a, price[i as usize][0], price[i as usize][1]);
                least.add(p);
                most.add(q);
            }
            let c = self.cost[j];
            let margin = DUAL * size(c);
            if most.value().is_some_and(|v| c - v > margin) && self.lo[j].is_finite() {
                self.priced = true;
                self.count("dual_bound_fixed");
                self.fix(j, self.lo[j]);
            } else if least.value().is_some_and(|v| c - v < -margin) && self.hi[j].is_finite() {
                self.priced = true;
                self.count("dual_bound_fixed");
                self.fix(j, self.hi[j]);
            }
        }
        tight
    }

    fn tight_side(&self, i: usize, side: Side) -> Option<f64> {
        match side {
            Side::Open => None,
            Side::Low => Some(self.row_lo[i]),
            Side::High => Some(self.row_hi[i]),
        }
    }

    /// Eliminates implied free columns through equations, and through inequalities that some
    /// optimal solution satisfies with equality: by their price, or because nothing else holds the column.
    fn free_columns(&mut self, fill: usize) -> Done {
        let tight = self.dual_bounds();
        for i in 0..self.rows.len() {
            if self.row_on[i] && self.row_len[i] == 2 {
                if let Some(side) = self.tight_side(i, tight[i]) {
                    (self.row_lo[i], self.row_hi[i]) = (side, side);
                    self.priced = true;
                    self.touch_row(i);
                }
            }
        }
        let mut order: Vec<u32> = (0..self.cols.len() as u32).filter(|&j| self.col_on[j as usize] && self.col_len[j as usize] > 1).collect();
        order.sort_by_key(|&j| self.col_len[j as usize]);
        for (n, j) in order.into_iter().enumerate() {
            let j = j as usize;
            if n % 256 == 0 && self.clock.over() || self.ticks > self.limit {
                break;
            }
            if !self.col_on[j] || self.col_len[j] < 2 || self.col_len[j] > 30 {
                continue;
            }
            self.clean_col(j);
            self.ticks += self.cols[j].len();
            let (p, q) = self.free(j);
            if !p || !q {
                continue;
            }
            let Some((i, a, side)) = self.pivot(j, &tight, fill) else { continue };
            if self.integer[j] {
                self.make_integer(i);
            }
            self.priced |= tight[i] != Side::Open;
            (self.row_lo[i], self.row_hi[i]) = (side, side);
            self.count("free_columns");
            self.substitute(j, i, a);
        }
        Ok(())
    }

    /// Shortest row that can eliminate the free column `j`, with its coefficient and side.
    fn pivot(&mut self, j: usize, tight: &[Side], fill: usize) -> Option<(usize, f64, f64)> {
        let column = self.cols[j].clone();
        let largest = column.iter().map(|e| e.1.abs()).fold(0.0, f64::max);
        let (down, up) = self.locks(j);
        let (whole, c) = (self.integer[j], self.cost[j]);
        let mut best: Option<(usize, usize, f64, f64)> = None;
        for &(i, a) in &column {
            let i = i as usize;
            let length = self.row_len[i] as usize;
            if largest / a.abs() > GROWTH || best.is_some_and(|b| b.0 <= length) || length > 1000 {
                continue;
            }
            let (lo, hi) = (self.row_lo[i], self.row_hi[i]);
            let (below, above) = if a > 0.0 { (lo, hi) } else { (hi, lo) };
            let side = if lo == hi {
                lo
            } else if whole {
                continue;
            } else if let Some(side) = self.tight_side(i, tight[i]) {
                side
            } else if c >= 0.0 && down == 1 && below.is_finite() {
                below
            } else if c <= 0.0 && up == 1 && above.is_finite() {
                above
            } else {
                continue;
            };
            self.clean_row(i);
            self.ticks += length;
            let fits = |e: &(u32, f64)| (e.1 / a).abs() <= GROWTH && (!whole || self.whole[e.0 as usize] && is_whole(e.1 / a));
            if self.rows[i].iter().all(fits) && (!whole || is_whole(side / a)) {
                best = Some((length, i, a, side));
            }
        }
        let (length, i, a, side) = best?;
        // New entries against those that go away.
        let worst = (length - 1) * (column.len() - 1);
        let room = length + column.len() - 1 + fill;
        if worst > room && length > 2 && column.len() > 2 {
            if worst > 3000 {
                return None;
            }
            for e in &self.rows[i] {
                self.mark[e.0 as usize] = 1.0;
            }
            let mut present = 0;
            for &(r, _) in column.iter().filter(|e| e.0 as usize != i) {
                self.clean_row(r as usize);
                self.ticks += self.rows[r as usize].len();
                present += self.rows[r as usize].iter().filter(|e| self.mark[e.0 as usize] != 0.0).count() - 1;
            }
            for e in &self.rows[i] {
                self.mark[e.0 as usize] = 0.0;
            }
            if worst - present > room {
                return None;
            }
        }
        Some((i, a, side))
    }

    /// Lists that are likely equal up to a factor, by a hash that comes first.
    fn groups(lists: &[Entries], on: &[bool]) -> Vec<(u64, u32)> {
        let mut keys: Vec<(u64, u32)> = Vec::new();
        for (k, list) in lists.iter().enumerate() {
            if !on[k] || list.is_empty() {
                continue;
            }
            let lead = list.iter().min_by_key(|e| e.0).map_or(1.0, |e| e.1);
            let sum = list.iter().fold(0u64, |h, e| {
                let v = ((e.1 / lead) as f32).to_bits();
                h.wrapping_add(mix((u64::from(e.0) << 32 | u64::from(v)) ^ 0x5bd1_e995))
            });
            keys.push((sum, k as u32));
        }
        keys.sort_unstable();
        keys
    }

    /// Factor `s` with `b = s a`, if there is one.
    fn factor(mark: &mut [f64], a: &[(u32, f64)], b: &[(u32, f64)]) -> Option<f64> {
        if a.len() != b.len() {
            return None;
        }
        for e in a {
            mark[e.0 as usize] = e.1;
        }
        let s = b[0].1 / mark[b[0].0 as usize];
        let same = s.is_finite() && b.iter().all(|e| (e.1 - s * mark[e.0 as usize]).abs() <= 1e-12 * e.1.abs());
        for e in a {
            mark[e.0 as usize] = 0.0;
        }
        same.then_some(s)
    }

    fn parallel_rows(&mut self) -> Done {
        for i in 0..self.rows.len() {
            self.clean_row(i);
        }
        let keys = Self::groups(&self.rows, &self.row_on);
        for group in keys.chunk_by(|a, b| a.0 == b.0) {
            let i = group[0].1 as usize;
            for &(_, r) in &group[1..] {
                let r = r as usize;
                let Some(s) = Self::factor(&mut self.mark, &self.rows[i], &self.rows[r]) else { continue };
                let (p, q) = (self.row_lo[r] / s, self.row_hi[r] / s);
                let (p, q) = if s > 0.0 { (p, q) } else { (q, p) };
                let (mut lo, hi) = (self.row_lo[i].max(p), self.row_hi[i].min(q));
                if lo > hi {
                    if lo > hi + FEASIBLE * size(lo) {
                        return Err("Infeasible parallel rows".into());
                    }
                    lo = hi;
                }
                (self.row_lo[i], self.row_hi[i]) = (lo, hi);
                self.remove_row(r);
                self.count("parallel_rows");
                self.touch_row(i);
            }
        }
        Ok(())
    }

    fn parallel_columns(&mut self) {
        for j in 0..self.cols.len() {
            self.clean_col(j);
        }
        let keys = Self::groups(&self.cols, &self.col_on);
        for group in keys.chunk_by(|a, b| a.0 == b.0) {
            let mut kept: Vec<usize> = Vec::new();
            for &(_, j) in group {
                let j = j as usize;
                for at in 0..kept.len() {
                    let k = kept[at];
                    let Some(s) = Self::factor(&mut self.mark, &self.cols[k], &self.cols[j]) else { continue };
                    if self.pair(j, k, s) {
                        break;
                    }
                    if self.pair(k, j, 1.0 / s) {
                        kept[at] = j;
                        break;
                    }
                }
                if self.col_on[j] && !kept.contains(&j) && kept.len() < 8 {
                    kept.push(j);
                }
            }
        }
    }

    /// Column `j` is `s` times column `k`. Removes `j` when costs and bounds allow it.
    fn pair(&mut self, j: usize, k: usize, s: f64) -> bool {
        // A whole step of j must be a possible step of k.
        if self.integer[k] && (!self.integer[j] || !is_whole(s)) {
            return false;
        }
        let s = if is_whole(s) { s.round() } else { s };
        let extra = plus(self.cost[j], -s * self.cost[k]);
        let equal = extra.abs() <= 1e-12 * self.cost[j].abs();
        // Everything goes to the cheaper one if its bound does not matter.
        let bound = if equal || extra > 0.0 { self.lo[j] } else { self.hi[j] };
        if bound.is_finite() && self.loose(k)[usize::from((s > 0.0) == (equal || extra > 0.0))] {
            self.fix(j, bound);
            self.count("dominated_parallel_columns");
            return true;
        }
        if !equal {
            return false;
        }
        let width = self.hi[k] - self.lo[k];
        let fits = match (self.integer[j], self.integer[k]) {
            (true, true) => width >= s.abs() - 1.0,
            (true, false) => width >= s.abs(),
            _ => true,
        };
        if !fits || !(1.0 / GROWTH..=GROWTH).contains(&s.abs()) {
            return false;
        }
        self.steps.push(Step::Merge {
            j: j as u32,
            k: k as u32,
            s,
            low: [self.lo[j], self.lo[k]],
            high: [self.hi[j], self.hi[k]],
            whole: [self.integer[j], self.integer[k]],
        });
        let (p, q) = self.span(j, s);
        (self.lo[k], self.hi[k]) = (self.lo[k] + p, self.hi[k] + q);
        self.whole[k] = self.whole[k] && self.whole[j] && is_whole(s);
        self.remove_col(j);
        for &(i, _) in &self.cols[k] {
            self.noise[i as usize] = INF;
        }
        self.touch_col(k);
        self.count("parallel_columns");
        true
    }

    /// Whether the bound of `x_j` in a direction never matters: the rows imply it, or a whole
    /// column with a cost against going there satisfies every row that asks for it at the bound.
    fn loose(&mut self, j: usize) -> [bool; 2] {
        let (p, q) = self.free(j);
        let mut loose = [p, q];
        for (at, dir) in [(0, -1.0), (1, 1.0)] {
            let bound = [self.lo[j], self.hi[j]][at];
            if loose[at] || !self.integer[j] || dir * self.cost[j] < 0.0 || !bound.is_finite() {
                continue;
            }
            loose[at] = true;
            for k in 0..self.cols[j].len() {
                let (i, a) = self.cols[j][k];
                let i = i as usize;
                let (least, most) = self.rest(i, j, a);
                // Going this way raises the activity if a * dir > 0, which only a lower side asks for.
                loose[at] &= if a * dir > 0.0 {
                    self.row_lo[i] == -INF || least.is_some_and(|v| v + a * bound >= self.row_lo[i] - TIGHT * size(self.row_lo[i]))
                } else {
                    self.row_hi[i] == INF || most.is_some_and(|v| v + a * bound <= self.row_hi[i] + TIGHT * size(self.row_hi[i]))
                };
            }
        }
        loose
    }

    /// Fixes columns at a bound when another one does the same work at no higher cost.
    fn dominated_columns(&mut self) {
        let n = self.cols.len();
        // Rows by hash in which the column raises, and in which it lowers, a limited activity.
        let mut signature = vec![[0u64; 2]; n];
        for j in 0..n {
            if !self.col_on[j] {
                continue;
            }
            self.clean_col(j);
            for &(i, a) in &self.cols[j] {
                let bit = 1u64 << (mix(u64::from(i) + 1) >> 58);
                let (below, above) = (self.row_lo[i as usize] > -INF, self.row_hi[i as usize] < INF);
                let (more, less) = if a > 0.0 { (above, below) } else { (below, above) };
                signature[j][0] |= if more { bit } else { 0 };
                signature[j][1] |= if less { bit } else { 0 };
            }
        }
        // Columns by the shortest row that keeps them from a finite bound, which each rival must share.
        let mut order: Vec<(u32, u32, bool)> = Vec::new();
        for k in (0..n).filter(|&k| self.col_on[k]) {
            for (down, bound) in [(true, self.lo[k]), (false, self.hi[k])] {
                let hurts = |&&(i, a): &&(u32, f64)| {
                    if (a > 0.0) == down { self.row_lo[i as usize] > -INF } else { self.row_hi[i as usize] < INF }
                };
                let row = self.cols[k].iter().filter(hurts).min_by_key(|e| self.row_len[e.0 as usize]);
                if let (true, Some(e)) = (bound.is_finite(), row) {
                    order.push((e.0, k as u32, down));
                }
            }
        }
        order.sort_unstable();
        let mut loose: Vec<Option<[bool; 2]>> = vec![None; n];
        let mut other = vec![0.0; self.rows.len()];
        // Rows are long, so the search ends early unless it finds something.
        let (mut work, mut budget) = (0, 2 * self.limit);
        let mut rivals: Vec<([u64; 2], u32, f64)> = Vec::new();
        for group in order.chunk_by(|a, b| a.0 == b.0) {
            let i = group[0].0 as usize;
            self.clean_row(i);
            rivals.clear();
            rivals.extend(self.rows[i].iter().map(|&(j, a)| (signature[j as usize], j, a)));
            for (at, &(_, k, down)) in group.iter().enumerate() {
                let k = k as usize;
                if !self.col_on[k] {
                    continue;
                }
                if work > budget || at % 64 == 0 && self.clock.over() {
                    return;
                }
                work += rivals.len();
                let sk = if down { 1.0 } else { -1.0 };
                let Some(ak) = self.cols[k].iter().find(|e| e.0 as usize == i).map(|e| e.1) else { continue };
                // What raises k's rows must raise the same or fewer of j, what lowers them the same or more.
                let [more, less] = if down { signature[k] } else { [signature[k][1], signature[k][0]] };
                for &(sign, j, aj) in &rivals {
                    let same = (aj > 0.0) == (ak > 0.0);
                    let (up, falls) = if same == down { (sign[0], sign[1]) } else { (sign[1], sign[0]) };
                    if up & !more != 0 || less & !falls != 0 || aj.abs() < ak.abs() {
                        continue;
                    }
                    let j = j as usize;
                    let sj = if same { sk } else { -sk };
                    if j == k || !self.col_on[j] || (self.integer[j] && !self.integer[k]) || sj * self.cost[j] > sk * self.cost[k] {
                        continue;
                    }
                    work += self.cols[j].len() + self.cols[k].len();
                    if !self.dominates(j, sj, k, sk, &mut other) {
                        continue;
                    }
                    let free = match loose[j] {
                        Some(v) => v,
                        None => *loose[j].insert(self.loose(j)),
                    };
                    if free[usize::from(sj > 0.0)] {
                        self.count("dominated_columns");
                        self.fix(k, if down { self.lo[k] } else { self.hi[k] });
                        budget += 30_000;
                        break;
                    }
                }
            }
        }
    }

    /// Whether `sj x_j` can grow by as much as `sk x_k` falls without harm to any row.
    fn dominates(&mut self, j: usize, sj: f64, k: usize, sk: f64, other: &mut [f64]) -> bool {
        for &(i, a) in &self.cols[k] {
            self.mark[i as usize] = sk * a;
        }
        for &(i, a) in &self.cols[j] {
            other[i as usize] = sj * a;
        }
        let good = [j, k].iter().all(|&c| {
            self.cols[c].iter().all(|&(i, _)| {
                let i = i as usize;
                let change = other[i] - self.mark[i];
                (self.row_hi[i] == INF || change <= 0.0) && (self.row_lo[i] == -INF || change >= 0.0)
            })
        });
        for &(i, _) in &self.cols[k] {
            self.mark[i as usize] = 0.0;
        }
        for &(i, _) in &self.cols[j] {
            other[i as usize] = 0.0;
        }
        good
    }

    /// Adds multiples of equations to other rows where more entries cancel than appear.
    fn sparsify(&mut self) {
        let budget = self.ticks + self.limit;
        for i in 0..self.rows.len() {
            if !self.row_on[i] || self.row_lo[i] != self.row_hi[i] || self.row_len[i] < 2 {
                continue;
            }
            if self.ticks > budget || i % 64 == 0 && self.clock.over() {
                return;
            }
            self.clean_row(i);
            let pivot = self.rows[i].clone();
            // A row that misses at most one entry of the equation has one of the two shortest columns.
            let mut short: Vec<u32> = pivot.iter().map(|e| e.0).collect();
            short.sort_by_key(|&j| self.col_len[j as usize]);
            let mut others: Vec<u32> = Vec::new();
            for &j in &short[..2] {
                self.clean_col(j as usize);
                others.extend(self.cols[j as usize].iter().map(|e| e.0).filter(|&r| r as usize != i));
            }
            others.sort_unstable();
            others.dedup();
            let smooth = pivot.iter().all(|e| !self.integer[e.0 as usize]);
            for r in others {
                let r = r as usize;
                self.clean_row(r);
                self.ticks += self.rows[r].len() + 2 * pivot.len();
                // New entries of continuous equations in rows with integers weaken cuts, those of general integers branching.
                let mixed = smooth && self.rows[r].iter().any(|e| self.integer[e.0 as usize]);
                if let Some(factor) = self.cancelling(&pivot, r, !mixed) {
                    self.add_row(r, &pivot, factor, self.row_lo[i]);
                    self.count("sparser_rows");
                }
            }
        }
    }

    /// Multiple of `pivot` that shortens row `r` most when added.
    fn cancelling(&mut self, pivot: &[(u32, f64)], r: usize, fill: bool) -> Option<f64> {
        for &(j, a) in pivot {
            self.mark[j as usize] = a;
        }
        let mut factors: Vec<f64> = Vec::new();
        for &(j, a) in &self.rows[r] {
            let b = std::mem::take(&mut self.mark[j as usize]);
            if b != 0.0 {
                factors.push(-a / b);
            }
        }
        let mut missing = 0;
        for &(j, _) in pivot {
            if std::mem::take(&mut self.mark[j as usize]) != 0.0 {
                let j = j as usize;
                missing += if fill && !(self.integer[j] && self.hi[j] - self.lo[j] > 1.5) { 1 } else { 2 };
            }
        }
        if missing > 1 {
            return None;
        }
        factors.sort_by(f64::total_cmp);
        let near = |a: f64, b: f64| (a - b).abs() <= 1e-10 * a.abs();
        let best = factors.chunk_by(|a, b| near(*a, *b)).max_by_key(|c| c.len())?;
        // Factors that are close but not equal would leave tiny entries.
        let clean = factors.iter().all(|&f| near(best[0], f) || (f - best[0]).abs() > 1e-3 * f.abs());
        let factor = best[0];
        if best.len() <= missing || !clean || !(1.0 / GROWTH..=GROWTH).contains(&factor.abs()) {
            return None;
        }
        // Each one in `factors` belongs to an entry, of which adding the pivot leaves this share. Tiny entries would
        // spread the sizes in the model over many orders, which ruins its relaxation.
        let crumbs = factors.iter().any(|f| (CRUMBS[0]..CRUMBS[1]).contains(&(1.0 - factor / f).abs()));
        (!crumbs).then_some(factor)
    }

    fn sizes(&self) -> (usize, usize, usize) {
        let live = |on: &[bool]| on.iter().filter(|v| **v).count();
        (live(&self.row_on), live(&self.col_on), self.row_len.iter().map(|&k| k as usize).sum())
    }

    fn run(&mut self) -> Done {
        let (mut probing, mut sparsify) = (3, true);
        for round in 0..30 {
            let before = self.changes;
            self.settle()?;
            if self.clock.over() {
                break;
            }
            self.implied_integers()?;
            self.free_columns(if round == 0 { 0 } else { 4 })?;
            self.settle()?;
            if self.clock.over() {
                break;
            }
            self.covered_rows();
            self.parallel_rows()?;
            self.parallel_columns();
            self.settle()?;
            if self.clock.over() {
                break;
            }
            self.dominated_columns();
            self.settle()?;
            if self.clock.over() {
                break;
            }
            let size = self.sizes().0 + self.sizes().1;
            if self.changes - before > size / 20 {
                continue;
            }
            if sparsify {
                sparsify = false;
                self.sparsify();
                self.settle()?;
                if self.clock.over() {
                    break;
                }
            }
            if probing > 0 {
                let before = self.changes;
                let (conflicts, early) = self.probe()?;
                sparsify = true;
                self.merge_cliques(&conflicts)?;
                self.settle()?;
                // Another round is free as long as it pays.
                probing -= usize::from(!early && self.changes - before <= size / 50);
                if self.changes - before > size / 1000 {
                    continue;
                }
            }
            if self.changes - before <= size / 1000 {
                break;
            }
        }
        self.settle()
    }

    /// The live part as a model of its own.
    fn finish(mut self, model: &Model, began: f64, clock: &Clock) -> Reduced {
        let after = self.sizes();
        let columns: Vec<u32> = (0..self.cols.len() as u32).filter(|&j| self.col_on[j as usize]).collect();
        let mut place = vec![usize::MAX; self.cols.len()];
        let mut out = Model { offset: self.offset, ..Model::default() };
        let mut implied = Vec::new();
        for (k, &j) in columns.iter().enumerate() {
            let j = j as usize;
            place[j] = k;
            out.columns.push(model.columns.get(j).cloned().unwrap_or_default());
            out.cost.push(self.cost[j]);
            out.integer.push(self.integer[j]);
            implied.push(self.whole[j] && !self.integer[j]);
            out.lower.push(self.lo[j]);
            out.upper.push(self.hi[j]);
        }
        for i in 0..self.rows.len() {
            if !self.row_on[i] {
                continue;
            }
            self.clean_row(i);
            // Whole-number rows are written in their unit.
            let mut g = 1.0;
            if self.rows[i].iter().all(|e| self.whole[e.0 as usize]) {
                let largest = self.rows[i].iter().map(|e| e.1.abs()).fold(0.0, f64::max);
                g = unit(&self.rows[i]).filter(|g| largest / g <= largest.max(1e4)).unwrap_or(1.0);
            }
            let scaled = |v: f64| if g == 1.0 { v } else { (v / g).round() };
            let mut row: Vec<(usize, f64)> = self.rows[i].iter().map(|e| (place[e.0 as usize], scaled(e.1))).collect();
            row.sort_unstable_by_key(|e| e.0);
            out.rows.push(row);
            out.row_names.push(model.row_names.get(i).cloned().unwrap_or_default());
            let (lo, hi) = (self.row_lo[i] / g, self.row_hi[i] / g);
            out.row_lower.push(if g == 1.0 { lo } else { (lo - WHOLE).ceil() });
            out.row_upper.push(if g == 1.0 { hi } else { (hi + WHOLE).floor() });
        }
        let nonzeros: usize = model.rows.iter().map(Vec::len).sum();
        let stats = json!({
            "before": [model.rows.len(), model.cost.len(), nonzeros],
            "after": [after.0, after.1, after.2],
            "reductions": self.counts,
            "seconds": clock.elapsed() - began,
        });
        Reduced { model: out, stats, implied, steps: self.steps, columns, width: model.cost.len() }
    }
}

/// `Err` means proven infeasible, up to tolerances.
pub fn presolve(model: &Model, clock: &Clock) -> Result<Reduced, String> {
    let began = clock.elapsed();
    let limit = clock.slice(0.1);
    let mut work = Work::new(model, limit);
    if let Err(e) = work.run() {
        if !work.priced {
            return Err(e);
        }
        // Row prices of an unbounded model prove anything, so the verdict has to stand without them.
        work = Work::new(model, limit);
        work.prices = false;
        work.run()?;
    }
    Ok(work.finish(model, began, clock))
}

/// Value in `[lo, hi]` that is nearest to zero, whole if asked. The lower end wins if rounding has crossed them.
fn pick(lo: f64, hi: f64, whole: bool) -> f64 {
    let (lo, hi) = if whole { ((lo - FEASIBLE).ceil(), (hi + FEASIBLE).floor()) } else { (lo, hi) };
    0.0f64.min(hi).max(lo)
}

impl Reduced {
    /// Input column behind each column of `model`.
    pub fn columns(&self) -> Vec<usize> {
        self.columns.iter().map(|&j| j as usize).collect()
    }

    /// A point of the reduced model becomes a point of the original one with the same objective.
    pub fn restore(&self, x: &[f64]) -> Vec<f64> {
        let mut out = vec![0.0; self.width];
        for (&j, &v) in self.columns.iter().zip(x) {
            out[j as usize] = v;
        }
        for step in self.steps.iter().rev() {
            match step {
                Step::Fix { j, value } => out[*j as usize] = *value,
                Step::Bound { .. } | Step::Row { .. } => {}
                Step::Substitute { j, base, terms } => out[*j as usize] = base + dot(terms, &out),
                Step::Slack { j, a, lo, hi, low, high, whole, rest } => {
                    let sum = dot(rest, &out);
                    let (p, q) = span(1.0 / a, lo - sum, hi - sum);
                    out[*j as usize] = pick(p.max(*low), q.min(*high), *whole).clamp(*low, *high);
                }
                Step::Push { j, up, start, whole, rows } => {
                    let mut v = *start;
                    for (a, side, rest) in rows {
                        let need = (side - dot(rest, &out)) / a;
                        v = if *up { v.max(need) } else { v.min(need) };
                    }
                    if *whole {
                        v = if *up { (v - 1e-9).ceil() } else { (v + 1e-9).floor() };
                    }
                    out[*j as usize] = v;
                }
                Step::Scale { j, step, base } => out[*j as usize] = base + step * out[*j as usize],
                Step::Merge { j, k, s, low, high, whole } => {
                    let y = out[*k as usize];
                    let (p, q) = span(1.0 / s, y - high[1], y - low[1]);
                    let v = pick(p.max(low[0]), q.min(high[0]), whole[0]).clamp(low[0], high[0]);
                    out[*j as usize] = v;
                    out[*k as usize] = (y - s * v).clamp(low[1], high[1]);
                }
            }
        }
        out
    }

    /// The place of a point of the input in the reduced model. It may break rows there, since a reduction
    /// may leave out good points as long as it keeps one of the best.
    pub fn place(&self, x: &[f64]) -> Vec<f64> {
        let mut full = x.to_vec();
        for step in &self.steps {
            match step {
                Step::Scale { j, step, base } => full[*j as usize] = (full[*j as usize] - base) / step,
                Step::Merge { j, k, s, .. } => full[*k as usize] += s * full[*j as usize],
                _ => {}
            }
        }
        self.columns.iter().map(|&j| full[j as usize]).collect()
    }

    /// What the reduced model says about the columns of the input. Some of it may only hold for one optimal point.
    pub fn claims(&self) -> Vec<Claim> {
        // Meaning of the columns that no longer stand for themselves.
        let mut meaning: HashMap<u32, (Vec<(usize, f64)>, f64)> = HashMap::new();
        let mut out = Vec::new();
        let mut claim = |meaning: &HashMap<u32, (Vec<(usize, f64)>, f64)>, row: &mut dyn Iterator<Item = (u32, f64)>, lo: f64, hi: f64, split: Option<usize>| {
            let mut sum: BTreeMap<usize, f64> = BTreeMap::new();
            let mut base = 0.0;
            for (j, a) in row {
                match meaning.get(&j) {
                    Some((terms, b)) => {
                        base += a * b;
                        terms.iter().for_each(|t| *sum.entry(t.0).or_default() += a * t.1);
                    }
                    None => *sum.entry(j as usize).or_default() += a,
                }
            }
            sum.retain(|_, a| a.abs() > 1e-9);
            if sum.is_empty() {
                return;
            }
            if lo > -INF {
                out.push(Claim { row: sum.iter().map(|(&j, &a)| (j, a)).collect(), right: lo - base, split });
            }
            if hi < INF {
                out.push(Claim { row: sum.iter().map(|(&j, &a)| (j, -a)).collect(), right: base - hi, split });
            }
        };
        for step in &self.steps {
            match step {
                Step::Bound { j, up, v, split } => {
                    let split = (*split != u32::MAX).then_some(*split as usize);
                    let (lo, hi) = if *up { (-INF, *v) } else { (*v, INF) };
                    claim(&meaning, &mut [(*j, 1.0)].into_iter(), lo, hi, split);
                }
                Step::Row { entries, lo, hi } => claim(&meaning, &mut entries.iter().copied(), *lo, *hi, None),
                Step::Fix { j, value } => claim(&meaning, &mut [(*j, 1.0)].into_iter(), *value, *value, None),
                Step::Substitute { j, base, terms } => {
                    claim(&meaning, &mut [(*j, 1.0)].into_iter().chain(terms.iter().map(|t| (t.0, -t.1))), *base, *base, None);
                }
                Step::Merge { j, k, s, .. } => {
                    let own = |j: u32| meaning.get(&j).cloned().unwrap_or((vec![(j as usize, 1.0)], 0.0));
                    let (more, mut sum) = (own(*j), own(*k));
                    sum.0.extend(more.0.iter().map(|t| (t.0, s * t.1)));
                    sum.1 += s * more.1;
                    meaning.insert(*k, sum);
                }
                Step::Scale { j, step, base } => {
                    let own = meaning.entry(*j).or_insert((vec![(*j as usize, 1.0)], 0.0));
                    own.0.iter_mut().for_each(|t| t.1 /= step);
                    own.1 = (own.1 - base) / step;
                }
                Step::Slack { .. } | Step::Push { .. } => {}
            }
        }
        let m = &self.model;
        for (k, &j) in self.columns.iter().enumerate() {
            claim(&meaning, &mut [(j, 1.0)].into_iter(), m.lower[k], m.upper[k], None);
        }
        for (i, row) in m.rows.iter().enumerate() {
            claim(&meaning, &mut row.iter().map(|&(k, a)| (self.columns[k], a)), m.row_lower[i], m.row_upper[i], None);
        }
        out
    }

    /// The reduced point behind an original one, or `None` when the reductions have cut it off.
    pub fn project(&self, x: &[f64]) -> Option<Vec<f64>> {
        let m = &self.model;
        let mut out = self.place(x);
        for (j, v) in out.iter_mut().enumerate() {
            let near = if m.integer[j] { v.round() } else { *v }.clamp(m.lower[j], m.upper[j]);
            if (near - *v).abs() > FEASIBLE {
                return None;
            }
            *v = near;
        }
        let fits = m.rows.iter().enumerate().all(|(i, row)| {
            let sum: f64 = row.iter().map(|e| e.1 * out[e.0]).sum();
            let (lo, hi) = (m.row_lower[i], m.row_upper[i]);
            sum >= lo - FEASIBLE * size(lo) && sum <= hi + FEASIBLE * size(hi)
        });
        fits.then_some(out)
    }
}

#[cfg(test)]
mod tests {
    use super::super::simplex::{Simplex, Sparse, Status};
    use super::*;
    use crate::util::Rng;

    /// Small numbers with many ties, so that every reduction finds work.
    fn random(rng: &mut Rng) -> Model {
        let (n, rows) = (2 + rng.below(6), 1 + rng.below(6));
        let mut m = Model::default();
        for j in 0..n {
            m.columns.push(format!("x{j}"));
            m.cost.push([0.0, 1.0, -1.0, 2.0, -3.0, 0.5, 1.5][rng.below(7)]);
            let kind = rng.below(5);
            m.integer.push(kind < 3);
            let (lo, hi) = match kind {
                0 | 1 => (0.0, 1.0),
                2 => (-(rng.below(3) as f64), rng.below(4) as f64),
                _ => [(0.0, INF), (0.0, 4.0), (-INF, INF), (-2.5, 3.0), (-INF, 1.5), (0.0, 10.0)][rng.below(6)],
            };
            m.lower.push(lo);
            m.upper.push(hi);
        }
        for i in 0..rows {
            let row: Vec<(usize, f64)> = if i > 0 && rng.below(5) == 0 {
                let s = [1.0, 2.0, -1.0, 0.5][rng.below(4)];
                m.rows[rng.below(i)].iter().map(|e| (e.0, s * e.1)).collect()
            } else {
                let dense = 2 + rng.below(4);
                let mut value = |j| (rng.below(5) < dense).then(|| (j, [1.0, 1.0, -1.0, 2.0, -2.0, 3.0, 0.5, 5.0, 1.5][rng.below(9)]));
                (0..n).filter_map(&mut value).collect()
            };
            // Sides near the activity of some point, so that most models are feasible.
            let middle = 0.5 * (rng.below(9) as f64 - 2.0);
            let (lo, hi) = match rng.below(5) {
                0 | 1 => (middle, middle),
                2 => (-INF, middle),
                3 => (middle, INF),
                _ => (middle, middle + 1.5),
            };
            m.rows.push(row);
            m.row_names.push(format!("r{i}"));
            m.row_lower.push(lo);
            m.row_upper.push(hi);
        }
        if n > 2 && rng.below(3) == 0 {
            // The last column repeats another one up to a factor.
            let (k, s) = (rng.below(n - 1), [1.0, 1.0, -1.0, 2.0][rng.below(4)]);
            for row in &mut m.rows {
                row.retain(|e| e.0 != n - 1);
                if let Some(e) = row.iter().find(|e| e.0 == k).copied() {
                    row.push((n - 1, s * e.1));
                }
            }
            if rng.below(2) == 0 {
                m.cost[n - 1] = s * m.cost[k];
            }
        }
        m.offset = rng.below(3) as f64;
        m
    }

    /// Binary columns in small packing, covering, partitioning and knapsack rows, with a few variable bounds.
    fn logical(rng: &mut Rng) -> Model {
        let (n, rows) = (5 + rng.below(5), 3 + rng.below(9));
        let mut m = Model::default();
        for j in 0..n {
            let whole = j + 2 < n || rng.below(2) == 0;
            m.columns.push(format!("x{j}"));
            m.cost.push(if rng.below(4) == 0 { -1.0 } else { [0.0, 1.0, 1.0, 2.0, 3.0][rng.below(5)] });
            m.integer.push(whole);
            m.lower.push(0.0);
            m.upper.push(if whole { 1.0 } else { [4.0, INF][rng.below(2)] });
        }
        for i in 0..rows {
            let mut order: Vec<usize> = (0..n).collect();
            rng.shuffle(&mut order);
            let length = 2 + rng.below(3.min(n - 1));
            let knapsack = rng.below(4) == 0;
            let mut turned = 0.0;
            let row: Vec<(usize, f64)> = order[..length]
                .iter()
                .map(|&j| {
                    let a = if knapsack { 1.0 + rng.below(4) as f64 } else { 1.0 };
                    if rng.below(4) == 0 {
                        turned += a;
                        (j, -a)
                    } else {
                        (j, a)
                    }
                })
                .collect();
            let one = if knapsack { 2.0 + rng.below(4) as f64 } else { 1.0 } - turned;
            let (lo, hi) = [(-INF, one), (-INF, one), (one, INF), (one, one)][rng.below(4)];
            m.rows.push(row);
            m.row_names.push(format!("r{i}"));
            m.row_lower.push(lo);
            m.row_upper.push(hi);
        }
        m
    }

    #[derive(Debug, PartialEq)]
    enum Best {
        None,
        Unbounded,
        /// Too many points or no clear answer.
        Skip,
        Point(f64, Vec<f64>),
    }

    /// Optimum by enumeration of the integer columns, and all points on the way.
    fn solve(m: &Model, seen: &mut Vec<Vec<f64>>) -> Best {
        let clock = Clock::new(60.0);
        let whole: Vec<usize> = (0..m.cost.len()).filter(|&j| m.integer[j]).collect();
        let count: f64 = whole.iter().map(|&j| m.upper[j] - m.lower[j] + 1.0).product();
        if count > 5000.0 {
            return Best::Skip;
        }
        if m.cost.is_empty() {
            let good = m.row_lower.iter().all(|&v| v <= FEASIBLE) && m.row_upper.iter().all(|&v| v >= -FEASIBLE);
            return if good { Best::Point(m.offset, Vec::new()) } else { Best::None };
        }
        let mut lp = Simplex::new(Sparse::from_lists(m.rows.iter()), &m.cost, &m.lower, &m.upper, &m.row_lower, &m.row_upper);
        let mut at: Vec<f64> = whole.iter().map(|&j| m.lower[j]).collect();
        let mut best = Best::None;
        if whole.iter().any(|&j| m.lower[j] > m.upper[j]) {
            return best;
        }
        loop {
            for (&j, &v) in whole.iter().zip(&at) {
                lp.set_bounds(j, v, v);
            }
            match lp.solve(&clock, usize::MAX) {
                Status::Optimal => {
                    let x: Vec<f64> = lp.values()[..m.cost.len()].to_vec();
                    let value = m.objective(&x);
                    if seen.len() < 20 {
                        seen.push(x.clone());
                    }
                    if !matches!(best, Best::Point(v, _) if v <= value) {
                        best = Best::Point(value, x);
                    }
                }
                Status::Unbounded => return Best::Unbounded,
                Status::Infeasible => {}
                Status::Limit => return Best::Skip,
            }
            let Some(k) = (0..at.len()).find(|&k| at[k] < m.upper[whole[k]]) else { return best };
            at[k] += 1.0;
            for l in 0..k {
                at[l] = m.lower[whole[l]];
            }
        }
    }

    fn violation(m: &Model, x: &[f64]) -> f64 {
        let mut worst = 0.0f64;
        for j in 0..x.len() {
            worst = worst.max(m.lower[j] - x[j]).max(x[j] - m.upper[j]);
            if m.integer[j] {
                worst = worst.max((x[j] - x[j].round()).abs());
            }
        }
        for (i, row) in m.rows.iter().enumerate() {
            let sum: f64 = row.iter().map(|e| e.1 * x[e.0]).sum();
            worst = worst.max(m.row_lower[i] - sum).max(sum - m.row_upper[i]);
        }
        worst
    }

    #[test]
    fn random_models_keep_their_optimum() {
        let (mut feasible, mut infeasible, mut open, mut skipped, mut carried, mut missed) = (0, 0, 0, 0, 0, 0);
        let rounds = std::env::var("PRESOLVE_ROUNDS").ok().and_then(|v| v.parse().ok()).unwrap_or(6000);
        let mut used = std::collections::BTreeMap::new();
        for seed in 0..rounds {
            let m = if seed % 2 == 0 { random(&mut Rng::new(seed)) } else { logical(&mut Rng::new(seed)) };
            let mut points = Vec::new();
            let truth = solve(&m, &mut points);
            // Some runs are cut off, at once or at any place, and have to stay correct.
            let clock = Clock::new([1e5, 1e5, 1e5, 1e5, 0.0, 1e-4, 3e-4, 1e-3][seed as usize / 2 % 8]);
            let reduced = presolve(&m, &clock);
            for (name, count) in reduced.iter().flat_map(|r| r.stats["reductions"].as_object().unwrap()) {
                *used.entry(name.clone()).or_insert(0) += count.as_u64().unwrap();
            }
            match (&truth, reduced) {
                (Best::Skip, _) => skipped += 1,
                (Best::Unbounded, r) => {
                    assert!(r.is_ok(), "seed {seed}: unbounded model called infeasible {:?}\n{m:?}", r.err());
                    open += 1;
                }
                (Best::None, Err(_)) => infeasible += 1,
                (Best::None, Ok(r)) => {
                    let found = solve(&r.model, &mut Vec::new());
                    if matches!(&found, Best::Point(_, y) if violation(&m, &r.restore(y)) < 1e-9) {
                        missed += 1;
                        continue;
                    }
                    assert!(matches!(found, Best::None | Best::Skip), "seed {seed}: {found:?}\n{m:?}\n{:?} {}", r.model, r.stats);
                    infeasible += 1;
                }
                (Best::Point(..), Err(e)) => panic!("seed {seed}: feasible model called infeasible, {e}\n{m:?}"),
                (Best::Point(value, x), Ok(r)) => {
                    let mut points = Vec::new();
                    let found = solve(&r.model, &mut points);
                    if found == Best::Skip {
                        skipped += 1;
                        continue;
                    }
                    let say = || format!("seed {seed}: optimum {value} at {x:?}, reduced {found:?}\n{m:?}\n{:?}\n{}", r.model, r.stats);
                    // The simplex method may miss a region that is a single point up to rounding.
                    let there = r.project(x).is_some_and(|y| violation(&r.model, &y) < 1e-9 && (r.model.objective(&y) - value).abs() < 1e-6 * size(*value));
                    if there && !matches!(&found, Best::Point(v, _) if *v <= value + 1e-6 * size(*value)) {
                        missed += 1;
                        continue;
                    }
                    let Best::Point(other, y) = &found else { panic!("{}", say()) };
                    if *other < value - 1e-6 && violation(&m, &r.restore(y)) < 1e-9 {
                        missed += 1;
                        continue;
                    }
                    assert!((value - other).abs() < 1e-6 * size(*value), "{}", say());
                    points.push(y.clone());
                    for y in &points {
                        let back = r.restore(y);
                        assert!(violation(&m, &back) < 1e-6, "{back:?} {}", say());
                        assert!((m.objective(&back) - r.model.objective(y)).abs() < 1e-6 * size(*value), "{back:?} {}", say());
                    }
                    if let Some(y) = r.project(x) {
                        assert!(violation(&r.model, &y) < 1e-5 && r.model.objective(&y) > value - 1e-5, "{}", say());
                        carried += 1;
                    }
                    feasible += 1;
                }
            }
        }
        println!("{used:?}");
        println!("feasible {feasible}, of these projected {carried}, infeasible {infeasible}, unbounded {open}, skipped {skipped}, missed by the simplex method {missed}");
        assert!(feasible > rounds / 4 && infeasible > rounds / 50 && skipped < rounds / 5 && missed <= rounds / 1000);
    }

    /// Two rows of `atm20-100` from MIPLIB in short: their numbers agree up to the last digit.
    #[test]
    fn the_last_digits_of_the_data_become_no_entries() {
        // The first equation would shorten the second row, but for the last digit of a large number.
        for last in [0.0, 1e-8] {
            let mut m = Model { integer: vec![false; 4], lower: vec![0.0; 4], upper: vec![1.0; 4], cost: vec![1.0; 4], ..Model::default() };
            m.columns = (0..4).map(|j| format!("x{j}")).collect();
            m.rows = vec![vec![(0, 143.43887091), (1, 3.1), (2, 2.7)], vec![(0, 143.43887091 + last), (1, 3.1), (2, 2.7), (3, 1.0)]];
            (m.row_lower, m.row_upper) = (vec![50.0, -INF], vec![50.0, 51.0]);
            let mut w = Work::new(&m, Clock::new(60.0));
            w.sparsify();
            assert_eq!(w.rows[1].len(), if last > 0.0 { 4 } else { 1 }, "{:?}", w.rows);
            assert!(w.rows.iter().flatten().all(|e| e.1.abs() > 1e-3), "{:?}", w.rows);
        }
    }

    /// The search has to cope with a model that presolve has solved.
    #[test]
    fn nothing_left_is_a_model_too() {
        use super::super::{bound::Relaxation, exact::Exact, problem::Problem};
        let text = b"NAME\nROWS\n N c\n G r\nCOLUMNS\n M 'MARKER' 'INTORG'\n x c 1 r 2\n M 'MARKER' 'INTEND'\nRHS\n RHS r 3\nBOUNDS\n UP B x 9\nENDATA\n";
        let m = crate::mps::parse(text).unwrap();
        let clock = Clock::new(10.0);
        let r = presolve(&m, &clock).unwrap();
        assert_eq!((r.model.cost.len(), r.model.rows.len()), (0, 0));
        assert_eq!(r.model.objective(&[]), 2.0);
        assert_eq!(r.restore(&[]), [2.0]);
        assert!(Problem::new(&r.model, &clock).is_ok());
        let mut lp = Relaxation::new(&r.model);
        lp.solve(&clock);
        assert_eq!(lp.status, Status::Optimal);
        assert!(Exact::new(&r.model).repair(&[]).is_some());
        assert_eq!(Exact::new(&m).repair(&r.restore(&[])).unwrap().violation, 0.0);
    }
}
