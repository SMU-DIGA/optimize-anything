# Vehicle routing heuristics on CVRPLIB X

**English** · [简体中文](README.zh-CN.md) · [Cases](instances.csv) · [Per-model results](results.csv) · [Summary](summary.json) · [Other benchmarks](../README.md)

The [follow-up study](../../rsi-v23/README.md) tests a larger search and new bounds on these 100 cases, plus 54 unseen XML100 cases. It also includes three-seed comparisons with PyVRP.

**15 December 2026.** On all 100 public X instances, iterated local search produced shorter feasible routes than our Clarke–Wright plus 2-opt baseline. The median excess distance over the published reference fell from **5.40% to 4.13%**. Median runtime rose from **5.71 to 21.68 ms**. None of the results matched a reference or proved optimality. This is a new experimental combinatorial track. The product CLI is unchanged.

## What did each step contribute?

| Method | Verified twice | Median excess | Mean excess | Worst excess | Median time | Shorter / tied / longer vs previous |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Clarke–Wright + 2-opt | 100/100 | 5.40% | 5.66% | 11.12% | 5.71 ms | — |
| Add cross-route search | 100/100 | 4.68% | 5.11% | 10.50% | 7.15 ms | 100 / 0 / 0 |
| Add iterated search | 100/100 | 4.13% | 4.52% | 10.41% | 21.68 ms | 79 / 21 / 0 |

![Median excess distance and runtime across five groups of CVRPLIB X instances](coverage.svg)

We retained the candidate for research under the [frozen protocol](protocol.json). Both runs had to verify on all 100 instances. No instance could get worse than the baseline, and the median gap had to drop by at least one percentage point. The measured drop was 1.27 points. Each method starts from the preceding solution and only keeps improvements. This design prevents cost regressions on completed searches. The comparison measures the gain from spending more time on the same starting solution. It does not establish superiority at equal elapsed time.

On the 10 models with 801–1,000 customers, the iterated method took a median 144.20 ms and had 3.84% median excess distance. The groups differ in location patterns, demand and capacity. The plotted lines describe the sample, with no extrapolation beyond 1,000 customers.

## Which models and rules?

We downloaded all 100 instances and the corresponding reference routes in [CVRPLIB Set X](https://galgos.inf.puc-rio.br/cvrplib/en/cvrp/instances), introduced by [Uchoa et al.](https://doi.org/10.1016/j.ejor.2016.08.012). The set has 100–1,000 customers per instance. The [manifest](instances.csv) pins the source URLs and SHA-256 hashes of both original files. CVRPLIB marks 61 references as optimal. The remaining 39 are best known with no such designation. We checked every published route for feasibility and cost. We did not independently verify the library's optimality labels.

The [DIMACS CVRP rules](https://dimacs.rutgers.edu/programs/implementation-challenges/vehicle-routing/implementation-challenge-vehicle-routing/capacitated-vrp) allow any number of vehicles. Each route leaves and returns to one depot. Every customer must occur exactly once and the load of each route must fit one vehicle. Minimize total length, rounding each Euclidean edge to the nearest integer. The `k` in a filename is not a fleet cap. This comparison uses final solution quality and runtime, separately. DIMACS uses a controller and a time-dependent primal integral. We claim no competition score or commercial comparison.

The [Rust worker](../../../tools/benchmarks/cvrp/worker.rs) runs three deterministic methods.

1. Join feasible route endpoints in decreasing order of distance saved by joining. Reverse segments within each route using 2-opt.
2. Perform up to eight sweeps over route pairs. Consider relocating one or two customers, swapping customers and exchanging route tails with 2-opt*. Check loads and improve within routes again.
3. Try eight spatial removals and repairs. Reinsert customers at the cheapest feasible positions, optionally opening a route. Repeat local search and retain the shortest solution seen.

Each model ran twice per method, 600 fresh serial processes on one machine with one thread. The second pass reversed the method order. The 5 s limit includes startup, reading the original `.vrp` and writing the result. No solution files or reference costs enter the worker. Replay is outside the timer. Repeats measure reproducibility and timing variation, with no independent random seeds. The [run manifest](run.json) identifies the binary and environment. All 100 cases now count as exposed.

## Which guarantees can we check?

For each model we report the **larger verified cost** `U` across the two trials. Runtime is the median of per-model two-run medians. The reference gap is `100 × (U / B − 1)` for published distance `B`. On the 61 cases marked optimal, the iterated median was 4.12%. On the 39 others it was 4.27%. An unproved reference can underestimate the actual distance from optimum.

The [route checker](../../../tools/benchmarks/cvrp/verify.py) reads the original input independently. Customer labels `1…n` correspond to file nodes `2…n+1`. It rejects duplicate, missing and invalid customers, capacity violations and cost discrepancies. [All submitted routes](routes.jsonl.gz) are available for replay.

A separate [lower-bound check](../../../tools/benchmarks/cvrp/bounds.py) derives an integer `L` from two arguments. The larger bound gives `L ≤ optimum ≤ U`.

- **Incident edges.** Each customer has two incident edges. Count the two cheapest possible incident lengths, allowing the depot edge twice for a singleton. At least `ceil(total demand / capacity)` trips are necessary. Count that many shortest depot edges twice, since each customer can supply at most two depot edges. Halve the sum of customer and depot contributions and round up.
- **Capacity and distance.** Rounding can break the triangle inequality. We supply nonnegative integer labels `p` with depot label zero and check `|pᵢ − pⱼ| ≤ dᵢⱼ` on every edge. Each route costs at least twice its maximum label. Its demand-weighted sum of labels is at most capacity times that maximum. Thus `ceil(2 Σ qᵢ pᵢ / capacity)` is a lower bound. The checker needs no assumption that the labels are shortest paths.

For `X-n101-k25` the iterated solution costs 28,677, the reference costs 27,591 and our lower bound is 22,165. The solution is 3.94% above the reference. Our independent evidence still allows an improvement of up to 6,512 distance units. Across all 100 models the median of `100 × (U / L − 1)` was **26.69%**. Closing this wider interval is a separate research goal. Only `U = L` counts as our own optimality proof.

## Reproduce and audit

Use Python 3.10+ from the repository root. Offline checks validate source hashes, order, completeness and archived verdicts, then rebuild the tables. To recalculate every load, distance and lower bound, fetch original files and use full replay. The [verdicts and potential vectors](checks.json.gz) are stored separately from the routes. If an upstream reference changes, the pinned hash rejects it.

```sh
python3 -S -m tools.benchmarks.cvrp.experiment --check
python3 -S -m tools.benchmarks.cvrp.audit
python3 -S -m tools.benchmarks.cvrp.plot --check
python3 -S -m unittest discover -s tests/benchmarks -p 'test_cvrp*.py'
python3 -S -m tools.benchmarks.cvrp.catalog --fetch
python3 -S -m tools.benchmarks.cvrp.audit --full
```

For new timings, install current stable Rust and use a new output directory. Replays can differ in elapsed time.

```sh
python3 -S -m tools.benchmarks.cvrp.experiment --run artifacts/benchmarks/cvrp/replay-01
python3 -S -m tools.benchmarks.cvrp.audit --directory artifacts/benchmarks/cvrp/replay-01 --full --write
```

Future comparisons should reserve other public families, measure quality at common deadlines against established routing solvers and evaluate randomized methods across several predeclared seeds. The existing [TSP, assignment and knapsack experiments](../../rsi-tracks/README.md) and [scheduling experiments](../../rsi-validation/README.md) have their own objectives and budgets.
