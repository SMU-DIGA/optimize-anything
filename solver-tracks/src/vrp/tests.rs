use super::*;
use crate::util::Clock;

const TYPES: [&str; 6] = ["VRPTW", "PCVRPTW", "MDVRPTW", "SDVRPTW", "VRPB", "HFVRP"];

/// A random input of the type with `n` clients.
fn sample(kind: &str, n: usize, seed: u64) -> Problem {
    let mut rng = Rng::new(seed);
    let depots = if kind == "MDVRPTW" { 3 } else { 1 };
    let all = n + depots;
    let fleet = if kind == "SDVRPTW" { n } else { 2 * n };
    let mut t = format!("TYPE : {kind}\nDIMENSION : {all}\nEDGE_WEIGHT_TYPE : EUC_2D\n");
    if kind != "VRPB" {
        t += &format!("VEHICLES : {fleet}\n");
    }
    let mut table = |name: &str, rows: usize, f: &mut dyn FnMut(usize, &mut Rng) -> String| {
        t += &format!("{name}_SECTION\n");
        (1..=rows).for_each(|i| t += &format!("{i} {}\n", f(i, &mut rng)));
    };
    let client = |i: usize| i > depots;
    table("NODE_COORD", all, &mut |_, r| format!("{} {}", r.below(100), r.below(100)));
    table("DEMAND", all, &mut |i, r| if client(i) && (kind != "VRPB" || i % 3 > 0) { 1 + r.below(9) } else { 0 }.to_string());
    if kind == "VRPB" {
        table("BACKHAUL", all, &mut |i, r| if client(i) && i % 3 == 0 { 1 + r.below(9) } else { 0 }.to_string());
    }
    if kind.ends_with("TW") {
        table("SERVICE_TIME", all, &mut |i, _| if client(i) { "5".into() } else { "0".into() });
        table("TIME_WINDOW", all, &mut |i, r| {
            let a = r.below(200);
            if client(i) { format!("{a} {}", a + 10 + r.below(150)) } else { "0 600".into() }
        });
    }
    if kind == "PCVRPTW" {
        table("PRIZE", all, &mut |i, r| if client(i) { r.below(60) } else { 0 }.to_string());
    }
    if kind == "MDVRPTW" {
        table("VEHICLES_DEPOT", fleet, &mut |i, _| (1 + i % 3).to_string());
    }
    if kind == "HFVRP" {
        table("VEHICLES_FIXED_COST", fleet, &mut |i, _| (50 * (i % 3)).to_string());
        table("VEHICLES_UNIT_DISTANCE_COST", fleet, &mut |i, _| (1 + i % 3).to_string());
    }
    if kind == "HFVRP" || kind == "SDVRPTW" {
        table("CAPACITY", fleet, &mut |i, _| (40 - 10 * (i % 3)).to_string());
    }
    if kind == "SDVRPTW" {
        table("VEHICLES_ALLOWED_CLIENTS", fleet, &mut |i, _| (2..=all).filter(|c| c % 3 != i % 3 || i % 3 == 0).map(|c| format!("{c} ")).collect());
    }
    if kind != "HFVRP" && kind != "SDVRPTW" {
        t += "CAPACITY : 30\n";
    }
    if kind == "MDVRPTW" || kind == "SDVRPTW" {
        t += "VEHICLES_MAX_DURATION : 250\n";
    }
    t += "DEPOT_SECTION\n";
    (1..=depots).for_each(|d| t += &format!("{d}\n"));
    parse((t + "-1\nEOF\n").as_bytes()).unwrap()
}

#[test]
fn deltas_equal_recomputation() {
    for kind in TYPES {
        for seed in 0..12 {
            let p = sample(kind, 40, seed);
            let near = p.nearest(15, |a, b| p.d(a, b));
            let slots: Vec<usize> = p.kinds.iter().map(|k| k.vehicles.len().min(9)).collect();
            let mut local = local::Local::new(&p, &near, &slots);
            let mut rng = Rng::new(seed);
            for round in 0..4 {
                (local.load_price, local.time_price) = (1 + rng.below(300) as i64, 1 + rng.below(4) as i64);
                local.load(&hgs::scatter(&p, &slots, &mut rng), |_| true);
                let before = local.total();
                local.gained = 0;
                local.complete(&mut rng);
                local.run(&mut rng, &|| false);
                assert_eq!(before - local.gained, local.total(), "{kind} {seed} {round}");
            }
        }
    }
}

#[test]
fn searches_return_consistent_costs() {
    for kind in TYPES {
        for seed in 0..3 {
            let p = sample(kind, 30, seed);
            let mut rng = Rng::new(seed);
            let mut best = Best { cost: i64::MAX, routes: Vec::new(), pool: Vec::new(), trace: Vec::new() };
            sisr::run(&p, &Clock::new(0.05), &mut rng, &mut best);
            if best.cost == i64::MAX {
                continue; // a random input may have no solution
            }
            assert_eq!(best.cost, p.cost(&best.routes), "{kind} {seed}");
            hgs::run(&p, &Clock::new(0.1), &mut rng, &mut best);
            assert_eq!(best.cost, p.cost(&best.routes), "{kind} {seed}");
        }
    }
}
