# How large a problem can the solver handle?

**English** · [简体中文](README.md) · [Project overview](../../README.md) · [Expanded LP evaluation](expanded/README.en.md) · [Commercial comparisons](commercial/README.md)

This is the **12 December 2026 baseline**, when linear programs (LPs) were limited to 64 variables and 128 explicit constraints. For the subsequent 1,024-variable implementation, see the [paired LP evaluation](expanded/README.en.md).

We ran the release build of `oa` serially on an Apple M2 Pro with 10 cores and 16 GiB of memory. The 12 workloads covered 109 sizes and 1,090 solves. Each solve had two seconds, a configurable budget for interactive use. Every returned certificate was checked again in a separate process.

**How far did every run prove the exact optimum within two seconds?** Dense LPs passed at every tested size through 40 variables. LPs with four nonzero coefficients per row and all-binary project selection passed through 24. Knapsack passed through 32. Pairwise LPs and project selection with half the variables continuous passed through the old input limit of 64. These thresholds describe the particular samples and sizes we tested. They do not estimate the probability of success on a new model.

[All runs](runs.csv) · [By size](summary.csv) · [Objective checks](objectives.csv) · [Timeout retries](extended/runs.csv) · [Input limits and certificate definitions](../optimization-guarantees.en.md)

## How proof coverage changes with size

![Time and proof outcomes as size increases. Top row from left to right, pairwise, four-term and dense LPs. Bottom row, binary project selection, mixed project selection and knapsack.](linear.png)

The archived figures use Chinese labels. Read each blue line with the bars below it. The line shows median wall time across **all** attempts, including timeouts capped at 2,000 ms. The shaded band spans the 25th to 75th percentiles. Time is on a log scale. For each set of ten attempts, green counts exact optima, blue counts certified gaps of at most 0.001, amber counts feasibility alone, purple counts runs without a certificate, and red counts timeouts. The drop in elapsed time beyond 32 variables for four-term LPs reflects earlier arithmetic failures.

| Model | Variables / explicit rows | Optima proved in 2 s | Median over all attempts | Other outcomes |
| --- | ---: | ---: | ---: | --- |
| Pairwise LP | 64 / 128 | 10/10 | 19.1 ms | None |
| Four-term LP | 24 / 48 | 10/10 | 131.7 ms | None |
| Four-term LP | 32 / 64 | 1/10 | 352.7 ms | 9 arithmetic limits |
| Dense LP | 40 / 80 | 10/10 | 892.6 ms | None |
| Dense LP | 48 / 96 | 3/10 | 2,000 ms | 7 timeouts |
| Dense LP | 64 / 128 | 0/10 | 2,000 ms | 10 timeouts |
| All-binary project selection | 24 / 3 | 10/10 | 142.6 ms | None |
| All-binary project selection | 32 / 3 | 9/10 | 318.3 ms | 1 feasible only |
| All-binary project selection | 48 / 3 | 1/10 | 721.8 ms | 9 feasible only |
| All-binary project selection | 64 / 3 | 0/10 | 1,062.5 ms | 10 feasible only |
| Half-continuous project selection | 64 / 3 | 10/10 | 215.1 ms | None |
| 0/1 knapsack | 64 / 1 | 3/10 | 371.8 ms | 7 feasible only |

**Integrality matters.** Both project selection groups share their objective and constraints. Relaxing every other variable from binary to continuous in [0, 1] changes the feasible region. All ten 64-variable binary cases used the full 20,000 LP pivots. One point matched the numerical optimum reported by HiGHS. Across all ten, median revenue loss relative to that reference was 0.90%, with a maximum of 1.58%. These losses were measured after the run. The solver certified only feasibility.

## What if we wait longer?

We retried all 28 timeouts once with the same executable and inputs, raising the limit to ten seconds. Of these, 25 yielded exact optimality certificates and three reached the `i128` arithmetic limit. The original observations remain in the archive.

| Dense LP size | Optima in first 2 s run | Retried | Additional optima | Total across both runs |
| --- | ---: | ---: | ---: | ---: |
| 48 variables, 96 rows | 3/10 | 7 | 6 | 9/10 |
| 56 variables, 112 rows | 0/10 | 9 | 8 | 8/10 |
| 64 variables, 128 rows | 0/10 | 10 | 9 | 9/10 |
| 32 variables, 128 rows | 8/10 | 2 | 2 | 10/10 |

All ten 64-variable cases were retried, with a median wall time of 5.18 seconds. For the other sizes, only the timeouts ran again, so the combined counts do not represent a separate ten-second evaluation. One 56-variable case hit the arithmetic limit in the first run.

## More constraints, integer stress tests and specialized models

![Time and proof outcomes. Top row, a row-count sweep, a binary stress test and convex quadratic problems. Bottom row, assignment, directed traveling salesperson and nonconvex double-well problems.](special.png)

- With 32 continuous variables, increasing the explicit constraint count from 4 to 96 raised median time from 10.2 to 916.3 ms. At 128 rows, 8/10 runs proved optimality within two seconds.
- A symmetric binary model maximizes Σxᵢ subject to 2Σxᵢ ≤ 2⌊n/2⌋ + 1. With nine variables the solver proved optimality after exploring 503 nodes. With ten it reached the 512-node limit and proved only feasibility. At each size the same mathematical instance ran ten times.
- At their respective input limits, eight-variable convex quadratic programs, 8 × 8 assignments and seven-city directed traveling salesperson problems each returned ten exact proofs. Median times were 10.9, 9.1 and 46.3 ms. Assignment expands to 64 binary variables. The tour model expands to 48 variables and 44 explicit constraints.
- In one dimension, all ten nonconvex double-well runs certified an absolute gap of at most 0.001. In dimensions two through eight, all 70 runs hit the 2,047-node budget and certified only feasibility. A separate analytical check showed that each returned point attained the minimum.

## Memory

![Peak resident memory by size for all twelve workloads, in the same order as the preceding two figures.](memory.png)

The largest peak resident set size (RSS) in the first run was **15.78 MiB** for a project selection problem with 64 binary variables. Blue shows the median, shading covers the middle 50%, and orange triangles show maxima. Measurements include runtime and serialization memory in the solver process. Monitoring stopped when a timed-out process was killed. Codex, Python, subsequent verification and other services are excluded.

## Methods and evidence

The first run produced 873 proofs of optimality, 10 certified gap bounds, 129 proofs of feasibility alone, 50 arithmetic stops and 28 timeouts. Each count is a run. Sampling density and difficulty vary by workload, and some cases overlap. A pooled success rate would be misleading.

1. We ran macOS 15.7.9 arm64, Rust 1.99.1 and Python 3.10.10 on a working tree based on `c532fd7` with local changes. [Metadata](meta.json) includes SHA-256 digests for the executable and generator. We warmed up `oa solve MODEL --json` three times and ran cases serially in a shuffled order with seed 713. Each size used seeds 0–9. We retained every case without resampling.
2. Wall time runs from just before starting a fresh process until `wait4` returns. It includes startup, JSON input, conversion, solving, internal verification and output. The roughly 4–5 ms seen for small models includes startup. Case generation, voice, language models, Python postprocessing and subsequent verification are outside the timed interval. Raw CSV times include termination and cleanup. Charts cap timeouts and show measured sizes only.
3. We matched each certificate bundle to the input and replayed `oa verify BUNDLE --json` in a second process using the same Rust checker. The claim, solution, objective, bounds and gap had to agree. Median replay time was 5.0 ms on the first run. Bundle digests use canonical JSON.
4. A [separate reference script](../../tools/scaling/reference.py) checked LP and project selection objectives using HiGHS in SciPy 1.15.3, with absolute tolerance `1e-6` and relative MIP gap set to zero. Other references use dynamic programming for knapsack, enumeration for assignments and tours, a clipped projection for convex quadratics, and analytical solutions for the stress and double-well cases. It checked [1,012 certified outcomes](reference.json) and [25 certified retries](extended/reference.json). Feasible-only answers must not beat the reference optimum. Of 129 such answers, 103 matched the reference, and all remain classified as feasible only. `loss_pct` divides objective deterioration by the absolute reference value and expresses it as a percentage. Losses within numerical tolerance count as zero.

### How we generated the cases

The [generator](../../tools/scaling/cases.py) encodes numbers as strings. These workloads explore structure, size and search budgets separately from the RSI training and holdout sets.

- All three continuous LP families maximize random integer rewards from 1 to 100 with variables in [0, 1] and twice as many rows as variables. Each pairwise row selects two distinct variables and limits their sum to one. Four-term and dense rows use four columns and all columns respectively, with random integer weights from 1 to 9. Capacity is half the row sum rounded down. The row sweep at 32 variables uses shared row prefixes, so its 64-row case duplicates the 32-variable dense LP for each seed.
- Project selection uses three dense capacity constraints. Knapsack weights range from 1 to 50 and values from 1 to 100. Capacity is half the total weight rounded down. Assignment and tours use integer costs from 1 to 100, with a zero diagonal for tours.
- Convex quadratics minimize 4Σxᵢ² − Σcᵢxᵢ with cᵢ from 1 to 12, 0 ≤ xᵢ ≤ 1 and Σxᵢ ≤ n/3. Double-well problems minimize Σwᵢ(xᵢ⁴ − 2xᵢ²)/(10n), with wᵢ from 5 to 10 and each variable in [−2, 2].

### Run the sweep

From the repository root on macOS or Linux, use Python 3.10 or later and the Rust toolchain. The timer uses the Python standard library. Figures require Matplotlib and a Chinese font such as Noto Sans CJK SC. Reference checks require SciPy with `milp`. The following commands use the checked-out solver and write to a fresh directory. Compare the executable digest with [the archived metadata](meta.json) before interpreting differences.

```sh
cargo build --locked --release -p optimize-cli --bin oa
out=$(mktemp -d)
python3 tools/scaling/bench.py --output "$out"
python3 tools/scaling/report.py "$out"
python3 tools/scaling/reference.py "$out" --details
python3 tools/scaling/bench.py --retry-timeouts "$out" --timeout 10 --output "$out/extended"
python3 tools/scaling/reference.py "$out/extended" --details
```

To replay one case, use the `family`, `size` and `seed` columns from the CSV. This example reconstructs the 64-variable project selection model with seed 9 and verifies the exported certificate.

```sh
PYTHONPATH=tools/scaling python3 -c 'from cases import model; import json; print(json.dumps(model("binary",64,9)))' > "$out/model.json"
target/release/oa solve "$out/model.json" --json --output "$out/proof.json"
target/release/oa verify "$out/proof.json" --json
```
