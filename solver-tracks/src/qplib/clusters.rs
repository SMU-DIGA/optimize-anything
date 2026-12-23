//! Partitions of a set, one binary per pair (Grötschel and Wakabayashi 1989).
//!
//! The three rows of every triangle say either that "together" is transitive,
//! `x + y - z <= 1`, or that "apart" is a metric, `z <= x + y`. The vertices are
//! rebuilt from the rows. Simulated annealing moves or swaps vertices between clusters
//! (de Amorim, Barthélemy and Ribeiro 1992), so the triangles always hold. All other
//! rows are penalised with weights that grow while a cooling ends in a violation.
use super::binary::{unit, Binary, Report, State};
use super::ordering::{label, Order, Triangles};
use crate::util::{Clock, Rng};
use std::collections::HashMap;

pub struct Clusters {
    pairs: Order,
    /// Value of a pair in one cluster.
    joint: f64,
    /// Rows other than the triangles.
    rest: Vec<usize>,
}

pub fn detect(b: &Binary) -> Option<Clusters> {
    let mut seen: HashMap<[u32; 3], u8> = HashMap::new();
    let mut joint = None;
    let mut rest = Vec::new();
    for r in 0..b.m() {
        let e: Vec<(u32, f64)> = b.row(r).collect();
        let plus = e.iter().filter(|t| t.1 == 1.0).count();
        let minus = e.iter().filter(|t| t.1 == -1.0).count();
        let (lo, hi) = b.sides(r);
        if e.len() != 3 || plus + minus != 3 || plus == 0 || plus == 3 || b.has_products(r) {
            rest.push(r);
            continue;
        }
        // With one variable against two others, `z - x - y <= top`.
        let (low, top) = if plus == 1 { (lo, hi) } else { (-hi, -lo) };
        let kind = if (0.0..1.0).contains(&top) && low <= -2.0 {
            0.0
        } else if (-1.0..0.0).contains(&low) && top >= 1.0 {
            1.0
        } else {
            rest.push(r);
            continue;
        };
        if joint.is_some_and(|j| j != kind) {
            return None;
        }
        joint = Some(kind);
        let odd = e.iter().position(|t| (t.1 == 1.0) == (plus == 1))?;
        let mut key = [e[0].0, e[1].0, e[2].0];
        key.sort_unstable();
        *seen.entry(key).or_insert(0) |= 1 << key.iter().position(|&k| k == e[odd].0)?;
    }
    let mut third: Triangles = HashMap::new();
    let mut near = Vec::new();
    for (k, _) in seen.iter().filter(|t| *t.1 == 7) {
        for (x, y, z) in [(0, 1, 2), (0, 2, 1), (1, 2, 0)] {
            third.insert((k[x], k[y]), (k[z], 0));
            third.insert((k[y], k[x]), (k[z], 0));
            if k[z] == 0 {
                near.push((k[x], k[y]));
            }
        }
    }
    near.sort_unstable();
    if near.is_empty() || seen.values().any(|&v| v != 7) {
        return None;
    }
    let pairs = label(0, &near, &third)?;
    let mut used = vec![false; b.n];
    let k = pairs.size;
    for u in 0..k {
        for v in 0..u {
            if std::mem::replace(&mut used[pairs.at(u, v).0], true) {
                return None;
            }
        }
    }
    let whole = b.n == k * (k - 1) / 2 && seen.len() == k * (k - 1) * (k - 2) / 6;
    whole.then_some(Clusters { pairs, joint: joint?, rest })
}

struct Walk<'a> {
    c: &'a Clusters,
    s: State<'a>,
    of: Vec<usize>,
    size: Vec<usize>,
    weight: Vec<f64>,
}

impl Walk<'_> {
    fn energy(&self) -> f64 {
        self.s.value + self.c.rest.iter().zip(&self.weight).map(|(&r, w)| w * self.s.miss(r, self.s.act[r])).sum::<f64>()
    }
    fn shift(&mut self, u: usize, to: usize) {
        let from = std::mem::replace(&mut self.of[u], to);
        for v in 0..self.of.len() {
            if v != u && (self.of[v] == from) != (self.of[v] == to) {
                self.s.flip(self.c.pairs.at(u, v).0);
            }
        }
        self.size[from] -= 1;
        self.size[to] += 1;
    }
}

pub fn search(b: &Binary, c: &Clusters, clock: &Clock, rng: &mut Rng, report: Report) {
    let k = c.pairs.size;
    let point = |of: &[usize]| {
        let mut x = vec![0.0; b.n];
        for u in 0..k {
            for v in 0..u {
                x[c.pairs.at(u, v).0] = if of[u] == of[v] { c.joint } else { 1.0 - c.joint };
            }
        }
        x
    };
    // At most `k` clusters, so an empty one stands for a new cluster.
    let of: Vec<usize> = (0..k).map(|_| rng.below((k / 4).max(1))).collect();
    let mut size = vec![0; k];
    of.iter().for_each(|&g| size[g] += 1);
    let mut w = Walk { c, s: State::new(b, point(&of), vec![true; b.m()], vec![0.0; b.m()]), of, size, weight: Vec::new() };
    let scale = unit(&w.s) * k as f64;
    // One violated unit of a row costs about as much as a vertex, relative to the size of the row.
    w.weight = c.rest.iter().map(|&r| scale / b.sides(r).0.abs().min(b.sides(r).1.abs()).max(1.0) * 10.0).collect();
    let mut best = f64::INFINITY;
    let mut sweeps = 100;
    while !clock.over() {
        let hot = scale * (0.1 + 0.4 * rng.unit());
        let step = 1e-3f64.powf(1.0 / sweeps as f64);
        let mut heat = hot;
        let mut now = w.energy();
        for _ in 0..sweeps {
            for _ in 0..k {
                if clock.over() {
                    return;
                }
                let u = rng.below(k);
                let v = rng.below(k);
                let (a, z) = (w.of[u], w.of[v]);
                let swap = a != z && rng.unit() < 0.4;
                let to = if a != z { z } else { rng.below(k) };
                if a == to {
                    continue;
                }
                w.shift(u, to);
                if swap {
                    w.shift(v, a);
                }
                let new = w.energy();
                if new <= now || rng.unit() < ((now - new) / heat).exp() {
                    now = new;
                    if w.s.value < best - 1e-9 && c.rest.iter().all(|&r| w.s.miss(r, w.s.act[r]) == 0.0) {
                        best = w.s.value;
                        report(&b.full(&w.s.x));
                    }
                } else {
                    if swap {
                        w.shift(v, z);
                    }
                    w.shift(u, a);
                }
            }
            heat *= step;
        }
        let bad: Vec<bool> = c.rest.iter().map(|&r| w.s.miss(r, w.s.act[r]) > 0.0).collect();
        w.weight.iter_mut().zip(&bad).for_each(|(w, &bad)| if bad { *w *= 2.0 } else { *w *= 0.95 });
        sweeps = (sweeps * 2).min(3200);
        w.s.refresh();
    }
}
