//! One-sided integer bounds. Only the original model and a vector of prices
//! are inputs. No basis, search decisions or incumbent need to be trusted.
use solver_core::{
    parse_vector, sparse_model, CanonicalModel, Model, ModelError, Rational as Q, SparseRow,
};

struct Domain {
    lo: Q,
    hi: Q,
    // Zero for a continuous interval. Otherwise the spacing of admissible integers.
    step: i128,
}

impl Domain {
    fn restrict(&mut self, odd: bool) -> Result<(), ModelError> {
        if (self.lo.numerator() & 1 != 0) != odd {
            self.lo = self.lo.checked_add(Q::ONE)?;
        }
        if (self.hi.numerator() & 1 != 0) != odd {
            self.hi = self.hi.checked_sub(Q::ONE)?;
        }
        self.step = 2;
        Ok(())
    }
}

// v17. Store RHS in bit 0, then one bit per original column. Only integral
// equalities in discrete variables can participate. Fully reduce modulo two
// so that any isolated column has the asserted parity for every feasible x.
fn domains(model: &Model, lp: &CanonicalModel<SparseRow>) -> Result<Vec<Domain>, ModelError> {
    let n = model.variables.len();
    if n >= u128::BITS as usize {
        return Err(ModelError::unsupported("奇偶性消元超出列数预算。"));
    }
    let mut equations = Vec::new();
    let mut domains = Vec::with_capacity(n);
    let first = lp.b.len() - 2 * n;
    for (j, v) in model.variables.iter().enumerate() {
        let mut hi = lp.b[first + 2 * j];
        let mut lo = lp.b[first + 2 * j + 1].checked_neg()?;
        let discrete = v.kind != "continuous";
        if discrete {
            lo = Q::new(lo.ceil()?, 1)?;
            hi = Q::new(hi.floor()?, 1)?;
            if lo == hi {
                equations.push((2u128 << j) | (lo.numerator() as u128 & 1));
            }
        }
        domains.push(Domain {
            lo,
            hi,
            step: i128::from(discrete),
        });
    }
    let mut i = 0;
    for row in &model.constraints {
        let eq = row.relation == "eq";
        if eq
            && lp.b[i].is_integer()
            && lp.a[i]
                .iter()
                .all(|&(j, a)| domains[j].step != 0 && a.is_integer())
        {
            let mut bits = lp.b[i].numerator() as u128 & 1;
            for &(j, a) in &lp.a[i] {
                if a.numerator() & 1 != 0 {
                    bits |= 2u128 << j;
                }
            }
            equations.push(bits);
        }
        i += 1 + usize::from(eq);
    }

    let mut rank = 0;
    for j in 0..n {
        let bit = 2u128 << j;
        let Some(k) = (rank..equations.len()).find(|&k| equations[k] & bit != 0) else {
            continue;
        };
        equations.swap(rank, k);
        let pivot = equations[rank];
        for (r, other) in equations.iter_mut().enumerate() {
            if r != rank && *other & bit != 0 {
                *other ^= pivot;
            }
        }
        rank += 1;
    }
    for bits in equations {
        if bits == 1 {
            return Err(ModelError::unsupported("整数等式存在奇偶性冲突。"));
        }
        let mask = bits >> 1;
        if mask.is_power_of_two() {
            domains[mask.trailing_zeros() as usize].restrict(bits & 1 != 0)?;
        }
    }
    for d in &domains {
        if d.lo.checked_cmp(d.hi)?.is_gt() {
            return Err(ModelError::unsupported("收紧后的变量区间为空。"));
        }
    }
    Ok(domains)
}

fn gcd(mut a: i128, mut b: i128) -> i128 {
    while b != 0 {
        (a, b) = (b, a % b);
    }
    a
}

// Every attainable objective lies in offset + spacing * Z when the free
// columns with nonzero cost are discrete. Rounding must be toward -infinity
// in the internal maximization, including for negative fractional bounds.
fn lattice(upper: Q, cost: &[Q], domains: &[Domain]) -> Result<Q, ModelError> {
    let mut offset = Q::ZERO;
    let (mut numerator, mut denominator) = (0, 1i128);
    for (&c, d) in cost.iter().zip(domains) {
        if c.is_zero() {
            continue;
        }
        if d.lo == d.hi {
            offset = offset.checked_add(c.checked_mul(d.lo)?)?;
            continue;
        }
        if d.step == 0 {
            return Ok(upper);
        }
        if d.step == 2 && d.lo.numerator() & 1 != 0 {
            offset = offset.checked_add(c)?;
        }
        let stride = c.checked_mul(Q::new(d.step, 1)?)?;
        numerator = gcd(numerator, stride.numerator().abs());
        let denom = stride.denominator();
        denominator = (denominator / gcd(denominator, denom))
            .checked_mul(denom)
            .ok_or_else(|| ModelError::arithmetic("目标格点超出精确算术范围。"))?;
    }
    if numerator == 0 {
        return Ok(upper);
    }
    let step = Q::new(numerator, denominator)?;
    let count = upper.checked_sub(offset)?.checked_div(step)?.floor()?;
    offset.checked_add(step.checked_mul(Q::new(count, 1)?)?)
}

fn support(start: Q, cost: &[Q], domains: &[Domain]) -> Result<Q, ModelError> {
    cost.iter().zip(domains).try_fold(start, |sum, (&c, d)| {
        let endpoint = if c.is_negative() { d.lo } else { d.hi };
        sum.checked_add(c.checked_mul(endpoint)?)
    })
}

fn checked_bound(model: &Model, prices: &[String]) -> Result<Q, ModelError> {
    if !solver_checker::has_discrete(model) {
        return Err(ModelError::unsupported("整数规划界要求至少一个离散变量。"));
    }
    let lp = sparse_model(model)?;
    if prices.len() != lp.b.len() {
        return Err(ModelError::unsupported(
            "价格向量须覆盖每条规范约束和全部变量界。",
        ));
    }
    let prices = parse_vector(prices)?;
    if prices.iter().any(|p| p.is_negative()) {
        return Err(ModelError::unsupported("规范行价格不能为负。"));
    }
    let domains = domains(model, &lp)?;
    let first = lp.b.len() - 2 * domains.len();

    // v11. For every feasible x and p >= 0,
    // c.x <= p.b + (c - A^T p).x. Use tightened endpoints both in
    // the priced bound rows and for the support of the residual costs.
    let mut reduced = lp.objective.clone();
    let mut amount = Q::ZERO;
    for (i, price) in prices.into_iter().enumerate() {
        if price.is_zero() {
            continue;
        }
        let rhs = if i < first {
            lp.b[i]
        } else {
            let d = &domains[(i - first) / 2];
            if (i - first) % 2 == 0 {
                d.hi
            } else {
                d.lo.checked_neg()?
            }
        };
        amount = amount.checked_add(price.checked_mul(rhs)?)?;
        for &(j, a) in &lp.a[i] {
            reduced[j] = reduced[j].checked_sub(price.checked_mul(a)?)?;
        }
    }
    let mut upper = support(amount, &reduced, &domains)?;
    let box_only = support(Q::ZERO, &lp.objective, &domains)?;
    if box_only.checked_cmp(upper)?.is_lt() {
        upper = box_only;
    }
    upper = lattice(upper, &lp.objective, &domains)?;
    if model.sense == "min" {
        upper.checked_neg()
    } else {
        Ok(upper)
    }
}

/// The original objective's lower bound for minimization or upper bound for
/// maximization. An error conveys no claim, including about infeasibility.
pub(super) fn bound(model: &Model, prices: &[String]) -> Result<Q, String> {
    checked_bound(model, prices).map_err(|e| e.to_string())
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn zeros(model: &Model) -> Vec<String> {
        vec!["0".into(); sparse_model(model).unwrap().b.len()]
    }

    fn parity_model() -> Model {
        serde_json::from_value(json!({
            "name":"parity", "sense":"max","objective":["1","4","0"],
            "variables":[
                {"name":"x","kind":"integer","lower":"-11/2","upper":"9/2"},
                {"name":"y","kind":"binary","lower":"0","upper":"1"},
                {"name":"z","kind":"integer","lower":"0","upper":"1"}
            ],
            "constraints":[
                {"name":"extra","relation":"ge","coefficients":["1","0","0"],"rhs":"-2"},
                {"name":"first","relation":"eq","coefficients":["1","-1","0"],"rhs":"-1"},
                {"name":"second","relation":"eq","coefficients":["0","1","-2"],"rhs":"0"}
            ]
        }))
        .unwrap()
    }

    #[test]
    fn parity_combines_rows_and_tightens_integer_and_binary_endpoints() {
        let mut m = parity_model();
        let mut p = zeros(&m);
        // y even implies y=0. Combining equations also forces x odd.
        assert_eq!(bound(&m, &p).unwrap().to_string(), "3");
        p[1] = "1".into();
        // Price x - y <= -1. Only 5*y remains, with support zero.
        assert_eq!(bound(&m, &p).unwrap().to_string(), "-1");
        m.sense = "min".into();
        p[1] = "0".into();
        p[2] = "1".into();
        assert_eq!(bound(&m, &p).unwrap().to_string(), "-1");
        m.variables[2].kind = "continuous".into();
        // y = 1, z = 1/2 now possible. The second equality cannot imply parity.
        m.sense = "max".into();
        assert_eq!(bound(&m, &zeros(&m)).unwrap().to_string(), "8");
    }

    #[test]
    fn rational_lattice_with_fixed_offset_and_continuous_exception() {
        let mut m: Model = serde_json::from_value(json!({
            "name":"round","sense":"min","objective":["3/2","1"],
            "variables":[
                {"name":"x","kind":"integer","lower":"-2","upper":"3"},
                {"name":"s","kind":"continuous","lower":"1/3","upper":"1/3"}
            ],
            "constraints":[{"name":"row","relation":"ge","coefficients":["2","0"],"rhs":"1"}]
        }))
        .unwrap();
        let mut p = zeros(&m);
        p[0] = "3/4".into();
        // LP value 13/12. The integer optimum is 11/6.
        assert_eq!(bound(&m, &p).unwrap().to_string(), "11/6");
        m.variables[1].upper = "2".into();
        assert_eq!(bound(&m, &p).unwrap().to_string(), "13/12");
    }

    #[test]
    fn rejects_invalid_models_prices_and_overflow() {
        let mut m = parity_model();
        let p = zeros(&m);
        assert!(bound(&m, &p[..p.len() - 1]).is_err());
        for token in ["-1", "NaN", "1/0"] {
            let mut bad = p.clone();
            *bad.last_mut().unwrap() = token.into();
            assert!(bound(&m, &bad).is_err());
        }
        let mut huge = p.clone();
        huge[0] = i128::MAX.to_string();
        assert!(bound(&m, &huge).is_err());
        m.constraints[2].coefficients[1] = "2".into();
        m.constraints[2].rhs = "1".into();
        assert!(bound(&m, &p).is_err());
        for v in &mut m.variables {
            v.kind = "continuous".into();
        }
        assert!(bound(&m, &p).is_err());
    }

    #[test]
    fn both_directions_enclose_all_integral_assignments_for_arbitrary_prices() {
        for seed in 0..96_i128 {
            let (x, y, z) = (seed % 6 - 2, seed / 2 % 2, seed / 3 % 2);
            let a = seed % 5 - 2;
            let b = seed / 3 % 7 - 3;
            let c = seed / 5 % 5 - 2;
            let mut m = parity_model();
            m.constraints[1].coefficients = [a, b, c].map(|v| v.to_string()).to_vec();
            m.constraints[1].rhs = (a * x + b * y + c * z).to_string();
            m.constraints[2].rhs = (y - 2 * z).to_string();
            m.objective = ["-7/2", "5/3", "-2"].map(str::to_string).to_vec();
            let p: Vec<_> = (0..zeros(&m).len())
                .map(|k| format!("{}/3", (seed + 3 * k as i128) % 11))
                .collect();
            let high = bound(&m, &p).unwrap();
            m.sense = "min".into();
            let low = bound(&m, &p).unwrap();
            for i in -2..=4 {
                for j in 0..=1 {
                    for k in 0..=1 {
                        if a * i + b * j + c * k == a * x + b * y + c * z && j - 2 * k == y - 2 * z
                        {
                            let v = Q::new(-21 * i + 10 * j - 12 * k, 6).unwrap();
                            assert!(!v.checked_cmp(low).unwrap().is_lt());
                            assert!(!v.checked_cmp(high).unwrap().is_gt());
                        }
                    }
                }
            }
        }
    }
}
