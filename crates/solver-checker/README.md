# Independent certificate checker

The checker verifies LP primal/dual certificates, Farkas infeasibility certificates,
integer feasible solutions, and complete mixed-integer branch-and-bound trees. It
does not call optimization search, simplex, or Gaussian elimination.
See [the core certificate specification](../solver-core/README.md) for row order,
minimization conversion, arithmetic limits, and the shared trusted computing base.

```sh
cargo run --offline -p solver-checker --bin oa-check -- certificate-bundle.json
cargo run --offline -p solver-checker --bin oa-check -- - < certificate-bundle.json
```

The old JSON bundle containing `schema_version: 1`, `model`, and `certificate`
remains supported. Version 2 contains the model and **exactly one** evidence field:

- `certificate`: the same LP primal/dual certificate. For integer models the
  primal must also satisfy integrality; a fractional LP relaxation is rejected.
- `infeasibility_certificate`: `{version: 1, dual: [...]}`. For canonical `Ax <= b`
  with free variables, the checker requires `y >= 0`, `A^T y = 0`, and `b^T y < 0`.
- `feasible_solution`: a vector of exact numeric strings. Acceptance means
  `exact_feasible`, **not** optimal; integer and binary types are checked.
- `mip_certificate`: the complete tree described below.

Omit the path to read standard input. Input is limited to 8 MiB. The process exits with 0
for acceptance and 1 for rejection, malformed input, or unsupported versions.
Verification JSON includes `kernel_formally_verified: false`: this implementation
has not been formally proved. Unknown fields in models and certificates are
rejected rather than ignored.

The checker verifies the model contained in the bundle. The caller must compare
that model with the intended task; a certificate is not an authentication mechanism.

## Complete integer proof

`mip_certificate` contains `version: 1`, an optional `incumbent` solution, and a
flat `nodes` array rooted at index 0. Every node must be reached exactly once;
cycles, reused children, missing nodes, and disconnected nodes are rejected.
There are three node forms:

```json
{"kind":"split","variable":0,"floor":"2","left":1,"right":2}
{"kind":"bound","dual":["1","0"]}
{"kind":"infeasible","certificate":{"version":1,"dual":["1","1"]}}
```

These are structural examples; dual vector lengths must match the specific node's
canonical model. A split must select a discrete variable and an exact integer `k`.
The checker reconstructs its children by intersecting parent bounds with `x <= k`
and `x >= k+1`, which together cover every parent integer assignment. Bounds and
model data are never trusted from a solver-supplied node snapshot.

A bound leaf requires nonnegative dual multipliers with `A^T y = c` and
`b^T y <= incumbent_objective` in the internal maximization convention. An
infeasible leaf requires a Farkas contradiction. With a checked integer incumbent,
the complete tree yields `exact_integer_optimal`; without an incumbent, **every**
leaf must be infeasible, yielding `exact_integer_infeasible`. An incomplete search
cannot be serialized as an accepted optimality proof.

The verifier limits trees to 4095 nodes and depth 1024. All arithmetic is checked
`i128` rational arithmetic; overflow rejects a claim rather than rounding it.
Parsing, canonicalization, arithmetic, compiler/runtime and this unproved checker
remain in the trusted computing base. The certificate is not a machine-checked
proof of the Rust implementation.

## External Lean certificate proofs

Canonical rational LP certificates and complete mixed-integer certificate trees
have Lean soundness theorems and a concrete witness exporter; see
[formal verification](../../docs/formal-verification.md). Each exported witness
must pass the Lean kernel check. This does not prove this Rust implementation or
the JSON-to-model/tree translation. `kernel_formally_verified` remains false.
