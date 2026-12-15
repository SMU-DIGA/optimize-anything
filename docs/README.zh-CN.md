# 文档与仓库导航

[English](README.md) · **简体中文** · [项目介绍](../README.zh-CN.md) · [开发计划](plan.zh-CN.md)

| 文件 | 用途 |
| --- | --- |
| [项目介绍](../README.zh-CN.md) | 了解产品，用示例完成一次求解与复验 |
| [开发计划](plan.zh-CN.md) | 查看已完成和待办任务，更新阶段与验收条件 |
| [项目网页源码](project/index.zh-CN.html) | 编辑网页正文，按[部署指南](deployment.zh-CN.md)从开发计划生成任务列表 |

## 使用求解器

从[使用指南](guide.zh-CN.md)和[示例模型](../examples/)开始。[结果保证](optimization-guarantees.md)介绍如何解读求解结论，[形式化验证](formal-verification.md)说明 Lean 证明覆盖哪些内容以及如何复验。

## 查找实验

| 想了解什么 | 报告与证据 |
| --- | --- |
| 每轮 RSI 改进了什么 | [实验记录](rsi.md) · [交互报告](rsi.html) · [前四轮数据与图表](rsi-history/) |
| 车辆路径启发式算法离已知最好方案有多远 | [CVRPLIB X 全部 100 题](benchmarks/cvrp/README.zh-CN.md) · [质量与耗时曲线](benchmarks/cvrp/coverage.zh-CN.svg) · [逐题结果与下界](benchmarks/cvrp/results.csv) |
| RSI 在新增公开题上还有提升吗 | [四套题库与复现](benchmarks/README.zh-CN.md) · [逐题结果](benchmarks/results.csv) · [MIPLIB 读取诊断](benchmarks/mip-diagnostics.csv) |
| 混合整数解改善后还差多少 | [第 10 轮](rsi-v10/README.zh-CN.md) · [MIPLIB 对照](rsi-v10/results.csv) · [规模曲线](rsi-v10/curves.zh-CN.svg) · [分支定理](project/MixedV10.lean) |
| 能复核哪些线性规划边界 | [第 9 轮](rsi-v9/README.zh-CN.md) · [Netlib 与带变量界的新题](rsi-v9/results.csv) · [规模曲线](rsi-v9/curves.zh-CN.svg) · [Lean 示例](rsi-v9/example.lean) |
| 新增整数证明是否也改善了解 | [第 8 轮](rsi-v8/README.zh-CN.md) · [装填结果](rsi-v8/results.csv) · [规模曲线](rsi-v8/curves.zh-CN.svg) · [剪枝定理](project/PackingV8.lean) |
| 整数解最多还能改善多少 | [第 7 轮](rsi-v7/README.zh-CN.md) · [上下界](rsi-v7/results.csv) · [规模曲线](rsi-v7/curves.zh-CN.svg) · [Lean 区间证明](rsi-v7/example.lean) |
| 哪些线性规划已经证明最优 | [第 6 轮](rsi-v6/README.zh-CN.md) · [同机对照](rsi-v6/results.csv) · [规模曲线](rsi-v6/curves.zh-CN.svg) · [Lean 示例](rsi-v6/example.lean) |
| 哪些背包问题已经证明最优 | [第 5 轮](rsi-v5/README.zh-CN.md) · [逐次运行记录](rsi-v5/paired.csv) · [Lean 示例](rsi-v5/example.lean) |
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
