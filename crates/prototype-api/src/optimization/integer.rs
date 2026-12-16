//! A stopped search can still supply a checked incumbent and a global
//! bound. Recompute both on the original model, disregarding solver status.
use super::{
    exclusion, integer_bound, report, AdvancedBundle, Evidence, ExtendedProblem, Model, Problem,
    Rational, VerifiedDetails,
};
use crate::{SolveEnvelope, UnifiedSolveResult};
use serde::{Deserialize, Serialize};
use std::sync::atomic::{AtomicBool, Ordering};

#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct IntegerBound {
    incumbent: Vec<String>,
    prices: Vec<String>,
}

pub(super) fn evidence(model: &Model, value: &SolveEnvelope) -> Option<Evidence> {
    let UnifiedSolveResult::Mip(r) = &value.result else {
        return None;
    };
    let v = value.verification.as_ref()?;
    if !v.accepted || v.claim != "exact_feasible" {
        return None;
    }
    let prices = r.root_prices.as_ref()?;
    let incumbent = r.solution.as_ref()?;
    // Optional proof arithmetic can exceed i128. Preserve the original
    // feasibility witness if this stronger representation is unavailable.
    let upper = integer_bound::bound(model, prices).ok()?;
    let objective = r.objective.as_deref()?.parse::<Rational>().ok()?;
    upper.checked_sub(objective).ok()?;
    Some(Evidence::IntegerBound(IntegerBound {
        incumbent: incumbent.clone(),
        prices: prices.clone(),
    }))
}

fn verify(m: &Model, c: &IntegerBound, cancel: &AtomicBool) -> Result<VerifiedDetails, String> {
    let v = solver_checker::verify_feasible(m, &c.incumbent);
    if !v.accepted {
        return Err(v.message);
    }
    let coefficients = solver_core::parse_vector(&m.objective).map_err(|e| e.to_string())?;
    let point = solver_core::parse_vector(&c.incumbent).map_err(|e| e.to_string())?;
    let objective = solver_core::dot(&coefficients, &point).map_err(|e| e.to_string())?;
    let mut bound = integer_bound::bound(m, &c.prices)?;
    let mut gap = if m.sense == "min" {
        objective.checked_sub(bound)
    } else {
        bound.checked_sub(objective)
    }
    .map_err(|e| e.to_string())?;
    if gap.is_negative() {
        return Err("整数界与可行解矛盾".into());
    }
    if !gap.is_zero() && exclusion::optimal(m, objective, &c.prices, cancel) {
        bound = objective;
        gap = Rational::ZERO;
    }
    let mut verification = if gap.is_zero() {
        report(
            true,
            "exact_integer_optimal",
            "已独立核验整数解并排除所有更优的目标值。",
        )
    } else {
        report(
            true,
            "certified_global_gap",
            "已核验整数解和全局界，搜索提前结束，最优性尚未证明。",
        )
    };
    verification.checks.extend(v.checks);
    Ok(VerifiedDetails {
        verification,
        solution: Some(c.incumbent.clone()),
        objective: Some(objective.to_string()),
        global_bound: Some(bound.to_string()),
        absolute_gap: Some(gap.to_string()),
        routes: None,
    })
}

pub(super) fn replay(b: &AdvancedBundle, cancel: &AtomicBool) -> Result<VerifiedDetails, String> {
    if cancel.load(Ordering::Relaxed) {
        return Err("核验已取消".into());
    }
    if b.schema_version != 3 {
        return Err("不支持的证据版本".into());
    }
    let Evidence::IntegerBound(c) = &b.evidence else {
        return Err("整数证据类型不匹配".into());
    };
    let checked = match &b.problem {
        Problem::Linear(m) => verify(m, c, cancel),
        Problem::Extended(ExtendedProblem::Combinatorial(p)) => verify(&p.reduce()?, c, cancel),
        _ => return Err("整数界证据需要整数规划或固定组合转换".into()),
    };
    if cancel.load(Ordering::Relaxed) {
        return Err("核验已取消".into());
    }
    Ok(checked.unwrap_or_else(|message| VerifiedDetails {
        verification: report(false, "unverified", &message),
        solution: None,
        objective: None,
        global_bound: None,
        absolute_gap: None,
        routes: None,
    }))
}
