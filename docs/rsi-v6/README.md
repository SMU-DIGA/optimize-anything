# RSI round 6 · Proving more linear programs optimal

**English** · [简体中文](README.zh-CN.md) · [Interactive report](../rsi.en.html#round-6) · [Priorities](../plan.md#which-problems-need-attention-first) · [Per-model results](results.csv)

**Decision on 15 December 2026. Keep v6 in the lab.** On 27 small Netlib LPs, independently checked optimality rose from **4 to 18**. Eight gains came from the 17 additional models, twice the target. Nine gaps remain against COPT and HiGHS. The product CLI is unchanged.

## Why LP first?

All six failures to return a point in the [round 4 comparison](../scaling/commercial/round4.csv) were LPs. The importer required finite upper bounds on five. Exact arithmetic stopped on SC205. Reliable LP bounds also matter when pruning a mixed-integer search. This round tested continuous LPs and kept the four MIP cases as controls.

| Netlib group | Models | v5 proved | v6 proved | How to interpret it |
| --- | ---: | ---: | ---: | --- |
| Original comparison | 7 | 1 | 7 | Development cases, including BLEND used to refine pivot selection |
| Earlier training | 3 | 3 | 3 | AFIRO, SC50A, SC50B |
| Additional models | 17 | 0 | 8 | Primary test, includes unsupported files |
| Total | 27 | 4 | 18 | Each model counts once |

The [protocol](protocol.json) required at least four extra proofs on the 17 and at least five proofs on the original seven. Across all 91 models, v6 lost no stable proof or checked point. No model's worst objective over the four runs got worse. Every submitted OA certificate passed replay. This is a local pre-run protocol, without an external preregistration timestamp. Public inputs are discoverable and the additional set is small.

## Matched comparison

Every method got the same uncompressed MPS bytes for the 31 public models. Each score requires success on **all four** attempts. A checked point must satisfy the original MPS to the common absolute tolerance of 10⁻⁶, including integrality and objective consistency. A feasible incumbent at a time limit can count. An import failure or timeout without a point earns zero.

| Method | LP points / 27 | MIP points / 4 | Total / 31 | Reference hits / 11 | Independent OA optima / 31 | Solver-reported numerical optima / 31 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Lab v5 | 4 | 4 | 8 | 2 | 4 | — |
| Lab v6 | 18 | 4 | 22 | 7 | 18 | — |
| COPT 9.0.1 | 27 | 4 | 31 | 8 | — | 28 |
| HiGHS 1.10.0 | 27 | 4 | 31 | 7 | — | 27 |

- **Reference quality.** Only the [original 11](../scaling/commercial/matched.jsonl) had frozen targets and tolerances. On those 11, v5 → v6 went from 5 → 11 checked points and 1 → 7 exact optima. SCAGR7 counts as a miss for all four. The exact minimum of the pinned file is −291423728041373/125000000 = −2331389.824330984. Both numerical results agree to the displayed precision. The older target is −2331389.2548 with tolerance 0.00005. We kept it unchanged.
- **Integers.** The four v6 MIPs used the v5 fallback and yielded feasibility proofs only. On markshare_4_0 the value 1 matches the target. On neos5 we got 16 against 15 for both peers. The relative misses on gen-ip002 and gen-ip054 were 3.93% and 7.68%. The other 236 cases in the [MIPLIB screen](../scaling/commercial/miplib2017-screen.csv) were outside this run.
- **Latency.** On the 18 LPs with points from v6 and both peers, median wall times were 75.84 ms for v6, 74.90 ms for COPT and 65.49 ms for HiGHS. External checks took another 11.51, 5.47 and 5.50 ms respectively. Each statistic is the median of per-model medians. Process startup contributes to these small-case times. The selected subset omits nine LPs solved only by the peers. These measurements cannot establish general speed parity.

## What earns an exact proof?

The [experimental reader](../../tools/rsi/v6/model.py) accepts continuous minimization with nonnegative columns, implicit infinite upper bounds, a single linear objective without offset, and equality or one-sided rows. It handles up to 1,024 columns and 2,048 constraints in a fixed MPS subset. The [two-phase simplex](../../tools/rsi/v6/basis.py) uses NumPy to select a basis, with a 20,000-pivot cap. It reconstructs a primal solution `x` and row prices `y` from the decimal coefficients by sparse rational elimination. There is no call to an external optimizer on this path. Unhandled input or failure to certify a basis falls back to the v5 CLI within the remaining budget.

The [separate checker](../../tools/rsi/v6/verify.py) reads the original fixed-field MPS with Python's standard library. It checks every primal row and `x ≥ 0`. Prices are nonpositive for ≤, nonnegative for ≥ and unrestricted for equalities. With `Aᵀy ≤ c`, every feasible `z` satisfies `bᵀy ≤ yᵀAz ≤ cᵀz`. The checker requires exact equality `bᵀy = cᵀx`. Floating-point tolerance never closes a proof. Failure to find a witness establishes neither infeasibility nor unboundedness.

[Lean](../project/NetlibV6.lean) proves this rule over the rationals. The [self-contained replay](example.lean) also proves the optimum **−42627/16** on dense-16-2403, where v5 hit its arithmetic limit. The file contains that model, primal and dual vectors. Neither the translator, solver implementations nor individual public Netlib files are covered by this theorem. The legacy Rust checker verifies its own converted model. Full replay independently regenerates that conversion. Every solver's points also pass through the [common check](../../tools/scaling/matched_check.py) using the HiGHS file reader without optimization.

## Scaling and remaining failures

![Proof coverage and penalized solve times for sparse and dense LPs](curves.svg)

[60 generated LPs](../../tools/rsi/v6/synthetic.py) cross five sizes with two densities and six seeds (2401–2406). Each has n variables and n constraints, four or n/2 nonzero coefficients per row, a feasible origin and a planted unique optimum. The binding submatrix is strictly diagonally dominant after permutation. The solver only receives the MPS. No commercial comparison was run on this structured set.

| Variables | Sparse proofs v5 → v6 / 6 | Dense proofs v5 → v6 / 6 | v6 sparse mean | v6 dense mean |
| ---: | ---: | ---: | ---: | ---: |
| 16 | 6 → 6 | 4 → 6 | 60.7 ms | 62.6 ms |
| 32 | 1 → 6 | 0 → 6 | 62.1 ms | 67.5 ms |
| 64 | 0 → 6 | 0 → 6 | 64.1 ms | 96.4 ms |
| 128 | 2 → 6 | 0 → 6 | 68.9 ms | 340.1 ms |
| 256 | 0 → 6 | 0 → 6 | 83.5 ms | 3,356.0 ms |

PAR-2 averages 24 attempts per cell with a 20 s penalty per missing proof. v6 proved 60/60 against 13/60, so its PAR-2 equals its mean solve time. It was slower on the easiest sparse cell (v5 took 32.0 ms). Doubling dense size from 128 to 256 cost about 9.9×. This test establishes no general capacity limit. Among public successes SCSD1 had 760 columns and 77 rows. SCAGR25 had 500 columns and 471 rows.

All nine outstanding LPs have explicit bounds. First handle finite bounds and fixed variables on BORE3D, GROW7, KB2 and RECIPE. KB2 hit an arithmetic limit on fallback. The other eight failed import. CAPRI and VTPBASE include free variables, BOEING2 includes ranges, and STANDATA and STANDGUB exceed 1,024 columns. Test these as regressions and reserve new models for the next primary score.

## Reproduce and audit

The [pinned Netlib tree](https://api.github.com/repos/coin-or-tools/Data-Netlib/git/trees/f1cc423067407d55d579c9c35fb01edf860dbc24) has 91 `.mps.gz` entries. We used **all 27** no larger than 12,288 compressed bytes plus the four previously selected MIPLIB 2017 controls. File size favors small, compressible models. [Input hashes and order](protocol.json), [environment](run.json), [976 trials](trials.jsonl.gz), [99 distinct proof bundles](proofs.jsonl.gz), [244 model-method rows](results.csv) and [scores](summary.json) are available. The 496 public attempts and 480 synthetic attempts ran serially on one Apple M2 Pro with one build, four rotating positions on public models and alternating order on synthetic models.

One process per attempt, single-thread settings, 10 s wall budget including startup and import, 0.25 s reserved for return, zero MIP gaps requested from both numerical solvers. The parent enforces the wall limit. External checks run separately. Timing and solver incumbents can vary on another host. The [worker](../../tools/rsi/v6/worker.py) uses the [existing adapters](../../tools/scaling/matched_worker.py). The [thread environment](../../tools/scaling/matched.py) is configured, without OS-level thread tracing.

From the repository root, Python 3.10+ can recompute the scores and check the 60 generated LP proofs offline. Without the public files and Rust checker the audit explicitly reports partial replay. The Lean commands use the toolchain pinned in `proofs`.

```sh
python3 -S tools/rsi/v6/audit.py
python3 -S tools/rsi/v6/export_lean.py --check
python3 -m unittest discover -s tests/rsi -p 'rsi_v6_*.py'
(cd proofs && lean ../docs/project/NetlibV6.lean && lean ../docs/rsi-v6/example.lean)
```

For full replay use Git, stable Rust, cached Cargo dependencies and `highspy==1.10.0` in a Python environment. Use fresh output directories. `--fetch` downloads missing public inputs and checks both compressed and raw hashes. With the files in `artifacts/rsi/v6-inputs` use `--public` instead. Full replay checked 78 LP certificates, 21 Rust bundles and 144 distinct model-point-objective combinations.

```sh
work=artifacts/rsi/reproduce-v6
python3 tools/rsi/build_search.py --version v5 --with-defaults --output "$work/build"
python3 tools/rsi/v6/audit.py --fetch --points --checker "$work/build/oa-check-all"
```

To repeat timing, also install `numpy==2.2.6` and `coptpy==9.0.1` and ensure COPT can solve these sizes. The measured interpreter was Python 3.10.10. Keep other workloads idle.

```sh
python3 tools/rsi/v6/bench.py --build "$work/build" --output "$work/run"
python3 tools/rsi/v6/audit.py --directory "$work/run" --write --public --points --checker "$work/build/oa-check-all"
```
