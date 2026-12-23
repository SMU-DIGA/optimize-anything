//! Violated capacity cuts and subset-row cuts of a relaxed solution.
use super::{Cut, Task};

/// Least number of vehicles for the loads of a set.
pub fn need(t: &Task, set: &[u32]) -> i64 {
    let sum = |k: usize| set.iter().map(|&c| t.loads[c as usize][k]).sum::<i64>();
    let count = |load: i64| -(-load).div_euclid(t.capacity.max(1));
    count(sum(0)).max(count(sum(1)))
}

/// Sets that too few arcs leave, by greedy growth from every customer along the strongest links
/// (Augerat et al. 1998). Only customers that must be visited count.
pub fn sets(t: &Task, support: &[(f64, &[u32])], known: &[Cut]) -> Vec<Cut> {
    let (n, w) = (t.n, t.n + 1);
    let mut x = vec![0.0f64; w * w];
    for (y, route) in support {
        for (a, b) in std::iter::once(&0).chain(*route).zip(route.iter().chain([&0])) {
            x[*a as usize * w + *b as usize] += y;
            x[*b as usize * w + *a as usize] += y;
        }
    }
    let must = |c: usize| t.prize[c].is_none();
    let next: Vec<Vec<(usize, f64)>> = (0..w).map(|a| (1..w).filter(|&b| must(b) && x[a * w + b] > 1e-6).map(|b| (b, x[a * w + b])).collect()).collect();
    let mut found: Vec<(f64, Vec<u32>, i64)> = Vec::new();
    let mut link = vec![0.0f64; w];
    let mut inside = vec![false; w];
    for s in (1..w).filter(|&s| must(s)) {
        // The second start keeps away from the strongest partner of the first customer.
        let partner = next[s].iter().max_by(|a, b| a.1.total_cmp(&b.1)).map(|e| e.0);
        for avoid in [None, partner] {
            let (mut set, mut border): (Vec<u32>, Vec<usize>) = (Vec::new(), Vec::new());
            let (mut leaving, mut load, mut c) = (0.0, [0i64; 2], s);
            while set.len() + 1 < n {
                inside[c] = true;
                leaving += 2.0 - 2.0 * link[c];
                (0..2).for_each(|k| load[k] += t.loads[c][k]);
                set.push(c as u32);
                border.retain(|&b| b != c);
                for &(b, v) in &next[c] {
                    if link[b] == 0.0 && !inside[b] {
                        border.push(b);
                    }
                    link[b] += v;
                }
                let count = load.iter().map(|&q| -(-q).div_euclid(t.capacity.max(1))).max().unwrap_or(0);
                if 2.0 * count as f64 - leaving > 0.02 {
                    let mut set = set.clone();
                    set.sort_unstable();
                    found.push((2.0 * count as f64 - leaving, set, count));
                }
                let best = border.iter().copied().filter(|&b| Some(b) != avoid || set.len() > 3).max_by(|&a, &b| link[a].total_cmp(&link[b]));
                let Some(b) = best else { break };
                c = b;
            }
            for c in set.iter().map(|&c| c as usize).chain(border) {
                (link[c], inside[c]) = (0.0, false);
            }
        }
    }
    found.sort_by(|a, b| b.0.total_cmp(&a.0).then(a.1.len().cmp(&b.1.len())));
    let mut out: Vec<Cut> = Vec::new();
    let mut hits = vec![0u8; w];
    for (_, set, need) in found {
        if out.len() >= 30 {
            break;
        }
        if set.iter().all(|&c| hits[c as usize] >= 4) || known.iter().chain(&out).any(|c| c.need > 0 && c.set == set) {
            continue;
        }
        set.iter().for_each(|&c| hits[c as usize] = hits[c as usize].saturating_add(1));
        out.push(Cut::new(n, set, need));
    }
    out
}

/// Triples of customers of which routes serve more than one pair.
pub fn triples(t: &Task, support: &[(f64, &[u32])], known: &[Cut], most: usize) -> Vec<Cut> {
    if most == 0 {
        return Vec::new();
    }
    let w = t.n + 1;
    // Weight of the routes with both customers.
    let mut both = vec![0.0f64; w * w];
    let mut on: Vec<Vec<u32>> = vec![Vec::new(); w];
    for (i, (y, route)) in support.iter().enumerate() {
        let mut set = route.to_vec();
        set.sort_unstable();
        set.dedup();
        for (i, &a) in set.iter().enumerate() {
            set[i + 1..].iter().for_each(|&b| both[a as usize * w + b as usize] += y);
        }
        set.iter().for_each(|&c| on[c as usize].push(i as u32));
    }
    let mut found: Vec<(f64, [u32; 3])> = Vec::new();
    for a in 1..w {
        let partners: Vec<usize> = (a + 1..w).filter(|&b| both[a * w + b] > 0.0).collect();
        for (i, &b) in partners.iter().enumerate() {
            for &c in &partners[i + 1..] {
                let sum = both[a * w + b] + both[a * w + c] + both[b * w + c];
                if sum <= 1.05 {
                    continue;
                }
                let all: f64 = on[a].iter().filter(|r| on[b].binary_search(r).is_ok() && on[c].binary_search(r).is_ok()).map(|&r| support[r as usize].0).sum();
                if sum - 2.0 * all > 1.05 {
                    found.push((sum - 2.0 * all, [a as u32, b as u32, c as u32]));
                }
            }
        }
    }
    found.sort_by(|a, b| b.0.total_cmp(&a.0).then(a.1.cmp(&b.1)));
    let mut out: Vec<Cut> = Vec::new();
    let mut hits = vec![0u8; w];
    for (_, set) in found {
        if out.len() >= most {
            break;
        }
        if set.iter().any(|&c| hits[c as usize] >= 3) || known.iter().any(|c| c.need == 0 && c.set == set) {
            continue;
        }
        set.iter().for_each(|&c| hits[c as usize] += 1);
        out.push(Cut::new(t.n, set.to_vec(), 0));
    }
    out
}
