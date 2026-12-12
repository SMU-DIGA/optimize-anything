use crate::{
    Polynomial, PolynomialProblem, MAX_ARITHMETIC_STEPS, MAX_CONSTRAINTS, MAX_DEGREE, MAX_TERMS,
    MAX_TOTAL_TERMS, MAX_VARIABLES,
};
use solver_core::{ModelError, Rational};
use std::collections::{BTreeMap, HashSet};
use std::sync::atomic::{AtomicBool, Ordering};

pub(crate) type Calc<T> = Result<T, Failure>;

#[derive(Debug)]
pub(crate) enum Failure {
    Invalid(String),
    Arithmetic(String),
    Limit(&'static str),
    Cancelled,
}
impl Failure {
    pub fn reason(&self) -> &'static str {
        match self {
            Self::Invalid(_) => "invalid_model",
            Self::Arithmetic(_) => "arithmetic_limit",
            Self::Limit(reason) => reason,
            Self::Cancelled => "cancelled",
        }
    }
}
impl std::fmt::Display for Failure {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            Self::Invalid(s) | Self::Arithmetic(s) => f.write_str(s),
            Self::Limit(reason) => write!(f, "精确区间搜索达到预算：{reason}。"),
            Self::Cancelled => f.write_str("已取消；未声明全局最优或不可行。"),
        }
    }
}
impl From<ModelError> for Failure {
    fn from(value: ModelError) -> Self {
        Self::Arithmetic(value.to_string())
    }
}
pub(crate) fn invalid(message: impl Into<String>) -> Failure {
    Failure::Invalid(message.into())
}

pub(crate) struct Budget<'a> {
    pub steps: usize,
    cancel: &'a AtomicBool,
}
impl<'a> Budget<'a> {
    pub fn new(cancel: &'a AtomicBool) -> Self {
        Self { steps: 0, cancel }
    }
    pub fn spend(&mut self, amount: usize) -> Calc<()> {
        if self.cancel.load(Ordering::Relaxed) {
            return Err(Failure::Cancelled);
        }
        self.steps = self.steps.saturating_add(amount);
        if self.steps > MAX_ARITHMETIC_STEPS {
            return Err(Failure::Limit("arithmetic_work_limit"));
        }
        Ok(())
    }
}

#[derive(Clone, Copy, Debug)]
pub(crate) struct Interval {
    pub lo: Rational,
    pub hi: Rational,
}
impl Interval {
    pub fn point(value: Rational) -> Self {
        Self {
            lo: value,
            hi: value,
        }
    }
}
pub(crate) type Bounds = Vec<Interval>;

#[derive(Clone, Debug)]
pub(crate) struct ParsedTerm {
    coefficient: Rational,
    powers: Vec<u32>,
}
pub(crate) type ParsedPolynomial = Vec<ParsedTerm>;
#[derive(Clone, Copy)]
pub(crate) enum Relation {
    Le,
    Ge,
    Eq,
}
pub(crate) struct ParsedConstraint {
    pub polynomial: ParsedPolynomial,
    pub relation: Relation,
    pub rhs: Rational,
}
pub(crate) struct Parsed {
    pub bounds: Bounds,
    pub discrete: Vec<bool>,
    pub objective: ParsedPolynomial,
    pub constraints: Vec<ParsedConstraint>,
    pub minimize: bool,
}

pub(crate) fn le(a: Rational, b: Rational) -> Calc<bool> {
    Ok(!a.checked_cmp(b)?.is_gt())
}
pub(crate) fn lt(a: Rational, b: Rational) -> Calc<bool> {
    Ok(a.checked_cmp(b)?.is_lt())
}
pub(crate) fn min(a: Rational, b: Rational) -> Calc<Rational> {
    Ok(if le(a, b)? { a } else { b })
}
pub(crate) fn max(a: Rational, b: Rational) -> Calc<Rational> {
    Ok(if le(a, b)? { b } else { a })
}
pub(crate) fn number(text: &str) -> Calc<Rational> {
    text.parse::<Rational>().map_err(|e| invalid(e.to_string()))
}
pub(crate) fn epsilon(text: &str) -> Calc<Rational> {
    let value = number(text)?;
    if value.is_negative() {
        return Err(invalid("epsilon 必须为非负精确数。"));
    }
    Ok(value)
}

fn polynomial(input: &Polynomial, variables: usize) -> Calc<ParsedPolynomial> {
    if input.len() > MAX_TERMS {
        return Err(invalid("单个多项式项数超过 128。"));
    }
    let mut normalized: BTreeMap<Vec<u32>, Rational> = BTreeMap::new();
    for term in input {
        if term.powers.len() != variables
            || term.powers.iter().any(|power| *power > MAX_DEGREE)
            || term.powers.iter().map(|p| u64::from(*p)).sum::<u64>() > u64::from(MAX_DEGREE)
        {
            return Err(invalid("多项式幂向量维度不符或总次数超过 8。"));
        }
        let coefficient = number(&term.coefficient)?;
        let previous = normalized
            .get(&term.powers)
            .copied()
            .unwrap_or(Rational::ZERO);
        normalized.insert(term.powers.clone(), previous.checked_add(coefficient)?);
    }
    Ok(normalized
        .into_iter()
        .filter(|(_, coefficient)| !coefficient.is_zero())
        .map(|(powers, coefficient)| ParsedTerm {
            coefficient,
            powers,
        })
        .collect())
}

pub(crate) fn parse(problem: &PolynomialProblem) -> Calc<Parsed> {
    let n = problem.variables.len();
    if n == 0 || n > MAX_VARIABLES || problem.constraints.len() > MAX_CONSTRAINTS {
        return Err(invalid("仅支持 1–8 个有界变量及最多 64 条多项式约束。"));
    }
    if problem.name.len() > 160 || !matches!(problem.sense.as_str(), "min" | "max") {
        return Err(invalid("问题名称超过 160 字节，或目标方向不是 min/max。"));
    }
    let total = problem
        .constraints
        .iter()
        .try_fold(problem.objective.len(), |count, constraint| {
            count.checked_add(constraint.polynomial.len())
        })
        .ok_or_else(|| invalid("多项式项数溢出。"))?;
    if total > MAX_TOTAL_TERMS {
        return Err(invalid("多项式总项数超过 1024。"));
    }
    let mut names = HashSet::new();
    let mut bounds = Vec::with_capacity(n);
    let mut discrete = Vec::with_capacity(n);
    for variable in &problem.variables {
        if variable.name.is_empty()
            || variable.name.len() > 160
            || !names.insert(&variable.name)
            || variable.unit.as_ref().is_some_and(|s| s.len() > 160)
            || !matches!(variable.kind.as_str(), "continuous" | "integer" | "binary")
        {
            return Err(invalid("变量名称/类型无效、名称重复或字段过长。"));
        }
        let mut lo = number(&variable.lower)?;
        let mut hi = number(&variable.upper)?;
        let integral = variable.kind != "continuous";
        if variable.kind == "binary" {
            lo = max(lo, Rational::ZERO)?;
            hi = min(hi, Rational::ONE)?;
        }
        if integral {
            lo = Rational::new(lo.ceil()?, 1)?;
            hi = Rational::new(hi.floor()?, 1)?;
        }
        bounds.push(Interval { lo, hi });
        discrete.push(integral);
    }
    let mut constraints = Vec::new();
    for constraint in &problem.constraints {
        if constraint.name.len() > 160 {
            return Err(invalid("约束名称过长。"));
        }
        let relation = match constraint.relation.as_str() {
            "le" => Relation::Le,
            "ge" => Relation::Ge,
            "eq" => Relation::Eq,
            _ => return Err(invalid("约束关系须为 le/ge/eq。")),
        };
        constraints.push(ParsedConstraint {
            polynomial: polynomial(&constraint.polynomial, n)?,
            relation,
            rhs: number(&constraint.rhs)?,
        });
    }
    Ok(Parsed {
        bounds,
        discrete,
        objective: polynomial(&problem.objective, n)?,
        constraints,
        minimize: problem.sense == "min",
    })
}

pub(crate) fn empty(bounds: &[Interval]) -> Calc<bool> {
    for bound in bounds {
        if lt(bound.hi, bound.lo)? {
            return Ok(true);
        }
    }
    Ok(false)
}

fn power(value: Rational, exponent: u32, budget: &mut Budget<'_>) -> Calc<Rational> {
    let mut result = Rational::ONE;
    for _ in 0..exponent {
        budget.spend(1)?;
        result = result.checked_mul(value)?;
    }
    Ok(result)
}

fn interval_power(value: Interval, exponent: u32, budget: &mut Budget<'_>) -> Calc<Interval> {
    if exponent == 0 {
        return Ok(Interval::point(Rational::ONE));
    }
    let lo = power(value.lo, exponent, budget)?;
    let hi = power(value.hi, exponent, budget)?;
    if exponent % 2 == 1 {
        return Ok(Interval { lo, hi });
    }
    Ok(Interval {
        lo: if le(value.lo, Rational::ZERO)? && le(Rational::ZERO, value.hi)? {
            Rational::ZERO
        } else {
            min(lo, hi)?
        },
        hi: max(lo, hi)?,
    })
}

fn multiply(a: Interval, b: Interval, budget: &mut Budget<'_>) -> Calc<Interval> {
    budget.spend(4)?;
    let products = [
        a.lo.checked_mul(b.lo)?,
        a.lo.checked_mul(b.hi)?,
        a.hi.checked_mul(b.lo)?,
        a.hi.checked_mul(b.hi)?,
    ];
    let mut result = Interval::point(products[0]);
    for value in &products[1..] {
        result.lo = min(result.lo, *value)?;
        result.hi = max(result.hi, *value)?;
    }
    Ok(result)
}

pub(crate) fn evaluate(
    polynomial: &ParsedPolynomial,
    bounds: &[Interval],
    budget: &mut Budget<'_>,
) -> Calc<Interval> {
    let mut sum = Interval::point(Rational::ZERO);
    for term in polynomial {
        budget.spend(1)?;
        let mut product = Interval::point(term.coefficient);
        for (variable, exponent) in bounds.iter().zip(&term.powers) {
            if *exponent != 0 {
                product = multiply(
                    product,
                    interval_power(*variable, *exponent, budget)?,
                    budget,
                )?;
            }
        }
        sum.lo = sum.lo.checked_add(product.lo)?;
        sum.hi = sum.hi.checked_add(product.hi)?;
    }
    Ok(sum)
}

pub(crate) fn objective_upper(
    parsed: &Parsed,
    bounds: &[Interval],
    budget: &mut Budget<'_>,
) -> Calc<Rational> {
    let value = evaluate(&parsed.objective, bounds, budget)?;
    Ok(if parsed.minimize {
        value.lo.checked_neg()?
    } else {
        value.hi
    })
}

pub(crate) fn impossible(
    constraint: &ParsedConstraint,
    bounds: &[Interval],
    budget: &mut Budget<'_>,
) -> Calc<bool> {
    let value = evaluate(&constraint.polynomial, bounds, budget)?;
    match constraint.relation {
        Relation::Le => lt(constraint.rhs, value.lo),
        Relation::Ge => lt(value.hi, constraint.rhs),
        Relation::Eq => Ok(lt(constraint.rhs, value.lo)? || lt(value.hi, constraint.rhs)?),
    }
}

pub(crate) fn feasible(parsed: &Parsed, point: &[Rational], budget: &mut Budget<'_>) -> Calc<bool> {
    if point.len() != parsed.bounds.len() {
        return Ok(false);
    }
    for (index, value) in point.iter().enumerate() {
        let bound = parsed.bounds[index];
        if !le(bound.lo, *value)?
            || !le(*value, bound.hi)?
            || (parsed.discrete[index] && !value.is_integer())
        {
            return Ok(false);
        }
    }
    let singleton: Bounds = point.iter().copied().map(Interval::point).collect();
    for constraint in &parsed.constraints {
        let value = evaluate(&constraint.polynomial, &singleton, budget)?.lo;
        let holds = match constraint.relation {
            Relation::Le => le(value, constraint.rhs)?,
            Relation::Ge => le(constraint.rhs, value)?,
            Relation::Eq => value == constraint.rhs,
        };
        if !holds {
            return Ok(false);
        }
    }
    Ok(true)
}

pub(crate) fn point_objective(
    parsed: &Parsed,
    point: &[Rational],
    budget: &mut Budget<'_>,
) -> Calc<Rational> {
    let singleton: Bounds = point.iter().copied().map(Interval::point).collect();
    Ok(evaluate(&parsed.objective, &singleton, budget)?.lo)
}
