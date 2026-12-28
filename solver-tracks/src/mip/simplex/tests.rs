//! Random programs with independent proofs of optimality.
use super::*;

/// Optimality of random small programs by primal feasibility and an equal Lagrangian bound.
#[test]
fn primal_and_dual_agree() {
    let mut rng = Rng::new(3);
    let clock = Clock::new(60.0);
    let mut solved = 0;
    for case in 0..2000 {
        let (n, m) = (1 + rng.below(12), 1 + rng.below(12));
        let mut lists = vec![Vec::new(); m];
        for list in &mut lists {
            for j in 0..n {
                if rng.unit() < 0.5 {
                    list.push((j, rng.below(9) as f64 - 4.0));
                }
            }
            list.retain(|e: &(usize, f64)| e.1 != 0.0);
        }
        let cost: Vec<f64> = (0..n).map(|_| rng.below(11) as f64 - 5.0).collect();
        let lo: Vec<f64> = (0..n).map(|_| if rng.below(6) == 0 { -INF } else { -(rng.below(4) as f64) }).collect();
        let hi: Vec<f64> = (0..n).map(|_| if rng.below(6) == 0 { INF } else { rng.below(7) as f64 }).collect();
        let point: Vec<f64> = (0..n).map(|j| rng.unit() * 2.0 + lo[j].max(-3.0)).map(|v| v.min(5.0)).collect();
        let (mut a, mut b) = (vec![-INF; m], vec![INF; m]);
        for i in 0..m {
            let v: f64 = lists[i].iter().map(|e| e.1 * point[e.0].clamp(lo[e.0], hi[e.0])).sum();
            match rng.below(4) {
                0 => (a[i], b[i]) = (v, v),
                1 => a[i] = v - 1.0,
                2 => b[i] = v + if case % 5 == 0 { -3.0 } else { 0.5 },
                _ => (a[i], b[i]) = (v - 1.0, v + 1.0),
            }
        }
        let mut s = Simplex::new(Sparse::from_lists(lists.iter()), &cost, &lo, &hi, &a, &b);
        let mut status = s.solve(&clock, 10_000);
        if case % 3 == 0 && status == Status::Optimal {
            // Warm start after a bound change and back again.
            s.set_bounds(0, lo[0].max(-1.0), lo[0].max(-1.0));
            assert_ne!(s.solve(&clock, 10_000), Status::Limit, "{case} {}", s.iterations);
            s.set_bounds(0, lo[0], hi[0]);
            status = s.solve(&clock, 10_000);
        }
        assert_ne!(status, Status::Limit, "{case} {} {}", s.iterations, s.factor.updates());
        if case % 5 != 0 {
            assert_ne!(status, Status::Infeasible, "{case}");
        }
        if status != Status::Optimal {
            continue;
        }
        solved += 1;
        let (x, y) = (s.values(), s.prices());
        let mut bound = 0.0;
        let mut reduced = cost.clone();
        for i in 0..m {
            let v: f64 = lists[i].iter().map(|e| e.1 * x[e.0]).sum();
            assert!(v >= a[i] - 1e-6 && v <= b[i] + 1e-6, "{case} row {i}: {v}");
            for e in &lists[i] {
                reduced[e.0] -= y[i] * e.1;
            }
            if y[i].abs() > 1e-6 {
                bound += y[i] * if y[i] > 0.0 { a[i] } else { b[i] };
            }
        }
        for j in 0..n {
            assert!(x[j] >= lo[j] - 1e-6 && x[j] <= hi[j] + 1e-6);
            if reduced[j].abs() > 1e-6 {
                bound += reduced[j] * if reduced[j] > 0.0 { lo[j] } else { hi[j] };
            }
        }
        assert!((bound - s.objective()).abs() < 1e-4, "{case}: {bound} {}", s.objective());
    }
    assert!(solved > 1000, "{solved}");
}

/// Appended rows, dropped rows and a restored basis give the same optimum as a new program.
#[test]
fn rows_come_and_go() {
    let mut rng = Rng::new(11);
    let clock = Clock::new(60.0);
    for case in 0..300 {
        let (n, m) = (3 + rng.below(10), 2 + rng.below(8));
        let row = |rng: &mut Rng| -> (Vec<(usize, f64)>, f64, f64) {
            let list: Vec<(usize, f64)> = (0..n).filter_map(|j| (rng.unit() < 0.6).then(|| (j, 1.0 + rng.below(9) as f64))).collect();
            (list, -INF, 3.0 + rng.below(20) as f64)
        };
        let rows: Vec<_> = (0..m + 4).map(|_| row(&mut rng)).collect();
        let cost: Vec<f64> = (0..n).map(|_| -(rng.below(9) as f64)).collect();
        let (lo, hi) = (vec![0.0; n], (0..n).map(|_| 1.0 + rng.below(4) as f64).collect::<Vec<_>>());
        let program = |rows: &[(Vec<(usize, f64)>, f64, f64)]| {
            let a: Vec<f64> = rows.iter().map(|r| r.1).collect();
            let b: Vec<f64> = rows.iter().map(|r| r.2).collect();
            Simplex::new(Sparse::from_lists(rows.iter().map(|r| &r.0)), &cost, &lo, &hi, &a, &b)
        };
        let solve = |s: &mut Simplex| {
            assert_eq!(s.solve(&clock, 10_000), Status::Optimal, "{case}");
            s.objective()
        };
        let mut s = program(&rows[..m]);
        let small = solve(&mut s);
        let old = s.basis();
        s.append(&rows[m..]);
        let large = solve(&mut s);
        assert!((large - solve(&mut program(&rows))).abs() < 1e-6, "{case}");
        for r in 0..s.rows() {
            let mut sum = vec![0.0; n];
            for (i, y) in s.multipliers_of(r) {
                for &(j, a) in &rows[i].0 {
                    sum[j] += y * a;
                }
            }
            for (j, v) in sum.iter().enumerate() {
                if s.is_basic(j) {
                    assert!((v - f64::from(u8::from(s.basic(r) == j))).abs() < 1e-7, "{case} {v}");
                }
            }
        }
        let keep: Vec<bool> = (0..m + 4).map(|i| i < m).collect();
        let kept = s.retain_rows(&keep);
        let left: Vec<_> = rows.iter().zip(&kept).filter(|e| *e.1).map(|e| e.0.clone()).collect();
        assert!((solve(&mut s) - solve(&mut program(&left))).abs() < 1e-6, "{case}");
        let mut t = program(&rows[..m]);
        t.set_basis(&old);
        assert!((solve(&mut t) - small).abs() < 1e-6 && t.iterations == 0, "{case} {}", t.iterations);
    }
}

/// A random sparse program with a feasible point: rows, cost, column bounds and row bounds.
struct Case {
    rows: Vec<Vec<(usize, f64)>>,
    cost: Vec<f64>,
    lo: Vec<f64>,
    hi: Vec<f64>,
    a: Vec<f64>,
    b: Vec<f64>,
}

impl Case {
    fn new(rng: &mut Rng, n: usize, m: usize) -> Self {
        let mut rows = vec![Vec::new(); m];
        for row in &mut rows {
            for j in 0..n {
                if rng.unit() < 4.0 / n as f64 {
                    row.push((j, (1 + rng.below(5)) as f64 * if rng.below(3) == 0 { -1.0 } else { 1.0 }));
                }
            }
        }
        let cost = (0..n).map(|_| rng.below(21) as f64 - 10.0).collect();
        let lo: Vec<f64> = (0..n).map(|_| if rng.below(20) == 0 { -INF } else { 0.0 }).collect();
        let hi: Vec<f64> = (0..n).map(|_| if rng.below(20) == 0 { INF } else { (1 + rng.below(6)) as f64 }).collect();
        // Integral points make many programs degenerate.
        let point: Vec<f64> = (0..n).map(|_| rng.below(2) as f64).collect();
        let (mut a, mut b) = (vec![-INF; m], vec![INF; m]);
        for (i, row) in rows.iter().enumerate() {
            let v: f64 = row.iter().map(|e| e.1 * point[e.0]).sum();
            match rng.below(4) {
                0 => (a[i], b[i]) = (v, v),
                1 => a[i] = v,
                2 => b[i] = v,
                _ => (a[i], b[i]) = (v - 3.0, v),
            }
        }
        Self { rows, cost, lo, hi, a, b }
    }
    fn program(&self) -> Simplex {
        Simplex::new(Sparse::from_lists(self.rows.iter()), &self.cost, &self.lo, &self.hi, &self.a, &self.b)
    }
    /// Least total violation of the rows, a program that is always feasible and bounded.
    fn distance(&self) -> f64 {
        let (n, m) = (self.cost.len(), self.rows.len());
        let mut wide = Self { rows: self.rows.clone(), cost: vec![0.0; n], lo: self.lo.clone(), hi: self.hi.clone(), a: self.a.clone(), b: self.b.clone() };
        for i in 0..m {
            wide.rows[i].extend([(n + 2 * i, 1.0), (n + 2 * i + 1, -1.0)]);
        }
        wide.cost.resize(n + 2 * m, 1.0);
        wide.lo.resize(n + 2 * m, 0.0);
        wide.hi.resize(n + 2 * m, INF);
        let mut s = wide.program();
        assert_eq!(s.solve(&Clock::new(60.0), 100_000), Status::Optimal);
        s.objective()
    }
}

fn close(a: f64, b: f64) -> bool {
    (a - b).abs() <= 1e-6 * (1.0 + a.abs().max(b.abs()))
}

/// Dives, jumps back, rows and probes on one program always agree with a new one.
#[test]
fn warm_starts_agree_with_cold_ones() {
    let mut rng = Rng::new(17);
    let clock = Clock::new(300.0);
    let (mut optimal, mut infeasible) = (0, 0);
    for case in 0..120 {
        let (n, m) = (20 + rng.below(60), 10 + rng.below(50));
        let mut c = Case::new(&mut rng, n, m);
        let mut s = c.program();
        let mut nodes = Vec::new();
        for step in 0..25 {
            let status = s.solve(&clock, 100_000);
            let mut cold = c.program();
            assert_eq!(cold.solve(&clock, 100_000), status, "{case} {step}");
            if status == Status::Optimal {
                optimal += 1;
                assert!(close(s.objective(), cold.objective()), "{case} {step}: {} {}", s.objective(), cold.objective());
                assert!(close(s.dual_bound(), s.objective()), "{case} {step}: {} {}", s.dual_bound(), s.objective());
                nodes.push((s.basis(), c.lo.clone(), c.hi.clone()));
                // A probe is a valid bound of its branch and leaves everything as it was.
                let j = rng.below(n);
                let v = s.value(j).floor();
                let (x, basis) = (s.values(), s.basis());
                let (probed, bound) = s.probe(&clock, j, c.lo[j].min(v), v, if step % 2 == 0 { 3 } else { 1000 });
                assert!(x == s.values() && basis == s.basis(), "{case} {step}");
                cold.set_bounds(j, c.lo[j].min(v), v);
                match cold.solve(&clock, 100_000) {
                    Status::Optimal => assert!(bound <= cold.objective() + 1e-6 * (1.0 + bound.abs()) && probed != Status::Infeasible, "{case} {step}"),
                    Status::Infeasible => assert!(probed == Status::Infeasible || step % 2 == 0, "{case} {step} {probed:?}"),
                    _ => {}
                }
            } else if status == Status::Infeasible {
                infeasible += 1;
                assert!(c.distance() > 1e-6, "{case} {step}");
            }
            if status != Status::Optimal || rng.below(5) == 0 {
                let Some((basis, lo, hi)) = nodes.get(rng.below(nodes.len().max(1))).cloned() else { break };
                (0..n).for_each(|j| s.set_bounds(j, lo[j], hi[j]));
                (c.lo, c.hi) = (lo, hi);
                s.set_basis(&basis);
            } else if rng.below(6) == 0 {
                let row = vec![(rng.below(n / 2), 1.0), (n / 2 + rng.below(n / 2), 2.0)];
                let side = row.iter().map(|e| e.1 * s.value(e.0)).sum::<f64>() - 0.5;
                s.append(&[(row.clone(), -INF, side)]);
                c.rows.push(row);
                c.a.push(-INF);
                c.b.push(side);
            } else {
                let j = rng.below(n);
                let v = s.value(j);
                if rng.below(2) == 0 {
                    c.hi[j] = v.floor().max(c.lo[j]);
                } else {
                    c.lo[j] = v.ceil().min(c.hi[j]);
                }
                s.set_bounds(j, c.lo[j], c.hi[j]);
            }
        }
    }
    assert!(optimal > 1000 && infeasible > 50, "{optimal} {infeasible}");
}

/// The cutoff ends a solve exactly when the optimum is not below it, cold and warm.
#[test]
fn cutoff_is_exact() {
    let mut rng = Rng::new(23);
    let clock = Clock::new(300.0);
    let mut stopped = 0;
    for case in 0..400 {
        let (n, m) = (10 + rng.below(40), 5 + rng.below(40));
        let c = Case::new(&mut rng, n, m);
        let mut s = c.program();
        if s.solve(&clock, 100_000) != Status::Optimal {
            continue;
        }
        let j = rng.below(n);
        let bounds = (c.lo[j], s.value(j).floor().max(c.lo[j]));
        for warm in [false, true] {
            let mut full = c.program();
            if warm {
                full.set_bounds(j, bounds.0, bounds.1);
            }
            let status = full.solve(&clock, 100_000);
            for gap in [0.01, -0.01, 3.0, -3.0] {
                let mut t = if warm { s.clone() } else { c.program() };
                if warm {
                    t.set_bounds(j, bounds.0, bounds.1);
                }
                t.cutoff = full.objective() + gap;
                let found = t.solve(&clock, 100_000);
                if status != Status::Optimal {
                    assert_eq!(found, status, "{case} {warm} {gap}");
                } else if gap > 0.0 {
                    assert!(found == Status::Optimal && close(t.objective(), full.objective()), "{case} {warm} {gap}");
                } else {
                    // The last step may end at an optimum before the bound is looked at.
                    stopped += usize::from(found == Status::Infeasible);
                    assert!(found == Status::Infeasible || close(t.objective(), full.objective()), "{case} {warm} {gap}");
                }
            }
        }
    }
    assert!(stopped > 1000, "{stopped}");
}

/// Units of rows and columns do not matter, even over twelve orders of magnitude.
#[test]
fn bad_scaling() {
    let mut rng = Rng::new(29);
    let clock = Clock::new(300.0);
    let mut solved = 0;
    for case in 0..300 {
        let (n, m) = (10 + rng.below(30), 5 + rng.below(30));
        let mut c = Case::new(&mut rng, n, m);
        let mut plain = c.program();
        let status = plain.solve(&clock, 100_000);
        let mut unit = || 10f64.powi(rng.below(7) as i32 - 3);
        let columns: Vec<f64> = (0..n).map(|_| unit()).collect();
        for i in 0..m {
            let r = unit();
            c.rows[i].iter_mut().for_each(|e| e.1 *= r * columns[e.0]);
            (c.a[i], c.b[i]) = (c.a[i] * r, c.b[i] * r);
        }
        for j in 0..n {
            (c.cost[j], c.lo[j], c.hi[j]) = (c.cost[j] * columns[j], c.lo[j] / columns[j], c.hi[j] / columns[j]);
        }
        let mut s = c.program();
        assert_eq!(s.solve(&clock, 100_000), status, "{case}");
        if status == Status::Optimal {
            solved += 1;
            assert!((s.objective() - plain.objective()).abs() < 1e-4 * (1.0 + plain.objective().abs()), "{case}: {} {}", s.objective(), plain.objective());
        }
    }
    assert!(solved > 200, "{solved}");
}

/// Assignment programs, where almost every step is degenerate, against all permutations.
#[test]
fn assignment() {
    fn best(cost: &[f64], n: usize, i: usize, used: usize) -> f64 {
        if i == n {
            return 0.0;
        }
        (0..n).filter(|j| used >> j & 1 == 0).map(|j| cost[i * n + j] + best(cost, n, i + 1, used | 1 << j)).fold(INF, f64::min)
    }
    let mut rng = Rng::new(31);
    let clock = Clock::new(60.0);
    for case in 0..60 {
        let n = 2 + rng.below(6);
        let cost: Vec<f64> = (0..n * n).map(|_| rng.below(4) as f64).collect();
        let rows: Vec<Vec<(usize, f64)>> = (0..n).map(|i| (0..n).map(|j| (i * n + j, 1.0)).collect()).chain((0..n).map(|j| (0..n).map(|i| (i * n + j, 1.0)).collect())).collect();
        let one = vec![1.0; 2 * n];
        let mut s = Simplex::new(Sparse::from_lists(rows.iter()), &cost, &vec![0.0; n * n], &vec![INF; n * n], &one, &one);
        assert_eq!(s.solve(&clock, 10_000), Status::Optimal, "{case}");
        assert!(close(s.objective(), best(&cost, n, 0, 0)), "{case}");
    }
}

#[test]
fn free_unbounded_and_infeasible() {
    let clock = Clock::new(60.0);
    let solve = |rows: &[Vec<(usize, f64)>], cost: &[f64], lo: &[f64], hi: &[f64], a: &[f64], b: &[f64]| {
        let mut s = Simplex::new(Sparse::from_lists(rows.iter()), cost, lo, hi, a, b);
        (s.solve(&clock, 10_000), s.objective())
    };
    let pair = [vec![(0, 1.0), (1, 1.0)], vec![(0, 1.0), (1, -1.0)]];
    // Two free columns between two rows.
    let free = [-INF; 2];
    let (status, value) = solve(&pair, &[2.0, 1.0], &free, &[INF; 2], &[1.0, -3.0], &[INF, 5.0]);
    assert!(status == Status::Optimal && (value - 0.0).abs() < 1e-9, "{status:?} {value}");
    // No row holds the direction (1, 1).
    assert_eq!(solve(&pair, &[-1.0, -1.0], &free, &[INF; 2], &[1.0, -3.0], &[INF, 5.0]).0, Status::Unbounded);
    assert_eq!(solve(&[vec![]], &[-1.0], &[0.0], &[INF], &[-INF], &[1.0]).0, Status::Unbounded);
    // x + y >= 5 with x, y <= 2, and free columns with contradicting rows.
    assert_eq!(solve(&pair, &[1.0, 1.0], &[0.0; 2], &[2.0; 2], &[5.0, -INF], &[INF; 2]).0, Status::Infeasible);
    let twice = [vec![(0, 1.0), (1, 1.0)], vec![(0, 2.0), (1, 2.0)]];
    assert_eq!(solve(&twice, &[1.0, -1.0], &free, &[INF; 2], &[1.0, 4.0], &[1.0, 5.0]).0, Status::Infeasible);
    // An empty row that asks for something, crossed bounds, and no rows at all.
    assert_eq!(solve(&[vec![]], &[1.0], &[0.0], &[1.0], &[1.0], &[INF]).0, Status::Infeasible);
    assert_eq!(solve(&[vec![(0, 1.0)]], &[1.0], &[2.0], &[1.0], &[-INF], &[INF]).0, Status::Infeasible);
    let (status, value) = solve(&[], &[1.0, -2.0], &[-1.0; 2], &[3.0; 2], &[], &[]);
    assert!(status == Status::Optimal && value == -7.0, "{status:?} {value}");
}

/// Singular bases, bases of the wrong size and bases of another program are repaired.
#[test]
fn any_basis_will_do() {
    let mut rng = Rng::new(37);
    let clock = Clock::new(300.0);
    for case in 0..500 {
        let (n, m) = (5 + rng.below(40), 3 + rng.below(40));
        let c = Case::new(&mut rng, n, m);
        let mut cold = c.program();
        let status = cold.solve(&clock, 100_000);
        let mut s = c.program();
        let share = rng.unit();
        let state = (0..rng.below(n + m + 1)).map(|_| if rng.unit() < share { BASIC } else { rng.below(2) as u8 }).collect();
        s.set_basis(&Basis { state, weight: Vec::new() });
        assert_eq!(s.solve(&clock, 100_000), status, "{case}");
        if status == Status::Optimal {
            assert!(close(s.objective(), cold.objective()), "{case}");
            // An optimal basis is found again without a step.
            cold.set_basis(&s.basis());
            let before = cold.iterations;
            assert!(cold.solve(&clock, 100_000) == Status::Optimal && cold.iterations == before, "{case}");
        }
    }
}

/// A limit leaves a valid bound, and the solve can go on.
#[test]
fn stops_and_goes_on() {
    let mut rng = Rng::new(41);
    let clock = Clock::new(300.0);
    for case in 0..200 {
        let c = Case::new(&mut rng, 60, 40);
        let mut whole = c.program();
        if whole.solve(&clock, 100_000) != Status::Optimal {
            continue;
        }
        let mut s = c.program();
        let mut status = Status::Limit;
        for _ in 0..1000 {
            status = s.solve(&clock, 5);
            assert!(s.dual_bound() <= whole.objective() + 1e-6 * (1.0 + whole.objective().abs()), "{case}");
            if status != Status::Limit {
                break;
            }
        }
        assert!(status == Status::Optimal && close(s.objective(), whole.objective()), "{case} {status:?}");
        assert_eq!(whole.solve(&Clock::new(0.0), 100_000), Status::Limit);
    }
}

/// One huge cost must not hide the small ones. Without its column the program has the same optimum.
#[test]
fn small_costs_count_beside_huge_ones() {
    let mut rng = Rng::new(11);
    let clock = Clock::new(60.0);
    for case in 0..3000 {
        let (n, m) = (4 + rng.below(12), 3 + rng.below(8));
        let mut lists = vec![Vec::new(); m];
        for list in &mut lists {
            for j in 0..n {
                if rng.unit() < 0.5 {
                    list.push((j, 1.0 + rng.below(9) as f64));
                }
            }
        }
        let cost: Vec<f64> = (0..n).map(|j| if j == 0 { 1e12 } else { -1.0 - rng.below(9) as f64 }).collect();
        let top: Vec<f64> = (0..m).map(|_| (1 + rng.below(1000)) as f64 * 1e3).collect();
        let solve = |first: f64, most: f64| {
            let (mut cost, mut hi) = (cost.clone(), vec![1e5; n]);
            (cost[0], hi[0]) = (first, most);
            let mut lp = Simplex::new(Sparse::from_lists(lists.iter()), &cost, &vec![0.0; n], &hi, &vec![-INF; m], &top);
            assert_eq!(lp.solve(&clock, usize::MAX), Status::Optimal, "{case}");
            lp
        };
        let (lp, right) = (solve(1e12, 1e5), solve(0.0, 0.0));
        assert!((lp.objective() - right.objective()).abs() <= 1e-5 * right.objective().abs(), "{case}: {} instead of {}", lp.objective(), right.objective());
        assert!(lp.floor() <= right.objective() + 1e-6 * right.objective().abs(), "{case}");
    }
}
