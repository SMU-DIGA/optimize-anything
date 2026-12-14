# 连续 LP 扩展评测

[English](README.en.md) · **简体中文** · [项目概览](../../../README.zh-CN.md) · [扩展前基线](../README.md) · [商业求解器对照](../commercial/README.zh-CN.md)

2026-12-13 · 基线 `325ac2b` · 两个版本都用发布构建和产品命令 `oa solve MODEL --json`。

**在 78 个留出输入上，稳定给出精确证明的题数从 22 增至 56。** 新增 34 题全部超出旧版的输入范围。两版共同解决的 22 题没有显示出明显的速度差异。按问题类型拆开看，收益集中在路径、分块与运输模型。

![两版对结构化和随机 LP 的证明覆盖率，以及新版在四类结构化问题上的时间曲线](scaling.png)

图中每个点只使用种子 41、73。横轴为对数刻度，右图用对数时间轴。左图每个规模 8 题，中图每个规模 4 题，右图每条线每点取 2 道题各自耗时中位数的中位数。两版在部分点重合。另有 6 道边界题单列在下表。曲线连接实测点，未测的中间规模不作估计。

## 公开题暴露的限制

以下为扩展 LP 时保留的历史快照。[新版读取器的同题复测](../commercial/netlib-current.csv)已识别 BLEND 和 STOCFOR1 的格式，仍无法推出所需的有限上界。总计仍为 2 题可导入、1 题证明最优。

另外固定选取 7 道超过旧版规模的 [Netlib LP](https://netlib.org/lp/data/readme)，独立检查真实 MPS 的导入和求解。这组是兼容性筛查，不并入上面的合成题统计。每次运行对可导入的同一模型各给两个版本 2 秒，完整筛查复跑一次，逐题结论相同。

**新版端到端证明 1/7，旧版 0/7。** 用 [COIN-OR 固定版本](https://github.com/coin-or-tools/Data-Netlib/tree/f1cc423067407d55d579c9c35fb01edf860dbc24)原文件直接运行单线程 HiGHS 1.10.0，不限时，7/7 返回数值最优。两条路径的输入接口、求解精度与时限不同，无法据此比较速度。

| 原题 | 处理结果 |
| --- | --- |
| SC105 | 103 变量、105 条约束，旧版拒绝，新版证明最优值为 −5064062500/97008861，与公开值在末位舍入范围内一致。[完整证书](sc105-candidate.json) |
| SC205 | 203 变量、205 条约束，旧版拒绝，新版达到精确算术上限 |
| ADLITTLE、SCAGR7、SHARE2B | 当前传播规则不能为所有列推出有限上界。没有人为补上大常数，两个版本均未启动 |
| BLEND、STOCFOR1 | 严格 MPS 子集不接受带额外描述的 NAME 首行，两个版本均未启动 |

[逐题原始结果](netlib.csv)保留所有失败项、原始文件的 URL 与摘要、Netlib 汇总值和容差。SCAGR7 的汇总值为 −2331389.2548，HiGHS 给出约 −2331389.824331。后者与 [Netlib 同页另列的历史 CPLEX 值](https://netlib.org/lp/data/readme)在显示精度内吻合。分别保留两个数值来源。这道题没有取得本项目的证书。历史表格也不能代替同机商业求解器实测。

## 同样的输入和时限

每题每版启动 5 次新进程。只有 **5/5 次在 2 秒内返回，并且每次证明都通过核验** 才计入覆盖率。最优要求精确零差距，不可行要求 Farkas 证书。超时、拒绝输入和无结论均保留在分母中。任何一次错误证书、输入变化、错误目标或异常退出都会使整批校验失败。

| 留出题 | 题数 | 旧版通过 | 新版通过 | 新版未通过的原因 |
| --- | ---: | ---: | ---: | --- |
| 路径最大权独立集的 LP | 12 | 4 | 12 | 无 |
| 列打乱的有理数分块 LP | 12 | 4 | 12 | 无 |
| 平衡运输 | 12 | 4 | 12 | 无 |
| 供需矛盾的运输 | 12 | 4 | 12 | 无，均证明不可行 |
| 每行 4 个非零系数的随机 LP | 12 | 2 | 2 | 10 题触及算术上限 |
| 稠密随机 LP | 12 | 4 | 6 | 4 题算术上限，2 题超时 |
| 边界探测 | 6 | 0 | 0 | 2 题算术上限，4 题刻意越界 |
| **全部** | **78** | **22** | **56** | **16 题算术上限，2 题超时，4 题拒绝** |

- 旧版给出 18 个最优和 4 个不可行证明，50 题超过维度上限，4 题达到算术上限，2 题超时。新版给出 44 个最优和 12 个不可行证明，原有 22 题全部保留。
- 边界题各测两次独立输入。64 变量、129 行的新模型通过维度检查后在计算中停止。1,025 变量或 2,049 行的模型仍被拒绝。如果仅取新版维度内的题，结果是 56/74。若只看两个版本都接受的 28 题，证明数均为 22。
- 双方都证明的 22 题，逐题取 5 次墙钟时间中位数再求和，旧版 883.434 ms，新版 878.400 ms。14 题更快，8 题更慢。约 0.57% 的总差异不足以主张普遍提速。开发种子上的 11 道共同题反而从 745.825 ms 增至 789.949 ms。
- 随机稠密模型在 64 变量时两题超时，128 变量时两题成功。两种规模采用不同后端，系数也不同。该现象值得后续单独做受控实验。

## 1,024 变量实测

下表是新版每个输入 5 次的中位数，峰值内存取该类型 10 次调用中的最大值。4 类共 8 个输入、40 次启动均通过，旧版全部拒绝。

| 模型 | 显式行 | 种子 41 | 种子 73 | 峰值 RSS |
| --- | ---: | ---: | ---: | ---: |
| 路径 | 1,023 | 255.8 ms | 246.7 ms | 122.7 MiB |
| 分块 | 1,024 | 593.0 ms | 595.5 ms | 125.0 MiB |
| 平衡运输 | 64 | 407.9 ms | 381.3 ms | 23.8 MiB |
| 供需矛盾 | 64 | 158.7 ms | 164.6 ms | 21.1 MiB |

连续 LP 限 1,024 个变量、2,048 条显式约束，要求有限上下界。CLI 输入、导出文件各限 8 MiB，矩阵 JSON 仍需写出零元素，不能同时填满两个上限。求解器内部使用稀疏列。混合整数限制仍是 64 变量、128 行，其他模型没有扩容。结果不支持把任意 1,024 变量 LP 都视为可在两秒内证明。

## 原有 45 题回归

[逐题质量对照](cross-family.csv)包含 27 道连续 LP、6 道混合整数线性、3 道凸二次、7 道有界多项式和 2 道组合题。直接用两版产品命令，逐题限时 10 秒，分别用相同的独立检查器复验。两版均有 34 道最优、2 道不可行、8 道仅可行、1 道无结论。每道题的证书等级、核验目标、绝对误差界及公开参考误差均相同。这组每版各测一次，仅作质量回归，未用于评价速度或发布验收。

## 如何复核

[工作负载](../../../tools/scaling/expanded_cases.py)固定每个种子 39 个输入。种子 0 用于开发和选策略，得到 11/39 → 27/39，单独报告。41、73 在正式运行前指定，未用于调参。它们与开发集同分布，不能替代独立工业数据。样本比例由生成器决定，5 次重跑是对同一题的稳定性检查。

1. [计时器](../../../tools/scaling/expanded_bench.py)每轮固定随机种子 713 打乱顺序，逐题成对运行，交替先后。共 117 个输入、1,170 次调用。计时从创建进程前到进程退出，包含解析、求解、进程内核验和 JSON 输出。输入文件写入和额外复验不计入。所有样本含首次启动都保留。内存用 `wait4` 的子进程峰值 RSS。
2. 两版统一用新版 `oa-check-all` 另起进程核验，单次复验上限 10 秒，原模型摘要必须一致。Rust 求解与检查共享规范化和有理数运算。为降低共同错误风险，[独立复验](../../../tools/scaling/expanded_audit.py)用 Python `Fraction` 从原输入重建约束和变量界，逐项检查原始可行性、对偶符号、列等式及原始/对偶目标等值，或检查不可行证书的严格矛盾。共 580 次带证明的结果，对应 83 份不同的证明包。每份不同证据复算一次，其余逐次核对哈希、原始模型、结论和目标。
3. 每个种子的 27 题有独立数学预期。路径用动态规划，分块和运输有构造的可行点与匹配目标界，供需矛盾由总量推导。另 12 题随机生成。对全部 117 题另跑 [SciPy 1.15.3 内置 HiGHS 1.8.0](reference.csv)，得到 99 个数值最优和 18 个数值不可行。重算原始约束及上下界，最大违反量约 4.49×10⁻¹⁰。精确结论均与数值参考一致，目标绝对容差为 10⁻⁶。参考运行不限时，仅作数值核对。
4. 实验机为 Apple M2 Pro、16 GiB，macOS 15.7.9 arm64、Rust 1.99.1、Python 3.10.10。单机时间受调度和缓存影响，未固定 CPU 频率。摘要可核对文件和证明的一致性，不能认证本机时钟、执行环境或计时记录的来源。没有在相同条件下运行商业求解器。

### 保存的证据

[逐题汇总](summary.csv)只对五次全部成功的输入列出求解时间。逐次文件包含所有结果、耗时、CPU、内存、停止原因、枢轴、输入和证书摘要。每个 `proofs.json` 只省去可由种子重建的模型，复验时恢复完整 `bundles/<sha>.json` 并核对原包摘要和长度。

| 数据组 | 逐次记录 | 运行环境及二进制摘要 | 去重证书 |
| --- | --- | --- | --- |
| 开发 0 | [CSV](seed-0/runs.csv) | [元数据](seed-0/meta.json) | [证明](seed-0/proofs.json) |
| 留出 41 | [CSV](seed-41/runs.csv) | [元数据](seed-41/meta.json) | [证明](seed-41/proofs.json) |
| 留出 73 | [CSV](seed-73/runs.csv) | [元数据](seed-73/meta.json) | [证明](seed-73/proofs.json) |

在仓库根目录用 Python 3.10 或更新版本的标准库离线复验，不需要 Rust、SciPy 或联网。

```sh
python3 tools/scaling/expanded_report.py --check
python3 tests/scaling/netlib_check_smoke.py
```

### 重新计时

需要包含提交 `325ac2b` 的 Git 历史、Rust 工具链及 Cargo 依赖、Python 3.10 或更新版本、SciPy 和 Matplotlib。以下各段命令使用同一终端会话和新的输出目录。以下命令在 macOS 或 Linux 运行，保留原始证明包，生成另一份报告，不覆盖归档。

```sh
work=$(mktemp -d)
mkdir "$work/old"
git archive 325ac2b | tar -x -C "$work/old"
(cd "$work/old" && cargo build --locked --release -j1 -p optimize-cli --bin oa)
cargo build --locked --release -j1 -p optimize-cli --bin oa -p solver-lab --bin oa-check-all
for seed in 0 41 73; do
  python3 tools/scaling/expanded_bench.py --seed "$seed" --timeout 2 --repeats 5 \
    --baseline "$work/old/target/release/oa" --candidate target/release/oa \
    --checker target/release/oa-check-all --output "$work/seed-$seed" || exit 1
done
python3 tools/scaling/expanded_reference.py --output "$work/reference.csv"
python3 tools/scaling/expanded_report.py --publish "$work" --root "$work/report"
```

原有 45 题需要历史公开数据缓存，已缓存时可跳过第一步。

```sh
python3 tools/rsi/public_benchmarks.py --fetch
python3 tools/scaling/cross_family.py --baseline "$work/old/target/release/oa" \
  --candidate target/release/oa --checker target/release/oa-check-all --output "$work/cross-family.csv"
```

新增的 7 道公开题另需 `highspy==1.10.0`。首次使用 `--fetch` 获取固定摘要的 MPS，缓存就绪后去掉该参数即可离线重跑。

```sh
python3 tools/scaling/netlib_check.py --fetch --cache "$work/netlib" \
  --baseline "$work/old/target/release/oa" --candidate target/release/oa \
  --checker target/release/oa-check-all --output "$work/netlib.csv"
```
