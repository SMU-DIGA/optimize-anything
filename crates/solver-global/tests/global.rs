use solver_core::{Rational, Variable};
use solver_global::*;
use std::sync::atomic::AtomicBool;

fn variable(lower: &str, upper: &str, kind: &str, index: usize) -> Variable {
    Variable {
        name: format!("x{index}"),
        lower: lower.into(),
        upper: upper.into(),
        kind: kind.into(),
        unit: None,
    }
}
fn term(coefficient: &str, powers: &[u32]) -> Term {
    Term {
        coefficient: coefficient.into(),
        powers: powers.to_vec(),
    }
}
fn one(
    sense: &str,
    lower: &str,
    upper: &str,
    kind: &str,
    objective: Polynomial,
) -> PolynomialProblem {
    PolynomialProblem {
        name: "exact polynomial test".into(),
        sense: sense.into(),
        variables: vec![variable(lower, upper, kind, 0)],
        objective,
        constraints: vec![],
    }
}
fn options(epsilon: &str) -> GlobalOptions {
    GlobalOptions {
        max_nodes: MAX_NODES,
        max_depth: MAX_DEPTH,
        epsilon: epsilon.into(),
    }
}
fn solve_checked(problem: &PolynomialProblem, epsilon: &str) -> GlobalResult {
    let result = solve(problem, &options(epsilon), &AtomicBool::new(false));
    let certificate = result
        .certificate
        .as_ref()
        .unwrap_or_else(|| panic!("missing complete proof: {result:?}"));
    let independent = verify(problem, certificate);
    assert!(independent.accepted, "{independent:?}");
    assert!(!independent.kernel_formally_verified);
    assert_eq!(independent.global_bound, result.global_bound);
    assert_eq!(independent.absolute_gap, result.absolute_gap);
    result
}

#[test]
fn even_power_crossing_zero_and_nonconvex_quartic_extremum() {
    let square = one("min", "-2", "2", "continuous", vec![term("1", &[2])]);
    let minimum = solve_checked(&square, "0");
    assert_eq!(minimum.status, "optimal");
    assert_eq!(minimum.objective.as_deref(), Some("0"));
    assert_eq!(minimum.global_bound.as_deref(), Some("0"));
    let quartic = one("max", "-2", "2", "continuous", vec![term("1", &[4])]);
    let maximum = solve_checked(&quartic, "0");
    assert_eq!(maximum.status, "optimal");
    assert_eq!(maximum.objective.as_deref(), Some("16"));
    assert_eq!(maximum.global_bound.as_deref(), Some("16"));
}

#[test]
fn constants_duplicate_powers_and_zero_terms_are_normalized() {
    let problem = one(
        "min",
        "-1000000",
        "1000000",
        "continuous",
        vec![
            term("1", &[2]),
            term("-1", &[2]),
            term("2", &[0]),
            term("3", &[0]),
            term("0", &[8]),
        ],
    );
    let result = solve_checked(&problem, "0");
    assert_eq!(result.objective.as_deref(), Some("5"));
    assert_eq!(result.certificate.unwrap().nodes.len(), 1);
}

#[test]
fn mixed_integer_continuous_nonconvex_global_optimum() {
    let problem = PolynomialProblem {
        name: "mixed".into(),
        sense: "min".into(),
        variables: vec![
            variable("-3/2", "5/2", "integer", 0),
            variable("-1", "1", "continuous", 1),
        ],
        objective: vec![term("1", &[2, 0]), term("-1", &[0, 2])],
        constraints: vec![],
    };
    let result = solve_checked(&problem, "0");
    assert_eq!(result.objective.as_deref(), Some("-1"));
    assert_eq!(result.absolute_gap.as_deref(), Some("0"));
    assert!(result.certificate.unwrap().nodes.len() >= 3);
}

fn binary_problem() -> PolynomialProblem {
    PolynomialProblem {
        name: "binary product".into(),
        sense: "min".into(),
        variables: vec![
            variable("0", "1", "binary", 0),
            variable("0", "1", "binary", 1),
        ],
        objective: vec![term("1", &[1, 0]), term("1", &[0, 1])],
        constraints: vec![PolynomialConstraint {
            name: "both".into(),
            polynomial: vec![term("1", &[1, 1])],
            relation: "eq".into(),
            rhs: "1".into(),
        }],
    }
}

#[test]
fn binary_nonlinear_constraint_requires_complete_nonroot_splits() {
    let result = solve_checked(&binary_problem(), "0");
    assert_eq!(result.objective.as_deref(), Some("2"));
    assert_eq!(result.certificate.as_ref().unwrap().nodes.len(), 5);
    assert_eq!(result.verification.unwrap().claim, "exact_optimal");
}

#[test]
fn interval_and_integer_domain_infeasibility_are_certified() {
    let mut continuous = one("min", "-2", "2", "continuous", vec![]);
    continuous.constraints.push(PolynomialConstraint {
        name: "impossible square".into(),
        polynomial: vec![term("1", &[2])],
        relation: "le".into(),
        rhs: "-1".into(),
    });
    let result = solve_checked(&continuous, "0");
    assert_eq!(result.status, "infeasible");
    assert_eq!(result.verification.unwrap().claim, "exact_infeasible");
    let mut integer = one("min", "0", "1", "integer", vec![]);
    integer.constraints.push(PolynomialConstraint {
        name: "half".into(),
        polynomial: vec![term("1", &[1])],
        relation: "eq".into(),
        rhs: "1/2".into(),
    });
    let result = solve_checked(&integer, "0");
    assert_eq!(result.status, "infeasible");
    assert_eq!(result.certificate.unwrap().nodes.len(), 3);
    let empty_binary = one("min", "2", "3", "binary", vec![]);
    assert!(matches!(
        solve_checked(&empty_binary, "0").certificate.unwrap().nodes[0],
        GlobalNode::Empty {}
    ));
}

#[test]
fn quartic_double_well_has_a_checked_nonzero_global_gap() {
    let problem = one(
        "min",
        "-2",
        "2",
        "continuous",
        vec![term("1", &[4]), term("-2", &[2])],
    );
    let result = solve_checked(&problem, "1/8");
    assert_eq!(result.objective.as_deref(), Some("-1"));
    let gap: Rational = result.absolute_gap.unwrap().parse().unwrap();
    assert!(!gap.is_negative());
    assert!(!gap.checked_cmp("1/8".parse().unwrap()).unwrap().is_gt());
    assert_eq!(result.status, "proven_gap");
    assert_eq!(result.verification.unwrap().claim, "certified_global_gap");
}

#[test]
fn rosenbrock_reports_the_actual_coarse_bound_without_claiming_exactness() {
    let problem = PolynomialProblem {
        name: "Rosenbrock".into(),
        sense: "min".into(),
        variables: vec![
            variable("0", "1", "continuous", 0),
            variable("0", "1", "continuous", 1),
        ],
        objective: vec![
            term("100", &[0, 2]),
            term("-200", &[2, 1]),
            term("100", &[4, 0]),
            term("1", &[2, 0]),
            term("-2", &[1, 0]),
            term("1", &[0, 0]),
        ],
        constraints: vec![],
    };
    let result = solve_checked(&problem, "256");
    assert_eq!(result.objective.as_deref(), Some("0"));
    assert_eq!(result.global_bound.as_deref(), Some("-201"));
    assert_eq!(result.absolute_gap.as_deref(), Some("201"));
    assert_eq!(result.verification.unwrap().claim, "certified_global_gap");
}

#[test]
fn budgets_and_cancellation_cannot_export_an_incomplete_global_claim() {
    let problem = one(
        "min",
        "-2",
        "2",
        "continuous",
        vec![term("1", &[4]), term("-2", &[2])],
    );
    for (nodes, depth, reason) in [(1, 64, "node_limit"), (4095, 0, "depth_limit")] {
        let result = solve(
            &problem,
            &GlobalOptions {
                max_nodes: nodes,
                max_depth: depth,
                epsilon: "0".into(),
            },
            &AtomicBool::new(false),
        );
        assert_eq!(result.status, "feasible");
        assert_eq!(result.termination, reason);
        assert!(
            result.certificate.is_none()
                && result.global_bound.is_none()
                && result.absolute_gap.is_none()
        );
        assert_eq!(result.verification.unwrap().claim, "exact_feasible");
    }
    let result = solve(&problem, &options("0"), &AtomicBool::new(true));
    assert_eq!(result.status, "cancelled");
    assert!(result.certificate.is_none());
    assert!(!verify_feasible_with_cancel(&problem, &["0".into()], &AtomicBool::new(true)).accepted);
    assert!(verify_feasible(&problem, &["0".into()]).accepted);
}

#[test]
fn arithmetic_limits_never_become_an_optimality_claim() {
    let problem = one(
        "min",
        "100000000000000000000",
        "100000000000000000001",
        "continuous",
        vec![term("1", &[8])],
    );
    let result = solve(&problem, &options("0"), &AtomicBool::new(false));
    assert_eq!(result.termination, "arithmetic_limit");
    assert!(result.certificate.is_none());
    assert!(result.verification.is_none());
}

#[test]
fn forged_tree_incumbent_cut_and_gap_are_rejected() {
    let problem = binary_problem();
    let certificate = solve_checked(&problem, "0").certificate.unwrap();
    let mut forgeries = Vec::new();
    let mut forged = certificate.clone();
    forged.incumbent = Some(vec!["1/2".into(), "1".into()]);
    forgeries.push(forged);
    let mut forged = certificate.clone();
    forged.incumbent = None;
    forgeries.push(forged);
    let mut forged = certificate.clone();
    forged.nodes.push(GlobalNode::Bound {});
    forgeries.push(forged);
    let mut forged = certificate.clone();
    if let GlobalNode::Split { left, .. } = &mut forged.nodes[0] {
        *left = 0;
    }
    forgeries.push(forged);
    let mut forged = certificate.clone();
    if let GlobalNode::Split { left, right, .. } = &mut forged.nodes[0] {
        *right = *left;
    }
    forgeries.push(forged);
    let mut forged = certificate.clone();
    if let GlobalNode::Split { at, .. } = &mut forged.nodes[0] {
        *at = "1/2".into();
    }
    forgeries.push(forged);
    let mut forged = certificate.clone();
    if let GlobalNode::Split { at, .. } = &mut forged.nodes[0] {
        *at = "1".into();
    }
    forgeries.push(forged);
    let mut forged = certificate.clone();
    if let GlobalNode::Split { variable, .. } = &mut forged.nodes[0] {
        *variable = 99;
    }
    forgeries.push(forged);
    let mut forged = certificate.clone();
    if let GlobalNode::Split { right, .. } = &mut forged.nodes[0] {
        *right = 999;
    }
    forgeries.push(forged);
    let mut forged = certificate.clone();
    let leaf = forged
        .nodes
        .iter()
        .position(|node| matches!(node, GlobalNode::Bound {}))
        .unwrap();
    forged.nodes[leaf] = GlobalNode::Infeasible { constraint: 0 };
    forgeries.push(forged);
    for forged in forgeries {
        assert!(
            !verify(&problem, &forged).accepted,
            "forgery accepted: {forged:?}"
        );
    }
    let double_well = one(
        "min",
        "-2",
        "2",
        "continuous",
        vec![term("1", &[4]), term("-2", &[2])],
    );
    let mut gap = solve_checked(&double_well, "1/8").certificate.unwrap();
    gap.epsilon = "0".into();
    assert!(!verify(&double_well, &gap).accepted);
}

#[test]
fn continuous_split_coverage_and_model_binding_are_checked() {
    let problem = one("max", "-1", "1", "continuous", vec![term("1", &[2])]);
    let certificate = GlobalCertificate {
        version: 1,
        epsilon: "0".into(),
        incumbent: Some(vec!["1".into()]),
        nodes: vec![
            GlobalNode::Split {
                variable: 0,
                at: "0".into(),
                left: 1,
                right: 2,
            },
            GlobalNode::Bound {},
            GlobalNode::Bound {},
        ],
    };
    assert!(verify(&problem, &certificate).accepted);
    let mut forged = certificate.clone();
    if let GlobalNode::Split { at, .. } = &mut forged.nodes[0] {
        *at = "-1".into();
    }
    assert!(!verify(&problem, &forged).accepted);
    let mut changed = problem;
    changed.variables[0].upper = "2".into();
    assert!(!verify(&changed, &certificate).accepted);
}

#[test]
fn invalid_degree_dimensions_data_and_tolerance_are_rejected_before_search() {
    let valid = one("min", "0", "1", "continuous", vec![term("1", &[2])]);
    for powers in [vec![], vec![9], vec![1, 1]] {
        let mut bad = valid.clone();
        bad.objective[0].powers = powers;
        assert!(validate_problem(&bad).is_err());
    }
    let mut bad = valid.clone();
    bad.objective = vec![term("1", &[1]); MAX_TERMS + 1];
    assert!(validate_problem(&bad).is_err());
    let mut bad = valid.clone();
    bad.variables[0].kind = "complex".into();
    assert!(validate_problem(&bad).is_err());
    let result = solve(&valid, &options("-1"), &AtomicBool::new(false));
    assert_eq!(result.termination, "invalid_model");
    assert!(result.certificate.is_none());
    assert!(serde_json::from_str::<Term>(r#"{"coefficient":"1","powers":[-1]}"#).is_err());
}
