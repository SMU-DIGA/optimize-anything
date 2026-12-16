# What the solver can certify

**English** · [简体中文](optimization-guarantees.md) · [Overview](../README.md) · [CLI guide](guide.md) · [Formal verification](formal-verification.en.md)

Optimize Anything checks mathematical evidence against the model you reviewed. The search procedure may stop early. A separate checker decides which conclusion the evidence supports. A valid certificate cannot tell you whether the model captures the business decision you intended.

## Read a result

Run the [production example](../examples/production.json) from the repository root with the CLI installed. If the `oa` shortcut belongs to another program, use `optimize-anything` for both commands. Use a fresh output directory for the certificate.

```sh
work=$(mktemp -d)
oa solve examples/production.json --json --output "$work/production.json"
oa verify "$work/production.json" --json
```

The model maximizes `3x + 2y` subject to `x + y ≤ 4`, `2x + y ≤ 5` and `0 ≤ x,y ≤ 4`. The point `(1,3)` is feasible and yields 9. Adding the first two inequalities proves `3x + 2y ≤ 9` for *every* feasible point. The checker can establish optimality by checking the point and these multipliers, without rerunning simplex.

Look for `verification.accepted` and `verification.claim` in the solve output. For this model the values are `true` and `exact_optimal`. The solver may still call the point `optimal_candidate` in `result.status`. The checker supplies the guarantee.

| Accepted claim | What follows |
| --- | --- |
| `exact_optimal`, `exact_integer_optimal` or `exact_convex_quadratic_optimal` | The point is feasible and attains the proven global bound. |
| `certified_global_gap` | The point is feasible. For minimization, `global_bound ≤ optimum ≤ objective`. For maximization the inequalities reverse. `absolute_gap` bounds the remaining possible improvement in objective units. |
| `exact_infeasible` or `exact_integer_infeasible` | The proof rules out all feasible points in the specified domain. |
| `exact_feasible` | The point satisfies the model. Its distance from the optimum remains unknown. |
| No accepted claim | The run establishes no mathematical conclusion. Check for cancellation, unsupported input, exhausted budgets, arithmetic limits or verification failure. |

In an interactive session use `/export` and `/verify`. The exported bundle contains the model, so handle it as you would the input data. Check that its objective, units, bounds, domains and constraints match the problem you meant to solve. The checker can verify a valid certificate for a different model if you give it that model instead.

## Supported models and limits

All variables require finite lower and upper bounds. The CLI reads up to 8 MiB per model or evidence file. JSON input still stores full coefficient rows, so a dense model can exceed the size limit before reaching the dimension limits.

| Family | Input and budgets | Possible evidence |
| --- | --- | --- |
| Continuous linear programs (LP) | 1,024 variables, 2,048 explicit rows. Default 10,000 pivots across both phases. | Primal and dual values agree, or a Farkas contradiction. |
| Mixed-integer linear programs (MILP) | 64 variables, 128 explicit rows. Continuous, integer and binary variables. Default 512 nodes and 20,000 total LP pivots. | A complete branch-and-bound proof, or a feasible incumbent if the search stops early. |
| Convex quadratic programs | Continuous, symmetric objective matrix, linear constraints. Up to 8 variables, 64 normalized rows including bounds. Default 10,000 active sets. | Exact positive semidefinite factorization and optimality conditions. |
| Bounded polynomials, including nonconvex quadratics and mixed-integer models | Up to 8 variables, 64 constraints, total degree 8. Up to 128 terms per expression and 1,024 overall. | A complete interval tree can prove infeasibility, optimality or a global gap. The checker can also accept a feasible point alone. |
| Combinatorial problems | 0/1 knapsack with up to 64 items, rectangular assignment up to 8 × 8, complete directed traveling salesperson with 2–7 cities. | The checker rebuilds the fixed MILP reduction and checks its evidence. |

**Linear search.** At most 64 variables and 128 explicit rows use dense simplex with Bland's rule. Larger continuous LPs use [sparse revised simplex](../crates/solver-core/README.md) with Dantzig pricing and a fallback to Bland when a basis repeats or the history budget runs out. Accumulated basis updates have a limit of 1,000,000 nonzero entries. Exceeding it returns `arithmetic_limit`. Both paths check evidence on the original model. The [LP evaluation](scaling/expanded/README.en.md) shows why dimension limits alone tell you little about solve rates.

**Integer search.** The [general search](../crates/solver-mip/README.md) can use variable bounds to drop redundant rows or establish a contradiction. Certificates still refer to the original constraints. The specialized 0–1 knapsack search uses dynamic programming for a candidate and exact fractional bounds for pruning. A candidate alone establishes feasibility only after verification. The 512-node default also applies to knapsack proofs.

**Quadratic objectives.** The convention is `½ xᵀQx + cᵀx`, with `c = linear.objective`. Convexity requires a positive semidefinite `Q` for minimization or `−Q` for maximization. Discrete or nonconvex inputs and searches that find no suitable Karush–Kuhn–Tucker (KKT) certificate can use the bounded polynomial path. The quadratic input must also fit that path's 64 original constraints. The evidence keeps the original matrix and linear conditions.

**Polynomial search.** The default is 2,047 nodes, depth 48 and absolute tolerance `1/1000`. Search and verification each have a budget of 2,000,000 counted arithmetic steps. After a node, depth or numerical limit, the solver can use its remaining arithmetic budget to try up to 512 grid points for a feasible witness. These samples cannot prove a bound. Very narrow feasible regions and equalities admitting only irrational solutions can defeat a rational witness search. Checked `i128` rational arithmetic can overflow. The solver stops the affected exact computation instead of silently substituting floating-point results.

The interface has no general representation for conic or semidefinite programs, transcendental or black-box functions, unbounded variables, or specialized stochastic and robust models. Avoid inserting arbitrary finite bounds to fit the format. They can change the optimum or feasibility.

## How to inspect the mathematics

### Linear and integer proofs

For a normalized maximization problem `Ax ≤ b`, nonnegative multipliers `y` with `Aᵀy = c` give the bound `cᵀx ≤ bᵀy`. If a feasible point attains it, the point is optimal. If `Aᵀy = 0` and `bᵀy < 0`, summing the rows gives a contradiction. The checker includes variable bounds in the normalized rows.

An integer split at `k` covers `x ≤ k` and `x ≥ k+1`. A complete tree covers the entire integer domain. To prove optimality, each leaf must be infeasible or have a bound no better than the verified incumbent. To prove infeasibility, every leaf must be infeasible.

### Convex quadratic proofs

Convert the objective to minimization. The checker verifies `H = LDLᵀ` with nonnegative diagonal `D`, then checks `Ax ≤ b`, `λ ≥ 0`, `Hx + c + Aᵀλ = 0` and `λᵢ(Aᵢx − bᵢ) = 0`. For any feasible point `z`,

```text
f(z) − f(x) = (Hx + c)ᵀ(z − x) + ½ (z − x)ᵀH(z − x) ≥ 0.
```

These conditions suffice for global optimality. Failure to find such a certificate leaves feasibility open. See [Boyd and Vandenberghe, Convex Optimization](https://stanford.edu/~boyd/cvxbook/) for background.

### Polynomial bounds and reductions

Exact interval addition, multiplication and integer powers enclose all values in each box. Continuous splits use closed intervals `[l,a]` and `[a,u]`. Integer splits use `[l,k]` and `[k+1,u]`. The checker reconstructs boxes from the root, rejects cycles, shared or orphaned nodes and invalid splits, and checks each leaf for an empty domain, a violated constraint or a sufficiently strong objective bound. An incomplete tree cannot certify a global gap.

For knapsack, each bit selects one item with its original weight and value. Assignment requires exactly one task per person and at most one person per task. For routing, degree constraints give a cycle cover. The ordering rows `uᵢ − uⱼ + (n−1)xᵢⱼ ≤ n−2` between non-start cities rule out disconnected cycles by summation. A valid tour supplies compatible order variables and preserves cost.

## Trust boundary

The Rust checker, JSON decoding, variable semantics, model reductions and shared rational and interval arithmetic remain trusted code. A bug in a shared dependency could affect both search and verification. `kernel_formally_verified` remains `false`. Read [what the Lean work establishes](formal-verification.en.md) before attributing a formal guarantee to a run.

The [RSI experiments](rsi.en.md) use a separately frozen checker to compare candidate search implementations. Their timings, independent algebraic audits and CI records have different meanings. The [research plan](plan.md#phase-1--have-rsi-develop-algorithms-and-proofs-together) calls for resuming formal verification. Normal CLI use and routine RSI runs require no Lean installation.
