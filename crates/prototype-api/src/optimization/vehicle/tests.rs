use super::*;

fn small() -> VehicleRouting {
    VehicleRouting {
        name: "rounded capacity".into(),
        capacity: 2,
        demands: vec![0, 1, 1, 1],
        distances: vec![
            vec![0, 5, 5, 5],
            vec![5, 0, 1, 1],
            vec![5, 1, 0, 1],
            vec![5, 1, 1, 0],
        ],
        ..Default::default()
    }
}

#[test]
fn two_trips_required_and_singleton_depot_edge_is_charged_twice() {
    let p = small();
    let cancel = AtomicBool::new(false);
    let cert = solve(&p, &cancel).unwrap();
    assert_eq!(verify(&p, &cert, &cancel).unwrap(), (21, 21));
    assert!(cert.cuts.iter().any(|(s, _)| s == &[1, 2, 3]));
    let mut no_cuts = cert;
    no_cuts.cuts.clear();
    assert!(verify(&p, &no_cuts, &cancel).unwrap().1 < 21);
}

#[test]
fn reject_invalid_routes_cuts_and_prices() {
    let p = small();
    let cancel = AtomicBool::new(false);
    let original = solve(&p, &cancel).unwrap();
    let mut c = original.clone();
    for routes in [
        vec![vec![1, 2], vec![3], vec![]],
        vec![vec![1, 2], vec![1, 3]],
        vec![vec![1, 2, 3]],
        vec![vec![1, 2]],
        vec![vec![0, 1], vec![2, 3]],
        vec![vec![1, usize::MAX], vec![2, 3]],
    ] {
        c.routes = routes;
        assert!(verify(&p, &c, &cancel).is_err());
    }
    let mut c = original.clone();
    for cuts in [
        vec![(vec![2, 1], 1)],
        vec![(vec![0, 1], 1)],
        vec![(vec![], 1)],
        vec![(vec![1, 2], -1)],
        vec![(vec![1, 1], 1)],
        vec![(vec![1, 9], 1)],
        vec![(vec![1, 2], 1), (vec![1, 2], 2)],
    ] {
        c.cuts = cuts;
        assert!(verify(&p, &c, &cancel).is_err());
    }
    let mut c = original.clone();
    c.load[0] = 1;
    assert!(verify(&p, &c, &cancel).is_err());
    let mut c = original;
    c.degree.pop();
    assert!(verify(&p, &c, &cancel).is_err());
}

#[test]
fn validate_shape_ranges_and_cancellation() {
    let mut p = small();
    let cancel = AtomicBool::new(false);
    let cert = solve(&p, &cancel).unwrap();
    cancel.store(true, Ordering::Relaxed);
    assert!(solve(&p, &cancel).is_err());
    assert!(verify(&p, &cert, &cancel).is_err());
    p.distances[0][1] += 1;
    assert!(validate(&p).is_err());
    p.distances[0].pop();
    assert!(validate(&p).is_err());
    p = small();
    p.demands[1] = 3;
    assert!(validate(&p).is_err());
    p.demands[1] = 0;
    assert!(validate(&p).is_ok());
    p.capacity = i64::MAX;
    assert!(validate(&p).is_err());
    p = small();
    p.distances[0][0] = 1;
    assert!(validate(&p).is_err());
    p.demands = vec![0; 258];
    assert!(validate(&p).is_err());
}

// Enumerate every remaining customer and both choices of starting
// another route or continuing the current trip. No triangle inequality.
fn optimum(p: &VehicleRouting, mask: u32, at: usize, load: i64) -> i64 {
    let d = &p.distances;
    if mask == 0 {
        return d[at][0];
    }
    let mut best = i64::MAX;
    for i in 1..p.demands.len() {
        if mask & (1 << i) == 0 {
            continue;
        }
        let tail = mask ^ (1 << i);
        let q = p.demands[i];
        if load + q <= p.capacity {
            best = best.min(d[at][i] + optimum(p, tail, i, load + q));
        }
        if at != 0 {
            best = best.min(d[at][0] + d[0][i] + optimum(p, tail, i, q));
        }
    }
    best
}

#[test]
fn exact_replay_encloses_enumerated_optimum_even_for_extreme_prices() {
    let mut state = 42u64;
    let mut random = || {
        state = state.wrapping_mul(6364136223846793005).wrapping_add(1);
        (state >> 32) as i64
    };
    let cancel = AtomicBool::new(false);
    for sample in 0..18 {
        let n = 2 + sample % 6;
        let mut p = VehicleRouting {
            name: "nonmetric".into(),
            capacity: 1_000_000,
            demands: vec![0; n],
            distances: vec![vec![0; n]; n],
            ..Default::default()
        };
        for i in 1..n {
            p.demands[i] = (random() % 5) * 250_000;
            for j in 0..i {
                let d = (random() % 11) * 100_000;
                p.distances[i][j] = d;
                p.distances[j][i] = d;
            }
        }
        let opt = optimum(&p, (1 << n) - 2, 0, 0);
        let mut c = solve(&p, &cancel).unwrap();
        let (cost, lo) = verify(&p, &c, &cancel).unwrap();
        assert!(lo <= opt && opt <= cost);
        c.degree[1] = i64::MAX;
        c.load[1] = i64::MIN;
        c.load[n - 1] = i64::MAX;
        c.cuts = vec![((1..n).collect(), i64::MAX)];
        assert!(verify(&p, &c, &cancel).unwrap().1 <= opt);
    }
}
