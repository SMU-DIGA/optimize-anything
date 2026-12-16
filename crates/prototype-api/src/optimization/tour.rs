//! Symmetric integer TSP. v20 tour exchanges and Held–Karp prices, with
//! v21 binary edge splits. Replay uses Kruskal, not the proposal's Prim tree.
use serde::{Deserialize, Serialize};
use solver_core::Rational;
use std::sync::atomic::{AtomicBool, Ordering};

type Matrix = Vec<Vec<i64>>;
const SCALE: i64 = 65536;
const PRICE_LIMIT: i64 = 1_000_000_000_000_000;
const EDGE_PRICE: i64 = 10_000_000_000_000_000;
const MAX_NODES: usize = 63;
const MAX_DEPTH: usize = 14;

#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TourCertificate {
    pub tour: Vec<usize>,
    // Preorder. A split must have both the forbidden and required subtrees.
    nodes: Vec<Node>,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct Node {
    prices: Vec<i64>,
    split: Option<[usize; 2]>,
}

pub(super) fn matrix(
    name: &str,
    cities: &[String],
    distances: &[Vec<String>],
) -> Result<Matrix, String> {
    let n = cities.len();
    if !(8..=150).contains(&n)
        || name.len() > 200
        || cities.iter().any(|s| s.is_empty() || s.len() > 48)
        || distances.len() != n
        || distances.iter().any(|r| r.len() != n)
    {
        return Err("大型旅行商需要 8–150 个城市、有效的名称和完整的对称距离矩阵".into());
    }
    let mut d = vec![vec![0; n]; n];
    for (i, row) in distances.iter().enumerate() {
        for (j, v) in row.iter().enumerate() {
            let w = v.parse::<Rational>().map_err(|e| e.to_string())?;
            if !w.is_integer() || !(0..=1_000_000_000).contains(&w.numerator()) {
                return Err("8 个城市以上要求距离为 0–1,000,000,000 的整数".into());
            }
            d[i][j] = w.numerator() as i64;
            if (i == j && d[i][j] != 0) || (i > j && d[i][j] != d[j][i]) {
                return Err("8 个城市以上要求距离矩阵对称且对角线为零".into());
            }
        }
    }
    Ok(d)
}

fn check_cancel(cancel: &AtomicBool) -> Result<(), String> {
    if cancel.load(Ordering::Relaxed) {
        Err("旅行商计算已取消".into())
    } else {
        Ok(())
    }
}

fn cost(d: &Matrix, t: &[usize]) -> i64 {
    (0..t.len()).map(|i| d[t[i]][t[(i + 1) % t.len()]]).sum()
}

// For any tour, adding both endpoint prices to each edge increases its
// cost by twice their sum. In the forbidden child add M to the split edge.
// In the required child subtract M and add M back once. Every tour on that
// side therefore has its original cost after correction, for ANY M.
// A minimum 1-tree on the modified complete graph bounds every such tour.
// Each edge magnitude is below 1.21e16. With at most 150 edges, 14 splits
// and prices bounded by 1e15, all sums fit i64 even for malicious proofs.
struct Branch {
    weights: Matrix,
    correction: i64,
}
impl Branch {
    fn new(d: &Matrix) -> Self {
        Self {
            weights: d
                .iter()
                .map(|r| r.iter().map(|x| x * SCALE).collect())
                .collect(),
            correction: 0,
        }
    }
    fn change(&mut self, [a, b]: [usize; 2], sign: i64, undo: bool) {
        let amount = if undo { -EDGE_PRICE } else { EDGE_PRICE };
        self.weights[a][b] += sign * amount;
        self.weights[b][a] += sign * amount;
        if sign < 0 {
            self.correction += amount;
        }
    }
    fn edge(&self, i: usize, j: usize, p: &[i64]) -> i64 {
        self.weights[i][j] + p[i] + p[j]
    }
    fn offset(&self, p: &[i64]) -> i64 {
        self.correction - 2 * p.iter().sum::<i64>()
    }
}

fn ceil_bound(x: i64) -> i64 {
    -(-x).div_euclid(SCALE)
}

// Independent replay: verify a full permutation and reconstruct the 1-tree
// relaxation on each side. A partial branch never closes the other side.
pub(super) fn verify(
    d: &Matrix,
    c: &TourCertificate,
    cancel: &AtomicBool,
) -> Result<(i64, i64), String> {
    let n = d.len();
    let mut seen = vec![false; n];
    if c.tour.len() != n
        || c.tour
            .iter()
            .any(|&i| i >= n || std::mem::replace(&mut seen[i], true))
        || c.nodes.is_empty()
        || c.nodes.len() > MAX_NODES
    {
        return Err("旅行商证书的路线或节点数无效".into());
    }
    let mut nodes = c.nodes.iter();
    let lower = replay(&mut Branch::new(d), &mut nodes, 0, cancel)?;
    let upper = cost(d, &c.tour);
    if nodes.next().is_some() || lower > upper {
        return Err("旅行商证书存在多余分支或界矛盾".into());
    }
    Ok((upper, lower))
}

fn replay(
    tree: &mut Branch,
    nodes: &mut std::slice::Iter<'_, Node>,
    depth: usize,
    cancel: &AtomicBool,
) -> Result<i64, String> {
    check_cancel(cancel)?;
    let node = nodes.next().ok_or("旅行商证明缺少分支")?;
    let n = tree.weights.len();
    let p = &node.prices;
    if p.len() != n || p.iter().any(|v| !(-PRICE_LIMIT..=PRICE_LIMIT).contains(v)) {
        return Err("旅行商顶点价格无效".into());
    }
    let mut incident: Vec<_> = (1..n).map(|i| tree.edge(0, i, p)).collect();
    incident.sort_unstable();
    let mut total = tree.offset(p) + incident[0] + incident[1];
    let mut edges = Vec::with_capacity(n * n / 2);
    for i in 1..n {
        for j in i + 1..n {
            edges.push((tree.edge(i, j, p), i, j));
        }
    }
    edges.sort_unstable();
    let mut group: Vec<_> = (0..n).collect();
    let mut left = n - 2;
    for (w, i, j) in edges {
        let (a, b) = (group[i], group[j]);
        if a != b {
            total += w;
            for k in &mut group {
                if *k == a {
                    *k = b;
                }
            }
            left -= 1;
            if left == 0 {
                break;
            }
        }
    }
    let mut lower = ceil_bound(total).max(0);
    if let Some(e @ [a, b]) = node.split {
        if depth >= MAX_DEPTH || a >= b || b >= n || tree.weights[a][b].abs() >= EDGE_PRICE / 2 {
            return Err("旅行商证明分支无效".into());
        }
        let mut child = i64::MAX;
        for sign in [1, -1] {
            tree.change(e, sign, false);
            child = child.min(replay(tree, nodes, depth + 1, cancel)?);
            tree.change(e, sign, true);
        }
        lower = lower.max(child);
    }
    Ok(lower)
}

fn descend(
    d: &Matrix,
    t: &mut Vec<usize>,
    near: &[Vec<usize>],
    cancel: &AtomicBool,
) -> Result<(), String> {
    let n = t.len();
    for _ in 0..20 {
        check_cancel(cancel)?;
        for i in 0..n - 2 {
            let (a, b) = (t[i], t[i + 1]);
            let mut best = (0, i);
            for j in i + 2..n {
                let (c, e) = (t[j], t[(j + 1) % n]);
                best = best.min((d[a][c] + d[b][e] - d[a][b] - d[c][e], j));
            }
            if best.0 < 0 {
                t[i + 1..=best.1].reverse();
            }
        }
        // Three cuts AB, CD, EF: swap the middle segments, or reverse both.
        let mut pos = vec![0; n];
        for (i, &a) in t.iter().enumerate() {
            pos[a] = i;
        }
        let mut changed = false;
        'scan: for i in 0..n {
            let (a, b) = (t[i], t[(i + 1) % n]);
            for &x in &near[a] {
                let j = (pos[x] + n - i) % n;
                if j < 2 || j >= n - 1 {
                    continue;
                }
                let (l, r) = (t[(i + j - 1) % n], t[(i + j + 1) % n]);
                for &e in &near[b] {
                    let k = (pos[e] + n - i) % n;
                    if k < j {
                        continue;
                    }
                    let f = t[(i + k + 1) % n];
                    let delta = d[a][x] + d[b][e] - d[a][b] - d[e][f];
                    let reverse = k > j && delta + d[r][f] < d[x][r];
                    if reverse || delta + d[l][f] < d[l][x] {
                        t.rotate_left(i);
                        if reverse {
                            t[1..=j].reverse();
                            t[j + 1..=k].reverse();
                        } else {
                            t[1..=k].rotate_left(j - 1);
                        }
                        changed = true;
                        break 'scan;
                    }
                }
            }
        }
        if !changed {
            break;
        }
    }
    Ok(())
}

// Prim on vertices 1..n, then attach two distinct edges at vertex zero.
fn propose(b: &Branch, p: &[i64]) -> (i64, Vec<[usize; 2]>, Vec<i64>) {
    let n = p.len();
    let mut root: Vec<_> = (1..n).collect();
    root.sort_unstable_by_key(|&i| (b.edge(0, i, p), i));
    let mut edges = vec![[0, root[0]], [0, root[1]]];
    let mut taken = vec![false; n];
    let mut best = vec![(i64::MAX, 0); n];
    let mut u = 1;
    for _ in 2..n {
        taken[u] = true;
        let mut next = (i64::MAX, 0);
        for j in 1..n {
            if !taken[j] {
                best[j] = best[j].min((b.edge(u, j, p), u));
                next = next.min((best[j].0, j));
            }
        }
        u = next.1;
        let v = best[u].1;
        edges.push([u.min(v), u.max(v)]);
    }
    let mut sum = b.offset(p);
    let mut degrees = vec![0; n];
    for &[i, j] in &edges {
        sum += b.edge(i, j, p);
        degrees[i] += 1;
        degrees[j] += 1;
    }
    (sum, edges, degrees)
}

struct Search<'a> {
    d: &'a Matrix,
    best: Vec<usize>,
    upper: i64,
    nodes: Vec<Node>,
    cancel: &'a AtomicBool,
}
impl Search<'_> {
    fn update(&mut self, t: Vec<usize>) {
        let v = cost(self.d, &t);
        if v < self.upper {
            self.upper = v;
            self.best = t;
        }
    }
    fn visit(
        &mut self,
        b: &mut Branch,
        mut prices: Vec<i64>,
        depth: usize,
        budget: usize,
    ) -> Result<(), String> {
        let n = prices.len();
        let mut prev = vec![0; n];
        let mut rate = 2048i128;
        let mut stale = 0;
        let mut best = i64::MIN;
        let mut witness = Node {
            prices: prices.clone(),
            split: None,
        };
        let mut branch = None;
        for _ in 0..if depth == 0 { 600 } else { 100 } {
            check_cancel(self.cancel)?;
            let (value, edges, degree) = propose(b, &prices);
            let grad: Vec<_> = degree.iter().map(|x| x - 2).collect();
            let norm: i64 = grad.iter().map(|x| x * x).sum();
            if value > best {
                best = value;
                witness.prices.clone_from(&prices);
                stale = 0;
                branch = edges
                    .iter()
                    .copied()
                    .filter(|&[i, j]| {
                        b.weights[i][j].abs() < EDGE_PRICE / 2 && (degree[i] > 2 || degree[j] > 2)
                    })
                    .max_by_key(|&[i, j]| {
                        (
                            degree[i].max(degree[j]),
                            degree[i] + degree[j],
                            self.d[i][j],
                        )
                    });
            }
            if norm == 0 {
                // A connected 2-regular 1-tree is already a tour.
                let mut adj = vec![Vec::new(); n];
                for [i, j] in edges {
                    adj[i].push(j);
                    adj[j].push(i);
                }
                let mut tour = vec![0, adj[0][0]];
                while tour.len() < n {
                    let k = tour.len();
                    let row = &adj[tour[k - 1]];
                    tour.push(row[usize::from(row[0] == tour[k - 2])]);
                }
                self.update(tour);
                break;
            }
            if ceil_bound(best) >= self.upper {
                break;
            }
            stale += 1;
            if stale >= 24 {
                rate /= 2;
                if rate == 0 {
                    break;
                }
                stale = 0;
                prices.clone_from(&witness.prices);
                prev.fill(0);
                continue;
            }
            let step =
                (rate * i128::from(self.upper * SCALE - value) / (1024 * i128::from(norm))).max(1);
            for i in 0..n {
                let v = i128::from(prices[i])
                    + (step * i128::from(7 * grad[i] + 3 * prev[i]) + 5).div_euclid(10);
                prices[i] = v.clamp(-i128::from(PRICE_LIMIT), i128::from(PRICE_LIMIT)) as i64;
            }
            prev = grad;
        }
        if depth == 0 && ceil_bound(best) < self.upper {
            let (near, adjusted) = candidates(b, &witness.prices);
            let mut improved = self.best.clone();
            intensify(self.d, &mut improved, &near, &adjusted, self.cancel)?;
            self.update(improved);
            let mut state = 20u64;
            for k in 0..48 {
                if ceil_bound(best) >= self.upper {
                    break;
                }
                let mut trial = self.best.clone();
                let mut positions: Vec<_> = (0..n).collect();
                for i in 0..4 {
                    state = state.wrapping_mul(6364136223846793005).wrapping_add(1);
                    positions.swap(i, i + ((state >> 32) as usize) % (n - i));
                }
                let cuts = &mut positions[..4];
                cuts.sort_unstable();
                let (a, c, e, f) = (cuts[0], cuts[1], cuts[2], cuts[3]);
                trial[a..f].reverse();
                trial[a..a + f - e].reverse();
                trial[a + f - e..a + f - c].reverse();
                trial[a + f - c..f].reverse();
                descend(self.d, &mut trial, &near, self.cancel)?;
                if k % 6 == 0 || cost(self.d, &trial) < self.upper {
                    intensify(self.d, &mut trial, &near, &adjusted, self.cancel)?;
                }
                let candidate = cost(self.d, &trial);
                if candidate <= self.upper {
                    self.upper = candidate;
                    self.best = trial;
                }
            }
        }
        let split =
            branch.filter(|_| budget >= 3 && depth < MAX_DEPTH && ceil_bound(best) < self.upper);
        witness.split = split;
        let seed = witness.prices.clone();
        self.nodes.push(witness);
        if let Some(edge) = split {
            for sign in [1, -1] {
                b.change(edge, sign, false);
                self.visit(b, seed.clone(), depth + 1, (budget - 1) / 2)?;
                b.change(edge, sign, true);
            }
        }
        Ok(())
    }
}

// The increase in the minimum 1-tree from requiring an edge is its
// adjusted cost minus the largest cost on the replaced tree path.
fn candidates(b: &Branch, p: &[i64]) -> (Vec<Vec<usize>>, Matrix) {
    let n = p.len();
    let (_, edges, _) = propose(b, p);
    let mut adj = vec![Vec::new(); n];
    for &[a, c] in &edges[2..] {
        adj[a].push(c);
        adj[c].push(a);
    }
    let root = b.edge(0, edges[1][1], p);
    let mut near = Vec::new();
    let mut adjusted = Vec::new();
    for i in 0..n {
        let row: Vec<_> = (0..n).map(|j| b.edge(i, j, p)).collect();
        let mut replaced = vec![root; n];
        let mut stack = vec![(i, i, i64::MIN)];
        while let Some((u, parent, largest)) = stack.pop() {
            for &v in &adj[u] {
                if v != parent {
                    replaced[v] = largest.max(b.edge(u, v, p));
                    stack.push((v, u, replaced[v]));
                }
            }
        }
        let mut order: Vec<_> = (0..n).filter(|&j| i != j).collect();
        order.sort_unstable_by_key(|&j| ((row[j] - replaced[j]).max(0), row[j], j));
        order.truncate(10);
        near.push(order);
        adjusted.push(row);
    }
    (near, adjusted)
}

// Remove one edge and extend an open path by reversing its tail. Closing
// the path cancels all vertex prices exactly. Bound both stack and depth.
fn exchange(
    t: &[usize],
    near: &[Vec<usize>],
    d: &Matrix,
    cancel: &AtomicBool,
) -> Result<Option<Vec<usize>>, String> {
    let n = t.len();
    for (i, &first) in t.iter().enumerate() {
        check_cancel(cancel)?;
        let mut path = t.to_vec();
        path.rotate_left(i);
        let last = path[n - 1];
        let mut stack = vec![(path, d[first][last], vec![first, last])];
        for _ in 0..20 {
            let Some((path, gain, used)) = stack.pop() else {
                break;
            };
            let last = path[n - 1];
            for &v in near[last].iter().take(6).rev() {
                let remaining = gain - d[last][v];
                if remaining <= 0 || used.contains(&v) {
                    continue;
                }
                let j = path.iter().position(|&u| u == v).unwrap();
                let next = path[j + 1];
                if used.contains(&next) {
                    continue;
                }
                let delta = remaining + d[v][next];
                let mut alternative = path.clone();
                alternative[j + 1..].reverse();
                if delta > d[first][next] {
                    return Ok(Some(alternative));
                }
                if used.len() < 12 {
                    let mut taken = used.clone();
                    taken.extend([v, next]);
                    stack.push((alternative, delta, taken));
                }
            }
        }
    }
    Ok(None)
}

fn intensify(
    d: &Matrix,
    t: &mut Vec<usize>,
    near: &[Vec<usize>],
    adjusted: &Matrix,
    cancel: &AtomicBool,
) -> Result<(), String> {
    for _ in 0..12 {
        let mut next = exchange(t, near, adjusted, cancel)?;
        if next.is_none() {
            let reversed: Vec<_> = t.iter().rev().copied().collect();
            next = exchange(&reversed, near, adjusted, cancel)?;
        }
        let Some(mut path) = next else {
            break;
        };
        descend(d, &mut path, near, cancel)?;
        *t = path;
    }
    Ok(())
}

fn neighbors(d: &Matrix, p: &[i64]) -> Vec<Vec<usize>> {
    (0..d.len())
        .map(|i| {
            let mut v: Vec<_> = (0..d.len()).filter(|&j| j != i).collect();
            v.sort_unstable_by_key(|&j| (d[i][j] * SCALE + p[j], j));
            v.truncate(10);
            v
        })
        .collect()
}

pub(super) fn solve(d: &Matrix, cancel: &AtomicBool) -> Result<TourCertificate, String> {
    let n = d.len();
    let near = neighbors(d, &vec![0; n]);
    let mut s = Search {
        d,
        best: vec![],
        upper: i64::MAX,
        nodes: vec![],
        cancel,
    };
    for seed in 0..6 {
        let mut t = vec![seed * n / 6];
        let mut seen = vec![false; n];
        while t.len() < n {
            let i = *t.last().unwrap();
            seen[i] = true;
            t.push(
                (0..n)
                    .filter(|&j| !seen[j])
                    .min_by_key(|&j| d[i][j])
                    .unwrap(),
            );
        }
        descend(d, &mut t, &near, cancel)?;
        s.update(t);
    }
    s.visit(&mut Branch::new(d), vec![0; n], 0, MAX_NODES)?;
    let first = s.best.iter().position(|&v| v == 0).unwrap();
    s.best.rotate_left(first);
    Ok(TourCertificate {
        tour: s.best,
        nodes: s.nodes,
    })
}
