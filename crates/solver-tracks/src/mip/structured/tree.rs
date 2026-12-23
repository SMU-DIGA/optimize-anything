//! Depth-first branch and bound over a binary program with small relaxations.
use super::lp::{Lp, Status};
use crate::util::Clock;

/// Searches for points with a value below `cutoff`. `visit` sees the relaxed point of every node
/// and returns the cutoff to use from then on. True if the tree is exhausted within `limit` nodes.
pub fn search(
    root: Lp,
    mut cutoff: f64,
    limit: usize,
    clock: &Clock,
    nodes: &mut usize,
    mut visit: impl FnMut(&[f64]) -> f64,
) -> bool {
    let mut stack = vec![root];
    while let Some(mut lp) = stack.pop() {
        *nodes += 1;
        if *nodes > limit || (*nodes % 16 == 0 && clock.over()) {
            return false;
        }
        match lp.solve(cutoff, 5000, clock) {
            Status::Infeasible | Status::Cut => continue,
            Status::Stopped => return false,
            Status::Optimal => {}
        }
        let x = lp.x();
        cutoff = visit(&x);
        let gap = cutoff - lp.value;
        if gap <= 0.0 {
            continue;
        }
        let mut branch: Option<(f64, usize)> = None;
        for (k, &v) in x.iter().enumerate() {
            let away = (v - 0.5).abs();
            if away < 0.5 - 1e-6 {
                if branch.is_none_or(|b| away < b.0) {
                    branch = Some((away, k));
                }
            } else if lp.reduced(k).abs() > gap {
                // Moving this column costs more than the gap in the whole subtree.
                lp.fix(k, v.round());
            }
        }
        let Some((_, k)) = branch else { continue };
        let near = x[k].round();
        let mut other = lp.clone();
        other.fix(k, 1.0 - near);
        lp.fix(k, near);
        stack.push(other);
        stack.push(lp);
    }
    true
}
