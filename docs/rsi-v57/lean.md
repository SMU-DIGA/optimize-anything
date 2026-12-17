# RSI v57 · 局部投影与补全 / Local projections and completion

[Lean · Project57.lean](https://github.com/SMU-DIGA/optimize-anything/blob/main/proofs/OptimizeProofs/Project57.lean) · [审计 / Audit](https://github.com/SMU-DIGA/optimize-anything/blob/main/proofs/Audit.lean) · [差分测试 / Differential tests](https://github.com/SMU-DIGA/optimize-anything/blob/main/tests/proofs/project57_smoke.py)

## 证明覆盖哪些结论

**局部匹配可能违反原模型的其他约束。** Lean 对任意满足下列条件的有限有理数模型给出定理。局部搜索给出候选解后，仍须精确复核原问题的全部变量、全部约束和目标值。

| 结论 | 关键定理 | 适用条件 |
|---|---|---|
| 每个原问题可行解都能投影到局部问题 | `forced_zero`、`projection_sound` | 在二元列上抽取系数为 1 的恰选一行。单变量约束排除了取值 1 的列可删除。对至多选一行，可以省略非负贡献。 |
| 冲突过滤后，每个可行扩展仍属于唯一的子分支 | `branch_unique`、`local_iff` | 每次任选一条未覆盖行分支。若每列至少出现在一条恰选一行中，完整遍历恰好生成全部局部可行选择。 |
| 局部精确覆盖与完美匹配双向对应 | `matching_iff`、`mate_involution` | 每列恰好连接左右各一个顶点。平行边保留各自列号，同一条边的两个端点选中同一列。额外冲突约束还要单独检查。 |
| 支持传播的两种删减保留真解 | `Support.surviving_support`、`Support.forced_item` | 活跃域仍包含真解。被选列所要求的支持中，必须有一项可用且不共用端点。某位置剩余选项若都占用同一物品，其他位置不能再选它。 |
| 端点最低半价之和给出下界 | `Support.half_price` | 每列出现于左右各一行，价格取自实际列成本。每顶点的两倍价格不超过任意关联边的成本。用于原问题时必须计入目标常数和其余列的贡献。 |
| 树上逆序累积得到非负流且满足各节点平衡 | `Flow.conservation`、`Flow.nonnegative` | 单源、总供需平衡、先子后父，覆盖全部正需求节点。仍要检查容量、开关和其他约束。 |
| 对给定完整向量，遍历后可通过检查，当且仅当它在原问题可行且目标值正确 | `accept_iff`、`completion_iff` | 稀疏列索引有效、投影符合上述条件。结论针对完整参考遍历，限时生产搜索不保证找到该向量。 |

## 哪些行的违反数可以精确定价

固定投影外的变量。设第 i 行的基准活动量为 zᵢ，投影系数为 aᵢⱼ，选中列集合为 S。如果一行在 S 上至多有一个非零项，对任意有理数值损失函数 fᵢ，均有

```text
fᵢ(zᵢ + Σⱼ∈S aᵢⱼ) = fᵢ(zᵢ) + Σⱼ∈S [fᵢ(zᵢ + aᵢⱼ) − fᵢ(zᵢ)].
```

例如，非零列都属于同一个恰选一组或至多选一组时，上式成立。`marginal_identity` 和 `penalty_identity` 分别证明单行与合计公式。若一行有两列可以同时选中，公式可能失效。以 `x₁ + x₂ ≤ 1` 为例，从全零出发，单独选任一列都不违反约束，同时选中两列就违反。此时增量评分仅用于排序。

取损失为违反指示函数，把每列的违反数增量乘以 `2mB + 1`，再加绝对值不超过 B 的次级分数。m 为恰选一行数，生产实现取 B = 1,000,000。每个覆盖最多选 m 列，所以次级分数无法抵消少违反一行的收益。`min_penalty` 证明，若所有备选覆盖均满足互斥条件，且完美匹配有可行顶点势、选边皆取等号，就能在固定基点下把违反数降到最低。改变投影外变量后要重新检查。

## 证明边界

Lean 证明了算法性质。Rust 的限时匹配与回溯、Python 提取器和位图、数值 LP 补全、贪心装箱及完整生产调用链与 Lean 的端到端等价性仍未证明。生产程序没有用局部得分或搜索失败认定全局下界或不可行性。差分测试将小规模穷举与 Lean 遍历、Python 投影和评分、Rust 的候选解进行对照。

## Scope

**A local matching can violate other rows of the original problem.** The following results hold for arbitrary finite models satisfying their hypotheses. A completed point must pass exact checks on the original variables, constraints and objective.

| Result | Theorems | Conditions |
|---|---|---|
| Every feasible original point projects to a legal local selection | `forced_zero`, `projection_sound` | Unit-coefficient binary equalities require one selection. Singleton rows may rule out the value one. At-most-one rows may omit nonnegative contributions. |
| Each legal extension survives in a unique child after conflict filtering | `branch_unique`, `local_iff` | Any uncovered pivot works. If every column appears in an equality, full traversal generates exactly the local solutions. |
| Exact covers correspond to perfect matchings | `matching_iff`, `mate_involution` | Each column joins one left and one right vertex. Endpoints agree on edge IDs even with parallel edges. Additional conflicts require separate checks. |
| Support and occupancy filters preserve solutions | `Support.surviving_support`, `Support.forced_item` | Live domains contain the solution. Each selected source needs a live support sharing neither endpoint. A position restricted to one item reserves it. |
| Minimum half-prices bound the cost from below | `Support.half_price` | Each edge meets exactly two vertices. Twice each vertex price is at most every incident edge cost. Include the offset and account for any columns outside the projection when applying a bound to a full model. |
| Backward accumulation produces nonnegative flows and balances each node | `Flow.conservation`, `Flow.nonnegative` | One source, zero total imbalance, child before parent, all positive demands reached. Capacities, gates and other constraints still require checking. |
| For any given complete vector, a leaf accepts its reported cost exactly when the vector is feasible and its original cost is correct | `accept_iff`, `completion_iff` | Valid sparse indices and a supported projection. This characterizes full reference traversal. A limited search may miss that vector. |

With the unprojected coordinates fixed, the displayed identity holds for any rational-valued loss function whenever at most one selected column has a nonzero coefficient in the side row. `marginal_identity` proves it for one row and `penalty_identity` for their sum. For a row such as `x₁ + x₂ ≤ 1`, selecting either column in isolation incurs no violation, yet selecting both incurs one. Marginal scoring on overlapping supports can therefore be heuristic.

For integer losses, multiply the marginal change by `2mB + 1` and add a secondary column score of magnitude at most B. A cover uses at most m columns for m equalities. Thus the secondary scores cannot outweigh a one-unit improvement. Given exclusive supports across all covers, feasible vertex potentials and tight selected edges, `min_penalty` proves minimum loss at the fixed background point. Recheck the model after changing that point.

End-to-end equivalence remains open for the Rust implementation, Python extraction and bitsets, numerical LP completion, greedy packing and the full production path. Local scores and unsuccessful searches cannot establish a global bound or infeasibility. The differential test compares exhaustive small selections with Lean traversal, Python extraction and scoring, and Rust proposals.

## 从仓库根目录复查 / Reproduce from the repository root

```sh
bash scripts/check-proofs.sh
cargo build --locked -p optimize-cli --bin optimize-anything
OA_BIN=target/debug/optimize-anything python3 -S tests/proofs/project57_smoke.py
```
