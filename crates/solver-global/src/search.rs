use crate::interval::{self, Bounds, Budget, Calc, Failure, Parsed};
use crate::{
    GlobalCertificate, GlobalNode, GlobalOptions, GlobalResult, GlobalStats, PolynomialProblem,
    MAX_DEPTH, MAX_NODES,
};
use solver_core::Rational;
use std::sync::atomic::{AtomicBool, Ordering};

struct Incumbent {
    point: Vec<Rational>,
    internal: Rational,
}
#[derive(Default)]
struct Search {
    best: Option<Incumbent>,
    stats: GlobalStats,
}

pub fn solve(
    problem: &PolynomialProblem,
    options: &GlobalOptions,
    cancel: &AtomicBool,
) -> GlobalResult {
    let mut search = Search::default();
    let mut budget = Budget::new(cancel);
    let outcome = (|| -> Calc<GlobalCertificate> {
        budget.spend(0)?;
        if options.max_nodes == 0 || options.max_nodes > MAX_NODES || options.max_depth > MAX_DEPTH
        {
            return Err(interval::invalid(
                "max_nodes 须为 1–4095，max_depth 须为 0–64。",
            ));
        }
        let epsilon = interval::epsilon(&options.epsilon)?;
        let parsed = interval::parse(problem)?;
        let result = search.run(&parsed, options, epsilon, &mut budget);
        // Only spend leftover work on incumbents. Never displace a complete tree.
        if matches!(
            result,
            Err(Failure::Arithmetic(_) | Failure::Limit("node_limit" | "depth_limit"))
        ) {
            // A failed sample does not change why the proof search stopped.
            if let Err(Failure::Cancelled) = search.mesh(&parsed, &mut budget) {
                return Err(Failure::Cancelled);
            }
        }
        result
    })();
    search.stats.arithmetic_steps = budget.steps;
    if let Ok(certificate) = &outcome {
        let verification = crate::verify_with_cancel(problem, certificate, cancel);
        if verification.accepted {
            let status = match verification.claim.as_str() {
                "exact_optimal" => "optimal",
                "certified_global_gap" => "proven_gap",
                "exact_infeasible" => "infeasible",
                _ => "unknown",
            };
            return GlobalResult {
                status: status.into(),
                termination: "complete_certificate".into(),
                message: verification.message.clone(),
                solution: certificate.incumbent.clone(),
                objective: verification.objective.clone(),
                global_bound: verification.global_bound.clone(),
                absolute_gap: verification.absolute_gap.clone(),
                certificate: Some(certificate.clone()),
                verification: Some(verification),
                stats: search.stats,
            };
        }
    }
    let (termination, message) = match outcome {
        Err(error) => (error.reason().to_owned(), error.to_string()),
        Ok(_) if cancel.load(Ordering::Relaxed) => {
            ("cancelled".into(), Failure::Cancelled.to_string())
        }
        Ok(_) => (
            "checker_rejected".into(),
            "完整候选树未获独立 checker 接受；不作全局结论。".into(),
        ),
    };
    let mut result = GlobalResult {
        status: if termination == "cancelled" {
            "cancelled"
        } else {
            "unknown"
        }
        .into(),
        termination,
        message,
        solution: None,
        objective: None,
        global_bound: None,
        absolute_gap: None,
        certificate: None,
        verification: None,
        stats: search.stats,
    };
    if let Some(best) = search.best {
        let solution: Vec<String> = best.point.iter().map(ToString::to_string).collect();
        let verification = crate::verify_feasible_with_cancel(problem, &solution, cancel);
        if verification.accepted {
            if result.status != "cancelled" {
                result.status = "feasible".into();
            }
            result.solution = Some(solution);
            result.objective = verification.objective.clone();
            result.verification = Some(verification);
        }
    }
    result
}

impl Search {
    fn mesh(&mut self, parsed: &Parsed, budget: &mut Budget<'_>) -> Calc<()> {
        // Bound the Cartesian product by 512 points, including existing corners.
        let n = parsed.bounds.len();
        let mut cap = 2i128;
        while cap < 32 && (cap + 1).pow(n as u32) <= 512 {
            cap += 1;
        }
        if cap == 2 {
            return Ok(());
        }
        let mut axes = Vec::new();
        let mut count = 1;
        for (i, bound) in parsed.bounds.iter().enumerate() {
            budget.spend(2)?;
            let width = bound.hi.checked_sub(bound.lo)?;
            // Start with unit-scale intervals and bisect on continuous axes.
            let mut cuts = width.ceil()?.clamp(1, cap - 1);
            while !parsed.discrete[i] && 2 * cuts < cap {
                cuts *= 2;
            }
            let mut axis = vec![bound.lo];
            if !width.is_zero() {
                for k in 1..=cuts {
                    budget.spend(3)?;
                    let x = bound
                        .lo
                        .checked_add(width.checked_mul(Rational::new(k, cuts)?)?)?;
                    axis.push(if parsed.discrete[i] {
                        Rational::new(x.floor()?, 1)?
                    } else {
                        x
                    });
                }
            }
            count *= axis.len();
            axes.push(axis);
        }
        for mut code in 0..count {
            let mut point = Vec::with_capacity(n);
            for axis in &axes {
                point.push(axis[code % axis.len()]);
                code /= axis.len();
            }
            self.consider(parsed, point, budget)?;
        }
        Ok(())
    }

    fn consider(
        &mut self,
        parsed: &Parsed,
        point: Vec<Rational>,
        budget: &mut Budget<'_>,
    ) -> Calc<()> {
        budget.spend(1)?;
        self.stats.evaluated_points += 1;
        if !interval::feasible(parsed, &point, budget)? {
            return Ok(());
        }
        let objective = interval::point_objective(parsed, &point, budget)?;
        let internal = if parsed.minimize {
            objective.checked_neg()?
        } else {
            objective
        };
        if let Some(best) = &self.best {
            if !interval::lt(best.internal, internal)? {
                return Ok(());
            }
        }
        self.best = Some(Incumbent { point, internal });
        Ok(())
    }

    fn candidates(
        &mut self,
        parsed: &Parsed,
        bounds: &Bounds,
        root: bool,
        budget: &mut Budget<'_>,
    ) -> Calc<()> {
        // Endpoints first: retain an easy feasible incumbent even if a subsequent
        // midpoint operation exceeds checked i128 arithmetic.
        self.consider(parsed, bounds.iter().map(|v| v.lo).collect(), budget)?;
        self.consider(parsed, bounds.iter().map(|v| v.hi).collect(), budget)?;
        let two = Rational::new(2, 1)?;
        let mut midpoint = Vec::new();
        for (index, bound) in bounds.iter().enumerate() {
            let middle = bound.lo.checked_add(bound.hi)?.checked_div(two)?;
            midpoint.push(if parsed.discrete[index] {
                Rational::new(middle.floor()?, 1)?
            } else {
                middle
            });
        }
        self.consider(parsed, midpoint, budget)?;
        // At most 256 initial corners; this finds mixed binary optima without
        // making point enumeration a completeness argument.
        if root && bounds.len() > 1 {
            for mask in 1..((1usize << bounds.len()) - 1) {
                let point = bounds
                    .iter()
                    .enumerate()
                    .map(|(index, bound)| {
                        if mask & (1 << index) == 0 {
                            bound.lo
                        } else {
                            bound.hi
                        }
                    })
                    .collect();
                self.consider(parsed, point, budget)?;
            }
        }
        Ok(())
    }

    fn run(
        &mut self,
        parsed: &Parsed,
        options: &GlobalOptions,
        epsilon: Rational,
        budget: &mut Budget<'_>,
    ) -> Calc<GlobalCertificate> {
        let mut nodes = vec![GlobalNode::Bound {}];
        let mut pending = vec![(0, parsed.bounds.clone(), 0usize)];
        self.stats.nodes_created = 1;
        while let Some((index, bounds, depth)) = pending.pop() {
            budget.spend(1)?;
            if interval::empty(&bounds)? {
                nodes[index] = GlobalNode::Empty {};
                self.stats.nodes_closed += 1;
                continue;
            }
            let mut contradiction = None;
            for (constraint_index, constraint) in parsed.constraints.iter().enumerate() {
                if interval::impossible(constraint, &bounds, budget)? {
                    contradiction = Some(constraint_index);
                    break;
                }
            }
            if let Some(constraint) = contradiction {
                nodes[index] = GlobalNode::Infeasible { constraint };
                self.stats.nodes_closed += 1;
                continue;
            }
            self.candidates(parsed, &bounds, index == 0, budget)?;
            let upper = interval::objective_upper(parsed, &bounds, budget)?;
            if let Some(best) = &self.best {
                if interval::le(upper, best.internal.checked_add(epsilon)?)? {
                    nodes[index] = GlobalNode::Bound {};
                    self.stats.nodes_closed += 1;
                    continue;
                }
            }
            if depth >= options.max_depth {
                return Err(Failure::Limit("depth_limit"));
            }
            if nodes.len() + 2 > options.max_nodes {
                return Err(Failure::Limit("node_limit"));
            }
            let mut variable = None;
            let mut widest = Rational::ZERO;
            for (candidate, bound) in bounds.iter().enumerate() {
                let width = bound.hi.checked_sub(bound.lo)?;
                if interval::lt(widest, width)? {
                    widest = width;
                    variable = Some(candidate);
                }
            }
            let variable = variable.ok_or(Failure::Limit("unsplittable_box"))?;
            let parent = bounds[variable];
            let midpoint = parent
                .lo
                .checked_add(parent.hi)?
                .checked_div(Rational::new(2, 1)?)?;
            let at = if parsed.discrete[variable] {
                Rational::new(midpoint.floor()?, 1)?
            } else {
                midpoint
            };
            let mut left_box = bounds.clone();
            let mut right_box = bounds;
            left_box[variable].hi = at;
            right_box[variable].lo = if parsed.discrete[variable] {
                at.checked_add(Rational::ONE)?
            } else {
                at
            };
            let left = nodes.len();
            let right = left + 1;
            nodes.push(GlobalNode::Bound {});
            nodes.push(GlobalNode::Bound {});
            nodes[index] = GlobalNode::Split {
                variable,
                at: at.to_string(),
                left,
                right,
            };
            self.stats.nodes_created = nodes.len();
            pending.push((right, right_box, depth + 1));
            pending.push((left, left_box, depth + 1));
        }
        Ok(GlobalCertificate {
            version: 1,
            epsilon: epsilon.to_string(),
            incumbent: self
                .best
                .as_ref()
                .map(|best| best.point.iter().map(ToString::to_string).collect()),
            nodes,
        })
    }
}

#[test]
fn mesh_overflow_preserves_tree_limit() {
    // The midpoint fits in i128 but evaluating the mesh at 1/16 overflows.
    let model = serde_json::from_value(serde_json::json!({
        "name": "mesh overflow", "sense": "max",
        "variables": [{"name": "x", "lower": "0", "upper": "1"}],
        "objective": [
            {"coefficient": "100000000000000000000000000000", "powers": [0]},
            {"coefficient": "1", "powers": [1]},
            {"coefficient": "-1", "powers": [8]}
        ], "constraints": []
    }))
    .unwrap();
    let options = GlobalOptions {
        max_nodes: 1,
        epsilon: "0".into(),
        ..GlobalOptions::default()
    };
    let result = solve(&model, &options, &AtomicBool::new(false));
    assert_eq!(result.termination, "node_limit");
    assert_eq!(result.status, "feasible");
    assert_eq!(result.solution.unwrap(), ["1/2"]);
    assert!(result.certificate.is_none());
}
