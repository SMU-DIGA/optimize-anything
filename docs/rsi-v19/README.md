# RSI rounds 17–19 · Bounds and feasible solutions for mixed-integer programs

**English** · [简体中文](README.zh-CN.md) · [Round report](../rsi.en.html#round-17) · [Per-model results](results.csv) · [Protocol](protocol.json) · [Decisions](summary.json)

**All three rounds passed. Thirteen of the 16 held-out models improved on all three runs.** On the same 64 MIPLIB models, v19 returned 47 verified solutions compared with 45 at v14. The count within 1% of the public optimum rose from 10 to 13 and the number of proved optima rose from one to two. Median cumulative time increased from 1.295 to 1.990 seconds.

![Solutions, reference comparisons, optimality proofs and median cumulative times by group on 64 MIPLIB models](curves.svg)

## Which models improved?

[Earlier feedback](feedback.json) identified 41 open proofs, 12 missing solutions and 21 solutions more than 1% from the reference among the 42 earlier models. The new run starts with v14. Each row compares a new stage to its immediate predecessor and counts a model only if all three paired runs improved. A model can gain at several stages.

| Stage | Criterion | Regression / 42 | Possibly related / 6 | Held out / 16 | Total / 64 |
| --- | --- | ---: | ---: | ---: | ---: |
| v17 | Stronger lower bound | 17 | 0 | **7** | 24 |
| v18 | First point or lower cost | 5 | 1 | **4** | 10 |
| v19 | First point or lower cost | 11 | 1 | **7** | 19 |

- **v17** used a single integer split for 22 of 24 improved bounds, including all seven held-out gains. It raised the lower bound on `beasleyC3` from 41 to 44. On the regression `enlight_hard`, parity reasoning closed [0, 37] to [37, 37], proving optimality. On `cod105`, row prices raised the bound from −1,024 to −18, still six units below the feasible value of −12.
- **v18** found the first points on the held-out `app1-1` and the related `icir97_tension`. It lowered the cost on `p200x1188c` from 15,531 to the public optimum of 15,078. The verified lower bound is still 5,702.
- **v19** lowered 19 existing costs. On the held-out `fastxgemm-n2r6s0t2` and `seymour`, the costs fell from 830 to 527 and 479 to 439. Both remain over 1% from the reference. This stage added no first solutions and no additional models crossed the 1% threshold.

## What remains open?

| Stage | Finite bound | Feasible | Within 1% of reference | Within 10⁻⁶ of reference | Certified gap ≤ 1% | Proved optimal | Cumulative median |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| v14 rerun | 63 | 45 | 10 | 7 | 2 | 1 | 1,295 ms |
| v17 | 63 | 45 | 10 | 7 | 3 | 2 | 1,464 ms |
| v18 | 63 | 47 | 13 | 9 | 3 | 2 | 1,785 ms |
| v19 | 63 | 47 | 13 | 9 | 3 | 2 | 1,990 ms |

We have both endpoints on 46 models. The held-out `binkar10_1` improved from about 6,866 to 6,763, within 1% of the reference, but lacks a finite lower bound. Six bounds rely on variable ranges alone. Seventeen models lack solutions, including two listed as infeasible. We proved no infeasibility. On the original 28, ten are within 1% and two are proved optimal, short of the [planned](../plan.md) targets of 14 and five.

All 192 runs finished normally. The slowest took 9.394 seconds. No earlier point or bound was lost or weakened on any run. v18 and v19 rejected 12 and 33 proposals respectively. A second reader cross-checked all 64 models during replay.

## How the three stages work

- **v17 strengthens lower bounds.** The [proposal algorithm](../../tools/rsi/milp/bounds17.py) performs elimination modulo two on integral equalities. If a row combination leaves exactly one binary variable with an odd coefficient, the parity of the right-hand side fixes its value. The certificate identifies the contributing original rows. Unit-capacity packing can use uniform prices. The general search also tries rational prices or an integer split into `xⱼ ≤ k` and `xⱼ ≥ k+1`. The [independent checker](../../tools/rsi/milp/check17.py) checks each parity deduction or uses the [existing rational rule](../../tools/rsi/milp/verify.py) on each child and takes the smaller lower bound. Every feasible integer point lies in one child.
- **v18 uses a feasibility pump.** The [search](../../tools/rsi/milp/repair18.py) alternates rounding with LP projections minimizing the sum of absolute deviations from the target integers. Repeated targets trigger perturbations. The cost weight decreases over successive iterations. After fixing integer coordinates, it reoptimizes the continuous part on the original model and recovers a rational point. The cap is 104 projections with seed 18.
- **v19 branches in neighborhoods.** The [search](../../tools/rsi/milp/neighborhood19.py) starts from the previous incumbent and frees integer variables that differ most from the continuous relaxation, alternating with randomized subsets. It searches depth first with at most 800 node LPs and seed 19. Without an incumbent it starts from the full domain. Floating results guide proposals only and cannot establish bounds or infeasibility.

All three rounds retain earlier evidence. HiGHS 1.10.0 solves only continuous LPs. Work limits and deadlines can stop a search early. v17 skips models above 65,000 nonzeros. v18 and v19 skip models above 120,000 nonzeros, or 50,000 with an incumbent. Every retained point is checked on the original MPS with exact rationals. A `no_proposal` stop cannot establish infeasibility. The product CLI is unchanged. The new rules have no Lean proof yet.

## Scoring and replay

The [screen and schedule](../../tools/rsi/milp/series.py) include all [MIPLIB 2017 models](../benchmarks/mip.csv) up to 3,072 columns and 6,144 rows. The other 176 of 240 exceeded these limits. All 42 earlier models became regressions. We separated six possible overlaps by name. The 16 held-out models span 14 named series. These groups cannot guarantee application independence. We froze the candidates and proof rules before reading new models.

The [worker](../../tools/rsi/milp/cascade.py) ran in 192 serial single-threaded processes on macOS arm64, three cold runs per model. Each ran v14, then v17, v18 and v19 in sequence under a shared ten-second limit with 0.5 seconds reserved for exit. Additional search limits were 1.2, 1.0 and 1.2 seconds. Times accumulate from launch to each stage's return. v17 includes rereading the input and checking the inherited point. We take the median per model and then across models including failures. Input preparation and offline verification are separate. There was no matched commercial solver run.

Each stage needed a gain on the same held-out model on all three runs. v17 needed a first finite lower bound, closure of an open interval or an increase of at least `10⁻⁶ × max(1, |old lower|)`. v18 and v19 needed first feasibility or a lower cost. A failed process or any lost or weakened endpoint disqualifies a stage. We also check the [published v14 regressions](../rsi-v14/results.csv). Later stages retain all earlier stages regardless of their decisions.

After timing, we compare the worst verified cost `U` to the v38 optimum `R` using `|U−R|/max(1,|R|)`. The certified gap uses the verified lower bound `L` and equals `(U−L)/max(1,|U|)`. The columns `first_ms`, `target_ms` and `proof_ms` record the median times to the first observable point, a certified gap within 1%, and equal endpoints. All three runs must reach the target. The earliest observable result in the inherited pipeline is v12's return.

[Versions and source hashes](run.json) · [Trials](trials.jsonl.gz) · [Witnesses](proofs.jsonl.gz) · [Audit](../../tools/rsi/milp/replay19.py) · [Next-round feedback](../scorecard/scorecard.json)

Run from the repository root with Python 3.10 or later. Fast checks use the archive. Use `--full` to verify every witness and point on the original MPS and independently check the pinned reference file.

```sh
python3 -S tools/rsi/milp/replay19.py
python3 -S tools/rsi/round_charts.py --round 19 --check
python3 -S -m unittest discover -s tests -p 'milp_*_test.py'
python3 -S tools/benchmarks/mip.py --fetch --references
python3 -S tools/rsi/milp/replay19.py --full
```

The second MPS reader and new timings require `numpy==2.2.6` and `highspy==1.10.0`. Rebuilding also requires Git, stable Rust and fresh output directories. Fetch locked dependencies before the offline build. New timings depend on hardware and load.

```sh
python3 tools/rsi/milp/replay19.py --full --crosscheck
cargo fetch --locked
python3 tools/rsi/build_search.py --version v5 --with-defaults --output artifacts/milp19/build
python3 tools/rsi/milp/series.py --build artifacts/milp19/build --output artifacts/milp19/replay
python3 tools/rsi/milp/replay19.py --directory artifacts/milp19/replay --full --crosscheck --checker artifacts/milp19/build/oa-check-all --write
```
