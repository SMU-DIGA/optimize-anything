# RSI final evaluation

[简体中文](README.zh-CN.md) · [Protocol](protocol.json) · [Runner](../../../tools/benchmarks/final_eval.py) · [Live progress](https://smu-diga.github.io/optimize-anything/progress.html#final-eval)

**Use samples to develop a method. Run every problem in the relevant track to report its performance.** The 12 cases from v55 help explain knapsack pruning. A knapsack result requires all 325 instances. A general mixed-integer programming result requires the separate 240-model MIPLIB benchmark. Claims covering several tracks require all of them. A solver-wide assessment requires all 12 tracks, with results broken down by suite.

The project froze `rsi-final-3` on 17 December 2026. We selected 20 public suites for the problem types we study and **verified inputs for all 15,885 named tasks**. Netlib LP and MIPLIB have complete results. The other 10 tracks await evaluation. The benchmark maintainers have assigned us no official ranking.

All three versions share the same rosters. In the second version each track names the public ranking it relates to, three ranking-style measures are reported and a stopped HiGHS run keeps the plans it reported before its deadline. The third version raises the limit for final reports from 10 to 30 seconds, and the OA CLI gains `--time-limit` for it. The 10-second runs stay published for comparisons between versions, with unchanged trial records.

## Tracks and fixed denominators

| Track | Full scope and provenance | Tasks | Roster |
|---|---|---:|---|
| `lp` | [Netlib LP summary table](https://netlib.org/lp/data/readme) | 98 | [linear.csv](linear.csv) |
| `milp` | [MIPLIB 2017 Benchmark v2](https://miplib.zib.de/download.html) | 240 | [linear.csv](linear.csv) |
| `knapsack` | [OR-Library multidimensional knapsack](or.md), 270 + 7 + 48 | 325 | [or.csv](or.csv) |
| `assignment` | [OR-Library generalized assignment](or.md), 60 + 24 | 84 | [or.csv](or.csv) |
| `facility` | [OR-Library capacitated warehouse location](or.md) | 49 | [or.csv](or.csv) |
| `set-cover` | [OR-Library set covering and rail](or.md), 80 + 7 | 87 | [or.csv](or.csv) |
| `convex-qp` | [Maros–Mészáros convex QP](qp.md) | 138 | [qp.csv](qp.csv) |
| `qplib` | [All QPLIB models](qp.md), including integer and maximization models | 453 | [qp.csv](qp.csv) |
| `tsp` | [TSPLIB95 symmetric TSP](routes.md) | 111 | [routes.csv](routes.csv) |
| `cvrp` | [CVRPLIB X and XML100](routes.md), 100 + 10,000 | 10,100 | [routes.csv](routes.csv) |
| `scheduling` | [PSPLIB single mode](routes.md), J30/J60/J90 at 480 each and J120 at 600 | 2,040 | [schedule.csv](schedule.csv) |
| `bbob` | [Default noiseless COCO BBOB](https://coco-platform.org/testsuites/bbob/overview.html) | 2,160 | [bbob.csv](bbob.csv) |

Completeness applies to the versions and sets listed here. [MIPLIB](https://miplib.zib.de/) designates 240 models for comparisons and maintains a separate 1,065-model Collection. General nonlinear programming, asymmetric tours and multimode scheduling remain outside the standard. Earlier MINLPLib and CUTEst samples remain development experiments. Listed aliases such as HS268 and S268 stay in the denominator. Some public models have been used during development. Full coverage alone cannot rule out overfitting. For a generalization claim, also freeze a separate unseen set, disclose prior exposure and distinguish those results from the full benchmark.

The [linear importer](../../../tools/benchmarks/final_linear.py) checks the Netlib roster against 91 COIN-OR and seven RAL originals from pinned mirrors. The [MIPLIB v38 solution file](https://miplib.zib.de/download.html) provides 232 optima, seven infeasibility labels and one feasible incumbent for this benchmark. Each roster records input length, SHA-256, provenance, objective sense and reference type. Fetch source data locally under the providers' terms. BBOB uses COCO 2.8.2, 24 functions, dimensions 2/3/5/10/20/40 and instances 1–5 and 71–80. Each digest identifies the generator descriptor. Verification instantiates the native objective and evaluates it at zero. Seeds and repeats never increase the problem count.

## Relation to public rankings

Public rankings specify the time limit, thread count, machine and scoring measure. OA uses 28.7 seconds for search and reserves 1.3 seconds for exit in the 30-second tier. The `leaderboard` field for each track in the [protocol](protocol.json) lists the related rankings and differences.

| Track | Related ranking | Instances | Main difference |
|---|---|---|---|
| `lp` | [Mittelmann LPopt](https://plato.asu.edu/ftp/lpopt.html) | Different | The ranking uses 65 larger models with a 15,000 s limit. Netlib only checks correctness |
| `milp` | [Mittelmann MILP](https://plato.asu.edu/ftp/milp.html) | Same | The ranking allows 2 hours on 12 threads and ranks by shifted geometric mean time and solved counts |
| `knapsack`, `assignment`, `facility`, `set-cover` | None | — | OR-Library has no maintained ranking |
| `convex-qp` | [Mittelmann convex QP](https://plato.asu.edu/bench.html) | Partial | Overlap with the ranking's instances is unchecked |
| `qplib` | [Mittelmann QPLIB tables](https://plato.asu.edu/bench.html) | Partial | The ranking has separate tables for QUBO, binary, discrete, continuous non-convex and convex models. This track reports the four `classes` in the protocol separately |
| `tsp` | [Mittelmann TSPLIB](https://plato.asu.edu/bench.html) | Partial | The ranking compares Concorde, Hexaly and LKH. Report the distance from each published optimum |
| `cvrp` | [CVRPLIB best known solutions](https://galgos.inf.puc-rio.br/cvrplib/en/instances) | Partial | Report the distance from each best known cost. Larger sets are outside this track |
| `scheduling` | [PSPLIB best known makespans](https://www.om-db.wi.tum.de/psplib/) | Partial | Published comparisons stop after 1,000, 5,000 or 50,000 schedules, without a time limit |
| `bbob` | [COCO data archive](https://coco-platform.org/) | Partial | COCO measures evaluations until each target is hit and sets no budget |

Rankings outside the standard include Mittelmann's LPfeas and network LP, MILP feasibility, infeasibility detection and pathological cases, SOCP, SDP and MISOCP, AMPL-NLP, MINLP, MPEC and ATSP.

**Counts under a short limit show early progress only. They are not comparable with figures in any ranking.** In the Mittelmann MILP table of 20 November 2026, HiGHS 1.16.0 solved 185/240 within 2 hours. Under this protocol HiGHS 1.10.0 reported 19/240 optima within 10 seconds and 37/240 within 30 seconds.

## Scoring

1. Specify the tracks and measures before development. Freeze the candidate, baseline, configuration and budgets before evaluation. Changes to the algorithm, defaults or tuning require another complete run of each affected track. Version new rosters separately and rerun both sides on the same inventory.
2. Each engine gets two cold starts per problem in alternating order, one thread and 30 seconds of wall time per attempt. A complete two-engine campaign has 63,540 launches. Keep timeouts, rejected inputs, format, size and license limits, missing claims and errors. Missing, duplicate or substituted tasks invalidate the run. Keep unmeasured results distinct from failures.
3. MPS models minimize. Use the worse objective and the weaker lower bound only if available in both trials. Compute the relative gap as `max(0, U-L)/max(1, |U|)`. Report feasible points, bounds, gaps within 1%, optimality, infeasibility and unresolved cases separately. Both trials must establish a terminal result for it to count. In capped time, charge the actual duration for an optimal or infeasible attempt and the limit for every other outcome. Show each suite's denominator. Never pool tracks into a ranking.
4. The [collector](../../../tools/benchmarks/final_runner.py) uses two concurrent queues. Timing covers process launch through exit, including reading, internal checks and export. Standalone HiGHS 1.10.0 reserves 0.25 seconds inside the same deadline for exit. Neutral filenames preserve the original bytes, including any embedded names. The solvers receive no roster references. OA uses HiGHS for numerical proposals. A separate process verifies the exported certificates and the [reporter](../../../tools/benchmarks/final_report.py) replays them against the original models outside the clock. Standalone HiGHS reports numerical statuses. A reference match cannot prove optimality. Investigate conflicting conclusions. HiGHS only tests its time limit between phases. When the collector stops an overdue run, it keeps the last plan and bound that HiGHS reported before its own deadline, with status `checkpoint`. The attempt stays unresolved and is charged the limit. Journals with schema `oa-final-mps-1` predate this change, so their stopped runs kept no plan.
5. The first six tracks have this paired MPS runner. The remaining six support [task export and coverage checks](coverage.md) and require dedicated solver adapters and independent result validation before publication. BBOB permits 100 × dimension objective calls per attempt. Report final target hits separately. Task generation, parsing and coverage checks alone provide no solver scores. Comparisons with other engines including COPT require the same coverage and independent evidence.
6. Three further measures are computed after the run from the same trial records. **Distance from the reference** is `(U-R)/max(1, |R|)`, where U is the worse objective of the two trials and R is the value in the roster. It does not use the solver's own bound. Count the models within 1% and within 10%, out of all models with a listed value. **Shifted geometric mean time** uses a 10-second shift as in the Mittelmann tables. Each model is charged the mean of its two attempts, and an unresolved attempt costs the limit. **Finished by deadline** counts the models resolved in both trials within 0.1, 1, 10 and 30 seconds. Read the growth per step as the trend beyond the limit. Also compare the worse objectives of both engines per model. A relative difference within `1e-6` is a tie. One-sided and missing plans are counted apart.
7. There are two time tiers, reported apart. The 30-second standard tier is the basis for final reports and the default of `run`. The 10-second quick tier is the built-in limit of the OA CLI. Select it with `--tier quick` for development and for comparisons with the archived v55 to v57 runs. In the standard tier the collector passes `--time-limit 30` to OA. The OA search schedule is written for 10 seconds. A longer limit stretches every stage allowance in proportion and keeps the 1.3-second exit reserve. The 30-second v57 runs remain the historical baseline. With longer limits, v58 integer search increases subprocess budgets and LP call limits and uses spare time for randomized rounding. Full MIPLIB evaluation of v58 is incomplete. The v59 and v60 evaluations cover continuous LP only.

## Full MIPLIB comparison

**[RSI v61 · Integer packing and sparse MILP](../../rsi-v61/README.md)** · Accepted against v57 on all 240 MIPLIB models under the [server protocol](../server/README.md), with 30 seconds per run and three runs each. Verified feasible solutions rose from 110 to 128, finite bounds from 172 to 205 and proved optima from 14 to 20, with no claim lost. HiGHS reported 159, 203 and 32. The 30-second v57 results below come from the earlier PC and are not comparable with that session.

**30 seconds · the v57 search** · All 240 MIPLIB 2017 Benchmark v2 models, run with `--time-limit 30`. OA found feasible points twice on **112** models and proved **14** optima. Standalone HiGHS reached **165** and **37** in the same run. All 352 OA certificates passed replay from the original files.

| Holds in both attempts, of 240 | OA 10 s | OA 30 s | HiGHS 10 s | HiGHS 30 s |
| --- | ---: | ---: | ---: | ---: |
| Feasible point | 104 | 112 | 124 | 165 |
| Within 1% of the reference | 31 | 35 | 47 | 77 |
| Within 10% of the reference | 55 | 62 | 81 | 119 |
| Proved optimal | 14 | 14 | 19 | 37 |
| Unresolved | 224 | 224 | 220 | 202 |

Going from 10 to 30 seconds helps HiGHS far more than OA. OA gains feasible points on 8 models and no optima. HiGHS gains feasible points on 41 models and optima on 18. Of the 176 models OA accepts, both attempts ended within 15 seconds on 135, and 119 of those stayed unresolved. These attempts stopped early on work limits and did not use the longer limit. Another 64 models never reached the search because of size limits or rejection.

On the 106 models where both found a plan, HiGHS costs less on 72, OA on 14 and 20 tie. Only HiGHS has a plan on 59 models and only OA on 6. The shifted geometric mean time is 26.93 s for OA and 25.80 s for HiGHS.

The two HiGHS columns differ for two reasons. The 30-second run uses the second collector, which kept the plans of 26 stopped attempts on 16 models. Of the 41 models where HiGHS became feasible, 12 count because of such plans. Another 64 attempts on 35 models were stopped before reporting a plan. Six of those models had a bound at 10 seconds and keep none here.

The OA executable is the v57 source plus the `--time-limit` option, with SHA-256 `44e11de81ed8d324…`. Without the option it gave the same status and objective as the v57 release on the 4 models we spot-checked.

30 seconds · [CSV](miplib-v57-30s.csv) · [JSON](miplib-v57-30s.json) · [960 launches](miplib-v57-30s.jsonl.xz)

**10 seconds · [v57 · Matching inside a larger MIP](../../rsi-v57/README.md)** · On all 240 MIPLIB 2017 Benchmark v2 models the default CLI found feasible points twice on 104 models and proved 14 optima. The packaged v56 rerun reached 95 and 13. Standalone HiGHS reached 124 and 19 alongside v57.

A reference objective is listed for 233 models. Within 1% of it, v57 has 31 plans and HiGHS 47. Within 10%, they have 55 and 81. On the 90 models where both found a plan, HiGHS costs less on 58, OA on 17 and 15 tie. The shifted geometric mean time is 9.31 s for OA and 9.38 s for HiGHS, both close to the 10-second limit. In this run 109 HiGHS attempts on 58 models were stopped without keeping a plan. The 30-second run above keeps them.

10 seconds · v57 · [CSV](miplib-v57.csv) · [JSON](miplib-v57.json) · [960 launches](miplib-v57.jsonl.xz)

### Earlier runs

On all 240 models the default CLI found feasible solutions twice on 72 models in v55 and 96 in v56. Exact optima rose from 8 to 13. Standalone HiGHS reported 124 feasible solutions and 18 numerical optima alongside v56. Across 1,920 launches, all 532 OA certificates passed replay on the originals. [Methods, regressions and reproduction](../../rsi-v56/README.md).

v55 · [CSV](miplib-v55.csv) · [JSON](miplib-v55.json) · [960 launches](miplib-v55.jsonl.xz)

v56 · [CSV](miplib-v56.csv) · [JSON](miplib-v56.json) · [960 launches](miplib-v56.jsonl.xz)

v56 packaged rerun on the same 240 models · [CSV](miplib-v56-package.csv) · [JSON](miplib-v56-package.json) · [960 launches](miplib-v56-package.jsonl.xz)

## Full Netlib runs

v60 · 30 seconds · [Per model](netlib-v60-30s.csv) · [Environment and counts](netlib-v60-30s.json) · [392 attempts with certificates](netlib-v60-30s.jsonl.xz) · [Independent replay and changes](../../rsi-v60/README.md)

**v60 proved 96 of 98 models optimal twice.** All 93 prior proofs held, with new ones on `pilot`, `qap12` and `qap15`. All 98 had feasible solutions and finite bounds. All 196 certificates passed independent replay. The positive gaps on `maros-r7` and `pilot87` are both below 0.000001%.

Standalone HiGHS reported 96 numerical optima. The 94 shared optima agree within relative tolerance `1e-6`. HiGHS timed out on all four QAP attempts and reported numerical optima on the two models OA left open. OA finished 84 models twice within one second and HiGHS 93. Their shifted geometric means were 0.812 and 0.489 seconds. [Changes from v59](../../rsi-v60/summary.json)

v59 · 30 seconds · [Per model](netlib-v59-30s.csv) · [Environment and counts](netlib-v59-30s.json) · [392 attempts with certificates](netlib-v59-30s.jsonl.xz) · [Independent replay and changes](../../rsi-v59/README.md)

**OA returned feasible points and finite bounds twice on 98/98 models.** All 91 previous optimality proofs survived. The new proofs on `dfl001` and `stocfor3` bring the count to 93. Three more models have certified gaps below 0.002%. Both `qap12` and `qap15` have 100% gaps. Standalone HiGHS reported numerical optima twice on 96 models and timed out on all four attempts on those two QAPs. Objectives agreed to relative tolerance `1e-6` on the 93 shared optima. All 196 v59 certificates passed independent replay.

Shifted geometric mean time was 1.228 s for OA and 0.491 s for HiGHS. Both attempts finished within one second on 78 and 93 models respectively. The corresponding v57 count was 83. See the [model-by-model changes](../../rsi-v59/summary.json).

v57 · 30 seconds · [Per model](netlib-v57-30s.csv) · [Environment and counts](netlib-v57-30s.json) · [392 attempts with certificates](netlib-v57-30s.jsonl.xz)

We used the v57 search with `--time-limit 30`. OA proved **91/98** optima on both attempts. All 182 optimality certificates and two bound-only certificates passed replay. It made no claim on dfl001, maros-r7, pilot, pilot87, qap12 and stocfor3 in either attempt, and gave only a lower bound on qap15. Standalone HiGHS reported numerical optima on **96/98** twice, timing out twice on qap12 and qap15. Objectives agreed within relative tolerance `1e-6` on the 91 shared optima. Both solvers resolved as many models as at 10 seconds. The shifted geometric mean time is 1.44 s for OA and 0.48 s for HiGHS, with unresolved attempts charged 30 seconds. Within 1 second, 83 and 93 models were proved optimal in both attempts. We did not run COPT.

10-second pilot · [Per model](netlib.csv) · [Environment and counts](netlib.json) · [392 attempts with certificates](netlib.jsonl.xz)

We used the v55 Release CLI with default settings. OA proved **91/98** optima on both attempts. All 182 certificates passed replay. Five models had no claim and two were rejected. Standalone HiGHS reported numerical optima on **96/98** twice, timing out twice on qap12 and qap15. Objectives agreed within relative tolerance `1e-6` on the 91 shared optima. We did not run COPT. This pilot tests the procedure on linear programs only. The shifted geometric mean time is 0.92 s for OA and 0.34 s for HiGHS. Within 1 second, 80 and 93 models were proved optimal in both attempts.

Netlib's `rounded_optimum` uses the historical primary table. Discrepancies may exceed rounding error. STANDGUB has no reference. Both attempts met `|v-r|/max(1,|r|) ≤ 1e-6` for 82/90 comparable OA optima and 84/95 comparable HiGHS optima. Both differed from the historical values on 80bau3b, e226, ganges, greenbea, greenbeb, nesm, pilot.we and scrs8. HiGHS also differed on pilot, pilot87 and stocfor3. We retained the original values and flagged these rows as `differs`. The [Netlib notes](https://netlib.org/lp/data/readme) discuss alternative solver outputs and objective constants.

**Corrected references.** Seventeen listed values are wrong: 11 of Netlib, three of Maros–Mészáros, two of QPLIB and one of TSPLIB. [corrections.csv](corrections.csv) gives the listed value, the corrected one, the reason and the evidence for each. The rosters and every report published so far keep the listed values, so their tables stay reproducible. Reports made from now on compare with the corrected ones. None of the corrections concerns MIPLIB.

## Reproduce from the repository root

Use Python 3.10 or later. The first command checks the committed rosters, protocol, archive digest and reconstructed tables offline. Full preparation needs NumPy, COCO and bsdtar for XML100 (system tar on macOS or libarchive-tools on Linux). The inputs total 10,043,880,475 bytes including descriptors. Allow additional space for compressed sources, exports and journals.

```sh
python3 -S -m tools.benchmarks.final_eval check
python3 -m venv artifacts/final-env
artifacts/final-env/bin/python -m pip install numpy==2.2.6 coco-experiment==2.8.2 highspy==1.10.0
artifacts/final-env/bin/python -m tools.benchmarks.final_eval prepare
artifacts/final-env/bin/python -m tools.benchmarks.final_eval verify
```

To prepare and verify one track, add a selector such as `--track lp` to both commands. Replay the published proofs against the originals or start a new paired run as follows. Use a fresh output directory. Add `--adaptive` to run for the optional integer search. `run` uses the 30-second standard tier by default. Add `--tier quick` for the 10-second tier. Preserve trials.jsonl.gz, results.csv and summary.json.

```sh
cargo build --release --locked -p optimize-cli --bin optimize-anything
python3 -S -m tools.benchmarks.final_eval replay --track lp --journal docs/benchmarks/final/netlib.jsonl.xz --checker target/release/optimize-anything
python3 -S -m tools.benchmarks.final_eval run --track lp --binary target/release/optimize-anything --python artifacts/final-env/bin/python --output artifacts/final-eval/lp-new
```
