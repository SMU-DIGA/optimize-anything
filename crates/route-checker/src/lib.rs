//! Independent checker for tours, vehicle routes and lower bounds.
//!
//! It takes the original problem and a proposal, and trusts nothing in the proposal:
//! lengths, loads and bounds are computed again in integers. It shares no code with the
//! solvers. The rules are those of `tools/tracks/check`, a second implementation in
//! Python, and the tests compare both.
//!
//! Integer arithmetic is checked: the crate is built with overflow checks in every
//! profile, and prices beyond `PRICE_LIMIT` are refused before they are added up.
use serde_json::Value;

pub mod cvrp;
mod input;
mod listing;
pub mod pdptw;
pub mod program;
mod set;
mod timed;
pub mod tsp;
pub mod vrp;

/// What the checker computed. A bound holds for every plan of the input.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Checked {
    pub objective: Option<i64>,
    pub bound: Option<i64>,
    pub bound_kind: Option<&'static str>,
}

/// No price, scaled length or sum of prices at one place may be larger.
const PRICE_LIMIT: i64 = 1 << 42;
const INF: i64 = 1 << 61;

/// Checks a proposal for the text of a CVRPLIB or TSPLIB file.
pub fn check(track: &str, raw: &[u8], solution: &Value, evidence: &Value) -> Result<Checked, String> {
    match track {
        "cvrp" => cvrp::Problem::read(raw)?.check(solution, evidence),
        "tsp" => tsp::Problem::read(raw)?.check(solution, evidence),
        "vrp" => vrp::Problem::read(raw)?.check(solution, evidence),
        "pdptw" => pdptw::Problem::read(raw)?.check(solution, evidence),
        _ => Err(format!("No checker for {track}")),
    }
}

/// The track that reads a `.vrp` file, and how many units of the objective make one unit of the file.
pub fn family(raw: &[u8]) -> Result<(&'static str, i64), String> {
    let file = input::File::read(raw)?;
    match file.value("TYPE")? {
        "CVRP" => Ok(("cvrp", 1)),
        "PDPTW" => Ok(("pdptw", pdptw::SCALE)),
        kind => Ok(("vrp", vrp::units(kind)?.0)),
    }
}

fn integer(v: &Value) -> Result<i64, String> {
    v.as_i64().ok_or_else(|| "Expected an integer".to_string())
}

fn price(v: &Value) -> Result<i64, String> {
    let y = integer(v)?;
    if y.unsigned_abs() > PRICE_LIMIT as u64 {
        return Err("A price is too large to check".into());
    }
    Ok(y)
}

/// A price that must not be negative.
fn charge(v: &Value) -> Result<i64, String> {
    match price(v)? {
        y if y < 0 => Err("Negative price".into()),
        y => Ok(y),
    }
}

fn within(total: i128) -> Result<i64, String> {
    if total.unsigned_abs() > PRICE_LIMIT as u128 {
        return Err("Prices add up to more than can be checked".into());
    }
    Ok(total as i64)
}

fn list(v: &Value) -> Result<&Vec<Value>, String> {
    v.as_array().ok_or_else(|| "Expected a list".to_string())
}

fn scale(evidence: &Value) -> Result<i64, String> {
    match integer(&evidence["scale"])? {
        s @ 1..=1_000_000_000 => Ok(s),
        _ => Err("Malformed scale".into()),
    }
}

/// `a / b` rounded up, for positive `b`.
fn ceiling(a: i128, b: i64) -> Result<i64, String> {
    let b = i128::from(b);
    i64::try_from(-(-a).div_euclid(b)).map_err(|_| "The bound is too large".to_string())
}
