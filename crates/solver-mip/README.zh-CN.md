# 有限界混合整数规划的精确搜索

[English](README.md) · **简体中文** · [项目概览](../../README.zh-CN.md) · [LP 松弛](../solver-core/README.zh-CN.md) · [证书检查器](../solver-checker/README.zh-CN.md)

`solver-mip` 用 Rust 实现确定性的深度优先分支定界法。每个变量都需要有限上下界，且至少有一个整数或二元变量，模型也可包含连续变量。输入上限为 **64 个变量和 128 条显式约束**。纯连续线性规划由 `solver-core` 处理，适用更高的维度上限。

## 计算预算

`solve(model)` 默认处理最多 512 个节点，整棵搜索树共用 20,000 次 LP 枢轴操作。每个 LP 松弛问题最多使用 10,000 次枢轴操作，同时不得超过剩余总预算。`solve_with_options` 的 `node_limit` 可设为 1 至 4,095，`iteration_limit` 可设为 1 至 100,000。模型尺寸符合上限仍可能用完任一预算。

## 搜索与核验

求解器在每个节点上放松整数性要求，用精确两阶段单纯形法求解 LP。使用松弛最优性证书或不可行性证书剪枝前，先核验该证书。将松弛解取整可以产生候选点，只有通过精确的可行性和整数性检查后，才可用于更新当前最佳可行解。若某个离散变量的松弛值 `t` 不是整数，分支的两个子节点分别要求 `x ≤ floor(t)` 和 `x ≥ floor(t) + 1`，覆盖该变量所有可能的整数取值。

完成搜索后，求解器把证明树保存为扁平数组。独立检查器重建各节点的变量范围，检查分支是否覆盖完整，并核验每个叶节点的目标界或 Farkas 矛盾证书。

- `optimal_candidate` 和 `infeasible_candidate` 仅表示求解器提出了候选结论。通过证书核验后，才能接受该结论。
- `node_limit`、`iteration_limit`、`arithmetic_limit`、`cancelled` 和 `unsupported` 都无法说明最优性或不可行性。用完预算时，若已有可行解，可导出 `feasible_solution` 证据并接受 `exact_feasible` 结论。没有可行解时，无法给出可行性结论。估计的差距也不能充当证明。

产品实现未使用割平面、并行搜索或预求解变换。中间分子或分母过大可能超出受检查的 `i128` 算术范围。Rust 检查器实现尚未得到形式化证明，`kernel_formally_verified` 仍为 `false`。

## 运行示例

在仓库根目录求解项目选择示例，并另起进程核验证书。

```sh
work=$(mktemp -d)
cargo run --locked -p optimize-cli --bin oa -- solve examples/projects.json --json --output "$work/projects.json"
cargo run --locked -p solver-checker --bin oa-check -- "$work/projects.json"
cargo test --locked -p solver-mip
```
