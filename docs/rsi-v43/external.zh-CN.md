# 如何复核 v43 公开题对照

[English](external.md) · [冻结协议](external-protocol.json) · [逐次记录](external-trials.jsonl.gz) · [逐题结果](external.csv) · [汇总](external.json)

## 公开题从哪里来

题目来自 J. E. Beasley 在布鲁内尔大学维护的 [OR-Library](https://people.brunel.ac.uk/~mastjjb/jeb/info.html)。[题库使用条款](https://people.brunel.ac.uk/~mastjjb/jeb/orlib/legal.html)列出 MIT 许可。下载程序直接向大学网站获取 7 份原始文件，逐份核对 SHA-256 后存入本机缓存。仓库提供转换代码、文件摘要、测量结果及证书。

计时前固定三个目录各自列出的第一组完整题目。在 v43 之前的仓库内未检索到这 16 题的使用记录。早期实验用过另一道普通指派题 `assign100`。各组题目之间有相似性，样本也小，此次成绩只适合评估向这三组题的迁移，不能外推到大型通用整数规划。

| 题组 | 数据与建模口径 | 变量数 |
|---|---|---:|
| [有容量限制的仓库选址](https://people.brunel.ac.uk/~mastjjb/jeb/orlib/capinfo.html) | 第 IV 组 `cap41` 至 `cap44`。二元变量决定是否开仓。每个客户在各仓的需求分配比例之和为 1，按需求量折算的出货量不能超过已开仓的容量。分配费用按整单报价。 | 16 个二元、800 个连续 |
| [广义指派](https://people.brunel.ac.uk/~mastjjb/jeb/orlib/gapinfo.html) | `gap1` 全部 5 题。将 15 项任务逐一分给 5 名执行人之一，每人受到资源预算限制。 | 75 个二元 |
| [多维背包](https://people.brunel.ac.uk/~mastjjb/jeb/orlib/mknapinfo.html) | `mknap1` 全部 7 题。在多种资源同时受限时挑选项目。 | 6–50 个二元 |

转换时保留原始十进制数值，后两组最大化目标取负号转为最小化。求解器只收到匿名模型。参考值取自 [capopt](https://people.brunel.ac.uk/~mastjjb/jeb/orlib/files/capopt.txt)、广义指派目录中最大化问题的结果表和多维背包题头。达到参考值不能替代最优性证明。若与参考值或另一轮测量出现矛盾，验收不通过。

## 如何读表

三个引擎分别对相同 MPS 字节执行 2 次冷启动，单个求解线程，两条并行队列。每次限时 10 秒，包含启动、读入、求解、导出和退出。CLI 在计时之外再启动独立进程核验证书。各批次运行时段不同，时间仅供参考。基线为 v42 默认模式，候选为 v43 的 `--tree` 模式。独立运行的 HiGHS 1.10.0 预留 1.3 秒退出，按数值容差报告。

每题取两次中较高的成本 U 和较弱的下界 L。任何一次超时或缺失的结果都会失去对应端点。相对差距按 `abs(U-L) / max(1,abs(U))` 计算。验收使用两个版本均稳定具备双端点的共同题目，各引擎单独汇总时使用各自能计算差距的题目。胜负从 v43 视角记录，下界胜出表示更高。涉及 HiGHS 的数值比较容差为 `1e-6 * max(1,abs(对照值))`，两版 CLI 直接比较有理数。

`v43_proof_nodes`、`v43_proof_depth` 和 `v43_proof_cuts` 三列以竖线分隔两次记录，只统计导出的证明树。根深度为 0。节点数为 0 表示保留了其他证书。求解器搜索过的节点未必全部写入证明。

## 复验

在仓库根目录使用 Python 3.10 及以上版本。第一条命令可离线执行，无需题目缓存或求解器。第二条下载缺失文件，第三条仅用标准库重建模型并复验全部 CLI 证书。可选的第四条将模型导出到一个新目录。

```sh
python3 -S -m tools.benchmarks.external43 --check
python3 -S -m tools.benchmarks.external43 --download
python3 -S -m tools.benchmarks.external43 --replay
python3 -S -m tools.benchmarks.external43 --export /tmp/oa43-models
```

重新计时请另建缓存，使用 [v42 数值环境](../rsi-v42/README.zh-CN.md)及[固定的对照求解器环境](../comparison/README.zh-CN.md)。采集程序核对记录中的可执行文件摘要，重新构建后摘要不同需要另做实验。可选的解析交叉检查使用装有 HiGHS 的 Python 环境。

```sh
cache=artifacts/v43/external-repeat
python3 -S -m tools.benchmarks.external43 --cache "$cache" --download
"$OA_MPS_PYTHON" -m tools.benchmarks.external43 --cache "$cache" --crosscheck
python3 -m tools.benchmarks.external43 --cache "$cache" --collect v42 --binary "$V42"
python3 -m tools.benchmarks.external43 --cache "$cache" --collect highs
python3 -m tools.benchmarks.external43 --cache "$cache" --collect v43 --binary "$V43"
```

## 分支和割分别贡献了多少？

这项[事后诊断](depth.json)在计分结束后使用同一批 16 道题。四种搜索各自从 v42 第一次的方案开始，v42 两次的成本逐题一致。将每次提出的下界与 v42 两次中较弱的下界比较，保留更强者。允许加割的三组都在有条件时复用 v42 第一次留下的余量覆盖割。[64 份候选证书](depth-trials.jsonl.gz)均已对原始 MPS 字节复验。[逐题表格](depth.csv)也列出了较弱的候选值。

| 搜索方式 | 节点上限 | 精确证明最优 | 差距 ≤ 1% | LP 调用总次数 |
|---|---:|---:|---:|---:|
| 保留 v42 原结果 | — | 1 | 8 | — |
| 根节点加割，最多二分一次 | 3 | 4 | 13 | 77 |
| 多层分支，不加割 | 255 | 12 | 14 | 1,870 |
| 多层分支，只在根节点加割 | 251 | 14 | 16 | 1,077 |
| 还在初期子节点寻找全局有效割 | 243 | 15 | 16 | 575 |

每项组件搜索的保护时限为 30 秒，均未触发。统计的是 `Highs.run` 调用次数。多层搜索每题最多调用 255 次，但实际工作量和单次调用成本不同，节点上限也影响结果。这些数据不能用来计算提速倍数，不参与原验收。

相比只在根节点加割，子节点继续寻找割的下界 1 胜、1 负、14 平。广义指派题 `gap1-5` 中，根节点加割组调用 254 次后下界为 −327，子节点继续找割后只用 26 次就证明了成本 −326 最优。多维背包题 `mknap1-6` 则相反，两种加割方案都在调用 254 次后触及节点上限，下界依次为 −10,621 和 −10,630。不加割时用 213 次就证明了成本 −10,618 最优。原 CLI 的节点上限不同，归档下界为 −10,629。

```sh
python3 -S -m tools.benchmarks.depth43 --check
python3 -S -m tools.benchmarks.depth43 --replay
"$OA_MPS_PYTHON" -m tools.benchmarks.depth43 --collect artifacts/v43/new-diagnostic
```

第一条命令可离线核对统计，后两条需要下载好的题目。最后一条重新运行搜索，输出目录须为新目录。
