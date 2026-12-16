# Exact dual pricing in RSI v46 and v47

[简体中文](pricing.zh-CN.md) · [Summary](pricing.json) · [v46 workload](pricing46.csv) · [v47 by box](pricing47.csv) · [Witnesses and timings](pricing-trials.jsonl.gz) · [Reproduction code](../../tools/benchmarks/pricing47.py)

The two experiments revisit the [56 v43 package launches](../rsi-v43/package.csv). They isolate the cost and coverage of lower-bound certificates. Their results apply to these historical workloads. They do not measure total solve time, performance on unseen inputs or wins over HiGHS.

## v46 · Reuse exact row encodings

[Pricer](../../tools/rsi/advance/price46.py) clears denominators once for the fixed objective and once per used row. For a row scaled by an integer `d` with price `u/v`, choose `D` divisible by both the objective scale and every active `d·v`. The contribution `D·(u/v)·A` equals `(D/(d·v))·u·(d·A)`. This preserves the sign and exact zeros of each reduced cost. Each call rereads the current branch bounds, selects the appropriate endpoints and divides by `D`. Integer objectives are rounded on their cost lattice before adding the offset. Rays use zero cost and zero offset. Large intermediate denominators fall back to [v43](../../tools/rsi/advance/tree43.py), which also checks the final proof independently.

All 39 exported branch-and-cut trees were replayed in order. **All 1,654 results matched exactly**, including 157 infeasibility margins. Each repeat starts a fresh pricer. Timings include its construction and exclude model loading, cut reconstruction and LP solving. We alternate order over six repeats, take the median per tree and sum the medians.

| Original panel | Trees | Price and ray calls | v43 ms | v46 ms | Ratio |
|---|---:|---:|---:|---:|---:|
| OR-Library | 15 | 253 | 129.046 | 20.472 | 6.30× |
| Generated | 19 | 956 | 718.690 | 183.569 | 3.92× |
| MIPLIB | 5 | 445 | 1,476.502 | 307.606 | 4.80× |
| Total | 39 | 1,654 | 2,324.237 | 511.648 | **4.54×** |

## v47 · Recover missing finite bounds

A tiny nonzero reduced cost can require an infinite column endpoint. [Repair](../../tools/rsi/advance/repair47.py) fixes basic slack prices to zero and solves `Aᵀy = c` on connected components of the basic columns with nonzero residuals. It clears each equation's denominators and eliminates short equations first, tracking incident rows and cancelling common factors. If the full solve fails it can retry only columns with an infinite side. The original checker must accept the complete price and the bound must strictly improve. Runtime limits, coefficient growth and singular systems can still leave a box unpriced.

We solved each root and both children of its most fractional integer variable independently with HiGHS 1.10.0 simplex, one thread and presolve off. The smallest column index breaks ties. No box inherits a parent bound. We tried repairs on every optimal LP without a wall-clock cutoff. The integrated search spends its limited budget selectively. One child of `leases-0` had numerical infeasible status and was excluded from pricing. This status supplies no exact proof.

| Finite local certificates | Direct rationalization | Best of direct, legacy basis solve and rescaling¹ | Best of direct and v47 |
|---|---:|---:|---:|
| Roots | 55/56 | 55/56 | 56/56 |
| Children | 106/111 | 108/111 | 111/111 |
| Total | 161/167 | 163/167 | **167/167** |

¹ The legacy basis solve runs on every optimal box. Rescaling is tried when direct pricing fails.

Four boxes gained a finite certificate over the legacy comparison. The `danoint` root and right child reached 62.6372804183 and 62.6498169964. Both `qiu` children reached −931.6388451727 and −857.9351775912. The `qiu` root gained only 3.43×10⁻¹¹. The other 162 endpoints tied. Median v47 proposal time was 1.31 ms. Finite local prices alone do not establish an improved global bound or an optimal integer solution.

Eight constructed controls vary dimension (32 or 512), column bounds (free or ±10) and scale (3 or 1,000,003 plus small even increments). For each paired block, subtracting its two equalities fixes `x₁−x₂ = 2t`. A common binary variable has cost −5 and can equal one with `(x₁,x₂) = (t,−t)`. Thus the exact minimum is `−3/8 − 5 + Σ2t`. The legacy comparison reached 6/8 exact optima and v47 reached 8/8. Both changes were large-scale 512-column controls. One gained a finite certificate and the other improved by 0.024586.

## Reproduce

With Python 3.10+, `--check` validates the pinned archive and tables offline and recomputes generated cases. `--replay` also needs the [OR-Library](../rsi-v43/external.md) and [MIPLIB](../rsi-v42/README.md) caches. It rechecks every stored endpoint and reconstructs v47 prices from archived bases without an LP solver. Use `--collect` with highspy 1.10.0 for fresh numerical solves and timings in a new directory.

```sh
python3 -S -m tools.benchmarks.pricing47 --check
python3 -S -m tools.benchmarks.pricing47 --replay
"$OA_MPS_PYTHON" -m tools.benchmarks.pricing47 --collect artifacts/v53/pricing-repeat
```
