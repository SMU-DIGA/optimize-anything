# RSI 方法换一批题还有效吗？

[English](README.md) · **简体中文** · [规模曲线](../project/index.zh-CN.html#validation) · [前一轮实验](../rsi-tracks/README.zh-CN.md) · [14 张曲线总览图](curves.zh-CN.svg)

本轮固定算法，测试 **1,500 个不同问题**。同一个模型换版本、重复运行、改变预算或搜索种子，都只算一道题。四组实验分别考察求解速度、证明强度和解质量。把它们合成一个胜率会掩盖找到更好的解与给出更强证明之间的差别。

## 300 个线性、整数与凸二次规划模型

[生成器](../../tools/rsi/validation_scale.py)对每种规模使用 12 个种子（701–712）。分数背包和环形线性规划有 8–1,024 个变量，二元背包有 4–64 个变量，对角凸二次规划有 2–8 个变量。各类问题分别通过单位重量收益排序、边约束加权求和、动态规划、预先构造满足最优性条件且资源约束取等的解，独立得到精确参考值。

原版、v3 和 v4 实验程序在连续 LP 上统一使用 Dantzig 规则，整数与二次模型走各版本常规求解流程。每题每版各跑 3 次，轮换执行顺序，共 2,700 次。求解时限 500 毫秒，包含进程启动。核验另给 1,000 毫秒。某一版须连续 3 次都证明达到参考最优值，该题才计为已证明。共同通过题目的耗时先按题取求解时间中位数，再跨题取中位数。PAR-2 计入每一次运行，每次未能证明最优都按 1,000 毫秒计。

在同一台 Apple M2 Pro 上用相同的程序、模型和执行顺序完整扫描两轮，共 5,400 次。两轮都得到相同的 300 份去重证书。首轮保留首次启动开销和全部 4 次超时，原版在一道 1,024 变量环图题上有一次超时，导致 v4 首轮多证明 1 题。复测没有超时。

| 结果 | 原版 | v3 | v4 |
| --- | ---: | ---: | ---: |
| 首轮三次都证明最优 | 289/300 | 288/300 | 290/300 |
| 复测三次都证明最优 | 290/300 | 290/300 | 290/300 |
| 首轮平均 PAR-2（毫秒） | 65.46 | 63.97 | 61.38 |
| 复测平均 PAR-2（毫秒） | 63.78 | 62.20 | 61.13 |

相比原版，v4 平均 PAR-2 的降幅首轮为 **6.24%**（95% 区间 3.01%–10.76%），复测为 **4.15%**（1.74%–7.90%）。按模型类型和规模分为 25 组，每组有放回地抽取 12 个配对模型，每题的三次试验一起保留，每轮重采样 10,000 次。区间反映测试题组成的影响，不能代表跨机器波动。早先约 55% 的降幅使用了另外 45 道题和不同计时指标。复测没有显示证明题数增加。

两种 1,024 变量 LP 都是结构规整的稀疏模型。v4 两轮在每一类上都证明了 12/12 题。换成 64 变量的 0–1 背包，三个版本都只证明了 **2/12** 题。另 10 题有可行解证书，仍未证明最优。仅报告变量上限会掩盖这种差异。

[复测逐次记录](scale-repeat.csv) · [复测汇总](scale-repeat-summary.csv) · [配对区间](scale-intervals.json)

[逐次记录](scale.csv) · [分规模汇总](scale-summary.csv) · [构建信息](scale.json) · [证明归档](scale-proofs.jsonl.gz)

## 168 个有界非凸多项式问题

[生成器](../../tools/rsi/validation_poly.py)会排除与前一轮 29 道题的重叠。每组覆盖 2 至 8 维，每个维度使用 6 个种子，包含多重仿射函数、平移双阱、耦合双阱与椭球约束。参考值由顶点枚举、平方和或可取等的二次不等式独立算出，搜索过程看不到参考值。v4 和专用算法每题各有 10 秒搜索时间。

达到参考最优值的题数从 60 增至 168，**证明最优的题数从 4 增至 91**。42 道耦合双阱题的上下界仍全部存在差距。只要解或界有一项退步就判负，最终为 160 胜、4 平、4 负。例如在 `multiaffine-3-800300` 上，双方都找到 −54，专用算法给出的下界却从略低于 −54 退到 −70，因而未通过零退步要求。这批带有特殊结构的小型连续模型无法代表一般混合整数非线性规划。

[逐题结果](poly.csv) · [专用算法证据与 v4 结果](poly-evidence.json)

## 432 道 PSPLIB J30 调度题

排除 48 个组中各自已用于研发的第 1 题，保留每组第 2 至 10 题。每题两种方法共用一个种子。[运行程序](../../tools/rsi/validation_schedule.py)核验每一份调度，在同一次搜索构造出第 1、4、16、64 份方案时记录当前最优解。双方构造次数相同，CPU 耗时可能不同。

构造 64 次后，大邻域搜索（LNS）对随机重启取得 142 胜、261 平、29 负。工期比公开最优值平均多出的比例从 2.965% 降至 1.695%，配对改善 **1.271 个百分点**（95% 区间 0.835–1.746）。LNS 有 282 题达到公开最优值，其中 264 题的最优性得到独立证明。随机重启对应为 250 题和 237 题。在 `j301_5` 上，随机重启达到 39，LNS 仅达到 40。

[调度方案](schedule.csv) · [分预算汇总](schedule-summary.csv) · [PSPLIB 来源与哈希](schedule.json)

## 600 个 COCO BBOB 问题

[运行程序](../../tools/rsi/validation_bbob.py)覆盖 24 个函数、编号 2–6 的实例以及 2、3、5、10、20 五个维度。每题使用 101、211、307 三个搜索种子，共 1,800 次配对试验。每种方法都把各坐标限制在 [−5, 5]，调用目标函数的次数为维度的 100 倍。在相同试验条件下严格比较最终目标值，越小越好。全部 5,400 个最终解都在重新创建的实例上复算。

| 对照 | 胜 | 平 | 负 | 胜率及 95% 区间 |
| --- | ---: | ---: | ---: | ---: |
| 对角 CMA-ES 对均匀随机采样 | 1,669 | 0 | 131 | 92.7%（87.9–96.4%） |
| 差分进化（DE）对均匀随机采样 | 1,597 | 10 | 193 | 88.7%（82.6–93.9%） |
| 对角 CMA-ES 对 DE | 1,464 | 1 | 335 | 81.3%（74.5–87.0%） |

在 F11 和 F23 上，CMA-ES 对 DE 负多胜少。这组限定搜索区域的试验只衡量数值解质量，不提供最优性证书，也不构成 COCO 官方排名。

[目标值与解](bbob.csv) · [分维度与函数汇总](bbob-summary.json)

## 如何理解不确定性

调度和黑箱实验的区间都使用 10,000 次配对自助重采样，每次整组抽取 J30 题组或 BBOB 函数。区间反映结果对测试集构成的敏感性。不同维度、预算和种子之间存在关联，表中区间只适用于各自的统计量。查看结果后，这批题转为回归测试。若据此调优，应换一批题验证新的结论。

## 复现结果

在仓库根目录使用 Python 3.10 或更高版本。下列命令依次重建规模统计与证明哈希、核验多项式证据、审计 BBOB 表格、核验已保存的调度。最后一条需要 `artifacts/rsi/tracks-schedule` 中的 PSPLIB 缓存，首次可加 `--fetch` 下载两个已固定哈希的文件。

```sh
python3 tools/rsi/validation_scale_audit.py
python3 tools/rsi/validation_poly.py --check
python3 tools/rsi/validation_bbob.py --audit
python3 tools/rsi/validation_schedule.py --audit
```

若要用核验程序检查规模实验中的证明、重跑 v4、调度与 BBOB 搜索，需要 Git、稳定版 Rust 和未使用过的构建目录。首次准备环境需要联网。

```sh
python3 -m venv artifacts/rsi/validation-env
. artifacts/rsi/validation-env/bin/activate
python3 -m pip install numpy==2.2.6 scipy==1.15.3 coco-experiment==2.8.2
cargo fetch --locked
build=artifacts/rsi/validation-build
python3 tools/rsi/build_search.py --version v4 --with-defaults --output "$build"
python3 tools/rsi/validation_scale_audit.py --checker "$build/oa-check-all"
python3 tools/rsi/validation_poly.py --check --build "$build"
python3 tools/rsi/validation_schedule.py --fetch --check
python3 tools/rsi/validation_bbob.py --verify-points
python3 tools/rsi/validation_bbob.py --check
```

如需重跑多项式问题的两种搜索并重新计时，在同一终端继续执行以下命令，使用新的输出目录。不同平台的耗时和浮点搜索轨迹可能不同。

```sh
out=artifacts/rsi/validation-replay
python3 tools/rsi/validation_poly.py --build "$build" --output "$out/poly"
diff -u docs/rsi-validation/poly.csv "$out/poly/poly.csv"
python3 tools/rsi/validation_scale.py --build "$build" --output "$out/scale"
python3 tools/rsi/validation_scale.py --build "$build" --output "$out/repeat"
python3 tools/rsi/validation_scale_audit.py --directory "$out/scale" --pack --checker "$build/oa-check-all" --repeat "$out/repeat"
```

两轮共用同一份证书存档。若换机器后得到不同的解，或因超时而改变证书集合，合并操作会拒绝这些差异。此时可用 `--pack` 对新运行的两个目录分别归档核验。存档不能复原计时。
