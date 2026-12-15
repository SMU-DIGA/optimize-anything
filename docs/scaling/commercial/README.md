# Commercial solver comparison

**English** · [简体中文](README.zh-CN.md) · [Project overview](../../../README.md) · [Project comparison charts](../../project/index.html#commercial) · [Expanded LP evaluation](../expanded/README.en.md)

**Round 7 · Integer programming** · [Six-case matched comparison](../../rsi-v7/README.md). All models in the 128-column, 256-row screen are included. v7, COPT and HiGHS each returned six checked points, v6 returned four. The only public optimum independently proved by v7 was markshare_4_0. [Inspect the bounds](../../rsi-v7/results.csv).

**Round 6 · 15 December 2026** · [Matched rerun on 31 public files](../../rsi-v6/README.md). The experimental v6 solver returned checked solutions on 22 files. COPT and HiGHS each returned 31. On the original 11 models all three returned checked points on all 11, with 7, 8 and 7 reference hits respectively. v6 proved 18 of 27 LP optima and no MIP optima. [Per-model data](../../rsi-v6/results.csv) · [Earlier v4 comparison](#round-4--paired-follow-up)

## Same-machine comparison · 14 December 2026

On the same 11 MPS models, **the product returned checked feasible points on 3, compared with 11 for COPT**. The largest gap on this set came before or during the first relaxations. Our reader rejected six inputs without finite bounds, and exact arithmetic stopped on two more. RSI v3 reached one additional published minimum without extending coverage.

| Solver | MIPLIB feasible / 4 | Netlib feasible / 7 | Reference matches / 11 | Solver-reported optimal / 11 |
| --- | ---: | ---: | ---: | ---: |
| Product CLI | 2 | 1 | 1 | 1 exact |
| Experimental v3 CLI | 2 | 1 | 2 | 1 exact |
| COPT 9.0.1 | 4 | 7 | 8 | 8 numerical |
| HiGHS 1.10.0 | 4 | 7 | 7 | 7 numerical |

Each model counts once per column, requiring success in **all four attempts**. The 11 models comprise every dimension-eligible MIPLIB 2017 case and the seven Netlib files selected in our earlier screens. We had seen them during development. These results describe this small workload only. For the other 236 MIPLIB models we have only a dimension check.

* **A match can precede a proof.** On `markshare_4_0` the product returned 63. Both v3 and COPT reached 1. COPT reported numerical optimality. The Rust checker certified v3's point as feasible. A separate argument below establishes the minimum. On `neos5` both numerical solvers reached 15 at their time limit. OA and v3 returned 16.
* **An optimum can disagree with a reference.** On SCAGR7 both numerical solvers reported about −2,331,389.82433. The [Netlib summary](https://netlib.org/lp/data/readme) lists −2,331,389.2548. We retained the discrepancy. Both points are feasible under the common checks and miss the summary value.
* **Only SC105 met the reference across all four solvers.** Times include startup and each interface's own work. Early exits, feasible incumbents and certified optima answer different questions. A single common success cannot support a general speed ratio.

[Per-attempt data](matched.csv) · [Full-precision points, hashes and settings](matched.jsonl) · [Comparison tables](../../project/index.html#commercial)

### Protocol

* **Machine and builds.** Apple M2 Pro (10 CPU cores, 16 GiB), macOS 15.7.9 arm64, Python 3.10.10. The [builder](../../../tools/rsi/build_search.py) built both release CLIs and one frozen checker from solver sources at `75afc5f`, applying the three reviewed patches for v3. COPT ran locally in its size-limited non-commercial mode. HiGHS used highspy. No remote solve service was involved.
* **Inputs.** Check each compressed SHA-256 before decompression. Start each attempt from identical unmodified MPS bytes. The OA adapter converts the MPS to JSON and may infer implied bounds. COPT and HiGHS use their own MPS readers. Native presolve and default search strategies remain enabled where available. No external presolve, warm starts or objective targets. The same single solver thread limit applies to every engine. Library support threads can still exist. We left seed settings at each engine's default.
* **Budget.** The [runner](../../../tools/scaling/matched.py) executes one [worker](../../../tools/scaling/matched_worker.py) at a time. Each solver occupies each of four order positions exactly once per model. The 10 s wall clock starts before launching the worker and ends after exit. It includes imports, parsing, conversion, solver startup, solving, internal checks and output. The worker assigns the remaining time up to 9.75 s to the native solve or CLI subprocess, reserving 0.25 s for returning results. Past the outer deadline the entire process group is stopped and earns no point. A native timeout may still return a checkable incumbent. The product and v3 also stop at 512 nodes or 20,000 LP iterations. [COPT](https://guide.coap.online/copt/en-doc/parameter.html) and HiGHS use zero relative and absolute MIP gaps and 10⁻⁶ primal and integrality tolerances. OA uses exact arithmetic.
* **Scoring outside the timer.** Recheck every returned point by original column name against bounds, integrality, rows and the reported objective with absolute tolerance 10⁻⁶. The [checker](../../../tools/scaling/matched_check.py) uses HiGHS to parse the original MPS and independently recomputes activities without a solve or rounding the point. This shares a parser with one entrant. A match requires a checked objective within 10⁻⁶ of the published minimum, allowing half a unit of the last printed digit where Netlib is coarser. A hit alone carries no proof. Separately replay all OA evidence with the frozen Rust checker. Unavailable bounds remain empty.
* **Audit.** The measurement followed a full protocol rehearsal that missed COPT node counts and bounds for binary-only models. We corrected that logging condition and reran all 176 attempts. All 176 attempts agreed between passes on stop status, certificate claim and reference match. Only the complete rerun is tabulated. The journal contains the point vectors, input and binary hashes, statuses, objective bounds when available and proof hashes. Replaying it checks the points and schedule. Reproducing times and regenerating certificates requires a new run.

### Reproduce the local comparison

Use Python 3.10 or later, stable Rust, Git and curl. The [replay tool](../../../tools/scaling/matched_replay.py) requires the original models and highspy only. For a new run, use the [COPT Python package](https://pypi.org/project/coptpy/9.0.1/) under applicable terms. Run the following from the repository root in a fresh shell.

```sh
set -e
work=$(mktemp -d)
python3 -m venv "$work/venv"
. "$work/venv/bin/activate"
python3 -m pip install highspy==1.10.0
for name in gen-ip002 gen-ip054 markshare_4_0 neos5
do
  curl --fail --location "https://miplib.zib.de/WebData/instances/$name.mps.gz" -o "$work/$name.mps.gz"
done
PYTHONPATH=tools/scaling python3 - "$work" <<'PY'
from pathlib import Path
import sys
from netlib_check import MODELS, read_source
for name, *_, digest in MODELS:
    read_source(Path(sys.argv[1]), 'netlib-' + name, digest, True)
PY
python3 tools/scaling/matched_replay.py docs/scaling/commercial/matched.jsonl --mips "$work" --netlib "$work"
```

```sh
python3 -m pip install coptpy==9.0.1
cargo fetch --locked
python3 tools/rsi/build_search.py --version v3 --with-defaults --output "$work/build"
python3 tools/scaling/matched.py --mips "$work" --netlib "$work" --build "$work/build" --output "$work/run.jsonl"
python3 tools/scaling/matched_replay.py "$work/run.jsonl" --mips "$work" --netlib "$work"
```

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

The ASU figures follow their own success criteria. Their COPT 9.0.0 run and our local COPT 9.0.1 run differ in input preparation, hardware, time limit and threads. Interpret them separately.

## Round 4 · Paired follow-up

[All 88 attempts](round4.csv) · [Primal vectors and hashes](round4.jsonl) · [RSI timings](../../rsi.en.html#round-4)

The same 11 models, hardware and one-thread, 10-second settings were used again. We alternated v3 and v4 over four passes. The v3 binary, frozen checker and original MPS files have the same hashes as in the earlier comparison. All 44 v3 outcomes repeated. COPT and HiGHS figures below come from that earlier run. The models guided development and do not measure generalization.

| Four successful passes required | v3 | v4 |
| --- | ---: | ---: |
| Imported | 5/11 | 6/11 |
| Checked point | 3/11 | 5/11 |
| Reference match | 2/11 | 2/11 |
| Exact optimum | 1/11 | 1/11 |

The two new points passed the Rust checker and the original MPS checks. Both searches stopped at `arithmetic_limit` with no certified bound. Netlib still has five import failures and one arithmetic failure (SC205). The table compares median objective excess `(z − reference) / |reference|`. It uses the published minimum, not a solver's dual bound.

| Model | v4 objective | v4 excess | COPT 9.0.1 excess | HiGHS 1.10.0 excess |
| --- | ---: | ---: | ---: | ---: |
| gen-ip002 | −4595.5350893 | 3.934% | 2.676% | 0.438% |
| gen-ip054 | 7366.682710761 | 7.685% | 0.010% | 0.312% |

The journal alone supports a structural audit. To recheck the conversions and all 32 returned points, prepare `$work` and highspy as above. To repeat the solves use a fresh build directory. No COPT package is needed for this pair.

```sh
python3 tools/scaling/round4.py --check docs/scaling/commercial/round4.jsonl
python3 tools/scaling/round4.py --check docs/scaling/commercial/round4.jsonl --mips "$work" --netlib "$work"
cargo fetch --locked
python3 tools/rsi/build_search.py --version v4 --with-defaults --output "$work/build-v4"
python3 tools/scaling/round4.py --build "$work/build-v4" --mips "$work" --netlib "$work" --output "$work/v4.jsonl"
```

## Round 4 · Experimental methods

The [v4 patch](../../../tools/rsi/candidates/search-v4.patch) builds on v3. During simplex pivots it evaluates `x + y·z` with one rational reduction when the intermediate integers fit in signed 128 bits. Otherwise it retries with cross-cancellation. The pivot rule and exact arithmetic stay unchanged. Overflow can still stop the search.

### Deriving finite bounds for gen-ip054

Only v4 enables `positive_cost_box` in the [MPS reader](../../../tools/rsi/benchmark_mps.py). It applies only when ordinary bound inference stalls on an integer minimization problem with finite lower bounds `l`, strictly positive costs `c` and rows `Ax ≤ b`.

Start at `l`. For at most 128 unit increments, respect all known bounds and choose the largest strict decrease in `Σᵢ max(0, (Ax − b)ᵢ)` per unit cost, breaking ties in column order. Once feasible, undo unnecessary increments in descending cost order. Import requires an exact recheck of the resulting point `p`.

On [gen-ip054](https://miplib.zib.de/WebData/instances/gen-ip054.mps.gz), 82 increments and 24 reversals give `c·p = 7366.682710761`. To verify this calculation, substitute these 30 values in original MPS column order into the 27 rows and objective.

```text
0 4 0 0 0 0 1 0 0 3 0 0 9 0 0 6 7 2 10 0 0 0 0 4 0 2 10 0 0 0
```

For every feasible `x` costing at most `c·p`, each nonnegative term `cⱼ(xⱼ − lⱼ)` is at most `c·(p − l)`. Thus each missing upper bound can be set to `lⱼ + floor(c·(p − l) / cⱼ)`. **All minimizers survive.** More expensive feasible points may be excluded. The reader passes only the bounded model to the solver and discards the point.

### Recovering a feasible point after overflow

If the search stops at `arithmetic_limit` without an incumbent, v4 can independently try up to 128 unit increments on general-integer models with only ≤ rows. It starts at the lower bounds and first tries to repair any violations. On `gen-ip002`, ordinary row aggregation already supplies the bounds and the zero vector is feasible. Recovery goes straight to ranking coordinates by attainable objective improvement, taking one feasible step and recomputing. A recovered point leaves the stop reason unchanged and carries no optimality proof.
