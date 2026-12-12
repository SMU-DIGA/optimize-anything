//! Offline prompts collect the user's own words. Only the explicit production
//! template can turn these inputs into a model without a provider.
use super::{ModelingMessage, ModelingRole, PlanningInput};
use prototype_api::optimization::{PlanningResponse, Problem};

pub(super) fn local_plan(input: &PlanningInput) -> PlanningResponse {
    let context = input.context.as_ref();
    if context.is_some_and(|c| c.current_model.is_some()) {
        return notes(
            "本地模式已记下修改，上一版模型保持不变。可用 /save 保存，配置建模提供方后载入并继续，或用 /undo 撤回修改。",
            None,
        );
    }
    let history = context.map_or(&[][..], |c| c.history.as_slice());
    let mut turns: Vec<&str> = history
        .iter()
        .filter(|m| m.role == ModelingRole::User)
        .map(|m| m.content.as_str())
        .collect();
    turns.push(&input.text);
    if let Some(parsed) = prototype_api::parse_template_turns(&turns)
        .filter(|_| matches_template_questions(history, &turns))
    {
        return PlanningResponse {
            mode: parsed.mode,
            model: parsed.model.map(Problem::from),
            questions: parsed.questions,
            message: parsed.message,
        };
    }

    let scheduling = turns[0].contains("排班");
    let question = match turns.len() {
        1 if scheduling => "你最想先解决忙时缺人、有人加班太多，还是别的问题？",
        1 => "如果只能改善一件事，你最想改变什么？比如少花钱、节省时间，或减少浪费。",
        2 if scheduling => "排班时有哪些规定一定要遵守？比如某人哪天不能来，或每班至少几个人。",
        2 => "哪些条件一定要满足？比如预算不能超、必须按时交付，或有些选项不能同时选。",
        3 if scheduling => "哪些人和班次可以调整？可以直接贴现有排班表。",
        3 => "你可以调整哪些安排？可以直接贴一份选项清单，或说说现在的做法。",
        4 => "手边有哪些能用来比较方案的数字？有单位就一起写，缺的可以说不确定。",
        _ => return notes(
            "需求已记在本地，尚未生成数学模型。用 /guide 查看原话，或直接补充和纠正。\n用 /save session.json 保存后，可配置建模提供方并通过 --load session.json 继续对话。",
            None,
        ),
    };
    let message = if turns.len() == 1 {
        "先在本地整理需求，每次只聊一件事。不确定可以直接说，用 /guide 随时回看。"
    } else {
        "已记下。"
    };
    notes(message, Some(question))
}

// A session may have been saved with another provider. A bare "5" must not
// become a time limit if the preceding question actually asked for a budget.
fn matches_template_questions(history: &[ModelingMessage], turns: &[&str]) -> bool {
    let (pairs, remainder) = history.as_chunks::<2>();
    remainder.is_empty()
        && pairs.len() + 1 == turns.len()
        && pairs.iter().enumerate().all(|(index, [user, assistant])| {
            user.role == ModelingRole::User
                && assistant.role == ModelingRole::Assistant
                && prototype_api::parse_template_turns(&turns[..=index]).is_some_and(|prompt| {
                    prompt.questions.first().is_some_and(|question| {
                        assistant.content.lines().last() == Some(question.as_str())
                    })
                })
        })
}

fn notes(message: &str, question: Option<&str>) -> PlanningResponse {
    PlanningResponse {
        mode: "guide".into(),
        model: None,
        message: message.into(),
        questions: question.into_iter().map(str::to_owned).collect(),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::PlanningContext;

    #[test]
    fn a_short_answer_is_bound_to_the_question_actually_asked() {
        let input = PlanningInput {
            text: "5".into(),
            context: Some(PlanningContext {
                current_model: None,
                history: vec![
                    ModelingMessage {
                        role: ModelingRole::User,
                        content: "甲利润=3；乙利润=2；总产量=4；甲工时=2；乙工时=1".into(),
                    },
                    ModelingMessage {
                        role: ModelingRole::Assistant,
                        content: "预算是多少？".into(),
                    },
                ],
            }),
        };
        let result = local_plan(&input);
        assert!(result.model.is_none());
        assert_eq!(result.mode, "guide");
    }
}
