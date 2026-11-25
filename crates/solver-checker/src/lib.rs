//! Independent exact LP certificate checks; does not call the solver or elimination.
//! Shared model parsing, canonicalization and checked arithmetic remain in the TCB.
//! There is currently no machine-checked proof of this Rust checker implementation.
use serde::{Deserialize, Serialize};
use solver_core::{
    dot, parse_vector, validate_model, Certificate, InfeasibilityCertificate, Model, ModelError,
    Rational,
};

mod mip;
pub use mip::{verify_mip, CertificateBundle, MipCertificate, MipNode, MAX_PROOF_NODES};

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
    let result = verify_inner(model, certificate, &mut checks)
        .and_then(|()| check_integrality(model, &parse_vector(&certificate.primal)?, &mut checks));
    finish(result, checks, if has_discrete(model) {"exact_integer_optimal"}else{"exact_optimal"},
        "独立精确算术核验通过：原始可行、整数性（如适用）、对偶可行且目标相等。checker 实现尚未形式化证明。")
}

/// Internal LP-bound check. This explicitly certifies only the continuous relaxation.
pub fn verify_lp_relaxation(model: &Model, certificate: &Certificate) -> Verification {
    let mut checks = Vec::new();
    let result = verify_inner(model, certificate, &mut checks);
    finish(
        result,
        checks,
        "exact_lp_relaxation_optimal",
        "只核验连续松弛的精确最优性；不据此声明整数问题最优。",
    )
}

pub fn has_discrete(model: &Model) -> bool {
    model.variables.iter().any(|v| v.kind != "continuous")
}

fn finish(
    result: Result<(), ModelError>,
    checks: Vec<Check>,
    claim: &str,
    message: &str,
) -> Verification {
    match result {
        Ok(()) => Verification {
            accepted: true,
            claim: claim.into(),
            message: message.into(),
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

pub fn verify_feasible(model: &Model, solution: &[String]) -> Verification {
    let mut checks = Vec::new();
    let result = check_feasible(model, solution, &mut checks);
    finish(
        result,
        checks,
        "exact_feasible",
        "已精确核验原模型可行性与整数性；没有证明最优，checker 实现尚未形式化证明。",
    )
}

fn check_feasible(
    model: &Model,
    solution: &[String],
    checks: &mut Vec<Check>,
) -> Result<(), ModelError> {
    let canonical = validate_model(model)?;
    record(
        checks,
        "primal_dimensions",
        solution.len() == model.variables.len(),
        "解的维度须与变量数一致。".into(),
    )?;
    let primal = parse_vector(solution)?;
    for (i, (row, rhs)) in canonical.a.iter().zip(&canonical.b).enumerate() {
        let value = dot(row, &primal)?;
        record(
            checks,
            &format!("primal_row_{i}"),
            !value.checked_cmp(*rhs)?.is_gt(),
            format!("规范化约束 {i}：{value} ≤ {rhs}"),
        )?;
    }
    check_integrality(model, &primal, checks)
}

fn check_integrality(
    model: &Model,
    primal: &[Rational],
    checks: &mut Vec<Check>,
) -> Result<(), ModelError> {
    for (i, (var, value)) in model.variables.iter().zip(primal).enumerate() {
        if var.kind != "continuous" {
            let valid = value.is_integer()
                && (var.kind != "binary" || *value == Rational::ZERO || *value == Rational::ONE);
            record(
                checks,
                &format!("integrality_{i}"),
                valid,
                format!(
                    "变量 {} 的值 {value} 必须符合 {} 类型。",
                    var.name, var.kind
                ),
            )?;
        }
    }
    Ok(())
}

pub fn verify_infeasibility(model: &Model, certificate: &InfeasibilityCertificate) -> Verification {
    let mut checks = Vec::new();
    let result = check_farkas(model, certificate, &mut checks);
    finish(
        result,
        checks,
        if has_discrete(model) {
            "exact_integer_infeasible"
        } else {
            "exact_infeasible"
        },
        "精确 Farkas 矛盾证书核验通过；没有满足全部约束的解。checker 实现尚未形式化证明。",
    )
}

fn check_farkas(
    model: &Model,
    certificate: &InfeasibilityCertificate,
    checks: &mut Vec<Check>,
) -> Result<(), ModelError> {
    let canonical = validate_model(model)?;
    record(
        checks,
        "farkas_version",
        certificate.version == 1,
        "Farkas 证书版本必须为 1。".into(),
    )?;
    record(
        checks,
        "farkas_dimensions",
        certificate.dual.len() == canonical.b.len(),
        "Farkas 乘子维度必须等于规范化约束数。".into(),
    )?;
    let dual = parse_vector(&certificate.dual)?;
    for (i, value) in dual.iter().enumerate() {
        record(
            checks,
            &format!("farkas_nonnegative_{i}"),
            !value.is_negative(),
            format!("Farkas 乘子 {i}: {value} ≥ 0"),
        )?;
    }
    for j in 0..canonical.objective.len() {
        let mut sum = Rational::ZERO;
        for (row, y) in canonical.a.iter().zip(&dual) {
            sum = sum.checked_add(row[j].checked_mul(*y)?)?;
        }
        record(
            checks,
            &format!("farkas_column_{j}"),
            sum.is_zero(),
            format!("Aᵀy 第 {j} 项 = {sum}，必须为 0。"),
        )?;
    }
    let contradiction = dot(&canonical.b, &dual)?;
    record(
        checks,
        "farkas_contradiction",
        contradiction.is_negative(),
        format!("bᵀy = {contradiction} < 0，故可行假设推出矛盾。"),
    )
}

pub fn verify_bundle(bundle: &CertificateBundle) -> Result<Verification, String> {
    let count = usize::from(bundle.certificate.is_some())
        + usize::from(bundle.infeasibility_certificate.is_some())
        + usize::from(bundle.mip_certificate.is_some())
        + usize::from(bundle.feasible_solution.is_some());
    if count != 1 {
        return Err("证书包必须且只能包含一种证据。".into());
    }
    if bundle.schema_version != 1 && bundle.schema_version != 2 {
        return Err("证书包只支持 schema_version=1 或 2。".into());
    }
    if bundle.schema_version == 1 && bundle.certificate.is_none() {
        return Err("旧版 v1 证书包只支持 LP 原始/对偶证书。".into());
    }
    if let Some(certificate) = &bundle.certificate {
        return Ok(verify(&bundle.model, certificate));
    }
    if let Some(certificate) = &bundle.infeasibility_certificate {
        return Ok(verify_infeasibility(&bundle.model, certificate));
    }
    if let Some(certificate) = &bundle.mip_certificate {
        return Ok(verify_mip(&bundle.model, certificate));
    }
    Ok(verify_feasible(
        &bundle.model,
        bundle.feasible_solution.as_ref().unwrap(),
    ))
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
