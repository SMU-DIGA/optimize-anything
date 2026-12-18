# RSI development benchmark · 120 and 38 cases

[简体中文](README.zh-CN.md) · [120 cases and selection rationale](protocol-120.json) · [Original 38](protocol.json) · [Runner](../../../tools/benchmarks/feedback.py) · [Final evaluation rules](../final/README.md)

**Use 120 cases to check whether a change helps across sizes.** If a change affects only one solver, start with that area. The original 38 cases serve as a quick regression check. Each area keeps its own denominator, including failures, timeouts and cases without references. There is no pooled score.

| Selection | CLI builds | Research methods | Cold starts | One local run |
|---|---:|---:|---:|---:|
| `--panel 38` | 30 | 8 | 152 | 5 min 6 s |
| `--panel 120` | 90 | 30 | 480 | 20 min 52 s |
| `--panel 120 --scope json` | 36 | 0 | 144 | 8.9 s |
| `--panel 120 --scope research` | 0 | 30 | 120 | 21.8 s |

On December 18, 2026, we compared the time-limit build of v57 with the v58 development build on arm64 macOS. Scheduling and black-box search compare fixed Python methods. For CLI changes, focus on the first 90 cases. Each row is a separate run including staging cached inputs, solving, checking and reporting. Initial downloads and builds cost extra. Timings vary by machine and build.

The 120 cases took 1,251.5 seconds. Summing timed attempts per band and dividing by two queues gives about 257 seconds for small cases, 403 for medium and 497 for large. The remaining 93 seconds include staging, verification, queue idle time and reporting. Each band would incur additional overhead if run separately.

## Sizes in the 120-case set

Each area of `rsi-feedback-2` has its own size bands. The table shows the actual range selected in each band. The first six rows use MPS column counts before presolve, with one column per item for knapsack. The other rows use native variables, cities, customers, jobs or dimensions. **Every area has at least one ordinary case at each size.**

| Area | S / M / L counts | Small | Medium | Large | Variation |
|---|---:|---:|---:|---:|---|
| LP | 3 / 3 / 3 | 32–384 | 760–1,818 | 10,500–22,275 | Wide and tall matrices, degeneracy and certificates |
| MILP | 4 / 6 / 8 | 34–524 | 2,298–20,315 | 32,504–87,482 | Feasibility, bounds, optimality and infeasibility proofs |
| Multidimensional knapsack | 3 / 3 / 3 | 100 | 250 | 500 | 5, 10 and 30 resources at each size, rotating three capacities |
| Generalized assignment | 2 / 2 / 2 | 75–150 | 300–500 | 2,000–4,000 | Negated profit, agent and job counts |
| Facility location | 2 / 2 / 2 | 816 | 1,275 | 2,550 and 100,100 | Opening costs, capacity and shipment fractions |
| Set cover | 2 / 2 / 2 | 500–1,000 | 3,000 | 10,000–47,311 | Density and sparse railway models |
| Convex QP | 3 / 3 / 3 | 2–3 | 4–5 | 8 and 9 | Rank deficiency, dense curvature, many tight rows |
| Nonconvex and integer polynomial | 3 / 3 / 3 | 1–2 | 4–5 | 8 and 9 | Integrality, double wells and coupled degree-eight objectives |
| TSP | 3 / 3 / 3 | 6–26 | 48–76 | 100–150 | Directed, Euclidean and geographic distances |
| CVRP | 3 / 3 / 3 | 8–32 | 100 | 152–255 | Different demands and capacities at fixed size, larger fleets |
| Project scheduling | 3 / 6 / 3 | 30 | 60 and 90 | 120 | Three resource loads at each job count |
| Black-box search | 6 / 6 / 6 | 2 and 3 | 5 and 10 | 20 and 40 | Three functions per dimension, 18 distinct functions |
| **Total** | **37 / 42 / 41** | **37 cases** | **42 cases** | **41 cases** | **120 distinct inputs** |

**The large band includes 37 ordinary cases and four input limit checks.** Of eight large MILPs, v57 accepted seven, including five with over 40,000 columns. One exceeds 65,536 rows. One facility model exceeds 100,000 columns. One QP and one polynomial exceed eight variables each. The four cases with `boundary=true` stay in the denominator and have separate diagnostics without speed comparisons. Eight variables only tests the upper end of current native support.

**Difficulty estimates precede the run.** The [54 MPS cases](../../../tools/benchmarks/feedback_mps_v2.py) use historical v57 outcomes at 30 seconds for Netlib and MIPLIB and structural features for OR-Library. The [36 native JSON cases](../../../tools/benchmarks/feedback_native_v2.py) mix public, converted and generated inputs. The [30 research cases](../../../tools/benchmarks/feedback_research_v2.py) vary resource load and function landscape. There are 31 easy, 44 medium and 45 hard cases by these estimates. Five small cases are hard and only one large case is easy. Size and difficulty are correlated, which limits causal interpretation. There are 92 numerical references, one infeasibility label and 27 cases without reference information. References are used only after solving.

The sets share 36 inputs. The larger set replaces two small knapsacks to cover all nine combinations of item and resource counts. The original `rsi-feedback-1` keeps its [18 MPS inputs](../../../tools/benchmarks/feedback_mps.py), [12 native JSON cases](../../../tools/benchmarks/feedback_native.py) and [8 research cases](../../../tools/benchmarks/feedback_research.py). Both sets span 12 development areas. The nonconvex cases cannot represent the full QPLIB track.

In both sets, research methods use seeds 19 and 43. Scheduling compares random restarts with large neighborhood search at 64 schedules per attempt. Black-box search compares differential evolution with diagonal CMA-ES at 100 × dimension calls. The report records method names and source digests.

## Run

Use Python 3.10 or later from the repository root. The first command checks both rosters offline. Preparation downloads missing originals, archives and references. The larger set needs bsdtar for XML100 (macOS tar or libarchive-tools on Linux). Prepare each set once. For the larger set alone, skip the first `prepare` command. Two knapsack files are exclusive to the quick set.

```sh
python3 -S -m tools.benchmarks.feedback check
python3 -m venv artifacts/feedback-env
artifacts/feedback-env/bin/python -m pip install highspy==1.10.0 numpy==2.2.6 coco-experiment==2.8.2
python3 -S -m tools.benchmarks.feedback prepare --panel 38
python3 -S -m tools.benchmarks.feedback prepare --panel 120
```

Save the trusted CLI and checker from the baseline source tree. If you have already frozen them, supply their paths directly. The baseline needs MPS support for `--time-limit 30`.

```sh
cargo build --release --locked -p optimize-cli -p solver-lab --bin optimize-anything --bin oa-check-all
mkdir artifacts/feedback-base
cp target/release/optimize-anything target/release/oa-check-all artifacts/feedback-base/
```

After switching to the candidate sources or making your changes, rebuild the candidate. Use a fresh output directory for each run. The example runs 120 cases. Omitting `--panel` keeps the original default of 38. Replay reads the panel and scope from the journal.

```sh
cargo build --release --locked -p optimize-cli --bin optimize-anything
artifacts/feedback-env/bin/python -m tools.benchmarks.feedback run --panel 120 \
  --baseline artifacts/feedback-base/optimize-anything \
  --checker artifacts/feedback-base/oa-check-all \
  --output artifacts/feedback-01
artifacts/feedback-env/bin/python -m tools.benchmarks.feedback replay \
  --baseline artifacts/feedback-base/optimize-anything \
  --checker artifacts/feedback-base/oa-check-all \
  --archive artifacts/feedback-01/trials.jsonl.gz
```

Add `--scope milp` or another track identifier from the manifest to `run` for one area. You can also select `cli`, `mps`, `json` or `research`. For the 120 cases, add `--size-band small`, `medium` or `large`. For example, `--panel 120 --scope milp --size-band large` selects eight large MILPs. Native JSON needs no Python numerical libraries. Prepare the public route files first for the larger set. Research-only runs need no CLI. Identical CLI digests provide a check on repeat variability only.

## Interpret feedback

Each side starts cold twice on each input, reversing order on the second pass. Two queues each run one single-threaded attempt at a time. The 30-second limit includes reading and export. MPS always receives the 30-second option to exercise search paths enabled above 10 seconds. Independent verification counts toward the wait for feedback, outside the solver limit. If each attempt takes the full allowance, solving alone takes 38 or 120 minutes with two queues.

1. Start with failures and changes by area in `summary.json`. The larger set adds `by_size` with separate `ordinary` and `limit_probes` groups. The counts `paired_objectives` and `paired_bounds` require verified objectives or bounds respectively in both attempts on both sides. Check conflicting or rejected evidence first, then lost points, bounds, optimality or infeasibility proofs.
2. Inspect each case in `results.csv`. Only endpoints present twice count. Use the worse objective and weaker bound, reversing direction for maximization. Each endpoint has its own change and `*_by_repeat` directions. A `*_mixed` flag means the two comparisons disagree. References can be feasible values. Matching them cannot establish optimality. If an exact optimum differs from a rounded reference by more than `1e-6 × max(1, |reference|)`, inspect the `reference_differs` flag. Netlib e226 illustrates this check.
3. For ordinary cases with no conflicts, when all four attempts prove the same optimum or all four prove infeasibility, `time_ratio` divides the candidate time sum by the baseline time sum. Two attempts cannot establish a stable speedup.
4. `trials.jsonl.gz` retains attempts and evidence. Replay checks MPS claims against the original bytes, runs an independent checker for native certificates, checks scheduling feasibility or reevaluates black-box points. It does not remeasure time. Missing, duplicate or substituted cases and mismatched claims prevent a complete report.

Treat all cases as exposed. This selection diagnoses particular behaviors. It cannot estimate population win rates or establish generalization. Version any roster or budget change and rerun both sides. Formal claims still require the full affected tracks with independent evidence checks. Freeze separate unseen cases before tuning to assess transfer.

## Input to the next RSI round

`run` writes a local `scorecard.json` beside the results. It preserves the published scorecard and adds `development_feedback` with counts of changed cases and failed attempts by area. The larger set includes the breakdown by size. One model can improve both an objective and a bound, so these counts overlap. The added section contains no case names, inputs or certificates. You can also pass a fresh directory to `replay --output` to regenerate the card from checked records.

Evaluation makes no model calls. If you already use the [coding agent](../../rsi.en.md), review the file first. Adding `--agent-scorecard artifacts/feedback-01/scorecard.json` to a `tools/rsi/run.py --agent codex` command sends that scorecard to the proposer for planning. Candidate acceptance and holdout rules remain unchanged.
