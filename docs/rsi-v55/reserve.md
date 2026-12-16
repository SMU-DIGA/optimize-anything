# What if HiGHS gets ten full seconds of search?

[简体中文](reserve.zh-CN.md) · [Original comparison](external.md) · [Summary](reserve.json) · [Per-model data](reserve.csv) · [24 new runs](reserve-trials.jsonl) · [Code](../../tools/benchmarks/reserve55.py)

**The extra time raised HiGHS from one to three numerical optima on twelve models.** Its mean gap fell from 0.730428% to 0.675724%. The frozen v55 plans still earned more profit on seven models and tied on five. Its profit ceiling was tighter on nine models and equal on three.

| Both runs must qualify | Optimal | Gap ≤ 1% | Published profit or better | Mean gap | Largest gap |
|---|---:|---:|---:|---:|---:|
| v55 `--adaptive`, 10 s wall | 12/12 | 12/12 | 12/12 | 0% | 0% |
| HiGHS original, 10 s wall | 1/12 | 8/12 | 5/12 | 0.730428% | 1.676282% |
| HiGHS follow-up, 10 s internal | 3/12 | 9/12 | 5/12 | 0.675724% | 1.676282% |

HiGHS closed the remaining gaps on **mknapcb4-29 and mknapcb4-30**, both at 75% capacity. On mknapcb4-10 it reduced the profit ceiling from 22,933 to 22,919 while retaining profit of 22,702, bringing the gap below 1%. On mknapcb4-23 the weaker profit of two attempts increased from 58,328 to 58,354. The v55 proof certifies 58,391 there.

## Timing and scope

The original ten-second wall limit covers startup, import, solving, output and exit. The HiGHS worker deducts elapsed startup and import time and reserves 1.3 seconds for shutdown. In this follow-up only HiGHS ran again. The [same worker](../../tools/benchmarks/peers_worker.py) gave the solver a full 10.0 seconds after loading the model, with a 15-second process watchdog. **Nineteen of 24 runs exceeded the original wall limit**. All finished within the new watchdog and 18 reached the internal time limit. The original comparison remains unchanged.

The input bytes, order, two queues, two cold starts per model, HiGHS 1.10.0, one solver thread, zero requested MIP gaps and feasibility tolerances of 1e-6 all stayed fixed. The scores combine the smaller profit and larger ceiling across the two runs. HiGHS reports numerical optima, while v55 certificates replay exactly. The numerical comparisons use the original relative tolerance of 1e-6. These results cover one family with 100 items and ten resources. Different time budgets and machine load across sessions limit runtime comparisons.

## Reproduction

The first two commands run offline. For full certificate replay, use the checker and [original cache and HiGHS environment](external.md). Fresh timing runs require new output directories.

```sh
python3 -S -m tools.benchmarks.reserve55 --check
python3 -S tests/benchmarks/test_reserve55.py
cargo build --locked --release -p optimize-cli --bin optimize-anything
export OA_BIN="$PWD/target/release/optimize-anything"
python3 -S -m tools.benchmarks.external55 --download
python3 -S -m tools.benchmarks.reserve55 --replay
python3 -m tools.benchmarks.reserve55 --collect artifacts/v55/reserve-repeat
python3 -S -m tools.benchmarks.reserve55 --publish artifacts/v55/reserve-repeat --output artifacts/v55/reserve-report
```
