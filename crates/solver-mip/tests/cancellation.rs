use serde_json::json;
use solver_core::Model;
use solver_mip::{solve_with_options, solve_with_options_and_cancellation, SolveOptions};
use std::sync::atomic::AtomicBool;

fn model(relation: &str, rhs: &str) -> Model {
    serde_json::from_value(json!({
        "name": "cancellable MIP", "sense": "max",
        "variables": [{"name": "x", "lower": "0", "upper": "3", "kind": "integer"}],
        "objective": ["1"],
        "constraints": [{"name": "limit", "coefficients": ["2"], "relation": relation, "rhs": rhs}]
    }))
    .unwrap()
}

#[test]
fn precancelled_mip_returns_no_complete_tree_or_claim() {
    let cancellation = AtomicBool::new(true);
    for model in [model("le", "5"), model("eq", "1")] {
        let result = solve_with_options_and_cancellation(
            &model,
            &SolveOptions::default(),
            Some(&cancellation),
        );
        assert_eq!(result.status, "cancelled");
        assert_eq!(result.termination_reason, "cancelled");
        assert_eq!(result.nodes_explored, 0);
        assert_eq!(result.lp_iterations, 0);
        assert!(result.open_nodes > 0);
        assert!(result.solution.is_none());
        assert!(result.objective.is_none());
        assert!(result.mip_certificate.is_none());
    }
}

#[test]
fn inactive_mip_flag_preserves_results_and_budgets() {
    let cancellation = AtomicBool::new(false);
    for model in [model("le", "5"), model("eq", "1")] {
        for options in [
            SolveOptions::default(),
            SolveOptions {
                node_limit: 1,
                ..SolveOptions::default()
            },
            SolveOptions {
                iteration_limit: 1,
                ..SolveOptions::default()
            },
        ] {
            let expected = solve_with_options(&model, &options);
            for flag in [None, Some(&cancellation)] {
                let actual = solve_with_options_and_cancellation(&model, &options, flag);
                assert_eq!(
                    serde_json::to_value(actual).unwrap(),
                    serde_json::to_value(&expected).unwrap()
                );
            }
        }
    }
}
