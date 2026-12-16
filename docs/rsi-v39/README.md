# RSI v39 · Integer search against HiGHS

[中文](README.zh-CN.md) · [Previous release experiment](../rsi-v38/README.md) · [Per-model results](results.csv) · [Decision and checksums](summary.json)

**v39 improved solution quality but fell short of HiGHS.** One published optimum conflicts with the exact decimal model. The [frozen protocol](protocol.json) stops acceptance in this case. The figures below are diagnostic, with all 42 models retained.

| All three cold runs, 10 seconds each | v38 default | v39 default | HiGHS 1.10.0 |
|---|---:|---:|---:|
| Within 1% of the published optimum | 1/38 | 5/38 | 7/38 |
| Feasible solution | 16/38 | 18/38 | 19/38 |
| Lower bound within 1% of the reference | 7/38 | 7/38 | 12/38 |
| Undisputed optimal or infeasible conclusion | 0/42 | 0/42 | 2/42 |

The acceptance rule requires strictly more models within 1% than HiGHS and at least as many feasible solutions. For a published optimum `r` the threshold is `abs(cost - r) <= 0.01 * max(1, abs(r))`. The target is a retrospective quality measurement. A certified gap requires our own lower bound.

* On the 16 models where both CLI versions always found a solution, v39 improved 12 worst costs, tied 3 and lost 1. It added two feasible models. The regression was `neos-5182409-nasivi`, from 357 to 362. Search budgets vary with elapsed time, so earlier stages can also differ between binaries.
* Against HiGHS, v39 won 3, tied 3 and lost 5 on the 11 shared successes. Ties allow `1e-6 * max(1, abs(peer cost))`. Another 7 succeeded only in v39, 8 only in HiGHS, and 12 in neither. All 7 v39-only cases had at least one HiGHS hard timeout.
* The [55 development models](development.csv) were used during design. On the 50 with a reference optimum the corresponding 1% scores were 9, 16 and 22. These use prior v38 and HiGHS runs alongside 165 new v39 attempts. Do not pool the two panels. Two of the four newly reached quality targets on the held-out panel came from the same `iis` group.
* Next, prioritize obtaining a first feasible solution on the eight HiGHS-only cases, then improve bounds. Keep these 42 as regressions for future work. A fresh test needs new groups.

## Solver and evidence

The [frozen CLI](https://github.com/SMU-DIGA/optimize-anything/commit/5d8063b3a83a71686920727c1f490bd5ba876c74) adds two searches in the remaining time. [Binary search moves](../../tools/rsi/advance/flip39.py) eliminate private equality-defined continuous variables, update row activities incrementally and repair violations. [LP-guided neighborhoods](../../tools/rsi/advance/dive39.py) free connected decisions, reuse simplex bases, branch on fractional variables and refit continuous coordinates. A proposal can replace an incumbent only after exact verification against the original rows and a strict improvement. Earlier dual certificates are retained. This change is in the default MPS path. See [installation](../rsi-v31/README.md) and use `--rsi-trace` to inspect stage 39.

Both CLI builds use HiGHS for continuous LPs. Neither used `--hybrid`. Standalone HiGHS runs integer optimization and reports numerical endpoints. The CLI verifies rational witnesses, including during export, then replays them in a separate untimed process. The 252 CLI runs share [70 distinct bundles](proofs.jsonl.gz). Replay certifies particular claims. It does not establish equivalence of the Rust, Python and Lean implementations.

## Panel and caveats

The [input manifest](inputs.csv) includes every eligible model in 30 groups from the [MIPLIB 2017 Collection](https://miplib.zib.de/tag_collection.html). Start with all 1,065 entries. Require benchmark suitability, a named group, at most 8,192 columns and 16,384 rows and an opt or inf entry in the [v38 reference file](https://miplib.zib.de/downloads/miplib2017-v38.solu). Exclude the 240 Benchmark models, the earlier 55 development models, `markshare1` and all groups represented among the 95 measured Benchmark models or the 55. See [selection code](../../tools/benchmarks/fresh39.py). A name and digest scan covered the 47 commits through `f3a545c`. It cannot rule out untracked work or equivalent reformulations. The panel is small, public and structurally correlated.

Each engine ran three queues with one solver thread per process. Jobs overlapped, so these runs cannot establish a speed ranking. Solvers received the MPS in a temporary directory under a generic filename, without reference values. Each cold run includes reading and shutdown. The 16 MiB CLI limit rejected one model in both builds. The [peer journal](highs.jsonl) records 100 internal time limits, which can retain solutions, and 20 hard wall timeouts, which cannot. One result arrived 9.662 ms late. Its [raw record](highs-deadline.json) allows reconstruction of the original journal.

A separate sensitivity study changes the HiGHS shutdown reserve from 0.5 to 1.3 seconds, keeping the 10-second cap, 42 inputs and 126 attempts. The [journal](reserve.jsonl) and [summary](reserve.json) show 6 hard timeouts, 23/38 feasible and 8/38 within 1%. HiGHS returned solutions consistently on three of the seven previously unique to v39. The original scores remain frozen. The sessions ran under different concurrent loads.

The new search spends more time on open cases. On these 42 models the median of per-model median times rose from 3.30 s to 8.48 s. On the 55 development models it rose from 2.37 s to 4.96 s. This is a quality gain within a fixed budget, with a latency cost.

### Decimal conflict on neos-1223462

MIPLIB lists −751.0000000645. Summing rows R4081 through R4217 in steps of four and substituting R4341–R4343 forces the sum of integer columns C1926 through C1960 to equal `6 × 0.333333333 = 1.999999998`. Exact equality is impossible. The difference between the decimal and one third can be masked by a numerical tolerance. The [independent check](../../tools/benchmarks/fresh39_conflict.py) reads all 38 equalities directly from the original bytes. v38 returned infeasibility three times. v39 did so once and returned only a bound twice.

The strict score raises an error on this disagreement. The diagnostic table keeps the raw statuses and gives no credit for that infeasibility. Removing this one model changes the 1% denominators to 37 and leaves all three numerators unchanged.

## Reproduction

From the repository root, check the published schedules, trial counts, proof links and scores offline. The last command needs full Git history.

```sh
python3 -S -m tools.benchmarks.challenge39 --check
python3 -S -m tools.benchmarks.development39 --check
python3 -S tools/benchmarks/fresh39_reserve.py --check
python3 -S tools/benchmarks/fresh39.py --history
```

To replay exact proofs, fetch the original models into the ignored cache. The public trial archives contain no MPS files.

```sh
python3 -S tools/benchmarks/fresh39.py --fetch
python3 -S -m tools.benchmarks.challenge39 --replay
```

For new timings use a clean workspace, the Release CLI at `f3a545c` and `5d8063b`, and `OA_MPS_PYTHON` with the [pinned dependencies](protocol.json). Use `python3 -S -m tools.benchmarks.challenge_cli v39 /path/to/binary` and the corresponding `v38` command. The [standalone collector](../../tools/benchmarks/fresh39.py) uses highspy 1.10.0 in `artifacts/architecture/highspy`. Its `--run` argument must point to a new directory. The [deadline audit](../../tools/benchmarks/fresh39_deadline.py) retains late records. New binary hashes and timings can differ. Only the measured binaries match this archive.
