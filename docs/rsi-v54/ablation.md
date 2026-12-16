# v54 · Which step closes the knapsack gap?

[简体中文](ablation.zh-CN.md) · [Summary](ablation.json) · [Per model](ablation.csv) · [Evidence and timings](ablation-trials.jsonl.gz) · [Reproduction code](../../tools/benchmarks/ablation54.py)

**Both exact scans proved all six archived knapsacks optimal.** Starting from a better plan reduced tail subsets visited by 29.31% but added about 40 ms to total search time. These are the [six open v53 cases](../rsi-v53/external.md), all with 100 binary variables and five resources. They were used for development and excluded from the v54 transfer decision.

| Method | At reference | Optimal | Gap ≤ 1% | Mean gap | Tail subsets visited | Search s | Replay s |
|---|---:|---:|---:|---:|---:|---:|---:|
| v53 archive | 2 | 0 | 4 | 0.730586% | — | — | — |
| v53 plan with rounded LP prices | 2 | 0 | 4 | 0.864980% | — | 0.004 | 0.019 |
| Two-block plan with the same prices | 6 | 0 | 6 | 0.514001% | — | 0.409 | 0.020 |
| Exact scan from zero | 6 | 6 | 6 | 0% | 218,405 | 1.009 | 0.591 |
| Two-block plan then exact scan | 6 | 6 | 6 | 0% | 154,390 | 1.049 | 0.608 |

The table reports positive profits and upper bounds, reversing the MPS minimization sign. Gap is the bound minus profit, divided by the larger of one and absolute profit. Published references are feasible values. Matching one provides no proof by itself.

The [two-block heuristic](../../tools/rsi/advance/coreprimal54.py) alternates items between two groups in increasing order of absolute reduced cost. Each group keeps up to 24,576 low-penalty deviations on these models. The search orders right-hand candidates by profit, intersects packed masks for capacity limits and checks the winning pairs against integer capacities. Incomplete neighborhoods can miss better plans. Only verified plans can raise the profit threshold for the [exact scan](../../tools/rsi/advance/scan54.py). Each tail subset represents a separate query over the 13-item core. A replay must exclude every better completion allowed by the proof budget.

The v53 line takes the smaller profit and larger profit bound over two archived CLI runs. The other four lines each use a single in-process trial per model with one continuous HiGHS LP and a 20-second guard. The two scan variants alternate order across models. Times sum all six cases. Replay includes parsing the original MPS bytes. The small timing difference needs additional trials to establish a speed effect. The 29.31% figure counts visited subsets only.

## Reproduce

From the repository root, the first command checks the pinned archives and tables offline. Download the v53 input cache before exact replay. New collection also needs highspy 1.10.0 and NumPy in the configured Python environment.

```sh
python3 -S -m tools.benchmarks.ablation54 --check
python3 -S -m tools.benchmarks.external53 --download
python3 -S -m tools.benchmarks.ablation54 --replay
"$OA_MPS_PYTHON" -m tools.benchmarks.ablation54 --collect artifacts/v54/ablation-repeat
```
