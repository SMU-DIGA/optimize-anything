# 文档与仓库导航

[English](README.md) · **简体中文** · [项目介绍](../README.zh-CN.md) · [开发计划](plan.zh-CN.md)

我们研究经典优化问题的求解算法和结果核验方法。可以先找到自己要做的决策，再了解命令行工具支持的模型以及能给出哪些证明。

| 文件 | 用途 |
| --- | --- |
| [项目介绍](../README.zh-CN.md) | 了解产品，用示例完成一次求解与复验 |
| [产品与开发计划](plan.zh-CN.md) | [用户看到什么，怎么用](plan.zh-CN.md#用户看到什么怎么用) · [求解器如何更新](plan.zh-CN.md#求解器如何更新) |
| [首页生成器](../tools/project_page.py) | 修改[页面组件](../tools/project/)，按[部署指南](deployment.zh-CN.md)重新生成中英文首页 |

## 使用求解器

从[使用指南](guide.zh-CN.md)和[示例模型](../examples/)开始。[结果保证](optimization-guarantees.md)介绍如何解读求解结论，[形式化验证](formal-verification.md)说明 Lean 证明覆盖哪些内容以及如何复验。

| 要做的决策 | 命令行支持的模型与示例 |
| --- | --- |
| 生产多少，运往哪里？ | 线性规划用于[生产计划](../examples/production.json)与[运输](../examples/transport.json) |
| 选哪些项目，启用哪些设施？ | 混合整数线性规划用于[项目选择](../examples/projects.json)与[设施选址](../examples/facility.json) |
| 成本是二次函数时，资源怎么分配？ | [凸二次规划](../examples/quadratic.json) |
| 存在多个局部最小值时，能否给出全局最优值的范围？ | [有界非凸多项式](../examples/nonconvex.json) |
| 选哪些物品，谁负责哪项任务，按什么顺序访问各地？ | [背包](../examples/knapsack.json)、[指派](../examples/assignment.json)与[旅行商](../examples/tsp.json) |

## 查找实验

研究工具还会测试其他算法和更大规模的问题。[开发计划](plan.zh-CN.md)区分了实验结果和准备纳入命令行工具的改进。

| 想了解什么 | 报告与证据 |
| --- | --- |
| 能用分支切割证明最优吗？ | [v43 公开题实验](rsi-v43/README.zh-CN.md) · [逐题结果](rsi-v43/external.csv) · [证书复验](rsi-v43/external.zh-CN.md) |
| 每轮 RSI 改进了什么 | [实验记录](rsi.md) · [交互报告](rsi.html) · [前四轮数据与图表](rsi-history/) |
| 多久能拿到可核验的答案 | [限时证明曲线](benchmarks/deadlines.zh-CN.svg) · [求解与核验计时](rsi-history/quality-time.csv) · [同场求解器对照](rsi.html#peer-times) |
| RSI 的评测覆盖了哪些维度 | [评测记分卡](plan.zh-CN.md#评测记分卡) · [记分卡数据](scorecard/scorecard.json) |
| COPT、HiGHS 在同样的题上表现如何 | [对照实验](peers/README.zh-CN.md) · [逐题结果](peers/results.csv) · [实验协议](peers/protocol.json) |
| RSI 在新增公开题上还有提升吗 | [四套题库与复现](benchmarks/README.zh-CN.md) · [逐题结果](benchmarks/results.csv) · [MIPLIB 读取诊断](benchmarks/mip-diagnostics.csv) |
| 车辆路径还能缩短多少 | [第 22、23 轮](rsi-v23/README.zh-CN.md) · [路线质量和下界](rsi-v23/curves.zh-CN.svg) · [PyVRP 对照](rsi-v23/peers.csv) |
| 旅行商路线是否最短 | [第 20、21 轮](rsi-v21/README.zh-CN.md) · [路线对比](rsi-v21/tours.zh-CN.svg) · [证明与耗时](rsi-v21/curves.zh-CN.svg) · [逐题结果](rsi-v21/results.csv) |
| 整数分支能否改善下界和可行解 | [第 17 至 19 轮](rsi-v19/README.zh-CN.md) · [解质量和耗时](rsi-v19/curves.zh-CN.svg) · [逐题结果](rsi-v19/results.csv) |
| Netlib 能精确证明多少题最优 | [第 15、16 轮](rsi-v16/README.zh-CN.md) · [限时成绩](rsi-v16/curves.zh-CN.svg) · [逐题结果](rsi-v16/results.csv) |
| 新的整数解离最优值有多远 | [第 13、14 轮](rsi-v14/README.zh-CN.md) · [解质量和耗时](rsi-v14/curves.zh-CN.svg) · [逐题结果](rsi-v14/results.csv) |
| 更大规模的 MIPLIB 题能否给出可核验的解 | [第 11、12 轮](rsi-v12/README.zh-CN.md) · [进展与耗时](rsi-v12/curves.zh-CN.svg) · [参考值差距](rsi-v12/reference.csv) |
| 混合整数解改善后还差多少 | [第 10 轮](rsi-v10/README.zh-CN.md) · [MIPLIB 对照](rsi-v10/results.csv) · [规模曲线](rsi-v10/curves.zh-CN.svg) · [分支定理](project/MixedV10.lean) |
| 能复核哪些线性规划边界 | [第 9 轮](rsi-v9/README.zh-CN.md) · [Netlib 与带变量界的新题](rsi-v9/results.csv) · [规模曲线](rsi-v9/curves.zh-CN.svg) · [Lean 示例](rsi-v9/example.lean) |
| 新增整数证明是否也改善了解 | [第 8 轮](rsi-v8/README.zh-CN.md) · [装填结果](rsi-v8/results.csv) · [规模曲线](rsi-v8/curves.zh-CN.svg) · [剪枝定理](project/PackingV8.lean) |
| 整数解最多还能改善多少 | [第 7 轮](rsi-v7/README.zh-CN.md) · [上下界](rsi-v7/results.csv) · [规模曲线](rsi-v7/curves.zh-CN.svg) · [Lean 区间证明](rsi-v7/example.lean) |
| 哪些线性规划已经证明最优 | [第 6 轮](rsi-v6/README.zh-CN.md) · [同机对照](rsi-v6/results.csv) · [规模曲线](rsi-v6/curves.zh-CN.svg) · [Lean 示例](rsi-v6/example.lean) |
| 哪些背包问题已经证明最优 | [第 5 轮](rsi-v5/README.zh-CN.md) · [逐次运行记录](rsi-v5/paired.csv) · [Lean 示例](rsi-v5/example.lean) |
| 不同组合优化算法怎么比较 | [旅行商、指派与背包](rsi-tracks/README.zh-CN.md) · [项目调度](rsi-validation/schedule-summary.csv) · [车辆路径](benchmarks/cvrp/README.zh-CN.md)及其[耗时曲线](benchmarks/cvrp/coverage.zh-CN.svg)与[下界](benchmarks/cvrp/results.csv) |
| 评估次数有限时，参数调优的效果如何 | [COCO / BBOB 黑盒优化实验](rsi-validation/README.zh-CN.md#600-个-coco-bbob-问题) · [实测结果](rsi-validation/bbob-summary.json) |
| 题型和规模如何影响结果 | [五条求解路线](rsi-tracks/README.zh-CN.md) · [1,500 题扩展验证](rsi-validation/README.zh-CN.md) · [规模曲线](rsi-validation/curves.zh-CN.svg) |
| 与其他求解器在公开题上差距多大 | [规模测试](scaling/README.md) · [扩展评测](scaling/expanded/README.md) · [商业求解器对照](scaling/commercial/README.zh-CN.md) |

[v4 搜索计时表](rsi-search-v4.csv)和 [v4 默认参数对照表](rsi-defaults-v4.csv)保留在本目录，供[已冻结的对照脚本](../tools/rsi/track_control.py)按原路径读取。

## 参与开发

| 要做的事 | 入口 |
| --- | --- |
| 修改求解器 | [Rust 模块](../crates/) · [命令行](../crates/optimize-cli/) · [证书检查器](../crates/solver-checker/) · [Lean 证明](../proofs/) |
| 运行实验 | [RSI 工具](../tools/rsi/) · [候选补丁](../tools/rsi/candidates/) · [规模评测工具](../tools/scaling/) |
| 运行测试 | [命令行与安装](../tests/cli/) · [证明](../tests/proofs/) · [RSI](../tests/rsi/) · [规模评测](../tests/scaling/) · [文档](../tests/public_docs_smoke.py) |
| 更新网站 | [首页各板块](../tools/project/) · [RSI 报告模板与图表](../tools/rsi/reports/) · [站点资源](project/) · [部署指南](deployment.zh-CN.md) |
| 发布版本 | [发布指南](releasing.md) · [脚本](../scripts/) · [GitHub Actions](../.github/workflows/) |

请从仓库根目录执行命令。本地实验输出放在 `artifacts/`，Cargo 构建产物放在 `target/`。Git 会忽略这两个目录。
