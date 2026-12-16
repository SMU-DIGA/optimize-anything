# 给 HiGHS 完整的十秒求解时间，结果如何？

[English](reserve.md) · [原始对照](external.zh-CN.md) · [汇总](reserve.json) · [逐题数据](reserve.csv) · [24 次新运行](reserve-trials.jsonl) · [代码](../../tools/benchmarks/reserve55.py)

**给足 10 秒后，HiGHS 在 12 题中达到数值最优的题数从 1 增至 3。** 平均差距从 0.730428% 降至 0.675724%。与复测结果相比，冻结版 v55 仍在 7 题上取得更高利润，5 题打平。利润上限在 9 题上更紧，3 题打平。

| 每题两次运行均达标 | 最优 | 差距 ≤ 1% | 达到或超过公开利润 | 平均差距 | 最大差距 |
|---|---:|---:|---:|---:|---:|
| v55 `--adaptive`，进程总时限 10 秒 | 12/12 | 12/12 | 12/12 | 0% | 0% |
| HiGHS 原测，进程总时限 10 秒 | 1/12 | 8/12 | 5/12 | 0.730428% | 1.676282% |
| HiGHS 复测，求解器内部时限 10 秒 | 3/12 | 9/12 | 5/12 | 0.675724% | 1.676282% |

HiGHS 新达数值最优的两题是 **mknapcb4-29 和 mknapcb4-30**，容量比例均为 75%。在 mknapcb4-10 上，它将利润上限从 22,933 收紧到 22,919，利润保持 22,702，差距因此降到 1% 以下。在 mknapcb4-23 上，两次运行中较低的利润从 58,328 提高到 58,354。v55 在该题证明的最优利润为 58,391。

## 计时和范围

原始 10 秒总时限包含启动、读入、求解、输出和退出。HiGHS 工作进程会扣除启动和读入已用的时间，并预留 1.3 秒退出。此次只重跑 HiGHS，[同一套工作进程代码](../../tools/benchmarks/peers_worker.py)在读完模型后给足 10.0 秒内部求解时间，进程保护时限另设为 15 秒。**24 次运行中有 19 次总耗时超过原来的 10 秒**，全部在新保护时限内完成，其中 18 次触及求解器内部时限。原始验收结论保持不变。

模型字节、顺序、两条队列、每题两次冷启动、HiGHS 1.10.0、单求解线程、相对和绝对 MIP 差距均为零、1e-6 可行性容差都保持一致。每题取两次运行中较低的利润和较高的利润上限。HiGHS 按数值容差报告最优，v55 的证书通过精确复验。数值比较沿用 1e-6 相对容差。结果适用于同一题型、100 件物品和 10 项资源限制的样本。两组时间预算和机器负载不同，耗时比较有局限。

## 复现

前两条命令可离线运行。完整复验需要检查器以及[原始缓存和 HiGHS 环境](external.zh-CN.md)。重新计时需使用新目录。

```sh
python3 -S -m tools.benchmarks.reserve55 --check
python3 -S tests/benchmarks/test_reserve55.py
cargo build --locked --release -p optimize-cli --bin optimize-anything
export OA_BIN="$PWD/target/release/optimize-anything"
python3 -S -m tools.benchmarks.external55 --download
python3 -S -m tools.benchmarks.reserve55 --replay
python3 -m tools.benchmarks.reserve55 --collect artifacts/v55/reserve-repeat
python3 -S -m tools.benchmarks.reserve55 --publish artifacts/v55/reserve-repeat --output artifacts/v55/reserve-report
```
