use serde_json::json;
use solver_core::{
    dot, parse_vector, solve_lp, solve_lp_with_rule, validate_model, Model, PivotRule, Rational,
    SolveResult, MAX_LP_CONSTRAINTS, MAX_VARIABLES,
};

fn checked_certificate(model: &Model, result: &SolveResult) {
    let canonical = validate_model(model).unwrap();
    if result.status == "optimal_candidate" {
        let certificate = result.certificate.as_ref().unwrap();
        let x = parse_vector(&certificate.primal).unwrap();
        let y = parse_vector(&certificate.dual).unwrap();
        assert_eq!(x.len(), model.variables.len());
        assert_eq!(y.len(), canonical.b.len());
        for (row, b) in canonical.a.iter().zip(&canonical.b) {
            assert!(!dot(row, &x).unwrap().checked_cmp(*b).unwrap().is_gt());
        }
        assert!(y.iter().all(|v| !v.is_negative()));
        for j in 0..x.len() {
            let column: Vec<_> = canonical.a.iter().map(|row| row[j]).collect();
            assert_eq!(dot(&column, &y).unwrap(), canonical.objective[j]);
        }
        assert_eq!(
            dot(&canonical.objective, &x).unwrap(),
            dot(&canonical.b, &y).unwrap()
        );
    } else if result.status == "infeasible_candidate" {
        let certificate = result.infeasibility_certificate.as_ref().unwrap();
        let y = parse_vector(&certificate.dual).unwrap();
        assert_eq!(y.len(), canonical.b.len());
        assert!(y.iter().all(|v| !v.is_negative()));
        for j in 0..model.variables.len() {
            let column: Vec<_> = canonical.a.iter().map(|row| row[j]).collect();
            assert_eq!(dot(&column, &y).unwrap(), Rational::ZERO);
        }
        assert!(dot(&canonical.b, &y).unwrap().is_negative());
    } else {
        panic!("unexpected result: {result:?}");
    }
}

fn parse(value: serde_json::Value) -> Model {
    serde_json::from_value(value).unwrap()
}

#[test]
fn phase_one_handles_negative_bounds_equalities_and_contradictions() {
    let cases = [
        json!({"name":"negative","sense":"max","variables":[{"name":"x","lower":"-7/3","upper":"4"}],"objective":["2"],"constraints":[{"name":"fix","coefficients":["1"],"relation":"eq","rhs":"-1/3"}]}),
        json!({"name":"empty bounds","sense":"min","variables":[{"name":"x","lower":"2","upper":"1"}],"objective":["0"],"constraints":[]}),
        json!({"name":"zero contradiction","sense":"max","variables":[{"name":"x","lower":"-1","upper":"1"}],"objective":["1"],"constraints":[{"name":"impossible","coefficients":["0"],"relation":"le","rhs":"-1"}]}),
        json!({"name":"two contradictory equalities","sense":"min","variables":[{"name":"x","lower":"-3","upper":"3"}],"objective":["-1"],"constraints":[{"name":"one","coefficients":["1"],"relation":"eq","rhs":"1"},{"name":"two","coefficients":["2"],"relation":"eq","rhs":"3"}]}),
    ];
    for value in cases {
        let model = parse(value);
        let result = solve_lp(&model);
        checked_certificate(&model, &result);
        assert_eq!(result.algorithm, "exact_two_phase_simplex");
        assert_eq!(result.vertices_checked, 0);
    }
}

#[test]
fn degenerate_cycling_example_terminates_with_bland_and_dantzig_fallback() {
    // Classical cycling coefficients; finite upper bounds leave its optimum intact.
    let model = parse(json!({"name":"cycling","sense":"max","variables":[
        {"name":"x1","lower":"0","upper":"100"},{"name":"x2","lower":"0","upper":"100"},
        {"name":"x3","lower":"0","upper":"100"},{"name":"x4","lower":"0","upper":"100"}],
        "objective":["10","-57","-9","-24"],"constraints":[
        {"name":"degenerate1","coefficients":["1/2","-11/2","-5/2","9"],"relation":"le","rhs":"0"},
        {"name":"degenerate2","coefficients":["1/2","-3/2","-1/2","1"],"relation":"le","rhs":"0"},
        {"name":"limit","coefficients":["1","0","0","0"],"relation":"le","rhs":"1"}]}));
    for rule in [PivotRule::Bland, PivotRule::Dantzig] {
        let result = solve_lp_with_rule(&model, 100, rule);
        assert_eq!(
            result.objective.as_deref(),
            Some("1"),
            "{rule:?}: {result:?}"
        );
        assert!(result.iterations < 100);
        checked_certificate(&model, &result);
    }
}

#[test]
fn iteration_budget_is_shared_by_both_phases_and_has_no_fake_proof() {
    let model = parse(
        json!({"name":"budget","sense":"max","variables":[{"name":"x","lower":"0","upper":"10"}],"objective":["1"],"constraints":[{"name":"floor","coefficients":["1"],"relation":"ge","rhs":"2"}]}),
    );
    for rule in [PivotRule::Bland, PivotRule::Dantzig] {
        for limit in [0, 1] {
            let result = solve_lp_with_rule(&model, limit, rule);
            assert_eq!(result.status, "iteration_limit");
            assert!(result.iterations <= limit);
            assert!(result.certificate.is_none());
            assert!(result.infeasibility_certificate.is_none());
        }
    }
    checked_certificate(&model, &solve_lp(&model));
}

#[test]
fn larger_transportation_uses_sixty_four_variables() {
    let n = 8;
    let mut variables = Vec::new();
    let mut objective = Vec::new();
    for i in 0..n {
        for j in 0..n {
            variables.push(json!({"name":format!("x{i}_{j}"),"lower":"0","upper":"1"}));
            objective.push(if i == j { "1" } else { "2" });
        }
    }
    let mut constraints = Vec::new();
    for i in 0..n {
        let coefficients: Vec<_> = (0..n * n)
            .map(|j| if j / n == i { "1" } else { "0" })
            .collect();
        constraints.push(json!({"name":format!("supply{i}"),"coefficients":coefficients,"relation":"eq","rhs":"1"}));
    }
    for i in 0..n {
        let coefficients: Vec<_> = (0..n * n)
            .map(|j| if j % n == i { "1" } else { "0" })
            .collect();
        constraints.push(json!({"name":format!("demand{i}"),"coefficients":coefficients,"relation":"eq","rhs":"1"}));
    }
    let model = parse(
        json!({"name":"8x8 transport","sense":"min","variables":variables,"objective":objective,"constraints":constraints}),
    );
    assert_eq!(model.variables.len(), MAX_VARIABLES);
    let result = solve_lp(&model);
    assert_eq!(result.objective.as_deref(), Some("8"), "{result:?}");
    checked_certificate(&model, &result);
}

#[test]
fn supports_full_constraint_limit_and_rejects_one_more() {
    let constraints: Vec<_> = (0..MAX_LP_CONSTRAINTS)
        .map(|i| json!({"name":format!("bound{i}"),"coefficients":["1"],"relation":"le","rhs":"2"}))
        .collect();
    let mut model = parse(
        json!({"name":"many constraints","sense":"max","variables":[{"name":"x","lower":"-1","upper":"3"}],"objective":["1"],"constraints":constraints}),
    );
    let result = solve_lp(&model);
    assert_eq!(result.objective.as_deref(), Some("2"));
    checked_certificate(&model, &result);
    model.constraints.push(model.constraints[0].clone());
    assert_eq!(solve_lp(&model).status, "unsupported");
}

#[test]
fn transportation_product_example_has_exact_cost_140() {
    let supply = [20, 30, 25];
    let demand = [10, 20, 25, 20];
    let costs = [2, 4, 5, 2, 3, 1, 3, 6, 4, 3, 2, 5];
    let variables: Vec<_> = (0..12).map(|k| json!({"name":format!("x{k}"),"lower":"0","upper":supply[k/4].min(demand[k%4]).to_string()})).collect();
    let mut constraints = Vec::new();
    for i in 0..3 {
        let coefficients: Vec<_> = (0..12)
            .map(|j| if j / 4 == i { "1" } else { "0" })
            .collect();
        constraints.push(json!({"name":format!("supply{i}"),"coefficients":coefficients,"relation":"le","rhs":supply[i].to_string()}));
    }
    for i in 0..4 {
        let coefficients: Vec<_> = (0..12)
            .map(|j| if j % 4 == i { "1" } else { "0" })
            .collect();
        constraints.push(json!({"name":format!("demand{i}"),"coefficients":coefficients,"relation":"ge","rhs":demand[i].to_string()}));
    }
    let model = parse(
        json!({"name":"12-variable transport","sense":"min","variables":variables,"objective":costs.map(|v| v.to_string()),"constraints":constraints}),
    );
    let result = solve_lp(&model);
    assert_eq!(result.objective.as_deref(), Some("140"), "{result:?}");
    checked_certificate(&model, &result);
}

#[test]
fn eight_product_example_has_exact_fractional_profit() {
    let profits = [18, 25, 22, 32, 16, 28, 35, 24];
    let limits = [20, 18, 16, 15, 25, 12, 10, 20];
    let matrix = [
        [2, 3, 2, 4, 1, 3, 4, 2],
        [1, 2, 3, 2, 1, 4, 3, 2],
        [3, 2, 4, 5, 2, 3, 6, 3],
    ];
    let rhs = [120, 100, 180];
    let variables: Vec<_> = (0..8)
        .map(|i| json!({"name":format!("product{i}"),"lower":"0","upper":limits[i].to_string()}))
        .collect();
    let constraints: Vec<_> = (0..3).map(|i| json!({"name":format!("resource{i}"),"coefficients":matrix[i].map(|v| v.to_string()),"relation":"le","rhs":rhs[i].to_string()})).collect();
    let model = parse(
        json!({"name":"8-product planning","sense":"max","variables":variables,"objective":profits.map(|v| v.to_string()),"constraints":constraints}),
    );
    let result = solve_lp(&model);
    assert_eq!(result.objective.as_deref(), Some("15095/11"), "{result:?}");
    checked_certificate(&model, &result);
}

#[test]
fn integer_and_binary_kinds_are_explicit_relaxations() {
    let mut model = parse(
        json!({"name":"relaxation","sense":"max","variables":[{"name":"x","kind":"binary","lower":"0","upper":"1"}],"objective":["1"],"constraints":[{"name":"fraction","coefficients":["2"],"relation":"le","rhs":"1"}]}),
    );
    let result = solve_lp(&model);
    assert_eq!(result.solution.as_ref().unwrap(), &["1/2"]);
    checked_certificate(&model, &result);
    model.variables[0].upper = "2".into();
    assert_eq!(solve_lp(&model).status, "unsupported");
    model.variables[0].kind = "integer".into();
    assert_eq!(solve_lp(&model).solution.as_ref().unwrap(), &["1/2"]);
    model.variables[0].kind = "typo".into();
    assert_eq!(solve_lp(&model).status, "unsupported");
}

#[test]
fn integer_helpers_have_mathematical_negative_rounding() {
    for (text, floor, ceil, integer) in [
        ("-7/3", -3, -2, false),
        ("7/3", 2, 3, false),
        ("-2", -2, -2, true),
        ("0", 0, 0, true),
    ] {
        let value: Rational = text.parse().unwrap();
        assert_eq!(value.floor().unwrap(), floor);
        assert_eq!(value.ceil().unwrap(), ceil);
        assert_eq!(value.is_integer(), integer);
    }
}

// Independent 2-D oracle: intersect every pair using Cramer's formula. It shares
// exact arithmetic and model semantics, but no simplex tableau or pivot logic.
fn vertex_optimum(model: &Model) -> Option<Rational> {
    let canonical = validate_model(model).unwrap();
    let mut best: Option<Rational> = None;
    for i in 0..canonical.a.len() {
        for j in i + 1..canonical.a.len() {
            let a = &canonical.a[i];
            let b = &canonical.a[j];
            let determinant = a[0]
                .checked_mul(b[1])
                .unwrap()
                .checked_sub(a[1].checked_mul(b[0]).unwrap())
                .unwrap();
            if determinant.is_zero() {
                continue;
            }
            let x = canonical.b[i]
                .checked_mul(b[1])
                .unwrap()
                .checked_sub(a[1].checked_mul(canonical.b[j]).unwrap())
                .unwrap()
                .checked_div(determinant)
                .unwrap();
            let y = a[0]
                .checked_mul(canonical.b[j])
                .unwrap()
                .checked_sub(canonical.b[i].checked_mul(b[0]).unwrap())
                .unwrap()
                .checked_div(determinant)
                .unwrap();
            if canonical
                .a
                .iter()
                .zip(&canonical.b)
                .all(|(row, &rhs)| !dot(row, &[x, y]).unwrap().checked_cmp(rhs).unwrap().is_gt())
            {
                let objective = dot(&canonical.objective, &[x, y]).unwrap();
                if best.is_none_or(|old| objective.checked_cmp(old).unwrap().is_gt()) {
                    best = Some(objective);
                }
            }
        }
    }
    best
}

#[test]
fn deterministic_random_small_lps_match_independent_vertex_oracle() {
    let mut seed = 0x3bd7_986c_u64;
    let mut next = |bound: i64| -> i64 {
        seed = seed
            .wrapping_mul(6364136223846793005)
            .wrapping_add(1442695040888963407);
        ((seed >> 32) % bound as u64) as i64
    };
    for case in 0..180 {
        let sense = if case % 2 == 0 { "min" } else { "max" };
        let objective = [(next(9) - 4).to_string(), (next(9) - 4).to_string()];
        let constraints: Vec<_> = (0..next(7)).map(|index| {
            let relation = match next(5) { 0 => "eq", 1|2 => "ge", _ => "le" };
            json!({"name":format!("r{index}"),"coefficients":[(next(7)-3).to_string(),(next(7)-3).to_string()],"relation":relation,"rhs":(next(13)-6).to_string()})
        }).collect();
        let model = parse(
            json!({"name":format!("random{case}"),"sense":sense,"variables":[{"name":"x","lower":"-3","upper":"4"},{"name":"y","lower":"-2","upper":"5"}],"objective":objective,"constraints":constraints}),
        );
        let expected = vertex_optimum(&model);
        for rule in [PivotRule::Bland, PivotRule::Dantzig] {
            let result = solve_lp_with_rule(&model, 10_000, rule);
            match expected {
                Some(expected) => {
                    let actual: Rational = result
                        .objective
                        .as_ref()
                        .unwrap_or_else(|| panic!("case {case}: {result:?}"))
                        .parse()
                        .unwrap();
                    let signed = if sense == "min" {
                        actual.checked_neg().unwrap()
                    } else {
                        actual
                    };
                    assert_eq!(signed, expected, "case {case}");
                }
                None => assert_eq!(
                    result.status, "infeasible_candidate",
                    "case {case}: {result:?}"
                ),
            }
            checked_certificate(&model, &result);
        }
    }
}

#[test]
fn dantzig_candidate_reduces_pivots_without_changing_exact_optimum() {
    let model = parse(json!({
        "name": "ranked allocations", "sense": "max",
        "variables": (1..=8).map(|i| json!({"name":format!("x{i}"), "lower":"0", "upper":"1"})).collect::<Vec<_>>(),
        "objective": (1..=8).map(|i| i.to_string()).collect::<Vec<_>>(),
        "constraints": [{"name":"capacity", "coefficients": vec!["1";8], "relation":"le", "rhs":"1"}]
    }));
    let baseline = solve_lp(&model);
    let candidate = solve_lp_with_rule(&model, 10_000, PivotRule::Dantzig);
    assert_eq!(baseline.objective.as_deref(), Some("8"));
    assert_eq!(candidate.objective, baseline.objective);
    assert!(candidate.iterations < baseline.iterations);
    checked_certificate(&model, &candidate);
}
