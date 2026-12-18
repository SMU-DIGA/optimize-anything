//! Optional sparse batch mode. The trusted modules are part of this executable.
//! Only the solver imports numerical dependencies. Replay takes the original file.
use super::{print_json, safe_text, same_file, save_limited};
use serde_json::Value;
use std::io::{Read, Write};
use std::path::Path;
use std::process::{Command, Stdio};

const CERT_LIMIT: u64 = 24 * 1024 * 1024;
const MODEL_LIMIT: u64 = 64 * 1024 * 1024;
const LOADER: &str = include_str!("../../../tools/rsi/advance/loader.py");
const PREVIEW: usize = 12;

macro_rules! modules {
    ($($pkg:ident . $name:ident),*) => {
        [$( (concat!(stringify!($pkg), ".", stringify!($name)),
             include_str!(concat!("../../../tools/rsi/", stringify!($pkg), "/", stringify!($name), ".py"))) ),*]
    }
}

fn read(path: &Path, limit: u64) -> Result<Vec<u8>, String> {
    let mut bytes = Vec::new();
    std::fs::File::open(path)
        .and_then(|f| f.take(limit + 1).read_to_end(&mut bytes))
        .map_err(|e| format!("无法读取 {}：{e}", path.to_string_lossy().escape_debug()))?;
    if bytes.len() as u64 > limit {
        return Err(format!(
            "{} 超出 {} MiB 上限。",
            path.to_string_lossy().escape_debug(),
            limit >> 20
        ));
    }
    Ok(bytes)
}

fn show_conflict(values: &Value) {
    let preview = &values["conflict_preview"];
    let describe = |row: &Value| {
        let position = row["row"].as_u64().unwrap_or_default() + 1;
        match row["equation"].as_str() {
            Some(eq) => format!("约束 {position}（{}）", safe_text(eq)),
            None => format!("约束 {position}"),
        }
    };
    println!("已证明原模型无可行解。以下约束按 MPS 中的顺序从 1 编号，跳过 N 行。");
    if let Some(steps) = preview["steps"].as_array() {
        for step in steps {
            let j = step["column"].as_u64().unwrap_or_default() as usize;
            let name = values["columns"][j].as_str().unwrap_or("?");
            let v = step["value"].as_str().unwrap_or("?");
            let label = if name.len() > 64 {
                format!("第 {} 列", j + 1)
            } else {
                name.escape_debug().to_string()
            };
            println!("{} 要求 {label} 取值为 {v}。", describe(step));
        }
    }
    if let Some(count @ 1..) = preview["omitted"].as_u64() {
        println!("省略其余 {count} 步推导，完整过程见证书。");
    }
    println!(
        "{} 在全部推导条件和变量范围内无法满足。",
        describe(&preview["conflict"])
    );
}

fn show_result(claim: &str, values: &Value) {
    // Only an accepted point authorizes showing an assignment. A valid
    // lower-bound certificate also exits successfully but delivers no plan.
    let explanation = match claim {
        "exact_optimal" | "exact_integer_optimal" => {
            "已精确核验可行方案，并证明它在原模型上全局最优。"
        }
        "certified_global_gap" => "已精确核验可行方案。与最优值的误差不超过下方的绝对差距。",
        "exact_feasible" => "已精确核验可行方案。尚未证明最优，也没有误差上界。",
        "certified_lower_bound" => "仅核验了目标值下界，尚无可用方案。原模型是否可行仍未知。",
        "exact_infeasible" if values["conflict_preview"].is_object() => {
            return show_conflict(values);
        }
        "exact_infeasible" => {
            "已证明原模型无可行解。请核对变量范围和约束，尤其是整数等式中的小数精度。"
        }
        _ => return,
    };
    println!("{explanation}");
    for (key, label) in [
        ("objective", "目标值"),
        ("global_bound", "全局下界"),
        ("absolute_gap", "绝对差距"),
    ] {
        if let Some(v) = values[key].as_str() {
            println!("{label}  {}", safe_text(v));
        }
    }
    if matches!(claim, "certified_lower_bound" | "exact_infeasible") {
        return;
    }
    if let (Some(cols), Some(xs)) = (values["columns"].as_array(), values["solution"].as_array()) {
        let large = xs.len() > PREVIEW;
        if large {
            let nonzero = xs.iter().filter(|x| x.as_str() != Some("0")).count();
            if nonzero == 0 {
                println!("共 {} 个变量，取值均为 0。", xs.len());
            } else {
                println!(
                    "共 {} 个变量，{nonzero} 个非零。下方显示 {} 个非零变量。",
                    xs.len(),
                    nonzero.min(PREVIEW)
                );
            }
        }
        for (name, x) in cols
            .iter()
            .zip(xs)
            .filter(|(_, x)| !large || x.as_str() != Some("0"))
            .take(PREVIEW)
        {
            println!(
                "{} = {}",
                name.as_str().unwrap_or("?").escape_debug(),
                safe_text(x.as_str().unwrap_or("?"))
            );
        }
    }
}

#[derive(Default)]
pub(super) struct Options {
    pub hybrid: bool,
    pub trace: bool,
    pub joint: bool,
    pub tree: bool,
    pub adaptive: bool,
    /// Wall limit in seconds. The solver's schedule assumes 10 and stretches to fit.
    pub limit: Option<u32>,
}

pub(super) fn run(
    model: &Path,
    cert: Option<&Path>,
    target: Option<&Path>,
    json: bool,
    Options {
        hybrid,
        trace,
        joint,
        tree,
        adaptive,
        limit,
    }: Options,
) -> Result<(), String> {
    if let Some(path) = target {
        if same_file(model, path).map_err(|e| e.to_string())? {
            return Err("--output 不能覆盖输入模型。".into());
        }
    }
    let data = read(model, MODEL_LIMIT)?;
    let witness = cert.map(|path| read(path, CERT_LIMIT)).transpose()?;
    let mut files = std::collections::BTreeMap::from(modules!(
        advance.worker,
        advance.check,
        advance.clock,
        advance.model56,
        advance.exact56,
        advance.cover56,
        advance.pattern61,
        advance.cuts,
        advance.cover42,
        advance.tree43,
        advance.core54,
        advance.batch55,
        advance.distance,
        advance.stockbound,
        advance.contradiction,
        advance.propagate,
        advance.rowproof40,
        advance.sharpen,
        milp.model,
        milp.verify,
        milp.check17,
        lp16.reader
    ));
    let mut cmd =
        Command::new(std::env::var_os("OA_MPS_PYTHON").unwrap_or_else(|| "python3".into()));
    // -I ignores PYTHONPATH and the model directory. Verification also omits site packages.
    cmd.arg("-I");
    if cert.is_some() {
        cmd.arg("-S");
    } else {
        files.extend(modules!(
            advance.lp,
            advance.lp59,
            advance.uniform59,
            advance.equitable60,
            advance.construct61,
            advance.blocks61,
            advance.start61,
            advance.basis60,
            advance.mip,
            advance.large,
            advance.sparse56,
            advance.project57,
            advance.support57,
            advance.search56,
            advance.flip39,
            advance.dive39,
            advance.support40,
            advance.search40,
            advance.separate42,
            advance.packing,
            advance.primal,
            advance.hybrid,
            advance.restore,
            advance.intensify,
            lp16.recover,
            milp.dual,
            milp.primal,
            milp.polish,
            milp.refine,
            milp.bounds17,
            milp.repair18,
            milp.neighborhood19
        ));
        if tree {
            files.extend(modules!(advance.search43));
        }
        if adaptive {
            files.extend(modules!(
                advance.adaptive53,
                advance.price46,
                advance.repair47,
                advance.parity51,
                advance.coreprimal54,
                advance.scan54,
                advance.scan55,
                advance.prices55
            ));
        }
        if joint {
            files.extend(modules!(advance.block41, advance.refit41));
        }
    }
    for key in [
        "OMP_NUM_THREADS",
        "OPENBLAS_NUM_THREADS",
        "MKL_NUM_THREADS",
        "VECLIB_MAXIMUM_THREADS",
    ] {
        cmd.env(key, "1");
    }
    let mut child = cmd
        .args([
            "-c",
            LOADER,
            if cert.is_some() { "verify" } else { "solve" },
            if hybrid { "hybrid" } else { "lp" },
            if trace { "trace" } else { "normal" },
            if joint { "joint" } else { "default" },
            if tree { "tree" } else { "default" },
            if adaptive { "adaptive" } else { "default" },
        ])
        .arg(std::env::current_exe().map_err(|e| e.to_string())?)
        .arg(limit.unwrap_or(10).to_string())
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .map_err(|e| format!("MPS 需要 Python 3.10+，可设置 OA_MPS_PYTHON：{e}"))?;
    let write = || -> std::io::Result<()> {
        let mut input = std::io::BufWriter::new(child.stdin.take().expect("piped"));
        serde_json::to_writer(&mut input, &files)?;
        input.write_all(b"\n")?;
        if let Some(bytes) = witness {
            writeln!(input, "{}", bytes.len())?;
            input.write_all(&bytes)?;
        }
        input.write_all(&data)?;
        input.flush()
    };
    let sent = write();
    let output = child.wait_with_output().map_err(|e| e.to_string())?;
    if !output.status.success() {
        let message = String::from_utf8_lossy(&output.stderr);
        let hint = if cert.is_some() {
            "复验失败。请确认原始 MPS 文件与求解时逐字节一致，并检查证书。"
        } else if message.contains("MPS requires Python") {
            "请通过 OA_MPS_PYTHON 指定装有 highspy 和 numpy 的 Python 3.10+ 解释器。"
        } else {
            "请检查 MPS 格式和求解环境。"
        };
        return Err(format!(
            "MPS 处理失败（{}）{hint} {}",
            output.status,
            message.trim().escape_debug()
        ));
    }
    sent.map_err(|e| e.to_string())?;
    let answer: Value =
        serde_json::from_slice(&output.stdout).map_err(|e| format!("无效 MPS 结果：{e}"))?;
    let (report, values) = if cert.is_some() {
        (&answer, &answer)
    } else {
        (&answer["verification"], &answer["result"])
    };
    if json {
        print_json(&answer)?;
    } else {
        let claim = report["claim"].as_str().unwrap_or("no_claim");
        println!("MPS · {}", safe_text(claim));
        if report["accepted"] == true {
            show_result(claim, values);
            if adaptive && answer["adaptive"]["ran"] == true {
                if let Some(visits) = answer["adaptive"]["binary_core"]["visits"].as_u64() {
                    println!("二元装箱搜索检查了 {visits} 个尾部组合。");
                }
                if let Some(calls) = answer["adaptive"]["lp_calls"].as_u64() {
                    println!("自适应搜索共调用连续松弛 {calls} 次。");
                }
            }
            if tree && answer["tree"]["ran"] == true {
                let report = &answer["tree"];
                if let (Some(nodes), Some(depth), Some(cuts)) = (
                    report["nodes"].as_u64(),
                    report["depth"].as_u64(),
                    report["cuts"].as_u64(),
                ) {
                    println!("多层分支切割检查了 {nodes} 个节点，最深 {depth} 层，共使用 {cuts} 条全局割。");
                }
            }
            if joint {
                let stage = &answer["joint"];
                match (
                    stage["before"].as_str(),
                    stage["improved_objective"].as_str(),
                ) {
                    (Some(old), Some(new)) => println!(
                        "联合搜索将本次求解的目标值从 {} 降至 {}。",
                        safe_text(old),
                        safe_text(new)
                    ),
                    (None, Some(_)) => println!("联合搜索找到了本次求解的第一个可行方案。"),
                    _ if stage["ran"] == true => println!("联合搜索未改进本次结果。"),
                    _ => println!("本次求解未进入联合搜索。"),
                }
            }
        }
        if cert.is_none() && !hybrid && matches!(claim, "certified_lower_bound" | "no_claim") {
            println!("如果模型含整数变量，可在求解时加 --hybrid，尝试用 HiGHS 搜索可行解。");
        }
    }
    if report["accepted"] != true {
        return Err("未得到可复验的结果。尚无可用方案，原模型是否可行仍未知。".into());
    }
    if let Some(path) = target {
        save_limited(path, &answer["bundle"], CERT_LIMIT)?;
        if !json {
            println!("已保存证书  {}", path.to_string_lossy().escape_debug());
            println!("保留原始 MPS 文件。复验示例  oa verify proof.json --model model.mps --json");
        }
    }
    if !json
        && values["solution"]
            .as_array()
            .is_some_and(|x| x.len() > PREVIEW)
    {
        if cert.is_some() || target.is_some() {
            println!("复验时加 --json 可读取全部变量。按顺序对应 columns 和 solution。");
        } else {
            println!("下次求解加 --json 可读取 result.columns 和 result.solution。加 --output proof.json 可保留当次方案供复验。");
        }
    }
    Ok(())
}
