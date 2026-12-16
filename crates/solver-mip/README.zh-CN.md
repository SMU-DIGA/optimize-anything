# 有限界混合整数规划的精确搜索

[English](README.md) · **简体中文** · [项目概览](../../README.zh-CN.md) · [LP 松弛](../solver-core/README.zh-CN.md) · [证书检查器](../solver-checker/README.zh-CN.md)

`solver-mip` 用 Rust 实现确定性的深度优先分支定界法。每个变量都需要有限上下界，且至少有一个整数或二元变量，模型也可包含连续变量。输入上限为 **64 个变量和 128 条显式约束**。纯连续线性规划由 `solver-core` 处理，适用更高的维度上限。

## 计算预算

`solve(model)` 默认处理最多 512 个节点，整棵搜索树共用 20,000 次 LP 枢轴操作。每个 LP 松弛问题最多使用 10,000 次枢轴操作，同时不得超过剩余总预算。`solve_with_options` 的 `node_limit` 可设为 1 至 4,095，`iteration_limit` 可设为 1 至 100,000。模型尺寸符合上限仍可能用完任一预算。

## 搜索与核验

通用搜索在各节点间复用规范化的 LP，逐次更新变量界。利用变量界可以识别冗余行或构造 Farkas 矛盾证书。剩余约束交给精确两阶段单纯形法。剪枝前须核验所用证书。离散变量的分数松弛值 `t` 可用于选择分支，两个子节点分别要求 `x ≤ floor(t)` 和 `x ≥ floor(t) + 1`，覆盖该变量所有可能的整数取值。

对单位成本的装填和覆盖问题，以及部分带连续松弛变量的二元等式，搜索会尝试构造初解。还会尝试舍入。触及算术上限且尚无解时，可在有限步内修复整数解。只有通过精确的可行性和整数性核验，候选点才可更新当前最佳解。

对于只有一条容量上限的最大化问题，若变量都是取值范围为 0 到 1 的二元变量，重量和收益均为 `u32` 范围内的正整数，容量为 0 至 65,535 的整数，且总枢轴预算至少为 20,000，求解器会选择 `exact_knapsack_branch_and_bound`。动态规划提出初解，分数背包松弛无需单纯形枢轴即可给出精确证书。节点预算仍然有效。其余模型使用通用搜索。

完成搜索后，求解器把证明树保存为扁平数组。独立检查器重建各节点的变量范围，检查分支是否覆盖完整，并核验每个叶节点的目标界或 Farkas 矛盾证书。

- `optimal_candidate` 和 `infeasible_candidate` 仅表示求解器提出了候选结论。通过证书核验后，才能接受该结论。
- `node_limit`、`iteration_limit`、`arithmetic_limit`、`cancelled` 和 `unsupported` 都无法说明最优性或不可行性。用完预算时，若已有可行解，可导出 `feasible_solution` 证据并接受 `exact_feasible` 结论。没有可行解时，无法给出可行性结论。估计的差距也不能充当证明。

根节点精确算术溢出时，可在剩余枢轴预算内恢复连续松弛，核验证书后再使用。对符合条件的模型，搜索还会用奇偶约束、局部交换、后缀表、线性投影和邻域搜索寻找可行解。

触及节点、枢轴或算术上限后，[命令行核验器](../prototype-api/src/optimization/integer.rs)可在原模型上复验可行点与根节点价格，给出全局误差上限。差距为零或排除所有更优解时可证明最优。结果单独记录原搜索停止的原因。

搜索采用单线程，未使用割平面。中间分子或分母过大可能超出受检查的 `i128` 算术范围。Rust 检查器实现尚未得到形式化证明，`kernel_formally_verified` 仍为 `false`。

## 运行示例

在仓库根目录求解项目选择示例，并另起进程核验证书。

```sh
work=$(mktemp -d)
cargo run --locked -p optimize-cli --bin oa -- solve examples/projects.json --json --output "$work/projects.json"
cargo run --locked -p solver-checker --bin oa-check -- "$work/projects.json"
cargo test --locked -p solver-mip
```
