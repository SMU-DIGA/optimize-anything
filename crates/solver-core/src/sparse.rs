//! Exact revised simplex with a product-form inverse for larger continuous LPs.
//! The matrix stays in sparse columns. B starts as I, each pivot stores only the
//! nonzeros of B^-1 a_enter. We never form B^-1, a dense slack matrix or a tableau.
use crate::{
    dot, sparse_model, Certificate, InfeasibilityCertificate, Model, ModelError, PivotRule,
    Rational as Q, SolveResult, SparseRow,
};
use std::collections::HashSet;
use std::sync::atomic::{AtomicBool, Ordering};

// Bound fill independently of the pivot count. Running out of space or exact
// arithmetic is inconclusive, never a proof of infeasibility.
const MAX_UPDATE_TERMS: usize = 1_000_000;
const MAX_VISITED_INDICES: usize = 1_000_000;

struct Update {
    row: usize,
    pivot: Q,
    others: SparseRow,
}

impl Update {
    // Apply E = (I with column r replaced by d)^-1 to a dense vector.
    fn forward(&self, x: &mut [Q]) -> Result<(), ModelError> {
        if !x[self.row].is_zero() {
            let v = x[self.row].checked_div(self.pivot)?;
            x[self.row] = v;
            let scale = v.checked_neg()?;
            for &(i, a) in &self.others {
                x[i] = x[i].checked_add(a.checked_mul(scale)?)?;
            }
        }
        Ok(())
    }

    // E^T modifies just coordinate r. In a product we apply these in reverse.
    fn transpose(&self, x: &mut [Q]) -> Result<(), ModelError> {
        let mut v = x[self.row];
        for &(i, a) in &self.others {
            if !x[i].is_zero() {
                v = v.checked_sub(a.checked_mul(x[i])?)?;
            }
        }
        x[self.row] = v.checked_div(self.pivot)?;
        Ok(())
    }
}

struct Basis {
    columns: Vec<SparseRow>,
    negative: Vec<bool>,
    basic: Vec<usize>,
    values: Vec<Q>,
    updates: Vec<Update>,
    update_terms: usize,
}

impl Basis {
    fn structural(&self) -> usize {
        self.columns.len() + self.basic.len()
    }

    // The original slack is a signed unit column. If the shifted RHS
    // is negative we start with a positive artificial unit instead.
    fn direction(&self, entering: usize) -> Result<Vec<Q>, ModelError> {
        let mut d = vec![Q::ZERO; self.basic.len()];
        if let Some(column) = self.columns.get(entering) {
            for &(i, a) in column {
                d[i] = if self.negative[i] {
                    a.checked_neg()?
                } else {
                    a
                };
            }
        } else {
            let i = entering - self.columns.len();
            d[i] = if self.negative[i] { Q::NEG_ONE } else { Q::ONE };
        }
        for update in &self.updates {
            update.forward(&mut d)?;
        }
        Ok(d)
    }

    fn dual(&self, mut costs: Vec<Q>) -> Result<Vec<Q>, ModelError> {
        for update in self.updates.iter().rev() {
            update.transpose(&mut costs)?;
        }
        for (y, &negative) in costs.iter_mut().zip(&self.negative) {
            if negative {
                *y = y.checked_neg()?;
            }
        }
        Ok(costs)
    }

    fn pivot(&mut self, row: usize, entering: usize, d: Vec<Q>) -> Result<(), ModelError> {
        let pivot = d[row];
        let others: Vec<_> = d
            .into_iter()
            .enumerate()
            .filter(|(i, v)| *i != row && !v.is_zero())
            .collect();
        self.update_terms += others.len() + 1;
        if self.update_terms > MAX_UPDATE_TERMS {
            return Err(ModelError::arithmetic(
                "稀疏基更新已达到存储预算，未完成证明。",
            ));
        }
        let update = Update { row, pivot, others };
        update.forward(&mut self.values)?;
        self.basic[row] = entering;
        self.updates.push(update);
        Ok(())
    }

    fn leaving(&self, d: &[Q]) -> Result<usize, ModelError> {
        let mut best: Option<(usize, Q)> = None;
        for (i, &a) in d.iter().enumerate() {
            if a.is_zero() || a.is_negative() {
                continue;
            }
            let ratio = self.values[i].checked_div(a)?;
            if let Some((k, old)) = best {
                let order = ratio.checked_cmp(old)?;
                if order.is_gt() || (order.is_eq() && self.basic[i] > self.basic[k]) {
                    continue;
                }
            }
            best = Some((i, ratio));
        }
        best.map(|(i, _)| i)
            .ok_or_else(|| ModelError::arithmetic("有限界模型未找到离基行，未完成证明。"))
    }
}

fn positive(v: Q) -> bool {
    !v.is_zero() && !v.is_negative()
}

pub(super) fn run(
    model: &Model,
    budget: usize,
    rule: PivotRule,
    cancellation: Option<&AtomicBool>,
    result: &mut SolveResult,
) -> Result<(), ModelError> {
    result.algorithm = match rule {
        PivotRule::Bland => "exact_sparse_revised_simplex",
        PivotRule::Dantzig => "exact_sparse_revised_simplex_dantzig_bland_fallback",
    }
    .into();
    let cancelled = || cancellation.is_some_and(|flag| flag.load(Ordering::Relaxed));
    if cancelled() {
        return Ok(());
    }
    let lp = sparse_model(model)?;
    let n = lp.objective.len();
    let bounds = lp.b.len() - 2 * n;
    let m = bounds + n;
    let lower = (0..n)
        .map(|j| lp.b[bounds + 2 * j + 1].checked_neg())
        .collect::<Result<Vec<_>, _>>()?;
    // Reserve one entry per upper bound and the exact explicit column lengths.
    let mut lengths = vec![1; n];
    for row in &lp.a[..bounds] {
        for &(j, _) in row {
            lengths[j] += 1;
        }
    }
    let mut basis = Basis {
        columns: lengths.into_iter().map(Vec::with_capacity).collect(),
        negative: Vec::with_capacity(m),
        basic: Vec::with_capacity(m),
        values: Vec::with_capacity(m),
        updates: Vec::new(),
        update_terms: 0,
    };
    // x = lower + z. The nonnegativity of z implements all lower bounds.
    // Keep every explicit row (including both halves of each equality).
    for (i, (row, mut rhs)) in lp.a.into_iter().zip(lp.b).enumerate() {
        if i >= bounds && (i - bounds) % 2 == 1 {
            continue;
        }
        if cancelled() {
            return Ok(());
        }
        let r = basis.basic.len();
        let mut shift = Q::ZERO;
        for (j, a) in row {
            shift = shift.checked_add(a.checked_mul(lower[j])?)?;
            basis.columns[j].push((r, a));
        }
        rhs = rhs.checked_sub(shift)?;
        let neg = rhs.is_negative();
        basis.basic.push(n + r + if neg { m } else { 0 });
        basis.negative.push(neg);
        basis
            .values
            .push(if neg { rhs.checked_neg()? } else { rhs });
    }

    let mut phase_one = basis.negative.iter().any(|&s| s);
    let mut visited = HashSet::new();
    let mut dantzig = rule == PivotRule::Dantzig;
    loop {
        if cancelled() {
            return Ok(());
        }
        if dantzig
            && (visited.len() >= MAX_VISITED_INDICES / m || !visited.insert(basis.basic.clone()))
        {
            dantzig = false;
            visited.clear();
        }
        let costs = basis
            .basic
            .iter()
            .map(|&j| {
                if phase_one && j >= basis.structural() {
                    Q::NEG_ONE
                } else if !phase_one && j < n {
                    lp.objective[j]
                } else {
                    Q::ZERO
                }
            })
            .collect();
        let dual = basis.dual(costs)?;
        // Remove artificial variables permanently when they leave. To price z
        // use c - A^T y; original slack reduced costs are simply -y.
        let mut reduced = if phase_one {
            vec![Q::ZERO; n]
        } else {
            lp.objective.clone()
        };
        for (j, column) in basis.columns.iter().enumerate() {
            for &(i, a) in column {
                if !dual[i].is_zero() {
                    reduced[j] = reduced[j].checked_sub(dual[i].checked_mul(a)?)?;
                }
            }
        }
        let mut entering = None;
        let mut best = Q::ZERO;
        for (j, &cost) in reduced.iter().chain(&dual).enumerate() {
            let cost = if j < n {
                cost
            } else if cost.is_negative() {
                cost.checked_neg()?
            } else {
                continue;
            };
            if positive(cost) && (entering.is_none() || cost.checked_cmp(best)?.is_gt()) {
                entering = Some(j);
                best = cost;
                if !dantzig {
                    break;
                }
            }
        }
        let mut cleanup = None;
        if entering.is_none() && phase_one {
            // A positive artificial variable at the optimum gives a Farkas
            // witness. Otherwise exchange any remaining zero artificial for a
            // nonbasic slack with a nonzero coefficient in its tableau row.
            let artificial = |j: &usize| *j >= basis.structural();
            let infeasible = basis
                .basic
                .iter()
                .zip(&basis.values)
                .any(|(j, v)| artificial(j) && positive(*v));
            if !infeasible {
                if let Some(r) = basis.basic.iter().position(artificial) {
                    let mut e = vec![Q::ZERO; m];
                    e[r] = Q::ONE;
                    let slack = basis
                        .dual(e)?
                        .iter()
                        .position(|v| !v.is_zero())
                        .ok_or_else(|| ModelError::arithmetic("无法移出人工变量。"))?;
                    entering = Some(n + slack);
                    cleanup = Some(r);
                } else {
                    phase_one = false;
                    visited.clear();
                    dantzig = rule == PivotRule::Dantzig;
                    continue;
                }
            }
        }
        if let Some(j) = entering {
            if result.iterations >= budget {
                result.status = "iteration_limit".into();
                result.message = "已达到精确修正单纯形法的迭代预算。".into();
                return Ok(());
            }
            let d = basis.direction(j)?;
            let row = match cleanup {
                Some(r) => r,
                None => basis.leaving(&d)?,
            };
            if cancelled() {
                return Ok(());
            }
            basis.pivot(row, j, d)?;
            result.iterations += 1;
            continue;
        }

        // Recover the original free-variable dual, including the omitted
        // lower-bound multipliers A^T y - c. The checker replays the full model.
        let mut multipliers: Vec<_> = dual[..bounds].iter().map(ToString::to_string).collect();
        for j in 0..n {
            multipliers.push(dual[bounds + j].to_string());
            multipliers.push(reduced[j].checked_neg()?.to_string());
        }
        if phase_one {
            result.status = "infeasible_candidate".into();
            result.message = "稀疏修正单纯形法得到待核验的 Farkas 证书。".into();
            result.infeasibility_certificate = Some(InfeasibilityCertificate {
                version: 1,
                dual: multipliers,
            });
        } else {
            let mut x = lower;
            for (&j, &v) in basis.basic.iter().zip(&basis.values) {
                if j < n {
                    x[j] = x[j].checked_add(v)?;
                }
            }
            let primal: Vec<_> = x.iter().map(ToString::to_string).collect();
            result.objective = Some(dot(&lp.original_objective, &x)?.to_string());
            result.status = "optimal_candidate".into();
            result.message = "稀疏修正单纯形法得到待核验的原始和对偶证书。".into();
            result.solution = Some(primal.clone());
            result.certificate = Some(Certificate {
                version: 1,
                primal,
                dual: multipliers,
            });
        }
        return Ok(());
    }
}
