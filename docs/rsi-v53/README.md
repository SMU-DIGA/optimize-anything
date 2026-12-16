# RSI v44–v53 · Closing integer programming gaps on a fixed search budget

[简体中文](README.zh-CN.md) · [25 new public models](external.md) · [Round comparisons](rounds.csv) · [Packaged CLI](package.csv) · [Exact pricing](pricing.md) · [Lean theorems](../../proofs/OptimizeProofs/Portfolio.lean)

**Keep v43 as the default.** Try `--adaptive` on MPS inputs to run the experimental search. Both versions returned independently verified plans and bounds for all 25 new OR-Library models. v53 raised two knapsack bounds by one unit each. Six knapsacks remained open. Against HiGHS, v53 tied on 21 costs and lost on four, with a worst deficit of 1.12%.

| Both cold starts qualify, 10 s each | v43 default | v53 optional | HiGHS 1.10.0 |
|---|---:|---:|---:|
| Optimal | 19/25 | 19/25 | 22/25 |
| Own gap ≤ 1% | 23/25 | 23/25 | 25/25 |
| Mean gap | 0.175605% | 0.175341% | 0.054312% |
| Median time | 3.02 s | 0.53 s | 0.27 s |

OA replays rational certificates against the original input. HiGHS reports numerical results. All three median gaps were zero. The timing medians depend heavily on the mix of models. Comparing corresponding cases, v53 was faster than v43 on 12 models and the median time ratio was 1.10. It was faster than HiGHS on four. Timings came from separate sessions.

The [preregistered rule](external-protocol.json) required gains in two groups. v43 already proved every optimum in location, assignment and set covering. Only the knapsack group had room for improvement. We kept the rule and the failed verdict. A future test should reserve several groups of unsolved models alongside a regression panel, fixing inputs and scoring before the candidate runs. See the [full report](external.md) for public sources, selection, timing, scores and all trials.

## Try the solver

Set up Python with highspy and NumPy as described in the [guide](../guide.md). Run from the repository root.

```sh
cargo build --release --locked -p optimize-cli --bin optimize-anything
oa=target/release/optimize-anything
"$oa" solve docs/rsi-v43/cycles.mps --adaptive --json --rsi-trace --output proof53.json
"$oa" verify proof53.json --model docs/rsi-v43/cycles.mps --json
```

The example has five disjoint triangles. Adding the three edge-covering constraints of each triangle gives twice the sum of the three variables at least 3. Integrality requires two vertices, and two suffice. v53 added five cuts at the root and proved the optimum of 10 in two continuous relaxations. Inspect `adaptive.attempts`, `lp_calls` and `early_exit` in the JSON. Verification only needs the original file and the Python standard library.

Choose at most one of `--adaptive`, `--tree` and `--no-tree`. The adaptive pass handles models with integer variables, at most 1,024 columns, 2,048 rows and 24,000 nonzeros. The pass has a 255-call LP budget and a time allowance of 1.2 seconds, reduced to 0.6 with `--hybrid`. A checked optimum or contradiction can finish the search early. Otherwise the legacy solver continues and merges checked evidence. The legacy stages can make additional LP calls. HiGHS integer search requires `--hybrid`.

## What each round changed

The [table](rounds.csv) and [witness archive](rounds-trials.jsonl.gz) cover 264 cumulative component trials. Sixteen development cases reuse the published v42 plan, available cuts and lower bound. Eight constructed cases start without a point. Each trial allows 255 LP calls including probes and reoptimization. v43 caps tree nodes at 243 to leave room for cuts.

| Version | Method added | Optimal / 24 | Plans | LP calls |
|---|---|---:|---:|---:|
| v43 | Existing branch-and-cut | 18 | 19 | 1,873 |
| v44 | Adapt separation to gap closed per added term and skip cuts on dense packing rows | 19 | 19 | 1,999 |
| v45 | Probe both children and select by weaker certified bound and observed gains | 19 | 19 | 1,953 |
| v46 | Cache integer row representations and share a denominator across active prices | 19 | 19 | 1,953 |
| v47 | Use sparse elimination to cancel price residuals at missing box endpoints | 19 | 19 | 1,953 |
| v48 | Fix near-integral variables in batches, shrink failed batches and try the opposite direction | 19 | 21 | 1,957 |
| v49 | Detect one-row conflicts and reprice a parent witness under tighter bounds | 19 | 21 | 1,957 |
| v50 | Find short odd cycles in the bipartite double cover and round with divisor two | 20 | 22 | 1,622 |
| v51 | Find row sums with even coefficients and odd right-hand sides by elimination modulo two | 23 | 23 | 863 |
| v52 | Share the LP budget and plans between independent trees and retain each best endpoint | 23 | 23 | 863 |
| v53 | Allocate work by structure, skip redundant restarts and stop on a verified proof | 23 | 23 | 778 |

- **Local gains.** On mknap1-6, v43 left a gap after 254 calls. v44 closed it in 213 and v45 in 81. Total calls rose in v44. On [39 archived trees](pricing.md), the pricing component ran 4.54 times as fast in v46. v47 increased coverage of finite bounds from 163 to 167 of 167 LP boxes.
- **Null results.** Neither v49 shortcut fired on these 24 models. On [two targeted controls](../../tests/rsi/advance_adaptive53.py) they cut total calls from six to four. The single v52 restart added no proofs. v53 saved 85 calls with the same proof count.
- **Constructed cases favor parity cuts.** Vertex covers on odd cycles and edge covers on odd cliques both have optimum half the vertex count rounded up per component. Elimination tracks row IDs by XOR. The checker adds the surviving rows over the rationals and reconstructs the rounding step, using at most eight rows. Five disjoint nine-vertex cliques still had no plan within budget. These structured gains give limited evidence about unrelated models.

## Regressions in the packaged solver

[56 separate launches](package.json) compare the packaged CLI against archived v43 runs, one per model, with a 33-second process limit. The old public sample went from 15 to 16 optimal out of 16. Both versions proved 15 of 20 synthetic cases optimal. Neither proved an optimum among 20 earlier MIPLIB models. Six bounds improved and qiu gained a bound with a remaining gap of 429.51%. On the same 17 models with both endpoints the mean gap fell from 30.23% to 28.86% and the median stayed at 14.29%.

Bounds weakened on aflow30a and r50x360. A higher plan cost on neos-1442119 raised its gap from 0.55% to 1.11%, reducing the number within 1% from two to one. The k16x240b bound gain took 10.523 seconds and cannot count as a ten-second result. The early pass competes with the legacy solver for time. Priorities are stronger dense knapsack bounds and protecting the time needed for the first good plan on larger models.

## Scope and reproduction

[Lean](../../proofs/OptimizeProofs/Portfolio.lean) proves that an arbitrary finite adaptive schedule can combine checked evidence, that extending a prefix cannot enlarge its stored absolute gap, and that accepted optimality and infeasibility claims are sound. Tree compression and appending rows with zero multipliers preserve replay. An explicit counterexample raises the root bound from 26/5 to 38/5 with a valid cut, changes the branch choice and weakens the one-split result from 46/5 to 42/5. Cross-version performance, heuristic proposals and full implementation equivalence remain outside the [proof scope](../formal-verification.en.md).

The [freeze](https://github.com/SMU-DIGA/optimize-anything/commit/b448b8e870379cbb7238b95c9ab19dd88913495e) fixed the candidate. After scoring we corrected the execution label for combined use with `--hybrid`. On one additional solve per model the final macOS arm64 package reproduced all 25 first-run certificates exactly. It also verified all 100 archived CLI certificates from the new panel and 56 from package testing.

These offline checks use committed archives. Replace `--check` with `--replay` to recompute endpoints after preparing the public input caches described in [v43](../rsi-v43/README.md), [pricing](pricing.md) and the [new panel](external.md).

```sh
for study in rounds53 pricing47 external53 package53; do
  python3 -S -m "tools.benchmarks.$study" --check
done
bash scripts/check-proofs.sh
python3 -S tests/proofs/portfolio_smoke.py
"$OA_MPS_PYTHON" -m unittest discover -s tests/rsi -p 'advance_*.py'
"$OA_MPS_PYTHON" -m tools.benchmarks.rounds53 --collect artifacts/rounds53-repeat
```
