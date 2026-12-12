#!/usr/bin/env bash
set -euo pipefail
project_root="$(cd "$(dirname "$0")/.." && pwd)"
cargo build --locked --release --manifest-path "$project_root/Cargo.toml" \
  --target-dir "$project_root/target" -p optimize-cli --bin optimize-anything
exec "$project_root/target/release/optimize-anything" "$@"
