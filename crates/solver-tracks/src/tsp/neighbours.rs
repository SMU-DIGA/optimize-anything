//! Space-filling order, nearest neighbours and the greedy edge tour.
use super::{Metric, Problem, NONE};
use crate::util::Rng;

/// Order of the points along a Hilbert curve.
pub fn curve(points: &[[f64; 2]]) -> Vec<u32> {
    let mut low = [f64::INFINITY; 2];
    let mut high = [f64::NEG_INFINITY; 2];
    for p in points {
        for k in 0..2 {
            low[k] = low[k].min(p[k]);
            high[k] = high[k].max(p[k]);
        }
    }
    let span = (high[0] - low[0]).max(high[1] - low[1]).max(1e-9);
    let key = |p: &[f64; 2]| {
        let mut x = ((p[0] - low[0]) / span * 65535.0) as u32;
        let mut y = ((p[1] - low[1]) / span * 65535.0) as u32;
        let mut d = 0u64;
        let mut s = 1u32 << 15;
        while s > 0 {
            let (rx, ry) = (u32::from(x & s > 0), u32::from(y & s > 0));
            d += u64::from(s) * u64::from(s) * u64::from((3 * rx) ^ ry);
            if ry == 0 {
                if rx == 1 {
                    (x, y) = (65535 - x, 65535 - y);
                }
                (x, y) = (y, x);
            }
            s >>= 1;
        }
        d
    };
    let mut order: Vec<(u64, u32)> = points.iter().enumerate().map(|(i, p)| (key(p), i as u32)).collect();
    order.sort_unstable();
    order.into_iter().map(|o| o.1).collect()
}

/// A k-d tree over some of the cities. It adapts to clusters, where a uniform grid does not.
struct Tree<'a> {
    xy: &'a [[f64; 2]],
    items: Vec<u32>,
    axis: Vec<u8>,
}

const LEAF: usize = 6;

/// Quadrant of `p` seen from `q`: bit 0 for right, bit 1 for above.
fn sector(q: [f64; 2], p: [f64; 2]) -> usize {
    usize::from(p[0] >= q[0]) + 2 * usize::from(p[1] >= q[1])
}

impl<'a> Tree<'a> {
    fn new(xy: &'a [[f64; 2]], items: Vec<u32>) -> Self {
        let mut t = Tree { xy, axis: vec![0; items.len()], items };
        t.build(0, t.items.len());
        t
    }

    fn build(&mut self, lo: usize, hi: usize) {
        if hi - lo <= LEAF {
            return;
        }
        let mut spread = [0.0; 2];
        for (k, s) in spread.iter_mut().enumerate() {
            let values = self.items[lo..hi].iter().map(|&c| self.xy[c as usize][k]);
            let (a, b) = values.fold((f64::INFINITY, f64::NEG_INFINITY), |(a, b), v| (a.min(v), b.max(v)));
            *s = b - a;
        }
        let k = usize::from(spread[1] > spread[0]);
        let mid = (lo + hi) / 2;
        let xy = self.xy;
        self.items[lo..hi].select_nth_unstable_by(mid - lo, |&a, &b| xy[a as usize][k].total_cmp(&xy[b as usize][k]));
        self.axis[mid] = k as u8;
        self.build(lo, mid);
        self.build(mid + 1, hi);
    }

    /// Keeps the `k` nearest cities of a quadrant around `c`, or of the plane, in
    /// `best`, sorted by squared distance.
    fn query(&self, lo: usize, hi: usize, c: u32, quadrant: Option<usize>, k: usize, best: &mut Vec<(f64, u32)>) {
        let q = self.xy[c as usize];
        let mut offer = |i: usize| {
            let o = self.items[i];
            let p = self.xy[o as usize];
            let d = (p[0] - q[0]).powi(2) + (p[1] - q[1]).powi(2);
            if quadrant.is_some_and(|w| w != sector(q, p)) {
                return;
            }
            if o != c && (best.len() < k || d < best[k - 1].0) {
                best.truncate(k - 1);
                let at = best.partition_point(|b| b.0 <= d);
                best.insert(at, (d, o));
            }
        };
        if hi - lo <= LEAF {
            (lo..hi).for_each(offer);
            return;
        }
        let mid = (lo + hi) / 2;
        offer(mid);
        let axis = self.axis[mid] as usize;
        let away = q[axis] - self.xy[self.items[mid] as usize][axis];
        let (first, second) = if away < 0.0 { ((lo, mid), (mid + 1, hi)) } else { ((mid + 1, hi), (lo, mid)) };
        self.query(first.0, first.1, c, quadrant, k, best);
        // A quadrant that points away from the splitting line has nothing behind it.
        let outside = quadrant.is_some_and(|w| if w >> axis & 1 == 1 { away > 0.0 } else { away < 0.0 });
        if !outside && (best.len() < k || away * away <= best[k - 1].0) {
            self.query(second.0, second.1, c, quadrant, k, best);
        }
    }
}

/// The `k` nearest members of `items` for each of them, nearest first.
fn nearest(p: &Problem, items: &[u32], k: usize, mut each: impl FnMut(u32, &[(f64, u32)])) {
    let geometric = !matches!(p.metric, Metric::Explicit) && (p.metric != Metric::Geo || p.matrix.is_empty());
    let tree = geometric.then(|| Tree::new(&p.xy, items.to_vec()));
    let mut best = Vec::new();
    for &c in items {
        best.clear();
        if let Some(t) = &tree {
            t.query(0, items.len(), c, None, k, &mut best);
        } else {
            best.extend(items.iter().filter(|&&o| o != c).map(|&o| (p.d(c, o) as f64, o)));
            let by = |a: &(f64, u32), b: &(f64, u32)| a.0.total_cmp(&b.0).then(a.1.cmp(&b.1));
            if best.len() > k {
                best.select_nth_unstable_by(k, by);
                best.truncate(k);
            }
            best.sort_unstable_by(by);
        }
        each(c, &best);
    }
}

/// Candidate neighbours of every city in a flat table of `k` columns.
pub struct Near {
    pub k: usize,
    pub city: Vec<u32>,
    pub dist: Vec<i32>,
}

impl Near {
    pub fn new(p: &Problem, k: usize) -> Self {
        let k = k.min(p.n - 1);
        let mut near = Near { k, city: vec![0; p.n * k], dist: vec![0; p.n * k] };
        let all: Vec<u32> = (0..p.n as u32).collect();
        let tree = (p.metric != Metric::Explicit).then(|| Tree::new(&p.xy, all.clone()));
        let (mut row, mut part) = (Vec::new(), Vec::new());
        nearest(p, &all, k, |c, list| {
            row.clear();
            // Clusters hide the way out of them, so two cities of every quadrant come first.
            if let Some(t) = &tree {
                for w in 0..4 {
                    part.clear();
                    t.query(0, all.len(), c, Some(w), 2, &mut part);
                    row.extend(part.iter().map(|b| b.1));
                }
            }
            for &(_, o) in list {
                if row.len() < k && !row.contains(&o) {
                    row.push(o);
                }
            }
            row.sort_by_cached_key(|&o| (p.d(c, o), o));
            for (j, &o) in row.iter().take(k).enumerate() {
                near.city[c as usize * k + j] = o;
                near.dist[c as usize * k + j] = p.d(c, o) as i32;
            }
        });
        near
    }

    #[inline]
    pub fn row(&self, c: u32) -> impl Iterator<Item = (u32, i64)> + '_ {
        let a = c as usize * self.k;
        self.city[a..a + self.k].iter().zip(&self.dist[a..a + self.k]).map(|(&o, &d)| (o, i64::from(d)))
    }

    /// Keeps the seven neighbours that are cheapest under the node prices of the
    /// 1-tree ascent, a cheap stand-in for the alpha measure of Helsgaun 2000.
    pub fn reorder(&mut self, p: &Problem, pi: &[i64], scale: i64) {
        let keep = self.k.min(7);
        let (mut city, mut dist) = (Vec::with_capacity(p.n * keep), Vec::with_capacity(p.n * keep));
        for c in 0..p.n as u32 {
            let mut row: Vec<(i64, i64, u32)> =
                self.row(c).map(|(o, d)| (d * scale + pi[c as usize] + pi[o as usize], d, o)).collect();
            row.sort_unstable();
            row.truncate(keep);
            // The search stops at the first neighbour without gain, so true distances must ascend.
            row.sort_unstable_by_key(|r| r.1);
            city.extend(row.iter().map(|r| r.2));
            dist.extend(row.iter().map(|r| r.1 as i32));
        }
        *self = Near { k: keep, city, dist };
    }
}

/// Greedy edge construction. Fragments that the candidate edges leave open are
/// joined by repeating the construction on their end points.
/// With `noise`, edge lengths count up to a quarter longer at random.
pub fn greedy(p: &Problem, near: &Near, mut noise: Option<&mut Rng>) -> Result<Vec<u32>, String> {
    let n = p.n;
    let mut link = vec![[NONE; 2]; n];
    let mut other: Vec<u32> = (0..n as u32).collect(); // opposite end of the fragment of an end point
    let mut open = n;
    let mut join = |a: u32, b: u32, link: &mut Vec<[u32; 2]>| {
        let full = |c: u32| link[c as usize][1] != NONE;
        if full(a) || full(b) || other[a as usize] == b {
            return false;
        }
        for (x, y) in [(a, b), (b, a)] {
            let slot = usize::from(link[x as usize][0] != NONE);
            link[x as usize][slot] = y;
        }
        let (x, y) = (other[a as usize], other[b as usize]);
        other[x as usize] = y;
        other[y as usize] = x;
        true
    };
    let mut circuit = false;
    for (a, list) in p.fixed.iter().enumerate() {
        for &b in list.iter().filter(|&&b| b != NONE && b as usize > a) {
            if join(a as u32, b, &mut link) {
                open -= 1;
            } else if circuit || open > 1 {
                return Err("The fixed edges contain a short cycle".into());
            } else {
                circuit = true; // the fixed edges already are a complete tour
            }
        }
    }
    let mut edges: Vec<(i32, u32, u32)> = Vec::new();
    for c in 0..n as u32 {
        edges.extend(near.row(c).filter(|&(o, _)| c < o || !near.row(o).any(|r| r.0 == c)).map(|(o, d)| (d as i32, c, o)));
    }
    loop {
        if let Some(rng) = &mut noise {
            edges.iter_mut().for_each(|e| e.0 = (f64::from(e.0) * (1.0 + 0.25 * rng.unit())) as i32);
        }
        edges.sort_unstable();
        for (_, a, b) in edges.drain(..) {
            open -= usize::from(join(a, b, &mut link));
        }
        if open == 1 {
            break;
        }
        let ends: Vec<u32> = (0..n as u32).filter(|&c| link[c as usize][1] == NONE).collect();
        nearest(p, &ends, 6, |c, list| edges.extend(list.iter().map(|&(_, o)| (p.d(c, o) as i32, c, o))));
    }
    let start = (0..n).find(|&c| link[c][1] == NONE).unwrap_or(0) as u32;
    let (mut tour, mut last, mut c) = (Vec::with_capacity(n), NONE, start);
    while tour.len() < n {
        tour.push(c);
        let l = link[c as usize];
        (last, c) = (c, if l[0] == last { l[1] } else { l[0] });
    }
    Ok(tour)
}
