# Solver experiments and candidate evaluation

**English** · [简体中文](rsi.md) · [Overview](../README.md) · [Interactive report](rsi.en.html) · [Development plan](plan.md)

Recursive self-improvement (RSI) is how we develop and test algorithms for linear, integer, convex, nonconvex, combinatorial and black-box optimization. We ask three questions about a proposed change. Does it find a better feasible solution? Does it prove a tighter bound? How much time does it take to get that evidence?

The runner measures a baseline, evaluates proposals on training cases and checks their evidence independently. It compares the training winner with the baseline on held-out cases and saves the results for review. An ordinary solve runs only the methods embedded in the executable and their dependencies.

**[RSI final evaluation](benchmarks/final/README.md)** · 12 tracks, 20 suites and 15,885 problems. Final reports must cover the entire relevant track, including timeouts and unsupported inputs. The earlier sample studies are development diagnostics.

**[RSI v61 · Integer packing and sparse MILP](rsi-v61/README.md)** · Accepted against v57 on all 240 MIPLIB models under the [server protocol](benchmarks/server/README.md), with 30 seconds per run and three runs each. Verified feasible solutions rose from 110 to 128, finite bounds from 172 to 205 and proved optima from 14 to 20, with no claim lost. HiGHS reported 159, 203 and 32.

**[RSI v60 · Linear programming](rsi-v60/README.md)** · On the full Netlib LP track, exact optima within 30 seconds rose from 93 to 96 of 98. The additions are `pilot`, `qap12` and `qap15`. Both remaining gaps are below 0.000001%. The count proved twice within one second rose from 78 to 84.

**[RSI v59 · Linear programming](rsi-v59/README.md)** · All 98 Netlib models had verified plans and bounds in both runs. At 30 seconds, exact optima rose from 91 in v57 to 93 and 96 models had a certified gap at most 1%. The count proved twice within one second fell from 83 to 78.

**[RSI v57 · Matching inside a larger MIP](rsi-v57/README.md)** · On all 240 MIPLIB models, verified feasible solutions rose from 95 to 104 and proved optima from 13 to 14 relative to the packaged v56 rerun. Paired HiGHS reported 124 feasible and 19 optimal.

**[RSI v56 · All 240 MIPLIB benchmarks](rsi-v56/README.md)** · With 10 seconds per attempt, the default CLI found verified feasible solutions twice on 96 models, up from 72. Exact optima rose from 8 to 13. Standalone HiGHS reported 124 feasible solutions and 18 numerical optima. Four new optima required exact-cover exclusion.

**[RSI v55 · Batch pruning for multidimensional knapsack](rsi-v55/README.md)** · On 12 new ten-resource knapsacks, v55 `--adaptive` earned the same profits as v54 and proved 12 optima, up from zero. Median time fell from 7.84 s to 0.78 s. HiGHS reported one numerical optimum under the same wall limit and three with ten full seconds of solver time. All three left six larger 250-item cases open. v43 remains the default.

**[RSI v54 · Exact profit bounds for multidimensional knapsack](rsi-v54/README.md)** · On 12 new knapsacks with 100 binary variables and 10 seconds per run, v54 `--adaptive` proved 6 optimal and HiGHS reported 4 numerical optima. Profit comparison gave 3 wins and 9 ties. v54 left all six ten-resource cases open. This test covers one family. v43 remains the default.

**[RSI v44–v53 · Adaptive search](rsi-v53/README.md)** · On 25 new OR-Library models, both v43 and optional `--adaptive` proved 19 optimal. HiGHS reported 22 numerical optima. Only two knapsack bounds improved. Neither version proved an optimum on 20 earlier MIPLIB cases. v43 remains the default.

**[RSI v43 · Verified branch-and-cut](rsi-v43/README.md)** · Both versions matched all 16 OR-Library reference costs. Exact optimality proofs rose from 1 to 15. HiGHS reported 16 numerical optima. On 20 earlier MIPLIB models, 5 bounds improved and no optimum was proved. Eligible MPS models use the tree by default. Use `--no-tree` to skip it.

**[RSI v42 · Certified flow bounds](rsi-v42/README.md)** · The default CLI tightened 14 bounds on 20 new synthetic models with unchanged costs. The median gap fell from 9.02% to 3.33%. OA proved one optimum and HiGHS reported 20. Two earlier MIPLIB problems cost more. Next, test shared cargo capacity bounds and search stability under fixed budgets.

**[RSI v41 · Joint decisions and quantities](rsi-v41/README.md)** · Try `--joint` on a blending model. On 20 new problems, OA matched 19 HiGHS costs and certified a gap of at most 1% on just one. The extra search saved no cost on this panel.

**[RSI v40 · From first plans to proofs](rsi-v40/README.md)** · Consistent solutions rose from 18/38 to 22/38 on earlier models and stayed at 19/20 on new synthetic applications.

**[RSI v24–v38 · Sparse MPS](rsi-v38/README.md)** · New integer bounds and infeasibility certificates are tested on the 38 models COPT ran. A separate test covers 31 larger MIPLIB models selected by size outside the previous 64-model panel.

## CLI integration

### Release build with selected methods from v6–v23

We verified the checksum of the macOS arm64 archive, installed it in a temporary directory and compared its executable with the v1–v5 CLI at `811530c`. Both used default budgets. These are regression checks on known inputs. Each research round below retains its own measurements.

| Test set | Previous CLI | Packaged CLI |
| --- | ---: | ---: |
| Generated sparse LPs with finite bounds, proven optimal | 12/30 | 30/30 |
| Generated MILPs, proven optimal | 40/80 | 80/80 |
| Generated knapsacks, proven optimal | 205/240 | 218/240 |
| TSPLIB tours, reference matches / proven optimal | Outside input limits | 33 / 15 of 40 |
| XML100 vehicle routes, reference matches / proven optimal | Unsupported | 21 / 0 of 54 |

[LP, MILP and routing results](rsi-history/native-release.csv) cover the finite sparse half of v9, the 60 v7 integer models, 20 additional v8 packing cases and 94 public routing problems. The integer search improved 31 objective values. Every TSPLIB tour and 48 XML100 solutions were within 1% of the reference. A reference match alone cannot prove optimality. The native search proved fewer tours than [v21](rsi-v21/README.md) did (15 vs 36). On XML100 the median certified gap divided by route cost was 11.55%, compared with 5.97% in [v23](rsi-v23/README.md). The implementations and budgets differ.

[Controls and knapsacks](rsi-history/native-controls.csv) used the same current `oa-check-all` for both versions. Both matched independent dynamic programming on all 240 knapsacks. The 22 remaining knapsacks now have certified gaps. On 45 controls, MARKSHARE1 improved from 104 to 35 and FLUGPL gained a checked solution of 1,201,500. The sum of per-model median times across six alternating pairs rose from 1.300 to 1.410 seconds, mostly on MARKSHARE1. Timing includes CLI startup and internal verification. External replay runs separately. Each other model ran once per supported build.

| Rounds | Selected methods in Rust |
| --- | --- |
| v6, v9, v15–v16 | After exact arithmetic reaches its limit, select a basis numerically, account for shifted and fixed columns, then fit rational values or perform sparse exact elimination. Verify primal and dual solutions in the original model. The root MILP relaxation can retry within the same pivot budget. |
| v7–v8, v10 | Improve feasible points with exchanges, flips, residual search and packing tables. A separate bounded check can exclude every strictly better residual or packing assignment. |
| v11–v14, v17–v19 | Recover bounds from row prices, parity and the objective lattice. Try low-conflict selections, partial fixing, LP reoptimization, a feasibility pump and a local neighborhood when applicable. |
| v20–v21 | Search symmetric tours with multiple starts and edge exchanges. Verify Held–Karp 1-tree bounds on both sides of edge splits. The full research branch-and-cut solver remains separate. |
| v22–v23 | Improve capacitated vehicle routes with penalties. Check load-flow prices and rounded capacity cuts. The native solver chooses prices without an external LP solver. |

See the [input limits and evidence rules](optimization-guarantees.en.md). To repeat the comparison, use a checkout containing `811530c` and Cargo's default target directories. Skip the fetch commands for cached panels. XML100 extraction uses `bsdtar`.

```sh
base=$(mktemp -d)
git archive 811530c | tar -x -C "$base"
(cd "$base" && cargo build --locked --release -p optimize-cli --bins)
cargo build --locked --release -p optimize-cli -p solver-lab --bins
python3 tools/rsi/public_benchmarks.py --fetch
python3 -S tools/rsi/tsp20/panel.py --fetch
python3 -S -m tools.rsi.cvrp22.panel --fetch
python3 -S tools/rsi/release_check.py --before "$base/target/release/oa" \
  --binary target/release/oa --output "$base/native-release.csv"
python3 -S tools/rsi/cli_check.py --before "$base/target/release/oa" \
  --after target/release/oa --checker target/release/oa-check-all \
  --output "$base/native-controls.csv"
```

### Earlier integration of v1–v5 at `811530c`

At this stage, `oa solve` adopted the first five Rust searches. They accelerate exact simplex pivots, reuse LP relaxations at integer nodes and try additional feasible points in integer and bounded polynomial search. For [eligible knapsacks](../crates/solver-mip/README.md), dynamic programming proposes a selection and the fractional relaxation supplies node bounds. Only the independent checker can certify the proof tree. That integration preserved the input limits, default budgets and certificate formats.

[Per-model results](rsi-history/cli-v5.csv) compare the previous CLI at `f4f2add` and the integrated build on one Mac. Both used the previous `oa-check-all` for external verification. Each time below includes CLI startup, solving and internal verification. External replay is separate.

| Panel | Previous CLI | Integrated CLI |
| --- | ---: | ---: |
| 45 controls, exact conclusions | 36 | 36 |
| 45 controls, sum of per-model median times across six pairs | 3.035 s | 1.403 s |
| 240 generated knapsacks, matches to independent dynamic programming | 210 | 240 |
| Same knapsacks, verified optima | 183 | 205 |

Four feasible objectives improved on the controls. STEIN27 fell from 19 to 18. Rosenbrock, Beale and Booth reached zero. All four retain feasibility claims only. At that stage FLUGPL had no claim. The other 40 results retained their guarantees and objectives. The 240 knapsacks include 60 regression cases and the 180 [v5 cases](rsi-v5/README.md). Each CLI ran once per knapsack, with 35 integrated results proving feasibility only. These are local integration checks on known inputs. The original multi-build experiment remains separate.

The [historical builder](../tools/rsi/build_search.py) reverses the integration and the five original patches inside a temporary source copy. It checks the baseline hashes before reapplying the requested stages. Historical “product” rows refer to the CLI used in that experiment.

## Measuring quality and time together

**At a fixed deadline**, count verified solutions and proofs over the whole test set. On [98 Netlib LPs](benchmarks/deadlines.svg), v6 and v9 both proved 11 optima within 100 ms. By one second the counts were 25 and 42. We applied these cutoffs to the slower of two archived runs and required both proofs to pass. External verification is timed separately.

**At the same proof standard**, compare the same models. On the 27 LPs both versions proved optimal in that experiment, median solve time was 104.8 ms for v6 and 104.7 ms for v9. On the nine shared new LPs it rose from 181.4 to 204.5 ms. The main gain was wider coverage.

The [round report](rsi.en.html#round-times) and [timing data](rsi-history/quality-time.csv) use a separate four-attempt design. For rounds 5–10, `proved` counts exact optima across the entire panel. `common` counts models where both methods proved optimality on every attempt. Only these models contribute to paired timings. In [peer comparisons](rsi.en.html#peer-times), we require checked feasible points from every solver. Peers report numerical status. Completion times alone cannot establish who first reached a common objective or gap.

- Add the solver and external check clocks **within each attempt**. The clocks cover the measured processes and, from v6, point checks and evidence handling where applicable. They exclude unmeasured preparation and scheduling.
- Take the median of four attempts per model, then the median and nearest-rank P90 across models. For fewer than ten models P90 is the slowest model. Older full-panel statistics and the v1–v4 fixed-set totals retain their original definitions.
- For new comparisons, fix time limits, tolerances, seeds and targets before selection. Record first feasibility, time to a specified gap, proof completion and independent acceptance. Keep missed targets in the denominator and report partial progress separately. For heuristics, distinguish distance to a reference from a certified gap.

**Planning each research round.** The [proposer](../tools/rsi/agent_propose.py) now targets a group of similar problems. Bundle complementary changes and predeclare the metric, the intended gain and the number of models that must improve repeatedly. The [v22–v23 protocol](rsi-v23/protocol.json) tests magnitude and breadth separately on old and new cases. The historical native runner and release checks below keep their original thresholds.

## Evidence by round and problem family

**[Rounds 22 and 23 · Vehicle routing](rsi-v23/README.md)** · On 100 X regression problems and 54 XML100 held-out problems, v22 cut median deviation from the reference to **1.14%** and **0.40%**. Holding those routes fixed, v23 reduced the median certified gap on X (18.77% → 7.03%) and XML100 (26.14% → 5.97%). Of 154 problems, 81 were within 1% of the reference, 2 were certified within 1% and 0 were proved optimal. [Time and quality](rsi-v23/curves.svg) · [PyVRP comparison](rsi-v23/peers.csv) · [Results](rsi-v23/results.csv).

**[Rounds 20 and 21 · TSP tours and optimality proofs](rsi-v21/README.md)** · On 40 symmetric TSPLIB instances, tours matching the published optimum rose from 7 to 31 to **39**. Independently proved optima rose from 0 to 7 to **36**, including 28 of 32 held-out instances. Cumulative medians were 134, 682 and 825 ms. [150-city tours](rsi-v21/tours.svg) · [Proofs and time](rsi-v21/curves.svg) · [Results](rsi-v21/results.csv).

**[Rounds 17–19 · Integer bounds and solutions](rsi-v19/README.md)** · **13 of 16** held-out models improved on all three runs. On the same 64 MIPLIB models, v14 to v19 raised the number with solutions from 45 to 47, those within 1% of the reference from 10 to 13 and proved optima from one to two. Median cumulative time rose from 1.295 to 1.990 seconds. [Quality and time](rsi-v19/curves.svg) · [Per-model results](rsi-v19/results.csv).

**[Rounds 15 and 16 · Sparse LPs](rsi-v16/README.md)** · v15 added four Netlib proofs and relied on 38 archived proofs. v16 proved **86 of 98** optima from scratch, including all 50 from v9. It proved 81 within one second on both runs. The panel consists entirely of regressions. [Deadlines](rsi-v16/curves.svg) · [Per-model results](rsi-v16/results.csv).

**[Rounds 13 and 14 · Better integer solutions](rsi-v14/README.md)** · On the same 21 regression models with solutions, median error against the reference optimum fell from 21.8% to 4.24% to 2.00%. Five of nine held-out models improved, all still more than 1% from the reference. Across all 42 models, median cumulative time rose from 435 to 842 ms with one proved optimum throughout. [Results](rsi-v14/results.csv) · [Quality and time](rsi-v14/curves.svg).

**[Rounds 11 and 12 · MIPLIB](rsi-v12/README.md)** · On 28 public models, v11 increased verified lower bounds from 6 to 28 and v12 increased feasible solutions from 6 to 21. Only one optimum is proved. On 11 held-out models, none of the six solutions reached the reference optimum. Median time including failures rose from 96 to 408 ms. [Results by size](rsi-v12/curves.svg) · [Costs and references](rsi-v12/reference.csv).

**[Public benchmark retrospective](benchmarks/README.md)** · We froze the populations before rerunning the archived methods. On previously unused models, v6 → v9 increased exact Netlib proofs from 9/71 to 23/71. Neither v8 nor v10 returned a checked point on the seven additional MIPLIB models attempted. [All 578 entries](benchmarks/results.csv) include size exclusions. Future comparisons use public benchmarks as primary evidence and keep generated tests separate.

**[Round 10 · Mixed-integer search](rsi-v10/README.md)** improved four public solutions, tightened three lower bounds and left five public optima unproved. Both versions proved 20/20 primary cases. The target of four extra proofs was missed. [Compare all six public models](rsi.en.html#round-10), [see the separate stress test](rsi-v10/stress/results.csv) or [replay a split tree](rsi-v10/example.lean).

**[Round 9 · Bounded linear programs](rsi-v9/README.md)** tested the LP path against v6. Exact proofs rose from 12 to 60 on 60 new models and from 18 to 27 on the 27 previous Netlib models. [Compare solver times](rsi.en.html#round-9), [inspect 912 trials](rsi-v9/trials.jsonl.gz) or [replay the bounded LP proof](rsi-v9/example.lean).

**[Round 8 · Integer packing](rsi-v8/README.md)** closed 11 additional gaps on 20 new problems. Ten of the eleven returned the same profit as v7. [Check the pruning rule](project/PackingV8.lean) or [inspect 448 trials](rsi-v8/trials.jsonl.gz).

**[Round 7 · Integer programming](rsi-v7/README.md)** tested six MIPLIB 2017 models and 60 generated cases. v7 proved one public optimum and 46 synthetic optima. [Compare the solution costs](rsi.en.html#round-7) or [check both ends of a nonzero gap](rsi-v7/example.lean).

**[Round 6 · Continuous LP](rsi-v6/README.md)** raised exact optima from 4 to 18 across 27 Netlib problems. On 17 additional cases, v6 proved eight against zero for v5. [Compare COPT and HiGHS](rsi.en.html#round-6), [inspect 976 trials](rsi-v6/trials.jsonl.gz) or [replay an LP certificate in Lean](rsi-v6/example.lean).

**[Round 5 · 0–1 knapsack](rsi-v5/README.md)** measures proof coverage on 180 new synthetic problems, separately from the 45 cases timed in rounds 1–4. On 36 new 64-item problems, v5 proved 23 optima against 17 for v4. [Compare scaling curves](rsi.en.html#round-5) or [replay a Lean proof](rsi-v5/example.lean).

**[Validation on 1,500 new problems](rsi-validation/README.md)** covers size sweeps, proof quality and losses on fresh instances. [Explore all 14 curves](rsi-validation/curves.svg).

**Earlier comparison.** [Five solver tracks](rsi-tracks/README.md) compare checked solutions, global bounds and optimality proofs separately. The 211 entries include the original 45 regression cases. Black-box methods use fixed evaluation budgets. See the [chart](rsi.en.html#tracks) and [per-case data](rsi-tracks/results.csv).

Combinatorial experiments span [TSP, assignment and knapsack](rsi-tracks/README.md), [project scheduling](rsi-validation/README.md) and [vehicle routing](benchmarks/cvrp/README.md). We check heuristic solutions for feasibility and cost. A [comparison with a reference](benchmarks/cvrp/results.csv) measures progress, while a verified bound can limit the remaining improvement even when the optimum is unknown.

[Run a small experiment](#run-a-small-experiment) · [Benchmarks](#benchmark-design) · [Selection rules](#how-a-candidate-qualifies) · [Results](#results-by-round) · [Reproduce the builds](#reproduce-the-fixed-candidates) · [Coding agents](#propose-new-changes) · [Release checks](#independent-release-checks)

## Run a small experiment

Use a recent stable Rust toolchain, Git and Python 3.11 or later from the repository root. The first Cargo build needs access to its dependencies. The built-in experiment requires no account, external models, Lean or public datasets.

```sh
cargo build --locked --release -j1 -p solver-lab --bins
python3 tools/rsi/run.py --output artifacts/rsi/first-run
```

Choose a fresh output directory for each invocation. The [runner](../tools/rsi/run.py) tries a single switch from Bland's pivot rule to Dantzig's, using three training cases, three holdout cases and one observation per measured case. This checks that the process works. Such a small run cannot establish a stable speedup or pass the release policy.

Read `report.json` for the input digest, decisions, per-case samples, checked outcomes and rejection reasons. A completed run writes `champion.json`, which can name the baseline when no proposal passed. The runner copies native executables into `executables/`. A baseline validation failure stops the run before a champion is selected. Local reports can contain absolute paths, model data, source code and logs. Review their contents before sharing them.

For all 32 built-in cases, run

```sh
python3 tools/rsi/run.py --cases-per-split 16 --repeats 5 \
  --output artifacts/rsi/builtin-full
```

The lab executable covers linear, mixed-integer linear, convex quadratic, bounded polynomial and combinatorial models. The pivot rule affects the LP path. The default `oa-check-all` verifies legacy LP/MIP bundles and extended `schema_version: 3` evidence. The older `oa-check` handles only the legacy protocol.

The RSI runner accepts up to 127 nested JSON objects and arrays in commands and subprocess output, counting the root container as level one. Brackets in strings do not count. Proof trees use node indices, so this limit does not restrict search depth.

## Benchmark design

For a new comparison, start with the [public protocol and exposure history](benchmarks/README.md). The smaller corpora below reproduce the original development workflow. All cases already timed count as regressions in later rounds.

| Corpus | Training | Holdout | How to select it |
| --- | ---: | ---: | --- |
| Built-in, complete | 16 | 16 | `--corpus builtin --cases-per-split 16` |
| Public, fixed | 7 | 6 | `--corpus public` |
| Combined, fixed | 23 | 22 | `--corpus combined` |

The public and combined sets reject `--cases-per-split`. This keeps omissions from silently changing the denominator.

| Public source | Training | Holdout |
| --- | --- | --- |
| [Netlib LP](https://netlib.org/lp/data/readme) | SC50A, SC50B | AFIRO |
| [MIPLIB 3.0](https://miplib2010.zib.de/miplib3/miplib3.html) | P0033, STEIN27 | FLUGPL, MARKSHARE1 |
| [SFU test functions](https://www.sfu.ca/~ssurjano/optimization.html) | Matyas, 2D Rosenbrock, Beale | Booth, Three-Hump Camel, Goldstein–Price |

### Prepare public inputs

```sh
python3 tools/rsi/public_benchmarks.py --fetch
python3 tools/rsi/run.py --corpus public --repeats 5 \
  --output artifacts/rsi/public-full
```

Only the explicit fetch step downloads missing benchmark files. The [source manifest](../tools/rsi/public_benchmarks.py) pins the source revisions, SHA-256 digests, dimensions and reference values for seven compressed MPS files. They stay in `artifacts/rsi/sources/`. On an offline machine, supply a verified copy with `--benchmark-cache PATH`. Missing files, mismatched digests or conversion failures stop the run.

The [MPS reader](../tools/rsi/benchmark_mps.py) implements a restricted minimization subset. It preserves row and column order, coefficients, fixed columns and integrality. It derives missing finite bounds only when implied by the original model. The [polynomial fixtures](../tools/rsi/benchmark_functions.py) preserve objective constants and domains. This set intentionally stays within the original 64-variable, 128-row linear limits. Larger [continuous LP tests](scaling/expanded/README.en.md), [synthetic scaling curves](scaling/README.en.md) and the [MIPLIB 2017 screen](scaling/commercial/README.md) use separate populations.

The combined corpus digest for the results below is `c90f4518a352306a0044ad22663f0cc6d4a5f6f5a5c4a900f01e660d253d7f26`. It covers normalized model identities, split membership, sources and references. Renaming a model cannot put it in both splits. The runner writes only training inputs during proposal generation. It materializes the holdout after the last proposal. The public files and repository remain accessible to local processes. Repeated use of this split makes it a regression test. A genuinely new generalization claim needs untouched cases.

### What counts as a reference match

The solver receives no target objective. All 13 public cases minimize. After independent verification, the runner computes

```text
reference_error = max(0, checked_objective − published_minimum − rounding_tolerance)
```

Netlib permits half a unit in the last published decimal place. The other fixtures use zero tolerance. A contradiction with a reference, an inconsistent repeated objective or a larger error disqualifies the proposal. `no_claim` leaves the value and error blank. Matching the published minimum establishes numerical agreement. A mathematical optimality claim needs separate evidence.

## How a candidate qualifies

1. **Freeze the inputs.** The evaluator checks the model in every returned bundle against the exact original JSON, including direction, domains, bounds, coefficients and constraints. It checks hashes of the checker, model files and executable inputs during evaluation.
2. **Replay the evidence.** A separate process runs the frozen checker. The displayed status, point, objective, bound and gap must agree with verified values. A crash, timeout, unexpected exit, changed input or invalid proof can disqualify the candidate. A supported budget stop without a certificate records `no_claim`.
3. **Protect every case.** The [comparison rules](../tools/rsi/protocol.py) forbid losing a verified point, worsening a checked objective, reversing optimality and infeasibility, losing an exact proof or widening a certified gap. A checked objective must agree across repetitions. The same directional comparison applies to built-in cases without a public reference. `certified_global_gap` is counted separately from exact claims.
4. **Select on training.** With no regressions, a stronger qualifying proof or tighter certified gap can justify promotion. Otherwise the default requirement is at least a 5% reduction in the sum of per-case median times. A more attractive feasible value alone cannot waive that threshold.
5. **Check the finalist once against the original baseline.** All holdout guarantees must survive, and total holdout time may rise by at most 10% under the default policy. If the finalist fails, the runner retains the original baseline.

The experiment flags `--min-speedup` and `--max-holdout-slowdown` can change exploratory thresholds. The release policy independently checks its fixed requirements. Timing includes process startup, input parsing, search and the candidate's own output handling. The CLI also includes its internal checks. External certificate replay and optional Lean checks are timed separately from candidate execution. Startup costs and machine load can dominate tiny cases.

The [algorithm proof audit](formal-verification.en.md) checks general statements over all admissible inputs. Each proposal should give its invariant, termination argument and proof obligations. Track benchmark certificates separately. The [Rust checker](optimization-guarantees.en.md) remains trusted code. The experimental [`--require-lean` option](formal-verification.en.md) stays off by default. It requests concrete Lean proofs of supported LP/MIP optimality or infeasibility certificates and rejects extended and feasibility-only evidence. A normal limit stop with no claim earns no proof credit.

## Results by round

The archived comparisons ran on an Apple M2 Pro. Each reduction is relative to the preceding implementation **in that experiment**. Fixed-patch comparisons use Dantzig for continuous LPs and Bland for integer relaxations. Each pair of percentages gives the first run with nine repetitions and an independent rebuild with seven. The initial pilot used five repetitions.

| Change | Training time reduction | Holdout time reduction | Decision |
| --- | ---: | ---: | --- |
| [Pivot reciprocal pilot](rsi-history/rsi-public-v1.csv) | 3.56% | Candidate did not advance | Keep baseline |
| [Original to v1](rsi-history/rsi-search-v1.csv) | 33.56% / 28.51% | 14.37% / 14.69% | Retain v1 |
| [v1 to v2](rsi-history/rsi-search-v2.csv) | 21.97% / 20.35% | 14.80% / 13.86% | Retain v2 |
| [v2 to v3](rsi-history/rsi-search-v3.csv) | 22.09% / 20.57% | 7.42% / 5.87% | Retain v3 |
| [v3 to v4](rsi-search-v4.csv) | 20.77% / 22.44% | 31.96% / 29.71% | Retain v4 |

The [interactive report](rsi.en.html) shows every public objective, timing contribution and proof status. Download it and open it locally for the interactive charts. The [earlier pilots](rsi-history/rsi-pilots.csv) used different problem sets and repeat counts.

### Round 1 · Better starting solutions

[The first patch](../tools/rsi/candidates/search-v1.patch) reused pivot calculations and node models, tried checked rounding and greedy starts for binary cover and packing models, and looked for additional feasible polynomial points after selected budget stops. It can examine up to 512 rational grid points within the remaining arithmetic budget.

STEIN27 improved from 19 to 18. Rosenbrock, Beale and Booth reached zero. Reference matches rose from 6/13 to 10/13. The Rust checker still returned four exact optima, eight feasibility-only results and one unresolved case. Subsequent rounds retained those counts. In particular, MARKSHARE1 remained at 104 against a reference of 1, Goldstein–Price at 278 against 3, and FLUGPL had no verified solution.

### Round 2 · Pruning with evidence

[The second patch](../tools/rsi/candidates/search-v2.patch) bounds each row `aᵀx ≤ b` on the current box by choosing the lower or upper endpoint of each coordinate according to the sign of its coefficient. If the row's maximum is at most `b`, it is redundant. The restored dual assigns that row multiplier zero. If its minimum `L` exceeds `b`, adding the appropriate variable bounds produces the Farkas contradiction `0 ≤ b − L < 0`. Equality at `L = b` cannot justify infeasibility. If intermediate arithmetic overflows, the row stays in the relaxation.

For `x = ℓ + z` with `z ≥ 0`, retained rows `Aᵣ` and dual multipliers `y`, the lower-bound multipliers are `Aᵣᵀy − c ≥ 0`. This restores the original dual equation. The frozen checker verifies the resulting certificate against all original rows.

[A separate rational sum-of-squares audit](rsi-history/rsi-search-v2-sos.json) proved the minima of Rosenbrock, Beale, Booth and Three-Hump Camel for both v1 and v2. An identity `f(x) − f(x*) = Σ wᵢ qᵢ(x)²` with positive weights proves that no point has smaller value. The [auditor](../tools/rsi/sos_audit.py) independently reconstructs the value, feasibility and all polynomial coefficients. Its results remain outside the Rust proof count and release score.

### Round 3 · Reusing integer relaxations

[The third patch](../tools/rsi/candidates/search-v3.patch) reuses the normalized objective and constraint matrix while updating the bounds of each node. Splitting at a noninteger `t` covers every integer with `x ≤ floor(t)` or `x ≥ floor(t)+1`. A split only needs coverage. Pruning still needs checked bounds or infeasibility, and an optimality claim still needs a complete verified proof.

For up to 32 free binary variables and eight integer equalities with nonnegative unit slacks, a meet-in-the-middle heuristic searches for total slack zero or one. It stores at most 65,536 partial sums and makes at most 589,824 lookups. This extra work counts toward elapsed time, outside the unchanged 512-node and 20,000-pivot budgets. A proposed point must pass verification. Failing to find one permits no pruning.

On the 45 cases, summed median time fell by **11.14% and 9.61%**. Only 18 and 28 individual cases ran faster on the two builds. Removing MARKSHARE1 and FLUGPL left reductions of just **0.08% and 0.63%** on the other 20 holdout cases. The results give little evidence of a broadly uniform speedup.

A separate [MIPLIB 2017 check](scaling/commercial/README.md) improved `markshare_4_0` from 63 to 1. The model informed the design of the heuristic. Rust verified feasibility and [an independent enumeration](scaling/commercial/markshare-audit.json) ruled out cost zero. That proof applies to this one model. It is distinct from MIPLIB 3.0 MARKSHARE1 in the 45-case set.

### Default settings and timing variance

The v3 experiments rebuilt the implementations on `69fdb2b`. A [separate comparison](rsi-history/rsi-defaults.csv) uses the default policy of each entry point on all 45 cases, with five repetitions per version, two builds and two entry points. The 2,700 measured calls rotate version order by case and reverse it on rebuild.

| Entry point and build | Product (ms) | v2 (ms) | v3 (ms) | Reduction from v2 to v3 |
| --- | ---: | ---: | ---: | ---: |
| CLI, first | 3,562.91 | 2,075.87 | 2,068.94 | 0.33% |
| CLI, rebuild | 2,582.46 | 1,704.37 | 1,550.56 | 9.02% |
| Lab, first | 2,683.68 | 1,712.45 | 1,554.45 | 9.23% |
| Lab, rebuild | 2,521.60 | 1,641.86 | 1,448.66 | 11.77% |

On the first CLI run, MARKSHARE1 went from 586 ms to 767 ms. After rebuilding it went from 579 ms to 555 ms. The [interleaved follow-up](rsi-history/rsi-paired.csv) used the same binaries and six pairs per case and build, alternating which version ran first. Summed median CLI time fell by 12.06% and 10.39%. These 1,080 extra calls were excluded from candidate selection. The paired and unpaired records are both available so readers can assess variability.

### Round 4 · Exact pivot arithmetic and integer recovery

[Interactive report](rsi.en.html#round-4) · [Patch](../tools/rsi/candidates/search-v4.patch) · [All 1,440 timings](rsi-search-v4.csv) · [Default settings](rsi-defaults-v4.csv)

The candidate was frozen before the 45-case evaluation. Two independent builds from `c791caf` used the same combined corpus and fixed checker. Both passed 107 Rust tests and 49 generated comparisons. Two overflow examples verified feasibility after recovery and rejected altered witnesses. In one example the heuristic returned 5 against an optimum of 8.

| Sum of case medians (ms) | Initial v3 → v4 | Rebuild v3 → v4 |
| --- | ---: | ---: |
| Training (23) | 344.88 → 273.25 | 368.60 → 285.88 |
| Holdout (22) | 1,186.56 → 807.39 | 1,173.69 → 825.03 |
| All (45) | 1,531.45 → 1,080.63 | 1,542.29 → 1,110.91 |
| Holdout excluding MARKSHARE1 and FLUGPL | 541.02 → 524.71 | 528.86 → 535.00 |

**Time fell 29.44% and 27.97% overall.** The remaining 20 holdout cases ran 3.01% faster initially and 1.16% slower on rebuild. All checked objectives and proof levels stayed fixed. A separate 2,700-call default comparison used five runs per case, rotating version order by case and reversing it on rebuild. The CLI saved 26.32% and 24.42% against v3, or 55.62% and 54.70% against the product. Four MIPLIB 3 cases account for about 96% of the product-to-v4 savings.

For the simplex update `x + y·z`, form one common numerator and denominator and reduce once. Retry the previous cross-cancelled operations if an intermediate exceeds the checked range. Integer search retains its LP and node budgets. If it stops on arithmetic without an incumbent, a separate heuristic tries at most 128 increments and at most that many reversals. Every exported point needs independent verification. Recovery can stall or overflow again and return nothing. It supplies no bound or pruning evidence.

In the [separate 11-model comparison](scaling/commercial/README.md#round-4--paired-follow-up), gen-ip002 required recovery and gen-ip054 also required a new, opt-in importer bound. Feasible coverage increased from 3 to 5. Neither new point matched the reference. Both cases informed the design. The 45-case holdout is also reused.

**Timing audit.** The first rebuild attempt overlapped the MPS benchmark when an intermediate report appeared. We excluded both overlapping runs and repeated them sequentially with the frozen executables. The excluded rebuild recorded 25.04% lower total time. Only the isolated measurements enter the chart.

### Reproduce v4

Prepare the dependencies and public inputs described below, then run the builds sequentially. Check both decisions before exporting.

```sh
work=artifacts/rsi/replay-v4
for run in 1 2; do
  build="$work/build-$run"
  python3 tools/rsi/build_search.py --version v4 --with-defaults --output "$build"
  for suite in rsi_search_candidate rsi_recovery_candidate; do
    python3 "tests/rsi/$suite.py" --baseline "$build/baseline" \
      --candidate "$build/candidate" --checker "$build/oa-check-all"
  done
  repeats=9
  if [ "$run" = 2 ]; then repeats=7; fi
  python3 tools/rsi/run.py --corpus combined --rounds 1 --repeats "$repeats" \
    --baseline "[\"$build/baseline\",\"--rule\",\"dantzig\"]" \
    --candidate "[\"$build/candidate\",\"--rule\",\"dantzig\"]" \
    --checker "$build/oa-check-all" --output "$work/run-$run"
done
python3 tools/rsi/direct.py "$work/build-1" "$work/build-2" --output "$work/defaults-v4.csv"
python3 tools/rsi/search_report.py --version v4 "$work/run-1/report.json" "$work/run-2/report.json" --output "$work/search-v4"
```

## Reproduce the fixed candidates

Run the commands from the repository root with Git, Python and Cargo. Prepare the dependencies for both the lab and CLI before the isolated offline builds. The public fetch step needs a network connection only for missing inputs. Plotting requires Matplotlib and a supported Chinese font. The other replay commands do not require plotting.

```sh
cargo build --locked -p solver-lab -p optimize-cli --bins
python3 tools/rsi/public_benchmarks.py --fetch
```

The [builder](../tools/rsi/build_search.py) restores the original source in a copy, compiles the checker before replaying the selected rounds, verifies the allowed file changes, runs Rust tests and records file and binary digests in `manifest.json`. Use a fresh directory. The script below runs each timing experiment sequentially. The archived v3 comparison used separate builds for the formal and default-policy experiments. For convenience the replay builds both entry points together.

```sh
work=artifacts/rsi/replay-v3
for run in 1 2; do
  build="$work/build-$run"
  python3 tools/rsi/build_search.py --version v3 --with-defaults --output "$build"
  for suite in rsi_search_candidate rsi_pruning_candidate rsi_residual_candidate; do
    python3 "tests/rsi/$suite.py" --baseline "$build/baseline" \
      --candidate "$build/candidate" --checker "$build/oa-check-all"
  done
  repeats=9
  if [ "$run" = 2 ]; then repeats=7; fi
  python3 tools/rsi/run.py --corpus combined --rounds 1 --repeats "$repeats" \
    --baseline "[\"$build/baseline\",\"--rule\",\"dantzig\"]" \
    --candidate "[\"$build/candidate\",\"--rule\",\"dantzig\"]" \
    --checker "$build/oa-check-all" --output "$work/run-$run"
done
python3 tools/rsi/direct.py "$work/build-1" "$work/build-2" --output "$work/defaults.csv"
python3 tools/rsi/direct.py "$work/build-1" "$work/build-2" --paired --output "$work/paired.csv"
```

The three suites check 49 search comparisons, 48 pruning models with corrupted-proof tests and 36 small equality models checked by enumeration. The archived builds passed 105 Rust tests each. Each version rejected 88 altered infeasibility witnesses in the pruning suite.

Check each report's `decision` first. If both runs retained the candidate, export a CSV and PNG with

```sh
python3 tools/rsi/search_report.py --version v3 "$work/run-1/report.json" \
  "$work/run-2/report.json" --output "$work/search-v3"
```

To benchmark earlier patches on your checkout, replace `--version v3 --with-defaults` with `--version v1` or `--version v2`, use new output directories and skip `direct.py`. Use only `rsi_search_candidate` for v1 and add `rsi_pruning_candidate` for v2. Pass the corresponding version to `search_report.py`. The [v1 and v2 timing history](rsi.en.html#rounds) predates the continuous LP expansion. The report marks cumulative estimates separately from the later measurements.

To regenerate the v2 algebraic audit from a completed report that recorded polynomial witnesses, run

```sh
python3 tools/rsi/sos_audit.py --report artifacts/rsi/v2-run-01/report.json \
  > artifacts/rsi/v2-proofs.json
python3 tools/rsi/sos_audit.py --verify artifacts/rsi/v2-proofs.json
```

## Propose new changes

The runner accepts JSON argument arrays for commands. It appends `solve MODEL.json --json` to solver commands. You may repeat `--candidate` for a queue of prebuilt solvers. The following example compares two pivot rules on the same lab executable.

```sh
python3 tools/rsi/run.py \
  --baseline '["target/release/oa-solver-lab","--rule","bland"]' \
  --candidate '["target/release/oa-solver-lab","--rule","dantzig"]' \
  --checker target/release/oa-check-all \
  --cases-per-split 16 --repeats 5 --output artifacts/rsi/pivot-test
```

### Optional coding agent

Enable the [Codex adapter](../tools/rsi/agent_propose.py) only if you intend to use a locally authenticated Codex installation and its online service. Review which source code and training observations may be sent. The following run fixes the Dantzig policy on both sides to compare implementation changes.

```sh
python3 tools/rsi/run.py --corpus combined --agent codex \
  --baseline '["target/release/oa-solver-lab","--rule","dantzig"]' \
  --rounds 1 --repeats 5 --output artifacts/rsi/codex-combined
```

The adapter creates a fresh source copy for each proposal. It allows edits only to `crates/solver-core/src/simplex.rs`, `crates/solver-quadratic/src/solver.rs` and `crates/solver-global/src/search.rs`. It checks changed files, rejects new files and symlinks, applies conservative textual checks to budget and cancellation lines, runs the relevant tests and builds offline. The reviewed historical patches use a separate builder with different permitted paths. An unsuccessful attempt cannot become the source for the next winning candidate.

Look under `proposals/round-NNNN/` for the source, manifest, diff and logs. The default run never calls Codex. The runner allows 1–20 rounds and 1–20 repetitions. A solver invocation defaults to 30 seconds. The proposer defaults to 120 seconds or 600 seconds with `--agent`. The adapter limits Codex to 240 seconds and each Cargo stage to 120 seconds by default.

### Custom proposal program

Choose `--proposer` or `--agent`. The built-in deterministic [example](../tools/rsi/propose.py) uses the training feedback to select from existing strategies.

```sh
python3 tools/rsi/run.py --proposer "[\"python3\",\"$PWD/tools/rsi/propose.py\"]" \
  --rounds 4 --output artifacts/rsi/proposer-run
```

A proposer receives a JSON object on standard input with the round, remaining rounds, incumbent command and hashes, training results and earlier feedback. It writes a proposal to standard output.

```json
{"name":"my-candidate","command":["/absolute/path/to/candidate-solver"]}
```

Returning `{"stop":true}` ends proposal generation. Feedback excludes holdout results. Solver and proposer processes run with local user privileges. File hashing and separate working directories do not isolate those processes from other readable files. Use trusted code and keep sensitive credentials and independent holdouts outside candidate environments. The runner bounds log size and process lifetime. A separate execution environment is appropriate for untrusted experiments.

## Independent release checks

[The registry](../tools/rsi/registry.py) rechecks frozen native artifacts and a completed report with a retained improvement. Its policy requires at least three distinct models per split and at least five repetitions per case. It independently recomputes medians and checked guarantees and reapplies the training and holdout thresholds. Requested families and claims need evidence in both splits. A later release must preserve the previous release's coverage, per-case guarantees and checker identity.

A separate trusted job must run and record the required regression suites on the actual candidate. The required names are `solver-core`, `solver-mip`, `solver-quadratic`, `solver-global`, `solver-checker`, `solver-lab`, `prototype-api` and `protocol-regression`. The JSON record uses `schema_version: 1` and includes `report_sha256`, `candidate` with its `binary_sha256` and arguments, `checker_sha256`, and a `suites` array. Each suite supplies its name, status, exit code, test counts, command, hashed test source paths and hashed log. See the [registry tests](../tests/rsi/rsi_registry_smoke.py) for representative fixtures.

`attest` authenticates those records using a separately controlled HMAC-SHA256 key of 32–4,096 bytes. Keep the key outside the proposing and candidate jobs. `prepare` checks the receipt and writes a new internal manifest. These commands consume existing reports. They run no solver, test suite or model service.

```sh
python3 tools/rsi/registry.py attest \
  --report /absolute/experiment/report.json --regressions /absolute/ci/CI_RESULTS.json \
  --key-file /run/secrets/rsi-receipt-key --output /absolute/ci/receipt.json
python3 tools/rsi/registry.py prepare \
  --report /absolute/experiment/report.json --receipt /absolute/ci/receipt.json \
  --key-file /run/secrets/rsi-receipt-key --solver-id builtin-linear-v1 \
  --family linear_program --claim exact_optimal \
  --output /absolute/ci/release-manifest.json
```

For a subsequent manifest of the same solver, supply `--previous` with the preceding authenticated manifest. Existing outputs are protected from overwrite. The receipt authenticates provenance and integrity. It cannot prove the mathematical correctness of the code. The manifest records `formal_verification: false` and `runtime_dynamic_loading: false`. A maintainer still has to review and integrate the implementation before [building a product release](releasing.en.md).

## Offline regression and report checks

The following checks use local fixtures and checked-in data. The agent smoke test uses fake tools. With a prepared benchmark cache, the public tests also check the complete manifest. An optional local `highspy` installation enables MPS cross-checks. No live coding service or Lean process is required.

```sh
cargo build --locked -j1 -p optimize-cli -p solver-checker -p solver-lab --bins
python3 tests/rsi/rsi_process_smoke.py
python3 tests/rsi/rsi_protocol_smoke.py
python3 tests/rsi/rsi_registry_smoke.py
python3 tests/rsi/rsi_smoke.py
python3 tests/rsi/rsi_agent_smoke.py
python3 tests/rsi/rsi_mps_smoke.py
python3 tests/rsi/rsi_functions_smoke.py
python3 tests/rsi/rsi_public_smoke.py
python3 tests/rsi/rsi_direct_smoke.py
python3 tests/rsi/rsi_sos_smoke.py
python3 tests/scaling/miplib_residual_smoke.py
python3 tools/rsi/sos_audit.py --verify docs/rsi-history/rsi-search-v2-sos.json
python3 -S tools/rsi/reports/timing.py --check
python3 -S tools/benchmarks/deadlines.py --check
python3 tools/rsi/html_report.py --check
python3 tools/rsi/html_report_en.py --check
python3 tools/project_page.py --check
```

To rebuild the HTML from archived CSV and certificate files, run the two report generators without `--check`. These commands validate and render the stored data without rerunning the timing experiments.
