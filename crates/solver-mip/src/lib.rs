//! Finite-budget exact branch-and-bound over bounded integer/binary variables.
//! Search produces a full proof tree or only a candidate incumbent. Limits never
//! imply optimality. The independent checker validates all exported claims.
use serde::{Deserialize, Serialize};
use solver_checker::{
    has_discrete, verify_feasible, verify_infeasibility, verify_lp_relaxation, MipCertificate,
    MipNode, MAX_PROOF_NODES,
};
use solver_core::{
    dot, parse_vector, solve_lp_with_limit, validate_model, Model, ModelError, Rational,
};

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
    nodes: Vec<Option<MipNode>>,
    pending: Vec<(usize, Bounds)>,
    incumbent: Option<Vec<String>>,
    incumbent_objective: Option<Rational>,
    nodes_explored: usize,
    iterations: usize,
    unfinished: bool,
}

pub fn solve_with_options(model: &Model, options: &SolveOptions) -> SolveResult {
    let mut search = Search {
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
        nodes_explored: 0,
        iterations: 0,
        unfinished: false,
    };
    let result = run(model, options, &mut search);
    let (status, message) = match result {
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
    SolveResult {
        termination_reason: if complete {
            "complete".into()
        } else {
            status.clone()
        },
        status,
        message,
        algorithm: "exact_branch_and_bound".into(),
        nodes_explored: search.nodes_explored,
        lp_iterations: search.iterations,
        iterations: search.iterations,
        open_nodes: search.pending.len() + usize::from(search.unfinished),
        vertices_checked: 0,
        solution: search.incumbent,
        objective,
        mip_certificate: proof,
    }
}

fn run(
    model: &Model,
    options: &SolveOptions,
    search: &mut Search,
) -> Result<&'static str, ModelError> {
    let canonical = validate_model(model)?;
    if !has_discrete(model) {
        return Err(ModelError::unsupported(
            "分支定界要求至少一个整数或二元变量；连续模型使用 LP 后端。",
        ));
    }
    if options.node_limit == 0
        || options.node_limit > MAX_PROOF_NODES
        || options.iteration_limit == 0
        || options.iteration_limit > 100_000
    {
        return Err(ModelError::unsupported(format!(
            "MIP 预算需为 1–{MAX_PROOF_NODES} 个节点，1–100000 次总 LP 枢轴。"
        )));
    }
    while !search.pending.is_empty() {
        if search.nodes_explored >= options.node_limit {
            return Ok("node_limit");
        }
        if search.iterations >= options.iteration_limit {
            return Ok("iteration_limit");
        }
        let (index, bounds) = search.pending.pop().unwrap();
        search.unfinished = true;
        let mut node_model = model.clone();
        for (v, (lower, upper)) in node_model.variables.iter_mut().zip(&bounds) {
            v.lower = lower.clone();
            v.upper = upper.clone();
        }
        search.nodes_explored += 1;
        let relaxation = solve_lp_with_limit(
            &node_model,
            (options.iteration_limit - search.iterations).min(10_000),
        );
        search.iterations = search
            .iterations
            .checked_add(relaxation.iterations)
            .ok_or_else(|| ModelError::arithmetic("LP 迭代统计溢出。"))?;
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
                if !verify_lp_relaxation(&node_model, &certificate).accepted {
                    return Err(ModelError::unsupported(
                        "连续松弛证书未通过独立核验；停止搜索。",
                    ));
                }
                let primal = parse_vector(&certificate.primal)?;
                let upper_bound = dot(&canonical.objective, &primal)?;
                let can_prune = match search.incumbent_objective {
                    Some(best) => !upper_bound.checked_cmp(best)?.is_gt(),
                    None => false,
                };
                if can_prune {
                    search.nodes[index] = Some(MipNode::Bound {
                        dual: certificate.dual,
                    });
                } else {
                    // Rounding is only a candidate heuristic; every candidate is independently checked.
                    for round_up in [false, true] {
                        let mut rounded = certificate.primal.clone();
                        for (j, var) in model.variables.iter().enumerate() {
                            if var.kind != "continuous" {
                                rounded[j] = if round_up {
                                    primal[j].ceil()?
                                } else {
                                    primal[j].floor()?
                                }
                                .to_string();
                            }
                        }
                        update_incumbent(model, &canonical.objective, rounded, search)?;
                    }
                    let fractional = model
                        .variables
                        .iter()
                        .zip(&primal)
                        .position(|(v, x)| v.kind != "continuous" && !x.is_integer());
                    if let Some(variable) = fractional {
                        let floor = Rational::new(primal[variable].floor()?, 1)?;
                        let ceil = floor.checked_add(Rational::ONE)?;
                        let lower: Rational = bounds[variable].0.parse()?;
                        let upper: Rational = bounds[variable].1.parse()?;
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
    }
    Ok("complete")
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
