use serde_json::json;
use solver_checker::{verify, verify_feasible, verify_lp_relaxation, verify_mip, MipNode};
use solver_core::{solve_lp, Model};
use solver_mip::{solve, solve_with_limit, solve_with_options, SolveOptions};

fn knapsack() -> Model {
    serde_json::from_value(json!({"name":"binary knapsack","sense":"max","variables":[{"name":"a","lower":"0","upper":"1","kind":"binary"},{"name":"b","lower":"0","upper":"1","kind":"binary"}],"objective":["3","2"],"constraints":[{"name":"capacity","coefficients":["2","2"],"relation":"le","rhs":"3"}]})).unwrap()
}
fn one_integer(sense: &str, lower: &str, upper: &str, relation: &str, rhs: &str) -> Model {
    serde_json::from_value(json!({"name":"integer","sense":sense,"variables":[{"name":"x","lower":lower,"upper":upper,"kind":"integer"}],"objective":["1"],"constraints":[{"name":"limit","coefficients":["1"],"relation":relation,"rhs":rhs}]})).unwrap()
}

#[test]
fn binary_optimum_is_proved_by_complete_tree_not_fractional_relaxation() {
    let model = knapsack();
    let relaxation = solve_lp(&model);
    assert_eq!(relaxation.objective.as_deref(), Some("4"));
    let lp_certificate = relaxation.certificate.unwrap();
    assert!(verify_lp_relaxation(&model, &lp_certificate).accepted);
    assert!(
        !verify(&model, &lp_certificate).accepted,
        "fractional LP optimum must not prove binary optimum"
    );
    let result = solve(&model);
    assert_eq!(result.status, "optimal_candidate", "{result:?}");
    assert_eq!(result.objective.as_deref(), Some("3"));
    assert_eq!(result.open_nodes, 0);
    let proof = result.mip_certificate.unwrap();
    assert!(proof.nodes.len() > 1);
    let report = verify_mip(&model, &proof);
    assert!(report.accepted, "{}", report.message);
    assert_eq!(report.claim, "exact_integer_optimal");
    assert!(!report.kernel_formally_verified);
}

#[test]
fn negative_integer_floor_and_minimization_are_correct() {
    for (model, expected) in [
        (one_integer("max", "-3", "1", "le", "-1/2"), "-1"),
        (one_integer("min", "0", "3", "ge", "1/2"), "1"),
    ] {
        let result = solve(&model);
        assert_eq!(result.objective.as_deref(), Some(expected), "{result:?}");
        let verification = verify_mip(&model, &result.mip_certificate.unwrap());
        assert!(verification.accepted, "{}", verification.message);
    }
}

#[test]
fn mixed_integer_and_continuous_variables_keep_their_semantics() {
    let model:Model=serde_json::from_value(json!({"name":"mixed","sense":"min","variables":[{"name":"x","lower":"0","upper":"2","kind":"integer"},{"name":"y","lower":"0","upper":"2"}],"objective":["1","2"],"constraints":[{"name":"cover","coefficients":["1","1"],"relation":"ge","rhs":"3/2"}]})).unwrap();
    let result = solve(&model);
    assert_eq!(result.objective.as_deref(), Some("2"), "{result:?}");
    assert!(verify_mip(&model, &result.mip_certificate.unwrap()).accepted);
}

#[test]
fn integer_infeasibility_requires_both_farkas_leaves() {
    let model = one_integer("max", "0", "2", "eq", "1/2");
    assert_eq!(
        solve_lp(&model).status,
        "optimal_candidate",
        "continuous relaxation is feasible"
    );
    let result = solve(&model);
    assert_eq!(result.status, "infeasible_candidate", "{result:?}");
    assert!(result.solution.is_none());
    let proof = result.mip_certificate.unwrap();
    let report = verify_mip(&model, &proof);
    assert!(report.accepted, "{}", report.message);
    assert_eq!(report.claim, "exact_integer_infeasible");
    let mut incomplete = proof;
    incomplete.nodes.pop();
    assert!(!verify_mip(&model, &incomplete).accepted);
}

#[test]
fn node_and_iteration_limits_cannot_return_optimality_proofs() {
    let model = knapsack();
    let stopped = solve_with_limit(&model, 1);
    assert_eq!(stopped.status, "node_limit");
    assert!(stopped.open_nodes > 0);
    assert!(stopped.mip_certificate.is_none());
    let incumbent = stopped
        .solution
        .expect("rounding finds a feasible incumbent");
    let report = verify_feasible(&model, &incumbent);
    assert!(report.accepted);
    assert_eq!(report.claim, "exact_feasible");
    let stopped = solve_with_options(
        &model,
        &SolveOptions {
            node_limit: 512,
            iteration_limit: 1,
        },
    );
    assert_eq!(stopped.status, "iteration_limit");
    assert!(stopped.mip_certificate.is_none());
    assert!(stopped.lp_iterations <= 1);
}

#[test]
fn proof_tampering_cannot_hide_an_unchecked_region() {
    let model = knapsack();
    let proof = solve(&model).mip_certificate.unwrap();
    let mut fractional_split = proof.clone();
    if let MipNode::Split { floor, .. } = &mut fractional_split.nodes[0] {
        *floor = "1/2".into();
    } else {
        panic!("root must branch");
    }
    assert!(!verify_mip(&model, &fractional_split).accepted);
    let mut duplicate = proof.clone();
    if let MipNode::Split { left, right, .. } = &mut duplicate.nodes[0] {
        *right = *left;
    }
    assert!(!verify_mip(&model, &duplicate).accepted);
    let mut cycle = proof.clone();
    if let MipNode::Split { left, .. } = &mut cycle.nodes[0] {
        *left = 0;
    }
    assert!(!verify_mip(&model, &cycle).accepted);
    let mut fractional_incumbent = proof.clone();
    fractional_incumbent.incumbent = Some(vec!["1".into(), "1/2".into()]);
    assert!(!verify_mip(&model, &fractional_incumbent).accepted);
    let mut bad_bound = proof.clone();
    for node in &mut bad_bound.nodes {
        if let MipNode::Bound { dual } = node {
            dual.fill("0".into());
            break;
        }
    }
    assert!(!verify_mip(&model, &bad_bound).accepted);
    let mut unreachable = proof.clone();
    unreachable.nodes.push(proof.nodes.last().unwrap().clone());
    assert!(!verify_mip(&model, &unreachable).accepted);
    let mut changed = model;
    changed.objective[0] = "4".into();
    assert!(!verify_mip(&changed, &proof).accepted);
}

#[test]
fn deterministic_binary_cases_match_independent_exhaustive_enumeration() {
    for seed in 1usize..=24 {
        let n = 5;
        let weights: Vec<usize> = (0..n).map(|i| 1 + (seed * 7 + i * 3) % 9).collect();
        let profits: Vec<usize> = (0..n).map(|i| 1 + (seed * 11 + i * 5) % 13).collect();
        let capacity = weights.iter().sum::<usize>() / 2;
        let variables: Vec<_> = (0..n)
            .map(|i| json!({"name":format!("x{i}"),"lower":"0","upper":"1","kind":"binary"}))
            .collect();
        let model:Model=serde_json::from_value(json!({"name":"enumeration oracle","sense":"max","variables":variables,"objective":profits.iter().map(ToString::to_string).collect::<Vec<_>>(),"constraints":[{"name":"capacity","coefficients":weights.iter().map(ToString::to_string).collect::<Vec<_>>(),"relation":"le","rhs":capacity.to_string()}]})).unwrap();
        let expected = (0..1usize << n)
            .filter(|mask| {
                (0..n)
                    .filter(|i| mask & (1 << i) != 0)
                    .map(|i| weights[i])
                    .sum::<usize>()
                    <= capacity
            })
            .map(|mask| {
                (0..n)
                    .filter(|i| mask & (1 << i) != 0)
                    .map(|i| profits[i])
                    .sum::<usize>()
            })
            .max()
            .unwrap();
        let result = solve(&model);
        assert_eq!(
            result.objective.as_deref(),
            Some(expected.to_string().as_str()),
            "seed {seed}: {result:?}"
        );
        let report = verify_mip(&model, &result.mip_certificate.unwrap());
        assert!(report.accepted, "seed {seed}: {}", report.message);
    }
}
