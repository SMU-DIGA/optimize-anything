# RSI v32–v34 · Integer search and proof quality

[中文](README.zh-CN.md) · [Install and use MPS mode](../rsi-v31/README.md) · [Protocol](protocol.json) · [Results](results.csv) · [Summary](summary.json)

**Default MPS search reached the three regression targets.** The [earlier LP run](../rsi-v31/results.csv) proved 89 of 93 optima. The fresh MILP run returned 32 verified solutions and 15 costs within 1% of the reference. Targets were 84, 30 and 15, each 90% of the corresponding [COPT count](../peers/README.md) rounded up. The same-machine COPT 9.0.1 results are earlier numerical reports. Exact integer proofs, infeasibility detection, unseen models and speed remain open.

| Method | Feasible / 38 | Within 1% / 36 | Optimal / 38 |
|---|---:|---:|---:|
| v30 fresh control | 28 | 13 | 2 |
| v32 | 32 | 13 | 2 |
| v33 | 32 | 15 | 2 |
| v34 default | 32 | 15 | 3 |
| v34 hybrid | 33 | 18 | 3 |
| COPT numerical report | 33 | 16 | 6 |

## What changed

- **v32** restored first solutions for graphdraw-domain, ic97_potential, neos-4338804-snowy and timtab1. The search chooses separating directions or repairs periodic differences, then solves for the remaining continuous quantities.
- **v33** decomposed inventory networks. The search matched the published values to six decimal places on exp-1-500-5-5 and neos-3627168-kasai and cut the cost of tr12-30 from 136765 to 133823.
- **v34** proved cod105 optimal. Binary labels and the original packing constraints ensure that any two selected labels differ in at least 6 of 11 positions. With M selected labels, total pairwise distance lies between 6M(M−1)/2 and 11M²/4, so M ≤ 12. A verified selection of 12 attains this bound. The verifier checks every potentially compatible pair and the original solution independently.

On the 36 models with a reference, 11 were within 1% for both default search and COPT. Four qualified only for default search and five only for COPT. Among 38 MILPs, COPT found a solution to csched008 where default search had only a bound. COPT also reported neos859080 infeasible. The v34 verifier cannot prove infeasibility. [v36](../rsi-v38/README.md) added this capability. These known inputs exclude models rejected by COPT's size limit.

## Reproduce

The installed Release executable was run on all 38 MILPs three times per mode. The 228 cold processes had one solver thread and a 10-second limit including input and export. Timeouts totaled 0. Two disjoint queues per mode ran concurrently. Each default run retained v30 and v32–v34 checkpoints. The hybrid run was separate, with the same budget. Both use HiGHS 1.10.0 for continuous LPs. Only hybrid also requests integer candidates from HiGHS. The checker works in exact arithmetic on the original input. A cost within 1% uses the worst run against MIPLIB v38 and gives no optimality guarantee.

```sh
python3 -S tools/rsi/advance/audit.py
python3 -S tools/rsi/advance/audit34.py
python3 -S tools/rsi/advance/audit34.py --full
.venv/bin/python tools/rsi/advance/audit34.py --cross
```

The first two checks use the archives alone. Full replay and cross-checks require the original benchmark cache. To collect fresh runs, use [panel.py](../../tools/rsi/advance/panel.py) with `--binary PATH --output NEW --family mip --shards 2` for each combination of `--mode default` or `--mode hybrid` and `--shard 0` or `--shard 1`. Copy protocol.json to a new score directory and run [audit34.py](../../tools/rsi/advance/audit34.py) with `--archive NEW --directory SCORES --cross`. Timed search can vary.
