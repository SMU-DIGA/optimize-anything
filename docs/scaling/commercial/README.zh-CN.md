# 与商业求解器的对照

[English](README.md) · **简体中文** · [项目概览](../../../README.zh-CN.md) · [项目页对照表](../../project/index.zh-CN.html#commercial) · [连续 LP 扩展评测](../expanded/README.md)

**第 7 轮 · 整数规划** · [六题同机对照](../../rsi-v7/README.zh-CN.md)包括 128 列、256 行以内的全部基准题。v7、COPT、HiGHS 都获得 6 个核验通过的可行解，v6 为 4 个。v7 仅在 markshare_4_0 证明了最优性。[查看逐题上下界](../../rsi-v7/results.csv)。

**第 6 轮 · 2026 年 12 月 15 日** · [31 道公开题的同机复测](../../rsi-v6/README.zh-CN.md)中，实验版 v6 获得 22 个可核验的解，COPT 与 HiGHS 各 31 个。原来的 11 题三方均全部可行，命中参考值分别为 7、8、7 题。v6 在 27 道 LP 中证明了 18 道的最优性，MIP 仍为 0 道。[逐题数据](../../rsi-v6/results.csv) · [之前的 v4 对照](#第-4-轮--同机配对复测)

## 同机对照 · 2026 年 12 月 14 日

在同一批 11 道 MPS 题上，**产品版有 3 题取得核验通过的可行解，COPT 有 11 题**。主要差距出现在导入和松弛求解阶段。我们的导入器因缺少有限上界而拒绝了 6 题，另有 2 题触及精确算术上限。实验版 v3 多达到了 1 道题的参考值，覆盖面没有扩大。

| 求解器 | MIPLIB 可行 / 4 | Netlib 可行 / 7 | 达到参考值 / 11 | 求解器报告最优 / 11 |
| --- | ---: | ---: | ---: | ---: |
| 产品版 CLI | 2 | 1 | 1 | 1 题精确证明 |
| 实验版 v3 CLI | 2 | 1 | 2 | 1 题精确证明 |
| COPT 9.0.1 | 4 | 7 | 8 | 8 题数值最优 |
| HiGHS 1.10.0 | 4 | 7 | 7 | 7 题数值最优 |

每列按题独立统计，**4 次都通过才计 1 题**。11 题包含 MIPLIB 2017 中所有符合原始尺寸上限的模型，以及此前选定的 7 道 Netlib 题。这些题在开发中已经用过，结论仅适用于这组小样本。另有 236 道 MIPLIB 题只做过尺寸筛选。

* **达到参考值后仍可能缺少证明。** 在 `markshare_4_0` 上，产品版返回 63，v3 和 COPT 都达到了 1。COPT 报告数值最优，Rust 检查器只证明了 v3 返回的解可行。本文后面另列了该题的独立最优性证明。在 `neos5` 上，两款数值求解器到时限时都找到了 15，产品版与 v3 均返回 16。
* **数值最优也可能与公告不一致。** SCAGR7 上两款数值求解器都返回约 −2,331,389.82433，[Netlib 公告](https://netlib.org/lp/data/readme)给出 −2,331,389.2548。这里保留差异。两个点均通过可行性检查，均未计入达到参考值的题数。
* **只有 SC105 让四方都稳定达到参考值。** 计时含启动和各自入口内部的工作量。因错误提前停止、找到可行解和证明最优所需的时间含义不同。仅凭一道共同达标的题无法推断总体速度倍数。

[逐次数据](matched.csv) · [完整解向量、散列和设置](matched.jsonl) · [中英文对照表](../../project/index.zh-CN.html#commercial)

### 实验设置

* **硬件和版本。** Apple M2 Pro（10 核 CPU，16 GiB 内存），macOS 15.7.9 arm64，Python 3.10.10。[构建脚本](../../../tools/rsi/build_search.py)基于 `75afc5f` 的求解器源码构建两个 release 版 CLI 和同一份冻结的检查器，v3 按顺序应用三轮已审阅的补丁。COPT 使用本地有规模限制的非商业模式。HiGHS 使用 highspy。全部求解均在本机完成。
* **输入。** 解压前核对每个压缩文件的 SHA-256，每次从相同的原始 MPS 字节开始。产品版和 v3 使用项目的导入器转成 JSON，并可推导隐含界。COPT 和 HiGHS 各自读取 MPS。保留各自的原生预处理和默认搜索策略，无额外预处理、热启动或目标值提示。统一使用 1 个求解线程，库仍可能使用辅助线程。随机种子保留各引擎默认值。
* **预算。** [调度器](../../../tools/scaling/matched.py)串行运行[独立进程](../../../tools/scaling/matched_worker.py)，每个求解器在每道题的四个出场位置各占一次。10 秒墙钟时间从启动进程前计到退出，含依赖加载、模型解析、转换、启动求解器、求解、内部检查及输出。原生求解或 CLI 子进程获得距离第 9.75 秒的剩余时间，预留 0.25 秒返回结果。超过外层硬时限即停止进程组，此次没有可计分的解。原生求解到时限仍可提交已找到的可行解。产品版与 v3 保留 512 个节点和 20,000 次 LP 迭代上限。[COPT](https://guide.coap.online/copt/en-doc/parameter.html) 和 HiGHS 将相对与绝对 MIP 间隙设为 0，原始可行性和整数容差设为 10⁻⁶。产品版和 v3 采用精确算术。
* **计时外统一复验。** 按原始列名检查边界、整数性、行约束和目标一致性，统一绝对容差 10⁻⁶。[检查器](../../../tools/scaling/matched_check.py)调用 HiGHS 读取原始 MPS，独立重算各项，不重新求解，也不把返回点四舍五入。读取器与一个参测引擎共用。比对公开参考值时，容差取 10⁻⁶ 和 Netlib 公告末位半个单位中的较大值。数值吻合本身不能证明最优。所有 OA 证书另用冻结的 Rust 检查器复验，缺失的最优界留空。
* **审计。** 完整预跑时，记录器漏记了 COPT 在纯二元模型的节点数和最优界。修正记录条件后完整重跑 176 次。两轮的停止状态、证书结论和参考值命中情况逐条相同。表中只列复测。日志保存解向量、输入与二进制散列、停止状态、已知目标界和证书散列。重新读取日志可以核对解和运行顺序。复现用时与生成证书需重跑实验。

### 复现同机测试

使用 Python 3.10 或更新版本、稳定版 Rust、Git 和 curl。[复验工具](../../../tools/scaling/matched_replay.py)只需要原始题目和 highspy。重新求解时，请按适用许可使用 [COPT Python 包](https://pypi.org/project/coptpy/9.0.1/)。从仓库根目录打开新终端。第一组命令复验已发布的结果，第二组重新构建并求解。

```sh
set -e
work=$(mktemp -d)
python3 -m venv "$work/venv"
. "$work/venv/bin/activate"
python3 -m pip install highspy==1.10.0
for name in gen-ip002 gen-ip054 markshare_4_0 neos5
do
  curl --fail --location "https://miplib.zib.de/WebData/instances/$name.mps.gz" -o "$work/$name.mps.gz"
done
PYTHONPATH=tools/scaling python3 - "$work" <<'PY'
from pathlib import Path
import sys
from netlib_check import MODELS, read_source
for name, *_, digest in MODELS:
    read_source(Path(sys.argv[1]), 'netlib-' + name, digest, True)
PY
python3 tools/scaling/matched_replay.py docs/scaling/commercial/matched.jsonl --mips "$work" --netlib "$work"
```

```sh
python3 -m pip install coptpy==9.0.1
cargo fetch --locked
python3 tools/rsi/build_search.py --version v3 --with-defaults --output "$work/build"
python3 tools/scaling/matched.py --mips "$work" --netlib "$work" --build "$work/build" --output "$work/run.jsonl"
python3 tools/scaling/matched_replay.py "$work/run.jsonl" --mips "$work" --netlib "$work"
```

## 第三轮实验与 MIPLIB 2017

符合本项目尺寸限制的 4 道原题中，导入器能处理的题数从 2 道增加到 **3 道**。实验候选 v3 把 `markshare_4_0` 的可行目标值从 63 降至 1。产品、v2 和 v3 各有 **2 个可行解通过 Rust 核验，最优性证书均为 0 份**。产品仍使用原搜索算法。

我们按预处理前的原始维度筛查 [MIPLIB 2017 全部 240 道基准题](https://miplib.zib.de/tag_benchmark.html)。其中 236 题超过当前混合整数线性规划的至少一项限制，另外 4 题符合 64 个变量、128 条约束的上限。我们对这 4 题全部尝试导入，失败也保留在分母中。[规模曲线数据](milp-limits.csv)把约束上限固定为变量上限的两倍。只有第一个点对应当前实现，后续各点仅反映扩大尺寸限制后有多少原题符合要求。

四道题均为最小化问题。各版本列名链接到逐题日志，包含文件哈希、求解状态及检查器结果。

| 原题 | 公开最优值 | [产品](miplib2017-current.csv) | [实验 v2](miplib2017-v2.csv) | [实验 v3](miplib2017-v3.csv) |
| --- | ---: | --- | --- | --- |
| gen-ip002 | −4783.733392 | 算术上限 | 算术上限 | 算术上限 |
| gen-ip054 | 6840.96564179 | 拒绝导入 | 拒绝导入 | 拒绝导入 |
| markshare_4_0 | 1 | 63，节点上限 | 63，节点上限 | 1，LP 迭代上限 |
| neos5 | 15 | 16，LP 迭代上限 | 16，LP 迭代上限 | 16，LP 迭代上限 |

每个版本对导入成功的题按默认参数各求解一次。产品调用 `oa`，v2 和 v3 调用 `oa-solver-lab`。三者均限 512 个节点和 20,000 次 LP 迭代，求解、核验进程分别限时 10 秒。对 `markshare_4_0`，v3 探索 367 个节点并用完 20,000 次迭代。产品与 v2 因节点数达到上限停止，分别使用 16,358 和 15,967 次迭代。本次筛查只比较解质量。它与 [45 题 RSI 报告](../../rsi.html)中的 MIPLIB 3.0 数据分开统计。

三个版本都用同一个冻结的 `oa-check-all` 对转换后的模型复验证据。我们还用 HiGHS 1.10.0 读取原始 MPS，按变量名核对返回点的上下界、整数性、约束和目标值。单个点通过核验仍不足以证明两种模型表述完全等价。

### 为什么两道带整数界的题结果不同？

[提交 69fdb2b 时的筛查](miplib2017-screen.csv)在读取两道 `gen-ip` 题的整数下界记录 `LI` 时停止。[新版读取器](../../../tools/rsi/benchmark_mps.py)支持 `LI` 和 `UI`。两道题都声明整数下界为 0，未提供上界。

- [gen-ip002](https://miplib.zib.de/WebData/instances/gen-ip002.mps.gz) 有 24 条形如 `Ax ≤ b` 的不等式。先把各行相加，再额外加 5 份 `R0000016` 行。得到的不等式 `a·x ≤ B` 中，41 个系数均严格为正。由非负性与整数性可推出 `xᵢ ≤ floor(B/aᵢ)`，各列上界从 17 到 1,624。三个版本都能导入该模型，都在根节点完成 2 次 LP 迭代后触及算术上限。
- [gen-ip054](https://miplib.zib.de/WebData/instances/gen-ip054.mps.gz) 的可行域无界。令 `C0000007` 和 `C0000029` 取 6，其余 28 个变量均取 2，代入可验证满足全部 27 条不等式。`C0000007` 在每条 ≤ 约束中的系数都非正，给它加任意非负整数仍然可行。该变量的目标系数为正，沿此方向增加变量会提高成本。当前导入器要求有限区间能容纳所有可行点，因此拒绝导入。这里手工构造的可行点未计入求解器成绩。

### 单独证明 markshare_4_0 的全局最优值

[审计记录](markshare-audit.json)包含 v3 的可行点、输入和证据哈希、Rust 检查器给出的 `exact_feasible` 结论，以及[独立 Python 验算](../../../tools/scaling/miplib_residual_audit.py)的结果。验算直接读取原始整数系数。四个等式可写为 `Ax + s = b`，其中有 30 个二元选择变量和 4 个非负连续松弛变量。因为 `s = b − Ax`，所有可行点处的松弛变量均取整数。目标是最小化四者之和。

v3 的松弛向量是 `(0, 1, 0, 0)`，成本为 1。若存在成本更低的点，四个松弛变量必须同时为零。验算将 30 列等分成两组，各枚举 32,768 个子集和，找不到任何一对相加等于 `b`。这就独立证明该题的最优值为 1，无需借用公开答案。该题的结构启发了初解方法，因此列为探索性结果。单独验算不改变 Rust 的证书等级或 RSI 验收计数。

## Netlib 的 7 道连续 LP

[当前 Netlib 筛查](netlib-current.csv)将扩展前 `325ac2b` 的 LP 实现与当前产品比较，CSV 中分别标为 `baseline` 和 `candidate`。每题导入成功后，各版本限时 2 秒。这里单独测试产品的连续 LP 求解路径，与 v2 和 v3 的整数搜索实验分开。

- **2/7 能导入，1/7 证明最优。** 两道成功导入的题都超过旧版尺寸限制。当前产品证明了 [SC105 的最优值](../expanded/sc105-candidate.json)为 `−5064062500/97008861`。SC205 触及算术上限。
- **5/7 无法推导全部有限上界。** ADLITTLE、SCAGR7 和 SHARE2B 仍受此限制。BLEND 和 STOCFOR1 已能通过[旧版筛查](../expanded/netlib.csv)遇到的带说明 `NAME` 标题行。BLEND 还要求兼容固定格式中留空的右端项向量名。这些格式修正尚未提高解出题数。
- HiGHS 1.10.0 以单线程不限时运行 7 个原始文件，均得到数值最优解。SCAGR7 的目标值与 [Netlib 汇总表](https://netlib.org/lp/data/readme)有出入。两个数值都保留在 CSV 中。

## 如何复现

在仓库根目录运行，需要 Python 3.10 或更高版本、`highspy==1.10.0`、Git、Rust 和 `curl`。实验构建程序在临时源码副本中依次应用三个已审查的补丁，并通过 Cargo 离线编译。先填充依赖缓存，每次实验使用新的输出目录。

```sh
set -e
work=$(mktemp -d)
curl --fail --location https://miplib.zib.de/tag_benchmark.html -o "$work/benchmark.html"
python3 tools/scaling/miplib_dimensions.py "$work/benchmark.html" --check
for name in gen-ip002 gen-ip054 markshare_4_0 neos5
do
  curl --fail --location "https://miplib.zib.de/WebData/instances/$name.mps.gz" -o "$work/$name.mps.gz"
done
cargo fetch --locked
cargo build --locked --release -j1 -p optimize-cli --bin oa -p solver-lab --bin oa-check-all
python3 tools/rsi/build_search.py --version v3 --output "$work/build"
python3 tools/scaling/miplib_screen.py --cache "$work" --solver target/release/oa \
  --checker "$work/build/oa-check-all" --check-mps --output "$work/miplib2017-current.csv"
python3 tools/scaling/miplib_screen.py --cache "$work" --solver "$work/build/baseline" \
  --checker "$work/build/oa-check-all" --check-mps --output "$work/miplib2017-v2.csv"
python3 tools/scaling/miplib_screen.py --cache "$work" --solver "$work/build/candidate" \
  --checker "$work/build/oa-check-all" --check-mps --output "$work/miplib2017-v3.csv"
python3 tools/scaling/miplib_residual_audit.py --cache "$work" --verify \
  --output docs/scaling/commercial/markshare-audit.json
python3 tools/scaling/miplib_residual_audit.py --cache "$work" --solver "$work/build/candidate" \
  --checker "$work/build/oa-check-all" --output "$work/markshare-audit.json"
```

按名称排序、以 LF 换行的 `name,variables,constraints` 数据行的 SHA-256 为 `dadc9c068df1a760de41b46fdb8350ea7c736676f99ab68f96c32d33d40fde14`。二进制哈希会随构建路径和工具链而变化。历史筛查使用[连续 LP 扩展评测](../expanded/seed-41/meta.json)中的发布构建。

复现 Netlib 筛查时，继续使用同一个终端会话，并确保本地 Git 历史包含扩展前的提交。若已缓存 7 个固定摘要的文件，可去掉 `--fetch`。

```sh
mkdir "$work/old"
git archive 325ac2b | tar -x -C "$work/old"
(cd "$work/old" && cargo build --locked --release -j1 -p optimize-cli --bin oa)
python3 tools/scaling/netlib_check.py --fetch --cache "$work/netlib" \
  --baseline "$work/old/target/release/oa" --candidate target/release/oa \
  --checker target/release/oa-check-all --output "$work/netlib-current.csv"
```

## 怎样解读外部评测

Hans Mittelmann 于 2026 年 11 月 19 日公布的 [LPopt 表格](https://plato.asu.edu/ftp/lpopt.html)列出 65 道题。在公布了规模的 49 题中，最小的变量数为 6,624。

在 [2026 年 11 月 20 日的 MILP 评测](https://plato.asu.edu/ftp/milp.html)中，**COPT 9.0.0 解出 225/240 题**，**OptVerse 2.0.1 解出 210/240 题**。符合本项目尺寸上限的 4 题，两者均全部解出。[12 线程评测](https://plato.asu.edu/ftp/milp_tables/12threads.res)使用 AMD Ryzen 9 5900X，每题限时 2 小时，先用 SCIP 随机打乱行列顺序并做短时预处理。[数据快照](asu-milp.csv)列出 4 道对应题（名称以 `p_` 开头）的耗时，单位为秒，并记录两份源文件的 SHA-256。

在仓库根目录运行以下命令即可核对快照。[提取脚本](../../../tools/scaling/asu_milp.py)根据全部 240 行复算解出题数。任一在线文件更新都可能引起哈希不一致。去掉 `--check` 可打印提取的 CSV。

```sh
work=$(mktemp -d)
curl --fail --location https://plato.asu.edu/ftp/milp.html -o "$work/milp.html"
curl --fail --location https://plato.asu.edu/ftp/milp_tables/12threads.res -o "$work/12threads.res"
python3 tools/scaling/asu_milp.py "$work/milp.html" "$work/12threads.res" --check
```

ASU 的解题数按该评测的成功标准统计。其 COPT 9.0.0 的输入预处理、硬件、时限和线程数都与本地 COPT 9.0.1 不同，两组数据分开解读。

## 第 4 轮 · 同机配对复测

[88 次完整尝试](round4.csv) · [原始解向量与哈希](round4.jsonl) · [RSI 计时](../../rsi.html#round-4)

沿用原来 11 题、同一台机器、单求解线程和每次 10 秒，交替运行 v3 与 v4 共 4 遍。v3 程序、冻结检查器和原始 MPS 的哈希与上轮相同，v3 的 44 次结果全部复现。下表 COPT、HiGHS 沿用上轮同机结果。这批题参与了开发，无法据此推断泛化能力。

| 每题要求 4 遍均通过 | v3 | v4 |
| --- | ---: | ---: |
| 可导入 | 5/11 | 6/11 |
| 有核验可行解 | 3/11 | 5/11 |
| 达到参考值 | 2/11 | 2/11 |
| 精确最优证书 | 1/11 | 1/11 |

新增的两个点均通过 Rust 检查及原始 MPS 核验。两题仍因 `arithmetic_limit` 停止，没有经过认证的目标界。Netlib 仍有 5 题导入失败，SC205 超出算术范围。下表按 `（目标值中位数 − 参考值）/ |参考值|` 计算，表示相对公开最小值的偏差，不能作为求解器认证的最优性间隙。

| 模型 | v4 目标值 | v4 偏差 | COPT 9.0.1 偏差 | HiGHS 1.10.0 偏差 |
| --- | ---: | ---: | ---: | ---: |
| gen-ip002 | −4595.5350893 | 3.934% | 2.676% | 0.438% |
| gen-ip054 | 7366.682710761 | 7.685% | 0.010% | 0.312% |

只提供日志可做结构审计。按上方说明准备 `$work` 和 highspy 后可重验导入及全部 32 个返回点。重新求解时使用新构建目录，本轮配对无需安装 COPT。

```sh
python3 tools/scaling/round4.py --check docs/scaling/commercial/round4.jsonl
python3 tools/scaling/round4.py --check docs/scaling/commercial/round4.jsonl --mips "$work" --netlib "$work"
cargo fetch --locked
python3 tools/rsi/build_search.py --version v4 --with-defaults --output "$work/build-v4"
python3 tools/scaling/round4.py --build "$work/build-v4" --mips "$work" --netlib "$work" --output "$work/v4.jsonl"
```

## 第 4 轮 · 实验方法

[v4 补丁](../../../tools/rsi/candidates/search-v4.patch)基于 v3。单纯形法换基时，若中间整数都能用 128 位有符号整数表示，计算 `x + y·z` 只需约分一次。否则回到交叉约分的算法重试。换基规则和精确算术保持不变，溢出仍可能中止搜索。

### 为 gen-ip054 推导有限上界

仅 v4 启用 [MPS 导入器](../../../tools/rsi/benchmark_mps.py)的 `positive_cost_box` 选项。只有常规推界无法补齐上界时才尝试这一步。模型须为纯整数最小化问题，所有变量都有有限下界 `l`，成本系数 `c` 全部严格为正，约束形如 `Ax ≤ b`。

从 `l` 出发，最多递增 128 次。每次将一个变量加 1，遵守已有边界，选择单位成本下违反量之和 `Σᵢ max(0, (Ax − b)ᵢ)` 严格下降最多的变量，平局按原始列顺序决定。找到可行点后，按成本从高到低撤销多余的增量。所得点 `p` 必须通过精确复核才能继续导入。

在 [gen-ip054](https://miplib.zib.de/WebData/instances/gen-ip054.mps.gz) 上，递增 82 次、回退 24 次，得到 `c·p = 7366.682710761`。按原始 MPS 列顺序将下面 30 个值代入 27 条约束和目标函数即可复核。

```text
0 4 0 0 0 0 1 0 0 3 0 0 9 0 0 6 7 2 10 0 0 0 0 4 0 2 10 0 0 0
```

任取成本不超过 `c·p` 的可行点 `x`，每个非负项 `cⱼ(xⱼ − lⱼ)` 都不超过 `c·(p − l)`。因此可用 `lⱼ + floor(c·(p − l) / cⱼ)` 补齐缺失的上界。**所有最优解都得以保留。** 部分成本更高的可行点可能被排除。导入器仅向求解器传递补齐边界后的模型，随即丢弃该可行点。

### 算术溢出后恢复可行解

若搜索因 `arithmetic_limit` 停止且尚无可行解，v4 可对仅含一般整数变量和 ≤ 约束的模型独立尝试最多 128 次单位递增。算法从各变量的下界出发，先尝试修复违反的约束。`gen-ip002` 已能通过常规行组合推得上界，零向量也已可行。恢复算法直接按单独增加各变量能带来的目标改善幅度排序，每次将选中的变量加 1，保持可行并重新计算。恢复出的可行解不会改变停止原因，也不附带最优性证明。
