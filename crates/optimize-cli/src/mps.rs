//! Optional sparse batch mode. The trusted modules are part of this executable.
//! Only the solver imports numerical dependencies. Replay takes the original file.
use super::{print_json, safe_text, same_file, save_limited};
use serde_json::Value;
use std::io::{Read, Write};
use std::path::Path;
use std::process::{Command, Stdio};

const CERT_LIMIT: u64 = 24 * 1024 * 1024;
const MODEL_LIMIT: u64 = 16 * 1024 * 1024;
const LOADER: &str = include_str!("../../../tools/rsi/advance/loader.py");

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
        .map_err(|e| format!("无法读取 {}：{e}", path.display()))?;
    if bytes.len() as u64 > limit {
        return Err(format!(
            "{} 超出 {} MiB 上限。",
            path.display(),
            limit >> 20
        ));
    }
    Ok(bytes)
}

pub(super) fn run(
    model: &Path,
    cert: Option<&Path>,
    target: Option<&Path>,
    json: bool,
    hybrid: bool,
    trace: bool,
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
        advance.cuts,
        advance.distance,
        advance.stockbound,
        advance.contradiction,
        advance.propagate,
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
            advance.mip,
            advance.large,
            advance.flip39,
            advance.dive39,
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
        ])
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
        return Err(format!(
            "MPS 处理失败（{}） {}",
            output.status,
            message.trim()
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
        println!(
            "MPS · {}",
            safe_text(report["claim"].as_str().unwrap_or("no_claim"))
        );
        for (key, label) in [
            ("objective", "目标值"),
            ("global_bound", "全局下界"),
            ("absolute_gap", "绝对差距"),
        ] {
            if let Some(v) = values[key].as_str() {
                println!("{label}  {}", safe_text(v));
            }
        }
        if let (Some(cols), Some(xs)) =
            (values["columns"].as_array(), values["solution"].as_array())
        {
            for (name, x) in cols.iter().zip(xs) {
                println!(
                    "{} = {}",
                    safe_text(name.as_str().unwrap_or("?")),
                    safe_text(x.as_str().unwrap_or("?"))
                );
            }
        }
    }
    if report["accepted"] != true {
        return Err("未得到可复验的结果。".into());
    }
    if let Some(path) = target {
        save_limited(path, &answer["bundle"], CERT_LIMIT)?;
    }
    Ok(())
}
