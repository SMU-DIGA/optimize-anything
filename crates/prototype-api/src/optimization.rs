//! Automatic dispatch with evidence tied to the original problem, not a solver's
//! description of its own input. Arithmetic and these reductions remain trusted
//! Rust code: certificate acceptance is not a proof of the implementation.
mod combinatorial;
mod exclusion;
mod integer;
mod integer_bound;
pub use integer::IntegerBound;
mod proof;
mod routing;
mod tour;
mod vehicle;
use crate::{Bundle, SolveEnvelope};
pub use combinatorial::{CombinatorialProblem, Item};
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use solver_checker::{Check, Verification};
use solver_core::{Model, Rational, Variable};
use solver_global::{PolynomialConstraint, PolynomialProblem, Term};
use solver_quadratic::QpProblem;
use std::sync::atomic::{AtomicBool, Ordering};
pub use proof::{plan_model, route_family, FileCheck, FileProof, Plan, RouteProof};
pub use tour::TourCertificate;
pub use vehicle::{VehicleCertificate, VehicleRouting};

/// Existing LP/MILP files keep their original JSON shape.
#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(untagged)]
pub enum Problem {
    Linear(Model),
    Extended(ExtendedProblem),
}

#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(
    tag = "kind",
    content = "model",
    rename_all = "snake_case",
    deny_unknown_fields
)]
pub enum ExtendedProblem {
    Quadratic(QpProblem),
    Polynomial(PolynomialProblem),
    Combinatorial(CombinatorialProblem),
}
impl From<Model> for Problem {
    fn from(model: Model) -> Self {
        Self::Linear(model)
    }
}

impl Problem {
    pub fn name(&self) -> &str {
        match self {
            Self::Linear(m) => &m.name,
            Self::Extended(ExtendedProblem::Quadratic(q)) => &q.linear.name,
            Self::Extended(ExtendedProblem::Polynomial(p)) => &p.name,
            Self::Extended(ExtendedProblem::Combinatorial(c)) => c.name(),
        }
    }
    pub fn as_linear(&self) -> Option<&Model> {
        match self {
            Self::Linear(m) => Some(m),
            _ => None,
        }
    }
    pub fn variables(&self) -> Vec<Variable> {
        match self {
            Self::Linear(m) => m.variables.clone(),
            Self::Extended(ExtendedProblem::Quadratic(q)) => q.linear.variables.clone(),
            Self::Extended(ExtendedProblem::Polynomial(p)) => p.variables.clone(),
            Self::Extended(ExtendedProblem::Combinatorial(c)) => c.variables(),
        }
    }
    pub fn constraint_count(&self) -> usize {
        match self {
            Self::Linear(m) => m.constraints.len(),
            Self::Extended(ExtendedProblem::Quadratic(q)) => q.linear.constraints.len(),
            Self::Extended(ExtendedProblem::Polynomial(p)) => p.constraints.len(),
            Self::Extended(ExtendedProblem::Combinatorial(c)) if c.routing() => c.variables().len(),
            Self::Extended(ExtendedProblem::Combinatorial(c)) => {
                c.reduce().map(|m| m.constraints.len()).unwrap_or(0)
            }
        }
    }
    /// Routes and tours that go to the searches with a time limit.
    pub fn is_routing(&self) -> bool {
        matches!(self, Self::Extended(ExtendedProblem::Combinatorial(c)) if c.routing())
    }
    pub fn family(&self) -> &'static str {
        match self {
            Self::Linear(m) if solver_checker::has_discrete(m) => "mixed_integer_linear",
            Self::Linear(_) => "linear_program",
            Self::Extended(ExtendedProblem::Quadratic(_)) => "quadratic",
            Self::Extended(ExtendedProblem::Polynomial(_)) => "bounded_polynomial",
            Self::Extended(ExtendedProblem::Combinatorial(_)) => "combinatorial",
        }
    }
    /// A complete, unambiguous model review; matrices/polynomials stay visible.
    pub fn display_lines(&self) -> Vec<String> {
        let mut lines = vec![format!("{} · {}", self.name(), self.family())];
        if matches!(self, Self::Extended(ExtendedProblem::Quadratic(_))) {
            lines.push("目标 = 1/2 xᵀ Q x + cᵀ x；Q = quadratic，c = linear.objective".into());
        }
        if matches!(self, Self::Extended(ExtendedProblem::Polynomial(_))) {
            lines.push("每项 = coefficient × ∏ xᵢ^powers[i]；所有变量有有限界".into());
        }
        if let Ok(value) = serde_json::to_string_pretty(self) {
            lines.extend(value.lines().map(str::to_owned));
        }
        lines
    }
}

#[derive(Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlanningResponse {
    pub mode: String,
    pub model: Option<Problem>,
    pub questions: Vec<String>,
    pub message: String,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(untagged)]
pub enum EvidenceBundle {
    Legacy(Bundle),
    Advanced(AdvancedBundle),
}
#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AdvancedBundle {
    pub schema_version: u32,
    pub problem: Problem,
    pub evidence: Evidence,
}
#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(
    tag = "type",
    content = "certificate",
    rename_all = "snake_case",
    deny_unknown_fields
)]
pub enum Evidence {
    Quadratic(solver_quadratic::QpCertificate),
    Polynomial(solver_global::GlobalCertificate),
    Feasible(Vec<String>),
    ReducedLinear(Bundle),
    IntegerBound(IntegerBound),
    Tour(TourCertificate),
    VehicleRouting(VehicleCertificate),
    Routes(RouteProof),
}

#[derive(Debug, Serialize)]
pub struct OptimizationResult {
    pub result: Value,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub verification: Option<Verification>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub bundle: Option<EvidenceBundle>,
}

/// Values recomputed by the checker, for release gates comparing actual bounds.
/// A candidate's reported objective or gap is never the authority.
#[derive(Debug, Serialize)]
pub struct VerifiedDetails {
    #[serde(flatten)]
    pub verification: Verification,
    pub solution: Option<Vec<String>>,
    pub objective: Option<String>,
    pub global_bound: Option<String>,
    pub absolute_gap: Option<String>,
    /// Ordered, zero-based stops with the return to depot/city 0 explicit.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub routes: Option<Vec<Vec<usize>>>,
}

pub fn verify_evidence_details(bundle: &EvidenceBundle) -> Result<VerifiedDetails, String> {
    verify_evidence_details_with_cancel(bundle, &AtomicBool::new(false))
}

fn verify_evidence_details_with_cancel(
    bundle: &EvidenceBundle,
    cancel: &AtomicBool,
) -> Result<VerifiedDetails, String> {
    if let EvidenceBundle::Advanced(b) = bundle {
        if matches!(b.evidence, Evidence::IntegerBound(_)) {
            return integer::replay(b, cancel);
        }
        if matches!(
            b.evidence,
            Evidence::Tour(_) | Evidence::VehicleRouting(_) | Evidence::Routes(_)
        ) {
            return routing::replay(b, cancel);
        }
    }
    let verification = verify_evidence_with_cancel(bundle, cancel)?;
    let mut details = VerifiedDetails {
        verification,
        solution: None,
        objective: None,
        global_bound: None,
        absolute_gap: None,
        routes: None,
    };
    if !details.verification.accepted {
        return Ok(details);
    }
    let reduced = match bundle {
        EvidenceBundle::Legacy(b) => Some(b),
        EvidenceBundle::Advanced(AdvancedBundle {
            evidence: Evidence::ReducedLinear(b),
            ..
        }) => Some(b),
        _ => None,
    };
    if let Some(b) = reduced {
        details.solution = b
            .certificate
            .as_ref()
            .map(|c| c.primal.clone())
            .or_else(|| b.mip_certificate.as_ref().and_then(|c| c.incumbent.clone()))
            .or_else(|| b.feasible_solution.clone());
        if let Some(point) = &details.solution {
            details.objective =
                Some(solver_checker::exact_objective(&b.model, point).map_err(|e| e.to_string())?);
        }
    } else if let EvidenceBundle::Advanced(b) = bundle {
        match &b.evidence {
            Evidence::Quadratic(c) => {
                let Problem::Extended(ExtendedProblem::Quadratic(q)) = &b.problem else {
                    unreachable!()
                };
                details.solution = Some(c.primal.clone());
                details.objective = solver_quadratic::verify(q, c).objective;
            }
            Evidence::Polynomial(c) => {
                let v = solver_global::verify_with_cancel(&polynomial(&b.problem)?, c, cancel);
                details.solution = c.incumbent.clone();
                details.objective = v.objective;
                details.global_bound = v.global_bound;
                details.absolute_gap = v.absolute_gap;
            }
            Evidence::Feasible(point) => {
                let v = solver_global::verify_feasible_with_cancel(
                    &polynomial(&b.problem)?,
                    point,
                    cancel,
                );
                details.solution = Some(point.clone());
                details.objective = v.objective;
            }
            Evidence::ReducedLinear(_)
            | Evidence::Tour(_)
            | Evidence::VehicleRouting(_)
            | Evidence::Routes(_)
            | Evidence::IntegerBound(_) => unreachable!(),
        }
    }
    if matches!(
        details.verification.claim.as_str(),
        "exact_optimal" | "exact_integer_optimal" | "exact_convex_quadratic_optimal"
    ) {
        details.global_bound = details.objective.clone();
        details.absolute_gap = Some("0".into());
    }
    if cancel.load(Ordering::Relaxed) {
        return Err("核验已取消".into());
    }
    Ok(details)
}

/// Only the checker can supply the solution and bounds shown to callers.
fn apply_verification(
    result: &mut Value,
    checked: Result<VerifiedDetails, String>,
) -> Verification {
    let rejected = match checked {
        Ok(details) if details.verification.accepted => {
            result["solution"] = json!(details.solution);
            result["objective"] = json!(details.objective);
            result["global_bound"] = json!(details.global_bound);
            result["absolute_gap"] = json!(details.absolute_gap);
            if let Some(routes) = details.routes {
                result["routes"] = json!(routes);
            }
            return details.verification;
        }
        Ok(details) => details.verification,
        Err(error) => report(false, "unverified", &error),
    };
    result["status"] = json!("verification_failed");
    for field in ["solution", "objective", "global_bound", "absolute_gap"] {
        result[field] = Value::Null;
    }
    rejected
}

impl From<SolveEnvelope> for OptimizationResult {
    fn from(value: SolveEnvelope) -> Self {
        let mut output = Self {
            result: serde_json::to_value(value.result).expect("serialize result"),
            verification: value.verification,
            bundle: value.bundle.map(EvidenceBundle::Legacy),
        };
        if let Some(bundle) = &output.bundle {
            output.verification = Some(apply_verification(
                &mut output.result,
                verify_evidence_details(bundle),
            ));
        }
        output
    }
}

pub fn validate_problem(problem: &Problem) -> Result<(), String> {
    match problem {
        Problem::Linear(m) => crate::validate_model_input(m),
        Problem::Extended(ExtendedProblem::Quadratic(q)) => {
            crate::validate_model_input(&q.linear)?;
            let n = q.linear.variables.len();
            if n > 8 || q.quadratic.len() != n || q.quadratic.iter().any(|r| r.len() != n) {
                return Err("二次模型需要 1–8 个变量和匹配的方阵 Q".into());
            }
            for i in 0..n {
                for j in 0..n {
                    if rat(&q.quadratic[i][j])? != rat(&q.quadratic[j][i])? {
                        return Err("Q 必须是对称矩阵".into());
                    }
                }
            }
            // This also validates the exact conversion used by the fallback/checker.
            solver_global::validate_problem(&quadratic_polynomial(q)?)
        }
        Problem::Extended(ExtendedProblem::Polynomial(p)) => solver_global::validate_problem(p),
        Problem::Extended(ExtendedProblem::Combinatorial(c)) => c.validate(),
    }
}

pub fn solve_problem(problem: &Problem) -> OptimizationResult {
    solve_problem_with_cancellation(problem, None)
}
pub fn solve_problem_with_cancellation(
    problem: &Problem,
    cancel: Option<&AtomicBool>,
) -> OptimizationResult {
    solve_problem_within(problem, cancel, ROUTE_SECONDS)
}

/// Seconds for routes and tours unless the user sets another limit.
pub const ROUTE_SECONDS: f64 = 10.0;

/// `seconds` limits the search for routes and tours. Other models have limits of their own.
pub fn solve_problem_within(
    problem: &Problem,
    cancel: Option<&AtomicBool>,
    seconds: f64,
) -> OptimizationResult {
    if let Err(error) = validate_problem(problem) {
        return unresolved("unsupported", &error);
    }
    let never = AtomicBool::new(false);
    let cancel = cancel.unwrap_or(&never);
    if cancel.load(Ordering::Relaxed) {
        return unresolved("cancelled", "求解已取消");
    }
    match problem {
        Problem::Linear(m) => {
            let value = crate::solve_model_with_cancellation(m, None, Some(cancel));
            if cancel.load(Ordering::Relaxed) {
                return unresolved("cancelled", "求解已取消");
            }
            if let Some(proof) = integer::evidence(m, &value) {
                let result = serde_json::to_value(&value.result).expect("serialize MILP");
                return finish(problem, result, Some(proof), cancel);
            }
            let output = value.into();
            if cancel.load(Ordering::Relaxed) {
                return unresolved("cancelled", "求解已取消");
            }
            output
        }
        Problem::Extended(ExtendedProblem::Combinatorial(c)) => {
            if c.routing() {
                return routing::solve(problem, c, cancel, seconds);
            }
            let reduced = c.reduce().expect("validated reduction");
            let value = crate::solve_model_with_cancellation(&reduced, None, Some(cancel));
            let result = serde_json::to_value(&value.result).expect("serialize result");
            if let Some(proof) = integer::evidence(&reduced, &value) {
                return finish(problem, result, Some(proof), cancel);
            }
            finish(
                problem,
                result,
                value.bundle.map(Evidence::ReducedLinear),
                cancel,
            )
        }
        Problem::Extended(ExtendedProblem::Quadratic(q)) => {
            if !solver_checker::has_discrete(&q.linear) {
                let value = solver_quadratic::solve_with_options_and_cancellation(
                    q,
                    &Default::default(),
                    Some(cancel),
                );
                if let Some(cert) = value.certificate.clone() {
                    let output = finish(
                        problem,
                        serde_json::to_value(value).expect("serialize QP"),
                        Some(Evidence::Quadratic(cert)),
                        cancel,
                    );
                    // A checker failure is not a reason to hide the failure behind another solver.
                    return output;
                }
                if cancel.load(Ordering::Relaxed) {
                    return unresolved("cancelled", "求解已取消");
                }
            }
            global(
                problem,
                &quadratic_polynomial(q).expect("validated conversion"),
                cancel,
            )
        }
        Problem::Extended(ExtendedProblem::Polynomial(p)) => global(problem, p, cancel),
    }
}

fn global(
    original: &Problem,
    polynomial: &PolynomialProblem,
    cancel: &AtomicBool,
) -> OptimizationResult {
    let value = solver_global::solve(polynomial, &Default::default(), cancel);
    if cancel.load(Ordering::Relaxed) {
        return unresolved("cancelled", "求解已取消");
    }
    let evidence = value
        .certificate
        .clone()
        .map(Evidence::Polynomial)
        .or_else(|| value.solution.clone().map(Evidence::Feasible));
    let mut result = serde_json::to_value(&value).expect("serialize polynomial");
    result["algorithm"] = json!("exact_interval_branch_and_bound");
    // Top-level verification is authoritative, and recomputes from original input.
    result.as_object_mut().unwrap().remove("verification");
    finish(original, result, evidence, cancel)
}

fn finish(
    problem: &Problem,
    mut result: Value,
    evidence: Option<Evidence>,
    cancel: &AtomicBool,
) -> OptimizationResult {
    if cancel.load(Ordering::Relaxed) {
        return unresolved("cancelled", "求解已取消");
    }
    result["family"] = json!(problem.family());
    let bundle = evidence.map(|evidence| {
        EvidenceBundle::Advanced(AdvancedBundle {
            schema_version: 3,
            problem: problem.clone(),
            evidence,
        })
    });
    let verification = bundle
        .as_ref()
        .map(|b| apply_verification(&mut result, verify_evidence_details_with_cancel(b, cancel)));
    if let Some(v) = verification.as_ref().filter(|v| v.accepted) {
        result["status"] = json!(match v.claim.as_str() {
            "exact_optimal" | "exact_integer_optimal" | "exact_convex_quadratic_optimal" =>
                "optimal",
            "exact_infeasible" | "exact_integer_infeasible" => "infeasible",
            "certified_global_gap" => "proven_gap",
            "exact_feasible" => "feasible",
            _ => "unknown",
        });
        result["message"] = json!(v.message);
    }
    if cancel.load(Ordering::Relaxed) {
        return unresolved("cancelled", "求解已取消");
    }
    OptimizationResult {
        result,
        verification,
        bundle,
    }
}
fn unresolved(status: &str, message: &str) -> OptimizationResult {
    OptimizationResult {
        result: json!({"status":status,"message":message}),
        verification: None,
        bundle: None,
    }
}

pub fn verify_evidence(bundle: &EvidenceBundle) -> Result<Verification, String> {
    verify_evidence_with_cancel(bundle, &AtomicBool::new(false))
}

fn verify_evidence_with_cancel(
    bundle: &EvidenceBundle,
    cancel: &AtomicBool,
) -> Result<Verification, String> {
    if cancel.load(Ordering::Relaxed) {
        return Err("核验已取消".into());
    }
    let b = match bundle {
        EvidenceBundle::Legacy(b) => return crate::verify_bundle(b),
        EvidenceBundle::Advanced(b) => b,
    };
    if matches!(b.evidence, Evidence::IntegerBound(_)) {
        return integer::replay(b, cancel).map(|v| v.verification);
    }
    if matches!(
            b.evidence,
            Evidence::Tour(_) | Evidence::VehicleRouting(_) | Evidence::Routes(_)
        ) {
        return routing::replay(b, cancel).map(|v| v.verification);
    }
    if b.schema_version != 3 {
        return Err("不支持的证据版本".into());
    }
    validate_problem(&b.problem)?;
    match (&b.problem, &b.evidence) {
        (Problem::Extended(ExtendedProblem::Quadratic(q)), Evidence::Quadratic(c)) => {
            let v = solver_quadratic::verify(q, c);
            Ok(report(v.accepted, &v.claim, &v.message))
        }
        (Problem::Extended(ExtendedProblem::Combinatorial(c)), Evidence::ReducedLinear(proof)) => {
            let expected = c.reduce()?;
            if serde_json::to_value(expected).map_err(|e| e.to_string())?
                != serde_json::to_value(&proof.model).map_err(|e| e.to_string())?
            {
                return Err("证据中的线性模型不等于原始组合问题的固定转换".into());
            }
            let mut v = crate::verify_bundle(proof)?;
            v.checks.insert(
                0,
                Check {
                    name: "original_problem_reduction".into(),
                    passed: true,
                    detail: "从原始组合问题重新生成全部系数、变量类型和约束，并逐字段匹配".into(),
                },
            );
            Ok(v)
        }
        (_, Evidence::Polynomial(c)) => {
            let p = polynomial(&b.problem)?;
            let v = solver_global::verify_with_cancel(&p, c, cancel);
            Ok(report(v.accepted, &v.claim, &v.message))
        }
        (_, Evidence::Feasible(point)) => {
            let p = polynomial(&b.problem)?;
            let v = solver_global::verify_feasible_with_cancel(&p, point, cancel);
            Ok(report(v.accepted, &v.claim, &v.message))
        }
        _ => Err("证据类型与原始问题不匹配".into()),
    }
}
fn report(accepted: bool, claim: &str, message: &str) -> Verification {
    Verification {
        accepted,
        claim: claim.into(),
        message: message.into(),
        checks: vec![Check {
            name: "independent_exact_certificate_check".into(),
            passed: accepted,
            detail: message.into(),
        }],
        kernel_formally_verified: false,
    }
}
fn polynomial(problem: &Problem) -> Result<PolynomialProblem, String> {
    match problem {
        Problem::Extended(ExtendedProblem::Quadratic(q)) => quadratic_polynomial(q),
        Problem::Extended(ExtendedProblem::Polynomial(p)) => Ok(p.clone()),
        _ => Err("该证据需要二次或多项式原始问题".into()),
    }
}
fn rat(value: &str) -> Result<Rational, String> {
    value.parse::<Rational>().map_err(|e| e.to_string())
}

/// Exactly expands 1/2 x^T Q x + c^T x. Used independently on solve and replay.
fn quadratic_polynomial(q: &QpProblem) -> Result<PolynomialProblem, String> {
    let n = q.linear.variables.len();
    let linear_terms = |coefficients: &[String]| -> Vec<Term> {
        coefficients
            .iter()
            .enumerate()
            .map(|(i, c)| {
                let mut powers = vec![0; n];
                powers[i] = 1;
                Term {
                    coefficient: c.clone(),
                    powers,
                }
            })
            .collect()
    };
    let mut objective = linear_terms(&q.linear.objective);
    let two = rat("2")?;
    for i in 0..n {
        for j in i..n {
            let coefficient = if i == j {
                rat(&q.quadratic[i][j])?
                    .checked_div(two)
                    .map_err(|e| e.to_string())?
            } else {
                rat(&q.quadratic[i][j])?
            };
            if coefficient.is_zero() {
                continue;
            }
            let mut powers = vec![0; n];
            powers[i] += 1;
            powers[j] += 1;
            objective.push(Term {
                coefficient: coefficient.to_string(),
                powers,
            });
        }
    }
    Ok(PolynomialProblem {
        name: q.linear.name.clone(),
        sense: q.linear.sense.clone(),
        variables: q.linear.variables.clone(),
        objective,
        constraints: q
            .linear
            .constraints
            .iter()
            .map(|c| PolynomialConstraint {
                name: c.name.clone(),
                polynomial: linear_terms(&c.coefficients),
                relation: c.relation.clone(),
                rhs: c.rhs.clone(),
            })
            .collect(),
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn final_evidence_controls_status_values_and_cancellation() {
        let problem: Problem =
            serde_json::from_str(include_str!("../../../examples/nonconvex.json")).unwrap();
        let fake = json!({"status":"optimal", "message":"globally proved", "solution":["999"],
            "objective":"999", "global_bound":"999", "absolute_gap":"0"});
        let checked = finish(
            &problem,
            fake.clone(),
            Some(Evidence::Feasible(vec!["0".into()])),
            &AtomicBool::new(false),
        );
        assert_eq!(checked.result["status"], "feasible");
        assert_eq!(checked.result["objective"], "0");
        assert_eq!(checked.result["solution"], json!(["0"]));
        assert!(checked.result["global_bound"].is_null());
        assert!(checked.result["absolute_gap"].is_null());
        assert_eq!(checked.verification.unwrap().claim, "exact_feasible");
        let cancelled = finish(
            &problem,
            fake,
            Some(Evidence::Feasible(vec!["0".into()])),
            &AtomicBool::new(true),
        );
        assert_eq!(cancelled.result["status"], "cancelled");
        assert!(cancelled.bundle.is_none());
        assert!(cancelled.verification.is_none());
    }
}
