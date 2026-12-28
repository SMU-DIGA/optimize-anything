//! Jobs that exclude each other in time, and what their order implies for a start.
//!
//! Two rows `t_i >= t_j + p - M y` and `t_j >= t_i + q - M (1 - y)` with positive `p` and `q` say that one of two
//! jobs waits for the other and that `y` tells which. Among jobs that all exclude each other every feasible
//! point has a full order. So a start is no earlier than the first release plus the time of everything that
//! goes before it, and by symmetry no later than the last end minus everything that comes after it (Nemhauser and
//! Savelsbergh, "A cutting plane algorithm for the single machine scheduling problem with release times", 1992).
//!
//! HiGHS 1.16.1 has the first kind for one set of jobs (`HighsMachineSchedSeparator.cpp`), which gave the idea. Here every
//! round looks for a set around every job.
use super::problem::Problem;
use crate::util::Clock;
use std::collections::{BTreeMap, HashMap};

/// One of `a < b` waits for the other.
#[derive(Clone, Copy, Debug)]
struct Pair {
    y: u32,
    /// Value of `y` with `a` first.
    one: bool,
    /// Least distance of the starts with `a` first and with `b` first.
    gaps: [f64; 2],
}

pub struct Orders {
    pairs: HashMap<(u32, u32), Pair>,
    near: Vec<(u32, Vec<u32>)>,
}

/// Most jobs in a set, and most first releases that are tried for it.
const JOBS: usize = 100;
const STARTS: usize = 8;

impl Orders {
    pub fn new(p: &Problem) -> Self {
        let binary = |j: usize| p.whole[j] && p.lo[j] == 0.0 && p.hi[j] == 1.0;
        // Switches that are always equal or opposite count as one: column to stand for it, and is it the same?
        let mut stands: HashMap<usize, (usize, bool)> = HashMap::new();
        let find = |stands: &HashMap<usize, (usize, bool)>, mut y: usize| {
            let mut same = true;
            while let Some(&(z, s)) = stands.get(&y) {
                (y, same) = (z, same == s);
            }
            (y, same)
        };
        for i in (0..p.m).filter(|&i| p.rows.len(i) == 2 && p.row_lo[i] == p.row_hi[i]) {
            let pair: Vec<(usize, f64)> = p.rows.at(i).collect();
            let (&[(y, a), (z, b)], side) = (&pair[..], p.row_lo[i]) else { continue };
            let same = a == -b && side == 0.0;
            if binary(y) && binary(z) && (same || a == b && side == a) {
                let ((y, u), (z, v)) = (find(&stands, y), find(&stands, z));
                if y != z {
                    stands.insert(z, (y, same == (u == v)));
                }
            }
        }
        // For the first and the second job: column, value and distance that it brings.
        let mut arcs: BTreeMap<(u32, u32), Vec<(u32, bool, f64)>> = BTreeMap::new();
        for i in (0..p.m).filter(|&i| p.rows.len(i) == 3 && p.row_lo[i] < p.row_hi[i]) {
            let (mut times, mut switch) = (Vec::with_capacity(3), Vec::with_capacity(3));
            p.rows.at(i).for_each(|e| if binary(e.0) { switch.push(e) } else { times.push(e) });
            let (&[(s, a), (t, b)], &[(y, big)]) = (&times[..], &switch[..]) else { continue };
            if (a + b).abs() > 1e-9 * a.abs() {
                continue;
            }
            for (side, sign) in [(p.row_lo[i], 1.0), (-p.row_hi[i], -1.0)] {
                if side.is_infinite() {
                    continue;
                }
                // `later - first >= (side - sign * big * y) / |a|`.
                let (later, first) = if sign * a > 0.0 { (s, t) } else { (t, s) };
                for one in [false, true] {
                    let gap = (side - if one { sign * big } else { 0.0 }) / a.abs();
                    if gap > 1e-6 {
                        let (z, same) = find(&stands, y);
                        arcs.entry((first as u32, later as u32)).or_default().push((z as u32, one == same, gap));
                    }
                }
            }
        }
        let mut pairs: HashMap<(u32, u32), Pair> = HashMap::new();
        let mut near: BTreeMap<u32, Vec<u32>> = BTreeMap::new();
        for (&(a, b), list) in arcs.iter().filter(|e| e.0 .0 < e.0 .1) {
            let Some(back) = arcs.get(&(b, a)) else { continue };
            let both = list.iter().flat_map(|&(y, one, gap)| back.iter().filter(move |e| e.0 == y && e.1 != one).map(move |e| Pair { y, one, gaps: [gap, e.2] }));
            if let Some(pair) = both.max_by(|u, v| (u.gaps[0] + u.gaps[1]).total_cmp(&(v.gaps[0] + v.gaps[1]))) {
                pairs.insert((a, b), pair);
                near.entry(a).or_default().push(b);
                near.entry(b).or_default().push(a);
            }
        }
        Self { pairs, near: near.into_iter().collect() }
    }

    pub fn is_empty(&self) -> bool {
        self.pairs.is_empty()
    }

    /// Column, its value and the distance of the starts when `first` goes before `later`.
    fn step(&self, first: u32, later: u32) -> Option<(usize, bool, f64)> {
        let turned = first > later;
        let pair = self.pairs.get(&if turned { (later, first) } else { (first, later) })?;
        Some((pair.y as usize, pair.one != turned, pair.gaps[usize::from(turned)]))
    }

    /// Rows `row * x <= rhs` that cut `x` off.
    pub fn separate(&self, x: &[f64], lo: &[f64], hi: &[f64], clock: &Clock) -> Vec<(Vec<(usize, f64)>, f64)> {
        let mut out = Vec::new();
        for (i, others) in &self.near {
            if clock.over() {
                break;
            }
            for before in [true, false] {
                out.extend(self.around(*i, others, before, x, lo, hi));
            }
        }
        out
    }

    /// The best row for the start of `i` from the jobs before it, or from those after it. The second is the
    /// first with time turned round: bounds and starts change their signs and every step its direction.
    fn around(&self, i: u32, others: &[u32], before: bool, x: &[f64], lo: &[f64], hi: &[f64]) -> Option<(Vec<(usize, f64)>, f64)> {
        let step = |a: u32, b: u32| if before { self.step(a, b) } else { self.step(b, a) };
        let release = |j: u32| if before { lo[j as usize] } else { -hi[j as usize] };
        let start = if before { x[i as usize] } else { -x[i as usize] };
        let share = |(y, one, _): (usize, bool, f64)| if one { x[y] } else { 1.0 - x[y] };
        let own = release(i);
        let mut order: Vec<(f64, u32)> = others.iter().filter(|&&j| release(j).is_finite()).filter_map(|&j| step(j, i).map(|s| (share(s) * s.2, j))).filter(|e| e.0 > 1e-6).collect();
        if !own.is_finite() || order.is_empty() {
            return None;
        }
        order.sort_by(|a, b| b.0.total_cmp(&a.0).then(a.1.cmp(&b.1)));
        let mut set: Vec<u32> = Vec::new();
        for (_, j) in order {
            if set.len() < JOBS && set.iter().all(|&k| self.step(j, k).is_some()) {
                set.push(j);
            }
        }
        // Jobs with an early release hold the first start down, so they may be worth leaving out.
        set.sort_by(|&a, &b| release(b).total_cmp(&release(a)).then(a.cmp(&b)));
        let ends: Vec<usize> = (1..=set.len()).filter(|&k| k == set.len() || release(set[k]) < release(set[k - 1]).min(own)).collect();
        let mut best: Option<(f64, usize, f64, Vec<f64>)> = None;
        for &k in ends.iter().step_by(ends.len().div_ceil(STARTS)).chain(ends.last()) {
            let first = own.min(release(set[k - 1]));
            let least = |j: u32| set[..k].iter().chain([&i]).filter(|&&l| l != j).filter_map(|&l| step(j, l)).fold(f64::INFINITY, |t, s| t.min(s.2));
            let times: Vec<f64> = set[..k].iter().map(|&j| least(j)).collect();
            let sum: f64 = set[..k].iter().zip(&times).filter_map(|(&j, t)| step(j, i).map(|s| share(s) * t)).sum();
            let depth = (first + sum - start) / (1.0 + times.iter().map(|t| t * t).sum::<f64>()).sqrt();
            if depth > best.as_ref().map_or(1e-6, |b| b.0) {
                best = Some((depth, k, first, times));
            }
        }
        let (_, k, first, times) = best?;
        let mut row = vec![(i as usize, if before { -1.0 } else { 1.0 })];
        let mut rhs = -first;
        for (&j, t) in set[..k].iter().zip(times) {
            let (y, one, _) = step(j, i)?;
            row.push((y, if one { t } else { -t }));
            rhs -= if one { 0.0 } else { t };
        }
        Some((row, rhs))
    }
}

#[cfg(test)]
mod tests {
    use super::super::problem::INF;
    use super::super::simplex::{Simplex, Status};
    use super::*;
    use crate::mps::Model;
    use crate::util::Rng;

    /// Random jobs with releases, ends, distances that depend on the order, scaled rows, turned switches and missing
    /// pairs. Every row must hold for all choices of the switches, whatever the starts.
    #[test]
    fn rows_keep_every_order() {
        let mut rng = Rng::new(21);
        let (mut seen, mut known) = ([0; 3], 0);
        for case in 0..250 {
            let jobs = 3 + rng.below(2);
            let mut model = Model { cost: vec![0.0; jobs], integer: vec![false; jobs], ..Model::default() };
            let end = (2 + rng.below(6 * jobs)) as f64;
            for _ in 0..jobs {
                model.lower.push(rng.below(6) as f64);
                model.upper.push(6.0 + end + rng.below(6) as f64);
            }
            let (mut doubled, mut pairs) = (0, 0);
            for a in 0..jobs {
                for b in a + 1..jobs {
                    if rng.below(12) == 0 {
                        continue;
                    }
                    pairs += 1;
                    let y = model.cost.len();
                    model.cost.push(rng.below(7) as f64 - 3.0);
                    model.integer.push(true);
                    model.lower.push(0.0);
                    model.upper.push(1.0);
                    let turned = rng.below(2) == 0;
                    // Some pairs have a switch for either direction, equal or opposite to each other.
                    let two = rng.below(4);
                    if two < 2 && doubled < 5 {
                        let z = model.cost.len();
                        model.cost.push(rng.below(7) as f64 - 3.0);
                        model.integer.push(true);
                        model.lower.push(0.0);
                        model.upper.push(1.0);
                        model.rows.push(vec![(y, 1.0), (z, if two == 0 { 1.0 } else { -1.0 })]);
                        let side = if two == 0 { 1.0 } else { 0.0 };
                        model.row_lower.push(side);
                        model.row_upper.push(side);
                        doubled += 1;
                    }
                    let z = model.cost.len() - 1;
                    for (first, later, one) in [(a, b, !turned), (b, a, turned)] {
                        let (gap, big) = (1.0 + rng.below(9) as f64, 40.0);
                        let by = [1.0, 2.0, -0.5, -1.0][rng.below(4)];
                        // later - first >= gap - big * (switch is off)
                        // The other direction of a pair with two switches uses the second one.
                        let (y, one) = if z != y && first == b { (z, one != (two == 0)) } else { (y, one) };
                        let (slope, side) = if one { (-big, gap - big) } else { (big, gap) };
                        model.rows.push(vec![(first, -by), (later, by), (y, by * slope)]);
                        model.row_lower.push(if by > 0.0 { by * side } else { -INF });
                        model.row_upper.push(if by > 0.0 { INF } else { by * side });
                    }
                }
            }
            (0..jobs).for_each(|j| model.cost[j] = rng.below(9) as f64 - 3.0);
            let clock = Clock::new(20.0);
            let Ok(p) = Problem::new(&model, &clock) else { continue };
            let mut lp = Simplex::new(p.rows.clone(), &p.cost, &p.lo, &p.hi, &p.row_lo, &p.row_hi);
            if lp.solve(&clock, usize::MAX) != Status::Optimal {
                continue;
            }
            let orders = Orders::new(&p);
            if (jobs..p.n).all(|j| p.lo[j] == 0.0 && p.hi[j] == 1.0) {
                assert_eq!(orders.pairs.len(), pairs, "{case}");
                known += pairs;
            }
            let n = p.n - jobs;
            let mut points = vec![lp.values()];
            points.extend((0..4).map(|_| (0..p.n).map(|j| p.lo[j] + rng.unit() * (p.hi[j] - p.lo[j])).collect()));
            let rows: Vec<_> = points.iter().flat_map(|x| orders.separate(x, &p.lo, &p.hi, &clock)).collect();
            for (row, rhs) in rows {
                let start = row.iter().find(|e| e.0 < jobs).unwrap();
                seen[usize::from(start.1 > 0.0)] += 1;
                let mut cost = vec![0.0; p.n];
                row.iter().for_each(|&(j, a)| cost[j] -= a);
                let mut one = Simplex::new(p.rows.clone(), &cost, &p.lo, &p.hi, &p.row_lo, &p.row_hi);
                for k in 0..1u32 << n {
                    let value = |j: usize| f64::from(k >> j & 1);
                    if (0..n).any(|j| value(j) < p.lo[jobs + j] || value(j) > p.hi[jobs + j]) {
                        continue;
                    }
                    (0..n).for_each(|j| one.set_bounds(jobs + j, value(j), value(j)));
                    if one.solve(&clock, usize::MAX) == Status::Optimal {
                        seen[2] += 1;
                        assert!(-one.objective() <= rhs + 1e-6, "{case} {row:?} <= {rhs}: {} at {:?}", -one.objective(), one.values());
                    }
                }
            }
        }
        assert!(seen[0] > 500 && seen[1] > 500 && seen[2] > 2000 && known > 200, "{seen:?} {known}");
    }
}
