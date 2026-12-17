//! Optional primal search. Every returned point must pass exact replay against
//! the original model. This module never certifies a bound or infeasibility.
use serde::{Deserialize, Serialize};
use std::io::Read;
use std::time::{Duration, Instant};

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Input {
    rows: u32,
    supports: Vec<u128>,
    charges: Vec<i64>,
    costs: Vec<i64>,
    base: i64,
    millis: u64,
}

#[derive(Serialize, Default)]
struct Report {
    point: Option<Vec<usize>>,
    nodes: usize,
    completed: bool,
}

struct Search<'a> {
    data: &'a Input,
    by_row: Vec<(u128, Vec<usize>)>,
    end: Instant,
    bound: i128,
    report: Report,
}

impl Search<'_> {
    // Each remaining column has a mask contained in "uncovered". List order
    // permits a cheap cutoff when a better incumbent shrinks the budget.
    fn visit(&mut self, uncovered: u128, paid: i128, cost: i128, path: &mut Vec<usize>) -> bool {
        self.report.nodes += 1;
        if self.report.nodes.is_multiple_of(128) && Instant::now() >= self.end {
            return false;
        }
        if uncovered == 0 {
            let value = cost - i128::from(self.data.base);
            if value < self.bound {
                self.bound = value;
                self.report.point = Some(path.clone());
            }
            return true;
        }
        let mut best = usize::MAX;
        let mut row = 0;
        for (i, (bit, columns)) in self.by_row.iter().enumerate() {
            if uncovered & bit == 0 {
                continue;
            }
            let mut count = 0;
            for &j in columns {
                if paid + i128::from(self.data.charges[j]) >= self.bound {
                    break;
                }
                if self.data.supports[j] & !uncovered == 0 {
                    count += 1;
                    if count >= best {
                        break;
                    }
                }
            }
            if count == 0 {
                return true;
            }
            if count < best {
                best = count;
                row = i;
                if best == 1 {
                    break;
                }
            }
        }
        for pos in 0..self.by_row[row].1.len() {
            let j = self.by_row[row].1[pos];
            let next = paid + i128::from(self.data.charges[j]);
            if next >= self.bound {
                break;
            }
            let mask = self.data.supports[j];
            if mask & !uncovered == 0 {
                path.push(j);
                let expense = cost + i128::from(self.data.costs[j]);
                if !self.visit(uncovered ^ mask, next, expense, path) {
                    return false;
                }
                path.pop();
            }
        }
        true
    }
}

fn propose(data: Input) -> Option<Report> {
    let n = data.costs.len();
    if !(1..=128).contains(&data.rows)
        || n > 100_000
        || data.charges.len() != n
        || data.supports.len() != n
        || data.charges.iter().any(|&v| v < 0)
        || data.millis > 480_000
    {
        return None;
    }
    let end = Instant::now() + Duration::from_millis(data.millis);
    let full = u128::MAX >> (128 - data.rows);
    let mut by_row: Vec<_> = (0..data.rows).map(|i| (1u128 << i, Vec::new())).collect();
    let mut order: Vec<_> = (0..n).collect();
    order.sort_by_key(|&j| data.charges[j]);
    // Iterative deepening in reduced cost avoids an expensive first
    // incumbent on the unrestricted matrix. Scale follows the input costs.
    let mut cap = i128::from(data.charges[*order.get(n / 2)?]).max(1);
    // Omitted negative residuals can make the total loss larger than
    // the sum of positive charges. Bound the true objective at leaves.
    let stop = data
        .costs
        .iter()
        .map(|&x| i128::from(x.max(0)))
        .sum::<i128>()
        - i128::from(data.base)
        + 1;
    let mut entries = 0;
    for j in order {
        let mut s = data.supports[j];
        entries += s.count_ones();
        if s == 0 || s & !full != 0 || entries > 1_200_000 {
            return None;
        }
        while s != 0 {
            by_row[s.trailing_zeros() as usize].1.push(j);
            s &= s - 1;
        }
    }
    by_row.sort_by_key(|(_, v)| v.len());
    let mut search = Search {
        data: &data,
        by_row,
        end,
        bound: i128::MAX,
        report: Report::default(),
    };
    loop {
        search.bound = cap;
        if !search.visit(full, 0, 0, &mut Vec::new()) {
            break;
        }
        if search.report.point.is_some() || cap >= stop {
            search.report.completed = true;
            break;
        }
        cap = (cap * 2).min(stop);
    }
    Some(search.report)
}

pub fn entry() {
    if std::env::args_os().nth(1).as_deref() != Some(std::ffi::OsStr::new("__oa_cover56")) {
        return;
    }
    let mut bytes = Vec::new();
    let result = std::io::stdin()
        .take(10_000_001)
        .read_to_end(&mut bytes)
        .ok()
        .filter(|&n| n <= 10_000_000)
        .and_then(|_| serde_json::from_slice(&bytes).ok())
        .and_then(propose);
    if let Some(report) = result {
        println!("{}", serde_json::to_string(&report).unwrap());
        std::process::exit(0);
    }
    std::process::exit(1);
}
