# RSI development benchmark · 38 cases

[简体中文](README.zh-CN.md) · [Cases and selection rationale](protocol.json) · [Runner](../../../tools/benchmarks/feedback.py) · [Final evaluation rules](../final/README.md)

Use this set to locate gained or lost solutions, bounds and proofs before investing in a full run. The frozen `rsi-feedback-1` set covers 12 areas. Thirty cases compare two CLI builds. Eight others compare research methods. Each area keeps its own denominator, including failures and cases without references. There is no pooled score.

**How long does it take?** A trial on arm64 macOS with cached data, the time-limit build of v57 and the v58 development build took about 5 minutes 6 seconds including verification and reporting. The 12 native JSON cases alone took about 2 seconds. Timing depends on the builds and machine.

## Selection

| Area | Cases | What to look for |
|---|---:|---|
| LP | 3 | Fast optimum, missing reference and no claim on Netlib |
| MILP | 6 | Matching, infeasibility, feasible point only, wide gap, lower bound only and reader rejection on MIPLIB |
| Multidimensional knapsack | 3 | Resource counts, item counts and capacity tightness |
| Generalized assignment | 2 | Negated profit and a larger cost problem without a reference |
| Facility location | 2 | Discrete openings and continuous shipments at 16 and 50 candidate sites |
| Set cover | 2 | Standard covering and a 47,311-column railway problem |
| Convex QP | 3 | Two converted Maros–Mészáros models and an eight-variable active-set stress test |
| Nonconvex and integer polynomial | 3 | Rosenbrock, CUTEst HS71 and an integer bilinear maximization variant |
| TSP | 3 | Directed tour, public 17-stop grid and a dense 100-city graph |
| CVRP | 3 | Exact vehicle fill, tight clusters and 100 scattered customers |
| Project scheduling | 4 | One each from PSPLIB J30, J60, J90 and J120 |
| Black-box search | 4 | Separable, coupled, multiscale and multimodal COCO BBOB functions |

The [18 MPS inputs](../../../tools/benchmarks/feedback_mps.py) come from the frozen catalogs. Selection spans historical v57 outcomes at 30 seconds for LP and MILP, plus all eight OR-Library suites. The [12 native JSON cases](../../../tools/benchmarks/feedback_native.py) vary in structure and scale, combining public, adapted and generated inputs. The nonlinear and routing samples cannot represent full QPLIB, TSPLIB or CVRPLIB tracks. References are used only after solving.

The [8 research cases](../../../tools/benchmarks/feedback_research.py) run Python methods directly. Scheduling compares random restarts with large neighborhood search at 64 schedules per attempt. Black-box search compares differential evolution with diagonal CMA-ES at 100 × dimension calls. Both sides use seeds 19 and 43. Changes to the CLI do not affect these methods. The report records method names and source digests separately.

## Run

Use Python 3.10 or later from the repository root. The first command checks the roster offline. Preparation downloads only missing MPS sources and the scheduling archives and references.

```sh
python3 -S -m tools.benchmarks.feedback check
python3 -m venv artifacts/feedback-env
artifacts/feedback-env/bin/python -m pip install highspy==1.10.0 numpy==2.2.6 coco-experiment==2.8.2
python3 -S -m tools.benchmarks.feedback_mps prepare
python3 -S -m tools.benchmarks.final_eval prepare --track scheduling
```

Save the trusted CLI and checker from the baseline source tree. If you have already frozen them, supply their paths directly. The baseline needs MPS support for `--time-limit 30`.

```sh
cargo build --release --locked -p optimize-cli -p solver-lab --bin optimize-anything --bin oa-check-all
mkdir artifacts/feedback-base
cp target/release/optimize-anything target/release/oa-check-all artifacts/feedback-base/
```

After switching to the candidate sources or making your changes, rebuild the candidate. Use a fresh output directory for each run. By default all 38 cases run.

```sh
cargo build --release --locked -p optimize-cli --bin optimize-anything
artifacts/feedback-env/bin/python -m tools.benchmarks.feedback run \
  --baseline artifacts/feedback-base/optimize-anything \
  --checker artifacts/feedback-base/oa-check-all \
  --output artifacts/feedback-01
artifacts/feedback-env/bin/python -m tools.benchmarks.feedback replay \
  --baseline artifacts/feedback-base/optimize-anything \
  --checker artifacts/feedback-base/oa-check-all \
  --archive artifacts/feedback-01/trials.jsonl.gz
```

Add `--scope milp` or another track identifier from the manifest to `run` for one area. You can also select `cli`, `mps`, `json` or `research`. Native JSON runs need no external data or Python numerical libraries. Research-only runs need no CLI. Identical CLI digests provide a check on repeat variability only.

## Interpret feedback

Each side starts cold twice on each input, reversing order on the second pass. Two queues each run one single-threaded attempt at a time. The 30-second limit includes reading and export. MPS always receives the 30-second option to exercise search paths enabled above 10 seconds. Independent verification counts toward the wait for feedback, outside the solver limit. If all 152 attempts take the full allowance, the two queues budget 38 minutes for solving alone.

1. Start with failures and changes by area in `summary.json`. Check conflicting or rejected evidence first, then lost points, bounds, optimality or infeasibility proofs.
2. Inspect each case in `results.csv`. Only endpoints present twice count. Use the worse objective and weaker bound, reversing direction for maximization. Each endpoint has its own change and `*_by_repeat` directions. A `*_mixed` flag means the two comparisons disagree. References can be feasible values. Matching them cannot establish optimality.
3. When both sides twice prove the same optimum or both twice prove infeasibility, `time_ratio` divides the candidate time sum by the baseline time sum. Two attempts cannot establish a stable speedup.
4. `trials.jsonl.gz` retains attempts and evidence. Replay checks MPS claims against the original bytes, runs an independent checker for native certificates, checks scheduling feasibility or reevaluates black-box points. It does not remeasure time. Missing, duplicate or substituted cases and mismatched claims prevent a complete report.

Treat all cases as exposed. This selection diagnoses particular behaviors. It cannot estimate population win rates or establish generalization. Version any roster or budget change and rerun both sides. Formal claims still require the full affected tracks with independent evidence checks. Freeze separate unseen cases before tuning to assess transfer.

## Input to the next RSI round

`run` writes a local `scorecard.json` beside the results. It preserves the published scorecard and adds `development_feedback` with counts of changed cases and failed attempts by area. One model can improve both an objective and a bound, so these counts overlap. The added section contains no case names, inputs or certificates. You can also pass a fresh directory to `replay --output` to regenerate the card from checked records.

Evaluation makes no model calls. If you already use the [coding agent](../../rsi.en.md), review the file first. Adding `--agent-scorecard artifacts/feedback-01/scorecard.json` to a `tools/rsi/run.py --agent codex` command sends that scorecard to the proposer for planning. Candidate acceptance and holdout rules remain unchanged.
