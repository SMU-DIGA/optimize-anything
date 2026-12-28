//! A small neural network that guesses what a split would gain, without solving anything.
//!
//! It only says which column to split next. The common tree search checks each split, and the bound of a node comes from
//! exact prices, so no weights can make a proof wrong or longer than the proved number of nodes (`steered_faithful`
//! and `steered_honest` in `TreeDriver.lean`). Good weights only make the tree small.
//!
//! `tools/tracks/learn_branching.py` trains the weights on random covers.

/// Numbers that describe a column at a node.
pub const FACTS: usize = 14;

/// One hidden layer with `tanh`, and two sigmoids for the gain down and up, as shares of what the node lacks.
#[derive(Debug)]
pub struct Net {
    /// Weights of a line and its constant at the end.
    hidden: Vec<Vec<f64>>,
    out: Vec<Vec<f64>>,
}

impl Net {
    /// `None` if the text does not describe a network of this shape.
    pub fn new(text: &str) -> Option<Self> {
        let read = |part: &str| -> Option<Vec<Vec<f64>>> {
            part.lines().filter(|l| !l.trim().is_empty()).map(|l| l.split_whitespace().map(|v| v.parse().ok()).collect()).collect()
        };
        let (hidden, out) = text.split_once("--")?;
        let net = Self { hidden: read(hidden)?, out: read(out)? };
        let fits = net.hidden.iter().all(|w| w.len() == FACTS + 1) && net.out.len() == 2;
        (fits && net.out.iter().all(|w| w.len() == net.hidden.len() + 1)).then_some(net)
    }

    /// The network that is part of the program.
    pub fn trained() -> Option<&'static Self> {
        static NET: std::sync::LazyLock<Option<Net>> = std::sync::LazyLock::new(|| Net::new(include_str!("advice.txt")));
        NET.as_ref()
    }

    pub fn gains(&self, facts: &[f64; FACTS]) -> [f64; 2] {
        let line = |w: &[f64], x: &[f64]| w[x.len()] + w.iter().zip(x).map(|(a, b)| a * b).sum::<f64>();
        let hidden: Vec<f64> = self.hidden.iter().map(|w| line(w, facts).tanh()).collect();
        [0, 1].map(|k| 1.0 / (1.0 + (-line(&self.out[k], &hidden)).exp()))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_weights_fit_and_the_shape_is_checked() {
        let net = Net::trained().unwrap();
        assert!(net.gains(&[0.5; FACTS]).iter().all(|g| (0.0..=1.0).contains(g)));
        assert!(Net::new("1 2\n--\n1 2\n3 4\n").is_none() && Net::new("").is_none());
    }
}
