//! Lower bound by column generation over ng-routes with rounded capacity cuts, the root of the
//! branch-cut-and-price methods (Fukasawa et al. 2006; Baldacci, Mingozzi, Roberti 2011;
//! Pecin, Pessoa, Poggi, Uchoa 2017).
//!
//! The master problem is solved by its dual: a route is a row, a cut a column, so new routes keep
//! the dual simplex warm. The first prices divide the cost of known plans among the customers and
//! are lowered around every route that they overpay, which takes a second and gives a proven bound.
//! From there on they stay in a box around the best ones so far (Marsten, Hogan, Blankenship
//! 1975), because with long routes they jump about otherwise. The last prices are integers for costs multiplied by `SCALE`, and exact pricing has shown that no ng-route
//! has a negative reduced cost under them. The checker repeats that proof.
//!
//! Left out: cuts that change the pricing (subset rows), branching and route enumeration.
use super::{bound, price::Pricer, Best, Problem};
use crate::mip::simplex::{Simplex, Sparse, Status};
use crate::util::Clock;
use serde_json::{json, Value};

/// The pricing tables are quadratic in the number of customers.
pub const LIMIT: usize = 1000;
const INF: f64 = f64::INFINITY;
const SCALE: i64 = 1000;
const MOST_CUTS: usize = 400;
/// Cuts taken over from the spanning tree relaxation, those of the highest price.
const FIRST_CUTS: usize = 40;
/// First size of the box around the best prices, in units of the average cost per customer.
const WIDTH: f64 = 0.05;
/// Exact rounds without a better estimate before the box shrinks.
const FAILS: usize = 2;
/// By how much `settle` lowers prices beyond what is needed, per round.
const EASE: f64 = 0.001;
const NEIGHBOURS: usize = 8;
/// Quick pricing rounds between two exact ones.
const EVERY: usize = 4;

struct Cut {
    set: Vec<u32>,
    inside: Vec<bool>,
    /// Least number of vehicles for the set.
    need: i64,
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
    fn new(p: &Problem, set: Vec<u32>) -> Self {
        let mut inside = vec![false; p.n + 1];
        set.iter().for_each(|&c| inside[c as usize] = true);
        let need = -(-set.iter().map(|&c| p.demand[c as usize]).sum::<i64>()).div_euclid(p.capacity);
        Self { set, inside, need }
    }
    fn crossings(&self, route: &[u32]) -> usize {
        let mut last = false;
        let mut k = 0;
        for &c in route {
            let now = self.inside[c as usize];
            k += usize::from(now != last);
            last = now;
        }
        k + usize::from(last)
    }
}

impl<'a> Master<'a> {
    fn new(p: &'a Problem, routes: Vec<Vec<u32>>, mut cuts: Vec<Cut>) -> Self {
        cuts.insert(0, Cut::new(p, (1..=p.n as u32).collect()));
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
        row.extend(self.cuts.iter().enumerate().map(|(i, c)| (n + i, c.crossings(route) as f64)).filter(|e| e.1 > 0.0));
        (row, -INF, self.p.route_cost(route) as f64)
    }

    /// The dual master: greatest value of the prices such that no known route costs less than its price.
    /// Prices below zero could only help where a detour saves distance.
    fn build(&mut self) {
        let n = self.p.n;
        let rows: Vec<_> = self.routes.iter().map(|r| self.row(r)).collect();
        let mut cost = vec![-1.0; n];
        cost.extend(self.cuts.iter().map(|c| -2.0 * c.need as f64));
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

    /// Use of every edge in the relaxed solution, by lower node.
    fn support(&self) -> Vec<Vec<(u32, f64)>> {
        let w = self.p.n + 1;
        let mut x = vec![0.0; w * w];
        for (route, y) in self.routes.iter().zip(self.lp.prices()) {
            let y = y.abs();
            if y > 1e-7 {
                let mut last = 0;
                for c in route.iter().map(|&c| c as usize).chain([0]) {
                    x[last * w + c] += y;
                    x[c * w + last] += y;
                    last = c;
                }
            }
        }
        (0..w).map(|a| (0..w).filter(|&b| x[a * w + b] > 1e-6).map(|b| (b as u32, x[a * w + b])).collect()).collect()
    }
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
        if set.iter().all(|&c| hits[c as usize] >= 4) || known.iter().chain(&out).any(|c| c.set == set) {
            continue;
        }
        set.iter().for_each(|&c| hits[c as usize] = hits[c as usize].saturating_add(1));
        out.push(Cut::new(p, set));
    }
    out
}

/// Integer prices with the reduced costs they give.
struct Whole {
    pi: Vec<i64>,
    cut: Vec<i64>,
    edge: Vec<i64>,
}

impl Whole {
    fn new(p: &Problem, cuts: &[Cut], prices: &Prices, share: f64) -> Self {
        let w = p.n + 1;
        let round = |v: f64| (v * share * SCALE as f64).floor() as i64;
        let mut pi = vec![0];
        pi.extend(prices.pi.iter().map(|&v| round(v)));
        let cut: Vec<i64> = prices.cut.iter().map(|&v| round(v).max(0)).collect();
        let mut edge: Vec<i64> = p.matrix.iter().map(|&d| SCALE * i64::from(d)).collect();
        for (c, &y) in cuts.iter().zip(&cut).filter(|c| *c.1 > 0) {
            for a in 0..w {
                for (e, &inside) in edge[a * w..][..w].iter_mut().zip(&c.inside) {
                    *e -= if inside != c.inside[a] { y } else { 0 };
                }
            }
        }
        Self { pi, cut, edge }
    }
    fn value(&self, cuts: &[Cut]) -> i64 {
        self.pi.iter().sum::<i64>() + cuts.iter().zip(&self.cut).map(|(c, y)| 2 * c.need * y).sum::<i64>()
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
        let found = pricer.run(&whole.edge, &whole.pi, quick, p.n + 60, clock)?;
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

pub fn ascend(p: &Problem, best: &Best, clock: &Clock) -> Option<Bound> {
    let n = p.n;
    if !(3..=LIMIT).contains(&n) || p.demand[1..].contains(&0) {
        return None;
    }
    let mut routes: Vec<Vec<u32>> = (1..=n as u32).map(|c| vec![c]).collect();
    let upper = best.cost;
    routes.extend(best.routes.iter().filter(|r| r.len() > 1).cloned());
    routes.extend(best.pool.iter().rev().filter(|r| r.len() > 1).take(3 * n + 1000).cloned());
    // The spanning tree relaxation is cheap and gives the first cuts, and a bound to fall back on.
    let tree = bound::prices(p, upper, &clock.slice(0.1))?;
    let mut sets = tree.2.clone();
    sets.sort_by_key(|c| -c.2);
    let cuts = sets.into_iter().filter(|c| c.0.len() < n).take(FIRST_CUTS).map(|c| Cut::new(p, c.0)).collect();
    let mut m = Master::new(p, routes, cuts);
    let mut pricer = Pricer::new(p, NEIGHBOURS);
    // Best estimate so far: value and prices.
    let mut center = settle(p, &m.cuts, &mut pricer, shares(p, best), clock);
    let mut proved: Option<(i64, Prices)> = center.as_ref().map(|(_, at)| (Whole::new(p, &m.cuts, at, 1.0).value(&m.cuts), at.clone()));
    let (mut rounds, mut exact, mut labels) = (0usize, 0usize, 0usize);
    let mut slowest = 0.0f64;
    let mut quick = false;
    let mut since = 0;
    let mut stage = 0.0f64;
    let mut flat = 0;
    let end = clock.limit();
    let left = |slowest: f64| clock.left() > 3.0 * slowest + 0.02 * (end - clock.elapsed()).max(0.0);
    let vehicles = best.routes.len() as f64;
    let usual = best.cost as f64 / n as f64;
    let mut lp = 0.0;
    let (begin, mut spent) = (clock.elapsed(), 0.0f64);
    let (mut width, mut tries) = (WIDTH, 0);
    while left(slowest) {
        rounds += 1;
        let t0 = clock.elapsed();
        let Some((value, c)) = &mut center else { break };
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
        lp += start - t0;
        let Some(found) = pricer.run(&whole.edge, &whole.pi, quick, n + 60, clock) else { break };
        let clean = !quick && found.routes.is_empty();
        if !quick {
            slowest = slowest.max(clock.elapsed() - start);
            spent += clock.elapsed() - start;
            exact += 1;
            labels = labels.max(found.labels);
            let estimate = (whole.value(&m.cuts) as f64 + vehicles * found.least as f64) / SCALE as f64;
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
            if clean && proved.as_ref().is_none_or(|b| whole.value(&m.cuts) > b.0) {
                proved = Some((whole.value(&m.cuts), now));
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
            quick = since < EVERY || spent > 0.4 * (clock.elapsed() - begin);
            continue;
        }
        if quick {
            quick = false;
            continue;
        }
        // No route is missing: cuts, or the end.
        flat = if top > stage + 2e-4 * top { 0 } else { flat + 1 };
        stage = stage.max(top);
        if (top.ceil() as i64) >= upper || flat > 6 || m.cuts.len() >= MOST_CUTS {
            break;
        }
        let cuts = separate(p, &m.support(), &m.cuts);
        if cuts.is_empty() {
            break;
        }
        m.add_cuts(cuts);
        quick = true;
    }
    // Prices of the best estimate, shrunk until no route has a negative reduced cost (Farley 1990).
    let mut best = proved.map(|(v, at)| (v, Whole::new(p, &m.cuts, &at, 1.0)));
    if let Some((estimate, at)) = &center {
        let mut share = 1.0;
        while !clock.over() && best.as_ref().is_none_or(|b| b.0 < (estimate * share * SCALE as f64) as i64) {
            let mut whole = Whole::new(p, &m.cuts, at, share);
            let Some(found) = pricer.run(&whole.edge, &whole.pi, false, 1, clock) else { break };
            exact += 1;
            if found.least < 0 {
                // A lower price for vehicles raises every route by twice as much.
                let give = whole.cut[0].min((1 - found.least) / 2);
                whole.cut[0] -= give;
                if 2 * give < -found.least {
                    let r = &found.routes[0];
                    let cost = SCALE * p.route_cost(&r.1);
                    share *= cost as f64 / (cost - r.0) as f64 * (1.0 - 1e-7);
                    continue;
                }
            }
            let v = whole.value(&m.cuts);
            if best.as_ref().is_none_or(|b| v > b.0) {
                best = Some((v, whole));
            }
            break;
        }
    }
    let stats = json!({"rounds": rounds, "exact": exact, "labels": labels, "cuts": m.cuts.len(), "routes": m.routes.len(),
        "seconds": clock.elapsed() - begin, "master_seconds": lp, "exact_seconds": spent, "converged": stage});
    // Both values are in units of the costs times their own scale.
    let Some((value, whole)) = best.filter(|b| b.0 * bound::SCALE > tree.0 * SCALE) else {
        let (value, evidence) = bound::evidence(p, &tree);
        return Some(Bound { value, evidence, stats });
    };
    let label = |c: u32| p.label[c as usize];
    let cuts: Vec<Value> = m.cuts.iter().zip(&whole.cut).filter(|c| *c.1 > 0)
        .map(|(c, y)| json!([c.set.iter().map(|&a| label(a)).collect::<Vec<_>>(), y])).collect();
    let evidence = json!({
        "kind": "ng-routes", "scale": SCALE, "cuts": cuts,
        "pi": (1..=n).map(|c| (label(c as u32), whole.pi[c])).collect::<Vec<_>>(),
        "near": (1..=n).map(|c| (label(c as u32), pricer.memory.near[c].iter().map(|&a| label(a)).collect::<Vec<_>>())).collect::<Vec<_>>(),
    });
    Some(Bound { value: value.div_euclid(SCALE) + i64::from(value.rem_euclid(SCALE) > 0), evidence, stats })
}
