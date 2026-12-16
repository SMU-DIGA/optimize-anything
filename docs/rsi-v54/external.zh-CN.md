# v54 在 12 道新增多维背包题上的表现

[English](external.md) · [协议](external-protocol.json) · [汇总](external.json) · [逐题结果](external.csv) · [72 次运行与证书](external-trials.jsonl.gz)

**v54 通过这类题的[预设验收条件](https://github.com/SMU-DIGA/optimize-anything/commit/9cf274abe815cb2438a6099d4c5ccc684ab44364)。** 全部 12 题的可证下界均有提升。5 项资源约束组的 6 题全部证明最优，10 项资源约束组的 6 题仍有差距。两版同时稳定取得上下界的 12 道题中，平均可证差距从 0.750511% 降至 0.184209%，中位数从 0.644246% 降至 0.063480%。CLI 默认策略保持不变。

| 求解器 | 方案 | 下界 | 最优 | 差距 ≤ 1% | 达到或超过参考利润 | 平均差距 | 最大差距 | 耗时中位数 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| v53 `--adaptive` | 12 | 12 | 0 | 10 | 3 | 0.7505% | 1.8427% | 5581 ms |
| v54 `--adaptive` | 12 | 12 | 6 | 12 | 12 | 0.1842% | 0.7421% | 4157 ms |
| HiGHS 1.10.0 | 12 | 12 | 4 | 11 | 9 | 0.3635% | 1.0408% | 8728 ms |

OA 按精确最优证明计数，HiGHS 按数值最优计数。全部 48 次 CLI 运行按时完成，证书逐份通过精确复验。HiGHS 的 24 次运行中有 16 次触及内部时限。[原始存档](external-trials.jsonl.gz)中共有 24 份不同的 CLI 证书。v54 的 24 次运行均使用了二元核心证书。

**与 v53 相比**，v54 在 9 题上取得更高利润，3 题持平。**与 HiGHS 相比**，v54 在 3 题上利润更高，9 题持平，利润上限有 8 题更紧、4 题持平。方案利润与上限各取两次运行中较差的结果。

## 差距集中在哪些题

v54 最大差距出现在 mknapcb4-4。方案利润为 22,772，达到公开可行值，但证书给出的利润上限为 22,941，仍有 169 个单位的差距。10 项资源约束组的平均差距从 0.961% 降至 0.368%，HiGHS 报告 0.611%。

每格列出**方案利润 / 利润上限**。方案利润越高越好，上限越低越好。表中 HiGHS 数字取整显示，[CSV](external.csv)保留原始最小化形式的上下界。

| 题目 | 资源数 | 容量比例 | 公开可行利润 | v53 | v54 | HiGHS |
|---|---:|---:|---:|---:|---:|---:|
| mknapcb1-2 | 5 | 0.25 | 24274 | 24274 / 24459 | 24274 / 24274 | 24274 / 24274 |
| mknapcb1-7 | 5 | 0.25 | 25591 | 25521 / 25726 | 25591 / 25591 | 25591 / 25591 |
| mknapcb1-13 | 5 | 0.50 | 41968 | 41880 / 42121 | 41968 / 41968 | 41959 / 42093 |
| mknapcb1-12 | 5 | 0.50 | 42545 | 42457 / 42656 | 42545 / 42545 | 42466 / 42626 |
| mknapcb1-25 | 5 | 0.75 | 61091 | 61005 / 61244 | 61091 / 61091 | 61091 / 61091 |
| mknapcb1-21 | 5 | 0.75 | 59822 | 59799 / 59942 | 59822 / 59822 | 59822 / 59822 |
| mknapcb4-4 | 10 | 0.25 | 22772 | 22694 / 23019 | 22772 / 22941 | 22772 / 23009 |
| mknapcb4-9 | 10 | 0.25 | 22511 | 22359 / 22771 | 22511 / 22629 | 22511 / 22736 |
| mknapcb4-16 | 10 | 0.50 | 42995 | 42995 / 43273 | 42995 / 43165 | 42995 / 43244 |
| mknapcb4-12 | 10 | 0.50 | 42344 | 42164 / 42518 | 42344 / 42430 | 42344 / 42481 |
| mknapcb4-22 | 10 | 0.75 | 58978 | 58978 / 59192 | 58978 / 59107 | 58978 / 59159 |
| mknapcb4-26 | 10 | 0.75 | 61437 | 61224 / 61617 | 61437 / 61515 | 61336 / 61591 |

**两组题的耗时变化方向相反。** 5 项资源约束组全部 6 题快于 v53，组内中位用时从 4.80 秒降至 0.25 秒。10 项资源约束组全部 6 题慢于 v53，中位用时从 6.68 秒升至 7.70 秒。12 题逐题配对的 v54/v53 耗时比中位数为 0.668。v54 的 12 题均快于 HiGHS，耗时比中位数为 0.510。每题取两次运行耗时的中位数。三方分批运行，机器负载和并发影响计时。

## 独立选题

J. E. Beasley 的 [OR-Library 题型说明](https://people.brunel.ac.uk/~mastjjb/jeb/orlib/mknapinfo.html)给出了二元利润最大化模型和三档容量比例。我们采用 [mknapcb1](https://people.brunel.ac.uk/~mastjjb/jeb/orlib/files/mknapcb1.txt) 的 5 项资源约束组和 [mknapcb4](https://people.brunel.ac.uk/~mastjjb/jeb/orlib/files/mknapcb4.txt) 的 10 项资源约束组。每题 100 件物品，每个文件按顺序分为三个区段，每段 10 题，容量比例依次为 0.25、0.50 和 0.75。

[协议](external-protocol.json)在计时前固定了输入摘要、顺序、运行选项和评分规则。候选程序在接触这批测试输入前冻结。[采集脚本](../../tools/benchmarks/external54.py)先排除 [v53 用过的题](../rsi-v53/external.zh-CN.md)。题名序号从 1 开始。对每个区段的剩余题名，在前面加上 ASCII 字符串 `oa-v54-knapsack/`，按 SHA-256 升序选取前两题。所有 MPS 文件的摘要与 v43、v53 公开测试均不同。两组都来自同一题型，不能据此推断一般混合整数规划或物品数量更大时的表现。

将利润取负后最小化成本。求解器只收到匿名 MPS 文件，不提供参考值或初始解。[Chu 和 Beasley 的结果表](https://people.brunel.ac.uk/~mastjjb/jeb/orlib/files/mkcbres.txt)从 0 开始编号。第一张表列出该研究找到的可行利润，新方案可以超过该值。如果可证成本下界高于参考利润的相反数，就会发生冲突。

## 计时前固定的规则

- 每个求解器每题两次冷启动，两个并行队列，每个求解进程单线程。每次 10 秒含启动、读入、求解、导出和退出。独立 HiGHS 1.10.0 预留 1.3 秒退出，要求相对和绝对 MIP 差距均为零，可行性容差为 1e-6。
- 每份 CLI 证书在计时外由独立进程复验。发布时再用原始输入逐份做精确有理数复验。与 HiGHS 数值结果比较时采用 `1e-6 × max(1, |对照值|)` 容差。
- 只计两次均按时取得的结果。采用较高成本 U 和较低下界 L，差距百分比为 `100 × |U − L| / max(1, |U|)`。只在两个 CLI 版本同时稳定给出上下界的同一批题上比较平均值和中位数。所有失败记录保留。
- 每道题须分别保留 v53 已取得的方案、下界、差距不超过 1% 和最优四项达标记录。任一可比成本升幅不得超过 1%。共同题集须非空、平均差距严格下降，且各次运行的上下界与公开可行值之间没有冲突。每组至少改善两题。成本降低或下界提高计一次改善，反向变化计一次退步，同一题可同时计入两者。改善题数须严格多于退步题数。

## 复现

前两条命令可离线运行。完整复验须按 [OR-Library 条款](https://people.brunel.ac.uk/~mastjjb/jeb/orlib/legal.html)将三个文件下载到本地缓存。最后一条命令可将匿名 MPS 输入导出至新目录。

```sh
python3 -S -m tools.benchmarks.external54 --check
python3 -S tests/benchmarks/test_external54.py
python3 -S -m tools.benchmarks.external54 --download
python3 -S -m tools.benchmarks.external54 --replay
python3 -S -m tools.benchmarks.external54 --export /tmp/oa54-models
```

重新计时需要新的缓存、[CLI 数值环境](../rsi-v42/README.zh-CN.md)和[对照求解器环境](../comparison/README.zh-CN.md)。将 `$V53` 和 `$V54` 指向冻结版可执行文件。[汇总](external.json)中记录了二进制摘要。摘要不同的版本须单独做实验。可选的交叉检查在计时前用两套 MPS 解析器逐项核对模型。

```sh
cache=artifacts/v54/external-repeat
python3 -S -m tools.benchmarks.external54 --cache "$cache" --download
"$OA_MPS_PYTHON" -m tools.benchmarks.external54 --cache "$cache" --crosscheck
python3 -m tools.benchmarks.external54 --cache "$cache" --collect v53 --binary "$V53"
python3 -m tools.benchmarks.external54 --cache "$cache" --collect highs
python3 -m tools.benchmarks.external54 --cache "$cache" --collect v54 --binary "$V54"
```
