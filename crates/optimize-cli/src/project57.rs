//! Primal proposals on selected binary rows. Costs are heuristic scores.
//! The caller checks the full model, including every omitted constraint.
use serde::{Deserialize, Serialize};
use std::cmp::Reverse;
use std::collections::{BTreeSet, BinaryHeap};
use std::io::Read;
use std::time::{Duration, Instant};

#[derive(Deserialize)]
#[cfg_attr(test, derive(Clone))]
#[serde(deny_unknown_fields)]
struct Input {
    costs: Vec<i64>,
    rows: Vec<Vec<usize>>,
    conflicts: Vec<Vec<usize>>,
    millis: u64,
}

#[derive(Serialize)]
struct Report {
    point: Option<Vec<usize>>,
    method: &'static str,
    nodes: usize,
}

struct Budget {
    end: Instant,
    work: usize,
    limit: usize,
    nodes: usize,
}

impl Budget {
    fn spend(&mut self, units: usize) -> Option<()> {
        let old = self.work;
        self.work += units;
        if self.work > self.limit || (self.work / 1024 != old / 1024 && Instant::now() >= self.end)
        {
            return None;
        }
        Some(())
    }
}

// If each column occurs twice, rows are vertices and columns are edges.
// Color every connected component separately. Parallel edges retain their ids.
fn bipartition(rows: &[Vec<usize>], cols: &[Vec<usize>]) -> Option<Vec<bool>> {
    if cols.iter().any(|s| s.len() != 2) {
        return None;
    }
    let mut seen = vec![false; rows.len()];
    let mut right = vec![false; rows.len()];
    let mut stack = Vec::new();
    for root in 0..rows.len() {
        if seen[root] {
            continue;
        }
        seen[root] = true;
        stack.push(root);
        while let Some(u) = stack.pop() {
            for &j in &rows[u] {
                let v = other(&cols[j], u);
                if !seen[v] {
                    seen[v] = true;
                    right[v] = !right[u];
                    stack.push(v);
                } else if right[v] == right[u] {
                    return None;
                }
            }
        }
    }
    Some(right)
}

fn other(edge: &[usize], u: usize) -> usize {
    if edge[0] == u {
        edge[1]
    } else {
        edge[0]
    }
}

// Sparse minimum-cost perfect matching by shortest augmenting paths.
// The dual invariant is y[u] + y[v] <= cost[j], with equality on the
// matching. Initial row minima handle negative costs. i128 covers distances
// and dual updates over at most 65,536 vertices with i64 edge costs.
fn matching(
    data: &Input,
    cols: &[Vec<usize>],
    right: &[bool],
    budget: &mut Budget,
) -> Option<Vec<usize>> {
    let m = data.rows.len();
    if right.iter().filter(|&&r| r).count() * 2 != m {
        return None;
    }
    let mut y = vec![0i128; m];
    for (i, row) in data.rows.iter().enumerate() {
        if !right[i] {
            y[i] = i128::from(row.iter().map(|&j| data.costs[j]).min()?);
        }
    }
    let mut mate: Vec<Option<usize>> = vec![None; m];
    let mut dist = vec![i128::MAX; m];
    let mut via = vec![0; m];
    let mut heap = BinaryHeap::new();
    let mut touched = Vec::new();
    let mut tree = Vec::new();
    for root in (0..m).filter(|&i| !right[i]) {
        let (mut u, mut d) = (root, 0i128);
        heap.clear();
        tree.clear();
        let (mut sink, length) = loop {
            tree.push((u, d));
            budget.nodes += 1;
            budget.spend(data.rows[u].len())?;
            for &j in &data.rows[u] {
                let v = other(&cols[j], u);
                let next = d + i128::from(data.costs[j]) - y[u] - y[v];
                if next < dist[v] {
                    if dist[v] == i128::MAX {
                        touched.push(v);
                    }
                    dist[v] = next;
                    via[v] = j;
                    // Break ties in favor of an unmatched endpoint.
                    heap.push(Reverse((next, mate[v].is_some(), v)));
                }
            }
            let (v, next) = loop {
                let Reverse((value, _, v)) = heap.pop()?;
                if value == dist[v] {
                    break (v, value);
                }
            };
            let Some(j) = mate[v] else { break (v, next) };
            // Reverse matching arcs are tight, hence have zero length.
            tree.push((v, next));
            u = other(&cols[j], v);
            d = next;
        };
        for &(i, d) in &tree {
            y[i] += if right[i] { d - length } else { length - d };
        }
        for v in touched.drain(..) {
            dist[v] = i128::MAX;
        }
        loop {
            let j = via[sink];
            let u = other(&cols[j], sink);
            mate[sink] = Some(j);
            let Some(previous) = mate[u].replace(j) else {
                break;
            };
            sink = other(&cols[previous], u);
        }
    }
    (0..m).filter(|&i| !right[i]).map(|i| mate[i]).collect()
}

// Primary rows require exactly one chosen column. Secondary rows only
// forbid collisions. The trail records each disabled column once per path.
struct Cover {
    primary: usize,
    free: Vec<bool>,
    covered: Vec<bool>,
    count: Vec<usize>,
    open: BTreeSet<(usize, usize)>,
    trail: Vec<usize>,
}

impl Cover {
    fn set_free(&mut self, cols: &[Vec<usize>], j: usize, free: bool) {
        self.free[j] = free;
        for &i in &cols[j] {
            if i < self.primary && !self.covered[i] {
                self.open.remove(&(self.count[i], i));
                if free {
                    self.count[i] += 1;
                } else {
                    self.count[i] -= 1;
                }
                self.open.insert((self.count[i], i));
            }
        }
    }

    fn choose(
        &mut self,
        rows: &[Vec<usize>],
        cols: &[Vec<usize>],
        j: usize,
        budget: &mut Budget,
    ) -> Option<()> {
        for &i in &cols[j] {
            self.covered[i] = true;
            if i < self.primary {
                self.open.remove(&(self.count[i], i));
            }
        }
        for &i in &cols[j] {
            budget.spend(rows[i].len())?;
            for &k in &rows[i] {
                if self.free[k] {
                    budget.spend(cols[k].len())?;
                    self.trail.push(k);
                    self.set_free(cols, k, false);
                }
            }
        }
        Some(())
    }

    fn undo(
        &mut self,
        cols: &[Vec<usize>],
        j: usize,
        mark: usize,
        budget: &mut Budget,
    ) -> Option<()> {
        while self.trail.len() > mark {
            let k = self.trail.pop()?;
            budget.spend(cols[k].len())?;
            self.set_free(cols, k, true);
        }
        // A covered row's count was frozen on entry, so it is exact again.
        for &i in &cols[j] {
            self.covered[i] = false;
            if i < self.primary {
                self.open.insert((self.count[i], i));
            }
        }
        Some(())
    }
}

// Iterative minimum-remaining-values search. Stop at the first cover in
// score order. No inference about the original MIP follows from failure.
fn cover(mut data: Input, cols: &[Vec<usize>], budget: &mut Budget) -> Option<Vec<usize>> {
    let primary = data.rows.len();
    for row in &mut data.rows {
        row.sort_unstable_by_key(|&j| (data.costs[j], j));
    }
    data.rows.append(&mut data.conflicts);
    let mut state = Cover {
        primary,
        free: vec![true; cols.len()],
        covered: vec![false; data.rows.len()],
        count: data.rows[..primary].iter().map(Vec::len).collect(),
        open: (0..primary).map(|i| (data.rows[i].len(), i)).collect(),
        trail: Vec::new(),
    };
    let mut stack = Vec::new();
    let (mut row, mut next) = (state.open.first()?.1, 0);
    loop {
        let choices = &data.rows[row];
        while next < choices.len() && !state.free[choices[next]] {
            budget.spend(1)?;
            next += 1;
        }
        if let Some(&j) = choices.get(next) {
            budget.nodes += 1;
            stack.push((j, row, next + 1, state.trail.len()));
            state.choose(&data.rows, cols, j, budget)?;
            match state.open.first() {
                None => return Some(stack.iter().map(|f| f.0).collect()),
                Some((0, _)) => (),
                Some(&(_, i)) => {
                    (row, next) = (i, 0);
                    continue;
                }
            }
        }
        let (j, parent, resume, mark) = stack.pop()?;
        state.undo(cols, j, mark, budget)?;
        (row, next) = (parent, resume);
    }
}

fn propose(data: Input) -> Option<Report> {
    let n = data.costs.len();
    if !(1..=100_000).contains(&n)
        || data.rows.is_empty()
        || data.rows.len() + data.conflicts.len() > 65_536
        || data.millis > 480_000
    {
        return None;
    }
    let mut budget = Budget {
        end: Instant::now() + Duration::from_millis(data.millis),
        work: 0,
        // 50 million units at the 350 ms of a 10-second solve, more for a longer limit.
        limit: 50_000_000.max(data.millis as usize * 142_857),
        nodes: 0,
    };
    let mut cols = vec![Vec::new(); n];
    let mut entries = 0;
    for (i, row) in data.rows.iter().chain(&data.conflicts).enumerate() {
        entries += row.len();
        if entries > 1_200_000 || (row.is_empty() && i < data.rows.len()) {
            return None;
        }
        for &j in row {
            let col = cols.get_mut(j)?;
            if col.last() == Some(&i) {
                return None;
            }
            col.push(i);
        }
    }
    if cols
        .iter()
        .any(|s| s.first().is_none_or(|&i| i >= data.rows.len()))
    {
        return None;
    }
    let colors = if data.conflicts.is_empty() {
        bipartition(&data.rows, &cols)
    } else {
        None
    };
    let mut report = Report {
        method: if colors.is_some() {
            "matching"
        } else {
            "cover"
        },
        nodes: 0,
        point: None,
    };
    if Instant::now() < budget.end {
        report.point = match colors {
            Some(right) => matching(&data, &cols, &right, &mut budget),
            None => cover(data, &cols, &mut budget),
        };
        report.nodes = budget.nodes;
    }
    Some(report)
}

pub(crate) fn run() {
    if std::env::args_os().nth(1).as_deref() != Some(std::ffi::OsStr::new("__oa_project57")) {
        return;
    }
    let mut bytes = Vec::new();
    let result = std::io::stdin()
        .take(12_000_001)
        .read_to_end(&mut bytes)
        .ok()
        .filter(|&n| n <= 12_000_000)
        .and_then(|_| serde_json::from_slice(&bytes).ok())
        .and_then(propose);
    if let Some(report) = result {
        println!("{}", serde_json::to_string(&report).unwrap());
        std::process::exit(0);
    }
    std::process::exit(1);
}

#[cfg(test)]
mod tests {
    use super::*;

    fn input(rows: Vec<Vec<usize>>, costs: Vec<i64>) -> Input {
        Input {
            costs,
            rows,
            conflicts: vec![],
            millis: 1000,
        }
    }

    fn feasible(data: &Input, mask: usize) -> bool {
        let sum = |row: &[usize]| row.iter().filter(|&&j| mask & (1 << j) != 0).count();
        data.rows.iter().all(|row| sum(row) == 1) && data.conflicts.iter().all(|row| sum(row) <= 1)
    }

    fn compare(data: Input, method: &str) {
        let expected = (0..1 << data.costs.len())
            .filter(|&mask| feasible(&data, mask))
            .map(|mask| {
                data.costs
                    .iter()
                    .enumerate()
                    .filter(|(j, _)| mask & (1 << j) != 0)
                    .map(|(_, c)| i128::from(*c))
                    .sum::<i128>()
            })
            .min();
        let found = propose(data.clone()).unwrap();
        assert_eq!(found.method, method);
        assert_eq!(found.point.is_some(), expected.is_some());
        if let Some(point) = found.point {
            let mask = point.iter().fold(0usize, |mask, j| mask | (1 << j));
            assert_eq!(point.len(), mask.count_ones() as usize);
            assert!(feasible(&data, mask));
            if method == "matching" {
                let cost = point
                    .iter()
                    .map(|&j| i128::from(data.costs[j]))
                    .sum::<i128>();
                assert_eq!(Some(cost), expected);
            }
        }
    }

    #[test]
    fn all_three_by_three_graphs_without_isolated_vertices() {
        for edges in 0..512 {
            let mut data = input(vec![vec![]; 6], vec![]);
            for k in 0..9 {
                if edges & (1 << k) != 0 {
                    let j = data.costs.len();
                    data.rows[k / 3].push(j);
                    data.rows[3 + k % 3].push(j);
                    data.costs.push(((edges * (k + 1) + k * k) % 17) as i64 - 8);
                }
            }
            if !data.rows.iter().any(Vec::is_empty) {
                compare(data, "matching");
            }
        }
    }

    #[test]
    fn parallel_edges_and_disconnected_components_with_extreme_costs() {
        compare(
            input(
                vec![
                    vec![0, 1, 2],
                    vec![3, 4],
                    vec![0, 1, 3],
                    vec![2, 4],
                    vec![5],
                    vec![5],
                ],
                vec![i64::MAX, i64::MIN, 2, i64::MIN, i64::MAX, -10],
            ),
            "matching",
        );
    }

    #[test]
    fn conflicts_force_undo_and_odd_cycles_use_cover() {
        let mut data = input(vec![vec![0, 1], vec![2, 3]], vec![0, 1, 2, 1]);
        data.conflicts = vec![vec![0, 2], vec![0, 3]];
        let found = propose(data).unwrap();
        assert_eq!(found.nodes, 3);
        assert_eq!(found.point, Some(vec![1, 3]));
        compare(
            input(vec![vec![0, 1], vec![1, 2], vec![2, 0]], vec![0; 3]),
            "cover",
        );
    }

    #[test]
    fn partial_covers_with_conflicts_match_enumeration() {
        let mut seed = 42_u32;
        let mut draw = |n| {
            seed = seed.wrapping_mul(1664525).wrapping_add(1013904223);
            (seed >> 16) as usize % n
        };
        for _ in 0..256 {
            let mut data = input(vec![vec![]; 4], vec![]);
            data.conflicts = vec![vec![]; 2];
            for j in 0..8 {
                let first = j % 4;
                data.costs.push(draw(31) as i64 - 15);
                data.rows[first].push(j);
                let second = draw(4);
                if first != second && draw(2) == 0 {
                    data.rows[second].push(j);
                }
                for row in &mut data.conflicts {
                    if draw(3) == 0 {
                        row.push(j);
                    }
                }
            }
            compare(data, "cover");
        }
    }

    #[test]
    fn thousands_of_disjoint_groups_do_not_recurse() {
        let rows = (0..4096).map(|i| vec![2 * i, 2 * i + 1]).collect();
        let point = propose(input(rows, [1, 0].repeat(4096)))
            .unwrap()
            .point
            .unwrap();
        assert_eq!(point, (1..8192).step_by(2).collect::<Vec<_>>());
    }

    #[test]
    fn invalid_incidence_or_expired_budget_cannot_return_points() {
        for rows in [vec![], vec![vec![]], vec![vec![0, 0]], vec![vec![1]]] {
            assert!(propose(input(rows, vec![0])).is_none());
        }
        let mut data = input(vec![vec![0]], vec![1, 2]);
        data.conflicts = vec![vec![0, 1]];
        assert!(propose(data).is_none());
        let mut data = input(vec![vec![0]], vec![1]);
        data.millis = 0;
        assert!(propose(data).unwrap().point.is_none());
    }
}
