use crate::checker;
use crate::model::{prepare, Prepared};
use crate::{
    PsdCertificate, QpCertificate, QpProblem, SolveOptions, SolveResult, MAX_ACTIVE_SET_LIMIT,
};
use solver_core::{dot, ErrorKind, ModelError, Rational};
use std::sync::atomic::{AtomicBool, Ordering};

enum Failure {
    Model(ModelError),
    Cancelled,
}
impl From<ModelError> for Failure {
    fn from(error: ModelError) -> Self {
        Self::Model(error)
    }
}

fn check_cancel(cancellation: Option<&AtomicBool>) -> Result<(), Failure> {
    if cancellation.is_some_and(|flag| flag.load(Ordering::Relaxed)) {
        Err(Failure::Cancelled)
    } else {
        Ok(())
    }
}

enum Outcome {
    Found(QpCertificate, String),
    Nonconvex,
    Limit,
    Exhausted,
}

pub(crate) fn solve(
    problem: &QpProblem,
    options: &SolveOptions,
    cancellation: Option<&AtomicBool>,
) -> SolveResult {
    let mut result = SolveResult {
        status: "unknown".into(),
        message: String::new(),
        algorithm: "exact_convex_qp_active_set".into(),
        termination_reason: "unknown".into(),
        active_sets_checked: 0,
        solution: None,
        objective: None,
        certificate: None,
    };
    match search(
        problem,
        options,
        cancellation,
        &mut result.active_sets_checked,
    ) {
        Ok(Outcome::Found(certificate, objective)) => {
            result.status = "optimal_candidate".into();
            result.termination_reason = "complete".into();
            result.message = "精确凸 QP 候选已通过 KKT checker；输出证书供独立再次核验。".into();
            result.solution = Some(certificate.primal.clone());
            result.objective = Some(objective);
            result.certificate = Some(certificate);
        }
        Ok(Outcome::Nonconvex) => {
            result.status = "nonconvex".into();
            result.message = "按目标方向变换后的 Hessian 非半正定；需使用全局后端。".into();
        }
        Ok(Outcome::Limit) => {
            result.status = "active_set_limit".into();
            result.message = "已达到有限 active-set 预算；未找到可核验最优性证书。".into();
        }
        Ok(Outcome::Exhausted) => {
            result.message = "未找到可核验的 KKT 解；可能涉及奇异系统或不可行域，返回未知。".into();
        }
        Err(Failure::Model(error)) => {
            result.status = match error.kind {
                ErrorKind::Unsupported => "unsupported",
                ErrorKind::ArithmeticLimit => "arithmetic_limit",
            }
            .into();
            result.message = error.to_string();
        }
        Err(Failure::Cancelled) => set_cancelled(&mut result),
    }
    if check_cancel(cancellation).is_err() {
        set_cancelled(&mut result);
    }
    if result.status != "optimal_candidate" {
        result.termination_reason = result.status.clone();
    }
    result
}

fn set_cancelled(result: &mut SolveResult) {
    result.status = "cancelled".into();
    result.message = "QP 求解已取消；没有已完成的最优性声明。".into();
    result.solution = None;
    result.objective = None;
    result.certificate = None;
}

fn search(
    problem: &QpProblem,
    options: &SolveOptions,
    cancellation: Option<&AtomicBool>,
    checked: &mut usize,
) -> Result<Outcome, Failure> {
    check_cancel(cancellation)?;
    if options.active_set_limit > MAX_ACTIVE_SET_LIMIT {
        return Err(ModelError::unsupported(format!(
            "active-set 预算不得超过 {MAX_ACTIVE_SET_LIMIT}。"
        ))
        .into());
    }
    let model = prepare(problem)?;
    let Some(psd) = factor_psd(&model.hessian, cancellation)? else {
        return Ok(Outcome::Nonconvex);
    };
    let n = model.gradient.len();
    let m = model.linear.b.len();
    for size in 0..=n.min(m) {
        let mut active: Vec<usize> = (0..size).collect();
        loop {
            check_cancel(cancellation)?;
            if *checked >= options.active_set_limit {
                return Ok(Outcome::Limit);
            }
            *checked += 1;
            if let Some((primal, multipliers)) = solve_active(&model, &active, cancellation)? {
                if multipliers.iter().all(|y| !y.is_negative()) && feasible(&model, &primal)? {
                    let mut dual = vec![Rational::ZERO; m];
                    for (&row, &value) in active.iter().zip(&multipliers) {
                        dual[row] = value;
                    }
                    let certificate = QpCertificate {
                        version: 1,
                        primal: primal.iter().map(ToString::to_string).collect(),
                        dual: dual.iter().map(ToString::to_string).collect(),
                        psd: psd.clone(),
                    };
                    check_cancel(cancellation)?;
                    // The independent checker reconstructs all identities; no
                    // factorization or search result is accepted on its own.
                    let objective = checker::check(problem, &certificate)?;
                    check_cancel(cancellation)?;
                    return Ok(Outcome::Found(certificate, objective.to_string()));
                }
            }
            if !next_combination(&mut active, m) {
                break;
            }
        }
    }
    Ok(Outcome::Exhausted)
}

fn feasible(model: &Prepared, primal: &[Rational]) -> Result<bool, ModelError> {
    for (row, &rhs) in model.linear.a.iter().zip(&model.linear.b) {
        if dot(row, primal)?.checked_cmp(rhs)?.is_gt() {
            return Ok(false);
        }
    }
    Ok(true)
}

/// No floating-point square roots: a zero PSD pivot must have zero residual column.
fn factor_psd(
    h: &[Vec<Rational>],
    cancellation: Option<&AtomicBool>,
) -> Result<Option<PsdCertificate>, Failure> {
    let n = h.len();
    let mut l = vec![vec![Rational::ZERO; n]; n];
    let mut d = vec![Rational::ZERO; n];
    for j in 0..n {
        check_cancel(cancellation)?;
        l[j][j] = Rational::ONE;
        let mut pivot = h[j][j];
        for k in 0..j {
            pivot = pivot.checked_sub(l[j][k].checked_mul(l[j][k])?.checked_mul(d[k])?)?;
        }
        if pivot.is_negative() {
            return Ok(None);
        }
        d[j] = pivot;
        for i in j + 1..n {
            let mut residual = h[i][j];
            for k in 0..j {
                residual =
                    residual.checked_sub(l[i][k].checked_mul(d[k])?.checked_mul(l[j][k])?)?;
            }
            if pivot.is_zero() {
                if !residual.is_zero() {
                    return Ok(None);
                }
            } else {
                l[i][j] = residual.checked_div(pivot)?;
            }
        }
    }
    Ok(Some(PsdCertificate {
        lower: l
            .iter()
            .map(|row| row.iter().map(ToString::to_string).collect())
            .collect(),
        diagonal: d.iter().map(ToString::to_string).collect(),
    }))
}

fn solve_active(
    model: &Prepared,
    active: &[usize],
    cancellation: Option<&AtomicBool>,
) -> Result<Option<(Vec<Rational>, Vec<Rational>)>, Failure> {
    let n = model.gradient.len();
    let size = n + active.len();
    let mut system = vec![vec![Rational::ZERO; size + 1]; size];
    for i in 0..n {
        system[i][..n].copy_from_slice(&model.hessian[i]);
        system[i][size] = model.gradient[i].checked_neg()?;
        for (k, &row) in active.iter().enumerate() {
            system[i][n + k] = model.linear.a[row][i];
            system[n + k][i] = model.linear.a[row][i];
        }
    }
    for (k, &row) in active.iter().enumerate() {
        system[n + k][size] = model.linear.b[row];
    }
    let Some(solution) = eliminate(system, cancellation)? else {
        return Ok(None);
    };
    Ok(Some((solution[..n].to_vec(), solution[n..].to_vec())))
}

/// Singular active sets are skipped, never interpreted as infeasible.
fn eliminate(
    mut system: Vec<Vec<Rational>>,
    cancellation: Option<&AtomicBool>,
) -> Result<Option<Vec<Rational>>, Failure> {
    let size = system.len();
    for column in 0..size {
        check_cancel(cancellation)?;
        let Some(pivot) = (column..size).find(|&row| !system[row][column].is_zero()) else {
            return Ok(None);
        };
        system.swap(column, pivot);
        let divisor = system[column][column];
        for cell in &mut system[column][column..=size] {
            *cell = cell.checked_div(divisor)?;
        }
        let pivot_row = system[column].clone();
        for row in 0..size {
            check_cancel(cancellation)?;
            if row == column {
                continue;
            }
            let factor = system[row][column];
            if factor.is_zero() {
                continue;
            }
            for j in column..=size {
                system[row][j] = system[row][j].checked_sub(factor.checked_mul(pivot_row[j])?)?;
            }
        }
    }
    Ok(Some(system.iter().map(|row| row[size]).collect()))
}

fn next_combination(active: &mut [usize], count: usize) -> bool {
    for index in (0..active.len()).rev() {
        let last = count - (active.len() - index);
        if active[index] < last {
            active[index] += 1;
            for next in index + 1..active.len() {
                active[next] = active[next - 1] + 1;
            }
            return true;
        }
    }
    false
}
