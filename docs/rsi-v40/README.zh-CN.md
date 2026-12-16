# RSI v40 · 从采购方案到无解证明

[English](README.md) · [新应用题](transfer.csv) · [旧题复测](regression.csv) · [消融实验](ablation.csv) · [算法定理](../../proofs/OptimizeProofs/RowSupport.lean)

**能否把“这条等式凑不出来”变成可信的搜索规则，并让更多用户拿到方案？** 本轮证明了规则的安全性。整套搜索在已见题上多交付 4 个方案，20 道新合成题上未测出增益。离 HiGHS 最大的可见差距仍是成本和最优性证明。

## 用两份只差一行的模型试一下

从仓库根目录运行。MPS 求解需要 Python 3.10+ 与数值依赖，复验仅用 Python 标准库。已有相应环境可直接设置 `OA_MPS_PYTHON`。

```sh
cargo build --release --locked -p optimize-cli --bin oa
python3 -m venv .venv
.venv/bin/python -m pip install highspy==1.10.0 numpy==2.2.6
export OA_MPS_PYTHON="$PWD/.venv/bin/python"
./target/release/oa solve docs/rsi-v40/kits.mps --output kits.json
./target/release/oa verify kits.json --model docs/rsi-v40/kits.mps --json
./target/release/oa solve docs/rsi-v40/shortage.mps --output shortage.json
./target/release/oa verify shortage.json --model docs/rsi-v40/shortage.mps --json
```

[采购模型](kits.mps)要求刚好买到 9 件。六种包装各限一个，数量是 1、2、3、3、5、5。选 X、B、D 共 9 件，成本 **9**，下界也是 9，结论为 `exact_integer_optimal`。保留原始 MPS 和证书。大模型只预览部分列，求解加 `--json` 可取完整的 `result.columns` 与 `result.solution`。单独拿到 `certified_lower_bound` 时还没有可用方案。

[缺货模型](shortage.mps)把 HOLD 从 0 改成 1，结论为 `exact_infeasible`。终端直接显示已复验的推导和最后冲突的约束。按 MPS 顺序跳过 N 行，终端从 1 编号，证书中的 `evidence.contradiction` 和 JSON 的 `conflict_preview` 从 0 编号。最多预览 8 个推导步骤。过长或有歧义的等式只显示约束编号。

1. DEMAND 行中，如果 X=0，剩下的 2、3、3、5、5 凑不出 9，所以 X=1。
2. SOURCE 行要求 X + RESERVE = 1，因此 RESERVE=0。
3. HOLD 行要求 RESERVE=1，矛盾。[CLI 测试](../../tests/cli/advance_mps.py)把第一步改成 X=0，复验器拒绝该证书。

## 技术贡献及其边界

[背包约束的动态规划传播](https://mat.tepper.cmu.edu/trick/annals03.pdf)和 [LP 引导的下潜搜索](https://www.scipopt.org/doc/html/DIVINGHEUR.php)都有先例。本轮给出可复核的组合方法、严格区分剪枝能力的一族反例和逐步反证格式，未主张这些基础算法首创。

* [搜索端](../../tools/rsi/advance/support40.py)把有界纯整数等式精确缩放，减去最小活动量，将负系数的取值方向翻转。对于各权重的可用次数 m，检查目标 d 和镜像目标 Σwm − d 中较小者。略去超过目标的步长，用剩余步长的最大公约数和单一权重容量先筛，再用位集计算可达和。每种二元权重只需移除一个单位，分别测试取 0 或 1 后是否还有补全。只对受影响的行继续传播。缩放后目标超过 2048 或需要超过 256 次移位时，未决选择保留。
* [首解搜索](../../tools/rsi/advance/search40.py)在还没有方案且存在合适等式时，按 LP 解与等式结构选择变量，试探一批取值，保留单变量分支，必要时切换为可行性目标重启。默认 CLI 只让 HiGHS 求连续松弛。候选必须通过原模型的精确核算。整个版本还调整了大题的时间分配，成绩不能归给单项改动。
* 只有从空赋值开始的传播能提议全局反证。[独立复验器](../../tools/rsi/advance/rowproof40.py)从原始有理数行重建取值范围，按二进制分组处理重复步长，逐步排除相反取值，最后检查冲突行。超出预算便拒绝证明。它无需相信搜索器的位集、浮点 LP 或分支记录。
* [Lean](../../proofs/OptimizeProofs/RowSupport.lean) 的 `trial_iff`、`prune_preserves`、`packed_bits_iff`、`refute_sound` 等定理覆盖满足假设的整类输入。反证要求每步投影覆盖原问题所有剩余解。[差分测试](../../tests/proofs/row_support_smoke.py)对 4,572 行的 13,716 个结果逐一比较。解析、索引映射、时间预算以及 Rust、Python、Lean 整个程序的等价性仍未全部证明。

### 什么时候比最大公约数检查更强？

对二元变量考虑 `2x + 3(a+b) + 5(c+d) + 19 Σzᵢ = 9 + 19k`，其中有 2k 个 z。前五项介于 0 和 18 之间，模 19 必须等于 9，却取不到 9。`separation_family` 对任意整数 k 和任意整数尾和作了证明。[生产测试](../../tests/rsi/advance_support40.py)对 k=0…108 验证区间和强化公约数两种检查都保留每个变量的两个值，而完整检查发现矛盾。k=108 时直接检查超出预算，固定一个权重为 19 的变量后，两种取值都可查。k=109 时这一轮保守地不下结论。

[小规模穷举](strength.json)覆盖最多六项、权重 1 到 9 的全部 5,005 种多重集，枚举 242,815 个赋值。在 150,150 个余量查询中有 52,063 个不可达。区间、普通公约数、强化公约数和完整位集分别识别 10,010、14,441、36,098 和 52,063 个。完整检查没有误删。这只衡量单行。

[等工作量上限对照](ablation.json)固定分支规则和随机种子，每次单独的首解搜索最多调用 128 次 LP。9 道 v39 没有稳定解、HiGHS 复测有解的题上，关闭传播、区间、强化公约数和完整方法都解出相同 4 题，分别用 809、777、777、777 次 LP。新合成题四组都解出 16/20，各用 1,140 次 LP。**位集没有进一步节省 LP 调用，也没有增加交付数。** 这是对组件的检验，不能用来推断整套 CLI 的速度。

## 离 HiGHS 还有多远

[预先冻结的 20 道合成题](transfer-protocol.json)含排班、生产、运输、配料各 5 题，109 至 915 个变量。每题构造时已知一个可行方案，未给求解器，也未当作最优值。每个引擎两次冷启动，每次 10 秒，单线程、两队列。计时含启动、读入、求解、导出和退出，额外复验单独进行。HiGHS 1.10.0 预留 1.3 秒退出。两次都交付才计入。不同批次中位时间只供参考。

| 新题 | v39 | v40 | HiGHS |
|---|---:|---:|---:|
| 稳定有解 | 19/20 | 19/20 | 20/20 |
| 自身上下界差距 ≤ 1% | 5/20 | 5/20 | 15/20 |
| 判定最优 | 5/20 | 5/20 | 15/20 |
| 逐题中位时间的中位数 | 1.65 秒 | 1.64 秒 | 1.76 秒 |

差距用两次的最大成本和最小下界计算，分母为 max(1, 成本绝对值)。CLI 证书按有理数核验，独立运行的 HiGHS 按数值容差报告。两版 CLI 的 40 对证书完全一致。按最差成本，双方有解的 19 题中 v40 对 HiGHS 为 1 胜、6 平、12 负，相对成本差中位数 +1.24%。配料题 blending-4 为 2,889 对 1,574，高出 83.5%，blending-3 则只有 HiGHS 交付。五道排班题两边全部判定最优。[逐题数据](transfer.csv)和[运行日志](transfer-trials.jsonl.gz)均可查。

[97 道已见题](regression.json)按每题三次、每次 10 秒复测 v40，同历史 v39 比较。此前 42 题中有参考值的 38 题稳定有解从 18 升至 22，距参考值 1% 以内仍为 5。HiGHS 的[单独复测](../rsi-v39/reserve.json)分别为 23、8。新增 4 题都在 neos 系列，原有 18 题里 7 题成本降低、11 题持平。55 道开发题中 50 题有参考值，稳定有解 41 题、距参考值 1% 以内 16 题，两项未变。共 291 次运行，[288 份证书](regression.jsonl.gz)逐次复验，另有 3 次因同一文件超大而拒绝。保留 [neos-1223462 参考冲突](../rsi-v39/README.zh-CN.md)，不给无解计分。已见题不能证明泛化。

## 复核与下一步

```sh
python3 -S -m tools.benchmarks.transfer40 --replay
python3 -S -m tools.benchmarks.row_strength40 --check
python3 -S -m tools.benchmarks.ablation40 --check
python3 -S -m tools.benchmarks.audit40 --check
bash scripts/check-proofs.sh
python3 -S tests/proofs/row_support_smoke.py
```

原始数据在本地缓存时，用 `python3 -S -m tools.benchmarks.audit40 --replay` 和 `python3 -S -m tools.benchmarks.ablation40 --replay` 回放旧题与[消融证书](ablation-trials.jsonl.gz)。用 `python3 -S -m tools.benchmarks.transfer40 --export /tmp/oa-v40-inputs` 可从零重建新题。见[采集器](../../tools/benchmarks/transfer40.py)和[运行摘要](transfer.json)。

[实验版源码](https://github.com/SMU-DIGA/optimize-anything/commit/9c2c88a1b9e20c371c7a4ebce776442042184ce4)对应二进制摘要前缀 `00388d84`。之后修复了分数上下界下整数分支可能覆盖推导值的问题。此次可读的 116 份输入都没有这种变量。补充了冲突预览的 macOS arm64 安装包内程序（`05a9e84b`）复跑 40 次，新题证书全部一致，保留原始计时。没有为这一轮发布版本标签。

下一轮先研究同时调整生产开关和连续用量的邻域搜索。用等预算消融检验能否降低高成本尾部，同时保住已有可行方案和界。再冻结版本，另选未参与开发的应用题和公开模型验证，单列超时与无解，不复用这 20 题作盲测。
