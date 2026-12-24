//! Multi-family model generation and validation.
use super::{
    validate_history, validate_text, ModelingMessage, ModelingService, MODEL_CONTEXT_SYSTEM,
};
use prototype_api::optimization::{validate_problem, PlanningResponse, Problem};
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};

const SYSTEM: &str = r#"你帮人把拿不准的现实决定说清楚，再建立可审阅的优化模型。只输出符合 schema 的 JSON，不执行代码，不求解。

对话方式
- 可以从一句抱怨、一个困境或一张表开始。先弄清用户能做什么决定，以及怎样才算更好。不要让用户先学变量、目标函数、算法或数学符号。
- 信息不足时 model=null。message 用一两句日常语言复述已确认的重点，说明下一件事为什么重要。questions 只放一个最有用、现在就能回答的问题。不要在 message 另列问题，也不要把一串问题塞进一句话。
- 优先澄清会改变选择的歧义。像“合理”“公平”“尽量好”要结合场景问取舍。可给两三个具体选项，允许其他答案。例如用户说周末排班不合理，可问“你最想先解决忙时缺人、有人加班太多，还是别的问题？”不能把例子当成需求。
- 区分绝对不能违反的限制和可以权衡的偏好。多个目标先弄清先后或取舍，不自定权重。按需确认时间范围、单位、可选项、能否拆分、容量和必要数字。可请用户直接贴现成记录，别反复问已经说清的事。
- 数量的含义影响哪些方案可选。用户只说“每班需要两人”，没有明确上下限时，先问“多排一个人可以吗，还是必须刚好两人？”不要自行选用至少、至多或恰好，也不要只在模型说明里提示这个猜测。若用户已明确回答了某个关于上下限的问题，沿用答案。
- 用户说不知道时，换成可以观察的具体问题，或建议查哪条记录。估算和替代标准须经用户明确同意。只有用户明确提供或可由已知条件严格推出的信息才能进模型。历史中助手的示例、建议和用户的沉默都不算确认。
- 用户补充或纠正数据时沿用其余条件。信息充分就直接给完整模型，questions=[]，用 message 说清要决定什么、按什么标准比较、哪些条件不能破，提醒审阅关键解释。不要声称已求解或已证明。

建模范围
数值用精确十进制或有理数字符串。变量需要有限上下界，不能为凑模型凭空设界。未知单位填空字符串。忠实保留整数、二元、连续等要求。连续线性模型至多1024变量、2048约束，含整数或二元变量的线性模型至多64变量、128约束。还支持下列 kind。
quadratic 为对称 Q 的 1/2*x^T Q x+c^T x，c 是 linear.objective，至多8变量，约束线性。
polynomial 为有界多项式目标和约束，至多8变量、64约束，每式128项，合计1024项，总次数8。每项为 coefficient 乘各变量按 powers 指定的非负整数次幂。
combinatorial 支持0/1背包（至多64物品）、矩形指派（每人恰好一个任务，每任务至多一人，至多8×8）、旅行商（2至7城市有向完整矩阵，8至150城市须为对称非负整数距离字符串且对角为0）。
vehicle_routing 为同容量、从仓库出发并回到仓库、每位客户恰好访问一次的车辆路径。1至256个客户，编号从1开始，仓库为0且需求为0。此类用 JSON 整数填写 capacity、含仓库的 demands 和对称非负零对角 distances 矩阵。用户给了客户名字时按编号顺序填 customers（不含仓库），否则为 null。有车辆数上限时填 vehicles，否则为 null。有到达时间要求时填 windows，每站一对 [最早开始服务, 最晚开始服务]，首项是仓库的最早出发和最晚返回，早到可以等待，每辆车至多走一趟；否则为 null。service 是每站停留时间，首项为0，只能与 windows 一起用，否则为 null。有 windows 时 distances 必须是行驶时间，全部时间用同一起点和同一单位的整数，目标是总行驶时间；用户只给了公里数时要问车速或行驶时间，目标是总公里数而另有不成比例的行驶时间时说明不支持。车辆是否要回仓库没说清时先问。不支持不同容量、取送货、不返回仓库和非对称距离，不可忽略这些条件。
不支持任意锥规划、半正定规划、超越函数、随机规划和无界变量。超出能力时说明具体障碍，询问是否接受一项明确的简化，不得直接近似、替换或删条件。"#;

#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlanningInput {
    pub text: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub context: Option<PlanningContext>,
}
#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlanningContext {
    pub history: Vec<ModelingMessage>,
    #[serde(deserialize_with = "required_model")]
    pub current_model: Option<Problem>,
}
fn required_model<'de, D: serde::Deserializer<'de>>(d: D) -> Result<Option<Problem>, D::Error> {
    Option::<Problem>::deserialize(d)
}

impl ModelingService {
    pub async fn plan(&self, input: PlanningInput) -> Result<PlanningResponse, String> {
        validate_text(&input.text)?;
        if let Some(context) = &input.context {
            validate_history(&context.history)?;
            if let Some(problem) = &context.current_model {
                validate_problem(problem)?;
            }
        }
        if !self.provider.configured() {
            return Ok(super::guidance::local_plan(&input));
        }
        let user = serde_json::to_string(&input).map_err(|e| e.to_string())?;
        let value = self
            .provider
            .generate_json(
                &format!("{SYSTEM}\n{MODEL_CONTEXT_SYSTEM}"),
                &user,
                &planning_schema(),
            )
            .await?;
        validate_draft(value)
    }
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Draft {
    #[serde(deserialize_with = "required_model")]
    model: Option<Problem>,
    questions: Vec<String>,
    message: String,
}
fn validate_draft(value: Value) -> Result<PlanningResponse, String> {
    let mut draft: Draft =
        serde_json::from_value(value).map_err(|e| format!("模型 JSON 不符合支持的格式：{e}"))?;
    if draft.questions.len() > 8
        || draft.questions.iter().any(|q| q.len() > 600)
        || draft.message.len() > 1600
    {
        return Err("建模说明超过大小限制".into());
    }
    if let Some(problem) = &draft.model {
        validate_problem(problem)?;
        if !draft.questions.is_empty() {
            return Err("需先澄清问题再生成模型".into());
        }
    } else if draft.questions.is_empty() || draft.questions.iter().any(|q| q.trim().is_empty()) {
        return Err("缺少模型与澄清问题".into());
    }
    // Some JSON-only providers don't enforce the schema. Ask one question,
    // then reconsider what is still missing in light of the user's answer.
    draft.questions.truncate(1);
    Ok(PlanningResponse {
        mode: "llm".into(),
        model: draft.model,
        questions: draft.questions,
        message: draft.message,
    })
}

fn object(properties: Value) -> Value {
    let required: Vec<_> = properties.as_object().unwrap().keys().cloned().collect();
    json!({
        "type": "object",
        "additionalProperties": false,
        "required": required,
        "properties": properties
    })
}

fn array(items: Value) -> Value {
    json!({"type":"array","items":items})
}

fn tagged(kind: &str, model: Value) -> Value {
    object(json!({"kind":{"type":"string","enum":[kind]},"model":model}))
}

fn variable_schema() -> Value {
    let string = json!({"type":"string"});
    object(json!({
        "name": string,
        "lower": string,
        "upper": string,
        "unit": string,
        "kind": {"type":"string","enum":["continuous","integer","binary"]}
    }))
}

pub(super) fn linear_schema() -> Value {
    let string = json!({"type":"string"});
    let strings = array(string.clone());
    let constraint = object(json!({
        "name": string,
        "coefficients": strings,
        "relation": {"type":"string","enum":["le","ge","eq"]},
        "rhs": string
    }));
    object(json!({
        "name": string,
        "sense": {"type":"string","enum":["max","min"]},
        "variables": array(variable_schema()),
        "objective": strings,
        "constraints": array(constraint),
        "objective_unit": string,
        "assumptions": strings
    }))
}

fn planning_schema() -> Value {
    let linear = linear_schema();
    let string = json!({"type":"string"});
    let strings = array(string.clone());
    let matrix = array(strings.clone());
    let quadratic = object(json!({"linear": linear, "quadratic": matrix}));

    let polynomial = array(object(json!({
        "coefficient": string,
        "powers": array(json!({"type":"integer","minimum":0,"maximum":8}))
    })));
    let constraint = object(json!({
        "name": string,
        "polynomial": polynomial,
        "relation": {"type":"string","enum":["le","ge","eq"]},
        "rhs": string
    }));
    let nonlinear = object(json!({
        "name": string,
        "sense": {"type":"string","enum":["min","max"]},
        "variables": array(variable_schema()),
        "objective": polynomial,
        "constraints": array(constraint)
    }));

    let item = object(json!({"name":string,"value":string,"weight":string}));
    let knapsack = object(json!({
        "type": {"type":"string","enum":["knapsack"]},
        "name": string, "items": array(item), "capacity": string
    }));
    let assignment = object(json!({
        "type": {"type":"string","enum":["assignment"]},
        "name": string, "workers": strings, "jobs": strings, "costs": matrix
    }));
    let tsp = object(json!({
        "type": {"type":"string","enum":["traveling_salesperson"]},
        "name": string, "cities": strings, "distances": matrix
    }));
    let integers = array(json!({"type":"integer"}));
    let vehicle = object(json!({
        "type":{"type":"string","enum":["vehicle_routing"]},
        "name":string,"capacity":{"type":"integer"},"demands":integers,"distances":array(integers.clone()),
        "customers":{"anyOf":[strings.clone(),{"type":"null"}]},
        "vehicles":{"type":["integer","null"]},
        "windows":{"anyOf":[array(integers.clone()),{"type":"null"}]},
        "service":{"anyOf":[integers.clone(),{"type":"null"}]}
    }));
    let combinatorial = json!({"anyOf": [knapsack, assignment, tsp, vehicle]});
    object(json!({
        "model": {"anyOf": [
            linear,
            tagged("quadratic", quadratic),
            tagged("polynomial", nonlinear),
            tagged("combinatorial", combinatorial),
            {"type":"null"}
        ]},
        "questions": {"type":"array", "items":string, "maxItems":1},
        "message": string
    }))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn clarifications_require_explicit_null_and_a_real_question() {
        let valid = json!({"model":null, "questions":["需要多少工时？"], "message":"请补充约束"});
        assert!(validate_draft(valid.clone()).unwrap().model.is_none());
        let mut missing = valid;
        missing.as_object_mut().unwrap().remove("model");
        assert!(validate_draft(missing).is_err());
        assert!(validate_draft(json!({"model":null,"questions":["  "],"message":""})).is_err());
    }

    #[test]
    fn ask_only_the_next_question_when_the_provider_returns_a_checklist() {
        let response = validate_draft(json!({
            "model": null,
            "message": "先弄清你想改善的地方。",
            "questions": ["哪个时段最容易缺人？", "谁能来？", "每人每小时多少钱？"]
        }))
        .unwrap();
        assert_eq!(response.questions, ["哪个时段最容易缺人？"]);
        assert_eq!(planning_schema()["properties"]["questions"]["maxItems"], 1);
        let model: Value =
            serde_json::from_str(include_str!("../../../examples/production.json")).unwrap();
        assert!(validate_draft(
            json!({"model":model, "message":"待确认", "questions":["总量是多少？"]})
        )
        .is_err());
    }

    #[test]
    fn nonlinear_drafts_are_validated_without_silently_linearizing() {
        let problem: Value =
            serde_json::from_str(include_str!("../../../examples/nonconvex.json")).unwrap();
        let response =
            validate_draft(json!({"model":problem,"questions":[],"message":"quartic"})).unwrap();
        assert_eq!(response.model.unwrap().family(), "bounded_polynomial");
        let mut invalid = problem;
        invalid["model"]["objective"][0]["powers"] = json!([99]);
        assert!(validate_draft(json!({"model":invalid,"questions":[],"message":"bad"})).is_err());
        assert!(validate_draft(json!({"model":null,"questions":[],"message":""})).is_err());
    }
    #[tokio::test]
    async fn provider_receives_extended_current_model_and_supported_schema() {
        let problem: Value =
            serde_json::from_str(include_str!("../../../examples/quadratic.json")).unwrap();
        let (service, calls, prompts) = super::super::tests::modeling_service_fixture(
            Some(json!({"model":problem,"questions":[],"message":"QP"})),
            None,
        );
        let response = service
            .plan(PlanningInput {
                text: "保持模型".into(),
                context: Some(PlanningContext {
                    history: vec![],
                    current_model: Some(serde_json::from_value(problem.clone()).unwrap()),
                }),
            })
            .await
            .unwrap();
        assert_eq!(response.model.unwrap().family(), "quadratic");
        assert_eq!(calls.load(std::sync::atomic::Ordering::Relaxed), 1);
        let prompts = prompts.lock().unwrap();
        let input: Value = serde_json::from_str(prompts[0]["user"].as_str().unwrap()).unwrap();
        assert_eq!(input["context"]["current_model"], problem);
        let variants = &prompts[0]["schema"]["properties"]["model"]["anyOf"];
        let linear = &variants[0];
        assert_eq!(
            linear["properties"]["variables"]["items"]["properties"]["kind"]["enum"],
            json!(["continuous", "integer", "binary"])
        );
        assert_eq!(
            &variants[1]["properties"]["model"]["properties"]["linear"],
            linear
        );
        assert_eq!(
            variants[2]["properties"]["model"]["properties"]["variables"],
            linear["properties"]["variables"]
        );
    }
}
