//! Verification uses no active-set search, factorization or Gaussian elimination.
use crate::model::{objective, prepare};
use crate::{QpCertificate, QpProblem, VerificationReport};
use solver_core::{dot, parse_vector, ModelError, Rational};

pub fn verify(problem: &QpProblem, certificate: &QpCertificate) -> VerificationReport {
    match check(problem, certificate) {
        Ok(value) => VerificationReport {
            accepted: true,
            claim: "exact_convex_quadratic_optimal".into(),
            message: "已用精确有理数核验 PSD 分解、原始可行性、对偶非负性、驻点与互补条件。".into(),
            objective: Some(value.to_string()),
            kernel_formally_verified: false,
        },
        Err(error) => VerificationReport {
            accepted: false,
            claim: "none".into(),
            message: error.to_string(),
            objective: None,
            kernel_formally_verified: false,
        },
    }
}

pub(crate) fn check(
    problem: &QpProblem,
    certificate: &QpCertificate,
) -> Result<Rational, ModelError> {
    if certificate.version != 1 {
        return Err(ModelError::unsupported("不支持的 QP 证书版本。"));
    }
    let model = prepare(problem)?;
    let n = model.gradient.len();
    let m = model.linear.b.len();
    if certificate.primal.len() != n
        || certificate.dual.len() != m
        || certificate.psd.lower.len() != n
        || certificate.psd.diagonal.len() != n
        || certificate.psd.lower.iter().any(|row| row.len() != n)
    {
        return Err(ModelError::unsupported("QP 证书向量或矩阵维度错误。"));
    }
    let x = parse_vector(&certificate.primal)?;
    let dual = parse_vector(&certificate.dual)?;
    let d = parse_vector(&certificate.psd.diagonal)?;
    let l = certificate
        .psd
        .lower
        .iter()
        .map(|row| parse_vector(row))
        .collect::<Result<Vec<_>, _>>()?;
    // Check the supplied identity directly; the factorization algorithm is not trusted.
    for i in 0..n {
        if d[i].is_negative() || l[i][i] != Rational::ONE {
            return Err(ModelError::unsupported(
                "PSD 证书要求 D 非负且 L 的对角元为 1。",
            ));
        }
        for j in i + 1..n {
            if !l[i][j].is_zero() {
                return Err(ModelError::unsupported("PSD 证书的 L 必须为下三角矩阵。"));
            }
        }
        for j in 0..n {
            let mut reconstructed = Rational::ZERO;
            for k in 0..n {
                reconstructed =
                    reconstructed.checked_add(l[i][k].checked_mul(d[k])?.checked_mul(l[j][k])?)?;
            }
            if reconstructed != model.hessian[i][j] {
                return Err(ModelError::unsupported("PSD 分解不匹配原始目标 Hessian。"));
            }
        }
    }
    for i in 0..m {
        if dual[i].is_negative() {
            return Err(ModelError::unsupported("QP 对偶乘子必须非负。"));
        }
        let slack = model.linear.b[i].checked_sub(dot(&model.linear.a[i], &x)?)?;
        if slack.is_negative() {
            return Err(ModelError::unsupported("QP 候选违反原始线性约束或上下界。"));
        }
        if !dual[i].checked_mul(slack)?.is_zero() {
            return Err(ModelError::unsupported("QP 候选不满足互补条件。"));
        }
    }
    for j in 0..n {
        let mut stationarity = dot(&model.hessian[j], &x)?.checked_add(model.gradient[j])?;
        for i in 0..m {
            stationarity = stationarity.checked_add(model.linear.a[i][j].checked_mul(dual[i])?)?;
        }
        if !stationarity.is_zero() {
            return Err(ModelError::unsupported("QP 候选不满足精确 KKT 驻点方程。"));
        }
    }
    objective(&model, &x)
}
