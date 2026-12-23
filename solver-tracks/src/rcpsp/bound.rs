//! Destructive lower bounds: assume a length and derive a contradiction.
//! Klein and Scholl, "Computing lower bounds by destructive improvement", EJOR 112 (1999).
//!
//! Propagation: precedence, pairs of jobs that cannot overlap (Brucker and Knust 2000), time
//! table, and energetic reasoning over intervals (Baptiste, Le Pape and Nuijten 1999). Energy also
//! runs on redundant resources: other weights whose capacity is the best subset of jobs that fits
//! the original resource (after Carlier and Neron 2003), and sets of pairwise exclusive jobs.
//! When propagation alone is not enough, windows are shaved and a small tree of cases is refuted.
//!
//! The evidence is the list of deductions. The checker repeats each of them with its own code:
//! `{"horizon": T, "rows": [..], "proof": [step, ..]}` shows that no schedule has length `T`.
//! A step is `0` (precedence, pairs and time table up to the fixpoint), `[row, a, b]` (energy of
//! a row in `[a, b)`), `{"job": j, "below": t, "proof": ..}` (a start before `t` is refuted, so it
//! is at least `t`), the same with `above`, or `{"pair": [i, j], "proof": ..}` (`i` before `j` is
//! refuted, so `j` comes first). Rows start with the original resources.
use super::cp::{self, Engine, Windows};
use super::{Best, Instance};
use crate::util::Clock;
use serde_json::{json, Value};

/// Limits of a proof, so that the checker stays fast.
const NODES: usize = 6000;
const STEPS: usize = 100_000;

struct Row {
    weight: Vec<i64>,
    cap: i64,
}

enum Step {
    Fix,
    Energy(u32, i32, i32),
    Below(usize, i32, Vec<Step>),
    Above(usize, i32, Vec<Step>),
    Before(usize, usize, Vec<Step>),
}

fn write(steps: &[Step]) -> Value {
    steps.iter().map(|s| match s {
        Step::Fix => json!(0),
        Step::Energy(r, a, b) => json!([r, a, b]),
        Step::Below(j, t, p) => json!({"job": j, "below": t, "proof": write(p)}),
        Step::Above(j, t, p) => json!({"job": j, "above": t, "proof": write(p)}),
        Step::Before(i, j, p) => json!({"pair": [i, j], "proof": write(p)}),
    }).collect()
}

enum End {
    Refuted(Vec<Step>),
    Schedule(Vec<i32>),
    Open,
}

#[derive(Clone)]
struct State {
    x: Windows,
    arcs: Vec<(u32, u32)>,
}

struct Prover<'a> {
    inst: &'a Instance,
    engine: Engine,
    rows: Vec<Row>,
    listed: Vec<Value>,
    pairs: Vec<(usize, usize)>,
    end: i32,
    nodes: usize,
    steps: usize,
    clock: Clock,
    gain: Vec<i64>,
}

/// Largest total weight of jobs that fit the capacity together.
fn subset(demand: &[i64], weight: &[i64], cap: i64) -> i64 {
    let mut top = vec![0i64; cap as usize + 1];
    for (&q, &w) in demand.iter().zip(weight) {
        if w > 0 {
            for c in (q as usize..top.len()).rev() {
                top[c] = top[c].max(top[c - q as usize] + w);
            }
        }
    }
    top[cap as usize]
}

/// Evidence for the critical path: the first windows are empty already.
pub(crate) fn critical_path(inst: &Instance) -> Value {
    json!({"horizon": inst.critical_path() - 1, "rows": [], "proof": []})
}

impl<'a> Prover<'a> {
    fn new(inst: &'a Instance, clock: &Clock) -> Self {
        let n = inst.n;
        // Transitive precedence, needed for cliques.
        let mut after = vec![vec![false; n]; n];
        for &i in inst.topo.iter().rev() {
            for &j in &inst.succ[i] {
                after[i][j] = true;
                for k in 0..n {
                    let reach = after[j][k];
                    after[i][k] |= reach;
                }
            }
        }
        let busy = |j: usize| inst.dur[j] > 0;
        let clash = |i: usize, j: usize| {
            busy(i) && busy(j) && inst.req.iter().zip(&inst.cap).any(|(q, &c)| q[i].saturating_add(q[j]) > c)
        };
        let mut pairs = Vec::new();
        for i in 0..n {
            for j in i + 1..n {
                if clash(i, j) && !after[i][j] && !after[j][i] {
                    pairs.push((i, j));
                }
            }
        }
        let mut rows: Vec<Row> =
            inst.req.iter().zip(&inst.cap).map(|(q, &cap)| Row { weight: q.clone(), cap }).collect();
        let mut extra: Vec<(f64, Row, Value)> = Vec::new();
        let ratio = |w: &[i64], cap: i64| {
            w.iter().zip(&inst.dur).map(|(&w, &d)| w as f64 * f64::from(d)).sum::<f64>() / cap.max(1) as f64
        };
        for (r, (q, &cap)) in inst.req.iter().zip(&inst.cap).enumerate() {
            if cap == 0 || cap > 5000 || clock.over() {
                continue;
            }
            let mut seen: Vec<Vec<i64>> = Vec::new();
            let mut levels: Vec<i64> = q.iter().copied().filter(|&x| x > 0 && 2 * x <= cap + 1).collect();
            levels.sort_unstable();
            levels.dedup();
            // Small demands dropped and complements of small demands raised to the capacity.
            let mut tries: Vec<Vec<i64>> = levels.iter().take(20).map(|&l| {
                q.iter().map(|&x| if x > cap - l { cap } else if x >= l { x } else { 0 }).collect()
            }).collect();
            tries.push(q.clone());
            for k in 1..=6 {
                tries.push(q.iter().map(|&x| i64::from(x * (k + 1) > cap)).collect());
                tries.push(q.iter().map(|&x| ((k + 1) * x - 1).max(0) / cap).collect());
            }
            for w in tries {
                if w.iter().all(|&x| x == 0) || seen.contains(&w) {
                    continue;
                }
                let top = subset(q, &w, cap);
                if w != *q || top < cap {
                    extra.push((ratio(&w, top), Row { weight: w.clone(), cap: top },
                                json!({"resource": r, "weights": w})));
                }
                seen.push(w);
            }
        }
        // Sets of jobs of which no two can run together, grown greedily from every job.
        let mut order: Vec<usize> = (0..n).filter(|&j| busy(j)).collect();
        order.sort_by_key(|&j| (-inst.dur[j], j));
        let mut cliques: Vec<Vec<usize>> = Vec::new();
        for &first in &order {
            let mut set = vec![first];
            for &j in &order {
                if set.iter().all(|&i| i != j && (clash(i, j) || after[i][j] || after[j][i])) {
                    set.push(j);
                }
            }
            set.sort_unstable();
            if set.len() > 2 && !cliques.contains(&set) {
                cliques.push(set);
            }
        }
        for set in cliques {
            let mut weight = vec![0; n];
            set.iter().for_each(|&j| weight[j] = 1);
            extra.push((ratio(&weight, 1), Row { weight, cap: 1 }, json!({"clique": set})));
        }
        extra.sort_by(|a, b| b.0.total_cmp(&a.0));
        extra.truncate(24);
        let mut listed = Vec::new();
        for (_, row, value) in extra {
            rows.push(row);
            listed.push(value);
        }
        let gain = vec![0; rows.len()];
        Self {
            inst, engine: Engine::new(inst), rows, listed, pairs, end: 0, nodes: 0, steps: 0, clock: *clock, gain,
        }
    }

    /// Fixpoint of the cheap rules. The result does not depend on the order of the rules.
    fn fix(&mut self, s: &mut State) -> bool {
        loop {
            if !self.engine.tighten(&s.arcs, &mut s.x, self.end) {
                return false;
            }
            let (x, dur) = (&mut s.x, &self.inst.dur);
            let mut moved = false;
            for &(i, j) in &self.pairs {
                let (ij, ji) = (x.est[i] + dur[i] <= x.lst[j], x.est[j] + dur[j] <= x.lst[i]);
                let (a, b) = match (ij, ji) {
                    (true, true) => continue,
                    (false, false) => return false,
                    (true, false) => (i, j),
                    (false, true) => (j, i),
                };
                if x.est[a] + dur[a] > x.est[b] {
                    x.est[b] = x.est[a] + dur[a];
                    moved = true;
                }
                if x.lst[b] - dur[a] < x.lst[a] {
                    x.lst[a] = x.lst[b] - dur[a];
                    moved = true;
                }
                if x.est[a] > x.lst[a] || x.est[b] > x.lst[b] {
                    return false;
                }
            }
            if !moved {
                return true;
            }
        }
    }

    /// Energy of all intervals of the given rows. `Err` is a contradiction.
    fn energy(&mut self, s: &mut State, rows: &[usize], steps: &mut Vec<Step>) -> Result<bool, ()> {
        let (n, end) = (self.inst.n, self.end);
        let dur = &self.inst.dur;
        let mut moved = false;
        let mut slope = vec![0i64; end as usize + 2];
        for &r in rows {
            let row = &self.rows[r];
            let jobs: Vec<usize> = (0..n).filter(|&j| row.weight[j] > 0 && dur[j] > 0).collect();
            let top = jobs.iter().map(|&j| row.weight[j]).max().unwrap_or(0);
            // Beyond this size the sums below could overflow.
            if top.max(row.cap).checked_mul(i64::from(end) + 1).and_then(|x| x.checked_mul(n as i64 + 1)).is_none() {
                continue;
            }
            let mut froms: Vec<i32> = jobs.iter().flat_map(|&j| [s.x.est[j], s.x.lst[j]]).collect();
            froms.sort_unstable();
            froms.dedup();
            for a in froms {
                if self.clock.over() {
                    return Ok(moved);
                }
                slope.fill(0);
                // Largest weight that can move and largest work it can add.
                let mut most = 0;
                for &j in &jobs {
                    let m = dur[j].min(s.x.est[j] + dur[j] - a);
                    let w = row.weight[j];
                    if m > 0 {
                        let from = s.x.lst[j].max(a);
                        slope[from as usize] += w;
                        slope[(from + m) as usize] -= w;
                    }
                    if s.x.est[j] < s.x.lst[j] {
                        most = most.max(w * i64::from(dur[j]));
                    }
                }
                let (mut rate, mut work) = (0, 0);
                for b in a + 1..=end {
                    rate += slope[b as usize - 1];
                    work += rate;
                    let room = row.cap * i64::from(b - a) - work;
                    if room < 0 {
                        steps.push(Step::Energy(r as u32, a, b));
                        self.gain[r] += 5;
                        self.steps += 1;
                        return Err(());
                    }
                    if room >= most {
                        continue;
                    }
                    let mut used = false;
                    for &j in &jobs {
                        let (x, d, w) = (&mut s.x, dur[j], row.weight[j]);
                        if x.est[j] == x.lst[j] {
                            continue;
                        }
                        let part = |t: i32| i64::from(((t + d).min(b) - t.max(a)).max(0));
                        let (early, late) = (part(x.est[j]), part(x.lst[j]));
                        // Work the job may do inside when all others do their least.
                        let limit = (room + w * early.min(late)) / w;
                        if early > limit && b - limit as i32 > x.est[j] {
                            x.est[j] = b - limit as i32;
                            used = true;
                        }
                        if late > limit && a + limit as i32 - d < x.lst[j] {
                            x.lst[j] = a + limit as i32 - d;
                            used = true;
                        }
                    }
                    if used {
                        steps.push(Step::Energy(r as u32, a, b));
                        self.gain[r] += 1;
                        self.steps += 1;
                        moved = true;
                        if s.x.empty() {
                            return Err(());
                        }
                        // The sums belong to the old windows. The next pass repeats the row.
                        break;
                    }
                }
            }
        }
        Ok(moved)
    }

    /// All rules until nothing changes. False on a contradiction.
    fn close(&mut self, s: &mut State, rows: &[usize], steps: &mut Vec<Step>) -> bool {
        loop {
            steps.push(Step::Fix);
            if !self.fix(s) {
                return false;
            }
            match self.energy(s, rows, steps) {
                Err(()) => return false,
                Ok(false) => return true,
                Ok(true) if self.clock.over() || self.steps > STEPS => return true,
                Ok(true) => {}
            }
        }
    }

    fn spent(&self) -> bool {
        self.clock.over() || self.nodes > NODES || self.steps > STEPS
    }

    fn solve(&mut self, mut s: State, depth: usize) -> End {
        let mut steps = Vec::new();
        self.nodes += 1;
        let all: Vec<usize> = (0..self.rows.len()).collect();
        if depth == 0 && !self.close(&mut s, &all, &mut steps) {
            return End::Refuted(steps);
        }
        // Below the root only the rows that helped so far.
        let mut few = all;
        few.sort_by_key(|&r| std::cmp::Reverse(self.gain[r]));
        few.truncate(6);
        if depth > 0 && !self.close(&mut s, &few, &mut steps) {
            return End::Refuted(steps);
        }
        if depth == 0 && !self.shave(&mut s, &few, &mut steps) {
            return End::Refuted(steps);
        }
        let dur = &self.inst.dur;
        loop {
            if s.x.fixed() && self.inst.feasible(&s.x.est) {
                return End::Schedule(s.x.est);
            }
            if self.spent() || depth > 60 {
                return End::Open;
            }
            let x = &s.x;
            let slack = |i: usize, j: usize| x.lst[j] - x.est[i] - dur[i];
            let pair = self.pairs.iter().copied().filter(|&(i, j)| slack(i, j) >= 0 && slack(j, i) >= 0)
                .filter(|&(i, j)| !s.arcs.contains(&(i as u32, j as u32)) && !s.arcs.contains(&(j as u32, i as u32)))
                .min_by_key(|&(i, j)| (slack(i, j) + slack(j, i), i, j));
            let mut child = s.clone();
            if let Some((i, j)) = pair {
                // The tighter order is refuted first.
                let (i, j) = if slack(i, j) <= slack(j, i) { (i, j) } else { (j, i) };
                child.arcs.push((i as u32, j as u32));
                match self.solve(child, depth + 1) {
                    End::Refuted(p) => steps.push(Step::Before(i, j, p)),
                    other => return other,
                }
                s.arcs.push((j as u32, i as u32));
            } else {
                let width = |j: usize| x.lst[j] - x.est[j];
                let Some(j) = (0..self.inst.n).filter(|&j| width(j) > 0).min_by_key(|&j| (width(j), -dur[j], j))
                else {
                    return End::Open;
                };
                let t = x.est[j] + width(j) / 2 + 1;
                child.x.lst[j] = t - 1;
                match self.solve(child, depth + 1) {
                    End::Refuted(p) => steps.push(Step::Below(j, t, p)),
                    other => return other,
                }
                s.x.est[j] = t;
            }
            if !self.close(&mut s, &few, &mut steps) {
                return End::Refuted(steps);
            }
        }
    }

    /// Tries the first and the last part of every window. False on a contradiction.
    fn shave(&mut self, s: &mut State, rows: &[usize], steps: &mut Vec<Step>) -> bool {
        for share in [4, 2, 4] {
            for j in 0..self.inst.n {
                for early in [true, false] {
                    let width = s.x.lst[j] - s.x.est[j];
                    if width == 0 || self.inst.dur[j] == 0 {
                        continue;
                    }
                    if self.spent() {
                        return true;
                    }
                    let cut = (width / share).min(width - 1);
                    let mut child = s.clone();
                    if early {
                        child.x.lst[j] = s.x.est[j] + cut;
                    } else {
                        child.x.est[j] = s.x.lst[j] - cut;
                    }
                    let mut proof = Vec::new();
                    let before = self.steps;
                    if self.close(&mut child, rows, &mut proof) {
                        self.steps = before;
                        continue;
                    }
                    self.nodes += 1;
                    if early {
                        s.x.est[j] += cut + 1;
                        steps.push(Step::Below(j, s.x.est[j], proof));
                    } else {
                        s.x.lst[j] -= cut + 1;
                        steps.push(Step::Above(j, s.x.lst[j], proof));
                    }
                    if !self.close(s, rows, steps) {
                        return false;
                    }
                }
            }
        }
        true
    }

    fn start(&mut self, end: i32) -> State {
        self.end = end;
        self.nodes = 0;
        self.steps = 0;
        State { x: Windows::new(self.inst, end), arcs: cp::arcs(self.inst) }
    }

    fn evidence(&self, steps: &[Step]) -> Value {
        json!({"horizon": self.end, "rows": self.listed, "proof": write(steps)})
    }
}

/// Largest length that propagation alone refutes, by bisection.
pub(crate) fn root(inst: &Instance, best: &mut Best, clock: &Clock, mut proof: Value) -> Value {
    let mut prover = Prover::new(inst, clock);
    let rows: Vec<usize> = (0..prover.rows.len()).collect();
    // `low` may still be possible, `high` is the length of a schedule.
    let (mut low, mut high) = (best.lower, best.makespan);
    let mut first = true;
    while low < high && !clock.over() {
        // The optimum is mostly close to one of the two ends.
        let end = if first { high - 1 } else { low + (high - low - 1) / 2 };
        first = false;
        let mut s = prover.start(end);
        let mut steps = Vec::new();
        if s.x.empty() || !prover.close(&mut s, &rows, &mut steps) {
            proof = prover.evidence(&steps);
            low = end + 1;
            best.lower = low;
        } else {
            high = end;
        }
    }
    proof
}

/// Raises the bound with shaving and case distinctions. May also find a better schedule.
pub(crate) fn tree(inst: &Instance, best: &mut Best, clock: &Clock, mut proof: Value, nodes: &mut usize) -> Value {
    let mut prover = Prover::new(inst, clock);
    while !best.optimal() && !clock.over() {
        let s = prover.start(best.lower);
        let end = prover.solve(s, 0);
        *nodes += prover.nodes;
        match end {
            End::Refuted(steps) => {
                proof = prover.evidence(&steps);
                best.lower += 1;
            }
            End::Schedule(start) => {
                best.offer(inst, &start, clock);
                break;
            }
            End::Open => break,
        }
    }
    proof
}

#[cfg(test)]
mod tests {
    use super::super::tests::{brute, random};
    use super::*;
    use crate::util::Rng;

    #[test]
    fn bounds_never_pass_the_optimum() {
        let mut rng = Rng::new(11);
        let mut closed = 0;
        for round in 0..40 {
            let inst = random(&mut rng, 8, 1 + round % 3);
            let optimum = brute(&inst);
            let mut best =
                Best { start: Vec::new(), makespan: i32::MAX, lower: inst.critical_path(), schedules: 0, trace: Vec::new() };
            let mut serial = Vec::new();
            let mut shop = super::super::sgs::Shop::new(&inst);
            shop.decode(&inst.topo, false, &mut serial);
            let clock = Clock::new(5.0);
            best.offer(&inst, &serial, &clock);
            root(&inst, &mut best, &clock, Value::Null);
            assert!(best.lower <= optimum, "round {round}");
            let mut nodes = 0;
            tree(&inst, &mut best, &clock, Value::Null, &mut nodes);
            assert!(best.lower <= optimum && best.makespan >= optimum, "round {round}");
            closed += usize::from(best.lower == optimum);
        }
        assert!(closed > 35, "{closed}");
    }

    #[test]
    fn subsets() {
        assert_eq!(subset(&[4, 4, 4], &[4, 4, 4], 10), 8);
        assert_eq!(subset(&[6, 3, 5], &[1, 1, 1], 8), 2);
    }
}
