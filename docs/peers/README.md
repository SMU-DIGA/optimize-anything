# Peer solvers on every timed public model

**English** · [简体中文](README.zh-CN.md) · [Per-model data](results.csv) · [Protocol](protocol.json) · [Summary](summary.json) · [Scorecard](../plan.md#evaluation-scorecard)

**HiGHS attempted all 162 public models that v16 and v19 timed, under the same limits. COPT ran 131 in its size-limited mode.** Within 10 seconds HiGHS reports 96 of 98 Netlib optima, where v16 proves 86. On the 64 MIPLIB models HiGHS returns 57 solutions, 27 within 1% of the reference, where v19 has 47 and 13. This run fills the peer column of the [evaluation scorecard](../plan.md#evaluation-scorecard). It is neither an RSI round nor an official ranking.

## What was measured?

- **Models.** The 98 [Netlib LPs](../benchmarks/lp.csv) timed by [v16](../rsi-v16/README.md) and the 64 [MIPLIB 2017 models](../benchmarks/mip.csv) timed by [v19](../rsi-v19/README.md). No model was excluded.
- **Solvers.** HiGHS 1.10.0 and COPT 9.0.1. COPT ran without a license file. Its size-limited mode refused 31 models, which stay in every denominator.
- **Limits.** One thread and a 10-second wall limit for each cold process. Two repeats per LP and three per integer program, as in v16 and v19, for 776 processes.
- **Moments.** The first solution, the first reported gap within 1% and the return with an optimal status, in seconds from process launch.
- **Machine.** The Apple M2 Pro used for the earlier matched tests, in a later session.

## Results

| Linear programs · 98 models, both runs | HiGHS | COPT |
| --- | ---: | ---: |
| Accepted by the solver | 98 | 93 |
| Reported optimal | 96 | 93 |
| Reported optimal within 1 s | 93 | 92 |
| Agrees with the exact v16 optimum to 1e-6 | 86 | 83 |
| Median wall time, ms | 133.017 | 133.972 |

| Integer programs · 64 models, all three runs | HiGHS | COPT |
| --- | ---: | ---: |
| Accepted by the solver | 64 | 38 |
| Returned a solution | 57 | 33 |
| Within 1% of the MIPLIB reference | 27 | 16 |
| Reported optimal | 8 | 6 |
| Reported infeasible | 1 | 1 |
| Reached a reported 1% gap | 15 | 9 |
| Median wall time, ms | 9540.501 | 9538.861 |

## How do v16 and v19 compare?

Each row counts models the peer accepted. “Both” means v16 or v19 and the peer succeeded.

| Outcome | HiGHS · both | peer only | ours only | neither | COPT · both | peer only | ours only | neither |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| LP: exact v16 proof against a reported optimum | 86 | 10 | 0 | 2 | 83 | 10 | 0 | 0 |
| MILP: a solution | 45 | 12 | 2 | 5 | 28 | 5 | 0 | 5 |
| MILP: within 1% of the reference | 9 | 18 | 4 | 31 | 8 | 8 | 2 | 18 |
| MILP: exact v19 proof against a reported optimum | 0 | 8 | 2 | 54 | 1 | 5 | 1 | 31 |

Where both have a solution, v19's is better on 10 models against HiGHS, equal on 4 and worse on 31. Against COPT the counts are 5, 6 and 17.

On the 86 LPs that both v16 and HiGHS finish, the median time is 122 ms for a v16 proof and 90 ms for a HiGHS answer. The 90th percentiles are 0.62 s and 0.22 s. On the 83 LPs that both v16 and COPT finish, the 90th percentiles are 0.46 s and 0.15 s. On the 45 integer programs where both v19 and HiGHS find a solution, the first one appears after a median of 735 ms and 107 ms.

## How should the numbers be read?

- **Peer answers are not certificates.** Objectives and bounds are the solvers' floating-point reports. Nothing is replayed exactly. Every v16 and v19 claim passes an exact check on the original model.
- **Times are indicative.** v16 and v19 were timed in their own earlier sessions. Compare outcomes within the shared limit before comparing times. The v16 time includes an exact proof.
- **Failures count.** A process past the wall limit, a crash or a refused model stays in the denominator. Callbacks that record the moments add overhead that counts against the peer.
- **Infeasible models stay in.** MIPLIB lists two of the 64 models as infeasible. Both peers report `neos859080` infeasible within the limit. v19 returns no solution on either model and has no infeasibility proof.
- **References hold.** No peer result lies below a reference value by more than 1e-6 in relative terms.

## Check and reproduce

The offline checks use only the Python standard library.

```sh
python3 -S tools/benchmarks/peers.py --check
python3 -S tools/benchmarks/peers_report.py --check
python3 -S -m unittest discover -s tests/benchmarks -p 'test_peers.py'
```

New timings need `highspy==1.10.0` and `coptpy==9.0.1` in the two directories named in [peers.py](../../tools/benchmarks/peers.py), the cached models and a new output directory. Times depend on hardware and system load.

```sh
python3 -S tools/benchmarks/protocol.py --fetch
python3 tools/benchmarks/peers.py --run artifacts/benchmarks/peers-replay
```
