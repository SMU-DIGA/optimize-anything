//! Route files in the formats of CVRPLIB and TSPLIB. The certificate keeps the numbers of the
//! file, and the check reads the file again.
use super::{print_json, same_file, save_limited, Terminal};
use prototype_api::optimization::{route_family, FileCheck, FileProof};
use serde_json::{json, Value};
use std::io::Read;
use std::path::Path;
use std::sync::atomic::AtomicBool;

const FILE_LIMIT: u64 = 64 * 1024 * 1024;
const CERT_LIMIT: u64 = 256 * 1024 * 1024;
const SECONDS: u32 = 30;
const PREVIEW: usize = 8;
const STOPS: usize = 14;

/// Whether the ending names a route file.
pub fn is_file(path: &Path) -> bool {
    let ending = path.extension().and_then(|e| e.to_str());
    ending.is_some_and(|e| e.eq_ignore_ascii_case("vrp") || e.eq_ignore_ascii_case("tsp"))
}

/// The track of a file, and how many units of the objective make one unit of the file.
fn family(path: &Path, raw: &[u8]) -> Result<(&'static str, i64), String> {
    if path.extension().is_some_and(|e| e.eq_ignore_ascii_case("tsp")) {
        return Ok(("tsp", 1));
    }
    route_family(raw).map_err(|e| format!("无法识别路线文件：{e}"))
}

fn read(path: &Path, limit: u64) -> Result<Vec<u8>, String> {
    let name = path.to_string_lossy().escape_debug().to_string();
    let mut bytes = Vec::new();
    std::fs::File::open(path)
        .and_then(|f| f.take(limit + 1).read_to_end(&mut bytes))
        .map_err(|e| format!("无法读取 {name}：{e}"))?;
    if bytes.len() as u64 > limit {
        return Err(format!("{name} 超出 {} MiB 上限。", limit >> 20));
    }
    Ok(bytes)
}

pub fn solve(
    path: &Path,
    output: Option<&Path>,
    as_json: bool,
    limit: Option<u32>,
    terminal: &Terminal,
) -> Result<(), String> {
    if let Some(target) = output {
        if same_file(path, target).map_err(|e| format!("无法检查证书输出路径：{e}"))? {
            return Err("--output 不能覆盖输入文件，请指定另一个证书文件。".into());
        }
    }
    let raw = read(path, FILE_LIMIT)?;
    let (track, unit) = family(path, &raw)?;
    let progress = (!as_json).then(|| terminal.progress("正在搜索路线并独立核验"));
    let found = FileProof::solve(
        track,
        &raw,
        &AtomicBool::new(false),
        f64::from(limit.unwrap_or(SECONDS)),
    );
    drop(progress);
    let (proof, checked) = found.map_err(|e| format!("未得到可核验的路线：{e}"))?;
    show(&proof, &checked, unit, as_json, terminal)?;
    if let Some(target) = output {
        save_limited(target, &proof, CERT_LIMIT)?;
        if !as_json {
            terminal.message(&format!(
                "已保存证书：{}\n保留原始文件，复验时用 oa verify 证书 --model 原始文件",
                target.display()
            ));
        }
    }
    Ok(())
}

pub fn verify(model: &Path, cert: &Path, as_json: bool) -> Result<(), String> {
    let raw = read(model, FILE_LIMIT)?;
    let (track, unit) = family(model, &raw)?;
    let proof: FileProof = serde_json::from_slice(&read(cert, CERT_LIMIT)?)
        .map_err(|e| format!("路线证书格式无效：{e}"))?;
    if proof.track != track {
        return Err("证书与文件的路线类型不同。".into());
    }
    let checked = proof
        .verify(&raw)
        .map_err(|e| format!("证书未通过独立核验：{e}"))?;
    show(&proof, &checked, unit, as_json, &Terminal::new(true, false))
}

fn show(
    proof: &FileProof,
    checked: &FileCheck,
    unit: i64,
    as_json: bool,
    terminal: &Terminal,
) -> Result<(), String> {
    if as_json {
        let mut value = json!(checked);
        value["track"] = json!(proof.track);
        value["solution"] = proof.solution.clone();
        value["objective_units_per_input_unit"] = json!(unit);
        return print_json(&value);
    }
    // Fixed costs and prizes count as well for some kinds of files.
    let word = if proof.track == "vrp" { "总费用" } else { "总长" };
    let amount = |v: i64| {
        let digits = unit.ilog10() as usize;
        let text = format!("{}.{:0digits$}", v / unit, v % unit);
        if digits == 0 { v.to_string() } else { text }
    };
    let mut lines = vec![format!("核验通过 · {}", checked.claim)];
    lines.push(match checked.global_bound {
        Some(b) if b == checked.objective => {
            format!("{word} {}，已证明最优。没有更低的方案。", amount(b))
        }
        Some(b) => format!(
            "{word} {}，任何方案都不低于 {}，最多还能降低 {}（{:.2}%）。",
            amount(checked.objective),
            amount(b),
            amount(checked.objective - b),
            100.0 * (checked.objective - b) as f64 / checked.objective.max(1) as f64
        ),
        None => format!(
            "{word} {}，路线可行。本次没有得到下界。",
            amount(checked.objective)
        ),
    });
    let stops = |route: &Value| {
        let all: Vec<String> = route
            .as_array()
            .into_iter()
            .flatten()
            .map(Value::to_string)
            .collect();
        let more = if all.len() > STOPS {
            format!(" … 共 {} 站", all.len())
        } else {
            String::new()
        };
        format!("{}{more}", all[..all.len().min(STOPS)].join(" → "))
    };
    if proof.track == "tsp" {
        lines.push(format!("巡回  {}", stops(&proof.solution)));
    } else if let Some(routes) = proof.solution.as_array() {
        lines.push(format!("{} 条路线，编号与文件一致", routes.len()));
        for (i, route) in routes.iter().take(PREVIEW).enumerate() {
            // Routes with time windows name their vehicle.
            let (name, route) = match (proof.track.as_str(), &route[0]) {
                ("vrp", vehicle) => (format!("车辆 {vehicle}"), &route[1]),
                _ => (format!("路线 {}", i + 1), route),
            };
            lines.push(format!("{name}  {}", stops(route)));
        }
        if routes.len() > PREVIEW {
            lines.push(format!(
                "另有 {} 条路线，加 --json 查看全部。",
                routes.len() - PREVIEW
            ));
        }
    }
    terminal.message(&lines.join("\n"));
    Ok(())
}
