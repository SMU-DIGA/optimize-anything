# RSI v24–v31 · Sparse MPS in the Release CLI

[中文](README.zh-CN.md) · [Protocol](protocol.json) · [Scores](results.csv) · [Summary](summary.json) · [COPT runs](../peers/README.md)

On **known regression inputs**, v25 proved 89/93 LP optima. The MPS solver uses HiGHS for continuous LPs. It runs its own integer search by default. Only `--hybrid` also requests numerical integer candidates. The verifier checks all solutions and bounds with exact arithmetic on the original model. The verifier itself has no formal proof.

| Solver | Feasible MILPs / 38 | Within 1% / 36 | Optimal / 38 |
|---|---:|---:|---:|
| [CLI 4d647b2 via JSON adapter](baseline.csv) | 4 | 1 | 1 |
| v30 | 28 | 13 | 2 |
| v31 hybrid | 33 | 18 | 2 |
| COPT 9.0.1 numerical reports | 33 | 16 | 6 |

The earlier CLI proved 5 LPs optimal. COPT reported 93. We use every model the limited COPT installation ran, excluding 5 of 98 LPs and 26 of 64 MILPs. The 90% count thresholds are 84, 30 and 15. Hybrid clears all three. Four LPs lack proofs (`pilot`, `pilot87`, `maros-r7`, `qap12`). Integer proofs still trail. Coverage of new problems and relative speed remain open.

## Run from the repository root with the installed CLI

```sh
python3 -m venv .venv
.venv/bin/python -m pip install highspy==1.10.0 numpy==2.2.6
export OA_MPS_PYTHON="$PWD/.venv/bin/python"
oa solve examples/shipping.mps --output proof.json
oa verify proof.json --model examples/shipping.mps --json
```

Use Python 3.10+ (tested with 3.10.10). The example costs 23, with four local and three express units. The executable embeds the MPS code. Verification needs Python's standard library and the identical original bytes. The JSON interface stays native. The MPS subset is uncompressed minimization, ≤16 MiB, ≤500,000 matrix entries. LP limits are 16,384 rows and columns. The v31 MILP limits were 6,144 rows and 3,072 columns. [v38](../rsi-v38/README.md) supports 16,384 rows and 8,192 columns. Certificates are limited to 24 MiB. A `certified_lower_bound` alone provides no solution. Compare the verified upper and lower endpoints to measure the certified gap. The 1% statistic uses an external reference and gives no proof.

## Reproduce

Each cold CLI run had one solver thread and 10 seconds including load, internal checks and export. External replay was separate. Count only models that qualified twice for LP or three times for MILP. Use worst cost against MIPLIB v38, divided by max(1, absolute reference) after taking the absolute difference. Two infeasible instances have no reference objective. Stages share one run and keep prior witnesses. Each row's time covers the entire run. COPT ran earlier on the same machine with different scheduling. These 300 trials used one LP and two MILP queues, with zero timeouts.

```sh
python3 -S tools/rsi/advance/audit.py
# With the original benchmark cache
python3 -S tools/rsi/advance/audit.py --full
.venv/bin/python tools/rsi/advance/audit.py --cross
```

The first command checks the [trial ledger](trials.jsonl.gz), [witness archive](proofs.jsonl.gz), hashes, scores and decisions. Full replay recomputes claims. Cross-checking compares model parsing with HiGHS. For fresh trials run [panel.py](../../tools/rsi/advance/panel.py) at commit `e0cce4c` with `--binary PATH --output NEW --family lp` and two MIP processes using `--family mip --shards 2 --shard 0` and `--shard 1` with the same output directory. Copy protocol.json and baseline.csv into a new score directory. Run the auditor with `--archive NEW --directory SCORES --cross`. Search is time-limited and results can vary.
