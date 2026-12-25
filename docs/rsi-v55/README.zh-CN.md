# RSI v55 · 证明十资源背包的最优性

[English](README.md) · [12 道新题](external.zh-CN.md) · [时限复测](reserve.zh-CN.md) · [250 变量压力测试](stress.zh-CN.md) · [逐题交互图](https://smu-diga.github.io/optimize-anything/progress.zh.html#batch-study)

**在 12 道新的 100 变量、10 资源背包题上，v55 两次都精确证明最优，v54 一道也没证明。两版找到的方案收益逐题相同。** 例如 mknapcb4-10 的收益为 22,702。v54 只能保证收益最多 22,887，v55 排除了所有收益至少 22,703 的方案。HiGHS 报告 1 道数值最优。v55 和 HiGHS 相比，方案收益 7 胜 5 平，收益上界 11 胜 1 平。

| 12 道新题，每题两次，每次限时 10 秒 | v54 | v55 | HiGHS 1.10.0 |
|---|---:|---:|---:|
| 有方案和界 | 12/12 | 12/12 | 12/12 |
| 自身差距 ≤ 1% | 12/12 | 12/12 | 8/12 |
| 最优 | 0/12 | 12/12 | 1/12 |
| 平均差距 | 0.404% | 0% | 0.730% |
| 最大差距 | 0.815% | 0% | 1.676% |
| 中位耗时 | 7.84 秒 | 0.78 秒 | 8.74 秒 |

两版 CLI 都加了 `--adaptive`，用 HiGHS 求连续松弛，自行做整数搜索和精确复验。独立运行的 HiGHS 按数值容差报告。每次从冷启动计时到进程退出，另开进程复验证书的时间单列。每题取两次中较低的收益和较高的上界计算差距。计时分批进行，受机器负载影响。[冻结提交](https://github.com/SMU-DIGA/optimize-anything/commit/416cf1d63e5b2de7e9a1f7fe5c781b9759c366c1)锁定了算法、程序摘要和[实验协议](external-protocol.json)。三个容量组各有 4/4 道改善，通过本轮标准。

## 优势到哪里为止

- **时限。** 原对照为退出预留 1.3 秒。另给 HiGHS 完整的 10 秒内部求解时间后，它报告 3/12 道数值最优，平均差距降到 0.676%，24 次运行中 19 次超过原墙钟限制。[两种计时口径](reserve.zh-CN.md)单独列出。
- **规模。** 另测 6 道 250 变量、10 资源题。超过新搜索的 128 变量上限后，CLI 退回旧算法。三者最优均为 0/6。v54 和 v55 稳定给出方案和界各 5/6，HiGHS 为 6/6。两版 CLI 都在 mknapcb5-28 上两次超时。[共同五题](stress.zh-CN.md)平均差距分别为 0.214%、0.214%、0.296%。
- **外推。** 12 道新题与开发题来自同一 OR-Library 系列，变量数和资源数相同。它们验证了同类新实例上的效果。一般混合整数规划、其他题型及与 COPT 的差距仍需分别测试。默认保留 v43。
- **下一步。** 先为大题预留交付已核验方案的时间，再尝试按多个价格共同限制的前缀划分搜索，减少单一价格放行的组合。用新规模和其他来源的题测试，并把能否稳定交付、方案收益和证明能力分开计分。

## 本地试跑

按[使用指南](../guide.zh-CN.md)配置 highspy 和 NumPy。复验只需同一版 CLI、Python 标准库、原始模型和证书。

```sh
cargo build --locked --release -p optimize-cli --bin optimize-anything
export OA_BIN="$PWD/target/release/optimize-anything"
"$OA_BIN" solve docs/rsi-v55/batch.mps --adaptive --rsi-trace --json --output proof55.json
"$OA_BIN" verify proof55.json --model docs/rsi-v55/batch.mps --json
```

[七资源示例](batch.mps)有七组物品，每组四件。每件在本组消耗 3，其他六组各消耗 1，收益至多 9。总容量为 7 × 17 = 119，至多放 13 件。前六组各选两件高收益物品，最后一组选一件，收益为 117，恰好达到上限。MPS 最小化负收益，故 CLI 返回目标和下界均为 −117。证书的 `target=118` 排除了所有更高的整数收益。

## 算法

对任意二元可行解 x，令 Ax ≤ b，收益为 cᵀx。取非负整数资源价格 y，缩放因子 S = 10⁶，定义 r = Sc − Aᵀy。基础方案 z 只选 rⱼ > 0 的物品，令 U = yᵀb + Σ max(0,rⱼ)。直接展开可得

```text
U − S cᵀx = yᵀ(b − Ax) + Σ |rⱼ| [xⱼ ≠ zⱼ] .
```

给定要排除的收益 T，右侧两项之和不能超过 U − ST。取 |rⱼ| 最小的至多 19 个变量为核心。按偏离基础方案的损失递增枚举其余变量的可负担变更。对一个固定的外围选择，记剩余容量为 q，剩余预算为 G，核心仍需贡献收益 h。

1. **整批排除。** [价格生成器](../../tools/rsi/advance/prices55.py)从抽样的外围选择出发，对部分固定的连续松弛重新定价，优先保留能排除更多样本的价格。任一非负整数价格 w 只要满足 `wᵀq + Σ核心 max(0, Scⱼ − wᵀAⱼ) < Sh`，即可排除这个外围选择下的全部核心组合。浮点计算只提议价格。复验会重算整数不等式。
2. **利用闲置容量。** [Rust 索引](../../crates/optimize-cli/src/batch55.rs)按收益或资源用量递归划分最多 524,288 种核心组合。每组记录各资源的最小和最大用量、最高收益、最低偏离损失 L。若最小用量超出 q 或最高收益不足 h，整组排除。若最大用量为 M，则任意可行成员都会闲置至少 max(0,q−M)。当 `L + yᵀmax(0,q−M) > G` 时也可排除整组。各项最小值可以来自不同成员，等号必须保留。
3. **精确收尾。** 到达叶节点后逐一检查最多 8 个成员。找到更高收益时，[搜索](../../tools/rsi/advance/scan55.py)可以提高目标。[复验](../../tools/rsi/advance/batch55.py)从原模型、价格、核心宽度和最终目标重新建树。遍历完成且没找到反例，才可证明收益至多 T−1。任何超时、超限或格式错误都不能作为证明。
4. **适用条件。** 自动选择这条路径需要 `--adaptive`、20–128 个二元变量和 7–12 个非负整数上界约束，每行至少覆盖半数变量。单项收益、容量、系数和整数价格至多 10⁹。行系数之和需适合有符号 32 位，定价运算先用 128 位检查安全范围。每张证书最多 24 个附加价格、800 万个外围选择、2.2 亿次分组访问。

## 哪一步减少了计算量

在[上轮未证明最优的 6 道开发题](ablation.csv)上，v55 两次均证明全部最优，收益没变。中位耗时从历史记录的 7.70 秒降至 0.77 秒。以下实验固定最终目标和同一组核心变量，每份不同的证书各复验一次。

| 六题合计 | 访问的分组 | 逐一检查的核心组合 |
|---|---:|---:|
| 完整算法 | 41,125,822 | 2,749,016 |
| 去掉附加价格 | 137,262,253 | 3,068,704 |
| 去掉闲置容量检查 | 160,916,794 | 14,741,744 |

附加价格筛掉 3,594,937 个外围选择中的 3,079,119 个，减少 70.04% 的分组访问。保留价格、启用闲置容量检查又可比单独关闭这项检查少访问 74.44% 的分组。两项同时关闭时有题超过复验上限，因此只比较逐项关闭的完整记录。[逐题计数](ablation-counts.csv) · [汇总](ablation.json) · [原始记录](ablation-trials.jsonl.gz)

## 证明与独立核验

[Lean 定理](../../proofs/OptimizeProofs/BatchBound.lean)覆盖任意满足条件的模型、完整的核心划分、附加价格、剪枝和固定目标下的复验。通过差分测试的 380 个目标包含 2,622 个外围选择。[证明范围](../formal-verification.md)尚未覆盖完整解析器、Rust 定宽运算和动态搜索到 Lean 的逐行等价。

[独立核验器](../../tests/proofs/core55_archive.py)直接解码题库并逐系数对照 MPS。它按所有价格下的偏离损失重新排序，直接对 100 个变量分支，独立检查 24 次运行的最优性，访问 360,001,684 个前缀。将排除目标降到已交付收益后，24 次均独立找到了反例。另用打包版各跑一次其余 [47 道历史题](../../tests/cli/batch55_regression.py)，全部证明最优。

```sh
python3 -S scripts/check-equivalence.py
python3 -S tests/proofs/batch_bound_smoke.py
python3 -S -m tools.benchmarks.external54 --download
python3 -S -m tools.benchmarks.external55 --download
python3 -S -m tools.benchmarks.external55 --replay
python3 -S -m tools.benchmarks.ablation55 --replay
python3 -S tests/proofs/core55_archive.py --run
```

[新题协议与复现](external.zh-CN.md) · [全部 72 次运行](external-trials.jsonl.gz) · [逐题结果](external.csv)
