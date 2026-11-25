use std::path::PathBuf;

#[tokio::main]
async fn main() {
    if let Err(message) = run().await {
        eprintln!("{message}");
        std::process::exit(1);
    }
}

async fn run() -> Result<(), String> {
    let root = std::env::var_os("PROTOTYPE_ROOT")
        .map(PathBuf::from)
        .unwrap_or(std::env::current_dir().map_err(|_| "无法读取工作目录。")?);
    let addr = std::env::var("PROTOTYPE_ADDR").unwrap_or_else(|_| "127.0.0.1:8787".into());
    let state = prototype_server::AppState::load(root.join(".local/prototype-state.json")).await?;
    let listener = tokio::net::TcpListener::bind(&addr)
        .await
        .map_err(|_| format!("无法监听 {addr}。"))?;
    println!("Optimize Anything prototype: http://{addr}");
    println!(
        "Rust 优化工作台 v0.2：连续 / 整数 / 0-1 线性模型，独立证书检查。验证内核尚未形式化证明。"
    );
    axum::serve(
        listener,
        prototype_server::app(state, root.join("prototype/dist")),
    )
    .await
    .map_err(|_| "本地服务异常结束。".into())
}
