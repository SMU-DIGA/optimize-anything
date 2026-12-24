//! Lower bound by column generation over ng-routes with rounded capacity cuts, the root of the
//! branch-cut-and-price methods (Fukasawa et al. 2006; Baldacci, Mingozzi, Roberti 2011;
//! Pecin, Pessoa, Poggi, Uchoa 2017).
//!
//! The master problem is solved by its dual: a route is a row, a cut a column, so new routes keep
//! the dual simplex warm. The first prices divide the cost of known plans among the customers and
//! are lowered around every route that they overpay, which takes a second and gives a proven bound.
//! From there on they stay in a box around the best ones so far (Marsten, Hogan, Blankenship
//! 1975), because with long routes they jump about otherwise. The last prices are integers for costs
//! multiplied by `SCALE`, and exact pricing has shown that no ng-route has a negative reduced cost
//! under them. The checker repeats that proof.
//!
//! Next come subset-row cuts of limited memory (`charged.rs`). As soon as the gap to the best plan is
//! small enough, all routes that a better plan could use are listed, and `pool.rs` decides among them.
//! Where cuts no longer help, the plans split by how often their routes cross the border of a customer
//! set (Lysgaard, Letchford, Eglese 2004), and each half goes through the same steps.
use super::{bound, charged::{Charges, List, MOST_LISTED, MOST_TRIPLES}, pool::Pool, price::{Found, Pricer}, Best, Problem};
use crate::mip::simplex::{Simplex, Sparse, Status};
use crate::util::Clock;
use serde_json::{json, Value};

/// The pricing tables are quadratic in the number of customers.
pub const LIMIT: usize = 1000;
const INF: f64 = f64::INFINITY;
const SCALE: i64 = 1000;
const MOST_CUTS: usize = 700;
const TRIPLES_A_ROUND: usize = 30;
/// Partial routes in one pricing with triples. The checker sees them all.
const MOST_LABELS: usize = 1_000_000;
/// Partial routes in the search for all routes of a better plan.
const MOST_PATHS: usize = 500_000;
/// The same once no cut is left.
const LAST_PATHS: usize = 2_000_000;
/// Cuts taken over from the spanning tree relaxation, those of the highest price.
const FIRST_CUTS: usize = 40;
/// First size of the box around the best prices, in units of the average cost per customer.
const WIDTH: f64 = 0.05;
/// Exact rounds without a better estimate before the box shrinks.
const FAILS: usize = 2;
/// By how much `settle` lowers prices beyond what is needed, per round.
const EASE: f64 = 0.001;
const NEIGHBOURS: usize = 8;
/// Rounds of cuts that bring next to nothing.
const PATIENCE: usize = 8;
/// Sets with a trial before a branch.
const CANDIDATES: usize = 16;
/// Partial routes of all nodes together, so that the checker can repeat them.
const MOST_BURDEN: usize = 1_500_000;
/// Quick pricing rounds between two exact ones.
const EVERY: usize = 4;

#[derive(Clone, Copy, PartialEq)]
enum Kind {
    /// Routes cross the border of the set at least twice this often: a capacity cut or a branch.
    Least(i64),
    /// At most twice this often: the other branch.
    Most(i64),
    /// Second visits to three customers happen once in a plan at most.
    Triple,
}

#[derive(Clone)]
struct Cut {
    set: Vec<u32>,
    inside: Vec<bool>,
    kind: Kind,
    /// Customers that keep the count of a triple alive.
    memory: Vec<bool>,
    /// The place of a branch among those of its node.
    branch: Option<usize>,
}

struct Master<'a> {
    p: &'a Problem,
    cuts: Vec<Cut>,
    routes: Vec<Vec<u32>>,
    lp: Simplex,
}

/// Prices of the customers and of the cuts.
#[derive(Clone)]
struct Prices {
    pi: Vec<f64>,
    cut: Vec<f64>,
}

impl Prices {
    fn at(&self, j: usize) -> f64 {
        self.pi.get(j).copied().unwrap_or_else(|| self.cut.get(j - self.pi.len()).copied().unwrap_or(0.0))
    }
}

impl Cut {
    fn new(n: usize, set: Vec<u32>, kind: Kind) -> Self {
        let mut inside = vec![false; n + 1];
        set.iter().for_each(|&c| inside[c as usize] = true);
        Self { set, inside, kind, memory: Vec::new(), branch: None }
    }
    fn capacity(p: &Problem, set: Vec<u32>) -> Self {
        let need = -(-set.iter().map(|&c| p.demand[c as usize]).sum::<i64>()).div_euclid(p.capacity);
        Self::new(p.n, set, Kind::Least(need))
    }
    /// What a unit of the cut's price is worth to the bound.
    fn gain(&self) -> i64 {
        match self.kind {
            Kind::Least(k) => 2 * k,
            Kind::Most(k) => -2 * k,
            Kind::Triple => -1,
        }
    }
    /// What it adds to the price of a route.
    fn uses(&self, route: &[u32]) -> i64 {
        match self.kind {
            Kind::Least(_) => self.crossings(route),
            Kind::Most(_) => -self.crossings(route),
            Kind::Triple => {
                let (mut open, mut count) = (false, 0);
                for &c in route {
                    open &= self.memory[c as usize];
                    if self.inside[c as usize] {
                        count += i64::from(open);
                        open = !open;
                    }
                }
                -count
            }
        }
    }
    fn crossings(&self, route: &[u32]) -> i64 {
        let (mut last, mut k) = (false, 0);
        for &c in route {
            let now = self.inside[c as usize];
            k += i64::from(now != last);
            last = now;
        }
        k + i64::from(last)
    }
    fn triple(&self) -> bool {
        self.kind == Kind::Triple
    }
}

impl<'a> Master<'a> {
    fn new(p: &'a Problem, routes: Vec<Vec<u32>>, cuts: Vec<Cut>) -> Self {
        let mut m = Master { p, cuts, routes, lp: Simplex::new(Sparse::from_lists([].iter()), &[], &[], &[], &[], &[]) };
        m.build();
        m
    }

    fn row(&self, route: &[u32]) -> (Vec<(usize, f64)>, f64, f64) {
        let mut sorted = route.to_vec();
        sorted.sort_unstable();
        let mut row: Vec<(usize, f64)> = Vec::with_capacity(route.len() + 8);
        for c in sorted {
            match row.last_mut() {
                Some(l) if l.0 == c as usize - 1 => l.1 += 1.0,
                _ => row.push((c as usize - 1, 1.0)),
            }
        }
        let n = self.p.n;
        row.extend(self.cuts.iter().enumerate().map(|(i, c)| (n + i, c.uses(route) as f64)).filter(|e| e.1 != 0.0));
        (row, -INF, self.p.route_cost(route) as f64)
    }

    /// The dual master: greatest value of the prices such that no known route costs less than its price.
    /// Prices below zero could only help where a detour saves distance.
    fn build(&mut self) {
        let n = self.p.n;
        let rows: Vec<_> = self.routes.iter().map(|r| self.row(r)).collect();
        let mut cost = vec![-1.0; n];
        cost.extend(self.cuts.iter().map(|c| -c.gain() as f64));
        let far = 4.0 * (0..=n).map(|c| self.p.d(0, c)).max().unwrap_or(1).max(1) as f64;
        let lo = vec![0.0; cost.len()];
        let hi = vec![2.0 * far; cost.len()];
        let above: Vec<f64> = rows.iter().map(|r| r.2).collect();
        self.lp = Simplex::new(Sparse::from_lists(rows.iter().map(|r| &r.0)), &cost, &lo, &hi, &vec![-INF; rows.len()], &above);
    }

    fn add_cuts(&mut self, cuts: Vec<Cut>) {
        let (n, count) = (self.p.n + self.cuts.len(), cuts.len());
        let basis = self.lp.basis().widened(n, count);
        self.cuts.extend(cuts);
        self.build();
        self.lp.set_basis(&basis);
    }

    /// Drops triples that have no price, here or in `others`. Returns what was kept.
    fn drop_idle(&mut self, others: &[&Prices]) -> Vec<bool> {
        let (n, x, basis) = (self.p.n, self.lp.values(), self.lp.basis());
        let keep: Vec<bool> = self.cuts.iter().enumerate().map(|(i, c)| {
            !c.triple() || x[n + i] > 1e-7 || !basis.rests(n + i) || others.iter().any(|o| o.cut.get(i).is_some_and(|&y| y > 0.0))
        }).collect();
        if keep.contains(&false) {
            let all: Vec<bool> = std::iter::repeat_n(true, n).chain(keep.iter().copied()).collect();
            let mut i = 0;
            self.cuts.retain(|_| (keep[i], i += 1).0);
            self.build();
            self.lp.set_basis(&basis.narrowed(&all));
        }
        keep
    }

    fn add_routes(&mut self, routes: Vec<Vec<u32>>) {
        let rows: Vec<_> = routes.iter().map(|r| self.row(r)).collect();
        self.lp.append(&rows);
        self.routes.extend(routes);
    }

    fn prices(&self) -> Prices {
        let x = self.lp.values();
        Prices { pi: x[..self.p.n].to_vec(), cut: x[self.p.n..].to_vec() }
    }

    /// Routes that no longer matter leave once there are many.
    fn trim(&mut self) {
        let most = 6 * self.p.n + 1000;
        if self.routes.len() <= most {
            return;
        }
        let x = self.lp.values();
        let mut slack: Vec<(f64, usize)> = (0..self.routes.len())
            .map(|i| {
                let (row, _, cost) = self.row(&self.routes[i]);
                (cost - row.iter().map(|&(j, a)| a * x[j]).sum::<f64>(), i)
            })
            .collect();
        slack.sort_unstable_by(|a, b| a.0.total_cmp(&b.0));
        let mut keep = vec![false; self.routes.len()];
        slack[..most * 2 / 3].iter().for_each(|s| keep[s.1] = true);
        let kept = self.lp.retain_rows(&keep);
        let mut i = 0;
        self.routes.retain(|_| (kept[i], i += 1).0);
    }

    /// Routes of the relaxed solution with their use.
    fn support(&self) -> Vec<(&[u32], f64)> {
        self.routes.iter().zip(self.lp.prices()).map(|(r, y)| (&r[..], y.abs())).filter(|e| e.1 > 1e-7).collect()
    }
}

/// Use of every edge by routes, by lower node.
fn links<'r>(p: &Problem, support: impl Iterator<Item = (&'r [u32], f64)>) -> Vec<Vec<(u32, f64)>> {
    let w = p.n + 1;
    let mut x = vec![0.0; w * w];
    for (route, y) in support {
        let mut last = 0;
        for c in route.iter().map(|&c| c as usize).chain([0]) {
            x[last * w + c] += y;
            x[c * w + last] += y;
            last = c;
        }
    }
    (0..w).map(|a| (0..w).filter(|&b| x[a * w + b] > 1e-6).map(|b| (b as u32, x[a * w + b])).collect()).collect()
}

/// Sets that too few routes of a relaxed solution serve, worst first.
pub fn crowded<'r>(p: &Problem, support: impl Iterator<Item = (&'r [u32], f64)>) -> Vec<Vec<u32>> {
    separate(p, &links(p, support), &[]).into_iter().map(|c| c.set).collect()
}

/// Triples of which the routes serve more than one pair, with the memory that this needs. A known
/// triple gets more memory. The second value tells whether one did.
fn triples(n: usize, support: &[(&[u32], f64)], known: &mut [Cut], most: usize, room: usize) -> (Vec<Cut>, bool) {
    let w = n + 1;
    // Weight of the routes with both customers.
    let mut both = vec![0.0f64; w * w];
    let mut on: Vec<Vec<u32>> = vec![Vec::new(); w];
    for (i, (route, y)) in support.iter().enumerate() {
        let mut set = route.to_vec();
        set.sort_unstable();
        set.dedup();
        for (k, &a) in set.iter().enumerate() {
            set[k + 1..].iter().for_each(|&b| both[a as usize * w + b as usize] += y);
        }
        set.iter().for_each(|&c| on[c as usize].push(i as u32));
    }
    let mut found: Vec<(f64, [u32; 3])> = Vec::new();
    for a in 1..w {
        let partners: Vec<usize> = (a + 1..w).filter(|&b| both[a * w + b] > 0.0).collect();
        for (i, &b) in partners.iter().enumerate() {
            for &c in &partners[i + 1..] {
                let sum = both[a * w + b] + both[a * w + c] + both[b * w + c];
                if sum <= 1.01 {
                    continue;
                }
                let all: f64 = on[a].iter().filter(|r| on[b].binary_search(r).is_ok() && on[c].binary_search(r).is_ok()).map(|&r| support[r as usize].1).sum();
                if sum - 2.0 * all > 1.01 {
                    found.push((sum - 2.0 * all, [a as u32, b as u32, c as u32]));
                }
            }
        }
    }
    found.sort_by(|a, b| b.0.total_cmp(&a.0).then(a.1.cmp(&b.1)));
    let (mut out, mut grown, mut count) = (Vec::new(), false, 0);
    let mut hits = vec![0u8; w];
    for (_, set) in found {
        if count >= most {
            break;
        }
        if set.iter().any(|&c| hits[c as usize] >= 4) {
            continue;
        }
        // Everything between the visits that a pair counts, the shorter way when there is a choice.
        let mut memory = vec![false; w];
        set.iter().for_each(|&c| memory[c as usize] = true);
        for r in on[set[0] as usize].iter().chain(&on[set[1] as usize]) {
            let route = support[*r as usize].0;
            let at: Vec<usize> = (0..route.len()).filter(|&i| set.contains(&route[i])).collect();
            let mut mark = |a: usize, b: usize| route[at[a]..at[b]].iter().for_each(|&c| memory[c as usize] = true);
            if at.len() == 3 {
                if at[1] - at[0] <= at[2] - at[1] { mark(0, 1) } else { mark(1, 2) }
            } else {
                (0..at.len() / 2).for_each(|i| mark(2 * i, 2 * i + 1));
            }
        }
        if let Some(c) = known.iter_mut().find(|c| c.triple() && c.set == set) {
            if (1..w).all(|i| c.memory[i] || !memory[i]) {
                continue;
            }
            c.memory.iter_mut().zip(&memory).for_each(|(a, &b)| *a |= b);
            grown = true;
        } else if out.len() == room {
            continue;
        } else {
            out.push(Cut { memory, ..Cut::new(n, set.to_vec(), Kind::Triple) });
        }
        count += 1;
        set.iter().for_each(|&c| hits[c as usize] += 1);
    }
    (out, grown)
}

/// Sets of customers that too few edges leave: parts that hang together, and greedy growth from every
/// customer, which adds the one with the strongest links (Augerat et al. 1998).
fn separate(p: &Problem, next: &[Vec<(u32, f64)>], known: &[Cut]) -> Vec<Cut> {
    let n = p.n;
    let mut found: Vec<(f64, Vec<u32>)> = Vec::new();
    let mut offer = |set: &[u32], leaving: f64, load: i64| {
        let need = 2.0 * -(-load).div_euclid(p.capacity) as f64;
        if need - leaving > 0.02 {
            let mut set = set.to_vec();
            set.sort_unstable();
            found.push((need - leaving, set));
        }
    };
    let mut link = vec![0.0f64; n + 1];
    let mut inside = vec![false; n + 1];
    for s in 1..=n {
        // The second start keeps away from the strongest partner of the first customer.
        let partner = next[s].iter().filter(|e| e.0 > 0).max_by(|a, b| a.1.total_cmp(&b.1)).map(|e| e.0);
        for avoid in [None, partner] {
            let (mut set, mut border): (Vec<u32>, Vec<u32>) = (Vec::new(), Vec::new());
            let (mut leaving, mut load, mut c) = (0.0, 0i64, s);
            while set.len() < n - 1 {
                inside[c] = true;
                leaving += 2.0 - 2.0 * link[c];
                load += p.demand[c];
                set.push(c as u32);
                border.retain(|&b| b as usize != c);
                for &(b, x) in next[c].iter().filter(|e| e.0 > 0) {
                    if link[b as usize] == 0.0 && !inside[b as usize] {
                        border.push(b);
                    }
                    link[b as usize] += x;
                }
                offer(&set, leaving, load);
                // The strongest link first, then the customer that fills the last vehicle best.
                let room = |c: u32| (-(load + p.demand[c as usize])).rem_euclid(p.capacity);
                let best = border.iter().copied().filter(|&b| Some(b) != avoid || set.len() > 3).max_by(|&a, &b| {
                    link[a as usize].total_cmp(&link[b as usize]).then(room(b).cmp(&room(a)))
                });
                let Some(b) = best else { break };
                c = b as usize;
            }
            for &c in set.iter().chain(&border) {
                (link[c as usize], inside[c as usize]) = (0.0, false);
            }
        }
    }
    found.sort_by(|a, b| b.0.total_cmp(&a.0).then(a.1.len().cmp(&b.1.len())));
    let mut out: Vec<Cut> = Vec::new();
    let mut hits = vec![0u8; n + 1];
    for (_, set) in found {
        if out.len() >= 30 {
            break;
        }
        if set.iter().all(|&c| hits[c as usize] >= 4) || known.iter().chain(&out).any(|c| matches!(c.kind, Kind::Least(_)) && c.branch.is_none() && c.set == set) {
            continue;
        }
        set.iter().for_each(|&c| hits[c as usize] = hits[c as usize].saturating_add(1));
        out.push(Cut::capacity(p, set));
    }
    out
}

/// Integer prices with the reduced costs they give.
struct Whole {
    pi: Vec<i64>,
    cut: Vec<i64>,
    edge: Vec<i64>,
    charges: Charges,
}

impl Whole {
    fn new(p: &Problem, cuts: &[Cut], prices: &Prices, share: f64) -> Self {
        let w = p.n + 1;
        let round = |v: f64| (v * share * SCALE as f64).floor() as i64;
        let mut pi = vec![0];
        pi.extend(prices.pi.iter().map(|&v| round(v)));
        // Prices that a route pays go up, all others down. Else known routes seem too cheap again.
        let up = |v: f64| (v * share * SCALE as f64 - 1e-6).ceil() as i64;
        let mut cut: Vec<i64> = cuts.iter().zip(&prices.cut).map(|(c, &v)| if matches!(c.kind, Kind::Least(_)) { round(v) } else { up(v) }.max(0)).collect();
        let mut edge: Vec<i64> = p.matrix.iter().map(|&d| SCALE * i64::from(d)).collect();
        let mut charges = Charges::new(p.n);
        for (c, y) in cuts.iter().zip(&mut cut).filter(|c| *c.1 > 0) {
            let fee = match c.kind {
                Kind::Least(_) => *y,
                Kind::Most(_) => -*y,
                Kind::Triple => {
                    charges.add(&c.inside, &c.memory, *y);
                    continue;
                }
            };
            for a in 0..w {
                for (e, &inside) in edge[a * w..][..w].iter_mut().zip(&c.inside) {
                    *e -= if inside != c.inside[a] { fee } else { 0 };
                }
            }
        }
        Self { pi, cut, edge, charges }
    }
    fn value(&self, cuts: &[Cut]) -> i64 {
        self.pi.iter().sum::<i64>() + cuts.iter().zip(&self.cut).map(|(c, y)| c.gain() * y).sum::<i64>()
    }
}

/// Routes that cost less than their price.
fn price(pricer: &mut Pricer, at: &Whole, quick: bool, most: usize, clock: &Clock) -> Option<Found> {
    if at.charges.price.is_empty() {
        pricer.run(&at.edge, &at.pi, quick, most, clock)
    } else {
        pricer.run_charged(&at.edge, &at.pi, &at.charges, quick, most, MOST_LABELS, clock)
    }
}

/// First prices: the cost of every known route, divided among its customers by their share of the
/// load and way to the depot and by the distance to their nearest neighbours, on average.
fn shares(p: &Problem, best: &Best) -> Prices {
    let n = p.n;
    let near = p.nearest(2);
    let weight = |c: usize| {
        let close = near[c].iter().map(|&b| p.d(c, b as usize)).sum::<i64>() as f64 / 2.0;
        2.0 * p.d(0, c) as f64 * p.demand[c] as f64 / p.capacity as f64 + close + 1e-3
    };
    let (mut sum, mut count) = (vec![0.0; n], vec![0.0; n]);
    for r in best.routes.iter().chain(&best.pool) {
        let unit = p.route_cost(r) as f64 / r.iter().map(|&c| weight(c as usize)).sum::<f64>();
        for &c in r {
            sum[c as usize - 1] += unit * weight(c as usize);
            count[c as usize - 1] += 1.0;
        }
    }
    Prices { pi: sum.iter().zip(&count).map(|(s, k)| s / k).collect(), cut: Vec::new() }
}

/// Lowers the prices around every route that costs less than its price, in proportion, until there is none.
fn settle(p: &Problem, cuts: &[Cut], pricer: &mut Pricer, mut at: Prices, clock: &Clock) -> Option<(f64, Prices)> {
    let mut quick = true;
    let half = clock.slice(0.5);
    for round in 0.. {
        let whole = Whole::new(p, cuts, &at, 1.0);
        let found = price(pricer, &whole, quick, p.n + 60, clock)?;
        if found.routes.is_empty() {
            if !quick {
                return Some((whole.value(cuts) as f64 / SCALE as f64, at));
            }
            quick = false;
            continue;
        }
        let mut worst = 1.0f64;
        // A little more than needed ends the search for the last routes.
        let ease = 1.0 - EASE * f64::from(round);
        for (cost, r) in &found.routes {
            let full = p.route_cost(r) as f64;
            worst = worst.min(full / (full - *cost as f64 / SCALE as f64));
            // Visits alone. Prices of cuts only fall with the uniform step below.
            let price: f64 = r.iter().map(|&c| at.pi[c as usize - 1]).sum();
            if price > full {
                r.iter().for_each(|&c| at.pi[c as usize - 1] *= full / price * ease);
            }
        }
        if half.over() || at.cut.iter().any(|&y| y > 0.0) {
            at.pi.iter_mut().chain(&mut at.cut).for_each(|v| *v *= worst * (1.0 - 1e-6));
        }
    }
    None
}

/// Bound with evidence, and how it came about.
pub struct Bound {
    pub value: i64,
    pub evidence: Value,
    pub stats: Value,
}

/// A part of the plans, with what is known about its relaxation.
struct Node {
    step: usize,
    cuts: Vec<Cut>,
    routes: Vec<Vec<u32>>,
    /// Best estimate and its prices.
    center: (f64, Prices),
    /// Best prices that no route undercuts, and their value times `SCALE`.
    proved: Option<(i64, Prices)>,
    /// Routes of the last relaxed solution.
    support: Vec<(Vec<u32>, f64)>,
}

/// A node of the evidence: branches on a set and a number of routes, or evidence of its own.
struct Step {
    value: i64,
    evidence: Value,
    next: Option<(Vec<u32>, i64, usize)>,
}

struct Search<'a, 'b> {
    p: &'a Problem,
    best: &'b mut Best,
    pricer: Pricer<'a>,
    rounds: usize,
    exact: usize,
    labels: usize,
    /// Partial routes that the checker has to repeat for the finished nodes.
    burden: usize,
    lp: f64,
    spent: f64,
    lists: usize,
    pool: Value,
}

fn up(value: i64) -> i64 {
    value.div_euclid(SCALE) + i64::from(value.rem_euclid(SCALE) > 0)
}

impl Search<'_, '_> {
    /// A plan of this value or more is no better than the best one.
    fn goal(&self) -> i64 {
        (self.best.cost - 1) * SCALE
    }

    /// Column generation with cuts. Returns the value and evidence of the node when all of its routes
    /// could be listed, and leaves the node with its best prices otherwise.
    fn converge(&mut self, node: &mut Node, clock: &Clock) -> Option<(i64, Value)> {
        let (p, n) = (self.p, self.p.n);
        let mut m = Master::new(p, std::mem::take(&mut node.routes), std::mem::take(&mut node.cuts));
        let end = clock.limit();
        let (enter, spent) = (clock.elapsed(), self.spent);
        let vehicles = self.best.routes.len() as f64;
        let usual = self.best.cost as f64 / n as f64;
        let mut slowest = 0.0f64;
        let (mut quick, mut since, mut stage, mut flat) = (false, 0, 0.0f64, 0);
        let (mut width, mut tries) = (WIDTH, 0);
        let (mut strong, mut tried, mut last) = (m.cuts.iter().any(Cut::triple), f64::INFINITY, false);
        let mut result = None;
        let mut labels = 0;
        while clock.left() > 3.0 * slowest + 0.02 * (end - clock.elapsed()).max(0.0) {
            self.rounds += 1;
            let t0 = clock.elapsed();
            let (value, c) = &mut node.center;
            // The prices stay in a box around the best ones (Marsten, Hogan, Blankenship 1975).
            let reach = width * usual;
            for j in 0..n + m.cuts.len() {
                m.lp.set_bounds(j, (c.at(j) - reach).max(0.0), c.at(j) + reach);
            }
            if m.lp.solve(clock, usize::MAX) != Status::Optimal {
                break;
            }
            let now = m.prices();
            let top = -m.lp.objective();
            let whole = Whole::new(p, &m.cuts, &now, 1.0);
            let start = clock.elapsed();
            self.lp += start - t0;
            let Some(found) = price(&mut self.pricer, &whole, quick, n + 60, clock) else { break };
            let clean = !quick && found.routes.is_empty();
            if !quick {
                let took = clock.elapsed() - start;
                slowest = slowest.max(took);
                self.spent += took;
                self.exact += 1;
                labels = found.labels;
                self.labels = self.labels.max(labels);
                let sum = whole.value(&m.cuts);
                let estimate = (sum as f64 + vehicles * found.least as f64) / SCALE as f64;
                let edge = (0..n + m.cuts.len()).any(|j| (now.at(j) - c.at(j)).abs() > reach * (1.0 - 1e-9));
                if estimate > *value || clean {
                    (*value, *c) = (estimate, now.clone());
                    if clean && edge {
                        width *= 2.0;
                    }
                    tries = 0;
                } else {
                    tries += 1;
                    if tries >= FAILS {
                        width *= 0.5;
                        tries = 0;
                    }
                }
                if clean && node.proved.as_ref().is_none_or(|b| sum > b.0) {
                    node.proved = Some((sum, now));
                    if sum > (self.best.cost - 1) * SCALE {
                        break;
                    }
                }
                if clean && edge {
                    quick = true;
                    continue;
                }
            }
            if !found.routes.is_empty() {
                m.trim();
                m.add_routes(found.routes.into_iter().map(|r| r.1).collect());
                // An exact round now and then moves the box.
                since = if quick { since + 1 } else { 0 };
                quick = since < EVERY || self.spent - spent > 0.4 * (clock.elapsed() - enter);
                continue;
            }
            if quick {
                quick = false;
                continue;
            }
            // No route is missing: a list of all routes, cuts, or the end.
            flat = if top > stage + 2e-4 * top { 0 } else { flat + 1 };
            stage = stage.max(top);
            let support = m.support();
            node.support = support.iter().map(|e| (e.0.to_vec(), e.1)).collect();
            let mut cuts = separate(p, &links(p, support.iter().copied()), &m.cuts);
            strong |= cuts.len() < 3 || flat > 1;
            if strong {
                let gap = self.goal() - node.proved.as_ref().map_or(0, |b| b.0);
                if n <= MOST_LISTED && (last || gap as f64 <= 0.85 * tried) {
                    tried = gap as f64;
                    result = self.list(&m.cuts, node.proved.as_ref()?, if last { LAST_PATHS } else { MOST_PATHS }, clock);
                    if result.is_some() || last || clock.over() {
                        break;
                    }
                }
                {
                    let mut kept = vec![&mut node.center.1];
                    kept.extend(node.proved.as_mut().map(|b| &mut b.1));
                    let keep = m.drop_idle(&kept.iter().map(|k| &**k).collect::<Vec<_>>());
                    for k in kept {
                        let mut i = 0;
                        k.cut.retain(|_| (keep[i], i += 1).0);
                    }
                }
                let support: Vec<(&[u32], f64)> = node.support.iter().map(|e| (&e.0[..], e.1)).collect();
                let room = MOST_TRIPLES - m.cuts.iter().filter(|c| c.triple()).count();
                let (new, grown) = triples(n, &support, &mut m.cuts, TRIPLES_A_ROUND, room);
                cuts.extend(new);
                if cuts.is_empty() && !grown || flat > PATIENCE || m.cuts.len() >= MOST_CUTS {
                    // Another look at the list with more effort.
                    (last, quick) = (true, false);
                    continue;
                }
            } else if m.cuts.len() >= MOST_CUTS {
                break;
            }
            m.add_cuts(cuts);
            quick = true;
        }
        self.burden += labels;
        (node.routes, node.cuts) = (m.routes, m.cuts);
        result
    }

    /// Lists all routes that a better plan can use, unless there are more than `most` partial ones, and
    /// decides among them.
    fn list(&mut self, cuts: &[Cut], (value, at): &(i64, Prices), most: usize, clock: &Clock) -> Option<(i64, Value)> {
        let whole = Whole::new(self.p, cuts, at, 1.0);
        let gap = self.goal() - value;
        self.lists += 1;
        let List::Done(list) = self.pricer.list(&whole.edge, &whole.pi, &whole.charges, gap, most, clock)? else { return None };
        let found = Pool::new(self.p, list, self.best.cost).run(clock);
        if let Some(plan) = &found.plan {
            self.best.offer(clock.elapsed(), self.p.cost(plan), plan);
        }
        let mut evidence = evidence(self.p, cuts, &whole, &self.pricer);
        evidence["kind"] = json!("listed-routes");
        evidence["upper"] = json!(self.best.cost);
        evidence["pool"] = found.evidence;
        self.pool = found.stats;
        Some(((found.bound * SCALE).max(*value), evidence))
    }

    /// Prices of the best estimate, shrunk until no route has a negative reduced cost (Farley 1990).
    fn shrink(&mut self, node: &mut Node, clock: &Clock) {
        let mut share = 1.0;
        let (estimate, at) = &node.center;
        while !clock.over() && node.proved.as_ref().is_none_or(|b| b.0 < (estimate * share * SCALE as f64) as i64) {
            let scaled = Prices { pi: at.pi.iter().map(|v| v * share).collect(), cut: at.cut.iter().map(|v| v * share).collect() };
            let whole = Whole::new(self.p, &node.cuts, &scaled, 1.0);
            let Some(found) = price(&mut self.pricer, &whole, false, 1, clock) else { break };
            self.exact += 1;
            if let Some(r) = found.routes.first().filter(|_| found.least < 0) {
                let cost = SCALE * self.p.route_cost(&r.1);
                share *= cost as f64 / (cost - r.0) as f64 * (1.0 - 1e-7);
                continue;
            }
            let v = whole.value(&node.cuts);
            if node.proved.as_ref().is_none_or(|b| v > b.0) {
                node.proved = Some((v, scaled));
            }
            break;
        }
    }

    /// Set and number of routes to branch on: the relaxed plan crosses the border more than `2 k` and less than `2 k + 2` times.
    fn choose(&self, node: &Node, clock: &Clock) -> Option<(Vec<u32>, i64)> {
        let (p, n) = (self.p, self.p.n);
        let next = links(p, node.support.iter().map(|e| (&e.0[..], e.1)));
        let mut sets: Vec<(f64, Vec<u32>, i64)> = Vec::new();
        let mut offer = |set: &[u32], leaving: f64| {
            let k = (leaving / 2.0 + 1e-6).floor();
            let part = leaving / 2.0 - k;
            if k >= 1.0 && part > 0.1 && part < 0.9 {
                let mut set = set.to_vec();
                set.sort_unstable();
                // Larger sets move more of the plan.
                sets.push(((part - 0.5).abs() - 0.02 * (set.len() as f64).min(10.0), set, k as i64));
            }
        };
        offer(&(1..=n as u32).collect::<Vec<_>>(), next[0].iter().map(|e| e.1).sum());
        let mut link = vec![0.0f64; n + 1];
        for s in 1..=n {
            let (mut set, mut leaving, mut c) = (Vec::new(), 0.0, s);
            let mut inside = vec![false; n + 1];
            link.fill(0.0);
            while set.len() < 40.min(n - 1) {
                inside[c] = true;
                set.push(c as u32);
                leaving += 2.0 - 2.0 * link[c];
                next[c].iter().for_each(|&(b, x)| link[b as usize] += x);
                if set.len() > 1 {
                    offer(&set, leaving);
                }
                let Some(b) = (1..=n).filter(|&b| !inside[b] && link[b] > 0.0).max_by(|&a, &b| link[a].total_cmp(&link[b])) else { break };
                c = b;
            }
        }
        sets.sort_by(|a, b| a.0.total_cmp(&b.0).then_with(|| a.1.cmp(&b.1)));
        sets.dedup_by(|a, b| a.1 == b.1);
        let mut hits = vec![0u8; n + 1];
        sets.retain(|s| s.1.len() == n || {
            let free = s.1.iter().filter(|&&c| hits[c as usize] >= 3).count() * 2 < s.1.len();
            s.1.iter().for_each(|&c| hits[c as usize] = hits[c as usize].saturating_add(1));
            free
        });
        sets.truncate(CANDIDATES);
        // Trial programs over the known routes for both answers.
        let mut m = Master::new(p, node.routes.clone(), node.cuts.clone());
        if m.lp.solve(clock, usize::MAX) != Status::Optimal {
            return None;
        }
        let base = -m.lp.objective();
        let basis = m.lp.basis();
        let most = (self.best.cost as f64 - base).max(1.0);
        let mut best = (0.0, None);
        for (_, set, k) in sets {
            let mut gain = [0.0; 2];
            for (g, kind) in gain.iter_mut().zip([Kind::Most(k), Kind::Least(k + 1)]) {
                m.cuts.push(Cut::new(n, set.clone(), kind));
                m.build();
                m.lp.set_basis(&basis.clone().widened(n + m.cuts.len() - 1, 1));
                let solved = m.lp.solve(clock, usize::MAX) == Status::Optimal;
                *g = if solved { (-m.lp.objective() - base).clamp(0.0, most) } else { 0.0 };
                m.cuts.pop();
            }
            let score = (gain[0] + 0.01 * most) * (gain[1] + 0.01 * most);
            if score > best.0 {
                best = (score, Some((set, k)));
            }
            if clock.over() {
                break;
            }
        }
        best.1
    }
}

pub fn ascend(p: &Problem, best: &mut Best, clock: &Clock) -> Option<Bound> {
    let n = p.n;
    if !(3..=LIMIT).contains(&n) || p.demand[1..].contains(&0) {
        return None;
    }
    let begin = clock.elapsed();
    let mut routes: Vec<Vec<u32>> = (1..=n as u32).map(|c| vec![c]).collect();
    routes.extend(best.routes.iter().filter(|r| r.len() > 1).cloned());
    routes.extend(best.pool.iter().rev().filter(|r| r.len() > 1).take(3 * n + 1000).cloned());
    // The spanning tree relaxation is cheap and gives the first cuts, and a bound to fall back on.
    let tree = bound::prices(p, best.cost, &clock.slice(0.1))?;
    let mut sets = tree.2.clone();
    sets.sort_by_key(|c| -c.2);
    let mut cuts = vec![Cut::capacity(p, (1..=n as u32).collect())];
    cuts.extend(sets.into_iter().filter(|c| c.0.len() < n).take(FIRST_CUTS).map(|c| Cut::capacity(p, c.0)));
    let mut pricer = Pricer::new(p, NEIGHBOURS);
    let first = settle(p, &cuts, &mut pricer, shares(p, best), clock);
    let mut s = Search { p, best, pricer, rounds: 0, exact: 0, labels: 0, burden: 0, lp: 0.0, spent: 0.0, lists: 0, pool: Value::Null };
    let mut steps: Vec<Step> = Vec::new();
    let mut open: Vec<Node> = Vec::new();
    let mut root = 0.0;
    if let Some((value, at)) = first {
        let sum = Whole::new(p, &cuts, &at, 1.0).value(&cuts);
        let mut node = Node { step: 0, cuts, routes, proved: Some((sum, at.clone())), center: (value, at), support: Vec::new() };
        let done = s.converge(&mut node, clock);
        s.shrink(&mut node, &clock.slice(0.5));
        root = node.proved.as_ref().map_or(0.0, |b| b.0 as f64 / SCALE as f64);
        steps.push(s.leaf(&mut node, done, &mut open));
    }
    let mut nodes = 1;
    // The node of the least bound comes first.
    while let Some(i) = (0..open.len()).min_by_key(|&i| steps[open[i].step].value) {
        if steps[open[i].step].value > s.goal() || clock.left() < 0.05 * (clock.limit() - begin) || s.burden > MOST_BURDEN {
            break;
        }
        let node = &open[i];
        let Some((set, k)) = s.choose(node, clock) else { break };
        let node = open.swap_remove(i);
        let at = steps.len();
        let share = 1.0 / (1.0 + open.len() as f64);
        for (j, kind) in [Kind::Most(k), Kind::Least(k + 1)].into_iter().enumerate() {
            let mut cuts = node.cuts.clone();
            let depth = cuts.iter().filter(|c| c.branch.is_some()).count();
            cuts.push(Cut { branch: Some(depth), ..Cut::new(n, set.clone(), kind) });
            let mut child = Node { step: at + j, cuts, routes: node.routes.clone(), center: node.center.clone(), proved: node.proved.clone(), support: node.support.clone() };
            nodes += 1;
            let done = s.converge(&mut child, &clock.slice(share.max(0.3)));
            let mut step = s.leaf(&mut child, done, &mut open);
            step.value = step.value.max(steps[node.step].value);
            steps.push(step);
        }
        steps[node.step].next = Some((set, k, at));
        steps[node.step].evidence = Value::Null;
    }
    let value = steps.iter().filter(|t| t.next.is_none()).map(|t| t.value).min().unwrap_or(0).min(s.best.cost * SCALE);
    let stats = json!({"rounds": s.rounds, "exact": s.exact, "labels": s.labels, "lists": s.lists, "nodes": nodes, "pool": s.pool,
        "seconds": clock.elapsed() - begin, "master_seconds": s.lp, "exact_seconds": s.spent, "root": root, "burden": s.burden});
    // Both values are in units of the costs times their own scale.
    if value * bound::SCALE <= tree.0 * SCALE {
        let (value, evidence) = bound::evidence(p, &tree);
        return Some(Bound { value, evidence, stats });
    }
    let evidence = if steps.len() == 1 {
        steps.swap_remove(0).evidence
    } else {
        let label = |set: &[u32]| set.iter().map(|&c| p.label[c as usize]).collect::<Vec<_>>();
        json!({"kind": "branches", "steps": steps.into_iter().map(|t| match t.next {
            Some((set, k, at)) => json!({"set": label(&set), "routes": k, "next": [at, at + 1]}),
            None => t.evidence,
        }).collect::<Vec<_>>()})
    };
    Some(Bound { value: up(value), evidence, stats })
}

impl Search<'_, '_> {
    /// Evidence of a node. It stays open while a better plan is possible.
    fn leaf(&mut self, node: &mut Node, done: Option<(i64, Value)>, open: &mut Vec<Node>) -> Step {
        let (value, evidence) = done.unwrap_or_else(|| {
            let (value, at) = node.proved.as_ref().expect("A node starts with prices");
            (*value, evidence(self.p, &node.cuts, &Whole::new(self.p, &node.cuts, at, 1.0), &self.pricer))
        });
        if value <= self.goal() {
            open.push(std::mem::replace(node, Node { step: node.step, cuts: Vec::new(), routes: Vec::new(), center: node.center.clone(), proved: None, support: Vec::new() }));
        }
        Step { value, evidence, next: None }
    }
}

fn evidence(p: &Problem, cuts: &[Cut], at: &Whole, pricer: &Pricer) -> Value {
    let named = |set: &[u32]| set.iter().map(|&c| p.label[c as usize]).collect::<Vec<_>>();
    let priced = || cuts.iter().zip(&at.cut).filter(|c| *c.1 > 0);
    let sets: Vec<Value> = priced().filter(|c| c.0.branch.is_none() && !c.0.triple()).map(|(c, y)| json!([named(&c.set), y])).collect();
    let branches: Vec<Value> = priced().filter_map(|(c, y)| c.branch.map(|b| json!([b, y]))).collect();
    let triples: Vec<Value> = priced().filter(|c| c.0.triple()).map(|(c, y)| {
        let memory: Vec<u32> = (1..=p.n as u32).filter(|&i| c.memory[i as usize]).collect();
        json!([named(&c.set), named(&memory), y])
    }).collect();
    json!({
        "kind": "ng-routes", "scale": SCALE, "cuts": sets, "triples": triples, "branches": branches,
        "pi": (1..=p.n).map(|c| (p.label[c], at.pi[c])).collect::<Vec<_>>(),
        "near": (1..=p.n).map(|c| (p.label[c], named(&pricer.memory.near[c]))).collect::<Vec<_>>(),
    })
}
