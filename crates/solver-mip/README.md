# Exact bounded mixed-integer search

**English** · [简体中文](README.zh-CN.md) · [Project overview](../../README.md) · [LP relaxation](../solver-core/README.md) · [Certificate checker](../solver-checker/README.md)

`solver-mip` implements deterministic depth-first branch and bound in Rust. Every variable needs finite bounds, and at least one variable must be integer or binary. A model may also include continuous variables. The input limits are **64 variables and 128 explicit constraints**. Purely continuous linear programs use `solver-core` and have higher limits.

## Budgets

`solve(model)` defaults to 512 processed nodes and 20,000 LP pivots across the entire search. Each LP relaxation can use at most 10,000 pivots or the remaining total, whichever is smaller. `solve_with_options` accepts `node_limit` from 1 to 4,095 and `iteration_limit` from 1 to 100,000. An input within the size limits can still exhaust either budget.

## Search and verification

The general search reuses one canonical LP across nodes and updates the bounds before each solve. Bounds can prove a row redundant or yield a Farkas contradiction. Remaining rows go to exact two-phase simplex. The solver checks every certificate used to prune a node. A fractional value `t` can propose a split without certifying a bound. The two children enforce `x ≤ floor(t)` and `x ≥ floor(t) + 1`, covering all integer values.

The search tries initial solutions for unit-cost packing, covering and certain binary equalities with continuous slacks. It also tries rounding and, after an arithmetic limit without an incumbent, bounded integer repair. Every incumbent must pass exact feasibility and integrality checks.

For one capacity constraint with positive integer weights and profits fitting in `u32`, binary variables with full bounds, maximization, capacity in 0–65,535 and an LP pivot budget of at least 20,000, the solver selects `exact_knapsack_branch_and_bound`. Dynamic programming proposes an incumbent. A fractional knapsack relaxation supplies exact certificates without simplex pivots. The node budget still applies. Other models use the general search.

A completed search returns a flat array representing the proof tree. The separate checker reconstructs each node's domain, checks full coverage and verifies every leaf bound or Farkas contradiction.

- `optimal_candidate` and `infeasible_candidate` require successful certificate verification before the claim can be accepted.
- `node_limit`, `iteration_limit`, `arithmetic_limit`, `cancelled` and `unsupported` leave optimality and infeasibility unresolved. After a budget stop, an incumbent can still support a `feasible_solution` bundle with the claim `exact_feasible`. Without an incumbent there is no feasibility claim. An estimated gap supplies no proof.

When exact arithmetic fails at the root, the continuous solver can recover the LP within the remaining pivot budget. The search checks its certificate before using it. For eligible models, parity constraints, exchanges, suffix tables, LP projection and neighborhood search help find feasible points.

After a node, pivot or arithmetic limit, the [CLI verifier](../prototype-api/src/optimization/integer.rs) can replay a feasible point and root prices against the original model. It can prove a global gap or certify optimality by closing the gap or excluding all strict improvements. The tree's stop reason remains available separately.

The search is single-threaded and uses no cutting planes. Large intermediate numerators or denominators can exceed the checked `i128` arithmetic range. The Rust checker has no formal proof of its implementation. `kernel_formally_verified` remains `false`.

## Try it

From the repository root, solve the project selection example, then replay its certificate in a separate process.

```sh
work=$(mktemp -d)
cargo run --locked -p optimize-cli --bin oa -- solve examples/projects.json --json --output "$work/projects.json"
cargo run --locked -p solver-checker --bin oa-check -- "$work/projects.json"
cargo test --locked -p solver-mip
```
