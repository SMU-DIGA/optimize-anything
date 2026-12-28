//! Symmetric travelling salesperson.
//!
//! Prices of cuts: a cut names one set (`x(delta(A)) >= 2`) or a handle and `t` teeth (a comb,
//! `x(delta(H)) + sum x(delta(T)) >= 3t + 1`). Teeth are disjoint, `t` is odd, and each meets the
//! handle and its complement. A branch `[k, i, j]` says that a tour crosses the border of set `k`
//! twice (node `i`) or at least four times (node `j`). Within a leaf the scaled length is at least
//! the right-hand sides times their prices plus all negative reduced costs, as a tour uses an edge
//! at most once. Fixed edges always count.
//!
//! 1-tree: with w(i,j) = S*d(i,j) + pi_i + pi_j, a minimum 1-tree weighs at most
//! S*length + 2*sum(pi) for every tour.
use crate::input::{euclid, File};
use crate::{ceiling, integer, list, scale, Checked};
use serde_json::Value;
use std::collections::HashSet;

const LIMIT: usize = 2500;
/// Prices here are added up in 128 bits.
const LARGEST: i64 = 1 << 55;

pub struct Problem {
    n: usize,
    distance: Distance,
    fixed: Vec<(usize, usize)>,
}

enum Distance {
    Matrix(Vec<i64>),
    Points(fn(&[f64], &[f64]) -> i64, Vec<Vec<f64>>),
}

fn above(a: &[f64], b: &[f64]) -> i64 {
    ((a[0] - b[0]).powi(2) + (a[1] - b[1]).powi(2)).sqrt().ceil() as i64
}

fn att(a: &[f64], b: &[f64]) -> i64 {
    let r = (((a[0] - b[0]).powi(2) + (a[1] - b[1]).powi(2)) / 10.0).sqrt();
    let t = (r + 0.5) as i64;
    t + i64::from((t as f64) < r)
}

/// The points hold radians.
fn geo(a: &[f64], b: &[f64]) -> i64 {
    let (q1, q2, q3) = ((a[1] - b[1]).cos(), (a[0] - b[0]).cos(), (a[0] + b[0]).cos());
    (6378.388 * (0.5 * ((1.0 + q1) * q2 - (1.0 - q1) * q3)).acos() + 1.0) as i64
}

fn long(v: &Value) -> Result<i64, String> {
    match integer(v)? {
        y if y.unsigned_abs() <= LARGEST as u64 => Ok(y),
        _ => Err("A price is too large to check".into()),
    }
}

impl Problem {
    pub fn read(raw: &[u8]) -> Result<Self, String> {
        let file = File::read(raw)?;
        if !file.value("TYPE")?.starts_with("TSP") {
            return Err("Not a symmetric TSP input".into());
        }
        let n = usize::try_from(file.number("DIMENSION")?).ok().filter(|n| (1..=200_000).contains(n)).ok_or("Invalid DIMENSION")?;
        let mut fixed = HashSet::new();
        if let Some(ends) = file.sections.get("FIXED_EDGES_SECTION") {
            let ends: Vec<&str> = ends.iter().copied().take_while(|&e| e != "-1").collect();
            for pair in ends.chunks(2) {
                let ends: Vec<usize> = pair.iter().filter_map(|e| e.parse().ok()).filter(|e| (1..=n).contains(e)).collect();
                let [a, b] = ends[..] else { return Err("Invalid fixed edges".into()) };
                fixed.insert((a.min(b) - 1, a.max(b) - 1));
            }
        }
        let kind = file.value("EDGE_WEIGHT_TYPE")?;
        let distance = if kind == "EXPLICIT" {
            let w = file.section("EDGE_WEIGHT_SECTION")?.iter().map(|t| t.parse::<i64>().map_err(|_| "Invalid distance".to_string())).collect::<Result<Vec<_>, _>>()?;
            Distance::Matrix(explicit(n, file.value("EDGE_WEIGHT_FORMAT")?, &w)?)
        } else {
            let mut points = file.rows("NODE_COORD_SECTION", n, 2)?;
            let of: fn(&[f64], &[f64]) -> i64 = match kind {
                "EUC_2D" => euclid,
                "CEIL_2D" => above,
                "ATT" => att,
                "GEO" => {
                    points.iter_mut().flatten().for_each(|v| *v = 3.141592 * (v.trunc() + 5.0 * (*v - v.trunc()) / 3.0) / 180.0);
                    geo
                }
                _ => return Err(format!("Unsupported edge weight type {kind}")),
            };
            Distance::Points(of, points)
        };
        let mut fixed: Vec<(usize, usize)> = fixed.into_iter().collect();
        fixed.sort_unstable();
        Self { n, distance, fixed }.valid()
    }

    pub fn matrix(distance: &[Vec<i64>]) -> Result<Self, String> {
        let n = distance.len();
        if n == 0 || distance.iter().any(|r| r.len() != n) {
            return Err("Expected a square matrix".into());
        }
        let m = explicit(n, "FULL_MATRIX", &distance.concat())?;
        Self { n, distance: Distance::Matrix(m), fixed: Vec::new() }.valid()
    }

    fn valid(self) -> Result<Self, String> {
        match &self.distance {
            Distance::Matrix(m) if m.iter().any(|d| !(0..=1_000_000_000).contains(d)) => Err("A distance is out of range".into()),
            _ => Ok(self),
        }
    }

    fn d(&self, a: usize, b: usize) -> i64 {
        match &self.distance {
            Distance::Matrix(m) => m[a * self.n + b],
            Distance::Points(_, _) if a == b => 0,
            Distance::Points(of, points) => of(&points[a], &points[b]),
        }
    }

    pub fn check(&self, solution: &Value, evidence: &Value) -> Result<Checked, String> {
        let n = self.n;
        let objective = if solution.is_null() { None } else {
            let tour = list(solution)?.iter().map(|v| integer(v).and_then(|c| usize::try_from(c - 1).map_err(|_| "Unknown city".to_string()))).collect::<Result<Vec<_>, _>>()?;
            let mut seen = vec![false; n];
            if tour.len() != n || tour.iter().any(|&c| c >= n || std::mem::replace(&mut seen[c], true)) {
                return Err("The tour does not visit every city once".into());
            }
            let edges: Vec<(usize, usize)> = (0..n).map(|i| (tour[i], tour[(i + 1) % n])).collect();
            let used: HashSet<(usize, usize)> = edges.iter().map(|&(a, b)| (a.min(b), a.max(b))).collect();
            if self.fixed.iter().any(|e| !used.contains(e)) {
                return Err("The tour misses a fixed edge".into());
            }
            Some(if n > 1 { edges.iter().map(|&(a, b)| self.d(a, b)).sum() } else { 0 })
        };
        let (bound, bound_kind) = if evidence.is_null() || !(3..=LIMIT).contains(&n) {
            (None, None)
        } else if evidence.get("nodes").is_some() {
            (Some(self.cut_bound(evidence)?), Some("cutting-planes"))
        } else {
            (Some(self.one_tree_bound(evidence)?), Some("held-karp-1-tree"))
        };
        if let (Some(o), Some(b)) = (objective, bound) {
            if b > o {
                return Err("The bound exceeds the length of the tour".into());
            }
        }
        Ok(Checked { objective, bound, bound_kind })
    }

    fn one_tree_bound(&self, evidence: &Value) -> Result<i64, String> {
        let (n, scale) = (self.n, scale(evidence)?);
        let special = usize::try_from(integer(&evidence["special"])? - 1).ok().filter(|&v| v < n).ok_or("Unknown special city")?;
        let pi = list(&evidence["pi"])?.iter().map(long).collect::<Result<Vec<_>, _>>()?;
        if pi.len() != n {
            return Err("Wrong number of prices".into());
        }
        // Fixed edges get a discount that every feasible tour collects in full.
        let largest = pi.iter().map(|x| i128::from(x.abs())).max().unwrap_or(0);
        let discount = 4 * (largest + i128::from(scale) * (1 + self.fixed.iter().map(|&(a, b)| i128::from(self.d(a, b))).sum::<i128>()));
        let fixed: HashSet<(usize, usize)> = self.fixed.iter().copied().collect();
        let weight = |a: usize, b: usize| {
            let w = i128::from(scale) * i128::from(self.d(a, b)) + i128::from(pi[a]) + i128::from(pi[b]);
            if !fixed.is_empty() && fixed.contains(&(a.min(b), a.max(b))) { w - discount } else { w }
        };
        let others: Vec<usize> = (0..n).filter(|&c| c != special).collect();
        let mut ends: Vec<i128> = others.iter().map(|&c| weight(special, c)).collect();
        ends.sort_unstable();
        let mut total = ends[0] + ends[1] - 2 * pi.iter().map(|&x| i128::from(x)).sum::<i128>() + discount * fixed.len() as i128;
        let mut rest = others;
        let mut last = rest.pop().expect("at least three cities");
        let mut key = vec![i128::MAX; rest.len()];
        while !rest.is_empty() {
            let mut at = 0;
            for i in 0..rest.len() {
                key[i] = key[i].min(weight(last, rest[i]));
                if key[i] < key[at] {
                    at = i;
                }
            }
            total += key.swap_remove(at);
            last = rest.swap_remove(at);
        }
        ceiling(total, scale)
    }

    fn cut_bound(&self, evidence: &Value) -> Result<i64, String> {
        let (n, scale, nodes) = (self.n, scale(evidence)?, list(&evidence["nodes"])?);
        let mut sets: Vec<Vec<bool>> = Vec::new();
        for s in list(&evidence["sets"])? {
            let mut inside = vec![false; n];
            for v in list(s)? {
                let c = usize::try_from(integer(v)? - 1).ok().filter(|&c| c < n).ok_or("Unknown city in a set")?;
                if std::mem::replace(&mut inside[c], true) {
                    return Err("A set has a city twice".into());
                }
            }
            if !inside.contains(&true) || !inside.contains(&false) {
                return Err("A set must be neither empty nor full".into());
            }
            sets.push(inside);
        }
        let number = |v: &Value, most: usize| usize::try_from(integer(v)?).ok().filter(|&k| k < most).ok_or_else(|| "Unknown number in the evidence".to_string());
        let mut cuts: Vec<(Vec<usize>, i64)> = Vec::new();
        for cut in list(&evidence["cuts"])? {
            let parts = list(cut)?.iter().map(|k| number(k, sets.len())).collect::<Result<Vec<_>, _>>()?;
            let right = match &parts[..] {
                [] => return Err("An empty cut".into()),
                [_] => 2,
                [handle, teeth @ ..] => {
                    let mut covered = vec![false; n];
                    for &t in teeth {
                        let (mut inner, mut outer) = (false, false);
                        for c in (0..n).filter(|&c| sets[t][c]) {
                            if std::mem::replace(&mut covered[c], true) {
                                return Err("The teeth of a comb must be disjoint".into());
                            }
                            if sets[*handle][c] { inner = true } else { outer = true }
                        }
                        if !inner || !outer {
                            return Err("A tooth must meet the handle and its complement".into());
                        }
                    }
                    if teeth.len() % 2 == 0 {
                        return Err("A comb needs an odd number of teeth".into());
                    }
                    3 * teeth.len() as i64 + 1
                }
            };
            cuts.push((parts, right));
        }
        let mut fixed = vec![Vec::new(); n];
        self.fixed.iter().for_each(|&(a, b)| fixed[a].push(b));
        let (mut stack, mut seen, mut low) = (vec![(0usize, Vec::<(usize, bool)>::new())], HashSet::new(), None);
        while let Some((at, path)) = stack.pop() {
            let node = nodes.get(at).ok_or("Unknown node")?;
            if !seen.insert(at) {
                return Err("A node has two parents".into());
            }
            if let Some(branch) = node.as_array() {
                let [k, two, four] = &branch[..] else { return Err("Malformed branch".into()) };
                let k = number(k, sets.len())?;
                for (child, more) in [(two, false), (four, true)] {
                    let child = number(child, nodes.len())?;
                    if child <= at {
                        return Err("A branch must come before its parts".into());
                    }
                    let mut path = path.clone();
                    path.push((k, more));
                    stack.push((child, path));
                }
                continue;
            }
            let pi = list(&node["pi"])?.iter().map(long).collect::<Result<Vec<_>, _>>()?;
            let own = list(&node["branch"])?;
            if pi.len() != n || own.len() != path.len() {
                return Err("Wrong number of prices".into());
            }
            let mut total: i128 = pi.iter().map(|&x| 2 * i128::from(x)).sum();
            let mut price = vec![0i128; sets.len()];
            for (&(set, more), y) in path.iter().zip(own) {
                let y = long(y)?;
                if more && y < 0 {
                    return Err("Negative price".into());
                }
                total += i128::from(y) * if more { 4 } else { 2 };
                price[set] += i128::from(y);
            }
            for row in list(&node["cuts"])? {
                let (k, y) = (number(&row[0], cuts.len())?, long(&row[1])?);
                if y < 0 {
                    return Err("Negative price".into());
                }
                total += i128::from(y) * i128::from(cuts[k].1);
                cuts[k].0.iter().for_each(|&s| price[s] += i128::from(y));
            }
            total += self.reduced(scale, &pi, &sets, &price, &fixed)?;
            let value = ceiling(total, scale)?;
            low = Some(low.map_or(value, |l: i64| l.min(value)));
        }
        low.ok_or_else(|| "The tree has no leaf".to_string())
    }

    /// Sum of min(0, S*d - pi_i - pi_j - prices of the sets the edge leaves), in full for fixed edges.
    fn reduced(&self, scale: i64, pi: &[i64], sets: &[Vec<bool>], price: &[i128], fixed: &[Vec<usize>]) -> Result<i128, String> {
        let n = self.n;
        let priced: Vec<(&Vec<bool>, i128)> = sets.iter().zip(price).filter(|(_, y)| **y != 0).map(|(s, y)| (s, *y)).collect();
        // By city the priced sets that hold it, and the most that their positive prices can take off an edge.
        let words = priced.len().div_ceil(64);
        let mut masks = vec![0u64; n * words];
        let mut up: Vec<i128> = pi.iter().map(|&x| i128::from(x)).collect();
        for (k, (inside, y)) in priced.iter().enumerate() {
            for c in (0..n).filter(|&c| inside[c]) {
                masks[c * words + k / 64] |= 1 << (k % 64);
                up[c] += (*y).max(0);
            }
        }
        let mut total = 0i128;
        for i in 0..n {
            for j in i + 1..n {
                let must = fixed[i].contains(&j);
                let length = i128::from(scale) * i128::from(self.d(i, j));
                if !must && length >= up[i] + up[j] {
                    continue;
                }
                let mut cost = length - i128::from(pi[i]) - i128::from(pi[j]);
                for w in 0..words {
                    let mut rest = masks[i * words + w] ^ masks[j * words + w];
                    while rest != 0 {
                        cost -= priced[64 * w + rest.trailing_zeros() as usize].1;
                        rest &= rest - 1;
                    }
                }
                if must || cost < 0 {
                    total += cost;
                }
            }
        }
        Ok(total)
    }
}

fn explicit(n: usize, form: &str, w: &[i64]) -> Result<Vec<i64>, String> {
    let cells: Vec<(usize, usize)> = match form {
        "FULL_MATRIX" => (0..n).flat_map(|i| (0..n).map(move |j| (i, j))).collect(),
        "UPPER_ROW" | "LOWER_COL" => (0..n).flat_map(|i| (i + 1..n).map(move |j| (i, j))).collect(),
        "UPPER_DIAG_ROW" | "LOWER_DIAG_COL" => (0..n).flat_map(|i| (i..n).map(move |j| (i, j))).collect(),
        "LOWER_ROW" | "UPPER_COL" => (0..n).flat_map(|i| (0..i).map(move |j| (i, j))).collect(),
        "LOWER_DIAG_ROW" | "UPPER_DIAG_COL" => (0..n).flat_map(|i| (0..=i).map(move |j| (i, j))).collect(),
        _ => return Err(format!("Unsupported edge weight format {form}")),
    };
    if cells.len() != w.len() {
        return Err("Wrong number of edge weights".into());
    }
    let mut m = vec![0; n * n];
    for (&(i, j), &v) in cells.iter().zip(w) {
        m[i * n + j] = v;
        if form != "FULL_MATRIX" {
            m[j * n + i] = v;
        }
    }
    if (0..n).any(|i| (0..i).any(|j| m[i * n + j] != m[j * n + i])) {
        return Err("The matrix is not symmetric".into());
    }
    Ok(m)
}
