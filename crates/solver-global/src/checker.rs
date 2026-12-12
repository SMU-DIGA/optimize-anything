//! Separate certificate traversal: never calls or trusts the search procedure.
use crate::interval::{self, Bounds, Budget, Calc, Interval};
use crate::{
    GlobalCertificate, GlobalNode, GlobalVerification, PolynomialProblem, MAX_DEPTH, MAX_NODES,
};
use solver_core::Rational;
use std::sync::atomic::AtomicBool;

fn rejected(error: impl std::fmt::Display) -> GlobalVerification {
    GlobalVerification {
        accepted: false,
        claim: "unverified".into(),
        message: error.to_string(),
        objective: None,
        global_bound: None,
        absolute_gap: None,
        kernel_formally_verified: false,
    }
}

pub fn verify(problem: &PolynomialProblem, certificate: &GlobalCertificate) -> GlobalVerification {
    verify_with_cancel(problem, certificate, &AtomicBool::new(false))
}

pub fn verify_with_cancel(
    problem: &PolynomialProblem,
    certificate: &GlobalCertificate,
    cancel: &AtomicBool,
) -> GlobalVerification {
    match check_tree(problem, certificate, &mut Budget::new(cancel)) {
        Ok(report) => report,
        Err(error) => rejected(error),
    }
}

pub fn verify_feasible(problem: &PolynomialProblem, point: &[String]) -> GlobalVerification {
    verify_feasible_with_cancel(problem, point, &AtomicBool::new(false))
}

pub fn verify_feasible_with_cancel(
    problem: &PolynomialProblem,
    point: &[String],
    cancel: &AtomicBool,
) -> GlobalVerification {
    let mut budget = Budget::new(cancel);
    let check = (|| -> Calc<GlobalVerification> {
        budget.spend(0)?;
        let parsed = interval::parse(problem)?;
        if point.len() != parsed.bounds.len() {
            return Err(interval::invalid("候选解维度不符。"));
        }
        let point: Vec<Rational> = point
            .iter()
            .map(|v| interval::number(v))
            .collect::<Calc<_>>()?;
        if !interval::feasible(&parsed, &point, &mut budget)? {
            return Err(interval::invalid("候选解不满足边界、整数性或多项式约束。"));
        }
        Ok(GlobalVerification {
            accepted: true,
            claim: "exact_feasible".into(),
            message: "已用精确算术核验候选解；没有全局最优结论。Rust checker 尚未形式化证明。"
                .into(),
            objective: Some(interval::point_objective(&parsed, &point, &mut budget)?.to_string()),
            global_bound: None,
            absolute_gap: None,
            kernel_formally_verified: false,
        })
    })();
    check.unwrap_or_else(rejected)
}

fn check_tree(
    problem: &PolynomialProblem,
    certificate: &GlobalCertificate,
    budget: &mut Budget<'_>,
) -> Calc<GlobalVerification> {
    budget.spend(0)?;
    if certificate.version != 1
        || certificate.nodes.is_empty()
        || certificate.nodes.len() > MAX_NODES
    {
        return Err(interval::invalid("区间证书版本须为 1，树节点须为 1–4095。"));
    }
    let parsed = interval::parse(problem)?;
    let epsilon = interval::epsilon(&certificate.epsilon)?;
    let objective = if let Some(point) = &certificate.incumbent {
        if point.len() != parsed.bounds.len() {
            return Err(interval::invalid("incumbent 维度不符。"));
        }
        let point: Vec<Rational> = point
            .iter()
            .map(|v| interval::number(v))
            .collect::<Calc<_>>()?;
        if !interval::feasible(&parsed, &point, budget)? {
            return Err(interval::invalid("incumbent 并非原问题的精确可行解。"));
        }
        Some(interval::point_objective(&parsed, &point, budget)?)
    } else {
        None
    };
    let internal_objective = objective
        .map(|value| {
            if parsed.minimize {
                value.checked_neg().map_err(interval::Failure::from)
            } else {
                Ok(value)
            }
        })
        .transpose()?;
    let cutoff = internal_objective
        .map(|value| value.checked_add(epsilon).map_err(interval::Failure::from))
        .transpose()?;
    let mut seen = vec![false; certificate.nodes.len()];
    let mut pending: Vec<(usize, Bounds, usize)> = vec![(0, parsed.bounds.clone(), 0)];
    let mut global_upper: Option<Rational> = None;
    while let Some((index, bounds, depth)) = pending.pop() {
        budget.spend(1)?;
        if depth > MAX_DEPTH || index >= certificate.nodes.len() || seen[index] {
            return Err(interval::invalid(
                "证书树有越界、循环、共享子树或深度超限。",
            ));
        }
        seen[index] = true;
        let is_empty = interval::empty(&bounds)?;
        match &certificate.nodes[index] {
            GlobalNode::Empty {} => {
                if !is_empty {
                    return Err(interval::invalid("Empty 叶节点对应的区域并不为空。"));
                }
            }
            GlobalNode::Infeasible { constraint } => {
                if is_empty {
                    return Err(interval::invalid("空区域必须使用 Empty 叶节点。"));
                }
                let constraint = parsed
                    .constraints
                    .get(*constraint)
                    .ok_or_else(|| interval::invalid("矛盾叶节点的约束索引越界。"))?;
                if !interval::impossible(constraint, &bounds, budget)? {
                    return Err(interval::invalid("区间未能严格证明该约束矛盾。"));
                }
            }
            GlobalNode::Bound {} => {
                if is_empty {
                    return Err(interval::invalid("空区域必须使用 Empty 叶节点。"));
                }
                let cutoff = cutoff.ok_or_else(|| {
                    interval::invalid("无可行 incumbent 时不得使用 Bound 叶节点。")
                })?;
                let upper = interval::objective_upper(&parsed, &bounds, budget)?;
                if !interval::le(upper, cutoff)? {
                    return Err(interval::invalid(
                        "叶节点的精确全局界不满足 incumbent + epsilon。",
                    ));
                }
                global_upper = Some(match global_upper {
                    Some(previous) => interval::max(previous, upper)?,
                    None => upper,
                });
            }
            GlobalNode::Split {
                variable,
                at,
                left,
                right,
            } => {
                if is_empty || *variable >= bounds.len() || left == right {
                    return Err(interval::invalid("分支变量、子节点或父区域无效。"));
                }
                let at = interval::number(at)?;
                let parent = bounds[*variable];
                let mut left_box = bounds.clone();
                let mut right_box = bounds;
                if parsed.discrete[*variable] {
                    if !at.is_integer()
                        || !interval::le(parent.lo, at)?
                        || !interval::lt(at, parent.hi)?
                    {
                        return Err(interval::invalid(
                            "整数分支切点须为区域内整数，并保留两侧取值。",
                        ));
                    }
                    left_box[*variable] = Interval {
                        lo: parent.lo,
                        hi: at,
                    };
                    right_box[*variable] = Interval {
                        lo: at.checked_add(Rational::ONE)?,
                        hi: parent.hi,
                    };
                } else {
                    if !interval::lt(parent.lo, at)? || !interval::lt(at, parent.hi)? {
                        return Err(interval::invalid("连续分支切点必须严格位于父区间内部。"));
                    }
                    // Both children include the cut: no missing real or rational point.
                    left_box[*variable] = Interval {
                        lo: parent.lo,
                        hi: at,
                    };
                    right_box[*variable] = Interval {
                        lo: at,
                        hi: parent.hi,
                    };
                }
                pending.push((*right, right_box, depth + 1));
                pending.push((*left, left_box, depth + 1));
            }
        }
    }
    if seen.iter().any(|seen| !seen) {
        return Err(interval::invalid("证书含有不属于根树的孤立节点。"));
    }
    let Some(objective) = objective else {
        return Ok(GlobalVerification {
            accepted: true, claim: "exact_infeasible".into(),
            message: "完整分支覆盖全部有界定义域，每个叶节点均为空或有精确区间矛盾。Rust checker 尚未形式化证明。".into(),
            objective: None, global_bound: None, absolute_gap: None, kernel_formally_verified: false,
        });
    };
    let upper = global_upper
        .ok_or_else(|| interval::invalid("可行 incumbent 的证书缺少覆盖它的界叶节点。"))?;
    let internal = if parsed.minimize {
        objective.checked_neg()?
    } else {
        objective
    };
    let gap = upper.checked_sub(internal)?;
    if gap.is_negative() || !interval::le(gap, epsilon)? {
        return Err(interval::invalid("证书的整体 gap 为负或超过 epsilon。"));
    }
    let bound = if parsed.minimize {
        upper.checked_neg()?
    } else {
        upper
    };
    Ok(GlobalVerification {
        accepted: true,
        claim: if gap.is_zero() { "exact_optimal" } else { "certified_global_gap" }.into(),
        message: "独立重算精确多项式区间、原模型可行性和完整分支覆盖；全局界采用原目标方向。Rust checker 尚未形式化证明。".into(),
        objective: Some(objective.to_string()), global_bound: Some(bound.to_string()),
        absolute_gap: Some(gap.to_string()), kernel_formally_verified: false,
    })
}
