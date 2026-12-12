#!/usr/bin/env bash
set -euo pipefail

usage() {
  printf '%s\n' 'Usage: scripts/package-release.sh TARGET VERSION [OUTPUT_DIR] [BINARY_PATH]'
  printf '%s\n' 'Packages an already-built native binary; VERSION does not include the v prefix.'
}

if [[ $# -eq 1 && ( "$1" == --help || "$1" == -h ) ]]; then
  usage
  exit 0
fi
if [[ $# -lt 2 || $# -gt 4 ]]; then
  usage >&2
  exit 2
fi

release_target="$1"
release_version="$2"
case "$release_target" in
  aarch64-apple-darwin|x86_64-apple-darwin|x86_64-unknown-linux-musl|aarch64-unknown-linux-musl) ;;
  *) printf 'Unsupported release target: %s\n' "$release_target" >&2; exit 2 ;;
esac
if [[ ! "$release_version" =~ ^[0-9]+\.[0-9]+\.[0-9]+(-[0-9A-Za-z.-]+)?$ ]]; then
  printf 'Invalid release version: %s\n' "$release_version" >&2
  exit 2
fi

project_root="$(cd "$(dirname "$0")/.." && pwd)"
output_dir="${3:-$project_root/artifacts/release}"
binary_path="${4:-$project_root/target/$release_target/release/optimize-anything}"
if [[ ! -f "$binary_path" || ! -x "$binary_path" || -L "$binary_path" ]]; then
  printf 'Expected a regular executable: %s\n' "$binary_path" >&2
  exit 1
fi
actual_version="$("$binary_path" --version)"
if [[ "$actual_version" != "optimize-anything $release_version" ]]; then
  printf 'Version mismatch: expected optimize-anything %s, got %s\n' "$release_version" "$actual_version" >&2
  exit 1
fi

mkdir -p "$output_dir"
output_dir="$(cd "$output_dir" && pwd)"
archive="optimize-anything-$release_target.tar.gz"
staging_dir="$(mktemp -d "${TMPDIR:-/tmp}/oa-release.XXXXXX")"
trap 'rm -rf "$staging_dir"' EXIT
cp "$binary_path" "$staging_dir/optimize-anything"
chmod 755 "$staging_dir/optimize-anything"
# COPYFILE_DISABLE avoids macOS AppleDouble metadata entries in the archive.
COPYFILE_DISABLE=1 tar -czf "$output_dir/$archive" -C "$staging_dir" optimize-anything
(
  cd "$output_dir"
  if command -v sha256sum >/dev/null 2>&1; then
    sha256sum "$archive" > "$archive.sha256"
  elif command -v shasum >/dev/null 2>&1; then
    shasum -a 256 "$archive" > "$archive.sha256"
  else
    printf '%s\n' 'SHA-256 tool missing: install sha256sum or shasum.' >&2
    exit 1
  fi
)
printf '%s\n' "$output_dir/$archive" "$output_dir/$archive.sha256"
