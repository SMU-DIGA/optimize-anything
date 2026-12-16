# RSI v24–v31 · Release 命令行支持稀疏 MPS

[English](README.md) · [实验协议](protocol.json) · [逐题结果](results.csv) · [汇总](summary.json) · [COPT 实测](../peers/README.zh-CN.md)

在已知回归题上，v25 证明了 **89/93** 道线性规划题最优。MPS 模式调用 HiGHS 解连续松弛，默认自己搜索整数解。显式启用 `--hybrid` 才会加用 HiGHS 的整数搜索。所有结论均在原模型上用有理数精确核验。核验器本身尚未经过形式化证明。

| 方法 | 整数规划有解 / 38 | 距参考值 ≤ 1% / 36 | 最优 / 38 |
|---|---:|---:|---:|
| [旧 CLI 4d647b2 经 JSON 转换](baseline.csv) | 4 | 1 | 1 |
| v30 | 28 | 13 | 2 |
| v31 混合搜索 | 33 | 18 | 2 |
| COPT 9.0.1 数值报告 | 33 | 16 | 6 |

旧版 CLI 证明 5 道线性规划题最优，COPT 报告 93 道最优。只取受规模限制的 COPT 实际运行过的题，原有 98 道线性题、64 道整数题中各排除 5 道和 26 道。按 COPT 三项题数的 90% 设门槛，分别是 84、30 和 15。混合搜索达到三项门槛。线性规划仍有 `pilot`、`pilot87`、`maros-r7`、`qap12` 未能证明最优，整数最优证明数仍有差距。新题表现和速度有待检验。

## 在仓库根目录试用已安装的 CLI

```sh
python3 -m venv .venv
.venv/bin/python -m pip install highspy==1.10.0 numpy==2.2.6
export OA_MPS_PYTHON="$PWD/.venv/bin/python"
oa solve examples/shipping.mps --output proof.json
oa verify proof.json --model examples/shipping.mps --json
```

需要 Python 3.10+，实测版本为 3.10.10。示例最优成本 23，本地运输 4 件、加急 3 件。MPS 代码内嵌在可执行文件中。复验只需 Python 标准库和字节完全一致的原始文件。原生 JSON 用法不变。支持未压缩的最小化 MPS 子集，最多 16 MiB、50 万个非零系数。线性规划行列各限 16,384，v31 的整数规划限 6,144 行、3,072 列。[v38](../rsi-v38/README.zh-CN.md) 已支持 16,384 行、8,192 列。证书最多 24 MiB。仅有 `certified_lower_bound` 时还没有可行解。已核验的上下界之差给出可证明差距。与外部参考值相差 1% 本身不构成证明。

## 复现

每次单线程冷启动，10 秒包含读取、内部核验和导出，外部复验另计。线性规划需两次达标，整数规划需三次达标。最差成本与 MIPLIB v38 参考值的绝对差除以参考值绝对值和 1 中较大者。两道不可行题没有参考目标值。各阶段共用一次运行的预算并保留先前证据，逐题时间覆盖整次运行。COPT 数据来自同机较早实验。这里一个线性规划队列与两个整数规划队列并行，300 次运行没有超时，调度不同，不能比较速度。

```sh
python3 -S tools/rsi/advance/audit.py
# 需要原始基准缓存
python3 -S tools/rsi/advance/audit.py --full
.venv/bin/python tools/rsi/advance/audit.py --cross
```

首条命令核对[运行记录](trials.jsonl.gz)、[证书库](proofs.jsonl.gz)、哈希、计分和验收。完整复验重新计算结论，交叉检查使用 HiGHS 对读原始模型。要重跑，请在提交 `e0cce4c` 上使用 [panel.py](../../tools/rsi/advance/panel.py)，参数为 `--binary PATH --output NEW --family lp`。两个整数规划进程共用输出目录，分别传入 `--family mip --shards 2 --shard 0` 和 `--shard 1`。将协议与基线文件复制到新计分目录，用 `--archive NEW --directory SCORES --cross` 运行审计程序。限时搜索可能波动。
