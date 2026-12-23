# Server evaluation protocol · `rsi-final-4`

[简体中文](README.zh-CN.md) · [Machine-readable version](protocol.json) · [Previous version `rsi-final-3`](../final/README.md) · [Host record](host.json)

**Status.** Frozen on 2026-12-22 and amended on 2026-12-23 before any registration (pool admission). The SHA-256 of `protocol.json` is `88a3522dc6cb9cda0aa2375187211d3eb3d3c2748237326a449a134b706126db`. Registrations cite this value. `protocol.json` decides wherever this page is shorter.

Tracks, denominators and scoring come from `rsi-final-3`. This page describes the changes.

## Sessions

| Registration | Tier | Outcome |
|---|---|---|
| [v61-milp-acceptance](registrations/v61-milp-acceptance.json) | 30 s | Environment unfit after 393 of 801 blocks. Not scored, not published. |
| [v61-milp-acceptance-2](registrations/v61-milp-acceptance-2.json) | 30 s | Complete. **v61 accepted against v57.** [Summary](results/v61-milp-acceptance-2/summary.json) · [Per model](results/v61-milp-acceptance-2/results.csv) · [Journal](results/v61-milp-acceptance-2/journal.jsonl.xz) |
| [v61-milp-long](registrations/v61-milp-long.json) | 600 s | Registered on 2026-12-23. A result appears here only if the session completes. |

## Why a new protocol

Evaluation moved from a PC to a server shared by about 30 users (2 × AMD EPYC 9654, 192 cores, SMT on, no root). On the day of drafting the load was about 90. A fixed computation repeated eight times on one idle core differed by 9% to 32% between its fastest and slowest run, while CPU time over wall time stayed at 1.000. Frequency changes, neighbouring cores and shared caches do not show up in a process's own accounting. Two runs under a wall limit cannot separate an algorithm change from this noise.

**Exact claims** do not depend on the machine. A certificate replayed from the original input stays valid. **Timed claims**, meaning anything counted under a wall limit, hold only inside one session on one host. Every archive from the PC is labelled `pc-legacy` and never shares a table with server results.

## What a candidate runs

A candidate runs the complete track of the solver class it changes. Other tracks keep their last accepted result. Timeouts and unsupported inputs stay in the denominator. The MPS classes share one CLI, so an LP change also runs 18 MILP models of the [development panel](../feedback/protocol-120.json), and a MILP change runs 27 models from knapsack, assignment, facility location and set covering. Losing any stable plan, bound or proof on that panel rejects the candidate. The panel publishes no score.

## Six rules

1. **Register, then run.** The registration is committed and pushed before the first timed run. It fixes the protocol hash, track, commits, binary hashes, environment, acceptance rule and which models were inspected during development. The order seed is derived from hashes. One registration allows one final session. Any change to code or parameters is a new candidate.
2. **Four arms, three repeats.** Candidate, baseline, a second copy of the baseline and HiGHS 1.10.0 run back to back on one core in seeded, balanced order. The disagreement between the two baseline copies is the noise floor. Repeats of a model use different cores at least 30 minutes apart.
3. **Isolate what can be isolated.** The session fixes a pool of at most 32 physical cores. A core enters when both hardware threads stay under 5% busy in at least 80% of the 10-second windows of 10 minutes. Each worker owns one core, leaves its sibling idle and binds memory to its node. A run may use 16 GiB. Inputs sit in a memory file system.
4. **Sentinels decide validity.** A fixed one-second kernel without solver code runs before and after every block. A block counts only when both runs are within the tolerance of the reference of that core. Solver outcomes never enter this rule. An invalid block is repeated as a whole, at most three times. More than 25% invalid blocks, a fourth invalid attempt or a drift of the reference fails the session. A pilot of 500 sentinel pairs without a solver set the tolerance to 7%.
5. **An improvement must exceed the noise floor.** A claim counts when it holds in all three repeats, with the worst objective and the weakest bound. The word significant also needs an exact sign test at 0.05. Losing a stable proof fails acceptance. Time differences under 15% support no speed claim.
6. **Incomplete sessions publish nothing.** The journal is append-only and hash-chained. A stopped session resumes from it. It never becomes a subset study.

## Two time limits

| Tier | Limit | Arms and repeats | Purpose |
|---|---:|---|---|
| Acceptance | 30 s | Four arms, three repeats, 8 workers | Decides whether the candidate replaces the baseline |
| Long | 600 s | Candidate and HiGHS, one run each, at most 12 workers | Reports only. Required on MIPLIB before a release |

The long tier runs the track without the regression panel. Its results never share a table with the 30-second tier, with another session or with a public ranking.

## Known departure

The protocol asks to stop every other job of the operating account. In the published session other long-running jobs of that account kept running. The admission check, the recheck before each block and the sentinels applied to them as to the jobs of other users.

## Run and score

```sh
python3 -m tools.benchmarks.server_runner register --help
python3 -m tools.benchmarks.server_runner run --help
python3 -m tools.benchmarks.server_report --help
python3 -S -m unittest tests.benchmarks.test_server
```

`server_report` replays every OA certificate from the original input and refuses an incomplete session. Claims are limited to the track. A transfer set and a deterministic work limit are outside this protocol.
