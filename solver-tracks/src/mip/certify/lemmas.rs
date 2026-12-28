//! Lemmas for inequalities that somebody claims, such as the presolve.
//!
//! A claim is only a proposal. To show `a x >= b`, a program without costs gets the row `a x < b`. If no point is
//! left, the ray of the simplex method holds the prices that prove the claim. Otherwise the tree splits a column on
//! which the point is not whole. A whole point refutes the claim, and claims that need a large tree are dropped.
//! This covers coefficient tightening, probing, merged cliques and rounded sides in one way. Reductions that only keep
//! some optimal point fail here, as they should, because a lemma holds for every feasible point.
use super::super::problem::INF;
use super::super::simplex::{Simplex, Sparse, Status};
use super::*;

/// `row x >= right`, claimed for every feasible point.
#[derive(Clone, Debug)]
pub struct Claim {
    pub row: Vec<(usize, f64)>,
    pub right: f64,
    /// A column whose two parts may both give the claim.
    pub split: Option<usize>,
}

/// Most splits in the proof of a claim.
const SPLITS: usize = 20;
/// Least distance of a point from a claim that is worth a proof, relative to the size of the row.
const DEPTH: f64 = 1e-4;
/// What a lemma may lose of its claim if it is not whole, relative to its largest number. The program has
/// tolerances, so a claim that is exactly true needs some room.
pub const MARGIN: f64 = 1e-5;
/// Most claims in one round.
const ROUND: usize = 400;

enum Tree {
    /// Prices of exact rows for the claim, or a ray for a part without points.
    Leaf(Vec<(usize, f64)>, bool),
    /// The part of the column up to the value comes first.
    Split(usize, i64, Box<[Tree; 2]>),
}

/// A claim with integer coefficients in the integer units of the columns.
struct Whole {
    cost: Vec<(usize, i64)>,
    /// Factor from the claim.
    by: f64,
    wanted: f64,
    pure: bool,
}

impl Whole {
    fn new(e: &Exact, claim: &Claim, more: f64) -> Option<Self> {
        let top = claim.row.iter().fold(0.0f64, |t, &(j, a)| t.max((a / e.fine[j]).abs()));
        if top == 0.0 {
            return None;
        }
        let pure = claim.row.iter().all(|&(j, _)| e.integer[j]);
        let near = |by: f64| claim.row.iter().all(|&(j, a)| {
            let v = a / e.fine[j] * by;
            v.abs() > 0.5 && (v - v.round()).abs() < 1e-9 * v.abs().max(1.0)
        });
        let short = (0..=12).map(|k| 10f64.powi(k)).chain([1.0 / top]).find(|&by| near(by) && top * by < 1e15);
        let by = match (pure, short) {
            (true, Some(by)) => by,
            // The prices of the lemma are whole numbers, so its row has to be large. A power of ten fits the rows of the model.
            _ => 10f64.powi((more / top.max(claim.right.abs())).log10().floor().clamp(0.0, 12.0) as i32),
        };
        let mut cost: Vec<(usize, i64)> = claim.row.iter().map(|&(j, a)| (j, (a / e.fine[j] * by).round() as i64)).filter(|e| e.1 != 0).collect();
        cost.sort_unstable();
        if cost.is_empty() || cost.windows(2).any(|w| w[0].0 == w[1].0) {
            return None;
        }
        let divisor = if pure { cost.iter().fold(0, |g, e| gcd(g, e.1)) } else { 1 };
        cost.iter_mut().for_each(|e| e.1 /= divisor);
        let by = by / divisor as f64;
        let mut wanted = claim.right * by;
        if pure && short.is_some() {
            wanted = (wanted - 1e-5).ceil();
        }
        (wanted.abs() < 1e17).then_some(Self { cost, by, wanted, pure: pure && short.is_some() })
    }
}

pub struct Prover {
    lp: Simplex,
    /// Exact row behind each row of the program, and its units per unit there. Rows of claims are there as they are.
    back: Vec<(usize, f64)>,
    /// Columns of the program.
    columns: Vec<usize>,
    pub tried: usize,
    pub proved: usize,
    pub refuted: usize,
}

impl Prover {
    /// A program with some exact rows and the columns in them and in the claim.
    pub(super) fn small(e: &Exact, rows: &[usize], claim: &Claim) -> Option<Self> {
        let lists: Vec<_> = rows.iter().map(|&i| e.floating(i)).collect();
        let mut columns: Vec<usize> = lists.iter().flat_map(|l| l.0.iter()).chain(&claim.row).map(|e| e.0).collect();
        columns.sort_unstable();
        columns.dedup();
        let local: Vec<Vec<(usize, f64)>> = lists.iter().map(|l| l.0.iter().map(|&(j, a)| (columns.binary_search(&j).unwrap(), a)).collect()).collect();
        let end = |high: bool| -> Vec<f64> { columns.iter().map(|&j| e.end(j, high) / e.fine[j]).collect() };
        let (lo, hi) = (end(false), end(true));
        if lo.iter().zip(&hi).any(|(a, b)| a > b) {
            return None;
        }
        let side = |k: usize| -> Vec<f64> { lists.iter().map(|l| if k == 0 { l.1 } else { l.2 }).collect() };
        let lp = Simplex::new(Sparse::from_lists(local.iter()), &vec![0.0; columns.len()], &lo, &hi, &side(0), &side(1));
        Some(Self { lp, back: rows.iter().map(|&i| (i, e.rows[i].by)).collect(), columns, tried: 0, proved: 0, refuted: 0 })
    }

    /// Proves what it can and returns the new rows, one place per claim. The rows help the claims after them.
    pub(super) fn prove(&mut self, e: &mut Exact, claims: &[&Claim], work: &mut Work, clock: &Clock) -> Vec<Option<usize>> {
        if self.lp.solve(clock, 100_000) != Status::Optimal {
            return vec![None; claims.len()];
        }
        let whole: Vec<Option<Whole>> = claims.iter().map(|c| Whole::new(e, c, 1e17)).collect();
        let first = self.lp.rows();
        let rows: Vec<_> = whole.iter().map(|w| (w.as_ref().map_or(Vec::new(), |w| w.cost.iter().map(|&(j, a)| (self.columns.binary_search(&j).unwrap(), a as f64 / w.by * e.fine[j])).collect()), -INF, INF)).collect();
        self.lp.append(&rows);
        let start = self.lp.basis();
        let mut out = vec![None; claims.len()];
        for (k, w) in whole.iter().enumerate() {
            let Some(w) = w else { continue };
            if clock.over() {
                break;
            }
            self.tried += 1;
            // Whole claims only have to pass the whole number before.
            let below = if w.pure { w.wanted - 0.99 } else { w.wanted - MARGIN * w.wanted.abs().max(w.cost.iter().fold(0.0, |t, e| t.max(e.1.abs() as f64))) };
            let place = self.columns.len() + first + k;
            self.lp.set_bounds(place, -INF, below / w.by);
            let mut splits = 0;
            let tree = self.search(e, w, first + k, &mut splits, clock);
            self.lp.set_bounds(place, -INF, INF);
            self.lp.set_basis(&start);
            if let Some(row) = tree.and_then(|t| self.write(e, w, &t, work)) {
                let side = e.sides[row][0].unwrap() as f64 / w.by;
                self.lp.set_bounds(place, side, INF);
                out[k] = Some(row);
                self.proved += 1;
            }
        }
        self.lp.set_basis(&start);
        let keep: Vec<bool> = (0..self.lp.rows()).map(|i| i < first || out[i - first].is_some()).collect();
        self.lp.retain_rows(&keep);
        self.back.extend(out.iter().zip(&whole).filter_map(|(i, w)| Some(((*i)?, w.as_ref()?.by))));
        out
    }

    fn search(&mut self, e: &mut Exact, w: &Whole, own: usize, splits: &mut usize, clock: &Clock) -> Option<Tree> {
        match self.lp.solve(clock, 2000) {
            Status::Infeasible if !self.lp.ray.is_empty() => {
                let ray = &self.lp.ray;
                let top = ray.iter().fold(0.0f64, |t, v| t.max(v.abs()));
                let mine = ray[own];
                let bare = mine.abs() < 1e-9 * top;
                let by = if bare { 1.0 / top } else { -w.by / mine };
                let prices = self.back.iter().zip(ray).filter(|(_, v)| v.abs() > 1e-13 * top).map(|(&(i, unit), v)| (i, v * by / unit)).collect();
                Some(Tree::Leaf(prices, bare))
            }
            Status::Optimal => {
                let mut best: Option<(f64, usize)> = None;
                let mut look = |own: usize, more: f64| {
                    let (j, v) = (self.columns[own], self.lp.value(own));
                    let off = (v - v.round()).abs();
                    // A column with a single value left cannot be split, even if tolerances move it a little.
                    let open = matches!(e.bounds[j], [Some(lo), Some(hi)] if lo < hi);
                    if e.integer[j] && off > 1e-6 && open && best.is_none_or(|b| off + more > b.0) {
                        best = Some((off + more, own));
                    }
                };
                w.cost.iter().for_each(|c| look(self.columns.binary_search(&c.0).unwrap(), 1.0));
                (0..self.columns.len()).for_each(|j| look(j, 0.0));
                let Some((_, local)) = best else {
                    self.refuted += 1;
                    return None;
                };
                *splits += 1;
                if *splits > SPLITS {
                    return None;
                }
                let j = self.columns[local];
                let own_box = e.bounds[j];
                let [Some(lo), Some(hi)] = own_box else { return None };
                let k = (self.lp.value(local).floor() as i64).clamp(lo, hi - 1);
                let (low, high) = (e.end(j, false) / e.fine[j], e.end(j, true) / e.fine[j]);
                let mut parts = Vec::new();
                for part in [[lo, k], [k + 1, hi]] {
                    e.bounds[j] = part.map(Some);
                    let (a, b) = (low.max(part[0] as f64), high.min(part[1] as f64));
                    self.lp.set_bounds(local, a.min(b), b);
                    let tree = self.search(e, w, own, splits, clock);
                    parts.extend(tree);
                    if parts.is_empty() {
                        break;
                    }
                }
                e.bounds[j] = own_box;
                self.lp.set_bounds(local, low, high);
                let parts: [Tree; 2] = parts.try_into().ok()?;
                Some(Tree::Split(j, k, Box::new(parts)))
            }
            _ => None,
        }
    }

    /// The lemma in exact numbers. `None` if rounding loses too much.
    fn write(&self, e: &mut Exact, w: &Whole, tree: &Tree, work: &mut Work) -> Option<usize> {
        for scale in if w.pure { &[1i64 << 24, 1 << 40, 1 << 56][..] } else { &[1] } {
            let (mut proof, mut uses) = (Vec::new(), Vec::new());
            let mut target: Option<i128> = None;
            let goal = w.wanted * *scale as f64;
            if !leaf(e, w, tree, *scale, goal, &mut Vec::new(), &mut proof, &mut uses, &mut target, work) {
                continue;
            }
            let Some(target) = target.filter(|t| t.abs() < LARGE).map(|t| t as i64) else { continue };
            let side = target.div_euclid(*scale) + i64::from(target.rem_euclid(*scale) > 0);
            let lost = w.wanted - side as f64;
            let top = w.cost.iter().fold(0.0f64, |t, e| t.max(e.1.abs() as f64));
            if if w.pure { lost > 0.0 } else { lost > MARGIN * top.max(w.wanted.abs()) } {
                continue;
            }
            let row = e.form(w.cost.clone(), w.by);
            e.sides[row][0] = Some(e.sides[row][0].map_or(side, |s| s.max(side)));
            e.lemmas.push(Lemma { form: row - e.own, scale: *scale, target, proof, uses });
            if let [(j, by)] = w.cost[..] {
                let high = by < 0;
                let (old, new) = (e.end(j, high), side as f64 / by as f64);
                if if high { new < old } else { new > old } {
                    e.facts[j][usize::from(high)] = Some(Fact { row, by });
                }
            }
            return Some(row);
        }
        None
    }
}

/// Writes a tree. `gone` has the columns that splits settled.
#[allow(clippy::too_many_arguments)]
fn leaf(e: &mut Exact, w: &Whole, tree: &Tree, scale: i64, goal: f64, gone: &mut Vec<usize>, proof: &mut Vec<u8>, uses: &mut Vec<usize>, target: &mut Option<i128>, work: &mut Work) -> bool {
    match tree {
        Tree::Leaf(list, bare) => {
            let sided = |e: &Exact, i: usize, y: i128| y != 0 && e.sides[i][usize::from(y < 0)].is_some();
            let round = |e: &Exact, by: f64| -> Vec<(usize, i128)> {
                list.iter().map(|&(i, y)| (i, (y * by).round() as i128)).filter(|&(i, y)| sided(e, i, y)).collect()
            };
            let mut out = None;
            if *bare {
                // Any multiple of the ray is a proof, so take one that lifts the least value of the row far enough.
                let base = e.value(&w.cost, scale, &mut Vec::new(), &e.sides, work);
                for sign in [1.0, -1.0] {
                    let top = list.iter().fold(1e-300f64, |t, l| t.max(l.1.abs()));
                    let ray = round(e, sign * 1048576.0 / top);
                    let gain = e.value(&[], 1, &mut ray.clone(), &e.sides, work).filter(|&g| g > 0);
                    if let (Some(base), Some(gain)) = (base, gain) {
                        let times = ((goal as i128 - base).max(0) / gain + 1).min(LARGE);
                        out = Some(ray.into_iter().map(|(i, y)| (i, y * times)).collect());
                        break;
                    }
                }
            } else {
                out = Some(round(e, scale as f64));
            }
            let Some(mut prices) = out else { return false };
            let Some(value) = e.value(&w.cost, scale, &mut prices, &e.sides, work) else { return false };
            *target = Some(target.map_or(value, |t| t.min(value)));
            step(proof, &mut prices, uses)
        }
        Tree::Split(j, k, parts) => {
            let own = e.bounds[*j];
            let [Some(lo), Some(hi)] = own else { return false };
            let place = j - gone.iter().filter(|g| *g < j).count();
            natural(proof, 3 + 2 * place as u64);
            if hi - lo > 1 {
                natural(proof, (k - lo) as u64);
            }
            let mut fine = true;
            for (part, tree) in [[lo, *k], [k + 1, hi]].into_iter().zip(parts.iter()) {
                e.bounds[*j] = part.map(Some);
                let settled = part[0] == part[1];
                if settled {
                    gone.push(*j);
                }
                fine = fine && leaf(e, w, tree, scale, goal, gone, proof, uses, target, work);
                if settled {
                    gone.pop();
                }
            }
            e.bounds[*j] = own;
            fine
        }
    }
}

/// Claims that the point violates most.
pub fn violated(claims: &[Claim], open: &dyn Fn(usize) -> bool, x: &[f64]) -> Vec<usize> {
    let mut list: Vec<(f64, usize)> = claims.iter().enumerate().filter(|(k, _)| open(*k)).filter_map(|(k, c)| {
        let (mut sum, mut norm) = (0.0, 0.0);
        for &(j, a) in &c.row {
            (sum, norm) = (sum + a * x[j], norm + a * a);
        }
        let depth = (c.right - sum) / norm.sqrt().max(1e-300);
        (depth > DEPTH).then_some((depth, k))
    }).collect();
    list.sort_by(|a, b| b.0.total_cmp(&a.0).then(a.1.cmp(&b.1)));
    list.truncate(ROUND);
    // Bounds of columns first, since the proofs of longer rows rest on them.
    list.sort_by_key(|l| claims[l.1].row.len().min(3));
    list.into_iter().map(|l| l.1).collect()
}
