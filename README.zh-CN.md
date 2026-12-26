# Optimize Anything

[English](README.md) · **简体中文** &nbsp; | &nbsp; [项目主页](https://smu-diga.github.io/optimize-anything/zh.html) · [与 COPT 的差距](https://smu-diga.github.io/optimize-anything/docs/comparison/index.zh-CN.html) · [使用指南](docs/guide.zh-CN.md) · [开发计划](docs/plan.zh-CN.md) · [文档导航](docs/README.zh-CN.md)

## 用户怎么用

说出或输入你的需求，核对助手整理的数学模型，拿到方案和可核验的保证。改预算后可以直接重算，无需选择求解器或启动实验。[试算预算内的项目组合](https://smu-diga.github.io/optimize-anything/zh.html#vision)。

当前 Rust 命令行支持用 Codex [转写语音](docs/guide.zh-CN.md#口述需求)，对话建模需要配置模型服务。导入 JSON、本地求解和证书复验都可离线进行。终端目前使用中文提示，命令、JSON 字段和证书类型使用英文。

## 求解器如何更新

团队从源码单独运行[递归自我改进实验（RSI）](docs/rsi.md)。维护者复核候选算法、证明、全量评测和退步情况，再决定是否合入。你重新构建或升级后，才会用到新版本。

我们计划把 RSI 作为可选工具与求解器配套发布。有兴趣的用户可以接入自己的 GPT 或 RM 做私人实验，自愿把算法贡献到开发版。维护者决定哪些改进进入稳定版。[查看求解器更新计划](docs/plan.zh-CN.md#求解器如何更新)。

**[RSI 全量终评标准](docs/benchmarks/final/README.zh-CN.md)** · 12 个赛道、20 组基准、15,885 道题。开发时可以抽样，最终汇报必须跑完对应赛道，超时和不支持的题一并计入。早期抽样结果只用于开发诊断。

**[RSI v61 · 整数装箱与稀疏混合整数规划](docs/rsi-v61/README.zh-CN.md)** · 按[服务器协议](docs/benchmarks/server/README.zh-CN.md)在 MIPLIB 全部 240 题上以 v57 为基线通过验收，每次限时 30 秒，各跑三次。经核验的可行解从 110 题增至 128 题，有限下界从 172 题增至 205 题，最优证明从 14 题增至 20 题，没有失去任何结论。HiGHS 依次为 159、203 和 32 题。

**[RSI v60 · 线性规划](docs/rsi-v60/README.zh-CN.md)** · Netlib 全部 98 题中，30 秒内两次均证明最优的题数从 93 增至 96。新增 `pilot`、`qap12` 和 `qap15`。另两题的可证差距均低于 0.000001%。两次都在 1 秒内完成证明的题数从 78 增至 84。

**[RSI v59 · 线性规划](docs/rsi-v59/README.zh-CN.md)** · Netlib 全部 98 题两次都有可核验的方案和下界。30 秒档的精确最优证明从 v57 的 91 题增至 93 题，96 题的可证差距在 1% 以内。1 秒内两次都完成证明的题数从 83 降至 78。

**[RSI v57 · 在混合整数规划中识别匹配结构](docs/rsi-v57/README.zh-CN.md)** · MIPLIB 全量 240 题中，两次都有可行解的题数从 v56 打包复测的 95 增至 104，证明最优从 13 增至 14。同轮 HiGHS 分别为 124 和 19 题。

**[RSI v56 · MIPLIB 全量 240 题](docs/rsi-v56/README.zh-CN.md)** · 默认 CLI 两次均有可行解的题数从 72 增至 96，证明最优从 8 增至 13。独立运行的 HiGHS 同轮为 124 和 18。每次限时 10 秒。新增的 5 个最优证明中有 4 个依赖精确覆盖排除。

**[RSI v55 · 多维背包分组剪枝](docs/rsi-v55/README.zh-CN.md)** · 在 12 道新的十资源背包题上，开启 `--adaptive` 后，v55 与 v54 收益相同，证明最优从 0 道增至 12 道，中位耗时从 7.84 秒降至 0.78 秒。HiGHS 在相同墙钟限制下报告 1 道数值最优，给足 10 秒内部求解时间后为 3 道。另测 6 道 250 变量题，三者均未证明最优。默认仍为 v43。

**[RSI v54 · 多维背包的精确收益上界](docs/rsi-v54/README.zh-CN.md)** · 新增 12 道背包题，每题 100 个二元变量，单次限时 10 秒。v54 的 `--adaptive` 证明 6 道最优，HiGHS 报告 4 道数值最优。方案收益 3 胜 9 平，v54 未证明 10 种资源的 6 题最优。此结果仅覆盖多维背包，默认仍为 v43。

**[RSI v44–v53 · 自适应搜索](docs/rsi-v53/README.zh-CN.md)** · 25 道新增 OR-Library 题上，默认 v43 和可选的 `--adaptive` 均证明 19 道最优，HiGHS 报告 22 道数值最优。v53 只收紧了两道背包题的下界，20 道 MIPLIB 旧题上仍未证明最优，保留 v43 为默认。

**[RSI v43 · 可核验的多层分支切割](docs/rsi-v43/README.zh-CN.md)** · 16 道 OR-Library 公开题均达到参考值，精确证明最优从 1 道增至 15 道，HiGHS 报告 16 道最优。另测 20 道 MIPLIB 旧题，5 道下界提高，仍未证明最优。符合条件的 MPS 模型默认启用，可用 `--no-tree` 跳过。

**[RSI v42 · 可核验的流量下界](docs/rsi-v42/README.zh-CN.md)** · 默认 CLI 在 20 道新合成题中收紧 14 道下界，方案成本不变。差距中位数从 9.02% 降至 3.33%。OA 证明 1 题最优，HiGHS 报告 20 题最优。另有 2 道 MIPLIB 旧题成本上升。

**[RSI v41 · 联合调整开关和用量](docs/rsi-v41/README.zh-CN.md)** · 可用 `--joint` 试跑配料示例。20 道新题中，19 题成本与 HiGHS 持平，只有 1 题能自行保证差距不超过 1%。新搜索未能在新题上降低成本。

**[RSI v40 · 采购示例与整数等式证明](docs/rsi-v40/README.zh-CN.md)** · 用两份只差一个库存条件的模型，试试求解和复验。默认 CLI 在旧题中稳定给出方案的从 18/38 升至 22/38。20 道新合成题上，两版均有 19 题稳定有解、5 题证明最优，HiGHS 分别报告 20 题和 15 题。

**[RSI v39 · 整数搜索与 HiGHS](docs/rsi-v39/README.zh-CN.md)** · 默认模式新增二元翻转和线性松弛引导的邻域搜索。新题中三次均距参考值不超过 1% 的题数从 1/38 升至 5/38，HiGHS 为 7/38。发现一处参考冲突，本轮仅作诊断。

**[RSI v24–v38 · 稀疏 MPS](docs/rsi-v38/README.zh-CN.md)** · `oa solve model.mps` 用内置搜索寻找好方案，并按原文件精确核验，无需其他软件。它还会给出经独立检查的下界，说明方案离最优最多差多少，两者相等时方案就是最优。加 `--prove` 或 `--output proof.json` 才尝试逐题证明，这时需要 Python、NumPy 和 HiGHS，默认只用 HiGHS 解连续松弛，显式指定 `--hybrid` 后也会调用其整数搜索。原生 JSON 求解无需这些依赖。[安装与示例](docs/rsi-v31/README.zh-CN.md)。

## 跑通第一个模型

准备 Git 和包含 Cargo 的近期稳定版 Rust 工具链。在 macOS 或 Linux 的终端里运行下列命令。首次构建需要下载依赖。如果 macOS 缺少编译器或 SDK，请先安装 Xcode 命令行工具。

```sh
git clone https://github.com/SMU-DIGA/optimize-anything.git
cd optimize-anything
cargo build --locked -p optimize-cli --bin oa
./target/debug/oa solve examples/production.json --output production-proof.json
./target/debug/oa verify production-proof.json --json
```

最后一条命令读取证书包，复验其中的模型和证据，无需再次搜索。[示例](examples/production.json)要决定一家工厂每天应该生产多少吨甲、乙两种产品。下面是核验结果中的关键字段。

```json
{
  "accepted": true,
  "claim": "exact_optimal",
  "solution": ["1", "3"],
  "objective": "9",
  "global_bound": "9",
  "absolute_gap": "0"
}
```

**为什么最优值是 9？** 每天的处理量满足 `x + y ≤ 4` 吨，机器工时满足 `2x + y ≤ 5` 小时。两式相加可得 `3x + 2y ≤ 9`。生产甲 1 吨、乙 3 吨，恰好达到上界。目标单位是千元，每日最大利润为 9,000 元。这里假设产量允许小数，所有产品都能售出。

[在网页上调整机器工时](https://smu-diga.github.io/optimize-anything/zh.html#example) · [查看全部 14 个输入文件](examples/) · [安装命令行工具](docs/guide.zh-CN.md)

## 从一句需求开始

运行 `./target/debug/oa --demo production`，审阅模型后输入 `/solve`。再输入 `/demo quadratic` 和 `/solve`，可以看到二次规划的最小值 `−9/2`。用 `./target/debug/oa --help` 查看命令选项。

要描述自己的问题，可以按[使用指南](docs/guide.zh-CN.md)和[配置示例](.env.example)接入已登录的 Codex CLI、Claude CLI 或兼容的对话服务。先说清楚需要做的决定，例如下面这个问题。

> 一台机器可以生产两种产品，每天只有五小时可用。各生产多少，才能让利润最高？

建模时还要确认每吨利润、单位工时、产量和销量上限、能否拆分批次，以及哪些限制必须满足。需求有变化时，先审阅修改后的模型再求解。

外部服务可能收到你的需求和模型信息。避免在外发内容中包含敏感数据。证书包也包含模型，分享前请检查。检查器验证的是数学模型上的结论，模型是否符合实际需求仍由你确认。

## 当前命令行工具支持哪些问题

所有变量都须有有限上下界。命令行的单个输入文件上限是 8 MiB。下表列出可尝试求解的范围。搜索预算或精确算术上限仍可能导致无结论。

| 问题类型 | 当前输入限制 | 示例 |
| --- | --- | --- |
| 线性规划（LP） | 1,024 个连续变量，2,048 条显式约束 | [生产计划](examples/production.json)、[运输](examples/transport.json) |
| 混合整数线性规划（MILP） | 64 个变量，128 条显式约束 | [项目选择](examples/projects.json)、[设施选址](examples/facility.json) |
| 凸二次规划 | 8 个变量，KKT 路径最多 64 条标准化约束，含变量界 | [资源分配](examples/quadratic.json) |
| 有界多项式优化 | 8 个变量，64 条约束，总次数 8 | [非凸目标函数](examples/nonconvex.json)、[整数二次规划](examples/integer-quadratic.json) |
| 背包与指派 | 背包 64 件物品，指派最大 8 × 8 | [背包](examples/knapsack.json)、[指派](examples/assignment.json) |
| 旅行商（TSP） | 2–7 城可用有向距离，8–150 城要求对称非负整数距离 | [四城](examples/tsp.json)、[十城](examples/tour.json) |
| 容量受限车辆路径（CVRP） | 单仓库，1–256 个客户，车辆容量相同，车辆数不限 | [仓库配送](examples/cvrp.json) |

**当前 Release 构建默认使用从 RSI v1–v23 中选取并移植的 Rust 算法。** 在原有精确枢轴运算、整数分支复用和背包搜索的基础上，新增了 LP 最优证书恢复、整数解修复与界核验，以及两类路线搜索。求解和复验均可离线运行。可按[使用指南](docs/guide.zh-CN.md#路线求解与复验)试跑路线示例。

在 `solve --json` 的结果中同时检查 `verification.accepted` 和 `verification.claim`。使用 `verify --json` 时，这两个字段位于顶层。可行证书可能没有最优界，已认证误差可以量化还剩多少不确定性。超时不能证明问题不可行。目前仍需信任 Rust 检查器的实现，完整代码尚未通过形式化验证。

[Lean 算法证明](docs/formal-verification.md)覆盖可执行的有限域分支定界求解器及 v35–v38 的部分规则。运行 `bash scripts/check-proofs.sh` 即可核验这些通用定理，无需准备题库。

## 评测与局限

### 当前命令行实测

在同一批生成的测试题上，与已集成 v1–v5 的 CLI 相比，稀疏有界 LP 证明最优的题数从 **12/30 增至 30/30**，MILP 从 **40/80 增至 80/80**。另测两组公开路线题。40 道 TSPLIB 题中，33 道达到参考值，15 道独立证明最优。54 道 XML100 车辆路径题中，21 道达到参考值，尚无最优证明。[集成范围与复验方法](docs/rsi.md#命令行集成) · [逐题数据](docs/rsi-history/native-release.csv)

### 早期产品能力与商业求解器对照

- [连续 LP 配对评测](docs/scaling/expanded/README.md)覆盖 78 道留出题，每题各跑 5 次，每次限时 2 秒。全部 5 次都通过核验的题数从 22 增至 56。另测 7 道 Netlib 题，只有 SC105 获得最优证书。
- [MIPLIB 2017 基准](docs/scaling/commercial/README.zh-CN.md)的 240 题中，4 题原始维度符合上限，评测导入器能读入 3 题。产品获得 2 份可行证书，未获得最优证书。
- [同机对照](docs/scaling/commercial/README.zh-CN.md)采用 11 份原始 MPS，单求解线程，每次限时 10 秒。4 次均返回核验通过的可行解的题数，产品版与实验版 v3 各为 3 题，COPT 9.0.1 和 HiGHS 1.10.0 各为 11 题。四方稳定达到参考值的题数依次为 1、2、8、7。

### RSI 实验进展

我们看两件事，**同样的时间能给出多好的解，达到同样的质量需要多久**。可行解、可核验的界和精确最优证明分开统计。以下为研究代码的实验结果，与正式 CLI 的能力分开报告。

**[第 22、23 轮 · 车辆路径](docs/rsi-v23/README.zh-CN.md)** · 在 100 道 X 回归题和 54 道 XML100 留出题上，v22 把参考偏差中位数分别降至 **1.14%** 和 **0.40%**。v23 保持路线不变，缩小了可证明差距，中位数在 X 组为 18.77% → 7.03%，在 XML100 组为 26.14% → 5.97%。154 道题中，81 道距参考值不超过 1%，2 道可证明差距不超过 1%，0 道独立证明最优。[质量与耗时](docs/rsi-v23/curves.zh-CN.svg) · [PyVRP 对照](docs/rsi-v23/peers.csv) · [逐题结果](docs/rsi-v23/results.csv)。

**[第 20、21 轮 · 旅行商的路线与最优证明](docs/rsi-v21/README.zh-CN.md)** · 在 40 道 TSPLIB 对称旅行商题上，达到公开最优值的题数从 7 道增至 31 道，再到 **39 道**。独立证明最优的从 0 道增至 7 道，再到 **36 道**，其中 28 道来自 32 道留出题。累计耗时中位数为 134、682、825 毫秒。[150 城路线对比](docs/rsi-v21/tours.zh-CN.svg) · [证明和耗时](docs/rsi-v21/curves.zh-CN.svg) · [逐题结果](docs/rsi-v21/results.csv)。

**[第 17 至 19 轮 · 整数规划的下界和可行解](docs/rsi-v19/README.zh-CN.md)** · 16 道留出题中有 **13 道**连续三次改善。同一批 64 道 MIPLIB 题上，从 v14 到 v19，有解的题从 45 道增至 47 道，距参考最优值 1% 以内的从 10 道增至 13 道，证明最优的从 1 道增至 2 道。累计耗时中位数从 1.295 秒增至 1.990 秒。[质量与耗时](docs/rsi-v19/curves.zh-CN.svg) · [逐题结果](docs/rsi-v19/results.csv)。

**[第 15、16 轮 · 稀疏线性规划](docs/rsi-v16/README.zh-CN.md)** · v15 新增 4 份 Netlib 最优证明，另有 38 份只能沿用旧归档。v16 在 98 道回归题中重新证明了 **86 道**，保住 v9 的全部 50 份证明，81 道两次都在 1 秒内完成。[限时成绩](docs/rsi-v16/curves.zh-CN.svg) · [逐题结果](docs/rsi-v16/results.csv)。

**[第 13、14 轮 · 改善整数解](docs/rsi-v14/README.zh-CN.md)** · 同一批 21 道已有可行解的回归题上，与参考最优值的偏差中位数从 21.8% 降至 4.24%，再降至 2.00%。9 道留出题中有 5 道改善，均未进入参考值的 1% 以内。全部 42 题的累计耗时中位数从 435 增至 842 毫秒，仍只证明 1 题最优。[逐题结果](docs/rsi-v14/results.csv) · [质量和耗时](docs/rsi-v14/curves.zh-CN.svg)。

**[第 11、12 轮 · MIPLIB](docs/rsi-v12/README.zh-CN.md)** · 28 道公开题中，v11 将有下界的题数从 6 提高到 28，v12 将有可行解的题数从 6 提高到 21。仍只证明了 1 题最优。11 道留出题上找到的 6 个解均未达到参考最优值，含失败的耗时中位数从 96 增至 408 毫秒。[分规模曲线](docs/rsi-v12/curves.zh-CN.svg) · [成本与参考值](docs/rsi-v12/reference.csv)。

**[公开基准复测](docs/benchmarks/README.zh-CN.md)** · 收录 578 个条目，实际计时 111 题。新增 71 道 Netlib 线性规划题，v6 到 v9 的最优证明从 9 道增至 23 道。新增 234 道 MIPLIB 题中，7 道符合规模要求，v8 和 v10 均未给出通过核验的解。新增凸与非凸二次题均超出当前规模限制。[查看逐题结果](docs/benchmarks/results.csv)。

**[限时内能证明多少题最优？](https://smu-diga.github.io/optimize-anything/progress.zh.html#deadlines)** 在 1 秒内，v16 证明了 81/98 道线性规划题最优，v19 证明了 2/64 道混合整数规划题最优，v21 证明了 25/40 道旅行商题最优。延长到 10 秒后，分别为 86、2 和 36 道。每次重复都须在时限内达标，计时包含内部核验。[v6 与 v9 历史曲线](docs/benchmarks/deadlines.zh-CN.svg) · [逐轮求解与核验耗时](docs/rsi-history/quality-time.csv)。

下面保留历轮 RSI 记录。针对单项算法生成的测试题与公开基准分开计分。

- **[第 10 轮](docs/rsi-v10/README.zh-CN.md)** 改善了 6 道 MIPLIB 题中的 4 个可行解，收紧了 3 个下界。这 6 题的求解中位耗时从 307.6 增至 970.7 毫秒，两版都只证明了 1 题最优。新旧算法都证明了全部 20 道新覆盖题，未达到新增 4 份证明的目标。[另行设计的压力补测](docs/rsi-v10/stress/results.csv)中，最优证明从 2/20 增至 18/20。可查看[与 COPT 和 HiGHS 的上下界对比](docs/rsi-v10/bounds.csv)。
- **[第 9 轮](docs/rsi-v9/README.zh-CN.md)** 在 60 道带显式变量界的新线性规划题上将最优证明从 12 份增至 60 份，对照为上一版 LP 算法 v6。27 道小型 Netlib 题补齐了剩余 9 份证明。三方均解出这 27 题，[同场中位求解耗时](docs/rsi-v9/results.csv)为 v9 98.2 毫秒、COPT 77.0 毫秒、HiGHS 66.4 毫秒。
- **[第 8 轮](docs/rsi-v8/README.zh-CN.md)** 在 20 道新整数装填题上将最优证明从 8 份提高到 19 份。只有 1 题同时改善了解。全部尝试的求解中位耗时从 202 增至 295 毫秒，6 道公开 MIPLIB 题仍只证明了 1 题最优。查看[规模曲线](docs/rsi-v8/curves.zh-CN.svg)。
- **[第 7 轮](docs/rsi-v7/README.zh-CN.md)** 实验版在 6 道 MIPLIB 2017 题上均给出可核验的解和下界，1 道证明最优。在 60 道合成整数规划上，证明最优的题数从 32 增至 46。可查看[同机对照](https://smu-diga.github.io/optimize-anything/docs/rsi.zh.html#round-7)或用 Lean [复验一个尚有差距的解](docs/rsi-v7/example.lean)。
- **[第 6 轮](docs/rsi-v6/README.zh-CN.md)** 在 27 道小型 Netlib 线性规划上将证明最优的题数从 4 增至 18。全部 31 道公开题中，v6 交出 22 个可核验的解，COPT 和 HiGHS 各 31 个。4 道 MIP 仍只证明了可行性。可查看[同机对照和规模曲线](https://smu-diga.github.io/optimize-anything/docs/rsi.zh.html#round-6)或用 Lean [复验一道合成 LP](docs/rsi-v6/example.lean)。
- **[第 5 轮](docs/rsi-v5/README.zh-CN.md)** 在 180 道新生成的 0–1 背包题上测试专用搜索，证明最优的题数从 133 增至 145。全部 180 题都达到了参考最优值，其中 35 题仍缺少最优性证明。可查看[规模曲线](https://smu-diga.github.io/optimize-anything/docs/rsi.zh.html#round-5)或用 Lean [复验一道题](docs/rsi-v5/example.lean)。

<details>
<summary>前几轮的计时、公开题和分领域测试</summary>

- **第 4 轮**用上述 11 份 MPS 单独对比 v3 与 v4。[返回核验可行解的题数](docs/scaling/commercial/round4.csv)从 3 增至 5。两个新增整数解比公开最小值分别高 3.93% 和 7.68%。达到参考值的仍为 2/11，精确最优证书仍为 1/11。余下 6 道失败题都是线性规划。
- 在[早期 RSI 实验](docs/rsi.md)中，与 v3 相比，v4 在 45 道回归题上的总耗时下降 29.44% 和 27.97%。按[默认 CLI 参数](docs/rsi-defaults-v4.csv)直接与当时的产品版比较，耗时下降 55.62% 和 54.70%，约 96% 的净节省来自 4 道 MIPLIB 3 题。
- [五条分领域实验路线](docs/rsi-tracks/README.zh-CN.md)共评测 211 个条目。29 道有界多项式题中，全局最优证明由 3 道增至 22 道。单看新增的 9 道 MINLPLib 和 CUTEst 题，只有 3 道有最优证明。实验版还在 14 道超过当时命令行版本输入上限的组合题上给出了可核验解。
- 组合优化实验包括[旅行商、指派与背包](docs/rsi-tracks/README.zh-CN.md)、[项目调度](docs/rsi-validation/README.zh-CN.md)和[车辆路径](docs/benchmarks/cvrp/README.zh-CN.md)。各自按问题特点衡量解质量与计算开销，参见车辆路径的[质量与耗时曲线](docs/benchmarks/cvrp/coverage.zh-CN.svg)。

</details>

[五项产品里程碑](docs/plan.zh-CN.md#接下来的五项里程碑)列出每一步的验收条件。我们的[算法与证明研究](docs/plan.zh-CN.md#第一阶段--让-rsi-同时研究算法和证明)希望覆盖[六类经典优化问题](https://smu-diga.github.io/optimize-anything/zh.html#problems)，长期目标是在相同条件下超越领先的开源与商业求解器。查看[逐轮进展](https://smu-diga.github.io/optimize-anything/progress.zh.html#progress)和[与 HiGHS、COPT 的实测差距](https://smu-diga.github.io/optimize-anything/progress.zh.html#gap)。

## 文档与开发

[仓库导航](docs/README.zh-CN.md) · [结果保证](docs/optimization-guarantees.md) · [形式化验证](docs/formal-verification.md) · [1,500 题扩展验证](docs/rsi-validation/README.zh-CN.md) · [交互报告](https://smu-diga.github.io/optimize-anything/docs/rsi.zh.html)

开发者可运行 `cargo test --locked --workspace`，在 [CI 配置](.github/workflows/checks.yml)查看集成测试，在 [Rust 模块](crates/)查看实现。反馈问题时，请提供脱敏后的最小模型、命令、提交版本、预期结果和实际证书结论。请移除凭据、私人会话和专有数据。

[Cargo 工作区](Cargo.toml)声明使用 MIT 许可。第三方基准数据的使用条件请查阅原始来源。
