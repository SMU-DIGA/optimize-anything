# 如何复现求解器对比

下方商业求解器对照沿用当时的规模限制。当前 CLI 和 HiGHS 的完整评测见 [v57 全量 MIPLIB 240 题](../rsi-v57/README.zh-CN.md)。本轮未重测 COPT。

[对比页面](index.zh-CN.html) · [English](README.md) · [汇总数据](summary.json) · [逐题结果](models.csv)

**[RSI 全量终评标准](../benchmarks/final/README.zh-CN.md)** · 12 个赛道、20 组基准、15,885 道题。开发时可以抽样，最终汇报必须跑完对应赛道，超时和不支持的题一并计入。下方历轮样本只用于开发诊断。

2026 年 12 月 16 日，Optimize Anything 的 Release 版 CLI、COPT 和 HiGHS 分别测试了同一批 193 道最小化问题。**本次 COPT 许可允许运行其中 131 道。** 对照 COPT 时看这 131 道，查看全部 193 道的表现时切到 HiGHS。页面上的[其他问题类别](../../tools/project/gap_families.py)和[产品功能](../../tools/project/gap_features.py)有各自的数据来源，均不参与雷达图的六项计分。

## 测试条件

| 求解器 | 版本与配置 | 逐次记录 | 运行信息 |
| --- | --- | --- | --- |
| Optimize Anything（OA） | 从 `8cb26f0` 编译的 0.1.0 Release 版，默认 MPS 模式。HiGHS 1.10.0 生成数值候选，NumPy 2.2.6 | [CLI](cli.jsonl) | [构建与环境](cli-run.json) |
| COPT | `coptpy` 9.0.1，规模受限模式 | [COPT](copt.jsonl) | [COPT 环境](copt-run.json) |
| HiGHS | `highspy` 1.10.0，独立求解 | [HiGHS](highs.jsonl) | [HiGHS 环境](highs-run.json) |

- [Netlib](../benchmarks/lp.csv) 的 98 道线性规划（LP）全部入选，每题跑两次。[MIPLIB 2017](../benchmarks/mip.csv) 的 240 道混合整数线性规划（MILP）中，全部 95 道列数不超过 8,192 且行数不超过 16,384 的题目入选，每题跑三次，含原有的 64 道和[新增的 31 道](../rsi-v38/expanded.csv)。每个求解器共 481 次，三者合计 1,443 次。部分题目曾用于研发，结果外推到全新模型时需谨慎。
- 每次启动新进程，读取经 SHA-256 核对的相同未压缩 MPS 字节。每个求解器进程使用单个求解线程，墙钟时限 10 秒。测试环境为 macOS、arm64、Python 3.10.10。**每个求解器各有三条并行队列**，不同求解器的运行时段有重叠，队列排程也有差异。时间包含启动成本，受机器负载影响，无法据此推导通用速度倍数。
- [CLI 采集器](../../tools/benchmarks/gap_cli.py) 计时至求解并导出证书结束，随后单独启动的 CLI 验证进程不计时。[对照求解器的采集进程](../../tools/benchmarks/peers_worker.py) 在 10 秒内预留 0.5 秒返回结果，可行性和整数容差均设为 `1e-6`，相对与绝对 MIP 间隙目标都设为零。导入、回调和返回结果均占用时限。

## 如何计分

COPT 受许可限制拒绝了 5 道 LP 和 57 道 MILP。原始记录保留 `license_limit`。对照 COPT 或“实测最佳”时，双方均从分母中排除这些题目。对照 HiGHS 时保留全部题目。其他输入拒绝、超时和缺失结果均保留在适用分母中。若求解器达到内部时限后仍在进程截止前返回可行解或下界，相关指标仍可计分。

[计分程序](../../tools/project/gap_scores.py) 在每条轴上按题计数，所有重复都达标才算通过。对于最小化问题，`U` 取各次可行目标值中的最大值，`L` 取各次下界中的最小值。某一项只要有一次缺失，就视为该题缺少这一项。用 `R` 表示已知最优值，令 `d(x, y) = abs(x - y) / max(1, abs(y))`。

| 指标 | 达标条件 | COPT 或实测最佳的分母 | HiGHS 的分母 |
| --- | --- | ---: | ---: |
| LP 最优 | 两次均最优 | 93 | 98 |
| LP 一秒内最优 | 两次均最优且都不超过 1 秒 | 93 | 98 |
| MILP 有可行解 | 有 `U` | 36 | 92 |
| MILP 解距最优值不超过 1% | `d(U, R) ≤ 0.01` | 36 | 92 |
| MILP 下界距最优值不超过 1% | `d(L, R) ≤ 0.01` | 36 | 92 |
| MILP 有定论 | 每次均最优，或每次均判定不可行 | 38 | 95 |

前三项 MILP 指标只计入有有限最优值的题目。最后一项还包含已知不可行的题目，COPT 对照中有 2 道，全样本中有 3 道。[参考值核对](../../tools/benchmarks/gap_audit.py) 在计时结束后进行，使用现有的 92 道 LP 的精确最优值，以及 MIPLIB v38 的状态和目标值。另有 6 道 LP 缺少已归档的最优值，仍计入两项 LP 指标。

- **实测最佳**逐题、逐指标取 COPT 和 HiGHS 的较好结果。只要其中一家在该题该指标的所有重复中都达标，就记一次通过。不同指标的成绩可能来自不同求解器，不能据此认定全球最优水平。百分点差值为 OA 减去对照方。落后题名单列出仅对照方达标的模型。
- **自身上下界差不超过 1%** 使用 `d(L, U) ≤ 0.01`。MILP 成本持平和 LP 目标值一致均按 `d(U_OA, U_peer) ≤ 1e-6` 判定。LP 耗时只比较双方均最优的模型，先逐题取多次运行的中位数，再对各题取中位数。
- **阶段**按顺序为每题选取第一个符合的类别。先标出已有定论的题目，再依次检查输入拒绝、未解出的 LP、已知不可行的 MILP、缺少稳定可行解、解距最优超过 1%。其余分为下界缺失或过松（`bound`），以及自身上下界差已在 1% 内但缺少最终证明（`proof`）。阶段只指出最先未达成的目标。

CLI 逐次记录中的 `reason` 将输入拒绝分为文件过大（`file_limit`）、矩阵规模超限（`dimension_limit`）和不支持的边界写法（`unsupported_bound`）。`models.csv` 中的 `oa_unstable` 表示多次运行时 CLI 返回的状态发生过变化。CSV 中的数字按展示精度舍入，精确分数和对照方的原始数值请查逐次记录。

## 核验归档

在仓库根目录用 Python 3.10 或更高版本执行。审计脚本只需要标准库和仓库内的文件。最后一条命令检查生成的汇总、CSV 和页面，去掉该命令中的 `--check` 即可重新生成。

```sh
python3 -S tools/benchmarks/gap_witnesses.py --check
python3 -S tools/benchmarks/gap_audit.py
python3 -S -m unittest discover -s tests/comparison -p 'test_*.py'
python3 tools/project_page.py --check
```

[证书审计脚本](../../tools/benchmarks/gap_witnesses.py) 核对排程、模型摘要、重复次数、结论结构、归档摘要和证书引用。[证书压缩包](cli-proofs.jsonl.gz) 收录 452 次有证书的结果，按摘要去重后共 209 份。`proof` 是每行紧凑 JSON 按键排序并去掉末尾换行后的 SHA-256。

逐份复验需要先准备原始模型。以下下载脚本会核验全部 98 道 LP 和 240 道 MILP，缓存到 `artifacts/benchmarks/lp/*.mps` 和 `artifacts/benchmarks/mip/*.mps.gz`。已有缓存时只需最后一条命令。

```sh
python3 -S tools/benchmarks/lp.py --fetch
python3 -S tools/benchmarks/mip.py --fetch
python3 -S tools/benchmarks/gap_witnesses.py --replay
```

复验直接调用 [Python 精确检查器](../../tools/rsi/advance/check.py)，逐份对照原始 MPS 字节验证证书、目标值和下界，并复核解析器拒绝输入的原因。COPT 与 HiGHS 的数值报告接受一致性核对。本次只有 CLI 提供了可重放的证书。这些检查验证各个输入上的结论，尚未证明生产环境中的 Rust、Python 与 Lean 实现完全等价。

## 重新计时

当前检出版本需包含这些采集工具，Git 历史需含求解器提交 `8cb26f0`。先按上文准备缓存。以下命令使用稳定版 Rust、Cargo、Python 3.10.10 和 POSIX 命令行工具，在新目录中从该提交单独构建求解器。在干净的工作区内把对照求解器安装到[采集程序](../../tools/benchmarks/peers.py)指定的两个目录。

```sh
run="$(mktemp -d "$PWD/artifacts/gap-repeat.XXXXXX")"
mkdir -p "$run/src"
git archive 8cb26f0ddbdabe4dca4158e734569f0fdbefba34 | tar -xf - -C "$run/src"
cargo build --locked --release --manifest-path "$run/src/Cargo.toml" \
  --target-dir "$run/target" -p optimize-cli --bin optimize-anything
python3 -m venv "$run/env"
py="$run/env/bin/python3"
"$py" -m pip install numpy==2.2.6 highspy==1.10.0
"$py" -m pip install --no-deps --target artifacts/architecture/highspy highspy==1.10.0
"$py" -m pip install --no-deps --target artifacts/matched/libs coptpy==9.0.1

OA_MPS_PYTHON="$py" "$py" tools/benchmarks/gap_cli.py \
  --binary "$run/target/release/optimize-anything" --output "$run/cli"
"$py" tools/benchmarks/gap_peers.py --engine copt --run "$run/copt"
"$py" tools/benchmarks/gap_peers.py --engine highs --run "$run/highs"
```

上述命令依次运行三个求解器，每个仍有三条队列。机器负载和本地 COPT 许可都可能改变结果。CLI 把每次运行的压缩日志写入 `$run/cli`。[对照采集程序](../../tools/benchmarks/gap_peers.py) 在各自目录中保存每条队列的逐次记录及本轮运行信息。

### 从本次原始日志重新打包

以下命令需要 `artifacts/gap` 内的**本次原始私有日志**，导出到独立目录。核验公开结果只需上文的归档文件和模型缓存。

```sh
copy="$(mktemp -d "$PWD/artifacts/gap-export.XXXXXX")"
python3 -S tools/benchmarks/gap_witnesses.py --publish artifacts/gap/cli --output "$copy"
python3 -S tools/benchmarks/gap_peers.py --engine copt --publish artifacts/gap/copt --output "$copy"
python3 -S tools/benchmarks/gap_peers.py --engine highs --publish artifacts/gap/highs --output "$copy"
python3 -S tools/benchmarks/gap_witnesses.py --check --output "$copy"
```

**新跑的数据应单独保存。** CLI 导出程序固定了本次二进制的 SHA-256 和运行环境。即使源代码相同，重新构建的摘要也可能变化。`--publish` 会拒绝来自不同二进制的日志。新一轮测量需要另行记录来源、构建摘要和输出目录。原始采集日志可能含本机路径，请勿直接公开。
