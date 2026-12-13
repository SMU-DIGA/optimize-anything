//! Compare the dense solver with the same feasible region embedded in a larger
//! LP. The additional variables are fixed at zero and carry no objective.
use solver_checker::{verify, verify_infeasibility};
use solver_core::{
    solve_lp, solve_lp_with_limit, solve_lp_with_limit_and_cancellation, solve_lp_with_rule,
    Constraint, Model, PivotRule, Variable, MAX_VARIABLES,
};
use std::sync::atomic::AtomicBool;

fn expand(mut lp: Model) -> Model {
    let n = MAX_VARIABLES + 1;
    for j in lp.variables.len()..n {
        lp.variables.push(Variable {
            name: format!("padding{j}"),
            lower: "0".into(),
            upper: "0".into(),
            kind: "continuous".into(),
            unit: None,
        });
    }
    lp.objective.resize(n, "0".into());
    for row in &mut lp.constraints {
        row.coefficients.resize(n, "0".into());
    }
    lp
}

#[test]
fn independent_replay_differential_regression() {
    // Small signed rational models, nonzero lower bounds, equalities and both senses.
    let mut seed = 137_u64;
    let mut next = || {
        seed = seed.wrapping_mul(6364136223846793005).wrapping_add(1);
        ((seed >> 32) % 9) as i32 - 4
    };
    let mut counts = [0, 0];
    for sample in 0..100 {
        let n = 2 + sample % 4;
        let lp = Model {
            name: format!("case {sample}"),
            sense: if sample % 2 == 0 { "min" } else { "max" }.into(),
            objective: (0..n).map(|_| format!("{}/3", next())).collect(),
            variables: (0..n)
                .map(|j| Variable {
                    name: format!("x{j}"),
                    lower: "-3/2".into(),
                    upper: "2".into(),
                    kind: "continuous".into(),
                    unit: None,
                })
                .collect(),
            constraints: (0..5)
                .map(|i| Constraint {
                    name: format!("c{i}"),
                    coefficients: (0..n).map(|_| next().to_string()).collect(),
                    relation: if i == 0 && sample % 3 == 0 {
                        "eq"
                    } else if i % 2 == 0 {
                        "ge"
                    } else {
                        "le"
                    }
                    .into(),
                    rhs: format!("{}/2", next()),
                })
                .collect(),
            objective_unit: None,
            assumptions: vec![],
        };
        let dense = solve_lp(&lp);
        let padded = expand(lp);
        for rule in [PivotRule::Bland, PivotRule::Dantzig] {
            let sparse = solve_lp_with_rule(&padded, 10_000, rule);
            assert_eq!(dense.status, sparse.status, "case {sample}");
            assert_eq!(dense.objective, sparse.objective, "case {sample}");
            if let Some(mut proof) = sparse.certificate {
                assert!(verify(&padded, &proof).accepted);
                proof.primal[n] = "1".into();
                assert!(!verify(&padded, &proof).accepted);
                counts[0] += 1;
            } else {
                let mut proof = sparse.infeasibility_certificate.unwrap();
                assert!(verify_infeasibility(&padded, &proof).accepted);
                proof.dual.fill("0".into());
                assert!(!verify_infeasibility(&padded, &proof).accepted);
                counts[1] += 1;
            }
        }
    }
    assert!(counts.into_iter().all(|n| n > 0));
}

fn fixture() -> Model {
    expand(
        serde_json::from_value(serde_json::json!({
            "name":"phase one", "sense":"max",
            "variables":[{"name":"x","lower":"-1","upper":"4"}],
            "objective":["1"],
            "constraints":[{"name":"floor","coefficients":["1"],"relation":"ge","rhs":"2"}]
        }))
        .unwrap(),
    )
}

#[test]
fn limits_cancellation_and_overflow_never_issue_claims() {
    let model = fixture();
    let flag = AtomicBool::new(true);
    let aborted = solve_lp_with_limit_and_cancellation(&model, 100, Some(&flag));
    assert_eq!(aborted.status, "cancelled");
    let limited = solve_lp_with_limit(&model, 1);
    assert_eq!(limited.status, "iteration_limit");
    assert_eq!(limited.iterations, 1);
    let mut bad = model.clone();
    bad.objective[0] = i128::MAX.to_string();
    let overflow = solve_lp(&bad);
    assert_eq!(overflow.status, "arithmetic_limit");
    for r in [aborted, limited, overflow] {
        assert!(r.solution.is_none() && r.objective.is_none());
        assert!(r.certificate.is_none() && r.infeasibility_certificate.is_none());
    }
    let mut bad = model.clone();
    bad.variables[0].kind = "integer".into();
    assert_eq!(solve_lp(&bad).status, "unsupported");
    let mut bad = model;
    bad.variables[1].upper = "-1".into();
    assert!(
        verify_infeasibility(&bad, &solve_lp(&bad).infeasibility_certificate.unwrap()).accepted
    );
}

#[test]
fn cycling_example_terminates_with_a_checked_optimum() {
    let model = expand(serde_json::from_value(serde_json::json!({
        "name":"cycling","sense":"max","objective":["10","-57","-9","-24"],
        "variables": (0..4).map(|i| serde_json::json!({"name":i.to_string(),"lower":"0","upper":"100"})).collect::<Vec<_>>(),
        "constraints":[
            {"name":"a","coefficients":["1","-11","-5","18"],"relation":"le","rhs":"0"},
            {"name":"b","coefficients":["1","-3","-1","2"],"relation":"le","rhs":"0"},
            {"name":"c","coefficients":["1","0","0","0"],"relation":"le","rhs":"1"}
        ]
    })).unwrap());
    let answer = solve_lp_with_limit(&model, 100);
    assert_eq!(answer.objective.as_deref(), Some("1"));
    assert!(verify(&model, &answer.certificate.unwrap()).accepted);
}
