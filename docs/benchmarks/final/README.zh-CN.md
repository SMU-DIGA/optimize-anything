# RSI 全量终评标准

[English](README.md) · [终评协议](protocol.json) · [评测入口](../../../tools/benchmarks/final_eval.py) · [首页评测进度](https://smu-diga.github.io/optimize-anything/progress.zh.html#final-eval)

**开发可抽样，终评必须覆盖所汇报赛道的每一道题。** 例如 v55 的 12 道新题可以帮助分析背包剪枝。汇报多维背包表现时必须跑完 325 题。汇报通用混合整数规划时必须另跑 MIPLIB 240 题。横跨多个赛道的结论要覆盖涉及的每个赛道。整套求解器的终评要求全部 12 个赛道，逐组列出结果。

2026 年 12 月 17 日冻结 `rsi-final-3`。按项目现有能力选择 20 组公开基准，**15,885 个具名任务的输入均已逐项核验**。Netlib LP 和 MIPLIB 已完成全量运行。其余 10 个赛道还没有这套协议下的成绩。题库方未评定本项目的排名。

三个版本的题单完全相同。第二版逐赛道写明对应的公开榜单，增加三项榜单口径的指标，并保留 HiGHS 被强制终止前已报告的方案。第三版把终评时限从 10 秒放宽到 30 秒，OA CLI 为此新增 `--time-limit`。10 秒的历史运行继续保留，用于版本间对照，原始运行记录没有改动。

## 赛道和固定分母

| 赛道 | 全量范围与来源 | 题数 | 清单 |
|---|---|---:|---|
| `lp` | [Netlib LP 主表](https://netlib.org/lp/data/readme) | 98 | [linear.csv](linear.csv) |
| `milp` | [MIPLIB 2017 Benchmark v2](https://miplib.zib.de/download.html) | 240 | [linear.csv](linear.csv) |
| `knapsack` | [OR-Library 多维背包](or.zh-CN.md)，270 + 7 + 48 | 325 | [or.csv](or.csv) |
| `assignment` | [OR-Library 广义指派](or.zh-CN.md)，60 + 24 | 84 | [or.csv](or.csv) |
| `facility` | [OR-Library 有容量仓库选址](or.zh-CN.md) | 49 | [or.csv](or.csv) |
| `set-cover` | [OR-Library 集合覆盖和铁路](or.zh-CN.md)，80 + 7 | 87 | [or.csv](or.csv) |
| `convex-qp` | [Maros–Mészáros 凸二次规划](qp.zh-CN.md) | 138 | [qp.csv](qp.csv) |
| `qplib` | [QPLIB 全库](qp.zh-CN.md)，含整数和最大化模型 | 453 | [qp.csv](qp.csv) |
| `tsp` | [TSPLIB95 对称旅行商](routes.zh-CN.md) | 111 | [routes.csv](routes.csv) |
| `cvrp` | [CVRPLIB X 与 XML100](routes.zh-CN.md)，100 + 10,000 | 10,100 | [routes.csv](routes.csv) |
| `scheduling` | [PSPLIB 单模式](routes.zh-CN.md)，J30、J60、J90 各 480，J120 为 600 | 2,040 | [schedule.csv](schedule.csv) |
| `bbob` | [COCO BBOB 无噪声默认套件](https://coco-platform.org/testsuites/bbob/overview.html) | 2,160 | [bbob.csv](bbob.csv) |

全量的边界由表中列明的版本和题组决定。[MIPLIB](https://miplib.zib.de/) 的比较基准是 240 题，另有 1,065 题的 Collection。通用非线性规划、非对称旅行商和多模式调度等还没有纳入，不能从现有成绩推断。历史 MINLPLib、CUTEst 小样本继续作为开发实验。HS268 和 S268 等原有别名都保留。公开题可能已用于训练或调试，完整覆盖也无法排除过拟合。需要证明泛化时，另行冻结未见题、披露使用历史，并与全量结果分开列出。

[线性题库导入器](../../../tools/benchmarks/final_linear.py)核对 Netlib 主表和固定镜像的 91 份 COIN-OR、7 份 RAL 原件。[MIPLIB v38 参考表](https://miplib.zib.de/download.html)含 232 项最优值、7 项不可行和 1 项仅有可行值。每份清单记录输入字节数、SHA-256、来源、目标方向及参考值类型。原始数据按来源条款下载至本地。BBOB 使用 COCO 2.8.2 的 24 个函数、维度 2/3/5/10/20/40、实例 1–5 和 71–80。哈希绑定生成描述符，核验时逐个创建真实目标并在零向量上求值。种子和重复次数不计为新题。

## 与公开榜单的对应

公开榜单还规定时限、线程数、机器和排名指标。OA 的标准档每次限时 30 秒，内部搜索使用 28.7 秒，预留 1.3 秒退出。[协议](protocol.json)各赛道的 `leaderboard` 字段列出对应榜单和差异。

| 赛道 | 对应榜单 | 题集 | 主要差异 |
|---|---|---|---|
| `lp` | [Mittelmann LPopt](https://plato.asu.edu/ftp/lpopt.html) | 不同 | 榜单用 65 道更大的题，限时 15,000 秒。Netlib 只用来检验正确性 |
| `milp` | [Mittelmann MILP](https://plato.asu.edu/ftp/milp.html) | 相同 | 榜单每题给 2 小时、12 线程，按偏移几何平均耗时和解出题数排名 |
| `knapsack`、`assignment`、`facility`、`set-cover` | 无 | — | OR-Library 没有在维护的榜单 |
| `convex-qp` | [Mittelmann 凸 QP](https://plato.asu.edu/bench.html) | 部分 | 与榜单题集的重合情况尚未核对 |
| `qplib` | [Mittelmann QPLIB 各表](https://plato.asu.edu/bench.html) | 部分 | 榜单按 QUBO、二元、离散、连续非凸和凸模型分表。本赛道按协议 `classes` 的四类分别报告 |
| `tsp` | [Mittelmann TSPLIB](https://plato.asu.edu/bench.html) | 部分 | 榜单比较 Concorde、Hexaly 和 LKH。须报告与公布最优值的距离 |
| `cvrp` | [CVRPLIB 已知最优解](https://galgos.inf.puc-rio.br/cvrplib/en/instances) | 部分 | 须报告与已知最优成本的距离。更大规模的题组不在本赛道 |
| `scheduling` | [PSPLIB 已知最优工期](https://www.om-db.wi.tum.de/psplib/) | 部分 | 文献按生成 1,000、5,000、50,000 个调度方案比较，不设时限 |
| `bbob` | [COCO 数据档案](https://coco-platform.org/) | 部分 | COCO 统计命中各级目标所需的调用次数，不设预算 |

尚未纳入的榜单有 Mittelmann 的 LPfeas 和网络 LP，MILP 可行解、不可行检测和病态题，SOCP、SDP 和 MISOCP，AMPL-NLP，MINLP，MPEC，以及 ATSP。

**短时限下的题数只反映早期进展，不能与榜单上的数字直接比较。** 2026 年 11 月 20 日的 Mittelmann MILP 榜上，HiGHS 1.16.0 在 2 小时内解出 185/240。本协议下 HiGHS 1.10.0 在 10 秒内报告 19/240 最优，30 秒内报告 37/240。

## 终评如何计分

1. 开发前确定涉及的赛道和指标。终评前冻结候选版、基线、参数与资源限制。改算法、改默认值或按结果调参后，相关赛道重新跑全套。若题库换版，另建版本并用同一清单重测各方。
2. 每个模型双方各冷启动两次，交替先后顺序，单线程，每次墙钟 30 秒。全套一对一对照共 63,540 次启动。每组保留所有超时、拒收、格式或规模超限、许可限制、无声明及错误。缺题、重复、调包或少一次运行都不能通过。失败和未测分开，禁止将未测标为零分。
3. MPS 统一最小化。两次都有可行目标才取较差者，两次都有下界才取较弱者。相对差距为 `max(0, U-L)/max(1, |U|)`。分别报告可行、有界、差距不超过 1%、最优、不可行及未终结数。最优或不可行须两次均成立。逐次计时，只有最优或不可行使用实耗，其余每次按时限计入截尾总耗时。分题组给出分母，禁止跨组加权成总排名。
4. [采集器](../../../tools/benchmarks/final_runner.py)用两条并行队列。计时从启动到退出，含读取、内部核验及导出。独立 HiGHS 1.10.0 在相同外部时限内预留 0.25 秒退出。使用中性文件名，保留原始 MPS 内嵌的题名。求解器不接收清单参考值。OA 用 HiGHS 提供数值候选，导出的证书另开进程核验，再由[计分器](../../../tools/benchmarks/final_report.py)对原始输入回放。另行复验不计时。独立 HiGHS 的结果按其数值状态记录。匹配参考值不能充当证明。遇到矛盾须复查。HiGHS 只在阶段之间检查时限。超时被采集器终止时，保留它在自身截止时间前报告的最后一个方案和下界，状态记为 `checkpoint`，该次运行仍算未终结并按时限计费。`oa-final-mps-1` 的记录采集于此改动之前，被终止的运行没有保留方案。
5. 前六个赛道支持上述 MPS 对跑。其余六个赛道支持[导出任务与全量核对](coverage.zh-CN.md)，需要相应求解适配器和独立结果核验才能发布成绩。BBOB 每次最多调用目标函数 100 × 维度次，另列最终目标命中数。只通过覆盖检查、生成题目、读取成功均不计为求解。对比 COPT 等其他引擎同样要求完整覆盖和独立证据。
6. 短时限下另报三项指标，都由同一批运行记录在运行后算出。**距参考值**为 `(U-R)/max(1, |R|)`，U 取两次中较差的目标值，R 为题单所列数值，不依赖求解器自己的下界。分别统计不超过 1% 和 10% 的题数，分母是有参考数值的全部题。**偏移几何平均耗时**按 Mittelmann 榜的做法偏移 10 秒，每题取两次计费耗时的均值，未终结的运行按时限计。**限时完成数**统计 0.1、1、10、30 秒内两次都终结的题数，逐级增幅用来判断放宽时限后的趋势。另按题比较双方较差的目标值，相对差在 `1e-6` 以内算持平，单方有解和双方无解分开计数。
7. 时限分两档，分开报告。标准档 30 秒是终评口径，`run` 默认使用。快速档 10 秒是 OA CLI 的默认时限，用 `--tier quick` 选择，用于开发和对照 v55 至 v57 的历史运行。标准档下采集器给 OA 传入 `--time-limit 30`。OA 的搜索时间表按 10 秒编写。时限放宽时各阶段的时间配额等比放大，退出预留的 1.3 秒不变。v57 的 30 秒结果继续作为历史基线。v58 的整数搜索会在长时限下扩大子进程预算和 LP 调用上限，并在剩余时间做随机舍入。v58 尚未完成 MIPLIB 全量终评。v59 和 v60 仅评测连续线性规划。

## MIPLIB 全量对照

**[RSI v61 · 整数装箱与稀疏混合整数规划](../../rsi-v61/README.zh-CN.md)** · 按[服务器协议](../server/README.zh-CN.md)在 MIPLIB 全部 240 题上以 v57 为基线通过验收，每次限时 30 秒，各跑三次。经核验的可行解从 110 题增至 128 题，有限下界从 172 题增至 205 题，最优证明从 14 题增至 20 题，没有失去任何结论。HiGHS 依次为 159、203 和 32 题。下文 v57 的 30 秒成绩来自旧的个人电脑，不能与这次会话比较。

**30 秒 · v57 搜索流程** · MIPLIB 2017 Benchmark v2 全量 240 题，使用 `--time-limit 30`。OA 两次都找到可行解的有 **112** 题，两次都证明最优的有 **14** 题。同轮独立运行的 HiGHS 为 **165** 和 **37** 题。OA 的 352 份证书全部从原件复验通过。

| 240 题中两次都成立 | OA 10 秒 | OA 30 秒 | HiGHS 10 秒 | HiGHS 30 秒 |
| --- | ---: | ---: | ---: | ---: |
| 有可行解 | 104 | 112 | 124 | 165 |
| 距参考值不超过 1% | 31 | 35 | 47 | 77 |
| 距参考值不超过 10% | 55 | 62 | 81 | 119 |
| 证明最优 | 14 | 14 | 19 | 37 |
| 未终结 | 224 | 224 | 220 | 202 |

时限从 10 秒放宽到 30 秒，HiGHS 的收益远大于 OA。OA 多 8 题有可行解，最优题数没有变化。HiGHS 多 41 题有可行解，多 18 题证明最优。OA 接受的 176 题中，135 题两次运行都在 15 秒内结束，其中 119 题没有终结。这些运行按工作量上限提前停止，没有用上放宽的时限。另有 64 题因规模超限或被拒收而没有进入搜索。

双方都有方案的 106 题中，HiGHS 成本更低 72 题，OA 更低 14 题，持平 20 题。只有 HiGHS 有方案的 59 题，只有 OA 有方案的 6 题。偏移几何平均耗时 OA 为 26.93 秒，HiGHS 为 25.80 秒。

两列 HiGHS 的差别有两个来源。30 秒运行用第二版采集器，被强制终止的运行保留了已报告的方案，共 26 次，涉及 16 题。HiGHS 新增可行的 41 题中有 12 题靠这类方案计入。另有 64 次运行在终止前没有报告方案，涉及 35 题。其中 6 题在 10 秒下有下界，这次没有保留。

OA 可执行文件是 v57 源码加上 `--time-limit` 选项，SHA-256 为 `44e11de81ed8d324…`。不带该选项时，它在抽查的 4 题上与 v57 发布包给出相同的状态和目标值。

30 秒 · [CSV](miplib-v57-30s.csv) · [JSON](miplib-v57-30s.json) · [960 次运行记录](miplib-v57-30s.jsonl.xz)

**10 秒 · [v57 · 在混合整数规划中识别匹配结构](../../rsi-v57/README.zh-CN.md)** · MIPLIB 2017 Benchmark v2 全量 240 题中，默认 CLI 两次都找到可行解的有 104 题，两次都证明最优的有 14 题。v56 打包复测为 95 和 13 题。与 v57 同轮独立运行的 HiGHS 为 124 和 19 题。

233 题有参考目标值。成本与参考值相差不超过 1% 的，v57 有 31 题，HiGHS 有 47 题。放宽到 10%，分别为 55 题和 81 题。双方都有方案的 90 题中，HiGHS 成本更低 58 题，OA 更低 17 题，持平 15 题。偏移几何平均耗时 OA 为 9.31 秒，HiGHS 为 9.38 秒，都接近 10 秒时限。这一轮 HiGHS 有 109 次运行被强制终止且没有保留方案，涉及 58 题。上面的 30 秒运行已改为保留。

10 秒 · v57 · [CSV](miplib-v57.csv) · [JSON](miplib-v57.json) · [960 次运行记录](miplib-v57.jsonl.xz)

### 历史评测

默认 CLI 在 240 题中两次都给出可行解的题数从 v55 的 72 增至 v56 的 96，精确最优从 8 增至 13。v56 同轮的独立 HiGHS 分别有 124 和 18。共 1,920 次启动，OA 两轮合计 532 份证书从原件复验通过。[方法、退步与复现](../../rsi-v56/README.zh-CN.md)。

v55 · [CSV](miplib-v55.csv) · [JSON](miplib-v55.json) · [960 次运行记录](miplib-v55.jsonl.xz)

v56 · [CSV](miplib-v56.csv) · [JSON](miplib-v56.json) · [960 次运行记录](miplib-v56.jsonl.xz)

v56 打包后复测同一组 240 题 · [CSV](miplib-v56-package.csv) · [JSON](miplib-v56-package.json) · [960 次运行记录](miplib-v56-package.jsonl.xz)

## Netlib 全量运行

v60 · 30 秒 · [逐题结果](netlib-v60-30s.csv) · [环境和汇总](netlib-v60-30s.json) · [392 次运行与证书](netlib-v60-30s.jsonl.xz) · [独立复验与变化](../../rsi-v60/README.zh-CN.md)

**v60 在 98 题中两次都证明最优的有 96 题。** v59 的 93 个最优证明全部保留，新增 `pilot`、`qap12`、`qap15`。98 题都有可行解和有限下界，全部 196 份证书独立复验通过。两道未终结题 `maros-r7` 和 `pilot87` 的差距均大于 0 且小于 0.000001%。

独立 HiGHS 报告数值最优的也有 96 题。双方共同完成 94 题，目标值在相对容差 `1e-6` 内一致。HiGHS 在两道 QAP 上四次超时，另两题给出了数值最优。两次均在 1 秒内终结的有 OA 84 题、HiGHS 93 题。偏移几何平均耗时分别为 0.812 和 0.489 秒。[相对 v59 的逐题变化](../../rsi-v60/summary.json)

v59 · 30 秒 · [逐题结果](netlib-v59-30s.csv) · [环境和汇总](netlib-v59-30s.json) · [392 次运行与证书](netlib-v59-30s.jsonl.xz) · [独立复验与变化](../../rsi-v59/README.zh-CN.md)

**OA 在 98/98 题上两次都有可行解和有限下界。** v57 的 91 个最优证明全部保留，新增 `dfl001` 和 `stocfor3`，共 93 个。另有 3 题的可证差距低于 0.002%，`qap12` 和 `qap15` 均为 100%。独立 HiGHS 两次均报告数值最优 96 题，在两道 QAP 上四次超时。共同最优的 93 题目标值在相对容差 `1e-6` 内一致。v59 导出的 196 份证书全部经过独立复验。

偏移几何平均耗时 OA 为 1.228 秒，HiGHS 为 0.491 秒。1 秒内两次均终结的题数分别为 78 和 93。v57 在这一时限内完成了 83 题。两版的逐题增减见[对照摘要](../../rsi-v59/summary.json)。

v57 · 30 秒 · [逐题结果](netlib-v57-30s.csv) · [环境和汇总](netlib-v57-30s.json) · [392 次运行与证书](netlib-v57-30s.jsonl.xz)

使用 v57 求解流程和 `--time-limit 30`，两种口径分别统计。OA **91/98** 两次均精确证明最优，182 份最优证书和 2 份仅有下界的证书均通过复验。dfl001、maros-r7、pilot、pilot87、qap12 和 stocfor3 两次都没有给出声明，qap15 只给出下界。独立 HiGHS **96/98** 两次均报告数值最优，qap12、qap15 两次均超时。共同完成的 91 题目标值在相对容差 `1e-6` 内一致。两个求解器终结的题数都与 10 秒时相同。偏移几何平均耗时 OA 为 1.44 秒，HiGHS 为 0.48 秒，未终结的运行按 30 秒计费。1 秒内两次都证明最优的题数分别为 83 和 93。COPT 未测。

10 秒试跑 · [逐题结果](netlib.csv) · [环境和汇总](netlib.json) · [392 次运行与证书](netlib.jsonl.xz)

使用 v55 Release 默认配置，两种口径分别统计。OA **91/98** 两次均精确证明最优，182 份证书全部复验通过。另 5 题未给出声明，2 题被拒收。独立 HiGHS **96/98** 两次均报告数值最优，qap12、qap15 两次均超时。共同完成的 91 题目标值在相对容差 `1e-6` 内一致。COPT 未测。这次试跑验证了评测流程，无法据此判断其他赛道的胜负。偏移几何平均耗时 OA 为 0.92 秒，HiGHS 为 0.34 秒。1 秒内两次都证明最优的题数分别为 80 和 93。

Netlib 的 `rounded_optimum` 来自历史主表，误差可能超过末位舍入，STANDGUB 无参考值。按 `|v-r|/max(1,|r|) ≤ 1e-6` 检查两次最优值，OA 有 82/90 符合，HiGHS 有 84/95 符合。双方在 80bau3b、e226、ganges、greenbea、greenbeb、nesm、pilot.we、scrs8 都与主表有偏差。HiGHS 另有 pilot、pilot87 和 stocfor3。原参考值保留，逐题标注 `differs`。可对照 [Netlib 附注](https://netlib.org/lp/data/readme)的不同求解器结果及目标常数约定。

**参考值订正。** 题单中有 17 个参考值有误：Netlib 11 个，Maros–Mészáros 3 个，QPLIB 2 个，TSPLIB 1 个。[corrections.csv](corrections.csv) 逐项列出原值、订正值、原因和依据。题单和已发布的报告保留原值，表格仍可复现。此后的新报告改用订正值。订正不涉及 MIPLIB。

## 从仓库根目录复现

Python 3.10 及以上。首条命令只核验已提交清单、协议、归档摘要及重建的试跑表，无需网络。完整准备需要 NumPy、COCO 和能读取 XML100 的 bsdtar（macOS 系统 tar 或 Linux 的 libarchive-tools）。核验的输入共 10,043,880,475 字节，含生成描述符。请为压缩缓存、导出及日志另留空间。

```sh
python3 -S -m tools.benchmarks.final_eval check
python3 -m venv artifacts/final-env
artifacts/final-env/bin/python -m pip install numpy==2.2.6 coco-experiment==2.8.2 highspy==1.10.0
artifacts/final-env/bin/python -m tools.benchmarks.final_eval prepare
artifacts/final-env/bin/python -m tools.benchmarks.final_eval verify
```

只评一个赛道时，给 prepare 和 verify 加上如 `--track lp`。以下命令分别用原始输入复验证书和发起新的全量对跑。输出目录必须是新目录。测试可选的整数搜索可给 run 添加 `--adaptive`。run 默认使用 30 秒标准档，10 秒快速档添加 `--tier quick`。保留 trials.jsonl.gz、results.csv 和 summary.json。

```sh
cargo build --release --locked -p optimize-cli --bin optimize-anything
python3 -S -m tools.benchmarks.final_eval replay --track lp --journal docs/benchmarks/final/netlib.jsonl.xz --checker target/release/optimize-anything
python3 -S -m tools.benchmarks.final_eval run --track lp --binary target/release/optimize-anything --python artifacts/final-env/bin/python --output artifacts/final-eval/lp-new
```
