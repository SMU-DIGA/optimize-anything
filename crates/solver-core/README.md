# Exact bounded LP prototype

The solver is implemented in Rust and does not wrap another optimization solver.
It enumerates sets of active constraints, solves their linear equations using exact
Gaussian elimination, checks primal feasibility, and seeks nonnegative dual
multipliers on the same active set. This is a deliberately small reference solver,
not a scalable simplex, interior-point, or nonlinear solver.

`solve(&Model)` supports 1–4 continuous variables, at most 12 explicit linear
constraints, and finite lower/upper bounds for every variable. Decimal and integer
fraction strings have exact rational semantics. Scientific notation is unsupported.
Arithmetic uses reduced fractions and checked `i128`; exceeding an intermediate
arithmetic range returns `arithmetic_limit` with no certificate. It never silently
switches to floating point. A small model can still exceed these arithmetic limits.

## Certificate version 1

The canonical problem is `max cᵀx` subject to `Ax ≤ b`, with free variables `x`.
For `sense = min`, negate the original objective to obtain `c`. The reported
objective value retains the original objective sign.

Canonical rows are ordered as follows:

1. Each explicit constraint, in input order: `le` unchanged; `ge` with all
   coefficients and the right-hand side negated; `eq` first unchanged, then negated.
2. Each variable, in input order: its upper-bound row `xᵢ ≤ upper`, followed by
   its lower-bound row `−xᵢ ≤ −lower`.

`Certificate { version: 1, primal, dual }` contains exact rational strings. The
dual vector has one entry for every canonical row, including bound rows.
The separate checker verifies `Ax ≤ b`, `y ≥ 0`, `Aᵀy = c`, and `cᵀx = bᵀy`.
The free-variable convention requires equality in the dual constraint.

`optimal_candidate` means a certificate candidate exists; consumers should call
the independent checker before displaying an accepted optimality statement.
`no_feasible_vertex` has no infeasibility certificate and must not be displayed as
certified infeasibility. No unboundedness claim is provided; bounds are mandatory.

## Trust boundary

The checker does not invoke enumeration or Gaussian elimination. It shares model
parsing, canonicalization, rational arithmetic, and dot products with this crate;
these are explicitly part of its trusted computing base. Neither crate currently
has a machine-checked correctness proof. Exact certificate checking is not an
end-to-end formal verification claim, nor does it establish that a user's natural
language description was modeled correctly.
