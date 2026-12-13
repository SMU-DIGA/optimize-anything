use serde_json::json;
use solver_core::{Model, Rational};
use solver_quadratic::{
    solve, solve_with_options, solve_with_options_and_cancellation, verify, PsdCertificate,
    QpCertificate, QpProblem, SolveOptions,
};
use std::sync::atomic::AtomicBool;

fn one(sense: &str, q: &str, c: &str, lower: &str, upper: &str) -> QpProblem {
    QpProblem {
        linear: serde_json::from_value(json!({
            "name": "one dimensional quadratic", "sense": sense,
            "variables": [{"name": "x", "lower": lower, "upper": upper}],
            "objective": [c], "constraints": []
        }))
        .unwrap(),
        quadratic: vec![vec![q.into()]],
    }
}

fn two(q: [[&str; 2]; 2], c: [&str; 2], constraints: serde_json::Value) -> QpProblem {
    let linear: Model = serde_json::from_value(json!({
        "name": "two dimensional quadratic", "sense": "min",
        "variables": [{"name": "x", "lower": "0", "upper": "5"},
                      {"name": "y", "lower": "0", "upper": "5"}],
        "objective": c, "constraints": constraints
    }))
    .unwrap();
    QpProblem {
        linear,
        quadratic: q.map(|row| row.map(str::to_string).to_vec()).to_vec(),
    }
}

fn accepted(problem: &QpProblem, value: &str) -> QpCertificate {
    let result = solve(problem);
    assert_eq!(result.status, "optimal_candidate", "{result:?}");
    assert_eq!(result.objective.as_deref(), Some(value));
    let certificate = result.certificate.unwrap();
    let report = verify(problem, &certificate);
    assert!(report.accepted, "{report:?}");
    assert_eq!(report.claim, "exact_convex_quadratic_optimal");
    assert_eq!(report.objective.as_deref(), Some(value));
    assert!(!report.kernel_formally_verified);
    certificate
}

#[test]
fn interior_boundary_and_concave_maximum_have_exact_certificates() {
    for (problem, point, value) in [
        (one("min", "2", "-6", "0", "10"), "3", "-9"),
        (one("min", "2", "-6", "0", "2"), "2", "-8"),
        (one("max", "-2", "6", "0", "10"), "3", "9"),
        (one("min", "3", "1", "-2", "2"), "-1/3", "-1/6"),
    ] {
        assert_eq!(accepted(&problem, value).primal, vec![point]);
    }
}

#[test]
fn equality_and_ge_constraints_retain_their_original_semantics() {
    let problem = two(
        [["2", "0"], ["0", "4"]],
        ["-4", "-4"],
        json!([
            {"name": "sum", "coefficients": ["1", "1"], "relation": "eq", "rhs": "1"},
            {"name": "floor", "coefficients": ["1", "0"], "relation": "ge", "rhs": "0"}
        ]),
    );
    let certificate = accepted(&problem, "-10/3");
    assert_eq!(certificate.primal, vec!["2/3", "1/3"]);
    assert_eq!(certificate.dual.len(), 7);
}

#[test]
fn singular_psd_and_zero_hessian_can_use_boundary_active_sets() {
    let rank_one = two([["2", "2"], ["2", "2"]], ["-2", "-2"], json!([]));
    accepted(&rank_one, "-1");
    let linear = two([["0", "0"], ["0", "0"]], ["-1", "-2"], json!([]));
    assert_eq!(accepted(&linear, "-15").primal, vec!["5", "5"]);
    let zero_pivot = two([["0", "0"], ["0", "2"]], ["0", "-2"], json!([]));
    accepted(&zero_pivot, "-1");
}

#[test]
fn hand_written_nontrivial_psd_witness_checks_without_running_solver() {
    let problem = two([["4", "2"], ["2", "4"]], ["-8", "-10"], json!([]));
    let certificate = QpCertificate {
        version: 1,
        primal: vec!["1".into(), "2".into()],
        dual: vec!["0".into(); 4],
        psd: PsdCertificate {
            lower: vec![vec!["1".into(), "0".into()], vec!["1/2".into(), "1".into()]],
            diagonal: vec!["4".into(), "3".into()],
        },
    };
    let report = verify(&problem, &certificate);
    assert!(report.accepted, "{report:?}");
    assert_eq!(report.objective.as_deref(), Some("-14"));
    let mut forged = certificate.clone();
    forged.psd.lower[1][0] = "0".into();
    assert!(!verify(&problem, &forged).accepted);
    let mut forged = certificate.clone();
    forged.psd.lower[0][1] = "1".into();
    assert!(!verify(&problem, &forged).accepted);
    let mut changed = problem;
    changed.quadratic[0][0] = "5".into();
    assert!(!verify(&changed, &certificate).accepted);
}

#[test]
fn forged_stationarity_complementarity_domain_or_psd_is_rejected() {
    let problem = one("min", "2", "-6", "0", "2");
    let certificate = accepted(&problem, "-8");
    let mut forgeries = Vec::new();
    let mut bad = certificate.clone();
    bad.primal[0] = "1".into();
    forgeries.push(bad);
    let mut bad = certificate.clone();
    bad.primal[0] = "3".into();
    forgeries.push(bad);
    let mut bad = certificate.clone();
    bad.dual.fill("0".into());
    forgeries.push(bad);
    let mut bad = certificate.clone();
    bad.dual[0] = "-2".into();
    forgeries.push(bad);
    let mut bad = certificate.clone();
    bad.dual[1] = "1".into();
    forgeries.push(bad);
    let mut bad = certificate.clone();
    bad.psd.diagonal[0] = "-2".into();
    forgeries.push(bad);
    let mut bad = certificate.clone();
    bad.psd.diagonal[0] = "1".into();
    forgeries.push(bad);
    let mut bad = certificate.clone();
    bad.psd.lower[0][0] = "2".into();
    forgeries.push(bad);
    let mut bad = certificate.clone();
    bad.dual.pop();
    forgeries.push(bad);
    let mut bad = certificate.clone();
    bad.version = 2;
    forgeries.push(bad);
    for forged in forgeries {
        let report = verify(&problem, &forged);
        assert!(!report.accepted, "accepted forgery: {forged:?}");
        assert_eq!(report.claim, "none");
        assert!(report.objective.is_none());
    }
    let mut changed = problem.clone();
    changed.linear.sense = "max".into();
    assert!(!verify(&changed, &certificate).accepted);
    let mut changed = problem.clone();
    changed.linear.objective[0] = "-8".into();
    assert!(!verify(&changed, &certificate).accepted);
    let mut changed = problem;
    changed.linear.variables[0].upper = "1".into();
    assert!(!verify(&changed, &certificate).accepted);
}

#[test]
fn qp_row_budget_counts_bounds_and_both_sides_of_equalities() {
    let mut problem = one("min", "2", "0", "0", "1");
    let row = serde_json::from_value(json!({
        "name":"fixed", "coefficients":["1"], "relation":"eq", "rhs":"0"
    }))
    .unwrap();
    problem.linear.constraints = vec![row; 31];
    let certificate = accepted(&problem, "0");
    assert_eq!(certificate.dual.len(), 64);
    problem
        .linear
        .constraints
        .push(problem.linear.constraints[0].clone());
    assert_eq!(solve(&problem).status, "unsupported");
    assert!(!verify(&problem, &certificate).accepted);
}

#[test]
fn nonconvex_unsupported_and_infeasible_inputs_never_get_fake_optimality() {
    for problem in [
        one("min", "-2", "6", "0", "10"),
        one("max", "2", "-6", "0", "10"),
        two([["0", "1"], ["1", "0"]], ["0", "0"], json!([])),
    ] {
        let result = solve(&problem);
        assert_eq!(result.status, "nonconvex", "{result:?}");
        assert!(result.certificate.is_none());
    }
    let mut invalid = one("min", "2", "-6", "0", "10");
    invalid.linear.variables[0].kind = "integer".into();
    assert_eq!(solve(&invalid).status, "unsupported");
    invalid.linear.variables[0].kind = "continuous".into();
    invalid.quadratic[0].push("0".into());
    assert_eq!(solve(&invalid).status, "unsupported");
    let nonsymmetric = two([["2", "1"], ["0", "2"]], ["0", "0"], json!([]));
    assert_eq!(solve(&nonsymmetric).status, "unsupported");
    let infeasible = solve(&one("min", "2", "0", "2", "1"));
    assert_eq!(infeasible.status, "unknown");
    assert!(infeasible.certificate.is_none());
    assert!(infeasible.solution.is_none());
}

#[test]
fn budget_and_cancellation_never_return_a_completed_claim() {
    let problem = one("min", "2", "-6", "0", "2");
    for limit in [0, 1] {
        let result = solve_with_options(
            &problem,
            &SolveOptions {
                active_set_limit: limit,
            },
        );
        assert_eq!(result.status, "active_set_limit");
        assert_eq!(result.active_sets_checked, limit);
        assert!(result.certificate.is_none());
    }
    let flag = AtomicBool::new(true);
    let result =
        solve_with_options_and_cancellation(&problem, &SolveOptions::default(), Some(&flag));
    assert_eq!(result.status, "cancelled");
    assert_eq!(result.active_sets_checked, 0);
    assert!(result.certificate.is_none());
    assert!(result.solution.is_none());
    let flag = AtomicBool::new(false);
    assert_eq!(
        serde_json::to_value(solve(&problem)).unwrap(),
        serde_json::to_value(solve_with_options_and_cancellation(
            &problem,
            &SolveOptions::default(),
            Some(&flag)
        ))
        .unwrap()
    );
}

#[test]
fn arithmetic_overflow_returns_unknown_without_approximating() {
    let problem = one(
        "min",
        "0",
        "-170141183460469231731687303715884105727",
        "0",
        "2",
    );
    let result = solve(&problem);
    assert_eq!(result.status, "arithmetic_limit", "{result:?}");
    assert!(result.certificate.is_none());
}

#[test]
fn separable_quadratics_match_an_independent_analytic_oracle() {
    // Analytic coordinate minima use clamping, not KKT elimination or active sets.
    for seed in 0..30 {
        let a = [1 + seed % 4, 1 + (seed * 3) % 5];
        let b = [seed % 13 - 9, (seed * 7) % 19 - 10];
        let mut expected = Vec::new();
        let mut value = Rational::ZERO;
        for j in 0..2 {
            let a = Rational::new(a[j], 1).unwrap();
            let b = Rational::new(b[j], 1).unwrap();
            let free = b
                .checked_neg()
                .unwrap()
                .checked_div(a.checked_mul(Rational::new(2, 1).unwrap()).unwrap())
                .unwrap();
            let x = if free.is_negative() {
                Rational::ZERO
            } else if free
                .checked_cmp(Rational::new(5, 1).unwrap())
                .unwrap()
                .is_gt()
            {
                Rational::new(5, 1).unwrap()
            } else {
                free
            };
            expected.push(x.to_string());
            value = value
                .checked_add(
                    a.checked_mul(x)
                        .unwrap()
                        .checked_mul(x)
                        .unwrap()
                        .checked_add(b.checked_mul(x).unwrap())
                        .unwrap(),
                )
                .unwrap();
        }
        let problem = two(
            [
                [&(2 * a[0]).to_string(), "0"],
                ["0", &(2 * a[1]).to_string()],
            ],
            [&b[0].to_string(), &b[1].to_string()],
            json!([]),
        );
        assert_eq!(accepted(&problem, &value.to_string()).primal, expected);
    }
}
