//! Finite-budget exact branch-and-bound over bounded integer/binary variables.
//! Search produces a full proof tree or only a candidate incumbent. Limits never
//! imply optimality. The independent checker validates all exported claims.
mod dive;
mod packing;
mod residual;
mod seeds;
#[cfg(test)]
mod tests;

use serde::{Deserialize, Serialize};
use solver_checker::{
    has_discrete, verify_feasible, verify_infeasibility, verify_lp_relaxation, MipCertificate,
    MipNode, MAX_PROOF_NODES,
};
use solver_core::{dot, parse_vector, validate_model, CanonicalModel, Model, ModelError, Rational};
use std::sync::atomic::{AtomicBool, Ordering};

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(default, deny_unknown_fields)]
pub struct SolveOptions {
    pub node_limit: usize,
    pub iteration_limit: usize,
}
impl Default for SolveOptions {
    fn default() -> Self {
        Self {
            node_limit: 512,
            iteration_limit: 20_000,
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct SolveResult {
    pub status: String,
    pub message: String,
    pub algorithm: String,
    pub termination_reason: String,
    pub nodes_explored: usize,
    pub lp_iterations: usize,
    pub iterations: usize,
    pub open_nodes: usize,
    pub vertices_checked: usize,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub solution: Option<Vec<String>>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub objective: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub mip_certificate: Option<MipCertificate>,
    /// Optional root LP proposal for a separately verified partial bound.
    /// These prices carry no claim and never appear in the result JSON.
    #[serde(skip)]
    pub root_prices: Option<Vec<String>>,
}

pub fn solve(model: &Model) -> SolveResult {
    solve_with_options(model, &SolveOptions::default())
}
pub fn solve_with_limit(model: &Model, node_limit: usize) -> SolveResult {
    solve_with_options(
        model,
        &SolveOptions {
            node_limit,
            ..SolveOptions::default()
        },
    )
}

type Bounds = Vec<(String, String)>;
struct Search {
    algorithm: &'static str,
    nodes: Vec<Option<MipNode>>,
    pending: Vec<(usize, Bounds)>,
    incumbent: Option<Vec<String>>,
    incumbent_objective: Option<Rational>,
    root_prices: Option<Vec<String>>,
    root_point: Option<Vec<Rational>>,
    nodes_explored: usize,
    iterations: usize,
    unfinished: bool,
}

pub fn solve_with_options(model: &Model, options: &SolveOptions) -> SolveResult {
    solve_with_options_and_cancellation(model, options, None)
}

/// Search with an optional cross-thread cancellation flag, also passed to every LP.
/// Cancellation returns `cancelled` without a proof tree. Any retained incumbent
/// has already passed the independent feasibility checker. Keep the flag set until
/// the call returns; the original entry points run with no cancellation flag.
pub fn solve_with_options_and_cancellation(
    model: &Model,
    options: &SolveOptions,
    cancellation: Option<&AtomicBool>,
) -> SolveResult {
    let mut search = Search {
        algorithm: "exact_branch_and_bound",
        nodes: vec![None],
        pending: vec![(
            0,
            model
                .variables
                .iter()
                .map(|v| (v.lower.clone(), v.upper.clone()))
                .collect(),
        )],
        incumbent: None,
        incumbent_objective: None,
        root_prices: None,
        root_point: None,
        nodes_explored: 0,
        iterations: 0,
        unfinished: false,
    };
    let result = run(model, options, cancellation, &mut search);
    let result = if cancellation_requested(cancellation) {
        Ok("cancelled")
    } else {
        result
    };
    let (status, message) = match result {
        Ok("cancelled") => (
            "cancelled".to_string(),
            "求解已取消；仅保留已核验的整数可行候选，没有完整最优性或不可行性证明。".to_string(),
        ),
        Ok(status) if status == "complete" && search.incumbent.is_some() => (
            "optimal_candidate".to_string(),
            "完整分支定界树已生成；须由独立 checker 验证后接受整数最优声明。".to_string(),
        ),
        Ok(status) if status == "complete" => (
            "infeasible_candidate".to_string(),
            "所有整数子域均有矛盾证书；须由独立 checker 验证完整树后接受不可行声明。".to_string(),
        ),
        Ok(status) => (
            status.to_string(),
            "达到有限搜索预算；保留已找到的整数可行候选，没有完整最优性证明。".to_string(),
        ),
        Err(error) => (
            match error.kind {
                solver_core::ErrorKind::ArithmeticLimit => "arithmetic_limit",
                solver_core::ErrorKind::Unsupported => "unsupported",
            }
            .to_string(),
            error.to_string(),
        ),
    };
    if status == "arithmetic_limit"
        && search.nodes_explored > 1
        && search.incumbent.is_some()
        && search.root_point.is_some()
        && !cancellation_requested(cancellation)
    {
        dive::neighborhood(model, &mut search, options, cancellation);
    }
    if status == "arithmetic_limit"
        && search.incumbent.is_none()
        && !cancellation_requested(cancellation)
    {
        if let Ok(Some(candidate)) = recover_integer_point(model, cancellation) {
            if let Ok(canonical) = validate_model(model) {
                // Any secondary overflow leaves the original limit in place.
                let _ = update_incumbent(model, &canonical.objective, candidate, &mut search);
            }
        }
    }
    if status == "node_limit" && search.incumbent.is_none() && !cancellation_requested(cancellation)
    {
        dive::recover(model, &mut search, options.iteration_limit, cancellation);
    }
    if matches!(status.as_str(), "node_limit" | "iteration_limit")
        && search.algorithm == "exact_branch_and_bound"
        && !cancellation_requested(cancellation)
    {
        if let Some(point) = &search.incumbent {
            if let Ok(lp) = validate_model(model) {
                if let Some(candidate) = seeds::polish(model, &lp, point, cancellation) {
                    let _ = update_incumbent(model, &lp.objective, candidate, &mut search);
                }
            }
        }
    }
    let complete = matches!(
        status.as_str(),
        "optimal_candidate" | "infeasible_candidate"
    );
    let proof = if complete {
        search
            .nodes
            .into_iter()
            .collect::<Option<Vec<_>>>()
            .map(|nodes| MipCertificate {
                version: 1,
                incumbent: search.incumbent.clone(),
                nodes,
            })
    } else {
        None
    };
    let objective = search.incumbent.as_ref().and_then(|x| {
        let canonical = validate_model(model).ok()?;
        dot(&canonical.original_objective, &parse_vector(x).ok()?)
            .ok()
            .map(|v| v.to_string())
    });
    let root_prices = if matches!(
        status.as_str(),
        "node_limit" | "iteration_limit" | "arithmetic_limit"
    ) && search.incumbent.is_some()
    {
        search.root_prices
    } else {
        None
    };
    let mut result = SolveResult {
        termination_reason: if complete {
            "complete".into()
        } else {
            status.clone()
        },
        status,
        message,
        algorithm: search.algorithm.into(),
        nodes_explored: search.nodes_explored,
        lp_iterations: search.iterations,
        iterations: search.iterations,
        open_nodes: search.pending.len() + usize::from(search.unfinished),
        vertices_checked: 0,
        solution: search.incumbent,
        objective,
        mip_certificate: proof,
        root_prices,
    };
    // Do not publish a completed claim if cancellation arrived during assembly.
    if cancellation_requested(cancellation) {
        result.status = "cancelled".into();
        result.termination_reason = "cancelled".into();
        result.message =
            "求解已取消；仅保留已核验的整数可行候选，没有完整最优性或不可行性证明。".into();
        result.mip_certificate = None;
        result.root_prices = None;
    }
    result
}

fn cancellation_requested(cancellation: Option<&AtomicBool>) -> bool {
    cancellation.is_some_and(|flag| flag.load(Ordering::Relaxed))
}

/// Seed a unit-cost packing or covering problem. Complementing a cover turns
/// dropping redundant columns into packing, with the same cardinality score.
fn cardinality_seed(
    model: &Model,
    lp: &CanonicalModel,
    cancellation: Option<&AtomicBool>,
) -> Option<Vec<String>> {
    let n = model.variables.len();
    let sign = lp.objective[0];
    if n > u64::BITS as usize
        || model.variables.iter().any(|v| v.kind != "binary")
        || !matches!(sign, Rational::ONE | Rational::NEG_ONE)
        || lp.objective.iter().any(|&c| c != sign)
    {
        return None;
    }
    let cover = sign.is_negative();
    let mut rows = Vec::new();
    // The final two rows per variable are its bounds. The independent
    // feasibility check below still enforces these, including fixed bits.
    for (row, rhs) in lp.a.iter().zip(&lp.b).take(lp.b.len() - 2 * n) {
        let mut mask = 0u64;
        for (i, &a) in row.iter().enumerate() {
            if a == sign {
                mask |= 1 << i;
            } else if !a.is_zero() {
                return None;
            }
        }
        let offset = if cover { mask.count_ones() } else { 0 };
        rows.push((mask, rhs.floor().ok()?.checked_add(i128::from(offset))?));
    }
    // Rotate the insertion order to avoid always favoring the first column.
    let mut best = 0u64;
    for start in 0..n {
        if cancellation_requested(cancellation) {
            return None;
        }
        let mut packed = 0u64;
        for i in start..start + n {
            let next = packed | (1 << (i % n));
            if rows
                .iter()
                .all(|&(mask, cap)| i128::from((mask & next).count_ones()) <= cap)
            {
                packed = next;
            }
        }
        if packed.count_ones() > best.count_ones() {
            best = packed;
        }
    }
    // Only exchange free variables. A fixed bit must not enter a trial.
    let bounds = &lp.b[lp.b.len() - 2 * n..];
    if bounds
        .chunks_exact(2)
        .all(|b| b == [Rational::ONE, Rational::ZERO])
    {
        best = seeds::low_conflict(&rows, n, best, cancellation);
        best = seeds::exchanges(&rows, n, best, cancellation);
    }
    Some(
        (0..n)
            .map(|i| u8::from((best & (1 << i) != 0) ^ cover).to_string())
            .collect(),
    )
}

/// Single-row binary packing. The incumbent and the proof are independent:
/// no DP table entry can close a node. The regular branch-and-bound loop
/// verifies every LP / Farkas leaf and exports its original proof format.
struct Knapsack {
    capacity: usize,
    weights: Vec<u32>,
    profits: Vec<u32>,
    order: Vec<usize>,
}

impl Knapsack {
    fn recognize(model: &Model, lp: &CanonicalModel, options: &SolveOptions) -> Option<Self> {
        let n = model.variables.len();
        // Keep the simplex path for callers requesting tighter pivot budgets.
        if options.iteration_limit < SolveOptions::default().iteration_limit
            || model.sense != "max"
            || !(1..=64).contains(&n)
            || model.constraints.len() != 1
            || model.constraints[0].relation != "le"
            || !lp.b[0].is_integer()
            || model.variables.iter().enumerate().any(|(i, v)| {
                v.kind != "binary"
                    || lp.b[1 + 2 * i] != Rational::ONE
                    || lp.b[2 + 2 * i] != Rational::ZERO
            })
        {
            return None;
        }
        let capacity = usize::from(u16::try_from(lp.b[0].numerator()).ok()?);
        let positive = |v: &Rational| {
            if v.is_integer() && v.numerator() > 0 {
                u32::try_from(v.numerator()).ok()
            } else {
                None
            }
        };
        let weights: Vec<_> = lp.a[0].iter().map(positive).collect::<Option<_>>()?;
        let profits: Vec<_> = lp.objective.iter().map(positive).collect::<Option<_>>()?;
        let mut order: Vec<_> = (0..n).collect();
        // Exact descending density, retaining input order on ties.
        order.sort_by(|&a, &b| {
            (u64::from(profits[b]) * u64::from(weights[a]))
                .cmp(&(u64::from(profits[a]) * u64::from(weights[b])))
        });
        Some(Self {
            capacity,
            weights,
            profits,
            order,
        })
    }

    fn seed(&self, cancellation: Option<&AtomicBool>) -> Option<Vec<String>> {
        // At most 65,536 (profit, mask) pairs and 64 passes. Descending
        // capacity prevents reuse. Total profit is at most 64 * (2^32 - 1).
        let mut best = vec![(0u64, 0u64); self.capacity + 1];
        for (i, &weight) in self.weights.iter().enumerate() {
            if cancellation_requested(cancellation) {
                return None;
            }
            for cap in (weight as usize..=self.capacity).rev() {
                if cap % 4096 == 0 && cancellation_requested(cancellation) {
                    return None;
                }
                let (profit, mask) = best[cap - weight as usize];
                let value = profit + u64::from(self.profits[i]);
                if value > best[cap].0 {
                    best[cap] = (value, mask | (1u64 << i));
                }
            }
        }
        let mask = best[self.capacity].1;
        Some(
            (0..self.weights.len())
                .map(|i| ((mask >> i) & 1).to_string())
                .collect(),
        )
    }

    fn relaxation(&self, bounds: &Bounds) -> Result<solver_core::SolveResult, ModelError> {
        // Only binary splits at zero can occur below the recognized root.
        let mut remaining = self.capacity as i128;
        let mut primal = vec![Rational::ZERO; bounds.len()];
        for (i, (lower, _)) in bounds.iter().enumerate() {
            if lower.parse::<Rational>()? == Rational::ONE {
                primal[i] = Rational::ONE;
                remaining -= i128::from(self.weights[i]);
            }
        }
        let mut result = solver_core::SolveResult {
            status: "optimal_candidate".into(),
            message: String::new(),
            solution: None,
            objective: None,
            certificate: None,
            infeasibility_certificate: None,
            algorithm: "fractional_knapsack".into(),
            iterations: 0,
            vertices_checked: 0,
        };
        let mut dual = vec!["0".to_string(); 1 + 2 * bounds.len()];
        if remaining < 0 {
            // Capacity row + sum w_i * (-x_i <= -lower_i) gives 0 <= remaining < 0.
            dual[0] = "1".into();
            for (i, w) in self.weights.iter().enumerate() {
                dual[2 + 2 * i] = w.to_string();
            }
            result.status = "infeasible_candidate".into();
            result.infeasibility_certificate =
                Some(solver_core::InfeasibilityCertificate { version: 1, dual });
            return Ok(result);
        }

        // Fill free items by density. The first item that does not fit sets
        // the capacity price, including when the capacity is exactly exhausted.
        let mut price = Rational::ZERO;
        for &i in &self.order {
            if primal[i] == Rational::ONE || bounds[i].1.parse::<Rational>()?.is_zero() {
                continue;
            }
            let weight = i128::from(self.weights[i]);
            if remaining < weight {
                primal[i] = Rational::new(remaining, weight)?;
                price = Rational::new(i128::from(self.profits[i]), weight)?;
                break;
            }
            primal[i] = Rational::ONE;
            remaining -= weight;
        }
        // Upper and lower rows get the positive and negative parts of p_i - price*w_i.
        // A fixed bit has both bounds tight. The same formula works without modification.
        dual[0] = price.to_string();
        for (i, &w) in self.weights.iter().enumerate() {
            let offset = i128::from(self.profits[i]) * price.denominator()
                - price.numerator() * i128::from(w);
            let row = 1 + 2 * i + usize::from(offset < 0);
            dual[row] = Rational::new(offset.abs(), price.denominator())?.to_string();
        }
        result.certificate = Some(solver_core::Certificate {
            version: 1,
            primal: primal.iter().map(ToString::to_string).collect(),
            dual,
        });
        Ok(result)
    }
}

fn run(
    model: &Model,
    options: &SolveOptions,
    cancellation: Option<&AtomicBool>,
    search: &mut Search,
) -> Result<&'static str, ModelError> {
    if cancellation_requested(cancellation) {
        return Ok("cancelled");
    }
    if !has_discrete(model) {
        return Err(ModelError::unsupported(
            "分支定界要求至少一个整数或二元变量；连续模型使用 LP 后端。",
        ));
    }
    let canonical = validate_model(model)?;
    if options.node_limit == 0
        || options.node_limit > MAX_PROOF_NODES
        || options.iteration_limit == 0
        || options.iteration_limit > 100_000
    {
        return Err(ModelError::unsupported(format!(
            "MIP 预算需为 1–{MAX_PROOF_NODES} 个节点，1–100000 次总 LP 枢轴。"
        )));
    }
    let packing = Knapsack::recognize(model, &canonical, options);
    if let Some(problem) = &packing {
        search.algorithm = "exact_knapsack_branch_and_bound";
        let Some(candidate) = problem.seed(cancellation) else {
            return Ok("cancelled");
        };
        update_incumbent(model, &canonical.objective, candidate, search)?;
    } else {
        if let Some(candidate) = cardinality_seed(model, &canonical, cancellation) {
            update_incumbent(model, &canonical.objective, candidate, search)?;
        }
        seed_packing(model, &canonical, search, cancellation)?;
        if let Some(candidate) = seeds::parity(model, &canonical, cancellation) {
            // A failed proposal, including overflow, cannot abort the proof search.
            let _ = update_incumbent(model, &canonical.objective, candidate, search);
        }
    }
    // Node bounds are the only mutable part of the relaxation.
    let mut node_model = model.clone();
    let mut lp = model.prepare_relaxations()?;
    while !search.pending.is_empty() {
        if cancellation_requested(cancellation) {
            return Ok("cancelled");
        }
        if search.nodes_explored >= options.node_limit {
            return Ok("node_limit");
        }
        if search.iterations >= options.iteration_limit {
            return Ok("iteration_limit");
        }
        let (index, bounds) = search.pending.pop().unwrap();
        search.unfinished = true;
        for (v, (lower, upper)) in node_model.variables.iter_mut().zip(&bounds) {
            v.lower.clone_from(lower);
            v.upper.clone_from(upper);
        }
        search.nodes_explored += 1;
        let budget = (options.iteration_limit - search.iterations).min(10_000);
        let mut relaxation = match packing.as_ref().map(|k| k.relaxation(&bounds)) {
            Some(Ok(result)) => result,
            _ => lp.solve_node(&bounds, budget, cancellation)?,
        };
        // At the root, let the continuous solver try a different basis.
        // Keep the original stop reason on failure and charge both attempts
        // to the same node. Verify the recovered LP on the integer model.
        if index == 0 && relaxation.status == "arithmetic_limit" && relaxation.iterations < budget {
            let mut continuous = node_model.clone();
            for variable in &mut continuous.variables {
                variable.kind = "continuous".into();
            }
            let retry = solver_core::solve_lp_with_limit_and_cancellation(
                &continuous,
                budget - relaxation.iterations,
                cancellation,
            );
            relaxation.iterations += retry.iterations;
            if retry.status == "optimal_candidate"
                && retry
                    .certificate
                    .as_ref()
                    .is_some_and(|proof| verify_lp_relaxation(&node_model, proof).accepted)
            {
                relaxation.status = retry.status;
                relaxation.certificate = retry.certificate;
            }
        }
        search.iterations = search
            .iterations
            .checked_add(relaxation.iterations)
            .ok_or_else(|| ModelError::arithmetic("LP 迭代统计溢出。"))?;
        if cancellation_requested(cancellation) {
            return Ok("cancelled");
        }
        match relaxation.status.as_str() {
            "infeasible_candidate" => {
                let certificate = relaxation.infeasibility_certificate.ok_or_else(|| {
                    ModelError::unsupported("LP 后端未提供不可行证书；停止而不错误剪枝。")
                })?;
                if !verify_infeasibility(&node_model, &certificate).accepted {
                    return Err(ModelError::unsupported(
                        "LP 不可行证书未通过独立核验；停止搜索。",
                    ));
                }
                search.nodes[index] = Some(MipNode::Infeasible { certificate });
            }
            "optimal_candidate" => {
                let certificate = relaxation
                    .certificate
                    .ok_or_else(|| ModelError::unsupported("LP 后端未提供原始/对偶证书。"))?;
                if certificate.primal.len() != model.variables.len() {
                    return Err(ModelError::unsupported("松弛解维度错误。"));
                }
                let primal = parse_vector(&certificate.primal)?;
                let upper_bound = dot(&canonical.objective, &primal)?;
                if index == 0 {
                    search.root_prices = Some(certificate.dual.clone());
                    search.root_point = Some(primal.clone());
                }
                if index == 0 && packing.is_none() && primal.iter().any(|x| !x.is_integer()) {
                    if let Some(candidate) =
                        packing::propose(model, &canonical, &certificate.dual, cancellation)
                    {
                        let _ = update_incumbent(model, &canonical.objective, candidate, search);
                    }
                }
                let can_prune = match search.incumbent_objective {
                    Some(best) => !upper_bound.checked_cmp(best)?.is_gt(),
                    None => false,
                };
                let fractional = model
                    .variables
                    .iter()
                    .zip(&primal)
                    .position(|(v, x)| v.kind != "continuous" && !x.is_integer());
                // A split asserts only an integer partition. A fractional
                // coordinate can propose it without proving an LP bound.
                // Every bound leaf (including integral nodes) still needs
                // a verified LP optimum before we may discard that region.
                if (can_prune || fractional.is_none())
                    && !verify_lp_relaxation(&node_model, &certificate).accepted
                {
                    return Err(ModelError::unsupported(
                        "连续松弛证书未通过独立核验；停止搜索。",
                    ));
                }
                if can_prune {
                    search.nodes[index] = Some(MipNode::Bound {
                        dual: certificate.dual,
                    });
                } else {
                    if let Some(variable) = fractional {
                        for round_up in [false, true] {
                            if cancellation_requested(cancellation) {
                                return Ok("cancelled");
                            }
                            let mut rounded = primal.clone();
                            for (x, var) in rounded.iter_mut().zip(&model.variables) {
                                if var.kind != "continuous" && !x.is_integer() {
                                    *x = Rational::new(
                                        if round_up { x.ceil()? } else { x.floor()? },
                                        1,
                                    )?;
                                }
                            }
                            consider_rounded(model, &canonical, &rounded, search)?;
                        }
                        let floor = Rational::new(primal[variable].floor()?, 1)?;
                        let ceil = floor.checked_add(Rational::ONE)?;
                        let lower: Rational = bounds[variable].0.parse()?;
                        let upper: Rational = bounds[variable].1.parse()?;
                        if primal[variable].checked_cmp(lower)?.is_lt()
                            || primal[variable].checked_cmp(upper)?.is_gt()
                        {
                            return Err(ModelError::unsupported("分支点超出当前变量界。"));
                        }
                        let mut left_bounds = bounds.clone();
                        let mut right_bounds = bounds;
                        if floor.checked_cmp(upper)?.is_lt() {
                            left_bounds[variable].1 = floor.to_string();
                        }
                        if ceil.checked_cmp(lower)?.is_gt() {
                            right_bounds[variable].0 = ceil.to_string();
                        }
                        let left = search.nodes.len();
                        let right = left + 1;
                        search.nodes.extend([None, None]);
                        search.nodes[index] = Some(MipNode::Split {
                            variable,
                            floor: floor.to_string(),
                            left,
                            right,
                        });
                        // Depth first, upper branch first; proof meaning is independent of search order.
                        search.pending.push((left, left_bounds));
                        search.pending.push((right, right_bounds));
                    } else {
                        update_incumbent(model, &canonical.objective, certificate.primal, search)?;
                        search.nodes[index] = Some(MipNode::Bound {
                            dual: certificate.dual,
                        });
                    }
                }
            }
            "cancelled" => return Ok("cancelled"),
            "iteration_limit" => return Ok("iteration_limit"),
            "arithmetic_limit" => return Err(ModelError::arithmetic(relaxation.message)),
            _ => {
                return Err(ModelError::unsupported(format!(
                    "LP 子问题未解决：{}",
                    relaxation.message
                )))
            }
        }
        search.unfinished = false;
        #[cfg(test)]
        cancellation_tests::after_node(search.nodes_explored);
    }
    if cancellation_requested(cancellation) {
        Ok("cancelled")
    } else {
        Ok("complete")
    }
}

// Reject unpromising rounded points before serializing them and running a
// full independent verification. This filter never certifies or prunes a node.
fn consider_rounded(
    model: &Model,
    canonical: &CanonicalModel,
    point: &[Rational],
    search: &mut Search,
) -> Result<(), ModelError> {
    if let Some(best) = search.incumbent_objective {
        if dot(&canonical.objective, point)
            .and_then(|v| v.checked_cmp(best))
            .is_ok_and(|order| !order.is_gt())
        {
            return Ok(());
        }
    }
    for (row, rhs) in canonical.a.iter().zip(&canonical.b) {
        if dot(row, point)
            .and_then(|v| v.checked_cmp(*rhs))
            .is_ok_and(|order| order.is_gt())
        {
            return Ok(());
        }
    }
    update_incumbent(
        model,
        &canonical.objective,
        point.iter().map(ToString::to_string).collect(),
        search,
    )
}

/// Match total slack 0, 1 or 2 in A x + s = b, then try paired flips.
/// All active x are bits, all slacks have the same positive cost. Restrict the
/// heuristic to small tables. Failure to find a point says nothing about the
/// model and does not change the tree, bounds or proof rules.
fn seed_packing(
    model: &Model,
    canonical: &CanonicalModel,
    search: &mut Search,
    cancellation: Option<&AtomicBool>,
) -> Result<(), ModelError> {
    use residual::{Key, ROWS};
    const HALF: usize = 16;

    // Enumerate each half in Gray order so just one column changes at a time.
    // Integer inputs fit i32, and even adding all 32 columns, rhs and slack
    // remains strictly inside i64. No rounded or saturating arithmetic.
    fn subsets(columns: &[Key]) -> impl Iterator<Item = (usize, Key)> + '_ {
        let mut sum = [0; ROWS];
        (0..1usize << columns.len()).map(move |i| {
            let mask = i ^ (i >> 1);
            if i != 0 {
                let bit = i.trailing_zeros() as usize;
                let sign = if mask & (1 << bit) == 0 { -1 } else { 1 };
                for (s, a) in sum.iter_mut().zip(columns[bit]) {
                    *s += sign * a;
                }
            }
            (mask, sum)
        })
    }

    let m = model.constraints.len();
    if m == 0
        || m > ROWS
        || !model.variables.iter().any(|v| v.kind == "continuous")
        || model.constraints.iter().any(|c| c.relation != "eq")
        || cancellation_requested(cancellation)
    {
        return Ok(());
    }
    // The validated canonical layout has (+row, -row) per equality followed
    // by (+upper, -lower) per variable. Normalize the slack coefficient to +1.
    let mut bits = Vec::new();
    let mut slack = [None; ROWS];
    let mut source = [0; ROWS];
    for (j, var) in model.variables.iter().enumerate() {
        let bound = 2 * (m + j);
        let upper = canonical.b[bound];
        if !canonical.b[bound + 1].is_zero() || upper.is_negative() {
            return Ok(());
        }
        if upper.is_zero() {
            continue;
        }
        if var.kind != "continuous" {
            if upper != Rational::ONE || !canonical.objective[j].is_zero() {
                return Ok(());
            }
            bits.push(j);
            continue;
        }
        if canonical.objective[j] != Rational::NEG_ONE {
            return Ok(());
        }
        let mut found = false;
        for r in 0..m {
            let a = canonical.a[2 * r][j];
            if a.is_zero() {
                continue;
            }
            if found || slack[r].is_some() || !matches!(a, Rational::ONE | Rational::NEG_ONE) {
                return Ok(());
            }
            slack[r] = Some(j);
            source[r] = 2 * r + usize::from(a.is_negative());
            found = true;
        }
        if !found {
            return Ok(());
        }
    }
    if bits.is_empty() || bits.len() > u64::BITS as usize || slack[..m].contains(&None) {
        return Ok(());
    }
    let integer = |q: Rational| {
        i32::try_from(q.numerator())
            .ok()
            .filter(|_| q.is_integer())
            .map(i64::from)
    };
    let mut rhs = [0; ROWS];
    let mut columns = vec![[0; ROWS]; bits.len()];
    for (r, &row) in source[..m].iter().enumerate() {
        let Some(b) = integer(canonical.b[row]) else {
            return Ok(());
        };
        rhs[r] = b;
        for (&j, col) in bits.iter().zip(&mut columns) {
            let Some(a) = integer(canonical.a[row][j]) else {
                return Ok(());
            };
            col[r] = a;
        }
    }

    let mut upper = [0; ROWS];
    for (r, index) in slack[..m].iter().enumerate() {
        let j = index.expect("each active equality has a slack");
        upper[r] = i64::try_from(canonical.b[2 * (m + j)].floor()?).unwrap_or(i64::MAX);
    }
    let mut submit = |mask: u64, values: Key| {
        let mut point = vec!["0".to_owned(); model.variables.len()];
        for (i, &j) in bits.iter().enumerate() {
            if mask & (1 << i) != 0 {
                point[j] = "1".into();
            }
        }
        for (index, value) in slack.iter().flatten().zip(values) {
            point[*index] = value.to_string();
        }
        update_incumbent(model, &canonical.objective, point, search)
    };
    // RSI v7. Enumerate multisets of up to two slack units, including
    // two units on the same row. At most 65,536 entries and 45*65,536
    // lookups. Only query the table, so random hash seeds do not affect ties.
    if bits.len() <= 2 * HALF {
        let cut = bits.len() / 2;
        let (left, right) = columns.split_at(cut);
        let mut table = std::collections::HashMap::with_capacity(1 << cut);
        for (mask, sum) in subsets(left) {
            if cancellation_requested(cancellation) {
                return Ok(());
            }
            table.entry(sum).or_insert(mask);
        }
        let targets = std::iter::once([0; ROWS])
            .chain((0..m).map(|i| {
                let mut a = [0; ROWS];
                a[i] = 1;
                a
            }))
            .chain((0..m).flat_map(|i| {
                (i..m).map(move |j| {
                    let mut a = [0; ROWS];
                    a[i] += 1;
                    a[j] += 1;
                    a
                })
            }));
        for extra in targets {
            if extra.iter().zip(upper).any(|(&s, u)| s > u) {
                continue;
            }
            let target: Key = std::array::from_fn(|r| rhs[r] - extra[r]);
            for (hi, sum) in subsets(right) {
                if cancellation_requested(cancellation) {
                    return Ok(());
                }
                let need: Key = std::array::from_fn(|r| target[r] - sum[r]);
                if let Some(&lo) = table.get(&need) {
                    return submit(lo as u64 | ((hi as u64) << cut), extra);
                }
            }
        }
    }
    if let Some((mask, values)) = residual::repair(&columns, rhs, upper, cancellation) {
        return submit(mask, values);
    }
    Ok(())
}

/// A bounded primal heuristic for pure integer models. Only attempted if the
/// LP search has already stopped on arithmetic and has no incumbent. Nothing
/// computed here can close a node or change the search termination reason.
fn recover_integer_point(
    model: &Model,
    cancellation: Option<&AtomicBool>,
) -> Result<Option<Vec<String>>, ModelError> {
    const MOVES: i128 = 128;
    if model.variables.iter().any(|v| v.kind != "integer")
        || model.constraints.iter().any(|r| r.relation != "le")
    {
        return Ok(None);
    }
    let canonical = validate_model(model)?;
    let m = model.constraints.len();
    let rows = &canonical.a[..m];
    let gain = &canonical.objective; // Internal maximization.
    let mut x = Vec::new();
    let mut upper = Vec::new();
    for var in &model.variables {
        let lo: Rational = var.lower.parse()?;
        let hi: Rational = var.upper.parse()?;
        if !lo.is_integer() || !hi.is_integer() || lo.numerator() > hi.numerator() {
            return Ok(None);
        }
        x.push(lo);
        upper.push(hi);
    }
    let mut slack = rows
        .iter()
        .zip(&canonical.b)
        .map(|(row, &b)| b.checked_sub(dot(row, &x)?))
        .collect::<Result<Vec<_>, ModelError>>()?;
    let mut increments = vec![0; x.len()];
    for _ in 0..MOVES {
        if cancellation_requested(cancellation) {
            return Ok(None);
        }
        let repair = slack.iter().any(|s| s.is_negative());
        let mut best = None;
        let mut score = Rational::ZERO;
        for (j, &value) in gain.iter().enumerate() {
            if x[j] == upper[j] {
                continue;
            }
            let candidate = if repair {
                // Strict decrease in sum of row violations per unit cost.
                let mut reduction = Rational::ZERO;
                for (row, &s) in rows.iter().zip(&slack) {
                    let next = s.checked_sub(row[j])?;
                    if s.is_negative() {
                        reduction = reduction.checked_sub(s)?;
                    }
                    if next.is_negative() {
                        reduction = reduction.checked_add(next)?;
                    }
                }
                if value.is_negative() {
                    reduction.checked_div(value.checked_neg()?)?
                } else {
                    reduction
                }
            } else {
                if value.numerator() <= 0 {
                    continue;
                }
                // Rank by the objective improvement attainable along this
                // single coordinate, then spend just one unit and recompute.
                let mut units = MOVES.min(upper[j].checked_sub(x[j])?.numerator());
                for (row, &s) in rows.iter().zip(&slack) {
                    if row[j].numerator() > 0 {
                        units = units.min(s.checked_div(row[j])?.floor()?);
                    }
                }
                value.checked_mul(Rational::new(units, 1)?)?
            };
            if candidate.checked_cmp(score)?.is_gt() {
                best = Some(j);
                score = candidate;
            }
        }
        let Some(j) = best else { break };
        x[j] = x[j].checked_add(Rational::ONE)?;
        increments[j] += 1;
        for (row, s) in rows.iter().zip(&mut slack) {
            *s = s.checked_sub(row[j])?;
        }
    }
    if slack.iter().any(|s| s.is_negative()) {
        return Ok(None);
    }
    // Undo dispensable, costly repair steps first. At most MOVES decrements.
    while !cancellation_requested(cancellation) {
        let mut best = None;
        let mut cost = Rational::ZERO;
        for (j, &value) in gain.iter().enumerate() {
            if increments[j] > 0 && value.checked_cmp(cost)?.is_lt() {
                best = Some(j);
                cost = value;
            }
        }
        let Some(j) = best else { break };
        for _ in 0..increments[j] {
            let next = rows
                .iter()
                .zip(&slack)
                .map(|(row, &s)| s.checked_add(row[j]))
                .collect::<Result<Vec<_>, ModelError>>()?;
            if next.iter().any(|s| s.is_negative()) {
                break;
            }
            x[j] = x[j].checked_sub(Rational::ONE)?;
            slack = next;
        }
        increments[j] = 0;
    }
    Ok(Some(x.iter().map(ToString::to_string).collect()))
}

#[test]
fn recovery_respects_bounds_and_cancellation() {
    let mut model: Model = serde_json::from_value(serde_json::json!({
        "name": "unit moves", "sense": "min",
        "variables": [{"name": "x", "lower": "-1", "upper": "3", "kind": "integer"}],
        "objective": ["2"],
        "constraints": [{"name": "minimum", "coefficients": ["-1"], "relation": "le", "rhs": "-1"}]
    }))
    .unwrap();
    assert_eq!(recover_integer_point(&model, None).unwrap().unwrap(), ["1"]);
    assert!(recover_integer_point(&model, Some(&AtomicBool::new(true)))
        .unwrap()
        .is_none());
    model.objective[0] = "-2".into();
    assert_eq!(recover_integer_point(&model, None).unwrap().unwrap(), ["3"]);
    model.constraints[0].rhs = "-4".into();
    assert!(recover_integer_point(&model, None).unwrap().is_none());
    model.variables[0].upper = "300".into();
    model.constraints[0].rhs = "-129".into();
    assert!(recover_integer_point(&model, None).unwrap().is_none());
}

fn update_incumbent(
    model: &Model,
    objective: &[Rational],
    candidate: Vec<String>,
    search: &mut Search,
) -> Result<(), ModelError> {
    if !verify_feasible(model, &candidate).accepted {
        return Ok(());
    }
    let value = dot(objective, &parse_vector(&candidate)?)?;
    let improves = match search.incumbent_objective {
        None => true,
        Some(best) => value.checked_cmp(best)?.is_gt(),
    };
    if improves {
        search.incumbent = Some(candidate);
        search.incumbent_objective = Some(value);
    }
    Ok(())
}

#[cfg(test)]
mod knapsack_tests {
    use super::*;
    use serde_json::json;

    pub(super) fn example() -> Model {
        serde_json::from_value(json!({
            "name": "fractional bound", "sense": "max",
            "variables": [
                {"name": "x", "kind": "binary", "lower": "0.0", "upper": "1"},
                {"name": "y", "kind": "binary", "lower": "0", "upper": "2/2"}
            ],
            "objective": ["3", "2"],
            "constraints": [{"name": "cap", "relation": "le", "coefficients": ["3", "7"], "rhs": "4"}]
        }))
        .unwrap()
    }

    #[test]
    fn fractional_bound_requires_a_split_even_if_its_floor_matches_the_best() {
        let model = example();
        // LP optimum 23/7, integer optimum 3. DP alone gives no proof.
        let short = solve_with_limit(&model, 1);
        assert_eq!(short.algorithm, "exact_knapsack_branch_and_bound");
        assert_eq!(short.status, "node_limit");
        assert_eq!(short.objective.as_deref(), Some("3"));
        assert!(short.mip_certificate.is_none());
        let result = solve(&model);
        assert_eq!(result.lp_iterations, 0);
        let proof = result.mip_certificate.unwrap();
        assert!(matches!(proof.nodes[0], MipNode::Split { variable: 1, .. }));
        assert!(proof
            .nodes
            .iter()
            .any(|n| matches!(n, MipNode::Infeasible { .. })));
        assert!(solver_checker::verify_mip(&model, &proof).accepted);
    }

    #[test]
    fn fractional_capacity_routes_back_to_the_general_solver() {
        let mut model = example();
        model.constraints[0].rhs = "7/2".into();
        let result = solve(&model);
        assert_eq!(result.algorithm, "exact_branch_and_bound");
        assert_eq!(result.objective.as_deref(), Some("3"));
        assert!(solver_checker::verify_mip(&model, &result.mip_certificate.unwrap()).accepted);
    }
}

#[cfg(test)]
mod cancellation_tests {
    use super::*;
    use std::cell::RefCell;
    use std::sync::Arc;

    std::thread_local! {
        static CANCEL_AFTER: RefCell<Option<(usize, Arc<AtomicBool>)>> = RefCell::new(None);
    }

    pub(super) fn after_node(nodes: usize) {
        CANCEL_AFTER.with(|hook| {
            if let Some((after, flag)) = hook.borrow().as_ref() {
                if nodes >= *after {
                    flag.store(true, Ordering::Relaxed);
                }
            }
        });
    }

    struct HookGuard;
    impl Drop for HookGuard {
        fn drop(&mut self) {
            CANCEL_AFTER.with(|hook| *hook.borrow_mut() = None);
        }
    }

    #[test]
    fn cancellation_after_analytic_split_drops_the_proof() {
        let model = knapsack_tests::example();
        let flag = Arc::new(AtomicBool::new(false));
        CANCEL_AFTER.with(|hook| *hook.borrow_mut() = Some((1, flag.clone())));
        let _guard = HookGuard;
        let result = solve_with_options_and_cancellation(
            &model,
            &SolveOptions::default(),
            Some(flag.as_ref()),
        );
        assert_eq!(result.status, "cancelled");
        assert_eq!(result.nodes_explored, 1);
        assert!(result.mip_certificate.is_none());
        assert!(verify_feasible(&model, result.solution.as_ref().unwrap()).accepted);
    }

    #[test]
    fn node_boundary_cancellation_retains_only_verified_feasibility() {
        // The first case has open branches; the second has just completed its
        // final node. Both must suppress the complete proof on cancellation.
        for rhs in ["5", "4"] {
            let model: Model = serde_json::from_value(serde_json::json!({
                "name": "cancel at node boundary", "sense": "max",
                "variables": [{"name": "x", "lower": "0", "upper": "3", "kind": "integer"}],
                "objective": ["1"],
                "constraints": [{"name": "limit", "coefficients": ["2"], "relation": "le", "rhs": rhs}]
            }))
            .unwrap();
            let cancellation = Arc::new(AtomicBool::new(false));
            CANCEL_AFTER.with(|hook| *hook.borrow_mut() = Some((1, cancellation.clone())));
            let _guard = HookGuard;
            let result = solve_with_options_and_cancellation(
                &model,
                &SolveOptions::default(),
                Some(cancellation.as_ref()),
            );
            assert_eq!(result.status, "cancelled");
            assert_eq!(result.termination_reason, "cancelled");
            assert_eq!(result.nodes_explored, 1);
            assert!(result.lp_iterations > 0);
            assert!(result.mip_certificate.is_none());
            assert_eq!(result.objective.as_deref(), Some("2"));
            assert!(verify_feasible(&model, result.solution.as_ref().unwrap()).accepted);
        }
    }
}
