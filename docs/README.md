# Documentation and repository map

**English** · [简体中文](README.zh-CN.md) · [Project overview](../README.md) · [Roadmap](plan.md)

The project develops algorithms for classic optimization problems and ways to verify their results. Start with a decision you need to make, then check which model the CLI accepts and what evidence it can return.

| File | Purpose |
| --- | --- |
| [Project overview](../README.md) | Try the solver and verify a first result |
| [Product and development plan](plan.md) | Follow a spoken request through to a proof, then see how users could [contribute algorithms](plan.md#how-a-hard-problem-can-improve-the-shared-solver) and how maintainers would review them |
| [Homepage generator](../tools/project_page.py) | Edit the [page components](../tools/project/) and [rebuild both language editions](deployment.md) |

## Use the solver

Start with the [user guide](guide.md) and [example models](../examples/). The [guarantees](optimization-guarantees.en.md) explain how to read a result. [Formal verification](formal-verification.en.md) describes the scope of the Lean proofs and how to replay them.

| Decision | CLI model and example |
| --- | --- |
| How much should we produce and ship? | Linear programming for [production](../examples/production.json) and [transport](../examples/transport.json) |
| Which projects or sites should we choose? | Mixed-integer linear programming for [project selection](../examples/projects.json) and [facility location](../examples/facility.json) |
| How should we split a resource with quadratic costs? | [Convex quadratic programming](../examples/quadratic.json) |
| Can we bound the best value across several local minima? | [Bounded nonconvex polynomial](../examples/nonconvex.json) |
| What fits, who does each job or which stop comes next? | [Knapsack](../examples/knapsack.json), [assignment](../examples/assignment.json) and [traveling salesperson](../examples/tsp.json) |

## Find an experiment

The research tools test additional algorithms and problem sizes. The [roadmap](plan.md) distinguishes experiments from planned changes to the CLI.

| Question | Report and evidence |
| --- | --- |
| What changed in each RSI round? | [Experiment log](rsi.en.md) · [Interactive report](rsi.en.html) · [Rounds 1–4 data and plots](rsi-history/) |
| How fast do we get a verified answer? | [Proofs by deadline](benchmarks/deadlines.svg) · [Solve and check times](rsi-history/quality-time.csv) · [Peer comparisons](rsi.en.html#peer-times) |
| Can branch-and-cut prove optimality? | [v43 public test](rsi-v43/README.md) · [Results](rsi-v43/external.csv) · [Replay](rsi-v43/external.md) |
| How complete is the evaluation that steers RSI? | [Evaluation scorecard](plan.md#evaluation-scorecard) · [Scorecard data](scorecard/scorecard.json) |
| How do COPT and HiGHS do on the same models? | [Peer run](peers/README.md) · [Per-model results](peers/results.csv) · [Protocol](peers/protocol.json) |
| Do earlier gains hold on new public benchmarks? | [Four collections and replay](benchmarks/README.md) · [Full results](benchmarks/results.csv) · [MIPLIB reader diagnostics](benchmarks/mip-diagnostics.csv) |
| How much shorter could the routes be? | [Rounds 22 and 23](rsi-v23/README.md) · [Quality and bounds](rsi-v23/curves.svg) · [PyVRP](rsi-v23/peers.csv) |
| Can we prove a tour is shortest? | [Rounds 20 and 21](rsi-v21/README.md) · [Tour comparison](rsi-v21/tours.svg) · [Proofs and time](rsi-v21/curves.svg) · [Results](rsi-v21/results.csv) |
| Can integer branching improve bounds and costs? | [Rounds 17–19](rsi-v19/README.md) · [Quality and time](rsi-v19/curves.svg) · [Per-model results](rsi-v19/results.csv) |
| How many Netlib optima have exact proofs? | [Rounds 15 and 16](rsi-v16/README.md) · [Deadlines](rsi-v16/curves.svg) · [Per-model results](rsi-v16/results.csv) |
| How close are the new integer solutions to the optimum? | [Rounds 13 and 14](rsi-v14/README.md) · [Quality and time](rsi-v14/curves.svg) · [Per-model results](rsi-v14/results.csv) |
| Can we verify solutions on larger MIPLIB models? | [Rounds 11 and 12](rsi-v12/README.md) · [Progress and time](rsi-v12/curves.svg) · [Reference gaps](rsi-v12/reference.csv) |
| Can a better MILP solution still have a large gap? | [Round 10](rsi-v10/README.md) · [MIPLIB comparisons](rsi-v10/results.csv) · [Scaling](rsi-v10/curves.svg) · [Split theorem](project/MixedV10.lean) |
| Which LP bounds can we verify? | [Round 9](rsi-v9/README.md) · [Netlib and new bounded LPs](rsi-v9/results.csv) · [Scaling](rsi-v9/curves.svg) · [Lean example](rsi-v9/example.lean) |
| Did stronger integer proofs improve the actual solutions? | [Round 8](rsi-v8/README.md) · [Packing results](rsi-v8/results.csv) · [Scaling](rsi-v8/curves.svg) · [Pruning theorem](project/PackingV8.lean) |
| How much can an integer solution improve? | [Round 7](rsi-v7/README.md) · [Bounds](rsi-v7/results.csv) · [Scaling](rsi-v7/curves.svg) · [Lean interval](rsi-v7/example.lean) |
| Which LPs now have an exact proof? | [Round 6](rsi-v6/README.md) · [Matched results](rsi-v6/results.csv) · [Scaling curves](rsi-v6/curves.svg) · [Lean example](rsi-v6/example.lean) |
| Which knapsack results have a proof? | [Round 5](rsi-v5/README.md) · [Individual runs](rsi-v5/paired.csv) · [Lean example](rsi-v5/example.lean) |
| How do we compare combinatorial methods? | [TSP, assignment and knapsack](rsi-tracks/README.md) · [Project scheduling](rsi-validation/schedule-summary.csv) · [Vehicle routing](benchmarks/cvrp/README.md) with [timings](benchmarks/cvrp/coverage.svg) and [bounds](benchmarks/cvrp/results.csv) |
| How well can we tune parameters with a fixed number of trials? | [Black-box optimization on COCO / BBOB](rsi-validation/README.md#600-coco-bbob-problems) · [Measured results](rsi-validation/bbob-summary.json) |
| How do results vary by problem type and size? | [Five solver tracks](rsi-tracks/README.md) · [Validation on 1,500 problems](rsi-validation/README.md) · [Scaling curves](rsi-validation/curves.svg) |
| How do the solvers compare on public problems? | [Scaling](scaling/README.en.md) · [Expanded tests](scaling/expanded/README.en.md) · [Commercial baselines](scaling/commercial/README.md) |

The [v4 search measurements](rsi-search-v4.csv) and [v4 default settings comparison](rsi-defaults-v4.csv) stay here because the [frozen control](../tools/rsi/track_control.py) reads them by path.

## Work on the project

| Task | Where to start |
| --- | --- |
| Change the solver | [Rust crates](../crates/) · [CLI](../crates/optimize-cli/) · [Certificate checker](../crates/solver-checker/) · [Lean proofs](../proofs/) |
| Run research experiments | [RSI tools](../tools/rsi/) · [Candidate patches](../tools/rsi/candidates/) · [Scaling tools](../tools/scaling/) |
| Run tests | [CLI and installation](../tests/cli/) · [Proofs](../tests/proofs/) · [RSI](../tests/rsi/) · [Scaling](../tests/scaling/) · [Documentation](../tests/public_docs_smoke.py) |
| Update the website | [Homepage sections](../tools/project/) · [RSI report templates and charts](../tools/rsi/reports/) · [Site assets](project/) · [Deployment guide](deployment.md) |
| Publish a release | [Release guide](releasing.en.md) · [Scripts](../scripts/) · [GitHub Actions](../.github/workflows/) |

Run commands from the repository root. Local experiment output belongs in `artifacts/`. Cargo writes builds to `target/`. Both directories are ignored by Git.
