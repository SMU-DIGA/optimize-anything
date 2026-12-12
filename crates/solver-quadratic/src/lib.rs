//! Small exact convex quadratic programs with independently checked KKT evidence.
//!
//! The objective is `1/2 x^T Q x + c^T x`, using the linear model's objective
//! coefficients and sense. Continuous variables and affine constraints only.
//! Minimization requires Q positive semidefinite; maximization requires -Q PSD.
//! This Rust implementation is not formally verified. Parsing, normalization and
//! checked rational arithmetic are shared trusted components of both paths.

mod checker;
mod model;
mod solver;

pub use checker::verify;
use serde::{Deserialize, Serialize};
use solver_core::Model;
use std::sync::atomic::AtomicBool;

/// Deliberate small-problem limits for exact active-set enumeration.
pub const MAX_VARIABLES: usize = 8;
pub const MAX_CANONICAL_ROWS: usize = 64;
pub const MAX_ACTIVE_SET_LIMIT: usize = 100_000;

#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct QpProblem {
    pub linear: Model,
    pub quadratic: Vec<Vec<String>>,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PsdCertificate {
    /// Unit lower-triangular matrix L, with H = L diag(diagonal) L^T.
    pub lower: Vec<Vec<String>>,
    pub diagonal: Vec<String>,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct QpCertificate {
    pub version: u32,
    pub primal: Vec<String>,
    /// Nonnegative multipliers for every canonical A x <= b row, including bounds.
    pub dual: Vec<String>,
    pub psd: PsdCertificate,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(default, deny_unknown_fields)]
pub struct SolveOptions {
    pub active_set_limit: usize,
}

impl Default for SolveOptions {
    fn default() -> Self {
        Self {
            active_set_limit: 10_000,
        }
    }
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct SolveResult {
    pub status: String,
    pub message: String,
    pub algorithm: String,
    pub termination_reason: String,
    pub active_sets_checked: usize,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub solution: Option<Vec<String>>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub objective: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub certificate: Option<QpCertificate>,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct VerificationReport {
    pub accepted: bool,
    pub claim: String,
    pub message: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub objective: Option<String>,
    pub kernel_formally_verified: bool,
}

pub fn solve(problem: &QpProblem) -> SolveResult {
    solve_with_options(problem, &SolveOptions::default())
}

pub fn solve_with_options(problem: &QpProblem, options: &SolveOptions) -> SolveResult {
    solve_with_options_and_cancellation(problem, options, None)
}

/// The flag must stay true once cancellation is requested, until this call returns.
/// Cancellation suppresses all candidate points and certificates.
pub fn solve_with_options_and_cancellation(
    problem: &QpProblem,
    options: &SolveOptions,
    cancellation: Option<&AtomicBool>,
) -> SolveResult {
    solver::solve(problem, options, cancellation)
}
