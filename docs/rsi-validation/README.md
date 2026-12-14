# How well do the RSI methods transfer?

**English** · [简体中文](README.zh-CN.md) · [Scaling curves](../../solver-plan.html#validation) · [Earlier experiments](../rsi-tracks/README.md) · [All 14 plots](curves.svg)

We tested frozen methods on **1,500 distinct problems**. The four panels below count each model once across builds, repeat runs, budgets and search seeds. Each panel tests a different claim. Combining them into one win rate would hide the difference between a better point and a stronger proof.

## 300 linear, integer and convex quadratic models

The [generator](../../tools/rsi/validation_scale.py) uses 12 seeds per size (701–712). Fractional knapsack and ring LPs span 8–1,024 variables, binary knapsacks 4–64 and diagonal convex QPs 2–8. Independent reference values come from profit densities, weighted edge inequalities, dynamic programming and constructed stationary solutions with a binding constraint, respectively.

For continuous LPs, we set Dantzig's pivot rule on the original, v3 and v4 lab builds. Other models use each version's normal dispatch. Each runs three times per problem in rotating order, giving 2,700 attempts. The solver gets 500 ms including process startup. Verification gets a separate 1,000 ms. A problem counts as proved only if all three runs certify the reference optimum. Common-case latency takes the median of per-model median solve times where all three builds meet that standard. PAR-2 averages every attempt, charging 1,000 ms for each attempt without a verified optimum.

We ran the 2,700-attempt sweep twice with the same executables, models and order on one Apple M2 Pro. Both sweeps produced the same 300 distinct checked certificates. The first sweep includes first-launch overhead. We kept all four timeouts, including a timeout on an original 1,024-variable ring solve that gave v4 its one extra proof. The repeat had no timeouts.

| Outcome | Original | v3 | v4 |
| --- | ---: | ---: | ---: |
| Proved in all three runs, first sweep | 289/300 | 288/300 | 290/300 |
| Proved in all three runs, repeat | 290/300 | 290/300 | 290/300 |
| Mean PAR-2, first sweep (ms) | 65.46 | 63.97 | 61.38 |
| Mean PAR-2, repeat (ms) | 63.78 | 62.20 | 61.13 |

Against the original, v4 reduced mean PAR-2 by **6.24%** (95% interval 3.01–10.76%) and **4.15%** (1.74–7.90%). We resample 12 paired models with replacement within each of 25 family and size combinations, keeping all three repeats together. Each sweep uses 10,000 draws. These intervals describe model sampling on this machine. They do not measure variation across hardware. The earlier 55% saving used a different metric on 45 other problems. The repeat gives no evidence of a higher proof count.

v4 proved all 12 instances of each 1,024-variable LP family in both sweeps. These are sparse, highly structured problems. At 64 variables each version proved just **2 of 12** binary knapsacks. All ten other cases have feasible witnesses, but no checked proof of optimality. A single variable limit cannot describe this difference.

[Repeat attempts](scale-repeat.csv) · [Repeat summaries](scale-repeat-summary.csv) · [Paired intervals](scale-intervals.json)

[Attempts](scale.csv) · [Size summaries](scale-summary.csv) · [Build metadata](scale.json) · [Proof archive](scale-proofs.jsonl.gz)

## 168 bounded nonconvex polynomials

The [generator](../../tools/rsi/validation_poly.py) checks for overlap with the previous 29 cases. Six seeds per dimension from 2 to 8 cover multiaffine functions, shifted and coupled wells, and ellipsoid constraints. Vertex enumeration, sums of squares or a tight quadratic inequality supply exact references outside search. Both v4 and the specialist get 10 seconds per search.

The specialist matched all 168 reference values, up from 60. **Optimality proofs rose from 4 to 91**. All 42 coupled wells still have open bounds. Counting a weaker point or bound as a loss gives 160 wins, 4 ties and 4 losses. On `multiaffine-3-800300` both found −54, but the specialist's lower bound fell to −70 from just below −54. The specialist fails a zero-regression rule. These small structured continuous models leave general mixed-integer nonlinear performance open.

[Per-model scores](poly.csv) · [Specialist witnesses and v4 outcomes](poly-evidence.json)

## 432 PSPLIB J30 schedules

We excluded the first replicate used in development from each of 48 groups. Replicates 2–10 share one paired seed per instance. The [runner](../../tools/rsi/validation_schedule.py) checks every schedule and records the best at 1, 4, 16 and 64 constructions along the same run. Construction counts are equal. CPU costs may differ.

At 64 constructions, large neighborhood search (LNS) beat random restarts 142 times, tied 261 and lost 29. Mean excess makespan over the published optimum fell from 2.965% to 1.695%. The paired improvement was **1.271 percentage points** (95% interval 0.835–1.746). LNS matched 282 published optima and independently closed 264 bounds. Restarts matched 250 and closed 237. On `j301_5`, restarts reached 39 and LNS stopped at 40.

[Schedules](schedule.csv) · [Budget summaries](schedule-summary.csv) · [PSPLIB sources and hashes](schedule.json)

## 600 COCO BBOB problems

The [runner](../../tools/rsi/validation_bbob.py) covers 24 functions, instances 2–6 and dimensions 2, 3, 5, 10 and 20. Seeds 101, 211 and 307 give 1,800 paired trials. Each method spends 100 × dimension calls in [−5, 5] per coordinate. We compare final objectives strictly within each trial and re-evaluate all 5,400 saved points on fresh instances.

| Comparison | Wins | Ties | Losses | Win rate and 95% interval |
| --- | ---: | ---: | ---: | ---: |
| Diagonal CMA-ES vs uniform sampling | 1,669 | 0 | 131 | 92.7% (87.9–96.4%) |
| Differential evolution (DE) vs uniform sampling | 1,597 | 10 | 193 | 88.7% (82.6–93.9%) |
| Diagonal CMA-ES vs DE | 1,464 | 1 | 335 | 81.3% (74.5–87.0%) |

CMA-ES lost more often than it won against DE on F11 and F23. The fixed-box trial measures numerical quality. It provides neither optimality certificates nor an official COCO ranking.

[Objectives and points](bbob.csv) · [Dimension and function summaries](bbob-summary.json)

## Interpreting uncertainty

The scheduling and black-box interval estimates use 10,000 paired bootstrap draws, resampling whole J30 groups or entire BBOB functions. They describe sensitivity to the composition of these panels. Dimensions, budgets and seeds share observations. The intervals are pointwise. Once inspected, these panels become regression tests. Further tuning needs fresh validation before making new claims.

## Reproduce the results

Run from the repository root with Python 3.10 or later. These quick checks rebuild the scale table and proof hashes, verify polynomial witnesses, audit the BBOB table and verify saved schedules. The last command needs cached PSPLIB files in `artifacts/rsi/tracks-schedule`. Add `--fetch` on first use to download the two hash-pinned files.

```sh
python3 tools/rsi/validation_scale_audit.py
python3 tools/rsi/validation_poly.py --check
python3 tools/rsi/validation_bbob.py --audit
python3 tools/rsi/validation_schedule.py --audit
```

For mathematical replay of the scale proofs, v4 regeneration and fresh schedule and BBOB searches, use Git, stable Rust and an unused build directory. Initial setup requires network access.

```sh
python3 -m venv artifacts/rsi/validation-env
. artifacts/rsi/validation-env/bin/activate
python3 -m pip install numpy==2.2.6 scipy==1.15.3 coco-experiment==2.8.2
cargo fetch --locked
build=artifacts/rsi/validation-build
python3 tools/rsi/build_search.py --version v4 --with-defaults --output "$build"
python3 tools/rsi/validation_scale_audit.py --checker "$build/oa-check-all"
python3 tools/rsi/validation_poly.py --check --build "$build"
python3 tools/rsi/validation_schedule.py --fetch --check
python3 tools/rsi/validation_bbob.py --verify-points
python3 tools/rsi/validation_bbob.py --check
```

To repeat both polynomial searches and collect new scale timings, continue in the same shell with a fresh output directory. Timing and floating-point trajectories can vary by platform.

```sh
out=artifacts/rsi/validation-replay
python3 tools/rsi/validation_poly.py --build "$build" --output "$out/poly"
diff -u docs/rsi-validation/poly.csv "$out/poly/poly.csv"
python3 tools/rsi/validation_scale.py --build "$build" --output "$out/scale"
python3 tools/rsi/validation_scale.py --build "$build" --output "$out/repeat"
python3 tools/rsi/validation_scale_audit.py --directory "$out/scale" --pack --checker "$build/oa-check-all" --repeat "$out/repeat"
```

The two sweeps share one proof archive. If a different host reaches different solutions or timeouts change the set of proofs, the merge refuses to combine them. In that case run the audit with `--pack` on each fresh run separately. The archive alone cannot reproduce elapsed time.
