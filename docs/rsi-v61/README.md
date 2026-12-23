# RSI v61 · Integer packing and sparse MILP

[简体中文](README.zh-CN.md) · [Per model](development.csv) · [Summary and changes](development.json) · [324 trials and certificates](development.jsonl.xz) · [Original plan](protocol.json)

**v61 was accepted on 2026-12-23.** The complete 240-model track ran on a shared server under [rsi-final-4](../benchmarks/server/README.md) with v57, a second copy of v57 and HiGHS on the same core. Each had three cold starts of 30 seconds per model and all three had to qualify. v61 lost no claim of v57 and the two v57 copies agreed on every count. [Per model](../benchmarks/server/results/v61-milp-acceptance-2/results.csv) · [Summary](../benchmarks/server/results/v61-milp-acceptance-2/summary.json)

| All 240 models, three runs qualifying | v57 | v61 | Standalone HiGHS 1.10.0 |
|---|---:|---:|---:|
| Feasible | 110 | 128 | 159 |
| Finite lower bound | 172 | 205 | 203 |
| Gap ≤ 1% | 17 | 24 | 50 |
| Optimal | 14 | 20 | 32 |
| Infeasible | 2 | 2 | 1 |
| Within 1% of reference | 32 | 43 | 75 |
| Within 10% of reference | 58 | 70 | 113 |

The six new optima are `decomp2`, `neos-1122047`, `neos-1171448`, `neos-1171737`, `neos-3381206-awhea` and `neos-960392`. **Where the gains come from.** v61 reads 36 models that v57 rejected for size or syntax. All 33 new bounds and 8 of the 18 new solutions come from these. The other 10 solutions and all six optima are on the 176 models both versions read. On those, three bounds got stronger and `dano3_5` got weaker (518.66 to 496.05). No ablation separates the individual methods.

The shorter mean time (3.7%) is below the 15% needed for a speed claim.

## Earlier diagnostic on 81 models

This run came first, on a PC. Its counts cannot be compared with the table above. We switched to a subset during the run and kept every completed model at the cutoff. The 81 models form the fixed roster prefix from `30n20b8` through `mas74`. Its composition may be biased by ordering. The remaining 159 models lack complete paired trials. We leave them unscored and make no full-track estimate.

| Same subset, both runs qualifying | Archived v57 | v61 | Standalone HiGHS 1.10.0 |
|---|---:|---:|---:|
| Feasible / 81 | 44 | 50 | 54 |
| Finite lower bound / 81 | 65 | 72 | 68 |
| Gap ≤ 1% / 81 | 10 | 12 | 17 |
| Optimal / 81 | 8 | 9 | 11 |
| Infeasible / 81 | 1 | 1 | 0 |
| Unresolved / 81 | 72 | 71 | 70 |
| Within 1% of reference / 78 | 18 | 20 | 27 |
| Within 10% of reference / 78 | 26 | 28 | 38 |

**Changes.** v61 retained all eight previous optimality proofs and one infeasibility proof. On `decomp2`, binary implications reduced the feasible cost from −80 to the certified bound of −160. Seven models gained a feasible solution and `chromaticindex512-7` lost one. Of 43 models with solutions in both versions, seven costs fell and 36 held steady. Seven models gained a finite bound. Of the previous 65 bounds, two weakened on `dano3_3` and `dano3_5`. The other 63 were unchanged.

**Comparison with HiGHS.** Both solvers produced solutions twice on 46 models. Comparing the worse cost per solver, OA had seven lower costs, 13 ties and 26 higher costs. Four models had repeatable solutions only from OA, eight only from HiGHS and 23 from neither. Feasibility counts were close, but solution quality still differed.

**Evidence.** All 324 trials count, including 12 size rejections and two runs without a claim for OA, and 22 wall timeouts for standalone HiGHS. All 148 OA certificates were checked against the original inputs. Of these, 101 included points and 144 included ordinary prices, with overlap. The machine paused for about 40 minutes during collection. We retained the collector's monotonic timings and draw no speed conclusions. The packing example below comes from separate development work and is outside the 81-model comparison.

## How the proofs work

**Packing identical bins.** The [constructor](../../tools/rsi/advance/construct61.py) enumerates legal loads for one bin. A continuous LP estimates how many bins to use for each load. The solver rounds down, packs the remaining units and checks the assignment on the original model. For a fixed number of facilities with several choices per customer, it opens sites by estimated cost savings and prioritizes customers with few alternatives or a high cost of reassignment.

In `neos-3381206-awhea`, the four item sizes are 45, 36, 31 and 14. Demands are 97, 610, 395 and 211. Each bin holds 100. Give the four items prices of 1/2, 1/2, 1/4 and 0. Every feasible load has price at most one. Two items of the first two types leave at most 28 units of room. With one such item, at most two items of size 31 fit. With neither, at most three fit. The total price of the demand is

```text
97 × 1/2 + 610 × 1/2 + 395 × 1/4 + 211 × 0 = 452.25
```

The number of bins is integral. A packing in 453 bins therefore proves optimality. The [checker](../../tools/rsi/advance/pattern61.py) reconstructs demand rows, capacities and bin switches from the original model. It checks every allowed load for each distinct bin type and rejects missing or duplicated columns. An independent dynamic program computes the maximum price by capacity without using the searcher's list of loads. The new rule uses exact rationals and has no Lean proof.

**Repeated capacity constraints.** The [block search](../../tools/rsi/advance/blocks61.py) removes shared budgets temporarily, finds connected blocks and checks that their local constraints match. A capacity that has to be saturated across all blocks must be full in each. The heuristic fixes one proposed allocation at a time, solves a continuous residual LP and can undo a choice. Ordinary row prices give the lower bound on the full model. Early completion requires exact equality with a verified feasible cost.

**Binary implications and time differences.** The [initial search](../../tools/rsi/advance/start61.py) propagates binary choices. In `sum(x) ≥ k y` with k binary terms, selecting y forces every term to one. For switched time differences the solver first tries to meet a weighted switch quota, then raises successor start times to satisfy delays. If just one cost term has an infinite minimizing endpoint, a row price may cancel it. The checker recomputes the residual costs of all other variables. Failed proposals cannot exclude any solution or certify infeasibility.

**Input limits.** The sparse MPS reader now accepts up to 393,216 columns, 393,216 rows and 2,400,000 constraint nonzeros. The limits remain 64 MiB per input and 24 MiB per certificate. Reading a model only allows search to begin. All failures, timeouts and over-limit inputs remain in the denominator.

## Reproduction and scope

The [round plan](protocol.json) requires strictly more models with a feasible solution in both runs and strictly more with a finite bound in both runs. It also requires retaining every v57 proof of optimality and infeasibility and replaying both journals. The baseline is the archived 30-second v57 run. The comparison includes the longer randomized rounding schedule introduced in v58, so it measures the combined changes between releases. Development examined v57 results, unsupported models and the structure of selected open cases. This public regression study cannot establish performance on unseen problems or other tracks.

Under the [frozen protocol](../benchmarks/final/README.md), each solver made two single-threaded cold starts on each model in alternating order. The 30 seconds include reading, internal checks and export. Scoring uses the higher cost and weaker lower bound. Unresolved trials cost 30 seconds. Both runs must qualify. The HiGHS column reports standalone numerical results from the same campaign as v61. OA uses HiGHS 1.10.0 for continuous relaxations. Its optional `--hybrid` integer search stayed off.

The collector launched a separate CLI verifier and the scorer replayed the proofs against the originals. The [independent audit](../../tools/benchmarks/audit61.py) also used the older parser and `milp.verify` to recompute every point and ordinary price bound. A separate dynamic program checked the packing bounds. The full certificate checker verified other strengthened bounds and infeasibility claims. All external checks were outside the timed runs.

From the repository root, use the first three commands to check the archive, prepare the inputs and replay these 81 models. The last two commands build the executable and start a future full run with the benchmark dependencies.

```sh
python3 -S -m tools.benchmarks.audit61 --check
python3 -S -m tools.benchmarks.final_eval prepare --track milp
python3 -S -m tools.benchmarks.audit61 --replay
cargo build --locked --release -p optimize-cli --bin optimize-anything
python3 -S -m tools.benchmarks.final_eval run --track milp \
  --binary target/release/optimize-anything --python artifacts/final-env/bin/python \
  --output artifacts/final-eval/miplib-v61-new
```
