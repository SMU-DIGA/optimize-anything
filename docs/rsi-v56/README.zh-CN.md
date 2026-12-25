# RSI v56 · 大规模稀疏整数规划的可验证搜索

[English](README.md) · [交互对照](https://smu-diga.github.io/optimize-anything/progress.zh.html#miplib-study) · [逐题变化](summary.json) · [证明范围](lean.md)

**在 MIPLIB 2017 全部 240 道基准题上，默认 CLI 两次都找到并验证可行解的题数从 72 增至 96，精确证明最优从 8 增至 13。** 同轮独立运行的 HiGHS 报告 124 个可行解和 18 个数值最优。OA 在这两项上仍分别少 28 题和 5 题。

| 两次均达标，分母 240 | OA v55 | OA v56 | v56 同轮 HiGHS 1.10.0 |
|---|---:|---:|---:|
| 有可行解 | 72 | 96 | 124 |
| 有有限下界 | 86 | 172 | 172 |
| 差距 ≤ 1% | 10 | 16 | 28 |
| 最优 | 8 | 13 | 18 |
| 不可行 | 2 | 2 | 1 |
| 未终结 | 230 | 225 | 221 |
| 480 次运行截尾总耗时（秒） | 4,635.03 | 4,558.77 | 4,571.09 |

双方共同终结 4 题，包括 3 题最优、1 题不可行。仅 OA 终结 11 题，仅 HiGHS 终结 15 题。**仍有 236 题没有双方共同的终结结论。** OA 的 13 个最优值和 HiGHS 的 18 个数值最优值都在相对容差 10⁻⁶ 内符合参考值。v55 的 180 份和 v56 的 352 份证书全部独立复验通过。

两组对照合计 1,920 次冷启动。在与 v55 的对照中，HiGHS 有可行解 126 题、有限下界 175 题、差距 ≤ 1% 有 28 题、最优 19 题、不可行 1 题、未终结 220 题。在两轮各 480 次运行中，HiGHS 分别有 106 次和 118 次未在外部时限内退出。严格的进程时限会影响结果，题数也受硬件、启动和退出开销影响。

| 对照 | 逐题记录 | 汇总 | 全部 960 次启动及导出证书 |
|---|---|---|---|
| v55 与 HiGHS | [CSV](../benchmarks/final/miplib-v55.csv) | [JSON](../benchmarks/final/miplib-v55.json) | [XZ](../benchmarks/final/miplib-v55.jsonl.xz) |
| v56 与 HiGHS | [CSV](../benchmarks/final/miplib-v56.csv) | [JSON](../benchmarks/final/miplib-v56.json) | [XZ](../benchmarks/final/miplib-v56.jsonl.xz) |

## 打包后复测

首轮使用 `002451f`。为保留历史版本的验证环境，`9384986` 将 v56 读取器移入独立模块。我们重新构建默认 CLI，用同一协议另跑了全部 240 题，保留首轮结果供对照。下表只列复测，未跨轮择优。

| 两次均达标，分母 240 | OA v56 打包版 | 同轮 HiGHS 1.10.0 |
|---|---:|---:|
| 有可行解 | 95 | 121 |
| 有有限下界 | 172 | 166 |
| 差距 ≤ 1% | 16 | 25 |
| 最优 | 13 | 17 |
| 不可行 | 2 | 1 |
| 未终结 | 225 | 222 |

OA 证明最优的仍是同样的 13 题。唯一改变可行解计数的是 `icir97_tension`，复测时一次只有下界，另一次有可行解，按规则不计入。HiGHS 有 126/480 次未按时退出。两次对照都显示 OA 在可行解和最优题数上落后于 HiGHS。

复测的 352 份 OA 证书全部独立复验通过。可查阅[逐题 CSV](../benchmarks/final/miplib-v56-package.csv)、[汇总 JSON](../benchmarks/final/miplib-v56-package.json) 和 [960 次运行记录](../benchmarks/final/miplib-v56-package.jsonl.xz)。

## 提升来自哪里

**读取范围。** 新增的 24 个可行解全部来自新读入的 86 题。OA 对这 86 题都给出了下界，其中 62 题仍缺可行解。旧版能读的 90 题中，原来有可行解的 72 题全部保留，最优从 8 增至 9。全量来看，有 78 题只有下界，还有 64 题超过读取限制。

**搜索方法。** 新增的 5 个最优证明里，有 4 个依赖精确覆盖排除。对所有使用此证明的证书，只移除排除阈值，保留可行解和价格重新核验。8 次运行的下界都降到了原可行目标以下。这个实验衡量排除证明对可证下界的贡献，不能说明换一种搜索算法要花多久。另一个新增最优 `neos-827175` 来自通用稀疏求解路径。

| 题目 | 仅用价格并按格点取整的下界 | 排除后的下界 = 可行目标 |
|---|---:|---:|
| eil33-2 | 811.278997 | 934.007916 |
| eilA101-2 | 803.373889 | 880.920108 |
| irp | 12,123.530223 | 12,159.492836 |
| nw04 | 16,312 | 16,862 |

**退步。** 两版均有可行解的 72 题里，成本下降 5 题，持平 62 题，上升 5 题。上升的题目为 `b1c1s1`、`cost266-UUE`、`cvs16r128-89`、`lotsize` 和 `neos-4954672-berkel`。两版都有上下界的 70 题里，6 题差距缩小，6 题扩大。多出的一题 `ran14x18-disj-8` 下界变弱。限时搜索存在运行波动。

**下一步。** 优先解决新增的 62 道只有下界的题。可尝试固定大部分整数变量，只在少量变量上搜索，并精确检查连续变量能否补全。跟踪仅 HiGHS 找到可行解的 41 题，也要保住仅 OA 找到可行解的 13 题。改动后重跑全量，并另用未见题族检查泛化。

## 如何理解对照结果

[冻结赛道](../benchmarks/final/README.zh-CN.md)包括 MIPLIB 2017 Benchmark v2 全部 240 题。每轮对照使用默认 Release 版和独立运行的 HiGHS 1.10.0，每题各冷启动两次，交替先后顺序，两条队列，每次单线程限时 10 秒。两轮在同一台 arm64 Mac 上依次运行。输入准备和另行复验不计时，启动、解析、内部核验和导出计时。HiGHS 在同一外部时限内预留 0.25 秒退出。进程超过时限，未按时交回的中间答案不计入。每次没有判定最优或不可行的运行，按 10 秒计入截尾耗时。

每项都要求两次达标。对最小化问题取较差的可行目标 U 和较弱的下界 L，差距为 max(0,U−L)/max(1,|U|)。拒收、超时、错误和不支持的题全部保留在分母中。只有下界时还没有可执行方案。数值求解状态和通过复验的精确证书提供不同保证。OA 用 HiGHS 做连续松弛，独立对照组运行 HiGHS 自己的完整整数搜索。本轮没有 COPT 对照。

v55 二进制来自上轮打包。基线运行期间同机还进行了开发、构建和测试。这组对照能说明限时内的结果，不能据此推断严格受控的加速比。开发时使用过公开题，包括五个精确覆盖候选。评测文件名已中性化，MPS 内部保留原始题名。本次是公开基准全量实测，无法排除过拟合，未获题库方官方排名。

### 读取覆盖

[逐题读取诊断](reader.csv)按 v55 规则复现旧限制和语法，再调用新生产读取器。v55 能读 90 题，v56 全部保留并新增 86 题，其中旧版因矩阵上限拒收的有 65 题、文件过大 19 题、变量界语法问题 2 题。仍有 27 题超过新文件上限，37 题超过矩阵上限。采集器沿用旧版 `unsupported_size` 标签，把大于 16 MiB 且失败时无标准输出的输入归为一组。具体原因见诊断表。

176 题中有 175 题与 HiGHS 独立读取结果一致。对于 `momentum1`，HiGHS 忽略了介于 2.51188e−10 和 1e−9 的 7 个非零项。OA 保留全部 103,198 项。单独把 HiGHS 读取阈值改为 1e−10，非零项数一致。正式计时仍按原配置。五个纯精确覆盖模型中，`air05` 有 426 行，超出 Rust 搜索上限，继续走通用路径。

## 默认 CLI 改了什么

- 稀疏读取支持最多 64 MiB 未压缩 MPS、100,000 列、65,536 条约束和 1,200,000 个约束非零元。单条记录最多 64 KiB。连续 Netlib 模型的固定宽度标签修复路径仍限 16 MiB。证书上限仍为 24 MiB。
- 复验器把有公共分母的内积转成整数累加，缩放分母超过 512 位时回退到原有有理数运算。每个可行解都必须精确满足原始变量界、整数要求和所有约束。
- 新开放的大矩阵用单线程连续松弛提供价格和候选解。搜索依次尝试变量界端点、零向量、舍入、成批固定变量。纯二元模型还按松弛解的分量排序，检查各个前缀。每个候选解都回到原约束验证。固定变量后的局部松弛界不能用于证明原问题的最优值。
- 如果所有列非空、变量全部是二元变量、约束均为精确覆盖且不超过 128 行，Rust 按约化成本搜索。其余模型走原有流程或稀疏松弛。两个命令 `optimize-anything` 和 `oa` 都内嵌了新代码。默认整数搜索不调用外部 MIP 求解器，不使用题名或参考答案。

### 沿一个价格方向改进下界

取连续松弛给出的行权重 w，设变量范围为 [lⱼ,uⱼ]。wᵢ 为正时，bᵢ 取第 i 行下界，为负时取上界，权重为零时忽略该行。对最小化问题，任意 t ≥ 0 对应的下界为

```text
g(t) = offset + t wᵀb + Σ min{(cⱼ − t (Aᵀw)ⱼ) xⱼ | lⱼ ≤ xⱼ ≤ uⱼ}.
```

有限变量区间给出分段线性凹函数。在正断点 cⱼ/(Aᵀw)ⱼ，斜率减少 |(Aᵀw)ⱼ| (uⱼ−lⱼ)。无限端点会限制 t 的可取区间。[射线搜索](../../tools/rsi/advance/sparse56.py)合并相同的有理数断点，按序扫描到斜率不再为正，并考虑区间边界。因此松弛没跑完也有机会给出有效下界。只沿一个方向找到的最佳有限比例仍可能离所有方向的最优价格很远。发现无界射线也不会直接判定原模型不可行。

### 如何排除更便宜的精确覆盖

对于系数为 0 或 1 的 Ax = 1、二元向量 x，任取有理价格 y。令约化成本 r = c − Aᵀy，基准 B = Σ yᵢ + Σ min(0,rⱼ)。每个精确覆盖都满足

```text
cᵀx − B = Σ_{选中 j} max(0,rⱼ) + Σ_{未选 j} max(0,−rⱼ).
```

因此若想让不含目标常数的成本严格小于 T，已选列的正费用之和必须严格小于 T − B。[Rust](../../crates/optimize-cli/src/cover56.rs)逐步放宽费用上限，找到可行解后再收紧。每步挑选可选列较少的一行分支。[Python](../../tools/rsi/advance/cover56.py)从原始模型重建每列费用，用独立的位图搜索枚举，在叶节点核对原始成本。任意补全方案都必须在选定行上恰好选一列。搜索中断或超过工作量限制，不能证明排除成立。另行核验可行点后得到上界。最终下界只加一次目标常数。

[Lean](../../proofs/OptimizeProofs/Cover56.lean)针对任意有理价格和成本证明一般搜索判据。[证明范围](lean.md)与[差分测试](../../tests/proofs/cover56_smoke.py)列出数学结论和实现测试的边界。Rust、Python 生产代码与 Lean 的端到端等价性仍待证明。核验器保持 `kernel_formally_verified=false`。

## 试用

[示例](cover.mps)有三个成本为 1 的两两组合和三个成本为 2 的单项。每个组合取一半，连续最优值为 1.5。按目标格点取整只能得到下界 2。整数方案必须选一个组合加一个单项，或选三个单项。排除搜索证明最小成本为 3。

请先按[指南](../guide.zh-CN.md)准备 Python 环境。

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

## 复现全量评测

使用 Python 3.10.10、highspy 1.10.0、NumPy 2.2.6。先在仓库根目录按上文构建。第一条命令离线检查已发布的归档和报表。后续命令需要完整原件。若重跑旧版，另在 `beab597` 构建 v55。各次计时会有波动。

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

进一步阅读 · [Agentic MIP Solvers, One Upgrade Later](https://optinagi.blog/posts/agentic-mip-solvers-one-upgrade-later/)。这篇文章启发了精确覆盖实验。本文所有计分均来自本仓库的完整评测。
