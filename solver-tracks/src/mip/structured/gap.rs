//! Generalised assignment: every job takes one of its options, an option uses capacity of one agent.
//!
//! - Relaxation by a dual simplex. Its row prices are the certified bound, which
//!   equals the best Lagrangian bound with relaxed capacities.
//! - Yagiura, Ibaraki, Glover, "An ejection chain approach for the generalized
//!   assignment problem", INFORMS J. Computing 16 (2004), and "A path relinking
//!   approach with ejection chains", EJOR 169 (2006): local search over shifts,
//!   swaps and chains of two shifts under capacity penalties that adapt, starts
//!   from points on paths between elite solutions.
//! - Tree search over the options left by reduced cost fixing.
//! - Proof of optimality by branch and cut with lifted covers (`knapsack`), written as a priced tree.
//!
//! Simplifications: chains have two shifts instead of a guided longer sequence,
//! and penalties change by one common factor per agent.
use super::{
    all_binary, binary_values, certify, decimal_scale,
    lp::{Lp, Status},
    report, tree, Report, Trace,
};
use crate::{
    mps::Model,
    util::{Clock, Rng},
    Context, Outcome,
};
use serde_json::json;

mod knapsack;

/// Share of the time before the first attempt at a proof.
const HEAD: f64 = 0.1;
/// Share of the time for rows of the root, most rows, and the largest capacity for their dynamic program.
const CUTTING: f64 = 0.25;
const MOST_ROWS: usize = 700;
const WIDEST: f64 = 20_000.0;

#[derive(Clone, Copy)]
struct Choice {
    column: usize,
    agent: usize,
    cost: f64,
    weight: f64,
}

struct Jobs {
    /// Row and options per job. An agent beyond the capacity rows has no limit.
    rows: Vec<usize>,
    options: Vec<Vec<Choice>>,
    agent_rows: Vec<usize>,
    /// Integral, like the weights, and infinite for the agent of options without a capacity row.
    capacity: Vec<f64>,
    whole: bool,
}

fn build(model: &Model) -> Result<Jobs, String> {
    all_binary(model)?;
    let n = model.cost.len();
    let mut job = vec![usize::MAX; n];
    let mut agent = vec![(usize::MAX, 0.0); n];
    let mut jobs = Jobs { rows: vec![], options: vec![], agent_rows: vec![], capacity: vec![], whole: true };
    for (i, row) in model.rows.iter().enumerate() {
        let (low, high) = (model.row_lower[i], model.row_upper[i]);
        if low == 1.0 && high == 1.0 && row.iter().all(|e| e.1 == 1.0) {
            for &(j, _) in row {
                if job[j] != usize::MAX {
                    return Err(format!("column {j} serves two jobs"));
                }
                job[j] = jobs.rows.len();
            }
            jobs.rows.push(i);
        } else if low == f64::NEG_INFINITY && (0.0..f64::INFINITY).contains(&high) && row.iter().all(|e| e.1 > 0.0) {
            let scale = decimal_scale(row.iter().map(|e| e.1).chain([high]))
                .ok_or_else(|| format!("row {i} has weights that are not short decimals"))?;
            for &(j, a) in row {
                if agent[j].0 != usize::MAX {
                    return Err(format!("column {j} uses two agents"));
                }
                agent[j] = (jobs.agent_rows.len(), (a * scale).round());
            }
            jobs.agent_rows.push(i);
            jobs.capacity.push((high * scale).round());
        } else {
            return Err(format!("row {i} is neither a choice of one option nor a capacity"));
        }
    }
    if jobs.rows.is_empty() || jobs.agent_rows.is_empty() {
        return Err("there are no jobs or no agents".into());
    }
    if jobs.rows.len() + jobs.agent_rows.len() > 3000 || jobs.rows.len() * jobs.agent_rows.len() > 5_000_000 {
        return Err("there are too many jobs or agents".into());
    }
    let free = jobs.capacity.len();
    jobs.capacity.push(f64::INFINITY);
    jobs.options = vec![Vec::new(); jobs.rows.len()];
    for j in 0..n {
        if job[j] == usize::MAX {
            return Err(format!("column {j} belongs to no job"));
        }
        let (a, weight) = if agent[j].0 == usize::MAX { (free, 0.0) } else { agent[j] };
        jobs.whole &= model.cost[j].fract() == 0.0;
        if weight <= jobs.capacity[a] {
            jobs.options[job[j]].push(Choice { column: j, agent: a, cost: model.cost[j], weight });
        }
    }
    Ok(jobs)
}

pub fn fits(model: &Model) -> Result<(), String> {
    build(model).map(|_| ())
}

impl Jobs {
    fn n(&self) -> usize {
        self.options.len()
    }
    fn step(&self) -> f64 {
        if self.whole { 1.0 } else { 1e-6 }
    }

    /// Facets of the agents' knapsacks that the point violates, one per agent.
    fn facets(&self, x: &[f64], clock: &Clock) -> Vec<certify::Cut> {
        let mut inside: Vec<Vec<knapsack::Item>> = vec![Vec::new(); self.agent_rows.len()];
        for c in self.options.iter().flatten().filter(|c| c.agent < self.agent_rows.len()) {
            inside[c.agent].push(knapsack::Item { column: c.column, weight: c.weight as i64, x: x[c.column] });
        }
        let agents = inside.iter().enumerate().filter(|e| self.capacity[e.0] <= WIDEST);
        agents.filter_map(|(a, items)| knapsack::separate(items, self.capacity[a] as i64, self.agent_rows[a], clock)).collect()
    }

    /// Relaxation over the given options per job, with the capacities that are left.
    fn relaxation(&self, jobs: &[(usize, Vec<usize>)], capacity: &[f64]) -> Lp {
        let (k, m) = (jobs.len(), self.agent_rows.len());
        let (mut columns, mut cost) = (Vec::new(), Vec::new());
        for (r, (j, options)) in jobs.iter().enumerate() {
            for &o in options {
                let c = self.options[*j][o];
                let mut column = vec![(r, 1.0)];
                if c.weight > 0.0 {
                    column.push((k + c.agent, c.weight / self.capacity[c.agent].max(1.0)));
                }
                columns.push(column);
                cost.push(c.cost);
            }
        }
        let mut rhs = vec![1.0; k];
        rhs.extend((0..m).map(|a| capacity[a] / self.capacity[a].max(1.0)));
        let equal: Vec<bool> = (0..k + m).map(|r| r < k).collect();
        let n = columns.len();
        Lp::new(columns, cost, vec![1.0; n], rhs, &equal)
    }
}

/// An assignment with its loads. Capacity may be exceeded.
#[derive(Clone)]
struct Plan {
    pick: Vec<usize>,
    load: Vec<f64>,
    cost: f64,
}

impl Plan {
    fn new(jobs: &Jobs, pick: Vec<usize>) -> Self {
        let mut p = Plan { load: vec![0.0; jobs.capacity.len()], cost: 0.0, pick };
        for (j, &o) in p.pick.iter().enumerate() {
            let c = jobs.options[j][o];
            p.load[c.agent] += c.weight;
            p.cost += c.cost;
        }
        p
    }
    fn set(&mut self, jobs: &Jobs, j: usize, o: usize) {
        let (a, b) = (jobs.options[j][self.pick[j]], jobs.options[j][o]);
        self.load[a.agent] -= a.weight;
        self.load[b.agent] += b.weight;
        self.cost += b.cost - a.cost;
        self.pick[j] = o;
    }
    fn columns(&self, jobs: &Jobs, n: usize) -> Vec<bool> {
        let mut x = vec![false; n];
        for (j, &o) in self.pick.iter().enumerate() {
            x[jobs.options[j][o].column] = true;
        }
        x
    }
    fn fits(&self, jobs: &Jobs) -> bool {
        self.load.iter().zip(&jobs.capacity).all(|(l, c)| l <= c)
    }
}

struct Search<'a> {
    jobs: &'a Jobs,
    context: &'a Context,
    clock: Clock,
    rng: Rng,
    best: Option<Plan>,
    penalty: Vec<f64>,
    /// Option of a job per agent, the cheapest if there are several.
    at: Vec<Vec<usize>>,
    /// Cost and weight of those options, infinite where a job has none.
    dense: Vec<(f64, f64)>,
    trace: Trace,
    offset: f64,
    nodes: usize,
}

impl Search<'_> {
    fn value(&self) -> f64 {
        self.best.as_ref().map_or(f64::INFINITY, |b| b.cost)
    }

    fn offer(&mut self, p: &Plan) -> bool {
        if p.cost < self.value() - 1e-9 && p.fits(self.jobs) {
            self.best = Some(p.clone());
            self.trace.add(self.context, p.cost + self.offset);
            return true;
        }
        false
    }

    fn over(&self, a: usize, load: f64) -> f64 {
        self.penalty[a] * (load - self.jobs.capacity[a]).max(0.0)
    }

    fn fine(&self, p: &Plan) -> f64 {
        p.cost + p.load.iter().enumerate().map(|(a, &l)| self.over(a, l)).sum::<f64>()
    }

    /// Descends over shifts, swaps and double shifts under the current penalties.
    fn descend(&mut self, p: &mut Plan) {
        let n = self.jobs.n();
        let mut order: Vec<usize> = (0..n).collect();
        self.rng.shuffle(&mut order);
        while !self.clock.over() && (self.shift(p, &order) || self.swap(p, &order) || self.chain(p, &order)) {}
    }

    fn shift(&mut self, p: &mut Plan, order: &[usize]) -> bool {
        let jobs = self.jobs;
        let mut moved = false;
        for &j in order {
            let from = jobs.options[j][p.pick[j]];
            let leave = self.over(from.agent, p.load[from.agent] - from.weight) - self.over(from.agent, p.load[from.agent]);
            let mut best = (-1e-7, usize::MAX);
            for (o, c) in jobs.options[j].iter().enumerate() {
                if c.agent != from.agent {
                    let d = c.cost - from.cost + leave + self.over(c.agent, p.load[c.agent] + c.weight) - self.over(c.agent, p.load[c.agent]);
                    if d < best.0 {
                        best = (d, o);
                    }
                }
            }
            if best.1 != usize::MAX {
                p.set(jobs, j, best.1);
                self.offer(p);
                moved = true;
            }
        }
        moved
    }

    fn swap(&mut self, p: &mut Plan, order: &[usize]) -> bool {
        let jobs = self.jobs;
        let agents = jobs.capacity.len();
        let mut now: Vec<Choice> = order.iter().map(|&j| jobs.options[j][p.pick[j]]).collect();
        let mut fine: Vec<f64> = (0..agents).map(|a| self.over(a, p.load[a])).collect();
        let mut moved = false;
        for r in 0..order.len() {
            let j = order[r];
            let mut t = r + 1;
            while t < order.len() {
                let (k, a, b) = (order[t], now[r], now[t]);
                t += 1;
                if a.agent == b.agent {
                    continue;
                }
                let (x, y) = (self.dense[j * agents + b.agent], self.dense[k * agents + a.agent]);
                let d = x.0 + y.0 - a.cost - b.cost - fine[a.agent] - fine[b.agent];
                if d >= -1e-7 {
                    continue;
                }
                let d = d + self.over(a.agent, p.load[a.agent] - a.weight + y.1) + self.over(b.agent, p.load[b.agent] - b.weight + x.1);
                if d < -1e-7 {
                    p.set(jobs, j, self.at[j][b.agent]);
                    p.set(jobs, k, self.at[k][a.agent]);
                    (now[r], now[t - 1]) = (jobs.options[j][p.pick[j]], jobs.options[k][p.pick[k]]);
                    fine[a.agent] = self.over(a.agent, p.load[a.agent]);
                    fine[b.agent] = self.over(b.agent, p.load[b.agent]);
                    self.offer(p);
                    moved = true;
                }
            }
        }
        moved
    }

    /// Improving chains: a job moves to an agent that sends another job to its best third agent.
    fn chain(&mut self, p: &mut Plan, order: &[usize]) -> bool {
        let jobs = self.jobs;
        let agents = jobs.capacity.len();
        // The two best new places of a job, without its own agent.
        let places = |s: &Self, p: &Plan, k: usize| {
            let own = jobs.options[k][p.pick[k]].agent;
            let mut two = [(f64::INFINITY, usize::MAX); 2];
            for (q, d) in jobs.options[k].iter().enumerate() {
                if d.agent != own {
                    let v = d.cost + s.over(d.agent, p.load[d.agent] + d.weight) - s.over(d.agent, p.load[d.agent]);
                    if v < two[0].0 {
                        two = [(v, q), two[0]];
                    } else if v < two[1].0 {
                        two[1] = (v, q);
                    }
                }
            }
            two
        };
        let mut inside: Vec<Vec<usize>> = vec![Vec::new(); agents];
        for &j in order {
            inside[jobs.options[j][p.pick[j]].agent].push(j);
        }
        let mut best: Vec<[(f64, usize); 2]> = (0..jobs.n()).map(|k| places(self, p, k)).collect();
        let mut moved = false;
        for &j in order {
            let a = jobs.options[j][p.pick[j]];
            let leave = self.over(a.agent, p.load[a.agent] - a.weight) - self.over(a.agent, p.load[a.agent]);
            let mut top = (-1e-7, 0, 0, 0);
            for (o, b) in jobs.options[j].iter().enumerate() {
                if b.agent == a.agent {
                    continue;
                }
                let first = b.cost - a.cost + leave - self.over(b.agent, p.load[b.agent]);
                let load = p.load[b.agent] + b.weight;
                for &k in &inside[b.agent] {
                    let c = jobs.options[k][p.pick[k]];
                    let mut place = best[k][0];
                    if place.1 != usize::MAX && jobs.options[k][place.1].agent == a.agent {
                        place = best[k][1];
                    }
                    let total = first + self.over(b.agent, load - c.weight) - c.cost + place.0;
                    if total < top.0 {
                        top = (total, o, k, place.1);
                    }
                }
            }
            if top.0 < -1e-7 {
                let (_, o, k, q) = top;
                let (from, mid, to) = (a.agent, jobs.options[j][o].agent, jobs.options[k][q].agent);
                p.set(jobs, j, o);
                p.set(jobs, k, q);
                self.offer(p);
                moved = true;
                inside[from].retain(|&i| i != j);
                inside[mid].retain(|&i| i != k);
                inside[mid].push(j);
                inside[to].push(k);
                // Loads of three agents changed, so all places are computed again.
                best = (0..jobs.n()).map(|k| places(self, p, k)).collect();
            }
        }
        moved
    }

    /// Raises the penalties of overloaded agents and lowers the others.
    fn adapt(&mut self, p: &Plan) {
        let feasible = p.fits(self.jobs);
        for a in 0..self.jobs.agent_rows.len() {
            if p.load[a] > self.jobs.capacity[a] {
                self.penalty[a] *= 1.1;
            } else if feasible {
                self.penalty[a] = (self.penalty[a] * 0.95).max(1e-6);
            }
        }
    }

    /// Walks from `p` towards `guide` by the cheapest change and stops at a random share of the way.
    fn relink(&mut self, p: &Plan, guide: &Plan) -> Plan {
        let jobs = self.jobs;
        let mut p = p.clone();
        let mut open: Vec<usize> = (0..jobs.n()).filter(|&j| p.pick[j] != guide.pick[j]).collect();
        let steps = 1 + self.rng.below(open.len().max(1));
        for _ in 0..steps.min(open.len()) {
            let mut best = (f64::INFINITY, 0);
            for (r, &j) in open.iter().enumerate() {
                let (a, b) = (jobs.options[j][p.pick[j]], jobs.options[j][guide.pick[j]]);
                let mut d = b.cost - a.cost;
                if a.agent != b.agent {
                    d += self.over(a.agent, p.load[a.agent] - a.weight) - self.over(a.agent, p.load[a.agent])
                        + self.over(b.agent, p.load[b.agent] + b.weight) - self.over(b.agent, p.load[b.agent]);
                }
                if d < best.0 {
                    best = (d, r);
                }
            }
            let j = open.swap_remove(best.1);
            p.set(jobs, j, guide.pick[j]);
        }
        p
    }

    /// Tree search for assignments below the incumbent over the options whose reduced cost allows
    /// that. `any` is some assignment. Returns whether the search was complete.
    fn exact(&mut self, any: &Plan, reduced: &[Vec<f64>], bound: f64, limit: usize) -> bool {
        let jobs = self.jobs;
        let gap = self.value() - bound - jobs.step() + 1e-6;
        let mut free: Vec<(usize, Vec<usize>)> = Vec::new();
        let mut capacity = jobs.capacity.clone();
        let mut paid = 0.0;
        let mut base = any.clone();
        for (j, options) in jobs.options.iter().enumerate() {
            let keep: Vec<usize> = (0..options.len()).filter(|&o| reduced[j][o] <= gap).collect();
            match keep[..] {
                [] => return true,
                [o] => {
                    base.set(jobs, j, o);
                    capacity[options[o].agent] -= options[o].weight;
                    paid += options[o].cost;
                }
                _ => free.push((j, keep)),
            }
        }
        if capacity.iter().any(|&c| c < 0.0) {
            return true;
        }
        let clock = self.clock;
        let mut nodes = 0;
        let cutoff = |value: f64| value - paid - jobs.step() + 1e-6;
        let root = jobs.relaxation(&free, &capacity);
        let closed = tree::search(root, cutoff(self.value()), limit, &clock, &mut nodes, |x| {
            let mut q = base.clone();
            let mut k = 0;
            for (j, options) in &free {
                let o = (0..options.len()).max_by(|&a, &b| x[k + a].total_cmp(&x[k + b])).unwrap_or(0);
                k += options.len();
                q.set(jobs, *j, options[o]);
            }
            self.offer(&q);
            cutoff(self.value())
        });
        self.nodes += nodes;
        closed
    }
}

pub fn run(model: &Model, context: &Context) -> Result<Outcome, String> {
    let jobs = build(model)?;
    let n = jobs.n();
    if let Some(j) = jobs.options.iter().position(Vec::is_empty) {
        return Err(format!("no option of row {} fits its agent, so there is no assignment", jobs.rows[j]));
    }
    let clock = context.clock.slice(1.0 - 0.02 / context.clock.left().max(0.04));
    let agents = jobs.capacity.len();
    let mut at = vec![vec![usize::MAX; agents]; n];
    for (j, options) in jobs.options.iter().enumerate() {
        for (o, c) in options.iter().enumerate() {
            let slot = &mut at[j][c.agent];
            if *slot == usize::MAX || c.cost < options[*slot].cost {
                *slot = o;
            }
        }
    }
    let everything: Vec<(usize, Vec<usize>)> = (0..n).map(|j| (j, (0..jobs.options[j].len()).collect())).collect();
    let mut lp = jobs.relaxation(&everything, &jobs.capacity);
    let status = lp.solve(f64::INFINITY, 100_000, &clock);
    let relaxed_at = context.clock.elapsed();
    let y = lp.prices();
    let mut prices = vec![0.0; model.rows.len()];
    // Agent prices define the bound. The best job prices follow from them.
    let mut fee = vec![0.0; agents];
    for a in 0..agents - 1 {
        fee[a] = (-y[n + a] / jobs.capacity[a].max(1.0)).max(0.0);
        let row = jobs.agent_rows[a];
        let scale = if model.row_upper[row] > 0.0 { jobs.capacity[a] / model.row_upper[row] } else { 1.0 };
        prices[row] = -fee[a] * scale;
    }
    let mut reduced: Vec<Vec<f64>> = Vec::with_capacity(n);
    let mut bound = -(0..agents - 1).map(|a| fee[a] * jobs.capacity[a]).sum::<f64>();
    for (j, options) in jobs.options.iter().enumerate() {
        let full: Vec<f64> = options.iter().map(|c| c.cost + fee[c.agent] * c.weight).collect();
        let low = full.iter().copied().fold(f64::INFINITY, f64::min);
        prices[jobs.rows[j]] = low;
        bound += low;
        reduced.push(full.iter().map(|v| v - low).collect());
    }
    let mean = jobs.options.iter().flatten().map(|c| c.cost.abs() / c.weight.max(1.0)).sum::<f64>() / model.cost.len() as f64;
    let dense = (0..n * agents)
        .map(|k| jobs.options[k / agents].get(at[k / agents][k % agents]).map_or((f64::INFINITY, 0.0), |c| (c.cost, c.weight)))
        .collect();
    let mut s = Search {
        jobs: &jobs,
        context,
        clock,
        rng: Rng::new(context.seed),
        best: None,
        penalty: fee.iter().map(|f| f + 0.2 * mean.max(1e-3)).collect(),
        at,
        dense,
        trace: Trace::default(),
        offset: model.offset,
        nodes: 0,
    };
    let start: Vec<usize> = if status == Status::Optimal {
        let x = lp.x();
        let mut k = 0;
        jobs.options
            .iter()
            .map(|options| {
                let o = (0..options.len()).max_by(|&a, &b| x[k + a].total_cmp(&x[k + b])).unwrap_or(0);
                k += options.len();
                o
            })
            .collect()
    } else {
        reduced.iter().map(|r| (0..r.len()).min_by(|&a, &b| r[a].total_cmp(&r[b])).unwrap_or(0)).collect()
    };
    // Most small problems are solved in the first part, and then the proof gets all the time it needs.
    s.clock = clock.slice(HEAD);
    let (_, mut rounds) = improve(&mut s, Plan::new(&jobs, start.clone()), &reduced, bound);
    s.clock = clock;
    let mut stats = json!({"jobs": n, "agents": agents - 1, "relaxation_seconds": relaxed_at});
    let mut found = s.best.as_ref().map(|b| (b.columns(&jobs, model.cost.len()), b.cost + model.offset));
    let known = found.as_ref().map(|f| f.1);
    let proof = certify::prove(model, &mut found, &prices, &clock, &mut stats, |c, known| {
        let part = clock.slice(CUTTING);
        c.cut(MOST_ROWS, known, &part, |x| jobs.facets(x, &part));
    }, |x| certify::plain(model, x));
    if found.as_ref().map(|f| f.1) != known {
        let x = &found.as_ref().unwrap().0;
        let pick = jobs.options.iter().map(|o| o.iter().position(|c| x[c.column]).unwrap_or(0)).collect();
        s.offer(&Plan::new(&jobs, pick));
    }
    if !proof.best && !clock.over() {
        let start = s.best.clone().unwrap_or_else(|| Plan::new(&jobs, start));
        rounds += improve(&mut s, start, &reduced, bound).1;
    }
    stats["rounds"] = json!(rounds);
    stats["tree_nodes"] = json!(s.nodes);
    let solution = s.best.as_ref().map(|b| (binary_values(&b.columns(&jobs, model.cost.len())), b.cost + model.offset));
    Ok(report(model, Report { method: "gap", solution, prices, tree: proof.tree, trace: s.trace, stats }))
}

fn improve(s: &mut Search, start: Plan, reduced: &[Vec<f64>], bound: f64) -> (bool, usize) {
    const ELITE: usize = 20;
    let total = s.clock;
    let jobs = s.jobs;
    let n = jobs.n();
    let step = jobs.step();
    let mut elite: Vec<Plan> = Vec::new();
    let mut p = start;
    // A node costs about as much as a few descents, and small problems have cheap nodes.
    let ease = (100.0 / n as f64).powi(2).clamp(1.0, 50.0);
    let mut limit = (300.0 * ease) as usize;
    let mut descents = 0;
    for round in 0.. {
        if total.over() {
            return (false, round);
        }
        if s.value() <= bound + step - 1e-6 {
            return (true, round);
        }
        // Local search from a point between two elite solutions.
        for _ in 0..10 {
            descents += 1;
            if total.over() {
                break;
            }
            s.offer(&p);
            s.descend(&mut p);
            s.adapt(&p);
            let known = elite.iter().any(|e| e.pick == p.pick);
            if !known {
                elite.push(p.clone());
                if elite.len() > ELITE {
                    let worst = (0..elite.len()).max_by(|&a, &b| s.fine(&elite[a]).total_cmp(&s.fine(&elite[b]))).unwrap_or(0);
                    elite.swap_remove(worst);
                }
            }
            let (a, b) = (s.rng.below(elite.len()), s.rng.below(elite.len()));
            if a == b {
                p = elite[a].clone();
                for _ in 0..3 + s.rng.below(5) {
                    let j = s.rng.below(n);
                    let o = s.rng.below(jobs.options[j].len());
                    p.set(jobs, j, o);
                }
            } else {
                p = s.relink(&elite[a], &elite[b]);
            }
        }
        // Whole problem after reduced cost fixing, for a small part of the effort.
        if 3.0 * (s.nodes as f64) < ease * f64::from(descents) {
            if s.exact(&p, reduced, bound, limit) {
                return (true, round);
            }
            limit *= 2;
        }
    }
    (false, 0)
}
