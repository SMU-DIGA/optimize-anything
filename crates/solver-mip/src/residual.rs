//! RSI v10. Search one-sided binary residuals with single and paired
//! flips. This is a repair heuristic, never an optimality test.
use super::{cancellation_requested, AtomicBool};

pub(super) const ROWS: usize = 8;
pub(super) type Key = [i64; ROWS];

fn dot(a: &Key, b: &Key) -> i128 {
    a.iter()
        .zip(b)
        .map(|(&x, &y)| i128::from(x) * i128::from(y))
        .sum()
}

/// The caller limits coefficients and RHSs to i32 and the model to 64
/// variables. Sums fit i64 and their quadratic scores fit i128.
pub(super) fn repair(
    columns: &[Key],
    rhs: Key,
    upper: Key,
    cancel: Option<&AtomicBool>,
) -> Option<(u64, Key)> {
    let n = columns.len();
    let gram = columns
        .iter()
        .map(|a| columns.iter().map(|b| dot(a, b)).collect::<Vec<_>>())
        .collect::<Vec<_>>();
    let shift = (columns.iter().flatten().map(|a| a.abs()).max()? + 16) / 32;
    let mut best = i64::MAX;
    let mut winner = None;
    let mut score = vec![0i128; n];
    let mut tabu = vec![0; n];
    let mut random = 42u64; // deterministic starts and tabu tenures
    let mut draw = || {
        random ^= random << 13;
        random ^= random >> 7;
        random ^= random << 17;
        random
    };
    const STARTS: usize = 4;
    let steps = 512.min(4_000_000 / (STARTS * n * n));
    for start in 0..STARTS {
        let mut mask = if start == 0 {
            0
        } else {
            draw() & (u64::MAX >> (64 - n))
        };
        let mut slack = rhs;
        for (j, col) in columns.iter().enumerate() {
            if mask & (1 << j) != 0 {
                for (r, a) in slack.iter_mut().zip(col) {
                    *r -= a;
                }
            }
        }
        tabu.fill(0);
        for step in 0..=steps {
            if cancellation_requested(cancel) {
                return None;
            }
            if slack.iter().zip(upper).all(|(&s, u)| 0 <= s && s <= u) {
                let sum = slack.iter().sum();
                if sum < best {
                    winner = Some((mask, slack));
                    best = sum;
                    if best == 0 {
                        return winner;
                    }
                }
            }
            if step == steps {
                break;
            }
            let centered = slack.map(|s| s - shift);
            let sign = |j: usize| if mask & (1 << j) == 0 { -1i128 } else { 1 };
            let mut move_pair = None;
            let mut min_change = i128::MAX;
            for i in 0..n {
                if tabu[i] > step {
                    continue;
                }
                // Squared distance to a target slightly inside the feasible orthant.
                score[i] = 2 * sign(i) * dot(&centered, &columns[i]) + gram[i][i];
                if score[i] < min_change {
                    min_change = score[i];
                    move_pair = Some((i, i));
                }
                for j in 0..i {
                    if tabu[j] > step {
                        continue;
                    }
                    let change = score[i] + score[j] + 2 * sign(i) * sign(j) * gram[i][j];
                    if change < min_change {
                        min_change = change;
                        move_pair = Some((i, j));
                    }
                }
            }
            let Some((i, j)) = move_pair else { break };
            let until = step + 1 + (draw() % 8) as usize;
            for k in [i, j] {
                let delta = if mask & (1 << k) == 0 { -1 } else { 1 };
                for (s, a) in slack.iter_mut().zip(columns[k]) {
                    *s += delta * a;
                }
                mask ^= 1 << k;
                tabu[k] = until;
                if i == j {
                    break;
                }
            }
        }
    }
    winner
}
