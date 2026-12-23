//! Times the simplex on an MPS file: the root program, strong branching there, then random branchings.
//! Usage: `lp_bench FILE SECONDS BRANCHINGS [CHECK_EVERY [SEED]]`.
use solver_tracks::mip::simplex::{Simplex, Sparse, Status};
use solver_tracks::util::{Clock, Rng};

fn main() {
    let arg: Vec<String> = std::env::args().skip(1).collect();
    let number = |k: usize, other: f64| arg.get(k).map_or(other, |v| v.parse().unwrap());
    let name = arg[0].rsplit('/').next().unwrap().trim_end_matches(".mps").to_string();
    let (seconds, count, every) = (number(1, 60.0), number(2, 0.0) as usize, number(3, 0.0) as usize);
    let m = solver_tracks::mps::parse(&std::fs::read(&arg[0]).unwrap()).unwrap();
    let build = || Simplex::new(Sparse::from_lists(m.rows.iter()), &m.cost, &m.lower, &m.upper, &m.row_lower, &m.row_upper);
    let start = Clock::new(seconds);
    let mut s = build();
    let built = start.elapsed();
    let clock = Clock::new(seconds);
    let status = s.solve(&clock, usize::MAX);
    println!("{name:20} root {status:?} build {built:.3} solve {:.3} iterations {} objective {:.10e}", clock.elapsed(), s.iterations, s.objective() + m.offset);
    if status != Status::Optimal || count == 0 {
        return;
    }
    let clock = Clock::new(seconds);
    let open: Vec<usize> = (0..m.cost.len()).filter(|&j| m.integer[j] && (s.value(j) - s.value(j).round()).abs() > 1e-6).take(50).collect();
    let (before, mut gain) = (s.iterations, 0.0);
    for &j in &open {
        let v = s.value(j);
        for (lo, hi) in [(m.lower[j], v.floor()), (v.ceil(), m.upper[j])] {
            let bound = s.probe(&clock, j, lo, hi, 100).1;
            gain += if bound < f64::INFINITY { bound - s.objective() } else { 0.0 };
        }
    }
    let probes = (2 * open.len()).max(1) as f64;
    println!("{name:20} probe {} columns, {:.3} ms and {:.1} pivots a side, mean gain {:.3e}", open.len(), 1e3 * clock.elapsed() / probes, (s.iterations - before) as f64 / probes, gain / probes);
    let mut rng = Rng::new(number(4, 5.0) as u64);
    let clock = Clock::new(seconds);
    let root = s.basis();
    let (mut lo, mut hi) = (m.lower.clone(), m.upper.clone());
    let mut open: Vec<(usize, f64, f64)> = Vec::new();
    let mut nodes = vec![(root.clone(), 0usize)];
    let (mut time, mut worst, mut pivots, mut solves, mut wrong, mut infeasible, mut limits) = (0.0f64, 0.0f64, 0, 0, 0, 0, 0);
    for k in 0..count {
        if clock.over() {
            break;
        }
        let mut undo = status_bad(&s, rng.below(4) == 0);
        let fractional: Vec<usize> = (0..m.cost.len()).filter(|&j| m.integer[j] && lo[j] < hi[j] && (s.value(j) - s.value(j).round()).abs() > 1e-6).collect();
        undo |= fractional.is_empty();
        let tick = Clock::new(1e5);
        if undo {
            // Back to an earlier node with its basis.
            let to = rng.below(nodes.len());
            let depth = nodes[to].1;
            while open.len() > depth {
                let (j, a, b) = open.pop().unwrap();
                (lo[j], hi[j]) = (a, b);
                s.set_bounds(j, a, b);
            }
            nodes.truncate(to + 1);
            s.set_basis(&nodes[to].0);
        } else {
            let j = fractional[rng.below(fractional.len())];
            open.push((j, lo[j], hi[j]));
            if rng.below(2) == 0 { hi[j] = s.value(j).floor() } else { lo[j] = s.value(j).ceil() }
            s.set_bounds(j, lo[j], hi[j]);
        }
        let before = s.iterations;
        let status = s.solve(&clock, usize::MAX);
        let t = tick.elapsed();
        (time, worst, pivots, solves) = (time + t, worst.max(t), pivots + s.iterations - before, solves + 1);
        infeasible += usize::from(status == Status::Infeasible);
        limits += usize::from(status == Status::Limit && !clock.over());
        if status == Status::Optimal && !undo {
            nodes.push((s.basis(), open.len()));
        }
        if every > 0 && k % every == 0 && !clock.over() {
            let mut cold = build();
            for j in 0..lo.len() {
                cold.set_bounds(j, lo[j], hi[j]);
            }
            let other = cold.solve(&Clock::new(20.0), usize::MAX);
            let same = other == status && (status != Status::Optimal || (cold.objective() - s.objective()).abs() <= 1e-6 * (1.0 + s.objective().abs()));
            if !same && other != Status::Limit {
                wrong += 1;
                eprintln!("{name} {k}: warm {status:?} {} cold {other:?} {}", s.objective(), cold.objective());
            }
        }
    }
    println!("{name:20} warm {solves} solves, {:.3} ms each, worst {:.1} ms, {:.1} pivots each, {:.3} ms per pivot, {infeasible} infeasible, {limits} limits, {wrong} wrong",
             1e3 * time / solves as f64, 1e3 * worst, pivots as f64 / solves as f64, 1e3 * time / pivots.max(1) as f64);
}

/// True if there is no point to branch on, or by choice.
fn status_bad(s: &Simplex, choice: bool) -> bool {
    choice || !s.feasible
}
