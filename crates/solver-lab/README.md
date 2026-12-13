# Solver policy laboratory

This development executable gives the RSI evaluator real, bounded algorithm
candidates. It does not change the production solver's default policy.

```sh
cargo build --locked --release -p solver-lab --bins
target/release/oa-solver-lab --rule bland solve examples/transport.json --json
target/release/oa-solver-lab --rule dantzig solve examples/transport.json --json
target/release/oa-check-all evidence.json
```

Both commands return the existing solve envelope, including the original model
and exact certificate bundle. The evaluator must compare the bundle's model with
its requested model and pass the evidence to its own frozen `oa-check-all` executable.
The candidate's `verification`, `status`, or timing claims are not an acceptance
authority. A successful in-process check is convenient diagnostic output only.

`bland` uses the lowest eligible index. `dantzig` chooses the largest
positive reduced cost, breaking ties by index. It records exact ordered bases;
the first repeated basis permanently selects Bland for the remaining phase.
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
`combinatorial` problems through `prototype_api::optimization::Problem`:
`{"kind":"polynomial","model":{...}}`. These families use the production
dispatcher; the current pivot-rule experiment does not change their algorithms.
`--iterations` is rejected outside continuous LPs. The input limit is 8 MiB.

Legacy LP/MIP evidence retains its original `bundle.model` shape. Advanced
evidence is `bundle = {schema_version:3, problem:<original Problem>, evidence:...}`.
The evaluator must match the entire original problem before independent replay.
`oa-check-all [BUNDLE.json|-]` accepts both shapes, with stdin as the default.
The existing `oa-check` executable remains the legacy LP/MIP checker.

The new checker exits 0 only on acceptance and prints the familiar top-level
`accepted`, `claim`, `checks`, `message`, `kernel_formally_verified` fields, plus
independently recomputed `solution`, `objective`, `global_bound` and `absolute_gap`
where applicable. It uses the fixed API conversions from the original problem,
including QP-to-polynomial and combinatorial-to-linear reductions. Candidate
output numbers and reports never enter this checker. Errors/rejections exit 1.

`certified_global_gap` denotes a positive, exact absolute objective bound; it is
not exact optimality. The bound is an upper bound for max and a lower bound for
min. Feasible-only evidence reports `exact_feasible` with no global bound/gap.
All-family RSI comparisons must use these frozen-checker numbers. Existing Lean
LP/MIP proofs do not certify QP or polynomial evidence, and no new formal proof
is asserted by this protocol extension.

Dantzig may use fewer pivots on some instances and more on others; basis storage
and exact reduced-cost comparisons also have runtime and memory costs. Selecting
a candidate requires measured train/holdout results. Neither benchmark success
nor exact arithmetic constitutes a formal proof of the Rust implementation.
