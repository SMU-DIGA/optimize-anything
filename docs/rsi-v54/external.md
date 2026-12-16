# v54 on 12 new multidimensional knapsacks

[中文](external.zh-CN.md) · [Protocol](external-protocol.json) · [Summary](external.json) · [Per-model results](external.csv) · [72 runs and certificates](external-trials.jsonl.gz)

**v54 passed the [frozen target](https://github.com/SMU-DIGA/optimize-anything/commit/9cf274abe815cb2438a6099d4c5ccc684ab44364) for this family.** Every model gained a tighter bound. The six five-resource models now have proofs of optimality. All six ten-resource cases still have a gap. Across 12 shared models, mean certified gap fell from 0.750511% to 0.184209%. Median gap fell from 0.644246% to 0.063480%. The CLI default stays unchanged.

| Solver | Plans | Bounds | Optimal | Gap ≤ 1% | Reference or better | Mean gap | Worst gap | Median time |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| v53 `--adaptive` | 12 | 12 | 0 | 10 | 3 | 0.7505% | 1.8427% | 5581 ms |
| v54 `--adaptive` | 12 | 12 | 6 | 12 | 12 | 0.1842% | 0.7421% | 4157 ms |
| HiGHS 1.10.0 | 12 | 12 | 4 | 11 | 9 | 0.3635% | 1.0408% | 8728 ms |

OA counts exact optimality proofs and HiGHS reports numerical optima. All 48 CLI runs finished on time and their certificates replayed exactly. HiGHS hit its internal limit on 16 of 24 runs. The [journal](external-trials.jsonl.gz) contains 24 distinct CLI certificates. All 24 v54 runs used the binary core certificate.

**Against v53**, v54 earned more profit on nine models and tied on three. **Against HiGHS**, it earned more on three and tied on nine. Its profit ceiling was tighter on eight cases and equal on four. All comparisons use the worse of the two runs for each endpoint.

## Where the gap remains

The largest v54 gap was on mknapcb4-4. The plan earned 22,772, the published feasible profit. The proof still permits up to 22,941, leaving 169 profit units unresolved. On the ten-resource group, v54 reduced mean gap from 0.961% to 0.368%. HiGHS reported 0.611%.

Each solver cell shows **profit / profit ceiling**. Higher profit and lower ceiling are better. HiGHS numbers are rounded for display. The [CSV](external.csv) keeps the original signed minimization endpoints.

| Case | Resources | Capacity ratio | Published profit | v53 | v54 | HiGHS |
|---|---:|---:|---:|---:|---:|---:|
| mknapcb1-2 | 5 | 0.25 | 24274 | 24274 / 24459 | 24274 / 24274 | 24274 / 24274 |
| mknapcb1-7 | 5 | 0.25 | 25591 | 25521 / 25726 | 25591 / 25591 | 25591 / 25591 |
| mknapcb1-13 | 5 | 0.50 | 41968 | 41880 / 42121 | 41968 / 41968 | 41959 / 42093 |
| mknapcb1-12 | 5 | 0.50 | 42545 | 42457 / 42656 | 42545 / 42545 | 42466 / 42626 |
| mknapcb1-25 | 5 | 0.75 | 61091 | 61005 / 61244 | 61091 / 61091 | 61091 / 61091 |
| mknapcb1-21 | 5 | 0.75 | 59822 | 59799 / 59942 | 59822 / 59822 | 59822 / 59822 |
| mknapcb4-4 | 10 | 0.25 | 22772 | 22694 / 23019 | 22772 / 22941 | 22772 / 23009 |
| mknapcb4-9 | 10 | 0.25 | 22511 | 22359 / 22771 | 22511 / 22629 | 22511 / 22736 |
| mknapcb4-16 | 10 | 0.50 | 42995 | 42995 / 43273 | 42995 / 43165 | 42995 / 43244 |
| mknapcb4-12 | 10 | 0.50 | 42344 | 42164 / 42518 | 42344 / 42430 | 42344 / 42481 |
| mknapcb4-22 | 10 | 0.75 | 58978 | 58978 / 59192 | 58978 / 59107 | 58978 / 59159 |
| mknapcb4-26 | 10 | 0.75 | 61437 | 61224 / 61617 | 61437 / 61515 | 61336 / 61591 |

**The runtime trade-off depends on the resource count.** On five-resource models v54 was faster than v53 on all six, with the group median falling from 4.80 to 0.25 seconds. On ten-resource models it ran slower on all six, with the median rising from 6.68 to 7.70 seconds. Across the full panel the median v54/v53 time ratio was 0.668. v54 was faster than HiGHS on all twelve, with median time ratio 0.510. Each model time is the median of two starts. The solvers ran in separate sessions, so load and concurrency limit timing comparisons.

## Independent inputs

J. E. Beasley's [OR-Library format and group definitions](https://people.brunel.ac.uk/~mastjjb/jeb/orlib/mknapinfo.html) give the binary profit-maximization model and three capacity ratios. We use [mknapcb1](https://people.brunel.ac.uk/~mastjjb/jeb/orlib/files/mknapcb1.txt) with five resource limits and [mknapcb4](https://people.brunel.ac.uk/~mastjjb/jeb/orlib/files/mknapcb4.txt) with ten. Both files contain 100-item problems. Each file has three blocks of ten cases, with capacity ratios 0.25, 0.50 and 0.75 in order.

The [protocol](external-protocol.json) fixed input hashes, order, run settings and scoring before timing. The candidate was frozen before its first evaluation on this panel. The [collector](../../tools/benchmarks/external54.py) first removes the [v53 panel](../rsi-v53/external.md). Within each remaining block, sort one-based names by ascending SHA-256 of the ASCII prefix `oa-v54-knapsack/` followed by the name. Take the first two cases. Every MPS digest differs from the v43 and v53 public panels. Both groups come from one family. The result says little about arbitrary mixed-integer models or larger item counts.

We negate profits to minimize cost. Solvers receive anonymous MPS bytes with no references or warm starts. The first table in [Chu and Beasley's results](https://people.brunel.ac.uk/~mastjjb/jeb/orlib/files/mkcbres.txt) uses zero-based indices. Its entries are feasible profits from that study. A new plan may beat a published value. A certified cost lower bound above the negated published profit would be a contradiction.

## Scoring fixed before timing

- Two cold starts per solver and model, two queues per solver and one solver thread per process. The ten-second budget includes startup, reading the model, solving, exporting and exiting. Standalone HiGHS 1.10.0 has a 1.3-second shutdown reserve, zero requested relative and absolute MIP gap, and feasibility tolerances of 1e-6.
- A separate CLI process verifies each certificate outside the clock. Publication replays the evidence in exact arithmetic against the original bytes. Comparisons with numerical HiGHS use tolerance `1e-6 × max(1, |peer value|)`.
- Both runs must finish within budget for an endpoint to count. Keep the larger cost U and smaller lower bound L. The relative gap in percent is `100 × |U − L| / max(1, |U|)`. Compare mean and median over the same models with stable U and L in both CLI versions. Keep all failures.
- Retain each success from v53 on the same model for plan, bound, gap within 1% and optimality. No shared worst cost can rise by more than 1%. Require strictly lower mean gap on a nonempty shared set and no endpoint conflicts. Each group needs at least two improved models. A lower cost or higher certified bound counts once as a gain. A reverse change counts once as a loss. Both can occur on one model. More models must improve than regress overall.

## Reproduction

The first two commands work offline. Download the three files to the private cache under [OR-Library's terms](https://people.brunel.ac.uk/~mastjjb/jeb/orlib/legal.html) for full replay. The final command optionally exports the anonymous MPS inputs to a new directory.

```sh
python3 -S -m tools.benchmarks.external54 --check
python3 -S tests/benchmarks/test_external54.py
python3 -S -m tools.benchmarks.external54 --download
python3 -S -m tools.benchmarks.external54 --replay
python3 -S -m tools.benchmarks.external54 --export /tmp/oa54-models
```

New timings require a fresh cache and the [CLI](../rsi-v42/README.md) and [peer](../comparison/README.md) Python environments. Set `$V53` and `$V54` to the frozen executables. Their SHA-256 digests are recorded in the [summary](external.json). A different binary needs a separate experiment. The optional cross-check compares two MPS readers before timing.

```sh
cache=artifacts/v54/external-repeat
python3 -S -m tools.benchmarks.external54 --cache "$cache" --download
"$OA_MPS_PYTHON" -m tools.benchmarks.external54 --cache "$cache" --crosscheck
python3 -m tools.benchmarks.external54 --cache "$cache" --collect v53 --binary "$V53"
python3 -m tools.benchmarks.external54 --cache "$cache" --collect highs
python3 -m tools.benchmarks.external54 --cache "$cache" --collect v54 --binary "$V54"
```
