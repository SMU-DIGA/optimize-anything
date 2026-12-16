//! Exact two-phase primal simplex with Bland's entering/leaving rules.
//!
//! We substitute x = lower + z, z >= 0. Retained canonical inequality rows stay
//! in the same order and each receives a slack column. A row with negative shifted
//! RHS is multiplied by -1 and receives an artificial basic variable for Phase I.
//! Slack reduced costs recover multipliers for the original canonical rows.
//! Nonnegativity reduced costs are transferred to the existing lower-bound rows,
//! restoring the free-variable certificate A^T y = c (or 0 for Farkas).
mod recovery;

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
    let mut result = initial_result(rule);
    // The dense tableau is bounded by the original small-model limits.
    // Oversized mixed-integer relaxations are rejected during validation.
    let backend = if crate::needs_sparse(model) {
        crate::sparse::run
    } else {
        run
    };
    let outcome = backend(model, max_iterations, rule, cancellation, &mut result);
    // Only a continuous LP with unused pivots can try a different basis. The
    // exact search and this recovery attempt share one iteration counter.
    if matches!(&outcome, Err(e) if e.kind == ErrorKind::ArithmeticLimit)
        && result.iterations < max_iterations
        && !cancellation_requested(cancellation)
        && model.variables.iter().all(|v| v.kind == "continuous")
        && recovery::recover(model, max_iterations, cancellation, &mut result).is_some()
    {
        return finish_search(result, Ok(()), cancellation);
    }
    finish_search(result, outcome, cancellation)
}

fn finish_search(
    mut result: SolveResult,
    outcome: Result<(), ModelError>,
    cancellation: Option<&AtomicBool>,
) -> SolveResult {
    if let Err(error) = outcome {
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

fn initial_result(rule: PivotRule) -> SolveResult {
    SolveResult {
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
    }
}

// A search-local relaxation. Every node has the same objective, rows,
// signs and column types. Only the final pairs of right-hand sides vary.
pub struct BranchLp {
    canonical: CanonicalModel,
    root: Vec<Rational>,
}

impl Model {
    pub fn prepare_relaxations(&self) -> Result<BranchLp, ModelError> {
        if self.variables.iter().all(|v| v.kind == "continuous") {
            return Err(ModelError::unsupported("需要混合整数模型。"));
        }
        let canonical = validate_model(self)?;
        let start = canonical.b.len() - 2 * self.variables.len();
        let root = canonical.b[start..].to_vec();
        Ok(BranchLp { canonical, root })
    }
}

impl BranchLp {
    pub fn solve_node(
        &mut self,
        bounds: &[(String, String)],
        budget: usize,
        cancellation: Option<&AtomicBool>,
    ) -> Result<SolveResult, ModelError> {
        let mut result = initial_result(PivotRule::Bland);
        if cancellation_requested(cancellation) {
            set_cancelled(&mut result);
            return Ok(result);
        }
        if bounds.len() != self.canonical.objective.len() {
            return Err(ModelError::unsupported("分支边界维度错误。"));
        }
        let start = self.canonical.b.len() - self.root.len();
        let mut lower = Vec::with_capacity(bounds.len());
        for (j, (lo, hi)) in bounds.iter().enumerate() {
            let lo: Rational = lo.parse()?;
            let hi: Rational = hi.parse()?;
            let minus_lo = lo.checked_neg()?;
            if hi.checked_cmp(self.root[2 * j])?.is_gt()
                || minus_lo.checked_cmp(self.root[2 * j + 1])?.is_gt()
            {
                return Err(ModelError::unsupported("分支不得放宽原始边界。"));
            }
            self.canonical.b[start + 2 * j] = hi;
            self.canonical.b[start + 2 * j + 1] = minus_lo;
            lower.push(lo);
        }
        let outcome = solve_dense(
            &self.canonical,
            lower,
            true,
            budget,
            PivotRule::Bland,
            cancellation,
            &mut result,
        );
        Ok(finish_search(result, outcome, cancellation))
    }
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
    let relaxation = model.variables.iter().any(|v| v.kind != "continuous");
    solve_dense(
        &canonical,
        lower,
        relaxation,
        budget,
        rule,
        cancellation,
        result,
    )
}

fn solve_dense(
    canonical: &CanonicalModel,
    lower: Vec<Rational>,
    relaxation: bool,
    budget: usize,
    rule: PivotRule,
    cancellation: Option<&AtomicBool>,
    result: &mut SolveResult,
) -> Result<(), ModelError> {
    let n = lower.len();
    let m = canonical.b.len();
    let source_rows = match presolve(canonical, &lower, relaxation)? {
        Reduction::Rows(rows) => rows,
        Reduction::Conflict(certificate) => {
            result.status = "infeasible_candidate".into();
            result.message = "一条约束与变量边界矛盾，Farkas 证书须由独立 checker 核验。".into();
            result.infeasibility_certificate = Some(certificate);
            return Ok(());
        }
    };
    let mut tableau = Tableau::new(canonical, &lower, source_rows)?;
    if cancellation_requested(cancellation) {
        set_cancelled(result);
        return Ok(());
    }
    let structural_columns = n + tableau.rows.len();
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

// Exact min/max of b - a.x over a box. Overflow leaves this row in the LP.
// Subtract in canonical variable order, just as the checker computes b^T y.
fn slack_range(
    lp: &CanonicalModel,
    lower: &[Rational],
    row: usize,
) -> Result<(Rational, Rational), ModelError> {
    let bounds = lp.b.len() - 2 * lower.len();
    let mut min = lp.b[row];
    let mut max = min;
    for (j, &a) in lp.a[row].iter().enumerate() {
        if a.is_zero() {
            continue;
        }
        let (lo, hi) = (lower[j], lp.b[bounds + 2 * j]);
        let (small, large) = if a.is_negative() { (hi, lo) } else { (lo, hi) };
        min = min.checked_sub(a.checked_mul(large)?)?;
        max = max.checked_sub(a.checked_mul(small)?)?;
    }
    Ok((min, max))
}

enum Reduction {
    Rows(Vec<usize>),
    Conflict(InfeasibilityCertificate),
}

fn presolve(
    lp: &CanonicalModel,
    lower: &[Rational],
    relaxation: bool,
) -> Result<Reduction, ModelError> {
    let bounds = lp.b.len() - 2 * lower.len();
    let mut rows = Vec::with_capacity(bounds + lower.len());
    for i in 0..bounds {
        // Only branch-and-bound relaxations use box pruning. Standalone LPs
        // retain the original explicit-row pivot and cancellation boundaries.
        if !relaxation {
            rows.push(i);
            continue;
        }
        if let Ok((min, max)) = slack_range(lp, lower, i) {
            if max.is_negative() {
                // Add bound rows to cancel a, giving 0 <= b - min(a.x) < 0.
                let mut dual = vec!["0".to_owned(); lp.b.len()];
                dual[i] = "1".into();
                for (j, &a) in lp.a[i].iter().enumerate() {
                    if a.is_negative() {
                        dual[bounds + 2 * j] = a.checked_neg()?.to_string();
                    } else if !a.is_zero() {
                        dual[bounds + 2 * j + 1] = a.to_string();
                    }
                }
                return Ok(Reduction::Conflict(InfeasibilityCertificate {
                    version: 1,
                    dual,
                }));
            }
            if !min.is_negative() {
                continue; // Redundant on the box. Lift with a zero multiplier.
            }
        }
        rows.push(i);
    }
    // Lower bounds become z >= 0. Keep all upper bounds even in empty boxes.
    rows.extend((bounds..lp.b.len()).step_by(2));
    Ok(Reduction::Rows(rows))
}

/// Form x + y*z with one reduction when the unreduced products fit.
/// If the large denominator would overflow, retry the usual cross-cancelled
/// operations. Neither branch rounds an entry or changes the pivot rule.
#[inline]
fn add_product(x: Rational, y: Rational, z: Rational) -> Result<Rational, ModelError> {
    let direct = || {
        let yz = y.numerator().checked_mul(z.numerator())?;
        let denom = y.denominator().checked_mul(z.denominator())?;
        let lhs = x.numerator().checked_mul(denom)?;
        let rhs = yz.checked_mul(x.denominator())?;
        Rational::new(lhs.checked_add(rhs)?, x.denominator().checked_mul(denom)?).ok()
    };
    match direct() {
        Some(value) => Ok(value),
        None => x.checked_add(y.checked_mul(z)?),
    }
}

#[test]
fn pivot_add_product_preserves_reduction_and_overflow() {
    let small = Rational::new(1, i128::MAX).unwrap();
    let large = Rational::new(i128::MAX, 1).unwrap();
    // The direct denominator would be MAX^2. Cross-cancelling recovers zero.
    assert_eq!(
        add_product(small, small, Rational::NEG_ONE).unwrap(),
        Rational::ZERO
    );
    assert!(add_product(large, large, Rational::ONE).is_err());
    let mut values = Vec::new();
    for n in -3..=3 {
        for d in 1..=4 {
            values.push(Rational::new(n, d).unwrap());
        }
    }
    for &x in &values {
        for &y in &values {
            for &z in &values {
                assert_eq!(
                    add_product(x, y, z).unwrap(),
                    x.checked_add(y.checked_mul(z).unwrap()).unwrap()
                );
            }
        }
    }
}

struct Tableau {
    // Slack index -> row in the original, unmodified canonical system.
    source_rows: Vec<usize>,
    rows: Vec<Vec<Rational>>,
    rhs: Vec<Rational>,
    basis: Vec<usize>,
    reduced: Vec<Rational>,
    value: Rational,
}
impl Tableau {
    fn new(
        canonical: &CanonicalModel,
        lower: &[Rational],
        source_rows: Vec<usize>,
    ) -> Result<Self, ModelError> {
        let n = lower.len();
        let m = source_rows.len();
        let shifted: Vec<Rational> = source_rows
            .iter()
            .map(|&i| canonical.b[i].checked_sub(dot(&canonical.a[i], lower)?))
            .collect::<Result<_, _>>()?;
        let artificial_count = shifted.iter().filter(|b| b.is_negative()).count();
        let columns = n + m + artificial_count;
        let mut rows = vec![vec![Rational::ZERO; columns]; m];
        let mut rhs = shifted;
        let mut basis = Vec::with_capacity(m);
        let mut next_artificial = n + m;
        for (i, &source) in source_rows.iter().enumerate() {
            let negative = rhs[i].is_negative();
            for j in 0..n {
                rows[i][j] = if negative {
                    canonical.a[source][j].checked_neg()?
                } else {
                    canonical.a[source][j]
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
            source_rows,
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
                let ratio = if a == Rational::ONE || self.rhs[i].is_zero() {
                    self.rhs[i]
                } else {
                    self.rhs[i].checked_div(a)?
                };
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
        if divisor != Rational::ONE {
            let inverse = Rational::ONE.checked_div(divisor)?;
            for cell in &mut self.rows[leaving] {
                if !cell.is_zero() {
                    *cell = cell.checked_mul(inverse)?;
                }
            }
            self.rhs[leaving] = self.rhs[leaving].checked_mul(inverse)?;
        }
        // The normalized entering coefficient is one. Every elimination
        // sets that column to exactly zero, including the objective row.
        let nonzero: Vec<(usize, Rational)> = self.rows[leaving]
            .iter()
            .copied()
            .enumerate()
            .filter(|(j, value)| *j != entering && !value.is_zero())
            .collect();
        // Negate the row multiplier once. Rationals exclude i128::MIN, so
        // changing the sign before multiplication preserves overflow checks.
        let pivot_rhs = self.rhs[leaving];
        for row in 0..self.rows.len() {
            if row == leaving {
                continue;
            }
            let factor = self.rows[row][entering];
            if factor.is_zero() {
                continue;
            }
            let multiplier = factor.checked_neg()?;
            let target = &mut self.rows[row];
            target[entering] = Rational::ZERO;
            for &(j, value) in &nonzero {
                target[j] = add_product(target[j], multiplier, value)?;
            }
            if !pivot_rhs.is_zero() {
                self.rhs[row] = add_product(self.rhs[row], multiplier, pivot_rhs)?;
            }
        }
        let factor = self.reduced[entering];
        if !factor.is_zero() {
            let multiplier = factor.checked_neg()?;
            self.reduced[entering] = Rational::ZERO;
            for &(j, value) in &nonzero {
                self.reduced[j] = add_product(self.reduced[j], multiplier, value)?;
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
        let mut dual = vec![Rational::ZERO; canonical_rows];
        for (i, &source) in self.source_rows.iter().enumerate() {
            dual[source] = self.reduced[variables + i].checked_neg()?;
        }
        let bound_start = canonical_rows - 2 * variables;
        for j in 0..variables {
            dual[bound_start + 2 * j + 1] = self.reduced[j].checked_neg()?;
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
