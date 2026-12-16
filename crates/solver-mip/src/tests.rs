use super::*;
use serde_json::json;
use solver_checker::verify_mip;

fn example(kinds: &[(&str, i32)], costs: &[i32], constraints: &[(&str, &[&str], &str)]) -> Model {
    let variables=kinds.iter().enumerate().map(|(i,(kind,upper))|
        json!({"name":format!("x{i}"),"kind":kind,"lower":"0","upper":upper.to_string()})).collect::<Vec<_>>();
    let rows=constraints.iter().enumerate().map(|(i,(rel,a,b))|
        json!({"name":format!("r{i}"),"relation":rel,"coefficients":a,"rhs":b})).collect::<Vec<_>>();
    serde_json::from_value(json!({"name":"limited test","variables":variables,
        "sense":"max","objective":costs.iter().map(ToString::to_string).collect::<Vec<_>>(),"constraints":rows})).unwrap()
}

fn limited(model: &Model, expected: &str) -> SolveResult {
    let r = solve_with_limit(model, 1);
    assert_eq!(r.status, "node_limit", "{r:?}");
    assert_eq!(r.nodes_explored, 1);
    assert_eq!(r.objective.as_deref(), Some(expected), "{r:?}");
    assert!(verify_feasible(model, r.solution.as_ref().unwrap()).accepted);
    assert!(r.mip_certificate.is_none());
    assert_eq!(
        r.root_prices.as_ref().unwrap().len(),
        validate_model(model).unwrap().b.len()
    );
    assert!(serde_json::to_value(&r)
        .unwrap()
        .get("root_prices")
        .is_none());
    let full = solve(model);
    assert!(full.root_prices.is_none());
    assert!(verify_mip(model, &full.mip_certificate.unwrap()).accepted);
    r
}

#[test]
fn root_recovery_keeps_the_integer_proof_and_shared_pivot_limit() {
    let a = 10i128.pow(20);
    let model = example(
        &[("integer", 4); 2],
        &[1, 1],
        &[
            ("le", &["0", &a.to_string()], &(2 * a + 1).to_string()),
            ("le", &["0", &(a + 1).to_string()], &(2 * a + 3).to_string()),
            ("le", &["0", "1"], "1"),
        ],
    );
    let full = solve(&model);
    assert_eq!(full.nodes_explored, 1);
    assert_eq!(full.objective.as_deref(), Some("5"));
    assert!(verify_mip(&model, &full.mip_certificate.unwrap()).accepted);
    assert!(full.lp_iterations > 1);
    for iteration_limit in 1..full.lp_iterations {
        let r = solve_with_options(
            &model,
            &SolveOptions {
                node_limit: 1,
                iteration_limit,
            },
        );
        assert!(r.lp_iterations <= iteration_limit);
        assert!(r.mip_certificate.is_none());
    }
}

#[test]
fn parity_recovers_private_even_slack() {
    let model = example(
        &[("binary", 1), ("integer", 2)],
        &[-1, 0],
        &[("eq", &["3", "2"], "3")],
    );
    let lp = validate_model(&model).unwrap();
    assert_eq!(seeds::parity(&model, &lp, None).unwrap(), ["1", "0"]);
    limited(&model, "-1");
}

#[test]
fn residual_cost_two_and_pair_repair_obey_bounds() {
    let model = example(
        &[("binary", 1), ("continuous", 2)],
        &[0, -1],
        &[("eq", &["5", "1"], "2")],
    );
    limited(&model, "-2");
    let mut a = [0; residual::ROWS];
    a[0] = 7;
    let mut b = [0; residual::ROWS];
    b[1] = 9;
    let mut rhs = [0; residual::ROWS];
    rhs[0] = 8;
    rhs[1] = 12;
    let mut upper = [0; residual::ROWS];
    upper[0] = 1;
    upper[1] = 3;
    assert_eq!(
        residual::repair(&[a, b], rhs, upper, None),
        Some((3, upper))
    );
    upper[1] = 2;
    assert!(residual::repair(&[a, b], rhs, upper, None).is_none());
    assert!(residual::repair(&[a, b], rhs, rhs, Some(&AtomicBool::new(true))).is_none());
}

#[test]
fn multiple_capacities_improve_rounding_without_claiming_a_bound() {
    let model = example(
        &[("binary", 1); 2],
        &[7, 8],
        &[("le", &["3", "4"], "4"), ("le", &["1", "0"], "1")],
    );
    let result = limited(&model, "8");
    assert_eq!(result.solution.unwrap(), ["0", "1"]);
    let mut fractional = model.clone();
    fractional.constraints[0].rhs = "9/2".into();
    let lp = validate_model(&fractional).unwrap();
    assert!(packing::propose(&fractional, &lp, &["0".into(), "0".into()], None).is_none());
}

#[test]
fn suffix_search_matches_enumeration_including_zero_weights() {
    for seed in 0..32 {
        let profits = [3, 7, 5, 9];
        let mut model = example(
            &[("integer", 3); 4],
            &profits,
            &[("le", &["1"; 4], "10"), ("le", &["1"; 4], "8")],
        );
        let mut a = [[0; 4]; 2];
        for (r, row) in a.iter_mut().enumerate() {
            for (j, weight) in row.iter_mut().enumerate() {
                *weight = ((seed * (j + 2 + r) + j * 3 + r) % 6) as i32;
                model.constraints[r].coefficients[j] = weight.to_string();
            }
        }
        let lp = validate_model(&model).unwrap();
        let prices = ["3/2".to_owned(), "7/9".to_owned()];
        let point = packing::propose(&model, &lp, &prices, None).unwrap();
        assert!(verify_feasible(&model, &point).accepted);
        let value = dot(&lp.objective, &parse_vector(&point).unwrap()).unwrap();
        let optimum = (0..256)
            .filter_map(|mask| {
                let sum = |arr: &[i32]| {
                    arr.iter()
                        .enumerate()
                        .map(|(j, x)| x * ((mask >> (2 * j)) & 3))
                        .sum::<i32>()
                };
                (sum(&a[0]) <= 10 && sum(&a[1]) <= 8).then_some(sum(&profits))
            })
            .max()
            .unwrap();
        assert_eq!(value.numerator(), i128::from(optimum));
    }
}

#[test]
fn exchange_low_conflict_and_coordinate_polishing() {
    let rows = [(0b011, 1), (0b101, 1)];
    assert_eq!(seeds::exchanges(&rows, 3, 1, None), 0b110);
    assert_eq!(seeds::low_conflict(&rows, 3, 1, None), 0b110);
    assert_eq!(seeds::exchanges(&[], 64, u64::MAX - 1, None), u64::MAX);
    let model = example(
        &[("integer", 5), ("continuous", 7)],
        &[1, -1],
        &[("le", &["2", "0"], "7"), ("ge", &["0", "2"], "1")],
    );
    let lp = validate_model(&model).unwrap();
    let x = seeds::polish(&model, &lp, &["0".into(), "6".into()], None).unwrap();
    assert_eq!(x, ["3", "1/2"]);
    assert!(verify_feasible(&model, &x).accepted);
}

#[test]
fn equality_divisibility_guides_continuous_reoptimization() {
    let model = example(
        &[("integer", 10); 2],
        &[-1, 0],
        &[("eq", &["1/2", "-1"], "0"), ("ge", &["1", "0"], "5")],
    );
    let result = limited(&model, "-6");
    assert_eq!(result.solution.unwrap(), ["6", "3"]);
}

#[test]
fn binary_projection_escapes_infeasible_rounding_and_charges_pivots() {
    // LP picks (1/2,0,0). Neither floor nor ceil satisfies the equality.
    // The perturbed L1 projection gives (0,1,0).
    let model = example(
        &[("binary", 1), ("binary", 1), ("continuous", 0)],
        &[4, 1, 0],
        &[("eq", &["2", "1", "1"], "1")],
    );
    let result = limited(&model, "1");
    let used = solver_core::solve_lp(&model).iterations;
    assert!(result.lp_iterations > used);
    let stopped = solve_with_options(
        &model,
        &SolveOptions {
            node_limit: 1,
            iteration_limit: used,
        },
    );
    assert_eq!(stopped.iterations, used);
    assert!(stopped.solution.is_none() && stopped.root_prices.is_none());
}

#[test]
fn neighborhood_improves_incumbent_without_closing_the_interrupted_tree() {
    // Nine bits: the last one stays fixed in the eight-column neighborhood.
    // The root fills item 0 and a quarter of item 1. A split improves
    // the 7-unit incumbent to 8, but only the full proof tree can certify it.
    let model = example(
        &[("binary", 1); 9],
        &[7, 8, 0, 0, 0, 0, 0, 0, 0],
        &[("le", &["3", "4", "0", "0", "0", "0", "0", "0", "0"], "4")],
    );
    let mut x = vec!["0".to_owned(); 9];
    x[0] = "1".into();
    let mut search = Search {
        algorithm: "exact_branch_and_bound",
        nodes: vec![None],
        pending: vec![],
        incumbent: Some(x),
        incumbent_objective: Some(Rational::new(7, 1).unwrap()),
        root_prices: None,
        root_point: Some(parse_vector(&solver_core::solve_lp(&model).solution.unwrap()).unwrap()),
        nodes_explored: 2,
        iterations: 5,
        unfinished: true,
    };
    let mut limits = SolveOptions {
        node_limit: 2,
        iteration_limit: 50,
    };
    dive::neighborhood(&model, &mut search, &limits, None);
    assert_eq!((search.nodes_explored, search.iterations), (2, 5));
    limits.node_limit = 12;
    dive::neighborhood(&model, &mut search, &limits, Some(&AtomicBool::new(true)));
    assert_eq!((search.nodes_explored, search.iterations), (2, 5));
    dive::neighborhood(&model, &mut search, &limits, None);
    assert_eq!(search.incumbent_objective.unwrap().numerator(), 8);
    assert!(verify_feasible(&model, search.incumbent.as_ref().unwrap()).accepted);
    assert!((3..=12).contains(&search.nodes_explored) && (6..=50).contains(&search.iterations));
    assert!(search.unfinished && search.nodes[0].is_none());
}
