# RSI 开发基准 · 120 题与 38 题

[English](README.md) · [120 题清单与选题理由](protocol-120.json) · [原 38 题](protocol.json) · [运行程序](../../../tools/benchmarks/feedback.py) · [全量终评规则](../final/README.zh-CN.md)

**建议用 120 题检查一次改动是否在不同规模上都有效。** 改动只影响一个求解器时，先跑对应方向。38 题保留为快速回归检查。每个方向单独报告，失败、超时和缺少参考值的输入都保留，不合并总分。

| 选择 | 对比两版 CLI | 对比研究算法 | 冷启动次数 | 本机一次完整反馈 |
|---|---:|---:|---:|---:|
| `--panel 38` | 30 | 8 | 152 | 5 分 6 秒 |
| `--panel 120` | 90 | 30 | 480 | 20 分 52 秒 |
| `--panel 120 --scope json` | 36 | 0 | 144 | 8.9 秒 |
| `--panel 120 --scope research` | 0 | 30 | 120 | 21.8 秒 |

2026 年 12 月 18 日在 arm64 macOS 上各实测一轮，比较支持 30 秒档的 v57 和开发版 v58。调度与黑盒分别比较两种固定的 Python 方法。只改 CLI 时关注前 90 道。表中各行是独立运行，包含从缓存准备输入、求解、复验和汇总。首次下载和构建另计，等待时间随机器和算法变化。

120 题全套耗时 1,251.5 秒。为定位时间花在哪里，把各档所有计时尝试的耗时相加再除以两条队列，小型约 257 秒、中型约 403 秒、大型约 497 秒。其余约 93 秒包含准备输入、复验、队列空闲及汇总。分档数值只表示在这轮运行中占用的时间，单独跑某一档时还要计入这些开销。

## 120 题覆盖哪些规模

`rsi-feedback-2` 在每个方向单独划分小、中、大，每格给出选中的实际规模范围。前六行按预处理前的 MPS 列数，背包每件物品对应一列。其余按原生变量数、城市数、客户数、作业数或函数维度。规模相同的题也会改变结构。**每个方向的每个规模都有常规题。**

| 开发方向 | 小 / 中 / 大题数 | 小型 | 中型 | 大型 | 主要变化 |
|---|---:|---:|---:|---:|---|
| 线性规划 | 3 / 3 / 3 | 32–384 | 760–1,818 | 10,500–22,275 | 宽矩阵、高矩阵、退化与证书 |
| 混合整数规划 | 4 / 6 / 8 | 34–524 | 2,298–20,315 | 32,504–87,482 | 可行性、界、最优和不可行证明 |
| 多维背包 | 3 / 3 / 3 | 100 | 250 | 500 | 每档覆盖 5、10、30 种资源，轮换三档容量 |
| 广义指派 | 2 / 2 / 2 | 75–150 | 300–500 | 2,000–4,000 | 收益转成本、代理数与任务数 |
| 选址 | 2 / 2 / 2 | 816 | 1,275 | 2,550 和 100,100 | 开仓成本、容量与配送比例 |
| 集合覆盖 | 2 / 2 / 2 | 500–1,000 | 3,000 | 10,000–47,311 | 密度、稀疏铁路模型 |
| 凸二次规划 | 3 / 3 / 3 | 2–3 | 4–5 | 8 和 9 | 秩亏、密集曲率、同时取等的约束 |
| 非凸及整数多项式 | 3 / 3 / 3 | 1–2 | 4–5 | 8 和 9 | 整数、双井、八次耦合目标 |
| 旅行商 | 3 / 3 / 3 | 6–26 | 48–76 | 100–150 | 有向距离、欧氏距离、地理距离 |
| 车辆路径 | 3 / 3 / 3 | 8–32 | 100 | 152–255 | 固定客户数改变需求和容量，加入大车队 |
| 项目调度 | 3 / 6 / 3 | 30 | 60 和 90 | 120 | 每个作业数下覆盖三档资源压力 |
| 黑盒优化 | 6 / 6 / 6 | 2 和 3 | 5 和 10 | 20 和 40 | 每个维度三个函数，共 18 个不同函数 |
| **合计** | **37 / 42 / 41** | **37 题** | **42 题** | **41 题** | **120 个不同输入** |

**大题里有 37 道常规题和 4 道输入上限检查。** 其中 8 道大型 MILP 有 7 道在 v57 能被受理，5 道超过 4 万列。另 1 道超过 65,536 行。选址有 1 道超过 10 万列，凸二次规划与多项式各有 1 道超过 8 变量。这四题标为 `boundary=true`，单列检查支持范围，保留在分母里，不比较速度。即使归入大档，8 变量也只能检验当前原生求解器的上限附近。

**难度是运行前的估计。** [54 道 MPS](../../../tools/benchmarks/feedback_mps_v2.py)中，Netlib 和 MIPLIB 参考 v57 的 30 秒历史记录，OR-Library 按结构选择。[36 道原生 JSON](../../../tools/benchmarks/feedback_native_v2.py)包括公开、转换和固定生成的模型。[30 道研究题](../../../tools/benchmarks/feedback_research_v2.py)按调度资源压力和黑盒函数特征选择。预计易、中、难分别为 31、44、45 题，其中小型难题有 5 道，大型易题只有 1 道。难度和规模有关，不能据此单独归因。92 题有数值参考，1 题的参考结论是不可行，27 题没有参考信息。参考信息只在求解后使用。

两版有 36 个相同输入。新版把原来的两道小背包换成更完整的物品数与资源数组合。原 `rsi-feedback-1` 保持不变，包括 [18 道 MPS](../../../tools/benchmarks/feedback_mps.py)、[12 道原生 JSON](../../../tools/benchmarks/feedback_native.py) 和 [8 道研究题](../../../tools/benchmarks/feedback_research.py)。两版都有 12 个开发方向，非凸开发样本无法代表 QPLIB 全库。

两套研究题都用种子 19 和 43。调度比较随机重启与大邻域搜索，每次构造 64 份日程。黑盒比较差分进化与对角 CMA-ES，每次调用目标函数 100 × 维度次。报告记录方法名和源码摘要。

## 运行

在仓库根目录使用 Python 3.10 或以上版本。首条命令可离线检查两版题单。首次准备按需下载缺少的原件、压缩包和参考表。120 题中的 XML100 解压需要 bsdtar（macOS 自带 tar，Linux 可用 libarchive-tools）。两版各准备一次。只跑 120 题可省略第一条 `prepare`，38 题独有的两个背包数据文件不会自动下载。

```sh
python3 -S -m tools.benchmarks.feedback check
python3 -m venv artifacts/feedback-env
artifacts/feedback-env/bin/python -m pip install highspy==1.10.0 numpy==2.2.6 coco-experiment==2.8.2
python3 -S -m tools.benchmarks.feedback prepare --panel 38
python3 -S -m tools.benchmarks.feedback prepare --panel 120
```

在基线源码下保存可信的 CLI 和检查器。已有冻结程序时直接指定其路径。基线需要支持 MPS 的 `--time-limit 30`。

```sh
cargo build --release --locked -p optimize-cli -p solver-lab --bin optimize-anything --bin oa-check-all
mkdir artifacts/feedback-base
cp target/release/optimize-anything target/release/oa-check-all artifacts/feedback-base/
```

切换到候选源码或完成修改后，重新构建候选程序。每次运行用新目录。以下命令跑 120 题。省略 `--panel` 时沿用原来的 38 题。回放从日志识别版本和范围。

```sh
cargo build --release --locked -p optimize-cli --bin optimize-anything
artifacts/feedback-env/bin/python -m tools.benchmarks.feedback run --panel 120 \
  --baseline artifacts/feedback-base/optimize-anything \
  --checker artifacts/feedback-base/oa-check-all \
  --output artifacts/feedback-01
artifacts/feedback-env/bin/python -m tools.benchmarks.feedback replay \
  --baseline artifacts/feedback-base/optimize-anything \
  --checker artifacts/feedback-base/oa-check-all \
  --archive artifacts/feedback-01/trials.jsonl.gz
```

只测一个方向时，给 `run` 加 `--scope milp` 等清单中的方向名。也可用 `cli`、`mps`、`json` 或 `research`。120 题可加 `--size-band small`、`medium` 或 `large`。例如 `--panel 120 --scope milp --size-band large` 跑 8 道大型 MILP。原生 JSON 组无需 Python 数值库，120 题中的公开路线题需要先准备数据。纯研究组不需要 CLI。若两版二进制摘要相同，只能用于检查重复运行的波动。

## 读反馈

每题双方各冷启动两次，第二次交换顺序。两条队列，每次单线程，启动到退出限 30 秒，包含读取和导出。MPS 始终传入 30 秒，覆盖超过 10 秒才启用的搜索。复验耗时计入整轮等待时间，独立于单次求解限时。如果每次都用满时限，双队列仅求解预算为 38 分钟或 120 分钟。

1. 先看 `summary.json` 中各方向的失败和变化。120 题的 `by_size` 按规模分开列出常规题（`ordinary`）和超限题（`limit_probes`）。`paired_objectives` 和 `paired_bounds` 分别统计双方两次都给出可核验目标值和界的题数。发现证据错误或相互矛盾时先查原始记录。优先检查丢失的可行解、界、最优或不可行证明。
2. 在 `results.csv` 查同一题。两次都有解才保留较差的目标，两次都有界才保留较弱的界。最大化方向相反。目标与界分别列出变化，`*_by_repeat` 展示每次配对方向，`*_mixed` 提醒两次方向不同。参考值可能只是已知可行值，接近参考值不能证明最优。若精确最优证明与经过舍入的参考值相差超过 `1e-6 × max(1, |参考值|)`，标记 `reference_differs` 供复核，例如 Netlib 的 e226。
3. 仅当四次运行都证明同一最优值或都证明不可行，且没有证据冲突和超限标记时，`time_ratio` 给出候选耗时之和除以基线耗时之和。两次运行只能提示波动，不能确立稳定加速。
4. `trials.jsonl.gz` 保存尝试和证据。重放时从原件复算 MPS 声明、用独立检查器核验原生证书、检查日程可行性或重新求值黑盒点。重放不重新计时。少题、重复、换题、证据与声明不符都会阻止生成完整报告。

全部开发题均视为已见。选题用于定位具体行为，不能估计总体胜率或证明泛化。更改题单或预算时另立版本并重跑双方。正式结论仍须按全量协议完成受影响赛道并独立核验证据。泛化需另行提前冻结未见题。

## 给下一轮 RSI 的输入

`run` 会在本地输出目录写入 `scorecard.json`。它保留公开记分卡，并在 `development_feedback` 中按方向追加发生各类变化的题数和失败尝试次数。120 题还会给出分规模的统计。一个模型可以同时改善目标和界，两个计数不能相加。新增部分不含逐题名称、输入或证书。也可以给 `replay` 加 `--output` 指定新目录，从已验证的记录重建记分卡。

评测本身不会调用模型。若已选择[使用提议程序](../../rsi.md)，审阅本地文件后可在 `tools/rsi/run.py --agent codex` 命令中加入 `--agent-scorecard artifacts/feedback-01/scorecard.json`。这会将记分卡作为下一轮研究的参考发送给提议程序。候选验收和留出集规则保持不变。
