# 第 15、16 轮 RSI · 稀疏线性规划的精确最优证明

[English](README.md) · **简体中文** · [逐轮报告](../rsi.html#round-15) · [逐题结果](results.csv) · [实验协议](protocol.json) · [验收结果](summary.json)

**v16 在 98 道 Netlib 题上重新证明了 86 道最优，81 道两次都在 1 秒内给出证明。** 原来 v9 证明的 50 道全部重新证明。新增的 36 道中，33 道在 v9 读入时失败，3 道在 v9 超时。此前提出的 10 秒内 80 题、1 秒内 60 题两个目标均已达到。尚无这两个版本与商业求解器的同场对照。

![98 道 Netlib 回归题的限时证明数、仅沿用的证明和按变量数分组的结果](curves.zh-CN.svg)

## 两轮各解决了什么

[上一版的反馈](feedback.json)记录了 43 题读入失败和 5 题超时。这次使用完全相同的 [98 道 Netlib 题](../benchmarks/lp.csv)，没有新留出题。两轮均达到预设的**回归验收**要求。每轮的证明库至少新增 1 题，不丢失旧证明，不允许最优值冲突或工作进程报错。这个门槛衡量累积的证据，单独看算法的覆盖率要看重新算出的证明。

| 版本 | 两次都算出证明 | 仅沿用旧证明 | 证明库合计 | 两次均在 1 秒内 | 新增入库 |
| --- | ---: | ---: | ---: | ---: | ---: |
| v9 历史记录 | 50 | — | 50 | 42 | — |
| v15 有理数近似 | 16 | 38 | 54 | 16 | 4 |
| v16 精确基重建 | **86** | **0** | **86** | **81** | **32** |

**v15** 的[稀疏读取器](../../tools/rsi/lp16/reader.py)处理了模型名后的描述和固定列标识符中的空格。HiGHS 只对原模型求连续 LP。对位于边界的非基变量直接使用原始端点，其余分量和行乘子先后用分母上限 10⁵、10⁸ 拟合。新增 `degen3`、`qap8`、`sctap2` 和 `sctap3`。直接拟合只重新拿到 12 份旧证明，另 38 份只保留在历史归档中。单独使用 v15 会失去很多覆盖面。

**v16** 保留 v15 的成功结果。若拟合失败，尝试将数值可行性容差收紧到 10⁻¹⁰，再用[稀疏有理数消元](../../tools/rsi/lp16/recover.py)重建基。先代入固定在端点上的变量，在剩余方程中优先选择非零项少的行和列，复用消元步骤恢复原始解与对偶乘子。最多执行 850,000 个消元工作单位，对主元和恢复值使用 3,000 位的检查上限。`stocfor3` 有 15,695 个变量、16,675 条约束，两次均通过，累计耗时中位数为 1.73 秒。

### 怎样判定最优

[冻结的检查器](../../tools/rsi/milp/verify.py)逐项核验有理数解 `x` 的变量界和原始约束。对行乘子 `y`，将目标写成 `cᵀx = yᵀAx + (c−Aᵀy)ᵀx`。对每个行活动量与变量按系数符号取区间内给出最小值的端点，再加上目标常数，得到下界。若用到无穷端点则拒绝。只有下界和可行解成本完全相等，才算证明最优。数值求解器的容差仅影响选基。另用 [HiGHS 独立读取](../../tools/rsi/lp16/cross.py)核对 98 份原始 MPS。这些是可执行的有理数证书，产品 CLI 和 Lean 证明均未改动。

### 还剩哪 12 题

- 7 题未能完成精确分解，记录为工作量或数值大小受限、或基奇异。单凭这一状态无法区分原因。包括 `d2q06c`、`perold`、`pilot`、`pilot.ja`、`pilot.we`、`pilot4`、`pilotnov`。
- `dfl001`、`qap12`、`qap15` 在首次连续 LP 调用预算内没有拿到可用最优基。
- `maros-r7` 和 `pilot87` 耗尽内部时间预算。上述 12 题均保留在分母内。

## 计时和复验

[计时程序](../../tools/rsi/lp16/run_lp.py)在 macOS arm64 上启动 196 个独立单线程进程，串行执行，每题两次，每次 v15 和 v16 合计 10 秒，预留 0.5 秒退出，单次连续 LP 调用上限 4 秒。计时包含进程启动、读题、搜索和内部核验，外部复验另计。每题两次取中位数，再对 98 题取中位数，v15 和 v16 分别为 100.5 和 144.7 毫秒。未完成证明的运行也计时。v9 使用[原有记录](../benchmarks/results.csv)，没有同场重测。沿用的证明不计入新一轮限时成绩，也不会传给求解进程。

[版本和源码摘要](run.json) · [运行记录](trials.jsonl.gz) · [证书](proofs.jsonl.gz) · [复验脚本](../../tools/rsi/lp16/audit_lp.py)

在仓库根目录使用 Python 3.10 或以上版本。快速检查读取仓库内的归档，完整数学复验使用原始 MPS 和 Python 标准库。

```sh
python3 -S tools/rsi/lp16/audit_lp.py
python3 -S tools/rsi/round_charts.py --round 16 --check
python3 -S -m unittest discover -s tests -p 'lp16_*_test.py'
python3 -S tools/benchmarks/lp.py --fetch
python3 -S tools/rsi/lp16/audit_lp.py --full
```

交叉核对第二套读取器和重新计时需要 `numpy==2.2.6` 和 `highspy==1.10.0`。重跑使用新目录，硬件和系统负载会影响计时。

```sh
python3 tools/rsi/lp16/audit_lp.py --full --crosscheck
python3 tools/rsi/lp16/run_lp.py --output artifacts/lp16/replay
python3 tools/rsi/lp16/audit_lp.py --directory artifacts/lp16/replay --full --crosscheck --write
```
