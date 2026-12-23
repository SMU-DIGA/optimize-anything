use super::*;
use crate::util::Clock;

fn random(n: usize, kind: &str, span: usize, seed: u64, extra: &str) -> Vec<u8> {
    let mut rng = Rng::new(seed);
    let mut text = format!("NAME: x\nTYPE: TSP\nDIMENSION: {n}\nEDGE_WEIGHT_TYPE: {kind}\n{extra}NODE_COORD_SECTION\n");
    for i in 1..=n {
        text += &format!("{i} {} {}\n", rng.below(span), rng.below(span));
    }
    (text + "EOF\n").into_bytes()
}

fn solve(data: &[u8], method: &str, seconds: f64) -> Outcome {
    let c = Context { clock: Clock::new(seconds), seed: 1, method: Some(method.into()) };
    run(data, &c).unwrap()
}

#[test]
fn searches_keep_their_length_and_agree_with_enumeration() {
    for seed in 0..6 {
        let small = random(8, "EUC_2D", 100, seed, "");
        let best = solve(&small, "or-opt", 1.0).objective.unwrap();
        // Eight cities are enumerated. A ninth far from the others at (x, y) of the first
        // costs nothing, which sends the same problem through the search.
        let text = String::from_utf8(small).unwrap().replace("DIMENSION: 8", "DIMENSION: 9");
        let first = text.lines().find(|l| l.starts_with("1 ")).unwrap()[2..].to_string();
        let nine = text.replace("EOF", &format!("9 {first}\nEOF")).into_bytes();
        for method in METHODS {
            assert_eq!(solve(&nine, method, 0.1).objective.unwrap(), best, "{method} {seed}");
        }
    }
}

#[test]
fn debug_checks_hold_on_every_metric() {
    // Deltas are compared with full sums by the debug assertions of the searches.
    for (i, kind) in ["EUC_2D", "CEIL_2D", "ATT", "GEO"].iter().enumerate() {
        for (n, span) in [(9, 3), (60, 5), (300, 80)] {
            let fixed = "FIXED_EDGES_SECTION\n1 2\n2 3\n7 5\n-1\n";
            let data = random(n, kind, span, i as u64, if n == 300 { fixed } else { "" });
            for method in METHODS {
                let r = solve(&data, method, 0.4);
                assert!(r.bound.unwrap() <= r.objective.unwrap());
                let tour: Vec<u64> = r.solution.as_array().unwrap().iter().map(|v| v.as_u64().unwrap()).collect();
                let mut sorted = tour.clone();
                sorted.sort_unstable();
                assert_eq!(sorted, (1..=n as u64).collect::<Vec<_>>());
                if n == 300 {
                    for (a, b) in [(1, 2), (2, 3), (5, 7)] {
                        let i = tour.iter().position(|&c| c == a).unwrap();
                        assert!(tour[(i + 1) % n] == b || tour[(i + n - 1) % n] == b);
                    }
                }
            }
        }
    }
}

#[test]
fn matrix_formats_agree() {
    let head = |f: &str| format!("TYPE: TSP\nDIMENSION: 4\nEDGE_WEIGHT_TYPE: EXPLICIT\nEDGE_WEIGHT_FORMAT: {f}\nEDGE_WEIGHT_SECTION\n");
    let formats = [
        ("FULL_MATRIX", "0 1 2 3 1 0 4 5 2 4 0 6 3 5 6 0"),
        ("UPPER_ROW", "1 2 3 4 5\n6"),
        ("UPPER_DIAG_ROW", "0 1 2 3 0 4 5 0 6 0"),
        ("LOWER_ROW", "1 2 4 3 5 6"),
        ("LOWER_DIAG_ROW", "0 1 0 2 4 0 3 5 6 0"),
    ];
    for (format, values) in formats {
        let p = parse((head(format) + values + "\nEOF\n").as_bytes()).unwrap();
        assert_eq!(p.matrix, [0, 1, 2, 3, 1, 0, 4, 5, 2, 4, 0, 6, 3, 5, 6, 0], "{format}");
    }
}

#[test]
fn unusable_inputs_are_errors() {
    let c = Context { clock: Clock::new(0.1), seed: 1, method: None };
    let good = String::from_utf8(random(12, "EUC_2D", 50, 3, "")).unwrap();
    for (from, to) in [
        ("DIMENSION: 12", "DIMENSION: 13"),
        ("DIMENSION: 12", "DIMENSION: x"),
        ("EUC_2D", "XRAY1"),
        ("TYPE: TSP", "TYPE: ATSP"),
        ("\n12 ", "\n11 "),
        ("\n12 ", "\n12.5 "),
        ("\n12 ", "\n12 nan "),
        ("NODE_COORD", "FIXED_EDGES_SECTION\n1 2\n2 3\n3 1\n-1\nNODE_COORD"),
        ("NODE_COORD", "FIXED_EDGES_SECTION\n1 2\n1 3\n1 4\n-1\nNODE_COORD"),
        ("NODE_COORD", "FIXED_EDGES_SECTION\n1 99\n-1\nNODE_COORD"),
    ] {
        assert!(run(good.replacen(from, to, 1).as_bytes(), &c).is_err(), "{to}");
    }
    assert!(run(b"", &c).is_err());
    assert!(run(&[255, 0], &c).is_err());
}

#[test]
fn degenerate_shapes_are_solved() {
    for n in [1, 2, 3, 4, 9, 40] {
        let same = random(n, "EUC_2D", 1, 1, "");
        for method in METHODS {
            assert_eq!(solve(&same, method, 0.05).objective, Some(0.0));
        }
    }
    let line: String = (1..=50).map(|i| format!("{i} {} 7\n", i * 3)).collect();
    let line = format!("TYPE: TSP\nDIMENSION: 50\nEDGE_WEIGHT_TYPE: EUC_2D\nNODE_COORD_SECTION\n{line}EOF\n");
    assert_eq!(solve(line.as_bytes(), "eax", 0.3).objective, Some(294.0));
}
