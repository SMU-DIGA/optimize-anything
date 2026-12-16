# RSI v54 · 多维背包的收益还能提高多少？

[English](README.md) · [12 道新题](external.zh-CN.md) · [逐题结果](external.csv) · [时限复测](reserve.zh-CN.md) · [六道开发题](ablation.zh-CN.md) · [Lean 定理](../../proofs/OptimizeProofs/ReducedCore.lean)

**在 12 道新增的多维背包题上，v54 证明了 6 道最优，HiGHS 报告 4 道数值最优。** 方案收益对比 3 胜、9 平，收益上界 8 道更紧、4 道持平。5 种资源的 6 题全部证明最优。增加到 10 种资源时，双方都没有证明最优。

| 每题 2 次，每次 10 秒 | v53 | v54 | HiGHS 1.10.0 |
|---|---:|---:|---:|
| 达到公开可行收益 | 3/12 | 12/12 | 9/12 |
| 自身差距 ≤ 1% | 10/12 | 12/12 | 11/12 |
| 最优 | 0/12 | 6/12 | 4/12 |
| 平均差距 | 0.751% | 0.184% | 0.363% |
| 差距中位数 | 0.644% | 0.063% | 0.321% |
| 用时中位数 | 5.58 秒 | 4.16 秒 | 8.73 秒 |

两版 CLI 均通过 `--adaptive` 参测，借助 HiGHS 求连续松弛，自行搜索整数解并用有理数复验证书。独立运行的 HiGHS 使用数值容差。按两次中较低的收益和较高的收益上界计分。参考收益来自公开可行方案，最优证明另计。

候选程序和[协议](external-protocol.json)在[提交 9cf274a](https://github.com/SMU-DIGA/optimize-anything/commit/9cf274abe815cb2438a6099d4c5ccc684ab44364)冻结，随后才运行候选程序。两组分别有 6 题比 v53 收紧了上界，改善范围和平均差距均通过预设要求。测试限于同一题型，每题 100 个二元变量。v54 保留在可选搜索中，默认仍用 v43。上轮的 20 道 MIPLIB 难题均不符合新算法的模型条件。

## 运行与复验

按[使用指南](../guide.zh-CN.md)安装 highspy 和 NumPy，再从仓库根目录运行。证书复验只依赖 Python 标准库和原始模型。

```sh
cargo build --locked --release -p optimize-cli --bin optimize-anything
oa=target/release/optimize-anything
"$oa" solve docs/rsi-v54/core.mps --adaptive --rsi-trace --json --output proof54.json
"$oa" verify proof54.json --model docs/rsi-v54/core.mps --json
```

[示例](core.mps)有两种容量各为 10 的资源，每件物品共消耗 3 单位，收益至多 3，故最多选 6 件、最多赚 18。两类物品各选 3 件高收益品就能达到 18。MPS 最小化负收益，CLI 显示目标值和下界均为 −18。连续松弛允许收益 20，证书中的 `target=19` 排除了收益至少为 19 的所有组合。

## 核验算法

设二元向量 x 满足 Ax ≤ b，收益为 cᵀx。取非负整数价格 y，缩放 S = 1,000,000。令 r = Sc − Aᵀy，基准选择 z 只选 r 为正的项。取 U = yᵀb + Σ max(rⱼ,0)。则

```text
U − S cᵀx = yᵀ(b − Ax) + Σ |rⱼ| · [xⱼ ≠ zⱼ] .
```

右侧两项均非负。若要达到整数收益 T，改变基准选择所损失的检验数绝对值之和就不能超过 U − ST。

1. **先找方案。** [双分组搜索](../../tools/rsi/advance/coreprimal54.py)保留两组中代价较低的变动组合，用位集寻找能同时满足容量的配对。截断只影响找到的方案，所有方案都要在原模型上核验。
2. **定目标。** [扫描器](../../tools/rsi/advance/scan54.py)用向下取整的损失估计所需枚举量，在预算内挑选排除目标。发现更好的方案时可以提高目标。这个估计不参与证书核验。
3. **排除更高收益。** [核验器](../../tools/rsi/advance/core54.py)把 |r| 最小的至多 13 项设为核心。对其余变量枚举每个预算内的变动子集。核心的至多 8,192 种取法按收益排列，每个容量限制和收益门槛对应一个位集。所有位集的交集为空，才排除了这一子集的所有补全。全部排除后，收益至多 T−1。原最小化目标的下界为常数项减去 T−1。
4. **控制开销。** 仅接受 1–256 个二元变量和 1–24 条上界约束，非负整数收益、系数和容量至多 10⁹。超过 10 条约束时核心最多 12 项。核验最多访问 180,000 个尾部子集，超限拒绝证书。求解阶段的扫描若中断只交回可行方案。没有闭合时，原搜索还可继续，最终分别保留最好的已核验方案和界。

## 如何判断改进是否可靠

- [时限复测](reserve.zh-CN.md)给 HiGHS 完整的 10 秒内部求解时间，启动另算。24 次中有 16 次总耗时超过原时限。HiGHS 平均差距降至 0.343%，仍有 4 题数值最优。
- [组件对照](ablation.zh-CN.md)表明，即使从零方案开始，精确扫描也能证明 6 道开发题最优。先搜索方案减少了 29.31% 的尾部枚举量，但该组实测总耗时多了约 40 毫秒。
- [旧题回归](regression.csv)对 v43 和 v53 的两个公开题组各跑一次，41 题全部精确证明最优，其中 12 题使用新证书。旧题参与过开发，单独统计。
- [独立复核](../../tests/proofs/core54_archive.py)采用另一套 MPS 读取、位集排序和尾部遍历实现。24 份 v54 证书全部通过，共核对 1,352,148 个尾部子集。把排除目标降低到方案已取得的收益时，24 次错误声明全部被拒绝。
- [Lean](../../proofs/OptimizeProofs/ReducedCore.lean)证明了任意符合条件的模型上的损失恒等式、预算内枚举、位集求交、目标排除和最优性。362 个收益目标和 1,397 个位集通过差分检查。生产环境的解析、位集构造代码、时间限制和整条 CLI 与 Lean 的等价性仍超出[证明范围](../formal-verification.md)。

在 10 种资源的题上，平均差距从 0.961% 缩到 0.368%，用时中位数从 6.68 秒升到 7.70 秒。最难的 mknapcb4-4 已达到公开收益 22,772，可证上限仍有 22,941。下一步应先减少上界证明需要枚举的尾部组合，并保留另一组没参与开发的难题检验收益。

## 复现

```sh
for study in external54 reserve54 ablation54 regression54; do
  python3 -S -m "tools.benchmarks.$study" --check
done
bash scripts/check-proofs.sh
python3 -S tests/proofs/reduced_core_smoke.py
python3 -S -m tools.benchmarks.external54 --download
python3 -S -m tools.benchmarks.external54 --replay
python3 -S tests/proofs/core54_archive.py --run
```

[新题报告](external.zh-CN.md)提供原始来源和重跑方法。旧题的完整复验还需用 external43 和 external53 的 `--download` 准备输入缓存，再运行相应的 `--replay`。
