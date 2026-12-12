#!/usr/bin/env bash
set -euo pipefail

usage() {
  cat <<'USAGE'
安装 Optimize Anything（macOS / Linux，需要 Rust 和 Cargo）

用法：./scripts/install.sh --source [--prefix PATH] [--no-shortcut]

  --prefix PATH   安装到 PATH/bin；默认 CARGO_INSTALL_ROOT、CARGO_HOME 或 ~/.cargo
  --no-shortcut   只安装 optimize-anything，不创建 oa 快捷入口
  --help         查看帮助

oa 已被 PATH 中的命令或目标目录内的文件占用时，跳过快捷入口。
安装器不会覆盖其他 oa 命令，也不会修改 shell 配置。
USAGE
}

install_prefix="${CARGO_INSTALL_ROOT:-${CARGO_HOME:-$HOME/.cargo}}"
shortcut=true
while [[ $# -gt 0 ]]; do
  case "$1" in
    --prefix)
      if [[ $# -lt 2 || -z "$2" || "$2" == -* ]]; then
        printf '%s\n' '错误：--prefix 需要安装路径。' >&2
        exit 2
      fi
      install_prefix="$2"
      shift 2
      ;;
    --no-shortcut) shortcut=false; shift ;;
    --help|-h) usage; exit 0 ;;
    *) printf '错误：未知参数 %s\n' "$1" >&2; usage >&2; exit 2 ;;
  esac
done

if ! command -v cargo >/dev/null 2>&1; then
  printf '%s\n' '错误：未找到 Cargo。请先安装 Rust 工具链并将 Cargo 加入 PATH。' >&2
  exit 1
fi

project_root="$(cd "$(dirname "$0")/.." && pwd)"
mkdir -p "$install_prefix"
install_prefix="$(cd "$install_prefix" && pwd)"
bin_dir="$install_prefix/bin"

# Cargo tracks ownership of the canonical executable. Never use --force: a
# foreign optimize-anything at the destination must not be overwritten either.
cargo install --locked --path "$project_root/crates/optimize-cli" \
  --bin optimize-anything --root "$install_prefix"

if [[ ! -x "$bin_dir/optimize-anything" ]]; then
  printf '%s\n' '错误：安装没有生成 optimize-anything 可执行文件。' >&2
  exit 1
fi
printf '\n已安装：%s\n' "$bin_dir/optimize-anything"

if $shortcut; then
  existing_oa="$(command -v oa 2>/dev/null || true)"
  if [[ -n "$existing_oa" && ! "$existing_oa" -ef "$bin_dir/optimize-anything" ]]; then
    printf '跳过 oa：已有命令 %s；请使用 optimize-anything。\n' "$existing_oa"
  elif [[ -L "$bin_dir/oa" && "$(readlink "$bin_dir/oa")" == optimize-anything ]]; then
    printf '%s\n' '已保留 oa 快捷入口。'
  elif [[ -e "$bin_dir/oa" || -L "$bin_dir/oa" ]]; then
    printf '跳过 oa：%s 已存在，保留原文件。\n' "$bin_dir/oa"
  elif ln -s optimize-anything "$bin_dir/oa"; then
    printf '%s\n' '已创建 oa → optimize-anything。'
  else
    printf '%s\n' '跳过 oa：无法创建快捷入口；optimize-anything 已安装。' >&2
  fi
fi

case ":${PATH:-}:" in
  *":$bin_dir:"*) ;;
  *)
    printf '\n安装目录尚未加入 PATH。请在当前终端执行（bash / zsh）：\n'
    printf '  export PATH=%q:"$PATH"\n' "$bin_dir"
    printf '%s\n' '也可将这行加入 ~/.zshrc 或 ~/.bashrc，供后续终端使用。'
    ;;
esac

existing_main="$(command -v optimize-anything 2>/dev/null || true)"
if [[ -n "$existing_main" && ! "$existing_main" -ef "$bin_dir/optimize-anything" ]]; then
  printf '\nPATH 中另有 optimize-anything：%s\n' "$existing_main"
  printf '本次安装可通过完整路径启动：%q\n' "$bin_dir/optimize-anything"
fi
printf '\n启动：optimize-anything\n本地示例：optimize-anything --demo production\n'
