mod dashboard;
mod interrupt;
mod metrics;
mod models;
mod mps;
mod presentation;
mod resources;
mod routes;
mod session;
mod terminal;
mod visual;
#[cfg(unix)]
mod voice;

use prototype_api::optimization::{
    verify_evidence_details, EvidenceBundle, OptimizationResult, Problem, VerifiedDetails,
};
use prototype_server::ModelingService;
use serde::Serialize;
use session::Session;

use std::io::{Read, Write};
use std::path::{Path, PathBuf};
use terminal::Terminal;

const FILE_LIMIT: u64 = 8 * 1024 * 1024;
const USAGE: &str = "Optimize Anything — 终端优化助手

用法：
  optimize-anything                         开始对话
  optimize-anything '描述你的优化问题'        从一段需求开始
  optimize-anything --demo [production|quadratic|nonconvex|knapsack|assignment|tsp|tour|cvrp]
  optimize-anything --load PATH              恢复会话或导入模型
  optimize-anything solve MODEL.json [--json] [--output CERT.json]
  optimize-anything solve MODEL.mps [--time-limit SECONDS] [--json]
  optimize-anything solve MODEL.mps --prove [--time-limit SECONDS] [--adaptive|--tree|--no-tree] [--joint] [--hybrid] [--json] [--output CERT.json]
  optimize-anything solve ROUTES.vrp|TOUR.tsp [--time-limit SECONDS] [--json] [--output CERT.json]
  optimize-anything verify CERT.json --model MODEL.mps|ROUTES.vrp|TOUR.tsp [--json]
  optimize-anything verify CERT.json [--json]
  optimize-anything --no-color               禁用颜色
  optimize-anything --inline                 使用滚动对话模式

若已安装短命令，oa 与 optimize-anything 等效。
MPS 默认只求解，较久没有改进时提前返回，方案会精确核验，并尽量给出离最优最多差多少。加 --prove 才专门尝试逐题证明，需要 Python 和 HiGHS。
--output 及以下各选项也会启用 --prove。符合条件的 MPS 默认启用多层分支切割。使用 --no-tree 可跳过，--tree 显式启用。--adaptive 先试用自适应搜索。
MPS 可用 --joint 试验联合调整整数决策和连续用量。可能增加用时，仍按原模型核验。
MPS 求解默认限时 10 秒。--time-limit 可设为 1 到 3600 秒，使用 --prove 时为 10 到 600 秒，各搜索阶段的用时等比放大。
路线文件采用 CVRPLIB、VRPLIB（含时间窗、取送货）和 TSPLIB 格式，--time-limit 可设为 1 到 3600 秒，默认 30 秒。
JSON 路线模型默认最多搜索 10 秒，也可用 --time-limit 调整。证明最优后会提前结束。

不知道怎么描述时输入 /guide，或直接说一句你拿不准的事。/help 查看命令。
交互终端按 F8 或输入 /voice 录音，停止后由 Codex 转写，核对文字后再提交。
自然语言建模可配置 OA_AGENT=codex、
OA_AGENT=claude 或 LLM_BASE_URL / LLM_MODEL / LLM_API_KEY。
未配置时仍可运行本地示例、导入模型并求解。";

/// Start the terminal agent. Both command names share this entry point.
#[tokio::main(worker_threads = 2)]
pub async fn run_cli() {
    if let Err(error) = run().await {
        eprintln!("错误：{}", safe_text(&error));
        std::process::exit(1);
    }
}

async fn run() -> Result<(), String> {
    let mut args: Vec<String> = std::env::args().skip(1).collect();
    let no_color = args.iter().any(|arg| arg == "--no-color");
    let inline = args.iter().any(|arg| arg == "--inline");
    args.retain(|arg| arg != "--no-color" && arg != "--inline");
    if matches!(
        args.first().map(String::as_str),
        Some("--help" | "-h" | "help")
    ) {
        println!("{USAGE}");
        return Ok(());
    }
    if matches!(args.first().map(String::as_str), Some("--version" | "-V")) {
        println!("optimize-anything {}", env!("CARGO_PKG_VERSION"));
        return Ok(());
    }
    let mut terminal = Terminal::new(
        no_color,
        !inline && !matches!(args.first().map(String::as_str), Some("solve" | "verify")),
    );
    if matches!(args.first().map(String::as_str), Some("solve" | "verify")) {
        return batch(&args, &terminal);
    }
    let _interrupts = terminal
        .interactive()
        .then(interrupt::Interrupts::install)
        .transpose()
        .map_err(|error| format!("无法接收终端取消操作：{error}"))?;
    let mut session = Session::default();
    let mut initial = None;
    match args.first().map(String::as_str) {
        None => {}
        Some("--demo") if args.len() <= 2 => {
            session = Session::from_model(demo(
                args.get(1).map(String::as_str).unwrap_or("production"),
            )?)?;
        }
        Some("--load") if args.len() == 2 => session = load_session(Path::new(&args[1]))?,
        Some(arg) if arg.starts_with('-') => {
            return Err(format!(
                "未知选项或缺少参数：{arg}。运行 optimize-anything --help 查看用法。"
            ))
        }
        Some(_) => initial = Some(args.join(" ")),
    }
    let service = ModelingService::from_env()?;
    terminal.banner(service.provider_label());
    if !service.configured() {
        terminal.message("本地模式可整理需求、填写产量模板或运行 /demo。\n自由对话建模可设置 OA_AGENT=codex 或 OA_AGENT=claude。");
    }
    show_model(&terminal, &session);
    if let Some(text) = initial {
        if let Err(error) = generate(&mut terminal, &service, &mut session, Some(text)).await {
            terminal.error(&error);
        }
    }
    loop {
        terminal.sync_session(&session);
        let Some(line) = terminal
            .read_line(prompt_status(&session))
            .await
            .map_err(|e| format!("读取终端失败：{e}"))?
        else {
            break;
        };
        let line = line.trim();
        if line.is_empty() {
            continue;
        }
        if !line.starts_with('/') {
            if let Err(error) =
                generate(&mut terminal, &service, &mut session, Some(line.into())).await
            {
                terminal.error(&error);
            }
            continue;
        }
        let (command, argument) = line.split_once(char::is_whitespace).unwrap_or((line, ""));
        let argument = argument.trim();
        if matches!(command, "/quit" | "/exit") && argument.is_empty() {
            break;
        }
        let outcome = match command {
            "/retry" if argument.is_empty() => {
                generate(&mut terminal, &service, &mut session, None).await
            }
            "/solve" if argument.is_empty() => solve_interactive(&terminal, &mut session).await,
            _ => command_sync(&terminal, &mut session, command, argument),
        };
        if let Err(error) = outcome {
            terminal.error(&error);
        }
    }
    terminal.message("会话结束。使用 /save 保存的会话可通过 optimize-anything --load 恢复。");
    Ok(())
}

fn prompt_status(session: &Session) -> &'static str {
    if session.unanswered_turn().is_some() {
        "请求未完成 · /retry 重试"
    } else if session.pending {
        "待补充需求"
    } else if let Some(result) = &session.result {
        match result
            .verification
            .as_ref()
            .filter(|report| report.accepted)
            .map(|report| report.claim.as_str())
        {
            Some("exact_optimal" | "exact_integer_optimal" | "exact_convex_quadratic_optimal") => {
                "已核验最优 · 可继续修改"
            }
            Some("exact_feasible") => "已核验可行 · 尚未证明最优",
            Some("certified_global_gap") => "已核验全局界与误差 · 可继续修改",
            Some("exact_infeasible" | "exact_integer_infeasible") => "已核验不可行 · 可修改约束",
            _ => "尚无已核验结论 · 可修改后重试",
        }
    } else if session.model.is_some() {
        "模型待审阅 · /solve 求解"
    } else {
        "先说一件想决定的事 · /guide 帮助起步"
    }
}

fn command_sync(
    terminal: &Terminal,
    session: &mut Session,
    command: &str,
    argument: &str,
) -> Result<(), String> {
    match command {
        "/help" if argument.is_empty() => terminal.help(),
        "/guide" if argument.is_empty() => terminal.conversation(&session.guide()),
        "/voice" if argument.is_empty() => return Err("/voice 仅支持交互终端。".into()),
        "/status" if argument.is_empty() => terminal.status(),
        "/clear" if argument.is_empty() => terminal.clear(),
        "/resources" if argument.is_empty() => {
            let model = session.solvable_model()?;
            let result = session
                .result
                .as_ref()
                .ok_or("请先 /solve，再查看实际资源用量。")?;
            terminal.resources(model, result);
        }
        "/new" if argument.is_empty() => {
            *session = Session::default();
            terminal.message("已开始新问题。说说你想做什么决定，细节可以后补。");
        }
        "/demo" => {
            *session = Session::from_model(demo(if argument.is_empty() {
                "production"
            } else {
                argument
            })?)?;
            show_model(terminal, session);
        }
        "/model" if argument.is_empty() => {
            if session.model.is_none() {
                return Err("当前还没有模型。先描述问题，或运行 /demo。".into());
            }
            show_model(terminal, session);
        }
        "/undo" if argument.is_empty() => {
            session.undo()?;
            if session.model.is_none() {
                terminal.conversation("已撤回上一轮，可以重新回答。");
            } else {
                terminal.message("已恢复模型和对应的对话。请审阅后 /solve。");
            }
            show_model(terminal, session);
        }
        "/history" if argument.is_empty() => {
            if session.revisions.is_empty() {
                terminal.message("还没有模型版本。");
            }
            for (index, revision) in session.revisions.iter().enumerate() {
                terminal.message(&format!(
                    "v{}  {} · {} 个变量 · {} 条约束",
                    index + 1,
                    revision.model.name(),
                    revision.model.variables().len(),
                    revision.model.constraint_count()
                ));
            }
            if session.pending && session.model.is_some() {
                terminal.message("最新需求尚未落实；/undo 可恢复上一个模型及其对话。");
            } else if session.pending {
                terminal.conversation(&session.guide());
            }
        }
        "/save" => {
            let path = command_path(argument)?;
            save_json(&path, session)?;
            terminal.message(&format!("已保存会话：{}", path.display()));
        }
        "/load" => {
            let path = command_path(argument)?;
            let loaded = load_session(&path)?;
            *session = loaded;
            terminal.message(&format!("已载入：{}", path.display()));
            show_model(terminal, session);
        }
        "/export" => {
            let path = command_path(argument)?;
            session.solvable_model()?;
            let result = session.result.as_ref().ok_or("请先 /solve，再导出证据。")?;
            let bundle = accepted_bundle(result)?;
            save_json(&path, bundle)?;
            terminal.message(&format!("已导出模型与核验证据：{}", path.display()));
        }
        "/verify" => {
            let path = command_path(argument)?;
            let bundle: EvidenceBundle = read_json(&path)?;
            let details = verify_evidence_details(&bundle)?;
            let report = &details.verification;
            if !report.accepted {
                return Err(format!("证书核验未通过：{}", report.message));
            }
            show_verification(terminal, &bundle, &details);
        }
        _ => return Err(format!("未知命令或参数：{command}。输入 /help 查看用法。")),
    }
    Ok(())
}

async fn solve_interactive(terminal: &Terminal, session: &mut Session) -> Result<(), String> {
    use std::sync::atomic::{AtomicBool, Ordering};
    use std::sync::Arc;

    let model = session.solvable_model()?.clone();
    let cancellation = Arc::new(AtomicBool::new(false));
    let worker_cancellation = cancellation.clone();
    let progress = terminal.progress("正在求解并独立核验证书 · Ctrl-C 取消");
    let mut worker = tokio::task::spawn_blocking(move || {
        prototype_api::optimization::solve_problem_with_cancellation(
            &model,
            Some(&worker_cancellation),
        )
    });
    let result = if terminal.interactive() {
        tokio::select! {
            biased;
            _ = interrupt::cancelled() => {
                cancellation.store(true, Ordering::Relaxed);
                // Wait for the bounded solver loop to observe cancellation;
                // do not leave computation running behind a new prompt.
                let _ = worker.await;
                drop(progress);
                terminal.message("已取消本次求解，可用 /solve 重新求解。");
                return Ok(());
            }
            result = &mut worker => result,
        }
    } else {
        worker.await
    }
    .map_err(|error| format!("求解任务未完成：{error}"))?;
    drop(progress);
    terminal.result(session.solvable_model()?, &result);
    session.result = Some(result);
    Ok(())
}

async fn generate(
    terminal: &mut Terminal,
    service: &ModelingService,
    session: &mut Session,
    text: Option<String>,
) -> Result<(), String> {
    let input = match text {
        Some(text) => session.begin(text)?,
        None => session.retry()?,
    };
    terminal.sync_session(session);
    let progress = service
        .configured()
        .then(|| terminal.progress("正在整理需求 · Ctrl-C 取消"));
    let response = if terminal.interactive() && service.configured() {
        tokio::select! {
            biased;
            _ = interrupt::cancelled() => {
                drop(progress);
                terminal.conversation("已取消建模请求。需求已保留，可用 /retry 重试或直接补充。");
                return Ok(());
            }
            response = service.plan(input) => response,
        }
    } else {
        service.plan(input).await
    };
    drop(progress);
    let response = response.map_err(|e| format!("{e}\n可用 /retry 重试，或用 /undo 撤回。"))?;
    session.accept(&response);
    if response.model.is_some() {
        show_model(terminal, session);
    } else if let Some(reply) = session.last_reply() {
        terminal.conversation(reply);
    }
    Ok(())
}

fn show_model(terminal: &Terminal, session: &Session) {
    if let Some(model) = &session.model {
        let review = session.last_reply().filter(|_| !session.pending);
        terminal.model(model, session.revisions.len(), session.pending, review);
    }
    if session.pending {
        if session.unanswered_turn().is_some() {
            terminal.conversation("上次建模请求未完成，可用 /retry 重试或直接补充需求。");
        } else if let Some(reply) = session.last_reply() {
            terminal.conversation(reply);
        }
    }
}

fn batch(args: &[String], terminal: &Terminal) -> Result<(), String> {
    let operation = &args[0];
    let path = args
        .get(1)
        .filter(|s| !s.starts_with('-'))
        .map(Path::new)
        .ok_or("缺少 JSON 文件路径。运行 optimize-anything --help 查看用法。")?;
    let mut json = false;
    let mut output: Option<PathBuf> = None;
    let mut original = None;
    let mut prove = false;
    let mut hybrid = false;
    let mut tree = None;
    let mut adaptive = false;
    let mut joint = false;
    let mut trace = false;
    let mut limit = None;
    let mut index = 2;
    while index < args.len() {
        match args[index].as_str() {
            "--json" if !json => json = true,
            "--model" if operation == "verify" && original.is_none() => {
                index += 1;
                original = Some(Path::new(
                    args.get(index)
                        .filter(|s| !s.starts_with('-'))
                        .ok_or("--model 需要原始 MPS 路径。")?,
                ));
            }
            "--prove" if operation == "solve" && !prove => prove = true,
            "--hybrid" if !hybrid => hybrid = true,
            "--adaptive" if tree.is_none() => {
                tree = Some(true);
                adaptive = true;
            }
            "--tree" if tree.is_none() => tree = Some(true),
            "--no-tree" if tree.is_none() => tree = Some(false),
            "--joint" if !joint => joint = true,
            "--rsi-trace" if !trace => trace = true,
            "--time-limit" if operation == "solve" && limit.is_none() => {
                index += 1;
                limit = Some(
                    args.get(index)
                        .and_then(|s| s.parse::<u32>().ok())
                        .filter(|s| (1..=3600).contains(s))
                        .ok_or("--time-limit 需要 1 到 3600 之间的整数秒数。")?,
                );
            }
            "--output" if operation == "solve" && output.is_none() => {
                index += 1;
                let path = args
                    .get(index)
                    .filter(|s| !s.starts_with('-'))
                    .ok_or("--output 需要文件路径。")?;
                output = Some(path.into());
            }
            value => return Err(format!("未知或重复选项：{value}")),
        }
        index += 1;
    }
    if let Some(model) = original {
        if hybrid || trace || joint || tree.is_some() {
            return Err("复验时不接受搜索选项。".into());
        }
        if routes::is_file(model) {
            return routes::verify(model, path, json);
        }
        return mps::run(model, Some(path), None, json, mps::Options::default());
    }
    if operation == "solve" && routes::is_file(path) {
        if prove || hybrid || trace || joint || tree.is_some() {
            return Err("路线文件只接受 --time-limit、--json 和 --output。".into());
        }
        return routes::solve(path, output.as_deref(), json, limit, terminal);
    }
    if operation == "solve"
        && path
            .extension()
            .is_some_and(|v| v.eq_ignore_ascii_case("mps"))
    {
        if !(prove || hybrid || trace || joint || tree.is_some() || output.is_some()) {
            return models::solve(path, json, limit, terminal);
        }
        if limit.is_some_and(|s| !(10..=600).contains(&s)) {
            return Err("使用 --prove 时，MPS 求解的 --time-limit 需要 10 到 600 之间的整数秒数。".into());
        }
        return mps::run(
            path,
            None,
            output.as_deref(),
            json,
            mps::Options {
                hybrid,
                trace,
                joint,
                tree: tree.unwrap_or(true),
                adaptive,
                limit,
            },
        );
    }
    if prove || hybrid || trace || joint || tree.is_some() {
        return Err(
            "--prove、--hybrid、--joint、--adaptive、--tree、--no-tree 和 --rsi-trace 仅适用于 MPS 求解。"
                .into(),
        );
    }
    if operation == "verify" {
        let bundle: EvidenceBundle = read_json(path)?;
        let details = verify_evidence_details(&bundle)?;
        let report = &details.verification;
        if json {
            print_json(&details)?;
        } else {
            show_verification(terminal, &bundle, &details);
        }
        if !report.accepted {
            return Err("证书未通过独立核验。".into());
        }
    } else {
        let model: Problem = read_json(path)?;
        if let Some(target) = &output {
            if same_file(path, target).map_err(|e| format!("无法检查证书输出路径：{e}"))?
            {
                return Err("--output 不能覆盖输入模型，请指定另一个证书文件。".into());
            }
        }
        prototype_api::optimization::validate_problem(&model)?;
        if limit.is_some() && !model.is_routing() {
            return Err("--time-limit 适用于 MPS、路线文件和 JSON 路线模型。".into());
        }
        let progress = (!json).then(|| terminal.progress("正在求解并独立核验证书"));
        let result = prototype_api::optimization::solve_problem_within(
            &model,
            None,
            limit.map_or(prototype_api::optimization::ROUTE_SECONDS, f64::from),
        );
        drop(progress);
        if json {
            print_json(&result)?;
        } else {
            terminal.result(&model, &result);
        }
        let bundle = accepted_bundle(&result)?;
        if let Some(output) = output {
            save_json(&output, bundle)?;
            if !json {
                terminal.message(&format!("已导出证据：{}", output.display()));
            }
        }
    }
    Ok(())
}

fn same_file(input: &Path, output: &Path) -> std::io::Result<bool> {
    #[cfg(unix)]
    {
        use std::os::unix::fs::MetadataExt;
        let target = match output.metadata() {
            Ok(target) => target,
            Err(e) if e.kind() == std::io::ErrorKind::NotFound => return Ok(false),
            Err(e) => return Err(e),
        };
        let source = input.metadata()?;
        Ok(source.dev() == target.dev() && source.ino() == target.ino())
    }
    #[cfg(not(unix))]
    {
        Ok(output.try_exists()? && input.canonicalize()? == output.canonicalize()?)
    }
}

fn show_verification(terminal: &Terminal, bundle: &EvidenceBundle, details: &VerifiedDetails) {
    let report = &details.verification;
    let mut lines = vec![
        format!(
            "{} · {}",
            if report.accepted {
                "核验通过"
            } else {
                "核验失败"
            },
            report.claim
        ),
        report.message.clone(),
    ];
    if let Some(value) = &details.objective {
        lines.push(format!("独立复算目标值  {value}"));
    }
    if let Some(bound) = &details.global_bound {
        let sense = match bundle {
            EvidenceBundle::Legacy(b) => b.model.sense.as_str(),
            EvidenceBundle::Advanced(b) => presentation::sense(&b.problem),
        };
        lines.push(format!(
            "已核验全局{}  {bound}",
            if sense == "min" { "下界" } else { "上界" }
        ));
    }
    if let Some(gap) = &details.absolute_gap {
        lines.push(format!("已核验绝对误差  {gap}（精确值）"));
    }
    if let (EvidenceBundle::Advanced(b), Some(routes)) = (bundle, &details.routes) {
        lines.extend(presentation::route_lines(&b.problem, routes));
    }
    terminal.message(&lines.join("\n"));
}

fn accepted_bundle(result: &OptimizationResult) -> Result<&EvidenceBundle, String> {
    if !result.verification.as_ref().is_some_and(|v| v.accepted) {
        return Err("未获得通过独立核验的结果；没有可导出的证据。".into());
    }
    result
        .bundle
        .as_ref()
        .ok_or_else(|| "结果缺少证据包。".into())
}

fn demo(name: &str) -> Result<Problem, String> {
    let json = match name {
        "production" => include_str!("../../../examples/production.json"),
        "transport" => include_str!("../../../examples/transport.json"),
        "projects" => include_str!("../../../examples/projects.json"),
        "facility" => include_str!("../../../examples/facility.json"),
        "quadratic" => include_str!("../../../examples/quadratic.json"),
        "nonconvex" => include_str!("../../../examples/nonconvex.json"),
        "integer-quadratic" => include_str!("../../../examples/integer-quadratic.json"),
        "knapsack" => include_str!("../../../examples/knapsack.json"),
        "assignment" => include_str!("../../../examples/assignment.json"),
        "tsp" => include_str!("../../../examples/tsp.json"),
        "tour" => include_str!("../../../examples/tour.json"),
        "cvrp" => include_str!("../../../examples/cvrp.json"),
        _ => return Err("示例名称：production、transport、projects、facility、quadratic、nonconvex、integer-quadratic、knapsack、assignment、tsp、tour、cvrp。".into()),
    };
    serde_json::from_str(json).map_err(|e| format!("示例读取失败：{e}"))
}

fn command_path(argument: &str) -> Result<PathBuf, String> {
    let path = argument
        .strip_prefix('"')
        .and_then(|s| s.strip_suffix('"'))
        .or_else(|| {
            argument
                .strip_prefix('\'')
                .and_then(|s| s.strip_suffix('\''))
        })
        .unwrap_or(argument);
    if path.is_empty() {
        Err("请在命令后填写文件路径。".into())
    } else {
        Ok(path.into())
    }
}

fn read_json<T: serde::de::DeserializeOwned>(path: &Path) -> Result<T, String> {
    let file =
        std::fs::File::open(path).map_err(|e| format!("无法读取 {}：{e}", path.display()))?;
    let mut bytes = Vec::new();
    file.take(FILE_LIMIT + 1)
        .read_to_end(&mut bytes)
        .map_err(|e| format!("读取失败：{e}"))?;
    if bytes.len() as u64 > FILE_LIMIT {
        return Err("JSON 文件超过 8 MiB。".into());
    }
    serde_json::from_slice(&bytes)
        .map_err(|e| format!("{} 不是有效的受支持 JSON：{e}", path.display()))
}

fn load_session(path: &Path) -> Result<Session, String> {
    let value: serde_json::Value = read_json(path)?;
    if value.get("history").is_some() {
        let session: Session =
            serde_json::from_value(value).map_err(|e| format!("会话文件无效：{e}"))?;
        session.validate()?;
        Ok(session)
    } else {
        let model: Problem =
            serde_json::from_value(value).map_err(|e| format!("模型文件无效：{e}"))?;
        Session::from_model(model)
    }
}

fn save_json(path: &Path, value: &impl Serialize) -> Result<(), String> {
    save_limited(path, value, FILE_LIMIT)
}

fn save_limited(path: &Path, value: &impl Serialize, limit: u64) -> Result<(), String> {
    // Indenting a large LP's coefficient matrix can exceed the reader's file limit.
    let mut bytes = serde_json::to_vec(value).map_err(|e| e.to_string())?;
    if bytes.len() as u64 > limit {
        return Err(format!("导出文件超过 {} MiB。", limit / 1024 / 1024));
    }
    if (bytes.len() as u64) < limit {
        bytes.push(b'\n');
    }
    let parent = path
        .parent()
        .filter(|p| !p.as_os_str().is_empty())
        .unwrap_or(Path::new("."));
    let nonce = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map_err(|e| e.to_string())?
        .as_nanos();
    let temporary = parent.join(format!(".oa-{}-{nonce}.tmp", std::process::id()));
    let mut options = std::fs::OpenOptions::new();
    options.write(true).create_new(true);
    #[cfg(unix)]
    {
        use std::os::unix::fs::OpenOptionsExt;
        options.mode(0o600);
    }
    let mut file = options
        .open(&temporary)
        .map_err(|e| format!("无法保存 {}：{e}", path.display()))?;
    let result = file
        .write_all(&bytes)
        .and_then(|()| file.sync_all())
        .and_then(|()| std::fs::rename(&temporary, path));
    if let Err(error) = result {
        let _ = std::fs::remove_file(&temporary);
        return Err(format!("无法保存 {}：{error}", path.display()));
    }
    Ok(())
}

fn print_json(value: &impl Serialize) -> Result<(), String> {
    let json = serde_json::to_string(value).map_err(|e| e.to_string())?;
    match writeln!(std::io::stdout().lock(), "{json}") {
        // An early-exiting pipe reader must not prevent a requested file export.
        Err(e) if e.kind() == std::io::ErrorKind::BrokenPipe => Ok(()),
        result => result.map_err(|e| format!("输出 JSON 失败：{e}")),
    }
}

fn safe_text(text: &str) -> String {
    text.chars()
        .filter(|c| !c.is_control() || *c == '\n' || *c == '\t')
        .collect()
}
