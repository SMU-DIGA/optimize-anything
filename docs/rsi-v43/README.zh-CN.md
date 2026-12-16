# RSI v43 · 一棵能独立复验的分支切割树

[English](README.md) · [公开题与复现实验](external.zh-CN.md) · [逐题成绩](external.csv) · [组件对照](depth.csv) · [打包版复测](package.csv) · [Lean 证明](../../proofs/OptimizeProofs/TreeBound.lean)

**适用的 MPS 模型已默认启用多层分支切割。** 在项目首次测试的 16 道 OR-Library 题上，v42 已经逐题达到参考最优值，但只能自行证明 1 道最优。v43 将这个数字提高到 15 道。另测 20 道 MIPLIB 旧题，只有 5 道下界提高，仍未证明任何一道最优。

## 先手算，再运行

[五个三角形](cycles.mps)互相独立。要让每条边至少有一个端点被选中，每个三角形至少选两个顶点，任选两个就足够。最少共选 10 个。线性松弛允许每个点选一半，总数为 7.5。只把总数取整能证明至少需要 8 个。

在仓库根目录执行。需要近期稳定版 Rust 和 Python 3.10 以上版本。如果已有相应的数值环境，可直接设置 `OA_MPS_PYTHON`。

```sh
cargo build --locked --release -p optimize-cli --bin oa
python3 -m venv .venv
.venv/bin/python -m pip install highspy==1.10.0 numpy==2.2.6
export OA_MPS_PYTHON="$PWD/.venv/bin/python"
./target/release/oa solve docs/rsi-v43/cycles.mps --no-tree
./target/release/oa solve docs/rsi-v43/cycles.mps --output cycles.cert.json
./target/release/oa verify cycles.cert.json --model docs/rsi-v43/cycles.mps --json
```

本次实测，跳过树搜索时方案成本为 10、下界为 8。默认模式检查 31 个节点，最深 4 层，未添加割，下界达到 10。复验返回 `exact_integer_optimal`。复验只需 Python 标准库和原始模型文件。用 `--rsi-trace --json` 查看第 43 阶段和此前的结果。树搜索可能跳过，此时检查 `tree.ran`。显式指定 `--tree` 与默认模式相同。

## 新公开题

在[冻结提交](https://github.com/SMU-DIGA/optimize-anything/commit/f908aa1235f1c88b36f3d9d448e61352f192d485)固定候选程序、选题、[验收协议](external-protocol.json)和计分方式后，候选程序以 `--tree` 参测。每题每个引擎两次冷启动，每次 10 秒，单线程，两条并行队列，含启动、读入、搜索、证书导出和退出。共 [96 次运行](external-trials.jsonl.gz)，额外独立复验了 64 份 CLI 证书。任一次未达标则该题不能计入对应成功项。

| 16 道公开题 | v42 | v43 | HiGHS 1.10.0 |
|---|---:|---:|---:|
| 达到参考最优值 | 16 | 16 | 16 |
| 自身上下界差距不超过 1% | 8 | 16 | 16 |
| 判定最优 | 1 | 15 | 16 |
| 差距中位数 | 1.13% | 0% | 0% |
| 逐题中位耗时的中位数 | 2.12 秒 | 2.47 秒 | 0.22 秒 |

两版 CLI 都只用 HiGHS 解连续松弛。OA 按有理数核验，独立运行的 HiGHS 按数值容差报告。耗时来自不同批次，只作描述。对最小化问题，取两次中较高的方案成本 U 和较弱的下界 L，差距为 `abs(U-L)/max(1,abs(U))`。三个题组都有改善，共 15 道下界提高、1 道持平，成本不变，已有成功项全部保留，没有参考冲突，[验收通过](external.json)。这三组公开题规模较小，同组结构相似。

仓库选址证明最优从 1 道增至 4/4，广义指派从 0 道增至 5/5，多维背包从 0 道增至 6/7。唯一未证最优的是 `mknap1-6`。转回最大化口径，方案收益为 10,618，证书只保证收益不会超过 10,629。导出树有 247 个节点，深度 16，使用 33 条割。

## 算法与证明边界

1. [搜索器](../../tools/rsi/advance/search43.py)按已核验下界从弱到强选节点，优先处理可能拉低全局保证的分支。用连续松弛的小数部分和过去分支的下界增益选择整数变量。子节点继续使用已有 LP 基，初期还会从子节点的松弛解中寻找割。所有割都由[原始全局约束](../../tools/rsi/advance/cover42.py)推出，编号只追加。之前生成的对偶价格在新行上的系数默认为零。遇到接近整数的解时尝试精确恢复连续变量，依原模型检查方案成本。
2. 对整数变量 x，`x ≤ k` 与 `x ≥ k+1` 覆盖全部可行解。每个子节点继承父节点的已证下界，再尝试用本地变量界和有理对偶价格加强它。证明某个分支不可行时，把目标及常数项置零，必须为这个恒为零的目标证明严格正的下界。仅有浮点求解器报告无解不会排除分支。
3. [复验器](../../tools/rsi/advance/tree43.py)从原模型重建全局割，沿树收紧变量界。每条未排除路径必须有价格证据。两个子树都未排除时取较弱下界，只有一侧存活时取该侧。两侧都被反证才能判定该节点无解。若在第二个子节点之前停止，保留父节点。导出时，一条路径只要已能证明全树的最终下界，就省去后续子树。只保留非零价格涉及的割，重新编号后再独立复验。
4. [Lean 定理](../../proofs/OptimizeProofs/TreeBound.lean)对任意满足前提的已解码问题、全局有效割及有限树证明下界、无解、最优判定和零价格压缩规则。保留原有价格和全局行并成功扩展树时，下界不会下降。该性质不保证两次独立的限时搜索结果相同。`separation_family` 给出两次变量分支能严格胜过一次分支的一族模型。[差分测试](../../tests/proofs/tree_bound_smoke.py)对照 368 棵树和 720 个整数赋值。[完整程序等价](../formal-verification.md)仍未证明，涉及原始字节解析、证书解码、索引映射、数值搜索和调度。

[CLI 调度](../../tools/rsi/advance/worker.py)在前序搜索后使用剩余时间，最多 2 秒。适用于至多 1,024 列、2,048 行、24,000 个非零项的整数或混合整数模型。已证最优、已证无解或时间不足时可能跳过。最多 255 个节点、深度 24、256 条全局割。含负变量下界的模型仍可分支，余量舍入割有额外的非负性要求。证书也有工作量上限。未得到完整新证据时保留原有保证。

## 哪些题仍然困难

[打包版](package.json)在 Apple Silicon 上逐题冷启动一次，开启阶段记录，比较同一次运行进入第 43 阶段前后的结果。跳过时两列相同。33 秒进程保护时限内，最长一次为 9.13 秒。该诊断与上面的双次验收单独统计。

| 题组 | 进入新阶段 | 方案更便宜 | 下界提高 | 证明最优 |
|---|---:|---:|---:|---:|
| OR-Library 16 题 | 15 | 0 | 15 | 1 → 15 |
| v42 合成 20 题 | 19 | 4 | 19 | 1 → 15 |
| v42 选出的 MIPLIB 20 题 | 15 | 0 | 5 | 0 → 0 |

16 道公开题的结论和上下界与冻结版两次结果全部一致。规范化后 15 份证书完全相同，`cap43` 有一个叶节点的三个对偶价格不同。合成题中 4 次成本改善都来自充电调度。MIPLIB 中，17 题有双端点，差距中位数从 16.66% 降至 14.29%，差距不超过 1% 的仍为 2 题。其余 3 题分别只得到下界、只得到方案和证明无解。[打包版证据](package-trials.jsonl.gz)包含 56 次运行的阶段对照。

**更多割有时会拖慢证明。** [事后组件实验](external.zh-CN.md)固定方案，比较 4 种配置。单次二分、纯多层分支、多层分支加根节点割、再允许从子节点寻找全局割，分别证出 4、12、14、15 道最优。多层配置每题最多调用 255 次 LP，实际调用数不同。在 `mknap1-6` 上，纯分支只用 213 次就完成证明，两种多层加割方案都没能完成。下一步应研究如何根据已核验的下界增益和计算开销，动态决定继续加割还是展开分支。

## 复核命令

先按[数据说明](external.zh-CN.md)准备公开题。打包版的完整复验还需 v42 使用的 MIPLIB 原始输入缓存。没有缓存时可用 `--check` 核对归档和统计。

```sh
python3 -S -m tools.benchmarks.external43 --replay
python3 -S -m tools.benchmarks.depth43 --replay
python3 -S -m tools.benchmarks.package43 --replay
python3 -S -m unittest discover -s tests/benchmarks -p 'test_*43.py'
"$OA_MPS_PYTHON" -m unittest discover -s tests/rsi -p 'advance_*43.py'
python3 -S scripts/check-equivalence.py
python3 -S tests/proofs/tree_bound_smoke.py
```
