//! Set partitioning over the list of all routes that a better plan can use: linear programs with
//! strong capacity cuts and rank-one cuts on up to five customers (Pecin, Pessoa, Poggi, Uchoa,
//! Santos 2017), routes dropped by their reduced cost, and branching on whether two customers share
//! a route (Ryan and Foster 1981).
//!
//! The routes are explicit, so any cut costs no more than another sum. Every node keeps integer
//! prices as its evidence. They are valid as soon as no route left at the node costs less than its
//! price, and then a route whose reduced cost exceeds the gap cannot be part of a better plan.
use super::{charged::{Bits, Listed}, routes, Problem};
use crate::mip::simplex::{Basis, Simplex, Sparse, Status};
use crate::util::Clock;
use serde_json::{json, Value};
use std::collections::BinaryHeap;

/// Prices of the evidence are integers for costs multiplied by this.
const SCALE: i64 = 1_000_000;
const INF: f64 = f64::INFINITY;
/// Numerators and denominator of the rank-one cuts.
const PATTERNS: [(&[u8], u8); 9] = [
    (&[1, 1, 1], 2), (&[2, 1, 1, 1], 3), (&[1, 1, 1, 1, 1], 2), (&[1, 1, 1, 1, 1], 3), (&[2, 2, 1, 1, 1], 4),
    (&[3, 1, 1, 1, 1], 4), (&[3, 2, 2, 1, 1], 5), (&[2, 2, 1, 1, 1], 3), (&[3, 3, 2, 2, 1], 4),
];
const CUTS_A_ROUND: usize = 60;
const MOST_CUTS: usize = 600;
const CANDIDATES: usize = 8;
/// Up to this many routes the program has them all as columns.
const COLUMNS: usize = 100_000;
/// Pivots of a trial before a branch.
const TRIAL: usize = 50;

#[inline]
fn has(set: &Bits, c: usize) -> bool {
    set[(c - 1) / 64] >> ((c - 1) % 64) & 1 == 1
}

fn mask(list: impl Iterator<Item = usize>) -> Bits {
    let mut m = Bits::default();
    list.for_each(|c| m[(c - 1) / 64] |= 1 << ((c - 1) % 64));
    m
}

#[derive(Clone, PartialEq)]
enum Kind {
    /// At least this many routes touch the set.
    Touch(i64),
    /// The numerators of the customers and the denominator. Rounded sums add up to at most the rounded total.
    Rank(Vec<u8>, u8),
}

#[derive(Clone)]
struct Cut {
    set: Vec<u32>,
    mask: Bits,
    kind: Kind,
}

impl Cut {
    /// What one unit of the cut's price adds to the price of a route.
    #[inline]
    fn uses(&self, set: &Bits) -> i64 {
        let mut any = 0;
        let both: Bits = std::array::from_fn(|w| (any |= set[w] & self.mask[w], set[w] & self.mask[w]).1);
        if any == 0 {
            return 0;
        }
        match &self.kind {
            Kind::Touch(_) => 1,
            Kind::Rank(num, den) => {
                let sum: u32 = self.set.iter().zip(num).filter(|(&c, _)| has(&both, c as usize)).map(|(_, &a)| u32::from(a)).sum();
                -i64::from(sum / u32::from(*den))
            }
        }
    }
    /// Bounds of its row over routes.
    fn sides(&self) -> (f64, f64) {
        match self.kind {
            Kind::Touch(need) => (need as f64, INF),
            Kind::Rank(..) => (-INF, -self.gain() as f64),
        }
    }
    fn gain(&self) -> i64 {
        match &self.kind {
            Kind::Touch(need) => *need,
            Kind::Rank(num, den) => -(num.iter().map(|&a| i64::from(a)).sum::<i64>() / i64::from(*den)),
        }
    }
}

/// Integer prices of all customers, entry 0 unused, and of cuts by number.
#[derive(Clone)]
struct Whole {
    pi: Vec<i64>,
    cut: Vec<(u32, i64)>,
    value: i64,
}

enum Next {
    Open,
    Same(usize),
    Split(u32, u32, usize, usize),
}

/// A node of the evidence.
struct Step {
    prices: Option<Whole>,
    next: Next,
}

struct Open {
    value: i64,
    step: usize,
    alive: Vec<u32>,
    prices: Vec<f64>,
    basis: Option<Basis>,
}

impl PartialEq for Open {
    fn eq(&self, o: &Self) -> bool {
        self.value == o.value
    }
}
impl Eq for Open {}
impl PartialOrd for Open {
    fn partial_cmp(&self, o: &Self) -> Option<std::cmp::Ordering> {
        Some(self.cmp(o))
    }
}
impl Ord for Open {
    fn cmp(&self, o: &Self) -> std::cmp::Ordering {
        o.value.cmp(&self.value)
    }
}

pub struct Pool<'a> {
    p: &'a Problem,
    list: Vec<Listed>,
    cuts: Vec<Cut>,
    steps: Vec<Step>,
    /// Cost of the best plan.
    upper: i64,
    plan: Option<Vec<Vec<u32>>>,
    solves: usize,
    /// Limits on the cuts, and on the routes for a program with all of them as columns.
    pub(super) most_cuts: usize,
    pub(super) most_columns: usize,
}

/// A solved relaxation over some of the routes.
struct Solved {
    value: f64,
    /// Prices of the customers from entry 0, then of all cuts.
    prices: Vec<f64>,
    /// Routes in use.
    support: Vec<(u32, f64)>,
}

pub struct Outcome {
    /// Every plan costs at least this.
    pub bound: i64,
    pub plan: Option<Vec<Vec<u32>>>,
    pub evidence: Value,
    pub stats: Value,
}

impl<'a> Pool<'a> {
    pub fn new(p: &'a Problem, list: Vec<Listed>, upper: i64) -> Self {
        Self { p, list, cuts: Vec::new(), steps: Vec::new(), upper, plan: None, solves: 0, most_cuts: MOST_CUTS, most_columns: COLUMNS }
    }

    fn row(&self, r: u32) -> (Vec<(usize, f64)>, f64, f64) {
        let l = &self.list[r as usize];
        let mut row: Vec<(usize, f64)> = l.route.iter().map(|&c| (c as usize - 1, 1.0)).collect();
        row.sort_unstable_by_key(|e| e.0);
        row.extend(self.cuts.iter().enumerate().map(|(i, c)| (self.p.n + i, c.uses(&l.set) as f64)).filter(|e| e.1 != 0.0));
        (row, -INF, l.real as f64)
    }

    /// Cost less prices, where those of rank-one cuts only count when `below` is still in reach.
    #[inline]
    fn reduced(&self, r: u32, prices: &[f64], priced: &[usize], below: f64) -> f64 {
        let l = &self.list[r as usize];
        let mut sum = l.real as f64 - l.route.iter().map(|&c| prices[c as usize - 1]).sum::<f64>();
        for &i in priced {
            // Strong capacity cuts come first.
            if sum > below && !matches!(self.cuts[i].kind, Kind::Touch(_)) {
                return sum;
            }
            sum -= prices[self.p.n + i] * self.cuts[i].uses(&l.set) as f64;
        }
        sum
    }

    fn priced(&self, prices: &[f64]) -> Vec<usize> {
        let mut priced: Vec<usize> = (0..self.cuts.len()).filter(|&i| prices.get(self.p.n + i).is_some_and(|&y| y > 1e-9)).collect();
        priced.sort_by_key(|&i| !matches!(self.cuts[i].kind, Kind::Touch(_)));
        priced
    }

    /// Relaxation over the routes `alive`, which enter the linear program as needed. The prices start
    /// near `from`. `cut` rounds of cuts. `None` when the time is over.
    fn solve(&mut self, alive: &[u32], from: &[f64], rounds: usize, clock: &Clock) -> Option<Solved> {
        let n = self.p.n;
        let mut from = from.to_vec();
        from.resize(n + self.cuts.len(), 0.0);
        let priced = self.priced(&from);
        let mut near: Vec<(f64, u32)> = alive.iter().map(|&r| (self.reduced(r, &from, &priced, INF), r)).collect();
        let first = (4 * n).min(near.len());
        if first < near.len() {
            near.select_nth_unstable_by(first, |a, b| a.0.total_cmp(&b.0));
        }
        let mut rows: Vec<u32> = near[..first].iter().map(|e| e.1).collect();
        let far = self.upper as f64 + 1.0;
        let mut inside: std::collections::HashSet<u32> = rows.iter().copied().collect();
        let mut basis = None;
        let mut last = f64::NEG_INFINITY;
        let mut slow = 0;
        for round in 0.. {
            // The dual: greatest value of the prices such that no route costs less than its price.
            let (mut cost, mut lo) = (vec![-1.0; n], vec![-far; n]);
            cost.extend(self.cuts.iter().map(|c| -c.gain() as f64));
            lo.resize(cost.len(), 0.0);
            let table: Vec<_> = rows.iter().map(|&r| self.row(r)).collect();
            let above: Vec<f64> = table.iter().map(|r| r.2).collect();
            let mut lp = Simplex::new(Sparse::from_lists(table.iter().map(|r| &r.0)), &cost, &lo, &vec![far; cost.len()], &vec![-INF; rows.len()], &above);
            if let Some(b) = basis.take() {
                lp.set_basis(&b);
            }
            let solved = loop {
                self.solves += 1;
                if lp.solve(clock, usize::MAX) != Status::Optimal {
                    return None;
                }
                let prices = lp.values();
                let priced = self.priced(&prices);
                let mut missing: Vec<(f64, u32)> = alive.iter().map(|&r| (self.reduced(r, &prices, &priced, -1e-6), r)).filter(|e| e.0 < -1e-6).filter(|e| !inside.contains(&e.1)).collect();
                if missing.is_empty() {
                    let support = rows.iter().zip(lp.prices()).filter(|e| e.1.abs() > 1e-7).map(|(&r, y)| (r, y.abs())).collect();
                    break Solved { value: -lp.objective(), prices, support };
                }
                missing.sort_unstable_by(|a, b| a.0.total_cmp(&b.0));
                missing.truncate(300);
                let new: Vec<_> = missing.iter().map(|e| self.row(e.1)).collect();
                lp.append(&new);
                rows.extend(missing.iter().map(|e| e.1));
                inside.extend(missing.iter().map(|e| e.1));
            };
            let gained = solved.value - last;
            slow = if gained < 0.02 * (self.upper as f64 - solved.value) { slow + 1 } else { 0 };
            last = solved.value;
            if round >= rounds || slow > 2 || solved.value > (self.upper - 1) as f64 + 0.02 || self.whole_plan(&solved).is_some() || self.cuts.len() >= self.most_cuts || clock.over() {
                return Some(solved);
            }
            let new = self.separate(&solved.support);
            if new.is_empty() {
                return Some(solved);
            }
            basis = Some(lp.basis().widened(n + self.cuts.len(), new.len()));
            self.cuts.extend(new);
        }
        None
    }

    fn whole_plan(&self, s: &Solved) -> Option<Vec<Vec<u32>>> {
        if s.support.iter().any(|e| (e.1 - 1.0).abs() > 1e-5) {
            return None;
        }
        let plan: Vec<Vec<u32>> = s.support.iter().map(|e| self.list[e.0 as usize].route.clone()).collect();
        let mut all = plan.concat();
        all.sort_unstable();
        (all.len() == self.p.n && all.iter().enumerate().all(|(i, &c)| c as usize == i + 1)).then_some(plan)
    }

    /// Violated cuts of a relaxed solution.
    fn separate(&self, support: &[(u32, f64)]) -> Vec<Cut> {
        let n = self.p.n;
        let mut out: Vec<Cut> = Vec::new();
        for set in routes::crowded(self.p, support.iter().map(|&(r, x)| (&self.list[r as usize].route[..], x))) {
            let m = mask(set.iter().map(|&c| c as usize));
            let load: i64 = set.iter().map(|&c| self.p.demand[c as usize]).sum();
            let cut = Cut { set, mask: m, kind: Kind::Touch(-(-load).div_euclid(self.p.capacity)) };
            if !self.cuts.iter().any(|c| c.mask == m && c.kind == cut.kind) && out.len() < CUTS_A_ROUND / 2 {
                out.push(cut);
            }
        }
        // Rank one: greedy choice from every customer, then exchanges.
        let part: Vec<(&Listed, f64)> = support.iter().filter(|e| e.1 < 1.0 - 1e-6).map(|&(r, x)| (&self.list[r as usize], x)).collect();
        let mut on: Vec<Vec<u32>> = vec![Vec::new(); n + 1];
        for (i, (l, _)) in part.iter().enumerate() {
            l.route.iter().for_each(|&c| on[c as usize].push(i as u32));
        }
        let mut found: Vec<(f64, usize, Vec<u32>)> = Vec::new();
        let mut held = vec![0u8; part.len()];
        for (k, (num, den)) in PATTERNS.iter().enumerate() {
            let rhs = num.iter().map(|&a| u32::from(a)).sum::<u32>() / u32::from(*den);
            for start in (1..=n).filter(|&c| on[c].len() > 1) {
                held.fill(0);
                on[start].iter().for_each(|&i| held[i as usize] += num[0]);
                let mut near: Vec<u32> = on[start].iter().flat_map(|&i| part[i as usize].0.route.iter().copied()).filter(|&c| on[c as usize].len() > 1).collect();
                near.sort_unstable();
                near.dedup();
                let mut set = vec![start as u32];
                // Full units count, and partial ones a little.
                let worth = |held: &[u8], c: u32, a: u8| on[c as usize].iter().map(|&i| {
                    let (h, x) = (held[i as usize], part[i as usize].1);
                    x * (f64::from((h + a) / den - h / den) + 0.05 * (f64::from((h + a) % den) - f64::from(h % den)) / f64::from(*den))
                }).sum::<f64>();
                let pick = |held: &[u8], set: &[u32], a: u8| near.iter().copied().filter(|c| !set.contains(c)).map(|c| (worth(held, c, a), c)).max_by(|a, b| a.0.total_cmp(&b.0));
                for &a in &num[1..] {
                    let Some((_, c)) = pick(&held, &set, a) else { break };
                    on[c as usize].iter().for_each(|&i| held[i as usize] += a);
                    set.push(c);
                }
                if set.len() < num.len() {
                    continue;
                }
                for _ in 0..3 {
                    let mut moved = false;
                    for (k, &a) in num.iter().enumerate() {
                        let old = set[k];
                        on[old as usize].iter().for_each(|&i| held[i as usize] -= a);
                        let now = worth(&held, old, a);
                        let c = match pick(&held, &set, a) {
                            Some((v, c)) if v > now + 1e-9 => (moved = true, c).1,
                            _ => old,
                        };
                        on[c as usize].iter().for_each(|&i| held[i as usize] += a);
                        set[k] = c;
                    }
                    if !moved {
                        break;
                    }
                }
                let value: f64 = held.iter().zip(&part).map(|(h, l)| f64::from(h / den) * l.1).sum();
                if value > f64::from(rhs) + 0.03 {
                    // The same cut in one order only.
                    let mut both: Vec<(u8, u32)> = num.iter().copied().zip(set).collect();
                    both.sort_unstable_by(|a, b| b.0.cmp(&a.0).then(a.1.cmp(&b.1)));
                    found.push(((value - f64::from(rhs)) / (num.len() as f64).sqrt(), k, both.into_iter().map(|e| e.1).collect()));
                }
            }
        }
        found.sort_by(|a, b| b.0.total_cmp(&a.0).then_with(|| (a.1, &a.2).cmp(&(b.1, &b.2))));
        found.dedup_by(|a, b| a.1 == b.1 && a.2 == b.2);
        let mut hits = vec![0u8; n + 1];
        for (_, k, set) in found {
            if out.len() >= CUTS_A_ROUND {
                break;
            }
            let kind = Kind::Rank(PATTERNS[k].0.to_vec(), PATTERNS[k].1);
            if set.iter().any(|&c| hits[c as usize] >= 6) || self.cuts.iter().chain(&out).any(|c| c.set == set && c.kind == kind) {
                continue;
            }
            set.iter().for_each(|&c| hits[c as usize] += 1);
            out.push(Cut { mask: mask(set.iter().map(|&c| c as usize)), set, kind });
        }
        out
    }

    /// Integer prices that no route in `alive` undercuts, and the reduced costs of those routes.
    fn whole(&self, alive: &[u32], prices: &[f64]) -> (Whole, Vec<i64>) {
        let n = self.p.n;
        let mut pi = vec![0i64];
        pi.extend(prices[..n].iter().map(|v| (v * SCALE as f64).floor() as i64));
        let cut: Vec<(u32, i64)> = (0..self.cuts.len()).filter(|&i| prices.get(n + i).is_some_and(|&y| y > 1e-6)).map(|i| {
            let y = prices[n + i] * SCALE as f64;
            (i as u32, if matches!(self.cuts[i].kind, Kind::Touch(_)) { y.floor() } else { y.ceil() } as i64)
        }).collect();
        let mut costs: Vec<i64> = alive.iter().map(|&r| {
            let l = &self.list[r as usize];
            l.real * SCALE - l.route.iter().map(|&c| pi[c as usize]).sum::<i64>() - cut.iter().map(|&(i, y)| y * self.cuts[i as usize].uses(&l.set)).sum::<i64>()
        }).collect();
        let least = costs.iter().copied().min().unwrap_or(0);
        if least < 0 {
            // Every route has a customer, so this is enough.
            pi[1..].iter_mut().for_each(|v| *v += least);
            costs.iter_mut().zip(alive).for_each(|(c, &r)| *c -= least * self.list[r as usize].route.len() as i64);
        }
        let value = pi.iter().sum::<i64>() + cut.iter().map(|&(i, y)| y * self.cuts[i as usize].gain()).sum::<i64>();
        (Whole { pi, cut, value }, costs)
    }

    /// Drops cuts without a price once there are many.
    fn tidy(&mut self, prices: &mut Vec<f64>, open: &mut BinaryHeap<Open>) {
        let n = self.p.n;
        if self.cuts.len() < MOST_CUTS / 2 {
            return;
        }
        let used: Vec<bool> = {
            let mut used = vec![false; self.cuts.len()];
            for s in &self.steps {
                s.prices.iter().flat_map(|w| &w.cut).for_each(|c| used[c.0 as usize] = true);
            }
            let mut mark = |p: &[f64]| p.iter().skip(n).enumerate().filter(|e| *e.1 > 1e-9).for_each(|e| used[e.0] = true);
            mark(prices);
            open.iter().for_each(|o| mark(&o.prices));
            used
        };
        let mut place = vec![0u32; used.len()];
        let mut k = 0;
        for (i, &u) in used.iter().enumerate() {
            place[i] = k;
            k += u32::from(u);
        }
        let shrink = |p: &mut Vec<f64>| {
            let mut i = 0;
            p.retain(|_| (i < n || used[i - n], i += 1).0);
        };
        shrink(prices);
        let mut all: Vec<Open> = std::mem::take(open).into_vec();
        all.iter_mut().for_each(|o| shrink(&mut o.prices));
        *open = all.into();
        for s in &mut self.steps {
            s.prices.iter_mut().flat_map(|w| &mut w.cut).for_each(|c| c.0 = place[c.0 as usize]);
        }
        let mut i = 0;
        self.cuts.retain(|_| (used[i], i += 1).0);
    }

    fn goal(&self) -> i64 {
        (self.upper - 1) * SCALE
    }

    /// Prices for a node and the routes that remain. The node is finished when none do.
    fn settle(&mut self, step: usize, alive: &mut Vec<u32>, s: &Solved) -> i64 {
        let (w, costs) = self.whole(alive, &s.prices);
        let value = w.value;
        let gap = self.goal() - value;
        let mut i = 0;
        alive.retain(|_| (costs[i] <= gap, i += 1).0);
        self.steps[step].prices = Some(w);
        value
    }

    pub fn run(mut self, clock: &Clock) -> Outcome {
        let n = self.p.n;
        let count = self.list.len();
        let mut alive: Vec<u32> = (0..count as u32).collect();
        let mut from = vec![0.0; n];
        for l in &self.list {
            // A start for the prices: the least share of a route that a customer can have.
            let share = l.real as f64 / l.route.len() as f64;
            l.route.iter().for_each(|&c| from[c as usize - 1] = if from[c as usize - 1] == 0.0 { share } else { from[c as usize - 1].min(share) });
        }
        self.steps.push(Step { prices: None, next: Next::Open });
        let mut open: BinaryHeap<Open> = BinaryHeap::new();
        // The root in stages: every loss of many routes makes the next programs smaller.
        let (mut step, mut value) = (0, i64::MIN);
        let mut root = 0.0;
        let mut finished = false;
        for stage in 0..60 {
            let Some(s) = self.solve(&alive, &from, if stage == 0 { 0 } else { 4 }, clock) else { break };
            root = s.value;
            if let Some(plan) = self.whole_plan(&s) {
                self.better(plan);
            }
            let before = alive.len();
            let old = value;
            if stage > 0 {
                self.steps.push(Step { prices: None, next: Next::Open });
                let last = self.steps.len() - 1;
                self.steps[step].next = Next::Same(last);
                step = last;
            }
            value = self.settle(step, &mut alive, &s);
            from = s.prices;
            self.tidy(&mut from, &mut open);
            if value > self.goal() || alive.is_empty() {
                finished = true;
                break;
            }
            if alive.len() <= self.most_columns / 5 {
                break;
            }
            if stage > 0 && value - old < (self.goal() - value) / 50 && alive.len() * 10 > before * 9 {
                break;
            }
        }
        let mut nodes = 0;
        if !finished && self.steps[step].prices.is_some() && alive.len() <= self.most_columns {
            open = self.tree(Open { value, step, alive: std::mem::take(&mut alive), prices: from.clone(), basis: None }, &mut nodes, clock);
            finished = true;
        }
        let stages = self.steps.len();
        let remain = alive.len();
        if !finished && self.steps[step].prices.is_some() {
            open.push(Open { value, step, alive, prices: from, basis: None });
        }
        while !open.is_empty() && open.peek().is_some_and(|o| o.basis.is_none()) {
            self.tidy(&mut Vec::new(), &mut open);
            let Some(mut o) = open.pop() else { break };
            if o.value > self.goal() {
                continue;
            }
            if clock.over() {
                open.push(o);
                break;
            }
            nodes += 1;
            let Some((a, b)) = self.choose(&o, clock) else {
                open.push(o);
                break;
            };
            let first = self.steps.len();
            self.steps.push(Step { prices: None, next: Next::Open });
            self.steps.push(Step { prices: None, next: Next::Open });
            self.steps[o.step].next = Next::Split(a, b, first, first + 1);
            for (step, together) in [(first, true), (first + 1, false)] {
                let mut alive: Vec<u32> = o.alive.iter().copied().filter(|&r| {
                    let s = &self.list[r as usize].set;
                    let (x, y) = (has(s, a as usize), has(s, b as usize));
                    if together { x == y } else { !(x && y) }
                }).collect();
                match self.solve(&alive, &o.prices, 3, clock) {
                    Some(s) => {
                        if let Some(plan) = self.whole_plan(&s) {
                            self.better(plan);
                        }
                        let value = self.settle(step, &mut alive, &s);
                        if value <= self.goal() && !alive.is_empty() {
                            open.push(Open { value: value.max(o.value), step, alive, prices: s.prices, basis: None });
                        }
                    }
                    None => open.push(Open { value: o.value, step, alive, prices: o.prices.clone(), basis: None }),
                }
                o.prices.resize(n + self.cuts.len(), 0.0);
            }
        }
        // The least value that is still open, or nothing better than the best plan.
        let open = open.iter().map(|o| o.value).min();
        let bound = match open {
            None => if self.steps[0].prices.is_some() { self.upper } else { 0 },
            Some(v) => self.upper.min(v.div_euclid(SCALE) + i64::from(v.rem_euclid(SCALE) > 0)),
        };
        let stats = json!({"routes": count, "left": remain, "stages": stages, "nodes": nodes, "cuts": self.cuts.len(), "solves": self.solves, "root": root});
        let evidence = self.evidence();
        Outcome { bound, plan: self.plan, evidence, stats }
    }

    /// The program with a column for every route in `alive`, and two for every customer at a price
    /// beyond any plan, so that it always has a solution. Then the prices prove infeasibility as well.
    fn columns(&self, alive: &[u32]) -> Simplex {
        let (n, m) = (self.p.n, alive.len());
        let mut rows: Vec<Vec<(usize, f64)>> = vec![Vec::new(); n + self.cuts.len()];
        for (j, &r) in alive.iter().enumerate() {
            let l = &self.list[r as usize];
            l.route.iter().for_each(|&c| rows[c as usize - 1].push((j, 1.0)));
        }
        for (c, row) in rows[..n].iter_mut().enumerate() {
            row.extend([(m + c, 1.0), (m + n + c, -1.0)]);
        }
        for (cut, row) in self.cuts.iter().zip(&mut rows[n..]) {
            *row = self.cut_row(cut, alive).0;
        }
        let mut cost: Vec<f64> = alive.iter().map(|&r| self.list[r as usize].real as f64).collect();
        cost.resize(m + 2 * n, self.upper as f64);
        let (mut low, mut high) = (vec![1.0; n], vec![1.0; n]);
        for c in &self.cuts {
            let (a, b) = c.sides();
            low.push(a);
            high.push(b);
        }
        Simplex::new(Sparse::from_lists(rows.iter()), &cost, &vec![0.0; cost.len()], &vec![INF; cost.len()], &low, &high)
    }

    fn cut_row(&self, cut: &Cut, alive: &[u32]) -> (Vec<(usize, f64)>, f64, f64) {
        // The first column beyond the routes for a customer counts as the route to that customer alone.
        // All of those together satisfy every cut.
        let alone = (1..=self.p.n).map(|c| (alive.len() + c - 1, cut.uses(&mask([c].into_iter()))));
        let row = alive.iter().enumerate().map(|(j, &r)| (j, cut.uses(&self.list[r as usize].set))).chain(alone);
        let row = row.filter(|e| e.1 != 0).map(|(j, a)| (j, a.abs() as f64)).collect();
        let (a, b) = cut.sides();
        (row, a, b)
    }

    /// Solves the program for the columns with bounds as set, with `rounds` rounds of cuts.
    fn relax(&mut self, lp: &mut Simplex, all: &[u32], rounds: usize, clock: &Clock) -> Option<Solved> {
        let n = self.p.n;
        let mut last = f64::NEG_INFINITY;
        let mut slow = 0;
        for round in 0.. {
            self.solves += 1;
            if lp.solve(clock, usize::MAX) != Status::Optimal {
                return None;
            }
            let value = lp.objective();
            let mut prices = lp.prices();
            prices[n..].iter_mut().for_each(|y| *y = y.abs());
            let support = all.iter().enumerate().map(|(j, &r)| (r, lp.value(j))).filter(|e| e.1 > 1e-7).collect();
            let solved = Solved { value, prices, support };
            slow = if value - last < 0.02 * (self.upper as f64 - value) { slow + 1 } else { 0 };
            last = value;
            let artificial = (all.len()..all.len() + 2 * n).any(|j| lp.value(j) > 1e-7);
            if artificial || round >= rounds || slow > 2 || value > (self.upper - 1) as f64 + 0.02 || self.whole_plan(&solved).is_some() || self.cuts.len() >= 2 * self.most_cuts || clock.over() {
                return Some(solved);
            }
            let new = self.separate(&solved.support);
            if new.is_empty() {
                return Some(solved);
            }
            lp.append(&new.iter().map(|c| self.cut_row(c, all)).collect::<Vec<_>>());
            self.cuts.extend(new);
        }
        None
    }

    /// Branch and bound over one program. Returns the nodes that are still open.
    fn tree(&mut self, mut root: Open, nodes: &mut usize, clock: &Clock) -> BinaryHeap<Open> {
        let n = self.p.n;
        self.tidy(&mut root.prices, &mut BinaryHeap::new());
        let mut all = root.alive.clone();
        let index = |all: &[u32]| all.iter().enumerate().map(|(j, &r)| (r, j)).collect::<std::collections::HashMap<u32, usize>>();
        let mut place = index(&all);
        let mut lp = self.columns(&all);
        let mut open = BinaryHeap::new();
        // Cuts at the root as long as they help. Every round of them is a step of its own.
        for _ in 0..30 {
            let Some(s) = self.relax(&mut lp, &all, 4, clock) else { break };
            if let Some(plan) = self.whole_plan(&s) {
                self.better(plan);
            }
            self.steps.push(Step { prices: None, next: Next::Open });
            let last = self.steps.len() - 1;
            self.steps[root.step].next = Next::Same(last);
            root.step = last;
            let old = root.value;
            root.value = self.settle(last, &mut root.alive, &s).max(old);
            root.prices = s.prices;
            root.basis = Some(lp.basis());
            if root.value > self.goal() || root.alive.is_empty() {
                return open;
            }
            if root.alive.len() * 5 < all.len() * 4 {
                // A smaller program with the same basis. Routes beyond the gap rest at zero.
                let keep: Vec<bool> = all.iter().map(|r| root.alive.binary_search(r).is_ok()).collect();
                if (0..all.len()).all(|j| keep[j] || !lp.is_basic(j)) {
                    let basis = lp.basis().narrowed(&keep);
                    all.clone_from(&root.alive);
                    place = index(&all);
                    lp = self.columns(&all);
                    lp.set_basis(&basis);
                    root.basis = Some(basis);
                }
            }
            self.only(&mut lp, all.len(), root.alive.iter().map(|r| place[r]));
            if root.value - old < (self.goal() - root.value) / 25 {
                break;
            }
        }
        if root.basis.is_none() {
            root.basis = Some(lp.basis());
        }
        open.push(root);
        while let Some(o) = open.pop() {
            if o.value > self.goal() {
                continue;
            }
            if clock.over() {
                open.push(o);
                break;
            }
            *nodes += 1;
            self.only(&mut lp, all.len(), o.alive.iter().map(|r| place[r]));
            lp.set_basis(o.basis.as_ref().expect("Set with every node"));
            let Some(s) = self.relax(&mut lp, &all, 0, clock) else {
                open.push(o);
                break;
            };
            let basis = lp.basis();
            // Trials with few pivots for both answers.
            let w = n + 1;
            let mut best = (f64::NEG_INFINITY, None);
            for k in self.pairs(&s.support) {
                let mut gains = [0.0; 2];
                for (g, together) in gains.iter_mut().zip([true, false]) {
                    let out: Vec<usize> = o.alive.iter().filter(|&&r| !self.agrees(r, k / w, k % w, together)).map(|r| place[r]).collect();
                    out.iter().for_each(|&j| lp.set_bounds(j, 0.0, 0.0));
                    let status = lp.solve(clock, TRIAL);
                    let value = if status == Status::Infeasible { INF } else { lp.dual_bound() };
                    *g = (value - s.value).clamp(0.0, (self.upper as f64 - s.value).max(0.0)) + 1e-3;
                    out.iter().for_each(|&j| lp.set_bounds(j, 0.0, INF));
                    lp.set_basis(&basis);
                }
                if gains[0] * gains[1] > best.0 {
                    best = (gains[0] * gains[1], Some((k / w, k % w)));
                }
                if clock.over() {
                    break;
                }
            }
            let Some((a, b)) = best.1 else {
                open.push(o);
                break;
            };
            let first = self.steps.len();
            self.steps.push(Step { prices: None, next: Next::Open });
            self.steps.push(Step { prices: None, next: Next::Open });
            self.steps[o.step].next = Next::Split(a as u32, b as u32, first, first + 1);
            for (step, together) in [(first, true), (first + 1, false)] {
                let mut alive: Vec<u32> = o.alive.iter().copied().filter(|&r| self.agrees(r, a, b, together)).collect();
                self.only(&mut lp, all.len(), alive.iter().map(|r| place[r]));
                lp.set_basis(&basis);
                let Some(s) = self.relax(&mut lp, &all, 3, clock) else {
                    open.push(Open { value: o.value, step, alive, prices: o.prices.clone(), basis: Some(basis.clone()) });
                    continue;
                };
                if let Some(plan) = self.whole_plan(&s) {
                    self.better(plan);
                }
                let value = self.settle(step, &mut alive, &s).max(o.value);
                if value <= self.goal() && !alive.is_empty() {
                    open.push(Open { value, step, alive, prices: s.prices, basis: Some(lp.basis()) });
                }
            }
        }
        open
    }

    /// Leaves only some of the columns in use.
    fn only(&self, lp: &mut Simplex, count: usize, columns: impl Iterator<Item = usize>) {
        let mut on = vec![false; count];
        columns.for_each(|j| on[j] = true);
        on.iter().enumerate().for_each(|(j, &on)| lp.set_bounds(j, 0.0, if on { INF } else { 0.0 }));
    }

    fn agrees(&self, r: u32, a: usize, b: usize, together: bool) -> bool {
        let s = &self.list[r as usize].set;
        if together { has(s, a) == has(s, b) } else { !(has(s, a) && has(s, b)) }
    }

    fn better(&mut self, plan: Vec<Vec<u32>>) {
        let cost = self.p.cost(&plan);
        if cost < self.upper {
            self.upper = cost;
            self.plan = Some(plan);
        }
    }

    /// Pairs of customers that the relaxed solution puts together in part, the most even ones first.
    fn pairs(&self, support: &[(u32, f64)]) -> Vec<usize> {
        let w = self.p.n + 1;
        let mut both = std::collections::HashMap::<usize, f64>::new();
        for &(r, x) in support.iter().filter(|e| e.1 < 1.0 - 1e-6) {
            let l = &self.list[r as usize].route;
            for (i, &a) in l.iter().enumerate() {
                l[i + 1..].iter().for_each(|&b| *both.entry(a.min(b) as usize * w + a.max(b) as usize).or_default() += x);
            }
        }
        let mut list: Vec<(f64, usize)> = both.into_iter().filter(|e| e.1 > 1e-4 && e.1 < 1.0 - 1e-4).map(|(k, x)| ((x - 0.5).abs(), k)).collect();
        list.sort_unstable_by(|a, b| a.0.total_cmp(&b.0).then(a.1.cmp(&b.1)));
        // The most even pairs, but no customer too often.
        let mut hits = vec![0u8; w];
        list.retain(|&(_, k)| {
            let (a, b) = (k / w, k % w);
            let free = hits[a] < 2 && hits[b] < 2;
            hits[a] += 1;
            hits[b] = hits[b].saturating_add(1);
            hits[a] = hits[a].min(100);
            free
        });
        list.truncate(CANDIDATES);
        list.into_iter().map(|e| e.1).collect()
    }

    /// Two customers whose routes coincide in part, by the values of trial programs for both answers.
    fn choose(&mut self, o: &Open, clock: &Clock) -> Option<(u32, u32)> {
        let s = self.solve(&o.alive, &o.prices, 0, clock)?;
        let w = self.p.n + 1;
        let list = self.pairs(&s.support);
        let mut best = (f64::NEG_INFINITY, None);
        for k in list {
            let (a, b) = (k / w, k % w);
            let mut gains = [0.0; 2];
            for (g, together) in gains.iter_mut().zip([true, false]) {
                let alive: Vec<u32> = o.alive.iter().copied().filter(|&r| {
                    let s = &self.list[r as usize].set;
                    if together { has(s, a) == has(s, b) } else { !(has(s, a) && has(s, b)) }
                }).collect();
                let Some(t) = self.solve(&alive, &s.prices, 0, clock) else { return best.1.or(Some((a as u32, b as u32))) };
                *g = (t.value - s.value).clamp(0.0, (self.upper as f64 - s.value).max(0.0)) + 1e-3;
            }
            let score = gains[0] * gains[1];
            if score > best.0 {
                best = (score, Some((a as u32, b as u32)));
            }
        }
        best.1
    }

    fn evidence(&self) -> Value {
        let label = |c: u32| self.p.label[c as usize];
        let cuts: Vec<Value> = self.cuts.iter().map(|c| {
            let set: Vec<u32> = c.set.iter().map(|&c| label(c)).collect();
            match &c.kind {
                Kind::Touch(_) => json!([set]),
                Kind::Rank(num, den) => json!([set, num, den]),
            }
        }).collect();
        // Nodes refer to later ones by number.
        let steps: Vec<Value> = self.steps.iter().map(|s| {
            let mut v = json!({});
            if let Some(w) = &s.prices {
                v["pi"] = json!((1..w.pi.len()).map(|c| (label(c as u32), w.pi[c])).collect::<Vec<_>>());
                v["cuts"] = json!(w.cut);
            }
            match s.next {
                Next::Open => {}
                Next::Same(k) => v["next"] = json!([k]),
                Next::Split(a, b, l, r) => {
                    v["pair"] = json!([label(a), label(b)]);
                    v["next"] = json!([l, r]);
                }
            }
            v
        }).collect();
        json!({"scale": SCALE, "cuts": cuts, "steps": steps})
    }
}
