# Exact bounded mixed-integer search

**English** · [简体中文](README.zh-CN.md) · [Project overview](../../README.md) · [LP relaxation](../solver-core/README.md) · [Certificate checker](../solver-checker/README.md)

`solver-mip` implements deterministic depth-first branch and bound in Rust. Every variable needs finite bounds, and at least one variable must be integer or binary. A model may also include continuous variables. The input limits are **64 variables and 128 explicit constraints**. Purely continuous linear programs use `solver-core` and have higher limits.

## Budgets

`solve(model)` defaults to 512 processed nodes and 20,000 LP pivots across the entire search. Each LP relaxation can use at most 10,000 pivots or the remaining total, whichever is smaller. `solve_with_options` accepts `node_limit` from 1 to 4,095 and `iteration_limit` from 1 to 100,000. An input within the size limits can still exhaust either budget.

## Search and verification

The solver relaxes integrality at each node using the exact two-phase simplex method. It checks each LP optimality or infeasibility certificate before pruning. Rounding can propose an incumbent, the best feasible point found so far. The checker must verify its feasibility and integrality exactly. For a fractional discrete variable with value `t`, the two children enforce `x ≤ floor(t)` and `x ≥ floor(t) + 1`. This covers every possible integer assignment to that variable.

A completed search returns a flat array representing the proof tree. The separate checker reconstructs each node's domain, checks full coverage and verifies every leaf bound or Farkas contradiction.

- `optimal_candidate` and `infeasible_candidate` require successful certificate verification before the claim can be accepted.
- `node_limit`, `iteration_limit`, `arithmetic_limit`, `cancelled` and `unsupported` leave optimality and infeasibility unresolved. After a budget stop, an incumbent can still support a `feasible_solution` bundle with the claim `exact_feasible`. Without an incumbent there is no feasibility claim. An estimated gap supplies no proof.

The product implementation uses neither cuts nor parallel search and performs no presolve transformations. Large intermediate numerators or denominators can exceed the checked `i128` arithmetic range. The Rust checker has no formal proof of its implementation. `kernel_formally_verified` remains `false`.

## Try it

From the repository root, solve the project selection example, then replay its certificate in a separate process.

```sh
work=$(mktemp -d)
cargo run --locked -p optimize-cli --bin oa -- solve examples/projects.json --json --output "$work/projects.json"
cargo run --locked -p solver-checker --bin oa-check -- "$work/projects.json"
cargo test --locked -p solver-mip
```
