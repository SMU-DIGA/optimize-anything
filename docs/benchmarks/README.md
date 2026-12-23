# Public benchmarks for RSI

**English** · [简体中文](README.zh-CN.md) · [Results by model](results.csv) · [Summary](summary.json) · [Protocol](protocol.json) · [Roadmap](../plan.md)

**[RSI development set](feedback/README.md)** · Check three sizes across 12 areas. Compare CLI builds on 90 cases and research methods on 30 more. The original 38 cases remain available for quick checks.

**[RSI v61 · Integer packing and sparse MILP](../rsi-v61/README.md)** · Accepted against v57 on all 240 MIPLIB models under the [server protocol](server/README.md), with 30 seconds per run and three runs each. Verified feasible solutions rose from 110 to 128, finite bounds from 172 to 205 and proved optima from 14 to 20, with no claim lost. HiGHS reported 159, 203 and 32.

**[RSI v60 · Linear programming](../rsi-v60/README.md)** · On the full Netlib LP track, exact optima within 30 seconds rose from 93 to 96 of 98. The additions are `pilot`, `qap12` and `qap15`. Both remaining gaps are below 0.000001%. The count proved twice within one second rose from 78 to 84.

**[RSI v59 · Linear programming](../rsi-v59/README.md)** · All 98 Netlib models had verified plans and bounds in both runs. At 30 seconds, exact optima rose from 91 in v57 to 93 and 96 models had a certified gap at most 1%. The count proved twice within one second fell from 83 to 78.

**[RSI final evaluation](final/README.md)** · 12 tracks, 20 suites and 15,885 problems. Final reports must cover the entire relevant track, including timeouts and unsupported inputs. The samples below are for development only.

We use public benchmarks to test whether an improvement transfers to unfamiliar models. This review covers linear and mixed-integer programming, convex quadratic programming and continuous nonconvex quadratic optimization. We report coverage, solution quality and proof strength for each family separately.

**15 December 2026 · Retrospective.** We froze four public collections, then reran archived RSI versions on the linear models in scope. The clearest gain holds outside the original LP evaluation. On 71 additional Netlib problems, v9 proved 23 optima and v6 proved 9. On seven additional MIPLIB problems within the reader limits, neither integer method produced a verified solution. We have no performance evidence on the new quadratic models.

This experiment measures the research code. The released CLI has different limits. We did not run other solvers here. The earlier [COPT and HiGHS comparison](../rsi-v10/bounds.csv) covers six previously used integer models. These results establish neither a leaderboard position nor commercial parity.

**Follow-up.** [Rounds 11 and 12](../rsi-v12/README.md) evaluated 28 MIPLIB models under a separate protocol. v12 returned verified solutions on six of the seven additional models discussed here, and on six of 11 held-out models. The counts below describe the earlier experiment.

## What was tested?

The four catalogs contain 578 entries. We had used 45 before, including a duplicate under a different name. Of 533 additional entries, 78 were timed and 455 exceeded the size screens. The full experiment timed 111 models, including 33 regressions. We keep a separate denominator for each family.

| Collection and manifest | Entries | Prior | New | New timed | Variables | Structural rows |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [Netlib LP](lp.csv) | 98 | 27 | 71 | 71 | 32–22,275 | 24–16,675 |
| [MIPLIB 2017 Benchmark v2](mip.csv) | 240 | 6 | 234 | 7 | 30–1,429,098 | 4–2,897,380 |
| [Maros–Mészáros convex QP](convex.csv) | 138 | 12 | 126 | 0 | 2–93,263 | 1–186,531 |
| [QPLIB continuous nonconvex QP/QCQP](nonconvex.csv) | 102 | 0 | 102 | 0 | 17–200,008 | 1–140,000 |

`prior` tracks previous use recorded in the [LP](../rsi-v6/protocol.json), [MIP](../rsi-v10/protocol.json) and [QP](../../tools/rsi/track_sources.json) manifests. `fresh` means outside those recorded panels when this comparison began. Public instances can be related, known to developers or present in training corpora. This split cannot establish independence by application family. All 111 timed cases are now exposed for future work.

### What passed twice?

| Group | Attempted / group | Versions | Checked points | Certified intervals including optima | Exact optima |
| --- | ---: | --- | ---: | ---: | ---: |
| New LP | 71 / 71 | v6 → v9 | 9 → 23 | 9 → 23 | 9 → 23 |
| Prior LP | 27 / 27 | v6 → v9 | 18 → 27 | 18 → 27 | 18 → 27 |
| New MIP | 7 / 234 | v8 → v10 | 0 → 0 | 0 → 0 | 0 → 0 |
| Prior MIP | 6 / 6 | v8 → v10 | 6 → 6 | 6 → 6 | 1 → 1 |

- **LP.** Across all 98, proofs rose from 27 to 50 with no lost proofs. On the 71 new cases, v9 returned 43 `import_error` statuses and hit five wall limits. v6 returned 61 `import_error` statuses and its worker exited on `etamacro`. The counts here are models. Each status occurred on both passes. Improvements include wider input support. No speedup follows from these counts.
- **MIP.** We scheduled all 13 models with at most 256 columns and 512 rows. The other 227 remain visible as `not_run`. Both versions returned `import_error` on all seven new attempts per pass. The [parser diagnostic](mip-diagnostics.csv) checks the original inputs separately. The legacy adapter exceeded its size cap on four, rejected exponent notation on two and rejected a record on `mad`. The newer reader accepted six. The worker can return an old error when later stages find no certified point. The logs do not identify which later stage failed. All seven exceed the v10 tree's 96-column cap.
- **Prior MIP.** v10 lowered four feasible costs and raised three lower bounds. Only `markshare_4_0` closed its gap. On `neos5` the checked cost stayed at 15 and the lower bound rose from 13 to 13.75. A better bound narrows the uncertainty even when the solution is unchanged.
- **Quadratic models.** We checked dimensions only. Of the 126 new convex QPs, 123 exceed eight variables and `DUALC2`, `DUALC5` and `DUALC8` exceed 64 structural rows. Variable bounds can add more rows. Every selected nonconvex model exceeds eight variables. Blank outcome fields mean unmeasured. These two collections cover quadratic models only.

### How many Netlib optima could each version prove within one second?

At one second, v9 proved **42 of 98** optima, compared with **25** for v6. On the 71 new problems alone, coverage rose from **7 to 15**.

| Netlib models | 0.1 s · v6 → v9 | 1 s · v6 → v9 | 10 s · v6 → v9 |
| --- | ---: | ---: | ---: |
| All 98 | 11 → 11 | 25 → 42 | 27 → 50 |
| 71 new | 0 → 0 | 7 → 15 | 9 → 23 |

![Netlib optima proved by both attempts at seven time cutoffs from 0.1 to 10 seconds](deadlines.svg)

We applied [seven cutoffs](deadlines.csv) to the original 10-second runs after the experiment. **Both attempts** had to finish within the cutoff and pass independent proof checks. The clock includes process startup and model parsing. External verification runs separately. Failures stay in the denominator. Broader input support contributed to the gain.

For a paired timing comparison, filter [the model results](results.csv) to LPs with `proved=1` for both engines, matching on `sha256`. On these 27 models the median of `median_ms` was 104.8 ms for v6 and 104.7 ms for v9. On the nine new ones it rose from 181.4 to 204.5 ms. These are medians of two runs per model. The curve above uses the slower run.

### Where does LP coverage drop?

![Exact optima by variable count, comparing v6 and v9 on 71 new Netlib models](coverage.svg)

On models with 1,025–2,048 variables, proofs went from 0/22 to 8/22. Neither version proved any of the 30 larger models. This breakdown was made after the run. Sizes, sparsity and application mix vary together, so it cannot identify a hard size limit.

### What the MILP fallback hid

In a **separate diagnostic after timing**, we ran the archived root LP routine alone on the seven additional MIPLIB inputs. [Five relaxations](mip-relaxations.csv) have [exact primal and dual certificates](mip-relaxations.jsonl). Each solution has between 11 and 114 fractional values in integer columns. A feasible integer point would also satisfy the relaxation, so its cost cannot be lower than the relaxation optimum. The fractional point itself is unusable as an integer solution. This is why the timed score remains 0/7.

The reader rejected `mad` for multiple `N` rows. The routine returned no root witness on `neos-3754480-nidda`. For `neos859080` the relaxation has optimum 1 even though the official index marks the integer problem infeasible. LP feasibility cannot settle integer feasibility. These diagnostics have no timing or peer comparison. To reproduce them independently, use `python3 tools/benchmarks/mip_relaxation.py --run artifacts/benchmarks/roots-01` after fetching the inputs.

### Do the objective values agree with the published tables?

This [post-run comparison](reference-check.json) uses the larger feasible cost across the two passes. We count numerical agreement if `abs(cost − reference) / max(1, abs(reference)) ≤ 1e-6`. This diagnostic threshold is separate from the absolute feasibility tolerance and has no effect on scores.

- Of the 50 Netlib models v9 proved, `STANDGUB` has no numeric entry in the summary. Of the other 49, 48 agree within that threshold. On `GANGES` our exact cost rounds to −109,585.73613. The [Netlib summary](https://netlib.org/lp/data/readme) lists −109,586.36356 and its notes list −109,585.73613 for a historical CPLEX run. We keep the main table discrepancy visible.
- On the six prior MIPLIB models with solutions, agreement with [v38 published optima](https://miplib.zib.de/download.html) rose from 2/6 to 4/6. Only 1/6 has a matching certified lower bound. On `pk1`, v10 reached the published cost of 11, while its certified lower bound remains 0. The other 234 models have no checked cost in this comparison.

## Sources and selection

- **LP.** We used every entry in the [Netlib problem summary table](https://netlib.org/lp/data/readme), excluding the separate Kennington collection. The [COIN-OR snapshot](https://github.com/coin-or-tools/Data-Netlib/tree/f1cc423067407d55d579c9c35fb01edf860dbc24) supplies 91 MPS files. The [RAL snapshot](https://github.com/ralna/netlib-lp/tree/1a17a6aa3ad2223f0e36c0d3dc4c5c8b73e4b97e) supplies the other seven as linear MPS sections with a SIF suffix. We kept their bytes. Counts exclude objective rows. `BOEING1` has 351 constraint rows plus the objective in the mirror, one more total row than the historical table. We use the actual input.
- **MIP.** We used the [complete benchmark set](https://miplib.zib.de/tag_benchmark.html), its [v2 roster and archive](https://miplib.zib.de/download.html) and the organizers' [selection](https://miplib.zib.de/Selection_Methodology.html). The optional v38 solution list marks 232 optima, seven infeasible cases and one best-known solution. One of the seven new attempts, `neos859080`, is listed as infeasible. An infeasibility claim needs its own certificate. This experiment awards no such credit.
- **Convex QP.** The [Maros–Mészáros collection](https://doi.org/10.1080/10556789908805768) is represented by this [pinned MAT conversion](https://github.com/qpsolvers/maros_meszaros_qpbenchmark/tree/afa738d9a66aca7f5ae223034c72f2e9c6866aff/data). The final identity block of the constraint matrix encodes variable bounds. We count those rows separately. In addition to the file hash we hash the payload after the 128-byte header. `HS268` and `S268` share one payload. We keep both entries in the prior group, giving 137 distinct payloads and 12 prior entries for 11 previously used files.
- **Nonconvex.** We filtered the [QPLIB listing](https://qplib.zib.de/instances.html) by continuous variables (`V=C`) and nonconvexity (`Cvx=−`) before applying size limits. Of 453 entries, 102 qualify, including six with linear constraints and 96 with quadratic constraints. We added dimensions, hashes and exposure flags. Source and classification by [Furini et al.](https://doi.org/10.1007/s12532-018-0147-4) under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). See the [format](https://qplib.zib.de/doc.html).

## How to read the evidence

[The protocol](protocol.json) pins the catalogs, archived solver sources, screen, schedule and rules. The [run manifest](run.json) records the runner and binary hashes and software versions. Each pair ran serially on the same machine with one solver thread, twice in opposite orders. Each of the 444 trials had a fresh process and a 10 s wall limit including startup and parsing. Workers had a 0.25 s reserve. Input staging and external replay were outside the limit. We supplied no reference objectives, warm starts or synthetic models.

The [trial journal](trials.jsonl.gz) binds input and [proof](proofs.jsonl.gz) hashes. We replayed all 178 submissions, comprising 61 distinct certificates. [All passed](checks.json). The exact checker verifies rational bounds and points on the parsed model. An independent HiGHS 1.10.0 reader checks the point on the original MPS with absolute tolerance `1e-6` for bounds, rows, integrality and objective consistency. HiGHS never solves here. Both parsers and the checker remain trusted software.

A point, bound or optimum counts only if both trials pass at that level. For minimization we retain the larger feasible cost and the smaller certified lower bound. Equal certified endpoints prove optimality. A reference match alone earns no proof. The [CSV](results.csv) has one row per model and version, or a single row for families screened only. Status pairs follow repeat order. Summary status counts are trials. Timing summaries cover attempts only. The reported median includes fast failures. PAR-2 charges 20 s per attempt without a verified optimum.

## Reproduce

From the repository root with Python 3.10 or later, verify the archive offline. CI performs this check. It validates hashes, the complete schedule, saved verdicts and regenerated tables. A mathematical replay needs the original inputs.

```sh
python3 -S tools/benchmarks/protocol.py --check
python3 -S tools/benchmarks/audit.py
python3 -S tools/benchmarks/mip_diagnostics.py --check
python3 -S tools/benchmarks/mip_relaxation.py --check
python3 -S tools/benchmarks/coverage.py --check
python3 -S tools/benchmarks/deadlines.py --check
python3 -S -m unittest discover -s tests/benchmarks -p 'test_*.py'
```

Run `python3 -S tools/benchmarks/deadlines.py` to regenerate the time-cutoff CSV and both charts from the archived runs.

Fetch missing inputs from their publishers into `artifacts/benchmarks`. Allow roughly 1.2 GiB of local cache plus temporary space. Original model collections stay out of Git. A changed upstream file fails the hash check. Use a Python environment with NumPy, SciPy for matrix dimensions and `highspy==1.10.0` for independent replay. All published certificates in this run use the Python checkers.

```sh
python3 -S tools/benchmarks/protocol.py --fetch
python3 -S tools/benchmarks/protocol.py --verify
python3 tools/benchmarks/convex.py --dimensions
python3 -S tools/benchmarks/mip_diagnostics.py --verify
python3 -S tools/benchmarks/mip_relaxation.py --verify
python3 tools/benchmarks/audit.py --full
# Optional post-run status comparison
python3 -S tools/benchmarks/mip.py --fetch --references
python3 -S tools/benchmarks/references.py --verify
```

For new timings, use a clean output directory on macOS or Linux with Git, stable Rust and NumPy. Rebuild the shared v5 fallback. Timing and timeouts can differ by machine. Supply the Rust checker for any fallback bundles in a new run.

```sh
python3 tools/rsi/build_search.py --version v5 --with-defaults --output artifacts/benchmarks/rebuild
python3 tools/benchmarks/run.py --build artifacts/benchmarks/rebuild --output artifacts/benchmarks/replay-01
python3 tools/benchmarks/audit.py --directory artifacts/benchmarks/replay-01 --full --checker artifacts/benchmarks/rebuild/oa-check-all --write
```

## Related experiments by application

Combinatorial studies use separate protocols. Their cases and timings are outside the 578 entries above.

- [Knapsack, assignment and traveling salesperson](../rsi-tracks/README.md) compare exact proofs with matches to published values.
- [Project scheduling](../rsi-validation/README.md) compares completion times under equal construction budgets and checks independent lower bounds.
- [Vehicle routing](cvrp/README.md) compares heuristic [quality and runtime](cvrp/coverage.svg) on CVRPLIB X. The [per-instance results](cvrp/results.csv) distinguish reference gaps from bounds on possible improvement.

## Rules for the next RSI comparison

1. Choose the public population before candidate development. Publish the source revision, hashes, exclusions, family-level splits, resource limits, acceptance criteria and checker version. Reserve previously untested families for evaluation. Keep all timed cases from this study for regression.
2. Use generated problems for debugging, adversarial certificate tests and controlled scaling curves. Report them separately. Run the frozen candidate once through the planned repetitions before studying any new failures. Label follow-ups separately.
3. Use the same input bytes, hardware, threads, time limit, stopping rules and solution checks for each peer. Publish unsupported cases, failures, regressions and time to a verified solution by size. Keep solver-reported status, checked feasibility, certified bounds, infeasibility proofs and exact optimality distinct. Nonconvex optima require global bounds.
4. Expand beyond these quadratic panels with separate conic and general nonlinear collections before drawing wider conclusions.
