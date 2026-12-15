# RSI round 10 · Mixed-integer linear programming

**English** · [简体中文](README.zh-CN.md) · [Round-by-round report](../rsi.en.html#round-10) · [Results](results.csv) · [Bounds](bounds.csv) · [Summary](summary.json)

**15 December 2026. The primary test missed its target.** We required four additional optimality proofs. The previous integer solver already proved all 20 new multicover instances. On six MIPLIB development models, v10 found four cheaper solutions and raised three lower bounds. Five optimality gaps remain open. This is a research candidate. The released CLI is unchanged.

## How far are the public solutions from optimal?

For a minimization problem, any checked solution gives an upper bound. Subtracting a valid lower bound gives the most that a better solution could save. On `neos5` the solution still costs 15. Raising the bound from 13 to 13.75 reduces the largest possible saving from 2 to 1.25. On `markshare2` the cost fell from 65 to 17, but the lower bound stayed at zero.

| MIPLIB 2017 | v8 cost | v10 cost | v8 lower | v10 lower | COPT cost | HiGHS cost |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| gen-ip002 | −4761.7079 | −4783.7333 | −4840.542 | −4828.7856 | −4655.7364 | −4762.7874 |
| gen-ip054 | 6920.904 | 6889.6671 | 6765.209 | 6775.7536 | 6841.6184 | 6862.2857 |
| markshare2 | 65 | 17 | 0 | 0 | 70 | 37 |
| markshare_4_0 | 1 | 1 | 1 | 1 | 1 | 5 |
| neos5 | 15 | 15 | 13 | 13.75 | 15 | 15 |
| pk1 | 19 | 11 | 0 | 0 | 15 | 16 |

Each cost is the largest of four checked objectives. Each lower bound is the weakest of the four independently certified values. Values for v8 and v10 round outwards. Peer objectives round to the nearest displayed value. [Full endpoints and open gaps](bounds.csv) distinguish certified bounds from numerical bounds reported by peers. We independently checked every returned solution against the original MPS. We did not certify the peers' dual bounds.

- **Quality under a 10 s limit.** v10 recorded 3/2/1 wins/draws/losses against COPT 9.0.1 and 4/1/1 against HiGHS 1.10.0, with absolute tolerance 10⁻⁶. On `gen-ip054` the v10 objective was still about 48.05 above COPT. On `neos5` COPT reported a lower bound near 14 and HiGHS near 13.9167. Matching the cost on that case leaves a weaker bound.
- **Evidence.** Only `markshare_4_0` was proved optimal by v8 and v10. COPT reported numerical optimality on 1/6 and HiGHS on 0/6 across all repeats. On `gen-ip002` the v10 cost of −4783.7333916 matches the [archived reference](../rsi-v6/protocol.json) within 10⁻⁶. The certified interval is still about 45.05 wide.
- **Limits.** The [size screen](../scaling/commercial/milp-limits.csv) admits six of 240 MIPLIB 2017 benchmark instances with at most 128 columns and 256 rows. We used all six in development. We cannot infer performance on the other 234. A time-limited run can still supply a solution. Our search stops at a work limit while the peers usually use the full budget. These times do not measure speed to a common proof or target.

## What changed in the solver?

The baseline is [v8](../rsi-v8/README.md). Round 9 changed the LP experiments only. The [worker](../../tools/rsi/v10/worker.py) keeps a checked incumbent and its LP bound. Its two additions use no external optimizer.

1. **Branch on a fractional integer variable.** The [tree search](../../tools/rsi/v10/tree.py) visits the lowest estimated bound first. It warm-starts dual simplex after imposing `xⱼ ≤ k` or `xⱼ ≥ k+1`. On general integer problems with no explicit upper bounds, node relaxations also seed randomized rounding and repair. Search uses floating point. Its work limits include 96 columns, 128 inequality rows and at most 768 splits, with smaller limits on larger tableaux.
2. **Try pairs of binary changes.** The [residual search](../../tools/rsi/v10/neighborhood.py) recognizes equality systems with continuous slacks and sum or minimax penalties. If two flips change the residual by `dᵢ` and `dⱼ`, the squared-distance change equals the two single changes plus `2⟨dᵢ,dⱼ⟩`. Precomputed inner products make joint moves cheap to score. Search may visit infeasible states. A cheaper point earns credit only after exact reconstruction and validation.

### What the certificate proves

For each box with bounds `l,u` and sign-compatible row prices `y`, form `r = c − Aᵀy`. The leaf bound is `bᵀy + Σⱼ min(rⱼlⱼ, rⱼuⱼ)`. A missing finite endpoint required by a nonzero price invalidates the certificate. All integer values lie on one of the two sides of the split. The minimum across leaves is therefore a lower bound even when search stops early. The [replay checker](../../tools/rsi/v10/verify.py) reconstructs the boxes, requires both children, computes each bound exactly and retains the stronger of the tree and root bounds. It permits lattice rounding only if every variable with nonzero cost is integral. Optimality requires equality with a checked feasible objective.

The [Lean theorem](../project/MixedV10.lean) proves the split and leaf rules over rational data. The [kernel replay](example.lean) checks the solution and both branches of `sparse-32-10204`. A single split on binary variable `X26` proves the optimum of 11. We chose the smallest closed certificate by node count to keep replay inexpensive. The input parser, search implementation and export are outside that theorem. [Tests](../../tests/rsi/rsi_v10_tree.py) include missing branches, illegal splits on continuous variables, price sign errors and 80 small models with independently enumerated optima. With NumPy installed, the suite also compares the new search against exact polygon vertex enumeration on 30 models with two continuous variables and rational costs.

## Scaling and the failed primary test

![Proof rates, penalized solve times and residual solution quality](curves.svg)

The [main protocol](protocol.json) froze 40 inputs before candidate evaluation. The [generator](../../tools/rsi/v10/panel10.py) uses four new seeds per size. The tests required four additional multicover proofs, at least one public objective or lower-bound improvement and no loss of a checked point, bound, proof or objective quality on any panel.

| Main panel | Cases | v8 → v10 proofs | Cheaper solutions | Median solve time, ms |
| --- | ---: | ---: | ---: | ---: |
| Primary multicover | 20 | 20 → 20 | 0 | 84.7 → 84.3 |
| Fresh residuals | 12 | 0 → 0 | 12 | 398.3 → 832.4 |
| Packing controls | 2 | 1 → 1 | 0 | 324.9 → 331.0 |
| MIPLIB development | 6 | 1 → 1 | 4 | 306.9 → 982.5 |

The primary models have 12–28 binary variables plus four continuous variables in [0,1]. Each row needs one to three units of coverage. Both solvers proved all 20 optima without invoking the new split rule. The secondary set has 36, 48 or 60 binary choices and six continuous slacks. The median of the 12 worst costs fell from 40 to 15, yet every lower bound remained zero. The two older packing controls include `packing-28-8103`, whose [separate post-check](../rsi-v8/postcheck.json) is excluded from both timed scores.

### Exploratory follow-up after seeing the baseline

We froze a [separate protocol](stress/protocol.json) after the primary baseline reached 20/20. The two solver implementations, hashes, time limits and repetition rules stayed fixed. The [follow-up generator](../../tools/rsi/v10/stress.py) uses eight continuous variables, six distinct unit coefficients per row and a demand of two. All variables have unit cost and bounds [0,1]. Each size has four seeds. Matrices are resampled until every column occurs.

| Binary variables | Proofs v8 → v10 / 4 | Stronger bounds / 4 | Median ms v8 → v10 |
| ---: | ---: | ---: | ---: |
| 24 | 2 → 4 | 2 | 229.9 → 247.7 |
| 32 | 0 → 4 | 4 | 350.3 → 369.3 |
| 40 | 0 → 4 | 4 | 514.1 → 540.4 |
| 56 | 0 → 4 | 4 | 1617.8 → 1748.6 |
| 72 | 0 → 2 | 4 | 150.4 → 638.4 |

**Proofs rose from 2/20 to 18/20.** v10 strengthened 18 lower bounds. Only `sparse-56-10201` received a cheaper solution, from 20 to a proved optimum of 19. The two open cases have 72 binary variables, with gaps below 0.475 and 0.076. Their continuous variables can have nonzero costs, so rounding these bounds up to the next integer would be unsafe.

**A limit of the generator.** The continuous variables in all 20 returned v10 solutions on the follow-up happened to be integral. Only `multicover-12-10103` and `neos5` returned fractional coordinates in the main evaluation. Future panels should include more cases where a fractional solution is necessary.

**Why the time drops at 72.** With eight continuous variables, 56 binary variables reach the [legacy importer's 64-column limit](../../tools/rsi/benchmark_mps.py). At 72 binary variables the importer immediately declines the model, so both versions skip the initial Rust search. The same happens at 60 binary choices plus six slacks in the residual panel. This change in solver path explains the discontinuity. The chart also reports PAR-2, which charges 20 seconds for each attempt without a proof and averages over all attempts. These [20 cases](stress/results.csv) have [their own summary](stress/summary.json) and cannot change the primary outcome. The next evaluation should estimate baseline difficulty on separate pilot seeds and freeze a broader public set.

## Reproduce the evidence

[Main manifest](run.json) · [368 runs](trials.jsonl.gz) · [Proofs](proofs.jsonl.gz) · [Follow-up manifest](stress/run.json) · [160 runs](stress/trials.jsonl.gz) · [Follow-up proofs](stress/proofs.jsonl.gz)

We ran in serial on one Apple M2 Pro. Solver order rotated across four repeats. Each worker received anonymous MPS bytes, one thread and 10 seconds including process startup and import, with 0.25 s reserved for return. Both numerical peers used zero absolute and relative MIP gaps and feasibility and integrality tolerances of 10⁻⁶. Only public models were run with peers. External checking was timed separately. Scores require four successful attempts. The freezes were local, without an independent registration timestamp.

Python 3.10+ can reproduce the summaries and replay the generated Python certificates offline. Full validation also needs the Rust checker, original public inputs and HiGHS for independent parsing. The Lean command requires the toolchain pinned in `proofs/`.

```sh
python3 -S tools/rsi/v10/audit.py
python3 -S tools/rsi/v10/stress.py audit
python3 -S tools/rsi/v10/comparison.py --check
python3 -S tools/rsi/v10/export_lean.py --check
python3 -m unittest discover -s tests/rsi -p 'rsi_v10_*.py'
(cd proofs && lean ../docs/project/MixedV10.lean && lean ../docs/rsi-v10/example.lean)
```

Full replay needs Git, stable Rust, cached Cargo dependencies and `highspy==1.10.0`. Use an empty build directory. Replace `--fetch` with `--public` when public inputs are cached in `artifacts/rsi/v7-inputs`.

```sh
work=artifacts/rsi/reproduce-v10
python3 tools/rsi/build_search.py --version v5 --with-defaults --output "$work/build"
python3 tools/rsi/v10/audit.py --fetch --points --checker "$work/build/oa-check-all"
python3 tools/rsi/v10/stress.py audit --points --checker "$work/build/oa-check-all"
```

For new timings add `numpy==2.2.6`, `coptpy==9.0.1` and an available COPT runtime. Use empty output directories. Wall times and time-limited objectives can vary.

```sh
python3 tools/rsi/v10/run.py --build "$work/build" --output "$work/run"
python3 tools/rsi/v10/audit.py --directory "$work/run" --public --points --checker "$work/build/oa-check-all" --write
python3 tools/rsi/v10/stress.py run --build "$work/build" --output "$work/stress"
python3 tools/rsi/v10/stress.py audit --directory "$work/stress" --points --checker "$work/build/oa-check-all" --write
```
