# 构建与发布命令行安装包

[English](releasing.en.md) · **简体中文** · [项目介绍](../README.zh-CN.md) · [命令行指南](guide.zh-CN.md) · [发布工作流](../.github/workflows/release.yml)

本文面向维护者。把编译好的 CLI 作为 GitHub Release 附件发布后，用户无需安装 Rust 就能运行。项目网站和二进制包各自独立发布。安装前请在 [Releases](https://github.com/SMU-DIGA/optimize-anything/releases) 查看是否有对应平台的安装包。`latest/download` 需要一个附件齐全的正式版本。也可以直接[从源码构建](guide.zh-CN.md)。

## 平台与文件约定

[工作流](../.github/workflows/release.yml)配置了以下构建环境。发布前请确认目标仓库可用的 runner 及构建工具。

| 平台 | Rust target | 构建 runner |
| --- | --- | --- |
| macOS Apple Silicon | `aarch64-apple-darwin` | `macos-15` |
| macOS Intel | `x86_64-apple-darwin` | `macos-15-intel` |
| Linux x86-64 | `x86_64-unknown-linux-musl` | `ubuntu-24.04` |
| Linux ARM64 | `aarch64-unknown-linux-musl` | `ubuntu-24.04-arm` |

Linux 任务安装 `musl-tools`，检查静态链接并拒绝含 ELF 动态解释器的程序。macOS 版本依赖系统库，当前工作流不执行 Apple Developer ID 签名或公证。构建矩阵暂未包含 Windows。

每个平台生成两个文件。压缩包根目录中只有一个普通可执行文件 `optimize-anything`。

```text
optimize-anything-<target>.tar.gz
optimize-anything-<target>.tar.gz.sha256
```

发布任务另附 `install.sh` 和 `install.sh.sha256`，四个平台合计十个附件。校验文件的每行依次是 64 位十六进制摘要、两个空格及文件名。SHA-256 可检测文件损坏或不匹配。同一发布页提供的压缩包和校验文件依赖相同的信任来源。

## 本地打包

从干净的源码目录开始，选择本机对应的目标平台。下面以 Apple Silicon 和工作区版本 `0.1.0` 为例。打包脚本会运行待打包程序的 `--version` 进行检查。

```sh
target=aarch64-apple-darwin
version=0.1.0
rustup target add "$target"
cargo build --locked --release -p optimize-cli --bin optimize-anything --target "$target"
./scripts/package-release.sh "$target" "$version"
archive="optimize-anything-$target.tar.gz"
(
  cd artifacts/release
  shasum -a 256 -c "$archive.sha256"
  tar -tzf "$archive"
)
```

有 `sha256sum` 的系统也可在同一目录运行 `sha256sum --check "$archive.sha256"`。[打包脚本](../scripts/package-release.sh)的参数为 `TARGET VERSION [OUTPUT_DIR] [BINARY_PATH]`。版本号不带 `v` 前缀，须与根 [Cargo.toml](../Cargo.toml) 中的 `workspace.package.version` 一致。默认输出目录为 `artifacts/release`，默认输入路径为 `target/<target>/release/optimize-anything`。如指定其他可执行文件，请确保它确实面向所选平台。

在同一终端继续进行本地试装。下面的命令在临时目录模拟指定版本的下载路径，无需上传文件或修改已有安装。

```sh
work=$(mktemp -d)
assets="$work/releases/download/v$version"
mkdir -p "$assets"
cp "artifacts/release/$archive" "artifacts/release/$archive.sha256" "$assets/"
OA_RELEASE_BASE_URL="file://$work/releases" bash scripts/install.sh \
  --version "$version" --prefix "$work/install" --no-shortcut
"$work/install/bin/optimize-anything" --version
"$work/install/bin/optimize-anything" solve examples/production.json \
  --json --output "$work/certificate.json"
"$work/install/bin/optimize-anything" verify "$work/certificate.json" --json
```

生产示例应返回目标值 `9`，核验结论为 `exact_optimal`。[安装器测试](../tests/cli/binary_install_smoke.py)另覆盖校验失败、已有命令冲突等情况。

## 验证与发布

1. 核对准备发布的提交、工作区版本和锁文件。在目标分支手动运行 GitHub Actions 的 **Release binaries**。四个平台都会构建、运行工作区测试、验证安装器和真实终端、打包并上传工作流产物。手动演练不会触发发布任务。
2. 检查各平台的构建产物与预期发布内容。确认目标标签和 Release 尚未创建，发布任务有权限写入仓库。
3. **决定正式发布后**，为已审阅的提交创建与版本匹配的标签。以下命令会推送标签，触发版本 `0.1.0` 的发布流程。请先确认当前提交及版本号。

```sh
git tag v0.1.0
git push origin v0.1.0
```

标签推送会再次运行构建矩阵。各平台校验标签与工作区版本，全部通过后才运行具备 `contents: write` 权限的发布任务。该任务先核验归档摘要，创建草稿并上传全部附件，再公开发布。含连字符的版本将标为预发布，正式版本更新 latest。

上传中断后，请先检查同名草稿，再决定如何重试。工作流创建新 Release，不会覆盖已有附件。保留已发布的版本。发布完成后，在未安装 Rust 的干净机器上从该 Release 试装，确认完整命令可运行，已有的其他 `oa` 命令不受影响。
