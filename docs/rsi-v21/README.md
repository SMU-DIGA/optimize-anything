# RSI rounds 20 and 21 · Tours and optimality proofs for the symmetric TSP

**English** · [简体中文](README.zh-CN.md) · [Round report](../rsi.en.html#round-20) · [Results](results.csv) · [Protocol](protocol.json) · [Decisions](summary.json)

**v21 matched 39 of 40 published optima and independently proved 36.** On the 32 held-out instances it proved 28 optima. On every instance, including the four open ones, the verified lower bound limits possible savings to 1% of the current tour or less. Both rounds passed. No previous tour cost or bound got worse.

| Stage | Matched optimum | Proved optimal | Certified gap ≤ 1% | Median certified gap | Cumulative median |
| --- | ---: | ---: | ---: | ---: | ---: |
| Earlier method | 7 | 0 | 0 | 20.238% | 134.3 ms |
| v20 · Exchanges and minimum 1-trees | 31 | 7 | 25 | 0.632% | 681.9 ms |
| v21 · Branch and cut | **39** | **36** | **40** | **0%** | 825.2 ms |

![Tour quality, proofs by size and elapsed time](curves.svg)

## A held-out tour through 150 cities

On `ch150` the original method certified a lower bound of 5,558 and a cost of 6,620. v20 replaced 16 undirected edges, saved 57 and raised the bound to 6,490. v21 replaced another 24 edges and saved 35. **Both endpoints reached 6,528** in a cumulative median of 2.13 seconds.

![The three actual ch150 tours with edge changes relative to each previous stage](tours.svg)

## How earlier results shaped the two rounds

The [earlier combinatorial experiment](../rsi-tracks/README.md) matched the public optima of 2,085 and 937 on `gr17` and `fri26` but established lower bounds of only 1,652 and 833. We reused the [original kernels](../../tools/rsi/track_combinatorial.py) for six nearest-neighbor starts, 2-opt and the Hungarian assignment relaxation. We applied them directly to integer distance matrices of up to 150 cities. The earlier JSON entry point allowed 96. Both regression tours and lower bounds reproduced the published costs and bounds.

**Round 20.** The [search](../../tools/rsi/tsp20/search20.py) starts with 2-opt and 3-opt. Fix one city as root. Find a minimum spanning tree on the other cities and add the two cheapest distinct root edges. Every tour belongs to this class of 1-trees. At edge prices `65,536 × distance + pᵢ + pⱼ`, every tour pays twice the sum of all vertex prices on top of its scaled cost. Subtract that common term from the minimum 1-tree price, divide by 65,536 and round up for an integer lower bound. Up to 600 subgradient steps adjust the prices. The search uses Prim's algorithm and the verifier uses Kruskal's. If the gap remains open, rank neighbors by the extra cost of forcing an edge into a minimum 1-tree, try variable-depth exchanges and make up to 48 double-bridge perturbations with seed 20.

- Acceptance required at least four held-out improvements, including at least one shorter tour and one stronger bound. All 32 held-out bounds rose. Tours shortened on 29 and three optima were proved. Across all 40, 33 tours shortened and seven optima were proved, including both old cases.
- The [development run](feedback.json) left gaps on `gr48`, `gr96`, `gr120` and `gr137`. These four guided the next round and remained in the separate related group.

**Round 21.** The [branch-and-cut search](../../tools/rsi/tsp20/search21.py) uses one binary variable per undirected edge. HiGHS 1.10.0 solves only continuous relaxations. Each city has degree two. A tour crosses the boundary `δ(S)` of a nonempty proper subset `S` a positive even number of times, hence at least twice. For an odd subset `F ⊆ δ(S)`, the tour's crossing edges differ from `F` in at least one place. This yields `x(δ(S)) − 2x(F) ≥ 1 − |F|`. These inequalities exclude disconnected subtours and some fractional solutions.

The [checker](../../tools/rsi/tsp20/verify.py) recomputes certificates with integers. Equality prices can have either sign. Inequality multipliers must be nonnegative. Subtract the weighted left sides from the scaled edge costs, minimize each residual over the edge's domain, add back the weighted right sides, divide by the scale and round up. At an edge split the two children fix that edge to zero and one. Take the smaller child bound and keep any stronger bound from the parent or previous stage. Unfinished branches still need valid bounds. Only a verified tour and equal lower bound establish optimality.

- Limits per instance are `min(192, ⌊1,700,000 / edge count⌋)` continuous LPs, at most three cut rows per city in total, 127 nodes and depth 32. Tours already proved in v20 carry forward.
- Acceptance required at least one additional proof on a held-out instance. On the held-out set, 29 bounds rose, six tours shortened and **25 new optima were proved**. Across all 40, eight tours shortened and 29 new proofs succeeded. Nine closed at the root and 20 used branching.

## Four open cases

| Instance | Lower bound | Tour | Published optimum | Potential savings at most | Proof nodes |
| --- | ---: | ---: | ---: | ---: | ---: |
| `kroA150` | 26,516 | 26,524 | 26,524 | 0.0302% | 59 |
| `kroB150` | 26,089 | 26,143 | 26,130 | 0.2066% | 75 |
| `pr136` | 96,545 | 96,772 | 96,772 | 0.2346% | 71 |
| `pr76` | 107,344 | 108,159 | 108,159 | 0.7536% | 127 |

Only `kroB150` missed the published value, by 13. The `pr76` tree reached the node cap. Node counts alone cannot tell us why the other three stopped. All 40 become regressions. Future comparisons need fresh instances and a specialist solver under the same budget.

## Population and timing

The [manifest](instances.csv) includes all 40 of the 111 symmetric instances in Heidelberg's [TSPLIB95](https://comopt.ifi.uni-heidelberg.de/software/TSPLIB95/) with 15–150 cities. The previous exact dynamic program covered 14 or fewer. We used the two old instances for regression and the six remaining `gr` cases for development. The 32 held-out instances span 17 name groups, pooling `kro` and `bay` within each series. Names cannot guarantee application independence. The inputs and [optimum table](https://comopt.ifi.uni-heidelberg.de/software/TSPLIB95/tsp/TSP-BEST.html) are public. We checked formats and inventory during preparation and froze both searches before timing held-out cases. Workers receive only the original problem, without reference costs, tours or historical solutions.

The [runner](../../tools/rsi/tsp20/paired.py) launched 120 serial single-threaded processes on macOS arm64, three cold starts per instance. Each ran the baseline, v20 and v21 in sequence under a shared ten-second limit. The slowest took 3.624 seconds. Times accumulate from launch through reading and internal verification. We report the median per instance and then across instances, excluding separate replay. The extra search costs time. There was no independent equal-time comparison. The product CLI is unchanged and the new rules have no Lean proof.

A gain must recur in all three paired trials. Any regression, process failure or unstable endpoint disqualifies the stage. In fact all tours and witnesses repeated identically. With worst tour cost `U`, weakest lower bound `L` and published optimum `R`, relative error is `100(U−R)/R` and certified gap is `100(U−L)/U`. The columns `first_ms`, `target_ms` and `proof_ms` record the first observable feasible point, certified gap within 1% and proof at stage boundaries. An independent reader checked 168,346 edge weights and recomputed the costs of all 23 optimum tours included for this panel.

## Replay

[Environment and source hashes](run.json) · [Trials](trials.jsonl.gz) · [Deduplicated evidence](proofs.jsonl.gz) · [Replay code](../../tools/rsi/tsp20/replay.py) · [Next-round feedback](../scorecard/scorecard.json)

Use Python 3.10 or newer from the repository root. The first three commands check the archive, scoring, charts and standard-library tests offline. Mathematical replay requires the pinned instances and reference table. It runs without an LP solver. Add `--crosscheck` to recompute distances independently and check the supplied reference tours.

```sh
python3 -S tools/rsi/tsp20/replay.py
python3 -S tools/rsi/round_charts.py --round 21 --check
python3 -S -m unittest discover -s tests -p 'tsp_*_test.py'
python3 -S tools/rsi/tsp20/panel.py --fetch
python3 -S tools/rsi/tsp20/replay.py --full --crosscheck
python3 -S tools/rsi/tsp20/tour_plot.py --check
```

Install `numpy==2.2.6` and `highspy==1.10.0` for all search tests or a fresh timing run. Use a new directory. Times depend on hardware and load.

```sh
python3 -m unittest discover -s tests -p 'tsp_*_test.py'
python3 tools/rsi/tsp20/paired.py --output artifacts/benchmarks/tsp21/replay-01
python3 -S tools/rsi/tsp20/replay.py --directory artifacts/benchmarks/tsp21/replay-01 --full --crosscheck --write
```
