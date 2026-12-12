//! Exact bounded polynomial search and an independent complete-tree checker.
//!
//! The checker does not call the search. Parsing, rational arithmetic and interval
//! primitives are shared trusted code; this Rust implementation is not formally
//! verified. A positive gap is an absolute objective error bound, not exact
//! optimality. Cancellation/budgets never turn an incomplete tree into a proof.

mod checker;
mod interval;
mod search;

pub use checker::{verify, verify_feasible, verify_feasible_with_cancel, verify_with_cancel};
pub use search::solve;
use serde::{Deserialize, Serialize};
use solver_core::Variable;

pub const MAX_VARIABLES: usize = 8;
pub const MAX_CONSTRAINTS: usize = 64;
pub const MAX_TERMS: usize = 128;
pub const MAX_TOTAL_TERMS: usize = 1024;
pub const MAX_DEGREE: u32 = 8;
pub const MAX_NODES: usize = 4095;
pub const MAX_DEPTH: usize = 64;
pub const MAX_ARITHMETIC_STEPS: usize = 2_000_000;

pub type Polynomial = Vec<Term>;

#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Term {
    pub coefficient: String,
    pub powers: Vec<u32>,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PolynomialConstraint {
    pub name: String,
    pub polynomial: Polynomial,
    pub relation: String,
    pub rhs: String,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PolynomialProblem {
    pub name: String,
    pub sense: String,
    pub variables: Vec<Variable>,
    pub objective: Polynomial,
    pub constraints: Vec<PolynomialConstraint>,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GlobalOptions {
    pub max_nodes: usize,
    pub max_depth: usize,
    /// Absolute objective tolerance, parsed as an exact nonnegative rational.
    pub epsilon: String,
}

impl Default for GlobalOptions {
    fn default() -> Self {
        Self {
            max_nodes: 2047,
            max_depth: 48,
            epsilon: "1/1000".into(),
        }
    }
}

#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GlobalCertificate {
    pub version: u32,
    pub epsilon: String,
    pub incumbent: Option<Vec<String>>,
    /// Root is 0; every node must occur exactly once in one complete tree.
    pub nodes: Vec<GlobalNode>,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum GlobalNode {
    /// Continuous: [lo, at] and [at, hi]. Discrete: [lo, at] and [at+1, hi].
    Split {
        variable: usize,
        at: String,
        left: usize,
        right: usize,
    },
    /// Checker recomputes the objective interval and the incumbent cutoff.
    Bound {},
    /// Checker recomputes a strict interval contradiction for this constraint.
    Infeasible { constraint: usize },
    /// At least one reconstructed variable interval is empty.
    Empty {},
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct GlobalVerification {
    pub accepted: bool,
    pub claim: String,
    pub message: String,
    pub objective: Option<String>,
    /// Upper bound for max, lower bound for min, in the original objective sense.
    pub global_bound: Option<String>,
    pub absolute_gap: Option<String>,
    pub kernel_formally_verified: bool,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct GlobalStats {
    pub nodes_created: usize,
    pub nodes_closed: usize,
    pub evaluated_points: usize,
    pub arithmetic_steps: usize,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct GlobalResult {
    pub status: String,
    pub termination: String,
    pub message: String,
    pub solution: Option<Vec<String>>,
    pub objective: Option<String>,
    pub global_bound: Option<String>,
    pub absolute_gap: Option<String>,
    pub certificate: Option<GlobalCertificate>,
    pub verification: Option<GlobalVerification>,
    pub stats: GlobalStats,
}

/// Validate and normalize coefficients/domains without performing any search.
pub fn validate_problem(problem: &PolynomialProblem) -> Result<(), String> {
    interval::parse(problem)
        .map(|_| ())
        .map_err(|error| error.to_string())
}
