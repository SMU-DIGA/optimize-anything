use super::{check_farkas, check_feasible, dot, finish, record, Check, Exact, Verification};
use serde::{Deserialize, Serialize};
use solver_core::{
    parse_vector, validate_model, Certificate, InfeasibilityCertificate, Model, ModelError,
    Rational,
};

pub const MAX_PROOF_NODES: usize = 4095;

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CertificateBundle {
    pub schema_version: u32,
    pub model: Model,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub certificate: Option<Certificate>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub infeasibility_certificate: Option<InfeasibilityCertificate>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub mip_certificate: Option<MipCertificate>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub feasible_solution: Option<Vec<String>>,
}
impl CertificateBundle {
    pub fn new(model: &Model) -> Self {
        Self {
            schema_version: 2,
            model: model.clone(),
            certificate: None,
            infeasibility_certificate: None,
            mip_certificate: None,
            feasible_solution: None,
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MipCertificate {
    pub version: u32,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub incumbent: Option<Vec<String>>,
    /// Root is index 0. All children must form one complete, non-sharing tree.
    pub nodes: Vec<MipNode>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum MipNode {
    Split {
        variable: usize,
        floor: String,
        left: usize,
        right: usize,
    },
    Bound {
        dual: Vec<String>,
    },
    Infeasible {
        certificate: InfeasibilityCertificate,
    },
}

pub fn verify_mip(model: &Model, certificate: &MipCertificate) -> Verification {
    let mut checks = Vec::new();
    let result = verify_tree(model, certificate, &mut checks);
    finish(result,checks,if certificate.incumbent.is_some(){"exact_integer_optimal"}else{"exact_integer_infeasible"},
        "独立核验整数可行性、分支覆盖和每个叶节点的精确界/矛盾证书；完整树成立。checker 实现尚未形式化证明。")
}

type Bounds = Vec<(String, String)>;

fn verify_tree(
    model: &Model,
    certificate: &MipCertificate,
    checks: &mut Vec<Check>,
) -> Result<(), ModelError> {
    record(
        checks,
        "mip_version",
        certificate.version == 1,
        "MIP 证书版本必须为 1。".into(),
    )?;
    record(
        checks,
        "mip_tree_size",
        !certificate.nodes.is_empty() && certificate.nodes.len() <= MAX_PROOF_NODES,
        format!("证明树必须有 1–{MAX_PROOF_NODES} 个节点。"),
    )?;
    record(
        checks,
        "mip_discrete_variables",
        super::has_discrete(model),
        "MIP 证明要求至少一个整数或二元变量。".into(),
    )?;
    let canonical = validate_model(model)?;
    let incumbent_objective = if let Some(primal) = &certificate.incumbent {
        check_feasible(model, primal, checks)?;
        Some(dot(&canonical.objective, &parse_vector(primal)?)?)
    } else {
        None
    };
    let bounds: Bounds = model
        .variables
        .iter()
        .map(|v| (v.lower.clone(), v.upper.clone()))
        .collect();
    let mut stack = vec![(0usize, bounds, 0usize)];
    let mut visited = vec![false; certificate.nodes.len()];
    while let Some((index, bounds, depth)) = stack.pop() {
        if index >= certificate.nodes.len() || visited[index] {
            return Err(ModelError::unsupported(
                "证明树含缺失节点、环或被重复引用的分支。",
            ));
        }
        if depth > 1024 {
            return Err(ModelError::unsupported("证明树深度超过 1024 的核验预算。"));
        }
        visited[index] = true;
        let mut node_model = model.clone();
        for (variable, (lower, upper)) in node_model.variables.iter_mut().zip(&bounds) {
            variable.lower = lower.clone();
            variable.upper = upper.clone();
        }
        match &certificate.nodes[index] {
            MipNode::Split {
                variable,
                floor,
                left,
                right,
            } => {
                if *variable >= model.variables.len()
                    || model.variables[*variable].kind == "continuous"
                {
                    return Err(ModelError::unsupported(
                        "分支必须选择合法的整数或二元变量。",
                    ));
                }
                if left == right {
                    return Err(ModelError::unsupported("左右子分支不得引用同一节点。"));
                }
                let split: Rational = floor.parse()?;
                if !split.is_integer() {
                    return Err(ModelError::unsupported("分支切点必须为精确整数。"));
                }
                let successor = split.checked_add(Rational::ONE)?;
                let lower: Rational = bounds[*variable].0.parse()?;
                let upper: Rational = bounds[*variable].1.parse()?;
                let mut left_bounds = bounds.clone();
                let mut right_bounds = bounds;
                if Exact::Small(split).compare(&Exact::Small(upper)).is_lt() {
                    left_bounds[*variable].1 = split.to_string();
                }
                if Exact::Small(successor)
                    .compare(&Exact::Small(lower))
                    .is_gt()
                {
                    right_bounds[*variable].0 = successor.to_string();
                }
                record(
                    checks,
                    &format!("node_{index}_partition"),
                    true,
                    format!(
                        "变量 {variable} 的整数值由 ≤{split} 与 ≥{successor} 两个子域完整覆盖。"
                    ),
                )?;
                stack.push((*right, right_bounds, depth + 1));
                stack.push((*left, left_bounds, depth + 1));
            }
            MipNode::Bound { dual } => {
                let incumbent = incumbent_objective.as_ref().ok_or_else(|| {
                    ModelError::unsupported(
                        "没有整数可行 incumbent 时不能用目标界叶节点证明不可行。",
                    )
                })?;
                let normalized = validate_model(&node_model)?;
                if dual.len() != normalized.b.len() {
                    return Err(ModelError::unsupported("节点对偶证书维度错误。"));
                }
                let dual = parse_vector(dual)?;
                if dual.iter().any(|y| y.is_negative()) {
                    return Err(ModelError::unsupported("节点对偶乘子必须非负。"));
                }
                for j in 0..normalized.objective.len() {
                    let mut value = Exact::ZERO;
                    for (row, y) in normalized.a.iter().zip(&dual) {
                        value = value.plus(Exact::product(row[j], *y));
                    }
                    if value != Exact::Small(normalized.objective[j]) {
                        return Err(ModelError::unsupported("节点对偶乘子不满足 Aᵀy=c。"));
                    }
                }
                let bound = dot(&normalized.b, &dual)?;
                record(
                    checks,
                    &format!("node_{index}_bound"),
                    !bound.compare(incumbent).is_gt(),
                    format!("内部最大化上界 {bound} ≤ incumbent {incumbent}。"),
                )?;
            }
            MipNode::Infeasible { certificate } => {
                check_farkas(&node_model, certificate, &mut Vec::new())?;
                record(
                    checks,
                    &format!("node_{index}_infeasible"),
                    true,
                    "该分支的精确 Farkas 矛盾证书成立。".into(),
                )?;
            }
        }
    }
    record(
        checks,
        "mip_complete_coverage",
        visited.iter().all(|v| *v),
        "所有提供的节点均属于完整证明树，没有未核验子域或孤立节点。".into(),
    )
}
