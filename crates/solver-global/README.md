# Exact bounded polynomial search

**English** · [简体中文](README.zh-CN.md) · [Optimize Anything](../../README.md)

`solver-global` searches finite boxes with exact checked `i128` rational interval
arithmetic. Variables may be continuous, integer or binary. Objective and
constraints are explicit sums of polynomial monomials. `powers[i]` is the
nonnegative exponent of variable `i`. This supports nonconvex polynomial models,
but not unbounded domains or transcendental functions.

```rust
let options = solver_global::GlobalOptions::default();
let cancel = std::sync::atomic::AtomicBool::new(false);
let result = solver_global::solve(&problem, &options, &cancel);
if let Some(certificate) = &result.certificate {
    let independently_checked = solver_global::verify(&problem, certificate);
    assert!(independently_checked.accepted);
}
```

`validate_problem` checks the model without starting a search. `verify` and
`verify_with_cancel` traverse the certificate independently of the search and
recompute every interval and the objective bound from the original model.
`verify_feasible` checks one candidate directly against the original bounds,
integer/binary domains and polynomial constraints.

The certificate is a complete rooted tree. A continuous split covers `[lo, at]`
and `[at, hi]`. An integer split covers `[lo, at]` and `[at+1, hi]`, with integer
`at`. Integer bounds are rounded inward and binary bounds intersected with
`[0,1]`. Each leaf is an empty domain, an exact strict interval contradiction for
one constraint, or an objective bound within the incumbent's requested absolute
tolerance. The checker rejects missing/shared/cyclic/orphan nodes, invalid cuts,
false leaves, invalid incumbents and negative/excessive gaps. With no incumbent,
only empty/contradictory leaves can establish infeasibility.

| Result | Independent claim | Meaning |
| --- | --- | --- |
| `optimal` | `exact_optimal` | Complete tree and zero absolute objective gap |
| `proven_gap` | `certified_global_gap` | Complete tree, feasible incumbent, gap at most `epsilon` |
| `infeasible` | `exact_infeasible` | Complete tree excludes every point in the domain |
| `feasible` | `exact_feasible` | Verified incumbent only, search stopped without a global proof |
| `unknown` | none | No certified incumbent or global conclusion |
| `cancelled` | none while cancellation is active | Any retained incumbent needs a separate successful point check |

`global_bound` is an **upper** bound for maximization and a **lower** bound for
minimization, expressed in the original objective direction. `absolute_gap` is
nonnegative and exact. Budget/cancellation/overflow results contain no incomplete
certificate, no global bound and no global gap. A feasible incumbent survives
only if the independent point checker accepts it.

Duplicate power vectors are combined exactly and zero coefficients removed.
Constant monomials use exponent-zero factors equal to one. Odd powers are
monotone. Even powers use zero as their interval minimum when the box crosses
zero. General products use all four endpoint products. All comparisons, sums,
products and powers use checked rational arithmetic. Overflow stops the claim.

Limits are 8 variables, 64 constraints, total degree 8, 128 terms per polynomial,
1024 total input terms, 4095 proof nodes and depth 64. The default search uses
2047 nodes, depth 48 and `epsilon = 1/1000`. Search and checker each have a
2,000,000-step arithmetic-work budget. Search statistics exclude the separate
checker pass. Search samples midpoint/endpoints plus at most 256 initial corners.
Sampling is only an incumbent heuristic. Narrow
feasible sets or loose interval bounds can exhaust a budget, especially at
zero tolerance on continuous models.

The examples include the double-well quartic `x^4 - 2x^2`, with minimum `-1`,
and the expanded two-variable Rosenbrock polynomial. Interval dependency can make
Rosenbrock bounds loose. Over `[0,1]^2`, the root interval gives lower bound
`-201`, while `(1,1)` has objective `0`. A tolerance of `256` certifies that coarse
gap `201`. A positive gap leaves exact optimality unproved. Smaller tolerances require
branching and may exhaust the budget. No runtime-performance claim is made here.

The trusted computing base includes Rust compilation, model parsing/normalization,
the shared `solver-core::Rational` arithmetic, interval primitives and this
checker implementation. There is **no Lean proof of this new global checker or
its tree semantics**. Every verification report keeps
`kernel_formally_verified = false`. Existing LP/MIP Lean proofs do not cover
these polynomial certificates.

Regression tests are in `tests/global.rs`, including mixed domains, nonlinear
constraints, arithmetic limits, cancellation and forged certificates. From the workspace root,
run `cargo test --locked -p solver-global`.
