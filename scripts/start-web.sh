#!/usr/bin/env bash
# Optional legacy browser prototype; the primary entry point is start.sh.
set -euo pipefail
project_root="$(cd "$(dirname "$0")/.." && pwd)"
cargo build --locked --release --manifest-path "$project_root/Cargo.toml" \
  --target-dir "$project_root/target" -p prototype-server
export PROTOTYPE_ROOT="${PROTOTYPE_ROOT:-$project_root}"
exec "$project_root/target/release/prototype-server" "$@"
