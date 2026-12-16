// v22. Search small, spatially related groups of routes while keeping a
// feasible incumbent. The number of attempts is independent of the clock.
use super::{edge, Plan, Problem, Tour};

struct Random(u64);
impl Random {
    fn below(&mut self, n: usize) -> usize {
        self.0 = self.0.wrapping_add(0x9e3779b97f4a7c15);
        let mut z = self.0;
        z = (z ^ (z >> 30)).wrapping_mul(0xbf58476d1ce4e5b9);
        z = (z ^ (z >> 27)).wrapping_mul(0x94d049bb133111eb);
        (((z ^ (z >> 31)) as u128 * n as u128) >> 64) as usize
    }

    fn shuffle<T>(&mut self, items: &mut [T]) {
        for end in (1..items.len()).rev() {
            items.swap(self.below(end + 1), end);
        }
    }
}

// One insertion into a shortened route may replace two old edges with one
// new edge. Of the three cheapest old positions, at least one survives when
// there are three or more edges.
type Positions = [(i64, usize); 3];
fn positions(p: &Problem, x: usize, r: &[usize]) -> Positions {
    let mut best = [(i64::MAX, usize::MAX); 3];
    for i in 0..=r.len() {
        let (a, b) = edge(r, i);
        let c = p.d[x][a] + p.d[x][b] - p.d[a][b];
        if c < best[2].0 {
            best[2] = (c, i);
            if c < best[1].0 {
                best.swap(1, 2);
                if c < best[0].0 {
                    best.swap(0, 1);
                }
            }
        }
    }
    best
}

fn replace(p: &Problem, r: &[usize], k: usize, x: usize, best: &Positions) -> (i64, usize) {
    let (a, b) = (edge(r, k).0, edge(r, k + 1).1);
    let direct = (p.d[a][x] + p.d[x][b] - p.d[a][b], k);
    for &(c, i) in best {
        if c >= direct.0 {
            break;
        }
        if i != k && i != k + 1 {
            return (c, i - usize::from(i > k));
        }
    }
    direct
}

enum Change {
    Relocate(bool, usize, usize, usize),
    Exchange(usize, usize, usize, usize),
    Tails(usize, usize, bool),
}

// Search beyond feasible intermediate steps. Only the change in overload
// matters to the penalty. All lengths, loads and prices are integers.
// The saved > 0 filters are heuristics. Rounded edges can make an
// insertion cheaper than the edge it replaces, so some moves are skipped.
fn pair(p: &Problem, a: &mut Tour, b: &mut Tour, penalty: i64) -> bool {
    let d = &p.d;
    let (la, lb) = (p.load(a), p.load(b));
    let excess = |load: i64| (load - p.cap).max(0);
    let old = excess(la) + excess(lb);
    let price = |w: i64| penalty * (excess(la - w) + excess(lb + w) - old);
    let mut best = None;
    let mut gain = 0;
    let mut consider = |g, m| {
        if g > gain {
            gain = g;
            best = Some(m);
        }
    };
    let mut insertion_a = Vec::with_capacity(b.len());
    let mut insertion_b = Vec::with_capacity(a.len());
    for (from, to, inserts, rev) in [
        (&*a, &*b, &mut insertion_b, false),
        (&*b, &*a, &mut insertion_a, true),
    ] {
        for (i, &x) in from.iter().enumerate() {
            let slots = positions(p, x, to);
            inserts.push(slots);
            let u = edge(from, i).0;
            let v = edge(from, i + 1).1;
            let saved = d[u][x] + d[x][v] - d[u][v];
            let sign = if rev { -1 } else { 1 };
            consider(
                saved - slots[0].0 - price(sign * p.q[x]),
                Change::Relocate(rev, i, 1, slots[0].1),
            );
            if v != 0 {
                let w = edge(from, i + 2).1;
                let saved = d[u][x] + d[v][w] - d[u][w] - price(sign * (p.q[x] + p.q[v]));
                if saved > 0 {
                    for k in 0..=to.len() {
                        let (s, t) = edge(to, k);
                        consider(
                            saved + d[s][t] - d[s][x] - d[v][t],
                            Change::Relocate(rev, i, 2, k),
                        );
                    }
                }
            }
        }
    }
    let mut left_a = 0;
    for i in 0..=a.len() {
        let (u, x) = edge(a, i);
        let mut left_b = 0;
        for j in 0..=b.len() {
            let (v, y) = edge(b, j);
            let sum = d[u][x] + d[v][y];
            consider(
                sum - d[u][y] - d[v][x] - price(la - left_a - lb + left_b),
                Change::Tails(i, j, false),
            );
            consider(
                sum - d[u][v] - d[x][y] - price(la - left_a - left_b),
                Change::Tails(i, j, true),
            );
            if x != 0 && y != 0 {
                let (s, t) = (edge(a, i + 1).1, edge(b, j + 1).1);
                let saved = sum + d[x][s] + d[y][t] - d[u][s] - d[v][t] - price(p.q[x] - p.q[y]);
                if saved > 0 {
                    let (ca, ia) = replace(p, a, i, y, &insertion_a[j]);
                    let (cb, ib) = replace(p, b, j, x, &insertion_b[i]);
                    consider(saved - ca - cb, Change::Exchange(i, j, ia, ib));
                }
            }
            left_b += p.q[y];
        }
        left_a += p.q[x];
    }
    match best {
        None => return false,
        Some(Change::Relocate(reverse, i, len, j)) => {
            let (src, dst) = if reverse {
                (&mut *b, &mut *a)
            } else {
                (&mut *a, &mut *b)
            };
            dst.splice(j..j, src.drain(i..i + len));
        }
        Some(Change::Exchange(i, j, ia, ib)) => {
            let x = a.remove(i);
            let y = b.remove(j);
            a.insert(ia, y);
            b.insert(ib, x);
        }
        Some(Change::Tails(i, j, reverse)) => {
            let k = if reverse {
                b.reverse();
                b.len() - j
            } else {
                j
            };
            let tail = a.split_off(i);
            a.extend(b.drain(k..));
            b.extend(tail);
        }
    }
    p.two_opt(a);
    p.two_opt(b);
    true
}

// Remove either an entire route or strings of nearby customers. Repair by
// cheapest insertion, occasionally choosing a different basin by allowing
// a temporary capacity violation.
fn rebuild(p: &Problem, group: &mut Plan, anchor: usize, rng: &mut Random, price: i64) -> bool {
    let mut loose = Vec::new();
    let drop = group.len() > 1 && rng.below(4) == 0;
    if drop {
        let i = rng.below(group.len());
        loose = group.swap_remove(i);
        if group.iter().map(|r| p.load(r)).sum::<i64>() + p.load(&loose)
            > p.cap * group.len() as i64
        {
            group.push(vec![]);
        }
    } else {
        let radius = 1 + rng.below(5);
        for r in group.iter_mut() {
            if rng.below(2) == 0 {
                r.reverse();
            }
            let k = r
                .iter()
                .enumerate()
                .min_by_key(|&(_, &v)| p.d[anchor][v])
                .unwrap()
                .0;
            let len = (1 + rng.below(radius)).min(r.len());
            let begin = k.saturating_sub(rng.below(len)).min(r.len() - len);
            loose.extend(r.drain(begin..begin + len));
        }
    }
    if rng.below(10) == 0 {
        group.push(vec![]);
    }
    rng.shuffle(&mut loose);
    if rng.below(3) == 0 {
        loose.sort_by_key(|&x| -p.q[x]);
    }
    let mut loads: Vec<_> = group.iter().map(|r| p.load(r)).collect();
    for x in loose {
        let mut best = (i64::MAX, 0, 0);
        for (i, r) in group.iter().enumerate() {
            let extra = p.q[x] - (p.cap - loads[i]).clamp(0, p.q[x]);
            let (c, k) = positions(p, x, r)[0];
            best = best.min((c + price * extra, i, k));
        }
        let (_, i, k) = best;
        loads[i] += p.q[x];
        group[i].insert(k, x);
    }
    for r in group.iter_mut() {
        p.two_opt(r);
    }
    for cost in [price, 1_000_000_000] {
        for _ in 0..6 {
            let mut changed = false;
            for i in 1..group.len() {
                let (before, after) = group.split_at_mut(i);
                for b in before {
                    changed |= pair(p, &mut after[0], b, cost);
                }
            }
            if !changed {
                break;
            }
        }
        if group.iter().all(|r| p.load(r) <= p.cap) {
            group.retain(|r| !r.is_empty());
            return true;
        }
    }
    false
}

pub(super) fn optimize(p: &Problem, start: &Plan, seed: u64) -> Plan {
    let mut rng = Random(seed);
    let mut best = start.clone();
    let mut best_cost = p.cost(start);
    let mut work = best.clone();
    let mut cost = best_cost;
    let n = p.q.len() - 1;
    let mean = (cost / n as i64).max(1);
    let unit = (cost / p.q.iter().sum::<i64>().max(1)).max(1);
    let size = n.div_ceil(start.len());
    // A pair scan is quadratic in the typical number of customers per route.
    let rounds = (2200 + n * 7) * 100 / (size * size).clamp(60, 360);
    for step in 0..rounds {
        let anchor = 1 + rng.below(n);
        if step == rounds / 2 {
            work.clone_from(&best);
            cost = best_cost;
        }
        let mut order: Vec<_> = work
            .iter()
            .enumerate()
            .map(|(i, r)| {
                let near = r.iter().map(|&x| p.d[anchor][x]).min().unwrap();
                (near, i)
            })
            .collect();
        let count = (2 + rng.below(if size < 7 { 6 } else { 4 })).min(work.len());
        order.select_nth_unstable(count - 1);
        let mut ids: Vec<_> = order[..count].iter().map(|&(_, i)| i).collect();
        ids.sort_unstable();
        rng.shuffle(&mut ids);
        let mut group: Plan = ids.iter().map(|&i| work[i].clone()).collect();
        let prev = p.cost(&group);
        let price = [unit / 4, unit / 2, unit, unit * 2, 1_000_000_000][rng.below(5)].max(1);
        if !rebuild(p, &mut group, anchor, &mut rng, price) {
            continue;
        }
        let delta = p.cost(&group) - prev;
        if delta > 0 {
            // Integer approximation to simulated annealing. The acceptance
            // probability is approximately (1 + delta / (4 * temp))^-4.
            let temp = ((rounds - step) as i64 * mean / (rounds as i64 * 22)).max(1);
            if (0..4).any(|_| rng.below((4 * temp + delta) as usize) >= (4 * temp) as usize) {
                continue;
            }
        }
        cost += delta;
        ids.sort_unstable();
        for &i in ids.iter().rev() {
            work.swap_remove(i);
        }
        work.extend(group);
        if cost < best_cost {
            best_cost = cost;
            best.clone_from(&work);
        }
    }
    best
}

#[cfg(test)]
mod tests {
    use super::*;

    fn example(n: usize) -> Problem {
        let d = (0..=n)
            .map(|i| {
                (0..=n)
                    .map(|j| {
                        let x = (i * 11 % 13) as i64 - (j * 11 % 13) as i64;
                        let y = (i * i % 23) as i64 - (j * j % 23) as i64;
                        (x * x + y * y).isqrt()
                    })
                    .collect()
            })
            .collect();
        Problem {
            d,
            q: (0..=n).map(|i| (i * 3 % 8) as i64).collect(),
            cap: 12,
        }
    }

    #[test]
    fn three_cheapest_slots_match_exhaustive_reinsertion() {
        let p = example(25);
        for len in 1..16 {
            let r: Tour = (1..=len).collect();
            for x in 16..=25 {
                let slots = positions(&p, x, &r);
                for k in 0..len {
                    let mut other = r.clone();
                    other.remove(k);
                    let (cost, at) = replace(&p, &r, k, x, &slots);
                    let before = p.cost(&vec![other.clone()]);
                    let optimum = (0..=other.len())
                        .map(|i| {
                            let mut candidate = other.clone();
                            candidate.insert(i, x);
                            p.cost(&vec![candidate]) - before
                        })
                        .min()
                        .unwrap();
                    assert_eq!(optimum, cost);
                    other.insert(at, x);
                    assert_eq!(p.cost(&vec![other]) - before, optimum);
                }
            }
        }
    }

    #[test]
    fn pair_moves_strictly_improve_the_penalized_objective() {
        let p = example(16);
        let mut rng = Random(42);
        let mut nodes: Tour = (1..=16).collect();
        for penalty in [1, 7, 1_000_000_000] {
            let score = |a: &Tour, b: &Tour| {
                p.cost(&vec![a.clone(), b.clone()])
                    + penalty * ((p.load(a) - p.cap).max(0) + (p.load(b) - p.cap).max(0))
            };
            for k in 0..=16 {
                rng.shuffle(&mut nodes);
                let (mut a, mut b) = (nodes[..k].to_vec(), nodes[k..].to_vec());
                let mut last = score(&a, &b);
                while pair(&p, &mut a, &mut b, penalty) {
                    let next = score(&a, &b);
                    assert!(next < last);
                    last = next;
                    let mut visits = [a.clone(), b.clone()].concat();
                    visits.sort_unstable();
                    assert_eq!(visits, (1..=16).collect::<Tour>());
                }
            }
        }
    }

    #[test]
    fn seeded_search_keeps_a_feasible_incumbent() {
        for n in [1, 12, 27] {
            let p = example(n);
            let start = p.propose("iterated");
            let best = optimize(&p, &start, 42);
            assert_eq!(optimize(&p, &start, 42), best);
            assert!(p.cost(&best) <= p.cost(&start));
            assert!(best.iter().all(|r| !r.is_empty() && p.load(r) <= p.cap));
            let mut nodes = best.concat();
            nodes.sort_unstable();
            assert_eq!(nodes, (1..=n).collect::<Tour>());
        }
    }
}
