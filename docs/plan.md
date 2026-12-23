# Optimize Anything development plan

**English** · [简体中文](plan.zh-CN.md) &nbsp; | &nbsp; [Overview](../README.md) · [Using the assistant](#what-users-see-and-do) · [Solver updates](#how-the-solver-changes) · [Milestones](#five-milestones-for-the-next-rounds) · [Capabilities](#1-what-works-today) · [Measurements](#2-what-the-measurements-show) · [Next steps](#3-next-steps) · [Proof scope](#4-what-the-proof-establishes)

We plan to ship the optimization assistant and the recursive self-improvement (RSI) tools together. Each can be used independently.

| Goal | Where to start | What you get |
| --- | --- | --- |
| Make a decision today | The assistant uses the installed stable solver by default | A plan for the confirmed model, its guarantee and evidence to check |
| Improve the way similar problems are solved | The project team or a volunteer starts a separate RSI experiment | A candidate algorithm, assumptions, proofs and comparative tests. Maintainers decide what to release. |

## What users see and do

You work with an assistant that clarifies your requirements and shows a plan. You can edit the requirements, solve again or export a certificate without choosing a solver. **The everyday task ends when you have a plan and understand its guarantee.** Solving again does not start RSI, submit anything to the community or update your installation.

**Try the [CLI prototype](guide.md) today.** Dictation requires an audio-enabled Codex account. Conversational modeling needs a configured provider. Importing JSON, solving locally and checking certificates work offline. The conversation below illustrates the intended experience. The model and certificate can already be checked.

### From a spoken request to a proof

> “I have a budget of five. Projects A, B and C cost two, three and four, and their expected returns are six, ten and twelve. Which should I fund to get the highest return?”

1. **Describe the decision.** Dictate an editable draft or type your request. The assistant asks whether you can fund a fraction of a project or fund the same project twice. You confirm each project is an all-or-nothing choice that can be made once.
2. **Confirm the formulation.** The assistant links your words to the variables, objective and constraints. Each of `a, b, c` is either 0 or 1. The budget is `2a + 3b + 4c ≤ 5`. Maximize `6a + 10b + 12c`. You need only check the projects, amounts and rules. If you change a requirement, review the affected conditions again.
3. **Get a decision.** The system recognizes a knapsack problem and selects a solver automatically. **Fund A and B. They cost 5 and have an expected return of 16.**
4. **Check why this is optimal.** Each project returns three times its cost, with one extra unit for B. For every choice, `return = 3 × spending + b ≤ 3 × 5 + 1 = 16`. The plan reaches this ceiling. That proves global optimality for the confirmed model. The proof cannot guarantee that the forecasts will come true.

You can verify [this combinatorial example](../examples/knapsack.json) today. Follow the [first run instructions](guide.md#first-run) to build the CLI, then run these commands from the repository root.

```sh
./target/debug/optimize-anything solve examples/knapsack.json --output choice.cert.json
./target/debug/optimize-anything verify choice.cert.json --json
```

Expect `exact_integer_optimal`, a solution of `[1, 1, 0]` and an objective and global upper bound of 16. Anyone with the model and certificate can repeat the check offline. The [general proof](#4-what-the-proof-establishes) shows why this upper bound holds for all 0–1 knapsacks.

**For combinatorial problems we aim to prove optimality or at least give a verifiable quality guarantee.** For example, if a feasible delivery route is 105 km long and a verified lower bound is 100 km, at most 5 km can be saved. For an approximation guarantee, name the theorem, state its assumptions and check that the input and execution satisfy them. If only feasibility has been established, label solution quality unknown and record the guarantee as unmet. Without evidence, report no conclusion. A timeout cannot establish infeasibility. See [proof scope](#4-what-the-proof-establishes).

## How the solver changes

**A new budget can change today’s answer. A new algorithm may change a future solver release.** An RSI round produces experimental results. A change reaches everyday use after maintainers merge and release it and a user installs that version.

### Where algorithms come from

- **Project research.** The team targets timeouts, missing solutions or weak proofs in public benchmarks. It fixes a baseline, budget and checker. RSI proposes algorithms and proofs, tests them and uses failures to guide the next round. This work requires no private user data.
- **Voluntary user experiments.** We plan a separate private workspace where a user can start with a hard case, connect a GPT or RM, set goals and call budgets, and authorize the data sent to the provider. Canceling, failing or keeping the experiment private leaves the stable installation intact.

### How a hard problem can improve the shared solver

Suppose a private experiment cuts the delivery route above from 105 km to 102 km on the same problem and budget. The checker confirms that every customer is served, vehicles stay within capacity and the 100 km lower bound holds. Once the improvement is reproducible, **only the experimenter** would see this invitation.

> **You save 3 km per trip. At most 2 km of further savings remain.** We reproduced this improvement on your problem. We don't yet know how it works for other routes. Would you like to contribute this algorithm to the community?
>
> **Keep private** · **Preview contribution**

The default is private use. Declining, ignoring the invitation or previewing the submission sends nothing to the community. Calling a model and contributing require separate consent. Only the patch, assumptions, proofs, limitations and public reproduction materials that the user reviews and approves can enter development. Exclude private problem data, audio, conversations, credentials and private logs.

### From development to an installed version

| Stage | Who does what | Effect on stable installations |
| --- | --- | --- |
| Development (dev) | Developers freeze the code and baseline for a team proposal or authorized contribution so others can reproduce it. | Only people who choose to test the candidate run it. |
| Independent evaluation | Check the assumptions and proofs for the algorithm. Replay individual certificates independently. Sample during development, run [every affected track](benchmarks/final/README.md) in full for final evaluation and report unseen tests and regressions separately. | Passing tests supplies evidence for review. |
| Stable release | Maintainers request changes, decline or approve the merge. They compile approved code into a new version, test the packages and publish them, retaining a rollback option. | A new version becomes available. Existing installations stay unchanged. |
| User upgrade | Users choose when to install the new version. They can keep describing decisions the same way or reinstall a previous version if available. | Subsequent solves use the installed version. Past results remain tied to their original models and certificates. |

**Today.** [RSI research tools](rsi.en.md) run separately from source. The team has integrated selected algorithms into the CLI. Source users update the code and rebuild or reinstall. The [release workflow](releasing.en.md) can build binary packages. After the first public release, users can [rerun the installer](guide.md#from-a-binary-release) to upgrade. Pushing to the main branch leaves local installations unchanged. Joint distribution, session-based private experiments, community submission and the development review process are planned.

## Five milestones for the next rounds

### Using the assistant

<!-- product-milestones -->

| Deliverable | Acceptance test | Today |
| --- | --- | --- |
| Model by voice or text | A first-time user can dictate a request, correct a number or change “at least” to “exactly,” then confirm each condition. Pending questions block stale answers. | Prototype available. Dictation requires Codex. Real-device tests are pending. |
| Solve automatically and explain the guarantee | Users need no solver settings. Test explanations of optimality, certified gaps, feasibility alone, proven infeasibility and unknown outcomes on combinatorial problems. A second machine must verify the certificate and reject tampering. | Automatic selection and certificates work. Plain-language explanations need work. |

<!-- /product-milestones -->

### Updating the solver

<!-- solver-milestones -->

| Deliverable | Acceptance test | Today |
| --- | --- | --- |
| Test new algorithms separately | Release the solver with optional RSI tools. Run team experiments on public inputs. Let volunteers connect their GPT or RM in a private experiment. Verify that neither path replaces the installed solver. | The package contains the CLI. RSI runs from source. |
| Offer an opt-in contribution to dev | Ask after verifying the improvement. Declining or exiting sends nothing to the community. Submit only the code, proofs and public tests the user previewed and approved. | Planned. There is no submission flow in the session yet. |
| Review, release and upgrade | Independently replay certificates, run all affected tracks and document regressions. Test a declined merge and an approved release. Check that the installed version changes only on upgrade and that users can restore the old version. | Build and installation scripts exist. The community review process and first public release are pending. |

<!-- /solver-milestones -->

## 1. What works today

| Area | Available now | Current limits |
| --- | --- | --- |
| [Terminal and sessions](guide.md#describe-your-decision) | Full-screen, scrolling and batch modes. Users can review the model, revise requirements, undo changes, retry, save sessions and resume them. | Sessions retain the last 20 model versions. Users need to solve again after restoring a session. Pending edits block the use of an older model. |
| [Clarifying requirements and building models](../crates/prototype-server/src/planning.rs) | Codex, Claude CLI or a compatible API can ask follow-up questions about objectives, hard constraints, preferences and missing data. | Offline users can record requirements and use the production planning template, examples and JSON. General natural language modeling still requires a provider. Users need to review what the model means. |
| [Voice input](guide.md#dictation) | Press F8 or enter `/voice` to record. Confirm before sending audio to Codex for transcription, then edit the draft before submitting it. | Requires a signed-in Codex account with audio support. Automated tests use synthetic audio and simulated transcription. |
| [Solving and verification](optimization-guarantees.en.md) | Rust selects an algorithm for linear, mixed-integer linear, convex quadratic and bounded polynomial problems, as well as knapsack, assignment, traveling salesperson and capacitated vehicle routing problems. Users can export certificates and check them again with `oa verify`. | Variables need finite lower and upper bounds. Results distinguish proven optimality, a certified gap, proven infeasibility, feasibility alone and no conclusion. The checker verifies the mathematics. Users still need to confirm that the model captures their requirements. |
| [RSI tools](rsi.en.md) | Developers can run saved candidates, explicitly enable Codex or supply a proposal program via `--proposer`. A fixed checker evaluates results. | Experiments use registered problems. The CLI cannot send a private conversation to RSI or publish improvements to the community. |
| [Installation and releases](releasing.en.md) | Scripts build, package, verify and install binaries for two architectures each on macOS and Linux. | The macOS arm64 archive passed a local checksum, installation and solver test. The [first public release](releasing.en.md) is pending. |

### Research scope

| Problem family | Example decisions | Research goal |
| --- | --- | --- |
| Linear programming | How much should we produce or ship? | Solve larger sparse models and certify optimality or infeasibility. |
| Integer and mixed-integer programming | Which facilities should open and which projects fit the budget? | Improve feasible plans and tighten bounds even when search stops early. |
| Convex optimization | How should we allocate resources with quadratic costs? | Scale convex quadratic optimization and test conic models separately. |
| Nonconvex optimization | Which settings minimize a nonlinear cost when several local minima exist? | Prove global bounds for progressively larger models, starting with bounded polynomials. |
| Combinatorial optimization | Which items, assignments, schedules or tours should we choose? | Compare exact and heuristic methods by application, with separate measures of quality and proof strength. |
| Black-box optimization | Which settings work best when every experiment or simulation is expensive? | Measure the best observed result and how often we reach a target within a fixed number of evaluations. |

**Who checks the mathematical claim?** An independent checker tests the claim against the original model and certificate. RSI can propose new verification rules for separate review and testing. A candidate cannot change the checker evaluating it or lower its own acceptance threshold.

Our long-term goal is to outperform leading open-source and commercial solvers under matched conditions and share algorithms, proofs, verification tools and reproducible experiments cleared for publication. A substantial [coverage gap](project/solvers.html#gap) remains. Work on [algorithm correctness](formal-verification.en.md) continues alongside exact arithmetic, import failures and preserving user intent as requirements change.

Updated 2026-12-17. Commit `325ac2b` is the baseline from before the LP expansion. We track experimental results separately from features available in the product.

## 2. What the measurements show

**[RSI final evaluation](benchmarks/final/README.md)** · 12 tracks, 20 suites and 15,885 problems. Final reports must cover the entire relevant track, including timeouts and unsupported inputs. The earlier sample studies are development diagnostics.

Under the 30-second protocol, [v60](rsi-v60/README.md) delivered feasible solutions and bounds on [all 98 Netlib LPs](benchmarks/final/netlib-v60-30s.json), proved 96 optimal and certified gaps below 0.000001% on the other two. On [all 240 MIPLIB models](benchmarks/server/results/v61-milp-acceptance-2/summary.json), v61 returned verified feasible solutions on 128, proved 20 optimal and certified 2 infeasible in all three runs of the [server protocol](benchmarks/server/README.md). In the same session v57 reached 110, 14 and 2. The remaining ten tracks await full evaluation.

### Earlier experiments and their original budgets

**[RSI v57 · Matching inside a larger MIP](rsi-v57/README.md)** · With 10 seconds per run on all 240 MIPLIB models, verified feasible solutions rose from 95 to 104 and proved optima from 13 to 14 relative to the packaged v56 rerun. Paired HiGHS reported 124 feasible and 19 optimal.

**[RSI v56 · All 240 MIPLIB benchmarks](rsi-v56/README.md)** · With 10 seconds per attempt, the default CLI found verified feasible solutions twice on 96 models, up from 72. Exact optima rose from 8 to 13. Standalone HiGHS reported 124 feasible solutions and 18 numerical optima. Four new optima required exact-cover exclusion.

**[RSI v55 · Batch pruning for multidimensional knapsack](rsi-v55/README.md)** · On 12 new ten-resource knapsacks, v55 `--adaptive` earned the same profits as v54 and proved 12 optima, up from zero. Median time fell from 7.84 s to 0.78 s. HiGHS reported one numerical optimum under the same wall limit and three with ten full seconds of solver time. All three left six larger 250-item cases open. v43 remains the default.

**[RSI v54 · Exact profit bounds for multidimensional knapsack](rsi-v54/README.md)** · On 12 new knapsacks with 100 binary variables and 10 seconds per run, v54 `--adaptive` proved 6 optimal and HiGHS reported 4 numerical optima. Profit comparison gave 3 wins and 9 ties. v54 left all six ten-resource cases open. This test covers one family. v43 remains the default.

**[RSI v44–v53 · Adaptive search](rsi-v53/README.md)** · On 25 new OR-Library models, both v43 and optional `--adaptive` proved 19 optimal. HiGHS reported 22 numerical optima. Only two knapsack bounds improved. Neither version proved an optimum on 20 earlier MIPLIB cases. v43 remains the default.

**[RSI v43 · Verified branch-and-cut](rsi-v43/README.md)** · Both versions matched all 16 OR-Library reference costs. Exact optimality proofs rose from 1 to 15. HiGHS reported 16 numerical optima. On 20 earlier MIPLIB models, 5 bounds improved and no optimum was proved. Eligible MPS models use the tree by default. Use `--no-tree` to skip it.

**[RSI v42 · Certified flow bounds](rsi-v42/README.md)** · The default CLI tightened 14 bounds on 20 new synthetic models with unchanged costs. The median gap fell from 9.02% to 3.33%. OA proved one optimum and HiGHS reported 20. Two earlier MIPLIB problems cost more. Next, test shared cargo capacity bounds and search stability under fixed budgets.

**[RSI v41 · Joint decisions and quantities](rsi-v41/README.md)** · Try `--joint` on a blending model. On 20 new problems, OA matched 19 HiGHS costs and certified a gap of at most 1% on just one. The extra search saved no cost on this panel.

**[RSI v40 · From first plans to proofs](rsi-v40/README.md)** · Consistent solutions rose from 18/38 to 22/38 on earlier models and stayed at 19/20 on new synthetic applications.

**[RSI v24–v38 · Sparse MPS](rsi-v38/README.md)** · New integer bounds and infeasibility certificates are tested on the 38 models COPT ran. A separate test covers 31 larger MIPLIB models selected by size outside the previous 64-model panel.

### How large a problem can the product solve?

The native JSON path accepts files up to 8 MiB. Continuous LPs allow 1,024 variables and 2,048 explicit constraints, MILPs 64 variables and 128 explicit constraints, and convex quadratic and bounded polynomial models eight variables. The current combinatorial formats accept up to 64 knapsack items, an 8 × 8 assignment, a directed tour of up to 7 cities, a symmetric tour of up to 150 cities or vehicle routes for up to 256 customers. These are input limits. Problem structure and the search budget affect whether the solver can prove optimality.

The [expanded benchmarks and charts](scaling/expanded/README.en.md) cover 1,170 end-to-end calls. Across two holdout sets, the number of cases that returned within two seconds and passed exact verification on all five runs rose from 22/78 to 56/78. All 34 additional cases exceeded the old input limits. Timings were similar on the 22 cases both versions solved. The new version passed all 48 structured cases and 8 of 24 random LPs with resource constraints. The denominator includes all 6 cases that probed the input limits.

In a separate test of [7 Netlib problems](scaling/commercial/netlib-current.csv), only SC105 passed. Five imports failed and one problem hit the exact arithmetic limit.

The [commercial comparison](scaling/commercial/README.md#interpreting-the-external-results) separates published benchmarks from our [MIPLIB 2017 checks](scaling/commercial/README.md#round-3--miplib-2017). Only 4 of the 240 models fit our original MILP dimensions. The new MPS reader imports 3 of the 4 eligible cases, up from 2. Both the product and v3 returned two verified feasible points and no Rust optimality certificates. On markshare_4_0, v3 reduced the objective from 63 to 1. An independent subset-sum argument proves that 1 is optimal for this instance.

[Same-machine comparison](scaling/commercial/README.md) on 11 original MPS files with one solver thread and a 10 s wall limit. On all four passes, the product and experimental v3 each returned checked points on 3 models. COPT 9.0.1 and HiGHS 1.10.0 each returned checked points on 11. Reference matches were 1, 2, 8 and 7 respectively.

**Round 4** used the same 11 MPS files in a separate v3/v4 comparison. [Verified feasible points](scaling/commercial/round4.csv) increased from 3 to 5. Both new integer points missed the published minimum, by 3.93% and 7.68%. Reference matches stayed at 2/11 and exact optimality proofs at 1/11. The six remaining failures were all linear programs.

The [earlier scaling study](scaling/README.en.md) recorded 1,090 runs on an Apple M2 Pro. The table below covers 10 runs at each size. A success required proof of exact optimality within the two-second experimental time limit.

| Problem | Observed results | What needs work |
| --- | --- | --- |
| LPs with pairwise constraints and dense LPs | At 64 variables and 128 constraints, the two groups passed 10/10 and 0/10 respectively. | All dense cases timed out. Extending the limit to 10 seconds yielded optimality proofs for 9/10. |
| Sparse LPs with four nonzero coefficients per row | 1/10 at 32 variables | The other 9 runs hit the exact arithmetic limit. Looking at time alone could make early failures look like speed improvements. |
| Project selection with all binary variables | 10/10, 9/10, 1/10 and 0/10 at 24, 32, 48 and 64 variables respectively | At 64 variables the solver found feasible solutions in every case. All optimality proofs remained incomplete. |
| Nonconvex double-well problems | All 70 runs across 2–8 dimensions proved feasibility only. | The objective values matched the known optima, but the solver still lacked verifiable global bounds. |

### Timing and solution quality in RSI rounds 1–4

The [interactive report and charts](rsi.en.html) cover 32 built-in cases and 13 [public benchmarks](rsi.en.md) from Netlib LP, MIPLIB 3.0 and the SFU test function library. The split comprises 23 training cases and 22 holdout cases. Each percentage below measures the reduction in total time against that round's baseline. Paired figures show the first test followed by an independent rebuild.

| Round | Method | Training time reduction | Holdout time reduction | Solution quality and decision |
| --- | --- | ---: | ---: | --- |
| Preliminary trial | Codex reused the reciprocal of the pivot element across the pivot row. | 3.56% | Untested | The improvement fell short of the 5% threshold. Keep the original. |
| Original → v1 | Improve initial integer solutions, reuse the model at search nodes and check additional feasible points for polynomials. | 33.56% / 28.51% | 14.37% / 14.69% | Public objective matches rose from 6/13 to 10/13. Retain the candidate. |
| v1 → v2 | Use variable bounds to remove redundant constraints and construct infeasibility certificates. | 21.97% / 20.35% | 14.80% / 13.86% | Matches remained at 10/13. Every case retained its level of proof. Retain the candidate. |
| v2 → v3 | Reuse the LP matrix across nodes, check splits separately from pruning and seed some binary equality models. | 22.09% / 20.57% | 7.42% / 5.87% | Matches stayed at 10/13. Checked outcomes were unchanged. Retain the candidate. |
| v3 → v4 | Reduce exact pivot updates once. Try bounded integer moves after overflow. | 20.77% / 22.44% | 31.96% / 29.71% | Unchanged evidence and reference hits on all 45. Retain v4. |

**The savings are concentrated.** In [round three](rsi.en.html#round-3), v2 and v3 were rebuilt on `69fdb2b`. Total time on 45 cases fell by 11.14% and 9.61%. Excluding MARKSHARE1 and FLUGPL, the other 20 holdout cases took 1.52% and 0.96% longer in round two and only 0.08% and 0.63% less time in round three. This is a reused test set. The historical trend multiplies the first two rounds’ time ratios. A [separate comparison](rsi.en.html#defaults) measures the product, v2 and v3 directly with default settings.

In [round four](rsi.en.html#round-4) the total fell by 29.44% and 27.97%. Excluding those same two cases the remaining holdout time fell 3.01% initially and rose 1.16% on rebuild. The [direct default CLI comparison](rsi-defaults-v4.csv) measured 55.62% and 54.70% savings against the product. Four MIPLIB 3 cases accounted for about 96% of this saving.

**Proofs are counted separately.** Across the 13 public problems, the Rust checker verified 4 optima and 8 feasible solutions, with 1 case unresolved. Independent [sum-of-squares identities over the rationals](rsi-history/rsi-search-v2-sos.json) prove optimality for 4 additional problems in both v1 and v2. These additional proofs do not count toward the product score.

### Optimality proofs in round 5

[Round 5](rsi-v5/README.md) evaluated proof coverage on a separate set of 180 fresh synthetic 0–1 knapsacks. Within 512 nodes, v4 proved 133 optima and v5 proved 145. All 180 v5 solutions matched the reference value. For 35 of them the checker could only verify feasibility. The [scaling curves](rsi-v5/curves.svg) track these outcomes separately.

### Exact LP proofs in round 6

**The experimental solver proved 18 of 27 Netlib optima, up from 4.** The v6 Python method uses floating-point simplex to select a basis and exact rational arithmetic to recover the primal and dual solutions. A separate checker reads the original MPS and verifies feasibility on both sides and equality of their objective values. Unsupported models fall back to v5. The [protocol](rsi-v6/protocol.json) required success in all four runs, each with one solver thread and a 10-second limit.

| LP set | v5 exact proofs | v6 exact proofs |
| --- | ---: | ---: |
| Original seven Netlib models | 1/7 | 7/7 |
| Three other previously tested Netlib models | 3/3 | 3/3 |
| Additional Netlib models | 0/17 | 8/17 |
| Separate sparse and dense synthetic LPs, 16–256 variables | 13/60 | 60/60 |

Among the [Netlib models with proofs](rsi-v6/results.csv), SCSD1 had the most variables (760), and SCAGR25 had the most constraints (471, with 500 variables). On the original 11 public models, checked points rose from 5 to 11, reference matches from 2 to 7 and exact proofs from 1 to 7. All six additional proofs came from LPs.

**The v6 comparison left nine public models open.** On [all 31 public models](rsi-v6/summary.json), v6 returned checked points on 22. COPT and HiGHS each returned 31 and reported numerical optimality on all 27 LPs. The four mixed-integer models still have no exact optimality proof from either v5 or v6.

### Integer bounds in round 7

[Round 7](rsi-v7/README.md) used all six MIPLIB 2017 benchmark instances with at most 128 columns and 256 rows. v7 improved three of the four earlier solutions and produced feasible points on two larger models. Only markshare_4_0 has an optimality proof from v7. On neos5 the value improved from 16 to 15 with a certified lower bound of 13. These six public development cases cannot establish parity across MIPLIB.

On [60 new integer programs](rsi-v7/curves.svg), finite certified intervals rose from 32 to 60 and verified optima from 32 to 46. All 20 covering problems were already proved. Among 20 general integer packing problems, 12 solutions improved but the proof count stayed at six. [Lean](rsi-v7/example.lean) verifies a profit interval of 1,461 to 1,475 on one of them.

### Integer packing in round 8

[The new rule](rsi-v8/README.md) uses resource prices and exact enumeration to exclude every cheaper assignment. It proved 19/20 new optima against 8/20 for v7 and 20/20 previous optima against 6/20. On the new set only one solution improved. Median solve time rose 46%. On `packing-28-8103` the timed interval was [2,103, 2,139]. A separate [post-run check](rsi-v8/postcheck.json) proved 2,103 optimal and earned no benchmark credit. The six MIPLIB models remained at one optimum and five open gaps.

### Explicit LP bounds in round 9

[Round 9](rsi-v9/README.md) tested the LP method against v6. Rounds 7 and 8 had changed integer search only. On 60 new problems, the number of exact optima rose from 12 to 60. Of the 48 additional proofs, 30 were dense models that v6 could not import and 18 were sparse models that reached its arithmetic limit. The gain includes expanded model support.

On the [same 27 small Netlib models](rsi-v9/results.csv), v9 proved all 27 optima, up from 18. COPT and HiGHS returned solutions on all 27 and reported numerical optimality. Median solve time was 98.2 ms for v9, 77.0 ms for COPT and 66.4 ms for HiGHS, before external checks. Comparing per-model medians, v9 was faster on 10 of 27 against COPT and 1 of 27 against HiGHS. The previous test set is a regression check. A separate study below expands the LP sample.

### Round 10 · Better integer solutions and bounds

[Round 10](rsi-v10/README.md) added branch bounds that can be checked after an early stop. Against v8, the preceding integer method, four of the six MIPLIB solutions improved and three lower bounds rose. On `neos5` the remaining gap shrank from 2 to 1.25. On `markshare2` the feasible cost fell from 65 to 17, but the lower bound stayed at zero. Only `markshare_4_0` has an optimality proof. [Compare bounds with COPT and HiGHS](rsi-v10/bounds.csv).

The primary test missed its goal of four additional proofs. Both methods proved all 20 new multicover cases. All 12 new residual solutions improved without closing their gaps. The [harder follow-up](rsi-v10/stress/results.csv) uses unchanged solvers and a separate protocol. Proofs rose from 2/20 to 18/20, with one cheaper solution. For generated stress tests, estimate difficulty with separate pilot seeds before freezing the test cases.

### Do the gains carry over to a wider public sample?

The [public benchmark retrospective](benchmarks/README.md) fixed 578 entries before rerunning the archived solvers. Of 533 additional entries, 78 were timed. On Netlib, v6 → v9 increased exact optima from 9/71 to 23/71 on the new models and from 27/98 to 50/98 overall. Every proof on a new model came from the 41 with at most 2,048 variables. These results include wider input support.

The six prior MIPLIB models still have six certified intervals and one optimum. Of 234 additional models, only seven met the reader size limits. Neither version produced a verified point on them. The [input diagnostic](benchmarks/mip-diagnostics.csv) found that the newer reader accepts six of the seven. In a separate [root LP check](benchmarks/mip-relaxations.csv), five had exact relaxation bounds but all five solutions were fractional. All new convex and nonconvex quadratic entries exceeded current limits. We measured dimensions only.

[Rounds 11 and 12](rsi-v12/README.md) expanded the MIPLIB panel to 28. On 11 held-out models, v11 produced nine bounds stronger than variable limits alone. v12 added six verified solutions. All six missed the reference optimum. The median worker time across those 11 rose from 96 ms for v10, which rejected every input, to 408 ms for v12. [Costs and reference values](rsi-v12/reference.csv) guided the next two rounds.

[Rounds 13 and 14](rsi-v14/README.md) retained all 28 models and added 14 larger ones. The stages improved four and three of nine held-out models respectively, five distinct models in all. v14 returned 30 verified points and 42 bounds with one proved optimum. Median cumulative time rose from 435 ms at v12 to 842 ms at v14.

[Rounds 15 and 16](rsi-v16/README.md) met both coverage targets on the 98 Netlib regression models. Sparse input and rational fitting added four proofs in v15, with 38 still available only from the earlier archive. Sparse exact basis recovery in v16 reproduced all 50 v9 proofs and added 36. It proved 81 within one second on both runs.

[Rounds 17–19](rsi-v19/README.md) expanded the timed MIPLIB set from 42 to 64. Stronger bounds, a feasibility pump and neighborhood search improved seven, four and seven of 16 held-out models respectively, 13 distinct models in all. On all 64, verified solutions rose from 45 at v14 to 47 at v19, proved optima from one to two, and median cumulative time from 1.295 to 1.990 seconds.

[Rounds 20 and 21](rsi-v21/README.md) improved tours and minimum 1-tree bounds on 40 symmetric TSP instances, then used branch and cut to close more gaps. Proved optima on the 32 held-out instances rose from zero to three to 28. Cumulative medians across all 40 were 134, 682 and 825 ms. The [150-city tour comparison](rsi-v21/tours.svg) shows the edges changed at each stage.

[Rounds 22 and 23](rsi-v23/README.md) tested vehicle routing with 100 X regressions and 54 XML100 holdouts. v22 cut median reference deviation on X (4.13% → 1.14%) and XML100 (3.06% → 0.40%). v23 reduced the corresponding median certified gaps (18.77% → 7.03% and 26.14% → 5.97%). Each model used three seeds.

### What do the combinatorial experiments establish?

The lab tests larger discrete models and specialized heuristics separately from the CLI. Each application has its own benchmark and budget.

| Application | Evidence |
| --- | --- |
| [Knapsack](rsi-v5/README.md) | All 180 new synthetic cases matched the reference. The checker proved 145 optima. |
| [Assignment](rsi-tracks/README.md) | The lab proved an optimum of 305 on `assign100`. |
| [Symmetric traveling salesperson (TSP)](rsi-v21/README.md) | v20 proved the optima of `gr17` and `fri26`. v21 matched 39 of 40 optima and independently proved 36. |
| [Project scheduling](rsi-validation/README.md) | On 432 schedules, large neighborhood search matched 282 published optima and proved 264 with independent bounds. |
| [Vehicle routing](rsi-v23/README.md) | 81 of 154 plans came within 1% of the reference, and 2 met a certified 1% gap. [Previous X baseline](benchmarks/cvrp/README.md). |

### Earlier research targets

These research targets retain their original panels and budgets for reproducibility. Use the [product milestones](#five-milestones-for-the-next-rounds) for delivery decisions and [full tracks](benchmarks/final/README.md) for final comparisons.

| Milestone | What the evidence shows | Baseline | Proposed target |
| --- | --- | --- | --- |
| 1 · A complete evaluation as RSI feedback | A [peer run](peers/README.md) had HiGHS attempt all 162 timed models under the v16 and v19 limits. COPT ran 131 in its size-limited mode. The scorecard grew from seven dimensions to ten and the [proposer](../tools/rsi/agent_propose.py) reads it every round. Internal v12 timing remains hidden, LPs have no fresh unseen models and the integer panel holds only the 64 smallest models. | 12 of 59 [scorecard](#evaluation-scorecard) cells are complete. All 162 timed LPs and MILPs have peer results. | 28 complete cells. Finish all ten dimensions of the LP and MILP rows, including the three target times, fresh unseen models, several time limits with memory, and a diagnosis for each failure. Freeze a public test set and measure solution quality for each of the other four families. |
| 2 · Better MILP solutions, then proofs | On the original 28 models, v19 retained all bounds and returned 22 solutions. The number within 1% of the [v38 optimum](rsi-v19/results.csv) rose from nine at v14 to ten. Six models lack solutions, including two listed as infeasible. | 10/28 within 1% of the reference. 2/28 proved optimal. | 14/28 within 1%, five proved optima and a first infeasibility certificate. Keep all 28 original bounds. |
| 3 · Wider LP coverage | v16 uses HiGHS to select a basis and [sparse rational elimination](../tools/rsi/lp16/recover.py) to reconstruct points and prices. Seven models failed during factorization, three lacked an optimal basis and two hit the internal deadline. | 86/98 proved in 10 s. 81/98 in one second. | Both targets of 80 in 10 s and 60 in one second are met. A matched run is still needed to see if the 90th percentile is within twice COPT’s. |
| 4 · Ship the gains in the product | The [packaged CLI](rsi.en.md#cli-integration) recovered LP certificates, checked integer bounds and replayed routes on 94 public problems. It proved all 30 bounded sparse LPs and 80 MILPs in two generated sets. The [first binary release](releasing.en.md) is pending. | Selected methods through v23. 64 MILP variables. | Accept 1,024 MILP variables and improve routing bounds. Publish the four-platform release with English prompts, then rerun milestone 1 with the released binary. |
| 5 · Make RSI a closed loop | Rounds 6–12 each brought their own panel, worker, experiment script and checker, about 6,600 lines across [six directories](../tools/rsi/). Rounds 13 and 14 shared a [candidate interface](../tools/rsi/milp/improve.py). Screening and replay still require panel-specific work. | 0 rounds run without harness changes. | Share one candidate interface, one benchmark registry and one checker entry point. Run three consecutive rounds with one command each. Record why a proposal failed. |

### Evaluation scorecard

RSI improves only what its evaluation measures, so the evaluation is its feedback. It began narrow and has widened round by round.

- **Rounds 1–4.** The [proposer](../tools/rsi/agent_propose.py) saw the certificate claim, checked objective, time and stop reason for 23 training models. [Acceptance](../tools/rsi/run.py) asked two things. No model may get a weaker guarantee. Some model must get a stronger one, or total time must fall below the threshold.
- **Rounds 5–12.** Each round chose its own test set and fixed one acceptance criterion in advance. Round 12, for example, needed [one more feasible point](rsi-v12/protocol.json) on a held-out model. No round passed its results to the next in a common format.
- **Rounds 13 and 14.** [Frozen feedback](rsi-v14/feedback.json) identified quality and coverage gaps in v12. The [paired evaluation](rsi-v14/protocol.json) checked for held-out gains and individual losses, recording the first exposed point, a certified 1% gap and proof times.
- **Rounds 15–19.** [v16](rsi-v16/summary.json) tested only regressions. Results on unseen LPs come from an earlier version. [v19](rsi-v19/summary.json) retained all 42 earlier bounds, but one of the 22 additional models, `binkar10_1`, lacks a finite bound. These two cells moved from complete to partial.
- **After round 19.** A [peer run](peers/README.md) added HiGHS results for all 162 timed models and COPT results for the 131 its size-limited mode accepts. The scorecard gained stability, soundness and scale, records completeness and results separately, and goes to the [proposer](../tools/rsi/agent_propose.py).
- **Rounds 20 and 21.** The [TSP study](rsi-v21/summary.json) records matches to public optima and equality of verified bounds separately. Ten of 13 instances with 101–150 cities were proved optimal. The combinatorial scale cell moved from unmeasured to partial.
- **Rounds 22 and 23.** The [routing protocol](rsi-v23/protocol.json) requires a 50% median reduction on each panel and strict gains on at least 85 of 100 X cases and 38 of 54 XML100 cases across all three seeds. The [PyVRP comparison](rsi-v23/peers.csv) uses different budgets, so it counts as partial.

The scorecard widens the evaluation to six problem families and ten dimensions. Each cell records two things. Its **state** says how complete the measurement is. **Complete** means the latest research version was measured on every timed public model of the family. **Partial** means a subset, an earlier method or a proxy. The rest is **not measured**. Its **result** is the score on that measurement, such as how many of 64 models are within 1% of the reference. A cell can be complete and still hold a low score. `python3 tools/project_page.py` rebuilds the [homepage](project/evaluation.html#scorecard) and the [scorecard data](scorecard/scorecard.json) from the archived results.

| Dimension | Question it answers | Complete when | Linear programs · v16 | Mixed-integer programs · v19 |
| --- | --- | --- | --- | --- |
| Public test set | Which models were tested? | Every model in the family's public library is timed or logged as beyond the limits. | Complete · 98/98 Netlib models | Partial · 64 of 240 MIPLIB models. The rest exceed 3,072 variables or 6,144 constraints |
| Solution quality | How far is the solution from the best known value? | Every model has a verified solution compared with a public reference. | Complete · 86 solutions, all proved optimal | Complete · 47 solutions, 13 within 1% of the reference |
| Bounds and proofs | How much improvement could remain? | Every model has a verified bound, gap or proof. | Complete · 86 optimality proofs | Partial · 63 bounds, 6 from variable ranges alone, and 2 optimality proofs |
| Time to target | When do a first solution, a 1% gap and a proof arrive? | All three times are recorded. | Partial · checked stages. 81 proofs within one second | Partial · v12 return and each later improvement. 3 models reach a certified 1% gap within 10 seconds |
| Peer solvers | How far are established solvers ahead? | Every timed model has a peer result on the same machine and limits. | Complete · HiGHS 98/98, COPT 93/98. Not behind on 87 | Complete · HiGHS 64/64, COPT 38/64. Not behind on 19 |
| Unseen models | Does the result hold on other models? | Held-out models are hidden from the proposer and scored separately. | Partial · v9 proved 23 of 71 new models. v16 used regressions only | Complete · verified points on 13 of 16 held-out models |
| Failure reasons | Where does each failure occur? | Every failed model has a recorded reason. | Complete · 12/12 | Partial · all 17 missing solutions have stage stop reasons. On none of them did any stage propose a candidate point. Finer internal diagnostics are missing |
| Stability | Does the same model give the same result on every run? | Every model has several cold runs, compared one by one. | Complete · 98/98 with the same status and objective twice | Complete · 63/64 with the same solution value three times |
| Soundness | Is any published claim wrong? | Every claim passes an independent exact replay on the original model. | Complete · all 86 proofs pass | Complete · all 47 solutions and 63 bounds pass. The checker rejected 51 candidates before publication |
| Scale | How do results change with size and time limit? | Results are grouped by size, measured at several time limits, with memory recorded. | Partial · 3 size groups by variables, limits of 1 and 10 seconds only, no memory | Partial · 4 size groups by variables, one 10-second limit, no memory |

Studies of the other four families cover selected applications. Convex optimization was tested on [11 of 138](rsi-tracks/README.md) Maros–Mészáros models. All 102 nonconvex QPLIB models exceed the size limit, and nine small polynomial models were tested separately. The latest combinatorial results cover [154 vehicle routing problems](rsi-v23/README.md). We also report [40 symmetric TSP instances](rsi-v21/README.md) separately. The [432 PSPLIB scheduling models](rsi-validation/README.md) keep their own comparison. Black-box optimization has a comparison on 600 COCO BBOB problems. No optimality proof applies to that cell. **Of 59 cells, 12 are complete, 31 partial and 16 not measured.**

**How the feedback is used.** The scorecard gives the next round four kinds of information: failure causes, the gap to peer solvers, results by size and the distance from the reference. A model can appear under more than one. The [proposer](../tools/rsi/agent_propose.py) receives the same data, with stage times and a model-by-model list for development models.

| Version and test set | Cause | Models |
| --- | --- | ---: |
| v16 · 98 Netlib models | Factorization limit or singular basis | 7 |
| | No usable optimal basis | 3 |
| | Internal time limit | 2 |
| v19 · 64 MIPLIB models | No optimality proof | 62 |
| | Solution more than 1% from the reference | 34 |
| | No verified solution. MIPLIB lists 2 as infeasible. On 17 no candidate point was proposed | 17 |
| | No finite lower bound | 1 |
| | Bound no better than the variable ranges | 6 |

| Against COPT and HiGHS, same limits | Models |
| --- | ---: |
| LP: a peer solves it, v16 has no proof | 11 |
| LP: v16 has a proof, no peer solves it | 0 |
| MILP: a peer has a solution, v19 has none | 12 |
| MILP: a peer has a better solution | 32 |
| MILP: a peer is within 1% of the reference, v19 is not | 20 |
| MILP: a peer reports an optimum, v19 has no proof | 10 |
| MILP: a peer reports infeasibility, v19 concludes nothing | 1 |
| MILP: v19 has a better solution | 8 |
| MILP: only v19 has a solution | 0 |

Peer answers are reported floating-point values with no exact replay. A reported optimum is not a proof.

| Linear programs · variables | Models | Proved optimal | Proved within 1 s |
| --- | ---: | ---: | ---: |
| 1–512 | 34 | 34 | 34 |
| 513–2048 | 34 | 31 | 31 |
| 2049+ | 30 | 21 | 16 |

| Integer programs · variables | Models | With a solution | Within 1% of the reference | Proved optimal |
| --- | ---: | ---: | ---: | ---: |
| 1–512 | 21 | 18 | 8 | 2 |
| 513–1024 | 9 | 6 | 2 | 0 |
| 1025–2048 | 17 | 11 | 0 | 0 |
| 2049–3072 | 17 | 12 | 3 | 0 |

| v19 solution against the reference optimum | Models |
| --- | ---: |
| Matches the reference | 9 |
| Within 1% | 4 |
| Between 1% and 10% | 15 |
| Between 10% and 100% | 17 |
| More than 100% away | 2 |
| No solution | 17 |

**Limitations of the early scorecard.** The following gaps applied at the time. The [final protocol](benchmarks/final/README.md) lists the current tracks and budgets.

- **Target times.** Inside v12 and v16 the first solution and the 1% gap are invisible. Only stage ends are timed.
- **Time limits and memory.** Every result uses one thread and one 10-second limit. No 1-second or 60-second comparison exists, and memory is not recorded.
- **Test-set bias.** The integer panel holds the 64 smallest of 240 models. All 98 Netlib models have been used, so LPs have no fresh unseen models.
- **Failure diagnosis.** Integer programs have stage stop reasons only. Why no candidate point appears is unknown, and models are not grouped by constraint structure.
- **Peer coverage.** COPT's size-limited mode refused 31 larger models. The peers did not alternate with v16 and v19, so times are indicative. Gurobi, CPLEX and SCIP are absent.
- **The other four families.** The TSP panel is frozen. Other combinatorial applications still need consistent evaluations. All four families lack matched peers and failure diagnoses.
- **The product.** The scorecard measures research versions. The `oa` command line is not on it.

**Research goals from round 22.** Use the scorecard to select a recurring failure. Bundle complementary algorithm changes in one round. Freeze a target for the size of the gain and a minimum number of models that must improve on every repeat. Aim to halve median reference deviation or certified gap, resolve at least a quarter of the outstanding cases, or reduce total time by 20% at unchanged quality. Define the metric and budget for the selected problem family in its protocol. Retain verified endpoints, report failures and time costs, and record missed targets without lowering them.

Show the proposer only aggregate results for held-out models. Test the target separately on regressions and a fresh public panel. After evaluation, move the held-out cases into regression. Keep answers and the independent checker outside the candidate’s reach.

### Which problems need attention first?

The following priorities describe the early research panels. **Prioritize better integer solutions and tighter bounds within the same time, while expanding LP coverage.** An LP failure can block a whole branch-and-bound tree. We rank work by failures on public models, missing proofs and how many solver paths could benefit. Each benchmark has its own budget and success criterion.

| Priority | Evidence behind the decision | Next test |
| --- | --- | --- |
| 1 · General MILP | v19 produced 46 verified intervals on 64 MIPLIB models. Two closed. One solution lacks a finite bound and 17 models lack solutions, including two listed as infeasible. | Keep all 46 intervals and remaining endpoints, supply the missing bound, certify infeasibility and measure time to the same quality on fresh models. |
| 2 · Continuous LP | v16 proved 86/98 Netlib optima. | Retain the 86 proofs and distinguish factorization limits from singular bases. Measure search and replay separately on new public models. |
| 3 · Nonconvex optimization | The smallest of [102 continuous nonconvex QPLIB models](benchmarks/nonconvex.csv) has 17 variables. Our current limit is eight. | Read quadratic constraints and certify global bounds at larger sizes. Retain the four known regressions from the [polynomial study](rsi-validation/README.md). |
| 4 · Combinatorial optimization | On [154 CVRPLIB problems](rsi-v23/results.csv), 152 lack a certified 1% gap. On [40 TSP instances](rsi-v21/results.csv), three tours matched the optimum without a proof and `kroB150` missed by 13. Scheduling still has [29 losses in 432 trials](rsi-validation/schedule-summary.csv). | Retain all 36 proofs and compare against specialist solvers on larger fresh instances with the same budget. Extend assignment and knapsack sizes, and compare routing against PyVRP with identical time limits on new models. |
| 5 · Convex QP | Both methods proved the [11 earlier cases](rsi-tracks/README.md). All 126 additional Maros–Mészáros QPs exceed current limits. | Expand sparse matrix and bound handling. Verify KKT certificates on the original variables and report numerical failures. |
| 6 · Black-box search | [Diagonal CMA-ES](rsi-validation/README.md) beat differential evolution in 1,464 of 1,800 trials but lost more often on F11 and F23. | Retest those functions with new seeds and equal evaluation budgets. Report target attainment separately from optimality proofs. |

## 3. Next steps

Test the [two groups of milestones](#five-milestones-for-the-next-rounds) independently. Can a first-time user obtain and verify a plan unaided? Can maintainers trace a candidate through consent, review, release and rollback? The phases below group technical tasks and evidence for those releases.

### How will we judge a faster method?

For each problem family, fix the public test set, hardware, threads, seeds, deadlines, quality targets and acceptable performance variation before selection. Compare **quality at equal time** and **time to equal quality**. Retain a speed improvement only if it preserves the required evidence and coverage. If stronger guarantees cost more time, record both results and judge the trade-off against the agreed budget. Keep timeouts and failures in the totals.

### Phase 1 · Have RSI develop algorithms and proofs together

- [ ] **State a testable mathematical claim for each candidate.** Publish the input assumptions, algorithm, correctness theorem, proof or outstanding proof obligations, certificate generation method and known counterexamples. Heuristics can propose feasible points. Pruning decisions, bounds and optimality claims each need supporting evidence.
- [x] **Prove executable algorithms.** [Lean](formal-verification.en.md) checks the finite-domain optimizer and selected v35–v38 algorithms. [CI](../.github/workflows/formal-proofs.yml) audits them with the LP, integer branching and normalization theorems.
- [x] **Compare selected production algorithms.** [Equivalence theorems](formal-verification.en.md#production-equivalence) cover extracted Rust and Python arithmetic, certificate checks, splits, inventory relaxation and candidate updates. Lean checks promotion and restricted expression translation. CI replays the previous overflow witness.
- [ ] **Verify the path from input to the shipped program.** Verify source extraction into restricted syntax trees, parsing, complete search and certificate traversal under explicit machine, resource and runtime assumptions. Distinguish guarantees over the rationals from those over the reals.
- [ ] **Start with a reusable theorem.** Use the bilinear model `st_e01` to test automatic recognition of the theorem's assumptions, certificate generation and proof replay. Attempts to reuse the proof after tampering with the point, variable bounds or objective direction must fail. Document which code still needs to be trusted at each step.
- [ ] **Run every round through one harness.** Give candidates one interface that takes a model and returns a witness. Share one benchmark registry and one checker entry point across rounds. A round then needs a candidate and a frozen configuration. Run three consecutive rounds with one command each and record rejection reasons privately unless the user opts to share them.
- [x] **Hand the scorecard to the proposer.** The [proposer](../tools/rsi/agent_propose.py) reads the [scorecard data](scorecard/scorecard.json) every round: the state and result of each family and dimension, failures counted by cause, results by size, the gap to COPT and HiGHS and a model-by-model list for development models. Held-out models appear as totals only, which a [test](../tests/rsi/rsi_agent_smoke.py) checks.
- [ ] **Review algorithm changes and verification rules separately.** Freeze the checker version for each round. Require a mathematical proof, positive tests and tests with invalid certificates for each proposed verification rule. Review the rule independently before using it in subsequent experiments. Explain rejections to the contributor.

### Phase 2 · Check modeling accuracy and measure product gains

- [ ] **Build a test set for multi-turn modeling.** Start with shift scheduling, production planning and project selection. For each conversation, annotate confirmed requirements, open questions, acceptable models and counterexamples. Cover units, negation, integrality, hard and soft constraints, and changes of mind. Track missed questions, invented values, unintended changes to earlier requirements and the number of turns needed to complete the model.
- [ ] **Show users what changed in the model.** Link conditions to the user's own words, show the before-and-after differences and flag unconfirmed assumptions. Check that unrelated constraints stay intact, undo restores the previous version and the assistant cannot answer from an old model while clarification is pending.
- [x] **Check solution quality when no reference answer exists.** Both the [protocol](../tools/rsi/protocol.py) and [release checks](../tools/rsi/registry.py) compare the optimization direction and verified objective values. The [regression tests](../tests/rsi/rsi_registry_smoke.py) include counterexamples for maximization and minimization.
- [x] **Verify reports offline.** [Routine CI](../.github/workflows/checks.yml) checks whether the RSI HTML report is up to date and recomputes the LP summary from all timing records and the archived, compressed exact certificates.
- [x] **Compare the product, v2 and v3 under default settings.** Run each version five times per case on all 45 cases and repeat after an independent rebuild. The lab and `oa solve` with internal verification have separate timings. All [2,700 samples](rsi-history/rsi-defaults.csv) are available.
- [x] **Update the report.** The [RSI report](rsi.en.html#defaults) compares both builds and includes per-case timings, proof levels and the effect of excluding the two dominant cases. It also retains the historical estimates.

Consider a modeling test that starts with “Each shift needs two people.” The assistant should first ask whether a third person can work the same shift. If the user says “at least two,” a three-person shift should be feasible whenever the other conditions allow it. If the user changes that to “exactly two,” the same shift should become infeasible. Both models could yield the same minimum payroll, so checking the optimal value alone could miss this error.

### Phase 3 · Solve larger problems within the same budget

- [x] **Establish public benchmarks.** [Four public catalogs](benchmarks/README.md) include prior use, input hashes, all exclusions and 444 archived trials. Generated benchmarks serve as separate diagnostics and scaling tests.
- [x] **Freeze the full evaluation and run both linear tracks.** The [protocol](benchmarks/final/README.md) covers 12 tracks. The 30-second runs cover [98 Netlib LPs](benchmarks/final/netlib-v60-30s.csv) and [240 MIPLIB models](benchmarks/final/miplib-v57-30s.csv). The [earlier peer study](peers/README.md) had a smaller panel.
- [ ] **Evaluate every affected track in full.** Freeze the binary, budgets and independent checker. Report unsupported inputs, timeouts, errors and regressions. To claim an overall gain, complete the ten remaining tracks too. Record time to feasibility, a certified 1% gap, proof and independent acceptance.
- [ ] **Measure scaling and diagnose failures.** Compare peak memory and quality at multiple time limits by model size. Trace missing points and weak bounds to the stage and structure involved.
- [ ] **Test generalization independently.** Reserve fresh problems by application and source before tuning. Keep previously used models as regressions. Report holdout results separately from full-track comparisons.

- [x] **Certify integer solution quality.** [Round 7](rsi-v7/README.md) checks LP prices and integrality-based rounding. On 60 generated models it added 28 certified intervals, including 14 new optima.
- [x] **Prove more public LP optima.** In [round 6](rsi-v6/summary.json), the experimental solver retained all four earlier proofs and added 14 on 27 Netlib LPs. Eight came from 17 additional models, exceeding the target of four. The CLI now uses its basis selection method for recovery.
- [x] **Verify explicit LP bounds.** [Round 9](rsi-v9/README.md) supports finite bounds, fixed and free columns, and ranged rows. It checks original coordinates, including the cost of fixed variables, and retains every v6 Netlib proof.
- [x] **Close packing gaps.** [Round 8](rsi-v8/README.md) proved all 14 previously open packing optima and added 11 proofs on fresh cases. Public integer proof coverage did not improve.
- [x] **Use checked LP bounds in mixed-integer search.** [Round 10](rsi-v10/README.md) checks both sides of each integer split against the original model, including the boxes left open at the search limit.
- [x] **Expand sparse MILP coverage.** [Rounds 11 and 12](rsi-v12/README.md) checked 28 lower bounds and 21 feasible points, with three independent runs per model and version.
- [x] **Expand exact proofs and integer search.** [Rounds 15 and 16](rsi-v16/README.md) reproduced or added 86 proofs on 98 Netlib models. [Rounds 17–19](rsi-v19/README.md) checked each stage on 64 MIPLIB models and retained every earlier point and bound.
- [x] **Test symmetric TSP proofs on fresh models.** The [two rounds](rsi-v21/protocol.json) used two old and six related instances for development and 32 for held-out testing. Keep all 40 for regression.
- [ ] **Strengthen weak bounds.** Test residual and cover cuts on MIPLIB. Keep the 12 correlated knapsacks with 64 items and profit equal to weight plus 10 as regression tests for integer rounding and cover inequalities.
- [x] **Prove more 0–1 knapsack optima.** On 180 fresh synthetic problems, [round 5](rsi-v5/README.md) raised the number of verified optima from 133 to 145. Lean verifies a [49-node proof](rsi-v5/example.lean) for one of the 60 separate regression cases.
- [x] **Evaluate five solver tracks independently.** The [211-entry experiment](rsi-tracks/README.md) includes all 45 historical regressions, two runs per method and replayable evidence. The lab retained the LP/MILP, polynomial, combinatorial and black-box candidates. The convex QP candidate had no gain on training cases. See the [proof counts](rsi.en.html#tracks).
- [x] **Match scheduling budgets.** At 64 constructions each on [48 J30 instances](rsi-tracks/schedule.csv), LNS won 18 and lost 4 against random restarts. Constraint propagation closed 7 more LNS bounds.
- [x] **Report combinatorial studies by application.** Publish separate evidence for [knapsack, assignment and TSP](rsi-tracks/README.md), [project scheduling](rsi-validation/README.md) and [vehicle routing](benchmarks/cvrp/README.md). Keep heuristic quality and independent bounds separate.
- [x] **Reconstruct historical timing.** The [Netlib curve](benchmarks/deadlines.svg) shows 11 proofs each at 100 ms and 25 versus 42 at one second for v6 and v9. [Paired timings](rsi-history/quality-time.csv) split solve time from external checks and show the median and P90.
- [ ] **Record when each target is reached.** On unused public problems, compare time to the first feasible solution, a specified gap, a proof and independent verification. Publish quality curves by size and failure counts. Compare heuristics at fixed deadlines and include evaluation counts for black-box methods. Keep previously used cases for regression.
- [ ] **Test harder nonconvex and discrete cases.** Narrow the HS71 bound and extend the search to mixed-integer polynomial models. Investigate the four losses to random restarts on the initial 48 schedules and the 29 losses on the [432 additional schedules](rsi-validation/schedule.csv). Test longer tours on fresh inputs. Keep exact proofs separate from reference matches.
- [ ] **Validate black-box generalization.** Extend the [600-problem study](rsi-validation/bbob-summary.json) to new COCO instances and seeds, larger dimensions and several evaluation budgets. Report target attainment and dispersion across seeds.
- [x] **Expand continuous LP support.** The [exact sparse revised simplex implementation](../crates/solver-core/src/sparse.rs) reuses primal-dual and Farkas certificates for the original model. An independent rational arithmetic implementation rechecks the proofs, and HiGHS provides a numerical cross-check.
- [ ] **Expand comparisons with open-source and commercial solvers.** Extend the matched COPT and HiGHS run to fresh models and longer budgets. Where licenses permit, add Gurobi and CPLEX for linear and integer models and BARON for nonconvex problems. Fix versions, hardware, threads, memory, tolerances, seeds, presolve rules and time limits. Retain import failures, timeouts, errors and unknown outcomes. Report full-set coverage first, then runtime distributions on problems all solvers can solve.
- [ ] **Measure time to verified optimality.** Separate solver-reported status, independently checked feasibility and bounds, exact certificate coverage and formal proof coverage. Time model loading, search, certificate generation and replay separately. Publish total time, certificate size and the number of invalid certificates accepted. Flag results without supporting evidence.
- [ ] **Set aside independent evaluation cases before tuning.** Keep the existing 45 cases for regression tests. Before tuning again, freeze a separate set of unused instances along with their splits, sources, reference values, tolerances and content hashes. Break down results by model type, size and difficulty. Explain why each unsupported public problem falls outside the modeling scope. Never report results on a truncated model as scores for the original.
- [ ] **Test solver changes one at a time.** Isolate the effects of wider input support, fraction reduction, exact basis refactorization and rational reconstruction from floating-point bases. Then compare integer branching orders and bound tightening. Replot the scaling curves with the same inputs, seeds and two-second budget. Check whether the 32-variable sparse LP group sees fewer than 9 arithmetic failures in 10 runs and whether the 48- and 64-variable binary groups improve on their current optimality proof counts of 1/10 and 0/10 respectively.
- [ ] **Strengthen proofs for nonconvex problems.** Extend the successful 2–8 dimensional double-well trials to less structured problems. Record how many additional global bounds can be verified, the resulting gaps and the certificate sizes. Before adding sum-of-squares certificates to the product, separately review the verification protocol, tests for invalid certificates and compatibility. Keep the current RSI checker frozen.
- [ ] **Decide which candidates to keep after each round.** Document the mathematical reasoning, conditions of use, budgets, measured changes and regressions for each candidate. Prioritize justified equivalence transformations and pruning rules. Heuristics can suggest better feasible points. Excluding any region of the search space still requires verifiable evidence.

For native Rust patches, continue using the [existing acceptance rules](rsi.en.md#how-a-candidate-qualifies). Every case must retain at least its previous level of proof. Neither certified gaps nor deviations from public reference values may increase. When proof quality is unchanged, the sum of per-case median times on the training set must fall by at least 5%. Holdout coverage must hold steady or improve, and total holdout time may increase by at most 10%. State the limits of any gains confined to a few instances.

### Phase 4 · Deliver verified improvements to users

- [x] **Integrate the first five Rust searches.** [Compare both CLI builds](rsi.en.md#cli-integration) on 45 controls and 240 knapsacks with the original independent checker.
- [x] **Port selected methods from v6–v23.** The [Release tests](rsi-history/native-release.csv) cover LP certificate recovery, integer search and bounds, tours and vehicle routing. The [control runs](rsi-history/native-controls.csv) also check the earlier knapsack improvements.
- [ ] **Expand the native solver.** Raise the MILP input limit from 64 to 1,024 variables and improve routing bounds. Rerun the public panels with the released binary and compare them with the research results.
- [ ] **Test the full workflow with first-time users.** Ask people without optimization training to describe a decision in English or Chinese, correct a constraint, review the solution and explain its guarantee. Record unassisted completion rates, the steps that needed help and how often participants mistook feasibility for optimality.
- [ ] **Let third parties check published results.** Supply each public example with its original model, certificate, checker version and commands. Verify the claim on a second machine without running the search or using an AI service. Check that swapping in a different model invalidates the original certificate.

- [ ] **Test voice input on real devices.** Use microphones on macOS and Linux to test denied permissions, cancellation, timeouts and draft editing. Check transcription of “at least,” “at most,” “cannot,” numbers and units. Confirm that users can correct the draft before submission and that temporary recordings are removed afterward.
- [ ] **Complete the release checks for candidates.** Use independent CI to run tests for seven Rust packages and the protocol regression suite. Retain test provenance, logs and binary hashes. Generate attestations and a release manifest with [registry.py](../tools/rsi/registry.py), verify the code and policies actually merged, and keep a baseline for rollback. Continue using the original solver if the candidate fails the checks.
- [ ] **Validate the first binary release.** Manually trigger the [four-platform build](../.github/workflows/release.yml). Install the actual archives in clean environments without Rust. Check command name conflicts, protection against failed upgrades, example solves and certificate replay. Follow the [release guide](releasing.en.md) and verify download paths after publication. Preparation for the original solver's first release can proceed alongside the RSI experiments.

### Phase 5 · Private RSI and community contributions

- [ ] **Test user-controlled experiments.** Start from a confirmed model and a stable baseline. Show what each provider receives. Limit time and calls, isolate candidate code from credentials and the checker, then replay the result. Changing the problem or checker invalidates the comparison.
- [ ] **Check consent on each submission.** Test accepting, declining, canceling and leaving the question unanswered. Verify the development submission matches the approved preview. A changed patch requires a new preview. Keep a rejected or unshared algorithm available locally.
- [ ] **Test the release decision.** Reproduce a contribution on a clean machine. Demonstrate a failed check, a passing candidate that maintainers decline and an approved change. Confirm only the approved revision ships and test rollback.

## 4. What the proof establishes

**An algorithm guarantee applies to a class of inputs.** For any 0–1 knapsack with weights `wᵢ`, values `vᵢ`, capacity `W` and any price `p ≥ 0`, every feasible selection satisfies

```text
Σ vᵢxᵢ = p Σ wᵢxᵢ + Σ (vᵢ − p wᵢ)xᵢ
       ≤ p W + Σ max(0, vᵢ − p wᵢ).
```

The budget bounds the first term. Each binary choice contributes at most the positive part of its surplus to the second. This proves the upper-bound rule for every such problem. **An instance certificate** supplies the data for one check. In the [example above](#from-a-spoken-request-to-a-proof), `p = 3` leaves a surplus of 1 only on B. The bound proves optimality because a verified selection reaches it. A loose bound alone cannot prove that the search found the best solution.

Suppose a feasible plan costs `U` and we can prove that every feasible plan costs at least `L`. Then `L ≤ minimum cost ≤ U`. The greatest possible saving is at most `U − L`. Equal bounds prove global optimality. A feasible point alone leaves this gap unknown. Black-box trials without further structural assumptions can report only the sampled outcomes.

The [bilinear example](formal-verification.en.md#check-one-global-optimum) illustrates how a [Lean proof](project/StE01.lean) can cover a family of problems. The example uses a manually transcribed model. [Earlier formal work](formal-verification.en.md) also covers theorems for LPs over the rationals and complete integer branching trees. End-to-end proof of JSON parsing, model translation, Rust arithmetic and the full checker remains open. The product uses an independent Rust checker. The mathematical result applies to the model as written. Users still need to confirm that it captures their requirements.

When updating this plan, link each completed task to reproducible tests, data or a release record. Keep the two language editions in sync. If the homepage or reports need an update, follow the [rebuild and preview instructions](deployment.md#preview-and-update). Count experimental candidates as user-facing capabilities only once the product code enables them.
