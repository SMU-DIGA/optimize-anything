# v53 在 25 道新增公开混合整数规划题上的表现

[English](external.md) · [冻结协议](external-protocol.json) · [汇总](external.json) · [逐题对照](external.csv) · [150 次运行与证书](external-trials.jsonl.gz)

## 结果

**候选版未通过[预先冻结的验收规则](https://github.com/SMU-DIGA/optimize-anything/commit/b448b8e870379cbb7238b95c9ab19dd88913495e)。** 25 道题的成本与 v43 全部持平，两道题的下界各提高 1，其余下界和已有最优证明均保留。平均可证差距缩小 0.000264 个百分点。两版的中位数均为零。

| 引擎 | 方案 | 下界 | 最优 | 差距 ≤ 1% | 平均差距 | 最大差距 | 耗时中位数 |
|---|---:|---:|---:|---:|---:|---:|---:|
| v43 | 25 | 25 | 19 | 23 | 0.175605% | 1.7747% | 3021 ms |
| v53 `--adaptive` | 25 | 25 | 19 | 23 | 0.175341% | 1.7704% | 526 ms |
| HiGHS 1.10.0 | 25 | 25 | 22 | 25 | 0.054312% | 0.6408% | 272 ms |

两版 CLI 的最优数量按精确证明统计，HiGHS 按数值最优统计。100 份 CLI 证书均通过独立复验，去重后有 43 份。与 HiGHS 比较，v53 成本 21 平、4 负，最差一题高出 1.117532%。下界 19 平、6 负。HiGHS 有 6 次运行触及内部时限，每次都保留了方案和下界。

**为什么这批题无法满足至少两组改善的标准？** v43 发布包已证明所有仓库、指派和集合覆盖题最优，尚有差距的 6 道题全部属于多维背包。此次仍按原标准判定。下次应从多个题组另选独立难题，确保基线在多组都有改进空间。

| 背包题 | 已发表可行成本 | v43 成本 | v53 成本 | v43 下界 | v53 下界 | HiGHS 差距 |
|---|---:|---:|---:|---:|---:|---:|
| mknapcb1-1 | -24381 | -24281 | -24281 | -24541 | -24541 | 0.640841% |
| mknapcb1-4 | -23534 | -23271 | -23271 | -23684 | -23683 | 0.450412% |
| mknapcb1-18 | -45020 | -45020 | -45020 | -45195 | -45195 | 0.266548% |
| mknapcb1-19 | -43441 | -43235 | -43235 | -43532 | -43531 | 0.0% |
| mknapcb1-23 | -59802 | -59802 | -59802 | -59919 | -59919 | 0.0% |
| mknapcb1-28 | -61520 | -61475 | -61475 | -61643 | -61643 | 0.0% |

**如何解读耗时？** 每题取两次运行耗时的中位数，再取 25 道题的中位数，得到首表最后一列。逐题比较时，v53 比 v43 快的有 12 题，比 HiGHS 快的有 4 题。分别计算每题的耗时比值，再取中位数，v53 用时为 v43 的 1.100 倍、HiGHS 的 1.872 倍。背包和集合覆盖两组每题都比 v43 慢。这项计分后补充的描述性分析不影响验收。

## 题目选择

在任何计时开始前，先固定选题、源文件与 MPS 摘要、运行顺序、选项和验收规则。候选程序冻结后方可在这批题上计时。没有一道题与 [v43 的公开题](../rsi-v43/external.zh-CN.md)有相同的 MPS 字节。部分题目仍有很近的亲缘关系。例如，这 5 道仓库题和之前的第 IV 组共用客户需求和运费，只改变容量或开仓费。新增题型是集合覆盖。本轮只检验在这个小样本上的迁移效果。

[下载程序](../../tools/benchmarks/external53.py)按[题库条款](https://people.brunel.ac.uk/~mastjjb/jeb/orlib/legal.html)从 J. E. Beasley 维护的 [OR-Library](https://people.brunel.ac.uk/~mastjjb/jeb/info.html) 获取 14 份原始文件，逐份核对 SHA-256 后存入本机缓存。下表最后两组采用固定抽样。在各候选范围内，把 ASCII 字符串 `oa-v53-public/` 与题名拼接，计算 SHA-256，按摘要升序取前若干道。转换时保留十进制系数，最大化目标取负号转为最小化。

| 题组 | 范围与模型 | 变量数 |
|---|---|---:|
| [仓库选址](https://people.brunel.ac.uk/~mastjjb/jeb/orlib/capinfo.html) | 第 V、VI 组全部 5 题。每个客户的需求可拆分给不同仓库，开仓后才能出货，出货量受容量限制。开仓费固定，运费按整单报价。 | 16 个二元、800 个连续 |
| [广义指派](https://people.brunel.ac.uk/~mastjjb/jeb/orlib/gapinfo.html) | `gap3` 和 `gap6` 全部 10 题。每项工作交给一名执行人，在个人资源预算内最大化收益。 | 125 或 256 个二元 |
| [多维背包](https://people.brunel.ac.uk/~mastjjb/jeb/orlib/mknapinfo.html) | `mknapcb1-1` 至 `mknapcb1-30` 按序号每 10 题抽 2 题，共 6 题。在 5 项资源约束下最大化收益。 | 100 个二元 |
| [集合覆盖](https://people.brunel.ac.uk/~mastjjb/jeb/orlib/scpinfo.html) | 从 `scp41` 至 `scp410` 抽 4 题。按最低总成本选列，使 200 行中的每一行至少被覆盖一次。 | 1,000 个二元 |

19 道题有公开最优值。[仓库题参考表](https://people.brunel.ac.uk/~mastjjb/jeb/orlib/files/capopt.txt)允许 0.0005 的舍入误差，其余最优值来自广义指派目录与 [Nan Li 论文的表 1.3](https://knight.cis.temple.edu/~latecki/Dissertations/DissertationNanLi.pdf#page=30)。6 道背包题的题头最优值均为零占位，按从零开始的编号读取 [Chu 和 Beasley 结果文件](https://people.brunel.ac.uk/~mastjjb/jeb/orlib/files/mkcbres.txt)的第一张表。该表仅给出可行值，允许求解器找到更好的方案。若换算后的下界超过已知可行成本，则出现矛盾。求解器不接收这些参考值。

## 计分和验收

* 每个引擎对相同的匿名 MPS 文件冷启动两次。并行两条队列，每个求解进程用一个线程。每次限时 10 秒，包含启动、读入、求解、导出和退出。HiGHS 1.10.0 为退出预留 1.3 秒，将绝对和相对 MIP 差距设为零，可行性容差为 1e-6。计时批次不同，机器负载也会变化，耗时只供参考。
* 每份 CLI 证书都在计时外用独立 CLI 进程复核。发布前还用 Python 对原始 MPS 逐份做精确算术复验。HiGHS 的目标值和下界按数值结果计，相关比较允许 `1e-6 × max(1, |对照值|)` 的误差。
* 成本和下界各自要求两次均在限时内返回，成本 U 取较大值，下界 L 取较小值。相对差距按百分比 `100 × |U − L| / max(1, |U|)` 计算。配对均值和中位数用两版 CLI 均稳定提供 U 和 L 的相同题目。各引擎单项汇总按自身覆盖范围计算。逐题表保留所有失败记录。
* 要求在每道题上保留 v43 已有的方案、下界、差距不超过 1% 和最优证明这四项成绩。若任一配对成本上升超过 1%，则不通过。配对平均差距须下降，有改善的题数须超过有退步的题数，且至少两组有改善。配对 U 降低或 L 提高，记一次改善。反向变化记一次退步。同一题可同时计入两类。任何运行间或与公开参考值的矛盾也会阻止通过验收。

## 复验

在仓库根目录使用 Python 3.10 或更高版本。前两条命令可离线执行。第三条下载缺失文件。第四条重建模型并逐份复验证书。最后一条可选，将 MPS 导出到新目录。

```sh
python3 -S -m tools.benchmarks.external53 --check
python3 -S tests/benchmarks/test_external53.py
python3 -S -m tools.benchmarks.external53 --download
python3 -S -m tools.benchmarks.external53 --replay
python3 -S -m tools.benchmarks.external53 --export /tmp/oa53-models
```

如需重新计时，使用新缓存、[CLI 数值环境](../rsi-v42/README.zh-CN.md)、[对照求解器环境](../comparison/README.zh-CN.md)及 `$V43` 和 `$V53` 指向的指定可执行文件。采集程序检查二进制摘要。重新构建若产生不同摘要，则需要另做实验。可选的交叉检查用两套 MPS 解析器逐项核对系数。

```sh
cache=artifacts/v53/external-repeat
python3 -S -m tools.benchmarks.external53 --cache "$cache" --download
"$OA_MPS_PYTHON" -m tools.benchmarks.external53 --cache "$cache" --crosscheck
python3 -m tools.benchmarks.external53 --cache "$cache" --collect v43 --binary "$V43"
python3 -m tools.benchmarks.external53 --cache "$cache" --collect highs
python3 -m tools.benchmarks.external53 --cache "$cache" --collect v53 --binary "$V53"
```
