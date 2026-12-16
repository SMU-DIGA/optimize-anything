# 给 HiGHS 完整的十秒求解时间，结果如何？

[English](reserve.md) · [原始对照](external.zh-CN.md) · [汇总](reserve.json) · [逐题数据](reserve.csv) · [24 次新运行](reserve-trials.jsonl) · [代码](../../tools/benchmarks/reserve54.py)

**额外时间改善了 HiGHS 的部分结果，达标题数保持不变。** 与新一批 HiGHS 运行相比，冻结的 v54 仍有 3 题收益更高、9 题持平，8 题收益上界更紧、4 题持平。本次复测仅涉及同一问题族的 12 道百件物品背包题。

| 每题两次运行均达标 | 最优 | 差距 ≤ 1% | 达到或超过参考收益 | 平均差距 | 最大差距 |
|---|---:|---:|---:|---:|---:|
| v54 冻结版，进程总限时 10 秒 | 6/12 | 12/12 | 12/12 | 0.184209% | 0.742139% |
| HiGHS 原测，进程总限时 10 秒 | 4/12 | 11/12 | 9/12 | 0.363476% | 1.040752% |
| HiGHS 复测，求解器内部限时 10 秒 | 4/12 | 11/12 | 9/12 | 0.343224% | 1.018795% |

在 mknapcb1-12 上，HiGHS 两次运行中较低的收益从 42,466 提高到 42,494，v54 精确证明最优值为 42,545。在 mknapcb4-4 上，HiGHS 的收益保持 22,772，上界从 23,009 收紧到 23,004，差距仍略高于 1%。

## 计时和范围

原测的十秒总时限包含进程启动、输入、求解和退出。HiGHS 工作进程预留 1.3 秒用于退出，并扣除设置求解时限前已经花费的时间。本次事后敏感性分析只重跑 HiGHS。原始模型字节、队列顺序、两次冷启动、两条队列、HiGHS 1.10.0、单求解线程、零相对和绝对 MIP 差距、1e-6 可行性容差均保持一致。[同一工作进程代码](../../tools/benchmarks/peers_worker.py)在加载完模型后设置完整的 10.0 秒求解时间，另设 15 秒进程保护时限。**24 次运行中有 16 次总耗时超过十秒**，全部在新保护时限内完成。原验收结果保持不变。

每题取两次运行中较低的收益和较高的上界。HiGHS 按数值容差报告最优，v54 证书通过精确复验。数值比较沿用原来的 1e-6 相对容差。不同批次的计时和机器负载会有波动，两种时间预算下的结果不能用来估算加速比。

## 复现

使用[原输入缓存和 HiGHS 环境](external.zh-CN.md)。离线检查核对存档、设置、输入标识和计分。完整复验还会根据原始文件核对存档中的 CLI 证书。重新测量 HiGHS 的结果写入新目录。

```sh
python3 -S -m tools.benchmarks.reserve54 --check
python3 -S -m tools.benchmarks.external54 --download
python3 -S -m tools.benchmarks.reserve54 --replay
python3 -m tools.benchmarks.reserve54 --collect artifacts/v54/reserve-repeat
python3 -S -m tools.benchmarks.reserve54 --publish artifacts/v54/reserve-repeat --output artifacts/v54/reserve-report
```
