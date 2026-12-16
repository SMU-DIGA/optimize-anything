//! Full-screen presentation. Solver and verification decisions stay outside this module.
use crate::presentation::{self, ResultView};
use crate::terminal::{clean, clip, expression, usage_bar, wrap, SessionContext};
use prototype_api::optimization::{OptimizationResult, Problem};
use std::io::{self, Write};
use unicode_width::UnicodeWidthChar;

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum View {
    Overview,
    Model,
    Result,
    Evidence,
    Conversation,
    Help,
}
const VIEWS: [View; 6] = [
    View::Overview,
    View::Model,
    View::Result,
    View::Evidence,
    View::Conversation,
    View::Help,
];
const LABELS: [&str; 6] = ["总览", "模型", "结果", "核验证据", "对话", "帮助"];

#[derive(Clone, Copy, PartialEq, Eq)]
enum Tone {
    Base,
    Muted,
    Accent,
    Title,
    Panel,
    PanelMuted,
    PanelTitle,
    PanelAccent,
    Selected,
    Good,
    Warn,
    Error,
}
impl Tone {
    fn code(self) -> &'static str {
        match self {
            Self::Base => "48;5;234;38;5;252",
            Self::Muted => "48;5;234;38;5;245",
            Self::Accent => "48;5;234;38;5;80",
            Self::Title => "48;5;234;1;38;5;255",
            Self::Panel => "48;5;235;38;5;250",
            Self::PanelMuted => "48;5;235;38;5;245",
            Self::PanelTitle => "48;5;235;1;38;5;255",
            Self::PanelAccent => "48;5;235;38;5;80",
            Self::Selected => "48;5;24;1;38;5;87",
            Self::Good => "48;5;234;38;5;114",
            Self::Warn => "48;5;234;38;5;221",
            Self::Error => "48;5;234;38;5;203",
        }
    }
}
#[derive(Clone)]
struct Cell {
    text: String,
    tone: Tone,
}
struct Canvas {
    cells: Vec<Vec<Cell>>,
    width: usize,
    height: usize,
}
impl Canvas {
    fn new(width: usize, height: usize) -> Self {
        Self {
            cells: vec![
                vec![
                    Cell {
                        text: " ".into(),
                        tone: Tone::Base
                    };
                    width
                ];
                height
            ],
            width,
            height,
        }
    }
    fn fill(&mut self, y: usize, x: usize, width: usize, tone: Tone) {
        if y >= self.height {
            return;
        }
        for cell in self.cells[y].iter_mut().skip(x).take(width) {
            cell.tone = tone;
        }
    }
    fn text(&mut self, y: usize, x: usize, text: &str, tone: Tone, limit: usize) {
        if y >= self.height || x >= self.width {
            return;
        }
        let mut col = x;
        let end = (x + limit).min(self.width);
        for c in clean(text).chars() {
            let w = c.width().unwrap_or(0);
            if w == 0 {
                if col > x {
                    self.cells[y][col - 1].text.push(c);
                }
                continue;
            }
            if col + w > end {
                break;
            }
            self.cells[y][col] = Cell {
                text: c.to_string(),
                tone,
            };
            for k in 1..w {
                self.cells[y][col + k] = Cell {
                    text: String::new(),
                    tone,
                };
            }
            col += w;
        }
    }
    fn rows(&self, color: bool) -> Vec<String> {
        self.cells
            .iter()
            .map(|row| {
                let mut text = String::new();
                let mut last = None;
                for cell in row {
                    if color && last != Some(cell.tone) {
                        text.push_str(&format!("\x1b[0;{}m", cell.tone.code()));
                        last = Some(cell.tone);
                    }
                    text.push_str(&cell.text);
                }
                if color {
                    text.push_str("\x1b[0m");
                }
                text
            })
            .collect()
    }
}

#[derive(Clone)]
struct Outcome {
    heading: String,
    accepted: bool,
    objective: Option<String>,
    solution: Option<Vec<String>>,
    routes: Option<Vec<Vec<usize>>>,
    checks: Vec<(String, bool)>,
    message: String,
    global_bound: Option<String>,
    absolute_gap: Option<String>,
    progress: String,
    claim: String,
}
struct Line {
    text: String,
    tone: Tone,
}
struct Content {
    lines: Vec<Line>,
    width: usize,
}
impl Content {
    fn new(width: usize) -> Self {
        Self {
            lines: Vec::new(),
            width: width.max(2),
        }
    }
    fn add(&mut self, text: impl AsRef<str>, tone: Tone) {
        for line in wrap(text.as_ref(), self.width) {
            self.lines.push(Line { text: line, tone });
        }
    }
    fn gap(&mut self) {
        self.add("", Tone::Base);
    }
    fn section(&mut self, text: &str) {
        self.gap();
        self.add(text, Tone::Accent);
    }
}

pub struct Dashboard {
    pub context: SessionContext,
    pub view: View,
    provider: String,
    model: Option<Problem>,
    review: Option<String>,
    outcome: Option<Outcome>,
    messages: Vec<(String, String)>,
    scroll: usize,
    color: bool,
    active: bool,
    pub busy: Option<String>,
}
impl Dashboard {
    pub fn new(color: bool) -> Self {
        Self {
            context: SessionContext::default(),
            view: View::Overview,
            provider: String::new(),
            model: None,
            review: None,
            outcome: None,
            messages: Vec::new(),
            scroll: 0,
            color,
            active: false,
            busy: None,
        }
    }
    pub fn provider(&mut self, provider: &str) {
        self.provider = clean(provider);
    }
    pub fn context(&mut self, context: SessionContext) {
        if context.variables == 0 {
            if self.context.variables > 0 {
                self.select(View::Overview);
            }
            self.model = None;
            self.review = None;
            self.outcome = None;
        }
        // Reloading the same model starts a fresh session. Its JSON cannot
        // distinguish a reload from simply viewing the current model again.
        if context.pending || !context.has_result {
            self.outcome = None;
        }
        self.context = context;
    }
    pub fn select(&mut self, view: View) {
        self.view = view;
        self.scroll = 0;
    }
    pub fn next(&mut self, backwards: bool) {
        let index = VIEWS.iter().position(|v| *v == self.view).unwrap_or(0);
        self.select(VIEWS[(index + if backwards { 5 } else { 1 }) % 6]);
    }
    // Measure scroll from the bottom for conversations so that zero always
    // follows the latest question, including after the terminal is resized.
    fn scroll_from_end(&self) -> bool {
        self.view == View::Conversation
            || (self.view == View::Overview && self.model.is_none() && self.context.pending)
    }
    pub fn page(&mut self, down: bool) {
        self.scroll = if down != self.scroll_from_end() {
            self.scroll.saturating_add(8)
        } else {
            self.scroll.saturating_sub(8)
        };
    }
    pub fn message(&mut self, role: &str, text: &str) {
        if self.scroll_from_end() {
            self.scroll = 0;
        }
        self.messages.push((role.into(), text.into()));
        if self.messages.len() > 200 {
            self.messages.remove(0);
        }
    }
    pub fn clear(&mut self) {
        self.messages.clear();
        self.scroll = 0;
    }
    pub fn model(&mut self, model: &Problem, revision: usize) {
        self.model = Some(model.clone());
        self.review = None;
        self.context.revision = revision;
        self.select(View::Model);
    }
    pub fn review(&mut self, explanation: Option<&str>) {
        self.review = explanation
            .map(str::trim)
            .filter(|s| !s.is_empty())
            .map(str::to_owned);
    }
    pub fn result(&mut self, model: &Problem, envelope: &OptimizationResult) {
        self.model = Some(model.clone());
        let view = ResultView::from(envelope);
        let report = envelope.verification.as_ref();
        let accepted = report.is_some_and(|v| v.accepted);
        let claim = report.filter(|r| r.accepted).map(|r| r.claim.as_str());
        let heading = presentation::heading(claim);
        self.outcome = Some(Outcome {
            heading: heading.into(),
            accepted,
            objective: view.objective,
            solution: view.solution,
            routes: view.routes,
            global_bound: view.global_bound,
            absolute_gap: view.absolute_gap,
            progress: format!("{} · {}", view.algorithm, view.budget),
            claim: claim.unwrap_or("unverified").into(),
            checks: report
                .map(|r| {
                    r.checks
                        .iter()
                        .map(|c| (format!("{} · {}", c.name, c.detail), c.passed))
                        .collect()
                })
                .unwrap_or_default(),
            message: report.map(|r| r.message.clone()).unwrap_or(view.message),
        });
        self.select(View::Result);
    }
    fn content(&self, width: usize) -> Content {
        self.content_for(self.view, width)
    }

    fn content_for(&self, view: View, width: usize) -> Content {
        let mut out = Content::new(width);
        match view {
            View::Overview => {
                if let Some(model) = &self.model {
                    out.add("把目标变成可执行的方案。", Tone::Title);
                    out.add("描述问题 → 审阅模型 → 精确求解与核验", Tone::Muted);
                    out.gap();
                    out.add(format!("当前模型   {}", model.name()), Tone::Accent);
                    out.add(
                        format!(
                            "{} 个变量    {} 条约束    v{}",
                            model.variables().len(),
                            model.constraint_count(),
                            self.context.revision
                        ),
                        Tone::Base,
                    );
                    if let Some(result) = &self.outcome {
                        out.section(&result.heading);
                        if let Some(value) = &result.objective {
                            out.add(
                                format!("目标值  {value} {}", presentation::objective_unit(model)),
                                Tone::Good,
                            );
                        }
                    } else if self.context.pending {
                        out.add(
                            "最新需求尚未形成模型，可继续补充或用 /undo 恢复。",
                            Tone::Warn,
                        );
                    } else {
                        out.add("下一步  /solve 确认并求解", Tone::Muted);
                    }
                } else if !self.context.pending {
                    out.add("你正在纠结什么决定？", Tone::Title);
                    out.add("比如「明天出摊，两种面包各做多少合适？」", Tone::Base);
                    out.add("先说个大概，数字可以慢慢补。", Tone::Muted);
                    out.add("/guide  在本地一步步整理需求", Tone::Accent);
                }
                if !self.messages.is_empty() {
                    out.section("最近对话");
                }
                for (role, text) in self
                    .messages
                    .iter()
                    .rev()
                    .take(3)
                    .collect::<Vec<_>>()
                    .into_iter()
                    .rev()
                {
                    out.add(
                        format!("{role}  {text}"),
                        if role == "你" {
                            Tone::Accent
                        } else {
                            Tone::Base
                        },
                    );
                }
                if self.model.is_none() && !self.context.pending {
                    out.section("试试现成的例子");
                    out.add("/demo production     生产规划", Tone::Base);
                    out.add("/demo transport      运输调度", Tone::Base);
                    out.add("/demo projects       项目选择", Tone::Base);
                    out.add("/demo facility       设施选址", Tone::Base);
                    out.add("/demo quadratic      凸二次规划", Tone::Base);
                    out.add("/demo nonconvex      非凸全局界", Tone::Base);
                    out.add("/demo integer-quadratic  整数二次", Tone::Base);
                    out.add("/demo knapsack / assignment / tsp / tour / cvrp", Tone::Base);
                }
            }
            View::Model => {
                if let Some(problem) = &self.model {
                    let next_step = if self.context.pending {
                        "上一版模型 · 补充需求或用 /undo 恢复"
                    } else {
                        "/solve 确认求解 · 或输入修改要求"
                    };
                    if self.context.pending {
                        out.add("最新需求尚未形成模型，以下为上一版。", Tone::Warn);
                    } else if let Some(review) = &self.review {
                        // Keep the formula in view even when the explanation is long.
                        out.add(
                            clip(review, width.saturating_mul(2).saturating_sub(1)),
                            Tone::Accent,
                        );
                    }
                    let Some(model) = problem.as_linear() else {
                        for line in presentation::review_lines(problem) {
                            out.add(line, Tone::Base);
                        }
                        out.section(next_step);
                        return out;
                    };
                    out.add(
                        format!(
                            "{}  {}",
                            if model.sense == "min" { "MIN" } else { "MAX" },
                            expression(&model.objective, model)
                        ),
                        Tone::Title,
                    );
                    if let Some(unit) = &model.objective_unit {
                        out.add(format!("目标单位  {unit}"), Tone::Muted);
                    }
                    out.section("决策变量");
                    for (i, var) in model.variables.iter().enumerate() {
                        let kind = match var.kind.as_str() {
                            "integer" => "整数",
                            "binary" => "0/1",
                            _ => "连续",
                        };
                        out.add(
                            format!(
                                "x{}  {}  ·  {}  ·  {} … {} {}",
                                i + 1,
                                var.name,
                                kind,
                                var.lower,
                                var.upper,
                                var.unit.as_deref().unwrap_or("")
                            ),
                            Tone::Base,
                        );
                    }
                    out.section("约束");
                    for c in &model.constraints {
                        let relation = match c.relation.as_str() {
                            "le" => "≤",
                            "ge" => "≥",
                            _ => "=",
                        };
                        out.add(&c.name, Tone::Muted);
                        out.add(
                            format!(
                                "  {} {relation} {}",
                                expression(&c.coefficients, model),
                                c.rhs
                            ),
                            Tone::Base,
                        );
                    }
                    if !model.assumptions.is_empty() {
                        out.section("假设与解释");
                    }
                    for text in &model.assumptions {
                        out.add(format!("· {text}"), Tone::Muted);
                    }
                    out.section(next_step);
                } else {
                    out.add("还没有模型。描述你的问题，或输入 /demo。", Tone::Muted);
                }
            }
            View::Result => {
                if let (Some(model), Some(result)) = (&self.model, &self.outcome) {
                    out.add(
                        &result.heading,
                        if result.accepted {
                            Tone::Good
                        } else {
                            Tone::Warn
                        },
                    );
                    if let Some(value) = &result.objective {
                        out.gap();
                        out.add(
                            format!("目标值  {value}  {}", presentation::objective_unit(model)),
                            Tone::Title,
                        );
                    }
                    if let Some(bound) = &result.global_bound {
                        out.add(
                            format!(
                                "已核验全局{}  {bound}",
                                if presentation::sense(model) == "min" {
                                    "下界"
                                } else {
                                    "上界"
                                }
                            ),
                            Tone::Accent,
                        );
                    }
                    if let Some(gap) = &result.absolute_gap {
                        out.add(format!("已核验绝对误差  {gap}（精确值）"), Tone::Accent);
                    }
                    out.add(&result.progress, Tone::Muted);
                    if let Some(routes)=&result.routes {
                        for line in presentation::route_lines(model,routes){out.add(line,Tone::Base);}
                    } else if let Some(solution) = &result.solution {
                        out.section("决策方案");
                        for (var, value) in model.variables().iter().zip(solution) {
                            out.add(
                                format!(
                                    "{}   {value} {}",
                                    var.name,
                                    var.unit.as_deref().unwrap_or("")
                                ),
                                Tone::Base,
                            );
                        }
                        if result.accepted {
                            if let Some(resources) = presentation::affine_model(model)
                                .and_then(|linear| crate::resources::analyze(linear, solution).ok())
                            {
                                out.section("资源占用");
                                for row in resources.rows {
                                    let tone = if row.binding { Tone::Warn } else { Tone::Good };
                                    if let Some(percent) = row.usage_percent {
                                        out.add(format!("{}  {percent:.1}%", row.name), Tone::Base);
                                        out.add(
                                            usage_bar(percent, width.saturating_sub(2).min(36)),
                                            tone,
                                        );
                                        out.add(
                                            format!(
                                                "已用 {} / 上限 {} · 剩余 {}",
                                                row.activity, row.limit, row.margin
                                            ),
                                            Tone::Muted,
                                        );
                                    } else {
                                        out.add(
                                            format!(
                                                "{}  实际 {} · 余量 {}",
                                                row.name, row.activity, row.margin
                                            ),
                                            tone,
                                        );
                                    }
                                }
                            }
                        }
                    }
                    out.section("F4 查看核验证据 · /export PATH 导出");
                } else if self.context.pending {
                    out.add("最新需求尚未形成模型，请查看对话并继续补充。", Tone::Warn);
                } else {
                    out.add("尚无当前模型的结果。审阅模型后输入 /solve。", Tone::Muted);
                }
            }
            View::Evidence => {
                out.add("正确性依据", Tone::Title);
                out.add(
                    "保证来自与原始模型匹配的证书，以及独立重算的条件。",
                    Tone::Muted,
                );
                out.gap();
                out.add("Rust 检查器：独立重算证书条件", Tone::Accent);
                out.add("Rust 实现尚未形式化证明。", Tone::Muted);
                out.add("形式化实现证明：此会话尚未执行", Tone::Warn);
                out.add(
                    "证书可通过 /export 导出，再用 verify 命令独立复验。",
                    Tone::Muted,
                );
                if let Some(result) = &self.outcome {
                    out.section(&result.heading);
                    out.add(format!("核验结论 · {}", result.claim), Tone::Accent);
                    out.add(&result.message, Tone::Base);
                    for (name, passed) in &result.checks {
                        out.add(
                            format!("{} {name}", if *passed { "✓" } else { "!" }),
                            if *passed { Tone::Good } else { Tone::Error },
                        );
                    }
                } else {
                    out.section("求解后这里会显示实际核验项目。");
                }
            }
            View::Conversation => {
                if self.messages.is_empty() {
                    out.add("对话从下方开始。", Tone::Muted);
                }
                for (index, (role, text)) in self.messages.iter().enumerate() {
                    if index > 0 {
                        out.gap();
                    }
                    out.add(
                        role,
                        if role == "错误" {
                            Tone::Error
                        } else {
                            Tone::Accent
                        },
                    );
                    for line in text.lines() {
                        out.add(line, Tone::Base);
                    }
                }
            }
            View::Help => {
                for (title, body) in [
                    (
                        "导航",
                        "F1–F6 切换页面 · 空输入时 Tab 下一页 · Shift-Tab 上一页",
                    ),
                    ("阅读", "PgUp / PgDn 滚动当前页面。窄窗口会收起侧栏。"),
                    ("输入", "Enter 发送 · ↑↓ 历史 · ←→ 移动 · Tab 补全命令"),
                    (
                        "编辑",
                        "Ctrl-A/E 行首尾 · Ctrl-U/K 删除 · Ctrl-C 清空 · Ctrl-D 空行退出",
                    ),
                    ("取消", "建模或求解时 Ctrl-C 取消当前任务，保留会话。"),
                    ("起步", "/guide 在本地一步步整理需求"),
                    ("语音", "F8 或 /voice 开始录音，F8 或 Enter 发给 Codex 转写，Esc 取消。核对草稿后再提交。"),
                    (
                        "建模",
                        "/demo [名称] · /model · /solve · /retry · /undo · /new",
                    ),
                    (
                        "会话",
                        "/save PATH · /load PATH · /history · /clear · /quit",
                    ),
                    ("证据", "/resources · /status · /export PATH · /verify PATH"),
                    (
                        "显示",
                        "启动时使用 --inline 可切换到滚动对话模式。--no-color 关闭颜色。",
                    ),
                ] {
                    out.section(title);
                    out.add(body, Tone::Base);
                }
            }
        }
        out
    }
    fn frame(
        &mut self,
        (width, height): (usize, usize),
        status: &str,
        input: &[char],
        cursor: usize,
        metrics: &str,
        hint: &str,
    ) -> (Canvas, Option<(usize, usize)>) {
        let w = width.saturating_sub(1).max(1);
        let h = height.max(1);
        let mut canvas = Canvas::new(w, h);
        if w < 24 || h < 12 {
            // A resize must never hide an active microphone behind branding.
            canvas.text(
                0,
                0,
                self.busy.as_deref().unwrap_or(status),
                Tone::Accent,
                w,
            );
            canvas.text(1, 0, hint, Tone::Muted, w);
            canvas.text(3, 0, "请放大窗口（至少 25×12）", Tone::Warn, w);
            canvas.text(5, 0, "输入仍保留", Tone::Muted, w);
            return (canvas, None);
        }
        canvas.fill(0, 0, w, Tone::Panel);
        canvas.fill(1, 0, w, Tone::Panel);
        canvas.text(1, 2, "◈ Optimize Anything", Tone::PanelTitle, w - 3);
        if w >= 70 {
            canvas.text(1, w - 25, "OPTIMIZATION WORKSPACE", Tone::Muted, 24);
        }
        canvas.text(2, 0, &"─".repeat(w), Tone::Muted, w);
        let sidebar = if w >= 87 { 22 } else { 0 };
        let x = sidebar + 2;
        let content_width = w.saturating_sub(x + 2).max(2);
        let input_top = h - 5;
        let view_index = VIEWS.iter().position(|v| *v == self.view).unwrap_or(0);
        if sidebar > 0 {
            for y in 3..input_top {
                canvas.fill(y, 0, sidebar, Tone::Panel);
            }
            canvas.text(4, 2, "工作空间", Tone::PanelMuted, 18);
            let spacing = if h >= 30 { 2 } else { 1 };
            for (i, label) in LABELS.iter().enumerate() {
                let y = 6 + i * spacing;
                if y >= input_top {
                    break;
                }
                let tone = if i == view_index {
                    Tone::Selected
                } else {
                    Tone::Panel
                };
                canvas.fill(y, 1, sidebar - 2, tone);
                canvas.text(
                    y,
                    2,
                    &format!(
                        "{}  F{}  {label}",
                        if i == view_index { "▸" } else { " " },
                        i + 1
                    ),
                    tone,
                    sidebar - 3,
                );
            }
            if h >= 30 {
                canvas.text(input_top - 5, 2, "当前会话", Tone::PanelMuted, 18);
                canvas.text(
                    input_top - 4,
                    2,
                    &format!(
                        "v{} · {} 变量",
                        self.context.revision, self.context.variables
                    ),
                    Tone::Panel,
                    18,
                );
                canvas.text(
                    input_top - 3,
                    2,
                    &format!("{} 条约束", self.context.constraints),
                    Tone::Panel,
                    18,
                );
                canvas.text(input_top - 2, 2, &clip(&self.provider, 18), Tone::Panel, 18);
            }
        }
        let title = if sidebar == 0 {
            format!("F{} {}  · Tab 切换", view_index + 1, LABELS[view_index])
        } else {
            LABELS[view_index].into()
        };
        canvas.text(4, x, &title, Tone::Title, content_width);
        let subtitle = self
            .model
            .as_ref()
            .map(|m| m.name())
            .unwrap_or("把目标变成可执行的方案。");
        canvas.text(
            5,
            x,
            &clip(subtitle, content_width),
            Tone::Muted,
            content_width,
        );
        let visible_height = input_top.saturating_sub(8);
        let split = width >= 120 && matches!(self.view, View::Model | View::Result);
        let left_width = if split {
            (content_width - 3) / 2
        } else {
            content_width
        };
        let content = if split {
            self.content_for(View::Model, left_width)
        } else {
            self.content(content_width)
        };
        let right = split.then(|| self.content_for(View::Result, content_width - left_width - 3));
        let line_count = content
            .lines
            .len()
            .max(right.as_ref().map_or(0, |c| c.lines.len()));
        let maximum = line_count.saturating_sub(visible_height.max(1));
        self.scroll = self.scroll.min(maximum);
        let first_line = if self.scroll_from_end() {
            maximum - self.scroll
        } else {
            self.scroll
        };
        if split {
            canvas.text(4, x, "模型", Tone::Title, left_width);
            canvas.text(
                4,
                x + left_width + 3,
                "求解结果",
                Tone::Title,
                content_width - left_width - 3,
            );
            canvas.text(
                5,
                x + left_width + 3,
                "精确值 · 独立证书核验",
                Tone::Muted,
                content_width - left_width - 3,
            );
            for y in 4..input_top - 1 {
                canvas.text(y, x + left_width + 1, "│", Tone::Muted, 1);
            }
        }
        for (offset, line) in content
            .lines
            .iter()
            .skip(first_line)
            .take(visible_height)
            .enumerate()
        {
            canvas.text(7 + offset, x, &line.text, line.tone, left_width);
        }
        if let Some(right) = right {
            for (offset, line) in right
                .lines
                .iter()
                .skip(first_line)
                .take(visible_height)
                .enumerate()
            {
                canvas.text(
                    7 + offset,
                    x + left_width + 3,
                    &line.text,
                    line.tone,
                    content_width - left_width - 3,
                );
            }
        }
        if maximum > 0 {
            canvas.text(
                input_top - 1,
                x,
                &format!(
                    "{}–{} / {}  · PgUp / PgDn",
                    first_line + 1,
                    (first_line + visible_height).min(line_count),
                    line_count
                ),
                Tone::Muted,
                content_width,
            );
        }
        canvas.text(input_top, 0, &"─".repeat(w), Tone::Accent, w);
        canvas.text(
            input_top + 1,
            2,
            &clip(self.busy.as_deref().unwrap_or(status), w - 4),
            if self.busy.is_some() {
                Tone::Warn
            } else {
                Tone::Accent
            },
            w - 4,
        );
        let available = w.saturating_sub(7);
        let visible: Vec<char> = input
            .iter()
            .map(|c| if *c == '\n' { '↵' } else { *c })
            .collect();
        let mut start = cursor.min(visible.len());
        let mut before = 0;
        while start > 0 {
            let next = visible[start - 1].width().unwrap_or(0);
            if before + next > available.saturating_sub(1) {
                break;
            }
            start -= 1;
            before += next;
        }
        let text: String = visible[start..].iter().collect();
        canvas.fill(input_top + 2, 1, w - 2, Tone::Panel);
        canvas.text(input_top + 2, 2, "›", Tone::PanelAccent, 1);
        canvas.text(
            input_top + 2,
            4,
            &clip(
                if !input.is_empty() {
                    &text
                } else if self.context.pending {
                    "直接回答，知道多少说多少"
                } else if self.model.is_none() {
                    "先说说你在纠结什么，或输入 /guide"
                } else {
                    "说说想改的地方，或输入 /solve 求解"
                },
                available,
            ),
            if input.is_empty() {
                Tone::PanelMuted
            } else {
                Tone::Panel
            },
            available,
        );
        canvas.text(input_top + 3, 2, &clip(hint, w - 4), Tone::Muted, w - 4);
        canvas.text(input_top + 4, 2, &clip(metrics, w - 4), Tone::Muted, w - 4);
        let cursor = if self.busy.is_none() {
            Some((input_top + 2, 4 + before))
        } else {
            None
        };
        (canvas, cursor)
    }
    pub fn draw(
        &mut self,
        status: &str,
        input: &[char],
        cursor: usize,
        metrics: &str,
        hint: &str,
    ) -> io::Result<()> {
        let (canvas, cursor) = self.frame(dimensions(), status, input, cursor, metrics, hint);
        let mut stdout = io::stdout().lock();
        if !self.active {
            write!(stdout, "\x1b[?1049h\x1b[2J")?;
            self.active = true;
        }
        write!(stdout, "\x1b[?25l")?;
        for (y, row) in canvas.rows(self.color).iter().enumerate() {
            write!(stdout, "\x1b[{};1H{row}\x1b[K", y + 1)?;
        }
        if let Some((y, x)) = cursor {
            write!(stdout, "\x1b[{};{}H\x1b[?25h", y + 1, x + 1)?;
        }
        stdout.flush()
    }
}
impl Drop for Dashboard {
    fn drop(&mut self) {
        if self.active {
            let mut out = io::stdout().lock();
            let _ = write!(out, "\x1b[?25h\x1b[?1049l");
            let _ = out.flush();
        }
    }
}
#[cfg(unix)]
fn dimensions() -> (usize, usize) {
    let mut size = std::mem::MaybeUninit::<libc::winsize>::uninit();
    // SAFETY: ioctl initializes winsize on success.
    if unsafe { libc::ioctl(libc::STDOUT_FILENO, libc::TIOCGWINSZ, size.as_mut_ptr()) } == 0 {
        let size = unsafe { size.assume_init() };
        if size.ws_col > 0 && size.ws_row > 0 {
            return (size.ws_col as usize, size.ws_row as usize);
        }
    }
    (80, 24)
}
#[cfg(not(unix))]
fn dimensions() -> (usize, usize) {
    (80, 24)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::terminal::display_width;

    fn screen(board: &mut Dashboard, width: usize) -> String {
        board
            .frame((width, 24), "", &[], 0, "", "")
            .0
            .rows(false)
            .join("\n")
    }

    #[test]
    fn conversation_follows_new_questions_and_allows_paging_back() {
        let mut board = Dashboard::new(false);
        for _ in 0..8 {
            board.message("你", "我每天都要出摊。");
        }
        let question = "每天能做多少个面包？";
        board.message("助手", question);
        board.select(View::Conversation);
        assert!(screen(&mut board, 80).contains(question));
        board.page(false);
        let earlier = screen(&mut board, 80);
        assert!(!earlier.contains(question));
        assert_eq!(earlier, screen(&mut board, 80));
        board.page(true);
        assert!(screen(&mut board, 80).contains(question));
        board.page(false);
        board.select(View::Conversation);
        assert!(screen(&mut board, 40).contains(question));
        board.page(false);
        board.message("助手", "烤箱一次能放几个？");
        assert!(screen(&mut board, 40).contains("烤箱一次能放几个？"));
    }

    #[test]
    fn overview_puts_clarifications_ahead_of_the_starting_examples() {
        let mut board = Dashboard::new(false);
        let opening = screen(&mut board, 80);
        assert!(opening.contains("你正在纠结什么决定"));
        assert!(opening.contains("/guide"));
        assert!(opening.contains("/demo production"));
        board.context(SessionContext {
            pending: true,
            ..Default::default()
        });
        board.message("你", &"出摊卖面包".repeat(100));
        board.message("助手", "每天能做多少个面包？");
        let pending = screen(&mut board, 40);
        assert!(pending.contains("每天能做多少个面包？"));
        assert!(!pending.contains("/demo production"));
    }

    #[test]
    fn model_review_leaves_room_for_the_formula_and_hides_stale_explanations() {
        let model: Problem =
            serde_json::from_str(include_str!("../../../examples/production.json")).unwrap();
        let mut board = Dashboard::new(false);
        board.model(&model, 1);
        board.review(Some("  "));
        assert!(board.content(40).lines[0].text.starts_with("MAX"));
        board.review(Some(&"按每天的利润安排产量。".repeat(20)));
        let content = board.content(40);
        assert!(content.lines[0].text.starts_with("按每天的利润"));
        assert!(content.lines[2].text.starts_with("MAX"));
        board.context(SessionContext {
            variables: 2,
            pending: true,
            ..Default::default()
        });
        assert!(!screen(&mut board, 80).contains("按每天的利润"));
    }

    #[test]
    fn recording_status_stays_visible_after_a_resize() {
        let mut board = Dashboard::new(false);
        let (frame, _) = board.frame((20, 2), "录音中", &[], 0, "", "Esc 取消");
        let rows = frame.rows(false);
        assert!(rows[0].contains("录音中"));
        assert!(rows[1].contains("Esc 取消"));
    }

    #[test]
    fn every_view_fits_small_and_large_screens_with_chinese_input() {
        let model: Problem =
            serde_json::from_str(include_str!("../../../examples/production.json")).unwrap();
        let mut board = Dashboard::new(false);
        board.model(&model, 1);
        board.result(&model, &prototype_api::optimization::solve_problem(&model));
        let input: Vec<char> = "修改设备时间和总产量约束".chars().collect();
        for (width, height) in [(12, 8), (40, 12), (40, 24), (80, 24), (100, 32), (140, 45)] {
            for view in VIEWS {
                board.select(view);
                let (frame, cursor) = board.frame(
                    (width, height),
                    "已核验",
                    &input,
                    input.len(),
                    "CPU 1% · RSS 10 MiB",
                    "Enter 发送",
                );
                assert_eq!(frame.rows(false).len(), height);
                for row in frame.rows(false) {
                    assert!(display_width(&row) < width, "{row}");
                    assert!(!row.contains('\x1b'));
                }
                if let Some((y, x)) = cursor {
                    assert!(y < height && x < width - 1);
                }
            }
        }
    }
    #[test]
    fn pending_changes_remove_old_results_without_claiming_lean_verification() {
        let model: Problem =
            serde_json::from_str(include_str!("../../../examples/production.json")).unwrap();
        let mut board = Dashboard::new(false);
        board.result(&model, &prototype_api::optimization::solve_problem(&model));
        board.select(View::Evidence);
        assert!(board
            .content(80)
            .lines
            .iter()
            .any(|l| l.text.contains("此会话尚未执行")));
        board.context(SessionContext {
            variables: 2,
            pending: true,
            ..Default::default()
        });
        assert!(board.outcome.is_none());
        for view in [View::Overview, View::Model, View::Result] {
            let content = board.content_for(view, 80);
            assert!(content
                .lines
                .iter()
                .any(|line| line.text.contains("尚未形成模型")));
            assert!(content
                .lines
                .iter()
                .all(|line| !line.text.contains("/solve")));
        }
    }
}
