//! Small exact, bounded LP prototype. This implementation is not formally verified.
//!
//! All variables in the canonical LP are free; finite bounds become rows of A x <= b.
//! Canonical row order is stable: each original constraint in input order (`le` as-is,
//! `ge` negated, `eq` as-is then negated), followed by each variable's upper bound then
//! lower bound. For minimization the internal objective is negated, so all certificates
//! prove an internal maximization problem. Parsing, canonicalization, and arithmetic
//! are shared with the checker and belong to its trusted computing base (TCB).

mod rational;
pub use rational::Rational;
use serde::{Deserialize, Serialize};
use std::fmt;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum ErrorKind {
    Unsupported,
    ArithmeticLimit,
}

#[derive(Clone, Debug)]
pub struct ModelError {
    pub kind: ErrorKind,
    pub message: String,
}
impl ModelError {
    pub fn unsupported(message: impl Into<String>) -> Self {
        Self {
            kind: ErrorKind::Unsupported,
            message: message.into(),
        }
    }
    pub fn arithmetic(message: impl Into<String>) -> Self {
        Self {
            kind: ErrorKind::ArithmeticLimit,
            message: message.into(),
        }
    }
}
impl fmt::Display for ModelError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(&self.message)
    }
}
impl std::error::Error for ModelError {}

#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Model {
    pub name: String,
    pub sense: String,
    pub variables: Vec<Variable>,
    pub objective: Vec<String>,
    pub constraints: Vec<Constraint>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub objective_unit: Option<String>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub assumptions: Vec<String>,
}
#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Variable {
    pub name: String,
    pub lower: String,
    pub upper: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub unit: Option<String>,
}
#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Constraint {
    pub name: String,
    pub coefficients: Vec<String>,
    pub relation: String,
    pub rhs: String,
}
#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Certificate {
    pub version: u32,
    pub primal: Vec<String>,
    pub dual: Vec<String>,
}
#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CertificateBundle {
    pub schema_version: u32,
    pub model: Model,
    pub certificate: Certificate,
}
#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct SolveResult {
    pub status: String,
    pub message: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub solution: Option<Vec<String>>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub objective: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub certificate: Option<Certificate>,
    pub vertices_checked: usize,
}
#[derive(Clone, Debug)]
pub struct CanonicalModel {
    pub a: Vec<Vec<Rational>>,
    pub b: Vec<Rational>,
    pub objective: Vec<Rational>,
    pub original_objective: Vec<Rational>,
}

/// Validate and normalize without running any optimization algorithm.
pub fn validate_model(model: &Model) -> Result<CanonicalModel, ModelError> {
    let n = model.variables.len();
    if !(1..=4).contains(&n) {
        return Err(ModelError::unsupported("仅支持 1–4 个连续变量。"));
    }
    if model.constraints.len() > 12 {
        return Err(ModelError::unsupported("仅支持最多 12 条原始线性约束。"));
    }
    if model.sense != "max" && model.sense != "min" {
        return Err(ModelError::unsupported("目标方向必须为 max 或 min。"));
    }
    if model.objective.len() != n {
        return Err(ModelError::unsupported("目标系数数量与变量数量不符。"));
    }
    if model.variables.iter().any(|v| v.name.trim().is_empty()) {
        return Err(ModelError::unsupported("变量名称不能为空。"));
    }
    for (i, var) in model.variables.iter().enumerate() {
        if model.variables[..i].iter().any(|v| v.name == var.name) {
            return Err(ModelError::unsupported("变量名称必须唯一。"));
        }
    }
    let original_objective = parse_vector(&model.objective)?;
    let objective = if model.sense == "min" {
        negate(&original_objective)?
    } else {
        original_objective.clone()
    };
    let mut a = Vec::new();
    let mut b = Vec::new();
    for constraint in &model.constraints {
        if constraint.coefficients.len() != n {
            return Err(ModelError::unsupported(format!(
                "约束“{}”的系数数量不符。",
                constraint.name
            )));
        }
        let row = parse_vector(&constraint.coefficients)?;
        let rhs: Rational = constraint.rhs.parse()?;
        match constraint.relation.as_str() {
            "le" => {
                a.push(row);
                b.push(rhs);
            }
            "ge" => {
                a.push(negate(&row)?);
                b.push(rhs.checked_neg()?);
            }
            "eq" => {
                a.push(row.clone());
                b.push(rhs);
                a.push(negate(&row)?);
                b.push(rhs.checked_neg()?);
            }
            _ => return Err(ModelError::unsupported("约束关系必须为 le、ge 或 eq。")),
        }
    }
    for (i, variable) in model.variables.iter().enumerate() {
        let lower: Rational = variable.lower.parse()?;
        let upper: Rational = variable.upper.parse()?;
        let mut row = vec![Rational::ZERO; n];
        row[i] = Rational::ONE;
        a.push(row.clone());
        b.push(upper);
        row[i] = Rational::NEG_ONE;
        a.push(row);
        b.push(lower.checked_neg()?);
    }
    Ok(CanonicalModel {
        a,
        b,
        objective,
        original_objective,
    })
}

pub fn parse_vector(values: &[String]) -> Result<Vec<Rational>, ModelError> {
    values.iter().map(|v| v.parse()).collect()
}
fn negate(values: &[Rational]) -> Result<Vec<Rational>, ModelError> {
    values.iter().map(|v| v.checked_neg()).collect()
}
pub fn dot(left: &[Rational], right: &[Rational]) -> Result<Rational, ModelError> {
    if left.len() != right.len() {
        return Err(ModelError::unsupported("向量长度不一致。"));
    }
    left.iter()
        .zip(right)
        .try_fold(Rational::ZERO, |sum, (a, b)| {
            sum.checked_add(a.checked_mul(*b)?)
        })
}

pub fn solve(model: &Model) -> SolveResult {
    let mut checked = 0;
    match solve_inner(model, &mut checked) {
        Ok(Some((solution, objective, certificate))) => SolveResult {
            status: "optimal_candidate".into(),
            message: "找到精确原始/对偶候选；须由独立 checker 核验后接受最优声明。".into(),
            solution: Some(solution),
            objective: Some(objective),
            certificate: Some(certificate),
            vertices_checked: checked,
        },
        Ok(None) => SolveResult {
            status: "no_feasible_vertex".into(),
            message: "未找到可行顶点；此原型不产生不可行性证书，因此不声明已认证不可行。".into(),
            solution: None,
            objective: None,
            certificate: None,
            vertices_checked: checked,
        },
        Err(error) => SolveResult {
            status: match error.kind {
                ErrorKind::Unsupported => "unsupported",
                ErrorKind::ArithmeticLimit => "arithmetic_limit",
            }
            .into(),
            message: error.message,
            solution: None,
            objective: None,
            certificate: None,
            vertices_checked: checked,
        },
    }
}
type Candidate = (Vec<String>, String, Certificate);
fn solve_inner(model: &Model, checked: &mut usize) -> Result<Option<Candidate>, ModelError> {
    let canonical = validate_model(model)?;
    let n = canonical.objective.len();
    let m = canonical.a.len();
    let mut basis: Vec<usize> = (0..n).collect();
    loop {
        let matrix: Vec<Vec<Rational>> = basis.iter().map(|&i| canonical.a[i].clone()).collect();
        let rhs: Vec<Rational> = basis.iter().map(|&i| canonical.b[i]).collect();
        if let Some(primal) = gaussian(matrix.clone(), rhs)? {
            *checked += 1;
            let mut feasible = true;
            for (row, rhs) in canonical.a.iter().zip(&canonical.b) {
                if dot(row, &primal)?.checked_cmp(*rhs)?.is_gt() {
                    feasible = false;
                    break;
                }
            }
            if feasible {
                let transpose: Vec<Vec<Rational>> = (0..n)
                    .map(|i| (0..n).map(|j| matrix[j][i]).collect())
                    .collect();
                if let Some(multipliers) = gaussian(transpose, canonical.objective.clone())? {
                    if multipliers.iter().all(|y| !y.is_negative()) {
                        let mut dual = vec![Rational::ZERO; m];
                        for (i, value) in basis.iter().zip(multipliers) {
                            dual[*i] = value;
                        }
                        let solution: Vec<String> =
                            primal.iter().map(ToString::to_string).collect();
                        let objective = dot(&canonical.original_objective, &primal)?.to_string();
                        let certificate = Certificate {
                            version: 1,
                            primal: solution.clone(),
                            dual: dual.iter().map(ToString::to_string).collect(),
                        };
                        return Ok(Some((solution, objective, certificate)));
                    }
                }
            }
        }
        let pivot = (0..n).rev().find(|&i| basis[i] < m - n + i);
        match pivot {
            None => break,
            Some(i) => {
                basis[i] += 1;
                for j in i + 1..n {
                    basis[j] = basis[j - 1] + 1;
                }
            }
        }
    }
    Ok(None)
}

fn gaussian(
    mut a: Vec<Vec<Rational>>,
    mut b: Vec<Rational>,
) -> Result<Option<Vec<Rational>>, ModelError> {
    let n = b.len();
    for col in 0..n {
        let Some(pivot) = (col..n).find(|&row| !a[row][col].is_zero()) else {
            return Ok(None);
        };
        a.swap(col, pivot);
        b.swap(col, pivot);
        let divisor = a[col][col];
        for j in col..n {
            a[col][j] = a[col][j].checked_div(divisor)?;
        }
        b[col] = b[col].checked_div(divisor)?;
        for row in 0..n {
            if row == col {
                continue;
            }
            let factor = a[row][col];
            if factor.is_zero() {
                continue;
            }
            for j in col..n {
                a[row][j] = a[row][j].checked_sub(factor.checked_mul(a[col][j])?)?;
            }
            b[row] = b[row].checked_sub(factor.checked_mul(b[col])?)?;
        }
    }
    Ok(Some(b))
}
