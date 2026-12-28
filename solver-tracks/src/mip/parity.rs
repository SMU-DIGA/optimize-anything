//! Sums of rows with halves whose right side is not whole although every coefficient that matters is.
//!
//! Such a sum gives a zero-half cut (Caprara and Fischetti, "{0, 1/2}-Chvatal-Gomory cuts", 1996). Columns at a
//! bound do not matter. What is left is a system of odd coefficients, one line per nearly tight row, and lines are
//! added without carry until few odd columns remain (Koster, Zymolka and Kutschka, "Algorithms to separate
//! {0, 1/2}-Chvatal-Gomory cuts", 2009). The rounding itself happens in `cuts`.
use crate::util::Clock;

/// One row with whole coefficients.
pub struct Line {
    pub row: usize,
    /// Factor that makes the row whole.
    pub scale: f64,
    /// Columns away from their bounds with an odd coefficient, in order.
    pub odd: Vec<u32>,
    /// Is the side of the row, measured from the bounds of the columns, odd?
    pub side: bool,
    /// Distance of the row from its side.
    pub slack: f64,
}

struct State {
    odd: Vec<u32>,
    side: bool,
    slack: f64,
    /// Lines that were added up, in order.
    from: Vec<u32>,
}

/// Work in list entries, and sums that are returned.
const TICKS: usize = 20_000_000;
const MOST: usize = 500;

/// Entries that are in exactly one of two sorted lists.
fn either(a: &[u32], b: &[u32]) -> Vec<u32> {
    let mut out = Vec::with_capacity(a.len() + b.len());
    let (mut i, mut k) = (0, 0);
    while i < a.len() && k < b.len() {
        match a[i].cmp(&b[k]) {
            std::cmp::Ordering::Less => (out.push(a[i]), i += 1).1,
            std::cmp::Ordering::Greater => (out.push(b[k]), k += 1).1,
            std::cmp::Ordering::Equal => (i, k) = (i + 1, k + 1),
        }
    }
    out.extend(&a[i..]);
    out.extend(&b[k..]);
    out
}

/// Sets of rows with their factors, before the half. `value` is the distance of a column from its nearer bound.
pub fn halves(lines: &[Line], value: &[f64], clock: &Clock) -> Vec<Vec<(usize, f64)>> {
    let mut state: Vec<State> =
        lines.iter().enumerate().map(|(k, l)| State { odd: l.odd.clone(), side: l.side, slack: l.slack, from: vec![k as u32] }).collect();
    let mut holds: Vec<Vec<u32>> = vec![Vec::new(); value.len()];
    for (k, s) in state.iter().enumerate() {
        s.odd.iter().for_each(|&j| holds[j as usize].push(k as u32));
    }
    let mut out = Vec::new();
    let mut order: Vec<u32> = (0..lines.len() as u32).collect();
    order.sort_by_key(|&k| (state[k as usize].odd.len(), k));
    let mut done = vec![false; lines.len()];
    let mut ticks = 0;
    // What a point at the present solution loses by rounding down, half of one unit at most.
    let good = |s: &State| s.side && s.from.len() > 1 && s.slack + s.odd.iter().map(|&j| value[j as usize]).sum::<f64>() < 1.0 - 1e-2;
    for r in order {
        let r = r as usize;
        done[r] = true;
        if state[r].odd.is_empty() {
            continue;
        }
        if ticks > TICKS || out.len() >= MOST || clock.over() {
            break;
        }
        // The column that costs most is removed from all other lines.
        let c = state[r].odd.iter().copied().max_by(|&a, &b| value[a as usize].total_cmp(&value[b as usize]).then(b.cmp(&a))).unwrap();
        for k in std::mem::take(&mut holds[c as usize]) {
            let k = k as usize;
            if k == r || state[k].odd.binary_search(&c).is_err() {
                continue;
            }
            let odd = either(&state[k].odd, &state[r].odd);
            ticks += odd.len() + state[r].from.len() + state[k].from.len() + 10;
            for &j in &state[r].odd {
                if j != c && odd.binary_search(&j).is_ok() {
                    holds[j as usize].push(k as u32);
                }
            }
            let s = State {
                odd,
                side: state[k].side != state[r].side,
                slack: state[k].slack + state[r].slack,
                from: either(&state[k].from, &state[r].from),
            };
            if good(&s) {
                out.push(s.from.iter().map(|&l| (lines[l as usize].row, lines[l as usize].scale)).collect());
            }
            state[k] = s;
        }
        if done.iter().all(|&d| d) {
            break;
        }
    }
    out
}
