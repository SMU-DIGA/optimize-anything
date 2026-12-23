use super::route::{Place, Route, Stop, NEVER};
use super::*;
use crate::util::Clock;

/// Text of an instance on a small grid. Windows are met by the vehicle that serves the request alone.
fn random(requests: usize, vehicles: usize, seed: u64) -> String {
    let mut rng = Rng::new(seed);
    let n = 2 * requests + 1;
    let xy: Vec<[i64; 2]> = (0..n).map(|_| [rng.below(60) as i64, rng.below(60) as i64]).collect();
    let far = |a: usize, b: usize| (((xy[a][0] - xy[b][0]).pow(2) + (xy[a][1] - xy[b][1]).pow(2)) as f64).sqrt() as i64 + 1;
    let mut text = format!(
        "TYPE: PDPTW\nDIMENSION: {n}\nVEHICLES: {vehicles}\nCAPACITY: 20\nEDGE_WEIGHT_TYPE: EUC_2D\nNODE_COORD_SECTION\n"
    );
    xy.iter().enumerate().for_each(|(i, p)| text += &format!("{} {} {}\n", i + 1, p[0], p[1]));
    text += "PICKUP_AND_DELIVERY_SECTION\n1 0 0 600 0 0 0\n";
    for r in 0..requests {
        let (a, b, q) = (2 * r + 1, 2 * r + 2, 1 + rng.below(12));
        let start = far(0, a) + rng.below(200) as i64;
        let end = start + 3 + far(a, b) + rng.below(60) as i64;
        text += &format!("{} {q} {} {} 3 0 {}\n", a + 1, start - 1 - rng.below(60) as i64, start, b + 1);
        text += &format!("{} -{q} {} {} 3 {} 0\n", b + 1, end - rng.below(60) as i64, end + rng.below(60) as i64, a + 1);
    }
    text + "DEPOT_SECTION\n1\n-1\nEOF\n"
}

/// Cost of a route if it is feasible, computed from the start.
fn replay(p: &Problem, nodes: &[u32]) -> Option<i64> {
    let (mut time, mut load, mut last, mut cost) = (p.node[0].early, 0, 0, 0i64);
    for (i, &v) in nodes.iter().enumerate() {
        let node = p.node[v as usize];
        time = (time + p.d(last, v)).max(node.early);
        load += node.demand;
        if time > node.late || load > p.capacity || v % 2 == 0 && !nodes[..i].contains(&partner(v)) {
            return None;
        }
        time += node.service;
        cost += i64::from(p.d(last, v));
        last = v;
    }
    (time + p.d(last, 0) <= p.node[0].late).then(|| cost + i64::from(p.d(last, 0)))
}

fn nodes(route: &Route) -> Vec<u32> {
    route.inner().iter().map(|s| s.node).collect()
}

/// Cost of the cheapest feasible insertion, by trying all pairs of positions.
fn slowest(p: &Problem, route: &Route, r: usize) -> Option<i64> {
    let old = nodes(route);
    let mut best = None;
    for i in 0..=old.len() {
        for j in i + 1..=old.len() + 1 {
            let mut new = old.clone();
            new.insert(i, 2 * r as u32 + 1);
            new.insert(j, 2 * r as u32 + 2);
            if let Some(cost) = replay(p, &new) {
                best = Some(best.map_or(cost, |b: i64| b.min(cost)));
            }
        }
    }
    best
}

#[test]
fn insertions_equal_recomputation() {
    let (mut after, mut found, mut denied) = (Vec::new(), 0, 0);
    for seed in 0..60 {
        let p = parse(random(14, 14, seed).as_bytes()).unwrap();
        let mut route = Route::default();
        route.clear();
        assert!(route.refresh(&p));
        for r in 0..p.requests {
            let place = route.best(&p, r, NEVER, &mut after);
            for limit in [place.extra, place.extra.min(NEVER - 1) + 1, 20_000] {
                assert_eq!(route.best(&p, r, limit, &mut after).extra, place.extra.min(limit));
            }
            let truth = slowest(&p, &route, r);
            assert_eq!((place.extra < NEVER).then(|| route.cost + i64::from(place.extra)), truth);
            if truth.is_none() {
                denied += 1;
                continue;
            }
            found += 1;
            assert!(route.insert(&p, r, place));
            assert_eq!(Some(route.cost), replay(&p, &nodes(&route)));
        }
        // The latest start keeps the rest in time, and one unit later does not.
        for i in 1..route.stops.len() - 1 {
            let Stop { latest, .. } = route.stops[i];
            let rest = |start: i32| {
                let mut leave = start + p.node[route.stops[i].node as usize].service;
                start <= p.node[route.stops[i].node as usize].late
                    && route.stops[i..].windows(2).all(|w| {
                        let node = p.node[w[1].node as usize];
                        let begin = (leave + p.d(w[0].node, w[1].node)).max(node.early);
                        leave = begin + node.service;
                        begin <= node.late
                    })
            };
            assert!(rest(latest) && !rest(latest + 1));
        }
    }
    assert!(found > 150 && denied > 150, "{found} {denied}");
}

#[test]
fn a_late_insertion_is_noticed() {
    let (mut good, mut bad) = (0, 0);
    let mut route = Route::default();
    for (seed, r) in (0..10).flat_map(|s| (0..8).map(move |r| (s, r))) {
        let p = parse(random(8, 8, seed).as_bytes()).unwrap();
        if r == 0 {
            route.clear();
            route.refresh(&p);
        }
        for (i, j) in (0..route.stops.len() - 1).flat_map(|i| (i..route.stops.len() - 1).map(move |j| (i, j))).collect::<Vec<_>>() {
            let mut next = route.clone();
            let fits = next.insert(&p, r, Place { extra: 0, pickup: i as u16, delivery: j as u16 });
            assert_eq!(fits.then_some(next.cost), replay(&p, &nodes(&next)));
            (good, bad) = (good + usize::from(fits), bad + usize::from(!fits));
        }
        let place = route.best(&p, r, NEVER, &mut Vec::new());
        if place.extra < NEVER {
            route.insert(&p, r, place);
        }
    }
    assert!(good > 30 && bad > 1000, "{good} {bad}");
}

#[test]
fn search_keeps_its_books() {
    for seed in 0..4 {
        let p = parse(random(25, 25, seed).as_bytes()).unwrap();
        let mut best = Best { cost: i64::MAX, routes: Vec::new(), pool: Vec::new(), trace: Vec::new() };
        sisr::run(&p, &Clock::new(0.2), &mut Rng::new(seed), &mut best).unwrap();
        let mut seen: Vec<u32> = best.routes.concat();
        seen.sort_unstable();
        assert_eq!(seen, (1..=50).collect::<Vec<u32>>());
        assert_eq!(best.cost, p.cost(&best.routes));
        assert_eq!(best.cost, best.routes.iter().map(|r| replay(&p, r).unwrap()).sum::<i64>());
    }
}

#[test]
fn rounding() {
    for (square, value) in [(0, 0), (1, 1000), (2, 1414), (3, 1732), (5, 2236), (7, 2646), (250_000_000_000, 500_000_000)] {
        assert_eq!(thousandfold(square), value);
    }
}

#[test]
fn wrong_input() {
    let good = random(3, 3, 1);
    assert!(parse(good.as_bytes()).is_ok());
    for (from, to) in [("TYPE: PDPTW", "TYPE: CVRP"), ("CAPACITY: 20", "CAPACITY: x"), ("\n-1\n", "\n2\n-1\n"), (" 3 0 3\n", " 3 0 5\n")] {
        let bad = good.replacen(from, to, 1);
        assert_ne!(bad, good);
        assert!(parse(bad.as_bytes()).is_err());
    }
}
