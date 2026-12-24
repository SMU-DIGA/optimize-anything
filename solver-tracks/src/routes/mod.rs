//! Lower bounds for routing problems by prices of customers, fleets and cuts, the root of the
//! branch-cut-and-price methods (Baldacci, Mingozzi, Roberti 2011; Pecin, Pessoa, Poggi, Uchoa
//! 2017). Shared by the tracks with time windows, vehicle kinds and requests.
//!
//! The master problem is solved by its dual: a route is a row, a cut a column. The first prices
//! divide the cost of the known plan among its customers and are lowered around every route that
//! they overpay. From there on they stay in a box around the best ones (Marsten, Hogan,
//! Blankenship 1975). Pricing starts with walks that may return to a customer after two others and
//! ignore the load. Once those prices settle, ng-routes take over. The last prices are integers, and
//! exact pricing has shown that no ng-route costs less than what it collects. The checkers repeat
//! that proof.
//!
//! Cuts: rounded capacity cuts, and subset-row cuts on three customers (Jepsen, Petersen,
//! Spoorendonk, Pisinger 2008), of which a plan can use one pair at most.
//!
//! Left out: branching, route enumeration and limits on the duration of a route.
use crate::mip::simplex::{Simplex, Sparse, Status};
use crate::util::Clock;
use serde_json::{json, Value};

mod cuts;
pub mod ng;
pub mod price;

use price::{Graph, Mode, Pricer, Whole, FAR};

/// The tables are quadratic in the number of customers.
pub const LIMIT: usize = 1000;
const INF: f64 = f64::INFINITY;
const SCALE: i64 = 1000;
const MOST_SETS: usize = 300;
/// One bit of a label each.
const MOST_TRIPLES: usize = 60;
const TRIPLES_A_ROUND: usize = 12;
/// First size of the box around the best prices, in units of the average cost per customer.
const WIDTH: f64 = 0.05;
/// Exact rounds without a better estimate before the box shrinks.
const FAILS: usize = 2;
/// Neighbourhood sizes and whether the load counts, from the first to the last resort.
const SIZES: [(usize, bool); 5] = [(8, true), (8, false), (5, false), (2, false), (0, false)];
/// Share of the time after which walks give way to routes in any case.
const WALKS: f64 = 0.5;
/// Walks on larger tables take the checker too long.
const MOST_WORK: usize = 110_000_000;
/// Walks also end when this many rounds bring less than 0.2 %.
const PACE: usize = 12;
/// Quick pricing rounds between two exact ones.
const EVERY: usize = 4;
/// Steps of an exact pricing over all kinds. The checker does the same work, some hundred times slower.
const WORK: usize = 100_000_000;
/// The LP sees an average customer at this cost.
const USUAL: f64 = 100.0;

pub struct Task<'a> {
    pub n: usize,
    pub graphs: &'a [Graph],
    /// Neighbours of every customer, best first, entry 0 empty.
    pub near: Vec<Vec<u32>>,
    /// Penalty of leaving a customer out, `None` when that is not possible.
    pub prize: Vec<Option<i64>>,
    /// Loads for the capacity cuts, at most one of the two per route position. Empty without such cuts.
    pub loads: Vec<[i64; 2]>,
    pub capacity: i64,
    pub pairs: bool,
    /// Plan and cost to start from, and more routes.
    pub plan: Vec<(usize, Vec<u32>)>,
    pub pool: Vec<(usize, Vec<u32>)>,
    pub cost: i64,
}

pub struct Bound {
    pub value: i64,
    /// Customers by their local number. The track puts its own numbers in.
    pub prices: Whole,
    pub sets: Vec<(Vec<u32>, i64)>,
    pub triples: Vec<(Vec<u32>, i64)>,
    pub near: Vec<Vec<u32>>,
    /// Whether the proof counts the load. It holds for more routes when it does not.
    pub loaded: bool,
    pub width: Vec<i32>,
    pub scale: i64,
    pub stats: Value,
}

impl Bound {
    pub fn evidence(&self, label: impl Fn(u32) -> u32, fleet: Vec<u32>) -> Value {
        let named = |s: &Vec<u32>| s.iter().map(|&c| label(c)).collect::<Vec<_>>();
        let list = |l: &[(Vec<u32>, i64)]| l.iter().map(|(s, y)| json!([named(s), y])).collect::<Vec<_>>();
        let n = self.near.len() as u32;
        json!({
            "kind": "route-prices", "scale": self.scale, "loads": self.loaded, "cuts": list(&self.sets), "triples": list(&self.triples),
            "pi": (1..n).map(|c| (label(c), self.prices.pi[c as usize])).collect::<Vec<_>>(),
            "near": (1..n).map(|c| (label(c), named(&self.near[c as usize]))).collect::<Vec<_>>(),
            "fleet": fleet.iter().zip(&self.prices.fleet).zip(&self.width).map(|((k, y), w)| json!([k, y, w])).collect::<Vec<_>>(),
        })
    }
}

pub(crate) struct Cut {
    set: Vec<u32>,
    inside: Vec<bool>,
    /// Least number of vehicles for a set, zero for a triple.
    need: i64,
}

impl Cut {
    fn new(n: usize, set: Vec<u32>, need: i64) -> Self {
        let mut inside = vec![false; n + 1];
        set.iter().for_each(|&c| inside[c as usize] = true);
        Self { set, inside, need }
    }
    fn gain(&self) -> i64 {
        if self.need > 0 { 2 * self.need } else { -1 }
    }
    /// What a route adds to its price per unit of the cut's price.
    fn uses(&self, route: &[u32]) -> i64 {
        let inside = |c: &u32| self.inside[*c as usize];
        if self.need == 0 {
            return -(route.iter().filter(|c| inside(c)).count() as i64 / 2);
        }
        let changes = route.windows(2).filter(|w| inside(&w[0]) != inside(&w[1])).count();
        (changes + usize::from(inside(&route[0])) + usize::from(inside(&route[route.len() - 1]))) as i64
    }
}

/// Prices in LP units: customers, fleets, cuts.
type Prices = Vec<f64>;

struct Master<'a> {
    t: &'a Task<'a>,
    /// Costs per LP unit.
    money: f64,
    /// Vehicles of every kind that the LP reckons with: somewhat more than the known plan uses, as
    /// long as that is not too few.
    fleet: Vec<i64>,
    cuts: Vec<Cut>,
    routes: Vec<(usize, Vec<u32>)>,
    lp: Simplex,
}

impl<'a> Master<'a> {
    fn new(t: &'a Task<'a>, routes: Vec<(usize, Vec<u32>)>, cuts: Vec<Cut>) -> Self {
        let money = (t.cost as f64 / t.n as f64 / USUAL).max(1e-3);
        let used = |k: usize| t.plan.iter().filter(|r| r.0 == k).count() as i64;
        let fleet = t.graphs.iter().enumerate().map(|(k, g)| g.vehicles.min(used(k) * 5 / 4 + 2)).collect();
        let mut m = Master { t, money, fleet, cuts, routes, lp: Simplex::new(Sparse::from_lists([].iter()), &[], &[], &[], &[], &[]) };
        m.build();
        m
    }

    fn cost(&self, k: usize, route: &[u32]) -> i64 {
        let g = &self.t.graphs[k];
        let find = |list: &[price::Arc], c: u32| list.iter().find(|a| a.to == c).map_or(FAR / 1_000_000, |a| a.cost);
        let inner: i64 = route.windows(2).map(|w| find(&g.arcs[w[0] as usize], w[1])).sum();
        g.fixed + find(&g.first, route[0]) + inner + g.back[route[route.len() - 1] as usize].map_or(FAR / 1_000_000, |b| b.cost)
    }

    fn row(&self, k: usize, route: &[u32]) -> (Vec<(usize, f64)>, f64, f64) {
        let (n, kinds) = (self.t.n, self.t.graphs.len());
        let mut sorted = route.to_vec();
        sorted.sort_unstable();
        let mut row: Vec<(usize, f64)> = Vec::with_capacity(route.len() + 8);
        for c in sorted {
            match row.last_mut() {
                Some(l) if l.0 == c as usize - 1 => l.1 += 1.0,
                _ => row.push((c as usize - 1, 1.0)),
            }
        }
        row.push((n + k, -1.0));
        row.extend(self.cuts.iter().enumerate().map(|(i, c)| (n + kinds + i, c.uses(route) as f64)).filter(|e| e.1 != 0.0));
        (row, -INF, self.cost(k, route) as f64 / self.money)
    }

    /// Largest price that makes sense for column `j`.
    fn most(&self, j: usize) -> f64 {
        let far = 50.0 * USUAL * self.t.n as f64;
        self.t.prize.get(j + 1).copied().flatten().filter(|_| j < self.t.n).map_or(far, |p| p as f64 / self.money)
    }

    fn build(&mut self) {
        let mut cost = vec![-1.0; self.t.n];
        cost.extend(self.fleet.iter().map(|&k| k as f64));
        cost.extend(self.cuts.iter().map(|c| -c.gain() as f64));
        let rows: Vec<_> = self.routes.iter().map(|r| self.row(r.0, &r.1)).collect();
        let lo = vec![0.0; cost.len()];
        let hi: Vec<f64> = (0..cost.len()).map(|j| self.most(j)).collect();
        let above: Vec<f64> = rows.iter().map(|r| r.2).collect();
        self.lp = Simplex::new(Sparse::from_lists(rows.iter().map(|r| &r.0)), &cost, &lo, &hi, &vec![-INF; rows.len()], &above);
    }

    /// Whether a price rests on fewer vehicles than there are. Then the LP takes all of them.
    fn all_vehicles(&mut self, at: &Whole) -> bool {
        let short = self.t.graphs.iter().zip(&self.fleet).zip(&at.fleet).any(|((g, k), y)| *y > 0 && g.vehicles > *k);
        if short {
            self.fleet = self.t.graphs.iter().map(|g| g.vehicles).collect();
            let basis = self.lp.basis();
            self.build();
            self.lp.set_basis(&basis);
        }
        short
    }

    fn width(&self) -> usize {
        self.t.n + self.t.graphs.len() + self.cuts.len()
    }

    fn add_cuts(&mut self, cuts: Vec<Cut>) {
        let basis = self.lp.basis().widened(self.width(), cuts.len());
        self.cuts.extend(cuts);
        self.build();
        self.lp.set_basis(&basis);
    }

    fn add_routes(&mut self, routes: Vec<(usize, Vec<u32>)>) {
        let rows: Vec<_> = routes.iter().map(|r| self.row(r.0, &r.1)).collect();
        self.lp.append(&rows);
        self.routes.extend(routes);
    }

    /// Drops the walks that are no routes, as they would hold the prices down.
    fn only_routes(&mut self) {
        let t = self.t;
        self.routes.retain(|(k, r)| t.graphs[*k].allows(r, t.pairs));
        // The simplex keeps tight rows, so it starts afresh.
        self.build();
    }

    /// Routes that no longer matter leave once there are many.
    fn trim(&mut self) {
        let most = 6 * self.t.n + 1500;
        if self.routes.len() <= most {
            return;
        }
        let x = self.lp.values();
        let mut slack: Vec<(f64, usize)> = self.routes.iter().enumerate().map(|(i, r)| {
            let (row, _, cost) = self.row(r.0, &r.1);
            (cost - row.iter().map(|&(j, a)| a * x[j]).sum::<f64>(), i)
        }).collect();
        slack.sort_unstable_by(|a, b| a.0.total_cmp(&b.0));
        let mut keep = vec![false; self.routes.len()];
        slack[..most * 2 / 3].iter().for_each(|s| keep[s.1] = true);
        let kept = self.lp.retain_rows(&keep);
        let mut i = 0;
        self.routes.retain(|_| (kept[i], i += 1).0);
    }

    /// Routes of the relaxed solution with their use.
    fn support(&self) -> Vec<(f64, &[u32])> {
        self.routes.iter().zip(self.lp.prices()).map(|(r, y)| (y.abs(), &r.1[..])).filter(|r| r.0 > 1e-7).collect()
    }

    /// Integer prices after a common factor.
    fn whole(&self, at: &[f64], share: f64) -> Whole {
        let (n, kinds) = (self.t.n, self.t.graphs.len());
        let get = |j: usize| at.get(j).copied().unwrap_or(0.0);
        let round = |v: f64| (v * share * self.money * SCALE as f64).floor() as i64;
        let mut pi = vec![0];
        pi.extend((0..n).map(|j| {
            let p = round(get(j)).max(0);
            self.t.prize[j + 1].map_or(p, |most| p.min(most * SCALE))
        }));
        let fleet = (0..kinds).map(|k| round(get(n + k)).max(0)).collect();
        // A triple lowers the price of a route, so its price goes up, or known routes seem too cheap again.
        let up = |v: f64| (v * share * self.money * SCALE as f64 - 1e-6).ceil() as i64;
        let cut: Vec<i64> = self.cuts.iter().enumerate().map(|(i, c)| if c.need == 0 { up(get(n + kinds + i)) } else { round(get(n + kinds + i)) }.max(0)).collect();
        let w = n + 1;
        let (mut fine, mut member, mut triple) = (Vec::new(), vec![0u64; w], Vec::new());
        for (c, &y) in self.cuts.iter().zip(&cut).filter(|c| *c.1 > 0) {
            if c.need == 0 {
                c.set.iter().for_each(|&a| member[a as usize] |= 1 << triple.len());
                triple.push(y);
                continue;
            }
            fine.resize(w * w, 0);
            for a in 0..w {
                for (e, &inside) in fine[a * w..][..w].iter_mut().zip(&c.inside) {
                    *e += if inside != c.inside[a] { y } else { 0 };
                }
            }
        }
        Whole { pi, fleet, cut, fine, member, triple }
    }

    fn value(&self, at: &Whole) -> i64 {
        self.sums(at) - self.t.graphs.iter().zip(&at.fleet).map(|(g, y)| g.vehicles * y).sum::<i64>()
    }

    /// The same without the fleet.
    fn sums(&self, at: &Whole) -> i64 {
        at.pi.iter().sum::<i64>() + self.cuts.iter().zip(&at.cut).map(|(c, y)| c.gain() * y).sum::<i64>()
    }
}

/// First prices: the cost of every known route, divided among its customers by their way to the
/// depot and to their neighbours, on average over the routes.
fn shares(m: &Master, plan: &[(usize, Vec<u32>)]) -> Prices {
    let t = m.t;
    let (mut sum, mut count) = (vec![0.0; t.n], vec![0.0; t.n]);
    for (k, r) in plan {
        let g = &t.graphs[*k];
        let home = |c: u32| g.back[c as usize].map_or(0, |b| b.cost) as f64;
        let detour = |i: usize| {
            let before = if i == 0 { home(r[0]) } else { g.arcs[r[i - 1] as usize].iter().find(|a| a.to == r[i]).map_or(0.0, |a| a.cost as f64) };
            let after = r.get(i + 1).map_or(home(r[i]), |&c| g.arcs[r[i] as usize].iter().find(|a| a.to == c).map_or(0.0, |a| a.cost as f64));
            before + after
        };
        let weight: Vec<f64> = (0..r.len()).map(|i| detour(i) / 2.0 + 2.0 * home(r[i]) / r.len() as f64 + 1e-3).collect();
        let unit = m.cost(*k, r) as f64 / m.money / weight.iter().sum::<f64>();
        for (&c, v) in r.iter().zip(&weight) {
            sum[c as usize - 1] += unit * v;
            count[c as usize - 1] += 1.0;
        }
    }
    let mut at: Prices = sum.iter().zip(&count).enumerate().map(|(j, (s, k))| (s / f64::max(*k, 1.0)).min(m.most(j))).collect();
    // A customer left out is worth its prize.
    (0..t.n).filter(|&j| count[j] == 0.0).for_each(|j| at[j] = m.most(j).min(USUAL));
    at.resize(m.width(), 0.0);
    at
}

struct Round {
    /// Least reduced cost by kind.
    least: Vec<i64>,
    routes: Vec<(usize, i64, Vec<u32>)>,
    labels: usize,
    work: usize,
    complete: bool,
}

/// Prices all kinds. `None` when the time is over before anything is proved.
fn price(m: &Master, pricer: &mut Pricer, at: &Whole, mode: Mode, most: usize, clock: &Clock) -> Option<Round> {
    let mut out = Round { least: Vec::new(), routes: Vec::new(), labels: 0, work: 0, complete: true };
    let kinds = m.t.graphs.len();
    for k in 0..kinds {
        let limit = if mode == Mode::Quick { WORK / 4 } else { WORK.saturating_sub(out.work) / (kinds - k) };
        let found = pricer.run(k, at, SCALE, mode, most.div_ceil(kinds).max(most.min(30)), limit, clock)?;
        out.least.push(found.least);
        out.labels += found.labels;
        out.work += found.work;
        out.complete &= found.complete;
        out.routes.extend(found.routes.into_iter().map(|(c, r)| (k, c, r)));
    }
    Some(out)
}

/// The best prices that a pricing has confirmed, with the neighbours it used.
struct Proof {
    value: i64,
    at: Whole,
    near: Vec<Vec<u32>>,
    loaded: bool,
}

struct Search<'a, 'b> {
    m: Master<'a>,
    pricer: Pricer<'a>,
    clock: &'b Clock,
    walks: bool,
    size: usize,
    proof: Option<Proof>,
    exact: usize,
    labels: usize,
    work: usize,
    slowest: f64,
    spent: f64,
}

impl Search<'_, '_> {
    /// Pricing with a proof. Every round gives a bound, as a fleet price may absorb what a route is
    /// short of. After too much work the next round has smaller neighbourhoods.
    fn exact(&mut self, at: &Whole, most: usize) -> Option<Round> {
        let begin = self.clock.elapsed();
        let mode = if self.walks { Mode::Walks } else { Mode::Full };
        let round = price(&self.m, &mut self.pricer, at, mode, most, self.clock)?;
        let took = self.clock.elapsed() - begin;
        (self.slowest, self.spent) = (self.slowest.max(took), self.spent + took);
        (self.exact, self.labels, self.work) = (self.exact + 1, self.labels.max(round.labels), self.work.max(round.work));
        let mut paid = at.clone();
        paid.fleet.iter_mut().zip(&round.least).for_each(|(y, l)| *y -= l);
        let value = self.m.value(&paid);
        if self.proof.as_ref().is_none_or(|p| value > p.value) {
            // Walks are priced without any memory.
            let near = if self.walks { vec![Vec::new(); self.m.t.n + 1] } else { self.pricer.memory.near.clone() };
            self.proof = Some(Proof { value, at: paid, near, loaded: self.pricer.loaded && !self.walks });
        }
        if !round.complete && self.size + 1 < SIZES.len() {
            self.size += 1;
            let (near, loaded) = SIZES[self.size];
            self.pricer.shrink(near);
            self.pricer.loaded = loaded;
        }
        Some(round)
    }

    /// Bound of a complete pricing with the fleet of the LP.
    fn estimate(&self, at: &Whole, round: &Round) -> f64 {
        let paid: i64 = self.m.fleet.iter().zip(&at.fleet).zip(&round.least).map(|((k, y), l)| k * (y - l)).sum();
        (self.m.sums(at) - paid) as f64
    }

    /// Lowers the prices of the customers on routes that cost less than their price, until there is
    /// none or little is left to gain. Every third time, and in the second half, all prices shrink by
    /// the worst ratio instead (Farley 1990).
    fn prove(&mut self, center: &[f64], clock: &Clock) {
        let mut at = center.to_vec();
        at.resize(self.m.width(), 0.0);
        let half = clock.slice(0.5);
        for i in 1.. {
            if clock.over() {
                break;
            }
            let whole = self.m.whole(&at, 1.0);
            let hope = self.m.value(&whole) as f64;
            if self.proof.as_ref().is_some_and(|p| p.value as f64 >= hope * (1.0 - 1e-5)) {
                break;
            }
            let Some(round) = self.exact(&whole, self.m.t.n + 60) else { break };
            if round.routes.is_empty() {
                break;
            }
            if i % 3 == 0 || half.over() {
                let worst = round.routes.iter().map(|(k, cost, r)| {
                    let full = (SCALE * self.m.cost(*k, r)) as f64;
                    full / (full - *cost as f64)
                }).fold(1.0, f64::min);
                at.iter_mut().for_each(|v| *v *= worst * (1.0 - 1e-7));
                continue;
            }
            for (k, _, r) in &round.routes {
                let (row, _, full) = self.m.row(*k, r);
                let short = row.iter().map(|&(j, a)| a * at[j]).sum::<f64>() - full;
                let paid: f64 = r.iter().map(|&c| at[c as usize - 1]).sum();
                if short > 0.0 && paid > 0.0 {
                    // Slightly more than needed, so that the next routes in line are paid for as well.
                    let factor = (1.0 - 1.05 * short / paid).max(0.0);
                    let mut seen = r.clone();
                    seen.sort_unstable();
                    seen.dedup();
                    seen.iter().for_each(|&c| at[c as usize - 1] *= factor);
                }
            }
        }
    }

    /// Goes on with routes in place of walks.
    fn climb(&mut self, center: &[f64]) {
        self.prove(center, &self.clock.slice(0.2));
        self.walks = false;
        self.m.only_routes();
    }

    /// Lowers the prices around every route that costs less than its price, in proportion.
    fn settle(&mut self, mut at: Prices) -> Option<(f64, Prices)> {
        let n = self.m.t.n;
        let mut best: Option<(f64, Prices)> = None;
        let clock = self.clock.slice(0.3);
        for round in 0..30 {
            let whole = self.m.whole(&at, 1.0);
            let Some(found) = self.exact(&whole, n + 60) else { break };
            let value = self.estimate(&whole, &found);
            if best.as_ref().is_none_or(|b| value > b.0) {
                best = Some((value, at.clone()));
            }
            if found.routes.is_empty() || clock.over() {
                break;
            }
            let ease = 1.0 - 0.001 * f64::from(round);
            for (k, _, r) in &found.routes {
                let full = self.m.cost(*k, r) as f64 / self.m.money;
                let price: f64 = r.iter().map(|&c| at[c as usize - 1]).sum();
                if price > full {
                    r.iter().for_each(|&c| at[c as usize - 1] *= (full / price * ease).max(0.0));
                }
            }
        }
        best
    }
}

/// Whether the tables are small enough for this many customers and the checker.
pub fn fits(n: usize, graphs: &[Graph]) -> bool {
    (2..=LIMIT).contains(&n) && graphs.iter().map(Graph::work).sum::<usize>() <= MOST_WORK
}

pub fn ascend(t: &Task, clock: &Clock) -> Option<Bound> {
    let n = t.n;
    if t.cost <= 0 || !fits(n, t.graphs) {
        return None;
    }
    let begin = clock.elapsed();
    let end = clock.limit();
    let mut routes = t.plan.clone();
    let mut seen: std::collections::HashSet<(usize, Vec<u32>)> = routes.iter().cloned().collect();
    routes.extend(t.pool.iter().rev().take(3 * n + 1000).filter(|r| seen.insert((*r).clone())).cloned());
    let mut sets = Vec::new();
    if !t.loads.is_empty() {
        let all: Vec<u32> = (1..=n as u32).filter(|&c| t.prize[c as usize].is_none()).collect();
        let need = cuts::need(t, &all);
        if need > 0 {
            sets.push(Cut::new(n, all, need));
        }
    }
    let m = Master::new(t, routes, sets);
    let first = shares(&m, &t.plan);
    let pricer = Pricer::new(n, t.graphs, t.near.iter().map(|l| l.iter().copied().take(SIZES[0].0).collect()).collect(), t.pairs);
    let mut s = Search { m, pricer, clock, walks: true, size: 0, proof: None, exact: 0, labels: 0, work: 0, slowest: 0.0, spent: 0.0 };
    let (mut value, mut center) = s.settle(first)?;
    let climb = clock.slice(WALKS);
    let (mut walked, mut stuck, mut pace) = (0.0f64, false, Vec::new());
    let (mut rounds, mut since, mut flat, mut tries) = (0usize, 0usize, 0, 0);
    let (mut stage, mut lp, mut width) = (0.0f64, 0.0f64, WIDTH);
    let mut quick = false;
    while clock.left() > 5.0 * s.slowest + 0.03 * (end - clock.elapsed()).max(0.0) {
        rounds += 1;
        let t0 = clock.elapsed();
        center.resize(s.m.width(), 0.0);
        let reach = width * USUAL;
        // A fleet price outside the box can pay for any route, so the LP always has a solution.
        let boxed = |j: usize| j < n || j >= n + t.graphs.len();
        for (j, &c) in center.iter().enumerate().filter(|c| boxed(c.0)) {
            s.m.lp.set_bounds(j, (c - reach).max(0.0), (c + reach).min(s.m.most(j)));
        }
        if s.m.lp.solve(clock, usize::MAX) != Status::Optimal {
            break;
        }
        let now = s.m.lp.values();
        let top = -s.m.lp.objective() * s.m.money;
        let whole = s.m.whole(&now, 1.0);
        lp += clock.elapsed() - t0;
        let round = if quick { price(&s.m, &mut s.pricer, &whole, Mode::Quick, n + 60, clock) } else { s.exact(&whole, n + 60) };
        let Some(round) = round else { break };
        if !quick && !round.complete && round.routes.is_empty() {
            // Nothing found and nothing excluded, at the smallest neighbourhoods for the second time.
            if stuck {
                break;
            }
            stuck = s.size + 1 == SIZES.len();
            continue;
        }
        let clean = !quick && round.routes.is_empty();
        if !quick {
            let estimate = s.estimate(&whole, &round);
            let edge = now.iter().zip(&center).enumerate()
                .any(|(j, (a, c))| boxed(j) && (a - c).abs() > reach * (1.0 - 1e-9) && *a < s.m.most(j) * (1.0 - 1e-9));
            if estimate > value || clean {
                (value, center) = (estimate, now);
                if edge {
                    width *= if clean { 4.0 } else { 1.2 };
                }
                tries = 0;
            } else {
                tries += 1;
                if tries >= FAILS {
                    width *= 0.5;
                    tries = 0;
                }
            }
            if clean && edge {
                quick = !s.walks;
                continue;
            }
            // Walks end once the prices no longer rise by much.
            pace.push(value);
            let slow = pace.len() > PACE && value < pace[pace.len() - 1 - PACE] * 1.002;
            if s.walks && (climb.over() || slow) {
                (walked, stage, quick) = (value / SCALE as f64, 0.0, true);
                s.climb(&center);
                continue;
            }
        }
        if !round.routes.is_empty() {
            s.m.trim();
            s.m.add_routes(round.routes.into_iter().map(|(k, _, r)| (k, r)).collect());
            // An exact round now and then moves the box.
            since = if quick { since + 1 } else { 0 };
            quick = !s.walks && (since < EVERY || s.spent > 0.4 * (clock.elapsed() - begin));
            continue;
        }
        if quick {
            quick = false;
            continue;
        }
        // No route is missing: cuts, or the end.
        if s.m.all_vehicles(&whole) {
            value = s.m.value(&whole) as f64;
            continue;
        }
        flat = if top > stage + 2e-4 * top { 0 } else { flat + 1 };
        stage = stage.max(top);
        if (top - 1e-6 * top).ceil() as i64 >= t.cost || !s.walks && flat > 6 {
            break;
        }
        let support = s.m.support();
        let count = |triple: bool| s.m.cuts.iter().filter(|c| (c.need == 0) == triple).count();
        let mut new = if t.loads.is_empty() || count(false) >= MOST_SETS { Vec::new() } else { cuts::sets(t, &support, &s.m.cuts) };
        if s.walks && (new.is_empty() || flat > 1) {
            (walked, stage, flat, quick) = (top, 0.0, 0, true);
            s.climb(&center);
            continue;
        }
        if new.len() < 3 && !s.walks {
            let room = MOST_TRIPLES.saturating_sub(count(true)).min(TRIPLES_A_ROUND);
            new.extend(cuts::triples(t, &support, &s.m.cuts, room));
        }
        if new.is_empty() {
            break;
        }
        s.m.add_cuts(new);
        quick = !s.walks;
    }
    s.prove(&center, clock);
    let stats = json!({"rounds": rounds, "exact": s.exact, "labels": s.labels, "work": s.work, "neighbours": SIZES[s.size].0, "loads": SIZES[s.size].1,
        "sets": s.m.cuts.iter().filter(|c| c.need > 0).count(), "triples": s.m.cuts.iter().filter(|c| c.need == 0).count(),
        "routes": s.m.routes.len(), "seconds": clock.elapsed() - begin, "master_seconds": lp, "exact_seconds": s.spent, "converged": stage, "walks": walked, "width": t.graphs[0].width});
    let proof = s.proof.filter(|p| p.value > 0)?;
    let list = |triple: bool| s.m.cuts.iter().zip(&proof.at.cut).filter(|(c, y)| **y > 0 && (c.need == 0) == triple)
        .map(|(c, y)| (c.set.clone(), *y)).collect::<Vec<_>>();
    Some(Bound {
        value: proof.value.div_euclid(SCALE) + i64::from(proof.value.rem_euclid(SCALE) > 0),
        sets: list(false), triples: list(true), near: proof.near, loaded: proof.loaded, prices: proof.at, width: t.graphs.iter().map(|g| g.width).collect(), scale: SCALE, stats,
    })
}
