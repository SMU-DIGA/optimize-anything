# RSI v43 · Independently checkable branch-and-cut trees

[简体中文](README.zh-CN.md) · [Public data and reproduction](external.md) · [Per-model results](external.csv) · [Component comparison](depth.csv) · [Packaged CLI](package.csv) · [Lean proof](../../proofs/OptimizeProofs/TreeBound.lean)

**Eligible MPS models now use multi-level branch-and-cut by default.** On 16 OR-Library models new to the project, v42 already reached every reference objective but independently proved only one optimum. v43 proved 15. In a separate check on 20 earlier MIPLIB models, five bounds improved and no optimum was proved.

## Work through an example

[Five disjoint triangles](cycles.mps) each need a vertex cover. Selecting two vertices per triangle covers all edges and fewer cannot suffice. The optimum is 10. The continuous relaxation assigns half to each vertex for a total of 7.5. Rounding up the total gives a lower bound of 8.

Run from the repository root with recent stable Rust and Python 3.10 or later. If the numerical packages are already installed, point `OA_MPS_PYTHON` at that interpreter.

```sh
cargo build --locked --release -p optimize-cli --bin oa
python3 -m venv .venv
.venv/bin/python -m pip install highspy==1.10.0 numpy==2.2.6
export OA_MPS_PYTHON="$PWD/.venv/bin/python"
./target/release/oa solve docs/rsi-v43/cycles.mps --no-tree
./target/release/oa solve docs/rsi-v43/cycles.mps --output cycles.cert.json
./target/release/oa verify cycles.cert.json --model docs/rsi-v43/cycles.mps --json
```

Skipping the tree yielded cost 10 and bound 8. The default run visited 31 nodes to depth 4, added no cuts and proved a bound of 10. Replay returned `exact_integer_optimal`. It requires only the original model and the Python standard library. Use `--rsi-trace --json` to compare stage 43 with earlier stages. Check `tree.ran` for a skipped search. Explicit `--tree` requests the default behavior.

## Public test

[Commit f908aa1](https://github.com/SMU-DIGA/optimize-anything/commit/f908aa1235f1c88b36f3d9d448e61352f192d485) froze the candidate, selection, [protocol](external-protocol.json) and scoring before the candidate ran with `--tree`. Each engine ran two cold starts per model, one solver thread, two parallel queues and a 10-second process limit including startup, reading, search, export and exit. The [96 trials](external-trials.jsonl.gz) include 64 CLI certificates replayed separately. Both runs must qualify for each success.

| 16 public models | v42 | v43 | HiGHS 1.10.0 |
|---|---:|---:|---:|
| Reached published optimum | 16 | 16 | 16 |
| Own gap at most 1% | 8 | 16 | 16 |
| Optimal | 1 | 15 | 16 |
| Median gap | 1.13% | 0% | 0% |
| Median of per-model median times | 2.12 s | 2.47 s | 0.22 s |

Both CLI versions used HiGHS only for continuous relaxations. OA replayed rational certificates. Standalone HiGHS reported numerical outcomes. Times from separate sessions are descriptive. For minimization we use the worse cost U and weaker bound L across the two runs, with gap `abs(U-L)/max(1,abs(U))`. All three groups improved. Fifteen bounds rose and one held, with identical costs, all prior successes retained and no reference conflicts. The [test passed](external.json). These small groups include closely related models.

Exact optimality proofs rose from 1 to 4/4 for capacitated warehouses, from 0 to 5/5 for generalized assignment and from 0 to 6/7 for multidimensional knapsack. The single open case was `mknap1-6`. In the original maximization convention the plan earned 10,618 and the certified ceiling was 10,629. The exported proof used 247 nodes, depth 16 and 33 cuts.

## Search and proof scope

1. The [search](../../tools/rsi/advance/search43.py) expands the weakest certified open bound first. Fractionality and the observed bound gains of previous splits help pick the next integer variable. Children reoptimize a warm LP. Early child relaxations can reveal additional cuts derived solely from the [original global constraints](../../tools/rsi/advance/cover42.py). Appending rows lets earlier prices extend by zeros. At nearly integral solutions the solver attempts to recover continuous coordinates exactly and checks cost and feasibility against the original model.
2. For integral x, the cases `x ≤ k` and `x ≥ k+1` cover every feasible solution. A child inherits its parent's bound and can improve it with local box constraints and rational dual prices. A refutation sets all costs and the offset to zero and requires a strictly positive certified lower bound on this zero objective. A numerical infeasibility report alone cannot eliminate a branch.
3. The [checker](../../tools/rsi/advance/tree43.py) reconstructs global cuts and tightens variable bounds along each path. Each surviving path must carry a price witness. With both children surviving, the weaker bound applies. With one surviving, its bound applies. Both must be refuted to prove the parent empty. If interrupted before evaluating the second child, the solver keeps the unsplit parent. Export stops each path as soon as its witness certifies the final global bound. It retains only cuts with nonzero prices, renumbers them and rechecks the result.
4. [Lean](../../proofs/OptimizeProofs/TreeBound.lean) proves bound validity, infeasibility, optimality and zero-price compression for arbitrary decoded problems, valid global cuts and finite trees under the stated hypotheses. Successful extensions retaining existing prices and global rows cannot weaken a bound. Independent timed reruns can differ. The theorem `separation_family` gives a family where two levels of variable splits strictly improve on one. [Differential tests](../../tests/proofs/tree_bound_smoke.py) compare 368 trees and 720 assignments. [Whole-program equivalence](../formal-verification.en.md) remains open, including byte parsing, certificate decoding, index mapping, numerical search and scheduling.

The [CLI](../../tools/rsi/advance/worker.py) spends up to two seconds of remaining search time on integer or mixed models with at most 1,024 columns, 2,048 rows and 24,000 nonzeros. It may skip solved models or those without enough time. Limits are 255 nodes, depth 24 and 256 global cuts. Variables with negative lower bounds can still branch. Residual rounding has additional nonnegativity requirements. Proof work is also bounded. If the new evidence fails, previously checked guarantees survive.

## What still fails

The [packaged CLI check](package.json) used one traced cold launch per model on Apple Silicon. It compares endpoints immediately before and after stage 43 in the same process. Skipped stages keep both endpoints. The longest run took 9.13 seconds under a 33-second process guard. This diagnostic is separate from the two-run public comparison.

| Panel | Entered | Cheaper | Stronger bounds | Proved optimal |
|---|---:|---:|---:|---:|
| 16 OR-Library | 15 | 0 | 15 | 1 → 15 |
| 20 v42 synthetic | 19 | 4 | 19 | 1 → 15 |
| 20 MIPLIB selected in v42 | 15 | 0 | 5 | 0 → 0 |

All 16 public claims and endpoints matched both frozen runs. Fifteen canonical bundles were identical. For `cap43`, three dual prices differed at a single leaf. All four synthetic cost improvements involved charging schedules. The 17 MIPLIB models with both endpoints saw median gap move from 16.66% to 14.29%. Two remained within 1%. The other three cases delivered only a bound, only a feasible plan and a proof of infeasibility respectively. The [package archive](package-trials.jsonl.gz) contains all 56 comparisons.

**Cuts can slow proof search.** A [post-hoc experiment](external.md) held plans fixed. A single split with root cuts, a bare multi-level tree, a tree with root cuts and a tree with additional separation in early children proved 4, 12, 14 and 15 optima respectively. Multi-level configurations each had a ceiling of 255 LP calls, with different actual work. On `mknap1-6`, bare branching proved optimality in 213 calls. Both multi-level cut configurations exhausted their node budgets. A next experiment should use verified bound gains and computational cost to choose between separation and further branching.

## Recheck

Prepare public inputs as described in [the data guide](external.md). Full package replay also needs the v42 MIPLIB input caches. Use `--check` for offline archive and scoring checks.

```sh
python3 -S -m tools.benchmarks.external43 --replay
python3 -S -m tools.benchmarks.depth43 --replay
python3 -S -m tools.benchmarks.package43 --replay
python3 -S -m unittest discover -s tests/benchmarks -p 'test_*43.py'
"$OA_MPS_PYTHON" -m unittest discover -s tests/rsi -p 'advance_*43.py'
python3 -S scripts/check-equivalence.py
python3 -S tests/proofs/tree_bound_smoke.py
```
