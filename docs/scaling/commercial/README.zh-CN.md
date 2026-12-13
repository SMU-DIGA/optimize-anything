# 与商业求解器的对照

[English](README.md) · **简体中文** · [项目概览](../../../README.zh-CN.md) · [项目页对照表](../../../solver-plan.zh.html#commercial) · [连续 LP 扩展评测](../expanded/README.md)

2026 年 12 月 13 日。本页区分本地实测和外部公开数据。我们尚未在相同机器、输入和预算下运行商业求解器，现有数据无法判断速度差距或证明达到同等水平。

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

各来源按自己的成功标准统计商业求解器成绩。将来进行同条件测试时，应保持模型语义一致，记录全部失败，公开软件版本、机器、线程数、容差、限时、目标值、最优界和证明状态。
