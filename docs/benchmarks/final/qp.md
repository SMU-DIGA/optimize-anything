# Quadratic programs in the RSI final evaluation

[简体中文](qp.zh-CN.md) · [591 model identities and references](qp.csv) · [Importer](../../../tools/benchmarks/final_qp.py)

The snapshot of 17 December 2026 covers **two complete suites**. Each has its own denominator. The CSV records the SHA-256 digest and length of every uncompressed input, totaling 1,200,166,629 bytes. It contains no solver results. Keep the objective references outside the search process.

## Maros–Mészáros · 138 convex QPs

The [original report](https://www.doc.ic.ac.uk/rr2000/DTR97-6.pdf) describes 138 problems. The [pinned mirror](https://github.com/optimizers/maros-meszaros-mirror/tree/9adfb5707b1e0b83a2e0a26cc8310704ff01b7c1) stores QPS text in files with a `.SIF` extension. Its [README](https://github.com/optimizers/maros-meszaros-mirror/blob/9adfb5707b1e0b83a2e0a26cc8310704ff01b7c1/README) documents the reformatting. All 138 names and dimensions match the [historical MAT inventory](../convex.csv). The two names HS268 and S268 have identical data from `ROWS` onward. Both remain in the roster, which contains 137 distinct data payloads. The solver must not use one as an unseen test after training on the other.

The [authors' problem table](https://github.com/YimingYAN/QP-Test-Problems/blob/871cc300154cfb438acc20f52b2c585db3f11e31/QPS_Files/00README.QP) uses names such as CVXQP1S, mapped to CVXQP1_S in this mirror. Its 138 BPMPD objective values are rounded numerical references (`numerical`). They establish neither rigorous bounds nor an exact optimum. The mirror carries no explicit redistribution license in this snapshot. The importer downloads its inputs locally.

Cite István Maros and Csaba Mészáros, [A repository of convex quadratic programming problems](https://doi.org/10.1080/10556789908805768), *Optimization Methods and Software* (1999).

## QPLIB · 453 models

The [official listing](https://qplib.zib.de/instances.html) contains 25 continuous QPs, 109 continuous QCQPs, 144 integer or mixed-integer QPs and 175 integer or mixed-integer QCQPs. All 398 minimization and 55 maximization models count, including the [102 historical continuous nonconvex models](../nonconvex.csv). The importer checks original `.qplib` headers, including the omitted constraint count for models with bounds only or no constraints.

The [reference file](https://qplib.zib.de/qplib.solu) has 447 `=best=` entries. Treat them as reported solution values (`feasible`) subject to numerical tolerance. Six identifiers lack values there and stay `unknown` in this snapshot, including 0685 and 0687, which the [news page](https://qplib.zib.de/) separately reports as infeasible. No model earns proof credit from a reference alone.

QPLIB by Fabio Furini et al., [QPLIB: a library of quadratic programming instances](https://doi.org/10.1007/s12532-018-0147-4), *Mathematical Programming Computation* 11, 237–265 (2019), is licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The CSV combines the original inventory and reported values, groups problem types and adds hashes, lengths and normalized metadata.

## Reproduce

Run from the repository root with Python 3.10 or later. The first command needs no cache. The second downloads and checks the inputs, reusing verified historical files. The third checks all model bytes offline.

```sh
python3 -S -m tools.benchmarks.final_qp --check
python3 -S -m tools.benchmarks.final_qp --download
python3 -S -m tools.benchmarks.final_qp --verify
```

Append `--sources` to the last two commands to fetch and audit the three original tables as well. This optional provenance check rejects a changed live table. It never updates the frozen references. A new snapshot requires a new evaluation version.
