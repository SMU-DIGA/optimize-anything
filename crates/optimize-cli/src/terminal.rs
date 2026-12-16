#[cfg(unix)]
mod dictation;

use crate::dashboard::{Dashboard, View};
use crate::metrics::{format_bytes, format_duration, ResourceMonitor, ResourceSample};
use crate::presentation::{self, ResultView};
use crate::session::Session;
use prototype_api::optimization::{OptimizationResult, Problem};
use solver_core::Model;
use std::io::{self, IsTerminal, Write};
use std::sync::{
    atomic::{AtomicBool, Ordering},
    Arc, Mutex,
};
use std::thread::{self, JoinHandle};
use std::time::{Duration, Instant};
use unicode_width::{UnicodeWidthChar, UnicodeWidthStr};

const CYAN: &str = "38;5;80";
const GREEN: &str = "38;5;114";
const SLATE: &str = "38;5;245";
const AMBER: &str = "38;5;221";
const PURPLE: &str = "38;5;141";

#[derive(Clone, Debug, Default)]
pub struct SessionContext {
    pub revision: usize,
    pub variables: usize,
    pub constraints: usize,
    pub history_messages: usize,
    pub history_bytes: usize,
    pub pending: bool,
    pub has_result: bool,
}

#[derive(Clone)]
struct OperationSummary {
    label: String,
    elapsed: Duration,
    cpu_seconds: Option<f64>,
    resident_bytes: Option<u64>,
}

struct Diagnostics {
    monitor: ResourceMonitor,
    latest: ResourceSample,
    sampled_at: Instant,
    last_operation: Option<OperationSummary>,
}

impl Diagnostics {
    fn new() -> Self {
        let mut monitor = ResourceMonitor::new();
        let latest = monitor.sample();
        Self {
            monitor,
            latest,
            sampled_at: Instant::now(),
            last_operation: None,
        }
    }

    fn sample(&mut self, force: bool) -> ResourceSample {
        if force || self.sampled_at.elapsed() >= Duration::from_millis(750) {
            self.latest = self.monitor.sample();
            self.sampled_at = Instant::now();
        }
        self.latest.clone()
    }
}

/// A small live composer below a scrollback transcript, never an alternate screen.
pub struct Terminal {
    interactive: bool,
    color: bool,
    history: Vec<String>,
    context: SessionContext,
    current_status: String,
    diagnostics: Arc<Mutex<Diagnostics>>,
    dashboard: Option<Arc<Mutex<Dashboard>>>,
}

impl Terminal {
    pub fn interactive(&self) -> bool {
        self.interactive
    }

    pub fn new(no_color: bool, fullscreen: bool) -> Self {
        let interactive = io::stdin().is_terminal()
            && io::stdout().is_terminal()
            && std::env::var("TERM").as_deref() != Ok("dumb");
        let color = interactive && !no_color && std::env::var_os("NO_COLOR").is_none();
        Self {
            dashboard: (interactive && fullscreen && cfg!(unix))
                .then(|| Arc::new(Mutex::new(Dashboard::new(color)))),
            interactive,
            color,
            history: Vec::new(),
            context: SessionContext::default(),
            current_status: String::new(),
            diagnostics: Arc::new(Mutex::new(Diagnostics::new())),
        }
    }

    pub fn sync_session(&mut self, session: &Session) {
        let context = SessionContext {
            revision: session.revisions.len(),
            variables: session
                .model
                .as_ref()
                .map_or(0, |model| model.variables().len()),
            constraints: session
                .model
                .as_ref()
                .map_or(0, |model| model.constraint_count()),
            history_messages: session.history.len(),
            history_bytes: session
                .history
                .iter()
                .map(|message| message.content.len())
                .sum(),
            pending: session.pending,
            has_result: session.result.is_some(),
        };
        if let Some(board) = &self.dashboard {
            board
                .lock()
                .unwrap_or_else(|e| e.into_inner())
                .context(context.clone());
        }
        self.context = context;
    }

    fn style(&self, code: &str, text: &str) -> String {
        styled(self.color, code, text)
    }

    fn width(&self) -> usize {
        if self.interactive {
            terminal_width().max(12)
        } else {
            100
        }
    }

    fn line(&self, indent: usize, text: &str, color: Option<&str>) {
        let available = self.width().saturating_sub(indent + 1).max(1);
        for line in wrap(text, available) {
            let line = match color {
                Some(code) => self.style(code, &line),
                None => clean(&line),
            };
            println!("{}{line}", " ".repeat(indent));
        }
    }

    fn section(&self, title: &str, detail: &str, color: &str) {
        println!();
        self.line(2, title, Some(&format!("1;{color}")));
        if !detail.is_empty() {
            self.line(2, detail, Some(SLATE));
        }
        let length = self.width().saturating_sub(4).min(96);
        println!("  {}", self.style(SLATE, &"─".repeat(length)));
    }

    fn card(&self, title: &str, lines: &[String], color: &str) {
        println!();
        self.render(crate::visual::panel(
            self.width(),
            self.color,
            color,
            title,
            lines,
        ));
    }

    fn render(&self, lines: Vec<String>) {
        for line in lines {
            println!("{line}");
        }
    }

    fn workflow(&self, active: usize) {
        let steps = ["01 需求", "02 模型", "03 核验"];
        if self.width() < 40 {
            self.line(2, steps[active], Some(CYAN));
            return;
        }
        print!("  ");
        for (index, step) in steps.iter().enumerate() {
            if index > 0 {
                print!("{}", self.style(SLATE, " ── "));
            }
            print!(
                "{}",
                self.style(if index == active { "1;38;5;80" } else { SLATE }, step)
            );
        }
        println!();
    }

    pub fn banner(&self, provider: &str) {
        if let Some(board) = &self.dashboard {
            board
                .lock()
                .unwrap_or_else(|e| e.into_inner())
                .provider(&provider_name(provider));
            return;
        }
        println!();
        if self.width() >= 64 {
            let provider = format!("建模 · {}", provider_name(provider));
            for (mark, text) in [
                (" ▄██▄   ▄██▄ ", "Optimize Anything"),
                ("██  ██ ██  ██", "把目标变成可验证的方案。"),
                ("██  ██ ██████", provider.as_str()),
                (" ▀██▀  ██  ██", "先说你在纠结什么，细节可以慢慢补。"),
            ] {
                println!(
                    "  {}   {}",
                    self.style(CYAN, mark),
                    self.style(
                        if text == "Optimize Anything" {
                            "1"
                        } else {
                            SLATE
                        },
                        &clip(text, self.width().saturating_sub(20))
                    )
                );
            }
        } else {
            self.card(
                "◈ Optimize Anything",
                &[
                    "把目标变成可验证的方案。".into(),
                    format!("建模 · {}", provider_name(provider)),
                    "先说你在纠结什么，细节可以慢慢补。".into(),
                ],
                CYAN,
            );
        }
        println!();
        self.workflow(0);
        println!();
        self.line(
            2,
            "比如「周末店里排班总是忙不过来」 · /guide 帮你起步",
            Some(CYAN),
        );
        if self.width() >= 72 {
            self.render(crate::visual::tiles(
                self.width(),
                self.color,
                &[
                    ("生产规划", "/demo production".into(), CYAN),
                    ("运输调度", "/demo transport".into(), PURPLE),
                    ("项目选择", "/demo projects".into(), AMBER),
                ],
            ));
            self.line(2, "/help 全部命令 · /demo facility 设施选址", Some(SLATE));
        } else {
            self.line(2, "/demo 体验生产规划 · /help 全部命令", Some(CYAN));
        }
        println!();
    }

    pub fn message(&self, text: &str) {
        if let Some(board) = &self.dashboard {
            board
                .lock()
                .unwrap_or_else(|e| e.into_inner())
                .message("助手", text);
            return;
        }
        for line in text.lines() {
            self.line(2, line, None);
        }
        println!();
    }

    pub fn conversation(&self, text: &str) {
        self.message(text);
        if let Some(board) = &self.dashboard {
            board
                .lock()
                .unwrap_or_else(|e| e.into_inner())
                .select(View::Conversation);
        }
    }

    pub fn error(&self, text: &str) {
        if let Some(board) = &self.dashboard {
            let mut board = board.lock().unwrap_or_else(|e| e.into_inner());
            board.message("错误", text);
            board.select(View::Conversation);
            return;
        }
        let available = self.width().saturating_sub(5).max(1);
        for (index, line) in wrap(text, available).iter().enumerate() {
            eprintln!(
                "  {} {line}",
                if index == 0 {
                    self.style("31", "!")
                } else {
                    " ".into()
                }
            );
        }
        eprintln!();
    }

    pub fn model(&self, problem: &Problem, revision: usize, pending: bool, review: Option<&str>) {
        if let Some(board) = &self.dashboard {
            let mut board = board.lock().unwrap_or_else(|e| e.into_inner());
            board.model(problem, revision);
            board.review(review);
            if let Some(text) = review {
                board.message("助手", text);
            }
            return;
        }
        if let Some(text) = review {
            self.message(text);
        }
        let next_step = if pending {
            "↳ 上一版模型 · 补充需求或用 /undo 恢复"
        } else {
            "↳ /solve 确认并求解 · 或直接描述修改要求"
        };
        let Some(model) = problem.as_linear() else {
            self.section(
                &format!("◇ 模型 · v{revision} · {}", problem.name()),
                &format!(
                    "{} 个变量 · {} 条约束 · {}",
                    problem.variables().len(),
                    problem.constraint_count(),
                    problem.family()
                ),
                CYAN,
            );
            self.workflow(1);
            self.card(
                "目标、约束与变量域",
                &presentation::review_lines(problem),
                PURPLE,
            );
            self.line(2, next_step, Some(CYAN));
            println!();
            return;
        };
        self.section(
            &format!("◇ 模型 · v{revision} · {}", model.name),
            &format!(
                "{} 个变量 · {} 条约束 · 等待审阅",
                model.variables.len(),
                model.constraints.len()
            ),
            CYAN,
        );
        self.workflow(1);
        let direction = if model.sense == "min" {
            "最小化"
        } else {
            "最大化"
        };
        self.card(
            &format!("◎ 优化目标 · {direction}"),
            &[format!(
                "{}{}",
                expression(&model.objective, model),
                unit_suffix(model.objective_unit.as_deref().unwrap_or(""))
            )],
            PURPLE,
        );
        println!();
        self.line(2, "决策变量", Some("1"));
        let variables = model
            .variables
            .iter()
            .enumerate()
            .map(|(index, var)| {
                vec![
                    format!("x{} · {}", index + 1, var.name),
                    variable_kind(&var.kind).into(),
                    format!("{} … {}", var.lower, var.upper),
                    var.unit.clone().unwrap_or_else(|| "—".into()),
                ]
            })
            .collect::<Vec<_>>();
        self.render(crate::visual::table(
            self.width(),
            self.color,
            &["变量", "类型", "范围", "单位"],
            &variables,
        ));
        if !model.constraints.is_empty() {
            println!();
            self.line(2, "约束", Some("1"));
            let rows = model
                .constraints
                .iter()
                .map(|constraint| {
                    let relation = match constraint.relation.as_str() {
                        "le" => "≤",
                        "ge" => "≥",
                        _ => "=",
                    };
                    vec![
                        constraint.name.clone(),
                        format!(
                            "{} {relation} {}",
                            expression(&constraint.coefficients, model),
                            constraint.rhs
                        ),
                    ]
                })
                .collect::<Vec<_>>();
            self.render(crate::visual::table(
                self.width(),
                self.color,
                &["约束名称", "条件"],
                &rows,
            ));
        }
        if !model.assumptions.is_empty() {
            self.card(
                "假设与解释",
                &model
                    .assumptions
                    .iter()
                    .map(|a| format!("· {a}"))
                    .collect::<Vec<_>>(),
                SLATE,
            );
        }
        println!();
        self.line(2, next_step, Some(CYAN));
        println!();
    }

    pub fn result(&self, model: &Problem, envelope: &OptimizationResult) {
        if let Some(board) = &self.dashboard {
            board
                .lock()
                .unwrap_or_else(|e| e.into_inner())
                .result(model, envelope);
            return;
        }
        let view = ResultView::from(envelope);
        let status = view.status.as_str();
        let message = view.message.as_str();
        let solution = view.solution.as_ref();
        let objective = view.objective.as_deref();
        let budget = &view.budget;
        let variables = model.variables();
        let claim = envelope
            .verification
            .as_ref()
            .filter(|report| report.accepted)
            .map(|report| report.claim.as_str());
        let heading = presentation::heading(claim);
        let color = if matches!(
            claim,
            Some("exact_optimal" | "exact_integer_optimal" | "exact_convex_quadratic_optimal")
        ) {
            GREEN
        } else {
            AMBER
        };
        self.section(heading, model.name(), color);
        self.workflow(2);
        println!();
        let objective_label = format!(
            "{}{}",
            if presentation::sense(model) == "min" {
                "最小化"
            } else {
                "最大化"
            },
            unit_suffix(presentation::objective_unit(model))
        );
        let checks = envelope
            .verification
            .as_ref()
            .filter(|r| r.accepted)
            .map(|r| format!("✓ {} 项通过", r.checks.len()))
            .unwrap_or_else(|| "未通过".into());
        let mut metrics = Vec::new();
        if let Some(objective) = objective {
            metrics.push((
                objective_label.as_str(),
                format!("目标值  {objective}"),
                color,
            ));
        }
        metrics.push(("独立核验", checks, color));
        metrics.push(("决策变量", format!("{} 个", variables.len()), CYAN));
        self.render(crate::visual::tiles(self.width(), self.color, &metrics));
        if let Some(bound) = &view.global_bound {
            self.line(
                2,
                &format!(
                    "已核验全局{}  {bound}",
                    if presentation::sense(model) == "min" {
                        "下界"
                    } else {
                        "上界"
                    }
                ),
                Some(CYAN),
            );
        }
        if let Some(gap) = &view.absolute_gap {
            self.line(2, &format!("已核验绝对误差  {gap}（精确值）"), Some(CYAN));
        }
        if let Some(routes) = &view.routes {
            for line in presentation::route_lines(model, routes) {
                self.line(2, &line, Some("1"));
            }
        } else if let Some(solution) = solution {
            println!();
            self.line(2, "方案 · 精确值", Some("1"));
            let rows = variables
                .iter()
                .zip(solution)
                .map(|(var, value)| {
                    let position = domain_position(value, &var.lower, &var.upper)
                        .map(|percent| {
                            format!("{}  {} … {}", usage_bar(percent, 10), var.lower, var.upper)
                        })
                        .unwrap_or_else(|| format!("{} … {}", var.lower, var.upper));
                    vec![
                        var.name.clone(),
                        format!("{value}{}", unit_suffix(var.unit.as_deref().unwrap_or(""))),
                        position,
                    ]
                })
                .collect::<Vec<_>>();
            self.render(crate::visual::table(
                self.width(),
                self.color,
                &["决策变量", "方案值", "变量范围"],
                &rows,
            ));
            self.line(
                2,
                "条形表示方案值在变量上下界之间的位置（近似）。",
                Some(SLATE),
            );
        }
        println!();
        self.line(2, budget, Some(SLATE));
        self.line(2, &format!("算法 · {}", view.algorithm), Some(SLATE));
        if let Some(report) = &envelope.verification {
            self.line(2, &report.message, Some(SLATE));
        } else {
            self.line(2, &format!("{status} · {message}"), Some(SLATE));
        }
        if claim.is_some() && solution.is_some() {
            self.resources(model, envelope);
        }
        self.line(
            2,
            "继续输入修改要求 · /export 导出证据 · /status 运行状态",
            Some(CYAN),
        );
        println!();
    }

    fn meter(&self, label: &str, percent: f64, color: &str) {
        let width = self.width().saturating_sub(5).min(94);
        let bar_width = if width >= 64 {
            26
        } else {
            width.saturating_sub(9).min(32)
        };
        let label_width = width.saturating_sub(bar_width + 11);
        let bar = usage_bar(percent, bar_width);
        let filled: String = bar.chars().take_while(|c| *c != '░').collect();
        let empty = "░".repeat(bar_width.saturating_sub(display_width(&filled)));
        let bar = format!(
            "{}{}",
            self.style(color, &filled),
            self.style(SLATE, &empty)
        );
        if width >= 64 && display_width(&clean(label)) <= label_width {
            println!(
                "  {}  {bar} {}",
                pad(label, label_width),
                self.style(color, &format!("{percent:>6.1}%"))
            );
        } else {
            self.line(2, &format!("{label}  {percent:.1}%"), Some(color));
            println!("    {bar}");
        }
    }

    pub fn resources(&self, problem: &Problem, envelope: &OptimizationResult) {
        if let Some(board) = &self.dashboard {
            board
                .lock()
                .unwrap_or_else(|e| e.into_inner())
                .result(problem, envelope);
            return;
        }
        if !envelope
            .verification
            .as_ref()
            .is_some_and(|report| report.accepted)
        {
            self.message("资源占用需要已通过核验的可行方案。先输入 /solve。");
            return;
        }
        let view = ResultView::from(envelope);
        let solution = view.solution.as_ref();
        let Some(solution) = solution else {
            self.message("当前结果没有可行方案，无法计算资源占用。");
            return;
        };
        let Some(model) = presentation::affine_model(problem) else {
            self.message("此模型的多项式或组合约束请在 /model 查看；全局界与误差见结果，证明条件见核验证据。");
            return;
        };
        let report = match crate::resources::analyze(model, solution) {
            Ok(report) => report,
            Err(error) => {
                self.error(&error);
                return;
            }
        };
        self.section(
            "资源占用",
            &format!(
                "{} 条约束 · {} 条取等号（含等式）",
                report.rows.len(),
                report.binding_count
            ),
            CYAN,
        );
        if report.rows.is_empty() {
            self.line(2, "当前模型没有显式资源约束。", Some(SLATE));
        }
        let mut has_percentage = false;
        for row in &report.rows {
            let color = if !row.satisfied {
                "31"
            } else if row.binding {
                AMBER
            } else {
                GREEN
            };
            if let Some(percent) = row.usage_percent {
                has_percentage = true;
                self.meter(&row.name, percent, color);
                self.line(
                    4,
                    &format!(
                        "已用 {} / 上限 {} · 剩余 {}{}",
                        row.activity,
                        row.limit,
                        row.margin,
                        if row.binding { " · 已用满" } else { "" }
                    ),
                    None,
                );
            } else {
                self.line(2, &row.name, Some(color));
                let (relation, margin) = match row.relation.as_str() {
                    "ge" => ("≥", "超出最低要求"),
                    "eq" => ("=", "偏差"),
                    _ => ("≤", "松弛"),
                };
                self.line(
                    4,
                    &format!(
                        "实际 {} {relation} {} · {margin} {}{}",
                        row.activity,
                        row.limit,
                        row.margin,
                        if !row.satisfied {
                            " · 未满足"
                        } else if row.relation == "eq" {
                            " · 等式满足"
                        } else if row.binding {
                            " · 紧约束"
                        } else {
                            ""
                        }
                    ),
                    None,
                );
            }
        }
        if has_percentage {
            println!();
            self.line(2, "数值为精确值；条形图与百分比为近似显示。", Some(SLATE));
        }
        println!();
    }

    pub fn status(&self) {
        if let Some(board) = &self.dashboard {
            board
                .lock()
                .unwrap_or_else(|e| e.into_inner())
                .select(View::Overview);
            return;
        }
        let mut diagnostics = self
            .diagnostics
            .lock()
            .unwrap_or_else(|poisoned| poisoned.into_inner());
        let sample = diagnostics.sample(false);
        let operation = diagnostics.last_operation.clone();
        drop(diagnostics);
        self.section(
            "运行状态",
            &format!(
                "oa 进程 · PID {} · 运行 {}",
                std::process::id(),
                format_duration(sample.elapsed)
            ),
            CYAN,
        );
        self.line(
            2,
            &format!(
                "CPU  {}    累计 CPU 时间 {}",
                cpu_label(sample.cpu_percent),
                seconds_label(sample.cpu_seconds)
            ),
            None,
        );
        self.line(
            2,
            &format!(
                "RSS  {}    历史峰值 {}",
                bytes_label(sample.resident_bytes),
                bytes_label(sample.peak_resident_bytes)
            ),
            None,
        );
        self.line(
            2,
            "CPU 100% 表示占满一个核心；仅统计 oa 进程。",
            Some(SLATE),
        );
        self.line(2, "不包含 Codex / Claude 子进程与远程服务。", Some(SLATE));
        println!();
        let state = if !self.current_status.is_empty() {
            self.current_status.split('·').next().unwrap_or("").trim()
        } else if self.context.pending {
            "待补充"
        } else if self.context.has_result {
            "已有求解结果"
        } else if self.context.variables > 0 {
            "待审阅"
        } else {
            "尚未建模"
        };
        self.line(
            2,
            &format!("会话  v{} · {state}", self.context.revision),
            Some("1"),
        );
        self.line(
            2,
            &format!(
                "模型  {} 个变量 · {} 条约束",
                self.context.variables, self.context.constraints
            ),
            None,
        );
        self.line(
            2,
            &format!(
                "建模历史  {} 条消息 · {} / 64000 字节",
                self.context.history_messages, self.context.history_bytes
            ),
            None,
        );
        if let Some(operation) = operation {
            println!();
            self.line(2, &format!("上次操作  {}", operation.label), Some(SLATE));
            self.line(2, &operation_detail(&operation), None);
        }
        println!();
    }

    pub fn clear(&self) {
        if let Some(board) = &self.dashboard {
            board.lock().unwrap_or_else(|e| e.into_inner()).clear();
            return;
        }
        if self.interactive {
            // Clear the viewport, deliberately preserve terminal scrollback.
            print!("\x1b[2J\x1b[H");
            let _ = io::stdout().flush();
        }
    }

    pub fn help(&self) {
        if let Some(board) = &self.dashboard {
            board
                .lock()
                .unwrap_or_else(|e| e.into_inner())
                .select(View::Help);
            return;
        }
        self.section(
            "命令指南",
            "直接输入需求或修改要求；输入 / 可以发现命令。",
            CYAN,
        );
        for (group, commands) in [
            (
                "开始与建模",
                vec![
                    (
                        "/demo [名称]",
                        "production / quadratic / nonconvex / integer-quadratic / knapsack / assignment / tsp / tour / cvrp",
                    ),
                    ("/model", "查看完整模型与假设"),
                    ("/guide", "从一句话开始，随时回顾需求和待补信息"),
                    ("/voice 或 F8", "录音，F8 或 Enter 发给 Codex 转写，Esc 取消。核对草稿后再提交。"),
                    ("/solve", "确认模型，求解并核验"),
                    ("/retry", "重试未完成的建模请求"),
                ],
            ),
            (
                "结果与资源",
                vec![
                    ("/resources", "查看资源用量、余量与约束"),
                    ("/status", "查看 CPU、内存与会话规模"),
                    ("/export PATH", "导出当前模型与求解证据"),
                    ("/verify PATH", "独立核验证据 JSON"),
                ],
            ),
            (
                "会话",
                vec![
                    ("/save PATH", "保存会话"),
                    ("/load PATH", "载入会话或模型 JSON"),
                    ("/history", "查看模型版本"),
                    ("/undo", "撤回上次回答或恢复上一模型"),
                    ("/new", "开始新问题"),
                ],
            ),
            (
                "终端",
                vec![
                    ("/clear", "清理屏幕，保留会话与滚动历史"),
                    ("/help", "查看帮助"),
                    ("/quit", "退出"),
                ],
            ),
        ] {
            self.line(2, group, Some("1"));
            for (command, description) in commands {
                self.line(4, &format!("{}  {description}", pad(command, 14)), None);
            }
            println!();
        }
        self.line(2, "Enter 发送 · Tab 补全 · ↑↓ 历史 · ←→ 移动", Some(SLATE));
        self.line(
            2,
            "Ctrl-A/E 行首尾 · Ctrl-U/K 删除 · Ctrl-C 清空输入",
            Some(SLATE),
        );
        self.line(
            2,
            "Ctrl-D 空行退出 · 多行粘贴按 Enter 后才提交",
            Some(SLATE),
        );
        println!();
    }

    pub async fn read_line(&mut self, status: &str) -> io::Result<Option<String>> {
        self.current_status = status.to_owned();
        #[cfg(unix)]
        if self.interactive {
            return self.read_interactive(status).await;
        }
        if self.interactive {
            print!("{} ", self.style(CYAN, "›"));
            io::stdout().flush()?;
        }
        let mut line = String::new();
        if io::stdin().read_line(&mut line)? == 0 {
            return Ok(None);
        }
        Ok(Some(line.trim_end_matches(['\r', '\n']).to_owned()))
    }

    pub fn progress(&self, label: &str) -> Progress {
        let label = clean(label);
        let start = Instant::now();
        let initial = self
            .diagnostics
            .lock()
            .unwrap_or_else(|poisoned| poisoned.into_inner())
            .sample(true);
        let stop = Arc::new(AtomicBool::new(false));
        let handle = if self.interactive {
            let thread_stop = stop.clone();
            let color = self.color;
            let diagnostics = self.diagnostics.clone();
            let label = label.clone();
            let dashboard = self.dashboard.clone();
            Some(thread::spawn(move || {
                let frames = ['⠋', '⠙', '⠹', '⠸', '⠼', '⠴', '⠦', '⠧', '⠇', '⠏'];
                let mut frame = 0;
                while !thread_stop.load(Ordering::Relaxed) {
                    let sample = diagnostics
                        .lock()
                        .unwrap_or_else(|poisoned| poisoned.into_inner())
                        .sample(false);
                    if let Some(board) = &dashboard {
                        let mut board = board.lock().unwrap_or_else(|e| e.into_inner());
                        board.busy = Some(format!(
                            "{} {} · {}",
                            frames[frame],
                            label,
                            format_duration(start.elapsed())
                        ));
                        let metrics = format!(
                            "CPU {} · RSS {} · oa 进程",
                            cpu_label(sample.cpu_percent),
                            bytes_label(sample.resident_bytes)
                        );
                        let _ = board.draw("处理中", &[], 0, &metrics, "正在处理当前请求…");
                        drop(board);
                        frame = (frame + 1) % frames.len();
                        thread::park_timeout(Duration::from_millis(90));
                        continue;
                    }
                    let width = terminal_width().saturating_sub(4).max(1);
                    let elapsed = format_duration(start.elapsed());
                    let label_width = if width >= 70 {
                        width.saturating_sub(40)
                    } else {
                        width.saturating_sub(14)
                    };
                    let text = if width >= 70 {
                        format!(
                            "{} {elapsed} · CPU {} · RSS {}",
                            clip(&label, label_width),
                            cpu_label(sample.cpu_percent),
                            bytes_label(sample.resident_bytes)
                        )
                    } else {
                        format!("{} · {elapsed}", clip(&label, label_width))
                    };
                    let mut stdout = io::stdout().lock();
                    let _ = write!(
                        stdout,
                        "\r\x1b[2K  {} {}",
                        styled(color, CYAN, &frames[frame].to_string()),
                        clip(&text, width.saturating_sub(2))
                    );
                    let _ = stdout.flush();
                    drop(stdout);
                    frame = (frame + 1) % frames.len();
                    thread::park_timeout(Duration::from_millis(90));
                }
            }))
        } else {
            self.line(2, &format!("· {label}"), None);
            None
        };
        Progress {
            stop,
            handle,
            label,
            start,
            initial_cpu: initial.cpu_seconds,
            dashboard: self.dashboard.clone(),
            diagnostics: self.diagnostics.clone(),
            interactive: self.interactive,
            color: self.color,
        }
    }
}

pub struct Progress {
    dashboard: Option<Arc<Mutex<Dashboard>>>,
    stop: Arc<AtomicBool>,
    handle: Option<JoinHandle<()>>,
    label: String,
    start: Instant,
    initial_cpu: Option<f64>,
    diagnostics: Arc<Mutex<Diagnostics>>,
    interactive: bool,
    color: bool,
}

impl Drop for Progress {
    fn drop(&mut self) {
        let elapsed = self.start.elapsed();
        self.stop.store(true, Ordering::Relaxed);
        let mut diagnostics = self
            .diagnostics
            .lock()
            .unwrap_or_else(|poisoned| poisoned.into_inner());
        let sample = diagnostics.sample(true);
        let operation = OperationSummary {
            label: self.label.clone(),
            elapsed,
            cpu_seconds: self
                .initial_cpu
                .zip(sample.cpu_seconds)
                .map(|(before, after)| (after - before).max(0.0)),
            resident_bytes: sample.resident_bytes,
        };
        diagnostics.last_operation = Some(operation.clone());
        drop(diagnostics);
        if let Some(handle) = self.handle.take() {
            handle.thread().unpark();
            let _ = handle.join();
        }
        if let Some(board) = &self.dashboard {
            let mut board = board.lock().unwrap_or_else(|e| e.into_inner());
            board.busy = None;
            board.message("运行", &operation_detail(&operation));
            return;
        }
        let mut stdout = io::stdout().lock();
        if self.interactive {
            let _ = write!(stdout, "\r\x1b[2K");
        }
        let width = if self.interactive {
            terminal_width()
        } else {
            100
        };
        for line in wrap(
            &operation_detail(&operation),
            width.saturating_sub(3).max(1),
        ) {
            let _ = writeln!(stdout, "  {}", styled(self.color, SLATE, &line));
        }
        let _ = stdout.flush();
    }
}

fn operation_detail(operation: &OperationSummary) -> String {
    format!(
        "耗时 {} · CPU {} · RSS {}",
        format_duration(operation.elapsed),
        seconds_label(operation.cpu_seconds),
        bytes_label(operation.resident_bytes)
    )
}

fn cpu_label(value: Option<f64>) -> String {
    value
        .map(|value| format!("{value:.1}%"))
        .unwrap_or_else(|| "—".into())
}
fn bytes_label(value: Option<u64>) -> String {
    value.map(format_bytes).unwrap_or_else(|| "—".into())
}
fn seconds_label(value: Option<f64>) -> String {
    value
        .map(|value| format_duration(Duration::from_secs_f64(value.max(0.0))))
        .unwrap_or_else(|| "—".into())
}

fn styled(color: bool, code: &str, text: &str) -> String {
    let text = clean(text);
    if color {
        format!("\x1b[{code}m{text}\x1b[0m")
    } else {
        text
    }
}

fn provider_name(provider: &str) -> String {
    match provider {
        "codex_cli" => "Codex CLI".into(),
        "claude_cli" => "Claude CLI".into(),
        "openai_compatible" => "OpenAI 兼容 API".into(),
        "template" => "本地受限模板".into(),
        _ => clean(provider),
    }
}

/// Remove both terminal controls and invisible bidirectional overrides from external text.
pub(super) fn clean(text: &str) -> String {
    text.chars().filter_map(|character| {
        if matches!(character, '\n' | '\r' | '\t') { Some(' ') }
        else if character.is_control()
            || matches!(character, '\u{202a}'..='\u{202e}' | '\u{2066}'..='\u{2069}' | '\u{200e}' | '\u{200f}') { None }
        else { Some(character) }
    }).collect()
}

pub(super) fn display_width(text: &str) -> usize {
    UnicodeWidthStr::width(text)
}

pub(super) fn clip(text: &str, width: usize) -> String {
    let text = clean(text);
    if display_width(&text) <= width {
        return text;
    }
    if width == 0 {
        return String::new();
    }
    let mut result = String::new();
    let mut used = 0;
    for character in text.chars() {
        let next = character.width().unwrap_or(0);
        if used + next > width.saturating_sub(1) {
            break;
        }
        result.push(character);
        used += next;
    }
    result.push('…');
    result
}

pub(super) fn pad(text: &str, width: usize) -> String {
    let text = clean(text);
    format!(
        "{}{}",
        text,
        " ".repeat(width.saturating_sub(display_width(&text)))
    )
}

pub(super) fn wrap(text: &str, width: usize) -> Vec<String> {
    let text = clean(text);
    let width = width.max(1);
    if text.is_empty() {
        return vec![String::new()];
    }
    let mut lines = Vec::new();
    let mut line = String::new();
    let mut used = 0;
    for character in text.chars() {
        let next = character.width().unwrap_or(0);
        if used + next > width && !line.is_empty() {
            lines.push(line);
            line = String::new();
            used = 0;
        }
        line.push(character);
        used += next;
    }
    if !line.is_empty() {
        lines.push(line);
    }
    lines
}

pub(super) fn usage_bar(percent: f64, width: usize) -> String {
    let eighths = ((percent.clamp(0.0, 100.0) / 100.0) * (width * 8) as f64).round() as usize;
    let filled = eighths / 8;
    let partial = ["", "▏", "▎", "▍", "▌", "▋", "▊", "▉"][eighths % 8];
    format!(
        "{}{}{}",
        "█".repeat(filled),
        partial,
        "░".repeat(width.saturating_sub(filled + usize::from(!partial.is_empty())))
    )
}

fn variable_kind(kind: &str) -> &str {
    match kind {
        "integer" => "整数",
        "binary" => "0/1",
        _ => "连续",
    }
}

/// Display-only range position. All authoritative values remain exact strings.
fn domain_position(value: &str, lower: &str, upper: &str) -> Option<f64> {
    let value = value.parse::<solver_core::Rational>().ok()?;
    let lower = lower.parse::<solver_core::Rational>().ok()?;
    let upper = upper.parse::<solver_core::Rational>().ok()?;
    // Subtract exactly first: nearby large integers can round to the same f64.
    let offset = value.checked_sub(lower).ok()?;
    let span = upper.checked_sub(lower).ok()?;
    if span.is_zero()
        || span.is_negative()
        || offset.is_negative()
        || upper.checked_sub(value).ok()?.is_negative()
    {
        return None;
    }
    let approximate = |v: solver_core::Rational| v.numerator() as f64 / v.denominator() as f64;
    let percent = approximate(offset) / approximate(span) * 100.0;
    percent.is_finite().then_some(percent)
}

fn unit_suffix(unit: &str) -> String {
    if unit.is_empty() {
        String::new()
    } else {
        format!(" [{}]", clean(unit))
    }
}

pub(super) fn expression(coefficients: &[String], model: &Model) -> String {
    let mut expression = String::new();
    for (index, coefficient) in coefficients.iter().take(model.variables.len()).enumerate() {
        if coefficient == "0" {
            continue;
        }
        let negative = coefficient.starts_with('-');
        let magnitude = coefficient.strip_prefix('-').unwrap_or(coefficient);
        if !expression.is_empty() {
            expression.push_str(if negative { " − " } else { " + " });
        } else if negative {
            expression.push('−');
        }
        if magnitude != "1" {
            expression.push_str(&clean(magnitude));
            expression.push_str(" × ");
        }
        expression.push_str(&format!("x{}", index + 1));
    }
    if expression.is_empty() {
        "0".into()
    } else {
        expression
    }
}

#[cfg(unix)]
const INPUT_LIMIT: usize = 64_000;

#[cfg(unix)]
impl Terminal {
    async fn read_interactive(&mut self, status: &str) -> io::Result<Option<String>> {
        let raw = RawTerminal::enter()?;
        // Reserve four rows, leaving the cursor on the input row. This tiny
        // composer stays below the transcript and never owns the full screen.
        if self.dashboard.is_none() {
            print!("\n\n\n\r\x1b[2A");
        }
        let mut buffer: Vec<char> = Vec::new();
        let mut cursor = 0;
        let mut history_index = self.history.len();
        let mut draft = Vec::new();
        let mut notice = None;
        loop {
            if crate::interrupt::take() {
                self.clear_composer()?;
                return Ok(Some(String::new()));
            }
            self.redraw(status, &buffer, cursor, notice.as_ref())?;
            // A bounded poll lets resource figures and terminal width update
            // while idle. Sampling itself is cached for at least 750 ms.
            if !byte_ready(500)? {
                continue;
            }
            let Some(byte) = read_byte()? else {
                self.clear_composer()?;
                drop(raw);
                return Ok(None);
            };
            notice = None;
            match byte {
                b'\r' | b'\n' => {
                    let line: String = buffer.iter().collect();
                    if line.trim() == "/voice" {
                        buffer.clear();
                        cursor = 0;
                        notice = Some(self.dictate(&mut buffer, &mut cursor).await?);
                        continue;
                    }
                    self.clear_composer()?;
                    drop(raw);
                    if let Some(board) = &self.dashboard {
                        let mut board = board.lock().unwrap_or_else(|e| e.into_inner());
                        board.message("你", &line);
                        if !line.starts_with('/') {
                            board.select(View::Conversation);
                        }
                    } else {
                        for (index, part) in line.split('\n').enumerate() {
                            self.line(
                                2,
                                &format!("{} {part}", if index == 0 { "›" } else { " " }),
                                Some(CYAN),
                            );
                        }
                        println!();
                    }
                    if !line.trim().is_empty() && self.history.last() != Some(&line) {
                        self.history.push(line.clone());
                        if self.history.len() > 100 {
                            self.history.remove(0);
                        }
                    }
                    return Ok(Some(line));
                }
                3 => {
                    self.clear_composer()?;
                    drop(raw);
                    if self.dashboard.is_none() {
                        self.line(2, "› ^C", Some(SLATE));
                    }
                    return Ok(Some(String::new()));
                }
                4 if buffer.is_empty() => {
                    self.clear_composer()?;
                    drop(raw);
                    return Ok(None);
                }
                4 if cursor < buffer.len() => {
                    buffer.remove(cursor);
                }
                1 => cursor = 0,
                5 => cursor = buffer.len(),
                2 => cursor = cursor.saturating_sub(1),
                6 => cursor = (cursor + 1).min(buffer.len()),
                11 => buffer.truncate(cursor),
                21 => {
                    buffer.drain(..cursor);
                    cursor = 0;
                }
                23 => {
                    let end = cursor;
                    while cursor > 0 && buffer[cursor - 1].is_whitespace() {
                        cursor -= 1;
                    }
                    while cursor > 0 && !buffer[cursor - 1].is_whitespace() {
                        cursor -= 1;
                    }
                    buffer.drain(cursor..end);
                }
                8 | 127 if cursor > 0 => {
                    cursor -= 1;
                    buffer.remove(cursor);
                }
                14 | 16 if self.dashboard.is_some() => {
                    self.dashboard
                        .as_ref()
                        .unwrap()
                        .lock()
                        .unwrap_or_else(|e| e.into_inner())
                        .next(byte == 16);
                }
                9 if buffer.is_empty() && self.dashboard.is_some() => {
                    self.dashboard
                        .as_ref()
                        .unwrap()
                        .lock()
                        .unwrap_or_else(|e| e.into_inner())
                        .next(false);
                }
                9 => {
                    let text: String = buffer.iter().collect();
                    if let Some(completion) = complete_command(&text) {
                        buffer = completion.chars().collect();
                        cursor = buffer.len();
                    }
                }
                27 => match escape_sequence()?.as_str() {
                    "[19~" => notice = Some(self.dictate(&mut buffer, &mut cursor).await?),
                    key @ ("OP" | "[11~" | "OQ" | "[12~" | "OR" | "[13~" | "OS" | "[14~"
                    | "[15~" | "[17~" | "[5~" | "[6~" | "[Z")
                        if self.dashboard.is_some() =>
                    {
                        let mut board = self
                            .dashboard
                            .as_ref()
                            .unwrap()
                            .lock()
                            .unwrap_or_else(|e| e.into_inner());
                        match key {
                            "OP" | "[11~" => board.select(View::Overview),
                            "OQ" | "[12~" => board.select(View::Model),
                            "OR" | "[13~" => board.select(View::Result),
                            "OS" | "[14~" => board.select(View::Evidence),
                            "[15~" => board.select(View::Conversation),
                            "[17~" => board.select(View::Help),
                            "[5~" => board.page(false),
                            "[6~" => board.page(true),
                            "[Z" => board.next(true),
                            _ => {}
                        }
                    }
                    "[A" | "OA" if history_index > 0 => {
                        if history_index == self.history.len() {
                            draft = buffer.clone();
                        }
                        history_index -= 1;
                        buffer = self.history[history_index].chars().collect();
                        cursor = buffer.len();
                    }
                    "[B" | "OB" if history_index < self.history.len() => {
                        history_index += 1;
                        buffer = if history_index == self.history.len() {
                            draft.clone()
                        } else {
                            self.history[history_index].chars().collect()
                        };
                        cursor = buffer.len();
                    }
                    "[C" | "OC" => cursor = (cursor + 1).min(buffer.len()),
                    "[D" | "OD" => cursor = cursor.saturating_sub(1),
                    "[H" | "OH" | "[1~" | "[7~" => cursor = 0,
                    "[F" | "OF" | "[4~" | "[8~" => cursor = buffer.len(),
                    "[3~" if cursor < buffer.len() => {
                        buffer.remove(cursor);
                    }
                    "[200~" => {
                        let pasted = read_paste()?;
                        for character in pasted.chars() {
                            if buffer.len() >= INPUT_LIMIT {
                                break;
                            }
                            buffer.insert(cursor, character);
                            cursor += 1;
                        }
                    }
                    _ => {}
                },
                byte if byte >= 32 && byte != 127 && buffer.len() < INPUT_LIMIT => {
                    if let Some(character) = read_character(byte)? {
                        if !character.is_control() {
                            buffer.insert(cursor, character);
                            cursor += 1;
                        }
                    }
                }
                _ => {}
            }
        }
    }

    fn clear_composer(&self) -> io::Result<()> {
        if self.dashboard.is_some() {
            return Ok(());
        }
        let mut stdout = io::stdout().lock();
        // Cursor is always on the second row. Erase only the live composer
        // below its first row, not previous conversation or scrollback.
        write!(stdout, "\r\x1b[1A\x1b[J")?;
        stdout.flush()
    }

    fn redraw(
        &self,
        status: &str,
        buffer: &[char],
        cursor: usize,
        notice: Option<&dictation::Notice>,
    ) -> io::Result<()> {
        let input: String = buffer.iter().collect();
        let status = notice.map_or(status, |note| note.status.as_str());
        let hint = notice.map_or_else(|| command_hint(&input), |note| note.hint.clone());
        if let Some(board) = &self.dashboard {
            let sample = self
                .diagnostics
                .lock()
                .unwrap_or_else(|e| e.into_inner())
                .sample(false);
            let metrics = format!(
                "CPU {} · RSS {} · oa 进程 · F1–F6 页面 · PgUp/PgDn 滚动",
                cpu_label(sample.cpu_percent),
                bytes_label(sample.resident_bytes)
            );
            return board
                .lock()
                .unwrap_or_else(|e| e.into_inner())
                .draw(status, buffer, cursor, &metrics, &hint);
        }
        let width = terminal_width().max(8);
        let available = width.saturating_sub(9).max(1);
        let visible: Vec<char> = buffer
            .iter()
            .map(|character| {
                if *character == '\n' {
                    '↵'
                } else {
                    *character
                }
            })
            .collect();
        let cell_width = |character: &char| character.width().unwrap_or(0);
        let mut start = cursor;
        let mut before = 0;
        while start > 0 && before + cell_width(&visible[start - 1]) <= available.saturating_sub(1) {
            start -= 1;
            before += cell_width(&visible[start]);
        }
        let mut end = start;
        let mut total = 0;
        while end < visible.len() && total + cell_width(&visible[end]) <= available {
            total += cell_width(&visible[end]);
            end += 1;
        }
        let text: String = visible[start..end].iter().collect();
        let status = if self.context.variables > 0 && notice.is_none() {
            // The caller knows the verified claim. Do not flatten infeasible,
            // merely feasible, or unverified results into a generic success.
            let state = status.split('·').next().unwrap_or(status).trim();
            format!(
                "● {state} · v{} · {} 变量 / {} 约束",
                self.context.revision, self.context.variables, self.context.constraints
            )
        } else {
            format!("● {status}")
        };
        let sample = self
            .diagnostics
            .lock()
            .unwrap_or_else(|poisoned| poisoned.into_inner())
            .sample(false);
        let mut footer = format!(
            "oa · CPU {} · RSS {}",
            cpu_label(sample.cpu_percent),
            bytes_label(sample.resident_bytes)
        );
        if width >= 105 {
            footer.push_str(&format!(" · 运行 {}", format_duration(sample.elapsed)));
        }
        if width >= 78 {
            footer.push_str(&format!(
                "  · 历史 {} 条 / {}",
                self.context.history_messages,
                format_bytes(self.context.history_bytes as u64)
            ));
        }
        let placeholder = if self.context.pending {
            "直接回答，知道多少说多少"
        } else if self.context.variables > 0 {
            "继续描述修改，或 /solve 求解"
        } else {
            "先说说你在纠结什么，或输入 /guide"
        };
        let shown = if buffer.is_empty() {
            clip(placeholder, available)
        } else {
            clean(&text)
        };
        let input_text = self.style(
            if buffer.is_empty() {
                "48;5;236;38;5;250"
            } else {
                "48;5;236;38;5;255"
            },
            &pad(&shown, available),
        );
        let outer = width.saturating_sub(3).max(5);
        let border_color = if self.context.pending { AMBER } else { CYAN };
        let border = |left: &str, label: &str, right: &str| {
            let title = clip(label, outer.saturating_sub(5));
            let fill = outer.saturating_sub(5 + display_width(&title));
            self.style(
                border_color,
                &format!("{left}─ {title} {}{right}", "─".repeat(fill)),
            )
        };
        let hint = pad(
            &clip(&hint, outer.saturating_sub(4)),
            outer.saturating_sub(4),
        );
        let mut stdout = io::stdout().lock();
        write!(stdout, "\r\x1b[1A\x1b[J {}", border("╭", &status, "╮"))?;
        write!(
            stdout,
            "\n\r\x1b[2K {} {}{input_text} {}",
            self.style(border_color, "│"),
            self.style("48;5;236;1;38;5;80", "› "),
            self.style(border_color, "│")
        )?;
        write!(
            stdout,
            "\n\r\x1b[2K {} {} {}",
            self.style(border_color, "│"),
            self.style(if input.starts_with('/') { CYAN } else { SLATE }, &hint),
            self.style(border_color, "│")
        )?;
        write!(stdout, "\n\r\x1b[2K {}", border("╰", &footer, "╯"))?;
        write!(stdout, "\r\x1b[2A\x1b[{}C", 5 + before)?;
        stdout.flush()
    }
}

#[cfg(unix)]
struct RawTerminal(libc::termios);

#[cfg(unix)]
impl RawTerminal {
    fn enter() -> io::Result<Self> {
        let mut original = std::mem::MaybeUninit::<libc::termios>::uninit();
        // SAFETY: tcgetattr initializes the provided termios on success.
        if unsafe { libc::tcgetattr(libc::STDIN_FILENO, original.as_mut_ptr()) } != 0 {
            return Err(io::Error::last_os_error());
        }
        let original = unsafe { original.assume_init() };
        let mut raw = original;
        raw.c_lflag &= !(libc::ECHO | libc::ICANON | libc::IEXTEN | libc::ISIG);
        raw.c_iflag &= !(libc::IXON | libc::ICRNL | libc::INLCR | libc::IGNCR);
        raw.c_cc[libc::VMIN] = 1;
        raw.c_cc[libc::VTIME] = 0;
        // SAFETY: raw is a valid termios initialized by tcgetattr.
        if unsafe { libc::tcsetattr(libc::STDIN_FILENO, libc::TCSANOW, &raw) } != 0 {
            return Err(io::Error::last_os_error());
        }
        let guard = Self(original);
        let mut stdout = io::stdout().lock();
        write!(stdout, "\x1b[?2004h")?;
        stdout.flush()?;
        Ok(guard)
    }
}

#[cfg(unix)]
impl Drop for RawTerminal {
    fn drop(&mut self) {
        // SAFETY: restore the valid terminal settings captured on entry.
        unsafe {
            libc::tcsetattr(libc::STDIN_FILENO, libc::TCSANOW, &self.0);
        }
        let mut stdout = io::stdout().lock();
        let _ = write!(stdout, "\x1b[?2004l");
        let _ = stdout.flush();
    }
}

#[cfg(unix)]
fn terminal_width() -> usize {
    let mut size = std::mem::MaybeUninit::<libc::winsize>::uninit();
    // SAFETY: TIOCGWINSZ writes winsize on success.
    if unsafe { libc::ioctl(libc::STDOUT_FILENO, libc::TIOCGWINSZ, size.as_mut_ptr()) } == 0 {
        let size = unsafe { size.assume_init() };
        if size.ws_col > 0 {
            return usize::from(size.ws_col);
        }
    }
    80
}

#[cfg(unix)]
fn read_byte() -> io::Result<Option<u8>> {
    let mut byte = 0u8;
    loop {
        // SAFETY: byte is writable for exactly one byte.
        let count = unsafe { libc::read(libc::STDIN_FILENO, (&mut byte as *mut u8).cast(), 1) };
        if count == 1 {
            return Ok(Some(byte));
        }
        if count == 0 {
            return Ok(None);
        }
        let error = io::Error::last_os_error();
        if error.kind() != io::ErrorKind::Interrupted {
            return Err(error);
        }
    }
}

#[cfg(unix)]
fn byte_ready(timeout_ms: i32) -> io::Result<bool> {
    let mut fd = libc::pollfd {
        fd: libc::STDIN_FILENO,
        events: libc::POLLIN,
        revents: 0,
    };
    // SAFETY: fd is a valid pollfd and count is one.
    let result = unsafe { libc::poll(&mut fd, 1, timeout_ms) };
    if result < 0 {
        let error = io::Error::last_os_error();
        if error.kind() == io::ErrorKind::Interrupted {
            return Ok(false);
        }
        return Err(error);
    }
    Ok(result > 0)
}

#[cfg(unix)]
fn escape_sequence() -> io::Result<String> {
    let mut bytes = Vec::new();
    while bytes.len() < 24 && byte_ready(30)? {
        let Some(byte) = read_byte()? else {
            break;
        };
        bytes.push(byte);
        if bytes.len() == 1 && byte != b'[' && byte != b'O' {
            break;
        }
        if bytes.len() > 1 && (0x40..=0x7e).contains(&byte) {
            break;
        }
    }
    Ok(String::from_utf8_lossy(&bytes).into_owned())
}

#[cfg(unix)]
fn read_character(first: u8) -> io::Result<Option<char>> {
    let length = match first {
        0..=127 => 1,
        0xc2..=0xdf => 2,
        0xe0..=0xef => 3,
        0xf0..=0xf4 => 4,
        _ => return Ok(None),
    };
    let mut bytes = vec![first];
    while bytes.len() < length {
        let Some(byte) = read_byte()? else {
            return Ok(None);
        };
        bytes.push(byte);
    }
    Ok(std::str::from_utf8(&bytes)
        .ok()
        .and_then(|text| text.chars().next()))
}

#[cfg(unix)]
fn read_paste() -> io::Result<String> {
    let mut bytes = Vec::new();
    let mut marker = Vec::new();
    const END: &[u8] = b"\x1b[201~";
    while let Some(byte) = read_byte()? {
        marker.push(byte);
        if marker == END {
            break;
        }
        while !END.starts_with(&marker) {
            if bytes.len() < INPUT_LIMIT * 4 {
                bytes.push(marker[0]);
            }
            marker.remove(0);
        }
    }
    Ok(String::from_utf8_lossy(&bytes)
        .replace("\r\n", "\n")
        .replace('\r', "\n")
        .chars()
        .filter(|character| *character == '\n' || !character.is_control())
        .collect())
}

const COMMANDS: &[(&str, &str)] = &[
    ("/guide", "整理和回顾需求"),
    ("/voice", "录音并用 Codex 转写 · F8"),
    ("/demo", "载入内置示例"),
    ("/model", "查看当前模型"),
    ("/solve", "确认模型、求解与核验"),
    ("/resources", "资源占用与余量"),
    ("/status", "CPU、内存与会话"),
    ("/retry", "重试建模"),
    ("/new", "开始新问题"),
    ("/history", "查看版本"),
    ("/undo", "撤回回答或恢复上一模型"),
    ("/save", "保存会话：/save PATH"),
    ("/load", "载入会话：/load PATH"),
    ("/export", "导出证据：/export PATH"),
    ("/verify", "核验证据：/verify PATH"),
    ("/clear", "清理屏幕"),
    ("/help", "所有命令与快捷键"),
    ("/quit", "退出"),
];

#[cfg(unix)]
fn complete_command(text: &str) -> Option<String> {
    if !text.starts_with('/') || text.contains(char::is_whitespace) {
        return None;
    }
    let matches: Vec<_> = COMMANDS
        .iter()
        .filter(|(command, _)| command.starts_with(text))
        .collect();
    if matches.len() == 1 {
        Some(matches[0].0.to_owned())
    } else {
        None
    }
}

#[cfg(unix)]
fn command_hint(text: &str) -> String {
    if text.starts_with("/demo ") {
        return "production · transport · projects · facility · quadratic · nonconvex · integer-quadratic · knapsack · assignment · tsp · tour · cvrp".into();
    }
    let first = text.split_whitespace().next().unwrap_or("");
    if !first.starts_with('/') {
        return "Enter 发送 · F8 语音 · / 命令 · ↑↓ 历史".into();
    }
    let matches: Vec<_> = COMMANDS
        .iter()
        .filter(|(command, _)| command.starts_with(first))
        .collect();
    match matches.as_slice() {
        [] => "未找到命令 · /help 查看全部".into(),
        [(command, description)] => format!("{command}  {description} · Tab 补全"),
        _ => matches
            .iter()
            .map(|(command, _)| *command)
            .collect::<Vec<_>>()
            .join("  "),
    }
}

#[cfg(not(unix))]
fn terminal_width() -> usize {
    80
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn solution_bars_show_position_within_bounds_not_a_share_of_other_variables() {
        assert!((domain_position("1/3", "0", "4/3").unwrap() - 25.0).abs() < 1e-10);
        assert_eq!(
            domain_position("9007199254740993", "9007199254740992", "9007199254740994"),
            Some(50.0)
        );
        assert_eq!(domain_position("-1", "0", "4"), None);
        assert_eq!(domain_position("5", "0", "4"), None);
        assert_eq!(domain_position("-2", "-4", "4"), Some(25.0));
        assert_eq!(domain_position("4", "4", "4"), None);
        assert_eq!(domain_position("invalid", "0", "1"), None);
        assert_eq!(usage_bar(25.0, 10), "██▌░░░░░░░");
        for percent in [-10.0, 0.0, 0.1, 33.3, 99.9, 100.0, 120.0] {
            assert_eq!(display_width(&usage_bar(percent, 10)), 10);
        }
    }

    #[test]
    fn displayed_external_text_cannot_inject_terminal_controls() {
        assert_eq!(clean("预算\x1b[2J\r\n\t\u{202e}abc"), "预算[2J   abc");
        assert_eq!(clean("甲 ≤ 10 元"), "甲 ≤ 10 元");
    }

    #[cfg(unix)]
    #[test]
    fn completion_requires_an_unambiguous_command() {
        assert_eq!(complete_command("/mod"), Some("/model".into()));
        assert_eq!(complete_command("/vo"), Some("/voice".into()));
        assert_eq!(complete_command("/v"), None);
        assert_eq!(complete_command("/s"), None);
        assert_eq!(complete_command("/save file"), None);
    }
}
