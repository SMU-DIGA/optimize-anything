//! Incumbent heuristic from RSI v8 for bounded integer packing.
//! Prices and suffix tables guide selection only. No estimate in this
//! module is emitted as evidence or used to prune the proof tree.
use super::{cancellation_requested, AtomicBool, CanonicalModel, Model, Rational};

const SCALE: i128 = 1_000_000;
const SUFFIX: usize = 9;
const MAX_PREFIXES: usize = 160_000;

struct Item {
    column: usize,
    profit: i64,
    upper: i64,
    reduced: i128,
}

struct Suffix {
    resource: usize,
    // Indexed by number of items remaining, then available capacity.
    best: Vec<Vec<i64>>,
}

impl Suffix {
    fn build(
        items: &[Item],
        weights: &[i64],
        resource: usize,
        cancel: Option<&AtomicBool>,
    ) -> Option<Self> {
        let mut best = vec![vec![0]];
        for item in items.iter().rev().take(SUFFIX) {
            let weight = weights[item.column] as usize;
            let mut next = best.last()?.clone();
            for _ in 0..item.upper {
                if next.len() + weight > 5001 || cancellation_requested(cancel) {
                    return None;
                }
                next.resize(next.len() + weight, *next.last()?);
                for cap in (weight..next.len()).rev() {
                    next[cap] = next[cap].max(next[cap - weight] + item.profit);
                }
            }
            best.push(next);
        }
        Some(Self { resource, best })
    }
}

struct Packing<'a> {
    items: Vec<Item>,
    weights: Vec<Vec<i64>>,
    room: Vec<i64>,
    suffixes: Vec<Suffix>,
    current: Vec<i64>,
    best: Vec<i64>,
    value: i64,
    remaining: usize,
    cancel: Option<&'a AtomicBool>,
}

impl Packing<'_> {
    // The full LP tree's budget is untouched. This bounded enumeration
    // proposes only one point, like the single-capacity DP.
    fn visit(&mut self, i: usize, profit: i64, estimate: i128) {
        if self.remaining == 0 || estimate < SCALE * i128::from(self.value + 1) {
            return;
        }
        if cancellation_requested(self.cancel) {
            self.remaining = 0;
            return;
        }
        self.remaining -= 1;
        let left = self.items.len() - i;
        if left == 0 {
            if profit > self.value {
                self.value = profit;
                self.best.copy_from_slice(&self.current);
            }
            return;
        }
        if left <= SUFFIX {
            for table in &self.suffixes {
                let row = &table.best[left];
                let cap = self.room[table.resource] as usize;
                if profit + row[cap.min(row.len() - 1)] <= self.value {
                    return;
                }
            }
        }
        let Item {
            column,
            upper,
            profit: gain,
            reduced,
        } = self.items[i];
        for distance in 0..=upper {
            let bound = estimate - i128::from(distance) * reduced.abs();
            if self.remaining == 0 || bound < SCALE * i128::from(self.value + 1) {
                break;
            }
            let count = if reduced >= 0 {
                upper - distance
            } else {
                distance
            };
            if self
                .room
                .iter()
                .zip(&self.weights)
                .any(|(&b, row)| b < count * row[column])
            {
                continue;
            }
            self.current[column] = count;
            for (b, row) in self.room.iter_mut().zip(&self.weights) {
                *b -= count * row[column];
            }
            self.visit(i + 1, profit + gain * count, bound);
            for (b, row) in self.room.iter_mut().zip(&self.weights) {
                *b += count * row[column];
            }
        }
    }
}

fn bounded(q: Rational, hi: i64) -> Option<i64> {
    let x = i64::try_from(q.numerator()).ok()?;
    (q.is_integer() && (0..=hi).contains(&x)).then_some(x)
}

pub(super) fn propose(
    model: &Model,
    lp: &CanonicalModel,
    dual: &[String],
    cancel: Option<&AtomicBool>,
) -> Option<Vec<String>> {
    let n = model.variables.len();
    let m = model.constraints.len();
    if !(2..=24).contains(&m)
        || n > 40
        || dual.len() < m
        || model.variables.iter().any(|v| v.kind == "continuous")
        || model.constraints.iter().any(|r| r.relation != "le")
        || cancellation_requested(cancel)
    {
        return None;
    }

    // Keep the original v8 integer domains. The price cap also bounds
    // every scaled sum by 24 * (2^31 + 40 * 8 * 10^4) * 10^12.
    let mut prices = Vec::new();
    let mut room = Vec::new();
    let mut weights = Vec::new();
    for (r, price) in dual[..m].iter().enumerate() {
        let y: Rational = price.parse().ok()?;
        let p = y
            .numerator()
            .checked_mul(SCALE)?
            .checked_add(y.denominator() / 2)?
            / y.denominator();
        if y.is_negative() || p > 1_000_000_000_000 {
            return None;
        }
        prices.push(p);
        room.push(bounded(lp.b[r], i64::from(i32::MAX))?);
        weights.push(
            lp.a[r]
                .iter()
                .map(|q| bounded(*q, 10_000))
                .collect::<Option<Vec<_>>>()?,
        );
    }

    let mut estimate: i128 = room
        .iter()
        .zip(&prices)
        .map(|(&b, y)| i128::from(b) * y)
        .sum();
    let mut items = Vec::new();
    for column in 0..n {
        if !lp.b[m + 2 * column + 1].is_zero() {
            return None;
        }
        let upper = bounded(lp.b[m + 2 * column], 8)?;
        let profit = bounded(lp.objective[column], 1000)?;
        let reduced = i128::from(profit) * SCALE
            - prices
                .iter()
                .zip(&weights)
                .map(|(p, row)| p * i128::from(row[column]))
                .sum::<i128>();
        estimate += i128::from(upper) * reduced.max(0);
        items.push(Item {
            column,
            profit,
            upper,
            reduced,
        });
    }
    items.sort_by_key(|item| (-item.reduced.abs(), -item.profit));
    let mut resources: Vec<_> = (0..m).collect();
    resources.sort_by_key(|&r| -prices[r]);
    let suffixes = resources
        .into_iter()
        .take(4)
        .filter_map(|r| Suffix::build(&items, &weights[r], r, cancel))
        .collect();
    let mut pack = Packing {
        items,
        weights,
        room,
        suffixes,
        current: vec![0; n],
        best: vec![0; n],
        value: 0,
        remaining: MAX_PREFIXES,
        cancel,
    };
    pack.visit(0, 0, estimate);
    (!cancellation_requested(cancel)).then(|| pack.best.iter().map(ToString::to_string).collect())
}
