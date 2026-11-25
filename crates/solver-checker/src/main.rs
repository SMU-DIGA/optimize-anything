use solver_checker::verify;
use solver_core::CertificateBundle;
use std::{
    fs::File,
    io::{self, Read},
    process::ExitCode,
};

fn run() -> Result<bool, String> {
    let args: Vec<String> = std::env::args().skip(1).collect();
    if args.len() > 1 {
        return Err("用法：oa-check [证书包.json|-]；省略路径时从 stdin 读取。".into());
    }
    let input: Box<dyn Read> = match args.first().map(String::as_str) {
        None | Some("-") => Box::new(io::stdin()),
        Some(path) => Box::new(File::open(path).map_err(|e| format!("无法读取证书包：{e}"))?),
    };
    let mut bytes = Vec::new();
    input
        .take(1_048_577)
        .read_to_end(&mut bytes)
        .map_err(|e| e.to_string())?;
    if bytes.len() > 1_048_576 {
        return Err("证书包超过 1 MiB 输入限制。".into());
    }
    let bundle: CertificateBundle =
        serde_json::from_slice(&bytes).map_err(|e| format!("无效证书包：{e}"))?;
    if bundle.schema_version != 1 {
        return Err("不支持的证书包版本；需要 schema_version=1。".into());
    }
    let result = verify(&bundle.model, &bundle.certificate);
    println!(
        "{}",
        serde_json::to_string_pretty(&result).map_err(|e| e.to_string())?
    );
    Ok(result.accepted)
}
fn main() -> ExitCode {
    match run() {
        Ok(true) => ExitCode::SUCCESS,
        Ok(false) => ExitCode::from(1),
        Err(error) => {
            eprintln!("{error}");
            ExitCode::from(1)
        }
    }
}
