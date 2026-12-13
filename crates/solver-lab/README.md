# Solver policy laboratory

**English** · [简体中文](README.zh-CN.md) · [Optimize Anything](../../README.md)

Use `oa-solver-lab` to compare pivot policies in bounded experiments. It leaves
the installed solver's policy unchanged. Run these commands at the workspace root.
The Python snippet extracts the certificate bundle for independent replay.

```sh
cargo build --locked --release -p solver-lab --bins
target/release/oa-solver-lab --rule bland solve examples/transport.json --json
target/release/oa-solver-lab --rule dantzig solve examples/transport.json --json > result.json
python3 -c 'import json
from pathlib import Path
bundle = json.loads(Path("result.json").read_text())["bundle"]
Path("evidence.json").write_text(json.dumps(bundle))'
target/release/oa-check-all evidence.json
```

Both solver commands return a JSON envelope. An accepted result includes
the original model and an exact certificate bundle. The evaluator must compare the bundle's model with
its requested model and pass the evidence to its own frozen `oa-check-all` executable.
Use the external checker for acceptance and measure time independently.
The candidate’s `verification` and `status` fields serve as diagnostics.

The lab defaults to `bland`, which uses the lowest eligible index. `dantzig` chooses the largest
positive reduced cost, breaking ties by index. It records exact ordered bases.
A repeated basis switches the rest of the phase to Bland. The sparse backend
also switches to Bland on reaching its basis-history limit.
Leaving-variable ties always use Bland. Both phases and artificial-variable
cleanup share the same pivot budget. The optional `--iterations N` accepts
0–100000 for continuous LP experiments. A budget or arithmetic limit produces no
certificate and exits unsuccessfully. Checked arithmetic never rounds a proof.

The experimental rule affects continuous LPs only. Integer and binary models use
the unchanged production MIP search. The product defaults to Bland within
64 variables and 128 rows, and to Dantzig with bounded Bland fallback for
larger continuous LPs. See the [backend limits](../solver-core/README.md).
This binary is excluded from end-user release packages.

The same command prefix also accepts tagged `quadratic`, `polynomial` and
`combinatorial` problems through `prototype_api::optimization::Problem`. An example is
`{"kind":"polynomial","model":{...}}`. These families use the production
dispatcher. The current pivot-rule experiment does not change their algorithms.
`--iterations` is rejected outside continuous LPs. The input limit is 8 MiB.

Legacy LP/MIP evidence retains its original `bundle.model` shape. Advanced
evidence is `bundle = {schema_version:3, problem:<original Problem>, evidence:...}`.
The evaluator must match the entire original problem before independent replay.
`oa-check-all [BUNDLE.json|-]` accepts both shapes, with stdin as the default.
The existing `oa-check` executable remains the legacy LP/MIP checker.

The all-family checker exits 0 only on acceptance and prints the familiar top-level
`accepted`, `claim`, `checks`, `message`, `kernel_formally_verified` fields, plus
independently recomputed `solution`, `objective`, `global_bound` and `absolute_gap`
where applicable. It uses the fixed API conversions from the original problem,
including QP-to-polynomial and combinatorial-to-linear reductions. Candidate
output numbers and reports never enter this checker. Errors/rejections exit 1.

`certified_global_gap` denotes a positive, verified absolute error bound.
The field `global_bound` gives an upper bound for max and a lower bound for min. Feasible-only evidence reports `exact_feasible` with no global bound/gap.
All-family RSI comparisons must use these frozen-checker numbers. Existing Lean
LP/MIP proofs do not certify QP or polynomial evidence, and no new formal proof
is asserted by this protocol extension.

Dantzig may use fewer pivots on some instances and more on others. Basis storage
and exact reduced-cost comparisons also have runtime and memory costs. Selecting
a candidate requires measured train/holdout results. The Rust implementation still lacks a complete formal proof.

Run `cargo test --locked -p solver-lab` for policy and evidence regression tests.
See [the RSI experiment guide](../../docs/rsi.en.md) for candidate selection.
