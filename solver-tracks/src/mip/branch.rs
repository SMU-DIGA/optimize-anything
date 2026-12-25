//! Depth-first branch and bound over boxes of integers. `proofs/OptimizeProofs/FromTracks.lean` holds a translation
//! of `run`, and `TreeDriver.lean` proves for every implementation of the rules that a box with `N` points
//! takes at most `2 N - 1` nodes, and that nothing is lost.

/// What a search decides at a node. The order of nodes, the bounds and the columns to split may come from
/// any heuristic or learned model.
pub trait Rules {
    type Node;
    type Why;

    /// Works on a node, which may lose points but never gains any.
    fn explore(&mut self, node: &mut Self::Node) -> Step<Self::Why>;

    /// Least and greatest value that a column can still take.
    fn range(&self, node: &Self::Node, column: usize) -> Option<(i64, i64)>;

    /// The parts with values up to `at` and above. `None` if their numbers do not fit.
    fn split(&self, node: Self::Node, column: usize, at: i64) -> Option<(Self::Node, Self::Node)>;
}

pub enum Step<W> {
    /// No point of the node is wanted.
    Closed,
    /// Divides the node behind the value `at`. The upper part comes first if `up` is set.
    Split { column: usize, at: i64, up: bool },
    /// Ends the search and keeps the node.
    Stop(W),
}

#[derive(Debug, PartialEq)]
pub enum End<W> {
    /// Every node is closed.
    Closed,
    /// All that is open is on the stack.
    Stopped(W),
    /// A split does not divide its node, or has no parts. Nothing is known then.
    Misfit,
}

pub fn run<R: Rules>(rules: &mut R, stack: &mut Vec<R::Node>) -> End<R::Why> {
    while let Some(mut node) = stack.pop() {
        match rules.explore(&mut node) {
            Step::Closed => {}
            Step::Stop(why) => {
                stack.push(node);
                return End::Stopped(why);
            }
            Step::Split { column, at, up } => {
                let Some((low, high)) = rules.range(&node, column) else {
                    return End::Misfit;
                };
                if at < low || high <= at {
                    return End::Misfit;
                }
                let Some((lower, upper)) = rules.split(node, column, at) else {
                    return End::Misfit;
                };
                if up {
                    stack.push(lower);
                    stack.push(upper);
                } else {
                    stack.push(upper);
                    stack.push(lower);
                }
            }
        }
    }
    End::Closed
}

#[cfg(test)]
pub mod tests {
    use super::*;
    use crate::util::Rng;

    thread_local! {
        /// Nodes and splits that `Checked` has seen in this thread.
        pub static SEEN: std::cell::Cell<[usize; 2]> = const { std::cell::Cell::new([0; 2]) };
    }

    /// Checks what `Faithful` in `TreeDriver.lean` asks of the rules. `view` gives the box of a node.
    pub struct Checked<R, V> {
        pub rules: R,
        pub view: V,
    }

    impl<R: Rules, V: Fn(&R, &R::Node) -> Vec<(i64, i64)>> Rules for Checked<R, V> {
        type Node = R::Node;
        type Why = R::Why;

        fn explore(&mut self, node: &mut R::Node) -> Step<R::Why> {
            let before = (self.view)(&self.rules, node);
            let step = self.rules.explore(node);
            let after = (self.view)(&self.rules, node);
            assert!(before.len() == after.len() && after.iter().zip(&before).all(|(a, b)| b.0 <= a.0 && a.0 <= a.1 && a.1 <= b.1));
            let [nodes, splits] = SEEN.get();
            SEEN.set([nodes + 1, splits + usize::from(matches!(step, Step::Split { .. }))]);
            step
        }

        fn range(&self, node: &R::Node, column: usize) -> Option<(i64, i64)> {
            let range = self.rules.range(node, column);
            assert!(range.is_none_or(|r| r == (self.view)(&self.rules, node)[column]));
            range
        }

        fn split(&self, node: R::Node, column: usize, at: i64) -> Option<(R::Node, R::Node)> {
            let before = (self.view)(&self.rules, &node);
            let parts = self.rules.split(node, column, at)?;
            let (mut lower, mut upper) = (before.clone(), before);
            (lower[column].1, upper[column].0) = (at, at + 1);
            assert!((self.view)(&self.rules, &parts.0) == lower && (self.view)(&self.rules, &parts.1) == upper);
            Some(parts)
        }
    }

    /// Rules without any sense: nodes close, shrink, split and stop at random.
    struct Random {
        rng: Rng,
        nodes: usize,
        stop: usize,
        wrong: bool,
        closed: Vec<Vec<(i64, i64)>>,
    }

    impl Rules for Random {
        type Node = Vec<(i64, i64)>;
        type Why = ();

        fn explore(&mut self, node: &mut Self::Node) -> Step<()> {
            if self.nodes == self.stop {
                return Step::Stop(());
            }
            self.nodes += 1;
            let open: Vec<usize> = (0..node.len()).filter(|&j| node[j].0 < node[j].1).collect();
            if open.is_empty() || self.rng.below(12) == 0 {
                self.closed.push(node.clone());
                return Step::Closed;
            }
            let column = open[self.rng.below(open.len())];
            let (low, high) = node[column];
            let at = low + self.rng.below((high - low) as usize) as i64;
            Step::Split { column, at: if self.wrong { high } else { at }, up: self.rng.below(2) == 0 }
        }

        fn range(&self, node: &Self::Node, column: usize) -> Option<(i64, i64)> {
            node.get(column).copied()
        }

        fn split(&self, node: Self::Node, column: usize, at: i64) -> Option<(Self::Node, Self::Node)> {
            let (mut lower, mut upper) = (node.clone(), node);
            (lower[column].1, upper[column].0) = (at, at + 1);
            Some((lower, upper))
        }
    }

    fn points(b: &[(i64, i64)]) -> usize {
        b.iter().map(|r| (r.1 - r.0 + 1) as usize).product()
    }

    #[test]
    fn any_rules_end_within_the_proved_number_of_nodes() {
        let mut longest = 0.0f64;
        for seed in 0..2000 {
            let mut rng = Rng::new(seed);
            let root: Vec<(i64, i64)> = (0..1 + rng.below(4)).map(|_| (-1, rng.below(4) as i64)).collect();
            let most = 2 * points(&root) - 1;
            let stop = if seed % 3 == 0 { rng.below(most + 1) } else { usize::MAX };
            let mut rules = Random { rng, nodes: 0, stop, wrong: false, closed: Vec::new() };
            let mut stack = vec![root.clone()];
            let end = run(&mut rules, &mut stack);
            assert!(rules.nodes <= most);
            longest = longest.max(rules.nodes as f64 / most as f64);
            assert_eq!(end == End::Closed, stack.is_empty());
            // The closed and the open nodes divide the root.
            assert_eq!(rules.closed.iter().chain(&stack).map(|b| points(b)).sum::<usize>(), points(&root));
        }
        assert!(longest == 1.0);
    }

    #[test]
    fn a_split_that_divides_nothing_ends_the_search() {
        let mut rules = Random { rng: Rng::new(1), nodes: 0, stop: usize::MAX, wrong: true, closed: Vec::new() };
        assert_eq!(run(&mut rules, &mut vec![vec![(0, 9); 3]]), End::Misfit);
        assert_eq!(rules.nodes, 1);
    }
}
