//! Replay a strict-improvement question using the original integer model.
//! The caller has already verified feasibility and recomputed the objective.
//! Any unsupported data, work limit or cancellation leaves that claim alone.
use solver_core::{parse_vector, validate_model, CanonicalModel, Model, Rational as Q};
use std::{
    collections::HashSet,
    sync::atomic::{AtomicBool, Ordering},
};

pub(super) fn optimal(model: &Model, objective: Q, prices: &[String], cancel: &AtomicBool) -> bool {
    if cancel.load(Ordering::Relaxed) || !objective.is_integer() || model.variables.len() > 44 {
        return false;
    }
    let Ok(lp) = validate_model(model) else {
        return false;
    };
    if prices.len() != lp.b.len() {
        return false;
    }
    let Ok(prices) = parse_vector(prices) else {
        return false;
    };
    if prices.iter().any(|q| q.is_negative()) {
        return false;
    }
    let start = lp.b.len() - 2 * lp.objective.len();
    for row in lp.b[start..].chunks_exact(2) {
        if row[0].is_negative() || !row[1].is_zero() {
            return false;
        }
    }
    let proved = if model.variables.iter().any(|v| v.kind == "continuous") {
        residual(model, &lp, objective, cancel)
    } else {
        packing(model, &lp, objective, &prices, cancel)
    };
    proved.is_some() && !cancel.load(Ordering::Relaxed)
}

fn natural(q: Q, max: i128) -> Option<i128> {
    (q.is_integer() && (0..=max).contains(&q.numerator())).then_some(q.numerator())
}

fn sums(weights: &[u128], target: u128, cancel: &AtomicBool) -> Option<Vec<u128>> {
    let mut sums = Vec::with_capacity(1 << weights.len());
    sums.push(0u128);
    for &w in weights {
        if cancel.load(Ordering::Relaxed) {
            return None;
        }
        for k in 0..sums.len() {
            let v = sums[k].checked_add(w)?;
            if v <= target {
                sums.push(v);
            }
        }
    }
    Some(sums)
}

// v7. Each equality forces one distinct nonnegative continuous slack
// to be integral. Ignoring its finite upper bound only enlarges the set
// we must exclude. Enumerate all smaller totals in a mixed-radix encoding.
fn residual(model: &Model, lp: &CanonicalModel, objective: Q, cancel: &AtomicBool) -> Option<()> {
    let m = model.constraints.len();
    let limit = natural(objective, 4)? as usize;
    if model.sense != "min"
        || !(1..=8).contains(&m)
        || model.constraints.iter().any(|c| c.relation != "eq")
    {
        return None;
    }
    let mut bits = Vec::new();
    let mut slacks = Vec::new();
    for (j, v) in model.variables.iter().enumerate() {
        if v.kind == "continuous" && lp.original_objective[j] == Q::ONE {
            slacks.push(j);
        } else if v.kind != "continuous"
            && lp.original_objective[j].is_zero()
            && lp.b[2 * m + 2 * j] == Q::ONE
        {
            bits.push(j);
        } else {
            return None;
        }
    }
    if slacks.len() != m || !(1..=36).contains(&bits.len()) {
        return None;
    }
    let half = bits.len() / 2;
    // Number of nonnegative m-vectors with total in [0, limit).
    let targets = (1..limit).fold(1usize, |total, k| total * (m + k) / k);
    if targets * (1 << (bits.len() - half)) > 1 << 22 {
        return None;
    }
    let mut weights = vec![0u128; bits.len()];
    let mut target = 0u128;
    let mut place = 1u128;
    let mut places = Vec::new();
    let mut seen = HashSet::new();
    for i in 0..m {
        let row = &lp.a[2 * i];
        let mut active = slacks.iter().copied().filter(|&j| !row[j].is_zero());
        let s = active.next()?;
        if active.next().is_some() || row[s] != Q::ONE || !seen.insert(s) {
            return None;
        }
        let rhs = natural(lp.b[2 * i], i64::MAX as i128)? as u128;
        target = target.checked_add(place.checked_mul(rhs)?)?;
        places.push(place);
        let mut max_digit = limit as u128;
        for (w, &j) in weights.iter_mut().zip(&bits) {
            let a = natural(row[j], i64::MAX as i128)? as u128;
            *w = w.checked_add(a.checked_mul(place)?)?;
            max_digit += a;
        }
        // No full sum, including the cheaper slacks, can carry into
        // the next digit. If the encoding would overflow, refuse credit.
        place = place.checked_mul(max_digit.max(rhs) + 1)?;
    }
    if limit == 0 {
        return Some(());
    }
    let left = sums(&weights[..half], target, cancel)?;
    let right: HashSet<_> = sums(&weights[half..], target, cancel)?
        .into_iter()
        .collect();
    let mut pending = vec![(target, 0, 0)];
    while let Some((rest, start, total)) = pending.pop() {
        if cancel.load(Ordering::Relaxed) {
            return None;
        }
        if left
            .iter()
            .any(|&x| x <= rest && right.contains(&(rest - x)))
        {
            return None;
        }
        if total + 1 < limit {
            for (k, &p) in places.iter().enumerate().skip(start) {
                if let Some(next) = rest.checked_sub(p) {
                    pending.push((next, k, total + 1));
                }
            }
        }
    }
    Some(())
}

// v8. Bit k is the same suffix assignment in every row, including the
// negated objective row. 4,096 suffix assignments need at most 64 words.
// Cap cumulative masks across all rows at 16 MiB.
const ROWS: usize = 25;
const WORDS: usize = 64;
type Mask = [u64; WORDS];

struct Item {
    column: [i64; ROWS],
    upper: i64,
    weight: i128,
}

struct Threshold {
    levels: Vec<i64>,
    masks: Vec<Mask>,
}

impl Threshold {
    fn build(tail: &[Item], row: usize, remaining: &mut usize) -> Option<Self> {
        let mut sums = vec![0];
        for item in tail {
            let n = sums.len();
            for value in 1..=item.upper {
                for k in 0..n {
                    sums.push(sums[k] + value * item.column[row]);
                }
            }
        }
        let mut indices: Vec<_> = (0..sums.len()).collect();
        indices.sort_unstable_by_key(|&k| sums[k]);
        let count = 1 + indices
            .windows(2)
            .filter(|p| sums[p[0]] != sums[p[1]])
            .count();
        *remaining = remaining.checked_sub(count)?;
        let mut levels = Vec::with_capacity(count);
        let mut masks = Vec::with_capacity(count);
        let mut current = [0u64; WORDS];
        for k in indices {
            if levels.last() != Some(&sums[k]) {
                levels.push(sums[k]);
                masks.push(current);
            }
            current[k / 64] |= 1u64 << (k % 64);
            masks.last_mut()?[k / 64] = current[k / 64];
        }
        Some(Self { levels, masks })
    }

    fn at(&self, limit: i64) -> Option<&Mask> {
        let n = self.levels.partition_point(|&v| v <= limit);
        n.checked_sub(1).map(|k| &self.masks[k])
    }
}

struct Check<'a> {
    cancel: &'a AtomicBool,
    remaining: usize,
    work: usize,
    thresholds: Vec<Threshold>,
    words: usize,
}
impl Check<'_> {
    // Some(()) means this entire prefix has been ruled out. Stop on
    // either a better assignment or an incomplete replay.
    fn exclude(&mut self, items: &[Item], room: [i64; ROWS], slack: i128) -> Option<()> {
        self.remaining = self.remaining.checked_sub(1)?;
        if self.cancel.load(Ordering::Relaxed) {
            return None;
        }
        if slack < 0 {
            return Some(());
        }
        // Zeroing all remaining items already gives a better solution.
        if room[0] >= 0 {
            return None;
        }
        if let Some((item, rest)) = items.split_first() {
            let best = (item.weight * i128::from(item.upper)).min(0);
            for value in 0..=item.upper {
                let delta = item.weight * i128::from(value) - best;
                if delta > slack {
                    continue;
                }
                let mut next = room;
                for (r, &a) in next.iter_mut().zip(&item.column) {
                    *r -= a * value;
                }
                if next[1..].iter().all(|&r| r >= 0) {
                    self.exclude(rest, next, slack - delta)?;
                }
            }
            return Some(());
        }
        let mut mask = [u64::MAX; WORDS];
        for (row, &rhs) in self.thresholds.iter().zip(&room) {
            let Some(bits) = row.at(rhs) else {
                return Some(());
            };
            self.work = self.work.checked_sub(self.words)?;
            let mut found = false;
            for k in 0..self.words {
                mask[k] &= bits[k];
                found |= mask[k] != 0;
            }
            if !found {
                return Some(());
            }
        }
        None
    }
}

fn packing(
    model: &Model,
    lp: &CanonicalModel,
    objective: Q,
    prices: &[Q],
    cancel: &AtomicBool,
) -> Option<()> {
    let m = model.constraints.len();
    let n = model.variables.len();
    if !(1..=40).contains(&n)
        || !(1..ROWS).contains(&m)
        || model.constraints.iter().any(|c| c.relation != "le")
    {
        return None;
    }
    let profit = if model.sense == "min" {
        objective.checked_neg().ok()?
    } else {
        objective
    };
    let mut room = [0; ROWS];
    room[0] = -1 - natural(profit, 320_000)? as i64;
    // Quantizing prices affects pruning only. Any nonnegative weights
    // give a valid sum of the inequalities. 25 rows, weights < 2^41,
    // RHS < 2^31 and contributions <= 40 * 8 * 10,000 fit i128.
    let scale = Q::new(1 << 20, 1).ok()?;
    let mut multipliers = [0i128; ROWS];
    multipliers[0] = scale.numerator();
    for i in 0..m {
        room[i + 1] = natural(lp.b[i], i32::MAX as i128)? as i64;
        let w = prices[i].checked_mul(scale).ok()?.floor().ok()?;
        if w > 1 << 40 {
            return None;
        }
        multipliers[i + 1] = w;
    }
    let mut slack: i128 = room
        .iter()
        .zip(&multipliers)
        .map(|(&v, &w)| i128::from(v) * w)
        .sum();
    let mut items = Vec::new();
    for j in 0..n {
        let upper = natural(lp.b[m + 2 * j], 8)? as i64;
        let mut column = [0; ROWS];
        column[0] = -natural(lp.objective[j], 1000)? as i64;
        for i in 0..m {
            column[i + 1] = natural(lp.a[i][j], 10_000)? as i64;
        }
        let weight: i128 = column
            .iter()
            .zip(&multipliers)
            .map(|(&a, &w)| i128::from(a) * w)
            .sum();
        slack -= (weight * i128::from(upper)).min(0);
        items.push(Item {
            column,
            upper,
            weight,
        });
    }
    items.sort_by_key(|item| -item.weight.abs());
    let (mut split, mut count) = (items.len(), 1usize);
    while split > 0 {
        let new = count * (items[split - 1].upper as usize + 1);
        if new > WORDS * 64 {
            break;
        }
        split -= 1;
        count = new;
    }
    let mut thresholds = Vec::new();
    let mut remaining_masks = 32768;
    for i in 0..=m {
        if cancel.load(Ordering::Relaxed) {
            return None;
        }
        thresholds.push(Threshold::build(&items[split..], i, &mut remaining_masks)?);
    }
    let mut check = Check {
        cancel,
        remaining: 200_000,
        work: 32_000_000,
        thresholds,
        words: count.div_ceil(64),
    };
    check.exclude(&items[..split], room, slack)
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn zeros(model: &Model) -> Vec<String> {
        vec!["0".to_string(); validate_model(model).unwrap().b.len()]
    }

    #[test]
    fn residual_smaller_totals_and_structural_requirements() {
        let mut m: Model = serde_json::from_value(json!({
            "name":"residual", "sense":"min","objective":["0","0","1","1"],
            "variables":[
                {"name":"x","kind":"integer","lower":"0","upper":"1"},
                {"name":"y","kind":"binary","lower":"0","upper":"1"},
                {"name":"u","lower":"0","upper":"4"},
                {"name":"v","lower":"0","upper":"4"}
            ],
            "constraints":[
                {"name":"first","relation":"eq","coefficients":["1","2","1","0"],"rhs":"4"},
                {"name":"second","relation":"eq","coefficients":["1","2","0","1"],"rhs":"4"}
            ]
        }))
        .unwrap();
        let p = zeros(&m);
        let c = AtomicBool::new(false);
        let best = Q::new(2, 1).unwrap();
        assert!(optimal(&m, best, &p, &c));
        // x=0,y=1 attains 4, but adding x is strictly better.
        assert!(!optimal(&m, Q::new(4, 1).unwrap(), &p, &c));
        assert!(!optimal(&m, best, &p, &AtomicBool::new(true)));
        m.constraints[1].coefficients.swap(2, 3);
        assert!(!optimal(&m, best, &p, &c));
        m.constraints[1].coefficients.swap(2, 3);
        m.constraints[1].coefficients[0] = "1/2".into();
        assert!(!optimal(&m, best, &p, &c));
        m.constraints[1].coefficients[0] = "1".into();
        m.variables[2].lower = "-1".into();
        assert!(!optimal(&m, best, &p, &c));
    }

    #[test]
    fn packing_exhaustion_matches_independent_enumeration_with_untrusted_prices() {
        let cancel = AtomicBool::new(false);
        for seed in 0..12 {
            // 3^8 exceeds the suffix capacity, exercising both prefix
            // exclusions and intersections of multiword assignment masks.
            let vars: Vec<_> = (0..8)
                .map(|j| {
                    json!({
                        "name":format!("x{j}"),"kind":"integer","lower":"0","upper":"2"
                    })
                })
                .collect();
            let sign = if seed % 2 == 0 { 1 } else { -1 };
            let c: Vec<i64> = (0..8).map(|j| 1 + (j * 13 + 7 * seed) % 23).collect();
            let a: Vec<i64> = (0..8).map(|j| (3 * j + 5 * seed) % 17).collect();
            let b: Vec<i64> = (0..8).map(|j| (7 * j + 3 * seed) % 13).collect();
            let m:Model=serde_json::from_value(json!({
                "name":"pack","sense": if sign==1 {"max"} else {"min"},
                "objective":c.iter().map(|x|(x*sign).to_string()).collect::<Vec<_>>(),
                "variables":vars,"constraints":[
                    {"name":"a","relation":"le","coefficients":a.iter().map(ToString::to_string).collect::<Vec<_>>(),"rhs":"30"},
                    {"name":"b","relation":"le","coefficients":b.iter().map(ToString::to_string).collect::<Vec<_>>(),"rhs":"31"}
                ]
            })).unwrap();
            let mut values = Vec::new();
            for mut k in 0..6561 {
                let (mut x, mut y, mut profit) = (0, 0, 0);
                for i in 0..8 {
                    let digit = k % 3;
                    k /= 3;
                    x += a[i] * digit;
                    y += b[i] * digit;
                    profit += c[i] * digit;
                }
                if x <= 30 && y <= 31 {
                    values.push(profit);
                }
            }
            values.sort_unstable();
            values.dedup();
            let best = Q::new((sign * values.pop().unwrap()).into(), 1).unwrap();
            let worse = Q::new((sign * values.pop().unwrap()).into(), 1).unwrap();
            let mut prices = zeros(&m);
            prices[0] = format!("{}/3", seed);
            prices[1] = format!("{}/7", 13 - seed);
            assert!(optimal(&m, best, &prices, &cancel));
            assert!(!optimal(&m, worse, &prices, &cancel));
            prices[0] = i128::MAX.to_string();
            assert!(!optimal(&m, best, &prices, &cancel));
            assert!(!optimal(&m, best, &[], &cancel));
        }
    }

    #[test]
    fn incomplete_prefix_or_suffix_cannot_certify() {
        let row = Item {
            column: [1; ROWS],
            upper: 1,
            weight: 0,
        };
        assert!(Threshold::build(&[row], 0, &mut 1).is_none());
        let cancel = AtomicBool::new(false);
        let mut replay = Check {
            cancel: &cancel,
            remaining: 0,
            work: 1,
            thresholds: vec![],
            words: 1,
        };
        assert!(replay.exclude(&[], [0; ROWS], -1).is_none());
        replay.remaining = 1;
        replay.work = 0;
        replay.thresholds.push(Threshold {
            levels: vec![-1],
            masks: vec![[0; WORDS]],
        });
        let mut room = [0; ROWS];
        room[0] = -1;
        assert!(replay.exclude(&[], room, 1).is_none());
    }
}
