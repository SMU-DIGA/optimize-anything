# 外部求解器覆盖核验

[English](coverage.md) · [固定赛道](protocol.json) · [核验代码](../../../tools/benchmarks/final_coverage.py)

**核验通过仅表示每次计划内的尝试都有终态记录。** 即使全部报错，日志也可能通过。核验始终返回 `coverage_only=true` 和 `publishable=false`。日志由适配器自行填报。发布性能结论前，仍须独立核实实际进程、输入、计时、解、界和证明。

## 跑完整条赛道

输入准备好后，在仓库根目录执行导出，指定一个新目录。将 `example` 替换为对照求解器的标识，如 `highs` 或 `copt`。标识长 1–32 个字符，由 ASCII 小写字母、数字和连字符组成，首位必须为字母。`oa` 和 `all` 为保留名称。

```sh
python3 -S -m tools.benchmarks.final_eval export --track tsp --peer example --output artifacts/final-eval/tsp-export
```

导出目录含 `inputs/` 和 `plan.jsonl`。适配器须实际运行双方求解器并记录结果，再执行下一条命令。这两条命令本身均不调用求解器。

```sh
python3 -S -m tools.benchmarks.final_eval coverage --track tsp --peer example --journal artifacts/final-eval/tsp-trials.jsonl
```

以 TSP 为例，全部 111 道题都要跑。双方每题各冷启动两次，共 444 次。每次单线程，限时 30 秒，从进程启动计到退出，包含读写。每题按计划交替安排双方顺序。即使上次返回不支持，也要重新启动进程。求解器不得接触参考值。

## 日志格式

原样保留每个任务对象的全部字段，仅追加下表所列字段。每行一个 UTF-8 JSON 对象，含换行最多 4,096 字节。允许按完成顺序写入。核验时会根据固定赛道和对照求解器重新生成任务。每个从零开始的 `task_id` 对应固定的题目、输入相对路径、引擎、重复编号（0 或 1）、全量名单摘要和预算。漏项、重复、改变 JSON 类型、改名、额外字段和 `not_run` 都会使核验失败。

| 字段 | 要求 |
|---|---|
| `launch_id` | 每次进程启动使用唯一标识，32 位小写十六进制。 |
| `input_sha256` | 启动时实际读取的输入字节的 SHA-256。核对字节数和摘要与计划一致。BBOB 的输入为 COCO 描述文件。 |
| `engine_version` | 每个引擎固定一个发行版或构建标识，符合 `[A-Za-z0-9][A-Za-z0-9.+_-]{0,95}`。不可使用 `latest`、`main` 等浮动名称。MPS 赛道对照引擎 `highs` 固定为 HiGHS 1.10.0。 |
| `engine_sha256`、`config_sha256` | 每个引擎固定两项 SHA-256，分别计算求解器构建产物和配置的摘要，各 64 位小写十六进制。保留适配器、参数、环境和摘要对应的原始材料备查。 |
| `elapsed_ns` | 用单调时钟测量的正整数。到达外部时限时记为 `timeout`，耗时至少 10,000,000,000 纳秒。其他终态不得超过时限。 |
| `status` | 正常返回填 `completed`，外部超时填 `timeout`，运行失败填 `error`。实际被拒绝时按原因填 `unsupported_format`、`unsupported_size`、`unsupported_feature` 或 `license_limit`。正常返回本身无法证明解的质量。 |

**仅 BBOB 赛道**使用 COCO 2.8.2，保留计划中的 `coco_version`、`dimension` 和 `evaluation_limit`。另加整数字段 `evaluations`，每次尝试允许调用 0 至 `100 × dimension` 次，`completed` 至少调用一次。再加 COCO 返回的布尔值 `final_target_hit`，仅正常完成且有实际调用时可填 `true`。

核验报告按题库和引擎分别统计终态，分母保留所有失败。报告还记录构建标识与原始日志的 SHA-256。原始输出和独立核验材料请按任务与启动标识另存。后续汇报时应区分题数与尝试次数。
