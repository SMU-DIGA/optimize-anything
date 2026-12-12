use prototype_api::optimization::{
    validate_problem, OptimizationResult, PlanningResponse, Problem,
};
use prototype_server::{
    validate_history, validate_text, ModelingMessage, ModelingRole, PlanningContext, PlanningInput,
    MODEL_HISTORY_BYTES_LIMIT, MODEL_HISTORY_LIMIT, MODEL_TEXT_LIMIT,
};
use serde::{Deserialize, Serialize};

#[derive(Clone, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Revision {
    pub model: Problem,
    pub history: Vec<ModelingMessage>,
}

#[derive(Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Session {
    pub schema_version: u32,
    pub history: Vec<ModelingMessage>,
    pub model: Option<Problem>,
    pub revisions: Vec<Revision>,
    pub pending: bool,
    #[serde(skip)]
    pub result: Option<OptimizationResult>,
}

impl Default for Session {
    fn default() -> Self {
        Self {
            schema_version: 1,
            history: Vec::new(),
            model: None,
            revisions: Vec::new(),
            pending: false,
            result: None,
        }
    }
}

impl Session {
    pub fn from_model(model: impl Into<Problem>) -> Result<Self, String> {
        let model = model.into();
        validate_problem(&model)?;
        let mut session = Self::default();
        session.commit(model);
        Ok(session)
    }

    pub fn validate(&self) -> Result<(), String> {
        if self.schema_version != 1 || self.revisions.len() > 20 {
            return Err("不支持的会话版本或版本数量超过 20。".into());
        }
        validate_history(&self.history)?;
        if let Some(model) = &self.model {
            validate_problem(model)?;
        }
        for revision in &self.revisions {
            validate_problem(&revision.model)?;
            validate_history(&revision.history)?;
        }
        Ok(())
    }

    fn planning_input(
        &self,
        text: &str,
        history: &[ModelingMessage],
    ) -> Result<PlanningInput, String> {
        validate_text(text)?;
        // Leave room for both this request and the assistant's response. Never
        // silently discard unresolved requirements to fit the provider budget.
        let history_bytes = history.iter().map(|m| m.content.len()).sum::<usize>();
        if history.len() + 2 > MODEL_HISTORY_LIMIT
            || history_bytes + text.len() + MODEL_TEXT_LIMIT > MODEL_HISTORY_BYTES_LIMIT
        {
            return Err("本轮会话已达到上下文预算。请 /save 保存，使用 /new 开始新问题。".into());
        }
        let context = if history.is_empty() && self.model.is_none() {
            None
        } else {
            Some(PlanningContext {
                history: history.to_vec(),
                current_model: self.model.clone(),
            })
        };
        Ok(PlanningInput {
            text: text.into(),
            context,
        })
    }

    pub fn begin(&mut self, text: String) -> Result<PlanningInput, String> {
        let input = self.planning_input(&text, &self.history)?;
        self.history.push(ModelingMessage {
            role: ModelingRole::User,
            content: text,
        });
        self.pending = true;
        self.result = None;
        Ok(input)
    }

    /// A clarification also leaves the session pending, but ends with an
    /// assistant message. Only an unanswered user turn can be retried.
    pub fn unanswered_turn(&self) -> Option<(&str, &[ModelingMessage])> {
        let (last, history) = self.history.split_last()?;
        (self.pending && last.role == ModelingRole::User)
            .then_some((last.content.as_str(), history))
    }

    pub fn retry(&self) -> Result<PlanningInput, String> {
        let (text, history) = self
            .unanswered_turn()
            .ok_or("没有待重试的失败请求，请直接补充需求。")?;
        self.planning_input(text, history)
    }

    pub fn guide(&self) -> String {
        if self.history.is_empty() {
            return if self.model.is_some() {
                "这个方案哪里不合适？可以先说一处想改的地方，比如「周末不能加班」。"
            } else {
                "你现在拿不准的是哪件事？\n比如「周末店里排班总是忙不过来」。先用自己的话说，数字和细节可以后补。"
            }.into();
        }
        // Pair short answers with their actual question. Never reinterpret
        // examples or options suggested by the assistant as user statements.
        let mut lines = vec!["需求回顾 · 按你说的顺序记录，修改以最新说明为准".to_string()];
        let mut question = None;
        for message in &self.history {
            match message.role {
                ModelingRole::User => {
                    if let Some(prompt) = question.take() {
                        lines.push(format!("问  {prompt}"));
                    }
                    lines.push(format!("你  {}", message.content));
                }
                ModelingRole::Assistant => {
                    question = message
                        .content
                        .lines()
                        .last()
                        .filter(|line| line.contains(['？', '?']));
                }
            }
        }
        if self.unanswered_turn().is_some() {
            lines.push("上次请求未完成，用 /retry 重试或继续补充。".into());
        } else if self.pending {
            if let Some(reply) = self.history.last() {
                lines.push(reply.content.clone());
            }
        } else {
            lines.push("用 /model 核对方案。哪里理解得不对，可以直接说明。".into());
        }
        lines.join("\n")
    }

    pub fn last_reply(&self) -> Option<&str> {
        self.history
            .last()
            .filter(|m| m.role == ModelingRole::Assistant)
            .map(|m| m.content.as_str())
    }

    pub fn accept(&mut self, response: &PlanningResponse) {
        let mut content = response.message.clone();
        for question in &response.questions {
            if !content.is_empty() {
                content.push('\n');
            }
            content.push_str(question);
        }
        self.history.push(ModelingMessage {
            role: ModelingRole::Assistant,
            content,
        });
        if let Some(model) = &response.model {
            self.commit(model.clone());
        }
    }

    fn commit(&mut self, model: Problem) {
        self.model = Some(model.clone());
        self.pending = false;
        self.result = None;
        self.revisions.push(Revision {
            model,
            history: self.history.clone(),
        });
        if self.revisions.len() > 20 {
            self.revisions.remove(0);
        }
    }

    pub fn solvable_model(&self) -> Result<&Problem, String> {
        if self.pending {
            return Err("最新需求尚未形成模型。请继续补充，或用 /guide 回顾已说的内容。".into());
        }
        self.model
            .as_ref()
            .ok_or_else(|| "请先描述优化问题，或使用 /demo production 加载示例。".into())
    }

    pub fn undo(&mut self) -> Result<(), String> {
        if self.revisions.is_empty() {
            if self.pending && self.model.is_none() {
                if let Some(start) = self
                    .history
                    .iter()
                    .rposition(|m| m.role == ModelingRole::User)
                {
                    self.history.truncate(start);
                    self.pending = !self.history.is_empty();
                    return Ok(());
                }
            }
            return Err("没有可恢复的模型；可使用 /new 开始新问题。".into());
        }
        if !self.pending {
            if self.revisions.len() < 2 {
                return Err("这已经是最早保留的模型。".into());
            }
            self.revisions.pop();
        }
        let revision = self.revisions.last().unwrap();
        self.model = Some(revision.model.clone());
        self.history = revision.history.clone();
        self.pending = false;
        self.result = None;
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn example() -> solver_core::Model {
        serde_json::from_str(include_str!("../../../examples/production.json")).unwrap()
    }

    #[test]
    fn first_request_retries_without_context_or_duplicate_history() {
        let mut session = Session::default();
        assert!(session.retry().is_err());
        let original = session.begin("安排每天的产量".into()).unwrap();
        let retry = session.retry().unwrap();
        assert_eq!(retry.text, original.text);
        assert!(retry.context.is_none());
        assert_eq!(session.history.len(), 1);
    }

    #[test]
    fn unanswered_or_failed_revision_cannot_solve_or_export_stale_result() {
        let mut session = Session::from_model(example()).unwrap();
        session.result = Some(prototype_api::optimization::solve_problem(
            session.model.as_ref().unwrap(),
        ));
        let input = session.begin("总产量改成 3".into()).unwrap();
        assert!(input.context.unwrap().current_model.is_some());
        assert!(session.solvable_model().is_err());
        assert!(session.result.is_none());
        session.accept(&PlanningResponse {
            mode: "llm".into(),
            model: None,
            questions: vec!["其他约束是否保持？".into()],
            message: "需要澄清".into(),
        });
        assert!(session.retry().is_err());
        assert!(session.solvable_model().is_err());
        session.undo().unwrap();
        assert!(session.solvable_model().is_ok());
        assert!(session.history.is_empty());
    }

    #[test]
    fn undo_restores_matching_model_and_conversation() {
        let mut session = Session::from_model(example()).unwrap();
        session.begin("总产量改成 3".into()).unwrap();
        let mut revised = example();
        revised.constraints[0].rhs = "3".into();
        session.accept(&PlanningResponse {
            mode: "llm".into(),
            model: Some(revised.into()),
            questions: vec![],
            message: "已更新".into(),
        });
        assert_eq!(session.revisions.len(), 2);
        session.undo().unwrap();
        assert_eq!(
            session
                .model
                .as_ref()
                .unwrap()
                .as_linear()
                .unwrap()
                .constraints[0]
                .rhs,
            "4"
        );
        assert!(session.history.is_empty());
    }

    #[test]
    fn saved_failed_request_can_retry_but_cannot_solve_after_reload() {
        let mut session = Session::from_model(example()).unwrap();
        let original = session.begin("预算还需要确认".into()).unwrap();
        let loaded: Session =
            serde_json::from_str(&serde_json::to_string(&session).unwrap()).unwrap();
        loaded.validate().unwrap();
        assert_eq!(
            serde_json::to_value(loaded.retry().unwrap()).unwrap(),
            serde_json::to_value(original).unwrap()
        );
        assert!(loaded.solvable_model().is_err());
        assert!(loaded.result.is_none());
    }

    #[test]
    fn extended_models_roundtrip_and_restore_without_becoming_linear() {
        let problem: Problem =
            serde_json::from_str(include_str!("../../../examples/quadratic.json")).unwrap();
        let mut session = Session::from_model(problem.clone()).unwrap();
        let request = session.begin("更改总量".into()).unwrap();
        assert!(request
            .context
            .unwrap()
            .current_model
            .unwrap()
            .as_linear()
            .is_none());
        let mut restored: Session =
            serde_json::from_str(&serde_json::to_string(&session).unwrap()).unwrap();
        restored.validate().unwrap();
        assert!(restored.solvable_model().is_err());
        restored.undo().unwrap();
        assert_eq!(
            serde_json::to_value(restored.solvable_model().unwrap()).unwrap(),
            serde_json::to_value(problem).unwrap()
        );
    }
}
