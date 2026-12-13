# Exact convex quadratic prototype

**English** · [简体中文](README.zh-CN.md) · [Optimize Anything](../../README.md)

`QpProblem { linear: solver_core::Model, quadratic: Vec<Vec<String>> }` means

```
f(x) = 1/2 xᵀ Q x + cᵀ x
```

`c`, direction, affine constraints and finite variable bounds come from `linear`.
`Q` must be exactly symmetric. The backend accepts continuous variables only.
For minimization it requires `Q` positive semidefinite. For maximization it
requires `-Q` positive semidefinite. Unsupported discrete and nonconvex problems
can be routed to the [bounded polynomial backend](../solver-global/README.md).

The solver enumerates subsets of canonical active constraints, solves their KKT
linear systems using checked rational Gaussian elimination, and skips singular
systems. Default budget is 10,000 active sets, capped at 100,000. Supported input
size is at most 8 variables and 64 canonical rows (including both sides of each
equality and variable bounds). This is a small-problem prototype, with exponential
enumeration cost. Exhaustion or singular systems do not prove infeasibility.

`solve`, `solve_with_options`, and `solve_with_options_and_cancellation` return a
candidate only after the separate checker accepts it. Cancellation is checked at
active-set and elimination boundaries and suppresses the point and certificate.
Exact arithmetic overflow returns `arithmetic_limit` and stops the search. `nonconvex`, `active_set_limit`, `unknown`, `unsupported`, and
`cancelled` carry no optimality certificate.

## Evidence and independent checking

`verify(&problem, &certificate)` does not invoke search, Gaussian elimination, or
the solver's LDL factorization. It checks these exact identities and inequalities.

- `H = L D Lᵀ`, where `L` is unit lower triangular and every diagonal entry of `D`
  is nonnegative. `H = Q` for minimization and `H = -Q` for maximization.
- All original affine constraints and bounds, normalized as `A x <= b`.
- One nonnegative dual multiplier for every canonical row.
- `H x + g + Aᵀ λ = 0`, with `g = c` for minimization and `g = -c` for maximization.
- Complementarity requires `λᵢ (bᵢ - Aᵢ x) = 0` for every row.

For any other feasible `z`, set `d = z - x` and use the signed minimization
objective `F`. The checked identities give

```
F(z) - F(x) = -λᵀ A d + 1/2 dᵀ H d >= 0.
```

The first term is nonnegative by feasibility and complementarity. The second is
nonnegative because it is `1/2 (Lᵀd)ᵀ D (Lᵀd)`. Thus the evidence is sufficient
for global optimality, without needing a strict-feasibility assumption. The
checker recomputes the original, unsigned objective value from the problem and
point. See Boyd and Vandenberghe, *Convex Optimization*, §5.5.3, for
[KKT sufficiency for convex problems](https://web.stanford.edu/~boyd/cvxbook/bv_cvxbook.pdf).

Acceptance returns `claim = "exact_convex_quadratic_optimal"` and
`kernel_formally_verified = false`. The Rust checker is not formally verified.
It shares model parsing, affine normalization and checked `i128` rational
arithmetic with other solver components. Those remain trusted implementation
dependencies. A valid mathematical certificate does not establish that every
implementation component is correct.

## Tests

`tests/quadratic.rs` covers interior and boundary optima, concave maximization,
negative and fractional solutions, equality/`ge` constraints, singular PSD and
zero-Hessian objectives, a handwritten LDL/KKT certificate, forged certificates,
changed inputs, nonconvex rejection, cancellation, resource limits and arithmetic
overflow. A separable analytic oracle checks generated two-dimensional problems
without using the active-set or elimination algorithm.

Run `cargo test --locked -p solver-quadratic -- --test-threads=1` from the
workspace root. The tests require no external proof tools.
