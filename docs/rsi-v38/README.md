# RSI v35–v38 · Integer proofs and larger sparse models

[中文](README.zh-CN.md) · [CLI setup](../rsi-v31/README.md) · [Protocol](protocol.json) · [Per-model results](results.csv) · [Decisions](summary.json)

**On the 38 familiar models, exact integer optima rose from 3 to 8. The CLI also proved both infeasible cases.** It found solutions on 32 of 38 by default. The [earlier COPT 9.0.1 run](../peers/README.md) on the same machine reported six optima, one infeasible case and 33 solutions. The two approaches agreed on four optima. Each has successes the other missed. Neither speed nor general superiority follows from these counts.

| 38 familiar problems | Feasible | Within 1% / 36 | Optimal | Infeasible |
|---|---:|---:|---:|---:|
| v34 control | 32 | 15 | 3 | 0 |
| v35 | 32 | 15 | 5 | 0 |
| v36 | 32 | 15 | 5 | 2 |
| v37 default | 32 | 15 | 8 | 2 |
| v37 hybrid | 33 | 18 | 8 | 2 |
| COPT numerical report | 33 | 16 | 6 | 1 |

## Why the proofs work

- **v35** verifies inventory networks. A dynamic program prices intervals of demand with explicit branches for conflicting setups. For cycles, the checker enumerates supplier sets and bounds cumulative deliveries. These bounds meet the costs on `exp-1-500-5-5` and `neos-3627168-kasai`.
- **v36** adds `exact_infeasible`. For `neos859080`, modular elimination and bounded integer differences force a zero assignment that violates a mandatory row. For `fhnw-binpack4-4`, checked separation constraints require 10 objects in at most nine cells. A simpler rule replays integer rounding and row domain tightening, as in the [odd demand example](../../examples/infeasible.mps). A contradiction has no solution, objective, lower bound or gap. Failure to find a point never suffices.
- **v37** verifies three more lower bounds. Shared integer loads and unit price breakpoints settle `mik-250-20-75-4`. Exact prices on assignments and overflow settle `neos-911970`. Disjoint sets of required paid arcs settle `sp150x300d`. All three bounds meet independently checked incumbents. We still lack proofs on `neos17` and `neos-3046615-murg`, which COPT reported optimal.
- **v38** expands the supported MILP size to 8,192 columns and 16,384 rows, keeping the 16 MiB and 500,000 nonzero limits. Continuous simplex reoptimization fixes batches of integer variables, rolls back infeasible batches and retries smaller groups. Only the optional hybrid mode uses HiGHS integer search. Its numerical status and bounds cannot certify a result.

## Larger models

The [31 additional models](expanded.csv) are all entries meeting the new dimension limits outside the previous 64-model panel. We froze the executable before evaluating them. They have no COPT comparison. One has no reference objective. Three files exceeded 16 MiB and `leo1` used an unsupported trailing number on a bound flag. All four stay in the denominator.

| 31 additional problems | Finite bound | Feasible | Within 1% / 30 | Optimal | Infeasible |
|---|---:|---:|---:|---:|---:|
| v38 default | 26 | 14 | 1 | 0 | 0 |
| v38 hybrid | 26 | 17 | 1 | 0 | 0 |

A finite lower bound alone need not imply a feasible solution. For the 1% column we divide the absolute difference between the worst cost and the published MIPLIB v38 optimum by the larger of 1 and the absolute optimum. The [reference file](reference.csv) is used after timing. These results highlight the need for better incumbents on larger models.

## Audit and reproduction

There were 414 cold processes, three per model in each mode. 0 exceeded the deadline and 24 rejected the input. Every repeat must qualify. The stages on the 38-model default run share a single budget. Each process used one solver thread and 10 seconds through export. Verification ran again outside the clock. Three disjoint queues per mode ran concurrently. The LP row on the website retains the v25 result. COPT ran in an earlier session.

```sh
python3 -S tools/rsi/advance/audit38.py
python3 -S tools/rsi/advance/audit38.py --full
.venv/bin/python tools/rsi/advance/audit38.py --cross
```

The first check reconstructs counts from the two trial ledgers, matches archived hashes and checks stage transitions. Full replay requires the original cached models and reference file. Cross-checking reads accepted models again using HiGHS. The proof checker uses exact rational arithmetic and has no formal correctness proof.

For a fresh run of [panel.py](../../tools/rsi/advance/panel.py), use `--extend --family mip --shards 3 --binary PATH --output RUNS` with every combination of `--mode default` or `--mode hybrid` and `--shard 0`, `1` or `2`. Copy protocol.json and expanded.csv into a fresh score directory, then use `audit38.py --archive RUNS --directory SCORES --cross`. The MPS interpreter can be set with `OA_MPS_PYTHON`. Timed search can vary.
