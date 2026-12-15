# RSI rounds 13 and 14 · Better integer solutions

**English** · [简体中文](README.zh-CN.md) · [Round report](../rsi.en.html#round-13) · [Per-model results](results.csv) · [Protocol](protocol.json) · [Decisions](summary.json)

**December 15, 2026. Both rounds passed.** On the same 21 MIPLIB models with a solution in v12, median scaled error against the reference optimum fell from **21.8%** in v12 to **4.24%** in v13 and **2.00%** in v14. On the nine held-out models, v13 improved four and v14 improved three relative to v13. Five distinct held-out models benefited. **All five still missed the 1% reference target.**

![Feasible points, distance to reference, certified gaps and cumulative times by size on 42 models](curves.svg)

## Which solutions improved?

The [v12 scorecard](feedback.json) flagged 15 solutions more than 1% from the reference and seven missing solutions on 28 models. These rounds aimed to lower costs and fill in missing solutions. The bound algorithms, certificate formats, checkers and product CLI are unchanged.

| v12 → v13 → v14 | Feasible | Within 1% of reference | Certified gap ≤ 1% | Median cumulative time (ms) |
| --- | ---: | ---: | ---: | ---: |
| Regression · 28 | 21 → 21 → 22 | 6 → 8 → 9 | 2 → 2 → 2 | 366 → 375 → 576 |
| Possibly related · 5 | 3 → 3 → 3 | 0 → 0 → 0 | 0 → 0 → 0 | 523 → 564 → 1,346 |
| Held out · 9 | 4 → 4 → 5 | 0 → 0 → 0 | 0 → 0 → 0 | 777 → 810 → 1,582 |
| All · 42 | 28 → 28 → 30 | 6 → 8 → 9 | 2 → 2 → 2 | 435 → 515 → 842 |

**Round 13.** [Local search](../../tools/rsi/milp/polish.py) moves individual coordinates toward cheaper endpoints, swaps binary choices, reassigns jobs and selects low-conflict items in unit-capacity packing. It screens exchanges in floating point and reconstructs slack variables with rational arithmetic. It improved 13 models. `assign1-5-8` fell from 224 to 212 and `cod105` from 0 to −12. Both matched their references.

**Round 14.** [LP reoptimization](../../tools/rsi/milp/refine.py) starts with the v13 result. It tries different fixing orders, shrinking batches after a failed dive. It then tests unit moves and exchanges, reusing simplex bases to optimize continuous variables. It improved ten models, including first solutions on `glass4` and `mcsched`. The cost on `mik-250-20-75-4` fell from 0 to −51,882, about 0.80% from the reference of −52,301. HiGHS solved continuous LPs only. Of 105 points submitted across both rounds, 99 passed verification and improved the incumbent. The checker rejected six, preserving the earlier results.

| Held-out models with a point · lower is better | v12 | v13 | v14 | v38 optimum | v14 error |
| --- | ---: | ---: | ---: | ---: | ---: |
| 50v-10 | 6,674.30 | 6,573.02 | 6,414.77 | 3,311.18 | 93.73% |
| gmu-35-40 | 0 | −1,487,470.62 | −1,487,470.62 | −2,406,733.37 | 38.20% |
| gmu-35-50 | 0 | −1,487,470.62 | −1,487,470.62 | −2,607,958.33 | 42.96% |
| mcsched | — | — | 222,768 | 211,913 | 5.12% |
| tr12-30 | 217,159 | 207,359 | 136,765 | 130,596 | 4.72% |

Values are rounded. The [CSV](results.csv) retains exact fractions. Four held-out models had only a bound, namely `csched007`, `csched008`, `ns1830653` and `roll3000`. Across all 42 models, 12 still have no verified point, including two that MIPLIB lists as infeasible. A `no_proposal` stop means the stage submitted no point. It cannot establish infeasibility.

## How we scored each round

- The [screen](../../tools/rsi/milp/rounds.py) included all 42 of the [240 MIPLIB 2017 models](../benchmarks/mip.csv) with at most 2,048 columns and 4,096 rows. The other 198 exceeded those limits. All 28 prior models became regressions. Four additional NEOS models and one bin packing model were scored separately for possible overlap. We held out nine models in seven named series. These groups cannot guarantee independent applications. We froze both candidates before reading the new inputs. During staging, the old 8 MiB read limit truncated `neos-860300`. We raised the staging limit to 16 MiB and checked every input digest before the single timed schedule.
- Each round needed a cheaper solution or first solution on the same held-out model in all three repeats. A lost or weakened endpoint on any attempt or a failed process disqualified the round. Both stages also preserved the published v12 endpoints. We report the worst cost and weakest bound over three repeats. v14 depends on v13. We did not test skipping v13.
- The [worker](../../tools/rsi/milp/improve.py) ran in 126 serial cold processes on macOS arm64. Each ran v12 → v13 → v14 on one thread with a single 10 s limit, including 0.5 s reserved for exit. Search limits for the two additional stages were 0.8 s and 1.5 s. Cumulative times run from launch through each stage's checked output. They include rereading the input and checking the inherited point in v13. We take the median per model and then across models, including failures. Input staging and offline verification are separate. There was no matched commercial solver run.
- `first_ms`, `target_ms` and `proof_ms` give the median times to the first exposed verified point, a certified gap `(U−L)/max(1,|U|) ≤ 1%`, and `U=L`, respectively. All three repeats must reach the target. `U` is the checked cost and `L` the verified lower bound. We observe v12 at its return and each accepted improvement thereafter. Five of 42 bounds only match variable limits. Only `gen-ip002` and `markshare_4_0` have a certified gap within 1%. Only the latter has a proof of optimality.
- After timing, we computed `|U−R|/max(1,|R|)` against the v38 optimum `R`. Nine v14 solutions were within 1%, including seven within 10⁻⁶. `cod105` matched its reference, yet its certified interval remains [−1,024, −12]. All 42 models now become regressions. The [updated scorecard](../scorecard/scorecard.json) identifies remaining gaps.

## Replay

[Versions and source digests](run.json) · [Trials](trials.jsonl.gz) · [Witnesses](proofs.jsonl.gz) · [Independent verification](../../tools/rsi/milp/review.py)

Run from the repository root with Python 3.10 or later. Fast checks reconstruct the schedule, summaries and plots from the archive. Use `--full` to replay every point and bound on original MPS inputs and independently verify the pinned v38 references. Mathematical replay requires only the standard library.

```sh
python3 -S tools/rsi/milp/review.py
python3 -S tools/rsi/milp/quality_plot.py --check
python3 -S -m unittest discover -s tests -p 'milp_*_test.py'
python3 -S tools/benchmarks/mip.py --fetch --references
python3 -S tools/rsi/milp/review.py --full
```

For a second MPS reader or new timings, install `numpy==2.2.6` and `highspy==1.10.0`. Rebuilding requires Git, stable Rust and fresh output directories. Timings depend on hardware.

```sh
python3 tools/rsi/milp/review.py --full --crosscheck
python3 tools/rsi/build_search.py --version v5 --with-defaults --output artifacts/milp14/build
python3 tools/rsi/milp/rounds.py --build artifacts/milp14/build --output artifacts/milp14/replay
python3 tools/rsi/milp/review.py --directory artifacts/milp14/replay --full --crosscheck --checker artifacts/milp14/build/oa-check-all --write
```
