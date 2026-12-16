# RSI v41 · 联合调整整数决策和连续用量

[English](README.md) · [新题](transfer.csv) · [补测](stress.csv) · [旧题](regression.csv) · [消融](ablation.csv) · [Lean 证明](../../proofs/OptimizeProofs/BlockRecourse.lean)

**未通过预设验收，CLI 默认保留 v40。** 20 道新合成题中，两版的成本和下界逐题持平。虽然 19 题的成本与 HiGHS 持平，OA 靠自己的下界只能在 1 题上保证成本距最优值不超过 1%。新搜索以 `--joint` 提供，供有开关、产量或流量联动的 MPS 模型试用。

## 跑一道配料题

在仓库根目录运行，需要 Cargo 和 Python 3.10 以上。已有数值环境时，可直接将 `OA_MPS_PYTHON` 指向该环境的 Python。

```sh
cargo build --release --locked -p optimize-cli --bin oa
python3 -m venv .venv
.venv/bin/python -m pip install highspy==1.10.0 numpy==2.2.6
export OA_MPS_PYTHON="$PWD/.venv/bin/python"
demo=$(mktemp -d)
python3 -S -m tools.benchmarks.transfer40 --export "$demo/inputs"
./target/release/oa solve "$demo/inputs/blending-4.mps" --joint --output "$demo/plan.json"
./target/release/oa verify "$demo/plan.json" --model "$demo/inputs/blending-4.mps" --json
```

这道开发题的实测成本从 2,889 降至 1,757，下降 39.18%。HiGHS 此前给出 1,574，差距仍有 11.63%。本次证书给出全局下界 223469/144。请同时保存原始 MPS 和证书。复验时可查看所有变量及取值。求解时加 `--json` 可查看 `joint.ran`、`joint.before` 及 `joint.improved_objective`。两个目标值仅比较同一次运行，缺少起始方案或未改善时相应字段为空。算法受剩余时间限制，复验证书与重新搜索是两种不同操作。

## 什么情况下必须一起调整

设两个二元开关满足 `x + z = 1`，连续用量满足 `y = q x`、`0 ≤ y ≤ q`，最小化 `c z + y`，其中 `c > q > 0`。从昂贵方案 `(0,1,0)` 出发，保留任一坐标都会迫使其余坐标恢复原值。只有三项一起变为 `(1,0,q)` 才能把成本从 c 降到 q。这给出了单个开关翻转加用量重算也会卡住的一族问题。

1. [整数块搜索](../../tools/rsi/advance/block41.py)固定块外变量，选择可随整数决策调整的有界变量。每条原始约束最多包含一个这样的变量。给定整数选择后，对该变量的所有约束求区间交集，整数变量向内取整，再按成本系数选端点。
2. 动态规划只保留尚未结算的各行左端和，已能确定的调整成本立即计入。相同阶段、相同行和的路径有相同后续选择，保留成本最低的一条即可。逐行平移并约去正的公共步长，可以缩小表格且保留状态的区别。
3. 如果多个用量相互耦合，[另一阶段](../../tools/rsi/advance/refit41.py)利用线性松弛挑出部分整数决策重新搜索，每次允许连续变量重新优化。松弛引导的邻域搜索已有[先例](https://www.scipopt.org/scip/doc/html/heur__rins_8c_source.php)。这里研究的是上述状态合并规则、独立变量的精确回填及两种搜索各自的效果。两阶段最多分配 2.1 秒和 1.25 秒，只使用余下预算。HiGHS 只做连续松弛，全程未启用 `--hybrid`。候选方案须在原模型上通过精确检查，并且优于当前方案或首次可行。

[Lean](../../proofs/OptimizeProofs/BlockRecourse.lean) 对任意符合条件的输入证明区间处理、端点最优、状态合并、步长编码及上述例族。在有限选择全部展开、状态保留了后续所需信息且待填变量相互独立时，`block_optimal` 与 `block_none_iff` 给出块内最优性和无解判据。截断后 `truncated_sound` 只保证返回的方案在该块内可行。局部失败不能推断原问题无解。[差分测试](../../tests/proofs/block_recourse_smoke.py)覆盖 2,160 个有符号分数用例和 36 张表的 316 个状态。[生产测试](../../tests/rsi/advance_block41.py)还对照了 150 个随机块的穷举结果。解析、状态提取、浮点 LP、限时调度和 Rust、Python、Lean 全程序等价仍未证明。

## 哪些效果能迁移

[冻结候选](https://github.com/SMU-DIGA/optimize-anything/commit/ecaa6e74d20cf10a0280887887c8b54f54a4cdda)时一并固定了[验收规则和题目摘要](transfer-protocol.json)。新题分为发电调度、网络带宽、灌溉和广告投放四组，每组五题，共 90 至 306 个变量。构造时的可行解没有提供给求解器，也不能作最优值。每题每个引擎两次冷启动，每次 10 秒，单线程、两队列，含启动、导出和退出。CLI 在计时外另行精确复验。独立 HiGHS 1.10.0 预留 1.3 秒退出，按数值容差报告结果。不同批次负载可能不同，时间仅作描述。

| 两次均达标 | v40 | v41 | HiGHS |
|---|---:|---:|---:|
| 有可行方案 | 20/20 | 20/20 | 20/20 |
| 成本与 HiGHS 持平 | 19/20 | 19/20 | 参照 |
| 自身差距 ≤ 1% | 1/20 | 1/20 | 20/20 |
| 判定最优 | 0/20 | 0/20 | 20/20 |
| 逐题用时中位数的中位数 | 1.54 秒 | 2.23 秒 | 0.17 秒 |

取两次中较高成本 U 和较弱下界 L，自身差距为 `(U−L)/max(1,|U|)`。OA 中位数为 9.75%，最大为 59.55%，出现在与 HiGHS 成本同为约 4,604 的 backbone-3。比较成本时，CLI 之间按精确值，和 HiGHS 比用 `1e−6 × max(1,|对方成本|)` 容差。只有 backbone-4 更贵，4,785 对 4,453，高出 7.46%。

规则要求逐题保留可行方案、下界、1% 以内及最优各项成功记录，至少两组出现降本，改善多于退步，配对相对变化中位数不大于零，单题涨幅不超过 1%。[40 对 CLI 证书](transfer-trials.jsonl.gz)逐对相同，零题改善，故[验收失败](transfer.json)。以下数据单独报告。

* **开发题。** [旧题复测](regression.json)中，20 道应用题稳定有解从 19 增至 20，blending-3 首次交付，成本 1,198。其余 19 题中 5 题降本、14 题持平。两版各有 5 题证明最优。[消融](ablation.json)以其中 10 道混合题的同一批 v40 结果为起点。固定关联变量和允许一起调整各试了 1,176 个块，前者改善 1 题，后者改善 4 题并补出首解。单用 LP 重算改善 3 题，合用改善 5 题并补出首解。每题最多 240 个块或 1,600 次 LP，组合同时获得两份预算。[记录](ablation-trials.jsonl.gz)只用于分析组件。
* **追加诊断。** 看到主测结果后，另行[固定](stress-protocol.json)生产批量和多点拆解各 6 题。[两次运行](stress-trials.jsonl.gz)中三方都交付 12 题。相对 v40，6 题降本、6 题持平，逐题相对变化中位数仅 −0.0077%。相对 HiGHS，超支中位数从 5.77% 降至 5.33%，v41 为 1 胜 2 平 9 负，唯一胜例 v40 已赢。HiGHS 报告 7 题最优，OA 两版均为零。[汇总](stress.json)
* **复现限制。** 首测 salvage-5 的成本从 7,333 降至 6,557 和 6,821，按较差值计算，相对 HiGHS 的 5,536，超支从 32.46% 降至 23.21%。打包版启用 `--joint` 在 42 道混合题上均交付可复验方案，41 道复现原记录的成本和下界。例外就是这题。冻结版和打包版随后交替各跑三次，全部只降至 7,289，超支 31.67%。[六次复测证书](sensitivity.json.gz)均通过，原因尚未查明。
* **97 道已见 MIPLIB 题。** 每题三次，与历史 v40 比较。共同稳定有解的 63 题中，12 题降本、42 题持平、9 题退步，sp98ir 最多涨 18.68%。toll-like 和 csched010 下界变弱。两个有参考最优值的子集仍分别有 22/38 和 41/50 稳定有解，5/38 和 16/50 距参考不超过 1%。[旧题日志](regression.jsonl.gz)含 20 道应用题，共 331 次，复验 328 份证书，同一个输入被拒三次。[neos-1223462 的参考冲突](../rsi-v39/README.zh-CN.md)仍保留且不计成功。

## 先选最便宜的起点，最后一定更便宜吗？

在 salvage-5 上，答案是否定的。[单题诊断](../../tools/benchmarks/starts41.py)从 v27 的方案开始，保留 v28 两段搜索每次严格改善的方案，加上原方案共 21 个起点。对每个起点独立运行 v39 的 LP 邻域搜索，再运行 v41 的 LP 重算。各自的调用上限固定为 3,000 次循环内 LP 求解和 1,600 次含初始松弛的求解，未执行整数块搜索。两次从头运行的 [63 个向量](starts.json.gz)逐项相同，均在原模型上精确复验。

| 起点成本 | v39 搜索后 | v41 重算后 |
|---:|---:|---:|
| 10,185 | 5,594 | 5,594 |
| 10,151（最低） | 7,333 | 7,289 |

[全部 21 条路径](starts.csv)的最终成本中位数为 7,188，范围为 5,594 至 8,321。13 个较贵起点最后优于最低成本起点。在 210 对起点中，有 109 对出现成本排序反转。这些路径来自同一道题，不能当作独立样本。5,594 在进入 v41 前就已取得，不能记作 v41 的收益。事后跑完所有起点也超出单次 CLI 预算。这个反例说明早期选择会影响结果，尚不能解释首测为何得到 6,557 和 6,821。后续可在相同总预算下比较保留单个起点与多个差异较大的起点。

## 复核与下一步

```sh
python3 -S -m tools.benchmarks.transfer41 --replay
python3 -S -m tools.benchmarks.stress41 --replay
python3 -S -m tools.benchmarks.starts41 --check
"$OA_MPS_PYTHON" -m tools.benchmarks.starts41 --repeat
python3 -S -m tools.benchmarks.audit41 --check
python3 -S -m tools.benchmarks.ablation41 --check
python3 -S -m unittest discover -s tests/benchmarks -p test_ablation41.py
bash scripts/check-proofs.sh
python3 -S tests/proofs/block_recourse_smoke.py
```

旧题的 `audit41 --check` 检查归档与计分。用 `--replay` 复验原始输入还需要本地 `artifacts/v39/blind` 和 `artifacts/gap/holdout` 的模型缓存。下一轮优先研究开关与流量联动时可独立核验的下界。先在相同调用次数下检查界的强度，再用独立新题和重复计时检验稳定性。
