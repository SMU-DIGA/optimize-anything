//! Tours and routes from the searches of `solver-tracks`, with evidence that `route-checker`
//! recomputes from the matrix of the original problem. The two crates share no code.
use super::{vehicle, Evidence, VehicleRouting};
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use route_checker::program;
use solver_tracks::{cvrp, mip, pdptw, tsp, util::Clock, vrp, Context, Outcome, Solver};
use std::fmt::Write;
use std::sync::atomic::{AtomicBool, Ordering};
use std::time::Duration;

/// Small problems are often proved within this many seconds, so they get a short attempt first.
const QUICK: f64 = 1.0;
const SMALL: usize = 40;

/// Stops count from 0, which is the depot or the first city. The evidence numbers them from 1.
#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RouteProof {
    pub routes: Vec<Vec<usize>>,
    pub evidence: Value,
}

fn lines(matrix: &[Vec<i64>]) -> String {
    let mut text = String::new();
    for row in matrix {
        for d in row {
            let _ = write!(text, "{d} ");
        }
        text.push('\n');
    }
    text
}

/// Runs a search on a thread of its own and passes a cancellation on to it.
fn run(
    solver: Solver,
    text: &str,
    cancel: &AtomicBool,
    seconds: f64,
) -> Result<(Value, Value, bool), String> {
    let outcome = launch(solver, text.as_bytes(), cancel, seconds, true)?;
    let proved = outcome.objective.is_some() && outcome.objective == outcome.bound;
    Ok((outcome.solution, outcome.evidence, proved))
}

/// Without `prove` the search only looks for a solution, and may end before the time is over.
fn launch(
    solver: Solver,
    data: &[u8],
    cancel: &AtomicBool,
    seconds: f64,
    prove: bool,
) -> Result<Outcome, String> {
    // The clock of a search is copied freely, so its flag has to outlive it. One byte per run.
    let stop: &'static AtomicBool = Box::leak(Box::new(AtomicBool::new(false)));
    let clock = Clock::new(seconds).until(stop);
    let context = Context {
        clock: if prove { clock } else { clock.until_quiet() },
        seed: 1,
        method: None,
        bound: prove,
    };
    let outcome = std::thread::scope(|scope| {
        let worker = std::thread::Builder::new()
            .stack_size(64 << 20)
            .spawn_scoped(scope, || solver(data, &context))
            .map_err(|e| e.to_string())?;
        while !worker.is_finished() {
            if cancel.load(Ordering::Relaxed) {
                stop.store(true, Ordering::Relaxed);
            }
            std::thread::sleep(Duration::from_millis(5));
        }
        worker.join().map_err(|_| "搜索异常退出".to_string())?
    })?;
    if cancel.load(Ordering::Relaxed) {
        return Err("求解已取消".into());
    }
    Ok(outcome)
}

/// A plan for an MPS model that `route-checker` accepted, with all numbers as exact texts.
#[derive(Clone, Debug, Serialize)]
pub struct Plan {
    pub claim: &'static str,
    pub columns: Vec<String>,
    pub solution: Vec<String>,
    pub objective: String,
    /// The most by which a row is missed, `0` for an exactly feasible plan.
    pub violation: String,
    /// No plan costs less. It comes with the search and needs no proof of its own.
    pub global_bound: Option<String>,
    pub absolute_gap: Option<String>,
    pub relative_gap: Option<f64>,
    /// The method, and what its theorem promises for every model of this kind.
    pub method: String,
    pub guarantee: Value,
}

/// Looks for a good plan for up to `seconds` without a proof for this model. `None` if none was found.
pub fn plan_model(raw: &[u8], cancel: &AtomicBool, seconds: f64) -> Result<Option<Plan>, String> {
    let model = program::Program::read(raw)?;
    let outcome = launch(mip::run, raw, cancel, seconds, false)?;
    if !outcome.solution.is_array() {
        return Ok(None);
    }
    let evidence = |key| outcome.evidence.get(key);
    let (prices, tree) = (evidence("row_prices"), evidence("tree"));
    // A refused tree says nothing about the plan, which is then checked with the prices alone.
    let checked = model
        .check(&outcome.solution, prices, tree)
        .or_else(|_| model.check(&outcome.solution, prices, None))?;
    let exact = program::text(&checked.violation) == "0";
    let gap = checked.bound.as_ref().map(|b| &checked.objective - b);
    let float = |v| program::float(v);
    let solution = outcome.solution.as_array().into_iter().flatten();
    Ok(Some(Plan {
        claim: match &gap {
            _ if !exact => "feasible_within_tolerance",
            Some(g) if program::text(g) == "0" => "exact_optimal",
            Some(_) => "certified_global_gap",
            None => "exact_feasible",
        },
        relative_gap: gap.as_ref().map(|g| float(g) / float(&checked.objective).abs().max(1e-9)),
        absolute_gap: gap.as_ref().map(program::text),
        global_bound: checked.bound.as_ref().map(program::text),
        objective: program::text(&checked.objective),
        violation: program::text(&checked.violation),
        columns: model.columns,
        solution: solution
            .map(|v| v.as_str().map_or_else(|| v.to_string(), str::to_string))
            .collect(),
        guarantee: outcome.stats["guarantee"].clone(),
        method: outcome.method,
    }))
}

fn search(
    solver: Solver,
    text: &str,
    size: usize,
    cancel: &AtomicBool,
    seconds: f64,
) -> Result<(Value, Value), String> {
    if size <= 3 {
        // Two customers or three cities leave next to nothing to search.
        return run(solver, text, cancel, seconds.min(0.2)).map(|r| (r.0, r.1));
    }
    if size <= SMALL && seconds > 2.0 * QUICK {
        if let (plan, evidence, true) = run(solver, text, cancel, QUICK)? {
            return Ok((plan, evidence));
        }
        return run(solver, text, cancel, seconds - QUICK).map(|r| (r.0, r.1));
    }
    run(solver, text, cancel, seconds).map(|r| (r.0, r.1))
}

fn stops(list: &Value) -> Result<Vec<usize>, String> {
    let error = "路线搜索返回了无效的编号";
    list.as_array()
        .ok_or(error)?
        .iter()
        .map(|v| {
            let v = v.as_u64().filter(|&v| v > 0).ok_or(error)?;
            Ok(v as usize - 1)
        })
        .collect()
}

fn numbered(route: &[usize]) -> Value {
    json!(route.iter().map(|v| v + 1).collect::<Vec<_>>())
}

/// The track of a `.vrp` file, and how many units of the objective make one unit of the file.
pub fn route_family(raw: &[u8]) -> Result<(&'static str, i64), String> {
    route_checker::family(raw)
}

/// Plan and evidence for a CVRPLIB or TSPLIB file, with the node numbers of the file.
#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FileProof {
    pub schema_version: u32,
    /// `cvrp`, `vrp`, `pdptw` or `tsp`.
    pub track: String,
    pub solution: Value,
    pub evidence: Value,
}

/// What the checker computed from the file.
#[derive(Clone, Debug, Serialize)]
pub struct FileCheck {
    pub accepted: bool,
    pub claim: &'static str,
    pub objective: i64,
    pub global_bound: Option<i64>,
    pub absolute_gap: Option<i64>,
    pub bound_kind: Option<&'static str>,
}

impl FileProof {
    /// Searches for up to `seconds` and returns only what the checker accepts.
    pub fn solve(
        track: &str,
        raw: &[u8],
        cancel: &AtomicBool,
        seconds: f64,
    ) -> Result<(Self, FileCheck), String> {
        let solver: Solver = match track {
            "cvrp" => cvrp::run,
            "tsp" => tsp::run,
            "vrp" => vrp::run,
            "pdptw" => pdptw::run,
            _ => return Err(format!("不支持的路线类型：{track}")),
        };
        let text = std::str::from_utf8(raw).map_err(|_| "路线文件不是 UTF-8 文本。")?;
        let (solution, evidence, _) = run(solver, text, cancel, seconds)?;
        let mut proof = Self {
            schema_version: 1,
            track: track.into(),
            solution,
            evidence,
        };
        match proof.verify(raw) {
            Ok(checked) => Ok((proof, checked)),
            // A bound that does not hold must not cost the user a valid plan.
            Err(_) if !proof.evidence.is_null() => {
                proof.evidence = Value::Null;
                proof.verify(raw).map(|checked| (proof, checked))
            }
            Err(e) => Err(e),
        }
    }

    pub fn verify(&self, raw: &[u8]) -> Result<FileCheck, String> {
        if self.schema_version != 1 {
            return Err("不支持的路线证书版本。".into());
        }
        let checked = route_checker::check(&self.track, raw, &self.solution, &self.evidence)?;
        let objective = checked.objective.ok_or("证书没有路线。")?;
        // Distances are not negative, so neither is the length of any plan.
        let bound = checked.bound.map(|b| b.max(0));
        Ok(FileCheck {
            accepted: true,
            claim: match bound {
                Some(b) if b == objective => "exact_integer_optimal",
                Some(_) => "certified_global_gap",
                None => "exact_feasible",
            },
            objective,
            global_bound: bound,
            absolute_gap: bound.map(|b| objective - b),
            bound_kind: checked.bound_kind,
        })
    }
}

pub(super) fn tour(
    d: &[Vec<i64>],
    cancel: &AtomicBool,
    seconds: f64,
) -> Result<(&'static str, Evidence), String> {
    let text = format!(
        "TYPE : TSP\nDIMENSION : {}\nEDGE_WEIGHT_TYPE : EXPLICIT\nEDGE_WEIGHT_FORMAT : FULL_MATRIX\nEDGE_WEIGHT_SECTION\n{}EOF\n",
        d.len(),
        lines(d)
    );
    let (plan, evidence) = search(tsp::run, &text, d.len(), cancel, seconds)?;
    let proof = RouteProof {
        routes: vec![stops(&plan)?],
        evidence,
    };
    check_tour(d, &proof)?;
    Ok(("edge_assembly_with_cut_prices", Evidence::Routes(proof)))
}

pub(super) fn check_tour(d: &[Vec<i64>], proof: &RouteProof) -> Result<(i64, i64), String> {
    let [tour] = &proof.routes[..] else {
        return Err("需要恰好一条巡回路线".into());
    };
    let problem = route_checker::tsp::Problem::matrix(d)?;
    let checked = problem.check(&numbered(tour), &proof.evidence)?;
    bounds(checked)
}

pub(super) fn vehicles(
    p: &VehicleRouting,
    cancel: &AtomicBool,
    seconds: f64,
) -> Result<(&'static str, Evidence), String> {
    if !p.restricted() {
        return unrestricted(p, cancel, seconds);
    }
    // Without the restrictions there are more plans, so a plan that respects them anyway and its
    // bound also serve the restricted problem.
    let share = if p.windows.is_some() { 0.0 } else { 0.4 };
    if share > 0.0 {
        if let Ok(found) = unrestricted(p, cancel, share * seconds) {
            let routes = match &found.1 {
                Evidence::Routes(proof) => &proof.routes,
                Evidence::VehicleRouting(c) => &c.routes,
                _ => return Err("路线证据类型不匹配".into()),
            };
            if vehicle::respects(p, routes).is_ok() {
                return Ok(found);
            }
        }
    }
    let (plan, evidence) = search(vrp::run, &restricted(p), p.demands.len(), cancel, (1.0 - share) * seconds)?;
    let routes = plan
        .as_array()
        .ok_or("路线搜索没有返回方案")?
        .iter()
        .map(|route| stops(&route[1]))
        .collect::<Result<Vec<_>, _>>()?;
    let proof = RouteProof { routes, evidence };
    if check_vehicles(p, &proof).is_ok() {
        return Ok(("route_search_with_time_windows", Evidence::Routes(proof)));
    }
    vehicle::respects(p, &proof.routes)?;
    let certificate = vehicle::priced(p, proof.routes, cancel)?;
    Ok((
        "route_search_with_flow_prices",
        Evidence::VehicleRouting(certificate),
    ))
}

/// The model as an input file for the search with time windows.
fn restricted(p: &VehicleRouting) -> String {
    let n = p.demands.len();
    let mut text = format!(
        "TYPE : VRPTW\nDIMENSION : {n}\nVEHICLES : {}\nCAPACITY : {}\nEDGE_WEIGHT_TYPE : EXPLICIT\nEDGE_WEIGHT_FORMAT : FULL_MATRIX\nEDGE_WEIGHT_SECTION\n{}DEMAND_SECTION\n",
        fleet(p),
        p.capacity,
        lines(&p.distances)
    );
    for (i, q) in p.demands.iter().enumerate() {
        let _ = writeln!(text, "{} {q}", i + 1);
    }
    if let Some(windows) = &p.windows {
        text.push_str("TIME_WINDOW_SECTION\n");
        for (i, w) in windows.iter().enumerate() {
            let _ = writeln!(text, "{} {} {}", i + 1, w[0], w[1]);
        }
        text.push_str("SERVICE_TIME_SECTION\n");
        for i in 0..n {
            let time = p.service.as_ref().map_or(0, |s| s[i]);
            let _ = writeln!(text, "{} {time}", i + 1);
        }
    }
    text.push_str("DEPOT_SECTION\n1\n-1\nEOF\n");
    text
}

/// More vehicles than customers are never of use.
fn fleet(p: &VehicleRouting) -> usize {
    let customers = p.demands.len() - 1;
    p.vehicles.map_or(customers, |k| customers.min(k as usize))
}

fn unrestricted(
    p: &VehicleRouting,
    cancel: &AtomicBool,
    seconds: f64,
) -> Result<(&'static str, Evidence), String> {
    let mut text = format!(
        "TYPE : CVRP\nDIMENSION : {}\nCAPACITY : {}\nEDGE_WEIGHT_TYPE : EXPLICIT\nEDGE_WEIGHT_FORMAT : FULL_MATRIX\nEDGE_WEIGHT_SECTION\n{}DEMAND_SECTION\n",
        p.demands.len(),
        p.capacity,
        lines(&p.distances)
    );
    for (i, q) in p.demands.iter().enumerate() {
        let _ = writeln!(text, "{} {q}", i + 1);
    }
    text.push_str("DEPOT_SECTION\n1\n-1\nEOF\n");
    let (plan, evidence) = search(cvrp::run, &text, p.demands.len(), cancel, seconds)?;
    let routes = plan
        .as_array()
        .ok_or("路线搜索没有返回方案")?
        .iter()
        .map(stops)
        .collect::<Result<Vec<_>, _>>()?;
    let proof = RouteProof { routes, evidence };
    if check_capacity(p, &proof).is_ok() {
        return Ok(("route_search_with_route_prices", Evidence::Routes(proof)));
    }
    // Without a usable bound the routes still count, with prices that are always available.
    let certificate = vehicle::priced(p, proof.routes, cancel)?;
    Ok((
        "route_search_with_flow_prices",
        Evidence::VehicleRouting(certificate),
    ))
}

pub(super) fn check_vehicles(
    p: &VehicleRouting,
    proof: &RouteProof,
) -> Result<(i64, i64), String> {
    if proof.evidence["kind"] != "route-prices" {
        vehicle::respects(p, &proof.routes)?;
        return check_capacity(p, proof);
    }
    let problem = route_checker::vrp::Problem::matrix(
        p.capacity,
        &p.demands,
        &p.distances,
        fleet(p),
        p.windows.as_deref(),
        p.service.as_deref(),
    )?;
    let routes = proof.routes.iter().enumerate();
    let plan = Value::Array(routes.map(|(k, r)| json!([k + 1, numbered(r)])).collect());
    bounds(problem.check(&plan, &proof.evidence)?)
}

/// The bound of the problem without the restrictions beyond the capacity.
fn check_capacity(p: &VehicleRouting, proof: &RouteProof) -> Result<(i64, i64), String> {
    let problem = route_checker::cvrp::Problem::matrix(p.capacity, &p.demands, &p.distances)?;
    let plan = Value::Array(proof.routes.iter().map(|r| numbered(r)).collect());
    bounds(problem.check(&plan, &proof.evidence)?)
}

fn bounds(checked: route_checker::Checked) -> Result<(i64, i64), String> {
    let cost = checked.objective.ok_or("证据缺少路线")?;
    let lower = checked.bound.ok_or("证据缺少下界")?;
    // Distances are not negative, so neither is the cost of any plan.
    Ok((cost, lower.max(0)))
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::time::Instant;

    fn grid(n: i64) -> VehicleRouting {
        let at = |i: i64| ((i * 37) % 101, (i * 53) % 97);
        let distances = (0..=n)
            .map(|a| {
                (0..=n)
                    .map(|b| (at(a).0 - at(b).0).abs() + (at(a).1 - at(b).1).abs())
                    .collect()
            })
            .collect();
        let mut demands = vec![1; n as usize + 1];
        demands[0] = 0;
        VehicleRouting {
            name: "grid".into(),
            capacity: 7,
            demands,
            distances,
            ..Default::default()
        }
    }

    #[test]
    fn a_cancelled_search_ends_soon_without_a_result() {
        let cancel = AtomicBool::new(false);
        let start = Instant::now();
        std::thread::scope(|scope| {
            scope.spawn(|| {
                std::thread::sleep(Duration::from_millis(300));
                cancel.store(true, Ordering::Relaxed);
            });
            assert!(vehicles(&grid(120), &cancel, 60.0).is_err());
        });
        assert!(start.elapsed() < Duration::from_secs(10));
    }

    #[test]
    fn restrictions_that_are_not_supported_are_refused() {
        let file = |line: &str| {
            format!("TYPE : CVRP\nDIMENSION : 3\n{line}EDGE_WEIGHT_TYPE : EUC_2D\nCAPACITY : 5\nNODE_COORD_SECTION\n1 0 0\n2 3 4\n3 6 8\nDEMAND_SECTION\n1 0\n2 1\n3 1\nDEPOT_SECTION\n1\n-1\nEOF\n")
        };
        let run = |line| FileProof::solve("cvrp", file(line).as_bytes(), &AtomicBool::new(false), 0.5);
        let (proof, checked) = run("").unwrap();
        assert_eq!(checked.objective, 20);
        assert!(proof.verify(file("").as_bytes()).is_ok());
        assert!(run("DISTANCE : 5\n").is_err() && run("VEHICLES : 1\n").is_err());
        assert!(FileProof::solve("vrp", b"", &AtomicBool::new(false), 0.5).is_err());
    }
}
