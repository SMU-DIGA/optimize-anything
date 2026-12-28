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
    let c = Context { clock: Clock::new(seconds), seed: 1, method: Some(method.into()), bound: true };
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
    let c = Context { clock: Clock::new(0.1), seed: 1, method: None, bound: true };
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

#[test]
fn cuts_hold_for_every_tour_and_are_violated_as_claimed() {
    let clock = Clock::new(100.0);
    let mut kinds = [0; 2];
    for seed in 0..60 {
        let n = 9 + seed as usize % 30;
        let p = parse(&random(n, "EUC_2D", 100, seed, "")).unwrap();
        let mut rng = Rng::new(seed);
        let shuffled = |rng: &mut Rng| {
            let mut t: Vec<u32> = (0..n as u32).collect();
            rng.shuffle(&mut t);
            t
        };
        // The mean of tours that differ little, or of such with two loops, which violate more.
        let tour = shuffled(&mut rng);
        let mut x = std::collections::BTreeMap::new();
        for _ in 0..3 {
            let mut t = tour.clone();
            for _ in 0..3 {
                let i = rng.below(n - 4);
                t[i..i + 4].rotate_left(1 + rng.below(3));
            }
            let split = 3 + rng.below(n - 6);
            for part in [&t[..split], &t[split..]] {
                for i in 0..part.len() {
                    let (a, b) = (part[i], part[(i + 1) % part.len()]);
                    *x.entry((a.min(b), a.max(b))).or_insert(0.0) += 1.0 / 3.0;
                }
            }
        }
        let x: Vec<(u32, u32, f64)> = x.into_iter().map(|((a, b), v)| (a, b, v)).collect();
        let g = cuts::Graph::new(n, &x);
        let place = |t: &[u32]| {
            let mut pos = vec![0; n];
            t.iter().enumerate().for_each(|(i, &c)| pos[c as usize] = i as u32);
            pos
        };
        let other = cuts::follow(&g, &tour, 0.2, &mut rng);
        assert_eq!(other.iter().collect::<std::collections::BTreeSet<_>>().len(), n);
        let mut found = cuts::subtours(&g, &tour, &place(&tour), &clock);
        for t in [&tour, &other] {
            found.extend(cuts::combs(&p, &g, t, &place(t), &[], 100, &clock));
        }
        for (violation, cut) in found {
            kinds[usize::from(cut.sets.len() > 1)] += 1;
            let crossed = |edges: &mut dyn Iterator<Item = (u32, u32, f64)>| {
                edges.map(|(a, b, v)| v * cut.sets.iter().filter(|s| s.contains(&a) != s.contains(&b)).count() as f64).sum::<f64>()
            };
            assert!((cut.rhs as f64 - crossed(&mut x.iter().copied()) - violation).abs() < 1e-4);
            for _ in 0..20 {
                let t = shuffled(&mut rng);
                assert!(crossed(&mut (0..n).map(|i| (t[i], t[(i + 1) % n], 1.0))) >= cut.rhs as f64);
            }
            if cut.sets.len() > 1 {
                let teeth: Vec<u32> = cut.sets[1..].concat();
                assert_eq!(teeth.iter().collect::<std::collections::BTreeSet<_>>().len(), teeth.len());
                assert!(cut.sets.len() % 2 == 0 && cut.sets[1..].iter().all(|t| {
                    let inside = t.iter().filter(|c| cut.sets[0].contains(c)).count();
                    inside > 0 && inside < t.len()
                }));
            }
        }
    }
    assert!(kinds[0] > 40 && kinds[1] > 40, "{kinds:?}");
}

/// The ratio and the lower bound of `TourInsertion.lean`, against the shortest tour.
#[test]
fn nearest_addition_stays_within_the_proved_ratio() {
    let mut worst = 1.0f64;
    for seed in 0..400 {
        let (kind, defect) = [("EUC_2D", 1), ("CEIL_2D", 0), ("ATT", 0)][seed as usize % 3];
        let p = parse(&random(8, kind, [6, 60, 1000][seed as usize / 3 % 3], seed, "")).unwrap();
        let best = p.length(&enumerate(&p).unwrap());
        let (tour, least) = addition(p.n, |a, b| p.d(a, b));
        let mut sorted = tour.clone();
        sorted.sort_unstable();
        assert_eq!(sorted, (0..8).collect::<Vec<_>>());
        let length = p.length(&tour);
        assert!(least <= best && best <= length && length <= 2 * least + 7 * defect, "{seed}: {least} {best} {length}");
        worst = worst.max(length as f64 / best.max(1) as f64);
    }
    assert!(worst > 1.1);
    let r = solve(&random(200, "EUC_2D", 1000, 3, ""), "or-opt", 0.2);
    let (g, length) = (&r.stats["guarantee"], r.objective.unwrap() as i64);
    assert!(g["lower"].as_i64().unwrap() <= length && length <= g["first"].as_i64().unwrap());
}
