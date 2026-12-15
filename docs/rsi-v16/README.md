# RSI rounds 15 and 16 · Exact proofs for sparse linear programs

**English** · [简体中文](README.zh-CN.md) · [Round report](../rsi.en.html#round-15) · [Per-model data](results.csv) · [Protocol](protocol.json) · [Decisions](summary.json)

**v16 proved 86 of 98 Netlib optima from scratch. It returned 81 proofs within one second on both runs.** It recovered all 50 earlier v9 optima. Of the 36 additions, 33 had failed on input and three had timed out in v9. This clears the proposed coverage targets of 80 in ten seconds and 60 in one. Neither candidate has a matched commercial solver comparison.

![Deadlines, historical proofs and v16 coverage by number of columns on all 98 Netlib models](curves.svg)

## What changed?

The [previous scorecard](feedback.json) flagged 43 input failures and five timeouts. We reused the [98 Netlib models](../benchmarks/lp.csv) with no new holdout. Both rounds met the **regression gate**. Each had to add at least one proof to the archive, retain earlier proofs, and avoid contradictory optima or worker errors. The archive measures cumulative evidence. The first numeric column measures what each method proved in its own runs.

| Version | Proved on both runs | Prior archive only | Total in archive | Both runs within 1 s | Added to archive |
| --- | ---: | ---: | ---: | ---: | ---: |
| v9 historical | 50 | — | 50 | 42 | — |
| v15 rational fitting | 16 | 38 | 54 | 16 | 4 |
| v16 exact basis recovery | **86** | **0** | **86** | **81** | **32** |

**v15** uses a [sparse MPS reader](../../tools/rsi/lp16/reader.py) that handles descriptive name headers and spaces in fixed-field labels. HiGHS solves the continuous LP. Nonbasic variables at a bound take their original exact endpoints. Other coordinates and row prices use rational fits with denominator limits of 10⁵ then 10⁸. This added `degen3`, `qap8`, `sctap2` and `sctap3`. Fitting alone recovered only 12 earlier proofs, leaving 38 available exclusively from the archive. Deploying v15 alone would reduce coverage.

**v16** keeps v15 successes. After a failed fit it tries tighter numerical feasibility tolerances of 10⁻¹⁰ and reconstructs the basis with [sparse rational elimination](../../tools/rsi/lp16/recover.py). After substituting known endpoints, the algorithm chooses rows and columns with few nonzeros. It reuses the elimination steps to recover both primal coordinates and row prices. It limits elimination to 850,000 work units and checks a 3,000-bit limit on pivots and recovered values. `stocfor3` has 15,695 variables and 16,675 constraints. Both attempts succeeded with a median cumulative time of 1.73 seconds.

### What proves optimality?

The [frozen checker](../../tools/rsi/milp/verify.py) verifies every variable bound and original constraint on a rational point `x`. Given row prices `y`, write `cᵀx = yᵀAx + (c−Aᵀy)ᵀx`. Minimize each term over the corresponding row or variable interval by choosing an endpoint according to the coefficient sign. Add the objective constant. An infinite active endpoint invalidates the bound. Exact equality of the feasible cost and lower bound establishes optimality. Numerical tolerances only affect the proposed basis. An [independent HiGHS read](../../tools/rsi/lp16/cross.py) cross-checked all 98 original MPS inputs. These are executable rational certificates. The product CLI and Lean proofs are unchanged.

### Which 12 models remain open?

- Seven hit a factorization or coefficient limit or had a singular basis. The recorded status cannot distinguish these causes. They were `d2q06c`, `perold`, `pilot`, `pilot.ja`, `pilot.we`, `pilot4` and `pilotnov`.
- `dfl001`, `qap12` and `qap15` yielded no usable optimal basis within the first LP call budget.
- `maros-r7` and `pilot87` exhausted the internal time budget. All 12 count in the denominator.

## Timing and replay

The [runner](../../tools/rsi/lp16/run_lp.py) launched 196 serial, single-threaded cold workers on macOS arm64, two per model. The stages shared ten seconds per worker, reserving 0.5 seconds for exit and at most four seconds per LP call. Cumulative timing includes launch, input, search and internal verification. External replay is separate. Median times across 98 per-model medians, including failures, were 100.5 ms at v15 and 144.7 ms at v16. v9 timings come from the [previous experiment](../benchmarks/results.csv). Archived proofs never enter a worker or count toward new deadlines.

[Versions and source hashes](run.json) · [Trials](trials.jsonl.gz) · [Witnesses](proofs.jsonl.gz) · [Audit](../../tools/rsi/lp16/audit_lp.py)

Run from the repository root with Python 3.10 or later. Fast checks use the archive. Full mathematical replay uses original MPS files and the standard library.

```sh
python3 -S tools/rsi/lp16/audit_lp.py
python3 -S tools/rsi/round_charts.py --round 16 --check
python3 -S -m unittest discover -s tests -p 'lp16_*_test.py'
python3 -S tools/benchmarks/lp.py --fetch
python3 -S tools/rsi/lp16/audit_lp.py --full
```

The optional reader cross-check and new timings require `numpy==2.2.6` and `highspy==1.10.0`. Use a new output directory. Times depend on hardware and system load.

```sh
python3 tools/rsi/lp16/audit_lp.py --full --crosscheck
python3 tools/rsi/lp16/run_lp.py --output artifacts/lp16/replay
python3 tools/rsi/lp16/audit_lp.py --directory artifacts/lp16/replay --full --crosscheck --write
```
