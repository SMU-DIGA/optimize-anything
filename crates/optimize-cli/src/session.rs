use prototype_api::optimization::{
    validate_problem, OptimizationResult, PlanningResponse, Problem,
};
use prototype_server::{ModelingMessage, ModelingRole, PlanningContext, PlanningInput};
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
    #[serde(skip)]
    pub retry: Option<PlanningInput>,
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
            retry: None,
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

    pub fn begin(&mut self, text: String) -> Result<PlanningInput, String> {
        if text.trim().is_empty() || text.len() > 8_000 {
            return Err("每次描述需为 1–8000 个 UTF-8 字节。".into());
        }
        // Leave room for both this request and the assistant's response. Never
        // silently discard unresolved requirements to fit the provider budget.
        if self.history.len() > 38
            || self.history.iter().map(|m| m.content.len()).sum::<usize>() + text.len() > 56_000
        {
            return Err("本轮会话已达到上下文预算。请 /save 保存，使用 /new 开始新问题。".into());
        }
        let context = if self.history.is_empty() && self.model.is_none() {
            None
        } else {
            Some(PlanningContext {
                history: self.history.clone(),
                current_model: self.model.clone(),
            })
        };
        let input = PlanningInput { text, context };
        self.history.push(ModelingMessage {
            role: ModelingRole::User,
            content: input.text.clone(),
        });
        self.pending = true;
        self.result = None;
        self.retry = Some(input.clone());
        Ok(input)
    }

    pub fn accept(&mut self, response: &PlanningResponse) {
        let mut content = response.message.clone();
        for question in &response.questions {
            content.push('\n');
            content.push_str(question);
        }
        self.history.push(ModelingMessage {
            role: ModelingRole::Assistant,
            content,
        });
        self.retry = None;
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
            return Err("最新需求尚未形成模型。请继续回答追问、/retry 重试失败请求，或 /undo 恢复上一个模型。".into());
        }
        self.model
            .as_ref()
            .ok_or_else(|| "请先描述优化问题，或使用 /demo production 加载示例。".into())
    }

    pub fn undo(&mut self) -> Result<(), String> {
        if self.revisions.is_empty() {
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
        self.retry = None;
        self.result = None;
        Ok(())
    }
}

fn validate_history(history: &[ModelingMessage]) -> Result<(), String> {
    if history.len() > 40
        || history.iter().any(|m| m.content.len() > 8_000)
        || history.iter().map(|m| m.content.len()).sum::<usize>() > 64_000
    {
        return Err("会话历史超过大小限制。".into());
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    fn example() -> solver_core::Model {
        serde_json::from_str(include_str!("../../../examples/production.json")).unwrap()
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
    fn saved_pending_session_stays_blocked_after_reload() {
        let mut session = Session::from_model(example()).unwrap();
        session.begin("预算还需要确认".into()).unwrap();
        let loaded: Session =
            serde_json::from_str(&serde_json::to_string(&session).unwrap()).unwrap();
        loaded.validate().unwrap();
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
