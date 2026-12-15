//! Deterministic, single-threaded routing proposals for the CVRPLIB X experiment.
//! Receives one original VRPLIB instance on stdin. Never reads a solution or target.
use std::cmp::Reverse;
use std::io::{self, Read};

type Tour = Vec<usize>; // depot is implicit at both ends
type Plan = Vec<Tour>;

struct Problem {
    d: Vec<Vec<i64>>,
    q: Vec<i64>,
    cap: i64,
}

fn read_instance(text: &str) -> Problem {
    let (head, body) = text.split_once("NODE_COORD_SECTION").unwrap();
    let field = |key: &str| {
        head.lines()
            .find_map(|s| {
                let (k, v) = s.split_once(':')?;
                (k.trim() == key).then_some(v.trim())
            })
            .unwrap()
    };
    assert_eq!(field("TYPE"), "CVRP");
    assert_eq!(field("EDGE_WEIGHT_TYPE"), "EUC_2D");
    let n: usize = field("DIMENSION").parse().unwrap();
    let cap: i64 = field("CAPACITY").parse().unwrap();
    assert!((2..=1001).contains(&n) && (1..=1_000_000).contains(&cap));
    let mut tokens = body.split_whitespace();
    let mut coords = Vec::new();
    for i in 1..=n {
        assert_eq!(tokens.next().unwrap().parse::<usize>().unwrap(), i);
        let mut coord = || tokens.next().unwrap().parse::<i64>().unwrap();
        let (x, y) = (coord(), coord());
        assert!((-1_000_000..=1_000_000).contains(&x) && (-1_000_000..=1_000_000).contains(&y));
        coords.push((x, y));
    }
    assert_eq!(tokens.next(), Some("DEMAND_SECTION"));
    let mut q = Vec::new();
    for i in 1..=n {
        assert_eq!(tokens.next().unwrap().parse::<usize>().unwrap(), i);
        let v: i64 = tokens.next().unwrap().parse().unwrap();
        assert!(if i == 1 {
            v == 0
        } else {
            (0..=cap).contains(&v)
        });
        q.push(v);
    }
    assert!(tokens.eq(["DEPOT_SECTION", "1", "-1", "EOF"]));
    let d = coords
        .iter()
        .map(|&(x, y)| {
            coords
                .iter()
                .map(|&(u, v)| {
                    let r = (x - u).pow(2) + (y - v).pow(2);
                    let a = r.isqrt();
                    a + i64::from(r - a * a > a)
                })
                .collect()
        })
        .collect();
    Problem { d, q, cap }
}

fn edge(r: &[usize], k: usize) -> (usize, usize) {
    (
        if k == 0 { 0 } else { r[k - 1] },
        if k == r.len() { 0 } else { r[k] },
    )
}

#[derive(Clone, Copy)]
enum Move {
    Shift(bool, usize, usize, usize),
    Swap(usize, usize),
    Tails(usize, usize),
}

impl Problem {
    fn load(&self, r: &[usize]) -> i64 {
        r.iter().map(|&v| self.q[v]).sum()
    }

    fn cost(&self, routes: &Plan) -> i64 {
        routes
            .iter()
            .map(|r| {
                (0..=r.len())
                    .map(|k| {
                        let (a, b) = edge(r, k);
                        self.d[a][b]
                    })
                    .sum::<i64>()
            })
            .sum()
    }

    // Parallel Clarke–Wright. Join only endpoints of distinct feasible routes.
    fn savings(&self) -> Plan {
        let n = self.q.len();
        let d = &self.d;
        let mut pairs = Vec::with_capacity(n * (n - 1) / 2);
        for i in 1..n {
            for j in i + 1..n {
                let gain = d[0][i] + d[0][j] - d[i][j];
                if gain > 0 {
                    pairs.push((Reverse(gain), i, j));
                }
            }
        }
        pairs.sort_unstable();
        let mut routes: Plan = (0..n).map(|i| vec![i]).collect();
        let mut owner: Vec<_> = (0..n).collect();
        let mut load = self.q.clone();
        for (_, i, j) in pairs {
            let (a, b) = (owner[i], owner[j]);
            if a == b || load[a] + load[b] > self.cap {
                continue;
            }
            if !(routes[a][0] == i || routes[a].last() == Some(&i))
                || !(routes[b][0] == j || routes[b].last() == Some(&j))
            {
                continue;
            }
            if routes[a][0] == i {
                routes[a].reverse();
            }
            if routes[b][0] != j {
                routes[b].reverse();
            }
            let other = std::mem::take(&mut routes[b]);
            for &v in &other {
                owner[v] = a;
            }
            routes[a].extend(other);
            load[a] += load[b];
        }
        routes.remove(0);
        routes.retain(|r| !r.is_empty());
        for r in &mut routes {
            self.two_opt(r);
        }
        routes
    }

    fn two_opt(&self, r: &mut [usize]) {
        let d = &self.d;
        loop {
            let mut best = (0, 0, 0);
            for i in 0..r.len() {
                let (a, b) = edge(r, i);
                for j in i + 2..=r.len() {
                    let (c, e) = edge(r, j);
                    let gain = d[a][b] + d[c][e] - d[a][c] - d[b][e];
                    if gain > best.0 {
                        best = (gain, i, j);
                    }
                }
            }
            if best.0 == 0 {
                break;
            }
            r[best.1..best.2].reverse();
        }
    }

    // Examine both directions of relocation, exchanges, and 2-opt* tail swaps.
    // All tests use the original integer demands, including the partial loads
    // on either side of a proposed tail cut.
    fn improve_pair(&self, a: &mut Tour, b: &mut Tour) -> bool {
        let d = &self.d;
        let (wa, wb) = (self.load(a), self.load(b));
        let mut best = None;
        let mut gain = 0;
        let mut consider = |g, m| {
            if g > gain {
                gain = g;
                best = Some(m);
            }
        };
        for (from, to, load, rev) in [(&*a, &*b, wb, false), (&*b, &*a, wa, true)] {
            for i in 0..from.len() {
                let prev = edge(from, i).0;
                let mut w = load;
                for len in 1..=2.min(from.len() - i) {
                    let (first, last) = (from[i], from[i + len - 1]);
                    w += self.q[last];
                    if w > self.cap {
                        break;
                    }
                    let after = edge(from, i + len).1;
                    let saved = d[prev][first] + d[last][after] - d[prev][after];
                    for j in 0..=to.len() {
                        let (x, y) = edge(to, j);
                        consider(
                            saved + d[x][y] - d[x][first] - d[last][y],
                            Move::Shift(rev, i, len, j),
                        );
                    }
                }
            }
        }
        let mut left_a = 0;
        for i in 0..=a.len() {
            let (p, x) = edge(a, i);
            let mut left_b = 0;
            for j in 0..=b.len() {
                let (s, y) = edge(b, j);
                if left_a + wb - left_b <= self.cap && left_b + wa - left_a <= self.cap {
                    consider(d[p][x] + d[s][y] - d[p][y] - d[s][x], Move::Tails(i, j));
                }
                let diff = self.q[y] - self.q[x];
                if x != 0 && y != 0 && wa + diff <= self.cap && wb - diff <= self.cap {
                    let (t, u) = (edge(a, i + 1).1, edge(b, j + 1).1);
                    consider(
                        d[p][x] + d[x][t] + d[s][y] + d[y][u]
                            - d[p][y]
                            - d[y][t]
                            - d[s][x]
                            - d[x][u],
                        Move::Swap(i, j),
                    );
                }
                left_b += self.q[y];
            }
            left_a += self.q[x];
        }
        match best {
            None => return false,
            Some(Move::Shift(false, i, n, j)) => {
                b.splice(j..j, a.drain(i..i + n));
            }
            Some(Move::Shift(true, i, n, j)) => {
                a.splice(j..j, b.drain(i..i + n));
            }
            Some(Move::Swap(i, j)) => std::mem::swap(&mut a[i], &mut b[j]),
            Some(Move::Tails(i, j)) => {
                let tail = a.split_off(i);
                a.extend(b.drain(j..));
                b.extend(tail);
            }
        }
        self.two_opt(a);
        self.two_opt(b);
        true
    }

    fn descend(&self, routes: &mut Plan) {
        for _ in 0..8 {
            let mut changed = false;
            for i in 0..routes.len() {
                let (before, after) = routes.split_at_mut(i);
                let a = &mut after[0];
                for b in before {
                    if a.is_empty() {
                        break;
                    }
                    if !b.is_empty() {
                        changed |= self.improve_pair(a, b);
                    }
                }
            }
            routes.retain(|r| !r.is_empty());
            if !changed {
                break;
            }
        }
    }

    // Remove a spatial neighbourhood, repair by cheapest feasible insertion,
    // then re-optimise. Never discard the best complete solution.
    fn perturb(&self, routes: &mut Plan, round: usize) {
        let n = self.q.len() - 1;
        let anchor = (n * (2 * round + 1) / 16) % n + 1;
        let mut group: Vec<_> = (1..=n).collect();
        group.sort_unstable_by_key(|&i| (self.d[anchor][i], i));
        group.truncate((n / 8 + 4).min(40));
        let mut removed = vec![false; n + 1];
        for &v in &group {
            removed[v] = true;
        }
        for r in routes.iter_mut() {
            r.retain(|&v| !removed[v]);
        }
        routes.retain(|r| !r.is_empty());
        if round % 2 == 0 {
            group.sort_by_key(|&i| Reverse(self.q[i]));
        } else {
            group.reverse();
        }
        let mut loads: Vec<_> = routes.iter().map(|r| self.load(r)).collect();
        for v in group {
            let mut best = (2 * self.d[0][v], routes.len(), 0);
            for (idx, r) in routes.iter().enumerate() {
                if loads[idx] + self.q[v] > self.cap {
                    continue;
                }
                for k in 0..=r.len() {
                    let (x, y) = edge(r, k);
                    best = best.min((self.d[x][v] + self.d[v][y] - self.d[x][y], idx, k));
                }
            }
            let (_, idx, k) = best;
            if idx == routes.len() {
                routes.push(vec![]);
                loads.push(0);
            }
            routes[idx].insert(k, v);
            loads[idx] += self.q[v];
        }
        for r in routes {
            self.two_opt(r);
        }
    }

    fn propose(&self, method: &str) -> Plan {
        assert!(matches!(method, "savings" | "descent" | "iterated"));
        let mut best = self.savings();
        if method != "savings" {
            self.descend(&mut best);
        }
        if method == "iterated" {
            for round in 0..8 {
                let mut next = best.clone();
                self.perturb(&mut next, round);
                self.descend(&mut next);
                if self.cost(&next) < self.cost(&best) {
                    best = next;
                }
            }
        }
        best
    }
}

fn main() {
    let mut raw = String::new();
    io::stdin().read_to_string(&mut raw).unwrap();
    let problem = read_instance(&raw);
    let method = std::env::args().nth(1).unwrap();
    let routes = problem.propose(&method);
    println!(
        "{{\"cost\":{},\"routes\":{:?}}}",
        problem.cost(&routes),
        routes
    );
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn construction_and_accepted_moves_preserve_feasibility() {
        for seed in 1..=24 {
            let n = 20 + seed;
            let d = (0..=n)
                .map(|i| {
                    (0..=n)
                        .map(|j| {
                            let x = (i * 11 + seed) % 23 - (j * 11 + seed) % 23;
                            let y = (i * i + seed) % 19 - (j * j + seed) % 19;
                            i64::from(x * x + y * y).isqrt()
                        })
                        .collect()
                })
                .collect();
            let q = std::iter::once(0)
                .chain((1..=n).map(|i| i64::from(1 + i * seed % 8)))
                .collect();
            let p = Problem { d, q, cap: 12 };
            let mut last = i64::MAX;
            for method in ["savings", "descent", "iterated"] {
                let routes = p.propose(method);
                let mut nodes = routes.concat();
                nodes.sort_unstable();
                assert_eq!(nodes, (1..=n as usize).collect::<Vec<_>>());
                assert!(routes.iter().all(|r| !r.is_empty() && p.load(r) <= p.cap));
                assert!(p.cost(&routes) <= last);
                last = p.cost(&routes);
            }
        }
    }
}
