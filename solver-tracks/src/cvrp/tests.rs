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
    let c = Context { clock: Clock::new(seconds), seed: 1, method: Some(method.into()), bound: true };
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
    let c = Context { clock: Clock::new(0.1), seed: 1, method: None, bound: true };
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

/// Every order of every set of customers within the capacity, with its reduced cost.
fn all_routes(p: &Problem, edge: &[i64], gain: &[i64], ch: &charged::Charges, triples: &[(Vec<bool>, Vec<bool>)]) -> Vec<(Vec<u32>, i64)> {
    fn grow(p: &Problem, route: &mut Vec<u32>, out: &mut Vec<Vec<u32>>) {
        for j in 1..=p.n as u32 {
            if !route.contains(&j) && route.iter().chain([&j]).map(|&c| p.demand[c as usize]).sum::<i64>() <= p.capacity {
                route.push(j);
                out.push(route.clone());
                grow(p, route, out);
                route.pop();
            }
        }
    }
    let mut out = Vec::new();
    grow(p, &mut Vec::new(), &mut out);
    let w = p.n + 1;
    out.into_iter().map(|r| {
        let mut cost = edge[r[0] as usize] + edge[r[r.len() - 1] as usize];
        cost += r.windows(2).map(|e| edge[e[0] as usize * w + e[1] as usize]).sum::<i64>() - r.iter().map(|&c| gain[c as usize]).sum::<i64>();
        for ((inside, memory), y) in triples.iter().zip(&ch.price) {
            let mut open = false;
            for &c in &r {
                open &= memory[c as usize];
                if inside[c as usize] {
                    cost += if open { *y } else { 0 };
                    open = !open;
                }
            }
        }
        (r, cost)
    }).collect()
}

#[test]
fn charged_pricing_and_lists_agree_with_enumeration() {
    let clock = Clock::new(120.0);
    let mut below = 0;
    for seed in 0..30 {
        let mut rng = Rng::new(seed);
        let p = parse(random(7, 14 + rng.below(16), seed).as_bytes()).unwrap();
        let mut pricer = price::Pricer::new(&p, 6);
        for _ in 0..8 {
            let level = 30 + rng.below(70);
            let gain: Vec<i64> = (0..8).map(|c| if c == 0 { 0 } else { rng.below(level) as i64 }).collect();
            let edge: Vec<i64> = p.matrix.iter().map(|&d| i64::from(d)).collect();
            let mut ch = charged::Charges::new(p.n);
            let mut triples = Vec::new();
            for _ in 0..1 + rng.below(6) {
                let mut order: Vec<usize> = (1..8).collect();
                rng.shuffle(&mut order);
                let inside: Vec<bool> = (0..8).map(|c| order[..3].contains(&c)).collect();
                let memory: Vec<bool> = (0..8).map(|c| inside[c] || c > 0 && rng.below(2) == 0).collect();
                ch.add(&inside, &memory, 1 + rng.below(40) as i64);
                triples.push((inside, memory));
            }
            let all = all_routes(&p, &edge, &gain, &ch, &triples);
            let least = all.iter().map(|r| r.1).min().unwrap().min(0);
            let found = pricer.run_charged(&edge, &gain, &ch, false, 1000, 1_000_000, &clock).unwrap();
            assert_eq!(found.least, least, "seed {seed}");
            below += usize::from(least < 0);
            for (cost, route) in &found.routes {
                assert_eq!(all.iter().find(|r| r.0 == *route).unwrap().1, *cost);
            }
            assert!(pricer.run_charged(&edge, &gain, &ch, true, 10, 1_000_000, &clock).unwrap().least >= least);
            // The shortest route of every set, if it is within the gap.
            let gap = least + rng.below(60) as i64;
            let charged::List::Done(list) = pricer.list(&edge, &gain, &ch, gap, 1_000_000, &clock).unwrap() else { panic!() };
            let set = |r: &[u32]| r.iter().fold(0u64, |s, &c| s | 1 << (c - 1));
            let mut wanted = std::collections::HashMap::<u64, (i64, i64)>::new();
            for (r, cost) in &all {
                let e = wanted.entry(set(r)).or_insert((i64::MAX, i64::MAX));
                *e = (*e).min((p.route_cost(r), *cost));
            }
            for (s, (real, _)) in wanted.iter().filter(|e| e.1 .1 <= gap) {
                assert!(list.iter().any(|l| l.set[0] == *s && l.real == *real), "seed {seed}");
            }
            for l in &list {
                assert_eq!((set(&l.route), p.route_cost(&l.route)), (l.set[0], l.real));
            }
        }
    }
    assert!(below > 50);
}

#[test]
fn pool_finds_the_best_plan() {
    let clock = Clock::new(120.0);
    // Nodes with all routes as columns, and with routes that enter as needed.
    let mut split = [0; 2];
    for seed in 0..40 {
        let p = parse(random(9, 14 + seed as usize % 9, 100 + seed).as_bytes()).unwrap();
        let best = exact(&p);
        let edge: Vec<i64> = p.matrix.iter().map(|&d| i64::from(d)).collect();
        for upper in [best, best + 1, best + 40] {
            for (cuts, columns) in [(400, 100_000), (0, 100_000), (400, 0), (0, 0)] {
                // Every route is within reach without prices.
                let charged::List::Done(list) = price::Pricer::new(&p, 8).list(&edge, &[0; 10], &charged::Charges::new(9), 1_000_000, 1_000_000, &clock).unwrap() else { panic!() };
                let mut pool = pool::Pool::new(&p, list, upper);
                (pool.most_cuts, pool.most_columns) = (cuts, columns);
                let r = pool.run(&clock);
                assert_eq!(r.bound, best, "seed {seed} upper {upper} cuts {cuts} columns {columns} {}", r.stats);
                assert_eq!(r.plan.is_some(), upper > best);
                assert!(r.plan.is_none_or(|plan| p.cost(&plan) == best));
                split[usize::from(columns == 0)] += usize::from(r.stats["nodes"].as_u64() > Some(0));
            }
        }
    }
    assert!(split.iter().all(|&s| s > 5), "{split:?}");
}

#[test]
fn small_plans_are_proved_optimal() {
    for seed in 0..6 {
        let r = solve(&random(28, 30, seed), "auto", 4.0);
        assert_eq!(r.bound, r.objective, "{seed} {}", r.stats["bound"]);
    }
}

#[test]
fn without_a_bound_all_time_goes_to_the_search() {
    let text = random(60, 40, 3);
    for method in METHODS {
        let c = Context { clock: Clock::new(0.4), seed: 1, method: Some((*method).into()), bound: false };
        let r = run(text.as_bytes(), &c).unwrap();
        assert!(r.bound.is_none() && r.evidence.is_null(), "{method}");
        assert!(r.objective.unwrap() > 0.0 && r.stats["iterations"].as_u64().unwrap() > 0);
    }
}

/// The ratio of `RouteSplit.lean` against the best plan, and that the plan is no dearer than any of its cuts.
#[test]
fn the_first_plan_stays_within_the_proved_ratio() {
    let mut worst = 1.0f64;
    for seed in 0..300 {
        let p = parse(random(7, [9, 14, 25][seed as usize % 3], seed).as_bytes()).unwrap();
        let (plan, best) = (safe(&p), exact(&p));
        let mut seen: Vec<u32> = plan.concat();
        seen.sort_unstable();
        assert_eq!(seen, (1..=7).collect::<Vec<_>>());
        assert!(plan.iter().all(|r| r.iter().map(|&c| p.demand[c as usize]).sum::<i64>() <= p.capacity));
        let cost = p.cost(&plan);
        assert!(best <= cost && cost <= 4 * best + 7 * 7, "{seed}: {best} {cost}");
        worst = worst.max(cost as f64 / best as f64);
        let (tour, _) = crate::tsp::addition(8, |a, b| p.d(a as usize, b as usize));
        for place in 0..p.capacity {
            let (mut load, mut cut) = (place, vec![Vec::new()]);
            for &c in &tour[1..] {
                load += p.demand[c as usize];
                if load < p.capacity {
                    cut.last_mut().unwrap().push(c);
                } else {
                    load -= p.capacity;
                    cut.extend([vec![c], Vec::new()]);
                }
            }
            assert!(cost <= p.cost(&cut));
        }
    }
    assert!(worst > 1.1);
}
