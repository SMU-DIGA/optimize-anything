# RSI round 9 · Linear programs with explicit bounds

**English** · [简体中文](README.zh-CN.md) · [Interactive report](../rsi.en.html#round-9) · [Per-model scores](results.csv) · [Summary](summary.json)

**15 December 2026.** On 60 new bounded LPs the experimental solver proved 60 optima, up from 12. It also proved 27/27 optima on the earlier Netlib problems, up from 18. The comparison uses the last LP method, [v6](../rsi-v6/README.md). Rounds 7 and 8 focused on integer search. These changes remain separate from the released CLI.

## What changed

The [new LP route](../../tools/rsi/v9/bounded.py) eliminates fixed columns, translates finite lower bounds, splits free variables into differences of nonnegative variables and expands two-sided constraints. The [v6 simplex](../../tools/rsi/v6/basis.py) selects the basis in floating point and reconstructs primal and dual solutions in rational arithmetic. For an ordinary LP without these extra fields the worker still invokes v6. Both methods keep the same v5 Rust fallback.

The [replay checker](../../tools/rsi/v9/check.py) checks the original coordinates independently of those reductions. For any feasible point `z` and row prices `y`, the identity

`cᵀz = yᵀ(Az) + (c − Aᵀy)ᵀz`

gives a lower bound. For each term, multiply a positive price by the interval's lower endpoint or a negative price by its upper endpoint. A zero price contributes zero. If the required endpoint is infinite, reject the certificate. The checker requires a feasible point with objective exactly equal to that sum. A good numerical objective alone earns no exact proof.

[Lean](example.lean) proves the corresponding interval optimality theorem and checks one 16-variable dense certificate with the kernel. The theorem starts with the rational model written into that file. Parsing, export, implementation, and independence of the input data remain outside its scope. Search and replay share the strict fixed-field reader. All reported points also go through a separate [original-MPS check](../../tools/scaling/matched_check.py) using HiGHS for parsing only.

## New scaling test

![Bounded LP proof coverage and penalized runtime](curves.svg)

| Columns | Sparse proofs / 6 | Dense proofs / 6 | v9 sparse PAR-2 (ms) | v9 dense PAR-2 (ms) |
| ---: | ---: | ---: | ---: | ---: |
| 16 | 6 → 6 | 0 → 6 | 64.7 | 68.5 |
| 32 | 6 → 6 | 0 → 6 | 66.5 | 74.5 |
| 64 | 0 → 6 | 0 → 6 | 74.4 | 114.4 |
| 128 | 0 → 6 | 0 → 6 | 83.1 | 443.4 |
| 256 | 0 → 6 | 0 → 6 | 176.4 | 4653.4 |

The [generator](../../tools/rsi/v9/generated.py) uses six seeds per size. Each problem has as many model rows as variables. Half the variables are interior, with a strictly diagonally dominant active submatrix. The rest are fixed or at a bound. Row prices and reduced costs determine a known exact optimum. Sparse problems have four nonzeros per row. Dense problems have half the columns per row, plus free columns and ranged rows. The two families differ in both structure and density. The Rust fallback cannot import free columns or ranged rows. This is a test of input support as well as solution quality. PAR-2 substitutes 20 s for an attempt without an exact proof. Each cell averages 24 attempts.

**Where v9 lost time.** Both versions proved the 12 smallest sparse models. Across those models, median solve time rose from 36.1 ms to 65.7 ms, including process startup. The remaining 18 sparse cases hit the arithmetic limit in v6. All 30 dense cases failed v6 import. On v9, doubling the dense size from 128 to 256 multiplied mean solve time by 10.5. This makes large dense LPs a priority for further experiments.

The [protocol](protocol.json) was frozen locally before the candidate was exercised on this test set. There is no independent registration timestamp. It requires 42 exact optima on 60 new models, a gain of at least 12, and at least 16 proofs per family. The candidate must also add four Netlib proofs, retain all 18 historical proofs and lose no solution, proof or objective quality against the paired baseline. Every submitted certificate must replay.

## Matched regression on 27 small Netlib LPs

| Method | Checked points | Exact OA proofs | Numerical optima reported | Median solve (ms) | Median external check (ms) |
| --- | ---: | ---: | ---: | ---: | ---: |
| v6 | 18/27 | 18 | — | — | — |
| v9 | 27/27 | 27 | — | 98.233 | 18.115 |
| COPT 9.0.1 | 27/27 | — | 27 | 77.031 | 8.008 |
| HiGHS 1.10.0 | 27/27 | — | 27 | 66.438 | 8.113 |

The 27 models were already used in development. The [frozen selection](../rsi-v6/protocol.json) includes every Netlib file of at most 12 KiB compressed at the recorded revision. Nine models previously lacked a checked v6 point. They include explicit bounds, free variables, ranged constraints and two cases above v6's 1,024-column limit. The v9 reader accepts up to 2,048 columns and 2,048 rows under its stated MPS subset. This is a parser limit. Each solver must still finish within the budget.

The timing columns are medians of per-model medians on the 27 problems with solutions from v9 and both peers. On these 27 cases v9 took 27.5% longer than COPT and 47.9% longer than HiGHS by that metric. Its per-model median beat COPT on 10 cases and HiGHS on one. Timings include startup. The comparison cannot establish general performance parity. The SCAGR7 historical reference mismatch is retained from [round 6](../rsi-v6/README.md). A reference hit is separate from optimality.

## Audit and reproduction

[Run manifest](run.json) · [912 attempts](trials.jsonl.gz) · [Certificate archive](proofs.jsonl.gz)

All 27 public LPs were rerun with v6, v9, COPT and HiGHS. The 60 new models were tested with v6 and v9 only. Each worker sees anonymous MPS bytes and no reference objective. On the same Apple M2 Pro the four serial repeats rotate the order of methods. Each fresh process gets one thread and 10 seconds including startup and model import, with 0.25 s reserved for return. External checks are timed separately. Points must satisfy the original problem and objective within an absolute 10⁻⁶. All four attempts must pass for a stable result. Failures count in the denominator.

From the repository root, Python 3.10+ alone recomputes the scores and checks the generated LP certificates for v9. The audit reports which public inputs or Rust bundles were skipped. Full replay checked 69 bounded LP proofs, 18 earlier LP proofs and 12 Rust bundles. It also rechecked 141 distinct combinations of model, point and objective. Use the project's pinned Lean toolchain for the theorem. Solver tests need NumPy.

```sh
python3 -S tools/rsi/v9/audit.py
python3 -S tools/rsi/v9/export_lean.py --check
python3 -m unittest discover -s tests/rsi -p 'rsi_v9_*.py'
(cd proofs && lean ../docs/rsi-v9/example.lean)
```

Full replay requires Git, stable Rust, cached Cargo dependencies and `highspy==1.10.0`. The fetch option downloads missing public inputs and checks the hashes. Replace `--fetch` with `--public` when the files are already in `artifacts/rsi/v6-inputs`.

```sh
work=artifacts/rsi/reproduce-v9
python3 tools/rsi/build_search.py --version v5 --with-defaults --output "$work/build"
python3 tools/rsi/v9/audit.py --fetch --points --checker "$work/build/oa-check-all"
```

For a fresh timing run, add `numpy==2.2.6` and `coptpy==9.0.1` with an available COPT runtime. Choose empty build and run directories. Times can vary.

```sh
python3 tools/rsi/v9/run.py --build "$work/build" --output "$work/run"
python3 tools/rsi/v9/audit.py --directory "$work/run" --write --public --points --checker "$work/build/oa-check-all"
```
