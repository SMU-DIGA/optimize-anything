# v55 on 12 new knapsacks with ten resource limits

[中文](external.zh-CN.md) · [Protocol](external-protocol.json) · [Summary](external.json) · [Per-model results](external.csv) · [72 runs and certificates](external-trials.jsonl.gz)

**v55 proved all twelve plans optimal and passed the [frozen target](https://github.com/SMU-DIGA/optimize-anything/commit/416cf1d63e5b2de7e9a1f7fe5c781b9759c366c1) for this family.** v54 had already found the same profit on every model. The improvement came from ruling out every better solution. Mean certified gap fell from 0.403779% to zero and median gap from 0.399914% to zero. The CLI default stays unchanged.

| Solver | Plans | Bounds | Optimal | Gap ≤ 1% | Reference or better | Mean gap | Worst gap | Median time |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| v54 `--adaptive` | 12 | 12 | 0 | 12 | 12 | 0.4038% | 0.8149% | 7842 ms |
| v55 `--adaptive` | 12 | 12 | 12 | 12 | 12 | 0.0000% | 0.0000% | 776 ms |
| HiGHS 1.10.0 | 12 | 12 | 1 | 8 | 5 | 0.7304% | 1.6763% | 8742 ms |

**Against standalone HiGHS**, v55 earned more profit on seven models and tied on five. Its profit ceiling was tighter on eleven and equal on one. Both CLI versions use HiGHS for LP relaxations. OA counts exact optimality proofs. Standalone HiGHS reports numerical optima.

All 72 runs returned on time. HiGHS reached its internal time limit on 22 of 24 runs. Giving HiGHS [ten full seconds after import](reserve.md) raised its count of numerical optima from one to three. The seven wins and five ties on profit held. All 48 CLI certificates replayed successfully, with 24 distinct certificates in the [journal](external-trials.jsonl.gz). Each v55 run used the `batch_core` certificate.

## Gap by capacity

| Capacity | Gains vs v54 | v54 mean gap | v55 mean gap | HiGHS mean gap |
|---|---:|---:|---:|---:|
| 25% | 4/4 | 0.6855% | 0.0000% | 1.3915% |
| 50% | 4/4 | 0.3856% | 0.0000% | 0.6066% |
| 75% | 4/4 | 0.1403% | 0.0000% | 0.1932% |

## Per-model results

On **mknapcb4-17** both CLI versions earned 43,574, beating the published feasible profit of 43,559. v54 allowed a profit as high as 43,746. v55 ruled out any profit above 43,574. The result establishes optimality for this model without relying on the published value.

Each solver cell shows **profit / profit ceiling**. Higher profit and lower ceiling are better. HiGHS numbers are rounded for display. The [CSV](external.csv) keeps the original signed minimization endpoints.

| Case | Resources | Capacity ratio | Published profit | v54 | v55 | HiGHS |
|---|---:|---:|---:|---:|---:|---:|
| mknapcb4-6 | 10 | 0.25 | 22777 | 22777 / 22946 | 22777 / 22777 | 22716 / 23017 |
| mknapcb4-5 | 10 | 0.25 | 22751 | 22751 / 22889 | 22751 / 22751 | 22624 / 22974 |
| mknapcb4-3 | 10 | 0.25 | 22131 | 22131 / 22259 | 22131 / 22131 | 22013 / 22382 |
| mknapcb4-10 | 10 | 0.25 | 22702 | 22702 / 22887 | 22702 / 22702 | 22702 / 22933 |
| mknapcb4-15 | 10 | 0.50 | 41884 | 41884 / 42023 | 41884 / 41884 | 41801 / 42078 |
| mknapcb4-19 | 10 | 0.50 | 42212 | 42212 / 42383 | 42212 / 42212 | 42212 / 42455 |
| mknapcb4-11 | 10 | 0.50 | 41395 | 41395 / 41565 | 41395 / 41395 | 41367 / 41602 |
| mknapcb4-17 | 10 | 0.50 | 43559 | 43574 / 43746 | 43574 / 43574 | 43552 / 43822 |
| mknapcb4-30 | 10 | 0.75 | 60633 | 60633 / 60673 | 60633 / 60633 | 60633 / 60770 |
| mknapcb4-23 | 10 | 0.75 | 58391 | 58391 / 58491 | 58391 / 58391 | 58328 / 58554 |
| mknapcb4-29 | 10 | 0.75 | 60205 | 60205 / 60301 | 60205 / 60205 | 60205 / 60301 |
| mknapcb4-25 | 10 | 0.75 | 60803 | 60803 / 60903 | 60803 / 60803 | 60803 / 60803 |

v55 had the lowest two-run median time on all twelve models. Median v55/peer time ratios were 0.101 and 0.091. The three solvers ran in separate sessions. Load and concurrency limit timing comparisons.

## What this comparison covers

All 12 models come from [mknapcb4](https://people.brunel.ac.uk/~mastjjb/jeb/orlib/files/mknapcb4.txt) in J. E. Beasley's [OR-Library](https://people.brunel.ac.uk/~mastjjb/jeb/orlib/mknapinfo.html). The task is to maximize the profit of a subset of 100 items under ten resource limits. Each of three consecutive blocks of ten cases sets each resource capacity near 25%, 50% or 75% of total demand. This tests transfer to new cases of the same size and family. Larger knapsacks and other mixed-integer models need separate evaluation.

The [collector](../../tools/benchmarks/external55.py) removes the two [v54 cases](../rsi-v54/external.md) from each block. It prefixes each remaining one-based name with `oa-v55-knapsack/`, sorts the eight ASCII strings by increasing SHA-256 digest and takes the first four. Every MPS digest differs from the earlier v43, v53 and v54 public panels. All 12 models count, including any failures. The development team received no per-model results before the candidate was frozen.

The solver sees an anonymous MPS file with negated profits, no reference value and no warm start. Published profits come from the first table of [Chu and Beasley's results](https://people.brunel.ac.uk/~mastjjb/jeb/orlib/files/mkcbres.txt), indexed from zero. Matching one of these feasible profits leaves optimality open until the bound closes. A higher profit is valid. A ceiling below a published feasible profit fails the check.

## Rules set before timing

- Each solver runs twice per model in a fresh process, with two parallel queues and one solver thread per process. The ten-second wall budget includes startup, reading, solving, export and exit. Standalone HiGHS 1.10.0 reserves 1.3 seconds for shutdown. Its requested absolute and relative MIP gaps are zero, with feasibility tolerances of 1e-6.
- Both CLI versions use `--adaptive`. A separate process verifies each certificate outside the clock. Full replay checks each claim against the original input. CLI comparisons are exact. Numerical comparisons against HiGHS allow `1e-6 × max(1, |peer value|)`.
- An endpoint counts only if both runs return it on time. Use the larger cost U and smaller lower bound L. The gap in percent is `100 × |U − L| / max(1, |U|)`. Compare the mean and median on the same models with both endpoints in both CLI versions.
- v55 must retain every v54 success per model for plan, bound, gap within 1% and optimality. No paired worst cost can rise by more than 1%. The shared set must be nonempty, its mean gap must fall strictly and no endpoints may conflict.
- A lower worst cost or a higher weakest bound earns one gain per model. Reverse changes count as a loss. A model can count in both. At least six models must improve, including one or more in each capacity group. Gains must outnumber losses.

## Reproduction

The first two commands check the archive, tables and scoring offline. For full proof replay, build the checker and download the two source files to a local cache under [OR-Library's terms](https://people.brunel.ac.uk/~mastjjb/jeb/orlib/legal.html). Optionally export the anonymous MPS files with the last command.

```sh
python3 -S -m tools.benchmarks.external55 --check
python3 -S tests/benchmarks/test_external55.py
cargo build --locked --release -p optimize-cli --bin optimize-anything
export OA_BIN="$PWD/target/release/optimize-anything"
python3 -S -m tools.benchmarks.external55 --download
python3 -S -m tools.benchmarks.external55 --replay
python3 -S -m tools.benchmarks.external55 --export /tmp/oa55-models
```

New timings require a fresh cache and the [CLI](../rsi-v42/README.md) and [peer](../comparison/README.md) Python environments. Set `$V54` and `$V55` to the frozen executables. Their SHA-256 digests are recorded in the [summary](external.json). A different binary needs a separate experiment. The optional cross-check compares two MPS readers before timing.

```sh
cache=artifacts/v55/external-repeat
python3 -S -m tools.benchmarks.external55 --cache "$cache" --download
"$OA_MPS_PYTHON" -m tools.benchmarks.external55 --cache "$cache" --crosscheck
python3 -m tools.benchmarks.external55 --cache "$cache" --collect v54 --binary "$V54"
python3 -m tools.benchmarks.external55 --cache "$cache" --collect highs
python3 -m tools.benchmarks.external55 --cache "$cache" --collect v55 --binary "$V55"
```
