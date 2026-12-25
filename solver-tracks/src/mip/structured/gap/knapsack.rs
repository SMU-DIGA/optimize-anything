//! Facets of a knapsack that a point violates, each with a proof.
//!
//! Separation over the convex hull of a knapsack (Boyd, "Fenchel cutting planes for integer
//! programs", 1994; Avella, Boccia, Vasilyev, "A computational study of exact knapsack
//! separation for the generalized assignment problem", 2010): a small linear program finds
//! the row that cuts off the point most, with columns from a dynamic program. Its values
//! become integers, the dynamic program sets the right side again, and items outside the
//! point are lifted one after the other. The proof is a branch and bound tree on one row.
use super::super::{
    certify::{change, natural, Cut},
    lp::{Lp, Status},
};
use crate::util::Clock;

/// Largest coefficient of a row and most nodes of its proof.
const LARGEST: i64 = 60;
const NODES: usize = 400;
/// Most items for the separation without settled ones.
const WIDE: usize = 25;
const SCALE: i64 = 1 << 12;

/// An item of the row: column, weight, and value of the point.
#[derive(Clone, Copy)]
pub struct Item {
    pub column: usize,
    pub weight: i64,
    pub x: f64,
}

/// A violated row for the knapsack `room` in row `at` of the model, if there is one.
pub fn separate(items: &[Item], room: i64, at: usize, clock: &Clock) -> Option<Cut> {
    let part = |low: f64, high: f64| (0..items.len()).filter(|&k| items[k].x > low && items[k].x <= high).collect::<Vec<_>>();
    let (split, full) = (part(1e-6, 1.0 - 1e-6), part(1.0 - 1e-6, f64::INFINITY));
    if split.is_empty() {
        return None;
    }
    // First with the whole items settled, which is quick, then with all of them.
    facet(items, &split, &full, room, at, clock).or_else(|| {
        let inside = part(1e-6, f64::INFINITY);
        if full.is_empty() || inside.len() > WIDE { None } else { facet(items, &inside, &[], room, at, clock) }
    })
}

/// A row over the items `inside`, for the room that `full` leaves, lifted to all items.
fn facet(items: &[Item], inside: &[usize], full: &[usize], room: i64, at: usize, clock: &Clock) -> Option<Cut> {
    let mut left = room - full.iter().map(|&k| items[k].weight).sum::<i64>();
    let mut factor: Vec<(usize, i64)> = inside.iter().copied().filter(|&k| items[k].weight > left).map(|k| (k, 1)).collect();
    // Such an item alone is too heavy for what is left, so it cannot join the whole ones.
    let small: Vec<usize> = inside.iter().copied().filter(|&k| items[k].weight <= left).collect();
    if factor.is_empty() {
        if left < 0 || small.iter().map(|&k| items[k].weight).sum::<i64>() <= left {
            return None;
        }
        factor = small.iter().copied().zip(integral(&steepest(items, &small, left, clock)?)?).collect();
    }
    // best[c] is the largest value within weight c.
    let mut best = vec![0i64; room as usize + 1];
    for &(k, p) in &factor {
        add(&mut best, items[k].weight, p);
    }
    let mut most = best[left.max(0) as usize];
    let mut order = full.to_vec();
    order.sort_by_key(|&k| (std::cmp::Reverse(items[k].weight), items[k].column));
    for k in order {
        left += items[k].weight;
        let p = best[left.max(0) as usize] - most;
        if p > 0 {
            add(&mut best, items[k].weight, p);
            factor.push((k, p));
            most += p;
        }
    }
    let value: f64 = factor.iter().map(|&(k, p)| items[k].x * p as f64).sum();
    if left != room || value < most as f64 * (1.0 + 1e-3) + 1e-3 {
        return None;
    }
    // Heavy items get the largest coefficients, so they come first.
    let mut rest: Vec<usize> = (0..items.len()).filter(|&k| items[k].weight > 0 && factor.iter().all(|e| e.0 != k)).collect();
    rest.sort_by_key(|&k| (std::cmp::Reverse(items[k].weight), items[k].column));
    let bare = factor.len();
    for k in rest {
        let w = items[k].weight;
        let p = if w > room { most } else { most - best[(room - w) as usize] };
        if p > 0 {
            add(&mut best, w, p);
            factor.push((k, p));
        }
    }
    let cut = |chosen: &[(usize, i64)]| {
        let mut factor = vec![0; items.len()];
        chosen.iter().for_each(|&(k, p)| factor[k] = p);
        prove(items, &factor, room, most, at)
    };
    cut(&factor).or_else(|| cut(&factor[..bare]))
}

fn add(best: &mut [i64], weight: i64, value: i64) {
    for c in (weight as usize..best.len()).rev() {
        best[c] = best[c].max(best[c - weight as usize] + value);
    }
}

/// Coefficients of the row `p x <= 1` that holds for the knapsack and has the largest value at the point.
fn steepest(items: &[Item], inside: &[usize], room: i64, clock: &Clock) -> Option<Vec<f64>> {
    let m = inside.len();
    // Sets of items within the room. Every item is in one of them.
    let mut sets: Vec<Vec<usize>> = Vec::new();
    for first in 0..m {
        let mut load = items[inside[first]].weight;
        if load > room {
            return None;
        }
        let mut set = vec![first];
        for k in (0..m).filter(|&k| k != first) {
            if load + items[inside[k]].weight <= room {
                load += items[inside[k]].weight;
                set.push(k);
            }
        }
        sets.push(set);
    }
    for _ in 0..200 {
        let columns = sets.iter().map(|s| s.iter().map(|&k| (k, -1.0)).collect()).collect();
        let rhs = inside.iter().map(|&k| -items[k].x).collect();
        let mut lp = Lp::new(columns, vec![1.0; sets.len()], vec![2.0; sets.len()], rhs, &vec![false; m]);
        if lp.solve(f64::INFINITY, 2000, clock) != Status::Optimal || lp.value < 1.0 + 1e-4 {
            return None;
        }
        let p: Vec<f64> = lp.prices().iter().map(|y| (-y).max(0.0)).collect();
        // The best set for these values by dynamic programming with a record of choices.
        let width = room as usize + 1;
        let mut best = vec![0.0; width];
        let mut taken = vec![false; m * width];
        for (k, &v) in p.iter().enumerate() {
            let w = items[inside[k]].weight as usize;
            for c in (w..width).rev() {
                if best[c - w] + v > best[c] + 1e-12 {
                    best[c] = best[c - w] + v;
                    taken[k * width + c] = true;
                }
            }
        }
        if best[width - 1] <= 1.0 + 1e-7 {
            return Some(p);
        }
        let (mut c, mut set) = (width - 1, Vec::new());
        for k in (0..m).rev() {
            if taken[k * width + c] {
                set.push(k);
                c -= items[inside[k]].weight as usize;
            }
        }
        sets.push(set);
    }
    None
}

/// The values as small integers with a common factor.
fn integral(value: &[f64]) -> Option<Vec<i64>> {
    let top = value.iter().copied().fold(0.0, f64::max);
    if top <= 0.0 {
        return None;
    }
    (1..=LARGEST).find_map(|k| {
        let f = k as f64 / top;
        value.iter().all(|v| (v * f - (v * f).round()).abs() < 1e-4).then(|| value.iter().map(|v| (v * f).round() as i64).collect())
    })
}

/// Shows by branch and bound that the items inside the room have at most the value `most`.
fn prove(items: &[Item], factor: &[i64], room: i64, most: i64, at: usize) -> Option<Cut> {
    let mut order: Vec<usize> = (0..items.len()).filter(|&k| items[k].weight > 0).collect();
    order.sort_by(|&a, &b| (factor[b] * items[a].weight).cmp(&(factor[a] * items[b].weight)).then(items[a].column.cmp(&items[b].column)));
    let mut tree = Tree { items, factor, at, target: 1 - SCALE * (most + 1), proof: Vec::new(), nodes: 0 };
    tree.node(order, Vec::new(), room, 0, 0).then(|| Cut {
        row: items.iter().zip(factor).filter(|e| *e.1 != 0).map(|(i, &p)| (i.column, -p)).collect(),
        low: -most,
        scale: SCALE,
        target: tree.target,
        proof: tree.proof,
    })
}

struct Tree<'a> {
    items: &'a [Item],
    factor: &'a [i64],
    at: usize,
    target: i64,
    proof: Vec<u8>,
    nodes: usize,
}

impl Tree<'_> {
    /// `free` is sorted by value per weight, `gone` are the settled columns, `price` is that of the parent.
    fn node(&mut self, mut free: Vec<usize>, mut gone: Vec<usize>, mut room: i64, mut value: i64, mut price: i64) -> bool {
        loop {
            self.nodes += 1;
            if self.nodes > NODES {
                return false;
            }
            // Price of the item that no longer fits, or enough to close a node without room.
            let mut left = room;
            let split = free.iter().copied().find(|&k| {
                left -= self.items[k].weight;
                left < 0
            });
            let new = if room < 0 {
                -((SCALE * value - self.target.abs()).abs() + SCALE)
            } else {
                split.map_or(0, |k| -(SCALE * self.factor[k] / self.items[k].weight))
            };
            change(&mut self.proof, &if new == price { vec![] } else { vec![(self.at, new - price)] });
            price = new;
            let cost = |k: usize| -SCALE * self.factor[k] - price * self.items[k].weight;
            let bound = -SCALE * value + price * room + free.iter().map(|&k| cost(k).min(0)).sum::<i64>();
            let gap = self.target - bound;
            if gap <= 0 {
                return true;
            }
            let before = free.len();
            for &k in &free {
                let r = cost(k);
                if r.abs() >= gap {
                    gone.push(self.items[k].column);
                    if r < 0 {
                        room -= self.items[k].weight;
                        value += self.factor[k];
                    }
                }
            }
            free.retain(|&k| cost(k).abs() < gap);
            let Some(k) = split.filter(|k| free.contains(k)) else {
                if free.len() < before {
                    continue;
                }
                return false;
            };
            let column = self.items[k].column;
            let place = column - gone.iter().filter(|&&g| g < column).count();
            // Without the item first.
            natural(&mut self.proof, 3 + 2 * place as u64);
            free.retain(|&f| f != k);
            gone.push(column);
            if !self.node(free.clone(), gone.clone(), room, value, price) {
                return false;
            }
            room -= self.items[k].weight;
            value += self.factor[k];
        }
    }
}
