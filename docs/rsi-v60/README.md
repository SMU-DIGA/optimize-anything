# RSI v60 · Exact Netlib optima rise from 93 to 96

[简体中文](README.zh-CN.md) · [Per model](../benchmarks/final/netlib-v60-30s.csv) · [Changes since v59](summary.json) · [Environment and totals](../benchmarks/final/netlib-v60-30s.json) · [392 attempts and certificates](../benchmarks/final/netlib-v60-30s.jsonl.xz)

**All 93 prior optimality proofs held, with new proofs on `pilot`, `qap12` and `qap15`.** On both QAPs, v59 had feasible points with zero lower bounds. Both v60 attempts proved optimality. Both endpoints improved on the two remaining models. All 98 models have feasible solutions, finite lower bounds and certified relative gaps below 0.000001%.

| Both runs qualify | v59 | v60 | Standalone HiGHS 1.10.0 |
|---|---:|---:|---:|
| Feasible / 98 | 98 | 98 | 96 |
| Finite lower bound / 98 | 98 | 98 | 96 |
| Gap ≤ 1% / 98 | 96 | 98 | 96 |
| Optimal / 98 | 93 | 96 | 96 |
| Infeasible / 98 | 0 | 0 | 0 |
| Unresolved / 98 | 5 | 2 | 2 |
| Within 1% of reference / 97 | 94 | 96 | 94 |
| Within 10% of reference / 97 | 94 | 96 | 94 |
| Finished by 0.1 / 1 / 10 / 30 s, out of 98 | 9 / 78 / 93 / 93 | 13 / 84 / 95 / 96 | 66 / 93 / 96 / 96 |
| Shifted geometric mean in seconds, shift 10 s | 1.228 | 0.812 | 0.489 |

**Both counts are 96, with different coverage.** OA supplied exact proofs on 96 models. Standalone HiGHS reported numerical optima on 96. The 94 shared optima agree within relative tolerance `1e-6`. HiGHS reported numerical optima on `maros-r7` and `pilot87` and timed out on all four QAP attempts. OA also uses HiGHS internally to propose numerical solutions. COPT was untested.

**Timing.** The count proved twice within one second rose from 78 to 84. The six additions were `25fv47`, `80bau3b`, `fit2d`, `pilot4`, `qap12` and `stair`. Two observations per model cannot establish a stable speedup. Unfinished attempts cost 30 seconds in the shifted geometric mean. External replay time is excluded.

**References.** The 98 include `standgub`, which has no reference. Reference distances use the protocol's signed difference. A separate two-sided comparison at relative tolerance `1e-6` flags 10 OA optima as different from the historical values. The addition is `pilot`. Its exact optimum rounds to −557.489729284 and agrees with the standalone run. We retain the original reference and the `differs` flag.

## Where the three new proofs came from

### Group rows and columns, then verify on the original LP

Both QAP models have only equality constraints and nonnegative variables. The [partition routine](../../tools/rsi/advance/equitable60.py) groups rows by their right-hand sides and columns by their costs. It splits rows by the multiset of column groups and coefficients they touch, then splits columns using the updated row groups. If either partition still changes after 12 rounds, it abandons the reduction.

| Model | Original rows × columns | Reduced rows × columns | v59 cost / bound | Exact v60 optimum |
|---|---:|---:|---:|---:|
| qap12 | 3,192 × 8,856 | 976 × 2,424 | 812 / 0 | 316159539090 / 604633687 |
| qap15 | 6,330 × 22,275 | 2,121 × 5,970 | 1,584 / 0 | 25854450071184681180 / 24836309386919411 |

The reduced LP uses one equation per row group and sums costs within each column group. HiGHS runs its interior point method and returns a simplex basis after crossover. OA reconstructs rational values by integer elimination, copies the value of each column group to every member and divides the dual price of each row group evenly among its rows.

Rows in a group have identical coefficient sums into every column group. This makes the lifted point satisfy every original equality. Columns in a group have the same property in reverse, so the lifted dual activity and cost scale by the same factor. The checker verifies every constraint and recomputes both endpoints on the original MPS. These proofs apply to the two continuous LPs.

### Recover large fractions from a numerical basis

The optimum on `pilot` has a large denominator. The [basis recovery routine](../../tools/rsi/advance/basis60.py) solves the primal and transposed systems repeatedly with the same basis. Each solve proposes another 24 binary digits. The routine computes residuals using integer representations of the original coefficients, then uses continued fractions on three linear combinations to estimate a common denominator. Numerical solves, fixed-width arithmetic and denominator estimates can all fail. An optimality claim requires a feasible solution and a matching lower bound in exact rational arithmetic on the original model.

Large models first try integer elimination to avoid fitting fractions to individual coordinates. High-precision refinement requires at least 18 seconds left, allowing time for verification and export. Each `pilot` certificate is about 10.6 MB.

## Two models without accepted optimality proofs

The [recovery routine](../../tools/rsi/advance/lp59.py) tries a tighter cost cap near the numerical optimum. It uses an interior point to identify nearly tight constraints and moves toward the cheaper simplex vertex before correcting equalities with rational arithmetic and checking all constraints. On the dual side, it tries a smaller cost perturbation and finer price rounding. Both endpoints use the original costs.

| Unresolved | v59 gap | v60 feasible cost | v60 lower bound | v60 gap |
|---|---:|---:|---:|---:|
| maros-r7 | 0.001001% | 1,497,185.1664811400 | 1,497,185.1664780421 | 2.07e-10% |
| pilot87 | 0.001574% | 301.7103473633 | 301.7103471605 | 6.72e-08% |

Decimals are rounded. The gap is `max(0,U−L)/max(1,|U|)` with the higher cost U and lower bound L across the two attempts. The per-model table contains full fractions.

**Certificate size limit.** A separate [development diagnostic](../../tools/benchmarks/diagnose60.py) expanded more digits and checked integer multiples of the original data. In lowest terms, the optimal objective denominators have 7,074 decimal digits for `maros-r7` and 5,182 for `pilot87`. Both exceed the [scorer](../../tools/benchmarks/final_report.py) limit of 4,096 decimal digits. This diagnostic had a larger budget and produced no admissible optimality certificate. Both models count as unresolved. A compact proof representation would need a separate evaluation.

## Acceptance and reproduction

The [round plan](protocol.json) uses the standard [v59](../rsi-v59/README.md) run as baseline. Acceptance requires retaining every previous optimum, feasible point and finite bound, with no weaker endpoint and at least one strict improvement. All five open models improved. The other 93 kept their exact costs and bounds.

Under the [frozen protocol](../benchmarks/final/README.md) we verified the SHA-256 of each original. Each solver had two single-threaded cold starts per model in alternating order. Each 30-second budget included parsing, internal checks and export. OA exported 192 optimality and four gap certificates. The collector launched a separate CLI verifier and the scorer replayed the proofs against the originals. The [independent audit](../../tools/benchmarks/audit60.py) used the older LP reader and `milp.verify` to recompute all 196 certificates for each version.

Development covered the five previously unresolved models, the five that left the one-second group and the two new proofs in v59. The solver uses model structure without reading names or reference values. This is a public LP regression study. Generalization and other tracks remain outside its scope.

Run from the repository root. The offline check uses committed files. Independent replay needs the original inputs. A fresh run and the separate denominator diagnostic require the [benchmark dependencies](../benchmarks/final/README.md).

```sh
python3 -S -m tools.benchmarks.audit60 --check
python3 -S -m tools.benchmarks.final_eval prepare --track lp
python3 -S -m tools.benchmarks.audit60 --replay
cargo build --release --locked -p optimize-cli --bin optimize-anything
python3 -S -m tools.benchmarks.final_eval run --track lp \
  --binary target/release/optimize-anything --python artifacts/final-env/bin/python \
  --output artifacts/final-eval/lp-v60-new
artifacts/final-env/bin/python -m tools.benchmarks.diagnose60
```
