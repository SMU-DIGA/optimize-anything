# RSI 公开基准

[English](README.md) · **简体中文** · [逐题结果](results.csv) · [汇总](summary.json) · [评测协议](protocol.json) · [路线图](../plan.zh-CN.md)

**[RSI 开发基准](feedback/README.zh-CN.md)** · 120 题覆盖 12 个方向的小、中、大规模。90 题对比两版 CLI，30 题对比研究算法。保留原 38 题用于快速回归检查。

**[RSI v61 · 整数装箱与稀疏混合整数规划](../rsi-v61/README.zh-CN.md)** · 按[服务器协议](server/README.zh-CN.md)在 MIPLIB 全部 240 题上以 v57 为基线通过验收，每次限时 30 秒，各跑三次。经核验的可行解从 110 题增至 128 题，有限下界从 172 题增至 205 题，最优证明从 14 题增至 20 题，没有失去任何结论。HiGHS 依次为 159、203 和 32 题。

**[RSI v60 · 线性规划](../rsi-v60/README.zh-CN.md)** · Netlib 全部 98 题中，30 秒内两次均证明最优的题数从 93 增至 96。新增 `pilot`、`qap12` 和 `qap15`。另两题的可证差距均低于 0.000001%。两次都在 1 秒内完成证明的题数从 78 增至 84。

**[RSI v59 · 线性规划](../rsi-v59/README.zh-CN.md)** · Netlib 全部 98 题两次都有可核验的方案和下界。30 秒档的精确最优证明从 v57 的 91 题增至 93 题，96 题的可证差距在 1% 以内。1 秒内两次都完成证明的题数从 83 降至 78。

**[RSI 全量终评标准](final/README.zh-CN.md)** · 12 个赛道、20 组基准、15,885 道题。开发时可以抽样，最终汇报必须跑完对应赛道，超时和不支持的题一并计入。下方历轮样本只用于开发诊断。

我们用公开基准检验算法改进能否推广到此前未测的模型。本次复测覆盖线性规划、混合整数线性规划、凸二次规划和连续非凸二次优化，按问题类型分别报告覆盖率、解质量和证明强度。

**2026 年 12 月 15 日 · 历史版本复测。** 我们先固定四套公开题库，再用已经归档的 RSI 版本重跑符合评测条件的线性模型。LP 的进步在原评测之外仍然成立。新增 71 道 Netlib 题中，v6 证明了 9 道最优，v9 证明了 23 道。MIPLIB 新增的 7 道尺寸符合要求的题，两版都没给出通过核验的可行解。新增的二次规划题尚无求解成绩。

本次衡量的是研究代码。正式 CLI 有自己的规模限制。本次没有运行其他求解器。此前与 [COPT、HiGHS 的对照](../rsi-v10/bounds.csv)只覆盖 6 道用过的整数题。现有结果不足以说明公开榜单名次或是否达到商业水平。

**后续进展。** [第 11、12 轮](../rsi-v12/README.zh-CN.md)另按新协议实测了 28 道 MIPLIB 题。v12 在上文提到的 7 道新增题中给出 6 个可核验的解，在另 11 道留出题中也给出 6 个。下文保留历史复测的原始口径。

## 实际测了多少题

四套清单共 578 个条目，含已用的 45 个条目，其中有一道题以两个名字出现。新增 533 个条目中，78 个进入计时，455 个超过规模限制。加上 33 道回归题，实际计时 111 题。每一类单独统计。

| 题库与清单 | 条目 | 已用 | 新增 | 新增且计时 | 变量数 | 结构约束数 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [Netlib 线性规划](lp.csv) | 98 | 27 | 71 | 71 | 32–22,275 | 24–16,675 |
| [MIPLIB 2017 Benchmark v2](mip.csv) | 240 | 6 | 234 | 7 | 30–1,429,098 | 4–2,897,380 |
| [Maros–Mészáros 凸二次规划](convex.csv) | 138 | 12 | 126 | 0 | 2–93,263 | 1–186,531 |
| [QPLIB 连续非凸 QP/QCQP](nonconvex.csv) | 102 | 0 | 102 | 0 | 17–200,008 | 1–140,000 |

`prior` 依据 [LP](../rsi-v6/protocol.json)、[MIP](../rsi-v10/protocol.json) 和 [QP](../../tools/rsi/track_sources.json) 的历史记录标记。`fresh` 只表示本次复测开始时没有进入这些历史题组。公开题可能来自相同的应用，也可能被开发者或训练语料接触过，无法据此认定题目之间完全独立。今后这 111 道计时题全部视为已用。

### 哪些成绩两次都通过了核验

| 分组 | 实测 / 全组 | 对比版本 | 核验可行解 | 认证区间，含最优 | 精确最优 |
| --- | ---: | --- | ---: | ---: | ---: |
| 新增 LP | 71 / 71 | v6 → v9 | 9 → 23 | 9 → 23 | 9 → 23 |
| 已用 LP | 27 / 27 | v6 → v9 | 18 → 27 | 18 → 27 | 18 → 27 |
| 新增 MIP | 7 / 234 | v8 → v10 | 0 → 0 | 0 → 0 | 0 → 0 |
| 已用 MIP | 6 / 6 | v8 → v10 | 6 → 6 | 6 → 6 | 1 → 1 |

- **LP。** 全部 98 题的最优证明从 27 增至 50，保留了所有原有证明。新增的 71 题中，v9 有 43 题返回 `import_error`，5 题超时。v6 有 61 题返回 `import_error`，另有 `etamacro` 的进程异常退出。这里按题计数，每题两次状态一致。提升包含输入支持范围的扩大，不能据此推断加速幅度。
- **MIP。** 最多 256 列、512 行的 13 题全部计时，另 227 题保留为 `not_run`。7 道新增计时题的两版、两次运行都返回了 `import_error`。[读取器诊断](mip-diagnostics.csv)单独检查了原始文件。旧适配器在 4 题上超出规模上限，在 2 题上拒绝了指数记法，还拒绝了 `mad` 的一条记录。新版读取器能解析其中 6 题。后续步骤拿不到有证书的解时，程序可能沿用旧的错误状态。现有日志无法确定失败的具体阶段。7 题都超过 v10 分支树的 96 列上限。
- **已用 MIP。** v10 改善了 4 个可行解，抬高了 3 个下界。只有 `markshare_4_0` 证明了最优。在 `neos5` 上，已核验的成本保持 15，下界从 13 提高到 13.75，因此还能节省的成本最多从 2 降到 1.25。
- **二次规划。** 本次只检查规模。126 道新增凸 QP 中，123 道超过 8 个变量，`DUALC2`、`DUALC5` 和 `DUALC8` 超过 64 条结构约束。变量边界还可能增加约束数。选中的所有非凸题均超过 8 个变量。空白成绩表示未测。这两套题只覆盖二次模型。

### 一秒内能证明多少道 Netlib 题最优

在全部 98 道题上，v6 有 **25 道**在一秒内证明最优，v9 增至 **42 道**。单看 71 道新增题，证明数从 **7 道增至 15 道**。

| Netlib 题组 | 0.1 秒 · v6 → v9 | 1 秒 · v6 → v9 | 10 秒 · v6 → v9 |
| --- | ---: | ---: | ---: |
| 全部 98 题 | 11 → 11 | 25 → 42 | 27 → 50 |
| 新增 71 题 | 0 → 0 | 7 → 15 | 9 → 23 |

![从 0.1 秒到 10 秒，按七个时间点统计两次运行均能提交有效最优证明的 Netlib 题数](deadlines.zh-CN.svg)

我们在实验结束后，按[七个时间点](deadlines.csv)重新统计原有的 10 秒运行日志。每题**两次运行**都须在相应时限内完成，且两份证明均通过独立核验。计时含进程启动和模型解析，外部核验另计。失败题保留在分母中。证明数增加也得益于能读入更多模型。

按同题比较耗时，可以在[逐题结果](results.csv)中按 `sha256` 配对，选取两个版本都满足 `proved=1` 的 LP。对这 27 题的 `median_ms` 再取中位数，v6 为 104.8 毫秒，v9 为 104.7 毫秒。其中 9 道新题从 181.4 增至 204.5 毫秒。这里每题取两次运行的中位数，上方曲线则取较慢的一次。

### LP 的证明覆盖从多大规模开始下降

![新增 71 道 Netlib 题按变量数分组，比较 v6 与 v9 的最优证明率](coverage.zh-CN.svg)

1,025–2,048 个变量这一组，最优证明从 0/22 增至 8/22。更大的 30 道题两版都没证明最优。这是运行后的分组分析。规模、稀疏度和应用来源同时变化，不能直接据此断定求解器的规模上限。

### MILP 的回退状态掩盖了什么

**正式计时结束后另做诊断**，只在 7 道 MIPLIB 新题上运行历史版本的根节点 LP 松弛算法。[5 道松弛问题](mip-relaxations.csv)有[精确的原始和对偶证书](mip-relaxations.jsonl)。每个松弛解有 11 至 114 个应取整数的变量取了分数值。任何整数可行解也必须满足松弛约束，因此成本不会低于松弛最优值。分数解本身无法作为整数方案交付，正式成绩仍为 0/7。

`mad` 含多条 `N` 行，读取器拒绝解析。`neos-3754480-nidda` 未得到根节点证书。`neos859080` 的松弛最优值为 1，官方参考表却标明整数问题不可行，说明松弛可行无法保证整数可行。诊断不做计时或同行比较。下载原题后可用 `python3 tools/benchmarks/mip_relaxation.py --run artifacts/benchmarks/roots-01` 独立重跑。

### 目标值和官方参考表一致吗

[运行后的数值对照](reference-check.json)取两次中较高的可行成本，按 `abs(成本 − 参考值) / max(1, abs(参考值)) ≤ 1e-6` 统计数值接近的题数。这项诊断与可行性检查的绝对容差分开，不影响正式计分。

- v9 证明最优的 50 道 Netlib 题中，主表没有给 `STANDGUB` 列出数值。其余 49 题有 48 题在上述阈值内。`GANGES` 的精确成本取近似值为 −109,585.73613。[Netlib 主表](https://netlib.org/lp/data/readme)列的是 −109,586.36356，同一文件附注记录的历史 CPLEX 结果是 −109,585.73613。我们保留与主表的偏差。
- 6 道已有核验解的 MIPLIB 旧题中，达到 [v38 参考最优值](https://miplib.zib.de/download.html)上述精度的从 2/6 增至 4/6，自己证明最优的仍只有 1/6。以 `pk1` 为例，v10 达到了公布的成本 11，但自己的认证下界仍是 0。其余 234 题本次都没有可核验的成本。

## 来源和选题规则

- **LP。** 采用 [Netlib 主汇总表](https://netlib.org/lp/data/readme)的全部条目，另列的 Kennington 题集未纳入。[COIN-OR 固定版本](https://github.com/coin-or-tools/Data-Netlib/tree/f1cc423067407d55d579c9c35fb01edf860dbc24)提供 91 份 MPS，[RAL 固定版本](https://github.com/ralna/netlib-lp/tree/1a17a6aa3ad2223f0e36c0d3dc4c5c8b73e4b97e)补齐另外 7 份。后者后缀为 SIF，内容是线性 MPS 段，原样使用。行数不含目标行。镜像里的 `BOEING1` 有 351 条约束和一条目标行，总行数比历史表多一行，以实际输入为准。
- **MIP。** 采用 [MIPLIB 2017 Benchmark 完整分组](https://miplib.zib.de/tag_benchmark.html)、[v2 名单和原始压缩包](https://miplib.zib.de/download.html)，沿用主办方的[选题方法](https://miplib.zib.de/Selection_Methodology.html)。单独提供的 v38 参考表标记 232 道已有最优值、7 道不可行、1 道只有最佳已知解。新增计时题中的 `neos859080` 标为不可行。不可行结论需要独立证书，本次没有给此类结论计分。
- **凸 QP。** [Maros–Mészáros 题库](https://doi.org/10.1080/10556789908805768)采用[固定版本的 MAT 转换文件](https://github.com/qpsolvers/maros_meszaros_qpbenchmark/tree/afa738d9a66aca7f5ae223034c72f2e9c6866aff/data)。约束矩阵末尾的单位阵表示变量边界，单独统计。除了整份文件的哈希，我们还计算去掉 128 字节文件头后的哈希。`HS268` 与 `S268` 内容相同，两个名字都归入已用组。因此共有 137 份不同的文件内容，历史使用的 11 个文件对应 12 个已用条目。
- **非凸。** 先对 [QPLIB 官方目录](https://qplib.zib.de/instances.html)应用连续变量 `V=C` 和非凸 `Cvx=−` 两个条件，再检查规模。453 个条目中有 102 个符合条件，含 6 道线性约束题和 96 道含二次约束的题。清单增加规模、哈希和使用记录。数据与分类来自 [Furini 等人](https://doi.org/10.1007/s12532-018-0147-4)，遵循 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)。另见[格式说明](https://qplib.zib.de/doc.html)。

## 如何核验证据

[评测协议](protocol.json)固定题库、历史求解器源码、筛选规则、运行顺序和计分规则。[运行记录](run.json)包含运行脚本、二进制哈希和软件版本。两个版本在同一机器上串行执行，求解器单线程，两次交换顺序。444 次运行各起一个新进程，每次限时 10 秒，包含启动与解析时间，预留 0.25 秒收尾。输入文件准备和外部复验单独进行。没有提供参考答案、热启动解或自生成题。

[逐次日志](trials.jsonl.gz)绑定原始输入和[证书](proofs.jsonl.gz)的哈希。共复验 178 次提交，涉及 61 份不同的证书，[全部通过](checks.json)。精确检查器在解析后的模型上用有理数核验解和界。另用 HiGHS 1.10.0 读取原始 MPS，按绝对容差 `1e-6` 检查变量边界、约束、整数性和目标值。HiGHS 不参与求解。两个解析器和检查器仍属于需要信任的软件。

每一层成绩都要求两次均通过相应核验。最小化问题取两次中较高的可行成本和较低的认证下界。经证明的上下界相等才能证明最优。命中参考值不单独计作证明。[结果表](results.csv)按模型和版本各列一行，仅筛查的类别每题一行。状态按运行次序成对列出，汇总里的状态按运行次数计数。时间只统计实际运行的题。中位数包含快速失败，PAR-2 将每次未证明最优的运行按 20 秒计。

## 如何复现

在仓库根目录使用 Python 3.10 或更新版本。CI 离线检查哈希、完整运行顺序、存档判定和重新生成的表格。重新验证数学证书还需要原始输入。

```sh
python3 -S tools/benchmarks/protocol.py --check
python3 -S tools/benchmarks/audit.py
python3 -S tools/benchmarks/mip_diagnostics.py --check
python3 -S tools/benchmarks/mip_relaxation.py --check
python3 -S tools/benchmarks/coverage.py --check
python3 -S tools/benchmarks/deadlines.py --check
python3 -S -m unittest discover -s tests/benchmarks -p 'test_*.py'
```

运行 `python3 -S tools/benchmarks/deadlines.py` 可从存档日志重新生成时间分组 CSV 和中英文曲线图。

从上游下载缺失文件到 `artifacts/benchmarks`，本地缓存约需 1.2 GiB，另需临时空间。原始题库不放进 Git。若上游文件改变，哈希校验会报错。Python 环境需安装 NumPy，重建矩阵规模需 SciPy，独立复验需 `highspy==1.10.0`。这次存档的证书全部使用 Python 检查器。

```sh
python3 -S tools/benchmarks/protocol.py --fetch
python3 -S tools/benchmarks/protocol.py --verify
python3 tools/benchmarks/convex.py --dimensions
python3 -S tools/benchmarks/mip_diagnostics.py --verify
python3 -S tools/benchmarks/mip_relaxation.py --verify
python3 tools/benchmarks/audit.py --full
# 可选，运行结束后单独对照参考状态
python3 -S tools/benchmarks/mip.py --fetch --references
python3 -S tools/benchmarks/references.py --verify
```

如需重新计时，请在 macOS 或 Linux 使用 Git、稳定版 Rust 和 NumPy，在新目录重建共用的 v5 回退程序。耗时和超时情况可能随机器而变。若新运行产生 Rust 回退证书，还需传入 Rust 检查器。

```sh
python3 tools/rsi/build_search.py --version v5 --with-defaults --output artifacts/benchmarks/rebuild
python3 tools/benchmarks/run.py --build artifacts/benchmarks/rebuild --output artifacts/benchmarks/replay-01
python3 tools/benchmarks/audit.py --directory artifacts/benchmarks/replay-01 --full --checker artifacts/benchmarks/rebuild/oa-check-all --write
```

## 按应用查阅相关实验

组合优化研究采用独立的评测协议，算例与计时均单独统计，不计入上述 578 个条目。

- [背包、指派和旅行商](../rsi-tracks/README.zh-CN.md)分别统计获得精确证明和达到公布值的题数。
- [项目调度](../rsi-validation/README.zh-CN.md)在相同的日程构造次数下比较完工时间，独立核验下界。
- [车辆路径](cvrp/README.zh-CN.md)在 CVRPLIB X 上比较启发式算法的[解质量与耗时](cvrp/coverage.zh-CN.svg)。[逐题结果](cvrp/results.csv)区分相对参考值的差距和可证明的改进空间上限。

## 下一轮 RSI 的比较规则

1. 开发候选算法前确定公开题库。公布来源版本、哈希、排除条件、按问题家族划分的题组、资源限制、验收标准和检查器版本。留出此前未测的家族。本次计时题全部转入回归组。
2. 自生成题用于调试、证书反例和控制变量的规模曲线，单独报告。候选算法冻结后按预定次数完整运行，之后再分析新题失败原因。补测另列。
3. 对照求解器使用相同的原始输入、硬件、线程、时间、停止规则和解检查。按规模公开不支持的题、失败、退步和获得核验解的时间。分别报告求解器自报状态、核验可行解、认证区间、不可行证明和精确最优。非凸最优性要求全局界。
4. 另设锥规划与一般非线性题组，补足二次题库以外的覆盖，再判断更广泛的能力。
