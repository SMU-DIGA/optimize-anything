#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
cargo build --locked --release -p prototype-server
exec target/release/prototype-server "$@"
