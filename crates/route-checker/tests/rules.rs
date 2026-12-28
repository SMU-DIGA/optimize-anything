//! Hand-made inputs with known optima. Damaged plans and evidence must be refused.
use route_checker::{check, cvrp, tsp};
use serde_json::{json, Value};

/// Two customers on each side of the depot, which is node 2. A vehicle holds two of them.
const CROSS: &str = "NAME : x\nTYPE : CVRP\nDIMENSION : 5\nEDGE_WEIGHT_TYPE : EUC_2D\nCAPACITY : 2\nNODE_COORD_SECTION\n1 10 0\n2 0 0\n3 20 0\n4 -10 0\n5 -20 0\nDEMAND_SECTION\n1 1\n2 0\n3 1\n4 1\n5 1\nDEPOT_SECTION\n2\n-1\nEOF\n";

fn prices() -> Value {
    json!({"kind": "ng-routes", "scale": 1, "pi": [[1, 0], [3, 40], [4, 0], [5, 40]], "cuts": [],
           "near": [[1, [3]], [3, [1]], [4, [5]], [5, [4]]], "triples": []})
}

fn cross(plan: Value, evidence: Value) -> Result<(Option<i64>, Option<i64>), String> {
    check("cvrp", CROSS.as_bytes(), &plan, &evidence).map(|c| (c.objective, c.bound))
}

#[test]
fn route_prices_prove_an_optimum() {
    assert_eq!(cross(json!([[1, 3], [4, 5]]), prices()), Ok((Some(80), Some(80))));
    assert_eq!(cross(json!([[1, 3], [4], [5]]), prices()), Ok((Some(100), Some(80))));
    assert_eq!(cross(json!([[1, 3], [4, 5]]), Value::Null), Ok((Some(80), None)));
    assert_eq!(cross(Value::Null, prices()), Ok((None, Some(80))));
}

#[test]
fn wrong_plans_are_refused() {
    for plan in [
        json!([[1, 3], [4]]), json!([[1, 3], [4, 5], [1]]), json!([[1, 3, 4], [5]]), json!([[1, 3], [4, 5, 2]]),
        json!([[1, 3], [4, 6]]), json!([[1, 3], [4, 5.0]]), json!([[1, 3], [4, true]]), json!("13"), json!([1, 3]),
    ] {
        assert!(cross(plan.clone(), prices()).is_err(), "{plan}");
    }
}

#[test]
fn wrong_evidence_is_refused() {
    let plan = json!([[1, 3], [4, 5]]);
    let change = |key: &str, value: Value| {
        let mut e = prices();
        e[key] = value;
        e
    };
    for evidence in [
        change("pi", json!([[1, 1], [3, 40], [4, 0], [5, 40]])), // the route 1, 3 costs less than its prices
        change("pi", json!([[3, 40], [4, 0], [5, 40]])),
        change("pi", json!([[1, 0], [1, 0], [3, 40], [4, 0], [5, 40]])),
        change("pi", json!([[1, 0], [3, i64::MAX], [4, 0], [5, 40]])),
        change("scale", json!(0)),
        change("scale", json!(-1)),
        change("kind", json!("other")),
        change("near", json!([[1, [3]]])),
        change("cuts", json!([[[1, 3], -1]])),
        change("cuts", json!([[[1, 1], 1]])),
        change("triples", json!([[[1, 3], [1, 3], 1]])),
        json!([]),
        json!({}),
    ] {
        assert!(cross(plan.clone(), evidence.clone()).is_err(), "{evidence}");
    }
}

#[test]
fn a_matrix_and_a_file_agree() {
    let x = [0i64, 10, 20, -10, -20];
    let matrix: Vec<Vec<i64>> = x.iter().map(|a| x.iter().map(|b| (a - b).abs()).collect()).collect();
    let p = cvrp::Problem::matrix(2, &[0, 1, 1, 1, 1], &matrix).unwrap();
    let evidence = json!({"kind": "ng-routes", "scale": 1, "pi": [[2, 0], [3, 40], [4, 0], [5, 40]], "cuts": [],
                          "near": [[2, [3]], [3, [2]], [4, [5]], [5, [4]]], "triples": []});
    let c = p.check(&json!([[2, 3], [4, 5]]), &evidence).unwrap();
    assert_eq!((c.objective, c.bound), (Some(80), Some(80)));
    let mut skew = matrix.clone();
    skew[1][2] += 1;
    assert!(cvrp::Problem::matrix(2, &[0, 1, 1, 1, 1], &skew).is_err());
    assert!(cvrp::Problem::matrix(2, &[1, 1, 1, 1, 1], &matrix).is_err());
    assert!(cvrp::Problem::matrix(0, &[0, 1, 1, 1, 1], &matrix).is_err());
}

#[test]
fn tours_and_their_bounds() {
    // Two far pairs of near cities: every tour crosses the gap twice.
    let d = vec![vec![0, 1, 10, 10], vec![1, 0, 10, 10], vec![10, 10, 0, 1], vec![10, 10, 1, 0]];
    let p = tsp::Problem::matrix(&d).unwrap();
    let tour = json!([1, 2, 3, 4]);
    let run = |plan: &Value, e: Value| p.check(plan, &e).map(|c| (c.objective, c.bound));
    let tree = |set: Value, y: i64, pi: Value| json!({"scale": 2, "sets": [set], "cuts": [[0]], "nodes": [{"pi": pi, "branch": [], "cuts": [[0, y]]}]});
    // Prices 1 per city and 18 for the border of {1, 2}: 2 * 4 + 2 * 18 = 44 = 2 * 22.
    assert_eq!(run(&tour, tree(json!([1, 2]), 18, json!([1, 1, 1, 1]))), Ok((Some(22), Some(22))));
    assert_eq!(run(&tour, json!({"scale": 1, "special": 1, "pi": [0, 0, 0, 0]})), Ok((Some(22), Some(22))));
    for (set, y, pi) in [
        (json!([1, 2]), -1, json!([1, 1, 1, 1])),
        (json!([]), 18, json!([1, 1, 1, 1])),
        (json!([1, 2, 3, 4]), 18, json!([1, 1, 1, 1])),
        (json!([1, 1]), 18, json!([1, 1, 1, 1])),
        (json!([1, 5]), 18, json!([1, 1, 1, 1])),
        (json!([1, 2]), 18, json!([1, 1, 1])),
    ] {
        assert!(run(&tour, tree(set.clone(), y, pi.clone())).is_err(), "{set} {y} {pi}");
    }
    for plan in [json!([1, 2, 3]), json!([1, 2, 3, 3]), json!([0, 1, 2, 3]), json!([1, 2, 3, 5])] {
        assert!(run(&plan, Value::Null).is_err(), "{plan}");
    }
    assert!(check("other", b"", &Value::Null, &Value::Null).is_err());
}
