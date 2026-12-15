# RSI rounds 11 and 12 · Public mixed-integer programs

**English** · [简体中文](README.zh-CN.md) · [Round report](../rsi.en.html#round-11) · [Individual models](results.csv) · [Official reference comparison](reference.csv) · [Protocol](protocol.json)

**15 December 2026.** On the same 28 MIPLIB 2017 models, v11 increased coverage of finite lower bounds from 6 to 28. v12 increased verified feasible solutions from 6 to 21. **Only one optimum is proved**, the same one as in v10. These are research workers. The released CLI is unchanged.

![Verified bounds, feasible points, exact optima and elapsed time by size](curves.svg)

## Did either change work on new problems?

Both passed the narrow [acceptance tests](summary.json). On the **11 held-out models**, v11 had to add at least one finite bound stronger than minimizing the objective using variable bounds alone. It did so on **9**. The remaining two used only variable bounds. v12 had to add a verified feasible solution on at least one model. It added **6**. Neither round weakened a previous endpoint in any paired repetition.

| v10 → v11 → v12 | Finite lower bound | Feasible point with bound | Proved optimal | Median worker time, all attempts |
| --- | ---: | ---: | ---: | ---: |
| Held out · 11 | 0 → 11 → 11 | 0 → 0 → 6 | 0 → 0 → 0 | 96 → 119 → 408 ms |
| Related names · 4 | 0 → 4 → 4 | 0 → 0 → 3 | 0 → 0 → 0 | 98 → 116 → 387 ms |
| Regression · 13 | 6 → 13 → 13 | 6 → 6 → 12 | 1 → 1 → 1 | 324 → 319 → 368 ms |
| All · 28 | 6 → 28 → 28 | 6 → 6 → 21 | 1 → 1 → 1 | 122 → 150 → 403 ms |

v10 returned an import error on 22 models. The new sparse reader accounts for part of the gain. Of the 22 additional bounds, 17 improve on variable bounds alone. On the six previously solved models, all versions use the same v10 code. Median time there was 1,084 → 1,048 → 1,050 ms. These data support a coverage gain. They do not establish a speedup or commercial parity. The [earlier COPT comparison](../rsi-v10/bounds.csv) covered only six development models.

## How useful are the new solutions?

None of the six held-out solutions matched the MIPLIB v38 optimum. These are minimization costs. The reference values were consulted **after timing**. The certified interval comes entirely from the model and our witnesses.

| Held-out model with a point | Verified lower bound¹ | v12 cost¹ | v38 optimum² | Median time |
| --- | ---: | ---: | ---: | ---: |
| cod105 | −1,024 | 0 | −12 | 4,824 ms |
| exp-1-500-5-5 | 28,427.04 | 130,892 | 65,887 | 470 ms |
| mik-250-20-75-4 | −61,651.23 | 0 | −52,301 | 452 ms |
| ran14x18-disj-8 | 3,444.42 | 12,254 | 3,712 | 780 ms |
| sp150x300d | 5 | 70 | 69 | 347 ms |
| supportcase26 | 1,288.10 | 2,201.88 | 1,745.12 | 361 ms |

¹ Bounds and costs round outwards. [Exact fractions](results.csv) include the other five held-out models with no point. ² References round to nearest. Across all 28 models, five costs agree within `abs(cost − reference) / max(1, abs(reference)) ≤ 10⁻⁶`. For example, `enlight_hard` matches 37, but our interval is [0, 37]. Only `markshare_4_0` has matching endpoints. The reference marks `fhnw-binpack4-4` and `neos859080` infeasible. We retain both in all counts and have no proof of infeasibility.

## What is guaranteed?

- **v11** keeps previous certificates. When v10 returns none, a [sparse reader](../../tools/rsi/milp/model.py) preserves the original decimal coefficients as fractions. HiGHS 1.10.0 supplies a continuous simplex relaxation. The [proposal](../../tools/rsi/milp/dual.py) rationalizes prices and can reconstruct a basis or rescale prices for columns without finite endpoints. HiGHS never runs a mixed-integer search.
- **v12** adds [integer search](../../tools/rsi/milp/primal.py). It tries parity equations and rounding, fixes groups of near-integer variables, backs off on failed batches and re-solves continuous LPs. It can recover continuous coordinates by rational elimination. Heuristic failure carries no mathematical claim.
- The [milp-1 checker](../../tools/rsi/milp/verify.py) evaluates each proposed point on every original row, domain and integrality constraint with zero tolerance. For row multipliers `y`, write `cᵀx = yᵀAx + (c − Aᵀy)ᵀx`. Minimize each term independently over its row or variable interval. Positive coefficients use the lower endpoint and negative ones the upper. Add the objective offset. An infinite active endpoint invalidates the bound. When every nonzero cost multiplies an integer variable, round up to the next attainable lattice level using the rational gcd and offset. The lower bound holds for every feasible point. A matching feasible cost proves optimality.
- The checker needs no LP optimizer. [Additional validation](../../tools/rsi/milp/crosscheck.py) compared sparse input structure, integer flags, bounds and coefficients with the HiGHS reader (relative tolerance 10⁻¹³, no absolute tolerance). The inherited witnesses also passed their original checkers and the independent point check. This is executable rational verification. No new theorem was formalized in Lean.

## How was the experiment run?

The [selection](../../tools/rsi/milp/panel.py) used all [240 published entries](../benchmarks/mip.csv) with at most 1,024 variables and 2,048 structural rows, excluding 212 by size. The [13 previously timed models](../benchmarks/mip-diagnostics.csv) were available for development. Four more `neos*` names were scored separately. Name prefixes approximate families and cannot guarantee structural independence. Both candidates were frozen before running the other 11. No model left the denominator after timing.

The [runner](../../tools/rsi/milp/experiment.py) alternated order cyclically, three repetitions per model and version, 252 fresh processes on one macOS arm64 host, one thread each. Each worker had 10 seconds with a 0.5 s reserve for exit. Time includes startup, search, internal checks and response writing. It excludes staging and offline replay. We take the median of the three times per model and then the median across models. `point_ms` covers only models with three verified returns and measures completion. We did not record when the first incumbent was found. A claim must hold on all three runs. We report the weakest bound and worst cost. All 28 models should enter the next regression panel.

## Reproduce and inspect

[Versions and source hashes](run.json) · [Trials](trials.jsonl.gz) · [Witnesses](proofs.jsonl.gz) · [Archive audit](../../tools/rsi/milp/audit.py) · [Post-run comparison](../../tools/rsi/milp/reference.py)

From the repository root, check the schedule, archive hashes, statistics and charts offline with Python 3.10+. The full replay below also checks the mathematics.

```sh
python3 -S tools/rsi/milp/audit.py
python3 -S tools/rsi/milp/reference.py
python3 -S tools/rsi/milp/plot.py --check
python3 -S -m unittest discover -s tests -p 'milp_*_test.py'
```

Fetch the pinned originals and v38 reference file. The published mathematical witnesses can be replayed with the standard library. The optional second reader and new timings use `numpy==2.2.6` and `highspy==1.10.0`.

```sh
python3 -S tools/benchmarks/mip.py --fetch --references
python3 -S tools/rsi/milp/audit.py --full
python3 -S tools/rsi/milp/reference.py --full
python3 tools/rsi/milp/audit.py --full --crosscheck
```

For new timings use Git, stable Rust and empty output directories. Results can vary with hardware. The commands leave the published archive intact.

```sh
python3 tools/rsi/build_search.py --version v5 --with-defaults --output artifacts/milp/build
python3 tools/rsi/milp/experiment.py --build artifacts/milp/build --output artifacts/milp/replay
python3 tools/rsi/milp/audit.py --directory artifacts/milp/replay --full --crosscheck --checker artifacts/milp/build/oa-check-all --write
```
