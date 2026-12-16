# RSI v42 · Does a second starting plan earn its share of the search budget?

[中文](starts.zh-CN.md) · [Protocol](starts-protocol.json) · [Costs](starts.csv) · [Summary](starts.json) · [Code](../../tools/benchmarks/starts42.py)

**The proposed rule helped on one problem, tied on six and hurt on five.** In [v41](../rsi-v41/README.md), the cheapest intermediate solution on one problem led to a worse final plan than several earlier solutions. This experiment asks whether selecting one such alternative in advance helps across all 12 previously seen production and disassembly models. These are diagnostic results. The CLI and v42 acceptance decision are unchanged.

## Two searches per strategy

* We saved the v27 solution and every strict improvement from v28 neighborhood and branch search. The [shared pool](starts-pool.json.gz) contains 152 checked vectors. Its 107,646 LP calls are common setup, counted separately. We froze the pool and rule before running the comparison.
* A is the cheapest plan. For each earlier plan i, count its integer coordinates that differ from A. Multiply this count by its rank in order of improvement, starting at 1 for the most expensive. B maximizes the product, breaking ties in favor of the cheaper plan. A remains eligible with score zero. All 12 models had distinct A and B.
* Each slot runs an LP neighborhood search from its own input. Free a connected set of integer decisions, branch on fractional values and allow all continuous quantities to change. Each slot uses one root relaxation and 2,299 further LP solves, including infeasible attempts. Each strategy gets **4,600 LP solves per model**, 55,200 in total. We counted actual solver calls. The simplex iterations and elapsed times can differ. This test cannot rank CLI speed.
* The score is the cheaper of the two verified final plans. Each of the four start and seed combinations ran once per model. Reusing matching slots across rows gives the paired comparisons below. The last row checks sensitivity to seed assignment and stays separate from the main result.

| Strategy | Seed 42 | Seed 43 | Cheaper / tied / dearer than control | Median cost change |
|---|---|---|---:|---:|
| Control | A | A | — | — |
| Primary | A | B | 1 / 6 / 5 | 0% |
| Sensitivity | B | A | 2 / 7 / 3 | 0% |

On lots-1 the primary strategy saved 0.92%. On salvage-5 the cost rose from 5,939 to 6,841 (+15.19%). Replacing A under seed 43 displaced the best path. On salvage-4, reversing the seed assignment reduced cost from 5,886 to 5,310. Picking the better assignment after seeing the results would exceed the budget. The test suggests comparing an adaptive allocation to this fixed split, with all exploratory LP calls charged against the same cap.

## Reproduce

From the repository root, use [the v41 Python environment](../rsi-v41/README.md) for the final command. The first two commands need only the standard library. Offline checks recompute costs from original model bytes and the [48 final vectors](starts-trials.json.gz), check recorded work and reconstruct every pairing. The numerical repeat reruns searches from the frozen pool and reproduced all 48 vectors locally with HiGHS 1.10.0 and NumPy 2.2.6. It does not regenerate the time-limited common setup.

```sh
python3 -S -m tools.benchmarks.starts42 --check
python3 -S tests/benchmarks/test_starts42.py
"$OA_MPS_PYTHON" -m tools.benchmarks.starts42 --repeat
```
