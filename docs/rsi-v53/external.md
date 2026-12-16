# v53 on 25 additional public MILPs

[中文](external.zh-CN.md) · [Protocol](external-protocol.json) · [Summary](external.json) · [Per-model results](external.csv) · [150 trials and certificates](external-trials.jsonl.gz)

## What changed

**The candidate fell short of the [frozen acceptance rule](https://github.com/SMU-DIGA/optimize-anything/commit/b448b8e870379cbb7238b95c9ab19dd88913495e).** It returned the same costs on all 25 models, strengthened two lower bounds by one unit each and preserved every earlier bound and exact optimum. The mean certified gap fell by 0.000264 percentage points. The median was zero in both versions.

| Engine | Plans | Bounds | Optima | Gap ≤ 1% | Mean gap | Worst gap | Median time |
|---|---:|---:|---:|---:|---:|---:|---:|
| v43 | 25 | 25 | 19 | 23 | 0.175605% | 1.7747% | 3021 ms |
| v53 `--adaptive` | 25 | 25 | 19 | 23 | 0.175341% | 1.7704% | 526 ms |
| HiGHS 1.10.0 | 25 | 25 | 22 | 25 | 0.054312% | 0.6408% | 272 ms |

For both CLI versions the optima count requires exact proofs. HiGHS reports numerical optima. All 100 CLI claims replayed successfully, with 43 distinct proof bundles. Against HiGHS, v53 tied 21 costs and lost four, with a worst excess of 1.117532%. Its lower bounds tied 19 times and lost six. HiGHS reached its internal time budget on six launches, retaining a solution and a bound each time.

**Why the two-group criterion was unreachable.** The v43 package already proved every warehouse, assignment and covering instance optimal. All six unresolved models belonged to one knapsack group. The original requirement of strict gains in two groups stays in force. A future test should include independent, difficult instances from several groups where the baseline has room to improve.

| Knapsack | Published feasible cost | v43 cost | v53 cost | v43 bound | v53 bound | HiGHS gap |
|---|---:|---:|---:|---:|---:|---:|
| mknapcb1-1 | -24381 | -24281 | -24281 | -24541 | -24541 | 0.640841% |
| mknapcb1-4 | -23534 | -23271 | -23271 | -23684 | -23683 | 0.450412% |
| mknapcb1-18 | -45020 | -45020 | -45020 | -45195 | -45195 | 0.266548% |
| mknapcb1-19 | -43441 | -43235 | -43235 | -43532 | -43531 | 0.0% |
| mknapcb1-23 | -59802 | -59802 | -59802 | -59919 | -59919 | 0.0% |
| mknapcb1-28 | -61520 | -61475 | -61475 | -61643 | -61643 | 0.0% |

**Timing depends on the comparison.** The last column of the first table takes the median across 25 model times. A model time is the median of its two launches. Comparing each model with itself, v53 took less time on 12 of 25 against v43 and four against HiGHS. The median of the 25 v53-to-peer ratios was 1.100 against v43 and 1.872 against HiGHS. All knapsack and covering models took longer in v53 than in v43. These descriptive comparisons were added after scoring and do not affect acceptance.

## What was held out

We fixed the selection, file and MPS hashes, order, options and acceptance rule before collecting any times. The candidate was frozen before its evaluation. There are no repeated MPS files from the [v43 public panel](../rsi-v43/external.md). Related inputs can still share structure. In particular, these five warehouse cases reuse the customer demands and shipping costs of the earlier set IV. Only capacity or opening costs vary. The 25 models give a small transfer test with one new family, set covering.

The [downloader](../../tools/benchmarks/external53.py) fetches 14 files directly from J. E. Beasley's [OR-Library](https://people.brunel.ac.uk/~mastjjb/jeb/info.html) under the [library's terms](https://people.brunel.ac.uk/~mastjjb/jeb/orlib/legal.html). It checks each SHA-256 digest before caching. For the two sampled groups, sort names within each selection pool by ascending SHA-256 of the ASCII string `oa-v53-public/` followed by the name. Take the specified number from the front. The script preserves decimal coefficients and converts maximization to minimization by negation.

| Group | Selected cases and conversion | Variables |
|---|---|---:|
| [Warehouse location](https://people.brunel.ac.uk/~mastjjb/jeb/orlib/capinfo.html) | All of sets V and VI. Each customer splits its demand between open sites. Shipping amounts respect site capacities. Opening costs are fixed, and shipping prices apply to the whole order. | 16 binary + 800 continuous |
| [Generalised assignment](https://people.brunel.ac.uk/~mastjjb/jeb/orlib/gapinfo.html) | Both complete files `gap3` and `gap6`. Maximize profit by assigning each job to one agent while respecting budgets. | 125 or 256 binary |
| [Multidimensional knapsack](https://people.brunel.ac.uk/~mastjjb/jeb/orlib/mknapinfo.html) | Two names per consecutive block of ten from `mknapcb1-1` through `mknapcb1-30`. Maximize profit under five resource constraints. | 100 binary |
| [Set covering](https://people.brunel.ac.uk/~mastjjb/jeb/orlib/scpinfo.html) | Four names from `scp41` through `scp410`. Minimize column cost while covering each of 200 rows at least once. | 1,000 binary |

Nineteen reference values are published optima. The [warehouse table](https://people.brunel.ac.uk/~mastjjb/jeb/orlib/files/capopt.txt) is read with an allowance of 0.0005 for rounding. The assignment catalogue and [Nan Li, Table 1.3](https://knight.cis.temple.edu/~latecki/Dissertations/DissertationNanLi.pdf#page=30) give the other optima. For the six knapsacks, the source headers contain zeros. We use the first table in [Chu and Beasley's results](https://people.brunel.ac.uk/~mastjjb/jeb/orlib/files/mkcbres.txt) with zero-based labels. These are feasible values only. A better plan is possible. A certified lower bound above that feasible cost would be a contradiction. No solver receives a reference value.

## Scoring and acceptance

* Each solver reads the same anonymous MPS bytes twice in fresh processes. A single solver thread runs per process in two parallel queues. The ten-second limit covers startup, import, solve, export and shutdown. HiGHS 1.10.0 reserves 1.3 seconds for shutdown and requests zero absolute and relative MIP gap. Numerical feasibility tolerances are 1e-6. Separate sessions and machine load limit timing comparisons.
* A second CLI process verifies each certificate outside the clock. Publication also replays every claim in Python against the original MPS using exact arithmetic. The HiGHS measurements use numerical bounds and costs. Comparisons involving HiGHS allow `1e-6 × max(1, |comparison value|)`.
* Both runs must report an endpoint on time. Take the greater cost U and smaller lower bound L. Relative gap in percent is `100 × |U − L| / max(1, |U|)`. The paired mean and median cover the same models with stable U and L in both CLI versions. Per-engine summaries use each engine's own coverage. The CSV keeps all failures.
* Each v43 plan, bound, gap within 1% and optimum must survive on the same model. Any shared worst cost rise above 1% blocks acceptance. The paired mean gap must fall. The candidate must improve strictly more models than it worsens, with gains across at least two groups. A lower paired U or higher paired L counts once as a gain. The reverse counts once as a loss. A model can count on both sides. Contradictions across runs or with published references also block acceptance.

## Reproduction

From the repository root with Python 3.10 or later, the first two commands work offline. The third downloads missing files. The fourth rebuilds the MPS inputs and replays all CLI certificates. The final command optionally writes the models into a new directory.

```sh
python3 -S -m tools.benchmarks.external53 --check
python3 -S tests/benchmarks/test_external53.py
python3 -S -m tools.benchmarks.external53 --download
python3 -S -m tools.benchmarks.external53 --replay
python3 -S -m tools.benchmarks.external53 --export /tmp/oa53-models
```

Fresh timing requires a new cache, the [CLI numerical environment](../rsi-v42/README.md), the [peer environment](../comparison/README.md) and the pinned executables at `$V43` and `$V53`. A rebuild with a different binary digest needs a separate experiment. The optional cross-check compares two MPS readers coefficient by coefficient before timing.

```sh
cache=artifacts/v53/external-repeat
python3 -S -m tools.benchmarks.external53 --cache "$cache" --download
"$OA_MPS_PYTHON" -m tools.benchmarks.external53 --cache "$cache" --crosscheck
python3 -m tools.benchmarks.external53 --cache "$cache" --collect v43 --binary "$V43"
python3 -m tools.benchmarks.external53 --cache "$cache" --collect highs
python3 -m tools.benchmarks.external53 --cache "$cache" --collect v53 --binary "$V53"
```
