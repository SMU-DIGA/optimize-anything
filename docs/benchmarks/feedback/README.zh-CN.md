# RSI 开发基准 · 38 题

[English](README.md) · [逐题清单与选题理由](protocol.json) · [运行程序](../../../tools/benchmarks/feedback.py) · [全量终评规则](../final/README.zh-CN.md)

每改一次算法，先查它解决了哪些旧问题、丢了哪些解或证明，再决定是否投入全量评测。固定集 `rsi-feedback-1` 覆盖 12 个开发方向。30 题比较两个 CLI 构建，另 8 题比较研究算法。每个方向单列，保留失败和无参考值题，不合并总分。

**一次等待多久？** 在本机 macOS arm64 上用支持 30 秒档的 v57 和开发版 v58 试跑，缓存就绪后整套约 5 分 6 秒，包含复验和汇总。单独跑 12 道原生 JSON 题约 2 秒。运行时间随机器和算法而变。

## 选题

| 方向 | 题数 | 主要观察 |
|---|---:|---|
| LP | 3 | Netlib 快速最优、缺参考值、未给出声明 |
| MILP | 6 | MIPLIB 匹配结构、不可行、仅有可行点、带界但差距较大、仅有下界、读取失败 |
| 多维背包 | 3 | 资源维数、物品数和容量松紧变化 |
| 广义指派 | 2 | 收益最大化转最小化、缺参考值的大题 |
| 选址 | 2 | 离散开仓与连续运输，16 和 50 个候选仓库 |
| 集合覆盖 | 2 | 常规覆盖与 47,311 列铁路模型 |
| 凸二次规划 | 3 | 两个 Maros–Mészáros 转换模型和一个 8 变量活跃集压力题 |
| 非凸及整数多项式 | 3 | Rosenbrock、CUTEst HS71 和整数化的双线性最大化模型 |
| 旅行商 | 3 | 有向小图、公开 17 城题、100 城稠密图 |
| 车辆路径 | 3 | 恰好装满、多簇紧容量、100 个分散客户 |
| 项目调度 | 4 | PSPLIB 的 J30、J60、J90、J120 各一题 |
| 黑盒优化 | 4 | COCO BBOB 的可分离、多变量耦合、多尺度和多峰函数 |

[18 道 MPS](../../../tools/benchmarks/feedback_mps.py)来自冻结原件。按 v57 的 30 秒历史状态选取线性和混合整数题，覆盖 OR-Library 全部八个题组。[12 道原生 JSON](../../../tools/benchmarks/feedback_native.py)按结构和规模选择，包含公开题、改编题和固定生成题。非凸、路线等开发题不能代表 QPLIB、TSPLIB 或 CVRPLIB 全库。参考值只在求解后用于诊断。

[8 道研究题](../../../tools/benchmarks/feedback_research.py)由 Python 方法直接运行。调度比较随机重启与大邻域搜索，每次构造 64 份日程。黑盒比较差分进化与对角 CMA-ES，每次调用目标函数 100 × 维度次。两边共享种子 19 和 43。修改 CLI 不会改变这两组算法。研究题单独报告方法名和源码摘要。

## 运行

在仓库根目录使用 Python 3.10 或以上版本。首条命令可离线检查题单。首次准备只下载所选 MPS 的源文件及调度所需的压缩包和参考表。已有缓存会复用。

```sh
python3 -S -m tools.benchmarks.feedback check
python3 -m venv artifacts/feedback-env
artifacts/feedback-env/bin/python -m pip install highspy==1.10.0 numpy==2.2.6 coco-experiment==2.8.2
python3 -S -m tools.benchmarks.feedback_mps prepare
python3 -S -m tools.benchmarks.final_eval prepare --track scheduling
```

在基线源码下保存可信的 CLI 和检查器。已有冻结程序时直接指定其路径。基线需要支持 MPS 的 `--time-limit 30`。

```sh
cargo build --release --locked -p optimize-cli -p solver-lab --bin optimize-anything --bin oa-check-all
mkdir artifacts/feedback-base
cp target/release/optimize-anything target/release/oa-check-all artifacts/feedback-base/
```

切换到候选源码或完成修改后，重新构建候选程序。每次运行用新目录，默认跑全部 38 题。

```sh
cargo build --release --locked -p optimize-cli --bin optimize-anything
artifacts/feedback-env/bin/python -m tools.benchmarks.feedback run \
  --baseline artifacts/feedback-base/optimize-anything \
  --checker artifacts/feedback-base/oa-check-all \
  --output artifacts/feedback-01
artifacts/feedback-env/bin/python -m tools.benchmarks.feedback replay \
  --baseline artifacts/feedback-base/optimize-anything \
  --checker artifacts/feedback-base/oa-check-all \
  --archive artifacts/feedback-01/trials.jsonl.gz
```

只测一个方向时，给 `run` 加 `--scope milp` 等清单中的方向名。也可用 `cli`、`mps`、`json` 或 `research`。原生 JSON 组无需下载数据或安装 Python 数值库。纯研究组不需要 CLI。若两版二进制摘要相同，只能用于检查重复运行的波动。

## 读反馈

每题双方各冷启动两次，第二次交换顺序。两条队列，每次单线程，启动到退出限 30 秒，包含读取和导出。MPS 始终传入 30 秒，覆盖超过 10 秒才启用的搜索。复验耗时计入整轮等待时间，独立于单次求解限时。全部 152 次启动若都用满时限，双队列仅求解预算为 38 分钟。

1. 先看 `summary.json` 中各方向的失败和变化。发现证据错误或相互矛盾时先查原始记录。优先检查丢失的可行解、界、最优或不可行证明。
2. 在 `results.csv` 查同一题。两次都有解才保留较差的目标，两次都有界才保留较弱的界。最大化方向相反。目标与界分别列出变化，`*_by_repeat` 展示每次配对方向，`*_mixed` 提醒两次方向不同。参考值可能只是已知可行值，接近参考值不能证明最优。
3. 仅当双方两次都证明相同最优值或都证明不可行时，`time_ratio` 给出候选耗时之和除以基线耗时之和。两次运行只能提示波动，不能确立稳定加速。
4. `trials.jsonl.gz` 保存尝试和证据。重放时从原件复算 MPS 声明、用独立检查器核验原生证书、检查日程可行性或重新求值黑盒点。重放不重新计时。少题、重复、换题、证据与声明不符都会阻止生成完整报告。

全部开发题均视为已见。选题用于定位具体行为，不能估计总体胜率或证明泛化。更改题单或预算时另立版本并重跑双方。正式结论仍须按全量协议完成受影响赛道并独立核验证据。泛化需另行提前冻结未见题。

## 给下一轮 RSI 的输入

`run` 会在本地输出目录写入 `scorecard.json`。它保留公开记分卡，并在 `development_feedback` 中按方向追加发生各类变化的题数和失败尝试次数。一个模型可以同时改善目标和界，两个计数不能相加。新增部分不含逐题名称、输入或证书。也可以给 `replay` 加 `--output` 指定新目录，从已验证的记录重建记分卡。

评测本身不会调用模型。若已选择[使用提议程序](../../rsi.md)，审阅本地文件后可在 `tools/rsi/run.py --agent codex` 命令中加入 `--agent-scorecard artifacts/feedback-01/scorecard.json`。这会将记分卡作为下一轮研究的参考发送给提议程序。候选验收和留出集规则保持不变。
