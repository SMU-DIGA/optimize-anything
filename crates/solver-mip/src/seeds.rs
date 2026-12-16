//! Feasible point proposals only. All candidates require exact verification.
use super::{cancellation_requested, AtomicBool, CanonicalModel, Model, Rational};
use solver_core::dot;

/// RSI v12. Eliminate integral equalities modulo two, back-substitute
/// the binary variables and reconstruct any private even integer slacks.
/// A parity contradiction or failed reconstruction never closes a node.
pub(super) fn parity(
    model: &Model,
    lp: &CanonicalModel,
    cancel: Option<&AtomicBool>,
) -> Option<Vec<String>> {
    let n = model.variables.len();
    if n > 64
        || model.variables.iter().any(|v| v.kind == "continuous")
        || !model.constraints.iter().any(|r| r.relation == "eq")
    {
        return None;
    }
    let start = lp.b.len() - 2 * n;
    let bits: Vec<_> = (0..n)
        .map(|j| lp.b[start + 2 * j] == Rational::ONE && lp.b[start + 2 * j + 1].is_zero())
        .collect();
    let mut pivots = vec![None; n];
    let mut slacks = vec![None; n];
    let mut r = 0;
    for constraint in &model.constraints {
        if cancellation_requested(cancel) {
            return None;
        }
        if constraint.relation != "eq" {
            r += 1;
            continue;
        }
        let rhs = lp.b[r];
        if !rhs.is_integer() {
            return None;
        }
        let mut mask = 0u64;
        let mut slack = None;
        for (j, &a) in lp.a[r].iter().enumerate() {
            if a.is_zero() {
                continue;
            }
            if !a.is_integer() {
                return None;
            }
            let odd = a.numerator() & 1 != 0;
            if bits[j] {
                mask |= u64::from(odd) << j;
            } else {
                if odd || slack.is_some() || slacks[j].is_some() {
                    return None;
                }
                slack = Some(j);
                slacks[j] = Some(r);
            }
        }
        let mut value = rhs.numerator() & 1 != 0;
        while mask != 0 {
            let j = mask.trailing_zeros() as usize;
            if let Some((other, parity)) = pivots[j] {
                mask ^= other;
                value ^= parity;
            } else {
                pivots[j] = Some((mask, value));
                break;
            }
        }
        if mask == 0 && value {
            return None;
        }
        r += 2;
    }
    let mut chosen = 0u64;
    for (j, row) in pivots.into_iter().enumerate().rev() {
        if let Some((mask, value)) = row {
            if ((mask & chosen).count_ones() % 2 != 0) != value {
                chosen |= 1 << j;
            }
        }
    }
    let mut point = (0..n)
        .map(|j| {
            if chosen & (1 << j) == 0 {
                Rational::ZERO
            } else {
                Rational::ONE
            }
        })
        .collect::<Vec<_>>();
    for (j, r) in slacks.into_iter().enumerate() {
        if let Some(r) = r {
            let residual = lp.b[r].checked_sub(dot(&lp.a[r], &point).ok()?).ok()?;
            point[j] = residual.checked_div(lp.a[r][j]).ok()?;
        }
    }
    Some(point.iter().map(ToString::to_string).collect())
}

/// RSI v7. Try adding a bit, then exchange selected and unselected
/// columns to repair the overfull rows at that fixed cardinality.
/// Both packing and the complement of a unit-cost cover use this form.
pub(super) fn exchanges(
    rows: &[(u64, i128)],
    n: usize,
    mut best: u64,
    cancel: Option<&AtomicBool>,
) -> u64 {
    if rows.len() > 128 || rows.iter().any(|&(_, cap)| cap < 0) {
        return best;
    }
    let mut columns = vec![0u128; n];
    for (r, &(mask, _)) in rows.iter().enumerate() {
        for (j, col) in columns.iter_mut().enumerate() {
            if mask & (1 << j) != 0 {
                *col |= 1 << r;
            }
        }
    }
    let mut steps = 1024.min(1_000_000 / (n * n));
    let mut tabu = vec![0usize; n];
    while best.count_ones() < n as u32 {
        let mut trial = best | (1 << best.trailing_ones());
        tabu.fill(0);
        loop {
            if steps == 0 || cancellation_requested(cancel) {
                return best;
            }
            steps -= 1;
            let mut over = 0u128;
            let mut tight = 0u128;
            for (r, &(mask, cap)) in rows.iter().enumerate() {
                let used = i128::from((mask & trial).count_ones());
                if used > cap {
                    over |= 1 << r;
                }
                if used >= cap {
                    tight |= 1 << r;
                }
            }
            if over == 0 {
                best = trial;
                break;
            }
            let mut moves = None;
            let mut score = i32::MIN;
            for (i, &a) in columns.iter().enumerate() {
                if trial & (1 << i) == 0 || tabu[i] > 0 {
                    continue;
                }
                let gain = (a & over).count_ones() as i32;
                for (j, &b) in columns.iter().enumerate() {
                    if trial & (1 << j) != 0 || tabu[j] > 0 {
                        continue;
                    }
                    let change = gain - (b & tight & !a).count_ones() as i32;
                    if change > score {
                        moves = Some((i, j));
                        score = change;
                    }
                }
            }
            let Some((i, j)) = moves else { return best };
            trial ^= (1 << i) | (1 << j);
            for time in &mut tabu {
                *time = time.saturating_sub(1);
            }
            let k = trial.count_ones() as usize;
            let tenure = 3.min(k - 1).min(n - k - 1);
            tabu[i] = tenure;
            tabu[j] = tenure;
        }
    }
    best
}

/// RSI v13. In unit-capacity packing, each row induces a clique.
/// Favor the item that rules out the fewest still-available items.
/// Deterministically rotate ties, keeping any better greedy seed.
pub(super) fn low_conflict(
    rows: &[(u64, i128)],
    n: usize,
    mut best: u64,
    cancel: Option<&AtomicBool>,
) -> u64 {
    if !rows.iter().all(|&(_, cap)| cap == 1) {
        return best;
    }
    let conflicts = (0..n)
        .map(|i| {
            let bit = 1u64 << i;
            rows.iter()
                .filter(|&&(mask, _)| mask & bit != 0)
                .fold(bit, |a, &(mask, _)| a | mask)
        })
        .collect::<Vec<_>>();
    for start in 0..n.min(32) {
        if cancellation_requested(cancel) {
            return best;
        }
        let mut available = u64::MAX >> (64 - n);
        let mut chosen = 0u64;
        while available != 0 {
            let mut todo = available;
            let mut choice = 0;
            let mut score = (u32::MAX, 0);
            while todo != 0 {
                let j = todo.trailing_zeros() as usize;
                todo &= todo - 1;
                let rank = ((available & conflicts[j]).count_ones(), (j + n - start) % n);
                if rank < score {
                    choice = j;
                    score = rank;
                }
            }
            chosen |= 1 << choice;
            available &= !conflicts[choice];
        }
        if chosen.count_ones() > best.count_ones() {
            best = chosen;
        }
    }
    best
}

/// RSI v13. One monotone sweep after a budget stop. Move each coordinate
/// toward the more profitable endpoint while keeping every other one fixed.
/// Canonical rows include all variable bounds. A failed exact calculation
/// simply discards the proposal, preserving the already verified point.
pub(super) fn polish(
    model: &Model,
    lp: &CanonicalModel,
    point: &[String],
    cancel: Option<&AtomicBool>,
) -> Option<Vec<String>> {
    let mut x = solver_core::parse_vector(point).ok()?;
    let mut slack =
        lp.a.iter()
            .zip(&lp.b)
            .map(|(a, b)| b.checked_sub(dot(a, &x).ok()?).ok())
            .collect::<Option<Vec<_>>>()?;
    let mut changed = false;
    for (j, cost) in lp.objective.iter().enumerate() {
        if cancellation_requested(cancel) {
            return None;
        }
        if cost.is_zero() {
            continue;
        }
        let down = cost.is_negative();
        let mut limit = None;
        for (row, &s) in lp.a.iter().zip(&slack) {
            let a = row[j];
            if a.is_zero() || a.is_negative() != down {
                continue;
            }
            let delta = s
                .checked_div(if down { a.checked_neg().ok()? } else { a })
                .ok()?;
            if delta.is_zero() || limit.is_none() || delta.checked_cmp(limit?).ok()?.is_lt() {
                limit = Some(delta);
                if delta.is_zero() {
                    break;
                }
            }
        }
        let mut step = limit?;
        if model.variables[j].kind != "continuous" {
            step = Rational::new(step.floor().ok()?, 1).ok()?;
        }
        if step.is_negative() || step.is_zero() {
            continue;
        }
        if down {
            step = step.checked_neg().ok()?;
        }
        x[j] = x[j].checked_add(step).ok()?;
        for (row, s) in lp.a.iter().zip(&mut slack) {
            *s = s.checked_sub(row[j].checked_mul(step).ok()?).ok()?;
        }
        changed = true;
    }
    changed.then(|| x.iter().map(ToString::to_string).collect())
}
