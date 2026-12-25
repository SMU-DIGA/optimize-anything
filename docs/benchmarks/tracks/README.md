# Runs behind the homepage comparison · 主页对比表的逐题数据

`tools/project/tracks.py` counts the tables of the homepage from these files. 主页的表格由 `tools/project/tracks.py` 从这些文件计算。

| File | Content · 内容 |
|---|---|
| `runs.csv` | One row per problem and solver, one thread on a shared server, one run. `objective` and `bound` are recomputed by a separate checker, `solver_status` is the solver's own claim. `oa` is the method of v0.1, `oa-first` its state before the proofs of 2026-12-25 for four kinds of problems, `oa-before` the knapsack method before the RSI experiment. 每行是一道题上的一个求解器，共享服务器，单线程，只跑一次。`objective` 和 `bound` 由独立检查器重算，`solver_status` 是求解器自报。`oa` 是 v0.1 的方法，`oa-first` 是四类问题在 2026-12-25 加入证明之前的版本，`oa-before` 是 RSI 实验之前的背包方法。 |
| `routing-unseen-1.csv` | The registered routing test on problems from later public randomness. 登记在先的路径规划测试，题目由之后的公开随机数生成。 |
| `proof-unseen-1.csv` | The registered test of optimal answers on new problems. `bound` is ours and comes from a certificate that a checker accepted, `solver_status` is the claim of the other solver. 登记在先的最优性测试。`bound` 来自我们被检查器接受的证书，`solver_status` 是对手的自报。 |
| `proof-scip-exact.csv` | SCIP 10.1 in exact mode on the same problems, added after the test. `certificate` says whether `viprchk` accepted its certificate. SCIP 精确模式在同一批题上的结果，测试之后加入。`certificate` 表示它的证书是否被 `viprchk` 接受。 |
| `rsi-control.csv` | The test of the experiment with and without earlier rounds, two seeds per problem. 对照实验的最终测试，每题两个种子。 |

`QPLIB_3337` counts as not compared because its model seems to be unbounded. `QPLIB_3337` 看起来没有下界，所以计入“未比较”。
