//! Capacitated vehicle routing: one depot, equal vehicles, any number of routes, symmetric distances.
//!
//! Evidence without a `kind` has prices of customers and customer sets for a spanning tree bound: a
//! plan is a connected multigraph on n + 1 nodes with at least n + k edges, where k is the total
//! demand over the capacity, rounded up. Every customer has degree two, and at least
//! 2*ceil(demand(C)/capacity) edges leave a customer set C.
//!
//! `ng-routes` has prices per visit. Every plan costs at least the prices of all customers and of
//! the edges that must leave each set, if no route costs less than the prices it collects.
//! `listed-routes` adds the search among all routes that a plan below `upper` can have. `branches`
//! is a tree: a plan crosses the border of a set at most 2k times or at least 2k + 2 times.
use crate::input::{euclid, File};
use crate::listing::{pool_bound, Pricing, Triples, MOST_TRIPLES};
use crate::set::Set;
use crate::{ceiling, charge, integer, list, price, scale, within, Checked};
use serde_json::Value;
use std::collections::{HashMap, HashSet};

const TREE_LIMIT: usize = 1500;
const ROUTE_LIMIT: usize = 1000;
const LONGEST: i64 = 100_000_000;

pub struct Problem {
    capacity: i64,
    /// Customers by their place, `0..n`.
    demand: Vec<i64>,
    /// Distances between customers and to the depot.
    real: Vec<i64>,
    back: Vec<i64>,
    place: HashMap<i64, usize>,
}

/// A customer set, how often routes cross its border, and whether that is a minimum.
type Split<'a> = (&'a Value, i64, bool);

impl Problem {
    pub fn read(raw: &[u8]) -> Result<Self, String> {
        let file = File::read(raw)?;
        if file.value("TYPE")? != "CVRP" || file.value("EDGE_WEIGHT_TYPE")? != "EUC_2D"
            || ["DISTANCE", "SERVICE_TIME", "VEHICLES"].iter().any(|k| file.head.contains_key(k)) {
            return Err("Not a plain CVRP input with EUC_2D distances".into());
        }
        let nodes = usize::try_from(file.number("DIMENSION")?).ok().filter(|n| (1..=20_000).contains(n)).ok_or("Invalid DIMENSION")?;
        let points = file.rows("NODE_COORD_SECTION", nodes, 2)?;
        let demand = file.rows("DEMAND_SECTION", nodes, 1)?;
        if demand.iter().any(|q| q[0].fract() != 0.0) {
            return Err("Demands must be integers".into());
        }
        let depot = match file.section("DEPOT_SECTION")? {
            [one, "-1"] => one.parse::<usize>().ok().filter(|d| (1..=nodes).contains(d)).ok_or("Invalid depot")?,
            _ => return Err("Expected one depot".into()),
        };
        Self::build(file.number("CAPACITY")?, depot - 1, &demand.iter().map(|q| q[0] as i64).collect::<Vec<_>>(),
            |a, b| euclid(&points[a], &points[b]))
    }

    /// Node 0 is the depot. In solutions and evidence the nodes are numbered from 1 as in a file.
    pub fn matrix(capacity: i64, demand: &[i64], distance: &[Vec<i64>]) -> Result<Self, String> {
        let n = demand.len();
        if distance.len() != n || distance.iter().any(|r| r.len() != n) || (0..n).any(|i| distance[i][i] != 0 || (0..i).any(|j| distance[i][j] != distance[j][i])) {
            return Err("Expected a symmetric matrix of distances".into());
        }
        Self::build(capacity, 0, demand, |a, b| distance[a][b])
    }

    fn build(capacity: i64, depot: usize, demand: &[i64], distance: impl Fn(usize, usize) -> i64) -> Result<Self, String> {
        if !(1..=1_000_000_000).contains(&capacity) || demand.get(depot) != Some(&0) || demand.iter().any(|q| !(0..=1_000_000_000).contains(q)) {
            return Err("Invalid capacity or demand".into());
        }
        let nodes: Vec<usize> = (0..demand.len()).filter(|&v| v != depot).collect();
        let mut real = Vec::with_capacity(nodes.len() * nodes.len());
        for &a in &nodes {
            real.extend(nodes.iter().map(|&b| distance(a, b)));
        }
        let back: Vec<i64> = nodes.iter().map(|&v| distance(depot, v)).collect();
        if real.iter().chain(&back).any(|d| !(0..=LONGEST).contains(d)) {
            return Err("A distance is out of range".into());
        }
        Ok(Self {
            capacity, demand: nodes.iter().map(|&v| demand[v]).collect(), real, back,
            place: nodes.iter().enumerate().map(|(i, &v)| (v as i64 + 1, i)).collect(),
        })
    }

    fn at(&self, v: &Value) -> Result<usize, String> {
        self.place.get(&integer(v)?).copied().ok_or_else(|| "Unknown customer".to_string())
    }

    fn members(&self, listed: &Value) -> Result<Vec<usize>, String> {
        let chosen = list(listed)?.iter().map(|v| self.at(v)).collect::<Result<Vec<_>, _>>()?;
        if chosen.is_empty() || chosen.iter().collect::<HashSet<_>>().len() != chosen.len() {
            return Err("Malformed set of customers".into());
        }
        Ok(chosen)
    }

    /// Least number of routes that serve these customers.
    fn need(&self, chosen: &[usize]) -> i64 {
        let demand: i64 = chosen.iter().map(|&i| self.demand[i]).sum();
        demand / self.capacity + i64::from(demand % self.capacity > 0)
    }

    /// One value per customer from pairs of a node number and the value.
    fn by_customer<T>(&self, rows: &Value, value: impl Fn(&Value) -> Result<T, String>) -> Result<Vec<T>, String> {
        let mut out: Vec<Option<T>> = self.demand.iter().map(|_| None).collect();
        for row in list(rows)? {
            if out[self.at(&row[0])?].replace(value(&row[1])?).is_some() {
                return Err("A customer occurs twice".into());
            }
        }
        out.into_iter().collect::<Option<Vec<T>>>().ok_or_else(|| "A customer is missing".to_string())
    }

    fn length(&self, routes: &Value) -> Result<i64, String> {
        let (n, mut seen, mut total) = (self.demand.len(), vec![false; self.demand.len()], 0);
        for route in list(routes)? {
            let route = list(route)?.iter().map(|v| self.at(v)).collect::<Result<Vec<_>, _>>()?;
            if route.iter().map(|&c| self.demand[c]).sum::<i64>() > self.capacity {
                return Err("A route exceeds the capacity".into());
            }
            for &c in &route {
                if std::mem::replace(&mut seen[c], true) {
                    return Err("A customer is visited twice".into());
                }
            }
            total += route.windows(2).map(|w| self.real[w[0] * n + w[1]]).sum::<i64>();
            if let (Some(&a), Some(&b)) = (route.first(), route.last()) {
                total += self.back[a] + self.back[b];
            }
        }
        if seen.contains(&false) {
            return Err("A customer is not visited".into());
        }
        Ok(total)
    }

    pub fn check(&self, solution: &Value, evidence: &Value) -> Result<Checked, String> {
        let objective = if solution.is_null() { None } else { Some(self.length(solution)?) };
        let n = self.demand.len();
        let (bound, bound_kind) = if evidence.is_null() || !(1..=TREE_LIMIT).contains(&n) {
            (None, None)
        } else {
            let (value, kind) = match evidence.get("kind").and_then(Value::as_str) {
                None => (self.tree_bound(evidence)?, "capacity-cut-lagrangian"),
                Some(_) if n > ROUTE_LIMIT => return Err("Too many customers for route prices".into()),
                Some("branches") => (self.branch_bound(evidence)?, "branches"),
                Some("ng-routes") => (self.route_bound(evidence, &[])?, "route-prices"),
                Some("listed-routes") => (self.route_bound(evidence, &[])?, "listed-routes"),
                Some(_) => return Err("Unknown kind of evidence".into()),
            };
            (Some(value), Some(kind))
        };
        if let (Some(o), Some(b)) = (objective, bound) {
            if b > o {
                return Err("The bound exceeds the cost of the routes".into());
            }
        }
        Ok(Checked { objective, bound, bound_kind })
    }

    /// Least bound of the leaves.
    fn branch_bound(&self, evidence: &Value) -> Result<i64, String> {
        let steps = list(&evidence["steps"])?;
        let (mut todo, mut used, mut low) = (vec![(0i64, Vec::<Split>::new())], HashSet::new(), None);
        while let Some((number, path)) = todo.pop() {
            let step = usize::try_from(number).ok().and_then(|k| steps.get(k)).filter(|_| used.insert(number)).ok_or("The steps are no tree")?;
            let Some(next) = step.get("next") else {
                if !matches!(step["kind"].as_str(), Some("ng-routes" | "listed-routes")) {
                    return Err("A leaf needs prices".into());
                }
                let value = self.route_bound(step, &path)?;
                low = Some(low.map_or(value, |l: i64| l.min(value)));
                continue;
            };
            let [few, many] = &list(next)?[..] else { return Err("Malformed split".into()) };
            let k = integer(&step["routes"])?;
            if !(0..=1_000_000).contains(&k) {
                return Err("Malformed split".into());
            }
            for (child, crossings, least) in [(few, 2 * k, false), (many, 2 * k + 2, true)] {
                let mut path = path.clone();
                path.push((&step["set"], crossings, least));
                todo.push((integer(child)?, path));
            }
        }
        low.ok_or_else(|| "The tree has no leaf".to_string())
    }

    /// `path` has the splits above a leaf, which its `branches` price by their place.
    fn route_bound(&self, evidence: &Value, path: &[Split]) -> Result<i64, String> {
        let (n, scale) = (self.demand.len(), scale(evidence)?);
        if self.demand.iter().any(|&q| q < 1 || q > self.capacity) {
            return Err("Route prices need customers with a demand up to the capacity".into());
        }
        let pi = self.by_customer(&evidence["pi"], price)?;
        let near = self.by_customer(&evidence["near"], |l| list(l)?.iter().map(|v| self.at(v)).collect::<Result<HashSet<_>, _>>())?;
        let mut total: i128 = pi.iter().map(|&x| i128::from(x)).sum();
        let mut priced: Vec<(Vec<usize>, i64, i64)> = Vec::new();
        for row in list(&evidence["cuts"])? {
            let chosen = self.members(&row[0])?;
            let least = 2 * self.need(&chosen);
            priced.push((chosen, least, charge(&row[1])?));
        }
        if let Some(rows) = evidence.get("branches") {
            for row in list(rows)? {
                let (set, crossings, least) = usize::try_from(integer(&row[0])?).ok().and_then(|i| path.get(i)).ok_or("Malformed price of a branch")?;
                let y = charge(&row[1])?;
                priced.push((self.members(set)?, *crossings, if *least { y } else { -y }));
            }
        }
        if priced.len() > 5000 {
            return Err("Too many cuts".into());
        }
        let mut edge: Vec<i64> = self.real.iter().map(|d| scale * d).collect();
        let mut out: Vec<i64> = self.back.iter().map(|d| scale * d).collect();
        for (chosen, crossings, y) in &priced {
            total += i128::from(*y) * i128::from(*crossings);
            let mut inside = vec![false; n];
            chosen.iter().for_each(|&i| inside[i] = true);
            for (i, row) in edge.chunks_mut(n).enumerate() {
                let side = inside[i];
                row.iter_mut().zip(&inside).for_each(|(e, &other)| *e -= if other == side { 0 } else { *y });
            }
            chosen.iter().for_each(|&i| out[i] -= y);
        }
        let (mut member, mut keep, mut charges) = (vec![Triples::EMPTY; n], vec![Triples::EMPTY; n], Vec::new());
        if let Some(rows) = evidence.get("triples") {
            for row in list(rows)? {
                let (chosen, minds, y) = (self.members(&row[0])?, self.members(&row[1])?, charge(&row[2])?);
                if chosen.len() != 3 || charges.len() == MOST_TRIPLES || chosen.iter().any(|c| !minds.contains(c)) {
                    return Err("Malformed triple".into());
                }
                chosen.iter().for_each(|&i| member[i] = member[i].with(charges.len()));
                minds.iter().for_each(|&i| keep[i] = keep[i].with(charges.len()));
                charges.push(y);
                total -= i128::from(y);
            }
        }
        let total = within(total)?;
        let unit = self.demand.iter().fold(0, |a, &b| gcd(a, b));
        let load = self.demand.iter().map(|q| (q / unit) as usize).collect();
        let near = near.into_iter().map(|s| { let mut l: Vec<usize> = s.into_iter().collect(); l.sort_unstable(); l }).collect();
        let mut pricing = Pricing::new((self.capacity / unit) as usize, load, out, edge, pi, near, member, keep, charges)?;
        if pricing.least()? < 0 {
            return Err("A route costs less than its prices".into());
        }
        let bound = ceiling(i128::from(total), scale)?;
        if evidence["kind"] != "listed-routes" {
            return Ok(bound);
        }
        let upper = integer(&evidence["upper"])?;
        let gap = within(i128::from(upper - 1) * i128::from(scale) - i128::from(total))?;
        let pool = match n {
            0..=128 => self.pool::<2>(pricing, gap, upper, &evidence["pool"]),
            129..=320 => self.pool::<5>(pricing, gap, upper, &evidence["pool"]),
            _ => self.pool::<16>(pricing, gap, upper, &evidence["pool"]),
        }?;
        Ok(bound.max(pool))
    }

    fn pool<const W: usize>(&self, mut pricing: Pricing, gap: i64, upper: i64, evidence: &Value) -> Result<i64, String> {
        let found = pricing.listed::<W>(gap, &self.real, &self.back)?;
        drop(pricing);
        let found: HashMap<Set<W>, i64> = found;
        pool_bound(&found, self.demand.len(), |s| self.need(s), upper, evidence, |v| self.at(v))
    }

    fn tree_bound(&self, evidence: &Value) -> Result<i64, String> {
        let (n, scale) = (self.demand.len(), scale(evidence)?);
        let mut up = self.by_customer(&evidence["pi"], price)?;
        let mut total: i128 = up.iter().map(|&x| 2 * i128::from(x)).sum();
        // An edge leaves a set once for every end inside, less twice when both are.
        let mut edge: Vec<i64> = self.real.iter().map(|d| scale * d).collect();
        let mut work = 0usize;
        for row in list(&evidence["cuts"])? {
            let (chosen, y) = (self.members(&row[0])?, charge(&row[1])?);
            total += 2 * i128::from(y) * i128::from(self.need(&chosen));
            work += chosen.len() * chosen.len();
            if work > 4_000_000_000 {
                return Err("The evidence takes too long to check".into());
            }
            for &a in &chosen {
                up[a] += y;
                chosen.iter().for_each(|&b| edge[a * n + b] += 2 * y);
            }
        }
        for &v in &up {
            within(i128::from(v))?;
        }
        let mut edges: Vec<(i64, usize, usize)> = (0..n).map(|v| (scale * self.back[v] - up[v], n, v)).collect();
        for a in 0..n {
            edges.extend((a + 1..n).map(|b| (edge[a * n + b] - up[a] - up[b], a, b)));
        }
        edges.sort_unstable();
        let mut root: Vec<usize> = (0..=n).collect();
        fn find(root: &mut [usize], mut v: usize) -> usize {
            while root[v] != v {
                root[v] = root[root[v]];
                v = root[v];
            }
            v
        }
        let (mut missing, mut extra) = (n, self.need(&(0..n).collect::<Vec<_>>()));
        for (w, a, b) in edges {
            if missing == 0 && extra <= 0 && w >= 0 {
                break;
            }
            let mut copies = if a == n { 2 } else { 1 };
            let (x, y) = (find(&mut root, a), find(&mut root, b));
            if x != y {
                root[x] = y;
                (missing, copies, total) = (missing - 1, copies - 1, total + i128::from(w));
            }
            for _ in 0..copies {
                if extra > 0 || w < 0 {
                    (extra, total) = (extra - 1, total + i128::from(w));
                }
            }
        }
        if missing > 0 || extra > 0 {
            return Err("The relaxation has no solution".into());
        }
        ceiling(total, scale)
    }
}

fn gcd(a: i64, b: i64) -> i64 {
    if b == 0 { a } else { gcd(b, a % b) }
}
