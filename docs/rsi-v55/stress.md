# What happens at 250 items?

[中文](stress.zh-CN.md) · [v55](README.md)

The new exact search accepts at most 128 binary items. We kept ten resources and increased the item count to 250. This exercises the fallback that users reach beyond the limit. The six models are separate from the v55 acceptance panel.

**v55 matched v54 on every model. HiGHS returned a usable plan and bound on one more model.** All 20 successful CLI trials used the earlier `binary_core` certificate. Both CLIs exhausted the wall budget twice on `mknapcb5-28`. HiGHS returned a plan worth 153,503 and a numerical ceiling of 153,754 there.

| Both runs required | v54 | v55 | HiGHS 1.10.0 |
| --- | ---: | ---: | ---: |
| Plan and bound | 5/6 | 5/6 | 6/6 |
| Optimal | 0/6 | 0/6 | 0/6 |
| Mean gap on the shared five | 0.214% | 0.214% | 0.296% |

On the five comparable models, v55 earned more than HiGHS on three and tied on two. It tightened all five profit ceilings. The sixth case shows a practical limit. A user with a ten-second deadline received no verified answer from the CLI. A useful next test is to reserve time to return a checked incumbent before attempting a stronger bound.

## Method

From [OR-Library mknapcb5](https://people.brunel.ac.uk/~mastjjb/jeb/orlib/files/mknapcb5.txt), we selected two models at each capacity ratio of 25%, 50% and 75% by a fixed hash order. We excluded previous external panels and cross-checked all six conversions with HiGHS. The [published profits](https://people.brunel.ac.uk/~mastjjb/jeb/orlib/files/mkcbres.txt) are feasible references. They can be beaten.

Each engine ran twice per model in fresh processes, with a ten-second wall limit per launch. Two queues ran in parallel, one solver thread per launch. Both CLIs used `--adaptive`. The HiGHS worker reserved 1.3 seconds of the wall budget for overhead. The score uses the lower profit and higher profit ceiling across the two runs. Both must exist twice for a model to enter the gap comparison. The CSV negates profit to express minimization.

[Protocol](stress-protocol.json) · [All 36 trials](stress-trials.jsonl.gz) · [Per-model scores](stress.csv) · [Summary](stress.json)

```sh
python3 -S -m tools.benchmarks.stress55 --check
python3 -S -m tools.benchmarks.stress55 --download
"$OA_MPS_PYTHON" -m tools.benchmarks.stress55 --crosscheck
python3 -S -m tools.benchmarks.stress55 --replay
```
