//! Small exact, bounded LP prototype. This implementation is not formally verified.
//!
//! All variables in the canonical LP are free; finite bounds become rows of A x <= b.
//! Canonical row order is stable: each original constraint in input order (`le` as-is,
//! `ge` negated, `eq` as-is then negated), followed by each variable's upper bound then
//! lower bound. For minimization the internal objective is negated, so all certificates
//! prove an internal maximization problem. Parsing, canonicalization, and arithmetic
//! are shared with the checker and belong to its trusted computing base (TCB).

mod rational;
mod simplex;
pub use rational::Rational;
use serde::{Deserialize, Serialize};
use std::fmt;
use std::sync::atomic::AtomicBool;

pub const MAX_VARIABLES: usize = 64;
pub const MAX_CONSTRAINTS: usize = 128;
pub const DEFAULT_LP_ITERATIONS: usize = 10_000;

/// Experimental entering-variable policies. Production calls retain Bland.
/// Every policy produces candidate certificates that still require verification.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub enum PivotRule {
    #[default]
    Bland,
    /// Largest positive reduced cost; repeated bases permanently switch to Bland
    /// for the current phase. Ratio ties always use Bland's leaving rule.
    Dantzig,
}

fn continuous_kind() -> String {
    "continuous".into()
}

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
    #[serde(default = "continuous_kind")]
    pub kind: String,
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
/// Farkas multipliers for the original canonical Ax <= b with free x.
/// A valid certificate has y >= 0, A^T y = 0 and b^T y < 0.
#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct InfeasibilityCertificate {
    pub version: u32,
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
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub infeasibility_certificate: Option<InfeasibilityCertificate>,
    #[serde(default)]
    pub algorithm: String,
    #[serde(default)]
    pub iterations: usize,
    /// Deprecated compatibility field; simplex does not enumerate vertices.
    #[serde(default)]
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
    if !(1..=MAX_VARIABLES).contains(&n) {
        return Err(ModelError::unsupported(format!(
            "仅支持 1–{MAX_VARIABLES} 个变量。"
        )));
    }
    if model.constraints.len() > MAX_CONSTRAINTS {
        return Err(ModelError::unsupported(format!(
            "仅支持最多 {MAX_CONSTRAINTS} 条原始线性约束。"
        )));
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
        if !matches!(var.kind.as_str(), "continuous" | "integer" | "binary") {
            return Err(ModelError::unsupported(
                "变量 kind 必须为 continuous、integer 或 binary。",
            ));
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
        if variable.kind == "binary"
            && (lower.checked_cmp(Rational::ZERO)?.is_lt()
                || lower.checked_cmp(Rational::ONE)?.is_gt()
                || upper.checked_cmp(Rational::ZERO)?.is_lt()
                || upper.checked_cmp(Rational::ONE)?.is_gt())
        {
            return Err(ModelError::unsupported(
                "binary 变量必须显式提供位于 [0,1] 内的上下界；不会截断或取整。",
            ));
        }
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

/// Solve the continuous LP relaxation. Integer/binary kinds are retained in the
/// model but integrality is deliberately enforced by the separate MIP layer.
pub fn solve_lp(model: &Model) -> SolveResult {
    solve_lp_with_limit(model, DEFAULT_LP_ITERATIONS)
}

/// Explicit pivot budget, shared across Phase I, artificial cleanup, and Phase II.
pub fn solve_lp_with_limit(model: &Model, max_iterations: usize) -> SolveResult {
    solve_lp_with_rule(model, max_iterations, PivotRule::Bland)
}

/// Development entry point for comparing exact pivot policies. This does not
/// change model semantics, certificate requirements, or the shared pivot budget.
pub fn solve_lp_with_rule(model: &Model, max_iterations: usize, rule: PivotRule) -> SolveResult {
    solve_lp_with_rule_and_cancellation(model, max_iterations, rule, None)
}

/// Solve with Bland's rule and an optional cross-thread cancellation flag.
/// A flag set to true stops at the next iteration boundary and returns `cancelled`
/// without a candidate certificate. Keep the flag set until the call returns.
pub fn solve_lp_with_limit_and_cancellation(
    model: &Model,
    max_iterations: usize,
    cancellation: Option<&AtomicBool>,
) -> SolveResult {
    solve_lp_with_rule_and_cancellation(model, max_iterations, PivotRule::Bland, cancellation)
}

/// Cancellable version of the development pivot-policy entry point.
/// Cancellation does not change the pivot policy or reset the shared budget.
pub fn solve_lp_with_rule_and_cancellation(
    model: &Model,
    max_iterations: usize,
    rule: PivotRule,
    cancellation: Option<&AtomicBool>,
) -> SolveResult {
    simplex::solve(model, max_iterations, rule, cancellation)
}

/// Compatibility alias; this crate solves an LP relaxation, not a mixed integer LP.
pub fn solve(model: &Model) -> SolveResult {
    solve_lp(model)
}
