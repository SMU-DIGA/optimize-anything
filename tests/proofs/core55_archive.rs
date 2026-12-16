//! Standalone exact audit for the pinned v55 panel. Compile with rustc only.
//! Traverse the whole binary cube in a single order. At a prefix, each gap
//! equals y·(b-Ax) + sum_free max(0,Dc-y·a) - D*(target-c·x).
//! For nonnegative y this must be nonnegative for any successful completion.
//! Each child removes one free term, adding its reduced profit only on take.
//! The caller supplies neither core ranks nor a proposed solution.
use std::array;
use std::io::{self, Read};

const ITEMS: usize = 100;
const ROWS: usize = 10;
const PRICES: usize = 25;
const SCALE: i64 = 1_000_000;

type Loads = [i64; ROWS];
type Gaps = [i64; PRICES];

struct Column {
    profit: i64,
    load: Loads,
    bit: u128,
    // Reduction of each upper bound on exclusion and inclusion, respectively.
    charge: [Gaps; 2],
    suffix_profit: i64,
}

fn dot(left: &Loads, right: &Loads) -> i64 {
    left.iter().zip(right).map(|(x, y)| x * y).sum()
}

fn witness(
    free: &[Column],
    need: i64,
    capacity: &Loads,
    gaps: &Gaps,
    prefixes: &mut u64,
) -> Option<u128> {
    *prefixes += 1;
    if need <= 0 {
        return Some(0);
    }
    let (column, rest) = free.split_first()?;
    if column.suffix_profit < need {
        return None;
    }
    for take in [false, true] {
        let next = if take {
            array::from_fn(|i| capacity[i] - column.load[i])
        } else {
            *capacity
        };
        if next.iter().any(|&v| v < 0) {
            continue;
        }
        let charge = &column.charge[usize::from(take)];
        let remaining: Gaps = array::from_fn(|i| gaps[i] - charge[i]);
        if remaining.iter().any(|&v| v < 0) {
            continue;
        }
        let needed = need - if take { column.profit } else { 0 };
        if let Some(bits) = witness(rest, needed, &next, &remaining, prefixes) {
            return Some(if take { bits | column.bit } else { bits });
        }
    }
    None
}

fn main() {
    let mut raw = String::new();
    io::stdin().read_to_string(&mut raw).unwrap();
    let mut data = raw.split_whitespace().map(|s| s.parse::<i64>().unwrap());
    let mut next = || data.next().unwrap();
    let targets = [next(), next()];
    let capacity: Loads = array::from_fn(|_| next());
    let prices: [Loads; PRICES] = array::from_fn(|_| array::from_fn(|_| next()));
    assert!(prices.iter().flatten().all(|&y| y >= 0));
    let mut columns = Vec::new();
    for j in 0..ITEMS {
        let profit = next();
        let load: Loads = array::from_fn(|_| next());
        assert!(profit > 0 && load.iter().all(|&w| w > 0));
        let reduced: Gaps = array::from_fn(|i| SCALE * profit - dot(&prices[i], &load));
        columns.push(Column {
            profit,
            load,
            bit: 1 << j,
            charge: [reduced.map(|r| r.max(0)), reduced.map(|r| (-r).max(0))],
            suffix_profit: 0,
        });
    }
    assert!(data.next().is_none());
    // Decreasing sum of absolute reduced profits over all 25 multipliers.
    columns.sort_by_key(|c| -c.charge.iter().flatten().sum::<i64>());
    let mut sum = 0;
    for c in columns.iter_mut().rev() {
        sum += c.profit;
        c.suffix_profit = sum;
    }
    for target in targets {
        let gaps: Gaps = array::from_fn(|i| {
            dot(&prices[i], &capacity) + columns.iter().map(|c| c.charge[0][i]).sum::<i64>()
                - SCALE * target
        });
        let mut prefixes = 0;
        let result = if gaps.iter().any(|&v| v < 0) {
            None
        } else {
            witness(&columns, target, &capacity, &gaps, &mut prefixes)
        };
        match result {
            Some(bits) => println!("{prefixes} {bits}"),
            None => println!("{prefixes} none"),
        }
    }
}
