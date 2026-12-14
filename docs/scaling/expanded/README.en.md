# Scaling continuous linear programs

**English** · [简体中文](README.md) · [Project overview](../../../README.md) · [Earlier scaling study](../README.en.md) · [Commercial comparisons](../commercial/README.md)

13 December 2026 · Baseline `325ac2b` · Both release builds ran the product command `oa solve MODEL --json`.

**The number of holdout inputs with exact proofs in all five runs rose from 22 to 56 out of 78.** All 34 newly proved cases exceeded the old input limits. On the 22 cases both versions proved, elapsed time changed little. Most gains came from paths, block structures and transportation models.

![Exact proof coverage for structured and random LPs, and solve times for four structured families in the expanded implementation](scaling.png)

The chart uses evaluation seeds 41 and 73. Each horizontal axis uses a logarithmic scale, as does the time axis on the right. At each size the left panel covers eight cases and the middle panel covers four. Each point on the right is the median of two per-case medians. Some baseline and candidate points overlap. Six additional boundary probes appear in the table below. Lines connect observations. We made no estimates at untested sizes.

## What happened on public models?

This section preserves the original LP expansion results. A [later run with the revised MPS reader](../commercial/netlib-current.csv) accepted the syntax of BLEND and STOCFOR1 but still could not derive finite upper bounds. The counts stayed at two imports and one proof of optimality.

We chose seven [Netlib LPs](https://netlib.org/lp/data/readme) that exceeded the old size limits to test MPS compatibility separately from the synthetic workloads. Each version had two seconds per imported model. We repeated the entire screen once and obtained the same result on every case.

**The expanded product proved 1/7 optima, up from 0/7.** As a numerical reference, single-threaded HiGHS 1.10.0 returned optima for all seven unmodified files from [a pinned COIN-OR revision](https://github.com/coin-or-tools/Data-Netlib/tree/f1cc423067407d55d579c9c35fb01edf860dbc24), with no time limit. Different input paths, precision and deadlines preclude a speed comparison.

| Original case | Archived outcome |
| --- | --- |
| SC105 | 103 variables, 105 constraints. The baseline rejected the size. The new solver proved an optimum of −5064062500/97008861, matching the published figure to its reported precision. [Full certificate](sc105-candidate.json) |
| SC205 | 203 variables, 205 constraints. The baseline rejected the size. The new solver reached its exact arithmetic limit. |
| ADLITTLE, SCAGR7, SHARE2B | Bound propagation could not derive finite upper bounds for every column. We supplied no artificial bounds, so neither solver ran. |
| BLEND, STOCFOR1 | The original reader rejected extra descriptive text after the `NAME` header. Neither solver ran. |

The [per-case data](netlib.csv) retain every failure, original URL, input hash, Netlib summary value and tolerance. For SCAGR7 the summary lists −2331389.2548. HiGHS returned about −2331389.824331, matching the [historical CPLEX entry on the same Netlib page](https://netlib.org/lp/data/readme) at the displayed precision. We preserved both sources. Our solver produced no certificate on this case. A matched commercial benchmark remains open.

## Same inputs, same deadlines

We started a fresh process five times per case and version. A case counted toward coverage only if **all five runs finished within two seconds and every proof passed verification**. Optimality required an exact zero gap. Infeasibility required a Farkas certificate. Timeouts, rejected inputs and unresolved cases stay in the denominator. A bad certificate, changed input, incorrect checked objective or abnormal exit would invalidate the batch.

| Holdout family | Cases | Baseline proved | Expanded proved | What stopped the expanded solver? |
| --- | ---: | ---: | ---: | --- |
| LP relaxation of maximum-weight independent set on a path | 12 | 4 | 12 | All passed |
| Rational block LPs with shuffled columns | 12 | 4 | 12 | All passed |
| Balanced transportation | 12 | 4 | 12 | All passed |
| Transportation with inconsistent supply and demand | 12 | 4 | 12 | All proved infeasible |
| Random LPs with four nonzeros per row | 12 | 2 | 2 | 10 arithmetic limits |
| Random dense LPs | 12 | 4 | 6 | 4 arithmetic limits, 2 timeouts |
| Boundary probes | 6 | 0 | 0 | 2 arithmetic limits, 4 deliberately oversized |
| **All cases** | **78** | **22** | **56** | **16 arithmetic limits, 2 timeouts, 4 rejections** |

- The baseline proved 18 optima and four cases of infeasibility. It rejected 50 cases by size, hit four arithmetic limits and timed out twice. The expanded solver proved 44 optima and 12 cases of infeasibility, preserving all 22 prior proofs.
- We used two distinct inputs for each boundary shape. At 64 variables and 129 rows, the expanded solver accepted the size and stopped during arithmetic. Inputs with 1,025 variables or 2,049 rows still failed the size check. Restricting the denominator to models within the new limits gives 56/74. Both versions proved 22 of the 28 inputs within both sets of limits.
- For each of the 22 cases solved by both builds, we took the median wall time across five runs. These medians summed to 883.434 ms for the baseline and 878.400 ms for the expanded solver. Fourteen cases ran faster and eight slower. The roughly 0.57% combined change gives little evidence of general speed gains. On the 11 common cases from the development seed, time increased from 745.825 ms to 789.949 ms.
- In the random dense family, both 64-variable cases timed out and both 128-variable cases passed. The two sizes used different backends and coefficients. Isolating the cause requires a controlled experiment.

## Results at 1,024 variables

Each seed column gives the median of five runs. Peak memory is the maximum across all ten launches for that family. The expanded solver passed all 40 runs on eight inputs across four families. The baseline rejected all eight inputs.

| Model | Explicit rows | Seed 41 | Seed 73 | Peak RSS |
| --- | ---: | ---: | ---: | ---: |
| Path | 1,023 | 255.8 ms | 246.7 ms | 122.7 MiB |
| Blocks | 1,024 | 593.0 ms | 595.5 ms | 125.0 MiB |
| Balanced transportation | 64 | 407.9 ms | 381.3 ms | 23.8 MiB |
| Inconsistent supply and demand | 64 | 158.7 ms | 164.6 ms | 21.1 MiB |

Continuous LPs require finite lower and upper bounds. The dimension checks permit 1,024 variables and 2,048 explicit rows. The CLI limits each input and exported file to 8 MiB. The solver uses sparse columns internally, but JSON still lists every zero coefficient. A matrix at both dimension limits exceeds the file budget. Mixed-integer linear problems retain the limits of 64 variables and 128 rows. Limits for other families also stayed fixed. These measurements give no guarantee that an arbitrary 1,024-variable LP will finish in two seconds.

## Regression across the original 45 problems

The [case-by-case comparison](cross-family.csv) covers 27 continuous LPs, six mixed-integer linear models, three convex quadratic programs, seven bounded polynomial models and two combinatorial problems. Each product build ran once per problem, with a ten-second limit followed by replay using the same external checker. Each build returned 34 optima, two proofs of infeasibility, eight proofs of feasibility alone and one unresolved case. Proof level, verified objective, absolute gap and reference error were identical per case. This single-run comparison tests quality only. We excluded it from speed and release decisions.

## Reproduction and independent checks

The [generator](../../../tools/scaling/expanded_cases.py) fixes 39 inputs per seed. Seed 0 was used for development and policy selection, with 11/39 proofs increasing to 27/39. We report that seed separately. We chose seeds 41 and 73 before the evaluation and left them out of tuning. They follow the same distribution as the development cases. The generator determines the mix, and five repetitions measure stability on each fixed case. Independent industrial workloads are still needed.

1. The [timer](../../../tools/scaling/expanded_bench.py) uses seed 713 to shuffle the schedule, pairs the builds by case and alternates which runs first. There were 117 inputs and 1,170 calls. Wall time spans process startup through exit, including parsing, solving, internal verification and JSON output. Input file preparation and external replay were excluded. We kept every sample, including first launches. Peak resident memory comes from `wait4` for the child process.
2. We replayed both builds' evidence in a separate process with the new `oa-check-all`, using ten seconds per replay and matching each original model digest. The Rust solver and checker share canonicalization and rational arithmetic. To check for shared errors, a [separate Python audit](../../../tools/scaling/expanded_audit.py) used `Fraction` to reconstruct rows and bounds from the input. It checked primal feasibility, dual signs, column equations and equal primal and dual objectives, or a strict contradiction for infeasibility. The 580 certified runs produced 83 distinct bundles. We recomputed each distinct proof once and checked the digest, input, claim and objective on every run.
3. For 27 cases per seed we have independent mathematical expectations. We used dynamic programming for paths, constructed feasible points with matching objective bounds for blocks and transportation, and compared total supply and demand for inconsistent transportation cases. Twelve more cases per seed use random coefficients. [HiGHS 1.8.0 in SciPy 1.15.3](reference.csv) reported 99 numerical optima and 18 numerical infeasibility results on the full 117. The largest recomputed row or bound violation was about 4.49 × 10⁻¹⁰. All exact claims agreed with the reference using an absolute objective tolerance of 10⁻⁶. These numerical checks had no deadline.
4. The test machine was an Apple M2 Pro with 16 GiB, macOS 15.7.9 arm64, Rust 1.99.1 and Python 3.10.10. We did not lock CPU frequency. Scheduling and caching affect local times. Digests check the consistency of files and proofs. They cannot authenticate the clock, environment or provenance of timing records. We ran no matched commercial solver experiment.

### Archived evidence

The [per-case summary](summary.csv) lists solve times only for inputs that passed all five runs. Raw logs retain every outcome, wall and CPU time, memory, termination reason, pivot count, input digest and bundle digest. Each `proofs.json` omits only the model that can be regenerated from its seed. Replay reconstructs the full `bundles/<sha>.json` and checks the original length and digest.

| Group | Attempts | Environment and binary digests | Distinct certificates |
| --- | --- | --- | --- |
| Development 0 | [CSV](seed-0/runs.csv) | [Metadata](seed-0/meta.json) | [Proofs](seed-0/proofs.json) |
| Holdout 41 | [CSV](seed-41/runs.csv) | [Metadata](seed-41/meta.json) | [Proofs](seed-41/proofs.json) |
| Holdout 73 | [CSV](seed-73/runs.csv) | [Metadata](seed-73/meta.json) | [Proofs](seed-73/proofs.json) |

Run the offline checks from the repository root with Python 3.10 or later. These commands need only the standard library.

```sh
python3 tools/scaling/expanded_report.py --check
python3 tests/scaling/netlib_check_smoke.py
```

### Run new measurements

Use macOS or Linux, a Git checkout containing `325ac2b`, a Rust toolchain with Cargo dependencies, Python 3.10 or later, SciPy and Matplotlib. The commands below keep the original proof bundles in a new directory and produce a separate report. Run the following blocks in the same shell.

```sh
work=$(mktemp -d)
mkdir "$work/old"
git archive 325ac2b | tar -x -C "$work/old"
(cd "$work/old" && cargo build --locked --release -j1 -p optimize-cli --bin oa)
cargo build --locked --release -j1 -p optimize-cli --bin oa -p solver-lab --bin oa-check-all
for seed in 0 41 73; do
  python3 tools/scaling/expanded_bench.py --seed "$seed" --timeout 2 --repeats 5 \
    --baseline "$work/old/target/release/oa" --candidate target/release/oa \
    --checker target/release/oa-check-all --output "$work/seed-$seed" || exit 1
done
python3 tools/scaling/expanded_reference.py --output "$work/reference.csv"
python3 tools/scaling/expanded_report.py --publish "$work" --root "$work/report"
```

The 45-case regression also needs the historical public benchmark cache. Skip the fetch command if that cache is ready.

```sh
python3 tools/rsi/public_benchmarks.py --fetch
python3 tools/scaling/cross_family.py --baseline "$work/old/target/release/oa" \
  --candidate target/release/oa --checker target/release/oa-check-all --output "$work/cross-family.csv"
```

The seven public LPs additionally require `highspy==1.10.0`. The first run downloads MPS files with pinned digests. Omit `--fetch` on subsequent offline runs.

```sh
python3 tools/scaling/netlib_check.py --fetch --cache "$work/netlib" \
  --baseline "$work/old/target/release/oa" --candidate target/release/oa \
  --checker target/release/oa-check-all --output "$work/netlib.csv"
```
