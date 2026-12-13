//! Exact two-phase primal simplex with Bland's entering/leaving rules.
//!
//! We substitute x = lower + z, z >= 0. Original canonical inequality rows stay
//! in the same order and each receives a slack column. A row with negative shifted
//! RHS is multiplied by -1 and receives an artificial basic variable for Phase I.
//! Slack reduced costs recover multipliers for the original canonical rows.
//! Nonnegativity reduced costs are transferred to the existing lower-bound rows,
//! restoring the free-variable certificate A^T y = c (or 0 for Farkas).
use crate::{
    dot, parse_vector, validate_model, CanonicalModel, Certificate, ErrorKind,
    InfeasibilityCertificate, Model, ModelError, PivotRule, Rational, SolveResult,
};
use std::collections::HashSet;
use std::sync::atomic::{AtomicBool, Ordering};

const ALGORITHM: &str = "exact_two_phase_simplex";

pub(crate) fn solve(
    model: &Model,
    max_iterations: usize,
    rule: PivotRule,
    cancellation: Option<&AtomicBool>,
) -> SolveResult {
    let mut result = SolveResult {
        status: "unknown".into(),
        message: String::new(),
        solution: None,
        objective: None,
        certificate: None,
        infeasibility_certificate: None,
        algorithm: match rule {
            PivotRule::Bland => ALGORITHM,
            PivotRule::Dantzig => "exact_two_phase_simplex_dantzig_bland_fallback",
        }
        .into(),
        iterations: 0,
        vertices_checked: 0,
    };
    // The dense tableau is bounded by the original small-model limits.
    // Oversized mixed-integer relaxations are rejected during validation.
    let backend = if crate::needs_sparse(model) {
        crate::sparse::run
    } else {
        run
    };
    if let Err(error) = backend(model, max_iterations, rule, cancellation, &mut result) {
        result.status = match error.kind {
            ErrorKind::Unsupported => "unsupported",
            ErrorKind::ArithmeticLimit => "arithmetic_limit",
        }
        .into();
        result.message = error.message;
        // No partial certificate is presented when an exact operation failed.
        result.solution = None;
        result.objective = None;
        result.certificate = None;
        result.infeasibility_certificate = None;
    }
    // A request arriving during certificate extraction also suppresses any claim.
    if cancellation_requested(cancellation) {
        set_cancelled(&mut result);
    }
    result
}

fn run(
    model: &Model,
    budget: usize,
    rule: PivotRule,
    cancellation: Option<&AtomicBool>,
    result: &mut SolveResult,
) -> Result<(), ModelError> {
    if cancellation_requested(cancellation) {
        set_cancelled(result);
        return Ok(());
    }
    let canonical = validate_model(model)?;
    let lower = parse_vector(
        &model
            .variables
            .iter()
            .map(|v| v.lower.clone())
            .collect::<Vec<_>>(),
    )?;
    let n = lower.len();
    let m = canonical.b.len();
    let mut tableau = Tableau::new(&canonical, &lower)?;
    if cancellation_requested(cancellation) {
        set_cancelled(result);
        return Ok(());
    }
    let structural_columns = n + m;
    if tableau.columns() > structural_columns {
        let mut costs = vec![Rational::ZERO; tableau.columns()];
        costs[structural_columns..].fill(Rational::NEG_ONE);
        tableau.set_objective(&costs)?;
        match tableau.optimize(budget, &mut result.iterations, rule, cancellation)? {
            Stop::Cancelled => {
                set_cancelled(result);
                return Ok(());
            }
            Stop::Limit => {
                set_limit(result);
                return Ok(());
            }
            Stop::Unbounded => {
                result.message = "Phase I 状态异常；未产生可验证结论。".into();
                return Ok(());
            }
            Stop::Optimal => {}
        }
        if tableau.value.is_negative() {
            let dual = tableau.canonical_dual(n, m)?;
            result.status = "infeasible_candidate".into();
            result.message = "Phase I 得到 Farkas 不可行性证书候选；需独立 checker 核验。".into();
            result.infeasibility_certificate = Some(InfeasibilityCertificate {
                version: 1,
                dual: dual.iter().map(ToString::to_string).collect(),
            });
            return Ok(());
        }
        if !tableau.value.is_zero() {
            result.message = "Phase I 目标不满足预期符号；未产生可验证结论。".into();
            return Ok(());
        }
        // A zero artificial basic variable can be exchanged using either pivot sign.
        // Slack columns give the full row system rank, including redundant user rows.
        for row in 0..tableau.rows.len() {
            if cancellation_requested(cancellation) {
                set_cancelled(result);
                return Ok(());
            }
            if tableau.basis[row] < structural_columns {
                continue;
            }
            if !tableau.rhs[row].is_zero() {
                result.message = "人工变量消去未满足精确可行性条件。".into();
                return Ok(());
            }
            let entering = (0..structural_columns).find(|&j| !tableau.rows[row][j].is_zero());
            let Some(entering) = entering else {
                result.message = "人工变量无法安全移出基；返回未知。".into();
                return Ok(());
            };
            if result.iterations >= budget {
                set_limit(result);
                return Ok(());
            }
            tableau.pivot(row, entering)?;
            result.iterations += 1;
            #[cfg(test)]
            cancellation_tests::after_pivot(result.iterations);
        }
        for row in &mut tableau.rows {
            row.truncate(structural_columns);
        }
        tableau.reduced.truncate(structural_columns);
    }

    let mut costs = vec![Rational::ZERO; structural_columns];
    costs[..n].copy_from_slice(&canonical.objective);
    tableau.set_objective(&costs)?;
    match tableau.optimize(budget, &mut result.iterations, rule, cancellation)? {
        Stop::Cancelled => {
            set_cancelled(result);
            return Ok(());
        }
        Stop::Limit => {
            set_limit(result);
            return Ok(());
        }
        Stop::Unbounded => {
            // Finite supplied bounds rule out an unbounded feasible LP. Never turn an
            // unexpected solver condition into an unsupported mathematical claim.
            result.message = "有限界模型出现无离基行的异常状态；返回未知。".into();
            return Ok(());
        }
        Stop::Optimal => {}
    }
    let mut primal = lower;
    for (row, &basic) in tableau.basis.iter().enumerate() {
        if basic < n {
            primal[basic] = primal[basic].checked_add(tableau.rhs[row])?;
        }
    }
    let dual = tableau.canonical_dual(n, m)?;
    let objective = dot(&canonical.original_objective, &primal)?.to_string();
    let solution: Vec<String> = primal.iter().map(ToString::to_string).collect();
    result.status = "optimal_candidate".into();
    result.message =
        "精确两阶段单纯形得到 LP 松弛的原始/对偶候选；需独立核验，整数性由 MIP 层处理。".into();
    result.solution = Some(solution.clone());
    result.objective = Some(objective);
    result.certificate = Some(Certificate {
        version: 1,
        primal: solution,
        dual: dual.iter().map(ToString::to_string).collect(),
    });
    Ok(())
}

fn set_limit(result: &mut SolveResult) {
    result.status = "iteration_limit".into();
    result.message = "已达到精确单纯形 pivot 预算；未完成证明，返回未知。".into();
}

fn cancellation_requested(cancellation: Option<&AtomicBool>) -> bool {
    // The flag carries no accompanying data; only its atomic value is observed.
    cancellation.is_some_and(|flag| flag.load(Ordering::Relaxed))
}

fn set_cancelled(result: &mut SolveResult) {
    result.status = "cancelled".into();
    result.message = "求解已取消；未完成证明，返回未知。".into();
    result.solution = None;
    result.objective = None;
    result.certificate = None;
    result.infeasibility_certificate = None;
}

enum Stop {
    Optimal,
    Limit,
    Unbounded,
    Cancelled,
}

struct Tableau {
    rows: Vec<Vec<Rational>>,
    rhs: Vec<Rational>,
    basis: Vec<usize>,
    reduced: Vec<Rational>,
    value: Rational,
}
impl Tableau {
    fn new(canonical: &CanonicalModel, lower: &[Rational]) -> Result<Self, ModelError> {
        let n = lower.len();
        let m = canonical.b.len();
        let shifted: Vec<Rational> = canonical
            .a
            .iter()
            .zip(&canonical.b)
            .map(|(row, &b)| b.checked_sub(dot(row, lower)?))
            .collect::<Result<_, _>>()?;
        let artificial_count = shifted.iter().filter(|b| b.is_negative()).count();
        let columns = n + m + artificial_count;
        let mut rows = vec![vec![Rational::ZERO; columns]; m];
        let mut rhs = shifted;
        let mut basis = Vec::with_capacity(m);
        let mut next_artificial = n + m;
        for i in 0..m {
            let negative = rhs[i].is_negative();
            for j in 0..n {
                rows[i][j] = if negative {
                    canonical.a[i][j].checked_neg()?
                } else {
                    canonical.a[i][j]
                };
            }
            rows[i][n + i] = if negative {
                Rational::NEG_ONE
            } else {
                Rational::ONE
            };
            if negative {
                rhs[i] = rhs[i].checked_neg()?;
                rows[i][next_artificial] = Rational::ONE;
                basis.push(next_artificial);
                next_artificial += 1;
            } else {
                basis.push(n + i);
            }
        }
        Ok(Self {
            rows,
            rhs,
            basis,
            reduced: vec![Rational::ZERO; columns],
            value: Rational::ZERO,
        })
    }
    fn columns(&self) -> usize {
        self.reduced.len()
    }
    fn set_objective(&mut self, costs: &[Rational]) -> Result<(), ModelError> {
        self.reduced = costs.to_vec();
        self.value = Rational::ZERO;
        for (i, &basic) in self.basis.iter().enumerate() {
            let cost = costs[basic];
            if cost.is_zero() {
                continue;
            }
            self.value = self.value.checked_add(cost.checked_mul(self.rhs[i])?)?;
            for (j, &a) in self.rows[i].iter().enumerate() {
                if !a.is_zero() {
                    self.reduced[j] = self.reduced[j].checked_sub(cost.checked_mul(a)?)?;
                }
            }
        }
        Ok(())
    }
    fn optimize(
        &mut self,
        budget: usize,
        iterations: &mut usize,
        rule: PivotRule,
        cancellation: Option<&AtomicBool>,
    ) -> Result<Stop, ModelError> {
        let mut dantzig = rule == PivotRule::Dantzig;
        let mut visited = HashSet::new();
        loop {
            if cancellation_requested(cancellation) {
                return Ok(Stop::Cancelled);
            }
            // Dantzig can cycle on degenerate problems. The exact ordered basis
            // identifies a tableau; detecting its repetition switches this phase
            // permanently to Bland. No extra pivot or budget reset is performed.
            if dantzig && !visited.insert(self.basis.clone()) {
                dantzig = false;
                visited.clear();
            }
            let mut entering = None;
            for (index, reduced) in self.reduced.iter().enumerate() {
                if reduced.is_negative() || reduced.is_zero() {
                    continue;
                }
                match entering {
                    None => entering = Some(index),
                    Some(previous)
                        if dantzig && reduced.checked_cmp(self.reduced[previous])?.is_gt() =>
                    {
                        entering = Some(index)
                    }
                    _ => {}
                }
                if !dantzig {
                    break;
                }
            }
            let Some(entering) = entering else {
                return Ok(Stop::Optimal);
            };
            if *iterations >= budget {
                return Ok(Stop::Limit);
            }
            let mut leaving: Option<(usize, Rational)> = None;
            for i in 0..self.rows.len() {
                let a = self.rows[i][entering];
                if a.is_zero() || a.is_negative() {
                    continue;
                }
                let ratio = self.rhs[i].checked_div(a)?;
                let replace = match leaving {
                    None => true,
                    Some((old, old_ratio)) => {
                        let order = ratio.checked_cmp(old_ratio)?;
                        order.is_lt() || (order.is_eq() && self.basis[i] < self.basis[old])
                    }
                };
                if replace {
                    leaving = Some((i, ratio));
                }
            }
            let Some((leaving, _)) = leaving else {
                return Ok(Stop::Unbounded);
            };
            if cancellation_requested(cancellation) {
                return Ok(Stop::Cancelled);
            }
            self.pivot(leaving, entering)?;
            *iterations += 1;
            #[cfg(test)]
            cancellation_tests::after_pivot(*iterations);
        }
    }
    fn pivot(&mut self, leaving: usize, entering: usize) -> Result<(), ModelError> {
        let divisor = self.rows[leaving][entering];
        for cell in &mut self.rows[leaving] {
            if !cell.is_zero() {
                *cell = cell.checked_div(divisor)?;
            }
        }
        self.rhs[leaving] = self.rhs[leaving].checked_div(divisor)?;
        let nonzero: Vec<(usize, Rational)> = self.rows[leaving]
            .iter()
            .copied()
            .enumerate()
            .filter(|(_, value)| !value.is_zero())
            .collect();
        for row in 0..self.rows.len() {
            if row == leaving {
                continue;
            }
            let factor = self.rows[row][entering];
            if factor.is_zero() {
                continue;
            }
            for &(j, value) in &nonzero {
                self.rows[row][j] = self.rows[row][j].checked_sub(factor.checked_mul(value)?)?;
            }
            self.rhs[row] = self.rhs[row].checked_sub(factor.checked_mul(self.rhs[leaving])?)?;
        }
        let factor = self.reduced[entering];
        if !factor.is_zero() {
            for &(j, value) in &nonzero {
                self.reduced[j] = self.reduced[j].checked_sub(factor.checked_mul(value)?)?;
            }
            self.value = self
                .value
                .checked_add(factor.checked_mul(self.rhs[leaving])?)?;
        }
        self.basis[leaving] = entering;
        Ok(())
    }
    fn canonical_dual(
        &self,
        variables: usize,
        canonical_rows: usize,
    ) -> Result<Vec<Rational>, ModelError> {
        let mut dual: Vec<Rational> = self.reduced[variables..variables + canonical_rows]
            .iter()
            .map(|r| r.checked_neg())
            .collect::<Result<_, _>>()?;
        let bound_start = canonical_rows - 2 * variables;
        for j in 0..variables {
            let lower_multiplier = self.reduced[j].checked_neg()?;
            let lower_row = bound_start + 2 * j + 1;
            dual[lower_row] = dual[lower_row].checked_add(lower_multiplier)?;
        }
        Ok(dual)
    }
}

#[cfg(test)]
mod cancellation_tests {
    use super::*;
    use std::cell::RefCell;
    use std::sync::Arc;

    // Only unit-test builds contain this deterministic boundary hook. Each test
    // thread owns its hook; production iteration timing and state are unchanged.
    std::thread_local! {
        static CANCEL_AFTER: RefCell<Option<(usize, Arc<AtomicBool>)>> = RefCell::new(None);
    }

    pub(super) fn after_pivot(iterations: usize) {
        CANCEL_AFTER.with(|hook| {
            if let Some((after, flag)) = hook.borrow().as_ref() {
                if iterations >= *after {
                    flag.store(true, Ordering::Relaxed);
                }
            }
        });
    }

    struct HookGuard;
    impl Drop for HookGuard {
        fn drop(&mut self) {
            CANCEL_AFTER.with(|hook| *hook.borrow_mut() = None);
        }
    }

    #[test]
    fn cancellation_after_a_completed_pivot_never_publishes_a_certificate() {
        for rhs in [None, Some("2"), Some("11")] {
            let constraints = rhs
                .map(|rhs| {
                    vec![serde_json::json!({
                        "name": "floor", "coefficients": ["1"], "relation": "ge", "rhs": rhs
                    })]
                })
                .unwrap_or_default();
            let model: Model = serde_json::from_value(serde_json::json!({
                "name": "cancel at pivot boundary", "sense": "max",
                "variables": [{"name": "x", "lower": "0", "upper": "10"}],
                "objective": ["1"], "constraints": constraints
            }))
            .unwrap();
            for rule in [PivotRule::Bland, PivotRule::Dantzig] {
                let cancellation = Arc::new(AtomicBool::new(false));
                CANCEL_AFTER.with(|hook| *hook.borrow_mut() = Some((1, cancellation.clone())));
                let _guard = HookGuard;
                let result = solve(&model, 10_000, rule, Some(cancellation.as_ref()));
                assert_eq!(result.status, "cancelled");
                assert_eq!(result.iterations, 1);
                assert!(result.solution.is_none());
                assert!(result.certificate.is_none());
                assert!(result.infeasibility_certificate.is_none());
            }
        }
    }
}
