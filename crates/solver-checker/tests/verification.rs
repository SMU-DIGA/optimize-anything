use serde_json::json;
use solver_checker::verify;
use solver_core::{solve, Certificate, Model};

fn production() -> Model {
    serde_json::from_value(json!({"name":"production","sense":"max","variables":[{"name":"x","lower":"0","upper":"4"},{"name":"y","lower":"0","upper":"4"}],"objective":["3","2"],"constraints":[{"name":"capacity","coefficients":["1","1"],"relation":"le","rhs":"4"},{"name":"time","coefficients":["2","1"],"relation":"le","rhs":"5"}]})).unwrap()
}
fn known_certificate() -> Certificate {
    Certificate {
        version: 1,
        primal: vec!["1".into(), "3".into()],
        dual: ["1", "1", "0", "0", "0", "0"].map(String::from).to_vec(),
    }
}
#[test]
fn checks_a_hand_written_certificate_without_solver() {
    let result = verify(&production(), &known_certificate());
    assert!(result.accepted, "{}", result.message);
    assert_eq!(result.claim, "exact_optimal");
    assert!(!result.kernel_formally_verified);
    assert!(result.checks.iter().all(|check| check.passed));
}
#[test]
fn tampered_infeasible_primal_is_rejected() {
    let mut certificate = known_certificate();
    certificate.primal[0] = "2".into();
    let result = verify(&production(), &certificate);
    assert!(!result.accepted);
    assert!(result
        .checks
        .iter()
        .any(|check| !check.passed && check.name.starts_with("primal_row")));
}
#[test]
fn feasible_but_suboptimal_primal_is_rejected_by_gap() {
    let mut certificate = known_certificate();
    certificate.primal = vec!["0".into(), "0".into()];
    let result = verify(&production(), &certificate);
    assert!(!result.accepted);
    assert_eq!(result.checks.last().unwrap().name, "objective_equality");
}
#[test]
fn negative_or_wrong_dual_is_rejected() {
    let mut certificate = known_certificate();
    certificate.dual[0] = "-1".into();
    assert!(!verify(&production(), &certificate).accepted);
    certificate.dual[0] = "2".into();
    assert!(!verify(&production(), &certificate).accepted);
}
#[test]
fn certificate_cannot_prove_a_tampered_objective_or_tighter_constraint() {
    let mut model = production();
    model.objective[0] = "4".into();
    assert!(!verify(&model, &known_certificate()).accepted);
    let mut model = production();
    model.constraints[1].rhs = "4".into();
    assert!(!verify(&model, &known_certificate()).accepted);
}
#[test]
fn wrong_versions_dimensions_and_arithmetic_are_rejected() {
    let mut certificate = known_certificate();
    certificate.version = 2;
    assert!(!verify(&production(), &certificate).accepted);
    certificate.version = 1;
    certificate.dual.pop();
    assert!(!verify(&production(), &certificate).accepted);
    let mut certificate = known_certificate();
    certificate.primal[0] = format!("{}0", i128::MAX);
    let verification = verify(&production(), &certificate);
    assert!(!verification.accepted);
    assert_eq!(verification.claim, "unverified");
}
#[test]
fn end_to_end_minimum_equality_fraction_and_zero_goal() {
    let model: Model = serde_json::from_value(json!({"name":"min","sense":"min","variables":[{"name":"x","lower":"-10","upper":"10"},{"name":"y","lower":"-10","upper":"10"}],"objective":["0.5","1/3"],"constraints":[{"name":"sum","coefficients":["1","1"],"relation":"eq","rhs":"1"},{"name":"floor","coefficients":["1","0"],"relation":"ge","rhs":"-2"}]})).unwrap();
    let result = solve(&model);
    assert_eq!(result.objective.as_deref(), Some("0"));
    assert!(verify(&model, &result.certificate.unwrap()).accepted);
    let mut zero = model;
    zero.objective = vec!["0".into(), "0".into()];
    assert!(verify(&zero, &solve(&zero).certificate.unwrap()).accepted);
}
#[test]
fn independent_checker_rejects_missing_bound_multipliers() {
    let model: Model = serde_json::from_value(json!({"name":"box","sense":"max","variables":[{"name":"x","lower":"-2","upper":"3"}],"objective":["1"],"constraints":[]})).unwrap();
    let valid = Certificate {
        version: 1,
        primal: vec!["3".into()],
        dual: vec!["1".into(), "0".into()],
    };
    assert!(verify(&model, &valid).accepted);
    let missing = Certificate {
        version: 1,
        primal: vec!["3".into()],
        dual: vec![],
    };
    assert!(!verify(&model, &missing).accepted);
}

#[test]
fn handwritten_farkas_certificate_checks_without_optimization() {
    use solver_checker::verify_infeasibility;
    use solver_core::InfeasibilityCertificate;
    let model:Model=serde_json::from_value(json!({"name":"contradiction","sense":"max","variables":[{"name":"x","lower":"0","upper":"1"}],"objective":["1"],"constraints":[{"name":"too_large","coefficients":["1"],"relation":"ge","rhs":"2"}]})).unwrap();
    let mut certificate = InfeasibilityCertificate {
        version: 1,
        dual: vec!["1".into(), "1".into(), "0".into()],
    };
    let report = verify_infeasibility(&model, &certificate);
    assert!(report.accepted, "{}", report.message);
    assert_eq!(report.claim, "exact_infeasible");
    certificate.dual[1] = "0".into();
    assert!(!verify_infeasibility(&model, &certificate).accepted);
}
