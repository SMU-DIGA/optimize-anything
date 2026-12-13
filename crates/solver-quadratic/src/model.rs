use crate::{QpProblem, MAX_CANONICAL_ROWS, MAX_VARIABLES};
use solver_core::{dot, parse_vector, validate_model, CanonicalModel, ModelError, Rational};

pub(crate) struct Prepared {
    pub linear: CanonicalModel,
    pub original_q: Vec<Vec<Rational>>,
    /// Hessian and linear term for the internal minimization problem.
    pub hessian: Vec<Vec<Rational>>,
    pub gradient: Vec<Rational>,
}

pub(crate) fn prepare(problem: &QpProblem) -> Result<Prepared, ModelError> {
    let n = problem.linear.variables.len();
    // Check the QP budget before the LP normalizer allocates a dense matrix.
    // Both variable bounds and each equality contribute two canonical rows.
    let constraints = &problem.linear.constraints;
    if n > MAX_VARIABLES
        || 2 * n + constraints.len() + constraints.iter().filter(|c| c.relation == "eq").count()
            > MAX_CANONICAL_ROWS
    {
        return Err(ModelError::unsupported(format!(
            "精确 QP 后端仅支持最多 {MAX_VARIABLES} 个变量和 {MAX_CANONICAL_ROWS} 条规范化约束。"
        )));
    }
    let linear = validate_model(&problem.linear)?;
    if problem
        .linear
        .variables
        .iter()
        .any(|v| v.kind != "continuous")
    {
        return Err(ModelError::unsupported(
            "凸 QP 后端仅支持连续变量；离散变量需使用全局后端。",
        ));
    }
    if problem.quadratic.len() != n || problem.quadratic.iter().any(|row| row.len() != n) {
        return Err(ModelError::unsupported("Q 必须为与变量数匹配的方阵。"));
    }
    let original_q: Vec<Vec<Rational>> = problem
        .quadratic
        .iter()
        .map(|row| parse_vector(row))
        .collect::<Result<_, _>>()?;
    for i in 0..n {
        for j in 0..i {
            if original_q[i][j] != original_q[j][i] {
                return Err(ModelError::unsupported(
                    "Q 必须精确对称；不会自动修正输入。",
                ));
            }
        }
    }
    let negate = problem.linear.sense == "max";
    let hessian = original_q
        .iter()
        .map(|row| {
            row.iter()
                .map(|&v| if negate { v.checked_neg() } else { Ok(v) })
                .collect::<Result<Vec<_>, _>>()
        })
        .collect::<Result<_, _>>()?;
    let gradient = linear
        .original_objective
        .iter()
        .map(|&v| if negate { v.checked_neg() } else { Ok(v) })
        .collect::<Result<_, _>>()?;
    Ok(Prepared {
        linear,
        original_q,
        hessian,
        gradient,
    })
}

pub(crate) fn objective(model: &Prepared, x: &[Rational]) -> Result<Rational, ModelError> {
    let qx = model
        .original_q
        .iter()
        .map(|row| dot(row, x))
        .collect::<Result<Vec<_>, _>>()?;
    dot(&model.linear.original_objective, x)?
        .checked_add(dot(x, &qx)?.checked_div(Rational::new(2, 1)?)?)
}
