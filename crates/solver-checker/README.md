# Independent certificate checker

**English** · [简体中文](README.zh-CN.md) · [Project overview](../../README.md) · [Core certificate specification](../solver-core/README.md) · [Mixed-integer search](../solver-mip/README.md)

`oa-check` verifies LP primal and dual certificates, Farkas infeasibility certificates, feasible solutions and complete mixed-integer proof trees. It checks equations and inequalities directly, without invoking search, simplex or Gaussian elimination. For version 3 bundles from other problem families, use the product command `oa verify` or the development tool [`oa-check-all`](../solver-lab/README.md).

## Check an example

Run these commands from the repository root. The first command after creating a temporary directory exports a certificate bundle. The next two verify the same bundle from a file and from standard input.

```sh
work=$(mktemp -d)
cargo run --locked -p optimize-cli --bin oa -- solve examples/production.json --json --output "$work/proof.json"
cargo run --locked -p solver-checker --bin oa-check -- "$work/proof.json"
cargo run --locked -p solver-checker --bin oa-check -- - < "$work/proof.json"
```

Omitting the path also selects standard input. Input is limited to 8 MiB. The process exits with 0 on acceptance and 1 on rejection, malformed input or an unsupported version. Unknown fields in models and certificates cause rejection.

**Check the embedded model against your intended problem.** A valid certificate establishes a claim about the model inside the bundle. It cannot authenticate its source or confirm that the model captures your requirements.

## Bundle format

The checker accepts the original JSON bundle with `schema_version: 1`, `model` and `certificate`. Version 2 contains `model` and exactly one non-null evidence field.

| Field | Checks |
| --- | --- |
| `certificate` | Primal and dual LP optimality conditions. The primal point must also meet any integer or binary restrictions. |
| `infeasibility_certificate` | A version 1 Farkas witness with a `dual` vector. For canonical `Ax ≤ b` with free variables, check `y ≥ 0`, `Aᵀy = 0` and `bᵀy < 0`. |
| `feasible_solution` | A vector of exact numeric strings satisfying the constraints, bounds and variable types. The accepted claim is `exact_feasible`. Optimality remains open. |
| `mip_certificate` | A complete branch-and-bound proof tree, described below. |

## Complete integer proof

`mip_certificate` contains `version: 1`, an optional `incumbent` solution and a flat `nodes` array rooted at index 0. All nodes must be reached exactly once. Cycles, shared or missing children and disconnected nodes invalidate the proof.

Each line below illustrates one possible node shape. A real dual vector needs one entry per canonical row of the node's model.

```text
{"kind":"split","variable":0,"floor":"2","left":1,"right":2}
{"kind":"bound","dual":["1","0"]}
{"kind":"infeasible","certificate":{"version":1,"dual":["1","1"]}}
```

A split selects a discrete variable and an exact integer `k`. The checker reconstructs the two children by intersecting the parent's bounds with `x ≤ k` and `x ≥ k + 1`. Their union covers every integer assignment allowed by the parent. The checker derives node models from the original model and the splits.

A bound leaf requires nonnegative dual multipliers, `Aᵀy = c` and `bᵀy ≤ incumbent_objective` under the internal maximization convention. An infeasible leaf requires a Farkas contradiction. With a verified integer incumbent the complete proof yields `exact_integer_optimal`. With no incumbent, **every leaf must be infeasible** to establish `exact_integer_infeasible`. An incomplete tree cannot prove optimality.

The verifier limits trees to 4,095 nodes and a depth of 1,024. Input numbers and stored split successors remain bounded by `i128`. The [checker](src/exact.rs) promotes overflowing products, sums and comparisons to arbitrary-precision rationals. Large values require additional time and memory.

## Formal verification status

[Lean proofs](../../docs/formal-verification.en.md#production-equivalence) cover extracted checked arithmetic, promotion during verification, canonical LP and Farkas decisions, integrality, splits and bound leaves. Search retains its machine arithmetic limits. Source extraction, arithmetic libraries, JSON translation and the full program still require trust. The flag `kernel_formally_verified` remains `false`. An optional exporter generates Lean proofs for individual certificates.
