# 形式化验证的范围与限制

[English](formal-verification.en.md) · **简体中文** · [项目介绍](../README.zh-CN.md) · [求解保证](optimization-guarantees.md) · [RSI 实验](rsi.md)

**[研究计划](project/index.zh-CN.html#mission)已将重启形式化验证列为目标。** 我们希望 RSI 在提出算法时，一并给出适用条件和正确性证明。CLI 和常规 RSI 实验仍使用独立 Rust 检查器，无需安装 Lean。涵盖 JSON 解码、模型转换和 Rust 核验器的端到端证明仍待完成。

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

[网页示例](project/index.zh-CN.html#proof-example)选取了 MINLPLib 的 `st_e01`。[原始评测](rsi-tracks/results.csv)使用 Bernstein 界。另行编写的 [Lean 证明](project/StE01.lean)从人工转录的 [GAMS 模型](https://minlplib.org/gms/st_e01.gms)出发。安装 elan 后，在仓库根目录运行以下命令。

```sh
lean +leanprover/lean4:v4.34.1 docs/project/StE01.lean
```

Lean 会检查通用定理 `BilinearBox.cornerOptimal`、具体实例 `BilinearBox.stE01Optimal`，并列出各自依赖的公理。后一个定理证明了点 `(6, 2/3)` 可行，且所有可行点的目标值都不低于该点达到的 `−20/3`。证明适用于任意线性有序域上的这个数学模型。人工转录是否与原文一致仍需单独核对。复验过程无需运行求解器或证书导出程序。

## 已证明的内容

项目把搜索方案与检查证书分开。即使搜索策略发生变化，关于证书有效性的数学定理仍然适用。定理本身不保证搜索能在预算内找到证书。

历史检查使用[固定工具链 Lean 4.34.1](../proofs/lean-toolchain)。LP 和 MIP 定理依赖 Lean 自带的 `Std` 和任意精度有理数 `Rat`。连续变量在这些 Lean 定理中取**有理数**。向实数域扩展仍待完成。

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

[审计脚本](../scripts/check-proofs.sh)检查源文件中是否使用禁止的证明捷径，编译通用定理，并根据 [Audit.lean](../proofs/Audit.lean) 核查公理依赖。允许的集合仅含 `propext`、`Classical.choice` 和 `Quot.sound`。当前审计还包含[模型规范化定理](../proofs/OptimizeProofs/Normalization.lean)。早期检查结果无法保证当前版本已通过全部审计。

## 对真实求解结果生成证明

此流程仅供维护者实验。当前版本的桥接工作尚未完成，构建和核验可能失败。日常证书复验请使用 [`oa verify`](optimization-guarantees.md#从生产示例读懂结果)。安装匹配的 Lean 工具链后，在仓库根目录运行以下命令。

```sh
cargo build --locked -p optimize-cli -p solver-checker -p solver-lab --bins
./scripts/check-proofs.sh
work=$(mktemp -d)
target/debug/optimize-anything solve examples/production.json --json --output "$work/production.json"
python3 scripts/export-lean-certificate.py "$work/production.json" \
  --output "$work/Production.lean" --check
```

工具从证据包独立重建规范模型：`ge` 取反、`eq` 拆成两行，然后按变量顺序添加上界与下界。最小化目标取负，所得最大化定理对应原问题的最小化结论。输出头部记录原始 JSON 字节的 SHA-256。新版导出器还嵌入原始 JSON，尝试通过 [Lean 解码器](../proofs/OptimizeProofs/JsonModel.lean)和规范化定理将证据连接到原始模型。这部分工作仍需独立复核。

每次 `--check` 都将固定证明源码复制到新的临时工程，重新构建并审计，完全不复用工作区的 `.lake` 编译缓存。源码与新构建产物在检查前后均校验摘要，具体定理的公理依赖只允许上述标准集合。这样，候选不能仅替换 `.olean` 中的定义或加入一个隐藏公理来获得通过。

生成的具体定理使用 `decide +kernel` 检查原始可行性、对偶条件和目标关系，并应用已证明的通用定理。LP 最优与不可行定理分别命名为 `checked_optimum` 和 `checked_infeasible`；有离散坐标的结论分别命名为 `checked_integer_optimum` 和 `checked_integer_infeasible`。它不会信任 Rust 返回的 `status`、`accepted` 或已有 checker 的结论。省略 `--check` 只会生成待检文件，不能视为证明成功。

`tests/proofs/lean_smoke.py` 已检查生产示例的最优性、不可行模型的 Farkas 证书，以及包含有理数、负数、等式和最小化的模型；篡改原始解、对偶乘子或矛盾证书会被 Lean 拒绝。回归还构造了包含伪造公理和弱化定义的编译缓存：直接加载该缓存可以接受错误命题，但正式导出检查会忽略它并拒绝错误证书。运行：

```sh
python3 tests/proofs/lean_smoke.py
```

[形式化验证工作流](../.github/workflows/formal-proofs.yml)仅支持手动触发，包含 Lean 构建、`leanchecker` 与回归测试。早期成功记录只适用于当时的代码和输入。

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
