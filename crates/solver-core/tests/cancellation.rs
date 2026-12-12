use serde_json::json;
use solver_core::{
    solve_lp_with_limit_and_cancellation, solve_lp_with_rule, solve_lp_with_rule_and_cancellation,
    Model, PivotRule,
};
use std::sync::atomic::AtomicBool;

fn model(rhs: &str) -> Model {
    serde_json::from_value(json!({
        "name": "cancellable LP", "sense": "max",
        "variables": [{"name": "x", "lower": "0", "upper": "10"}],
        "objective": ["1"],
        "constraints": [{"name": "floor", "coefficients": ["1"], "relation": "ge", "rhs": rhs}]
    }))
    .unwrap()
}

#[test]
fn precancelled_lp_returns_no_optimality_or_infeasibility_claim() {
    let cancellation = AtomicBool::new(true);
    for rhs in ["2", "11"] {
        let result = solve_lp_with_limit_and_cancellation(&model(rhs), 10_000, Some(&cancellation));
        assert_eq!(result.status, "cancelled");
        assert_eq!(result.iterations, 0);
        assert!(result.solution.is_none());
        assert!(result.objective.is_none());
        assert!(result.certificate.is_none());
        assert!(result.infeasibility_certificate.is_none());
    }
}

#[test]
fn inactive_lp_flag_preserves_results_policies_and_shared_budgets() {
    let cancellation = AtomicBool::new(false);
    for rhs in ["2", "11"] {
        let model = model(rhs);
        for rule in [PivotRule::Bland, PivotRule::Dantzig] {
            for limit in [0, 1, 10_000] {
                let expected = solve_lp_with_rule(&model, limit, rule);
                for flag in [None, Some(&cancellation)] {
                    let actual = solve_lp_with_rule_and_cancellation(&model, limit, rule, flag);
                    assert_eq!(
                        serde_json::to_value(actual).unwrap(),
                        serde_json::to_value(&expected).unwrap()
                    );
                }
            }
        }
    }
}
