//! Recovery after checked LP arithmetic overflow. A numeric tableau selects
//! indices only. Inexact arithmetic never decides feasibility, optimality or
//! infeasibility. Failure at any stage preserves the original stopping reason.
use super::cancellation_requested;
use crate::{
    dot, sparse_model, CanonicalModel, Certificate, Model, Rational as Q, SolveResult, SparseRow,
};
use std::collections::BTreeMap;
use std::sync::atomic::AtomicBool;

type Lp = CanonicalModel<SparseRow>;
const EPS: f64 = 1e-9; // Only for suggesting a basis.
const MAX_CELLS: usize = 1_500_000;
const MAX_UPDATES: usize = 200_000_000;
const MAX_EXACT_UPDATES: usize = 850_000;

fn numeric(x: Q) -> f64 {
    x.numerator() as f64 / x.denominator() as f64
}

// v9. Write x = lower + z. Fixed columns vanish. Keep the original row
// indices, including the upper bounds, so prices map back without rounding.
struct Shift {
    lower: Vec<Q>,
    columns: Vec<usize>,
    rows: Vec<usize>,
    rhs: Vec<Q>,
    explicit: usize,
}

impl Shift {
    fn new(lp: &Lp) -> Option<Self> {
        let n = lp.objective.len();
        let explicit = lp.b.len() - 2 * n;
        let mut rows = (0..explicit).collect::<Vec<_>>();
        let mut columns = Vec::new();
        let mut lower = Vec::new();
        for j in 0..n {
            let upper = explicit + 2 * j;
            let lo = lp.b[upper + 1].checked_neg().ok()?;
            lower.push(lo);
            if lo != lp.b[upper] {
                columns.push(j);
                rows.push(upper);
            }
        }
        if (rows.len() + 2) * (columns.len() + rows.len() + 1) > MAX_CELLS {
            return None;
        }
        let rhs = rows
            .iter()
            .map(|&i| {
                lp.a[i]
                    .iter()
                    .try_fold(lp.b[i], |b, &(j, a)| {
                        b.checked_sub(a.checked_mul(lower[j])?)
                    })
                    .ok()
            })
            .collect::<Option<_>>()?;
        Some(Self {
            lower,
            columns,
            rows,
            rhs,
            explicit,
        })
    }
}

// v6. One signed slack per row. Artificial columns can leave but never
// enter, so only their indices need storage. The last two rows track the
// Phase I and Phase II reduced costs under the same row operations.
struct Tableau {
    rows: Vec<Vec<f64>>,
    basic: Vec<usize>,
    width: usize,
    work: usize,
}

impl Tableau {
    fn new(lp: &Lp, shift: &Shift) -> Self {
        let n = shift.columns.len();
        let m = shift.rows.len();
        let width = n + m;
        let mut reduced = vec![0.; width + 1];
        let mut objective = vec![0.; width + 1];
        let mut columns = vec![None; lp.objective.len()];
        for (col, &j) in shift.columns.iter().enumerate() {
            columns[j] = Some(col);
            objective[col] = -numeric(lp.objective[j]);
        }
        let mut rows = Vec::with_capacity(m + 2);
        let mut basic = Vec::with_capacity(m);
        for (i, &r) in shift.rows.iter().enumerate() {
            let sign = if shift.rhs[i].is_negative() { -1. } else { 1. };
            let mut row = vec![0.; width + 1];
            for &(j, v) in &lp.a[r] {
                if let Some(col) = columns[j] {
                    row[col] = sign * numeric(v);
                }
            }
            row[n + i] = sign;
            row[width] = numeric(shift.rhs[i]).abs();
            if sign < 0. {
                for (cost, &a) in reduced.iter_mut().zip(&row) {
                    *cost -= a;
                }
                basic.push(width + i);
            } else {
                basic.push(n + i);
            }
            rows.push(row);
        }
        rows.push(reduced);
        rows.push(objective);
        Self {
            rows,
            basic,
            width,
            work: MAX_UPDATES,
        }
    }

    fn pivot(&mut self, i: usize, j: usize, cancel: Option<&AtomicBool>) -> Option<()> {
        let mut normalized = std::mem::take(&mut self.rows[i]);
        let pivot = normalized[j];
        for v in &mut normalized {
            *v /= pivot;
        }
        if !normalized.iter().all(|v| v.is_finite()) {
            return None;
        }
        for (k, row) in self.rows.iter_mut().enumerate() {
            if k == i || row[j] == 0. {
                continue;
            }
            if cancellation_requested(cancel) {
                return None;
            }
            self.work = self.work.checked_sub(row.len())?;
            let a = row[j];
            for (v, &x) in row.iter_mut().zip(&normalized) {
                *v -= a * x;
            }
            row[j] = 0.;
        }
        self.rows[i] = normalized;
        self.basic[i] = j;
        Some(())
    }

    fn search(
        &mut self,
        used: &mut usize,
        budget: usize,
        cancel: Option<&AtomicBool>,
    ) -> Option<()> {
        let m = self.basic.len();
        for phase in [m, m + 1] {
            let mut stalled = 0;
            loop {
                if cancellation_requested(cancel) {
                    return None;
                }
                self.work = self.work.checked_sub(self.width + m)?;
                let costs = &self.rows[phase][..self.width];
                // Switch to Bland's rule on long runs of degenerate pivots.
                let bland = stalled >= 64;
                let mut eligible = (0..self.width).filter(|&j| costs[j] < -EPS);
                let entering = if bland {
                    eligible.next()
                } else {
                    eligible.min_by(|&a, &b| costs[a].total_cmp(&costs[b]))
                };
                let Some(j) = entering else { break };
                if *used >= budget {
                    return None;
                }
                let ratios = (0..m)
                    .filter(|&i| self.rows[i][j] > EPS)
                    .map(|i| (i, self.rows[i][self.width].max(0.) / self.rows[i][j]));
                let step = ratios.clone().map(|(_, r)| r).min_by(f64::total_cmp)?;
                let (i, _) =
                    ratios
                        .filter(|&(_, r)| r <= step + EPS)
                        .min_by(|&(a, _), &(b, _)| {
                            if bland {
                                self.basic[a].cmp(&self.basic[b])
                            } else {
                                self.rows[b][j].total_cmp(&self.rows[a][j])
                            }
                        })?;
                self.pivot(i, j, cancel)?;
                *used += 1;
                stalled = if step > EPS && !bland { 0 } else { stalled + 1 };
            }
            if phase == m {
                for i in 0..m {
                    if self.basic[i] < self.width {
                        continue;
                    }
                    if *used >= budget || self.rows[i][self.width].abs() > EPS * 100. {
                        return None;
                    }
                    self.rows[i][self.width] = 0.;
                    let row = &self.rows[i];
                    let j = (0..self.width)
                        .filter(|&j| row[j].abs() > EPS)
                        .max_by(|&a, &b| row[a].abs().total_cmp(&row[b].abs()))?;
                    self.pivot(i, j, cancel)?;
                    *used += 1;
                }
            }
        }
        self.rows
            .iter()
            .flatten()
            .all(|v| v.is_finite())
            .then_some(())
    }
}

// v15. Small-denominator convergents are cheap proposals. Do not silently
// snap a computed value to an endpoint or accept a tolerance as a proof.
fn fit(mut value: f64, limit: i128) -> Option<Q> {
    if !value.is_finite() {
        return None;
    }
    let sign = if value < 0. { -1 } else { 1 };
    value = value.abs();
    let (mut a, mut b) = (0i128, 1i128);
    let (mut c, mut d) = (1i128, 0i128);
    loop {
        let whole = value.floor() as i128;
        let Some(q) = whole
            .checked_mul(d)
            .and_then(|v| b.checked_add(v))
            .filter(|&q| q <= limit)
        else {
            break;
        };
        let p = a.checked_add(whole.checked_mul(c)?)?;
        (a, b, c, d) = (c, d, p, q);
        if value.fract() == 0. {
            break;
        }
        value = value.fract().recip();
    }
    Q::new(sign * c, d).ok()
}

struct Pair {
    point: Vec<Q>,
    prices: Vec<Q>,
}

fn fitted(tab: &Tableau, shift: &Shift, limit: i128) -> Option<Pair> {
    let mut point = shift.lower.clone();
    for (i, &col) in tab.basic.iter().enumerate() {
        if let Some(&j) = shift.columns.get(col) {
            point[j] = point[j]
                .checked_add(fit(tab.rows[i][tab.width], limit)?)
                .ok()?;
        }
    }
    let reduced = &tab.rows[tab.basic.len() + 1];
    let start = shift.columns.len();
    let prices = reduced[start..start + shift.explicit]
        .iter()
        .map(|&v| fit(v, limit))
        .collect::<Option<_>>()?;
    Some(Pair { point, prices })
}

// v16. Eliminate nonbasic columns and basic slacks first. Factor the
// remaining square rational subsystem once for both the point and prices.
struct Pivot {
    row: usize,
    column: usize,
    divisor: Q,
    coefficients: BTreeMap<usize, Q>,
    factors: SparseRow,
}

fn reconstruct(lp: &Lp, tab: &Tableau, shift: &Shift, cancel: Option<&AtomicBool>) -> Option<Pair> {
    let n = shift.columns.len();
    let mut basic = vec![false; tab.width];
    for &j in &tab.basic {
        if basic[j] {
            return None;
        }
        basic[j] = true;
    }
    let mut free = vec![false; lp.objective.len()];
    for (col, &j) in shift.columns.iter().enumerate() {
        free[j] = basic[col];
    }
    let mut matrix = BTreeMap::new();
    let mut rhs = shift.rhs.clone();
    let mut costs = lp.objective.clone();
    let mut degrees = vec![0usize; costs.len()];
    for (i, &r) in shift.rows.iter().enumerate() {
        if !basic[n + i] {
            let mut row = BTreeMap::new();
            for &(j, a) in &lp.a[r] {
                if free[j] {
                    row.insert(j, a);
                    degrees[j] += 1;
                }
            }
            matrix.insert(i, row);
        }
    }

    let mut remaining = MAX_EXACT_UPDATES;
    let mut pivots = Vec::new();
    while let Some((&i, _)) = matrix.iter().min_by_key(|(_, r)| r.len()) {
        if cancellation_requested(cancel) {
            return None;
        }
        let mut row = matrix.remove(&i)?;
        let j = *row.keys().min_by_key(|&&j| degrees[j])?;
        remaining = remaining.checked_sub(degrees[j] * row.len())?;
        let divisor = row.remove(&j)?;
        rhs[i] = rhs[i].checked_div(divisor).ok()?;
        for (&k, v) in &mut row {
            degrees[k] -= 1;
            *v = v.checked_div(divisor).ok()?;
            costs[k] = costs[k].checked_sub(costs[j].checked_mul(*v).ok()?).ok()?;
        }
        let mut factors = Vec::new();
        for (&r, other) in &mut matrix {
            let Some(a) = other.remove(&j) else { continue };
            if cancellation_requested(cancel) {
                return None;
            }
            factors.push((r, a));
            rhs[r] = rhs[r].checked_sub(a.checked_mul(rhs[i]).ok()?).ok()?;
            for (&k, &v) in &row {
                let before = other.get(&k).copied().unwrap_or(Q::ZERO);
                let after = before.checked_sub(a.checked_mul(v).ok()?).ok()?;
                if after.is_zero() {
                    if other.remove(&k).is_some() {
                        degrees[k] -= 1;
                    }
                } else if other.insert(k, after).is_none() {
                    degrees[k] += 1;
                }
            }
        }
        pivots.push(Pivot {
            row: i,
            column: j,
            divisor,
            coefficients: row,
            factors,
        });
    }
    let mut point = vec![Q::ZERO; costs.len()];
    let mut prices = vec![Q::ZERO; rhs.len()];
    for p in pivots.into_iter().rev() {
        if cancellation_requested(cancel) {
            return None;
        }
        let mut x = rhs[p.row];
        let mut y = costs[p.column];
        for (k, v) in p.coefficients {
            x = x.checked_sub(v.checked_mul(point[k]).ok()?).ok()?;
        }
        for (r, a) in p.factors {
            y = y.checked_sub(a.checked_mul(prices[r]).ok()?).ok()?;
        }
        point[p.column] = x;
        prices[p.row] = y.checked_div(p.divisor).ok()?;
    }
    for (x, &lo) in point.iter_mut().zip(&shift.lower) {
        *x = x.checked_add(lo).ok()?;
    }
    prices.truncate(shift.explicit);
    Some(Pair { point, prices })
}

// Screen proposals on every original inequality. Reconstruct both bound
// multipliers from the reduced cost, including for the fixed columns.
// The normal independent checker still replays the complete certificate.
fn candidate(lp: &Lp, pair: Pair, cancel: Option<&AtomicBool>) -> Option<(Certificate, String)> {
    let Pair { point, mut prices } = pair;
    let mut columns = vec![Q::ZERO; lp.objective.len()];
    for (i, row) in lp.a.iter().enumerate() {
        if cancellation_requested(cancel) {
            return None;
        }
        let price = prices.get(i).copied().unwrap_or(Q::ZERO);
        if price.is_negative() {
            return None;
        }
        let mut value = Q::ZERO;
        for &(j, a) in row {
            value = value.checked_add(a.checked_mul(point[j]).ok()?).ok()?;
            columns[j] = columns[j].checked_add(a.checked_mul(price).ok()?).ok()?;
        }
        if value.checked_cmp(lp.b[i]).ok()?.is_gt() {
            return None;
        }
    }
    for (j, &sum) in columns.iter().enumerate() {
        let v = lp.objective[j].checked_sub(sum).ok()?;
        if sum.checked_add(v).ok()? != lp.objective[j] {
            return None;
        }
        if v.is_negative() {
            prices.extend([Q::ZERO, v.checked_neg().ok()?]);
        } else {
            prices.extend([v, Q::ZERO]);
        }
    }
    if dot(&lp.objective, &point).ok()? != dot(&lp.b, &prices).ok()? {
        return None;
    }
    let value = dot(&lp.original_objective, &point).ok()?;
    Some((
        Certificate {
            version: 1,
            primal: point.iter().map(ToString::to_string).collect(),
            dual: prices.iter().map(ToString::to_string).collect(),
        },
        value.to_string(),
    ))
}

pub(super) fn recover(
    model: &Model,
    budget: usize,
    cancel: Option<&AtomicBool>,
    result: &mut SolveResult,
) -> Option<()> {
    let lp = sparse_model(model).ok()?;
    let shift = Shift::new(&lp)?;
    let mut tab = Tableau::new(&lp, &shift);
    tab.search(&mut result.iterations, budget, cancel)?;
    let fitted = [100_000, 100_000_000]
        .into_iter()
        .find_map(|limit| candidate(&lp, fitted(&tab, &shift, limit)?, cancel));
    let (certificate, value) = if let Some(pair) = fitted {
        result.algorithm = "exact_lp_rational_recovery".into();
        pair
    } else {
        let pair = candidate(&lp, reconstruct(&lp, &tab, &shift, cancel)?, cancel)?;
        result.algorithm = "exact_lp_sparse_recovery".into();
        pair
    };
    result.solution = Some(certificate.primal.clone());
    result.certificate = Some(certificate);
    result.objective = Some(value);
    result.status = "optimal_candidate".into();
    result.message =
        "浮点搜索提出候选基，已在原模型上精确还原原始和对偶证书，等待独立核验。".into();
    Some(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{solve_lp, solve_lp_with_limit};
    use serde_json::json;

    const A: i128 = 100_000_000_000_000_000_000;

    fn overflow(scale: i128) -> Model {
        // The first two ratio denominators are coprime. Comparing them
        // overflows i128 although the last row supplies a simple proof.
        serde_json::from_value(json!({
            "name":"overflow", "sense":"max",
            "variables":[{"name":"x", "lower":"0", "upper":"4"}],
            "objective":["1"],
            "constraints":[
                {"name":"r1", "coefficients":[A.to_string()], "relation":"le","rhs":(2*A+1).to_string()},
                {"name":"r2", "coefficients":[(A+1).to_string()], "relation":"le","rhs":(2*A+3).to_string()},
                {"name":"tight", "coefficients":[scale.to_string()], "relation":"le","rhs":scale.to_string()}
            ]
        })).unwrap()
    }

    #[test]
    fn fitting_and_factorization_both_restore_original_multipliers() {
        for (scale, algorithm, price) in [
            (1, "exact_lp_rational_recovery", "1"),
            (A, "exact_lp_sparse_recovery", "1/100000000000000000000"),
        ] {
            let result = solve_lp(&overflow(scale));
            assert_eq!(result.algorithm, algorithm);
            assert_eq!(result.status, "optimal_candidate");
            assert_eq!(result.objective.as_deref(), Some("1"));
            assert_eq!(result.iterations, 1);
            let proof = result.certificate.unwrap();
            assert_eq!(proof.primal, ["1"]);
            assert_eq!(proof.dual, ["0", "0", price, "0", "0"]);
        }
    }

    #[test]
    fn factorization_handles_signed_rows_fixed_columns_and_nonzero_lower_bounds() {
        let model: Model = serde_json::from_value(json!({
            "name":"binding", "sense":"min",
            "variables":[
                {"name":"x","lower":"-3","upper":"3"},
                {"name":"y","lower":"-1","upper":"5"},
                {"name":"u","lower":"-2","upper":"-2"},
                {"name":"v","lower":"2","upper":"4"}
            ],
            "objective":["3","4","8","-1"],
            "constraints":[
                {"name":"a", "coefficients":["1","1","1","0"], "relation":"ge","rhs":"1"},
                {"name":"b", "coefficients":["1","2","0","0"], "relation":"eq","rhs":"5"}
            ]
        }))
        .unwrap();
        let lp = sparse_model(&model).unwrap();
        let shift = Shift::new(&lp).unwrap();
        let mut tab = Tableau::new(&lp, &shift);
        let mut used = 0;
        tab.search(&mut used, 50, None).unwrap();
        let pair = reconstruct(&lp, &tab, &shift, None).unwrap();
        let (proof, value) = candidate(&lp, pair, None).unwrap();
        assert_eq!(value, "-9");
        assert_eq!(proof.primal, ["1", "2", "-2", "4"]);
        // Equality is represented by both signs. The fixed column's
        // remaining cost is charged to its lower bound.
        assert_eq!(
            proof.dual,
            ["2", "0", "1", "0", "0", "0", "0", "0", "6", "1", "0"]
        );
    }

    #[test]
    fn inexact_points_and_prices_cannot_become_proofs() {
        let model = overflow(A);
        let lp = sparse_model(&model).unwrap();
        let shift = Shift::new(&lp).unwrap();
        let mut tab = Tableau::new(&lp, &shift);
        let mut used = 0;
        tab.search(&mut used, 10, None).unwrap();
        let guessed = fitted(&tab, &shift, 100_000_000).unwrap();
        assert_eq!(guessed.prices[2], Q::ZERO);
        assert!(candidate(&lp, guessed, None).is_none());
        let mut proposal = reconstruct(&lp, &tab, &shift, None).unwrap();
        proposal.point[0] = Q::new(A + 1, A).unwrap();
        assert!(candidate(&lp, proposal, None).is_none());

        let mut impossible = model;
        // x >= 1 and x <= 1 - 10^-20 coincide in f64. Neither that
        // coincidence nor a guessed infeasible basis can establish a claim.
        impossible.constraints[2].rhs = (A - 1).to_string();
        impossible.variables[0].lower = "1".into();
        let result = solve_lp(&impossible);
        assert!(result.certificate.is_none());
    }

    #[test]
    fn no_pivot_reset_or_mip_recovery() {
        let mut model = overflow(1);
        let mut extra = model.variables[0].clone();
        extra.name = "extra".into();
        model.variables.insert(0, extra);
        model.objective.insert(0, "1".into());
        for row in &mut model.constraints {
            row.coefficients.insert(0, "0".into());
        }
        for limit in 0..3 {
            let limited = solve_lp_with_limit(&model, limit);
            assert!(limited.iterations <= limit);
            assert!(limited.certificate.is_none());
        }
        let full = solve_lp_with_limit(&model, 3);
        assert_eq!(full.iterations, 3);
        assert_eq!(full.objective.as_deref(), Some("5"));

        let cancel = AtomicBool::new(true);
        let mut result = super::super::initial_result(crate::PivotRule::Bland);
        assert!(recover(&model, 10, Some(&cancel), &mut result).is_none());
        assert_eq!(result.iterations, 0);
        assert!(result.certificate.is_none());
        model.variables[0].kind = "integer".into();
        let mip = solve_lp(&model);
        assert_eq!(mip.status, "arithmetic_limit");
        assert!(mip.certificate.is_none());
    }
}
