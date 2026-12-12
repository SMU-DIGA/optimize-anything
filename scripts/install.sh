#!/usr/bin/env bash
set -euo pipefail

usage() {
  cat <<'USAGE'
安装 Optimize Anything（macOS / Linux，无需 Rust）

用法：bash install.sh [--version VERSION] [--prefix PATH] [--no-shortcut]

  --version VERSION  安装指定版本，如 0.1.0 或 v0.1.0；默认 latest
  --prefix PATH      安装到 PATH/bin；默认 OA_INSTALL_PREFIX 或 ~/.local
  --no-shortcut      不创建 oa 快捷入口
  --source           在源码仓库内使用 Cargo 编译安装（需要 Rust）
  --help             查看帮助

自动下载对应平台的发布包并校验 SHA-256。已有 oa 命令会保留。
安装目录不在 PATH 时会打印配置命令，不自动修改 shell 配置。
USAGE
}

fail() { printf '错误：%s\n' "$*" >&2; exit 1; }

# Keep source builds explicit; a missing release must never trigger a compiler
# download or silently turn an end-user installation into a source build.
for argument in "$@"; do
  if [[ "$argument" == --source ]]; then
    source_installer="$(cd "$(dirname "$0")" && pwd)/install-source.sh"
    [[ -f "$source_installer" ]] || fail '--source 需要完整源码仓库中的 scripts/install-source.sh。'
    source_args=()
    for argument in "$@"; do
      [[ "$argument" == --source ]] || source_args+=("$argument")
    done
    if [[ ${#source_args[@]} -eq 0 ]]; then
      exec bash "$source_installer"
    else
      exec bash "$source_installer" "${source_args[@]}"
    fi
  fi
done

install_prefix="${OA_INSTALL_PREFIX:-$HOME/.local}"
version=latest
shortcut=true
while [[ $# -gt 0 ]]; do
  case "$1" in
    --prefix|--version)
      [[ $# -ge 2 && -n "$2" && "$2" != -* ]] || fail "$1 需要参数。"
      if [[ "$1" == --prefix ]]; then install_prefix="$2"; else version="$2"; fi
      shift 2 ;;
    --no-shortcut) shortcut=false; shift ;;
    --help|-h) usage; exit 0 ;;
    *) fail "未知参数：$1。使用 --help 查看帮助。" ;;
  esac
done
if [[ "$version" != latest ]]; then
  [[ "$version" =~ ^v?[0-9]+\.[0-9]+\.[0-9]+(-[a-zA-Z0-9.-]+)?$ ]] || fail '版本应为 latest 或 0.1.0 / v0.1.0 这样的版本号。'
  version="v${version#v}"
fi

os="$(uname -s)"
arch="$(uname -m)"
case "$os/$arch" in
  Darwin/arm64|Darwin/aarch64) target=aarch64-apple-darwin ;;
  Darwin/x86_64) target=x86_64-apple-darwin ;;
  Linux/x86_64) target=x86_64-unknown-linux-musl ;;
  Linux/aarch64|Linux/arm64) target=aarch64-unknown-linux-musl ;;
  *) fail "暂不支持 ${os} / ${arch}。支持 macOS、Linux 的 arm64 和 x86_64。" ;;
esac
for tool in curl tar mktemp; do
  command -v "$tool" >/dev/null 2>&1 || fail "未找到 $tool。请先安装该系统工具。"
done
if command -v sha256sum >/dev/null 2>&1; then
  checksum=(sha256sum)
elif command -v shasum >/dev/null 2>&1; then
  checksum=(shasum -a 256)
else
  fail '需要 sha256sum 或 shasum 校验下载文件。'
fi

[[ "$install_prefix" == /* ]] || install_prefix="$PWD/$install_prefix"
bin_dir="$install_prefix/bin"
lib_dir="$install_prefix/lib/optimize-anything"
managed_binary="$lib_dir/optimize-anything"
canonical_target=../lib/optimize-anything/optimize-anything
owned=false
if [[ -L "$bin_dir/optimize-anything" && "$(readlink "$bin_dir/optimize-anything")" == "$canonical_target" ]]; then
  owned=true
elif [[ -e "$bin_dir/optimize-anything" || -L "$bin_dir/optimize-anything" ]]; then
  fail "$bin_dir/optimize-anything 已存在；保留原命令。请使用其他 --prefix。"
fi
if ! $owned && [[ -e "$managed_binary" || -L "$managed_binary" ]]; then
  fail "$managed_binary 已存在且不属于本次安装；请使用其他 --prefix。"
fi
if [[ -e "$managed_binary" || -L "$managed_binary" ]]; then
  [[ -f "$managed_binary" && ! -L "$managed_binary" ]] || fail "$managed_binary 不是本安装器管理的普通文件；保留原路径。"
fi

asset="optimize-anything-$target.tar.gz"
release_base="${OA_RELEASE_BASE_URL:-https://github.com/SMU-DIGA/optimize-anything/releases}"
release_base="${release_base%/}"
case "$release_base" in
  https://*|file://*) ;;
  *) fail '发布源必须使用 HTTPS，或使用 file:// 指向本地发布包目录。' ;;
esac
if [[ "$version" == latest ]]; then
  release_url="$release_base/latest/download"
else
  release_url="$release_base/download/$version"
fi

work_dir="$(mktemp -d "${TMPDIR:-/tmp}/oa-install.XXXXXXXX")"
staged_binary=
cleanup() {
  rm -rf "$work_dir"
  if [[ -n "$staged_binary" ]]; then rm -f "$staged_binary"; fi
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

download() {
  curl --fail --silent --show-error --location --retry 2 \
    --connect-timeout 15 --max-time 120 --proto '=https,file' --proto-redir '=https' \
    --output "$2" "$1" || fail "无法下载 $1。请确认该版本已发布并包含 $target 安装包。"
}
printf '下载 Optimize Anything · %s · %s\n' "$version" "$target"
download "$release_url/$asset" "$work_dir/$asset"
download "$release_url/$asset.sha256" "$work_dir/$asset.sha256"

expected= checksum_name=
read -r expected checksum_name < "$work_dir/$asset.sha256" || fail 'SHA-256 校验文件为空或格式不正确。'
[[ "$expected" =~ ^[0-9a-f]{64}$ && "$checksum_name" == "$asset" ]] || fail 'SHA-256 校验文件格式或文件名不匹配。'
actual="$("${checksum[@]}" "$work_dir/$asset")"
[[ "${actual%% *}" == "$expected" ]] || fail 'SHA-256 校验失败；未修改现有安装。'

# The release archive has one regular root entry. Reject paths, extra files,
# symlinks and hardlinks before extracting anything.
entries="$(tar -tzf "$work_dir/$asset")" || fail '发布包不是有效的 tar.gz。'
[[ "$entries" == optimize-anything ]] || fail '发布包必须只包含根目录下的 optimize-anything。'
listing="$(tar -tvzf "$work_dir/$asset")" || fail '无法读取发布包。'
[[ "$listing" == -* ]] || fail '发布包中的 optimize-anything 必须为普通文件。'
mkdir "$work_dir/extracted"
tar -xzf "$work_dir/$asset" -C "$work_dir/extracted" --no-same-owner
[[ -f "$work_dir/extracted/optimize-anything" && ! -L "$work_dir/extracted/optimize-anything" ]] || fail '发布包缺少可执行文件。'

mkdir -p "$bin_dir" "$lib_dir"
staged_binary="$(mktemp "$lib_dir/.install.XXXXXXXX")"
cp "$work_dir/extracted/optimize-anything" "$staged_binary"
chmod 755 "$staged_binary"
# Rename inside the same filesystem keeps an existing installation intact
# until the verified replacement is completely written.
mv -f "$staged_binary" "$managed_binary"
staged_binary=
if ! $owned; then ln -s "$canonical_target" "$bin_dir/optimize-anything"; fi
printf '\n已安装：%s\n' "$bin_dir/optimize-anything"

if $shortcut; then
  existing_oa="$(command -v oa 2>/dev/null || true)"
  if [[ -n "$existing_oa" && ! "$existing_oa" -ef "$managed_binary" ]]; then
    printf '跳过 oa：已有命令 %s；请使用 optimize-anything。\n' "$existing_oa"
  elif [[ -L "$bin_dir/oa" && "$(readlink "$bin_dir/oa")" == optimize-anything ]]; then
    printf '%s\n' '已保留 oa 快捷入口。'
  elif [[ -e "$bin_dir/oa" || -L "$bin_dir/oa" ]]; then
    printf '跳过 oa：%s 已存在，保留原文件。\n' "$bin_dir/oa"
  elif ln -s optimize-anything "$bin_dir/oa"; then
    printf '%s\n' '已创建 oa → optimize-anything。'
  else
    printf '%s\n' '无法创建 oa 快捷入口；请使用 optimize-anything。' >&2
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
if [[ -n "$existing_main" && ! "$existing_main" -ef "$managed_binary" ]]; then
  printf '\nPATH 中另有 optimize-anything：%s\n' "$existing_main"
  printf '本次安装可通过完整路径启动：%q\n' "$bin_dir/optimize-anything"
fi
printf '\n启动：optimize-anything\n本地示例：optimize-anything --demo production\n'
