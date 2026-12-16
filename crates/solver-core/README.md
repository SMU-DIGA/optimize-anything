# Exact two-phase simplex

**English** · [简体中文](README.zh-CN.md) · [Project overview](../../README.md) · [Mixed-integer search](../solver-mip/README.md) · [Certificate checker](../solver-checker/README.md)

This crate implements an exact two-phase primal simplex algorithm in Rust.
Phase I constructs feasibility using
artificial variables. Phase II optimizes the original objective. See the
[MIT linear programming lecture notes](https://math.mit.edu/~shor/18.310/lpnotes310.pdf).

`solve_lp(&Model)` requires finite lower and upper bounds. Continuous LPs support
1–1,024 variables and up to 2,048 explicit linear constraints (`MAX_LP_VARIABLES`,
`MAX_LP_CONSTRAINTS`). Any integer or binary column keeps the 64 variable and
128 constraint limits (`MAX_VARIABLES`, `MAX_CONSTRAINTS`). The CLI's 8 MiB file
limit can bind first. Equalities become two canonical inequalities.
A contradictory bound pair is retained and can produce a Farkas certificate.

Variable `kind` may be `continuous`, `integer` or `binary` and defaults to
`continuous`. **This crate solves the continuous LP relaxation.** The separate
MIP layer enforces integrality. Binary bounds must each be in `[0,1]`. No rounding
or clipping occurs. `solve` is a compatibility alias for `solve_lp`.

## Exact arithmetic and resource limits

Integer, decimal, and integer-fraction strings have exact rational semantics.
Scientific notation, NaN, and infinite bounds are unsupported. Arithmetic uses
reduced fractions and checked `i128`. Large denominators can exhaust that range even in a small model.
On an arithmetic limit, a continuous LP can use the remaining pivots to select
a basis numerically. [Recovery](src/simplex/recovery.rs) fits rational values
or factors the basis exactly. It checks feasibility and equal primal and dual
values in the original coordinates. Failed recovery leaves `arithmetic_limit`.

`solve_lp_with_limit(&Model, usize)` accepts an explicit pivot budget. The default
is `DEFAULT_LP_ITERATIONS = 10_000`. Phase I, artificial-variable cleanup, and Phase
II share that budget. A zero budget can still accept a model whose initial basis
already proves optimality or infeasibility, but cannot perform a pivot. `iterations`
reports completed pivots. Deprecated `vertices_checked` remains zero.

## Backend selection and exact witnesses

Within 64 variables and 128 explicit rows the default stays Bland on a dense
tableau (`exact_two_phase_simplex`). Beyond either threshold continuous LPs
use [revised simplex](src/sparse.rs) with sparse columns and a product-form
basis inverse. Shift `x = lower + z` so that `z ≥ 0`. Retain the upper bounds
and every explicit row. Slacks are implicit unit columns. A negative shifted
right-hand side starts with an artificial variable after row negation.

For an entering column `a` and leaving row `r`, compute `d = B⁻¹a`. The new
basis is `B` times the identity with column `r` replaced by `d`. Store the pivot
and nonzero entries of `d`. Apply the inverse factors in pivot order to solve
for directions, and their transposes in reverse order to compute dual prices.
Undo row signs and restore each omitted lower-bound multiplier as the negated
reduced cost. This recovers the original dual or Phase I Farkas witness in the
canonical order below. The checker recomputes both sides against the full model.

Large LPs default to `exact_sparse_revised_simplex_dantzig_bland_fallback`.
Dantzig selects the largest positive reduced cost with lowest-index ties.
An ordered basis repeat or exhaustion of the 1,000,000-index history budget
switches the rest of that phase to Bland. Leaving ties always use Bland.
`solve_lp_with_rule` and [solver-lab](../solver-lab/README.md) can explicitly
select either rule, including `exact_sparse_revised_simplex` with Bland.
The factor storage budget is 1,000,000 nonzero terms. Exhaustion without successful recovery returns
`arithmetic_limit` with an explanatory message and no claim. Neither the
dimension caps nor the pivot policy guarantee completion within a time budget.

## Certificate version 1

The canonical problem is `max cᵀx` subject to `Ax ≤ b`, with free variables `x`.
For `sense = min`, negate the original objective to obtain `c`. The result's
`objective` field retains the original objective sign.

The order of canonical rows is fixed.

1. Process explicit constraints in input order. Preserve `le`. For `ge`, negate all
   coefficients and the right-hand side. For `eq`, include the original row and then its negation.
2. Process variables in input order. Include the upper bound `xᵢ ≤ upper` before
   the lower bound `−xᵢ ≤ −lower`.

Internally, the solver substitutes `x = lower + z`, `z ≥ 0`. Negative shifted
right-hand sides receive artificial variables. Slack reduced costs recover
canonical row multipliers. Reduced costs for `z ≥ 0` are transferred to the existing
lower-bound rows. Certificates therefore refer to the original canonical model.

### Optimality

`Certificate { version: 1, primal, dual }` contains exact rational strings. The
dual has one entry for every canonical row, including bound rows. All four conditions must hold.

```text
Ax ≤ b
y ≥ 0
Aᵀy = c
cᵀx = bᵀy
```

The free-variable convention requires equality in the dual constraint. For models
with integer/binary variables, this LP certificate alone does not establish an
integer optimum unless the primal point also meets their domains or a complete
MIP proof is checked by the MIP verification layer.

### Infeasibility

`InfeasibilityCertificate { version: 1, dual }` uses the same row order. All three conditions must hold.

```text
y ≥ 0
Aᵀy = 0
bᵀy < 0
```

These Farkas multipliers contradict feasibility of the original linear system.
LP infeasibility also implies infeasibility of any integer subset. The converse
does not hold, so integer-only infeasibility needs the MIP proof machinery.

## Result states

| Status | Meaning |
| --- | --- |
| `optimal_candidate` | A primal and dual LP certificate awaits independent verification. |
| `infeasible_candidate` | A Farkas certificate awaits independent verification. |
| `iteration_limit` | The pivot budget ran out before a proof was available. |
| `arithmetic_limit` | An exact operation exceeded the arithmetic range or the sparse factor storage budget ran out. |
| `cancelled` | A cancellation request stopped the solve and suppressed any claim. |
| `unsupported` | Model dimensions, numeric syntax, or variable domain is outside the contract. |
| `unknown` | An unexpected internal simplex condition prevented a defensible conclusion. |

Only optimality returns `solution`, `objective`, and `certificate`. Infeasibility
returns `infeasibility_certificate`. Limits, cancellations and unknown states leave
optimality and infeasibility unresolved. With required finite bounds there is no public
unboundedness claim.

## Trust boundary and tests

The independent checker does not invoke simplex or Gaussian elimination. It shares
model parsing, canonicalization, rational arithmetic, and dot products with this
crate. These are explicitly part of its trusted computing base. There is no
machine-checked correctness proof of this Rust implementation. Certificate
checking cannot establish whether the model captures natural-language intent.

Tests include 180 deterministic random two-dimensional LPs compared with a separate
Cramer's-rule vertex oracle, exact certificate equations for optimal and infeasible
cases, the classical degenerate cycling example, negative and contradictory bounds,
equalities, minimization, zero objectives, fractions, overflow, iteration limits,
64-variable transportation, 128 explicit constraints, and the user-facing production
and transportation examples.

Run the tests from the repository root.

```sh
cargo test --locked -p solver-core
```

## External Lean certificate proofs

[Lean proofs](../../docs/formal-verification.en.md#production-equivalence) cover extracted checked arithmetic, promotion during verification, canonical LP and Farkas decisions, integrality, splits and bound leaves. Search retains its machine arithmetic limits. Source extraction, arithmetic libraries, JSON translation and the full program still require trust. The flag `kernel_formally_verified` remains `false`. An optional exporter generates Lean proofs for individual certificates.
