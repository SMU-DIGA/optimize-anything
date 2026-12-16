# v55 在 12 道新增十资源背包题上的表现

[English](external.md) · [协议](external-protocol.json) · [汇总](external.json) · [逐题结果](external.csv) · [72 次运行与证书](external-trials.jsonl.gz)

**v55 证明了全部 12 题的最优性，通过了这类题的[预设验收条件](https://github.com/SMU-DIGA/optimize-anything/commit/416cf1d63e5b2de7e9a1f7fe5c781b9759c366c1)。** v54 已在每题上找到了相同的利润。v55 的进步在于排除了所有更优方案。平均可证差距从 0.403779% 降到零，中位数从 0.399914% 降到零。CLI 默认策略保持不变。

| 求解器 | 方案 | 下界 | 最优 | 差距 ≤ 1% | 达到或超过参考利润 | 平均差距 | 最大差距 | 耗时中位数 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| v54 `--adaptive` | 12 | 12 | 0 | 12 | 12 | 0.4038% | 0.8149% | 7842 ms |
| v55 `--adaptive` | 12 | 12 | 12 | 12 | 12 | 0.0000% | 0.0000% | 776 ms |
| HiGHS 1.10.0 | 12 | 12 | 1 | 8 | 5 | 0.7304% | 1.6763% | 8742 ms |

**与独立运行的 HiGHS 相比**，v55 在 7 题上取得更高利润，另外 5 题打平。利润上限有 11 题更紧，1 题打平。两个 CLI 版本都用 HiGHS 求解 LP 松弛。OA 按精确最优证明计数，独立 HiGHS 按数值最优计数。

72 次运行全部按时返回。HiGHS 有 22 次触及内部时限。另做的[完整 10 秒内部求解时间对照](reserve.zh-CN.md)中，HiGHS 达到数值最优的题数从 1 增至 3，v55 的利润仍为 7 胜 5 平。48 次 CLI 运行的证书全部复验通过，[存档](external-trials.jsonl.gz)中有 24 份不同证书。v55 的每次运行都使用了 `batch_core` 证书。

## 各档容量的差距

| 容量 | 较 v54 有改善 | v54 平均差距 | v55 平均差距 | HiGHS 平均差距 |
|---|---:|---:|---:|---:|
| 25% | 4/4 | 0.6855% | 0.0000% | 1.3915% |
| 50% | 4/4 | 0.3856% | 0.0000% | 0.6066% |
| 75% | 4/4 | 0.1403% | 0.0000% | 0.1932% |

## 逐题结果

以 **mknapcb4-17** 为例，两个 CLI 版本都取得了 43,574 的利润，超过公开可行利润 43,559。v54 给出的利润上限为 43,746。v55 排除了所有利润高于 43,574 的方案，最优性证明不依赖参考值。

每格列出**方案利润 / 利润上限**。方案利润越高越好，上限越低越好。表中 HiGHS 数字取整显示，[CSV](external.csv)保留原始最小化形式的上下界。

| 题目 | 资源数 | 容量比例 | 公开可行利润 | v54 | v55 | HiGHS |
|---|---:|---:|---:|---:|---:|---:|
| mknapcb4-6 | 10 | 0.25 | 22777 | 22777 / 22946 | 22777 / 22777 | 22716 / 23017 |
| mknapcb4-5 | 10 | 0.25 | 22751 | 22751 / 22889 | 22751 / 22751 | 22624 / 22974 |
| mknapcb4-3 | 10 | 0.25 | 22131 | 22131 / 22259 | 22131 / 22131 | 22013 / 22382 |
| mknapcb4-10 | 10 | 0.25 | 22702 | 22702 / 22887 | 22702 / 22702 | 22702 / 22933 |
| mknapcb4-15 | 10 | 0.50 | 41884 | 41884 / 42023 | 41884 / 41884 | 41801 / 42078 |
| mknapcb4-19 | 10 | 0.50 | 42212 | 42212 / 42383 | 42212 / 42212 | 42212 / 42455 |
| mknapcb4-11 | 10 | 0.50 | 41395 | 41395 / 41565 | 41395 / 41395 | 41367 / 41602 |
| mknapcb4-17 | 10 | 0.50 | 43559 | 43574 / 43746 | 43574 / 43574 | 43552 / 43822 |
| mknapcb4-30 | 10 | 0.75 | 60633 | 60633 / 60673 | 60633 / 60633 | 60633 / 60770 |
| mknapcb4-23 | 10 | 0.75 | 58391 | 58391 / 58491 | 58391 / 58391 | 58328 / 58554 |
| mknapcb4-29 | 10 | 0.75 | 60205 | 60205 / 60301 | 60205 / 60205 | 60205 / 60301 |
| mknapcb4-25 | 10 | 0.75 | 60803 | 60803 / 60903 | 60803 / 60803 | 60803 / 60803 |

按每道题两次运行的中位耗时配对，v55 在 12/12 题快于 v54，在 12/12 题快于 HiGHS。与两者相比，耗时比中位数依次为 0.101 和 0.091。三方分批运行，机器负载和并发影响计时。

## 这次比较能说明什么

12 道题来自 J. E. Beasley 的 [OR-Library](https://people.brunel.ac.uk/~mastjjb/jeb/orlib/mknapinfo.html) 中的 [mknapcb4](https://people.brunel.ac.uk/~mastjjb/jeb/orlib/files/mknapcb4.txt)。目标是从 100 件物品中选择一批，在满足 10 项资源限制的前提下最大化利润。题集依次分成三段，每段 10 题，资源容量约为所有物品总需求的 25%、50% 或 75%。这轮考察同一题型、同一规模的新样本。更大的背包和其他混合整数规划仍需另测。

[采集脚本](../../tools/benchmarks/external55.py)先排除每段中 [v54 已测过的两题](../rsi-v54/external.zh-CN.md)。题名从 1 开始编号，在剩下的八个题名前加上 ASCII 字符串 `oa-v55-knapsack/`，按 SHA-256 摘要升序取前四题。所有 MPS 摘要与 v43、v53 和 v54 的外部测试均不同。12 题全部保留，失败也计入。候选版冻结前，开发方没有收到逐题结果。

求解器只收到利润取负后的匿名 MPS 文件，无参考值或初始解。公开利润取自 [Chu 和 Beasley 结果表](https://people.brunel.ac.uk/~mastjjb/jeb/orlib/files/mkcbres.txt)中从 0 开始编号的第一张表。这些利润来自已知可行方案，允许新方案超过。达到参考利润后仍须证明利润上限与之相等才能判定最优。若利润上限低于公开可行利润，则检查失败。

## 计时前固定的规则

- 每个求解器每题两次冷启动，两个并行队列，每进程一条求解线程。每次 10 秒包括启动、读入、求解、导出和退出。独立 HiGHS 1.10.0 预留 1.3 秒退出，相对和绝对 MIP 差距均设为零，可行性容差为 1e-6。
- 两个 CLI 版本均使用 `--adaptive`。每份证书先在计时外由独立进程验证，完整复验时再针对原始输入逐份检查。两个 CLI 的结果精确比较，与 HiGHS 数值结果比较时采用 `1e-6 × max(1, |对照值|)` 容差。
- 只计两次都按时返回的方案或界。采用较高成本 U 和较低下界 L，差距百分比为 `100 × |U − L| / max(1, |U|)`。只在两个 CLI 版本均稳定取得上下界的同一批题上比较均值和中位数。
- v55 必须逐题保留 v54 已取得的方案、下界、差距不超过 1% 和最优四项达标记录。任一可比的最差成本升幅不得超过 1%。共同题集须非空，平均差距须严格下降，各次上下界之间不得有冲突。
- 最差成本降低或最弱下界提高计一次改善，反向变化计一次退步，同一题可能两项都计。至少六题改善，三档容量各至少一题改善，且改善题数须多于退步题数。

## 复现

前两条命令可离线核对存档、报表和评分规则。完整复验需要编译检查器，并按 [OR-Library 条款](https://people.brunel.ac.uk/~mastjjb/jeb/orlib/legal.html)将两个源文件下载到本地缓存。最后一条命令可将匿名 MPS 输入导出至新目录。

```sh
python3 -S -m tools.benchmarks.external55 --check
python3 -S tests/benchmarks/test_external55.py
cargo build --locked --release -p optimize-cli --bin optimize-anything
export OA_BIN="$PWD/target/release/optimize-anything"
python3 -S -m tools.benchmarks.external55 --download
python3 -S -m tools.benchmarks.external55 --replay
python3 -S -m tools.benchmarks.external55 --export /tmp/oa55-models
```

重新计时需要新的缓存、[CLI 数值环境](../rsi-v42/README.zh-CN.md)和[对照求解器环境](../comparison/README.zh-CN.md)。将 `$V54` 和 `$V55` 指向冻结版可执行文件。[汇总](external.json)中记录了二进制摘要。摘要不同的版本须单独做实验。可选的交叉检查在计时前用两套 MPS 解析器逐项核对模型。

```sh
cache=artifacts/v55/external-repeat
python3 -S -m tools.benchmarks.external55 --cache "$cache" --download
"$OA_MPS_PYTHON" -m tools.benchmarks.external55 --cache "$cache" --crosscheck
python3 -m tools.benchmarks.external55 --cache "$cache" --collect v54 --binary "$V54"
python3 -m tools.benchmarks.external55 --cache "$cache" --collect highs
python3 -m tools.benchmarks.external55 --cache "$cache" --collect v55 --binary "$V55"
```
