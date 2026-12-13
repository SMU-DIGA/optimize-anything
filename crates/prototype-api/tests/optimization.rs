use prototype_api::optimization::*;
use serde_json::{json, Value};
use std::sync::atomic::AtomicBool;

fn problem(name: &str) -> Problem {
    let path = format!("{}/../../examples/{name}.json", env!("CARGO_MANIFEST_DIR"));
    serde_json::from_str(&std::fs::read_to_string(path).unwrap()).unwrap()
}

#[test]
fn automatic_dispatch_and_exported_evidence_round_trip() {
    for (name, objective, claim) in [
        ("production", "9", "exact_optimal"),
        ("quadratic", "-9/2", "exact_convex_quadratic_optimal"),
        ("integer-quadratic", "-2", "exact_optimal"),
        ("knapsack", "16", "exact_integer_optimal"),
        ("assignment", "9", "exact_integer_optimal"),
        ("tsp", "80", "exact_integer_optimal"),
    ] {
        let p = problem(name);
        validate_problem(&p).unwrap();
        let result = solve_problem(&p);
        assert_eq!(result.result["objective"], objective, "{name}: {result:?}");
        let v = result.verification.as_ref().expect(name);
        assert!(v.accepted, "{name}: {v:?}");
        assert_eq!(v.claim, claim, "{name}");
        assert!(!v.kernel_formally_verified);
        let serialized = serde_json::to_string(result.bundle.as_ref().unwrap()).unwrap();
        let replay: EvidenceBundle = serde_json::from_str(&serialized).unwrap();
        assert!(verify_evidence(&replay).unwrap().accepted, "{name}");
    }
}

#[test]
fn larger_continuous_lp_limits_do_not_expand_mixed_integer_or_combinatorial_models() {
    let mut model = serde_json::to_value(problem("production")).unwrap();
    model["constraints"] = json!(vec![model["constraints"][0].clone(); 129]);
    validate_problem(&serde_json::from_value(model.clone()).unwrap()).unwrap();
    model["variables"][1]["kind"] = json!("integer");
    let items: Vec<_> = (0..65)
        .map(|i| json!({"name":format!("item{i}"), "value":"1", "weight":"1"}))
        .collect();
    let mut knapsack = json!({"kind":"combinatorial", "model":{
        "type":"knapsack", "name":"capacity", "capacity":"8", "items":items
    }});
    for oversized in [model, knapsack.clone()] {
        let parsed = serde_json::from_value(oversized).unwrap();
        assert!(validate_problem(&parsed).is_err());
        let result = solve_problem(&parsed);
        assert_eq!(result.result["status"], "unsupported");
        assert!(result.bundle.is_none() && result.verification.is_none());
    }
    knapsack["model"]["items"].as_array_mut().unwrap().pop();
    validate_problem(&serde_json::from_value(knapsack).unwrap()).unwrap();
}

#[test]
fn nonconvex_result_does_not_confuse_gap_with_exact_optimality() {
    let result = solve_problem(&problem("nonconvex"));
    let v = result.verification.as_ref().unwrap();
    assert!(v.accepted, "{result:?}");
    assert_eq!(result.result["objective"], "-1");
    assert!(matches!(
        v.claim.as_str(),
        "certified_global_gap" | "exact_optimal" | "exact_feasible"
    ));
    if v.claim == "certified_global_gap" {
        let gap: solver_core::Rational = result.result["absolute_gap"]
            .as_str()
            .unwrap()
            .parse()
            .unwrap();
        assert!(!gap.is_zero());
        assert!(!gap.is_negative());
        assert!(gap.checked_cmp("1/1000".parse().unwrap()).unwrap().is_le());
    }
    assert!(
        verify_evidence(result.bundle.as_ref().unwrap())
            .unwrap()
            .accepted
    );
}

#[test]
fn changed_original_problem_or_reduction_is_rejected() {
    let value = solve_problem(&problem("knapsack"));
    let bundle = serde_json::to_value(value.bundle.unwrap()).unwrap();
    let mut changed = bundle.clone();
    changed["problem"]["model"]["capacity"] = json!("1");
    let parsed: EvidenceBundle = serde_json::from_value(changed).unwrap();
    assert!(verify_evidence(&parsed).is_err());
    let mut changed = bundle;
    changed["evidence"]["certificate"]["model"]["objective"][0] = json!("900");
    let parsed: EvidenceBundle = serde_json::from_value(changed).unwrap();
    assert!(verify_evidence(&parsed).is_err());

    let qp = solve_problem(&problem("quadratic"));
    let mut changed = serde_json::to_value(qp.bundle.unwrap()).unwrap();
    changed["problem"]["model"]["quadratic"][0][0] = json!("8");
    let parsed = serde_json::from_value(changed).unwrap();
    assert!(!verify_evidence(&parsed).unwrap().accepted);
}

#[test]
fn cancellation_and_malformed_models_never_claim_proof() {
    for name in ["quadratic", "integer-quadratic", "nonconvex", "knapsack"] {
        let result = solve_problem_with_cancellation(&problem(name), Some(&AtomicBool::new(true)));
        assert_eq!(result.result["status"], "cancelled");
        assert!(result.bundle.is_none());
        assert!(result.verification.is_none());
    }
    let mut bad: Value = serde_json::to_value(problem("quadratic")).unwrap();
    bad["model"]["quadratic"][0][1] = json!("1");
    assert!(validate_problem(&serde_json::from_value(bad).unwrap()).is_err());
    let mut bad = serde_json::to_value(problem("nonconvex")).unwrap();
    bad["model"]["objective"][0]["powers"] = json!([9]);
    assert!(validate_problem(&serde_json::from_value(bad).unwrap()).is_err());
}

#[test]
fn combinatorial_reductions_match_small_exhaustive_oracles() {
    // Independent subset/permutation enumeration, not the MILP reduction.
    for capacity in 0..=5 {
        let items = vec![(2, 6), (3, 10), (4, 12)];
        let expected = (0..8)
            .filter_map(|mask| {
                let (weight, value) = items
                    .iter()
                    .enumerate()
                    .filter(|(i, _)| mask & (1 << i) != 0)
                    .fold((0, 0), |(w, v), (_, (iw, iv))| (w + iw, v + iv));
                (weight <= capacity).then_some(value)
            })
            .max()
            .unwrap();
        let mut p = serde_json::to_value(problem("knapsack")).unwrap();
        p["model"]["capacity"] = json!(capacity.to_string());
        let result = solve_problem(&serde_json::from_value(p).unwrap());
        assert_eq!(result.result["objective"], expected.to_string());
        assert!(result.verification.unwrap().accepted);
    }
    // Rectangular assignment allows unused jobs and detects too few jobs.
    for (workers, costs, expected) in [
        (
            json!(["a", "b"]),
            json!([["4", "-1", "3"], ["2", "8", "1"]]),
            Some("0"),
        ),
        (
            json!(["a", "b", "c", "d"]),
            json!([
                ["0", "0", "0"],
                ["0", "0", "0"],
                ["0", "0", "0"],
                ["0", "0", "0"]
            ]),
            None,
        ),
    ] {
        let p: Problem = serde_json::from_value(json!({"kind":"combinatorial","model":{"type":"assignment","name":"rectangular","workers":workers,"jobs":["x","y","z"],"costs":costs}})).unwrap();
        let result = solve_problem(&p);
        let v = result.verification.unwrap();
        assert!(v.accepted);
        if let Some(expected) = expected {
            assert_eq!(result.result["objective"], expected);
        } else {
            assert_eq!(v.claim, "exact_integer_infeasible");
        }
    }
}

#[test]
fn nonconvex_quadratic_and_mixed_polynomial_use_verified_global_fallback() {
    let p: Problem = serde_json::from_value(json!({"kind":"quadratic","model":{
        "linear":{"name":"concave min","sense":"min","variables":[{"name":"x","lower":"-2","upper":"2"}],"objective":["0"],"constraints":[]},"quadratic":[["-2"]]
    }})).unwrap();
    let result = solve_problem(&p);
    assert_eq!(result.result["objective"], "-4");
    assert_eq!(result.verification.unwrap().claim, "exact_optimal");
    assert!(
        verify_evidence(result.bundle.as_ref().unwrap())
            .unwrap()
            .accepted
    );
}

#[test]
fn displayed_values_come_from_checker_even_if_solver_summary_lies() {
    let Problem::Linear(model) = problem("production") else {
        unreachable!()
    };
    let mut envelope = prototype_api::solve_model(&model);
    if let prototype_api::UnifiedSolveResult::Lp(result) = &mut envelope.result {
        result.objective = Some("999999".into());
        result.solution = Some(vec!["100".into(), "100".into()]);
    }
    let checked: OptimizationResult = envelope.into();
    assert_eq!(checked.result["objective"], "9");
    assert_eq!(checked.result["solution"], json!(["1", "3"]));
    let details = verify_evidence_details(checked.bundle.as_ref().unwrap()).unwrap();
    assert_eq!(details.global_bound.as_deref(), Some("9"));
    assert_eq!(details.absolute_gap.as_deref(), Some("0"));
    assert_eq!(details.objective.as_deref(), Some("9"));
}

#[test]
fn linear_and_mixed_integer_results_match_replayed_bounds() {
    for (name, objective) in [("production", "9"), ("projects", "70")] {
        let solved = solve_problem(&problem(name));
        let replay = verify_evidence_details(solved.bundle.as_ref().unwrap()).unwrap();
        assert!(replay.verification.accepted);
        assert_eq!(solved.result["status"], "optimal_candidate");
        assert_eq!(solved.result["global_bound"], objective);
        assert_eq!(solved.result["absolute_gap"], "0");
        let replay = serde_json::to_value(replay).unwrap();
        for field in ["solution", "objective", "global_bound", "absolute_gap"] {
            assert_eq!(solved.result[field], replay[field], "{name}: {field}");
        }
    }
}

#[test]
fn feasible_only_evidence_does_not_supply_optimal_bounds() {
    let model = serde_json::from_value(json!({
        "name": "limited", "sense": "max",
        "variables": [{"name": "x", "kind": "binary", "lower": "0", "upper": "1"}],
        "objective": ["1"],
        "constraints": [{"name": "budget", "coefficients": ["2"], "relation": "le", "rhs": "1"}]
    }))
    .unwrap();
    let options = prototype_api::SolveOptions {
        node_limit: 1,
        ..Default::default()
    };
    let feasible: OptimizationResult =
        prototype_api::solve_model_with_options(&model, Some(&options)).into();
    assert_eq!(feasible.verification.unwrap().claim, "exact_feasible");
    assert_eq!(feasible.result["status"], "node_limit");
    assert_eq!(feasible.result["solution"], json!(["0"]));
    assert_eq!(feasible.result["objective"], "0");
    assert!(feasible.result["global_bound"].is_null());
    assert!(feasible.result["absolute_gap"].is_null());
}

#[test]
fn rejected_evidence_clears_solver_values() {
    let model = problem("production");
    let mut envelope = prototype_api::solve_model(model.as_linear().unwrap());
    let bundle = envelope.bundle.as_mut().unwrap();
    bundle.certificate.as_mut().unwrap().primal[0] = "999".into();
    let rejected: OptimizationResult = envelope.into();
    assert!(!rejected.verification.unwrap().accepted);
    assert_eq!(rejected.result["status"], "verification_failed");
    for field in ["solution", "objective", "global_bound", "absolute_gap"] {
        assert!(rejected.result[field].is_null(), "{field}");
    }
}

#[test]
fn tsp_excludes_cheap_disjoint_cycles_and_matches_directed_tour_oracle() {
    for costs in [
        vec![
            vec![0, 1, 10, 10],
            vec![1, 0, 10, 10],
            vec![10, 10, 0, 1],
            vec![10, 10, 1, 0],
        ],
        vec![
            vec![0, -2, 5, 3],
            vec![8, 0, 1, 7],
            vec![2, 6, 0, -3],
            vec![4, 1, 9, 0],
        ],
    ] {
        let mut expected = i32::MAX;
        for a in 1..4 {
            for b in 1..4 {
                for c in 1..4 {
                    if a != b && b != c && a != c {
                        expected =
                            expected.min(costs[0][a] + costs[a][b] + costs[b][c] + costs[c][0]);
                    }
                }
            }
        }
        let p: Problem = serde_json::from_value(json!({"kind":"combinatorial","model":{
            "type":"traveling_salesperson","name":"directed tours","cities":["a","b","c","d"],
            "distances":costs.iter().map(|r| r.iter().map(ToString::to_string).collect::<Vec<_>>()).collect::<Vec<_>>()
        }})).unwrap();
        let result = solve_problem(&p);
        assert_eq!(result.result["objective"], expected.to_string());
        assert_eq!(result.verification.unwrap().claim, "exact_integer_optimal");
    }
}

#[test]
fn quadratic_fallback_preserves_cross_terms_and_original_input_binding() {
    let p: Problem = serde_json::from_value(json!({"kind":"quadratic","model":{
        "linear":{"name":"xor quadratic","sense":"max","variables":[
            {"name":"x","lower":"0","upper":"1","kind":"binary"},
            {"name":"y","lower":"0","upper":"1","kind":"binary"}
        ],"objective":["1","1"],"constraints":[]},"quadratic":[["0","-2"],["-2","0"]]
    }}))
    .unwrap();
    let result = solve_problem(&p);
    assert_eq!(result.result["objective"], "1");
    assert_eq!(result.verification.unwrap().claim, "exact_optimal");
    let mut bundle = serde_json::to_value(result.bundle.unwrap()).unwrap();
    // Change both symmetric entries, preserving valid shape while invalidating the witness.
    bundle["problem"]["model"]["quadratic"][0][1] = json!("2");
    bundle["problem"]["model"]["quadratic"][1][0] = json!("2");
    let bundle = serde_json::from_value(bundle).unwrap();
    assert!(!verify_evidence(&bundle).unwrap().accepted);
}
