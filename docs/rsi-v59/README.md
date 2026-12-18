# RSI v59 · Verified plans and bounds on all 98 Netlib LPs

[简体中文](README.zh-CN.md) · [Per model](../benchmarks/final/netlib-v59-30s.csv) · [Changes](summary.json) · [Environment and counts](../benchmarks/final/netlib-v59-30s.json) · [392 attempts with certificates](../benchmarks/final/netlib-v59-30s.jsonl.xz)

**Exact optima rose from 91 to 93.** The new proofs cover `dfl001` and `stocfor3`. All 91 previous exact objectives stayed unchanged. All seven models unresolved in v57 now have feasible solutions and finite lower bounds. Five still lack optimality proofs, three with certified gaps below 0.002%.

| 30-second tier, both attempts | [v57](../benchmarks/final/netlib-v57-30s.json) | v59 | Paired standalone HiGHS 1.10.0 |
|---|---:|---:|---:|
| Feasible / 98 | 91 | 98 | 96 |
| Finite lower bound / 98 | 92 | 98 | 96 |
| Gap ≤ 1% / 98 | 91 | 96 | 96 |
| Optimal / 98 | 91 | 93 | 96 |
| Infeasible / 98 | 0 | 0 | 0 |
| Unresolved / 98 | 7 | 5 | 2 |
| Within 1% of reference / 97 | 89 | 94 | 94 |
| Within 10% of reference / 97 | 89 | 94 | 94 |
| Finished within 0.1, 1, 10 and 30 seconds / 98 | 12, 83, 91, 91 | 9, 78, 93, 93 | 68, 93, 96, 96 |
| Geometric mean time with a 10-second shift | 1.443 s | 1.228 s | 0.491 s |

**Short deadlines regressed.** The count proved twice within one second fell from 83 to 78. Two fewer unresolved models charged at the limit account for much of the lower mean charged time. Two runs do not establish a speedup for every model.

## Five remaining gaps

| Model | Feasible cost U | Certified lower bound L | Certified gap |
|---|---:|---:|---:|
| maros-r7 | 1,497,200.135957 | 1,497,185.150463 | 0.001001% |
| pilot | −557.484156 | −557.490240 | 0.001091% |
| pilot87 | 301.713364 | 301.708614 | 0.001574% |
| qap12 | 812 | 0 | 100% |
| qap15 | 1,584 | 0 | 100% |

The table rounds the exact fractions in the per-model results. Both engines agreed to relative tolerance `1e-6` on the 93 shared optima. HiGHS reported cheaper plans on the first three models above. Only OA returned plans on the last two, where standalone HiGHS timed out on all four attempts. Zero follows from the variable bounds and nonnegative costs. It leaves considerable room for improvement. A next experiment could adjust prices across linked equalities to strengthen these bounds.

**Reference differences.** `standgub` has no reference value and remains in the population of 98. The distance metrics use the signed difference in the protocol. A separate two-sided check at relative tolerance `1e-6` flags nine OA optima. In addition to the [eight previously flagged models](../benchmarks/final/README.md), the new proof for `stocfor3` gives approximately −39,976.783944. Standalone HiGHS agrees, while the historical table lists −39,976.661576. We retain the listed value and the `differs` flag.

**Evidence.** OA exported 186 optimality certificates and ten gap certificates. The collector ran a separate CLI check and the scorer replayed the proofs against the originals. An [independent audit](../../tools/benchmarks/audit59.py) also recomputes the endpoints with the older LP reader and fraction arithmetic in `milp.verify`, covering all 196 v59 and 184 v57 certificates.

## How a numerical solution becomes evidence

The [original checker](../../tools/rsi/advance/check.py) and certificate format are unchanged. It treats column values, row prices and the original MPS coefficients as rationals. A feasible point supplies an upper bound U. The lower bound L combines row prices with each residual cost evaluated at the appropriate variable endpoint. If a needed endpoint is infinite, those prices give no finite bound. An optimum requires feasibility and exact equality of U and L on the original model.

- **Recover the basis on large sparse LPs.** The 16,675 rows of `stocfor3` exceed the 16,384-row threshold for the regular LP path. The large-model path previously skipped full basis reconstruction. For at most 500,000 nonzeros and a numerical optimum, v59 reuses the same simplex basis to recover column values and row prices from the original coefficients. An earlier v16 experiment had also proved this model.
- **Expose tiny violations.** During development, one reconstructed basis for `dfl001` put a variable near −6.5 × 10⁻¹¹ despite a lower bound of zero. The [retry](../../tools/rsi/advance/lp59.py) multiplies finite row and column bounds by 256 and warm-starts from the existing basis. Scaling only guides basis selection. The final equations use original data.
- **Recover the two endpoints separately.** When exact elimination is expensive, the regular LP path reserves 40% of the time left after simplex for other proposals. An interior-point solve with a cost cap near the numerical optimum proposes a point. Rational elimination repairs nearly active rows before every constraint is checked. Separately, slightly lower proposal costs on selected columns with no upper bound leave room for rounding row prices. Original costs determine the certified bound. Either endpoint can stand alone.
- **Share equality residuals.** When simplex leaves no usable point, [equal sharing](../../tools/rsi/advance/uniform59.py) divides each residual among unassigned variables with equal coefficients and propagates to other equations. Only a complete assignment passing all original bounds and constraints can be exported. This heuristic ignores costs, so it can produce expensive solutions.

## Acceptance and reproduction

The [round protocol](protocol.json) uses the last complete standard-tier LP run, v57, as baseline. The v58 integer search remains experimental. Acceptance requires at least one new optimum in both attempts, no loss of any prior optimum, feasible point or finite bound, no weaker common endpoint and independent replay. Development used the LP portion of the 120-case panel and all seven models unresolved in v57. The solver uses neither model names to select algorithms nor reference values. This measures regression on public models. Generalization remains untested.

Under the [full protocol](../benchmarks/final/README.md), each engine made two single-threaded cold starts per model in alternating order. The 30 seconds include reading, internal checks and export. Each unfinished run costs 30 seconds. Use the higher objective U and lower bound L across repeats, with gap `max(0,U−L)/max(1,|U|)`. External replay is outside the timer. OA uses HiGHS to propose candidates. Standalone HiGHS reports numerical status from the paired run. We did not test COPT.

Run these commands from the repository root. The offline check uses the committed archive. Full replay needs the original inputs. For a fresh run, install the [evaluation dependencies](../benchmarks/final/README.md) and choose a new output directory.

```sh
python3 -S -m tools.benchmarks.audit59 --check
python3 -S -m tools.benchmarks.final_eval prepare --track lp
python3 -S -m tools.benchmarks.audit59 --replay
cargo build --release --locked -p optimize-cli --bin optimize-anything
python3 -S -m tools.benchmarks.final_eval run --track lp \
  --binary target/release/optimize-anything --python artifacts/final-env/bin/python \
  --output artifacts/final-eval/lp-v59-new
```
