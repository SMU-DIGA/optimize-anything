#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
cargo build --locked -p prototype-server
exec target/debug/prototype-server "$@"
