# RSI 五条分领域实验路线

[English](README.md) · **简体中文** · [项目图表](../project/index.zh-CN.html#tracks) · [算法和证明](methods.zh-CN.md) · [逐题 CSV](results.csv) · [晋级 JSON](summary.json) · [证据 JSONL](evidence.jsonl) · [1,500 题扩展验证](../rsi-validation/README.zh-CN.md)

本轮实验比较解的质量和证明强度。提升最大的是有界多项式组，包含凸函数对照在内，29 道题的全局最优证明从 3 道增至 22 道。单看新增的 9 道 MINLPLib 和 CUTEst 题，全局最优证明从 1 道增至 **3 道**。这 9 道题现在均有可核验的可行解与全局界，部分界仍很松。

**截至 2026-12-14**，[Python 实验程序](../../tools/rsi/tracks.py)与 Rust 命令行产品及发布验收相互独立。211 个评测条目中训练集 104 个，留出集 107 个，包含重复种子、教学示例、合成模型和开发用题。两种黑盒候选共用一套随机基线，总计 263 条对照。同一台机器上两次完整运行的 CSV 完全一致，这里发布第二次的记录。开发过程中已查看过这批题，估计泛化能力还需要另取未使用的测试集。

## 实验结果

| 路线 | 条目 | 证明或数值结果 | 训练集 / 留出集改进数 | 实验室决定 |
| --- | ---: | --- | --- | --- |
| LP 与 MILP | 35 | 最优证明 28 → 29。两种方法均证明 2 道不可行，均未找到 FLUGPL 的可行点。 | 2 / 2 | 保留新候选 |
| 凸二次规划 | 18 | 最优证明 17 → 18。11 道公开 QP 两边均证明最优。 | 0 / 1 | 沿用 v4。唯一增益来自留出集的 8 变量合成题。 |
| 有界多项式 | 29 | 可行点 28 → 29。最优证明 3 → 22。其余 7 道的认证间隙大于零。 | 11 / 15 | 保留新候选 |
| 组合优化 | 77 | 25 道背包、指派与旅行商，加上 52 道调度题，分别采用下文中的基线。 | 21 / 14，另有 6 / 8 道新增覆盖 | 保留新候选 |
| 黑盒优化 | 52 | 对角 CMA-ES 优于均匀采样 48 次，差分进化优于均匀采样 45 次。 | CMA 25 / 23，DE 22 / 23 | 保留对角 CMA-ES |

### 具体变化

- **非凸搜索**在 HS71 上找到了精确满足球面等式的有理点。目标值约 17.01401729，下界仅为 4。HS18 的目标值与下界相差不到 0.000000014。`st_e01` 的上下界在 −20/3 处重合。这批连续模型只覆盖 [MINLPLib](https://minlplib.org/) 与 [CUTEst](https://github.com/ralna/SIF) 的小型多项式子集。通用混合整数非线性优化仍待实现。
- **离散组合**在 v4 可接受的 11 道题上，最优证明从 10 道增至 11 道。14 道更大规模的题全部得到可核验解，其中 8 道证明最优。OR-Library 的 `assign100` 在 305 处闭合。TSPLIB 的 `gr17` 和 `fri26` 达到公开值 2,085 和 937，但本地核验的下界只有 1,652 和 833，两题均未自行证明最优。
- **资源受限项目调度**以编号顺序构造的一份串行日程为基线。新方法构造 64 份日程，含基线。在 PSPLIB J30 全部 48 个参数组各取第 1 题，30 道工期缩短，18 道持平。命中公开最优值从 16 道增至 30 道，独立下界闭合从 16 道增至 23 道。另有 4 道合成题。这项收益使用了额外的搜索预算。相同构造次数的比较见下方。
- **黑盒优化**每种方法都调用目标函数 100 × 维度次。对角 CMA-ES 在 36 次本地试验中全胜，在真实 COCO/BBOB 子集上赢了 12/16。差分进化在两组分别赢了 33 次和 12 次。BBOB 仅取 4 个函数，各 1 个实例、2 个维度和 2 个种子。胜负只比较最终数值，不提供全局最优保证。详见[算法、数据来源与核验方法](methods.zh-CN.md)。

### 补充对照 · 双方各构造 64 份日程

[相同构造次数实验](schedule.csv)复用全部 48 道 J30 题。双方都先生成同一份串行日程，然后一方独立随机生成 63 个拓扑顺序，另一方进行大邻域搜索（LNS）。双方共用相同的种子和日程构造程序，控制的是日程数量，CPU 时间仍可能不同。

LNS 对随机重启取得 **18 胜、26 平、4 负**。按胜、平、负排序，训练集为 11/10/3，留出集为 7/16/1。发生回退的是 `j3014_1`、`j3021_1`、`j3025_1` 和 `j3045_1`。上表的晋级决定只适用于原来的串行基线。对照随机重启时，LNS 未达到零回退门槛。

[约束传播核验](../../tools/rsi/schedule_propagation.py)收紧了 21 道题的下界。保持已找到的日程不变，随机重启的最优证明从 19 道增至 24 道，LNS 从 23 道增至 30 道。[回放程序](../../tools/rsi/schedule_audit.py)重新运行两种搜索，分别核验日程后才与参考值对照。补充实验的 48 对结果复用原题，不增加独立样本数。

### 线性与凸优化

[线性候选](../../tools/rsi/track_linear.py)从目标方向最有利的盒顶点启动对偶单纯形，去除冗余行，最多换基 2,048 次。若一行只涉及整数变量，先清分母，再把右端向下取到系数最大公因数的倍数。这个割使 17 变量的奇数容量题取得了最优证明。若松弛解含分数整数变量，则在同一候选计时内重新调用冻结的 v4。若得到 v4 最优证明，交给冻结检查器验证。否则在原模型上核验可行点，并重新计算松弛界。P0033、STEIN27 和 MARKSHARE1 的解值未变，新增了全局界。[MPS 输入与参考容差](../../tools/rsi/public_benchmarks.py)覆盖 3 道 Netlib 和 4 道 MIPLIB 3 题。

统一写成最小化问题。对于 `Ax ≤ b` 和 `y ≥ 0`，在收紧后的变量盒上，`c·x + y·(Ax−b)` 的最小值是可行目标的下界。若单独最小化 `y·(Ax−b)` 后仍严格大于零，则约束与变量盒矛盾。核验使用有理数，最大化问题先对费用取负。

[凸二次候选](../../tools/rsi/track_convex.py)先用浮点原始对偶内点法预测活跃集顺序，再以有理数解 KKT 方程，检查半正定性、原始可行性、乘子符号、驻点与互补条件。[Maros–Mészáros 子集](https://github.com/qpsolvers/maros_meszaros_qpbenchmark)使用 11 个固定版本的 MAT 转换文件。双方都用 `xᵀPx/2 + qᵀx`，加上 CSV 中的 `objective_offset` 可恢复原目标值。双方严格保留文件中出现的 ±10²⁰ 有限边界，仅数值预测阶段可能省略。不据此推断无界模型的表现。

## 晋级规则

1. [回归检查](../../tools/rsi/track_control.py)先核对 v4 构建和源码清单，用冻结的 Rust 检查器与 Dantzig 规则重跑原 45 道题。它们也各自在 211 个条目中出现一次。新方法在这 45 题上有 8 道改进、36 道持平、1 道双方均无解答。旧基线与存档不一致会中止实验。
2. 各求解器以独立进程启动，限时 10 秒，重复两次并反转顺序。核验结果与候选证据均须一致。验证时间单独计算。无效证明或相互矛盾的界会中止实验。新证据由 Python 验证器复算，部分算术与搜索共用，尚未经过形式化验证。产品命令行无法直接导入这些证据。
3. [质量规则](../../tools/rsi/track_policy.py)按每道题的原始方向比较。新增可行点、改善解值或收紧界都可记为改进。界变松、丢失证明或解值变差都会阻止该路线晋级。超过旧版大小上限的题单独记为新增覆盖。训练集至少要有一项改进或新增覆盖，两个集合均不得回退。其他路线的提升无法抵消回退。
4. 黑盒试验在两个集合都必须赢得过半，且每个函数族的胜场至少与负场相同。先按训练集胜场从合格方法中选出候选，再审查留出集。其余方法的成绩保留供诊断。如果选中的方法未通过留出集，沿用基线。
5. 晋级仅决定实验室保留哪种方法。本轮不作速度排名，也没有证据表明已达到商业软件水平。与 COPT、HiGHS 的同机比较见[另一套 MPS 对照](../scaling/commercial/README.zh-CN.md)。

## 在仓库根目录复现

离线审计只需 Python 标准库，核对固定输入和输出摘要、晋级决定、45 道归档基线结果及 CSV。它不能单独证明搜索实际执行过。

```sh
python3 tools/rsi/tracks.py audit
python3 -m unittest discover -s tests/rsi -p 'rsi_track*.py'
```

记录环境为 macOS ARM64、Python 3.10.10 和下列包版本。重新构建需要稳定版 Rust 工具链、Git 和兼容版本的 Python。全新仓库首次编译、下载数据需要联网。请选择尚未使用的构建与输出目录。

```sh
python3 -m venv artifacts/rsi/tracks-env
. artifacts/rsi/tracks-env/bin/activate
python3 -m pip install numpy==2.2.6 scipy==1.15.3 coco-experiment==2.8.2
python3 tools/rsi/tracks.py fetch
cargo fetch --locked
build=artifacts/rsi/tracks-v4
python3 tools/rsi/build_search.py --version v4 --with-defaults --output "$build"
python3 tools/rsi/tracks.py audit --replay --build "$build"
python3 tools/rsi/schedule_audit.py --check
python3 tools/rsi/tracks.py run --build "$build" --output artifacts/rsi/tracks-new
diff -u docs/rsi-tracks/results.csv artifacts/rsi/tracks-new/results.csv
```

`fetch` 检查固定数据的哈希。完整回放会重建模型、复跑 v4、核验存档候选证据，并按预算重新执行调度与黑盒方法。`run` 重新执行全部搜索。不同平台的浮点搜索路径和末位可能有差异，复用结果前应核对差异。CSV 中的分数字符串建议用文本模式导入表格。

单题可将下方 `nonconvex` 换成 `linear`、`convex`、`combinatorial`、`schedule` 或 `blackbox`。如果整数松弛解含分数而需要调用 v4，请在两个命令上都指定 `--build "$build"`。黑盒可选择 `--method random`、`--method de` 或 `--method cma`，调度可选择 `serial` 或 `lns`。返回 `null` 表示搜索没有给出见证。

```sh
python3 tools/rsi/tracks.py solve nonconvex examples/nonconvex.json > artifacts/rsi/poly-evidence.json
python3 tools/rsi/tracks.py verify nonconvex examples/nonconvex.json artifacts/rsi/poly-evidence.json
```
