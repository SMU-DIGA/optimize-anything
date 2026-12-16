# What if HiGHS gets ten full seconds of search?

[简体中文](reserve.zh-CN.md) · [Original comparison](external.md) · [Summary](reserve.json) · [Per model](reserve.csv) · [24 new runs](reserve-trials.jsonl) · [Code](../../tools/benchmarks/reserve54.py)

**The extra time improved HiGHS results but left the counts unchanged.** Against the new HiGHS runs, frozen v54 still earned more profit on three models and tied on nine. Its profit ceiling was tighter on eight and equal on four. This follow-up concerns twelve 100-item knapsacks in one family.

| Both repeats qualify | Optimal | Gap ≤ 1% | Reference or better | Mean gap | Worst gap |
|---|---:|---:|---:|---:|---:|
| v54 frozen, 10 s wall | 6/12 | 12/12 | 12/12 | 0.184209% | 0.742139% |
| HiGHS original, 10 s wall | 4/12 | 11/12 | 9/12 | 0.363476% | 1.040752% |
| HiGHS follow-up, 10 s internal | 4/12 | 11/12 | 9/12 | 0.343224% | 1.018795% |

On mknapcb1-12 the weaker of two HiGHS profits rose from 42,466 to 42,494. The exact v54 optimum was 42,545. On mknapcb4-4 HiGHS kept its profit of 22,772 and tightened its ceiling from 23,009 to 23,004, leaving a gap just above 1%.

## Timing and scope

The original ten-second deadline includes process startup, input, solving and exit. Its HiGHS worker reserves 1.3 seconds for shutdown and deducts time spent before setting the solver limit. In this post-hoc check only HiGHS ran again. We kept the frozen model bytes, queue order, two cold starts, two queues, HiGHS 1.10.0, one solver thread, zero relative and absolute MIP gaps and feasibility tolerances of 1e-6. The [same worker](../../tools/benchmarks/peers_worker.py) sets a full 10.0-second solver allowance after loading the model. A separate 15-second watchdog bounds elapsed time. **Sixteen of 24 runs exceeded ten wall seconds**, all within the new watchdog. None changes the frozen score.

Scores use the smaller profit and larger ceiling of two runs. HiGHS reports numerical optima, while v54 certificates replay exactly. Numerical comparisons retain the original relative tolerance of 1e-6. Timing and machine load can vary between sessions. The two runs with different budgets cannot establish a speed ratio.

## Reproduce

Use the [original input cache and HiGHS environment](external.md). The offline check validates the pinned journal, options, input identities and scoring. Replay also checks the archived CLI witnesses against the original bytes. New HiGHS measurements use fresh output directories.

```sh
python3 -S -m tools.benchmarks.reserve54 --check
python3 -S -m tools.benchmarks.external54 --download
python3 -S -m tools.benchmarks.reserve54 --replay
python3 -m tools.benchmarks.reserve54 --collect artifacts/v54/reserve-repeat
python3 -S -m tools.benchmarks.reserve54 --publish artifacts/v54/reserve-repeat --output artifacts/v54/reserve-report
```
