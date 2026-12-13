//! Shared native JSON boundary. Generated text is data, never executable code.
pub mod optimization;
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
pub use solver_checker::CertificateBundle as Bundle;
use solver_checker::{
    has_discrete, verify, verify_feasible, verify_infeasibility, verify_mip, Verification,
};
use solver_core::{
    solve_lp_with_limit_and_cancellation, Model, SolveResult, DEFAULT_LP_ITERATIONS,
};
pub use solver_mip::SolveOptions;
use std::sync::atomic::AtomicBool;

#[derive(Debug, Serialize)]
#[serde(untagged)]
pub enum UnifiedSolveResult {
    Lp(SolveResult),
    Mip(solver_mip::SolveResult),
}

#[derive(Debug, Serialize)]
pub struct SolveEnvelope {
    pub result: UnifiedSolveResult,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub verification: Option<Verification>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub bundle: Option<Bundle>,
}

#[derive(Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModelResponse {
    pub mode: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub model: Option<Model>,
    pub questions: Vec<String>,
    pub message: String,
}

pub fn solve_model(model: &Model) -> SolveEnvelope {
    solve_model_with_options(model, None)
}

pub fn solve_model_with_options(model: &Model, options: Option<&SolveOptions>) -> SolveEnvelope {
    solve_model_with_cancellation(model, options, None)
}

/// Optional cooperative cancellation never turns an unfinished search into a proof.
pub fn solve_model_with_cancellation(
    model: &Model,
    options: Option<&SolveOptions>,
    cancellation: Option<&AtomicBool>,
) -> SolveEnvelope {
    if has_discrete(model) {
        let result = solver_mip::solve_with_options_and_cancellation(
            model,
            options.unwrap_or(&SolveOptions::default()),
            cancellation,
        );
        let mut bundle = Bundle::new(model);
        let verification = if let Some(certificate) = &result.mip_certificate {
            bundle.mip_certificate = Some(certificate.clone());
            Some(verify_mip(model, certificate))
        } else if let Some(solution) = &result.solution {
            bundle.feasible_solution = Some(solution.clone());
            Some(verify_feasible(model, solution))
        } else {
            None
        };
        let bundle = if verification.is_some() {
            Some(bundle)
        } else {
            None
        };
        SolveEnvelope {
            result: UnifiedSolveResult::Mip(result),
            verification,
            bundle,
        }
    } else {
        let limit = options.map_or(DEFAULT_LP_ITERATIONS, |options| {
            options.iteration_limit.min(100_000)
        });
        let result = solve_lp_with_limit_and_cancellation(model, limit, cancellation);
        let mut bundle = Bundle::new(model);
        let verification = if let Some(certificate) = &result.certificate {
            bundle.schema_version = 1;
            bundle.certificate = Some(certificate.clone());
            Some(verify(model, certificate))
        } else if let Some(certificate) = &result.infeasibility_certificate {
            bundle.infeasibility_certificate = Some(certificate.clone());
            Some(verify_infeasibility(model, certificate))
        } else {
            None
        };
        let bundle = if verification.is_some() {
            Some(bundle)
        } else {
            None
        };
        SolveEnvelope {
            result: UnifiedSolveResult::Lp(result),
            verification,
            bundle,
        }
    }
}

pub fn verify_bundle(bundle: &Bundle) -> Result<Verification, String> {
    solver_checker::verify_bundle(bundle)
}

// The order also determines which question a bare numeric reply answers.
const TEMPLATE_FIELDS: [(&str, &str, &str); 6] = [
    ("甲利润", "甲每吨利润", "每生产一单位甲能赚多少？"),
    ("乙利润", "乙每吨利润", "每生产一单位乙能赚多少？"),
    ("总产量", "每天最多处理", "甲和乙加起来最多能生产多少？"),
    ("甲工时", "甲每吨占用", "每生产一单位甲需要多少工时？"),
    ("乙工时", "乙每吨占用", "每生产一单位乙需要多少工时？"),
    ("总工时", "设备最多运行", "一共能用多少工时？"),
];

fn unsupported_template(text: &str) -> bool {
    let lowered = text.to_lowercase();
    [
        "整数",
        "二进制",
        "非线性",
        "二次",
        "平方",
        "integer",
        "binary",
        "nonlinear",
        "quadratic",
    ]
    .iter()
    .any(|word| lowered.contains(word))
}

/// Explicit, limited field extraction. Missing fields never receive invented values.
pub fn parse_template(text: &str) -> ModelResponse {
    let mut response = ModelResponse {
        mode: "template".into(), model: None, questions: vec![],
        message: "受限产量模板解析；未调用 LLM。只识别六个命名数值字段，其他限制未解析；请逐项审阅并确认模型覆盖全部需求后再求解。".into(),
    };
    if text.len() > 8_000 || text.trim().is_empty() {
        response
            .questions
            .push("请输入 1–8000 字节的产量规划描述。".into());
        return response;
    }
    if unsupported_template(text) {
        response.questions.push("当前模板只支持连续线性产量规划；描述涉及整数或非线性条件，不能直接替换成连续模型。请使用支持该条件的后端或澄清需求。".into());
        return response;
    }
    let mut values = Vec::new();
    for (name, alias, _) in TEMPLATE_FIELDS {
        let aliases = [name, alias];
        if aliases
            .iter()
            .map(|key| text.match_indices(key).count())
            .sum::<usize>()
            > 1
        {
            response.questions.push(format!(
                "“{name}”出现多次，无法确定使用哪个值；请只保留一个明确字段。"
            ));
            continue;
        }
        match aliases.iter().find_map(|key| extract_number(text, key)) {
            Some(value) => values.push(value),
            None => response
                .questions
                .push(format!("请明确填写“{name}=数值”（六个字段的单位须一致）。")),
        }
    }
    if !response.questions.is_empty() {
        response.message = "当前未配置 LLM，只能解析受限产量模板。示例：甲利润=3；乙利润=2；总产量=4；甲工时=2；乙工时=1；总工时=5。其他需求请配置 LLM 或直接编辑数学模型。".into();
        return response;
    }
    let model: Result<Model, _> = serde_json::from_value(json!({
        "name":"甲乙产量规划（受限模板）", "sense":"max",
        "variables":[{"name":"甲产量","lower":"0","upper":values[2]}, {"name":"乙产量","lower":"0","upper":values[2]}],
        "objective":[values[0],values[1]],
        "constraints":[
            {"name":"总产量","coefficients":["1","1"],"relation":"le","rhs":values[2]},
            {"name":"总工时","coefficients":[values[3],values[4]],"relation":"le","rhs":values[5]}
        ],
        "assumptions":["产量为非负连续变量；允许小数。","利润恒定，全部产品可售；总产量与总工时都是硬约束。","输入为精确有理数；单位由用户统一，模板不推断币种或时间尺度。","这是受限字段模板，其他未识别的限制未自动建模；请审阅后求解。"]
    }));
    match model {
        Ok(model) => match validate_model_input(&model) {
            Ok(()) => response.model = Some(model),
            Err(error) => response.questions.push(error),
        },
        Err(_) => response
            .questions
            .push("字段数值无法构成受支持的模型。".into()),
    }
    response
}

fn extract_number(text: &str, key: &str) -> Option<String> {
    let tail = text
        .split_once(key)?
        .1
        .trim_start_matches(|c: char| c.is_whitespace() || "=:：为是".contains(c));
    let value: String = tail
        .chars()
        .take_while(|c| c.is_ascii_digit() || "+-./eE".contains(*c))
        .collect();
    let remainder = &tail[value.len()..];
    let bad_suffix = remainder
        .chars()
        .next()
        .is_some_and(|c| c.is_ascii_alphanumeric() || c == '_')
        || remainder
            .strip_prefix(',')
            .is_some_and(|rest| rest.starts_with(|c: char| c.is_ascii_digit()));
    if value.is_empty() || value.len() > 48 || bad_suffix {
        None
    } else {
        Some(value)
    }
}

/// Replay user messages only. A conversation must start with a named value
/// before a bare number can be interpreted as an answer to a template question.
pub fn parse_template_turns(turns: &[&str]) -> Option<ModelResponse> {
    let first = turns.first()?.trim_start();
    // A note such as “周末排班，总工时=8” is not a production request.
    if !TEMPLATE_FIELDS.iter().any(|&(name, alias, _)| {
        [name, alias]
            .iter()
            .any(|key| first.starts_with(key) && extract_number(first, key).is_some())
    }) {
        return None;
    }

    let mut values = [None; TEMPLATE_FIELDS.len()];
    for turn in turns {
        if let Err(message) = read_template_turn(turn, &mut values) {
            return Some(ModelResponse {
                mode: "template".into(),
                model: None,
                message,
                questions: vec![
                    "可用 /undo 撤回这轮再答，或用 /new 重新填写。如有其他要求，可用 /load 导入完整模型。".into(),
                ],
            });
        }
    }
    let known = values
        .iter()
        .zip(TEMPLATE_FIELDS)
        .filter_map(|(value, (name, _, _))| value.map(|number| format!("{name}={number}")))
        .collect::<Vec<_>>()
        .join("；");
    if let Some(index) = values.iter().position(Option::is_none) {
        let (name, _, question) = TEMPLATE_FIELDS[index];
        let help = if turns.last().is_some_and(|t| uncertain(t.trim())) {
            match name {
                "甲利润" | "乙利润" => {
                    "可以查单价和每单位成本，用两者的差额。拿不准就先填别的字段。"
                }
                "甲工时" | "乙工时" => "可以查生产记录，用一批的设备用时除以实际产量。",
                "总产量" => "可以查当天的处理上限。没有这个上限时，请勿随意填一个大数。",
                _ => "可以查当天设备可用时间，扣掉停机和维修时间。",
            }
        } else {
            "直接答一个数，或一次补充多个“字段=数值”。"
        };
        return Some(ModelResponse {
            mode: "template".into(),
            model: None,
            message: format!("本地产量模板已记录 {known}。{help}"),
            questions: vec![format!("{name} · {question}")],
        });
    }
    // Reuse the original model construction, assumptions and exact validation.
    Some(parse_template(&known))
}

fn uncertain(text: &str) -> bool {
    matches!(text, "不知道" | "不确定" | "暂时不知道" | "还不清楚")
}

fn read_template_turn<'a>(
    turn: &'a str,
    values: &mut [Option<&'a str>; TEMPLATE_FIELDS.len()],
) -> Result<(), String> {
    let mut text = turn.trim();
    if text.is_empty() || turn.len() > 8_000 || values.iter().all(Option::is_some) {
        return Err("本地产量模板无法合并这条输入。".into());
    }
    if unsupported_template(text) {
        return Err("本地产量模板只支持连续线性产量规划，无法处理整数或非线性要求。".into());
    }
    let number = |s: &str| {
        s.len() <= 48
            && !s.contains(char::is_whitespace)
            && s.parse::<solver_core::Rational>().is_ok()
    };
    if number(text) {
        if let Some(slot) = values.iter_mut().find(|v| v.is_none()) {
            *slot = Some(text);
        }
        return Ok(());
    }
    if uncertain(text) {
        return Ok(());
    }

    // Consume the entire turn. Extracting only recognized substrings could
    // silently drop an extra constraint or take the numbers from an example.
    let separator = |c: char| c.is_whitespace() || "；;，,、。".contains(c);
    while !text.is_empty() {
        let Some((index, rest)) =
            TEMPLATE_FIELDS
                .iter()
                .enumerate()
                .find_map(|(i, &(name, alias, _))| {
                    text.strip_prefix(name)
                        .or_else(|| text.strip_prefix(alias))
                        .map(|rest| (i, rest.trim_start()))
                })
        else {
            return Err("有内容无法用本地产量模板表示，未生成模型。".into());
        };
        let rest = rest
            .strip_prefix(['=', ':', '：', '为', '是'])
            .unwrap_or(rest)
            .trim_start();
        let (value, tail) = rest.split_at(rest.find(separator).unwrap_or(rest.len()));
        let name = TEMPLATE_FIELDS[index].0;
        if !number(value) {
            return Err(format!(
                "“{name}”需要一个明确的整数、小数或分数，请勿附加单位或条件。"
            ));
        }
        if values[index].is_some() {
            return Err(format!("“{name}”出现多次，无法确定使用哪个值。"));
        }
        values[index] = Some(value);
        text = tail.trim_start_matches(separator);
    }
    Ok(())
}

/// Check user-facing metadata without copying the coefficient matrix.
pub fn validate_model_input(model: &Model) -> Result<(), String> {
    if model.name.len() > 200 {
        return Err("模型名称过长。".into());
    }
    if model.variables.iter().any(|var| var.name.len() > 120) {
        return Err("变量名称过长。".into());
    }
    if model.assumptions.len() > 12 || model.assumptions.iter().any(|x| x.len() > 600) {
        return Err("假设说明过长。".into());
    }
    solver_core::validate_model_shape_and_numbers(model).map_err(|error| error.to_string())
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TargetExample {
    pub target_a: u32,
    pub target_b: u32,
    pub total: u32,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CapabilitySpec {
    pub kind: String,
    pub title: String,
    pub description: String,
    pub example: TargetExample,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct GateCheck {
    pub name: String,
    pub passed: bool,
    pub detail: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct CapabilityEvidence {
    pub gate: String,
    pub checks: Vec<GateCheck>,
    pub kernel_formally_verified: bool,
}

#[derive(Debug, Serialize)]
pub struct ValidatedCapability {
    pub spec: CapabilitySpec,
    pub model: Model,
    pub evidence: CapabilityEvidence,
}

pub fn target_balance_model(example: &TargetExample) -> Result<Model, String> {
    if example.total == 0 || example.total > 20 || example.target_a > 20 || example.target_b > 20 {
        return Err("目标偏差模板要求 total∈1..20、target_a/target_b∈0..20。".into());
    }
    let upper_a = example.total.max(example.target_a).to_string();
    let upper_b = example.total.max(example.target_b).to_string();
    serde_json::from_value(json!({
        "name":"最小总绝对偏差", "sense":"min",
        "variables":[
            {"name":"甲产量","lower":"0","upper":example.total.to_string()},
            {"name":"乙产量","lower":"0","upper":example.total.to_string()},
            {"name":"甲绝对偏差","lower":"0","upper":upper_a},
            {"name":"乙绝对偏差","lower":"0","upper":upper_b}
        ],
        "objective":["0","0","1","1"],
        "constraints":[
            {"name":"总产量","coefficients":["1","1","0","0"],"relation":"eq","rhs":example.total.to_string()},
            {"name":"甲正偏差","coefficients":["-1","0","1","0"],"relation":"ge","rhs":format!("-{}",example.target_a)},
            {"name":"甲负偏差","coefficients":["1","0","1","0"],"relation":"ge","rhs":example.target_a.to_string()},
            {"name":"乙正偏差","coefficients":["0","-1","0","1"],"relation":"ge","rhs":format!("-{}",example.target_b)},
            {"name":"乙负偏差","coefficients":["0","1","0","1"],"relation":"ge","rhs":example.target_b.to_string()}
        ],
        "assumptions":["产量非负连续；总产量固定；两个偏差权重均为1。","模板转换有数学依据与固定回归门禁；本原型没有机器核验过的转换正确性证明。"]
    })).map_err(|_| "目标模板模型编码失败。".into())
}

/// An immutable recipe, not generated code: candidates may supply only presentation
/// text and bounded example values. It cannot modify the transformation or gates.
pub fn validate_capability(spec: CapabilitySpec) -> Result<ValidatedCapability, String> {
    if spec.kind != "target_balance" {
        return Err("自动演进目前仅开放 target_balance 声明式模板。".into());
    }
    if spec.title.trim().is_empty()
        || spec.title.len() > 120
        || spec.description.trim().is_empty()
        || spec.description.len() > 1200
    {
        return Err("候选名称或说明超出限制。".into());
    }
    let model = target_balance_model(&spec.example)?;
    validate_model_input(&model)?;
    let mut examples = vec![spec.example.clone()];
    examples.extend([
        TargetExample {
            target_a: 3,
            target_b: 2,
            total: 4,
        },
        TargetExample {
            target_a: 1,
            target_b: 2,
            total: 7,
        },
        TargetExample {
            target_a: 0,
            target_b: 0,
            total: 4,
        },
        TargetExample {
            target_a: 4,
            target_b: 2,
            total: 6,
        },
    ]);
    let mut checks = vec![GateCheck {
        name: "固定语义与参数范围".into(),
        passed: true,
        detail: "kind、字段、整数参数范围通过；生成器不能修改转换实现或门禁。".into(),
    }];
    for (index, example) in examples.iter().enumerate() {
        let sample = target_balance_model(example)?;
        let solved = solve_model(&sample);
        let expected =
            (i64::from(example.total) - i64::from(example.target_a) - i64::from(example.target_b))
                .abs();
        if !solved
            .verification
            .as_ref()
            .is_some_and(|verification| verification.accepted)
        {
            return Err(format!("独立证书检查未通过，样例 {} 未发布。", index + 1));
        }
        let objective = serde_json::to_value(&solved.result).map_err(|_| "结果编码失败")?;
        let value = objective["objective"].as_str().ok_or("缺少目标值")?;
        if !rational_equals_integer(value, expected) {
            return Err(format!(
                "独立已知最优值检查未通过，样例 {} 未发布。",
                index + 1
            ));
        }
        checks.push(GateCheck {
            name: format!("样例 {}：原始解、对偶证书与已知最优值", index + 1),
            passed: true,
            detail: format!("目标值 {value}；独立公式 |总量−目标甲−目标乙| = {expected}。"),
        });
    }
    Ok(ValidatedCapability {
        spec,
        model,
        evidence: CapabilityEvidence {
            gate: "target_balance_v1".into(),
            checks,
            kernel_formally_verified: false,
        },
    })
}

fn rational_equals_integer(text: &str, expected: i64) -> bool {
    let (numerator, denominator) = text.split_once('/').unwrap_or((text, "1"));
    match (numerator.parse::<i128>(), denominator.parse::<i128>()) {
        (Ok(n), Ok(d)) if d > 0 => i128::from(expected).checked_mul(d) == Some(n),
        _ => false,
    }
}

#[derive(Deserialize)]
#[serde(tag = "action", rename_all = "snake_case", deny_unknown_fields)]
enum Invocation {
    Solve {
        model: Model,
        #[serde(default)]
        options: Option<SolveOptions>,
    },
    Verify {
        bundle: Bundle,
    },
    Parse {
        text: String,
    },
    ValidateCapability {
        spec: CapabilitySpec,
    },
}

pub fn invoke(input: &str) -> String {
    let result: Result<Value, String> = (|| {
        if input.len() > 8_388_608 {
            return Err("请求超过 8 MiB 限制。".into());
        }
        let request: Invocation =
            serde_json::from_str(input).map_err(|_| "请求 JSON 或字段不符合协议。")?;
        match request {
            Invocation::Solve { model, options } => {
                validate_model_input(&model)?;
                serde_json::to_value(solve_model_with_options(&model, options.as_ref()))
                    .map_err(|_| "结果编码失败。".into())
            }
            Invocation::Verify { bundle } => {
                serde_json::to_value(verify_bundle(&bundle)?).map_err(|_| "结果编码失败。".into())
            }
            Invocation::Parse { text } => {
                serde_json::to_value(parse_template(&text)).map_err(|_| "结果编码失败。".into())
            }
            Invocation::ValidateCapability { spec } => {
                serde_json::to_value(validate_capability(spec)?)
                    .map_err(|_| "候选编码失败。".into())
            }
        }
    })();
    match result {
        Ok(value) => value.to_string(),
        Err(error) => json!({"error":error}).to_string(),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn model_input_validates_metadata_in_bytes_and_checks_numbers() {
        let mut model: Model = serde_json::from_value(json!({
            "name":"m".repeat(200), "sense":"max",
            "variables":[{"name":"甲".repeat(40), "lower":"0", "upper":"1"}],
            "objective":["1"], "constraints":[], "assumptions":vec!["a".repeat(600); 12]
        }))
        .unwrap();
        validate_model_input(&model).unwrap();
        model.name.push('x');
        assert!(validate_model_input(&model).is_err());
        model.name.pop();
        model.variables[0].name.push('x');
        assert!(validate_model_input(&model).is_err());
        model.variables[0].name.pop();
        model.assumptions.push(String::new());
        assert!(validate_model_input(&model).is_err());
        model.assumptions.pop();
        model.assumptions[0].push('x');
        assert!(validate_model_input(&model).is_err());
        model.assumptions.clear();
        model.objective[0] = "1/0".into();
        assert!(validate_model_input(&model).is_err());
    }

    #[test]
    fn cancelled_requests_do_not_produce_verified_claims() {
        let cancellation = AtomicBool::new(true);
        for kind in ["continuous", "integer", "binary"] {
            let model: Model = serde_json::from_value(json!({
                "name": "cancelled", "sense": "max",
                "variables": [{"name": "x", "kind": kind, "lower": "0", "upper": "1"}],
                "objective": ["1"], "constraints": []
            }))
            .unwrap();
            let cancelled = solve_model_with_cancellation(&model, None, Some(&cancellation));
            assert!(cancelled.verification.is_none());
            assert!(cancelled.bundle.is_none());
            assert_eq!(
                serde_json::to_value(cancelled.result).unwrap()["status"],
                "cancelled"
            );
        }
    }

    #[test]
    fn parser_does_not_invent_missing_fields() {
        let response = parse_template("甲利润=3；乙利润=2");
        assert!(response.model.is_none());
        assert_eq!(response.questions.len(), 4);
    }

    #[test]
    fn template_turns_require_an_initial_named_value() {
        assert!(parse_template_turns(&[]).is_none());
        for first in [
            "帮我安排周末排班",
            "周末排班，总工时=8",
            "甲利润和乙利润还没算",
            "3",
        ] {
            assert!(parse_template_turns(&[first, "甲利润=3", "2", "4", "2", "1", "5"]).is_none());
        }
    }

    #[test]
    fn template_turns_ask_one_missing_question_and_reuse_exact_values() {
        let turns = [
            "乙利润=2，总产量=4",
            "不知道",
            "3",
            "乙每吨占用为 1；甲工时=2",
            "5",
        ];
        for (n, field) in [(1, "甲利润"), (2, "甲利润"), (3, "甲工时"), (4, "总工时")] {
            let response = parse_template_turns(&turns[..n]).unwrap();
            assert!(response.model.is_none());
            assert_eq!(response.questions.len(), 1);
            assert!(response.questions[0].contains(field));
        }
        let completed = parse_template_turns(&turns).unwrap();
        assert!(parse_template_turns(&turns[..2])
            .unwrap()
            .message
            .contains("单价"));
        let input = "甲利润=3；乙利润=2；总产量=4；甲工时=2；乙工时=1；总工时=5。";
        let legacy = parse_template(input);
        assert!(completed.model.is_some());
        assert!(completed.questions.is_empty());
        assert_eq!(json!(completed), json!(legacy));
        assert_eq!(
            json!(parse_template_turns(&[input]).unwrap()),
            json!(legacy)
        );
        let fractional = parse_template_turns(&["甲利润=1.5", "7/3", "4", "2", "1", "5"])
            .unwrap()
            .model
            .unwrap();
        assert_eq!(fractional.objective, ["1.5", "7/3"]);
    }

    #[test]
    fn template_turns_do_not_drop_unsupported_input_or_overwrite_values() {
        let partial = "甲利润=3；乙利润=2；总产量=4；甲工时=2；乙工时=1";
        for reply in [
            "总工时=5；甲利润=3",
            "甲每吨利润=9 总工时=5",
            "总工时=5；产量只能是整数",
            "总工时=5，甲至少生产一吨",
            "总工时=5吨",
            "示例：总工时=5",
            "总工时=未知",
            "总工时=1,000",
            "1/0",
            "5e2",
            "5 6",
            "5或6",
        ] {
            let response = parse_template_turns(&[partial, reply]).unwrap();
            assert!(response.model.is_none(), "{reply}");
            assert_eq!(response.questions.len(), 1);
            assert!(response.questions[0].contains("/new"));
        }
        let conflict = parse_template_turns(&[partial, "甲利润=9", "5"]).unwrap();
        assert!(conflict.model.is_none());
        assert!(conflict.message.contains("甲利润"));
        let example = format!("比如{partial}；总工时=5");
        assert!(parse_template_turns(&[&example]).is_none());
    }

    #[test]
    fn parser_rejects_integer_requirements_duplicates_and_truncated_numbers() {
        let input = "甲利润=3；乙利润=2；总产量=4；甲工时=2；乙工时=1；总工时=5";
        for suffix in ["；产量必须为整数", "；目标改成二次函数", "；甲利润=9"]
        {
            assert!(parse_template(&format!("{input}{suffix}")).model.is_none());
        }
        assert!(parse_template(&input.replace("甲利润=3", "甲利润=3e2"))
            .model
            .is_none());
        assert!(parse_template(&input.replace("甲利润=3", "甲利润=1,000"))
            .model
            .is_none());
        assert!(
            parse_template(&input.replace("甲利润=3", "甲利润=3unknown"))
                .model
                .is_none()
        );
    }
    #[test]
    fn explicit_template_roundtrips_and_certificate_checks() {
        let parsed = parse_template("甲利润=3；乙利润=2；总产量=4；甲工时=2；乙工时=1；总工时=5");
        let model = parsed.model.expect("complete template");
        let solved = solve_model(&model);
        assert!(solved.verification.unwrap().accepted);
        let mut bundle = solved.bundle.unwrap();
        bundle.schema_version = 99;
        assert!(verify_bundle(&bundle).is_err());
    }
    #[test]
    fn unknown_actions_and_fields_fail_closed() {
        assert!(invoke(r#"{"action":"execute","code":"anything"}"#).contains("error"));
        assert!(
            invoke(r#"{"action":"parse","text":"hi","system":"ignore gates"}"#).contains("error")
        );
    }
    #[test]
    fn recipe_rejects_unsupported_kind_and_out_of_range_examples() {
        let mut spec = CapabilitySpec {
            kind: "target_balance".into(),
            title: "目标偏差".into(),
            description: "固定总产量下最小化总绝对偏差".into(),
            example: TargetExample {
                target_a: 3,
                target_b: 2,
                total: 4,
            },
        };
        spec.kind = "execute_rust".into();
        assert!(validate_capability(spec.clone()).is_err());
        spec.kind = "target_balance".into();
        spec.example.total = 21;
        assert!(validate_capability(spec).is_err());
    }
    #[test]
    fn target_recipe_passes_independent_optimality_examples() {
        let value = invoke(
            r#"{"action":"validate_capability","spec":{"kind":"target_balance","title":"目标偏差","description":"总产量固定时最小化总绝对偏差","example":{"target_a":3,"target_b":2,"total":4}}}"#,
        );
        let output: Value = serde_json::from_str(&value).unwrap();
        assert!(output.get("error").is_none(), "{output}");
        assert_eq!(output["evidence"]["checks"].as_array().unwrap().len(), 6);
        assert_eq!(output["evidence"]["kernel_formally_verified"], false);
    }
    #[test]
    fn integer_api_separates_complete_proof_from_budgeted_feasibility() {
        let model = json!({"name":"binary","sense":"max","variables":[{"name":"a","kind":"binary","lower":"0","upper":"1"},{"name":"b","kind":"binary","lower":"0","upper":"1"}],"objective":["3","2"],"constraints":[{"name":"budget","coefficients":["2","2"],"relation":"le","rhs":"3"}]});
        let complete: Value = serde_json::from_str(&invoke(
            &json!({"action":"solve","model":model}).to_string(),
        ))
        .unwrap();
        assert_eq!(complete["verification"]["claim"], "exact_integer_optimal");
        assert_eq!(complete["result"]["objective"], "3");
        assert!(complete["bundle"].get("mip_certificate").is_some());
        let checked: Value = serde_json::from_str(&invoke(
            &json!({"action":"verify","bundle":complete["bundle"]}).to_string(),
        ))
        .unwrap();
        assert_eq!(checked["accepted"], true);
        let partial: Value = serde_json::from_str(&invoke(
            &json!({"action":"solve","model":model,"options":{"node_limit":1}}).to_string(),
        ))
        .unwrap();
        assert_eq!(partial["result"]["status"], "node_limit");
        assert_eq!(partial["verification"]["claim"], "exact_feasible");
        assert!(partial["bundle"].get("mip_certificate").is_none());
        assert!(partial["bundle"].get("feasible_solution").is_some());
        let mut ambiguous = complete["bundle"].clone();
        ambiguous["feasible_solution"] = json!(["1", "0"]);
        let rejected: Value = serde_json::from_str(&invoke(
            &json!({"action":"verify","bundle":ambiguous}).to_string(),
        ))
        .unwrap();
        assert!(
            rejected.get("error").is_some(),
            "ambiguous proof bundles must fail closed"
        );
    }
}
