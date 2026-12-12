# 发布无需 Rust 的安装包

普通用户下载预编译二进制，不需要安装 Rust、Cargo 或 Node.js。Rust 只存在于维护者的构建环境中。

当前仓库已提供打包脚本和 GitHub Actions 发布流程。首个二进制 Release 仍需由维护者发布；在此之前，GitHub 的 `releases/latest/download` 安装地址不可用。本次代码改动本身不会创建标签、推送提交或发布 Release。

## 平台与文件约定

| 平台 | Rust target | 构建 runner |
| --- | --- | --- |
| macOS Apple Silicon | `aarch64-apple-darwin` | `macos-15` |
| macOS Intel | `x86_64-apple-darwin` | `macos-15-intel` |
| Linux x86-64 | `x86_64-unknown-linux-musl` | `ubuntu-24.04` |
| Linux ARM64 | `aarch64-unknown-linux-musl` | `ubuntu-24.04-arm` |

这些 runner 标签和架构来自 [GitHub 官方 runner 列表](https://docs.github.com/en/actions/reference/runners/github-hosted-runners)。Linux 使用静态 musl 构建，发布检查会拒绝带 ELF 动态解释器的程序。macOS 构建仍依赖系统库；当前流程没有 Apple Developer ID 签名或 notarization，也不包含 Windows 安装包。

每个平台生成两个文件：

```text
optimize-anything-<target>.tar.gz
optimize-anything-<target>.tar.gz.sha256
```

归档中只有根目录下的普通可执行文件 `optimize-anything`。SHA-256 文件采用 `<64 位十六进制摘要>  <归档名>` 格式。Release 另附 `install.sh` 和 `install.sh.sha256`；安装器保留 `oa` 命名冲突检测。

## 本地打包

在对应架构的机器上构建，版本号需与根 `Cargo.toml` 的 `workspace.package.version` 一致：

```sh
target=aarch64-apple-darwin
rustup target add "$target"
cargo build --locked --release -p optimize-cli --bin optimize-anything --target "$target"
./scripts/package-release.sh "$target" 0.1.0
```

脚本接口为 `TARGET VERSION [OUTPUT_DIR] [BINARY_PATH]`。默认输出到 `artifacts/release`，默认输入为 `target/<target>/release/optimize-anything`。已有本机产物时可指定路径：

```sh
./scripts/package-release.sh aarch64-apple-darwin 0.1.0 \
  artifacts/release target/release/optimize-anything
```

打包前会执行 `--version`，拒绝版本不符的产物。请在实际目标机器上完成测试；仅改归档文件名不能将本机程序变成其他平台的程序。

## 验证与发布

先提交本次安装器、CLI、测试和 workflow 所需的完整文件。在 GitHub Actions 中手动运行 **Release binaries**，四个平台都会构建、运行 CLI 与安装器测试、测试真实终端、打包并上传构建产物。手动运行不会发布 Release。

需要发布时，先更新根 `Cargo.toml` 版本及锁文件，并将对应版本的提交推送到仓库。确认发布内容后，为该提交创建与 Cargo 版本一致的 `vX.Y.Z` 标签并推送。例如版本为 `0.1.0` 时：

```sh
git tag v0.1.0
git push origin v0.1.0
```

标签触发构建；标签版本不符或任一平台检查失败时，发布任务不会运行。只有发布任务具备 `contents: write` 权限。全部通过后，任务先创建含完整附件的草稿，再发布；预发布版本会标记为 prerelease，正式版本更新 latest。

若上传阶段失败且留下同名草稿，检查并删除该未发布草稿后再重跑发布任务。流程不会覆盖已有 Release 的附件。发布后应从 GitHub Release 下载 `install.sh`，在没有 Rust 的干净环境验证安装与启动，并检查两个命令是否按冲突规则工作。

SHA-256 用于发现下载损坏与不匹配的文件；归档和校验文件来自同一个 HTTPS Release，不是独立的代码签名信任链。
