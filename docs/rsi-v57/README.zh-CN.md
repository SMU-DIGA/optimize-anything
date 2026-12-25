# RSI v57 · 在混合整数规划中识别匹配结构

[English](README.md) · [浏览全部 240 题](https://smu-diga.github.io/optimize-anything/progress.zh.html#miplib-study) · [逐题变化](summary.json) · [证明范围](lean.md)

**MIPLIB 2017 Benchmark v2 全量 240 题中，默认 CLI 两次都找到可行解的有 104 题，两次都证明最优的有 14 题。v56 打包复测为 95 和 13 题。与 v57 同轮独立运行的 HiGHS 为 124 和 19 题。**

| 指标 / 240 题 | v56 首测 | v56 打包复测 | v57 | 同轮 HiGHS 1.10.0 |
|---|---:|---:|---:|---:|
| 可行解 | 96 | 95 | 104 | 124 |
| 有限下界 | 172 | 172 | 172 | 175 |
| 差距 ≤ 1% | 16 | 16 | 17 | 29 |
| 最优 | 13 | 13 | 14 | 19 |
| 不可行 | 2 | 2 | 2 | 1 |
| 未终结 | 225 | 225 | 224 | 220 |
| 480 次运行计时总和，单次封顶 10 秒（秒） | 4,558.77 | 4,559.88 | 4,539.49 | 4,561.70 |

按[冻结协议](../benchmarks/final/protocol.json)，两个求解器交替运行，每题各两次单线程冷启动，每次 10 秒，计时包括启动和退出。两次都达到条件才计入，成本取较差值，下界取较弱值。未终结指没有两次都判定最优或两次都判定不可行。超时、失败和不支持的题均保留在分母内。

计时结束后，v57 的 352 份证书全部用原始输入通过独立精确复验。HiGHS 取数值结果，480 次中有 109 次未能按时退出。两轮 v56 对照中的 HiGHS 分别有 124 和 121 题找到可行解，说明限时结果会波动。下文固定以 v56 打包复测为基线。这条全量赛道未测 COPT。

## 改进和退步

**可行解**　新增 9 题，分别为 `decomp2`、`drayage-100-23`、`drayage-25-23`、`ex9`、`fiball`、`h80x6320d`、`icir97_tension`、`supportcase18`、`supportcase33`。原有 95 题全部保留。两版都有解的 95 题中，成本下降 11 题、持平 80 题、上升 4 题。成本上升的题目为 `50v-10`、`beasleyC3`、`neos-4738912-atrato`、`rococoB10-011000`。

**最优性**　保留了原有 13 个最优证明，并新增 `ex9`。在这道题上，支持传播给出一组合法匹配，原始模型的可行成本和精确下界均为 81。两版均能算出差距的题中，差距缩小 11 题、持平 78 题、扩大 4 题。

**下界**　172 题中有 9 题下界提高，161 题相同，2 题变弱。变弱的题目为 `neos-933966`（变化不足 10⁻¹⁰）和 `rmatr200-p5`（从约 3244.73 降至 3226.66）。

**对比 HiGHS**　双方都有解的有 90 题，仅 OA 有解 14 题，仅 HiGHS 有解 34 题。双方都终结的有 5 题，仅 OA 终结 11 题，仅 HiGHS 终结 15 题，双方都未终结 209 题。OA 仍有 70 题只有下界。

两轮 v56 对照中，持续只有 HiGHS 找到可行解的有 37 题。我们用这组公开题分析过瓶颈。v57 在其中 7 题找到了可行解（`decomp2`、`drayage-100-23`、`drayage-25-23`、`ex9`、`fiball`、`h80x6320d`、`supportcase18`），另有 30 题依然没有可行解。开发时接触过这些题，无法据此判定对未见问题的表现。

## 顺序敏感性与迁移诊断

以下两组诊断单独运行新增模块，每个输入给 1.6 秒，去掉初始 LP 引导和旧搜索流程，补全时仍可求解固定部分变量后的连续松弛。诊断结果不计入赛道成绩。

**重排**　覆盖相对打包基线新增可行解的全部题。去掉原名称，先用原顺序，再用种子 1、2、3 打乱行、列及非零项顺序。单独运行新增模块，原序找到 8/9，重排后找到 18/27。[向量记录](permutations.json.gz)按测试顺序保存。[复验脚本](../../tools/benchmarks/permutation57.py)按种子重建模型，核验后再映回原始 MPS 复核。按新增结果选题有偏差，无法估计总体成功率，也无法单独确定归因。

| 题目 | 原序 | 重排 | 原序所用方法 |
|---|---:|---:|---|
| `decomp2` | 1/1 | 0/3 | cover + repair |
| `drayage-100-23` | 1/1 | 3/3 | matching + corner |
| `drayage-25-23` | 1/1 | 3/3 | matching + corner |
| `ex9` | 1/1 | 3/3 | support |
| `fiball` | 1/1 | 0/3 | cover + repair |
| `h80x6320d` | 1/1 | 3/3 | flow_tree |
| `icir97_tension` | 0/1 | 0/3 | — |
| `supportcase18` | 1/1 | 3/3 | capacity |
| `supportcase33` | 1/1 | 3/3 | cover + corner |

6 题在三种重排下都找到了解，`ex9` 的成本始终为 81。两道依赖修补的题 `decomp2` 和 `fiball` 在重排后均失败，说明选择顺序仍会影响结果。`icir97_tension` 在 v56 首测也有解，且单独运行投影模块未能复现，因此不将这题的恢复归功于新算法。与 v56 首测相比净增 8 题。

**新增合成题**　冻结程序后，用独立[生成器](../../tools/benchmarks/cases57.py)构造 24 个已知可行的模型，预置可行解不传入算法。单独运行投影模块，匹配题 6/6，资源约束题 0/6，带后续决策的题 0/6，网络题 0/6（均未触发），共 6/24。[逐题记录与向量](transfer.json)。

**下一步**　优先处理选定一组匹配后剩余变量无法补全的情形。尝试沿交替环交换局部选择，再检查能否补全。用新的容量和后续决策模型诊断，保留原有对照结果，最后再跑全量 MIPLIB。

## 从恰选一行得到候选解

以 [ring.mps](ring.mps) 为例，四个位置各选一个物品，四个物品也都只能用一次。每个选择成本为 1，还有 16 条相邻位置之间的限制。匹配满足了前八行，仍可能违反相邻限制。合法的环必须选四条边，总成本为 4。每个端点承担半条边的成本，八个端点的最低价格加起来也为 4，因而可证明最优。

1. [Python](../../tools/rsi/advance/project57.py) 从原矩阵提取二元恰选一行，剔除单变量约束已排除的选择，保留至多选一的冲突。若每列连接两个端点、图可二分且无额外冲突，[Rust](../../crates/optimize-cli/src/project57.rs) 用最短增广路求最小费用完美匹配。平行边各自保留。其他情形按可选列最少的未覆盖行分支，限时寻找满足冲突限制的覆盖。
2. 若全部变量组成匹配，额外约束又有适用的蕴含形式，[支持传播](../../tools/rsi/advance/support57.py) 直接处理形如 `xⱼ ≤ Σ xₖ` 的规则。若选择 j 必须有某个 k 配合，而所有兼容的 k 都已被排除，就删掉 j。若某位置所有剩余选项都用到同一物品，其他位置就不能再选它。每个端点取关联边最低成本的一半作为行价格，交给原问题的下界检查器。
3. 若局部选择只覆盖一部分变量，算法会尝试按容量装填、沿树分配单源流、按约束修补，或固定选择后求剩余连续松弛并尝试整数补全。所有候选解都要通过原模型全部变量取值域、整数性、约束和目标的有理数核验。补全失败不能证明原问题不可行。

### 怎样为一条边定价

把投影外变量暂时固定，投影内变量先置零。单独选 j 后，违反的行数变化记为 Δⱼ。给局部搜索的整数费用为

```text
score(j) = (2mB + 1) Δⱼ + sⱼ        B = 1,000,000
```

m 是恰选一行数，sⱼ 是按原目标归一并取整的次级分数，绝对值不超过 B。每个覆盖最多选 m 列，两个覆盖的次级分数之差最多为 2mB。若每一行最多只有一个被选列对它产生非零贡献，则这些增量可精确相加，少违反一行优先于所有成本差异。若一行可同时收到多个贡献，评分只是一种启发式。改变投影外变量后同样要重新核验。搜索也可另外尝试按连续松弛解排序。局部费用不能当作全局下界。

[Lean 证明及适用范围](lean.md) 涵盖投影、分支、匹配、上述定价条件、支持传播、端点半价下界和树流守恒。本轮新增 36 条通用定理。另在 101 个小模型上将 Lean、Python、Rust 与穷举对照，涉及 225 个局部覆盖。生产 Rust、Python 与 Lean 的端到端等价性仍未证明，`kernel_formally_verified=false`。

这个实验受 [OptinAGI 文章](https://optinagi.blog/posts/agentic-mip-solvers-one-upgrade-later/) 启发。默认 CLI 依据矩阵结构选择算法，不读取题名或参考答案。评测数字来自本仓库的完整运行。

## 数据与复现

v56 · [CSV](../benchmarks/final/miplib-v56.csv) · [JSON](../benchmarks/final/miplib-v56.json) · [960 次运行与证书](../benchmarks/final/miplib-v56.jsonl.xz)

v56-package · [CSV](../benchmarks/final/miplib-v56-package.csv) · [JSON](../benchmarks/final/miplib-v56-package.json) · [960 次运行与证书](../benchmarks/final/miplib-v56-package.jsonl.xz)

v57 · [CSV](../benchmarks/final/miplib-v57.csv) · [JSON](../benchmarks/final/miplib-v57.json) · [960 次运行与证书](../benchmarks/final/miplib-v57.jsonl.xz)

求解器源码见 [bb1c15f](https://github.com/SMU-DIGA/optimize-anything/commit/bb1c15f)。实测 macOS arm64 程序 SHA-256 为 `34b013c47e7f9a881d0899f265ff8e92c86ee521242cc9154bf8b1c5af4faf98`。按[指南](../guide.zh-CN.md)准备 Python 3.10.10、highspy 1.10.0 和 NumPy 2.2.6。默认 CLI 可使用 HiGHS 求解连续松弛，本轮未启用混合 MIP 选项。

```sh
cargo build --locked --release -p optimize-cli --bin optimize-anything
export OA_BIN="$PWD/target/release/optimize-anything"
export OA_MPS_PYTHON="$PWD/artifacts/rsi/advance/env/bin/python3"
"$OA_BIN" solve docs/rsi-v57/ring.mps --rsi-trace --json --output proof57.json
"$OA_BIN" verify proof57.json --model docs/rsi-v57/ring.mps --json
python3 -S tests/cli/project57.py
python3 -S tests/cli/support57.py
python3 -S tests/proofs/project57_smoke.py
python3 -S scripts/check-equivalence.py
```

请使用包含此报告的仓库版本。下方前三条命令可离线核对已固定的归档、逐题变化和合成题向量，后续命令需要完整输入。最后一条会启动新的计时评测。机器和系统负载会影响结果。两组模块诊断加载本次提交对应的 Python 源码并调用打包的 Rust 内核，采集脚本核对关键模块与包内嵌入的源码字节是否一致。

```sh
python3 -S -m tools.benchmarks.final_eval check
python3 -S -m tools.benchmarks.audit57
python3 -S -m tools.benchmarks.transfer57

python3 -S -m tools.benchmarks.final_eval prepare --track milp
python3 -S -m tools.benchmarks.permutation57
for v in v56 v56-package v57
do
  python3 -S -m tools.benchmarks.final_eval replay --track milp \
    --checker "$OA_BIN" --journal "docs/benchmarks/final/miplib-$v.jsonl.xz"
done
python3 -S -m tools.benchmarks.final_eval run --track milp \
  --binary "$OA_BIN" --python "$OA_MPS_PYTHON" --output artifacts/miplib-v57-reproduction
```
