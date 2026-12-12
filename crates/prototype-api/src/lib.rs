//! Shared native/WASM boundary. Generated text is data, never executable code.
pub mod optimization;
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
pub use solver_checker::CertificateBundle as Bundle;
use solver_checker::{
    has_discrete, verify, verify_feasible, verify_infeasibility, verify_mip, Verification,
};
use solver_core::{
    solve_lp_with_limit_and_cancellation, Model, SolveResult, DEFAULT_LP_ITERATIONS,
    MAX_CONSTRAINTS, MAX_VARIABLES,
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
    let lowered = text.to_lowercase();
    if [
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
    {
        response.questions.push("当前模板只支持连续线性产量规划；描述涉及整数或非线性条件，不能直接替换成连续模型。请使用支持该条件的后端或澄清需求。".into());
        return response;
    }
    let fields: [(&str, &[&str]); 6] = [
        ("甲利润", &["甲每吨利润", "甲利润"]),
        ("乙利润", &["乙每吨利润", "乙利润"]),
        ("总产量", &["总产量", "每天最多处理"]),
        ("甲工时", &["甲每吨占用", "甲工时"]),
        ("乙工时", &["乙每吨占用", "乙工时"]),
        ("总工时", &["设备最多运行", "总工时"]),
    ];
    let mut values = Vec::new();
    for (name, aliases) in fields {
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

/// Schema/size checks precede core validation to constrain generated model inputs.
pub fn validate_model_input(model: &Model) -> Result<(), String> {
    let value = serde_json::to_value(model).map_err(|_| "模型编码失败")?;
    let variables = value["variables"].as_array().ok_or("缺少变量")?;
    if variables.is_empty() || variables.len() > MAX_VARIABLES {
        return Err(format!(
            "当前后端支持 1–{MAX_VARIABLES} 个连续、整数或二元变量。"
        ));
    }
    let constraints = value["constraints"].as_array().ok_or("缺少约束")?;
    if constraints.len() > MAX_CONSTRAINTS {
        return Err(format!("当前后端最多支持 {MAX_CONSTRAINTS} 条显式约束。"));
    }
    if value["name"].as_str().unwrap_or("").len() > 200 {
        return Err("模型名称过长。".into());
    }
    for var in variables {
        if var["name"].as_str().unwrap_or("").len() > 120 {
            return Err("变量名称过长。".into());
        }
    }
    if let Some(items) = value["assumptions"].as_array() {
        if items.len() > 12 || items.iter().any(|x| x.as_str().unwrap_or("").len() > 600) {
            return Err("假设说明过长。".into());
        }
    }
    // Core is the authority on exact arithmetic and supported linear semantics.
    solver_core::validate_model(model)
        .map(|_| ())
        .map_err(|error| error.to_string())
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
