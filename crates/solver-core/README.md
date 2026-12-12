# Exact two-phase simplex

This crate implements an exact two-phase primal simplex algorithm in Rust. It does
not wrap another optimization solver. Phase I constructs feasibility using
artificial variables; Phase II optimizes the original objective. Bland's entering
and leaving rules handle degenerate bases without cycling. The algorithmic basis
is standard linear programming; see [MIT linear programming lecture notes](https://math.mit.edu/~shor/18.310/lpnotes310.pdf).

`solve_lp(&Model)` supports 1–64 variables, at most 128 explicit linear constraints,
and finite lower/upper bounds for every variable. `MAX_VARIABLES` and
`MAX_CONSTRAINTS` expose these limits. Equalities become two canonical inequalities.
A contradictory bound pair is retained and can produce a Farkas certificate rather
than being silently repaired.

Variables have `kind: "continuous" | "integer" | "binary"`; omission defaults to
`continuous`. **This crate solves their continuous LP relaxation.** The separate
MIP layer enforces integrality. Binary bounds must each be in `[0,1]`; no rounding
or clipping occurs. `solve` is a compatibility alias for `solve_lp`.

## Exact arithmetic and resource limits

Integer, decimal, and integer-fraction strings have exact rational semantics.
Scientific notation, NaN, and infinite bounds are unsupported. Arithmetic uses
reduced fractions and checked `i128`. An intermediate operation outside that range
returns `arithmetic_limit`; it never switches to floating point. Large denominators
can exhaust the range even in a small model.

`solve_lp_with_limit(&Model, usize)` accepts an explicit pivot budget. The default
is `DEFAULT_LP_ITERATIONS = 10_000`. Phase I, artificial-variable cleanup, and Phase
II share that budget. A zero budget can still accept a model whose initial basis
already proves optimality or infeasibility, but cannot perform a pivot. `iterations`
reports completed pivots. `algorithm` is `exact_two_phase_simplex`; deprecated
`vertices_checked` remains zero.

The implementation uses a dense tableau. Supporting 64 variables does not imply
every model of that size will finish within the pivot or arithmetic budget, or
that this is competitive with mature sparse LP solvers.

The opt-in development entry point `solve_lp_with_rule(model, budget, PivotRule)`
also supports `Dantzig`: the largest positive reduced cost enters, ties use the
smallest index, and a repeated exact basis switches the current phase permanently
to Bland. Leaving ties remain Bland. This policy is exposed by the development
[`solver-lab`](../solver-lab/README.md) executable for independent RSI evaluation;
the production default is unchanged. The alternative is a candidate, not a
performance guarantee or a new correctness claim.

## Certificate version 1

The canonical problem is `max cᵀx` subject to `Ax ≤ b`, with free variables `x`.
For `sense = min`, negate the original objective to obtain `c`. The result's
`objective` field retains the original objective sign.

Canonical rows retain a stable order:

1. Each explicit constraint, in input order: `le` unchanged; `ge` with all
   coefficients and the right-hand side negated; `eq` first unchanged, then negated.
2. Each variable, in input order: upper bound `xᵢ ≤ upper`, then lower bound
   `−xᵢ ≤ −lower`.

Internally, the solver substitutes `x = lower + z`, `z ≥ 0`. Negative shifted
right-hand sides receive artificial variables. Slack reduced costs recover
canonical row multipliers; reduced costs for `z ≥ 0` are transferred to the existing
lower-bound rows. Certificates therefore refer to the original canonical model,
not the temporary tableau or its variable shift.

### Optimality

`Certificate { version: 1, primal, dual }` contains exact rational strings. The
dual has one entry for every canonical row, including bound rows. Check:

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

`InfeasibilityCertificate { version: 1, dual }` uses the same row order. Check:

```text
y ≥ 0
Aᵀy = 0
bᵀy < 0
```

These Farkas multipliers contradict feasibility of the original linear system.
LP infeasibility also implies infeasibility of any integer subset; the converse
does not hold, so integer-only infeasibility needs the MIP proof machinery.

## Result states

| Status | Meaning |
| --- | --- |
| `optimal_candidate` | Primal/dual LP certificate candidate; independently check before accepting. |
| `infeasible_candidate` | Farkas certificate candidate; independently check before accepting. |
| `iteration_limit` | Pivot budget exhausted; no optimality or infeasibility certificate is claimed. |
| `arithmetic_limit` | A checked exact arithmetic operation exceeded the implementation range. |
| `unsupported` | Model dimensions, numeric syntax, or variable domain is outside the contract. |
| `unknown` | An unexpected internal simplex condition prevented a defensible conclusion. |

Only optimality returns `solution`, `objective`, and `certificate`. Infeasibility
returns `infeasibility_certificate`. Limits and unknown states carry neither proof;
they are not infeasibility claims. With required finite bounds there is no public
unboundedness claim.

## Trust boundary and tests

The independent checker does not invoke simplex or Gaussian elimination. It shares
model parsing, canonicalization, rational arithmetic, and dot products with this
crate; these are explicitly part of its trusted computing base. There is no
machine-checked correctness proof of this Rust implementation. Exact certificate
checking is not end-to-end formal verification or proof of natural-language intent.

Tests include 180 deterministic random two-dimensional LPs compared with a separate
Cramer's-rule vertex oracle, exact certificate equations for optimal and infeasible
cases, the classical degenerate cycling example, negative and contradictory bounds,
equalities, minimization, zero objectives, fractions, overflow, iteration limits,
64-variable transportation, 128 explicit constraints, and the user-facing production
and transportation examples.

```sh
cargo test --offline -p solver-core
```

## External Lean certificate proofs

Canonical rational LP certificates and complete mixed-integer certificate trees
have Lean soundness theorems and a concrete witness exporter; see
[formal verification](../../docs/formal-verification.md). Each exported witness
must pass the Lean kernel check. This does not prove this Rust implementation or
the JSON-to-model/tree translation. `kernel_formally_verified` remains false.
