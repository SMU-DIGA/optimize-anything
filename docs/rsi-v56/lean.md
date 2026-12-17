# RSI v56 · 精确覆盖证明 / Exact-cover proof

[Lean · Cover56.lean](https://github.com/SMU-DIGA/optimize-anything/blob/main/proofs/OptimizeProofs/Cover56.lean) · [Python · cover56.py](https://github.com/SMU-DIGA/optimize-anything/blob/main/tools/rsi/advance/cover56.py) · [Audit.lean](https://github.com/SMU-DIGA/optimize-anything/blob/main/proofs/Audit.lean)

## 证明范围

`Cover56.certify_iff` 适用于任意有限的二元精确覆盖模型。矩阵元素为 0 或 1，每行必须恰好覆盖一次，每列至少出现一次。成本和行价格可取任意有理数。Lean 搜索在每一步任选一个未覆盖行，最多分支到行数的深度，再检查一次叶节点。**检查器通过，当且仅当没有目标值严格低于阈值的可行解。** 要认定最优，还需一个达到该阈值的可行解。

`price_identity` 和 `bound_sound` 证明下界为目标常数加行价格之和，再加全部负约化成本和已选列的正约化成本。`split_unique`、`survivors_pick` 和 `cheap_survives` 证明冲突过滤与严格费用筛选会保留每个更优解的唯一分支。叶节点使用原始成本复核。`raw_threshold_iff` 对应 Python 使用的无常数项阈值，目标常数只加一次。

Lean 对有理数算法给出证明。Python 的整数缩放、位图与排序、资源限制、输入解析和后续格点取整，以及 Rust 调用链与 Lean 的端到端等价性均未在此证明。搜索中断无法据此认定下界。

## Scope

`Cover56.certify_iff` covers all finite binary set-partitioning models with a 0–1 matrix, exactly one selected column per row and no empty columns. Costs and row prices can be any rationals. The Lean search may branch on any uncovered row, using at most one level per row and a final leaf check. **It accepts exactly when no feasible solution costs strictly less than the threshold.** Optimality also requires a feasible solution attaining that threshold.

`price_identity` and `bound_sound` give the offset plus row prices, all negative reduced costs, and positive reduced costs of selected columns as a lower bound. `split_unique`, `survivors_pick` and `cheap_survives` show that conflict and strict charge filters preserve the unique branch of each cheaper cover. Leaves check original costs. `raw_threshold_iff` accounts for the offset once when using Python’s threshold in column-cost units.

The proof covers the rational algorithm. It leaves open end-to-end equivalence with Python’s integer scaling, bitsets, ordering, resource limits, parsing and subsequent lattice rounding, and with the Rust call path. Interrupted searches cannot establish a bound by this result.

## 在仓库根目录运行审计 / Audit from the repository root

```sh
bash scripts/check-proofs.sh
```
