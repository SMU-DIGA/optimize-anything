//! Exact constraint activity and slack for the terminal resource view.
//! Percentages are a display aid only; feasibility is never decided with floats.
use solver_core::{
    dot, parse_vector, validate_model_shape_and_numbers, Model, ModelError, Rational,
};

#[derive(Debug)]
pub struct ResourceReport {
    pub rows: Vec<ResourceRow>,
    pub binding_count: usize,
}

#[derive(Debug)]
pub struct ResourceRow {
    pub name: String,
    pub relation: String,
    pub activity: String,
    pub limit: String,
    /// le: limit - activity; ge: activity - limit; eq: activity - limit.
    pub margin: String,
    pub satisfied: bool,
    pub binding: bool,
    /// Approximate capacity utilization, only for nonnegative <= capacity rows.
    pub usage_percent: Option<f64>,
}

pub fn analyze(model: &Model, solution: &[String]) -> Result<ResourceReport, String> {
    analyze_exact(model, solution).map_err(|error| error.to_string())
}

fn analyze_exact(model: &Model, solution: &[String]) -> Result<ResourceReport, ModelError> {
    validate_model_shape_and_numbers(model)?;
    if solution.len() != model.variables.len() {
        return Err(ModelError::unsupported(
            "解的维度与模型不一致，无法统计资源。",
        ));
    }
    let solution = parse_vector(solution)?;
    let lower_bounds = model
        .variables
        .iter()
        .map(|variable| variable.lower.parse::<Rational>())
        .collect::<Result<Vec<_>, _>>()?;
    let mut rows = Vec::with_capacity(model.constraints.len());
    for constraint in &model.constraints {
        let coefficients = parse_vector(&constraint.coefficients)?;
        let activity = dot(&coefficients, &solution)?;
        let limit = constraint.rhs.parse::<Rational>()?;
        let margin = if constraint.relation == "le" {
            limit.checked_sub(activity)?
        } else {
            activity.checked_sub(limit)?
        };
        let binding = margin.is_zero();
        let satisfied = if constraint.relation == "eq" {
            binding
        } else {
            !margin.is_negative()
        };
        // Dependency, balance, minimum demand and zero-capacity constraints are
        // not resource utilization percentages. Keep their exact activity/slack.
        let capacity = constraint.relation == "le"
            && !limit.is_zero()
            && !limit.is_negative()
            && !activity.is_negative()
            && coefficients
                .iter()
                .zip(&lower_bounds)
                .all(|(coefficient, lower)| {
                    coefficient.is_zero() || (!coefficient.is_negative() && !lower.is_negative())
                });
        let usage_percent = capacity
            .then(|| {
                let activity = activity.numerator() as f64 / activity.denominator() as f64;
                let limit = limit.numerator() as f64 / limit.denominator() as f64;
                100.0 * activity / limit
            })
            .filter(|value| value.is_finite());
        rows.push(ResourceRow {
            name: constraint.name.clone(),
            relation: constraint.relation.clone(),
            activity: activity.to_string(),
            limit: limit.to_string(),
            margin: margin.to_string(),
            satisfied,
            binding,
            usage_percent,
        });
    }
    let binding_count = rows.iter().filter(|row| row.binding).count();
    Ok(ResourceReport {
        rows,
        binding_count,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn model(constraints: serde_json::Value) -> Model {
        serde_json::from_value(json!({
            "name":"资源测试", "sense":"max",
            "variables":[{"name":"甲", "lower":"0", "upper":"10"},
                         {"name":"乙", "lower":"0", "upper":"10"}],
            "objective":["1","1"], "constraints":constraints
        }))
        .unwrap()
    }

    #[test]
    fn capacity_and_fractional_slack_are_exact() {
        let model = model(json!([
            {"name":"预算", "coefficients":["1","0"], "relation":"le", "rhs":"1"},
            {"name":"工时", "coefficients":["1","1"], "relation":"le", "rhs":"1"}
        ]));
        let report = analyze(&model, &["1/3".into(), "2/3".into()]).unwrap();
        assert_eq!(report.rows[0].activity, "1/3");
        assert_eq!(report.rows[0].margin, "2/3");
        assert!((report.rows[0].usage_percent.unwrap() - 100.0 / 3.0).abs() < 1e-10);
        assert_eq!(report.rows[1].usage_percent, Some(100.0));
        assert_eq!(report.binding_count, 1);
        assert!(report.rows.iter().all(|row| row.satisfied));
    }

    #[test]
    fn demand_balance_zero_limits_and_dependencies_are_not_capacity_bars() {
        let model = model(json!([
            {"name":"最低需求", "coefficients":["1","1"], "relation":"ge", "rhs":"2"},
            {"name":"平衡", "coefficients":["1","1"], "relation":"eq", "rhs":"3"},
            {"name":"依赖", "coefficients":["-1","1"], "relation":"le", "rhs":"2"},
            {"name":"零容量", "coefficients":["0","0"], "relation":"le", "rhs":"0"}
        ]));
        let report = analyze(&model, &["1".into(), "2".into()]).unwrap();
        assert!(report.rows.iter().all(|row| row.usage_percent.is_none()));
        assert_eq!(report.rows[0].margin, "1");
        assert_eq!(report.rows[1].margin, "0");
        assert_eq!(report.rows[2].activity, "1");
        assert_eq!(report.binding_count, 2);
    }

    #[test]
    fn negative_domains_and_unsatisfied_rows_are_not_misrepresented() {
        let mut model = model(json!([
            {"name":"上限", "coefficients":["1","0"], "relation":"le", "rhs":"1"},
            {"name":"下限", "coefficients":["1","0"], "relation":"ge", "rhs":"3"},
            {"name":"等式", "coefficients":["1","0"], "relation":"eq", "rhs":"4"}
        ]));
        model.variables[0].lower = "-1".into();
        let report = analyze(&model, &["2".into(), "0".into()]).unwrap();
        assert!(report
            .rows
            .iter()
            .all(|row| !row.satisfied && row.usage_percent.is_none()));
        assert_eq!(report.rows[0].margin, "-1");
        assert_eq!(report.rows[1].margin, "-1");
        assert_eq!(report.rows[2].margin, "-2");
    }

    #[test]
    fn invalid_solutions_and_arithmetic_overflow_fail_without_partial_report() {
        let model = model(json!([
            {"name":"资源", "coefficients":["2","0"], "relation":"le", "rhs":"10"}
        ]));
        assert!(analyze(&model, &["1".into()]).is_err());
        assert!(analyze(&model, &["NaN".into(), "0".into()]).is_err());
        assert!(analyze(&model, &[i128::MAX.to_string(), "0".into()]).is_err());
    }
}
