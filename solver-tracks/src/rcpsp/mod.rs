//! Resource-constrained project scheduling: PSPLIB single mode, renewable resources, makespan.
//!
//! - `hga`: hybrid genetic algorithm of Valls, Ballestin and Quintanilla (2008), see `hga`.
//! - `lns`: large neighbourhood search on partial order schedules after Godard, Laborie and
//!   Nuijten (2005), see `lns`.
//! - `fbi`: sampling with iterative forward-backward improvement of Tormos and Lova (2001), see `hga`.
//! - Every method also runs the destructive lower bound of Klein and Scholl (1999), see `bound`.
mod bound;
mod cp;
mod hga;
mod lns;
mod sgs;

use crate::util::{Clock, Rng};
use crate::{Context, Outcome};
use serde_json::json;

pub const METHODS: &[&str] = &["hga", "lns", "fbi"];

/// Schedules are stored per time unit, so the horizon is limited.
const HORIZON: i64 = 2_000_000;

#[derive(Clone, Debug)]
pub(crate) struct Instance {
    pub n: usize,
    pub dur: Vec<i32>,
    pub cap: Vec<i64>,
    /// Demand of every job, one row per resource.
    pub req: Vec<Vec<i64>>,
    pub pred: Vec<Vec<usize>>,
    pub succ: Vec<Vec<usize>>,
    pub topo: Vec<usize>,
    /// Longest path before the start and from the start to the end of the project.
    pub head: Vec<i32>,
    pub tail: Vec<i32>,
    pub horizon: i32,
}

impl Instance {
    pub fn new(dur: Vec<i64>, cap: Vec<i64>, req: Vec<Vec<i64>>, mut succ: Vec<Vec<usize>>) -> Result<Self, String> {
        let n = dur.len();
        if n == 0 {
            return Err("No jobs".into());
        }
        if dur.iter().any(|&d| d < 0) || cap.iter().any(|&c| c < 0) || req.iter().flatten().any(|&q| q < 0) {
            return Err("Negative duration, demand or capacity".into());
        }
        let horizon = dur.iter().try_fold(0i64, |a, &d| a.checked_add(d)).filter(|&h| h <= HORIZON);
        let horizon = horizon.ok_or("The sum of the durations is too large for this solver")? as i32;
        for (row, &c) in req.iter().zip(&cap) {
            if row.iter().zip(&dur).any(|(&q, &d)| d > 0 && q > c) {
                return Err("Infeasible: a job needs more than the capacity of a resource".into());
            }
        }
        // A job without duration occupies nothing.
        let req: Vec<Vec<i64>> =
            req.iter().map(|row| row.iter().zip(&dur).map(|(&q, &d)| if d > 0 { q } else { 0 }).collect()).collect();
        for s in &mut succ {
            s.sort_unstable();
            s.dedup();
        }
        let mut pred = vec![Vec::new(); n];
        for (i, s) in succ.iter().enumerate() {
            for &j in s {
                if j >= n {
                    return Err("Successor out of range".into());
                }
                pred[j].push(i);
            }
        }
        let mut open: Vec<usize> = pred.iter().map(Vec::len).collect();
        let mut topo: Vec<usize> = (0..n).filter(|&j| open[j] == 0).collect();
        let mut at = 0;
        while at < topo.len() {
            for &j in &succ[topo[at]] {
                open[j] -= 1;
                if open[j] == 0 {
                    topo.push(j);
                }
            }
            at += 1;
        }
        if topo.len() < n {
            return Err("The precedence relations contain a cycle".into());
        }
        let dur: Vec<i32> = dur.iter().map(|&d| d as i32).collect();
        let (mut head, mut tail) = (vec![0; n], dur.clone());
        for &j in &topo {
            for &k in &succ[j] {
                head[k] = head[k].max(head[j] + dur[j]);
            }
        }
        for &j in topo.iter().rev() {
            for &k in &succ[j] {
                tail[j] = tail[j].max(dur[j] + tail[k]);
            }
        }
        Ok(Self { n, dur, cap, req, pred, succ, topo, head, tail, horizon })
    }

    pub fn critical_path(&self) -> i32 {
        (0..self.n).map(|j| self.head[j] + self.tail[j]).max().unwrap_or(0)
    }

    /// The same project with time running backwards.
    pub fn mirror(&self) -> Self {
        let n = self.n;
        Self {
            pred: self.succ.clone(),
            succ: self.pred.clone(),
            topo: self.topo.iter().rev().copied().collect(),
            head: (0..n).map(|j| self.tail[j] - self.dur[j]).collect(),
            tail: (0..n).map(|j| self.head[j] + self.dur[j]).collect(),
            ..self.clone()
        }
    }

    pub fn makespan(&self, start: &[i32]) -> i32 {
        start.iter().zip(&self.dur).map(|(&s, &d)| s + d).max().unwrap_or(0)
    }

    /// Full test of a schedule. Everything reported goes through it.
    pub fn feasible(&self, start: &[i32]) -> bool {
        if start.len() != self.n || start.iter().any(|&s| s < 0) {
            return false;
        }
        if (0..self.n).any(|i| self.succ[i].iter().any(|&j| start[j] < start[i] + self.dur[i])) {
            return false;
        }
        let end = self.makespan(start) as usize;
        self.req.iter().zip(&self.cap).all(|(row, &cap)| {
            let mut change = vec![0i64; end + 1];
            for j in 0..self.n {
                change[start[j] as usize] += row[j];
                change[(start[j] + self.dur[j]) as usize] -= row[j];
            }
            let mut used = 0;
            change.iter().all(|&c| {
                used += c;
                used <= cap
            })
        })
    }
}

fn numbers(line: &str) -> Option<Vec<i64>> {
    line.split_whitespace().map(|w| w.parse().ok()).collect()
}

fn parse(data: &[u8]) -> Result<Instance, String> {
    let text = std::str::from_utf8(data).map_err(|_| "Input is not text")?;
    let lines: Vec<&str> = text.lines().map(str::trim).collect();
    let field = |key: &str| {
        let line = lines.iter().find(|l| l.starts_with(key))?;
        line.split_once(':')?.1.split_whitespace().next()?.parse::<usize>().ok()
    };
    let n = field("jobs").ok_or("Missing number of jobs")?;
    let k = field("- renewable").ok_or("Missing number of renewable resources")?;
    if n == 0 || n > lines.len() {
        return Err("Wrong number of jobs".into());
    }
    if k > 64 || field("- nonrenewable").unwrap_or(0) + field("- doubly constrained").unwrap_or(0) > 0 {
        return Err("Only renewable resources are supported".into());
    }
    let section = |key: &str| lines.iter().position(|l| l.starts_with(key)).ok_or(format!("Missing section {key}"));
    let rows = |key: &str| -> Result<Vec<Vec<i64>>, String> {
        let from = section(key)? + 1;
        // Headings and rulers come before the first line of numbers.
        let rows = lines[from..].iter().skip_while(|l| numbers(l).map_or(true, |v| v.is_empty()));
        Ok(rows.map_while(|l| numbers(l).filter(|v| !v.is_empty())).collect())
    };
    let (links, demands) = (rows("PRECEDENCE RELATIONS")?, rows("REQUESTS/DURATIONS")?);
    if links.len() != n || demands.len() != n {
        return Err("Expected one precedence line and one duration line per job".into());
    }
    let mut succ = vec![Vec::new(); n];
    for (j, row) in links.iter().enumerate() {
        if row.len() < 3 || row[0] != j as i64 + 1 || row[1] != 1 || row.len() as i64 - 3 != row[2] {
            return Err(format!("Unexpected precedence line of job {}", j + 1));
        }
        for &s in &row[3..] {
            if s < 1 || s > n as i64 {
                return Err(format!("Unknown successor of job {}", j + 1));
            }
            succ[j].push(s as usize - 1);
        }
    }
    let (mut dur, mut req) = (vec![0; n], vec![vec![0; n]; k]);
    for (j, row) in demands.iter().enumerate() {
        if row.len() != k + 3 || row[0] != j as i64 + 1 || row[1] != 1 {
            return Err(format!("Unexpected duration line of job {}", j + 1));
        }
        dur[j] = row[2];
        for r in 0..k {
            req[r][j] = row[3 + r];
        }
    }
    let cap = match k {
        0 => Vec::new(),
        _ => rows("RESOURCEAVAILABILITIES")?.into_iter().next().ok_or("Missing capacities")?,
    };
    if cap.len() != k {
        return Err("Wrong number of capacities".into());
    }
    Instance::new(dur, cap, req, succ)
}

/// The best schedule so far, the proven bound and the trace.
pub(crate) struct Best {
    pub start: Vec<i32>,
    pub makespan: i32,
    pub lower: i32,
    pub schedules: u64,
    trace: Vec<(f64, f64)>,
}

impl Best {
    pub fn offer(&mut self, inst: &Instance, start: &[i32], clock: &Clock) -> bool {
        let makespan = inst.makespan(start);
        if makespan >= self.makespan || !inst.feasible(start) {
            return false;
        }
        self.start = start.to_vec();
        self.makespan = makespan;
        self.trace.push((clock.elapsed(), makespan.into()));
        true
    }
    pub fn optimal(&self) -> bool {
        self.makespan <= self.lower
    }
}

pub fn run(data: &[u8], context: &Context) -> Result<Outcome, String> {
    let inst = parse(data)?;
    let method = context.method.as_deref().unwrap_or(METHODS[0]);
    if !METHODS.contains(&method) {
        return Err(format!("Unknown method {method}"));
    }
    // Leave room for writing the result.
    let clock = context.clock.slice(1.0 - (0.02 / context.clock.left().max(1e-9)).min(0.2));
    let mut rng = Rng::new(context.seed);
    let mut serial = Vec::with_capacity(inst.n);
    let mut t = 0;
    for &j in &inst.topo {
        serial.push((j, t));
        t += inst.dur[j];
    }
    let mut start = vec![0; inst.n];
    serial.into_iter().for_each(|(j, s)| start[j] = s);
    let mut best =
        Best { makespan: i32::MAX, start: Vec::new(), lower: inst.critical_path(), schedules: 0, trace: Vec::new() };
    if !best.offer(&inst, &start, &clock) {
        return Err("Internal error: the serial schedule is infeasible".into());
    }
    let mut proof = bound::critical_path(&inst);
    let mut shop = sgs::Shop::new(&inst);
    hga::sample(&mut shop, &mut rng, &mut best, &clock.slice(0.05), 200);
    if !best.optimal() {
        proof = bound::root(&inst, &mut best, &clock.slice(0.15), proof);
    }
    let root = best.lower;
    let mut search = |best: &mut Best, clock: &Clock| match method {
        "fbi" => hga::sample(&mut shop, &mut rng, best, clock, u64::MAX),
        "lns" => lns::run(&mut shop, &mut rng, best, clock),
        _ => hga::run(&mut shop, &mut rng, best, clock),
    };
    let mut nodes = 0;
    if !best.optimal() {
        search(&mut best, &clock.slice(0.3));
    }
    if !best.optimal() {
        proof = bound::tree(&inst, &mut best, &clock.slice(0.12), proof, &mut nodes);
    }
    if !best.optimal() {
        search(&mut best, &clock);
    }
    Ok(Outcome {
        method: method.into(),
        objective: Some(best.makespan.into()),
        bound: Some(best.lower.into()),
        solution: json!(best.start),
        evidence: proof,
        stats: json!({"critical_path": inst.critical_path(), "root_bound": root, "proof_nodes": nodes,
                      "schedules": best.schedules}),
        trace: best.trace,
    })
}

#[cfg(test)]
pub(crate) mod tests {
    use super::*;

    /// Random small project with a source and a sink.
    pub fn random(rng: &mut Rng, n: usize, k: usize) -> Instance {
        let mut succ = vec![Vec::new(); n];
        for i in 1..n - 1 {
            for j in i + 1..n - 1 {
                if rng.below(5) == 0 {
                    succ[i].push(j);
                }
            }
            succ[0].push(i);
            succ[i].push(n - 1);
        }
        succ[0].push(n - 1);
        let dur = (0..n).map(|j| if j == 0 || j == n - 1 { 0 } else { 1 + rng.below(5) as i64 }).collect();
        let cap: Vec<i64> = (0..k).map(|_| 4 + rng.below(4) as i64).collect();
        let req = cap.iter().map(|&c| (0..n).map(|_| rng.below(c as usize + 1) as i64).collect()).collect();
        Instance::new(dur, cap, req, succ).unwrap()
    }

    /// Optimal makespan: the serial scheme over all precedence feasible lists reaches it.
    pub fn brute(inst: &Instance) -> i32 {
        fn go(inst: &Instance, done: &mut Vec<usize>, start: &mut Vec<i32>, best: &mut i32) {
            if done.len() == inst.n {
                *best = (*best).min(inst.makespan(start));
                return;
            }
            for j in 0..inst.n {
                if done.contains(&j) || !inst.pred[j].iter().all(|i| done.contains(i)) {
                    continue;
                }
                let mut t = inst.pred[j].iter().map(|&i| start[i] + inst.dur[i]).max().unwrap_or(0);
                while (t..t + inst.dur[j]).any(|u| {
                    (0..inst.cap.len()).any(|r| {
                        let live = done.iter().filter(|&&i| start[i] <= u && u < start[i] + inst.dur[i]);
                        live.map(|&i| inst.req[r][i]).sum::<i64>() + inst.req[r][j] > inst.cap[r]
                    })
                }) {
                    t += 1;
                }
                if t + inst.tail[j] >= *best {
                    continue;
                }
                start[j] = t;
                done.push(j);
                go(inst, done, start, best);
                done.pop();
                start[j] = 0;
            }
        }
        let mut best = inst.horizon + 1;
        go(inst, &mut Vec::new(), &mut vec![0; inst.n], &mut best);
        best
    }

    #[test]
    fn methods_reach_the_optimum_of_small_projects() {
        let mut rng = Rng::new(5);
        for round in 0..12 {
            let inst = random(&mut rng, 8, 1 + round % 3);
            let optimum = brute(&inst);
            let mut shop = sgs::Shop::new(&inst);
            for method in 0..3 {
                let clock = Clock::new(0.15);
                let mut best = Best {
                    makespan: i32::MAX,
                    start: Vec::new(),
                    lower: optimum,
                    schedules: 0,
                    trace: Vec::new(),
                };
                hga::sample(&mut shop, &mut rng, &mut best, &clock, 2);
                match method {
                    0 => hga::run(&mut shop, &mut rng, &mut best, &clock),
                    1 => lns::run(&mut shop, &mut rng, &mut best, &clock),
                    _ => hga::sample(&mut shop, &mut rng, &mut best, &clock, u64::MAX),
                }
                assert_eq!(best.makespan, optimum, "method {method} round {round}");
            }
        }
    }

    #[test]
    fn odd_inputs_are_errors() {
        assert!(parse(b"").is_err());
        assert!(parse(b"\xff").is_err());
        assert!(parse(b"jobs : 99999999999999999999").is_err());
        assert!(Instance::new(vec![1, 1], vec![1], vec![vec![2, 0]], vec![vec![], vec![]]).is_err());
        assert!(Instance::new(vec![1, 1], vec![1], vec![vec![1, 0]], vec![vec![1], vec![0]]).is_err());
        assert!(Instance::new(vec![i64::MAX, 1], vec![], vec![], vec![vec![], vec![]]).is_err());
    }
}
