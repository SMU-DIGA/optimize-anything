# 求解器实验与候选验收

[English](rsi.en.md) · **简体中文** · [项目介绍](../README.zh-CN.md) · [命令行指南](guide.zh-CN.md) · [开发计划](plan.zh-CN.md)

我们用递归自我改进（RSI）研发和测试线性规划、整数规划、凸优化、非凸优化、组合优化和黑盒优化算法。评审每项改动时，我们关心三个问题。能否找到更好的可行解？能否证明更紧的界？获得这些证据需要多少时间？

实验程序先测基线，再在训练集上比较候选，独立核验证据，最后用留出题对比胜出的候选和基线，并保存记录供复查。正常求解不会启动实验、调用编码代理或动态加载候选。

**[RSI 全量终评标准](benchmarks/final/README.zh-CN.md)** · 12 个赛道、20 组基准、15,885 道题。开发时可以抽样，最终汇报必须跑完对应赛道，超时和不支持的题一并计入。早期抽样结果只用于开发诊断。

**[RSI v61 · 整数装箱与稀疏混合整数规划](rsi-v61/README.zh-CN.md)** · 按[服务器协议](benchmarks/server/README.zh-CN.md)在 MIPLIB 全部 240 题上以 v57 为基线通过验收，每次限时 30 秒，各跑三次。经核验的可行解从 110 题增至 128 题，有限下界从 172 题增至 205 题，最优证明从 14 题增至 20 题，没有失去任何结论。HiGHS 依次为 159、203 和 32 题。

**[RSI v60 · 线性规划](rsi-v60/README.zh-CN.md)** · Netlib 全部 98 题中，30 秒内两次均证明最优的题数从 93 增至 96。新增 `pilot`、`qap12` 和 `qap15`。另两题的可证差距均低于 0.000001%。两次都在 1 秒内完成证明的题数从 78 增至 84。

**[RSI v59 · 线性规划](rsi-v59/README.zh-CN.md)** · Netlib 全部 98 题两次都有可核验的方案和下界。30 秒档的精确最优证明从 v57 的 91 题增至 93 题，96 题的可证差距在 1% 以内。1 秒内两次都完成证明的题数从 83 降至 78。

**[RSI v57 · 在混合整数规划中识别匹配结构](rsi-v57/README.zh-CN.md)** · MIPLIB 全量 240 题中，两次都有可行解的题数从 v56 打包复测的 95 增至 104，证明最优从 13 增至 14。同轮 HiGHS 分别为 124 和 19 题。

**[RSI v56 · MIPLIB 全量 240 题](rsi-v56/README.zh-CN.md)** · 默认 CLI 两次均有可行解的题数从 72 增至 96，证明最优从 8 增至 13。独立运行的 HiGHS 同轮为 124 和 18。每次限时 10 秒。新增的 5 个最优证明中有 4 个依赖精确覆盖排除。

**[RSI v55 · 多维背包分组剪枝](rsi-v55/README.zh-CN.md)** · 在 12 道新的十资源背包题上，开启 `--adaptive` 后，v55 与 v54 收益相同，证明最优从 0 道增至 12 道，中位耗时从 7.84 秒降至 0.78 秒。HiGHS 在相同墙钟限制下报告 1 道数值最优，给足 10 秒内部求解时间后为 3 道。另测 6 道 250 变量题，三者均未证明最优。默认仍为 v43。

**[RSI v54 · 多维背包的精确收益上界](rsi-v54/README.zh-CN.md)** · 新增 12 道背包题，每题 100 个二元变量，单次限时 10 秒。v54 的 `--adaptive` 证明 6 道最优，HiGHS 报告 4 道数值最优。方案收益 3 胜 9 平，v54 未证明 10 种资源的 6 题最优。此结果仅覆盖多维背包，默认仍为 v43。

**[RSI v44–v53 · 自适应搜索](rsi-v53/README.zh-CN.md)** · 25 道新增 OR-Library 题上，默认 v43 和可选的 `--adaptive` 均证明 19 道最优，HiGHS 报告 22 道数值最优。v53 只收紧了两道背包题的下界，20 道 MIPLIB 旧题上仍未证明最优，保留 v43 为默认。

**[RSI v43 · 可核验的多层分支切割](rsi-v43/README.zh-CN.md)** · 16 道 OR-Library 公开题均达到参考值，精确证明最优从 1 道增至 15 道，HiGHS 报告 16 道最优。另测 20 道 MIPLIB 旧题，5 道下界提高，仍未证明最优。符合条件的 MPS 模型默认启用，可用 `--no-tree` 跳过。

**[RSI v42 · 可核验的流量下界](rsi-v42/README.zh-CN.md)** · 默认 CLI 在 20 道新合成题中收紧 14 道下界，方案成本不变。差距中位数从 9.02% 降至 3.33%。OA 证明 1 题最优，HiGHS 报告 20 题最优。另有 2 道 MIPLIB 旧题成本上升。 下一步研究多种货物共用运力时的下界与固定预算下的搜索稳定性。

**[RSI v41 · 联合调整开关和用量](rsi-v41/README.zh-CN.md)** · 可用 `--joint` 试跑配料示例。20 道新题中，19 题成本与 HiGHS 持平，只有 1 题能自行保证差距不超过 1%。新搜索未能在新题上降低成本。

**[RSI v40 · 从首个方案到可证明的解](rsi-v40/README.zh-CN.md)** · 旧题中稳定有解从 18/38 升至 22/38，新合成题仍为 19/20。

**[RSI v24–v38 · 稀疏 MPS](rsi-v38/README.zh-CN.md)** · 本次重点是精确证明。在 38 道 COPT 同题上，新增库存、分配和网络下界，以及两类不可行证书。另从原有 64 题之外按规模筛出 31 道 MIPLIB 题，单独检验命令行在更大模型上的表现。

## 命令行集成

### 选取 v6–v23 中的部分方法合入 Release 构建

我们校验了 macOS arm64 安装包的哈希值，将它装到临时目录，再与已集成 v1–v5 的 `811530c` 版 CLI 对照。两版都使用默认预算。这次用已知题做回归验证，各轮实验的成绩仍单独保留。

| 题组 | 原 CLI | 安装包中的 CLI |
| --- | ---: | ---: |
| 生成的有界稀疏 LP，证明最优 | 12/30 | 30/30 |
| 生成的混合整数规划，证明最优 | 40/80 | 80/80 |
| 生成的背包题，证明最优 | 205/240 | 218/240 |
| TSPLIB 旅行商，达到参考值 / 证明最优 | 超出输入上限 | 40 题中 33 / 15 |
| XML100 车辆路径，达到参考值 / 证明最优 | 未支持 | 54 题中 21 / 0 |

[线性、整数和路线逐题数据](rsi-history/native-release.csv)覆盖 v9 中具有有限界的稀疏题、v7 的 60 道整数题、v8 额外的 20 道装填题，以及 94 道公开路线题。其中 31 道整数题的目标值有改善。40 道 TSPLIB 和 48 道 XML100 的路线成本距参考值不超过 1%。达到参考值本身不能证明最优。原生版证明了 15 道旅行商题最优，[v21 实验版](rsi-v21/README.zh-CN.md)为 36 道。XML100 的已认证差距除以路线成本后取中位数，原生版为 11.55%，[v23 实验版](rsi-v23/README.zh-CN.md)为 5.97%。两者的实现和预算各有差异。

[综合题与背包对照](rsi-history/native-controls.csv)对两版均用当前的 `oa-check-all` 复验。两版在 240 道背包题上都达到独立动态规划给出的最优值，新版对尚未证明最优的 22 道题均给出了已认证的误差上限。45 道综合题中，MARKSHARE1 从 104 降至 35，FLUGPL 首次得到经核验的可行解，目标值为 1,201,500。每题交替运行 6 对，逐题耗时中位数之和从 1.300 秒升至 1.410 秒，增量主要来自 MARKSHARE1。计时包含命令启动和内部核验，外部复验另计。其余题组每个支持该题的版本各跑一次。

| 轮次 | 移植到 Rust 的方法 |
| --- | --- |
| v6、v9、v15–v16 | 触及精确算术上限时以浮点运算选基，处理变量平移和固定列，用有理数拟合或稀疏精确消元恢复原始解及对偶解，在原模型上核验。整数规划根节点的连续松弛可在原枢轴预算内重试。 |
| v7–v8、v10 | 用交换、翻转、残差搜索和装填后缀表改善可行点。单独核验符合条件的残差和装填问题，在预算内排除所有更优解时才能证明最优。 |
| v11–v14、v17–v19 | 用行价格、奇偶约束和目标格点恢复全局界。按模型结构尝试低冲突选择、部分固定、松弛重优化、可行性泵和邻域搜索。 |
| v20–v21 | 对称旅行商采用多起点和换边搜索。按边分支，在两个分支上复验 Held–Karp 1 树下界。完整分支切割求解器仍保留在实验版中。 |
| v22–v23 | 用惩罚搜索改善有容量限制的车辆路径，核验载重流价格与取整容量割。原生版自行选取价格，无需外部 LP 求解器。 |

参见[输入上限与核验规则](optimization-guarantees.md)。复测需源码仓库中包含 `811530c`，并使用 Cargo 默认构建目录。已缓存的题组可省略下载步骤，XML100 解压需 `bsdtar`。

```sh
base=$(mktemp -d)
git archive 811530c | tar -x -C "$base"
(cd "$base" && cargo build --locked --release -p optimize-cli --bins)
cargo build --locked --release -p optimize-cli -p solver-lab --bins
python3 tools/rsi/public_benchmarks.py --fetch
python3 -S tools/rsi/tsp20/panel.py --fetch
python3 -S -m tools.rsi.cvrp22.panel --fetch
python3 -S tools/rsi/release_check.py --before "$base/target/release/oa" \
  --binary target/release/oa --output "$base/native-release.csv"
python3 -S tools/rsi/cli_check.py --before "$base/target/release/oa" \
  --after target/release/oa --checker target/release/oa-check-all \
  --output "$base/native-controls.csv"
```

### 历史对照 · 在 `811530c` 中集成 v1–v5

这一阶段，`oa solve` 采用了前五轮的 Rust 搜索算法。当时的改动加快了精确单纯形枢轴运算，在整数节点间复用线性松弛，并在整数与有界多项式搜索中尝试更多可行点。[符合条件的背包模型](../crates/solver-mip/README.zh-CN.md)由动态规划提出物品组合，分数背包松弛提供节点界。当时只有证明树通过独立核验，才能确认最优。这次早期集成保留了原有的输入上限、默认预算和证书格式。

[逐题数据](rsi-history/cli-v5.csv)来自同一台 Mac 上的合入前版本 `f4f2add` 与集成版。两版均使用合入前的 `oa-check-all` 独立复验。计时包括命令启动、求解及内部核验，外部复验另计。

| 题组 | 合入前 | 集成版 |
| --- | ---: | ---: |
| 45 道综合题，获得精确结论 | 36 | 36 |
| 45 道综合题，各版交替运行 6 次，逐题耗时中位数之和 | 3.035 秒 | 1.403 秒 |
| 240 道生成的背包题，达到独立动态规划参考值 | 210 | 240 |
| 同一组背包题，证明最优 | 183 | 205 |

综合题有 4 个可行解改善。STEIN27 从 19 降至 18，Rosenbrock、Beale 和 Booth 均降至 0。这 4 题仍只证明了可行性。当时 FLUGPL 仍无结论。其余 40 题的证明等级和目标值均保持不变。背包题包含 60 道回归题和 [v5 的 180 道新题](rsi-v5/README.zh-CN.md)，两版分别跑一次。集成版仍有 35 题只证明了可行性。这是已知题上的本机集成验证，原先多次构建的实验单独计分。

[历史实验构建程序](../tools/rsi/build_search.py)在临时源码副本中依次撤回集成改动和五个原始补丁，核对基线哈希后再按指定轮次重建。历史表格中的“产品版”指各次实验当时使用的 CLI。

## 同时评估解质量与耗时

**同样的时间，能解出多少题？** 用完整题集统计通过核验的可行解和证明。[98 道 Netlib 题](benchmarks/deadlines.zh-CN.svg)中，100 毫秒内 v6 和 v9 各证明 11 题最优，1 秒内分别是 25 和 42 题。这里从历史记录回看，每题取两次中较慢的一次，两份证明都要通过独立核验。外部核验另计。

**同样的证明要求，哪版更快？** 这次复测中，两版都证明最优的 27 道 LP 上，求解中位耗时为 v6 的 104.8 毫秒和 v9 的 104.7 毫秒。其中 9 道新题从 181.4 增至 204.5 毫秒。这轮主要扩大了覆盖面。

[逐轮报告](rsi.html#round-times)和[计时表](rsi-history/quality-time.csv)另用历轮每题四次的数据。第 5 至 10 轮中，`proved` 是全组的精确最优证明数。`common` 是两版每次都证明最优的共同题数，只用这些题对比耗时。[同场求解器对照](rsi.html#peer-times)要求所有求解器每次都交出通过核验的可行解，同行最优状态取自数值报告。仅凭运行结束时间，无法推断谁先达到同样的目标值或差距。

- **同一次运行内**先加求解和外部核验时间。统计记录中的进程耗时，第 6 轮起核验还有可行点检查和相应的证据处理。未计时的准备与调度不计入合计。
- 每题先取四次的中位数，再跨题取中位数和按最近秩计算的 P90。不足十题时 P90 为最慢一题的中位耗时。历史全组统计与前四轮固定题集的总耗时沿用原口径。
- 后续对照在筛选前固定时限、容差、种子和目标。分别记录首次获得可行解、达到指定差距、给出证明和独立核验通过的时刻。未达标题保留在分母内，部分进展单列。启发式算法要区分与参考值的距离和可证明的差距。

**怎样定每轮的目标。** [提议程序](../tools/rsi/agent_propose.py)现在面向整组题选择瓶颈，将互补改动合在一轮，事前给出指标、预期改进幅度和须稳定改善的题数。[第 22、23 轮协议](rsi-v23/protocol.json)在回归组与留出组分别验收幅度和覆盖面。下文的早期 Rust 实验入口和发布检查沿用各自原有门槛。

## 各轮改进与分领域证据

**[第 22、23 轮 · 车辆路径](rsi-v23/README.zh-CN.md)** · 在 100 道 X 回归题和 54 道 XML100 留出题上，v22 把参考偏差中位数分别降至 **1.14%** 和 **0.40%**。v23 保持路线不变，缩小了可证明差距，中位数在 X 组为 18.77% → 7.03%，在 XML100 组为 26.14% → 5.97%。154 道题中，81 道距参考值不超过 1%，2 道可证明差距不超过 1%，0 道独立证明最优。[质量与耗时](rsi-v23/curves.zh-CN.svg) · [PyVRP 对照](rsi-v23/peers.csv) · [逐题结果](rsi-v23/results.csv)。

**[第 20、21 轮 · 旅行商的路线与最优证明](rsi-v21/README.zh-CN.md)** · 在 40 道 TSPLIB 对称旅行商题上，达到公开最优值的题数从 7 道增至 31 道，再到 **39 道**。独立证明最优的从 0 道增至 7 道，再到 **36 道**，其中 28 道来自 32 道留出题。累计耗时中位数为 134、682、825 毫秒。[150 城路线对比](rsi-v21/tours.zh-CN.svg) · [证明和耗时](rsi-v21/curves.zh-CN.svg) · [逐题结果](rsi-v21/results.csv)。

**[第 17 至 19 轮 · 整数规划的下界和可行解](rsi-v19/README.zh-CN.md)** · 16 道留出题中有 **13 道**连续三次改善。同一批 64 道 MIPLIB 题上，从 v14 到 v19，有解的题从 45 道增至 47 道，距参考最优值 1% 以内的从 10 道增至 13 道，证明最优的从 1 道增至 2 道。累计耗时中位数从 1.295 秒增至 1.990 秒。[质量与耗时](rsi-v19/curves.zh-CN.svg) · [逐题结果](rsi-v19/results.csv)。

**[第 15、16 轮 · 稀疏线性规划](rsi-v16/README.zh-CN.md)** · v15 新增 4 份 Netlib 最优证明，另有 38 份只能沿用旧归档。v16 在 98 道回归题中重新证明了 **86 道**，保住 v9 的全部 50 份证明，81 道两次都在 1 秒内完成。[限时成绩](rsi-v16/curves.zh-CN.svg) · [逐题结果](rsi-v16/results.csv)。

**[第 13、14 轮 · 改善整数解](rsi-v14/README.zh-CN.md)** · 同一批 21 道已有可行解的回归题上，与参考最优值的偏差中位数从 21.8% 降至 4.24%，再降至 2.00%。9 道留出题中有 5 道改善，均未进入参考值的 1% 以内。全部 42 题的累计耗时中位数从 435 增至 842 毫秒，仍只证明 1 题最优。[逐题结果](rsi-v14/results.csv) · [质量和耗时](rsi-v14/curves.zh-CN.svg)。

**[第 11、12 轮 · MIPLIB](rsi-v12/README.zh-CN.md)** · 28 道公开题中，v11 将有下界的题数从 6 提高到 28，v12 将有可行解的题数从 6 提高到 21。仍只证明了 1 题最优。11 道留出题上找到的 6 个解均未达到参考最优值，含失败的耗时中位数从 96 增至 408 毫秒。[分规模曲线](rsi-v12/curves.zh-CN.svg) · [成本与参考值](rsi-v12/reference.csv)。

**[公开基准复测](benchmarks/README.zh-CN.md)** · 先固定题库与协议，再重跑历史版本。新增 71 道 Netlib 上，v6 到 v9 的最优证明从 9 道增至 23 道。7 道进入计时的 MIPLIB 新题，两版都没有通过核验的解。[全部 578 个条目](benchmarks/results.csv)保留了超限题。后续比较以公开题为主要依据，自生成测试单独报告。

**[第 10 轮 · 混合整数搜索](rsi-v10/README.zh-CN.md)** 改善了 4 个公开题的可行解和 3 个下界，仍有 5 题未证明最优。主测试两版均为 20/20，未达到新增 4 份证明的目标。可[比较 6 道公开题](rsi.html#round-10)、[查看单独计分的压力补测](rsi-v10/stress/results.csv)或[用 Lean 复验一棵分支树](rsi-v10/example.lean)。

**[第 9 轮 · 含显式变量界的线性规划](rsi-v9/README.zh-CN.md)** 与上一版 LP 算法 v6 对比，新题上的最优证明从 12/60 提高到 60/60，Netlib 旧题从 18/27 提高到 27/27。可[对比求解耗时](rsi.html#round-9)、[查看 912 次运行](rsi-v9/trials.jsonl.gz)或[用 Lean 复验](rsi-v9/example.lean)。

**[第 8 轮 · 整数装填](rsi-v8/README.zh-CN.md)** 在 20 道新题上多证明了 11 题最优，新增证明中 10 题的利润与 v7 相同。可[检查剪枝定理](project/PackingV8.lean)或[查看 448 次运行](rsi-v8/trials.jsonl.gz)。

**[第 7 轮 · 整数规划](rsi-v7/README.zh-CN.md)** 测试 6 道 MIPLIB 2017 和 60 道合成题。v7 在公开题上证明了 1 道最优，合成题上证明了 46 道。可[对比目标值和下界](rsi.html#round-7)，或[独立验证一个非零差距](rsi-v7/example.lean)。

**[第 6 轮 · 连续 LP](rsi-v6/README.zh-CN.md)** 在 27 道 Netlib 题上将证明最优的题数从 4 增至 18。单看新增 17 题，v5 为 0 题，v6 为 8 题。查看[与 COPT 和 HiGHS 的同机对照](rsi.html#round-6)、[976 次记录](rsi-v6/trials.jsonl.gz)或用 Lean [复验 LP 证书](rsi-v6/example.lean)。

**[第 5 轮 · 0–1 背包](rsi-v5/README.zh-CN.md)** 单独统计 180 道合成新题上的证明覆盖率，与前四轮计时的 45 道题分开报告。36 道 64 变量新题中，证明最优的题数从 17 增至 23。可查看[规模曲线](rsi.html#round-5)或用 Lean [复验一道题](rsi-v5/example.lean)。

**[1,500 个新问题的扩展验证](rsi-validation/README.zh-CN.md)** 区分规模、证明质量和退步案例。[查看全部 14 张规模与预算曲线图](rsi-validation/curves.zh-CN.svg)。

**早期分领域实验。** [五条求解路线](rsi-tracks/README.zh-CN.md)分别比较可行解、全局界和最优证明。211 个条目包括原 45 道回归题。黑盒方法使用相同函数调用预算。查看[图表](rsi.html#tracks)与[逐题数据](rsi-tracks/results.csv)。

组合优化实验覆盖[旅行商、指派和背包](rsi-tracks/README.zh-CN.md)、[项目调度](rsi-validation/README.zh-CN.md)与[车辆路径](benchmarks/cvrp/README.zh-CN.md)。对启发式算法返回的方案，我们核验可行性和目标值。[与参考值的差距](benchmarks/cvrp/results.csv)能衡量实验进展。即使最优值未知，经过核验的界也能说明最多还有多少改进空间。

[运行小型实验](#内部研发运行一次小规模实验) · [公开基准](#公开基准) · [第四轮实测](#第四轮精确乘加与整数可行解恢复) · [第三轮实测](#第三轮整数松弛复用与初解搜索) · [正确性门槛](#正确性门槛) · [发布验收](#内部发布清单与独立-ci-验收) · [离线回归](#回归验证)

[RSI 逐轮实验报告（独立 HTML）](rsi.html) 汇总了混合集的前置尝试、前四轮候选的对照和重建结果、第五轮的最优性验证，以及默认参数的三方实测和交替复测。可在浏览器中离线打开，切换分组并检查单题对总耗时的影响。附录另列 [12 次早期试验的汇总](rsi-history/rsi-pilots.csv)，其题集和重复次数不同。

在仓库根目录运行 `python3 tools/rsi/html_report.py` 和 `python3 tools/rsi/html_report_en.py`，可用已保存的 CSV、平方和证书和[报告模板](../tools/rsi/reports/report_template.html)离线重建。加上 `--check` 可核对逐题中位数、公开参考误差、平方和证明和已生成的 HTML。该命令不会重跑求解器。

[实验程序](../tools/rsi/run.py)支持手动指定候选、用 `--agent codex` 显式启用编码代理，或用 `--proposer` 接入自己的候选生成程序。普通用户无需选择算法、编译候选或管理验收密钥。[正式发布](releasing.md)仍需维护者审阅并集成代码。

**算法证明与逐题证书分开记录。** 每份提案需说明对所有允许输入成立的不变量、终止理由及尚待证明的条件。 常规 RSI 实验使用独立 Rust 检查器，默认关闭 `--require-lean`。JSON 解码、模型转换和 Rust 核验器仍缺少端到端证明，详见[形式化验证的范围](formal-verification.md)。

早期实验中，agent 实现了 `oa-solver-lab` 的 Dantzig pivot 候选，与现有 Bland 规则进行比较。内置 `tools/rsi/propose.py` 只负责提出这个已有的策略候选、读取反馈并在候选耗尽后停止；它是确定性的策略搜索示例，**不会调用 LLM**。实际调用 Codex 编辑 Rust 的适配器是 `tools/rsi/agent_propose.py`，需要开发者显式启用。产品在 64 变量、128 行以内默认用 Bland。更大的连续 LP 默认用稀疏修正单纯形法和 Dantzig，必要时退回 Bland。二次、多项式及组合问题由统一入口自动分派。候选设计与防循环回退见 [solver-core](../crates/solver-core/README.md)。

## 内部研发：运行一次小规模实验

请准备稳定版 Rust 工具链、Git 和 Python 3.11 或更新版本。首次构建需要获取 Cargo 依赖。以下命令在仓库根目录执行，用一轮、每组 3 个实例检查流程，无需 Lean 或 Codex 账户。

```sh
cargo build --locked --release -j1 -p solver-lab --bins
python3 tools/rsi/run.py --output artifacts/rsi/my-first-run
```

默认仅一轮、每组 3 个实例、每实例 1 次，适合先检查流程，不能据此判断稳定性能，也不能通过发布门槛。完整内置语料每组 16 个实例，覆盖 `linear_program`、`mixed_integer_linear`、`convex_quadratic`、`bounded_polynomial`、`combinatorial`。可用 `--cases-per-split 16 --repeats 5` 测量全部内置实例。每次实验使用一个新的输出目录。结果在 `report.json`，保留的候选及可复现命令在 `champion.json`。本机原生可执行文件会被复制到该实验的 `executables/` 目录。报告可能含绝对路径、模型数据、源码或日志，分享前请先检查。

默认检查器为开发包中的 `oa-check-all`，可核验旧 LP/MIP 包及 `schema_version: 3` 的原始问题证据包。旧 `oa-check` 继续服务旧 LP/MIP 协议；它不能用来验收扩展问题。实验参数中的 Bland/Dantzig 只控制 LP 候选，其他问题仍走各自的内置求解路径。

候选命令使用 JSON 参数数组，不通过 shell：

```sh
python3 tools/rsi/run.py \
  --baseline '["/absolute/path/oa-solver-lab", "--rule", "bland"]' \
  --candidate '["/absolute/path/oa-solver-lab", "--rule", "dantzig"]' \
  --checker /absolute/path/oa-check-all \
  --rounds 3 --repeats 7 --timeout 30 \
  --output artifacts/rsi/experiment-002
```

runner 在命令后追加 `solve MODEL.json --json`。可以多次提供 `--candidate`，或使用 `--proposer` 在每轮后提出下一个候选。每次最多 20 轮、每实例最多重复 20 次；solver/proposer 有独立超时，runner 监控其标准输出与错误输出的 8 MiB 上限，并在超时后终止作业进程组。Lean 仅在显式启用时运行，也有独立超时。

RSI 运行器对命令和子进程输出的 JSON 统一限制嵌套深度。对象和数组合计最多 127 层，根容器算第 1 层。字符串中的括号不计入深度。证书通过节点编号表示分支，搜索深度不受此限制。

## 公开基准

新一轮比较先看[公开评测协议与使用记录](benchmarks/README.zh-CN.md)。下面的小题组用于重现早期开发流程。所有已经计时的题今后都归入回归组。

`--corpus public` 使用固定的 7 题训练集和 6 题留出集。`--corpus combined` 加入全部 32 道内置题，合计 23 题训练、22 题留出。这两个模式都禁止用 `--cases-per-split` 截短。`--corpus builtin` 保留原来的离线默认行为。

| 来源 | 训练 | 留出 |
| --- | --- | --- |
| [Netlib LP](https://netlib.org/lp/data/readme) | SC50A、SC50B | AFIRO |
| [MIPLIB 3.0](https://miplib2010.zib.de/miplib3/miplib3.html) | P0033、STEIN27 | FLUGPL、[MARKSHARE1](https://miplib.zib.de/instance_details_markshare1.html) |
| [SFU 测试函数库](https://www.sfu.ca/~ssurjano/optimization.html) | Matyas、Rosenbrock（二维）、Beale | Booth、Three-Hump Camel、Goldstein–Price |

这套冻结子集沿用原有的 64 变量、128 条显式约束范围，不能代表全库成绩。产品和实验注册现允许连续 LP 达到 1,024 变量、2,048 条约束，含整数的线性模型仍限 64 变量、128 行。文件和实验输出另受字节上限约束。[连续 LP 扩展评测](scaling/expanded/README.md)单独报告新版结果，不混入原有 45 题的 RSI 曲线。共享规范化和核验逻辑的变动属于独立架构开发，常规 RSI 候选仍不能修改核验器、评测器或参考答案。

[AIR03](https://miplib.zib.de/instance_details_air03.html) 有 10,757 列，超出上限。[Branin](https://www.sfu.ca/~ssurjano/branin.html) 有余弦项，当前多项式接口无法无损表示。未对这些题截断、降维或作近似替代。若要观察规模随变量数的变化，可另看[合成实例的规模曲线](scaling/README.md)。

### 复现实验

```sh
cargo build --locked --release -j1 -p solver-lab --bins
python3 tools/rsi/public_benchmarks.py --fetch
python3 tools/rsi/run.py --corpus public --repeats 5 --output artifacts/rsi/public-001

# 在线调用已登录的 Codex。双方固定使用 Dantzig，单独测代码改动。
python3 tools/rsi/run.py --corpus combined --agent codex \
  --baseline '["target/release/oa-solver-lab","--rule","dantzig"]' \
  --rounds 1 --repeats 5 --output artifacts/rsi/combined-codex-001
```

[下载清单](../tools/rsi/public_benchmarks.py)固定了 [COIN-OR Netlib](https://github.com/coin-or-tools/Data-Netlib) 与 [MIPLIB 3.0](https://github.com/coin-or-tools/Data-miplib3) 数据仓库的提交、压缩文件 SHA-256、维度和参考值。仅 `--fetch` 会下载缺失文件。原始模型留在本机 `artifacts/rsi/sources/`，不随代码分发。离线机器也可以把已校验的缓存交给 `--benchmark-cache PATH`。缺文件、摘要不符或转换失败会终止实验。

[MPS 读取器](../tools/rsi/benchmark_mps.py)只支持这批文件需要的格式。它保留固定列、整数标记、原始行列顺序和系数，以有理数运算从原约束推导缺失的有限上界，推不出来就拒绝。约束行数不包括目标行。[SFU 函数](../tools/rsi/benchmark_functions.py)按原定义域展开，保留目标常数项。测试用另一种表达式逐点核对多项式和已知最小值。

实验开始前对规范化的数学模型、分组、来源和参考区间计算 `corpus_sha256`，并检查同一模型不能换名跨组。SC50A 和 SC50B 同属训练集。训练期间只写训练模型，所有提案结束后才生成留出目录并公开 `corpus_manifest`。公开题目及仓库文件仍可被本地程序读取。反复针对留出结果调参会污染后续评测。

### 评分与首轮实测

求解器输入不含参考答案。独立 checker 验证后，`checked_objective` 记录已核验的目标值。13 题都求最小值，`reference_error` 是 `max(0, 已核验目标值 − 公开最小值 − 舍入容差)`。Netlib 允许公告末位半个单位的舍入，其他题容差为零。MARKSHARE1 的等式右端和二元项为整数，每行另一松弛量固定为零，所以目标为整数，采用公开数值对应的 1。

与公开最小值矛盾的证书、重复运行目标值不一致、任一题的 `reference_error` 增大都会使候选失去晋级资格。`no_claim` 的目标和误差留空。零误差只表示数值吻合。证书等级相同时，单靠更接近参考值也不能绕过原有的速度门槛。

2026-12-13，Apple M2 Pro 上运行发布构建，每题 5 次。下表取混合集的 Dantzig 基线。**公开题共 4 题证明最优、8 题仅证可行、1 题无结论。** [CSV](rsi-history/rsi-public-v1.csv) 包含 45 题基线和 23 题候选训练的全部 340 次耗时。停止原因由求解器报告，证书结论由独立 checker 给出。内置题没有公开参考值，CSV 中相关列留空。

| 公开实例 | 变量 × 约束 | 已核验目标 | 公开最小值 | 证书结论 |
| --- | ---: | ---: | ---: | --- |
| SC50A | 48 × 50 | −146650/2271 | ≈ −64.575077059 | 最优 |
| SC50B | 48 × 50 | −70 | −70 | 最优 |
| AFIRO | 32 × 27 | −406659/875 | ≈ −464.75314286 | 最优 |
| P0033 | 33 × 16 | 3089 | 3089 | 可行 |
| STEIN27 | 27 × 118 | 19 | 18 | 可行 |
| FLUGPL | 18 × 18 | — | 1201500 | 节点上限，无结论 |
| MARKSHARE1 | 62 × 6 | 104 | 1 | 可行 |
| Matyas | 2 × 0 | 0 | 0 | 最优 |
| Rosenbrock | 2 × 0 | 81/16 | 0 | 可行 |
| Beale | 2 × 0 | 909/64 | 0 | 可行 |
| Booth | 2 × 0 | 261/4 | 0 | 可行 |
| Three-Hump Camel | 2 × 0 | 0 | 0 | 可行 |
| Goldstein–Price | 2 × 0 | 278 | 3 | 可行 |

另用 HiGHS 1.16.1 独立读取七个原始 MPS，核对变量类型、原有边界、目标和约束矩阵。单线程、每题 10 秒、MIP 相对和绝对 gap 设为 0 时，六题数值最优值与公开结果吻合。MARKSHARE1 在时限内只得到约 32，未独立复现最优值 1。这项浮点对照不参与证书评分。

本轮 Codex 候选让单纯形枢轴行共用一次倒数计算，遇到单位枢轴跳过归一化。训练集基线与候选均有 19/23 个精确结论，逐题耗时中位数之和从 897.021 ms 降至 865.046 ms，降低 3.56%，未达到 5% 门槛。只有基线进入留出集，得到 17/22 个精确结论。保留基线，未修改产品求解器。混合集摘要为 `c90f4518a352306a0044ad22663f0cc6d4a5f6f5a5c4a900f01e660d253d7f26`。重新调用 Codex 可能提出不同改动。

## 整数搜索与全局优化实验

2026-12-13 在同一台 Apple M2 Pro 上，用上述 45 题混合集比较原始代码和[固定候选补丁](../tools/rsi/candidates/search-v1.patch)。两次构建都通过了训练选择和留出验收。当时先保留实验候选，现已合入 CLI。这是开发者显式传入的 `--candidate`，没有扩大普通 Codex proposer 可修改的文件范围。

![两轮训练和留出耗时，以及公开题的最优性证书与目标值吻合情况](rsi-history/rsi-search-v1.png)

| 运行 | 训练集 23 题，基线 → 候选 | 训练耗时降幅 | 留出集 22 题，基线 → 候选 | 留出耗时降幅 |
| --- | ---: | ---: | ---: | ---: |
| 首次构建，每题 9 次 | 889.38 → 590.92 ms | 33.56% | 1768.34 → 1514.25 ms | 14.37% |
| 独立重建，每题 7 次 | 906.75 → 648.28 ms | 28.51% | 1894.64 → 1616.34 ms | 14.69% |

[两轮原始数据](rsi-history/rsi-search-v1.csv)记录了 1,440 次求解。`samples_seconds` 是每次的墙钟秒数，`reported_termination` 按相同顺序记录自报的停止原因。每题先取中位数，再在组内相加。两轮共用同一批题目，重建用于检查复现性。公开留出题在前一次实验中已公开，不能视为全新盲测。速度改善主要来自整数搜索。第一轮的留出多项式组从 470.7 ms 增至 486.3 ms，第二轮从 546.4 ms 降至 491.8 ms，未见稳定加速。

| 新达到参考值的题 | 分组 | 基线 → 候选 | 候选停止原因 |
| --- | --- | ---: | --- |
| STEIN27 | 训练 | 19 → 18 | LP 迭代上限 |
| Rosenbrock | 训练 | 81/16 → 0 | 节点上限 |
| Beale | 训练 | 909/64 → 0 | 算术范围上限 |
| Booth | 留出 | 261/4 → 0 | 节点上限 |

四题的证书都只能证明可行。公开题仍为 4 题证明最优、8 题仅证明可行、1 题无结论。MARKSHARE1 仍为 104，参考值 1。Goldstein–Price 仍为 278，参考值 3。FLUGPL 仍无可核验解。混合集的精确结论数量保持训练 19/23、留出 17/22，包括内置不可行题。

### 候选的改动

- 单纯形消元每行只对乘数取负一次，枢轴行共用精确倒数。连续 LP 双方均指定 Dantzig，整数节点的 LP 松弛仍用 Bland。
- 整数搜索复用节点模型，只更新上下界。舍入点先按目标和原约束筛选，进入当前最佳解前仍须通过独立可行性检查。对于单位成本的二元集合覆盖或打包，轮换起始列做贪心初解。STEIN27 从 512 个节点、19,547 次枢轴变成 265 个节点、20,000 次枢轴，触及的预算从节点数变为迭代次数。
- 多项式证明树因节点数、深度或精确算术范围受限时，在剩余的算术工作预算内最多检查 512 个有理网格点。完整证明树不受这一步影响。额外点只用于改进可行解，耗尽算术工作预算时不会再启动网格搜索。

节点、迭代、算术工作和超时上限保持不变。每次构建都先冻结原始检查器。候选通过 98 项 Rust 测试。[独立生成的回归题](../tests/rsi/rsi_search_candidate.py)含 24 个二元问题、10 个 LP 和 5 个平移平方和模型，二元题用穷举核对，LP 分别跑两种枢轴规则。49 组比较中 3 组多项式可行值改善，46 组持平，没有证书或解质量下降。

### 重建和复测

先用 `cargo build --locked -p solver-lab --bins` 准备依赖。下列脚本要求 Git、Python 和 Rust，每次指定新目录。构建阶段在源码副本中还原历史基线，离线编译并保存基线和检查器，再应用固定补丁，验收只允许三个搜索实现发生变化。`manifest.json` 记录前后源码及二进制摘要。补丁 SHA-256 为 `4c5f1fbc38350888315129e6afec125f194e9690555d7ad1c91b12195e710951`。

```sh
python3 tools/rsi/public_benchmarks.py --fetch
python3 tools/rsi/build_search.py --output artifacts/rsi/search-build
python3 tests/rsi/rsi_search_candidate.py \
  --baseline artifacts/rsi/search-build/baseline \
  --candidate artifacts/rsi/search-build/candidate \
  --checker artifacts/rsi/search-build/oa-check-all
python3 tools/rsi/run.py --corpus combined --rounds 1 --repeats 9 \
  --baseline '["artifacts/rsi/search-build/baseline","--rule","dantzig"]' \
  --candidate '["artifacts/rsi/search-build/candidate","--rule","dantzig"]' \
  --checker artifacts/rsi/search-build/oa-check-all \
  --output artifacts/rsi/search-run-01
```

在新目录重新构建，替换对应的可执行文件路径并用 `--repeats 7 --output artifacts/rsi/search-run-02` 复测。两轮都保留候选后，可用 [导出脚本](../tools/rsi/search_report.py) 重新检查报告并绘图，绘图需 Matplotlib 和中文字体。

```sh
python3 tools/rsi/search_report.py artifacts/rsi/search-run-01/report.json \
  artifacts/rsi/search-run-02/report.json --output artifacts/rsi/search-comparison
```

## 整数分支预处理与平方和证明

2026-12-13 的第二轮 RSI 以上一轮保留的 v1 为基线。两次独立构建均保留了 [v2 补丁](../tools/rsi/candidates/search-v2.patch)，没有改动生产求解器、检查器、算术实现、预算或验收门槛。首测直接使用上一轮保留的 v1 二进制和冻结检查器。复测从原始源码依次应用 v1、v2，两份候选源码与首测逐文件一致。

![v1 与 v2 的训练和留出耗时，以及原 Rust 检查器的证书类别](rsi-history/rsi-search-v2.png)

| 每个版本每题重复 | 训练集 23 题，v1 → v2 | 降幅 | 留出集 22 题，v1 → v2 | 降幅 |
| --- | ---: | ---: | ---: | ---: |
| 9 次 | 586.90 → 457.97 ms | 21.97% | 1490.35 → 1269.77 ms | 14.80% |
| 重建后 7 次 | 589.67 → 469.66 ms | 20.35% | 1509.50 → 1300.31 ms | 13.86% |

[1,440 次测量](rsi-history/rsi-search-v2.csv)使用同一台 Apple M2 Pro 和相同的 45 题。每组取逐题耗时中位数之和，不含独立复验及后续代数验算。两版逐题的 Rust 证书类别、已认证 gap 和公开题目标值保持一致。留出集曾在前轮使用，复测衡量同一批题上的可重复性。首测留出集净节省约 221 ms，其中约 205 ms 来自 MARKSHARE1，目标值仍为 104，公开最优值为 1。FLUGPL 仍无可核验解。结果不足以推出任意 MIP 的提速比例。

### 如何权衡证明和实测

先看一次剪枝能否给出有效证据，再看节点、迭代和实际时间。启发式可以帮助寻找可行解，不能凭猜测排除区域。训练阶段比较了省去重复下界、筛掉冗余约束和直接给出不可行证书。单独在 MIP 层提前检查矛盾，对训练集整体帮助很小。最终方案在松弛问题上一次计算约束两端的界，同时处理冗余与矛盾。与只筛冗余的试验相比，P0033 少了 156 次枢轴，但这一步单独未显示稳定的时间收益。保留它的依据是能直接给出可复验的矛盾证书，整个候选也通过了原有速度门槛。

连续 LP 若也在开始前直接判矛盾，会跳过已有取消测试等待的第一个枢轴。该试验未通过回归。最终版把逐行的冗余和矛盾判断限于含整数变量的松弛问题，连续 LP 仍保留输入的显式约束。两者都使用下述等价变量平移。

### 为什么这些剪枝是安全的

对规范化约束 $a^T x \le b$，当前节点的变量界为 $\ell \le x \le u$。在非空盒子上，左端的精确最小值和最大值为

$$
L=\sum_{a_j\ge0} a_j\ell_j+\sum_{a_j<0}a_j u_j,\qquad
U=\sum_{a_j\ge0} a_j u_j+\sum_{a_j<0}a_j\ell_j .
$$

- **冗余。** 当 $U\le b$ 时，盒子内所有点都满足该行。在松弛问题中省去这一行，恢复对偶证书时为它填零。等式先按原规范化规则拆为两行。
- **矛盾。** 当 $L>b$ 时，取该行乘子 1。正系数 $a_j$ 对应下界行 $-x_j\le-\ell_j$ 的乘子 $a_j$，负系数对应上界行 $x_j\le u_j$ 的乘子 $-a_j$。相加得到 $0\le b-L<0$。这组非负乘子构成 Farkas 证书。等号 $L=b$ 不能用来判矛盾。
- **下界。** 写成 $x=\ell+z$ 后，$z\ge0$ 已实现原下界。设保留的行含全部上界，记作 $A_R,b_R$，内部最大化目标系数为 $c$。若平移问题对偶乘子为 $y$，令 $s=A_R^Ty-c\ge0$。把 $s$ 填到下界行，便有 $A_R^Ty-s=c$，且 $b_R^Ty-\ell^Ts=(b_R-A_R\ell)^Ty+c^T\ell$。求不可行证书时取 $c=0$。原检查器始终在未删行的规范化模型上验算。

遇到界计算溢出就保留原行。上界与下界相互矛盾时，保留的上界和非负性仍会反映空域。以上推导说明等价性与单步剪枝条件，不能保证分支树总是更小，也不能保证固定预算下一定完成证明。

### 四份额外的全局最优证明

对最小化问题，若可行点 $x_*$ 满足恒等式

$$
f(x)-f(x_*)=\sum_i w_i q_i(x)^2,\qquad w_i>0,
$$

则任何实数点都不可能更优。最大化问题反转左端符号。例如 Rosenbrock 在 $(1,1)$ 的目标为 0，差值是 $100(x^2-y)^2+(x-1)^2$。

[配方搜索](../tools/rsi/sos_propose.py)只接收由原目标和已验证可行值构成的差多项式，最多探索 256 个状态。搜索可能失败。[独立验算](../tools/rsi/sos_audit.py)用有理数重新检查变量域、原约束和点值，再逐项展开所有平方，要求每个系数完全相同。找不到恒等式时保留原结论。

| 多项式 | 可行点 | 已证最小值 | 平方项数 |
| --- | --- | ---: | ---: |
| Rosenbrock | (1, 1) | 0 | 2 |
| Beale | (3, 1/2) | 0 | 3 |
| Booth | (1, 3) | 0 | 2 |
| Three-Hump Camel | (0, 0) | 0 | 3 |

两次构建的 v1 和 v2 都可生成并通过同样的[平方和证明](rsi-history/rsi-search-v2-sos.json)。Goldstein–Price 的可行值 278 没有通过这一证明。原 Rust 检查器仍报告公开题 4 道最优、8 道可行、1 道无结论。另有上述 4 道具备独立代数证明。验算器没有经过形式化验证，结果不回写原报告，也不参与发布评分。

### 复核 v2

两次构建均通过 98 项 Rust 测试。原 39 个生成模型的 49 组比较无退步。另用 [48 个独立枚举的小模型](../tests/rsi/rsi_pruning_candidate.py)复核，两个版本均得到 21 个精确最优和 27 个精确不可行，节点总数同为 82，枢轴总数从 158 降到 120。每版 44 个 Farkas 叶节点分别做乘子清零和反号两种篡改，每版 88 份损坏证书均遭拒绝。

仅复验已保存的恒等式可离线运行 `python3 tools/rsi/sos_audit.py --verify docs/rsi-history/rsi-search-v2-sos.json`。完整重建需先按上文准备 Cargo 依赖和公开题缓存。v2 补丁摘要为 `c9940fc74ad66aa2011e57c3201f42798926add6788eddab988cd74da6773ea3`。

```sh
python3 tools/rsi/build_search.py --version v2 --output artifacts/rsi/v2-build
python3 tests/rsi/rsi_pruning_candidate.py --baseline artifacts/rsi/v2-build/baseline \
  --candidate artifacts/rsi/v2-build/candidate --checker artifacts/rsi/v2-build/oa-check-all
python3 tools/rsi/run.py --corpus combined --rounds 1 --repeats 9 \
  --baseline '["artifacts/rsi/v2-build/baseline","--rule","dantzig"]' \
  --candidate '["artifacts/rsi/v2-build/candidate","--rule","dantzig"]' \
  --checker artifacts/rsi/v2-build/oa-check-all --output artifacts/rsi/v2-run-01
python3 tools/rsi/sos_audit.py --report artifacts/rsi/v2-run-01/report.json > artifacts/rsi/v2-proofs.json
python3 tools/rsi/sos_audit.py --verify artifacts/rsi/v2-proofs.json
```

在另一个新目录重建并用 7 次重复生成第二份报告。向上文的 `search_report.py` 加入 `--version v2` 并指定这两份报告，即可导出对照图和原始样本。

## 第三轮整数松弛复用与初解搜索

[第三轮报告](rsi.html#round-3) · [逐题记录](rsi-history/rsi-search-v3.csv) · [补丁](../tools/rsi/candidates/search-v3.patch) · [产品默认参数实测](rsi.html#defaults)

在提交 `69fdb2b` 上依次应用 v1、v2，再单独比较 v2 与 v3。两次构建各使用一个在应用补丁前编译的检查器。连续 LP 沿用 Dantzig，整数松弛沿用 Bland，节点上限 512，LP 枢轴上限 20,000。下表为逐题耗时中位数之和，不含外部证书复验。

| 每题每版本 | 训练 23 题（ms） | 留出 22 题（ms） | 合计 45 题（ms） | 合计降幅 | 变快 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 9 次 | 423.43 → 329.88 | 1,244.41 → 1,152.12 | 1,667.84 → 1,481.99 | 11.14% | 18/45 |
| 独立重建后 7 次 | 421.11 → 334.47 | 1,235.09 → 1,162.53 | 1,656.19 → 1,497.00 | 9.61% | 28/45 |

![第三轮训练、留出与公开证书结果](rsi-history/rsi-search-v3.png)

两次均通过原门槛。训练集降幅为 22.09% 和 20.57%，留出集为 7.42% 和 5.87%。剔除 MARKSHARE1 和 FLUGPL 后，另外 20 道留出题只快了 0.08% 和 0.63%。45 题的证书类别和核验结果保持不变。13 道公开题仍有 10 个目标值吻合、4 份最优证书、8 份可行证书和 1 道无结论。该组题已多次用于回归，不能视为全新盲测。

### 哪些改动有数学依据

- **复用松弛矩阵。** 分支仅收紧变量界。先规范化一次目标和约束矩阵，再逐节点检查并重写全部上下界。单纯形消元中，归一化枢轴等于 1，其他行入基列的精确结果为 `a − a × 1 = 0`，可省去该列的分数乘减。
- **切分和剪枝分开验证。** 当前区间内任一非整数 `t` 都给出覆盖所有整数的两个子域 `x ≤ floor(t)` 和 `x ≥ floor(t) + 1`。用该点选择切分无需证明它是松弛最优解。所有用于剪枝的界、不可行叶和整数解仍要复验。最优性还要通过原检查器的完整证明树验证。
- **有条件的初解搜索。** 对至多 32 个自由二元变量、8 条带单位非负松弛量的整数等式，折半枚举，尝试匹配总松弛量为 0 或 1 的点。最多存储 65,536 个部分和、查询 589,824 次。该操作计入求解时间，另有独立工作量上限，不占分支节点和 LP 枢轴配额。候选点须回代核验，搜索落空不能据此剪枝。
- **未采用的方案。** 在试跑中消去固定变量让 P0033 的枢轴数从 12,418 降到 7,267，但 STEIN27 在相同枢轴预算下访问的节点从 265 增到 372，耗时也上升。按原验收目标保留整体实测更稳定的方案。

在另测的 [MIPLIB 2017 四题](scaling/commercial/README.zh-CN.md)中，能导入的题从 2 道增至 3 道。`markshare_4_0` 从 63 改进到 1。该题启发了初解方法，单列为探索性结果。原 Rust 检查器仅确认可行，[独立整数枚举](scaling/commercial/markshare-audit.json)排除目标值 0 后得到单题最优性证明。它与回归集里的 MIPLIB 3.0 MARKSHARE1 是两道不同的题。

### 默认参数与计时波动

[三方对照](rsi-history/rsi-defaults.csv)共 2,700 次调用，原版为本次源码基线 `69fdb2b`。每题每个版本连续跑 5 次，按题轮换三个版本的先后，重建后反向。CLI 计时包含 `oa solve` 内部复验。两种入口均在计时结束后用冻结的外部检查器复核。历史曲线中的 v2 值来自两轮耗时比连乘，本次三方比较直接测量同一份源码上的不同补丁组合。

| 入口 | 构建 | 原版（ms） | v2（ms） | v3（ms） | 原版到 v3 降幅 | v2 到 v3 降幅 |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| CLI | 首次 | 3,562.91 | 2,075.87 | 2,068.94 | 41.93% | 0.33% |
| CLI | 重建 | 2,582.46 | 1,704.37 | 1,550.56 | 39.96% | 9.02% |
| 实验入口 | 首次 | 2,683.68 | 1,712.45 | 1,554.45 | 42.08% | 9.23% |
| 实验入口 | 重建 | 2,521.60 | 1,641.86 | 1,448.66 | 42.55% | 11.77% |

首次 CLI 测试中，MARKSHARE1 从 v2 的 586 ms 增至 v3 的 767 ms，重建后从 579 ms 降至 555 ms。保留全部样本，追加[交替顺序的 CLI 对照](rsi-history/rsi-paired.csv)。同一批二进制程序对每题每次构建各跑 6 对，每个版本各先跑 3 次。对 45 题逐题取中位数再求和，v3 相比 v2 分别降低 12.06% 和 10.39%。这 1,080 次补测只用于检查计时波动，不参与选优。

### 复核 v3

每次构建通过 105 项 Rust 测试。三个独立脚本分别比较 49 组搜索、48 个剪枝模型和 [36 个带正负系数的等式模型](../tests/rsi/rsi_residual_candidate.py)。最后一组穷举得到 30 个最优值、6 个不可行。两版均与穷举一致，每版分别拒绝 88 份被篡改的不可行性证书。固定补丁的 SHA-256 为 `d0d50e80acfe7b0801ee76d3ecdb6cffbc3cc1416a4f898a39371c026dd45a39`。

先用 `cargo build --locked -p solver-lab -p optimize-cli --bins` 准备实验入口和 CLI 依赖，用 `python3 tools/rsi/public_benchmarks.py --fetch` 准备公开题缓存。绘图另需 Matplotlib 和中文字体。以下命令用两个全新目录构建，计时任务顺序执行。归档中正式实验和补充对照各自独立构建了两次。复现时可用 `--with-defaults` 一并生成全部程序。

```sh
work=artifacts/rsi/replay-v3
for run in 1 2; do
  build="$work/build-$run"
  python3 tools/rsi/build_search.py --version v3 --with-defaults --output "$build"
  for suite in rsi_search_candidate rsi_pruning_candidate rsi_residual_candidate; do
    python3 "tests/rsi/$suite.py" --baseline "$build/baseline" \
      --candidate "$build/candidate" --checker "$build/oa-check-all"
  done
  repeats=9
  if [ "$run" = 2 ]; then repeats=7; fi
  python3 tools/rsi/run.py --corpus combined --rounds 1 --repeats "$repeats" \
    --baseline "[\"$build/baseline\",\"--rule\",\"dantzig\"]" \
    --candidate "[\"$build/candidate\",\"--rule\",\"dantzig\"]" \
    --checker "$build/oa-check-all" --output "$work/run-$run"
done
python3 tools/rsi/search_report.py --version v3 "$work/run-1/report.json" \
  "$work/run-2/report.json" --output "$work/search-v3"
python3 tools/rsi/direct.py "$work/build-1" "$work/build-2" --output "$work/defaults.csv"
python3 tools/rsi/direct.py "$work/build-1" "$work/build-2" --paired --output "$work/paired.csv"
```

## 第四轮精确乘加与整数可行解恢复

[交互报告](rsi.html#round-4) · [补丁](../tools/rsi/candidates/search-v4.patch) · [1,440 次计时](rsi-search-v4.csv) · [默认参数对照](rsi-defaults-v4.csv)

在 `c791caf` 上冻结补丁，再用相同的混合题集和独立检查器评测。两次独立构建各通过 107 项 Rust 测试，49 个生成模型都没有退步。2 个溢出样例都通过可行性检查，篡改后的证据均被拒绝。其中一道最大化问题只得到 5，已知最优值为 8。

| 逐题耗时中位数之和（毫秒） | 首测 v3 → v4 | 重建 v3 → v4 |
| --- | ---: | ---: |
| 训练集 23 题 | 344.88 → 273.25 | 368.60 → 285.88 |
| 留出集 22 题 | 1,186.56 → 807.39 | 1,173.69 → 825.03 |
| 全部 45 题 | 1,531.45 → 1,080.63 | 1,542.29 → 1,110.91 |
| 去掉 MARKSHARE1、FLUGPL 的 20 道留出题 | 541.02 → 524.71 | 528.86 → 535.00 |

**合计用时下降 29.44% 和 27.97%。** 训练集下降 20.77% 和 22.44%，留出集下降 31.96% 和 29.71%。剔除两道主要耗时题后，剩余 20 道留出题首测快 3.01%，复测慢 1.16%。核验目标值与证据等级全部不变。另测默认参数共 2,700 次，每题每版 5 次，按题轮换顺序，重建时反向。CLI 相比 v3 节省 26.32% 和 24.42%，相比产品版节省 55.62% 和 54.70%。后者约 96% 的净节省来自 4 道 MIPLIB 3 题。

![第四轮训练、留出与公开证书结果](rsi-history/rsi-search-v4.png)

单纯形更新 `x + y·z` 时先合并为一个精确分数，只约分一次。如果中间整数超出范围，回退到原有的交叉约分再相加。整数搜索的节点和 LP 预算不变。算术受限且没有可行点时，另尝试至多 128 次单位递增和不多于递增次数的回退。输出前必须独立检查。这种启发式可能停滞或再次溢出而无结果，不能提供目标界或剪枝依据。

[单独复测的 11 题](scaling/commercial/README.zh-CN.md#第-4-轮--同机配对复测)中，gen-ip002 依靠可行解恢复，gen-ip054 还需要新的可选导入上界。返回可行解的题数从 3 增至 5，新增两题均未命中参考值。两题参与过方法设计，45 题中的留出集也已复用。

**计时审计。** 重建的首次测量因中间报告提前写出，与 MPS 测量发生重叠。这两组数据均排除，使用原冻结程序串行重跑。被排除的重建测量总耗时降幅为 25.04%，图表仅使用隔离测量结果。

### 复核 v4

沿用上方 v3 的依赖准备。两次构建和测量串行运行，检查每份报告的 `decision` 后再导出。

```sh
work=artifacts/rsi/replay-v4
for run in 1 2; do
  build="$work/build-$run"
  python3 tools/rsi/build_search.py --version v4 --with-defaults --output "$build"
  for suite in rsi_search_candidate rsi_recovery_candidate; do
    python3 "tests/rsi/$suite.py" --baseline "$build/baseline" \
      --candidate "$build/candidate" --checker "$build/oa-check-all"
  done
  repeats=9
  if [ "$run" = 2 ]; then repeats=7; fi
  python3 tools/rsi/run.py --corpus combined --rounds 1 --repeats "$repeats" \
    --baseline "[\"$build/baseline\",\"--rule\",\"dantzig\"]" \
    --candidate "[\"$build/candidate\",\"--rule\",\"dantzig\"]" \
    --checker "$build/oa-check-all" --output "$work/run-$run"
done
python3 tools/rsi/direct.py "$work/build-1" "$work/build-2" --output "$work/defaults-v4.csv"
python3 tools/rsi/search_report.py --version v4 "$work/run-1/report.json" "$work/run-2/report.json" --output "$work/search-v4"
```

## 正确性门槛

runner 不相信候选输出的 `verification.accepted` 或自报的耗时。它检查：

1. 旧证书的 `model` 或扩展证书的 `problem` 与固定输入 JSON 完全一致，包括目标方向、系数、边界、变量类型和约束。
2. 将证据单独传给实验开始时复制的 `oa-check-all` 可执行文件。checker 不调用候选 solver。
3. 结果中的状态、方案与精确目标值必须与已检查证据一致；不能把“可行”显示为“最优”。没有证据的预算停止只记录为 `no_claim`。
4. checker、模型、候选可执行文件/脚本的摘要在运行前后保持不变。异常退出、错误证据、模型变化、结果与证据不一致都会淘汰该候选。

扩展结果中的方案、目标值、全局界与 gap 必须与独立 checker 重算的数值一致。`certified_global_gap` 与精确最优分开记录，不计入精确最优/不可行覆盖率；重复运行的 gap 必须一致，后续候选不得增大 gap 或降为仅可行。取消只表示无结论，不能伪装为最优或不可行。

默认模式的 Rust checker **尚未形式化证明**。重复测试与完整证书检查不能等同于所有输入上的程序正确性证明。证书可以保证哪些结论，取决于 checker 的可信边界；请阅读 [形式化证明说明](formal-verification.md)。

### 可选 Lean 检查（默认关闭）

以下命令仅用于显式启用历史 LP/MIP 证明实验，需要单独安装匹配的 Lean 工具链。逐题导出的 JSON 核验仍可能超时。可独立运行 `bash scripts/check-proofs.sh` 检查通用定理。日常构建和测试无需运行此命令。

```sh
python3 tools/rsi/run.py --require-lean \
  --cases-per-split 3 --repeats 3 --rounds 1 \
  --output artifacts/rsi/lean-checked-run
```

`--require-lean` 是旧 LP/MIP 证书的实验门禁，不支持新增的二次、多项式或组合证据；遇到扩展包会拒绝候选，不能宣称它们已经获得 Lean 证明。当前五类语料的默认研发流程保持关闭此选项。旧门禁先运行通用定理审计，再要求实际最优性或不可行性证据生成具体定理并通过 Lean kernel。exporter 从新的临时工程重建证明源码，不复用工作区 `.olean`；具体定理只允许标准逻辑基础的依赖。历史实现和边界见形式化证明说明。

该模式保护 exporter、Lean 项目源码与配置、已构建的项目证明模块、选中的 Lean/Lake 可执行文件及生成证明的摘要。候选不能静默修改这些门槛。当前具体模型的连续坐标取有理数，尚未证明向实数域推广；JSON 到规范化模型及证明树的 Python 翻译、Lean 工具链及系统环境仍有各自的可信边界。这不是 Rust 实现或自然语言意图的端到端形式化证明。较大的整数证明树可能达到 Lean 时间或资源上限；未通过的证明会使该候选被拒绝，不能当作数学结论。

如果基线自身没有通过证书或 Lean 检查，实验也会停止，并在 `report.json` 留下 `status: rejected` 和具体拒绝原因；不会生成 `champion.json`。完整实验报告的 `lean_evidence` 同时保存证据摘要、生成文件与具体定理名称。

该模式尚未提供仅可行证据的 Lean 定理，因此 `exact_feasible` 会被拒绝。正常预算停止可记录为 `no_claim`，但不计入已证明覆盖率，`lean_checked` 也保持 `false`；异常退出或进程崩溃不会当作正常预算停止。

## 比较与保留

新实验采用 `schema_version: 2`。每道题的方向 `sense` 来自冻结模型。所有有解的结论都记录核验后的 `checked_objective` 与每次的 `objective_samples`，包括没有公开参考值的内置题。重复结果必须一致。最小化不能上升，最大化不能下降，已证最优的目标值须完全相同。已有可行解不能退化成无解或无结论。旧版 Lean 入口未返回目标值时，从已核验的点与原始目标重算。

[实验筛选](../tools/rsi/protocol.py)和[发布验收](../tools/rsi/registry.py)都检查上述条件。历史 v1 报告可回看，缺少目标值而无法比较的仅可行解或误差界不能据此重新认证。报告版本与候选 v1、v2、v3 的名称相互独立。

首先要求**逐实例证据保证不退步**：精确最优/不可行不能退化为近似、仅可行或无结论，最优不能变成不可行；已认证的正 gap 不得增大。更多精确结论、从无结论获得全局界，或缩小已认证 gap 都可形成改进；证据质量相同时，训练集所有实例的中位时间之和须至少改善 5%。自报 pivot 数只供观察，不参与可信评分。

训练过程结束后，只对最终胜者评估 holdout，并与原始基线比较。保证覆盖率不能下降，holdout 总延迟不能超过基线 10%。这些阈值可由 `--min-speedup` / `--max-holdout-slowdown` 显式调整。没有足够改善或 holdout 失败时保留基线，不宣称找到更快的 solver。

时间包含进程启动、模型读取、求解与候选自己的输出处理；独立 checker 与 Lean 证明时间不计入 solver 时间。微小 LP 上进程启动与机器负载可能掩盖 pivot 改善，因此一次实验结果不能视为普遍性能优势。当前训练/holdout 是小规模开发语料，需要加入代表真实工作负载的实例后才能作推广决策。

## 内部发布清单与独立 CI 验收

`tools/rsi/registry.py` 提供两个只读验收输入、写出新文件的命令：`attest` 认证受信 CI 的回归记录，`prepare` 生成内部发布清单。它们不会执行候选、测试、模型调用或 Lean，也不会安装或自动发布程序。

发布门槛固定在代码中，不能由 proposer 的 `accepted` 字段或实验参数放宽：必须是 `completed` 且保留了实际改进候选的报告；候选、原基线、checker、模型及回归日志/测试源码摘要均须一致；训练和留出集各至少 3 个不同数学模型、每实例至少 5 次；重新计算逐实例中位数、证据等级及 gap，再应用 5% 训练改进和最多 10% 留出延迟回退门槛。轻量默认运行不具备发布资格。

支持范围从实际原始问题推导。请求的 family 和 claim 必须在训练与留出两组都有对应证据，不能仅通过 `--family` 添加新能力。后续版本还必须以此前清单中的候选为基线，保留其 family、claim 和所有既有实例保证；checker 摘要及证据等级不能静默降低。更换 checker 需要独立的发布治理流程。

独立 CI 测试阶段需要记录 `solver-core`、`solver-mip`、`solver-quadratic`、`solver-global`、`solver-checker`、`solver-lab`、`prototype-api`、`protocol-regression` 八项套件。`CI_RESULTS.json` 的格式如下；每个套件各有一项，示例仅展示一项的结构，不能直接作为完整验收记录：

```json
{
  "schema_version": 1,
  "report_sha256": "实际 report.json 摘要",
  "candidate": {"binary_sha256": "实际候选摘要", "arguments": ["--rule", "bland"]},
  "checker_sha256": "实际冻结 checker 摘要",
  "suites": [{
    "name": "solver-core",
    "status": "passed",
    "exit_code": 0,
    "passed": 24,
    "failed": 0,
    "command": ["cargo", "test", "--locked", "--offline", "-j1", "-p", "solver-core"],
    "test_sources": {"/absolute/ci/source/tests.rs": "实际测试源码摘要"},
    "log": {"path": "/absolute/ci/logs/solver-core.log", "sha256": "实际日志摘要"}
  }]
}
```

这些数量和摘要必须来自实际 CI 结果，不能复制示例数值。CI 负责确保套件运行在对应候选实现上并使用冻结测试；`attest` 不会把 proposer 的改动说明或它自行生成的测试总结当作独立验收。认证阶段使用单独受控环境中的 HMAC-SHA256 密钥，长度为 32 至 4,096 字节，密钥不得提供给候选或编码代理。HMAC 只认证记录出处和完整性，不证明测试报告内容或程序的数学正确性。

```sh
# 仅维护者/CI；评测与独立回归已完成后执行，不会重新运行它们。
python3 tools/rsi/registry.py attest \
  --report /absolute/experiment/report.json --regressions /absolute/ci/CI_RESULTS.json \
  --key-file /run/secrets/rsi-receipt-key --output /absolute/ci/receipt.json
python3 tools/rsi/registry.py prepare \
  --report /absolute/experiment/report.json --receipt /absolute/ci/receipt.json \
  --key-file /run/secrets/rsi-receipt-key --solver-id builtin-linear-v1 \
  --family linear_program --claim exact_optimal \
  --output /absolute/ci/release-manifest.json
```

已有同一 solver 发布清单时必须由发布流水线传入 `--previous`，校验继承关系；首次登记由维护者控制，不能让候选任意创建新 ID 绕过旧版本约束。输出文件已存在时命令拒绝覆盖。清单记录 `formal_verification: false`、`runtime_dynamic_loading: false`，仅供维护者把通过验收的实现编译进产品 Release；产品不会执行清单里的实验路径。当前没有把任何未通过真实评测的候选自动发布。

### 已完成的真实编码实验（2026-12-12）

一次本地 Codex 实验得到仅修改 `Rational::checked_neg` 的候选：保留已约分的分母，省去重复 GCD，继续使用 checked negation。原有 core/lab 的 24 项测试，以及独立 Rust 对照与 Python Fraction 的 53,600 个边界/随机案例全部通过。

为单独评估这项代码改动，原版和候选都使用 Bland，每实例重复 11 次。13 个训练实例的中位耗时之和为原版 **60.701 ms**、候选 **69.605 ms**；候选未达到 5% 提升门槛，保留原版，未进入候选 holdout 评估，也未修改产品 solver。该结果只描述这次本机实验。

基线的 13 个训练和 13 个 holdout 实例共生成 **26 份**不同的 LP/MIP 证据，全部通过具体 Lean 检查，包含 79 节点的项目投资证明树和 17 节点的设施选址证明树。候选的训练证据与已有证据相同时，按完整摘要复用对应证明。报告和源码改动在本机 `artifacts/rsi/real-codex-001/`，其中 `execution-receipt.json` 汇总实际调用，`evaluation/report.json` 保存测量和证明路径；这些实验产物不纳入源码仓库。

### 多类问题的 Codex 实验（2026-12-12）

这轮只比较实现改动。Codex 适配器使用 Dantzig 规则，因此基线也指定相同规则。基线和候选都使用 release 构建，训练集和留出集各 16 例，每例重复 5 次。

```sh
python3 tools/rsi/run.py --agent codex \
  --baseline '["target/release/oa-solver-lab","--rule","dantzig"]' \
  --cases-per-split 16 --rounds 1 --repeats 5 \
  --output artifacts/rsi/codex-multifamily-20261212-01
```

Codex 在 `simplex.rs` 中让同一枢轴行共用一次精确倒数计算，除数为 1 时跳过归一化。训练集上两者均有 16 个通过独立检查的精确结论。逐例耗时中位数之和为基线 **53.521 ms**、候选 **60.764 ms**。本次候选慢约 13.5%，未达到训练改进门槛。只有基线进入留出集评估，16 例全部通过。保留基线，产品求解器未改动。耗时包含进程启动，单轮结果不足以判断其他工作负载的性能。

本机报告为上述输出目录的 `report.json`，代码差异为 `proposals/round-0001/diff.patch`。复跑时请更换输出目录。

## 启用真正的 Codex 编码循环

请先安装并登录 Codex，完成上述 Cargo 基线构建。启用此功能会连接在线服务，运行前请检查可发送的源码和训练观测数据。以下命令会实际调用编码代理。

```sh
python3 tools/rsi/run.py --agent codex \
  --cases-per-split 3 --rounds 1 --repeats 1 --output artifacts/rsi/codex-improvement-001
```

先用每组 3 个实例、单轮候选检查流程；需要可靠的性能比较时，再显式增加重复次数与代表性实例。即使使用小语料，编码 agent 的调用、候选测试与编译仍会消耗时间和本机资源。这时每轮确实会调用 `codex exec`，而不只是枚举已有策略。它使用 `workspace-write` sandbox、`--ask-for-approval never`、`--ephemeral` 和 `--skip-git-repo-check`，不连接共享后台会话。`--ignore-user-config` 让该适配器使用默认 Codex 提供方配置；登录凭证仍由本机 Codex 管理，不复制到候选源码中。需要指定模型时可直接通过自定义 proposer 调用适配器的 `--model` 参数。

adapter 为每轮创建 `proposals/round-NNNN/source`，仅复制 Cargo 清单/锁文件、crate 源码/测试和示例；不会复制 `.git`、隐藏配置、密钥文件或原始 `target`。如果上轮 agent 候选真正成为 incumbent，本轮从它经过摘要校验的源码继续修改；未被选中的候选不会成为下一轮基底。

普通 RSI 只能修改三个搜索实现：`solver-core/src/simplex.rs`、`solver-quadratic/src/solver.rs`、`solver-global/src/search.rs`。共享有理数与区间算术、checker、模型定义及原始问题转换始终冻结；修改它们需要单独的 checker 发布治理。其他文件的摘要必须保持一致，删除/新增文件及符号链接会被拒绝；三个允许文件中的预算、计数与取消相关行还有保守文本检查。源码副本包含新增 workspace crate，随后 adapter 运行未修改的相关内核、checker、统一 API 和 lab 测试，再以 `--locked --offline --release` 构建独立候选，交给冻结 checker 和训练/holdout 门槛评估。这些文件审计和测试不等同于对任意代码改动的形式化证明。Codex 与 Cargo 子进程还会清除继承的 Git 工作树覆盖变量，并设置 Git 向上探索边界，避免嵌套源码副本意外识别外层仓库；这仍不是操作系统隔离。上文 `checked_neg` 属于此前单独授权、最终未发布的历史实验，不是当前普通 RSI 的允许改动范围。

每轮保存 `manifest.json`、源码摘要、`diff.patch`、agent 最终说明及构建日志。无代码改动时返回停止信号；越界修改、测试或构建失败时不返回可执行候选。原始产品源码不会被 adapter 改写。默认 Codex 超时 240 秒、每个 Cargo 阶段 120 秒；runner 在 `--agent` 模式给整轮 proposer 最多 600 秒，可用 `--proposer-timeout` 显式缩短。默认运行 `run.py` 不会调用 Codex。

候选编译默认使用 `CARGO_BUILD_JOBS=1`，测试默认使用 `RUST_TEST_THREADS=1`；调用者显式设置的值会保留。Codex/Cargo 日志在写入过程中限制为 8 MiB，超限会停止当前作业。Ctrl-C、TERM 和超时都会触发所拥有子进程组的清理；adapter 清理自己的工具组，不会终止父 runner。直接强制杀死 supervisor，或子进程主动另建会话脱离进程组，仍需要外部进程管理。

## 自定义 proposer 接口

`--agent` 与 `--proposer` 互斥。可以选择内置确定性示例，或自己的 agent adapter：

```sh
python3 tools/rsi/run.py \
  --proposer '["python3", "/absolute/path/tools/rsi/propose.py"]' \
  --rounds 4 --output artifacts/rsi/proposer-run
```

proposer 从 stdin 读取 JSON：轮次、剩余轮数、当前 incumbent 的命令/摘要、训练结果及先前候选反馈。它返回：

```json
{"name":"my-candidate","command":["/absolute/path/to/candidate-solver"]}
```

或者返回 `{"stop":true}`。runner 随后评估该可执行程序并把结果反馈给下一轮。内置 Codex adapter 已实现复制源码、提出改动、审计、测试、编译和返回新程序的流程；自定义 adapter 也必须遵守冻结的 checker/证明门槛。训练反馈不会包含 holdout 结果。

**执行边界：**当前 runner 的工作目录和摘要检查不是操作系统安全沙箱。候选和 proposer 以本地用户身份执行，仍能访问该用户的文件和共享工具链；本地文件中的 holdout 也不是对恶意程序保密的。只运行受信任的候选代码。需要执行不受信任的自动生成代码时，应把构建、候选运行、验证器和 holdout 放在分离的容器/用户/远程任务中；本实现不声称提供这种隔离。

## 回归验证

以下是普通代码回归，不调用 Lean、Verus 或真实 Codex 服务。构建和测试按顺序执行即可；证明脚本不属于当前开发检查清单。

```sh
cargo build --locked -j1 -p optimize-cli -p solver-checker -p solver-lab --bins
python3 tests/rsi/rsi_process_smoke.py
python3 tests/rsi/rsi_protocol_smoke.py
python3 tests/rsi/rsi_registry_smoke.py
python3 tests/rsi/rsi_smoke.py
python3 tests/rsi/rsi_agent_smoke.py
python3 tests/rsi/rsi_mps_smoke.py
python3 tests/rsi/rsi_functions_smoke.py
python3 tests/rsi/rsi_public_smoke.py
python3 tests/rsi/rsi_direct_smoke.py
python3 tests/rsi/rsi_sos_smoke.py
python3 tests/scaling/miplib_residual_smoke.py
python3 tools/rsi/sos_audit.py --verify docs/rsi-history/rsi-search-v2-sos.json
python3 -S tools/rsi/reports/timing.py --check
python3 -S tools/benchmarks/deadlines.py --check
python3 tools/rsi/html_report.py --check
python3 tools/rsi/html_report_en.py --check
python3 tools/project_page.py --check
```

公开基准测试默认离线运行。缓存就绪时还会验证完整训练和留出清单。如本地另有 `highspy`，会用 HiGHS 逐项对读原始 MPS。早期 Rust 实验本身不依赖 HiGHS。

测试覆盖：伪造自报验证、真实 checker 拒绝、模型替换、结果与证据不一致、证明缺失、输入变化、崩溃/超时/超限、性能/覆盖率门槛，以及 proposer → 反馈 → 停止 → holdout → 保留的完整流程。

编码 agent 回归使用假的 Codex 与 Cargo 检查调用协议、隔离副本、实际文件变更、构建返回、选中源码继承及拒绝路径；测试不会调用真实模型或消耗账户额度。真实 Codex 登录与在线服务由显式启用该模式的开发者环境提供。
