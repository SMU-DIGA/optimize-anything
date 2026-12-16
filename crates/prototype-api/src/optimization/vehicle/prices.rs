//! Propose v23 degree, flow and rounded capacity prices without an LP
//! dependency. Every candidate is evaluated by the exact integer checker.
use super::{bound, check_cancelled, AtomicBool, VehicleCertificate, VehicleRouting, SCALE};
use std::collections::BTreeSet;

fn labels(p: &VehicleRouting) -> Vec<i64> {
    // Shortest depot labels satisfy |z_i - z_j| <= d_ij even when rounded
    // distances violate the triangle inequality. Full prices give the
    // demand-weighted radial bound with no edge penalties.
    let n = p.demands.len();
    let mut z = p.distances[0].clone();
    let mut done = vec![false; n];
    for _ in 0..n {
        let i = (0..n).filter(|&i| !done[i]).min_by_key(|&i| z[i]).unwrap();
        done[i] = true;
        for j in 0..n {
            z[j] = z[j].min(z[i] + p.distances[i][j]);
        }
    }
    z
}

// Try cuts on all customers, each incumbent route, and clusters around
// each customer. At most 4n+1 sets containing at most 16n entries.
fn groups(p: &VehicleRouting, routes: &[Vec<usize>]) -> Vec<Vec<usize>> {
    let n = p.demands.len();
    let mut sets = BTreeSet::new();
    sets.insert((1..n).collect::<Vec<_>>());
    for route in routes {
        let mut r = route.clone();
        r.sort_unstable();
        sets.insert(r);
    }
    for i in 1..n {
        let mut near: Vec<_> = (1..n).collect();
        near.sort_unstable_by_key(|&j| (i != j, p.distances[i][j], j));
        for k in [2, 4, 8] {
            if k < n {
                let mut r = near[..k].to_vec();
                r.sort_unstable();
                sets.insert(r);
            }
        }
    }
    let mut sets = sets
        .into_iter()
        .filter(|r| r.len() > 1 && r.iter().any(|&i| p.demands[i] != 0))
        .collect::<Vec<_>>();
    sets.sort_by_key(|side| std::cmp::Reverse(side.len()));
    sets
}

// Start at half the second cheapest residual incident on each customer.
// Shifting the all-customer cut next charges for the depot endpoints.
fn seed(residual: &mut [Vec<i64>], degree: &mut [i64]) {
    for (i, row) in residual.iter().enumerate().skip(1) {
        let mut cheapest = [row[0]; 2];
        for (j, &d) in row.iter().enumerate().skip(1) {
            if i != j && d < cheapest[1] {
                cheapest[1] = d;
                cheapest.sort_unstable();
            }
        }
        degree[i] = cheapest[1] / 2;
    }
    for (i, row) in residual.iter_mut().enumerate() {
        for (j, cost) in row.iter_mut().enumerate() {
            *cost -= degree[i] + degree[j];
        }
    }
}

// For fixed flow prices, shift each degree price in S by h and its cut
// multiplier by 2h. Internal edge costs stay fixed. Each crossing edge
// loses h, while the objective constant rises by 2h per required route.
// The 2k-th cheapest crossing (count depot edges twice) maximizes this
// one-dimensional concave dual, up to rounding. For a singleton, use the
// degree equality alone. Never take a negative capacity multiplier.
fn shift(
    p: &VehicleRouting,
    side: &[usize],
    residual: &mut [Vec<i64>],
    degree: &mut [i64],
    mu: &mut i64,
) {
    let mut member = vec![false; degree.len()];
    let mut load = 0;
    for &i in side {
        member[i] = true;
        load += p.demands[i];
    }
    let single = side.len() == 1;
    let trips = if single {
        1
    } else {
        ((load + p.capacity - 1) / p.capacity) as usize
    };
    let mut crossing = Vec::with_capacity(side.len() * (degree.len() + 1 - side.len()));
    for &i in side {
        crossing.push(residual[i][0]);
        for (j, &inside) in member.iter().enumerate() {
            if !inside && p.demands[i] + p.demands[j] <= p.capacity {
                crossing.push(residual[i][j]);
            }
        }
    }
    // The two depot copies per customer ensure there are at least 2k entries.
    let (_, kth, rest) = crossing.select_nth_unstable(2 * trips - 1);
    let next = rest.iter().min().copied().unwrap_or(*kth);
    let mut delta = (*kth + next) / 2;
    // Price caps bound all residual arithmetic: <= 1280 cut multipliers
    // and two degree prices per edge, each at most 10^14 in magnitude.
    const LIMIT: i64 = 100_000_000_000_000;
    if !single {
        delta = delta.clamp(-*mu / 2, (LIMIT - *mu) / 2);
    }
    for &i in side {
        delta = delta.clamp(-LIMIT - degree[i], LIMIT - degree[i]);
    }
    if delta == 0 {
        return;
    }
    if !single {
        *mu += 2 * delta;
    }
    for &i in side {
        degree[i] += delta;
        for (j, &inside) in member.iter().enumerate() {
            if !inside {
                residual[i][j] -= delta;
                residual[j][i] -= delta;
            }
        }
    }
}

// The flow discount is independent of degree and cut prices. These
// rounded residuals guide search only. The verifier divides only once.
fn discount(p: &VehicleRouting, i: usize, j: usize, diff: i64) -> i64 {
    let end = if diff >= 0 {
        p.capacity - 2 * p.demands[j]
    } else {
        2 * p.demands[i] - p.capacity
    };
    diff * end / p.capacity
}

// When choosing a load price for i we can also re-optimize its degree
// price: discharge exactly two incidences, so use the two cheapest
// compatible edges (including two possible depot copies). The degree
// price itself cancels out of the score. Stay in [0, 10^12] so each
// multiplication by a demand or a flow endpoint fits i64.
fn load_step(p: &VehicleRouting, i: usize, step: i64, residual: &mut [Vec<i64>], load: &mut [i64]) {
    let old = load[i];
    let edge = |j: usize, price: i64| {
        residual[i][j] + discount(p, i, j, old - load[j]) - discount(p, i, j, price - load[j])
    };
    let score = |price| {
        let mut pair = [edge(0, price); 2];
        for j in 1..load.len() {
            if j != i && p.demands[i] + p.demands[j] <= p.capacity {
                let cost = edge(j, price);
                if cost < pair[1] {
                    pair[1] = pair[0].max(cost);
                    pair[0] = pair[0].min(cost);
                }
            }
        }
        pair[0] + pair[1] + 2 * p.demands[i] * price / p.capacity
    };
    let (mut best, mut value) = (old, score(old));
    for price in [(old - step).max(0), (old + step).min(SCALE * SCALE)] {
        if price == old {
            continue;
        }
        let candidate = score(price);
        if candidate > value {
            best = price;
            value = candidate;
        }
    }
    if best != old {
        // Stage this row update before replacing the shared load price.
        let row: Vec<_> = (0..load.len()).map(|j| edge(j, best)).collect();
        for (j, cost) in row.into_iter().enumerate() {
            if i != j {
                residual[i][j] = cost;
                residual[j][i] = cost;
            }
        }
        load[i] = best;
    }
}

pub(super) fn propose(
    p: &VehicleRouting,
    routes: Vec<Vec<usize>>,
    cancel: &AtomicBool,
) -> Result<VehicleCertificate, String> {
    let n = p.demands.len();
    let labels = labels(p);
    let sets = groups(p, &routes);
    let mut best = VehicleCertificate {
        routes,
        degree: vec![0; n],
        load: labels.iter().map(|z| z * SCALE).collect(),
        cuts: vec![],
    };
    let mut lower = bound(p, &best, cancel)?;
    for part in [4, 3, 2, 1, 0] {
        check_cancelled(cancel)?;
        let mut trial = VehicleCertificate {
            routes: vec![],
            degree: vec![0; n],
            load: labels.iter().map(|v| v * (SCALE / 4) * part).collect(),
            cuts: vec![],
        };
        let mut mu = vec![0; sets.len()];
        let mut residual = vec![vec![0; n]; n];
        for i in 0..n {
            for j in 0..i {
                let diff = trial.load[i] - trial.load[j];
                let cost = p.distances[i][j] * SCALE - discount(p, i, j, diff);
                residual[i][j] = cost;
                residual[j][i] = cost;
            }
        }
        seed(&mut residual, &mut trial.degree);
        // Alternate degree/cut updates with two passes of progressively
        // smaller flow-price moves. Keep the strongest checked witness.
        for shift_bits in [0, 0, 0, 2, 3, 4, 5, 6, 3, 4, 5, 6, 7, 8, 9] {
            for (k, side) in sets.iter().enumerate() {
                check_cancelled(cancel)?;
                shift(p, side, &mut residual, &mut trial.degree, &mut mu[k]);
            }
            for i in 1..n {
                if shift_bits != 0 {
                    let step = (labels[i] * SCALE) >> shift_bits;
                    load_step(p, i, step, &mut residual, &mut trial.load);
                }
                shift(p, &[i], &mut residual, &mut trial.degree, &mut 0);
            }
            trial.cuts = sets
                .iter()
                .zip(&mu)
                .filter(|(_, &price)| price > 0)
                .map(|(side, &price)| (side.clone(), price))
                .collect();
            let value = bound(p, &trial, cancel)?;
            if value > lower {
                lower = value;
                best.degree.clone_from(&trial.degree);
                best.load.clone_from(&trial.load);
                best.cuts.clone_from(&trial.cuts);
            }
        }
    }
    Ok(best)
}
