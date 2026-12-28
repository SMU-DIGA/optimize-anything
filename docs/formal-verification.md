# 形式化验证的范围与限制

[English](formal-verification.en.md) · **简体中文** · [项目介绍](../README.zh-CN.md) · [求解保证](optimization-guarantees.md) · [RSI 实验](rsi.md)

## 算法正确性

**算法证明覆盖所有满足前提的输入。** 例如，给分支定界求解器一个错误的初始解，算法会先检查它，无法通过时从空解开始。对任意有限取值域、整数系数和任意初始解，Lean 都证明了这套求解器有解时返回全局最优解，返回 `none` 当且仅当可行集为空。

下表列的是可执行 Lean 函数及其定理。优化算法要证明能得到什么解，剪枝规则要证明不会错删解，核验算法则要证明每次接受的结论都成立。后两类定理允许算法放弃判断。单题证书和限时评测另行统计。

| 算法与入口 | 对所有允许输入成立的结论 | 范围 |
| --- | --- | --- |
| [有限域分支定界](../proofs/OptimizeProofs/BoundedSearch.lean) · [整数规划求解器](../proofs/OptimizeProofs/FiniteIP.lean) | `search_spec` 证明分支合并和剪枝保留最优值。`solve_complete`、`solve_optimal`、`solve_none_iff` 证明有解必返回、返回即最优、无解判定双向成立。 | 通用搜索支持可分离整数成本与可判定约束。整数规划入口接受任意有限域和线性不等式。无时间上限，最坏需遍历整个笛卡尔积。 |
| [v35 库存分段](../proofs/OptimizeProofs/Inventory.lean) | `table_correct` 证明每个末尾来源的最优前缀。`solve_value_iff` 刻画精确最小值，`root_lower_bound` 证明多条链与互斥分支合成的下界。 | 区间模型。最左最便宜来源连续的结论还需要 Monge 条件和来源位置唯一。原网络归约和周期库存尚未覆盖。 |
| [v36 区间传播](../proofs/OptimizeProofs/Propagation.lean) | `same_feasible_set` 证明在保留原约束时，任意轮传播前后的可行集相同。`contradiction_sound` 证明报告矛盾时确实无解。 | 有理系数和赋值、整数标记、双边行及可缺失的上下界。传播结束后仍可能存在未识别的矛盾。 |
| [v36 模消元](../proofs/OptimizeProofs/IntegerKernel.lean) | `refute_sound` 证明消元后逐项核验线性组合、穷尽自由差值，并用互斥条件推出全零矛盾时，原有符号差分系统无解。 | 给定成对的非负整数、互斥开关、齐次行和排除全零的行。模数为 65537，变量上界至多 255。 |
| [v36 空间装填](../proofs/OptimizeProofs/PackingCells.lean) | `decideInfeasible_sound` 从两项约束收紧坐标范围，通过开关和分离条件证明不同物件必须占用不同格子，格子不足时无解。 | 给定有理数坐标范围、按物件和方向分组的行及二元开关。从原始文件识别这些结构仍待证明。 |
| [v37 网络割](../proofs/OptimizeProofs/CutPacking.lean) | 对任意分组，`verify_sound` 证明接受的费用下界对每个可行解都有效，`verify_optimal` 证明达到该界的可行解全局最优。 | 从双边有理数矩阵检查等式、流量与整数开关联动、非负性和费用去重。此定理不保证能找到足够强的割。 |
| [v38 随时停止](../proofs/OptimizeProofs/Anytime.lean) | 对任意候选次序、停止位置和超时事件，已核验的上下界只会改善或持平。缺少一端不能判最优。`linear_optimality_sound` 证明两端相等时全局最优。 | 通用汇总定理以检查器可靠为前提。另有一套基于弱对偶的有理混合线性规划检查器已证明可靠。启发式没有限时收敛保证。 |
| [v40 整数等式](../proofs/OptimizeProofs/RowSupport.lean) | 归一化、镜像和约去公因数保持可达性。位集与分组重放等价。删去无支持的二元取值不会损失可行解。若每步在原模型的投影上成立，反证链排除全部可行解。 | 有界整数行。包括遗漏余数的无穷反例族。索引映射、执行预算和解析仍在证明范围外。[实现对照测试](../tests/proofs/row_support_smoke.py)另计。 |
| [v41 联合搜索](../proofs/OptimizeProofs/BlockRecourse.lean) | 求交、整数端点、状态合并和步长编码保持可行性和块内最优性。证明一族必须同时调整两个开关和用量的例子。 | 需要完备的有限选择、足够的状态信息和独立的有界回填变量。截断后只保证返回方案可行。[差分测试](../tests/proofs/block_recourse_smoke.py)不涵盖完整程序等价。 |
| [v42 联动下界](../proofs/OptimizeProofs/ResidualCover.lean) | 证明流量上界、带符号余量舍入、投影还原、对偶定价与整数分支。新增的有效约束接入已有 Python 下界计算的 Lean 翻译。 | 需保证新增行对原问题的可行点成立。解析、模型提取与浮点选行仍在证明范围外。[差分测试](../tests/proofs/residual_cover_smoke.py) |
| [v43 多层分支切割](../proofs/OptimizeProofs/TreeBound.lean) | 对任意有限树，`verify_sound` 证明核验接受的下界对每个可行点成立。`infeasible` 和 `optimal` 分别证明全树反证与上下界相等的结论。`completion_le` 证明在保留原有定价的前提下继续分支不会削弱已核验的下界。 | 假设解码正确，新增割对所有原始可行点有效。树的生成、字节解析和资源限制仍在证明范围外。[差分测试](../tests/proofs/tree_bound_smoke.py)另计。 |
| [v44–v53 自适应分支切割](../proofs/OptimizeProofs/Portfolio.lean) | 对任意有限次自适应调度，`run_checked` 保证保留的解和下界仍有对应证据。`prefix_improves` 和 `gap_mono` 证明沿同一调度继续执行不会扩大已核验的绝对差距。`compact_eq` 证明截短证明树不改变核验结果，`verify_pad` 证明新增定价为零的行也不改变结果。 | 假定模型格式正确、证据已正确解码、每条新增割对全部原始可行点有效。可在任一次尝试后停止。未保证速度或更换策略重跑的表现，也未证明完整 Python 或 Rust 程序等价。[差分测试](../tests/proofs/portfolio_smoke.py) |
| [v54 二元装箱](../proofs/OptimizeProofs/ReducedCore.lean) | 对 Lean 表示的所有整数装箱模型，`certify_iff` 给出成功排除收益目标的充要条件。`bound` 恢复有理数目标常数项，`optimal` 证明有可行方案达到该界时即为最优。 | 整数精确运算、二元变量和上界约束行。另有 [Python 差分测试](../tests/proofs/reduced_core_smoke.py)。解码、内存限制、超时处理和完整实现等价仍在证明范围外。 |
| [v55 核心分组剪枝](../proofs/OptimizeProofs/BatchBound.lean) | 对任意完整的核心分组树，`query_iff` 证明排除结果与 v54 掩码一致。`verify_iff` 刻画辅助定价和分组核验成功排除目标的充要条件，`interrupted` 证明任一访问额度不足都会拒绝。 | 固定收益目标、整数精确运算、非负价格、按主价格损失排序的尾部。Lean 单独构造完整树，Rust 树的内存布局、定宽运算和动态搜索仅做[差分测试](../tests/proofs/batch_bound_smoke.py)。 |
| [v56 精确覆盖](../proofs/OptimizeProofs/Cover56.lean) | 对于各列非空的二元精确覆盖及任意有理成本和价格，`certify_iff` 证明有界深度搜索通过，当且仅当不存在更便宜的覆盖。每一步可任选未覆盖行分支。 | 见[证明范围](rsi-v56/lean.md)与[四方差分测试](../tests/proofs/cover56_smoke.py)。整数缩放、实现资源限制、位运算、Rust 搜索和通用 LP 价格启发式仍在定理之外。 |
| [v57 局部匹配与补全](../proofs/OptimizeProofs/Project57.lean) | 涵盖投影与匹配、互斥条件下的违反数增量、支持传播、端点半价下界和树流守恒。补全后仍须核验原模型全部约束。 | 见[证明范围](rsi-v57/lean.md)和[四方差分测试](../tests/proofs/project57_smoke.py)。限时搜索可能中途停止，生产实现的端到端等价性仍待证明。 |
| [CVRP 路线下界](../proofs/OptimizeProofs/RouteBound.lean) | `price_bound` 证明客户价格、取整容量割和有限记忆子集行割合起来，是任何方案成本的下界。`tree_bound` 推广到按集合穿越次数分支的任意有限树，`tree_optimal` 证明达到该下界的方案最优。`within_gap`、`rank_one` 和 `pair_split` 分别支持列举路线时用到的规则。 | 假定容量内没有过于便宜的路线，下一行证明了这一点。路线列举以及各步如何组合这些规则，见下面第二行。解码不在证明范围内。[与 Python 核验器的对照测试](../tests/proofs/route_bound_smoke.py) |
| [CVRP 路线定价](../proofs/OptimizeProofs/RoutePricing.lean) | `least_sound` 证明：动态规划若没有找到成本低于所收价格的路线，容量内就不存在这样的真实路线。证明涵盖 ng 记忆、有限记忆三元组、支配、按回程最低成本剪枝以及在半载处拼接。`checked_bound` 和 `checked_optimal` 由可执行的检查直接得出对所有方案成立的结论，不再对路线作任何假设。 | 距离可为任意对称整数。Lean 程序用普通列表保存部分路线。Python 核验器的分桶、有序列表和工作量上限，以及解码和由坐标计算距离，都不在证明范围内。[两个程序的对照测试](../tests/proofs/route_pricing_smoke.py) |
| [CVRP 路线列举与完整证据](../proofs/OptimizeProofs/RouteList.lean) | `listed_found` 证明：只要一条路线是其客户的最短顺序，且约化成本不超过间隙，列举就不会漏掉它。`pool_sound` 涵盖在列出的路线中用更强的割和客户对分支做的搜索。`proof_bound` 和 `proof_optimal` 由完整证据直接得出对所有方案成立的结论，证据是一棵分支树，叶子为价格，或价格加路线列表。 | 距离须对称且非负。证明过程中发现核验器有一处错误：分支带有价格时，它可能用长度相同但约化成本更高的路线替换掉需要的路线，从而接受某一个分支上的错误下界。此错已改正，目前没有发现整个输入的下界因此出错。解码、由坐标计算距离以及 Python 核验器的数据结构不在证明范围内。[两个程序的对照测试](../tests/proofs/route_list_smoke.py) |
| [整数规划的定价搜索树](../proofs/OptimizeProofs/PricedTree.lean) | `checkAll_sound` 对任意整数数据的混合整数规划证明：只要核验器接受证书，就没有任何可行解的成本低于所声称的下界。证书是一棵分支树，含行价格、按约化成本收紧取值范围，以及用来添加有效行的引理。`check_optimal` 由此得出：成本与下界相差不到一个成本步长的可行解就是最优解。 | Lean 程序本身就能作为核验器运行。把 MPS 文件读成整数的过程，以及 Python 和 Rust 核验器，都不在证明范围内。[三个程序的对照测试](../tests/proofs/priced_tree_smoke.py) |

**哪些二元选择必须复查？** 设收益向量为 `c`，容量为 `b`，资源消耗矩阵为 `A`，正整数缩放因子为 `D`，非负整数价格为 `y`。计算 `r = D c − Aᵀy`，以所有 `rⱼ > 0` 的物品为初始选择。缩放后的收益上界为 `U = yᵀb + Σ max(0,rⱼ)`。`gap_identity` 对任意二元方案 `x` 证明，`U − D cᵀx` 等于 `yᵀ(b − Ax)` 加上所有改变选择的物品对应的 `rⱼ` 绝对值之和。对可行方案，各项皆非负。若收益至少为 `t`，改变核心以外的选择所需的代价就不超过 `U − D t`。恰好等于预算的情形以及零代价的改动都要检查。

核验器把物品按 `rⱼ` 的绝对值升序排列，将前几件留作核心。`tails_iff` 和 `tails_distinct` 证明其余物品在预算内的每一种选择恰好枚举一次。每次枚举中，一个比特代表核心物品的一种完整选择。将收益掩码和各行剩余容量掩码逐位求交，结果为零当且仅当没有达到目标的可行补全。Lean 核验器要求访问额度覆盖整个枚举，途中停止不能据此给出界。排除目标后，整数收益至多为 `t − 1`，成本至少为 `offset − (t − 1)`。

构建 Lean 后运行 `python3 -S tests/proofs/reduced_core_smoke.py`，将可执行 Lean 公式与 [Python 核验](../tools/rsi/advance/core54.py)和独立穷举逐项对照。测试按核心以外的选择匹配每个掩码，覆盖并列值和额度恰少一次的边界。Lean 直接按条件重算掩码，Python 则预先生成有序查找表，逐个枚举翻转位置的子集。

**怎样一次排除一组核心选择？** 固定尾部后，设第 `i` 行剩余容量为 `b'ᵢ`，同一组核心选择在该行的最大消耗为 `hᵢ`，组内最小改动损失为 `L`。组内每个可行补全都至少损失 `L + Σ yᵢ max(0, b'ᵢ − hᵢ)`，即使这些极值来自不同方案。只有该和严格超出剩余预算，才能据此整组排除。最低资源消耗超出容量、最高收益不足也可排除整组。若某组辅助价格给出的上界达不到目标，可跳过当前尾部对应的全部核心选择，其他尾部仍需检查。

`run_iff` 要求每个未排除的内部节点完整覆盖左右两侧，在叶子逐个检查剩余选择。`boxes_mono` 证明固定分组树和尾部列表后，增加辅助价格不会增加访问的分组数。计算辅助价格本身也需要时间。执行 `OA_BIN=target/release/optimize-anything python3 -S tests/proofs/batch_bound_smoke.py` 可将 Lean、[Python 核验](../tools/rsi/advance/batch55.py)调用的 [Rust 内核](../crates/optimize-cli/src/batch55.rs)与独立穷举对照。测试包含恰好达到目标和访问额度少一次的情形。省略 `OA_BIN` 时仅比较 Lean 与穷举。

**归档中的最优值能否独立重算？** [独立审计](../tests/proofs/core55_archive.py)从 OR-Library 原始文件重新读取 100 个变量、10 行约束，与单独解码的 MPS 逐项比对。[独立 Rust 程序](../tests/proofs/core55_archive.rs)把每列在 25 组价格下的约化收益绝对值相加，按总和降序逐列分支。任何一组价格证明当前前缀无法达到目标，就排除整个前缀。它无需生产程序的核心划分、分组树和提交方案。12 个模型各重复两次，24 次均确认最优。把排除目标降低到已达收益后，24 次均独立找回反例。准备好 [v55 原始缓存](rsi-v55/external.zh-CN.md) 后运行 `python3 -S tests/proofs/core55_archive.py --run`。此项复核仅覆盖归档实例。

**分支切割提前停止时能保证什么？** 每个未排除的叶子必须保留本节点或祖先的下界证据。每次分支都覆盖整数变量的两侧。只有把目标和常数项置零后仍能证明严格正下界时，才可用这份反证排除相应区域。核验器取剩余两侧中较弱的下界。缺失证据时拒绝。`sparse_eq` 证明省略零价格行不改变 [Python 定价核验的 Lean 翻译](../proofs/OptimizeProofs/FromPython.lean)的计算结果。运行 `python3 -S tests/proofs/tree_bound_smoke.py` 可以对照 [Python 树核验器](../tools/rsi/advance/tree43.py)与 Lean 对已解码树的判定。

**为什么保留多棵独立搜索树？** 最小化问题的单棵树必须覆盖分支两侧，因此取尚未排除的两侧中较弱的下界。多棵独立核验的树都覆盖同一个原问题，可以取最强下界。可行解则保留核验成本最低的一个，即使它来自另一次尝试。要证明不可行，必须有一棵完整树排除所有叶子。两棵分别缺少一个叶子的树不能据此断言无解。提取证明时，一条路径一旦有定价达到整棵树的最终下界，就可以截去其后代，并删掉较弱的内部定价。

**有效割会让限额搜索变差吗？** 会。`Switches.weaker_after_split` 对二元开关 `x, y` 构造了最小化 `u + v` 的问题，约束为 `u ≥ max(8x, 8(1−x))` 和 `v ≥ max(3y, 2(1−y))`。有效割 `u ≥ 8−2x` 使根节点 LP 的值从 5.2 提高到 7.6。唯一最优开关值从 (0.5, 0.4) 移至 (0.8, 0.4)，选择距整数最远的变量就会改为对 y 分支。若只允许分支一次，最终下界反而从 9.2 降为 8.4。保留第一棵树的证据，就能在后续尝试中守住 9.2 的下界。

构建 Lean 后运行 `python3 -S tests/proofs/portfolio_smoke.py`，对照解码后的调度、[Python 对已核验候选解和树证据的选择](../tools/rsi/advance/adaptive53.py)与[证明提取](../tools/rsi/advance/search43.py)。加 `--archive` 可从 v43 的 OR-Library 和 v42 的 MIPLIB 模型缓存复验归档树，无需重新求解。序列化、数值搜索和超时处理仍在证明范围外。

**分支定界的证明思路。** 在一个节点，把已选成本加上各剩余域的最小成本，得到所有补全的共同下界。对约束行做同样的计算，若某行的最小左端已超过右端，则该节点没有可行补全。若当前可行解的成本不高于目标下界，则该节点无法改善它。未剪掉的节点逐一枚举下一变量的取值，每个孩子少一个变量，递归必然终止。对域的个数归纳，证明返回值来自原候选或该分支的可行补全，且不劣于两者中的任何一个。根节点只接纳通过取值域和约束检查的初始解，所以这个不变量直接给出全局最优性和无解判定。

## 算法的保证

**证书只针对一道题，这里的定理针对一个算法，对所有满足条件的输入都成立。** 有些算法只返回方案，不给上下界，这类算法最需要这样的定理。这些倍数是经典结论，多数出自 20 世纪 70 至 90 年代。这里新做的是用 Lean 核对了证明，并让 `solver-tracks` 里的程序从定理所覆盖的方案出发。

**为什么后续搜索不会破坏保证。** 算法先得到一个与最优方案差距有保证的方案，之后只接受可行且不更贵的方案。[SafeStart](../proofs/OptimizeProofs/SafeStart.lean) 中的 `improve_keeps` 证明：无论搜索怎样进行，最后的方案都保持这个差距。因此自我改进可以随意改动搜索部分。

| 问题 | 起点 | Lean 对任意方案 `O` 证明的结论 | 条件 |
| --- | --- | --- | --- |
| [集合覆盖](../proofs/OptimizeProofs/GreedyCover.lean) | 每次选单位新增行最便宜的列 | `search_ratio`：成本不超过 `O` 的 `H(d) = 1 + 1/2 + … + 1/d` 倍，`d` 是一列最多覆盖的行数。`relaxation_gap`：线性松弛与最优值之间也不超过这个倍数。 | 成本非负。 |
| [最短环游](../proofs/OptimizeProofs/TourInsertion.lean) | 最近城市插入 | `search_ratio`：长度不超过 `2 O + τ (n − 1)` | 距离对称，违反三角不等式的量不超过 `τ`。取整到最近整数的长度有 `τ = 1`。 |
| [车辆路径](../proofs/OptimizeProofs/RouteSplit.lean) | 把上面的环游按载重切开 | `search_ratio`：成本不超过 `4 O + 7 τ n`。`plan_ratio`：环游在 `α` 倍以内时，方案在 `α + 2` 倍以内。 | 同上，且每个客户的需求不超过一辆车的容量。 |
| [`m` 条约束的背包](../proofs/OptimizeProofs/KnapsackGreedy.lean) | 按利润与容量占用之比贪心，或只取最值钱的一件 | `search_ratio`：利润至少为 `O / 2m`。也可以用其他行价格，定理给出相应比例。 | 重量和利润非负，每件物品单独放得下。 |
| [需求可拆分的仓库选址](../proofs/OptimizeProofs/WarehouseRounding.lean) | 松弛解用到的仓库，先经 `settle` 整理 | `search_gap`：成本不超过 `O` 加上每个客户一份最大固定成本。`search_ratio`：客户平均需要一个仓库容量的 `1/K` 时，不超过 `(1 + K) O`。 | 固定成本非负。倍数结论还要求运输成本非负。 |
| [指派](../proofs/OptimizeProofs/AssignmentRounding.lean) | 松弛解取整 | `guarantee`：成本不超过 `O`，每个执行者最多超载一件自己最大的工作。`fitting`：得到不超载的方案，成本不超过任何“给每个执行者留出一件最大工作余量”的方案。 | 松弛有解。找到任何不超载的方案已是 NP 难问题，因此除非 P = NP，不超载的方案不可能有固定倍数。 |

**分支定界要走多少步。** [BranchSteps](../proofs/OptimizeProofs/BranchSteps.lean) 对任意的节点选择、分支方式、有效下界和找解方法都成立。`integer_converges` 证明：含 `N` 个整数点的盒子最多需要 `2N − 1` 步。`depth_converges` 证明：若深度 `D` 的节点都能关闭，最多需要 `2^(D+1) − 1` 步。`exact_steps` 证明：手中已有最优解后，剩下的步数恰好等于搜索树的节点数，与顺序无关。`tighter` 证明：分支方式相同时，更紧的界不会增加步数。这些都是最坏情况，而且更紧的界每步可能更慢。

**Rust 搜索程序的对应结论。** [branch.rs](../solver-tracks/src/mip/branch.rs) 中的循环由 `proofs/extract-rust` 自动翻译成 Lean（[FromTracks](../proofs/OptimizeProofs/FromTracks.lean)），CI 会重新翻译并比对。循环自己检查每次分支是否真的切开了变量的取值范围。[TreeDriver](../proofs/OptimizeProofs/TreeDriver.lean) 据此对任意的规则实现证明三件事。`root_nodes`：根节点含 `N` 个整数点时，最多处理 `2N − 1` 个节点。`closed_none`：所有节点都关闭时，根节点中没有任何要找的点，例如比当前最好方案更便宜的点。`steered_faithful` 和 `steered_honest`：在哪里分支可以听从任何来源的建议，包括神经网络，前两条仍然成立。

定理对规则的假设没有在 Rust 代码上证明。`Faithful` 要求处理节点时不增加取值、给出的范围属实、分支恰好得到两半，单元测试在随机模型的每个节点上检查这一点。`Honest` 要求被关闭的节点确实不含更好的方案，这一点由每次运行的证书逐题检查。上限数的是节点，不是秒数；它要求参与分支的变量都是有界整数，也不限制单个节点内的计算量。

**其中的神经网络。** 在集合覆盖的证明中，由一个 16 个隐藏单元的[小网络](../solver-tracks/src/mip/structured/advice.rs)选择在哪一列分支，代替原先占去大部分时间的试算。根据上面的定理，无论权重是什么，证明都不会出错，节点数也不会超过 `2N − 1`；单元测试用随机权重和非数值权重也证明了同样的最优值。网络更快是测出来的，不是证明出来的。权重在测试前固定，随机题的种子在此之后才抽取。在 56 道需要搜索树的题上（26 道随机题，30 道来自 OR-Library），证明时间是原来的 0.24 倍（0.22 至 0.27），整题时间是原来的 0.80 倍。与不试算的简单规则相比，证明时间是 0.59 倍。线性模型的效果与网络相当，所以收益来自学到的规则，而不是隐藏层。[训练](../tools/tracks/learn_branching.py)只用随机生成的题。

使用这个循环的有：一般整数规划的证明，集合覆盖、背包和指派的证明，仓库选址的证明，以及结构化求解器内部的小规模搜索。一般整数规划的主搜索（`mip/tree.rs`）、多约束背包的枚举和证明、路径池搜索、二次 0–1 规划的搜索仍使用各自的循环，还没有对应起来。

**界限。** 这些倍数是最坏情况，实际方案通常近得多。定理假设精确计算，针对 Lean 中写出的算法；Rust 程序及其浮点计算都没有证明。测试用随机小题把每个程序与最优方案作了比较。程序在 `stats.guarantee` 中给出起点及其倍数。环游程序在超过 10,000 座城市或有固定边时跳过这个起点。指派程序只在取整后的方案不超载时才给出。

## 生产实现等价性

**已解码的规范 LP 证书可以去掉中间运算不溢出的前提。** [`lp_iff`、`mixed_iff` 和 `farkas_iff`](../proofs/OptimizeProofs/RustEquivalence.lean) 证明提取出的核验函数与精确数学判定双向一致。这里观察的是证书接受位，假设任意精度运算有足够的时间和内存。整个程序从输入文件到最终输出的等价性仍待证明。

**原来的反例如何处理。** 令 `M = 2^127 − 1`，最大化 `M x`，约束为 `0 ≤ x ≤ b`。取 `x=b`，上下界乘子依次为 `M, 0`。当 `b=2` 时，旧的 [受限核验模型](../proofs/OptimizeProofs/RustChecker.lean) 无法计算 `2M`。`width_separates` 同时证明精确条件成立、旧模型拒绝、新模型接受。[生产核验器](../crates/solver-checker/src/exact.rs) 保留受检查的 `i128` 快路径，在乘法、加法或比较溢出时用任意精度有理数完成运算。CLI 返回精确目标值和界 `340282366920938463463374607431768211454`，间隙为零。[回归测试](../tests/proofs/source_equivalence.py) 还会提交目标值同样溢出的次优解，核实它仍被拒绝。

### 已证明的等价关系

下表说明 Lean 对[由 Rust 提取的函数](../proofs/OptimizeProofs/FromRust.lean)和[由 Python 提取的函数](../proofs/OptimizeProofs/FromPython.lean)证明了什么。定理对满足前提的任意输入成立。两种语言使用不同的模型表示和目标方向，各自与对应的 Lean 规格比较。

| 生产入口 | 观察结果与适用条件 |
| --- | --- |
| [Rust 有理数](../proofs/OptimizeProofs/RustRational.lean) | 对已表示的分数，比较构造、取负、四则运算、比较、点积和上下取整的结果。错误统一为 `none`。定理保留约分、短路、部分和与交叉乘法的顺序。 |
| [Rust 证书](../proofs/OptimizeProofs/RustWide.lean) | 版本、向量维度、原始和对偶可行性及目标相等共同刻画 LP 接受条件。混合整数入口还要求变量类型与列一一对应并满足整数或二元约束。Farkas 入口要求乘子给出精确矛盾。原受限模型接受的证书继续通过。 |
| [Rust 分支](../proofs/OptimizeProofs/RustSplit.lean)与[上界叶节点](../proofs/OptimizeProofs/RustWide.lean) | 比较自动提升精度。分支切点及要写回的整数后继仍须能表示。两个子域互斥且覆盖全部合法赋值。对于规范的稠密节点，`boundLeaf_iff` 和 `boundLeaf_reject_iff` 给出接受和拒绝条件，`boundLeaf_tree` 将已接受的上界叶接入证明树。 |
| [Python 稀疏核验](../proofs/OptimizeProofs/PythonSparse.lean) | 输入是对齐的整数或 `Fraction` 数组，行下标有效。比较目标值、首个失败类别、乘子下界和格点取整。区分维度异常与没有有限下界。 |
| [Python 库存](../proofs/OptimizeProofs/PythonInventory.lean) | 路径已提取并缩放为整数，来源编号唯一，每个来源对应一期，价格表完整，预算足以完成松弛。`inventory_eq` 证明与原算法的最优值和可行性相同。`inventory_plan_eq` 还与使用相同位掩码规则的列表算法逐项比较来源顺序。 |
| [Python 候选更新](../proofs/OptimizeProofs/PythonEquivalence.lean) | 对给定的候选、截止判断和编码长度，`trace_eq` 比较每个前缀保存的解、价格与上下界。价格向量长度正确。编码失败被捕获时记为超长，初始零价格单独处理。`offer` 会检查截止时间，`price` 不会。停止事件结束整个前缀。 |

**同值也可能选出不同来源。** `tied_sources_differ` 给出两期、来源顺序 `[1, 0]`、费用全零的例子。原 Lean 算法两期都选来源 1。生产规则优先较小的位掩码，选来源 0。两个方案费用都为零。新列表规格保留了生产规则，旧定理仍用于证明最优值。

### 源码如何连接到定理

[检查命令](../scripts/check-equivalence.py)用 [Rust 语法树](../proofs/extract-rust/src/main.rs)和 [Python 语法树](../scripts/equivalence/python_lean.py)识别选定的函数与循环，把算术表达式和认可的控制流程翻译成 Lean，再与仓库中的提取结果比较。[源码摘要](../proofs/sources.json)覆盖包含这些函数的文件和 CLI 嵌入入口，让导入或周边代码的改动也必须经过审查。审查源码和生成结果后，可用 `--write` 更新快照。持续集成只读取快照。

**翻译过程已验证的部分。** [Rust 精度提升](../proofs/OptimizeProofs/RustPromotion.lean)把累加表达式解释为带精度标记的运算。`translate_correct` 对任意表达式树证明去掉标记后与精确计算相同，`translate_fold` 把结论推广到任意长度的累加。[Python 表达式翻译](../proofs/OptimizeProofs/PythonTranslation.lean)覆盖 23 处提取的表达式。`emit_eq` 证明任意受支持表达式在成功和异常两种情况下都与源语义相符，包括条件分支短路。`rounding_eq` 另证实际格点取整不会除以零。

**信任边界。** 从真实源文件到受限语法树的解析、名称与类型绑定、循环模板匹配、`BigRational` 和 `Fraction` 库、编译器及解释器仍需信任。完整 JSON/MPS 转换、整数树遍历、库存网络识别与环路、搜索过程、真实资源耗尽、诊断文本和其余 CLI 路径尚未覆盖。输入单个数的解析宽度和搜索算术上限不变。文件摘要、源码变异与跨语言执行对照用来发现偏差。`kernel_formally_verified` 保持为 `false`。

使用仓库固定的 Lean 工具链、Cargo 和 Python，在仓库根目录复验源码、通用定理、溢出反例和差分测试。

```sh
python3 -S scripts/check-equivalence.py
cargo build --locked --release -p optimize-cli --bin optimize-anything
OA_BIN=target/release/optimize-anything python3 -S tests/proofs/source_equivalence.py
python3 -S tests/proofs/rust_equivalence.py
python3 -S tests/proofs/sparse_equivalence.py
python3 -S tests/proofs/inventory_equivalence.py
python3 -S tests/proofs/anytime_equivalence.py
```

### 复核证明和运行算法

安装仓库固定的 Lean 工具链，在根目录运行下列命令。第一条命令核验通用定理，不读取任何题库。第二条仅做独立穷举对照。最后一个例子给出违反约束的初始解，返回 `[0,1]`，目标值为 `-5`。

```sh
bash scripts/check-proofs.sh
python3 -S tests/proofs/finite_ip_smoke.py
(cd proofs && lake env lean --run RunFiniteIP.lean) <<'EOF'
{"domains":[[0,1],[0,1]],"objective":[-3,-5],"rows":[{"coeff":[1,1],"rhs":1}],"hint":[1,1]}
EOF
```

[输入程序](../proofs/RunFiniteIP.lean)每行读取一个最小化问题。每行约束表示 `coeff · x ≤ rhs`，系数个数须和变量个数相同。`hint` 可省略。输入错误或运行中断不产生无解结论。若有本机 `sp150x300d.mps.gz` 基准缓存，可用 `python3 -S tests/proofs/cut_packing_replay.py` 重放 69 组割并检测重复计费。

### 以后每轮 RSI 如何报告证明

[提案程序](../tools/rsi/agent_propose.py)要求写明输入前提、不变量、终止理由、每条剪枝或下界规则的推导，以及仍欠缺的证明。启发式要说明提前终止仍保留什么。只有能指向对应函数、一般定理和通过的[公理审计](../proofs/Audit.lean)时，才将该部分列为经 Lean 证明。候选无权改动核验器或证明库。逐题证书数量只衡量评测覆盖率。

## 如何核验尚未搜完的分支树

[第 10 轮](rsi-v10/README.zh-CN.md)允许搜索提前停止，同时保留已经取得的下界。整数变量 `x[j]` 的所有可能取值都落在 `x[j] ≤ k` 或 `x[j] ≥ k+1` 中。两个分支都必须给出有效下界，包括还没来得及继续搜索的分支。全树的下界取所有叶子中的最小值。例如 `neos5` 的下界由 13 提高到 13.75，最好可行解的成本是 15，还差 1.25 才能证明最优。

[Lean 定理](project/MixedV10.lean)验证整数分支覆盖全部取值，并证明基于有理数行乘子和变量取值范围计算的下界有效。[完整示例](rsi-v10/example.lean)核验了一份从补测中导出的证书。[独立核验器](../tools/rsi/v10/verify.py)还检查序列化的树结构，将树的下界与根节点下界取较大值，并在非零成本只涉及整数变量时复用第 7 轮的舍入规则。Lean 从解码后的有理数模型开始，证明范围不含输入解析、搜索程序和导出过程。

```sh
python3 -S tools/rsi/v10/export_lean.py --check
(cd proofs && lean ../docs/project/MixedV10.lean && lean ../docs/rsi-v10/example.lean)
```

## 第 8、9 轮新增的证明

[第 8 轮](rsi-v8/README.zh-CN.md)复测了下文的 `packing-20-3104`，确认原方案的利润 1,461 已经最优。[装填定理](project/PackingV8.lean)给出了一条剪枝规则。将容量约束和严格改善成本的约束以非负权重加总，如果与剩余变量的取值范围矛盾，就能排除该分支的所有补全。[Python 核验器](../tools/rsi/v8/verify.py)应用这条规则，再枚举剩余组合。Lean 没有验证枚举过程和位索引。

[第 9 轮](rsi-v9/README.zh-CN.md)在原始坐标中核验线性规划。对每个行乘子和约简成本，选取使对应贡献最小的区间端点。[Lean 实例证明](rsi-v9/example.lean)核验了一道导出的线性规划。解析是否正确、导出的模型是否与原始 MPS 一致，仍需单独检查。

```sh
python3 -S tools/rsi/v9/export_lean.py --check
(cd proofs && lean ../docs/project/PackingV8.lean && lean ../docs/rsi-v9/example.lean)
```

## 核验一个仍有差距的整数解

[第 7 轮](rsi-v7/README.zh-CN.md)的 `packing-20-3104` 中，求解器找到利润 1,461 的方案，已证明利润上界为 1,475。模型将利润取负后最小化。[Lean 复验](rsi-v7/example.lean)证明方案可行，任何可行整数解的成本都不会低于 −1,475，最多还能增加 14 单位利润。

[下界定理](project/IntegerV7.lean)按显式上界计入负约化成本。仅当所有整数变量的成本都是某个正步长的整数倍、连续变量的成本均为零时，才允许按该步长向上舍入下界。解析器、导出程序、启发式搜索和单独的残差枚举均在证明范围之外。

```sh
python3 tools/rsi/v7/export_lean.py --check
(cd proofs && lean ../docs/rsi-v7/example.lean)
```

## 复验第 6 轮的线性规划证明

[第 6 轮实验](rsi-v6/protocol.json)的合成题 `dense-16-2403` 上，v5 四次都触及算术上限，v6 四次都返回同一份精确证书。[独立 Lean 文件](rsi-v6/example.lean)证明最小值为 **−42627/16**（−2664.1875）。安装 elan 后，在仓库根目录运行以下命令。

```sh
python3 tools/rsi/v6/export_lean.py --check
(cd proofs && lean ../docs/rsi-v6/example.lean)
```

最小化 `cᵀx` 时，为每行约束指定乘子 `yᵢ`。下界行的乘子非负，上界行的乘子非正，等式行的乘子符号不限。若 `Aᵀy ≤ c`，则 `NetlibV6.weak_duality` 证明每个可行解都满足 `bᵀy ≤ cᵀx`。一旦某个可行解达到该下界，`NetlibV6.optimality_sound` 即可证明它全局最优。

[导出程序](../tools/rsi/v6/export_lean.py)重新生成 MPS 输入，核对其摘要和四次配对运行对应的归档证书，调用[独立 Python 检查器](../tools/rsi/v6/verify.py)复验证书，再逐字节比对生成和发布的 Lean 文件。Lean 核验 `V6Replay.confirmed`，证明覆盖文件中 16 行约束、16 个非负有理变量的数学模型。MPS 解析、证书导出、Python 和 Rust 实现以及其他实例均在该证明的范围之外。

[通用定理](project/NetlibV6.lean)还附有一道小例题。变量非负，满足 `a + b = 3`、`a − b ≥ 0` 和 `b ≤ 3/2` 时，`3a + b + z` 在 `(3/2, 3/2, 0)` 处取得最小值 6。文件另有两项反例检查，分别拒绝乘子符号错误和约化成本为负的证书。

## 复验 RSI 生成的背包证明

[第 5 轮](rsi-v5/README.zh-CN.md)的回归题 702 上，v4 找到了收益为 3,934 的可行解。[v5 的证书](rsi-v5/example.lean)证明收益 3,941 可达，且不存在收益更高的可行方案。安装 elan 后，在仓库根目录运行以下命令。

```sh
(cd proofs && lean ../docs/rsi-v5/example.lean)
```

文件包含[通用定理](project/KnapsackV5.lean)、64 件物品的模型和 49 个节点的证明树。Lean 对文件中的模型核验 `V5Replay.confirmed`。证书导出、JSON 转换、Rust 实现和其他题目均在该证明的范围之外。

## 复验一道题的全局最优性

本例选取了 MINLPLib 的 `st_e01`。[原始评测](rsi-tracks/results.csv)使用 Bernstein 界。另行编写的 [Lean 证明](project/StE01.lean)从人工转录的 [GAMS 模型](https://minlplib.org/gms/st_e01.gms)出发。安装 elan 后，在仓库根目录运行以下命令。

```sh
lean +leanprover/lean4:v4.34.1 docs/project/StE01.lean
```

Lean 会检查通用定理 `BilinearBox.cornerOptimal`、具体实例 `BilinearBox.stE01Optimal`，并列出各自依赖的公理。后一个定理证明了点 `(6, 2/3)` 可行，且所有可行点的目标值都不低于该点达到的 `−20/3`。证明适用于任意线性有序域上的这个数学模型。人工转录是否与原文一致仍需单独核对。复验过程无需运行求解器或证书导出程序。

## 已证明的内容

项目把搜索方案与检查证书分开。即使搜索策略发生变化，关于证书有效性的数学定理仍然适用。定理本身不保证搜索能在预算内找到证书。

通用定理使用[固定工具链 Lean 4.34.1](../proofs/lean-toolchain)。LP 和 MIP 定理依赖 Lean 自带的 `Std` 和任意精度有理数 `Rat`。连续变量在这些 Lean 定理中取**有理数**。向实数域扩展仍待完成。

`proofs/OptimizeProofs/Certificate.lean` 用有限求和定义有理数线性模型 `max cᵀx`、`Ax ≤ b`。连续坐标在此模型中可以取任意有理数；上下界表示为约束行。`Mip.lean` 在此基础上增加整数与二元坐标的域、完整证明树和归纳 soundness。

| 定理 | 保证 |
| --- | --- |
| `weak_duality` | 对任意可行解 `z`，非负乘子 `y` 和 `Aᵀy = c` 推出 `cᵀz ≤ bᵀy`。 |
| `optimality_sound` | 原始可行、对偶可行且 `cᵀx = bᵀy` 推出 `x` 是全局最优解。 |
| `farkas_sound` | `y ≥ 0`、`Aᵀy = 0`、`bᵀy < 0` 推出不存在可行解。 |
| `integer_split_covers` | 每个整数 `x` 都满足 `x ≤ k` 或 `x ≥ k+1`，分支没有遗漏整数值。 |
| `restricted_optimality` | 若连续松弛的最优解属于一个更小的域，它也是该域中的最优解。 |
| `integer_value_iff` | 可判定的整数表示条件恰好等价于存在一个整数 `z` 使该值等于 `z` 的有理数嵌入，没有遗漏整数。 |
| `tree_sound` | 由完整分支树归纳证明：每个原问题中的混合整数可行点，都会获得指定目标上界，或推出矛盾。 |
| `mip_optimality_sound` | 原模型中的可行、符合变量域的 incumbent，加上覆盖全域且每叶界不超过其目标的树，推出全局混合整数最优。 |
| `mip_infeasibility_sound` | 没有 incumbent、全部叶节点都有不可行证据的完整树，推出原混合整数域为空。 |

[审计脚本](../scripts/check-proofs.sh)检查源文件中是否使用禁止的证明捷径，编译通用定理，并根据 [Audit.lean](../proofs/Audit.lean) 核查公理依赖。允许的集合仅含 `propext`、`Classical.choice` 和 `Quot.sound`。当前审计还包含[模型规范化定理](../proofs/OptimizeProofs/Normalization.lean)。审计文件还会用明确的输入和结论调用各个算法定理，检查它们的适用范围。

## 对真实求解结果生成证明

此流程仅供维护者实验。逐题核验可能耗尽时间或内存预算。日常证书复验请使用 [`oa verify`](optimization-guarantees.md#从生产示例读懂结果)。安装匹配的 Lean 工具链后，在仓库根目录运行以下命令。

```sh
cargo build --locked -p optimize-cli -p solver-checker -p solver-lab --bins
./scripts/check-proofs.sh
work=$(mktemp -d)
target/debug/optimize-anything solve examples/production.json --json --output "$work/production.json"
python3 scripts/export-lean-certificate.py "$work/production.json" \
  --output "$work/Production.lean" --check
```

工具从证据包独立重建规范模型：`ge` 取反、`eq` 拆成两行，然后按变量顺序添加上界与下界。最小化目标取负，所得最大化定理对应原问题的最小化结论。输出头部记录原始 JSON 字节的 SHA-256。[导出器](../scripts/export-lean-certificate.py)还嵌入原始 JSON 和一份用于加速计算的字符列表。Lean 检查列表与原文逐字符相等，应用通用定理 `JsonModel.byte_size` 计算字节数，再核验[解码结果](../proofs/OptimizeProofs/JsonModel.lean)和规范化结论。这里验证了每次给出的文本解析成什么模型。解析器是否满足所有 JSON 语义仍待证明。

每次 `--check` 都将固定证明源码复制到新的临时工程，重新构建并审计，完全不复用工作区的 `.lake` 编译缓存。源码与新构建产物在检查前后均校验摘要，具体定理的公理依赖只允许上述标准集合。这样，候选不能仅替换 `.olean` 中的定义或加入一个隐藏公理来获得通过。

生成的具体定理使用 `decide +kernel` 检查原始可行性、对偶条件和目标关系，并应用已证明的通用定理。LP 最优与不可行定理分别命名为 `checked_optimum` 和 `checked_infeasible`；有离散坐标的结论分别命名为 `checked_integer_optimum` 和 `checked_integer_infeasible`。它不会信任 Rust 返回的 `status`、`accepted` 或已有 checker 的结论。省略 `--check` 只会生成待检文件，不能视为证明成功。

`tests/proofs/lean_smoke.py` 用于检查生产示例的最优性、不可行模型的 Farkas 证书，以及包含有理数、负数、等式和最小化的模型；篡改原始解、对偶乘子或矛盾证书会被 Lean 拒绝。回归还构造了包含伪造公理和弱化定义的编译缓存：直接加载该缓存可以接受错误命题，但正式导出检查会忽略它并拒绝错误证书。运行：

```sh
python3 -S tests/proofs/json_parser_smoke.py
python3 tests/proofs/lean_smoke.py
```

证明源码、审计脚本或证明测试有变动时，[工作流](../.github/workflows/formal-proofs.yml)自动构建 Lean，运行 `leanchecker`、通用定理审计、JSON 解析和有限域求解器回归。手动触发另跑历史实例和证书导出测试。

## 完整 MIP 证明树

导出器接受 `mip_certificate`，包含可选 incumbent 和从节点 0 开始的完整树。解析时拒绝环、共享子节点、缺失子节点、孤立节点、非整数切点以及对连续坐标分支；使用迭代遍历，限制与 Rust checker 一致：最多 4095 节点、深度 1024。没有 incumbent 时，目标界叶节点不能作为不可行证据。

Lean 中的 `CertifiedTree` 是一个归纳证明对象。目标界叶节点需要非负对偶、`Aᵀy=c` 和叶目标上界不超过 incumbent。不可行叶需要 Farkas 证据。每个 split 构造器必须同时提供左右子树，还必须证明父节点中的每个可行点，在满足对应切分条件时仍满足相应子节点约束。

子节点的 RHS 是父 RHS 的单行更新，保留所有其他行以及祖先已经施加的限制。上界更新为 `min(old_upper,k)`，下界更新为 `max(old_lower,k+1)`。更新后的原始可行性包含关系由 Lean 的 `feasible_replace_row`、经过核验的上下界行恒等式和分支不等式证明，不能仅凭 Python 计算出一个更窄的子域就剪枝。`tree_sound` 通过归纳和整数切分覆盖定理，连接原始模型、所有中间域和每个叶证据。

incumbent 的可行性和变量域在原始根模型上由 Lean 检查。连续坐标可以为分数；整数坐标必须属于整数嵌入；二元坐标必须精确为 0 或 1。带离散坐标的 LP 最优证书也可以导出，前提是给出的原始解确实符合这些域。

运行完整 MIP 回归：

```sh
python3 tests/proofs/mip_lean_smoke.py
```

回归包含非平凡整数最优、仅整数域不可行、含分数连续坐标的混合解、嵌套二元分支、负数切点与最小化；同时检查结构畸形以及伪造 incumbent、对偶/Farkas 叶、子节点域等错误证据。

## 保证的准确边界

`kernel_formally_verified: false` 描述的是 Rust 检查器。外部 Lean 定理不会改变该字段。普通终端求解仍使用 Rust 的精确证书检查；只有 `--check` 成功的导出文件，才获得额外的具体 Lean 定理。

LP 与完整 MIP 树的数学 soundness 已在 Lean 中证明。连续坐标目前形式化为任意有理数，尚未在 Lean 中扩展到实数域。输入 JSON 的解析、Python 规范化和从扁平节点数组到归纳树的翻译、Rust 的解析与 `i128` 算术实现、模型与自然语言需求之间的对应关系都尚未形式化证明。具体定理的保证范围取决于生成的声明。请逐项确认矩阵、上下界、目标、变量域及输入摘要与预期模型对应。摘要本身不能证明翻译正确。

LP 和 MIP 定理使用任意精度有理数，Rust 的中间算术仍可能达到资源上限。Lean 证明检查也有时间和内存成本，复杂树可能超过验证预算。超时只能说明尚未完成核验。即使通用定理已获证明，也需要逐次检查实际结果，且搜索可能无法在预算内产生完整证书。

## RSI 的准入原则

求解策略可以搜索 pivot 选择、分支顺序和数据结构；证书语义、检查器与证明门禁不应由同一个候选自行降低。候选先通过独立正确性测试，再比较性能。如需声称某个 LP / MIP 实例通过 Lean 核验，应对该实例的实际证据运行上述检查。实验选项 `--require-lean` 不覆盖仅可行证据，也不支持扩展协议中的二次、多项式和组合证据。

后续需要完成规范化正确性、实数域扩展，以及 Rust checker 与形式化语义之间的连接，才能扩大对外声称的形式化保证范围。
