use super::*;
use crate::util::Clock;

fn random(n: usize, capacity: usize, seed: u64) -> String {
    let mut rng = Rng::new(seed);
    let mut text = format!("TYPE : CVRP\nDIMENSION : {}\nEDGE_WEIGHT_TYPE : EUC_2D\nCAPACITY : {capacity}\nNODE_COORD_SECTION\n", n + 1);
    for i in 0..=n {
        text += &format!("{} {} {}\n", i + 1, rng.below(100), rng.below(100));
    }
    text += "DEMAND_SECTION\n1 0\n";
    for i in 1..=n {
        text += &format!("{} {}\n", i + 1, 1 + rng.below(9));
    }
    text + "DEPOT_SECTION\n1\n-1\nEOF\n"
}

fn solve(text: &str, method: &str, seconds: f64) -> Outcome {
    let c = Context { clock: Clock::new(seconds), seed: 1, method: Some(method.into()) };
    run(text.as_bytes(), &c).unwrap()
}

/// Least cost by dynamic programming over customer sets.
fn exact(p: &Problem) -> i64 {
    let n = p.n;
    let full = 1usize << n;
    let mut path = vec![vec![i64::MAX / 4; n]; full];
    let mut total = vec![i64::MAX / 4; full];
    let load = |s: usize| (0..n).filter(|i| s >> i & 1 == 1).map(|i| p.demand[i + 1]).sum::<i64>();
    for s in 1..full {
        for j in (0..n).filter(|j| s >> j & 1 == 1) {
            let rest = s & !(1 << j);
            path[s][j] = if rest == 0 { p.d(0, j + 1) } else {
                (0..n).filter(|i| rest >> i & 1 == 1).map(|i| path[rest][i] + p.d(i + 1, j + 1)).min().unwrap()
            };
        }
    }
    total[0] = 0;
    for s in 1..full {
        let mut part = s;
        while part > 0 {
            if load(part) <= p.capacity {
                let tour = (0..n).filter(|j| part >> j & 1 == 1).map(|j| path[part][j] + p.d(j + 1, 0)).min().unwrap();
                total[s] = total[s].min(total[s & !part] + tour);
            }
            part = (part - 1) & s;
        }
    }
    total[full - 1]
}

#[test]
fn both_methods_reach_small_optima() {
    for seed in 0..5 {
        let text = random(9, 20, seed);
        let best = exact(&parse(text.as_bytes()).unwrap()) as f64;
        for method in METHODS {
            let r = solve(&text, method, 0.3);
            assert_eq!(r.objective.unwrap(), best, "{method} {seed}");
            assert!(r.bound.unwrap() <= best);
        }
    }
}

#[test]
fn linear_split_equals_the_quadratic_recursion() {
    for seed in 0..40 {
        let p = parse(random(30, 25, seed).as_bytes()).unwrap();
        let mut giant: Vec<u32> = (1..=30).collect();
        Rng::new(seed).shuffle(&mut giant);
        for penalty in [1, 7, 100] {
            let mut value = vec![0i64; 31];
            for j in 1..=30 {
                value[j] = (0..j).map(|i| {
                    let load: i64 = giant[i..j].iter().map(|&c| p.demand[c as usize]).sum();
                    value[i] + p.route_cost(&giant[i..j]) + penalty * (load - p.capacity).max(0)
                }).min().unwrap();
            }
            assert_eq!(hgs::split_cost(&p, &giant, penalty), value[30], "{seed} {penalty}");
        }
    }
}

#[test]
fn local_search_never_raises_the_penalised_cost() {
    for seed in 0..20 {
        let p = parse(random(60, 40, seed).as_bytes()).unwrap();
        let near = p.nearest(20);
        let mut rng = Rng::new(seed);
        let mut local = local::Local::new(&p, &near, 15, 3);
        let mut routes = vec![Vec::new(); 15];
        for c in 1..=60 {
            routes[rng.below(15)].push(c);
        }
        let value = |routes: &[Vec<u32>]| p.cost(routes)
            + routes.iter().map(|r| 3 * (r.iter().map(|&c| p.demand[c as usize]).sum::<i64>() - p.capacity).max(0)).sum::<i64>();
        local.load(&routes);
        local.run(&mut rng, &|| false);
        let after = local.routes();
        let mut all = after.concat();
        all.sort_unstable();
        assert_eq!(all, (1..=60).collect::<Vec<_>>());
        assert!(value(&after) < value(&routes));
        assert_eq!(value(&after), value(&routes) - local.gained(), "deltas");
    }
}

#[test]
fn unusable_inputs_are_errors() {
    let c = Context { clock: Clock::new(0.1), seed: 1, method: None };
    let good = random(12, 20, 3);
    for (from, to) in [
        ("DIMENSION : 13", "DIMENSION : 14"),
        ("CAPACITY : 20", "CAPACITY : 3"),
        ("CAPACITY : 20", "CAPACITY : 20\nDISTANCE : 9"),
        ("EUC_2D", "GEO"),
        ("\n1\n-1", "\n1\n2\n-1"),
        ("\n1\n-1", "\n2\n-1"),
        ("\n12 ", "\n11 "),
    ] {
        assert!(run(good.replacen(from, to, 1).as_bytes(), &c).is_err(), "{to}");
    }
}

#[test]
fn degenerate_shapes_are_solved() {
    for n in [0, 1, 2, 3, 5] {
        for method in METHODS {
            let r = solve(&random(n, 9, n as u64), method, 0.05);
            assert!(r.bound.is_none_or(|b| b <= r.objective.unwrap()));
        }
    }
    let same = "TYPE: CVRP\nDIMENSION: 5\nEDGE_WEIGHT_TYPE: EUC_2D\nCAPACITY: 0\nNODE_COORD_SECTION\n1 0 0\n2 0 0\n3 0 0\n4 0 0\n5 0 0\n\
                DEMAND_SECTION\n1 0\n2 0\n3 0\n4 0\n5 0\nDEPOT_SECTION\n1\n-1\nEOF\n";
    for method in METHODS {
        assert_eq!(solve(same, method, 0.05).objective, Some(0.0));
    }
}

/// Least reduced cost of all routes that visit no customer twice.
fn cheapest(p: &Problem, edge: &[i64], gain: &[i64]) -> i64 {
    fn grow(p: &Problem, edge: &[i64], gain: &[i64], used: u32, last: usize, load: i64, cost: i64, best: &mut i64) {
        let w = p.n + 1;
        if last > 0 {
            *best = (*best).min(cost + edge[last]);
        }
        for j in (1..w).filter(|j| used >> j & 1 == 0) {
            if load + p.demand[j] <= p.capacity {
                grow(p, edge, gain, used | 1 << j, j, load + p.demand[j], cost + edge[last * w + j] - gain[j], best);
            }
        }
    }
    let mut best = 0;
    grow(p, edge, gain, 0, 0, 0, 0, &mut best);
    best
}

#[test]
fn pricing_agrees_with_enumeration() {
    let clock = Clock::new(60.0);
    for seed in 0..40 {
        let mut rng = Rng::new(seed);
        let p = parse(random(8, 14 + rng.below(20), seed).as_bytes()).unwrap();
        // With all others as neighbours the relaxation is exact.
        let mut full = price::Pricer::new(&p, 7);
        let mut loose = price::Pricer::new(&p, 3);
        for _ in 0..10 {
            let level = 1 + rng.below(90);
            let gain: Vec<i64> = (0..9).map(|c| if c == 0 { 0 } else { rng.below(level) as i64 }).collect();
            let edge: Vec<i64> = p.matrix.iter().map(|&d| i64::from(d)).collect();
            let least = cheapest(&p, &edge, &gain);
            let found = full.run(&edge, &gain, false, 100, &clock).unwrap();
            assert_eq!(found.least, least);
            for (cost, route) in found.routes {
                assert_eq!(cost, p.route_cost(&route) - route.iter().map(|&c| gain[c as usize]).sum::<i64>());
                assert!(route.iter().map(|&c| p.demand[c as usize]).sum::<i64>() <= p.capacity);
            }
            assert!(loose.run(&edge, &gain, false, 1, &clock).unwrap().least <= least);
            assert!(full.run(&edge, &gain, true, 1, &clock).unwrap().least >= least);
        }
    }
}
