# RSI v42 · 开关与流量联动时，怎样证明方案足够好

[English](README.md) · [20 道新题](transfer.csv) · [MIPLIB 实测](cli.csv) · [下界消融](ablation.csv) · [多起点](starts.zh-CN.md) · [Lean 证明](../../proofs/OptimizeProofs/ResidualCover.lean)

**通过预设验收，默认 CLI 启用新下界。** 20 道新合成题中，14 道下界提高，6 道持平，方案成本全部不变。可证明差距的中位数从 9.02% 降至 3.33%。与 HiGHS 相比仍有 7 道题更贵，证明最优的题数为 1 对 20。两版独立冷启动时，另有两道 MIPLIB 旧题成本上升。

## 试一份可以手算的证书

在仓库根目录执行。需要 Cargo 和 Python 3.10 以上。已有数值环境时，直接设置 `OA_MPS_PYTHON` 即可。复验只用 Python 标准库。

```sh
cargo build --release --locked -p optimize-cli --bin oa
python3 -m venv .venv
.venv/bin/python -m pip install highspy==1.10.0 numpy==2.2.6
export OA_MPS_PYTHON="$PWD/.venv/bin/python"
./target/release/oa solve docs/rsi-v42/service.mps --output service.json
./target/release/oa verify service.json --model docs/rsi-v42/service.mps --json
```

[四个服务点](service.mps)分别要求 3、4、5、6 个单位，每单位成本为 1。开通费分别为 30、40、50、60。每个服务点供给量 x 必须满足 `x ≤ 10 y`，其中 y 为二元开关。线性松弛允许只开 30% 并只付 30% 的费用。整数模型要求每个点都开通。需求为 d 时，可将约束收紧为 `x ≤ d y`。v41 的下界为 104，v42 的下界为 198，等于实际成本 180 + 18 = 198，复验应显示 `exact_integer_optimal`。

保留原始 MPS 文件与证书。求解时加 `--rsi-trace --json` 可检查第 42 阶段及更早的结果，`final` 指向最终证书。新阶段只用剩余时间，在已有整数搜索后运行，最多分配 1.25 秒。适用范围为非负的混合整数模型，最多 1,024 列、2,048 行和 24,000 个非零项，并能识别关联开关。已证明最优、已证无解、时间不足或条件不满足时可能跳过。无需额外参数。`--joint` 仍为可选项，本轮所有对照均未启用它或 `--hybrid`。

## 算法与证明边界

[混合整数舍入与行聚合](https://webdoc.sub.gwdg.de/ebook/serien/e/CORE/dp9839.pdf)和[利用变量上界进行替换](https://www.scipopt.org/doc-10.0.0/html/sepa__aggregation_8c.php)已有研究。本轮的技术工作是将流量投影、余量舍入和分支两侧的对偶价格组合成可从原始约束独立重建的证书，并逐步测量各部分的效果。

1. [生成候选](../../tools/rsi/advance/separate42.py)时，可沿流量最大的边合并至多 8 条相邻平衡等式，消去中间用量。若 `x ≤ M y` 且 `x ≤ U`，y 为非负整数，则 `x ≤ min(M,U) y`。正系数流量可按开关容量替换，也可保留为非负余量。负系数项可使用未用容量 `M y − x`。有整数上界的开关还可以改写成与上界的差值。
2. 将结果写成 `Σ aᵢ yᵢ + s ≥ d`，其中 `s ≥ 0`，y 为非负整数，a 和 d 可带符号。给定正步长 δ，将 d 写成 `kδ + r`、aᵢ 写成 `qᵢδ + tᵢ`，整商向下取整，`0 < r < δ`，`0 ≤ tᵢ < δ`。合法的新不等式为 **Σ (qᵢ r + min(tᵢ,r)) yᵢ + s ≥ (k+1) r**。当 d 为步长的整数倍时跳过。若 δ 大于正需求和所有非负系数，就得到按需求截断每个容量的特例。
3. 最多做六轮分离，按浮点违反程度挑选不等式。可对一个整数变量做二分，在两侧分别给同一批不等式定价。证书只记录操作、原始行索引、步长、价格以及可选分支。[核验器](../../tools/rsi/advance/cover42.py)从原始有理数模型重建各行，验算对偶价格、变量界和两个子问题，分支时取两侧较小的下界。多条不等式可以共用开关，所有价格都要在同一个目标中结算。只接受更强且不超过已有可行成本的下界。
4. [Lean 定理](../../proofs/OptimizeProofs/ResidualCover.lean)对满足前提的任意输入证明投影、舍入、变量还原及有效不等式的组合。`augmented_bound` 和 `split_bound` 将新增行的有效性接到原有 Python 下界计算的 Lean 翻译。对任意正有理数 d，`separation_family` 给出容量为 2d、线性松弛只需半个开关、舍入后必须全开的一族例子。[差分测试](../../tests/proofs/residual_cover_smoke.py)覆盖 1,547 个舍入用例、480 个投影用例和 24,570 次整数赋值检查。原始字节解析、提取源行、浮点选行、限时调度及 Rust、Python、Lean 完整程序等价仍未证明。

## 预先固定的新题检验

[冻结提交](https://github.com/SMU-DIGA/optimize-anything/commit/8be52741de07808d4a6710053df7deb02394b441)包含求解器与[协议](transfer-protocol.json)。20 道新题含 40 至 180 个变量。构造时的可行方案不交给求解器，也不能证明最优。比较 v41 打包版默认模式和 v42 默认模式。OA 只用 HiGHS 解连续松弛，单独运行的 HiGHS 1.10.0 可做整数搜索。每题每个引擎冷启动两次，每次 10 秒，单线程，两条并行队列，含启动、求解、导出和退出。HiGHS 预留 1.3 秒退出，按数值容差报告。CLI 另在计时外精确复验。[120 次记录](transfer-trials.jsonl.gz)包含 80 份 CLI 证书。各批次负载不同，时间仅供参考。

| 两次均达标 | v41 | v42 | HiGHS |
|---|---:|---:|---:|
| 可行方案 | 20/20 | 20/20 | 20/20 |
| 成本距 HiGHS 不超过 1% | 16/20 | 16/20 | 参照 |
| 自身可证明差距不超过 1% | 1/20 | 5/20 | 20/20 |
| 判定最优 | 0/20 | 1/20 | 20/20 |
| 逐题中位时间的中位数 | 1.26 秒 | 1.40 秒 | 0.14 秒 |

取两次的较高成本 U 与较弱下界 L，差距按 `|U−L| / max(1,|U|)` 计算。验收要求逐题保留可行解、下界、差距不超过 1% 及最优各项成功，至少两个题组有下界提高，改善多于退步，共同覆盖题目的差距中位数严格下降，单题成本涨幅不超过 1%。[结果](transfer.json)满足全部要求。对 HiGHS 的成本比较采用 `1e−6 × max(1,|对方成本|)` 容差，13 平 7 负。filtration-0 的下界升至成本 1,005。relief-4 成本 3,539 对约 3,240，高出 9.23%，自身差距仍有 36.28%。

| 每组 5 题 | 下界提高 | v41 差距中位数 | v42 差距中位数 |
|---|---:|---:|---:|
| 车辆充电 | 5 | 10.33% | 0.37% |
| 水处理 | 5 | 5.56% | 4.25% |
| 云存储容灾 | 0 | 2.74% | 2.74% |
| 救灾运输 | 4 | 28.69% | 27.31% |

## 旧题与负面结果

* **组件消融。** 固定 v41 的 32 道合成题方案，保留旧界和候选界中更强的一个。基线、单行、合并多行、再允许一次分支的中位差距为 23.48%、10.64%、5.65%、4.60%。后面三组分别用了 155、169、1,365 次 LP 求解。每组最多六轮，放宽计时限制，不能据此比较速度。backbone-3 成本始终是 4,604，差距从 59.55% 降到 5.19%。[96 份候选证书](ablation-trials.jsonl.gz) · [汇总](ablation.json)
* **公开题组件筛查。** [97 道 MIPLIB 旧题](public.csv)中仅 20 题适用，均来自开发组。单独分配 1.25 秒，有 4 题下界更强，qiu 首次得到下界，1 题旧界更好，1 题超时，13 题没有候选。固定旧成本后，62 道原有方案、下界和参考最优值的题中，中位差距从 37.50% 降到 35.51%。[参考冲突](../rsi-v39/README.zh-CN.md)继续保留且不计分。[记录](public-trials.jsonl.gz) · [汇总](public.json)
* **完整 CLI 复测。** 同一批 20 道适用题，每版各冷启动一次，记录阶段结果。16 题进入新阶段，4 题下界变强，18 个已有方案的成本在该阶段内不变。独立运行之间，aflow30a 从 1,321 涨到 1,336，neos-1442119 从 −181 变为 −180。两项差异在第 42 阶段之前已经出现。17 道可比题的中位差距从 17.56% 降至 15.99%，但差距在 1% 以内的从 2 题降至 1 题。这里 qiu 只交付方案。单次观测不能确定波动原因。[40 次记录](cli-trials.jsonl.gz) · [汇总](cli.json)
* **多起点。** [12 道旧题每种策略各用 4,600 次 LP 求解](starts.zh-CN.md)，把一半预算分给另一个起点，1 胜 6 平 5 负。保留原有搜索。下一轮优先研究云存储的多场景联动约束、运输题的多种货物共享运力，以及固定工作量下方案成本的稳定性。

## 复核

```sh
python3 -S -m tools.benchmarks.transfer42 --replay
python3 -S -m tools.benchmarks.ablation42 --check
python3 -S -m tools.benchmarks.starts42 --check
python3 -S -m tools.benchmarks.public42 --check
python3 -S -m tools.benchmarks.cli42 --check
python3 -S -m unittest discover -s tests/benchmarks -p 'test_*42.py'
bash scripts/check-proofs.sh
python3 -S tests/proofs/residual_cover_smoke.py
```

把两个公开题检查器 `public42` 和 `cli42` 的 `--check` 换成 `--replay` 可用原始输入复验。需要已有的 `artifacts/v39/blind` 和 `artifacts/gap/holdout` 模型缓存。新题可用 `python3 -S -m tools.benchmarks.transfer42 --export /tmp/oa42-inputs` 生成，目标目录须尚未创建。
