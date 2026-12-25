# RSI v56 · Verified search on larger sparse MIPs

[简体中文](README.zh-CN.md) · [Interactive results](https://smu-diga.github.io/optimize-anything/progress.html#miplib-study) · [Changes by model](summary.json) · [Proof scope](lean.md)

**On all 240 MIPLIB 2017 benchmark models, the default CLI increased verified feasible solutions from 72 to 96 and exact optima from 8 to 13.** Standalone HiGHS reported 124 feasible solutions and 18 optima in the v56 campaign. OA still trails by 28 feasible solutions and 5 optima.

| Both attempts qualify, out of 240 | OA v55 | OA v56 | HiGHS 1.10.0 alongside v56 |
|---|---:|---:|---:|
| Feasible | 72 | 96 | 124 |
| Finite lower bound | 86 | 172 | 172 |
| Gap ≤ 1% | 10 | 16 | 28 |
| Optimal | 8 | 13 | 18 |
| Infeasible | 2 | 2 | 1 |
| Unresolved | 230 | 225 | 221 |
| Capped total over 480 attempts (s) | 4,635.03 | 4,558.77 | 4,571.09 |

OA and HiGHS both finished 4 models, including 3 optima and one infeasibility. OA alone finished 11 and HiGHS alone finished 15. **236 models still lacked a shared conclusion.** All 13 OA optima and 18 HiGHS numerical optima agreed with the reference values within relative tolerance 10⁻⁶. All 180 v55 and 352 v56 certificates passed independent replay.

The 1,920 cold starts comprise two separate paired campaigns. In the baseline campaign HiGHS reported 126 feasible solutions, 175 bounds, 28 gaps within 1%, 19 optima, one infeasibility and 220 unresolved models. It missed the external deadline on 106 of 480 attempts then, and 118 of 480 alongside v56. The strict process deadline matters. Counts depend on hardware, startup and exit costs.

| Evidence | Results by model | Summary | All 960 launches and exported certificates |
|---|---|---|---|
| v55 vs HiGHS | [CSV](../benchmarks/final/miplib-v55.csv) | [JSON](../benchmarks/final/miplib-v55.json) | [XZ](../benchmarks/final/miplib-v55.jsonl.xz) |
| v56 vs HiGHS | [CSV](../benchmarks/final/miplib-v56.csv) | [JSON](../benchmarks/final/miplib-v56.json) | [XZ](../benchmarks/final/miplib-v56.jsonl.xz) |

## Packaged CLI rerun

The first comparison used `002451f`. Commit `9384986` isolated the v56 reader to preserve historical verification. We rebuilt the default CLI and repeated all 240 models under the same protocol. The first comparison stands. The table below uses only the rerun.

| Both attempts qualify, out of 240 | Packaged OA v56 | Paired HiGHS 1.10.0 |
|---|---:|---:|
| Feasible | 95 | 121 |
| Finite lower bound | 172 | 166 |
| Gap ≤ 1% | 16 | 25 |
| Optimal | 13 | 17 |
| Infeasible | 2 | 1 |
| Unresolved | 225 | 222 |

OA proved the same 13 optima. Only `icir97_tension` changed its contribution to the OA feasible count. One attempt returned a lower bound alone, so the feasible point on the other attempt did not qualify. HiGHS missed the process deadline on 126 of 480 launches. OA trailed HiGHS in both feasible and optimal counts in both comparisons.

All 352 OA certificates in the rerun passed independent replay. See the [per-model CSV](../benchmarks/final/miplib-v56-package.csv), [summary JSON](../benchmarks/final/miplib-v56-package.json) and [960 trial records](../benchmarks/final/miplib-v56-package.jsonl.xz).

## Where the gains came from

**Coverage.** All 24 additional feasible results came from 86 newly readable inputs. OA produced lower bounds on all 86, but still lacked a feasible point on 62. Among the original 90 readable models, v56 retained the same 72 feasible results, and the number of optima rose from 8 to 9. Across the entire track, 78 models had only a bound and 64 remained outside the reader limits.

**Search.** Four of the five additional optima require the exact-cover proof. We removed just the exclusion threshold from every affected witness, retaining its point and prices. The replayed lower bounds for all eight attempts fell below their unchanged feasible costs. This isolates the contribution of the proof to the accepted bound. It does not measure the runtime of another search algorithm. The fifth new optimum, `neos-827175`, came through the general sparse path.

| Model | Lower bound from prices with lattice rounding | Bound after exclusion = feasible cost |
|---|---:|---:|
| eil33-2 | 811.278997 | 934.007916 |
| eilA101-2 | 803.373889 | 880.920108 |
| irp | 12,123.530223 | 12,159.492836 |
| nw04 | 16,312 | 16,862 |

**Regressions.** On the 72 common feasible results, cost improved on 5, tied on 62 and worsened on 5. The higher costs occurred on `b1c1s1`, `cost266-UUE`, `cvs16r128-89`, `lotsize` and `neos-4954672-berkel`. On the 70 common gaps, 6 narrowed and 6 widened. A weaker bound explains the additional deterioration on `ran14x18-disj-8`. The time-limited searches can vary between runs.

**Next priority.** Recover a feasible plan on the 62 new bound-only models, using neighborhoods with a small number of free integer variables and exact checks of the continuous response. Track the 41 models where only HiGHS found a feasible solution and the 13 with the reverse outcome. Repeat the full track and independently test unseen families before claiming generalization.

## How to interpret the comparison

The [frozen track](../benchmarks/final/README.md) includes all 240 MIPLIB 2017 Benchmark v2 instances. Each campaign ran the default Release binary and standalone HiGHS 1.10.0 twice per instance in alternating order, in two queues, with one thread and 10 wall-clock seconds per launch. The two campaigns ran sequentially on the same arm64 Mac. Input staging and separate verification fall outside the clock. Startup, parsing, internal checks and export are timed. HiGHS reserves 0.25 seconds for exit within the same external deadline. A late process gets no credit for a partial answer. The capped time charges 10 seconds for each attempt without an optimality or infeasibility conclusion.

Scores require two qualifying attempts. For minimization we take the worse feasible cost U and the weaker lower bound L. The gap is max(0,U−L)/max(1,|U|). Every rejection, timeout, error and unsupported instance remains in the denominator. A bound alone gives no usable plan. A numerical solver status and a replayed exact certificate carry different guarantees. HiGHS supplies continuous relaxations to OA and independently runs its own full MIP solver in the comparison. No COPT result is available here.

The v55 binary came from the previous package. The baseline runs overlapped development, builds and tests. The comparison measures outcomes under the stated limit. It cannot establish a controlled speedup. Public models were used during development, including the five exact-cover candidates. The input filenames were neutral but MPS headers retained their original names. This is a full public benchmark, with no claim of blind generalization or official ranking.

### Reader coverage

The [reader diagnostic](reader.csv) reconstructs the v55 limits and syntax, then runs the new production reader. v55 read 90 inputs. v56 kept all 90 and admitted 86 more, including 65 previously rejected at the matrix limit, 19 at the byte limit and 2 on bound syntax. Another 27 inputs exceed the new byte limit and 37 exceed a matrix limit. The collector's historical `unsupported_size` tag groups empty-output failures over 16 MiB. Use the diagnostic for the actual cause.

Of the 176 admitted inputs, 175 matched the independent HiGHS reader. For `momentum1`, HiGHS ignored seven nonzeros between 2.51188e−10 and 1e−9. OA preserved all 103,198 entries. A separate 1e−10 threshold probe recovered the same count. The timed comparison kept the original settings. The five pure exact covers include `air05`, whose 426 rows exceed the Rust search limit. It stays on the general path.

## What changed in the default CLI

- The bounded sparse reader accepts up to 64 MiB of uncompressed MPS, 100,000 columns, 65,536 constraint rows and 1,200,000 nonzero constraint coefficients. The record limit is 64 KiB. The fixed-label recovery path for continuous Netlib files retains its 16 MiB limit. The certificate limit stays at 24 MiB.
- For rows and prices with small common denominators the verifier accumulates dot products as integers. If a scaling denominator grows beyond 512 bits it falls back to the original rational arithmetic. Every exported feasible point must satisfy the original bounds, integrality constraints and rows exactly.
- On newly admitted large matrices, the solver uses a single-threaded continuous LP to suggest prices and candidate solutions. The search tries box corners, a zero vector, rounding, batches of column fixings and, for binary models, prefixes ordered by LP value. It checks candidates on the original rows. Prices from an LP with fixed columns never certify the unrestricted optimum.
- For pure binary exact covers with nonempty columns and at most 128 rows, Rust searches using reduced costs. The original portfolio or sparse LP path handles the remaining models. The release embeds the new code in both commands, `optimize-anything` and `oa`. No MIP oracle, reference objective or model name guides the default integer search.

### A lower bound along a price direction

Fix row weights w suggested by the relaxation. For minimization with variable domains [lⱼ,uⱼ], let bᵢ be the lower endpoint of row i when wᵢ is positive and the upper endpoint when it is negative. Zero weights contribute nothing. The continuous bound as a function of t ≥ 0 is

```text
g(t) = offset + t wᵀb + Σ min{(cⱼ − t (Aᵀw)ⱼ) xⱼ | lⱼ ≤ xⱼ ≤ uⱼ}.
```

Each finite box contributes a concave piecewise linear term. At a positive breakpoint cⱼ/(Aᵀw)ⱼ the slope decreases by |(Aᵀw)ⱼ| (uⱼ−lⱼ). Infinite endpoints restrict the permitted interval of t. The [ray search](../../tools/rsi/advance/sparse56.py) groups equal rational breakpoints and scans them until the slope becomes nonpositive, respecting the interval. A partial LP result can therefore yield a valid bound. The best finite scale on a single ray can still be far from the best vector of prices. An unbounded ray alone produces no infeasibility claim.

### Excluding cheaper exact covers

For Ax = 1 with binary x and unit coefficients, take any rational price vector y. Set r = c − Aᵀy and B = Σ yᵢ + Σ min(0,rⱼ). Every exact cover satisfies

```text
cᵀx − B = Σ_{chosen j} max(0,rⱼ) + Σ_{omitted j} max(0,−rⱼ).
```

To beat a target T before the objective offset, selected columns must have total positive charge strictly below T − B. [Rust](../../crates/optimize-cli/src/cover56.rs) widens the permitted charge until it finds an incumbent and then tightens the cutoff. It branches on a remaining row with few compatible columns. [Python](../../tools/rsi/advance/cover56.py) reconstructs every charge from the original data, uses an independent bitset search, and checks original costs at leaves. Every completion must choose one of the surviving columns of the selected row. A work limit or interrupted traversal cannot certify exclusion. A separate exact point check establishes the upper endpoint. The offset enters the final bound once.

[Lean](../../proofs/OptimizeProofs/Cover56.lean) proves the general search criterion for arbitrary rational prices and costs. [Scope](lean.md) and [differential tests](../../tests/proofs/cover56_smoke.py) distinguish the mathematical guarantee from the implementation tests. End-to-end equivalence of the Rust and Python code with Lean remains open. The default checker reports `kernel_formally_verified=false`.

## Try the packaged algorithm

The [example](cover.mps) has three pairs of cost 1 and three singletons of cost 2. Half of each pair gives the continuous optimum 1.5. Lattice rounding gives 2. An integer solution needs one pair and a singleton or three singletons. Exclusion proves the optimal cost is 3.

Prepare the Python environment using the [guide](../guide.md).

```sh
cargo build --locked --release -p optimize-cli --bin optimize-anything
export OA_BIN="$PWD/target/release/optimize-anything"
export OA_MPS_PYTHON="$PWD/artifacts/rsi/advance/env/bin/python3"
"$OA_BIN" solve docs/rsi-v56/cover.mps --rsi-trace --json --output proof56.json
"$OA_BIN" verify proof56.json --model docs/rsi-v56/cover.mps --json
python3 -S tests/cli/cover56.py
python3 -S tests/proofs/cover56_smoke.py
python3 -S scripts/check-equivalence.py
```

## Reproduce the full evaluation

Use Python 3.10.10, highspy 1.10.0 and NumPy 2.2.6. Build from the repository root as above. The first command checks the published archives and reports offline. Subsequent commands need the full inputs. To rerun v55, build the previous CLI separately at `beab597`. Timings will vary.

```sh
python3 -S -m tools.benchmarks.final_eval check
python3 -S -m tools.benchmarks.final_eval prepare --track milp
"$OA_MPS_PYTHON" -m tools.benchmarks.reader56 --verify
for v in v55 v56 v56-package
do
  python3 -S -m tools.benchmarks.final_eval replay --track milp \
    --checker "$OA_BIN" --journal "docs/benchmarks/final/miplib-$v.jsonl.xz"
done
python3 -S -m tools.benchmarks.audit56 --binary "$OA_BIN"
python3 -S -m tools.benchmarks.final_eval run --track milp \
  --binary "$OA_BIN" --python "$OA_MPS_PYTHON" --output artifacts/miplib-reproduction
```

Further reading · [Agentic MIP Solvers, One Upgrade Later](https://optinagi.blog/posts/agentic-mip-solvers-one-upgrade-later/) inspired the exact-cover experiment. All scores above come from this project’s complete runs.
