//! Independent exact LP certificate checks; does not call the solver or elimination.
//! Shared model parsing, canonicalization and checked arithmetic remain in the TCB.
//! There is currently no machine-checked proof of this Rust checker implementation.
use serde::{Deserialize, Serialize};
use solver_core::{dot, parse_vector, validate_model, Certificate, Model, ModelError, Rational};

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct Check {
    pub name: String,
    pub passed: bool,
    pub detail: String,
}
#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct Verification {
    pub accepted: bool,
    pub claim: String,
    pub message: String,
    pub checks: Vec<Check>,
    pub kernel_formally_verified: bool,
}
pub fn verify(model: &Model, certificate: &Certificate) -> Verification {
    let mut checks = Vec::new();
    match verify_inner(model, certificate, &mut checks) {
        Ok(()) => Verification {
            accepted: true,
            claim: "exact_optimal".into(),
            message:
                "独立精确算术核验通过：原始可行、对偶可行且目标相等。checker 实现尚未形式化证明。"
                    .into(),
            checks,
            kernel_formally_verified: false,
        },
        Err(error) => Verification {
            accepted: false,
            claim: "unverified".into(),
            message: error.to_string(),
            checks,
            kernel_formally_verified: false,
        },
    }
}
fn record(
    checks: &mut Vec<Check>,
    name: &str,
    passed: bool,
    detail: String,
) -> Result<(), ModelError> {
    checks.push(Check {
        name: name.into(),
        passed,
        detail: detail.clone(),
    });
    if passed {
        Ok(())
    } else {
        Err(ModelError::unsupported(detail))
    }
}
fn verify_inner(
    model: &Model,
    certificate: &Certificate,
    checks: &mut Vec<Check>,
) -> Result<(), ModelError> {
    record(
        checks,
        "certificate_version",
        certificate.version == 1,
        "证书版本必须为 1。".into(),
    )?;
    let canonical = validate_model(model)?;
    let n = canonical.objective.len();
    let m = canonical.b.len();
    record(
        checks,
        "dimensions",
        certificate.primal.len() == n && certificate.dual.len() == m,
        format!("原始解需 {n} 维，对偶乘子需 {m} 维；顺序为原约束规范化后再每变量 upper/lower。"),
    )?;
    let primal = parse_vector(&certificate.primal)?;
    let dual = parse_vector(&certificate.dual)?;
    for (i, (row, rhs)) in canonical.a.iter().zip(&canonical.b).enumerate() {
        let value = dot(row, &primal)?;
        record(
            checks,
            &format!("primal_row_{i}"),
            !value.checked_cmp(*rhs)?.is_gt(),
            format!("规范化约束 {i}：{value} ≤ {rhs}"),
        )?;
    }
    for (i, value) in dual.iter().enumerate() {
        record(
            checks,
            &format!("dual_nonnegative_{i}"),
            !value.is_negative(),
            format!("对偶乘子 {i}：{value} ≥ 0"),
        )?;
    }
    for j in 0..n {
        let mut value = Rational::ZERO;
        for (row, y) in canonical.a.iter().zip(&dual) {
            value = value.checked_add(row[j].checked_mul(*y)?)?;
        }
        record(
            checks,
            &format!("dual_column_{j}"),
            value == canonical.objective[j],
            format!(
                "Aᵀy 第 {j} 项 {value} = 规范化目标系数 {}",
                canonical.objective[j]
            ),
        )?;
    }
    let primal_objective = dot(&canonical.objective, &primal)?;
    let dual_objective = dot(&canonical.b, &dual)?;
    record(
        checks,
        "objective_equality",
        primal_objective == dual_objective,
        format!("规范化原始目标 {primal_objective} = 对偶界 {dual_objective}；精确 gap 为 0。"),
    )?;
    Ok(())
}
