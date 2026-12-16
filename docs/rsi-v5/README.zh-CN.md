# RSI v5 · 证明 0–1 背包的最优性

[English](README.md) · **简体中文** · [第 5 轮报告](../rsi.html#round-5) · [曲线图](curves.zh-CN.svg) · [结果汇总](summary.json)

**36 道新增的 64 物品背包题中，证明最优的题数从 17 增至 23。** 新增的 6 份证明全部来自收益独立生成的题目，恰好达到[预设门槛](protocol.json)。本轮的[实验补丁](../../tools/rsi/candidates/search-v5.patch)已归档。[从源码构建的 CLI](../rsi.md#命令行集成)已包含这一搜索方法。这组人工生成的模型无法代表一般混合整数规划，也没有商业求解器排名。

| 测试集 | 题数 | 达到参考值 v4 → v5 | 证明最优 v4 → v5 |
| --- | ---: | ---: | ---: |
| 全部新题 | 180 | 158 → 180 | 133 → 145 |
| 64 物品新题 | 36 | 25 → 36 | 17 → 23 |
| ↳ 收益独立生成 | 12 | 8 → 12 | 5 → 11 |
| ↳ 收益 = 重量 + 10 | 12 | 5 → 12 | 0 → 0 |
| ↳ 收益 = 重量 | 12 | 12 → 12 | 12 → 12 |
| 旧题回归集 | 60 | 52 → 60 | 50 → 60 |
| ↳ 64 物品旧题 | 12 | 4 → 12 | 2 → 12 |

64 物品题已计入各自的总数。在收益等于重量加 10 的 12 道 64 物品题上，v5 全部达到参考最优值，也全部耗尽 512 个节点，未能证明最优。两组测试中，原本稳定成立的证明均保留，每题经过核验的最差收益均未降低。[另测的 45 道旧对照题](control.json)结果保持一致。

## 什么证据可以证明最优

专用算法处理 1 至 64 个取值范围为 [0, 1] 的二元变量，最大化收益，只有一条容量上限约束。重量和收益须为不超过 2³²−1 的正整数，容量须为 0 至 65,535 的整数，单纯形枢轴预算至少 20,000 次。其余情况沿用 v4。

1. 按容量逆序进行动态规划，生成一份选择方案，再核验可行性。额外工作量最多为 64 轮，每轮扫描 65,536 个表项。
2. 每个节点按单位重量收益从高到低填入未固定物品。用第一个无法完整放入的物品的单位重量收益作为容量价格 λ，全部装得下时取零。把 `收益 − λ × 重量` 的正部和负部分别用作变量上下界的非负乘子。加权后的约束左端恰好等于目标函数，右端给出所有可行方案的收益上界。
3. 精确上界不超过当前可行收益时，该分支可以停止。已选物品超重时，用容量约束和变量下界构造 Farkas 矛盾证书。其余节点将分数物品分为不选和选中两个分支。检查器要求证明树完整覆盖两个子域，未完成的树只能获得可行性认可。

## 如何评测

[生成器](../../tools/rsi/v5_panel.py)对三类问题分别测试 8、16、32、48、64 件物品。每类每档在总重量的 30%、50%、70% 三种容量下各取 4 个种子。另将[已看过的 60 道旧题](../rsi-validation/README.zh-CN.md)单独计分。独立参考程序用位集合记录各重量下可达的收益，求解器看不到参考答案。

独立构建两次，每次构建中每题每版运行两次，第二次调换版本先后顺序，共有 [1,920 次计分运行](paired.csv)。每版每题四次都达到参考值或通过最优性核验，才能分别计入相应指标。每次求解上限为 512 个节点、20,000 次单纯形枢轴、500 毫秒墙钟时间，外部检查器另限 1,000 毫秒。专用算法无需单纯形枢轴，动态规划和解析松弛均计入耗时。相同上限下实际 CPU 工作量仍可能不同。

180 道新题的平均求解耗时从 35.83 降至 13.66 毫秒，外部复验从 5.22 降至 4.47 毫秒。未能证明最优的每次运行按 1,000 毫秒计，平均 PAR-2 从 275.58 降至 201.96 毫秒。这些数字来自[单台 macOS arm64 机器](run.json)，重新构建时耗时会有波动。

## 在仓库根目录复验

使用 Python 3.10 或更高版本即可离线核对协议、逐题结果，并用[独立核验程序](../../tools/rsi/v5_verify.py)复验全部 423 份[去重证据](proofs.jsonl.gz)。

```sh
python3 tools/rsi/v5_panel.py | diff -u docs/rsi-v5/protocol.json -
python3 tools/rsi/v5_audit.py
```

[Lean 4.34.1](../../proofs/lean-toolchain) 和自带库可以另行核验[一份导出的证明](example.lean)。对回归集种子 702，定理证明该方案满足容量 1,616 的限制，且任何二元选择的收益均不超过该方案达到的 3,941。定理覆盖文件中的数学模型，尚未验证导出程序、Rust 实现或其他实例。

```sh
(cd proofs && lean ../docs/rsi-v5/example.lean)
```

完整复跑需要 Git、稳定版 Rust 和一个未使用过的工作目录。构建依赖若尚未缓存，先运行 `cargo fetch --locked`。重跑旧对照题若缺少固定版本的 MPS 输入，先运行 `python3 tools/rsi/public_benchmarks.py --fetch`。最后一条命令生成新汇总。

```sh
work=artifacts/rsi/reproduce-v5
for i in 1 2; do
  b="$work/build-$i"
  python3 tools/rsi/build_search.py --version v5 --output "$b"
  python3 tests/rsi/rsi_knapsack_candidate.py --baseline "$b/baseline" \
    --candidate "$b/candidate" --checker "$b/oa-check-all"
done
python3 tools/rsi/v5_audit.py --checker "$work/build-1/oa-check-all"
python3 tools/rsi/v5_lean.py --build "$work/build-1" --check
python3 tools/rsi/v5.py --builds "$work/build-1" "$work/build-2" --output "$work/run"
python3 tools/rsi/v5_audit.py --directory "$work/run" --write --checker "$work/build-1/oa-check-all"
```
