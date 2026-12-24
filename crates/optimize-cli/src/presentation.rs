use prototype_api::optimization::{
    CombinatorialProblem, ExtendedProblem, OptimizationResult, Problem,
};
use solver_core::Model;

pub(crate) struct ResultView {
    pub status: String,
    pub message: String,
    pub solution: Option<Vec<String>>,
    pub routes: Option<Vec<Vec<usize>>>,
    pub objective: Option<String>,
    pub global_bound: Option<String>,
    pub absolute_gap: Option<String>,
    pub budget: String,
    pub algorithm: String,
}

impl ResultView {
    pub fn from(envelope: &OptimizationResult) -> Self {
        let value = &envelope.result;
        let text = |key| value.get(key).and_then(|v| v.as_str()).map(str::to_owned);
        let mut counts = Vec::new();
        for (key, label) in [
            ("active_sets_checked", "active sets"),
            ("nodes_explored", "节点"),
            ("iterations", "迭代"),
            ("open_nodes", "未处理节点"),
        ] {
            if let Some(count) = value.get(key).and_then(|v| v.as_u64()) {
                counts.push(format!("{label} {count}"));
            }
        }
        for (key, label) in [
            ("nodes_created", "创建节点"),
            ("nodes_closed", "闭合节点"),
            ("evaluated_points", "候选点"),
            ("arithmetic_steps", "精确运算"),
        ] {
            if let Some(count) = value
                .get("stats")
                .and_then(|v| v.get(key))
                .and_then(|v| v.as_u64())
            {
                counts.push(format!("{label} {count}"));
            }
        }
        if let Some(reason) = text("termination_reason").or_else(|| text("termination")) {
            counts.push(format!("终止原因 {reason}"));
        }
        let accepted = envelope.verification.as_ref().is_some_and(|v| v.accepted);
        Self {
            status: text("status").unwrap_or_else(|| "unknown".into()),
            message: text("message").unwrap_or_default(),
            solution: value
                .get("solution")
                .and_then(|v| v.as_array())
                .and_then(|values| {
                    values
                        .iter()
                        .map(|v| v.as_str().map(str::to_owned))
                        .collect()
                }),
            objective: text("objective"),
            routes: value
                .get("routes")
                .filter(|_| accepted)
                .and_then(|v| serde_json::from_value(v.clone()).ok()),
            global_bound: if accepted { text("global_bound") } else { None },
            absolute_gap: if accepted { text("absolute_gap") } else { None },
            budget: format!("计算进度 · {}", counts.join(" · ")),
            algorithm: text("algorithm").unwrap_or_default(),
        }
    }
}

pub(crate) fn route_lines(problem: &Problem, routes: &[Vec<usize>]) -> Vec<String> {
    let label = |i: &usize| match problem {
        Problem::Extended(ExtendedProblem::Combinatorial(
            CombinatorialProblem::TravelingSalesperson { cities, .. },
        )) => cities
            .get(*i)
            .map_or_else(|| i.to_string(), |city| format!("{city} [{i}]")),
        Problem::Extended(ExtendedProblem::Combinatorial(CombinatorialProblem::VehicleRouting(
            p,
        ))) => p.label(*i),
        _ => i.to_string(),
    };
    // Arrival at every stop after the depot, and the start of the service after waiting.
    let times = |path: &[usize]| match problem {
        Problem::Extended(ExtendedProblem::Combinatorial(CombinatorialProblem::VehicleRouting(
            p,
        ))) if path.len() > 2 => p.schedule(&path[1..path.len() - 1]),
        _ => None,
    };
    routes
        .iter()
        .enumerate()
        .map(|(i, path)| {
            format!(
                "路线 {} · {}",
                i + 1,
                match times(path) {
                    Some(times) => std::iter::once(label(&path[0]))
                        .chain(path[1..].iter().zip(times).map(|(stop, [arrival, start])| {
                            let wait = if start > arrival {
                                format!("，等到 {start}")
                            } else {
                                String::new()
                            };
                            format!("{}（{arrival} 到{wait}）", label(stop))
                        }))
                        .collect::<Vec<_>>(),
                    None => path.iter().map(label).collect(),
                }
                .join(" → ")
            )
        })
        .collect()
}

pub(crate) fn heading(claim: Option<&str>) -> &'static str {
    match claim {
        Some("exact_optimal" | "exact_integer_optimal" | "exact_convex_quadratic_optimal") => {
            "✓ 已核验最优方案"
        }
        Some("certified_global_gap") => "✓ 已核验全局界与误差 · 尚非精确最优",
        Some("exact_feasible") => "✓ 已核验可行 · 尚未证明最优",
        Some("exact_infeasible" | "exact_integer_infeasible") => "约束下无可行解 · 已核验",
        _ => "尚无已核验结论",
    }
}

pub(crate) fn sense(problem: &Problem) -> &str {
    match problem {
        Problem::Linear(m) => &m.sense,
        Problem::Extended(ExtendedProblem::Quadratic(q)) => &q.linear.sense,
        Problem::Extended(ExtendedProblem::Polynomial(p)) => &p.sense,
        Problem::Extended(ExtendedProblem::Combinatorial(CombinatorialProblem::Knapsack {
            ..
        })) => "max",
        Problem::Extended(ExtendedProblem::Combinatorial(_)) => "min",
    }
}

/// These are actual affine constraints of the original model, including a QP's
/// linear constraints. Polynomial constraints are never shown as linear rows.
pub(crate) fn affine_model(problem: &Problem) -> Option<&Model> {
    match problem {
        Problem::Linear(m) => Some(m),
        Problem::Extended(ExtendedProblem::Quadratic(q)) => Some(&q.linear),
        _ => None,
    }
}

pub(crate) fn objective_unit(problem: &Problem) -> &str {
    affine_model(problem)
        .and_then(|m| m.objective_unit.as_deref())
        .unwrap_or("")
}

fn polynomial(terms: impl Iterator<Item = (String, Vec<u32>)>) -> String {
    let values: Vec<_> = terms
        .map(|(coefficient, powers)| {
            let factors: Vec<_> = powers
                .iter()
                .enumerate()
                .filter_map(|(i, &power)| match power {
                    0 => None,
                    1 => Some(format!("x{}", i + 1)),
                    _ => Some(format!("x{}^{power}", i + 1)),
                })
                .collect();
            if factors.is_empty() {
                coefficient
            } else {
                format!("({coefficient}) × {}", factors.join(" × "))
            }
        })
        .collect();
    if values.is_empty() {
        "0".into()
    } else {
        values.join(" + ")
    }
}

fn relation(value: &str) -> &str {
    match value {
        "le" => "≤",
        "ge" => "≥",
        _ => "=",
    }
}

pub(crate) fn review_lines(problem: &Problem) -> Vec<String> {
    let direction = if sense(problem) == "min" {
        "MIN"
    } else {
        "MAX"
    };
    let mut lines = vec![format!("{} · {}", problem.name(), problem.family())];
    match problem {
        Problem::Linear(_) => return problem.display_lines(),
        Problem::Extended(ExtendedProblem::Quadratic(q)) => {
            lines.push(format!(
                "{direction}  1/2 xᵀ Q x + ({})",
                crate::terminal::expression(&q.linear.objective, &q.linear)
            ));
            lines.push("Q 矩阵（行列与 x1, x2, … 对应）".into());
            for (i, row) in q.quadratic.iter().enumerate() {
                lines.push(format!("  x{}  [ {} ]", i + 1, row.join("   ")));
            }
            lines.push("线性约束".into());
            for c in &q.linear.constraints {
                lines.push(format!(
                    "{}: {} {} {}",
                    c.name,
                    crate::terminal::expression(&c.coefficients, &q.linear),
                    relation(&c.relation),
                    c.rhs
                ));
            }
            lines.extend(q.linear.assumptions.iter().map(|s| format!("假设 · {s}")));
        }
        Problem::Extended(ExtendedProblem::Polynomial(p)) => {
            lines.push(format!(
                "{direction}  {}",
                polynomial(
                    p.objective
                        .iter()
                        .map(|t| (t.coefficient.clone(), t.powers.clone()))
                )
            ));
            lines.push("多项式约束".into());
            for c in &p.constraints {
                lines.push(format!(
                    "{}: {} {} {}",
                    c.name,
                    polynomial(
                        c.polynomial
                            .iter()
                            .map(|t| (t.coefficient.clone(), t.powers.clone()))
                    ),
                    relation(&c.relation),
                    c.rhs
                ));
            }
        }
        Problem::Extended(ExtendedProblem::Combinatorial(c)) => match c {
            CombinatorialProblem::Knapsack {
                items, capacity, ..
            } => {
                lines.push(format!(
                    "MAX 总价值 · 每件物品选 0 或 1 次 · 总重量 ≤ {capacity}"
                ));
                for item in items {
                    lines.push(format!(
                        "{} · 价值 {} · 重量 {}",
                        item.name, item.value, item.weight
                    ));
                }
            }
            CombinatorialProblem::Assignment {
                workers,
                jobs,
                costs,
                ..
            } => {
                lines.push("MIN 指派总成本 · 每个执行者恰好一个任务 · 每个任务至多一人".into());
                lines.push(format!("任务列: {}", jobs.join(" | ")));
                for (worker, row) in workers.iter().zip(costs) {
                    lines.push(format!("{worker}: [ {} ]", row.join("  ")));
                }
            }
            CombinatorialProblem::TravelingSalesperson {
                cities, distances, ..
            } => {
                lines.push("MIN 有向闭环总距离 · 每个城市访问一次 · 禁止独立子环".into());
                lines.push(format!("城市列: {}", cities.join(" | ")));
                for (city, row) in cities.iter().zip(distances) {
                    lines.push(format!("{city}: [ {} ]", row.join("  ")));
                }
            }
            CombinatorialProblem::VehicleRouting(p) => {
                lines.push(format!(
                    "MIN 总距离 · 仓库 0 · 每位客户恰好访问一次 · 每车容量 {} · {}",
                    p.capacity,
                    p.vehicles
                        .map_or("不限车数".into(), |k| format!("最多 {k} 辆车"))
                ));
                if p.windows.is_some() {
                    lines.push(
                        "时间窗 [最早开始, 最晚开始] · 距离即行驶时间 · 早到须等待 · 仓库为出发与返回时限"
                            .into(),
                    );
                }
                for (i, (q, row)) in p.demands.iter().zip(&p.distances).enumerate() {
                    let window = p
                        .windows
                        .as_ref()
                        .map_or(String::new(), |w| format!(" · 时间窗 {:?}", w[i]));
                    let service = p
                        .service
                        .as_ref()
                        .map_or(String::new(), |s| format!(" · 服务 {}", s[i]));
                    lines.push(format!(
                        "{} · 需求 {q}{window}{service} · 距离 {row:?}",
                        if i == 0 { "仓库 0".into() } else { format!("站点 {}", p.label(i)) }
                    ));
                }
            }
        },
    }
    lines.push("决策变量与域".into());
    for (i, v) in problem.variables().iter().enumerate() {
        let kind = match v.kind.as_str() {
            "integer" => "整数",
            "binary" => "0/1",
            _ => "连续",
        };
        lines.push(format!(
            "x{} · {} · {kind} · {} … {}",
            i + 1,
            v.name,
            v.lower,
            v.upper
        ));
    }
    lines
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn extended_review_contains_real_quadratic_and_polynomial_terms() {
        let quadratic: Problem =
            serde_json::from_str(include_str!("../../../examples/quadratic.json")).unwrap();
        let review = review_lines(&quadratic).join("\n");
        assert!(review.contains("1/2 xᵀ Q x"));
        assert!(review.contains("[ 2   0 ]"));
        assert!(review.contains("总量"));
        let polynomial: Problem =
            serde_json::from_str(include_str!("../../../examples/nonconvex.json")).unwrap();
        let review = review_lines(&polynomial).join("\n");
        assert!(review.contains("x1^4"));
        assert!(review.contains("(-2) × x1^2"));
        assert!(affine_model(&polynomial).is_none());
    }

    #[test]
    fn bounds_need_acceptance_and_positive_gap_is_not_exact_optimality() {
        let mut result = OptimizationResult {
            result: json!({"status":"proven_gap", "global_bound":"-1/10", "absolute_gap":"1/10"}),
            verification: None,
            bundle: None,
        };
        assert!(ResultView::from(&result).global_bound.is_none());
        result.verification = Some(
            serde_json::from_value(json!({
                "accepted":true, "claim":"certified_global_gap", "message":"checked",
                "checks":[], "kernel_formally_verified":false
            }))
            .unwrap(),
        );
        assert_eq!(
            ResultView::from(&result).absolute_gap.as_deref(),
            Some("1/10")
        );
        assert!(heading(Some("certified_global_gap")).contains("尚非精确最优"));
        assert_eq!(
            heading(Some("exact_convex_quadratic_optimal")),
            "✓ 已核验最优方案"
        );
    }
}
