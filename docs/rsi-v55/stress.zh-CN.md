# 增加到 250 个物品后，求解效果如何？

[English](stress.md) · [v55](README.zh-CN.md)

本轮新增的精确搜索最多处理 128 个二进制变量。这里保留 10 种资源，把物品数增至 250，检验超出范围时实际启用的后备算法。这 6 题独立报告，不计入 v55 的验收成绩。

**v55 和 v54 逐题结果相同，HiGHS 多交付了一题可用方案和上界。** CLI 成功的 20 次运行全部使用已有的 `binary_core` 证书。两版 CLI 在 `mknapcb5-28` 上各两次超过总时限。HiGHS 在该题交付了收益为 153,503 的可行方案，数值上界为 153,754。

| 两次均须达到 | v54 | v55 | HiGHS 1.10.0 |
| --- | ---: | ---: | ---: |
| 交付方案和上界 | 5/6 | 5/6 | 6/6 |
| 达到最优 | 0/6 | 0/6 | 0/6 |
| 共同 5 题的平均差距 | 0.214% | 0.214% | 0.296% |

共同 5 题中，v55 的方案收益对比 HiGHS 为 3 胜 2 平，5 题的收益上界都更紧。第六题暴露了交付问题。用户限定 10 秒时，CLI 没能交付经验证的结果。下一步值得测试的是给可行方案的验证和返回预留时间，再用剩余时间收紧上界。

## 测试方法

从 [OR-Library mknapcb5](https://people.brunel.ac.uk/~mastjjb/jeb/orlib/files/mknapcb5.txt) 中按固定哈希顺序抽样，容量比例为 25%、50%、75% 的三组各取两题。排除此前外部测试用例，全部六个模型均由 HiGHS 独立读入并交叉核对。[公开收益](https://people.brunel.ac.uk/~mastjjb/jeb/orlib/files/mkcbres.txt) 来自可行方案，允许超越。

每个引擎每题独立冷启动两次，每次总时限 10 秒。两个队列并行，每次求解用一个线程。两版 CLI 均启用 `--adaptive`。HiGHS 在总时限内预留 1.3 秒处理启动等开销。按两次中较低的收益和较高的收益上界计分。各引擎两次都得到两个端点的题目才进入共同差距对比。CSV 为最小化形式，收益取负。

[测试协议](stress-protocol.json) · [全部 36 次运行](stress-trials.jsonl.gz) · [逐题结果](stress.csv) · [汇总](stress.json)

```sh
python3 -S -m tools.benchmarks.stress55 --check
python3 -S -m tools.benchmarks.stress55 --download
"$OA_MPS_PYTHON" -m tools.benchmarks.stress55 --crosscheck
python3 -S -m tools.benchmarks.stress55 --replay
```
