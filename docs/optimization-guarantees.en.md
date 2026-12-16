# What the solver can certify

**English** · [简体中文](optimization-guarantees.md) · [Overview](../README.md) · [CLI guide](guide.md) · [Formal verification](formal-verification.en.md)

Optimize Anything checks mathematical evidence against the model you reviewed. The search procedure may stop early. A separate checker decides which conclusion the evidence supports. A valid certificate cannot tell you whether the model captures the business decision you intended.

**[RSI v24–v38 · Sparse MPS](rsi-v38/README.md)** · The SHA-256 digest binds each proof to the input bytes. The checker recomputes points, prices, splits and discrete bounds against the original constraints. A `certified_lower_bound` alone says nothing about feasibility. An `exact_integer_optimal` result requires a feasible integer solution with cost equal to the verified lower bound. The checker accepts `exact_infeasible` only when the original constraints imply a contradiction. The solution, objective, bound and gap are then null. The rules are incomplete. Failure to find a solution can leave a lower bound or `no_claim`.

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
| Mixed-integer linear programs (MILP) | 64 variables, 128 explicit rows. Continuous, integer and binary variables. Default 512 nodes and 20,000 total LP pivots. | Complete branch-and-bound proof, feasible point alone, or a feasible point with an independently checked bound or optimality proof. |
| Convex quadratic programs | Continuous, symmetric objective matrix, linear constraints. Up to 8 variables, 64 normalized rows including bounds. Default 10,000 active sets. | Exact positive semidefinite factorization and optimality conditions. |
| Bounded polynomials, including nonconvex quadratics and mixed-integer models | Up to 8 variables, 64 constraints, total degree 8. Up to 128 terms per expression and 1,024 overall. | A complete interval tree can prove infeasibility, optimality or a global gap. The checker can also accept a feasible point alone. |
| Problems reduced to MILP | 0/1 knapsack with up to 64 items, rectangular assignment up to 8 × 8, complete directed traveling salesperson with 2–7 cities. | The checker rebuilds the fixed MILP reduction and checks its evidence. |
| [Symmetric traveling salesperson (TSP)](../examples/tour.json) | 8–150 cities. Complete symmetric matrix, zero diagonal, integer distances from 0 to 1,000,000,000 encoded as strings. | A closed tour and a lower bound from minimum 1-trees and optional edge splits. |
| [Capacitated vehicle routing (CVRP)](../examples/cvrp.json) | 1–256 customers plus depot 0. Capacity 1–1,000,000. Complete symmetric matrix with zero diagonal. Distances are JSON integers from 0 to 1,000,000. | Routes and a lower bound using customer degrees, load balance and capacity cuts. |

**Linear search.** At most 64 variables and 128 explicit rows use dense simplex with Bland's rule. Larger continuous LPs use [sparse revised simplex](../crates/solver-core/README.md) with Dantzig pricing and a fallback to Bland when a basis repeats or the history budget runs out. Accumulated basis updates have a limit of 1,000,000 nonzero entries.

For linear certificate replay, the [checker](../crates/solver-checker/src/exact.rs) promotes overflowing products, sums and comparisons to arbitrary-precision rationals. Objectives and dual bounds may exceed `i128`. Larger values require extra time and memory. Input numbers, stored split successors and search keep their original width limits.

If exact arithmetic reaches a limit with pivots left, a continuous LP can try [basis recovery](../crates/solver-core/src/simplex/recovery.rs). A floating-point tableau proposes a basis after shifting lower bounds and removing fixed variables. The solver tries small-denominator fractions, then sparse rational elimination. Both attempts must recover a feasible point and matching dual bound on the original rows. No floating tolerance can establish a claim. Recovery shares the original pivot budget and has separate limits of 1,500,000 tableau cells, 200,000,000 numerical work units and 850,000 exact elimination work units. Failed recovery leaves the arithmetic limit in effect. See the [earlier LP evaluation](scaling/expanded/README.en.md) for historical results.

**Integer search.** The [general search](../crates/solver-mip/README.md) can use variable bounds to drop redundant rows or establish a contradiction. Certificates still refer to the original constraints. The specialized 0–1 knapsack search uses dynamic programming for a candidate and exact fractional bounds for pruning. A candidate alone establishes feasibility only after verification. The 512-node default also applies to knapsack proofs.

**Quadratic objectives.** The convention is `½ xᵀQx + cᵀx`, with `c = linear.objective`. Convexity requires a positive semidefinite `Q` for minimization or `−Q` for maximization. Discrete or nonconvex inputs and searches that find no suitable Karush–Kuhn–Tucker (KKT) certificate can use the bounded polynomial path. The quadratic input must also fit that path's 64 original constraints. The evidence keeps the original matrix and linear conditions.

**Polynomial search.** The default is 2,047 nodes, depth 48 and absolute tolerance `1/1000`. Search and verification each have a budget of 2,000,000 counted arithmetic steps. After a node, depth or numerical limit, the solver can use its remaining arithmetic budget to try up to 512 grid points for a feasible witness. These samples cannot prove a bound. Very narrow feasible regions and equalities admitting only irrational solutions can defeat a rational witness search. Checked `i128` rational arithmetic can overflow. The solver stops the affected exact computation instead of silently substituting floating-point results.

The interface has no general representation for conic or semidefinite programs, transcendental or black-box functions, unbounded variables, or specialized stochastic and robust models. Avoid inserting arbitrary finite bounds to fit the format. They can change the optimum or feasibility.

## How to inspect the mathematics

### Linear and integer proofs

For a normalized maximization problem `Ax ≤ b`, nonnegative multipliers `y` with `Aᵀy = c` give the bound `cᵀx ≤ bᵀy`. If a feasible point attains it, the point is optimal. If `Aᵀy = 0` and `bᵀy < 0`, summing the rows gives a contradiction. The checker includes variable bounds in the normalized rows.

An integer split at `k` covers `x ≤ k` and `x ≥ k+1`. A complete tree covers the entire integer domain. To prove optimality, each leaf must be infeasible or have a bound no better than the verified incumbent. To prove infeasibility, every leaf must be infeasible.

A search stopped by a node, pivot or arithmetic limit can also supply `integer_bound` evidence. The checker independently verifies the incumbent and recomputes the objective. For nonnegative prices `p` on all canonical rows, including variable bounds, set `r = c − Aᵀp`. Every feasible point satisfies

```text
cᵀx ≤ pᵀb + Σⱼ max(rⱼ lⱼ, rⱼ uⱼ).
```

The [bound checker](../crates/prototype-api/src/optimization/integer_bound.rs) compares this with the box bound at zero prices. It rounds discrete endpoints inward and can isolate a variable's parity by eliminating integral equalities modulo two. When attainable costs lie on a rational lattice, it rounds the upper bound down to that lattice before restoring the original objective direction. A positive gap certifies a limit on further improvement.

For two special classes the checker can [exclude every strictly better solution](../crates/prototype-api/src/optimization/exclusion.rs) by bounded enumeration. The residual rule minimizes the sum of nonnegative unit slacks in up to eight equalities with nonnegative integer data and up to 36 binary choices. Each continuous slack appears in exactly one row and must take an integer value. For a total of at most four, two tables of subset sums can exclude smaller totals within 2²² lookups.

The packing rule checks up to 40 integer variables with domains from zero to at most eight and up to 24 capacity constraints. It requires nonnegative integer profits up to 1,000, integer weights from 0 to 10,000 and integer capacities from 0 to 2³¹ − 1. It visits at most 200,000 prefixes and tests up to 4,096 suffix assignments with bit masks. An incomplete check cannot improve the claim.

### Convex quadratic proofs

Convert the objective to minimization. The checker verifies `H = LDLᵀ` with nonnegative diagonal `D`, then checks `Ax ≤ b`, `λ ≥ 0`, `Hx + c + Aᵀλ = 0` and `λᵢ(Aᵢx − bᵢ) = 0`. For any feasible point `z`,

```text
f(z) − f(x) = (Hx + c)ᵀ(z − x) + ½ (z − x)ᵀH(z − x) ≥ 0.
```

These conditions suffice for global optimality. Failure to find such a certificate leaves feasibility open. See [Boyd and Vandenberghe, Convex Optimization](https://stanford.edu/~boyd/cvxbook/) for background.

### Polynomial bounds and reductions

Exact interval addition, multiplication and integer powers enclose all values in each box. Continuous splits use closed intervals `[l,a]` and `[a,u]`. Integer splits use `[l,k]` and `[k+1,u]`. The checker reconstructs boxes from the root, rejects cycles, shared or orphaned nodes and invalid splits, and checks each leaf for an empty domain, a violated constraint or a sufficiently strong objective bound. An incomplete tree cannot certify a global gap.

For knapsack, each bit selects one item with its original weight and value. Assignment requires exactly one task per person and at most one person per task. For a 2–7 city TSP, degree constraints give a cycle cover. The ordering rows `uᵢ − uⱼ + (n−1)xᵢⱼ ≤ n−2` between non-start cities rule out disconnected cycles by summation. A valid tour supplies compatible order variables and preserves cost.

### Route proofs

For an 8–150 city TSP, the [tour checker](../crates/prototype-api/src/optimization/tour.rs) checks the permutation and return edge. Every tour is a 1-tree, consisting of a spanning tree on all cities except city 0 and two edges incident to 0. Recomputing the minimum such cost gives a lower bound. Adding vertex prices changes every tour by twice their sum, which the checker subtracts. If the proof branches on an edge, it must cover both inclusion and exclusion. The weaker child bound applies to their union. A proof permits at most 63 nodes and depth 14.

For CVRP, every route starts and ends at depot 0. The depot has zero demand. Each customer has integer demand from zero through capacity and must appear exactly once. Vehicles have identical capacity with no fleet limit. The [vehicle checker](../crates/prototype-api/src/optimization/vehicle.rs) recomputes the loads and total distance. For customer set `S`, at least `ceil(demand(S) / capacity)` routes enter it. This limits the internal edges to `|S| − ceil(demand(S) / capacity)`. The checker combines these cuts with degree and load prices using integer arithmetic. For n customers it accepts at most 5n cuts, covering up to 2,000,000 customer pairs across all cuts.

For both route certificates, `routes` includes the return to 0. Equality of route cost and integer lower bound establishes `exact_integer_optimal`. Otherwise `certified_global_gap` bounds possible savings in distance units.

## Trust boundary

The Rust checker, JSON decoding, variable semantics, model reductions and shared rational and interval arithmetic remain trusted code. This includes the new integer bound and enumeration rules and the integer calculations for route certificates. A bug in a shared dependency could affect both search and verification. `kernel_formally_verified` remains `false`. Read [what the Lean work establishes](formal-verification.en.md) before attributing a formal guarantee to a run.

The [RSI experiments](rsi.en.md) use a separately frozen checker to compare candidate search implementations. Their timings, independent algebraic audits and CI records have different meanings. The [algorithm proofs](formal-verification.en.md) cover the Lean implementations of selected methods. Normal CLI use and routine RSI runs require no Lean installation.
