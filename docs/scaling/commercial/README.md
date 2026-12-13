# Commercial solver comparison · 13 December 2026

[English page](../../../solver-plan.html#commercial) · [中文对照](../../../solver-plan.zh.html#commercial)

## What we measured

We counted the original dimensions of **all 240** [MIPLIB 2017 benchmark models](https://miplib.zib.de/tag_benchmark.html) before presolve. Only four met both product limits of 64 variables and 128 constraints. We attempted all four original MPS files. The [size curve](milp-limits.csv) holds the row limit at twice the variable limit. Only the first row reflects the current solver.

The [case log](miplib2017-screen.csv) includes SHA-256 hashes, model dimensions, reference objectives, import failures, termination reasons and proof checks. The existing importer rejected two integer lower-bound records (`LI`). One default CLI call per imported case produced two feasible points and zero optimality proofs. The 10 s wall limit applied separately to each solver and checker process. Both searches reached internal limits. Repeated checks here test reproducibility only. The four cases differ from the earlier MIPLIB 3.0 fixtures.

The Rust checker verifies the converted model. We also used HiGHS 1.10.0 as a second reader of the original MPS files and checked both points by column name against the parsed coefficients, bounds, integrality, constraints and objectives. This checks the returned points, without proving the two formulations equivalent.

## Reproduce

Use Python 3.10 or later with `highspy==1.10.0` for the independent MPS check. Save fresh output in a temporary directory. Both scripts run offline once the inputs are present.

```sh
work=$(mktemp -d)
curl --fail --location https://miplib.zib.de/tag_benchmark.html -o "$work/benchmark.html"
python3 tools/scaling/miplib_dimensions.py "$work/benchmark.html" --check
for name in gen-ip002 gen-ip054 markshare_4_0 neos5
do
  curl --fail --location "https://miplib.zib.de/WebData/instances/$name.mps.gz" -o "$work/$name.mps.gz"
done
cargo build --locked --release -j1 -p optimize-cli --bin oa -p solver-lab --bin oa-check-all
python3 tools/scaling/miplib_screen.py --cache "$work" --solver target/release/oa \
  --checker target/release/oa-check-all --check-mps --output "$work/screen.csv"
python3 tools/project_page.py --check
```

The SHA-256 of sorted `name,variables,constraints` rows with LF endings was `dadc9c068df1a760de41b46fdb8350ea7c736676f99ab68f96c32d33d40fde14`. Binary hashes vary with the toolchain. The stored release binaries match the [expanded LP evaluation](../expanded/seed-41/meta.json).

## Interpreting the external results

Hans Mittelmann’s [LPopt table](https://plato.asu.edu/ftp/lpopt.html) dated 19 November 2026 lists 65 cases. The smallest column count among the 49 published problem sizes is 6,624. The [20 November MILP benchmark](https://plato.asu.edu/ftp/milp.html) used randomized row and column order and a short SCIP presolve. See its [12-thread results](https://plato.asu.edu/ftp/milp_tables/12threads.res) for the four corresponding `p_` rows. These tables change over time. The page identifies the tested versions and dates.

Commercial results follow each source's own success criteria. No commercial solver ran locally. There is no common timing or proof-quality ranking across these studies. Future matched tests must preserve model semantics, count all failures, and publish versions, machine, threads, tolerances, time limits, objectives, bounds and proof status.
