use serde_json::json;
use solver_core::{solve, validate_model, Model, Rational};

fn model(value: serde_json::Value) -> Model {
    serde_json::from_value(value).unwrap()
}
fn production() -> Model {
    model(
        json!({"name":"production","sense":"max","variables":[{"name":"x","lower":"0","upper":"4"},{"name":"y","lower":"0","upper":"4"}],"objective":["3","2"],"constraints":[{"name":"capacity","coefficients":["1","1"],"relation":"le","rhs":"4"},{"name":"time","coefficients":["2","1"],"relation":"le","rhs":"5"}]}),
    )
}
#[test]
fn bounded_production_has_exact_solution_and_multipliers() {
    let result = solve(&production());
    assert_eq!(result.status, "optimal_candidate");
    assert_eq!(result.solution.unwrap(), vec!["1", "3"]);
    assert_eq!(result.objective.as_deref(), Some("9"));
    assert_eq!(
        result.certificate.unwrap().dual,
        vec!["1", "1", "0", "0", "0", "0"]
    );
}
#[test]
fn negative_variable_and_minimization_use_the_original_objective_sign() {
    let input = model(
        json!({"name":"minimum","sense":"min","variables":[{"name":"x","lower":"-5","upper":"2"}],"objective":["3/2"],"constraints":[]}),
    );
    let result = solve(&input);
    assert_eq!(result.solution.unwrap(), vec!["-5"]);
    assert_eq!(result.objective.as_deref(), Some("-15/2"));
    assert_eq!(result.certificate.unwrap().dual, vec!["0", "3/2"]);
}
#[test]
fn equality_and_ge_are_normalized_in_documented_order() {
    let input = model(
        json!({"name":"equal","sense":"max","variables":[{"name":"x","lower":"0","upper":"10"},{"name":"y","lower":"0","upper":"10"}],"objective":["1","0"],"constraints":[{"name":"sum","coefficients":["1","1"],"relation":"eq","rhs":"3"},{"name":"floor","coefficients":["0","1"],"relation":"ge","rhs":"1"}]}),
    );
    let canonical = validate_model(&input).unwrap();
    assert_eq!(
        canonical
            .b
            .iter()
            .map(ToString::to_string)
            .collect::<Vec<_>>(),
        vec!["3", "-3", "-1", "10", "0", "10", "0"]
    );
    let result = solve(&input);
    assert_eq!(result.solution.unwrap(), vec!["2", "1"]);
    assert_eq!(result.objective.as_deref(), Some("2"));
}
#[test]
fn degenerate_single_point_and_zero_objective_have_certificates() {
    let mut input = production();
    input.variables[0].lower = "1".into();
    input.variables[0].upper = "1".into();
    input.variables[1].lower = "3".into();
    input.variables[1].upper = "3".into();
    let result = solve(&input);
    assert_eq!(result.status, "optimal_candidate");
    input.objective = vec!["0".into(), "0".into()];
    let zero = solve(&input);
    assert_eq!(zero.status, "optimal_candidate");
    assert_eq!(zero.objective.as_deref(), Some("0"));
    assert!(zero.certificate.unwrap().dual.iter().all(|y| y == "0"));
}
#[test]
fn inconsistent_constraints_produce_a_certificate_candidate() {
    let mut input = production();
    input.constraints[0].rhs = "-1".into();
    let result = solve(&input);
    assert_eq!(result.status, "infeasible_candidate");
    assert!(result.certificate.is_none());
    assert!(result.infeasibility_certificate.is_some());
    input.constraints.clear();
    input.variables[0].lower = "5".into();
    assert_eq!(solve(&input).status, "infeasible_candidate");
}
#[test]
fn decimals_and_fractions_stay_exact() {
    let input = model(
        json!({"name":"fraction","sense":"max","variables":[{"name":"x","lower":"0","upper":"1"}],"objective":["0.1"],"constraints":[{"name":"limit","coefficients":["3"],"relation":"le","rhs":"1"}]}),
    );
    let result = solve(&input);
    assert_eq!(result.solution.unwrap(), vec!["1/3"]);
    assert_eq!(result.objective.as_deref(), Some("1/30"));
    assert_eq!(result.certificate.unwrap().dual, vec!["1/30", "0", "0"]);
}
#[test]
fn four_variables_support_a_real_balancing_lp() {
    let input = model(
        json!({"name":"balance","sense":"min","variables":[{"name":"x","lower":"0","upper":"10"},{"name":"y","lower":"0","upper":"10"},{"name":"u","lower":"0","upper":"10"},{"name":"v","lower":"0","upper":"10"}],"objective":["0","0","1","1"],"constraints":[{"name":"capacity","coefficients":["1","1","0","0"],"relation":"eq","rhs":"5"},{"name":"x_target_positive","coefficients":["1","0","-1","0"],"relation":"le","rhs":"2"},{"name":"x_target_negative","coefficients":["-1","0","-1","0"],"relation":"le","rhs":"-2"},{"name":"y_target_positive","coefficients":["0","1","0","-1"],"relation":"le","rhs":"3"},{"name":"y_target_negative","coefficients":["0","-1","0","-1"],"relation":"le","rhs":"-3"}]}),
    );
    let result = solve(&input);
    assert_eq!(result.status, "optimal_candidate");
    assert_eq!(result.solution.unwrap(), vec!["2", "3", "0", "0"]);
    assert_eq!(result.objective.as_deref(), Some("0"));
}
#[test]
fn arithmetic_overflow_is_unknown_not_approximate() {
    let mut input = production();
    input.objective[0] = i128::MAX.to_string();
    input.variables[0].upper = "2".into();
    input.constraints.clear();
    let result = solve(&input);
    assert_eq!(result.status, "arithmetic_limit");
    assert!(result.certificate.is_none());
    input.objective[0] = format!("{}0", i128::MAX);
    assert_eq!(solve(&input).status, "arithmetic_limit");
}
#[test]
fn invalid_or_unsupported_models_fail_explicitly() {
    let mut input = production();
    input.objective.pop();
    assert_eq!(solve(&input).status, "unsupported");
    let mut input = production();
    input.variables[0].upper = "Infinity".into();
    assert_eq!(solve(&input).status, "unsupported");
    let mut input = production();
    input.variables[1].name = "x".into();
    assert_eq!(solve(&input).status, "unsupported");
    let mut input = production();
    input.variables.clear();
    assert_eq!(solve(&input).status, "unsupported");
}
#[test]
fn rational_normalization_and_signed_arithmetic_are_exact() {
    assert_eq!("-0.125".parse::<Rational>().unwrap().to_string(), "-1/8");
    assert_eq!("2/-4".parse::<Rational>().unwrap().to_string(), "-1/2");
    assert_eq!("-.5".parse::<Rational>().unwrap().to_string(), "-1/2");
    for a in -8..=8_i128 {
        for b in 1..=8_i128 {
            for c in -8..=8_i128 {
                for d in 1..=8_i128 {
                    let left = Rational::new(a, b).unwrap();
                    let right = Rational::new(c, d).unwrap();
                    assert_eq!(
                        left.checked_add(right).unwrap(),
                        Rational::new(a * d + c * b, b * d).unwrap()
                    );
                    assert_eq!(
                        left.checked_sub(right).unwrap(),
                        Rational::new(a * d - c * b, b * d).unwrap()
                    );
                    assert_eq!(
                        left.checked_mul(right).unwrap(),
                        Rational::new(a * c, b * d).unwrap()
                    );
                    assert_eq!(left.checked_cmp(right).unwrap(), (a * d).cmp(&(c * b)));
                    if c != 0 {
                        assert_eq!(
                            left.checked_div(right).unwrap(),
                            Rational::new(a * d, b * c).unwrap()
                        );
                    }
                }
            }
        }
    }
}
#[test]
fn malformed_rationals_and_limits_do_not_panic() {
    for input in [
        "", "1/0", "1/2/3", "NaN", "1e5", ".", "--1", "1..2", "-", "1. 5",
    ] {
        assert!(input.parse::<Rational>().is_err(), "{input}");
    }
    assert!(Rational::new(i128::MIN, 1).is_err());
    assert!(Rational::new(1, i128::MIN).is_err());
    assert!(Rational::new(i128::MAX, 1)
        .unwrap()
        .checked_add(Rational::ONE)
        .is_err());
    assert_eq!(
        Rational::new(i128::MAX, 2)
            .unwrap()
            .checked_mul(Rational::new(2, i128::MAX).unwrap())
            .unwrap(),
        Rational::ONE
    );
}
