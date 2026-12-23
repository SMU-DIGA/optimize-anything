//! Lower bound by minimum 1-trees under node prices (Held and Karp 1970, 1971).
//!
//! With integer prices `pi` and edge weights `scale * d + pi_i + pi_j`, the
//! weight of a minimum 1-tree less `2 * sum(pi)` is at most `scale` times the
//! length of any tour. Fixed edges are forced into the tree, which stays valid
//! because every feasible tour contains them.
use super::{neighbours::Near, Problem, NONE};
use crate::util::Clock;

pub struct Ascent {
    pub bound: i64,
    pub pi: Vec<i64>,
    pub scale: i64,
    pub special: u32,
}

const FORCE: i64 = 1 << 50;

/// Prim's algorithm on the complete graph without `special`, plus the two
/// cheapest edges at `special`. Returns the weight and fills the degrees.
fn one_tree(p: &Problem, pi: &[i64], scale: i64, special: u32, degree: &mut [i32]) -> i64 {
    let n = p.n;
    let weight = |a: u32, b: u32| {
        scale * p.d(a, b) + pi[a as usize] + pi[b as usize] - if p.is_fixed(a, b) { FORCE } else { 0 }
    };
    degree.fill(0);
    let mut rest: Vec<u32> = (0..n as u32).filter(|&c| c != special).collect();
    let mut last = rest.pop().unwrap_or(0);
    let mut key = vec![i64::MAX; rest.len()];
    let mut from = vec![last; rest.len()];
    let mut total = 0;
    while !rest.is_empty() {
        let (mut best, mut at) = (i64::MAX, 0);
        let shift = pi[last as usize];
        let row = if p.matrix.is_empty() { &[][..] } else { &p.matrix[last as usize * n..][..n] };
        for (i, &c) in rest.iter().enumerate() {
            let w = if row.is_empty() || !p.fixed.is_empty() {
                weight(last, c)
            } else {
                scale * i64::from(row[c as usize]) + shift + pi[c as usize]
            };
            if w < key[i] {
                (key[i], from[i]) = (w, last);
            }
            if key[i] < best {
                (best, at) = (key[i], i);
            }
        }
        total += best;
        last = rest.swap_remove(at);
        degree[last as usize] += 1;
        degree[from[at] as usize] += 1;
        key.swap_remove(at);
        from.swap_remove(at);
    }
    let mut two = [(i64::MAX, 0u32); 2];
    for c in (0..n as u32).filter(|&c| c != special) {
        let w = (weight(special, c), c);
        if w < two[0] {
            two = [w, two[0]];
        } else if w < two[1] {
            two[1] = w;
        }
    }
    degree[special as usize] = 2;
    two.iter().for_each(|t| degree[t.1 as usize] += 1);
    total + two[0].0 + two[1].0
}

/// The same tree over candidate edges only. Its weight is no valid bound, but
/// it is cheap enough to find good prices. `None` when they do not connect.
struct Sparse {
    edges: Vec<(u32, u32, i64)>,
    order: Vec<(i64, u32)>,
    root: Vec<u32>,
}

impl Sparse {
    fn new(p: &Problem, near: &Near, special: u32) -> Self {
        let mut edges = Vec::new();
        for c in 0..p.n as u32 {
            let extra = p.fixed.get(c as usize).into_iter().flatten().filter(|&&o| o != NONE).map(|&o| (o, p.d(c, o)));
            for (o, d) in near.row(c).chain(extra) {
                edges.push((c.min(o), c.max(o), d));
            }
        }
        // The two best edges at `special` may be any, so list them all.
        edges.extend((0..p.n as u32).filter(|&c| c != special).map(|c| (c.min(special), c.max(special), p.d(c, special))));
        edges.sort_unstable();
        edges.dedup();
        Sparse { order: (0..edges.len() as u32).map(|i| (0, i)).collect(), edges, root: vec![0; p.n] }
    }

    fn find(root: &mut [u32], mut c: u32) -> u32 {
        while root[c as usize] != c {
            root[c as usize] = root[root[c as usize] as usize];
            c = root[c as usize];
        }
        c
    }

    fn one_tree(&mut self, p: &Problem, pi: &[i64], scale: i64, special: u32, degree: &mut [i32]) -> Option<i64> {
        for o in &mut self.order {
            let (a, b, d) = self.edges[o.1 as usize];
            o.0 = scale * d + pi[a as usize] + pi[b as usize] - if p.is_fixed(a, b) { FORCE } else { 0 };
        }
        // The order changes little between steps, which the adaptive sort exploits.
        self.order.sort();
        self.root.iter_mut().enumerate().for_each(|(i, r)| *r = i as u32);
        degree.fill(0);
        let (mut total, mut left, mut own) = (0, p.n - 2, 2);
        for &(w, i) in &self.order {
            let (a, b, _) = self.edges[i as usize];
            if a == special || b == special {
                if own == 0 {
                    continue;
                }
                own -= 1;
            } else {
                let (x, y) = (Self::find(&mut self.root, a), Self::find(&mut self.root, b));
                if x == y || left == 0 {
                    continue;
                }
                self.root[x as usize] = y;
                left -= 1;
            }
            total += w;
            degree[a as usize] += 1;
            degree[b as usize] += 1;
            if left == 0 && own == 0 {
                return Some(total);
            }
        }
        None
    }
}

/// Subgradient ascent with Polyak steps towards `upper`.
pub fn ascend(p: &Problem, near: &Near, upper: i64, clock: &Clock) -> Ascent {
    let n = p.n;
    let force = FORCE * p.fixed.iter().flatten().filter(|&&o| o != NONE).count() as i64 / 2;
    // Prices stay far below the forcing term and sums far below overflow.
    let average = (upper / n as i64).abs().max(1);
    let scale = (100_000 / average).clamp(1, 1000);
    // A city far from its neighbours has expensive edges, which makes it a good special city.
    let special = (0..n as u32).max_by_key(|&c| near.row(c).nth(1).map(|r| r.1)).unwrap_or(0);
    let mut sparse = Sparse::new(p, near, special);
    let mut exact = n <= 200;
    let mut pi = vec![0i64; n];
    let mut degree = vec![0i32; n];
    let mut before = vec![0i32; n];
    // Best prices of the sparse phase and of the exact phase.
    let mut best = (i64::MIN, pi.clone());
    let mut proved: Option<(i64, Vec<i64>)> = None;
    let (mut lambda, mut stall) = (1.5f64, 0);
    let switch = clock.slice(0.6);
    let goal = scale * upper;
    let mut round = 0;
    loop {
        let sum: i64 = pi.iter().sum();
        let value = if exact {
            one_tree(p, &pi, scale, special, &mut degree)
        } else {
            match sparse.one_tree(p, &pi, scale, special, &mut degree) {
                Some(v) => v,
                None => {
                    exact = true;
                    continue;
                }
            }
        } - 2 * sum + force;
        if exact && proved.as_ref().is_none_or(|b| value > b.0) {
            proved = Some((value, pi.clone()));
        }
        if value > best.0 {
            stall = if value.saturating_sub(best.0) > (goal - value).max(0) / 1000 { 0 } else { stall + 1 };
            best = (value, pi.clone());
        } else {
            stall += 1;
        }
        round += 1;
        let norm: i64 = degree.iter().map(|&d| i64::from((d - 2) * (d - 2))).sum();
        let done = norm == 0 || lambda < 1e-3 || goal <= value;
        if !exact && (done || switch.over()) {
            (exact, lambda, stall) = (true, 0.05, 0);
            pi.clone_from(&best.1);
            best.0 = i64::MIN;
            continue;
        }
        if exact && (done || clock.over()) {
            break;
        }
        if stall > 12 {
            (lambda, stall) = (lambda * 0.6, 0);
            pi.clone_from(&best.1);
            continue; // the degrees belong to other prices
        }
        let step = lambda * (goal - value).max(scale) as f64 / norm as f64;
        for c in 0..n {
            let (now, old) = (degree[c] - 2, if round > 1 { before[c] - 2 } else { degree[c] - 2 });
            let move_by = step * (0.7 * f64::from(now) + 0.3 * f64::from(old));
            pi[c] = (pi[c] + move_by.round() as i64).clamp(-(1 << 40), 1 << 40);
        }
        before.copy_from_slice(&degree);
    }
    let (value, pi) = proved.unwrap_or((i64::MIN, best.1));
    Ascent { bound: value.div_euclid(scale) + i64::from(value.rem_euclid(scale) > 0), pi, scale, special }
}
