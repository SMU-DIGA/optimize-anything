# Commercial solver comparison · 13 December 2026

**English** · [简体中文](README.zh-CN.md) · [Project overview](../../../README.md) · [Project comparison charts](../../../solver-plan.html#commercial) · [Expanded LP evaluation](../expanded/README.en.md)

## Round 3 · MIPLIB 2017

The importer now accepts **three of the four** original models within our size limits, up from two. The experimental v3 search improved the feasible objective on `markshare_4_0` from 63 to 1. The Rust checker accepted **two feasible points and zero optimality proofs** for each of the three builds. The product still uses its original search.

We screened **all 240** [MIPLIB 2017 benchmark models](https://miplib.zib.de/tag_benchmark.html) before presolve. Four fit the MILP limits of 64 variables and 128 constraints. We attempted all four, keeping import failures in the denominator. The other 236 exceeded at least one limit. The [size curve](milp-limits.csv) holds the row limit at twice the variable limit. Only its first point describes the current implementation.

All four objectives are minimized. The column headings link to case logs with file hashes, solver statuses and checker outcomes.

| Original instance | Published minimum | [Product](miplib2017-current.csv) | [Experimental v2](miplib2017-v2.csv) | [Experimental v3](miplib2017-v3.csv) |
| --- | ---: | --- | --- | --- |
| gen-ip002 | −4783.733392 | Arithmetic limit | Arithmetic limit | Arithmetic limit |
| gen-ip054 | 6840.96564179 | Import refused | Import refused | Import refused |
| markshare_4_0 | 1 | 63, node limit | 63, node limit | 1, LP iteration limit |
| neos5 | 15 | 16, LP iteration limit | 16, LP iteration limit | 16, LP iteration limit |

Each successful import received one default solve per build. The product ran through `oa`, and v2 and v3 ran through `oa-solver-lab`. The search limits were 512 nodes and 20,000 LP iterations. Each solver and checker process had its own 10 s wall limit. On `markshare_4_0`, v3 used 367 nodes and all 20,000 iterations. Product and v2 exhausted the node budget after 16,358 and 15,967 iterations respectively. We draw no timing conclusion from this screen. These cases are separate from the MIPLIB 3.0 fixtures in the [45-case RSI report](../../rsi.en.html).

All three builds used the same frozen `oa-check-all` executable to replay evidence against the converted model. We also read the original MPS files with HiGHS 1.10.0 and checked each returned point by column name against its bounds, integrality, rows and objective. These point checks alone cannot establish equivalence of the full formulations.

### Why the two import outcomes differ

The [original screen at 69fdb2b](miplib2017-screen.csv) rejected both `gen-ip` files at integer lower-bound records (`LI`). The [updated reader](../../../tools/rsi/benchmark_mps.py) handles `LI` and `UI`. Both files declare integer lower bounds of zero and omit upper bounds.

* [gen-ip002](https://miplib.zib.de/WebData/instances/gen-ip002.mps.gz) has 24 inequalities of the form `Ax ≤ b`. Sum them once and add five more copies of row `R0000016`. The resulting inequality `a·x ≤ B` has all 41 coefficients strictly positive. Nonnegativity and integrality imply `xᵢ ≤ floor(B/aᵢ)`. These exact upper bounds range from 17 to 1,624. All three builds imported the model and reached the arithmetic limit after two LP iterations at the root.
* [gen-ip054](https://miplib.zib.de/WebData/instances/gen-ip054.mps.gz) has an unbounded feasible set. Set all 30 variables to 2 except `C0000007` and `C0000029`, which both take 6. Substitution satisfies all 27 inequalities. Every coefficient of `C0000007` is nonpositive in these ≤ rows. Adding any nonnegative integer to that variable preserves feasibility. Its objective coefficient is positive, so this direction increases cost. The importer requires a finite box that preserves all feasible points and rejects this instance. This hand-checked example is excluded from solver results.

### A separate proof for markshare_4_0

The [audit record](markshare-audit.json) contains the v3 point, input and evidence hashes, the Rust claim `exact_feasible`, and the result of a [standalone Python audit](../../../tools/scaling/miplib_residual_audit.py). The audit reads the original integer coefficients. Its four equations have form `Ax + s = b`, with 30 binary choices and four nonnegative continuous slacks. Every feasible slack is integral because `s = b − Ax`. The objective is their sum.

The v3 point has slack vector `(0, 1, 0, 0)` and cost 1. A lower cost would require all slacks to vanish. The audit split the 30 columns into two halves, enumerated 32,768 subset sums per half and found no complementary pair summing to `b`. This proves the minimum is 1 for this specific instance without using its published optimum. The structure of this instance informed the heuristic, so this is an exploratory result. The separate proof leaves the Rust result and RSI acceptance counts unchanged.

## Netlib · seven continuous LPs

The [current Netlib screen](netlib-current.csv) compares the pre-expansion LP binary at `325ac2b` with the current product. The CSV calls these columns `baseline` and `candidate`. Each imported case received a 2 s solve limit per binary. This experiment measures the product LP path separately from the v2 and v3 integer searches.

* **2/7 imported, 1/7 proved optimal.** Both imports exceeded the old dimension limits. The current product proved the [SC105 optimum](../expanded/sc105-candidate.json) of `−5064062500/97008861`. SC205 reached the arithmetic limit.
* **5/7 lacked derived finite upper bounds.** ADLITTLE, SCAGR7 and SHARE2B remained blocked. BLEND and STOCFOR1 progressed past the descriptive `NAME` lines in the [earlier screen](../expanded/netlib.csv). BLEND also required a blank fixed-field RHS vector name. Those syntax fixes left the solve count unchanged.
* HiGHS 1.10.0 solved the seven original files numerically with one thread and no deadline. Its SCAGR7 value differs from the [Netlib summary](https://netlib.org/lp/data/readme). Both values remain in the CSV.

## Reproduce

Run from the repository root with Python 3.10 or later, `highspy==1.10.0`, Git, Rust and `curl`. The experimental builder applies the three reviewed patches to a temporary source copy. It uses offline Cargo builds, so populate the dependency cache first. Use a fresh output directory for each run.

```sh
set -e
work=$(mktemp -d)
curl --fail --location https://miplib.zib.de/tag_benchmark.html -o "$work/benchmark.html"
python3 tools/scaling/miplib_dimensions.py "$work/benchmark.html" --check
for name in gen-ip002 gen-ip054 markshare_4_0 neos5
do
  curl --fail --location "https://miplib.zib.de/WebData/instances/$name.mps.gz" -o "$work/$name.mps.gz"
done
cargo fetch --locked
cargo build --locked --release -j1 -p optimize-cli --bin oa -p solver-lab --bin oa-check-all
python3 tools/rsi/build_search.py --version v3 --output "$work/build"
python3 tools/scaling/miplib_screen.py --cache "$work" --solver target/release/oa \
  --checker "$work/build/oa-check-all" --check-mps --output "$work/miplib2017-current.csv"
python3 tools/scaling/miplib_screen.py --cache "$work" --solver "$work/build/baseline" \
  --checker "$work/build/oa-check-all" --check-mps --output "$work/miplib2017-v2.csv"
python3 tools/scaling/miplib_screen.py --cache "$work" --solver "$work/build/candidate" \
  --checker "$work/build/oa-check-all" --check-mps --output "$work/miplib2017-v3.csv"
python3 tools/scaling/miplib_residual_audit.py --cache "$work" --verify \
  --output docs/scaling/commercial/markshare-audit.json
python3 tools/scaling/miplib_residual_audit.py --cache "$work" --solver "$work/build/candidate" \
  --checker "$work/build/oa-check-all" --output "$work/markshare-audit.json"
```

The SHA-256 of sorted `name,variables,constraints` rows with LF endings was `dadc9c068df1a760de41b46fdb8350ea7c736676f99ab68f96c32d33d40fde14`. Binary hashes vary with build paths and toolchains. The historical screen used the release binaries from the [expanded LP evaluation](../expanded/seed-41/meta.json).

For Netlib, use the same shell and a checkout with the pre-expansion commit available. Omit `--fetch` when the seven pinned files are already in the cache.

```sh
mkdir "$work/old"
git archive 325ac2b | tar -x -C "$work/old"
(cd "$work/old" && cargo build --locked --release -j1 -p optimize-cli --bin oa)
python3 tools/scaling/netlib_check.py --fetch --cache "$work/netlib" \
  --baseline "$work/old/target/release/oa" --candidate target/release/oa \
  --checker target/release/oa-check-all --output "$work/netlib-current.csv"
```

## Interpreting the external results

Hans Mittelmann’s [LPopt table](https://plato.asu.edu/ftp/lpopt.html) dated 19 November 2026 lists 65 cases. The smallest column count among the 49 published problem sizes is 6,624.

In the [20 November 2026 MILP benchmark](https://plato.asu.edu/ftp/milp.html), **COPT 9.0.0 solved 225/240** and **OptVerse 2.0.1 solved 210/240**. Both solved all four cases that fit our size limits. The [12-thread results](https://plato.asu.edu/ftp/milp_tables/12threads.res) use a two-hour limit per case on an AMD Ryzen 9 5900X. SCIP randomized row and column order and ran a short presolve. The [snapshot](asu-milp.csv) reports seconds for the four corresponding `p_` rows and includes SHA-256 hashes of both sources.

To check the snapshot, run the following from the repository root. The [extractor](../../../tools/scaling/asu_milp.py) checks the counts across all 240 rows. A change to either online file can cause a hash mismatch. Omit `--check` to print the extracted CSV.

```sh
work=$(mktemp -d)
curl --fail --location https://plato.asu.edu/ftp/milp.html -o "$work/milp.html"
curl --fail --location https://plato.asu.edu/ftp/milp_tables/12threads.res -o "$work/12threads.res"
python3 tools/scaling/asu_milp.py "$work/milp.html" "$work/12threads.res" --check
```

Commercial results follow each source's own success criteria. No commercial solver ran locally. There is no common timing or proof-quality ranking across these studies. Future matched tests must preserve model semantics, count all failures, and publish versions, machine, threads, tolerances, time limits, objectives, bounds and proof status.
