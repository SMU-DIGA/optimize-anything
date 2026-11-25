#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
cargo build --locked --release -p prototype-wasm --target wasm32-unknown-unknown
mkdir -p prototype/dist
cp target/wasm32-unknown-unknown/release/prototype_wasm.wasm prototype/dist/core.wasm
cp solver-plan.html prototype/dist/solver-plan.html
printf 'Built browser Rust engine: prototype/dist/core.wasm\n'
