//! Published heuristics and bounding methods for the benchmark tracks.
//!
//! Everything returned here is a proposal. A solution or a bound counts only
//! after the matching checker in `tools/tracks` has recomputed it from the
//! original input. The checkers share no code with this crate.
#[cfg(any(feature = "convex", feature = "mip"))]
pub mod mps;
#[cfg(any(feature = "vrp", feature = "pdptw"))]
pub mod routes;
pub mod util;

#[cfg(feature = "blackbox")]
pub mod blackbox;
#[cfg(feature = "convex")]
pub mod convex;
#[cfg(feature = "cvrp")]
pub mod cvrp;
#[cfg(feature = "mip")]
pub mod mip;
#[cfg(feature = "pdptw")]
pub mod pdptw;
#[cfg(feature = "qplib")]
pub mod qplib;
#[cfg(feature = "rcpsp")]
pub mod rcpsp;
#[cfg(feature = "tsp")]
pub mod tsp;
#[cfg(feature = "vrp")]
pub mod vrp;

use serde_json::{json, Value};
use util::Clock;

/// What every solver receives besides the raw input bytes.
#[derive(Clone, Debug)]
pub struct Context {
    pub clock: Clock,
    pub seed: u64,
    /// Name of a method of the track. `None` runs the default.
    pub method: Option<String>,
    /// Whether to spend time on a proof for this input. Without it, `cvrp` and the integer programs only look for solutions,
    /// and the guarantee is that of the method (`stats.guarantee`). The other tracks do not read it.
    pub bound: bool,
}

/// A proposal. `solution` and `evidence` follow the format of the track's checker.
#[derive(Clone, Debug, Default)]
pub struct Outcome {
    pub method: String,
    /// Claimed objective in the sense of the input. The checker recomputes it.
    pub objective: Option<f64>,
    /// Claimed bound on the optimum. It needs `evidence`.
    pub bound: Option<f64>,
    pub solution: Value,
    pub evidence: Value,
    /// Seconds since the start and the objective of every improvement.
    pub trace: Vec<(f64, f64)>,
    pub stats: Value,
}

impl Outcome {
    pub fn json(&self) -> Value {
        json!({
            "method": self.method, "objective": self.objective, "bound": self.bound,
            "solution": self.solution, "evidence": self.evidence,
            "trace": self.trace, "stats": self.stats,
        })
    }
}

pub type Solver = fn(&[u8], &Context) -> Result<Outcome, String>;

/// Tracks of this build with their methods, default first.
pub fn tracks() -> Vec<(&'static str, &'static [&'static str], Solver)> {
    vec![
        #[cfg(feature = "tsp")]
        ("tsp", tsp::METHODS, tsp::run),
        #[cfg(feature = "cvrp")]
        ("cvrp", cvrp::METHODS, cvrp::run),
        #[cfg(feature = "vrp")]
        ("vrp", vrp::METHODS, vrp::run),
        #[cfg(feature = "pdptw")]
        ("pdptw", pdptw::METHODS, pdptw::run),
        #[cfg(feature = "rcpsp")]
        ("rcpsp", rcpsp::METHODS, rcpsp::run),
        #[cfg(feature = "qplib")]
        ("qplib", qplib::METHODS, qplib::run),
        #[cfg(feature = "convex")]
        ("convex", convex::METHODS, convex::run),
        #[cfg(feature = "mip")]
        ("mip", mip::METHODS, mip::run),
    ]
}
