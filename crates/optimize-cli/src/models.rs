//! MPS files with the native search. A run looks for a good plan and does not try hard to prove that it is the best.
//! Plan and lower bound are checked against the file in exact fractions, and `--prove` asks for more (`mps.rs`).
use super::{print_json, Terminal};
use prototype_api::optimization::{plan_model, Plan};
use serde_json::json;
use std::io::Read;
use std::path::Path;
use std::sync::atomic::AtomicBool;

const LIMIT: u64 = 64 * 1024 * 1024;
const SECONDS: u32 = 10;
const PREVIEW: usize = 12;

pub fn solve(path: &Path, as_json: bool, limit: Option<u32>, terminal: &Terminal) -> Result<(), String> {
    let name = path.to_string_lossy().escape_debug().to_string();
    let mut raw = Vec::new();
    std::fs::File::open(path)
        .and_then(|f| f.take(LIMIT + 1).read_to_end(&mut raw))
        .map_err(|e| format!("无法读取 {name}：{e}"))?;
    if raw.len() as u64 > LIMIT {
        return Err(format!("{name} 超出 {} MiB 上限。", LIMIT >> 20));
    }
    let progress = (!as_json).then(|| terminal.progress("正在寻找好方案并核验"));
    let seconds = f64::from(limit.unwrap_or(SECONDS));
    let found = plan_model(&raw, &AtomicBool::new(false), seconds);
    drop(progress);
    let plan = found
        .map_err(|e| format!("MPS 求解失败：{e}"))?
        .ok_or("没有找到可行方案，这不代表模型无解。可以用 --time-limit 延长时间，或加 --prove 进一步检查。")?;
    if as_json {
        // The same places as in the answer of `--prove`.
        return print_json(&json!({
            "verification": {"accepted": true, "claim": plan.claim, "kernel_formally_verified": false},
            "result": plan,
        }));
    }
    show(&plan);
    Ok(())
}

/// What the theorem of the method says, as far as it fits into one line.
fn promise(plan: &Plan) -> Option<String> {
    let number = |key: &str| plan.guarantee[key].as_f64();
    match plan.method.as_str() {
        "set-cover" => Some(format!("费用不超过最优的 {:.2} 倍", number("factor")?)),
        "mkp" => Some(format!("收益不低于最优的 {:.1}%", 100.0 * number("share")?)),
        "facility" => Some(format!("费用最多比最优高 {}", number("extra")?)),
        _ => None,
    }
}

fn show(plan: &Plan) {
    println!("找到方案，目标值 {}", plan.objective);
    match plan.claim {
        "exact_optimal" => println!("已精确核验，方案满足全部约束。目标值与下界相等，因此这是最优方案。"),
        "feasible_within_tolerance" => {
            println!("部分约束有极小偏差，最大为 {}，在 1e-6 的相对容差内。", plan.violation);
        }
        _ => println!("已精确核验，方案满足全部约束。"),
    }
    if let (Some(bound), Some(gap), true) = (&plan.global_bound, plan.relative_gap, plan.claim != "exact_optimal") {
        println!("最优值不低于 {bound}，与本方案最多相差 {:.2}%。", 100.0 * gap.max(0.0));
    }
    if let Some(text) = promise(plan) {
        println!("算法保证：对任何同类模型，{text}。");
    }
    let count = plan.solution.iter().filter(|x| *x != "0").count();
    let large = plan.solution.len() > PREVIEW;
    if large {
        println!("共 {} 个变量，{count} 个非零。下方显示前 {} 个非零变量，加 --json 可读取全部。", plan.solution.len(), count.min(PREVIEW));
    }
    let shown = plan.columns.iter().zip(&plan.solution).filter(|(_, x)| !large || *x != "0");
    for (name, x) in shown.take(PREVIEW) {
        println!("{} = {x}", name.escape_debug());
    }
    if plan.claim != "exact_optimal" {
        println!("本次没有证明最优。需要继续尝试证明或保存证书时加 --prove。");
    }
}
