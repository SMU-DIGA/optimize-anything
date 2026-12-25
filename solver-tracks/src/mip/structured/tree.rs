//! Depth-first branch and bound over a binary program with small relaxations.
use super::super::branch::{self, End, Rules, Step};
use super::lp::{Lp, Status};
use crate::util::Clock;

struct Walk<'a, V> {
    cutoff: f64,
    limit: usize,
    clock: &'a Clock,
    nodes: &'a mut usize,
    visit: V,
}

impl<V: FnMut(&[f64]) -> f64> Rules for Walk<'_, V> {
    type Node = Lp;
    type Why = ();

    fn explore(&mut self, lp: &mut Lp) -> Step<()> {
        *self.nodes += 1;
        if *self.nodes > self.limit || (*self.nodes % 16 == 0 && self.clock.over()) {
            return Step::Stop(());
        }
        match lp.solve(self.cutoff, 5000, self.clock) {
            Status::Infeasible | Status::Cut => return Step::Closed,
            Status::Stopped => return Step::Stop(()),
            Status::Optimal => {}
        }
        let x = lp.x();
        self.cutoff = (self.visit)(&x);
        let gap = self.cutoff - lp.value;
        if gap <= 0.0 {
            return Step::Closed;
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
        branch.map_or(Step::Closed, |(_, k)| Step::Split { column: k, at: 0, up: x[k].round() == 1.0 })
    }

    fn range(&self, lp: &Lp, column: usize) -> Option<(i64, i64)> {
        let (low, high) = lp.range(column);
        Some((low as i64, high as i64))
    }

    fn split(&self, lp: Lp, column: usize, _: i64) -> Option<(Lp, Lp)> {
        let (mut lower, mut upper) = (lp.clone(), lp);
        lower.fix(column, 0.0);
        upper.fix(column, 1.0);
        Some((lower, upper))
    }
}

/// Searches for points with a value below `cutoff`. `visit` sees the relaxed point of every node
/// and returns the cutoff to use from then on. True if the tree is exhausted within `limit` nodes.
pub fn search(root: Lp, cutoff: f64, limit: usize, clock: &Clock, nodes: &mut usize, visit: impl FnMut(&[f64]) -> f64) -> bool {
    let walk = Walk { cutoff, limit, clock, nodes, visit };
    #[cfg(test)]
    let walk = branch::tests::Checked {
        rules: walk,
        view: |_: &Walk<_>, lp: &Lp| (0..lp.x().len()).map(|j| lp.range(j)).map(|r| (r.0 as i64, r.1 as i64)).collect(),
    };
    let mut walk = walk;
    branch::run(&mut walk, &mut vec![root]) == End::Closed
}
