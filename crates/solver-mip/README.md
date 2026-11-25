# Exact bounded mixed-integer prototype

This crate implements Rust branch-and-bound on the exact two-phase LP simplex in
`solver-core`. Variables may be continuous, integer, or binary; all require finite
bounds. It shares the 64-variable / 128-explicit-constraint model limit, but these
are input limits, not a promise that every instance finishes within its budget.

`solve(model)` defaults to 512 processed nodes and **20,000 total LP pivots**;
each LP also has a 10,000-pivot limit. `solve_with_options` accepts `node_limit`
(1–4095) and `iteration_limit` (1–100,000 total pivots). Search uses deterministic
depth-first branching on a fractional discrete variable. Rounded candidates are
accepted only after independent exact feasibility and integrality checks.

Every LP optimum or infeasibility certificate is independently checked before
being used for pruning. Full search produces a flat branch-and-bound certificate;
the separate checker reconstructs domains, checks complete coverage, and verifies
all leaf bounds or Farkas contradictions. It does not trust the solver's status.

`optimal_candidate` and `infeasible_candidate` need successful proof verification
before becoming accepted mathematical claims. `node_limit`, `iteration_limit`,
`arithmetic_limit`, or `unsupported` do not imply optimality or infeasibility. A
budget stop may return an integer feasible incumbent, which the API exports only
as a `feasible_solution` bundle and `exact_feasible` claim. Without an incumbent,
there is no feasibility claim. No approximate gap is presented as a proof.

The implementation intentionally has no cuts, presolve transformations, parallel
search, or commercial-scale performance claim. Exact `i128` arithmetic can fail
on large intermediate numerators/denominators. The Rust checker has not been
formally verified; `kernel_formally_verified` remains false.
