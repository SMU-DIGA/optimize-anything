# Optimize Anything

**English** · [简体中文](README.zh-CN.md) &nbsp; | &nbsp; [Project site](https://smu-diga.github.io/optimize-anything/) · [COPT comparison](https://smu-diga.github.io/optimize-anything/docs/comparison/index.html) · [User guide](docs/guide.md) · [Roadmap](docs/plan.md) · [Documentation](docs/README.md)

## Using the assistant

Speak or type a decision, check the proposed model and get a plan with a guarantee you can verify. You can change the budget and solve again without choosing a solver or starting an experiment. [Try the project selection example](https://smu-diga.github.io/optimize-anything/#vision).

The Rust CLI supports [dictation](docs/guide.md#dictation) with Codex and conversational modeling with a configured provider. JSON import, local solving and certificate checks work offline. The terminal currently uses Chinese prompts and English commands, JSON keys and certificate names.

## How the solver changes

The team runs [recursive self-improvement (RSI)](docs/rsi.en.md) separately from source. Maintainers review candidates, proofs, full benchmark results and regressions before integrating changes. Your installed CLI changes when you rebuild or upgrade it.

We plan to ship RSI alongside the solver. Volunteers could connect a GPT or RM in a private experiment and choose whether to contribute the algorithm to development. Maintainers decide what reaches stable. [See the planned update process](docs/plan.md#how-the-solver-changes).

**[RSI final evaluation](docs/benchmarks/final/README.md)** · 12 tracks, 20 suites and 15,885 problems. Final reports must cover the entire relevant track, including timeouts and unsupported inputs. The earlier sample studies are development diagnostics.

**[RSI v61 · Integer packing and sparse MILP](docs/rsi-v61/README.md)** · Accepted against v57 on all 240 MIPLIB models under the [server protocol](docs/benchmarks/server/README.md), with 30 seconds per run and three runs each. Verified feasible solutions rose from 110 to 128, finite bounds from 172 to 205 and proved optima from 14 to 20, with no claim lost. HiGHS reported 159, 203 and 32.

**[RSI v60 · Linear programming](docs/rsi-v60/README.md)** · On the full Netlib LP track, exact optima within 30 seconds rose from 93 to 96 of 98. The additions are `pilot`, `qap12` and `qap15`. Both remaining gaps are below 0.000001%. The count proved twice within one second rose from 78 to 84.

**[RSI v59 · Linear programming](docs/rsi-v59/README.md)** · All 98 Netlib models had verified plans and bounds in both runs. At 30 seconds, exact optima rose from 91 in v57 to 93 and 96 models had a certified gap at most 1%. The count proved twice within one second fell from 83 to 78.

**[RSI v57 · Matching inside a larger MIP](docs/rsi-v57/README.md)** · On all 240 MIPLIB models, verified feasible solutions rose from 95 to 104 and proved optima from 13 to 14 relative to the packaged v56 rerun. Paired HiGHS reported 124 feasible and 19 optimal.

**[RSI v56 · All 240 MIPLIB benchmarks](docs/rsi-v56/README.md)** · With 10 seconds per attempt, the default CLI found verified feasible solutions twice on 96 models, up from 72. Exact optima rose from 8 to 13. Standalone HiGHS reported 124 feasible solutions and 18 numerical optima. Four new optima required exact-cover exclusion.

**[RSI v55 · Batch pruning for multidimensional knapsack](docs/rsi-v55/README.md)** · On 12 new ten-resource knapsacks, v55 `--adaptive` earned the same profits as v54 and proved 12 optima, up from zero. Median time fell from 7.84 s to 0.78 s. HiGHS reported one numerical optimum under the same wall limit and three with ten full seconds of solver time. All three left six larger 250-item cases open. v43 remains the default.

**[RSI v54 · Exact profit bounds for multidimensional knapsack](docs/rsi-v54/README.md)** · On 12 new knapsacks with 100 binary variables and 10 seconds per run, v54 `--adaptive` proved 6 optimal and HiGHS reported 4 numerical optima. Profit comparison gave 3 wins and 9 ties. v54 left all six ten-resource cases open. This test covers one family. v43 remains the default.

**[RSI v44–v53 · Adaptive search](docs/rsi-v53/README.md)** · On 25 new OR-Library models, both v43 and optional `--adaptive` proved 19 optimal. HiGHS reported 22 numerical optima. Only two knapsack bounds improved. Neither version proved an optimum on 20 earlier MIPLIB cases. v43 remains the default.

**[RSI v43 · Verified branch-and-cut](docs/rsi-v43/README.md)** · Both versions matched all 16 OR-Library reference costs. Exact optimality proofs rose from 1 to 15. HiGHS reported 16 numerical optima. On 20 earlier MIPLIB models, 5 bounds improved and no optimum was proved. Eligible MPS models use the tree by default. Use `--no-tree` to skip it.

**[RSI v42 · Certified flow bounds](docs/rsi-v42/README.md)** · The default CLI tightened 14 bounds on 20 new synthetic models with unchanged costs. The median gap fell from 9.02% to 3.33%. OA proved one optimum and HiGHS reported 20. Two earlier MIPLIB problems cost more.

**[RSI v41 · Joint decisions and quantities](docs/rsi-v41/README.md)** · Try `--joint` on a blending model. On 20 new problems, OA matched 19 HiGHS costs and certified a gap of at most 1% on just one. The extra search saved no cost on this panel.

**[RSI v40 · Purchase plans and integer equality proofs](docs/rsi-v40/README.md)** · Solve and verify two examples differing by one stock constraint. The default CLI delivered consistent plans on 22/38 earlier models, up from 18/38. On 20 new synthetic applications both versions delivered 19 plans and proved 5 optimal. HiGHS reported 20 and 15.

**[RSI v39 · Integer search against HiGHS](docs/rsi-v39/README.md)** · The default CLI adds binary flips and LP-guided neighborhoods. On new models the number within 1% in every run rose from 1/38 to 5/38. HiGHS reached 7/38. One reference conflict limits the comparison to diagnostics.

**[RSI v24–v38 · Sparse MPS](docs/rsi-v38/README.md)** · `oa solve model.mps` looks for a good plan with the built-in search, checks it exactly against the file and needs no other software. It also says how far the plan can be from the best one, with a lower bound that a separate checker accepted. If the two meet, the plan is optimal. Add `--prove` or `--output proof.json` to try for a proof of this one model, which needs Python, NumPy and HiGHS. There HiGHS solves continuous LPs by default. Use `--hybrid` to also request integer candidates. Native JSON solving needs none of these dependencies. [Setup and example](docs/rsi-v31/README.md).

## Solve a first model

With Git and a current stable Rust toolchain including Cargo, run these commands in a macOS or Linux shell. The first build downloads dependencies. On macOS, install the Xcode command line tools if the compiler or SDK is missing.

```sh
git clone https://github.com/SMU-DIGA/optimize-anything.git
cd optimize-anything
cargo build --locked -p optimize-cli --bin oa
./target/debug/oa solve examples/production.json --output production-proof.json
./target/debug/oa verify production-proof.json --json
```

The last command rechecks the exported model and its evidence without searching for a solution again. The [input](examples/production.json) asks how many tonnes of two products a factory should make in one day. Selected fields from the verification output are shown below.

```json
{
  "accepted": true,
  "claim": "exact_optimal",
  "solution": ["1", "3"],
  "objective": "9",
  "global_bound": "9",
  "absolute_gap": "0"
}
```

**Why 9?** Daily processing allows `x + y ≤ 4` tonnes. Machine time requires `2x + y ≤ 5` hours. Add the constraints to get `3x + 2y ≤ 9`. Producing one tonne of A and three of B reaches that bound. Each objective unit is ¥1,000, so daily profit is ¥9,000. This assumes fractional production and that every tonne sells.

[Adjust the machine hours in the interactive example](https://smu-diga.github.io/optimize-anything/#example) · [See all 14 input files](examples/) · [Install the CLI](docs/guide.md)

## Start with a question

Run `./target/debug/oa --demo production`, review the model and enter `/solve`. To load another example enter `/demo quadratic`, then `/solve`. Its minimum is `−9/2`. Run `./target/debug/oa --help` for the command-line options.

For a new problem, configure a signed-in Codex CLI, Claude CLI or compatible chat endpoint using the [user guide](docs/guide.md) and [example settings](.env.example). Start with the decision you need to make.

> I can run two products on one machine. I have five machine hours a day. How much of each should I make to maximize profit?

A useful model still needs unit profit, processing time per tonne, production and sales limits, and whether batches can be split. Decide which limits are strict. If the business rules change, review the updated model before solving again.

Your provider may receive the request and model information. Keep confidential data out of prompts sent externally. A saved certificate includes the model. Check it before sharing. The checker verifies claims about that model. Only you can confirm that it captures your intent.

## What the CLI supports today

All variables need finite bounds. The CLI accepts files up to 8 MiB. Input limits describe what the solver will attempt. Search budgets and arithmetic limits can still prevent a conclusion.

| Model family | Current input limits | Example |
| --- | --- | --- |
| Linear programming (LP) | 1,024 continuous variables, 2,048 explicit rows | [Production](examples/production.json), [transport](examples/transport.json) |
| Mixed-integer linear programming (MILP) | 64 variables, 128 explicit rows | [Project selection](examples/projects.json), [facility location](examples/facility.json) |
| Convex quadratic programming | 8 variables, 64 normalized rows including bounds on the KKT path | [Resource allocation](examples/quadratic.json) |
| Bounded polynomial optimization | 8 variables, 64 constraints, total degree 8 | [Nonconvex objective](examples/nonconvex.json), [integer quadratic](examples/integer-quadratic.json) |
| Knapsack and assignment | 64 knapsack items, up to 8 × 8 assignments | [Knapsack](examples/knapsack.json), [assignment](examples/assignment.json) |
| Traveling salesperson (TSP) | Directed distances for 2–7 cities, symmetric nonnegative integer distances for 8–150 cities | [Four cities](examples/tsp.json), [ten cities](examples/tour.json) |
| Capacitated vehicle routing (CVRP) | One depot, 1–256 customers, equal vehicle capacities, no fleet limit | [Depot deliveries](examples/cvrp.json) |

**The current Release build runs selected methods from RSI v1–v23 by default in Rust.** It builds on faster exact pivots, LP reuse across branches and specialized knapsack search. It now recovers LP optimality certificates, repairs integer solutions, checks integer bounds and solves two routing problems. Solving and verification run offline. [Try the routing examples](docs/guide.md#solve-and-verify-routes).

Read `verification.accepted` **and** `verification.claim` in `solve --json`, or `accepted` and `claim` in `verify --json`. A checked feasible point may have no certified bound. A certified gap quantifies remaining uncertainty. A timeout alone tells you nothing about infeasibility. The Rust checker is part of the trusted implementation. Its full implementation has not been formally verified.

[Algorithm proofs in Lean](docs/formal-verification.en.md) cover an executable finite-domain branch-and-bound solver and selected v35–v38 rules. The audit runs without benchmark inputs via `bash scripts/check-proofs.sh`.

## Evidence and current limits

### Current CLI results

On the same generated models, verified optima rose from **12/30 to 30/30** for sparse bounded LPs and from **40/80 to 80/80** for MILPs compared with the v1–v5 CLI. On public routing problems, the build matched 33 of 40 TSPLIB reference costs and independently proved 15 optima. It matched 21 of 54 XML100 vehicle routing costs and proved none optimal. [Integration and verification methods](docs/rsi.en.md#cli-integration) · [Per-model data](docs/rsi-history/native-release.csv)

### Earlier product results and commercial comparisons

- In a [paired LP evaluation](docs/scaling/expanded/README.en.md), 56 of 78 held-out inputs passed five verified runs within two seconds each, up from 22. Among seven separate Netlib models, only SC105 received an optimality proof.
- Of 240 original [MIPLIB 2017 benchmark cases](docs/scaling/commercial/README.md), four fit the input dimensions. The evaluation importer handled three. The product certified two feasible points and no optima.
- [Same-machine comparison](docs/scaling/commercial/README.md) on 11 original MPS files with one solver thread and a 10 s wall limit. On all four passes, the product and experimental v3 each returned checked points on 3 models. COPT 9.0.1 and HiGHS 1.10.0 each returned checked points on 11. Reference matches were 1, 2, 8 and 7 respectively.

### Experimental RSI results

We measure **quality at a fixed deadline** and **time to reach the same quality**. We track feasible solutions, certified bounds and exact proofs separately. These experiments use research code outside the CLI.

**[Rounds 22 and 23 · Vehicle routing](docs/rsi-v23/README.md)** · On 100 X regression problems and 54 XML100 held-out problems, v22 cut median deviation from the reference to **1.14%** and **0.40%**. Holding those routes fixed, v23 reduced the median certified gap on X (18.77% → 7.03%) and XML100 (26.14% → 5.97%). Of 154 problems, 81 were within 1% of the reference, 2 were certified within 1% and 0 were proved optimal. [Time and quality](docs/rsi-v23/curves.svg) · [PyVRP comparison](docs/rsi-v23/peers.csv) · [Results](docs/rsi-v23/results.csv).

**[Rounds 20 and 21 · TSP tours and optimality proofs](docs/rsi-v21/README.md)** · On 40 symmetric TSPLIB instances, tours matching the published optimum rose from 7 to 31 to **39**. Independently proved optima rose from 0 to 7 to **36**, including 28 of 32 held-out instances. Cumulative medians were 134, 682 and 825 ms. [150-city tours](docs/rsi-v21/tours.svg) · [Proofs and time](docs/rsi-v21/curves.svg) · [Results](docs/rsi-v21/results.csv).

**[Rounds 17–19 · Integer bounds and solutions](docs/rsi-v19/README.md)** · **13 of 16** held-out models improved on all three runs. On the same 64 MIPLIB models, v14 to v19 raised the number with solutions from 45 to 47, those within 1% of the reference from 10 to 13 and proved optima from one to two. Median cumulative time rose from 1.295 to 1.990 seconds. [Quality and time](docs/rsi-v19/curves.svg) · [Per-model results](docs/rsi-v19/results.csv).

**[Rounds 15 and 16 · Sparse LPs](docs/rsi-v16/README.md)** · v15 added four Netlib proofs and relied on 38 archived proofs. v16 proved **86 of 98** optima from scratch, including all 50 from v9. It proved 81 within one second on both runs. The panel consists entirely of regressions. [Deadlines](docs/rsi-v16/curves.svg) · [Per-model results](docs/rsi-v16/results.csv).

**[Rounds 13 and 14 · Better integer solutions](docs/rsi-v14/README.md)** · On the same 21 regression models with solutions, median error against the reference optimum fell from 21.8% to 4.24% to 2.00%. Five of nine held-out models improved, all still more than 1% from the reference. Across all 42 models, median cumulative time rose from 435 to 842 ms with one proved optimum throughout. [Results](docs/rsi-v14/results.csv) · [Quality and time](docs/rsi-v14/curves.svg).

**[Rounds 11 and 12 · MIPLIB](docs/rsi-v12/README.md)** · On 28 public models, v11 increased verified lower bounds from 6 to 28 and v12 increased feasible solutions from 6 to 21. Only one optimum is proved. On 11 held-out models, none of the six solutions reached the reference optimum. Median time including failures rose from 96 to 408 ms. [Results by size](docs/rsi-v12/curves.svg) · [Costs and references](docs/rsi-v12/reference.csv).

**[Public benchmark review](docs/benchmarks/README.md)** · We cataloged 578 entries and timed 111 models. On 71 previously unused Netlib LPs, v9 proved 23 optima against 9 for v6. Of 234 additional MIPLIB models, seven met the size limits. Neither v8 nor v10 returned a verified solution on those seven. New convex and nonconvex quadratic models exceeded current limits. [See every outcome](docs/benchmarks/results.csv).

**[How many problems can we prove optimal in time?](https://smu-diga.github.io/optimize-anything/progress.html#deadlines)** Within one second, v16 proved 81 of 98 linear programs optimal, v19 proved 2 of 64 mixed-integer programs optimal and v21 proved 25 of 40 traveling salesman problems optimal. At ten seconds the counts were 86, 2 and 36 respectively. Every run must meet the cutoff including internal checks. See the [historical v6 and v9 curve](docs/benchmarks/deadlines.svg) and [solve and verification times by round](docs/rsi-history/quality-time.csv).

The rounds below include generated tests, scored separately from public benchmarks.

- **[Round 10](docs/rsi-v10/README.md)** improved four of six MIPLIB solutions and tightened three lower bounds. Median solve time on the six rose from 307.6 to 970.7 ms. Both versions proved only one optimum. Both versions proved 20/20 new multicover cases, missing the target of four extra proofs. [Compare bounds with COPT and HiGHS](docs/rsi-v10/bounds.csv) or see the [separate stress test](docs/rsi-v10/stress/results.csv), where proved optima rose from 2/20 to 18/20.
- **[Round 9](docs/rsi-v9/README.md)** proved 60/60 new bounded LPs, up from 12 for the previous LP method, v6. It closed the remaining 9 gaps on 27 small Netlib LPs. [Matched median solve times](docs/rsi-v9/results.csv) were 98.2 ms for v9, 77.0 ms for COPT and 66.4 ms for HiGHS. All three returned checked points on all 27.
- **[Round 8](docs/rsi-v8/README.md)** raised proven optima from 8 to 19 on 20 new integer packing problems. Only one new proof came with a better solution. Median solve time across all attempts rose from 202 to 295 ms. The six public MIPLIB cases still have one proven optimum. [See the scaling curves](docs/rsi-v8/curves.svg).
- **[Round 7](docs/rsi-v7/README.md)** produced checked solutions and lower bounds on six MIPLIB 2017 models, with one proven optimum. On 60 generated integer programs, verified optima rose from 32 to 46. [Compare the solvers](https://smu-diga.github.io/optimize-anything/docs/rsi.html#round-7) and [verify an open gap in Lean](docs/rsi-v7/example.lean).
- **[Round 6](docs/rsi-v6/README.md)** raised exact optima from 4 to 18 on 27 small Netlib LPs. On all 31 public models, v6 returned 22 checked solutions against 31 each for COPT and HiGHS. The four MIPs still have feasibility proofs only. [Compare results and scaling](https://smu-diga.github.io/optimize-anything/docs/rsi.html#round-6) or [replay a generated LP in Lean](docs/rsi-v6/example.lean).
- **[Round 5](docs/rsi-v5/README.md)** tested an experimental 0–1 knapsack search on 180 fresh synthetic problems. Verified optima rose from 133 to 145. All 180 solutions matched the reference value, leaving 35 without an optimality proof. See the [scaling curves](https://smu-diga.github.io/optimize-anything/docs/rsi.html#round-5) and [replay a proof in Lean](docs/rsi-v5/example.lean).

<details>
<summary>Earlier timings, public models and solver tracks</summary>

- **Round 4** used the same 11 MPS files in a separate v3/v4 comparison. [Verified feasible points](docs/scaling/commercial/round4.csv) increased from 3 to 5. Both new integer points missed the published minimum, by 3.93% and 7.68%. Reference matches stayed at 2/11 and exact optimality proofs at 1/11. The six remaining failures were all linear programs.
- In the [original RSI experiments](docs/rsi.en.md), v4 cut total time on the 45-case regression by 29.44% and 27.97% compared with v3. With [default CLI settings](docs/rsi-defaults-v4.csv), v4 used 55.62% and 54.70% less time than the original CLI. Four MIPLIB 3 cases accounted for about 96% of the net savings.
- [Five experimental tracks](docs/rsi-tracks/README.md) now cover 211 evaluation entries. On 29 bounded polynomials the number of global optimality proofs rose from 3 to 22. Only 3 of the 9 added MINLPLib and CUTEst cases have such proofs. The lab also verified solutions on 14 discrete inputs larger than the CLI accepted at the time.
- Combinatorial studies cover [TSP, assignment and knapsack](docs/rsi-tracks/README.md), [project scheduling](docs/rsi-validation/README.md) and [vehicle routing](docs/benchmarks/cvrp/README.md). Each uses its own quality and cost measures, including [quality versus runtime](docs/benchmarks/cvrp/coverage.svg) for routing.

</details>

The [five product milestones](docs/plan.md#five-milestones-for-the-next-rounds) define the acceptance tests. Our [algorithm and proof research](docs/plan.md#phase-1--have-rsi-develop-algorithms-and-proofs-together) aims to cover [six classic optimization families](https://smu-diga.github.io/optimize-anything/#problems) and outperform leading open-source and commercial solvers under matched conditions. See [progress by round](https://smu-diga.github.io/optimize-anything/progress.html#progress) and [comparisons with HiGHS and COPT](https://smu-diga.github.io/optimize-anything/progress.html#gap).

## Documentation and development

[Repository map](docs/README.md) · [Guarantees](docs/optimization-guarantees.en.md) · [Formal verification](docs/formal-verification.en.md) · [1,500-problem validation](docs/rsi-validation/README.md) · [Interactive report](https://smu-diga.github.io/optimize-anything/docs/rsi.html)

For development, run `cargo test --locked --workspace`. See the [CI checks](.github/workflows/checks.yml) for integration tests and the [solver crates](crates/) for implementation details. When reporting a problem, include a minimal sanitized model, command, build revision, expected result and actual claim. Omit credentials, private sessions and proprietary inputs.

The [Cargo workspace](Cargo.toml) declares MIT. Consult the original sources for terms covering third-party benchmark data.
