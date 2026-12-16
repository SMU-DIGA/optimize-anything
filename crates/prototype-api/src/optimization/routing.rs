//! Route evidence is always replayed against the input matrix. No cost,
//! bound, gap or optimality flag supplied by a search is accepted on trust.
use super::{
    finish, report, tour, unresolved, vehicle, AdvancedBundle, CombinatorialProblem as Model,
    Evidence, ExtendedProblem, OptimizationResult, Problem, VerifiedDetails,
};
use serde_json::json;
use std::sync::atomic::{AtomicBool, Ordering};

pub(super) fn solve(problem: &Problem, model: &Model, cancel: &AtomicBool) -> OptimizationResult {
    let (algorithm, proof) = match model {
        Model::TravelingSalesperson {
            name,
            cities,
            distances,
        } => (
            "symmetric_tsp_one_tree",
            tour::matrix(name, cities, distances)
                .and_then(|d| tour::solve(&d, cancel))
                .map(Evidence::Tour),
        ),
        Model::VehicleRouting(p) => (
            "capacitated_vehicle_routing",
            vehicle::solve(p, cancel).map(Evidence::VehicleRouting),
        ),
        _ => return unresolved("unsupported", "路线模型类型不匹配"),
    };
    match proof {
        Ok(e) => finish(problem, json!({"algorithm":algorithm}), Some(e), cancel),
        Err(reason) if cancel.load(Ordering::Relaxed) => unresolved("cancelled", &reason),
        Err(reason) => unresolved("unknown", &reason),
    }
}

struct RouteDetails {
    cost: i64,
    lower: i64,
    solution: Vec<usize>,
    routes: Vec<Vec<usize>>,
}

fn check(model: &Model, evidence: &Evidence, cancel: &AtomicBool) -> Result<RouteDetails, String> {
    match (model, evidence) {
        (
            Model::TravelingSalesperson {
                name,
                cities,
                distances,
            },
            Evidence::Tour(c),
        ) => {
            let d = tour::matrix(name, cities, distances)?;
            let (cost, lower) = tour::verify(&d, c, cancel)?;
            let mut path = c.tour.clone();
            let start = path.iter().position(|&i| i == 0).ok_or("缺少起点")?;
            path.rotate_left(start);
            let solution = path.clone();
            path.push(0);
            Ok(RouteDetails {
                cost,
                lower,
                solution,
                routes: vec![path],
            })
        }
        (Model::VehicleRouting(p), Evidence::VehicleRouting(c)) => {
            vehicle::validate(p)?;
            let (cost, lower) = vehicle::verify(p, c, cancel)?;
            let mut solution = vec![0; p.demands.len() - 1];
            let mut routes = Vec::new();
            for route in &c.routes {
                for pair in route.windows(2) {
                    solution[pair[0] - 1] = pair[1];
                }
                let mut stops = vec![0];
                stops.extend_from_slice(route);
                stops.push(0);
                routes.push(stops);
            }
            Ok(RouteDetails {
                cost,
                lower,
                solution,
                routes,
            })
        }
        _ => Err("路线证据类型与原始问题不匹配".into()),
    }
}

pub(super) fn replay(b: &AdvancedBundle, cancel: &AtomicBool) -> Result<VerifiedDetails, String> {
    if b.schema_version != 3 {
        return Err("不支持的证据版本".into());
    }
    let Problem::Extended(ExtendedProblem::Combinatorial(model)) = &b.problem else {
        return Err("路线证据需要组合优化模型".into());
    };
    if cancel.load(Ordering::Relaxed) {
        return Err("核验已取消".into());
    }
    let checked = check(model, &b.evidence, cancel);
    if cancel.load(Ordering::Relaxed) {
        return Err("核验已取消".into());
    }
    match checked {
        Ok(r) if (0..=r.cost).contains(&r.lower) => {
            let verification = if r.cost == r.lower {
                report(
                    true,
                    "exact_integer_optimal",
                    "路线可行，独立复算的距离与整数下界相等，已证明最优。",
                )
            } else {
                report(
                    true,
                    "certified_global_gap",
                    "路线与全局下界已独立核验，绝对误差是仍可能节省的距离上限。",
                )
            };
            Ok(VerifiedDetails {
                verification,
                objective: Some(r.cost.to_string()),
                global_bound: Some(r.lower.to_string()),
                absolute_gap: Some((r.cost - r.lower).to_string()),
                solution: Some(r.solution.iter().map(ToString::to_string).collect()),
                routes: Some(r.routes),
            })
        }
        other => Ok(VerifiedDetails {
            verification: report(
                false,
                "unverified",
                &other.err().unwrap_or_else(|| "路线下界无效".into()),
            ),
            objective: None,
            global_bound: None,
            absolute_gap: None,
            solution: None,
            routes: None,
        }),
    }
}
