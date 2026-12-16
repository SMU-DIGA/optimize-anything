# RSI v32–v34 · 整数搜索和最优证明

[English](README.md) · [MPS 安装和用法](../rsi-v31/README.zh-CN.md) · [协议](protocol.json) · [逐题结果](results.csv) · [汇总](summary.json)

**默认 MPS 搜索已达到三个回归目标。** [此前线性规划测试](../rsi-v31/results.csv)证明 89/93 道最优。这次重测整数规划，32 道有可行解，15 道距参考值不超过 1%。门槛是 [COPT 对应题数](../peers/README.zh-CN.md)的 90% 向上取整，分别为 84、30、15。COPT 9.0.1 在同机较早实验中给出数值报告。整数最优证明、不可行判定、新题表现和速度仍需进一步验证。

| 方法 | 有可行解 / 38 | 距参考值 ≤ 1% / 36 | 最优 / 38 |
|---|---:|---:|---:|
| v30 重新测量 | 28 | 13 | 2 |
| v32 | 32 | 13 | 2 |
| v33 | 32 | 15 | 2 |
| v34 默认 | 32 | 15 | 3 |
| v34 混合 | 33 | 18 | 3 |
| COPT 数值报告 | 33 | 16 | 6 |

## 各轮贡献

- **v32** 选择分离方向、修复周期差分约束，再求解余下的连续变量。在 graphdraw-domain、ic97_potential、neos-4338804-snowy、timtab1 上首次得到可行解。
- **v33** 分解库存网络。exp-1-500-5-5 和 neos-3627168-kasai 与公开参考值精确到小数点后六位一致，tr12-30 的成本从 136765 降至 133823。
- **v34** 证明 cod105 最优。从装填约束推出，任意两个被选对象的二元标签在 11 位中至少有 6 位不同。若选了 M 个，所有无序对的距离总和至少为 6M(M−1)/2，至多为 11M²/4，所以最多选 12 个。已核验的解恰好选了 12 个。核验器逐对检查可能兼容的标签，并独立核对原始约束。

36 道有参考值的题中，双方都在 1% 内的有 11 道，只有默认搜索达标的有 4 道，只有 COPT 达标的有 5 道。38 道整数题里，COPT 在 csched008 上多找到一个解，还报告 neos859080 不可行。v34 核验器不能证明不可行。[v36](../rsi-v38/README.zh-CN.md) 已新增这一能力。题目此前均已见过，未计入 COPT 因规模限制拒绝的模型。

## 复现

从安装包启动，每种模式每题重复 3 次，共 228 次单线程冷启动。10 秒包括读取、内部核验和导出，超时 0 次。每种模式各两个互不重叠的队列并行。默认模式在同一进程保留 v30 和 v32–v34 的阶段结果，混合模式另起进程，预算相同。两种模式都用 HiGHS 1.10.0 解连续松弛，只有混合模式会请求 HiGHS 提供整数候选。核验器在原始模型上用有理数精确计算。与 MIPLIB v38 比较时取最差一次成本，距参考值 1% 不代表已证明最优。

```sh
python3 -S tools/rsi/advance/audit.py
python3 -S tools/rsi/advance/audit34.py
python3 -S tools/rsi/advance/audit34.py --full
.venv/bin/python tools/rsi/advance/audit34.py --cross
```

前两项只需归档文件。完整复验和交叉检查需要原始模型缓存。重新测量可在提交 `8587fd5` 上运行 [panel.py](../../tools/rsi/advance/panel.py)，固定参数 `--binary PATH --output NEW --family mip --shards 2`，分别组合 `--mode default`、`--mode hybrid` 与 `--shard 0`、`--shard 1`。将 protocol.json 复制到新的计分目录，运行 [audit34.py](../../tools/rsi/advance/audit34.py) 并传入 `--archive NEW --directory SCORES --cross`。限时搜索可能波动。
