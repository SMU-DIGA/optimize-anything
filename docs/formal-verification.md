# Solver 的形式化保证

> 2026-12-12：形式化工作已按用户要求暂停。默认开发、运行和 RSI 不需要 Lean；本工作流只保留手动触发。新增 JSON 原文桥接及 Rust 实现验证仍未完成验收，不代表端到端实现已证明。下文保留已完成理论和历史检查的说明，恢复前需重新核验实验工具。

项目采用“搜索可以改，证书的数学含义保持固定”的结构。Rust solver 负责找答案；Lean 负责核验一份精确证据足以推出什么结论。这样，RSI 可以搜索更快的求解策略，而不必把每个候选算法本身都加入可信计算基。

当前已经有可编译、经过本机 Lean 4.34.1 检查的通用定理，以及将真实 LP / MIP 求解证书变成具体 Lean 定理的工具。它们使用 Lean 自带的 `Std` 与任意精度 `Rat`，没有 mathlib 或其他外部库依赖。工具链固定在 `proofs/lean-toolchain`。

## 已证明的内容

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

证明不使用未完成证明、项目自定义公理或 native proof evaluation。`scripts/check-proofs.sh` 编译通用定理并核查其公理依赖；仅允许 Lean 标准逻辑基础 `propext`、`Classical.choice` 和 `Quot.sound`。Lean 的小型内核检查证明项；它不依赖 solver 找解的过程。[Lean 官方说明](https://lean-lang.org/doc/reference/latest/Introduction/)

## 对真实求解结果生成证明

安装匹配的 Lean 工具链后，运行：

```sh
cargo build --locked -p optimize-cli --bin optimize-anything
./scripts/check-proofs.sh

target/debug/optimize-anything solve examples/production.json --json --output /tmp/production-certificate.json
python3 scripts/export-lean-certificate.py /tmp/production-certificate.json \
  --output /tmp/Production.lean --check
```

工具从证据包独立重建规范模型：`ge` 取反、`eq` 拆成两行，然后按变量顺序添加上界与下界。最小化目标取负，所得最大化定理对应原问题的最小化结论。模型与证书都作为有理数字面值写入 Lean 文件，输入名称和描述不会成为可执行 Lean 代码。输出头部记录原始 JSON 字节的 SHA-256，以便对照输入。

每次 `--check` 都将固定证明源码复制到新的临时工程，重新构建并审计，完全不复用工作区的 `.lake` 编译缓存。源码与新构建产物在检查前后均校验摘要，具体定理的公理依赖只允许上述标准集合。这样，候选不能仅替换 `.olean` 中的定义或加入一个隐藏公理来获得通过。

生成的具体定理使用 `decide +kernel` 检查原始可行性、对偶条件和目标关系，并应用已证明的通用定理。LP 最优与不可行定理分别命名为 `checked_optimum` 和 `checked_infeasible`；有离散坐标的结论分别命名为 `checked_integer_optimum` 和 `checked_integer_infeasible`。它不会信任 Rust 返回的 `status`、`accepted` 或已有 checker 的结论。省略 `--check` 只会生成待检文件，不能视为证明成功。

`tests/lean_smoke.py` 已检查生产示例的最优性、不可行模型的 Farkas 证书，以及包含有理数、负数、等式和最小化的模型；篡改原始解、对偶乘子或矛盾证书会被 Lean 拒绝。回归还构造了包含伪造公理和弱化定义的编译缓存：直接加载该缓存可以接受错误命题，但正式导出检查会忽略它并拒绝错误证书。运行：

```sh
python3 tests/lean_smoke.py
```

GitHub workflow `.github/workflows/formal-proofs.yml` 对证明、求解代码与证据导出器的修改执行相同检查，并用 `leanchecker` 重新检查构建产物。工作流已加入，但本次没有在远端执行。

## 完整 MIP 证明树

导出器接受 `mip_certificate`，包含可选 incumbent 和从节点 0 开始的完整树。解析时拒绝环、共享子节点、缺失子节点、孤立节点、非整数切点以及对连续坐标分支；使用迭代遍历，限制与 Rust checker 一致：最多 4095 节点、深度 1024。没有 incumbent 时，目标界叶节点不能作为不可行证据。

Lean 中的 `CertifiedTree` 是一个归纳证明对象。目标界叶节点需要非负对偶、`Aᵀy=c` 和叶目标上界不超过 incumbent。不可行叶需要 Farkas 证据。每个 split 构造器必须同时提供左右子树，还必须证明父节点中的每个可行点，在满足对应切分条件时仍满足相应子节点约束。

子节点的 RHS 是父 RHS 的单行更新，保留所有其他行以及祖先已经施加的限制。上界更新为 `min(old_upper,k)`，下界更新为 `max(old_lower,k+1)`。更新后的原始可行性包含关系由 Lean 的 `feasible_replace_row`、经过核验的上下界行恒等式和分支不等式证明，不能仅凭 Python 计算出一个更窄的子域就剪枝。`tree_sound` 通过归纳和整数切分覆盖定理，连接原始模型、所有中间域和每个叶证据。

incumbent 的可行性和变量域在原始根模型上由 Lean 检查。连续坐标可以为分数；整数坐标必须属于整数嵌入；二元坐标必须精确为 0 或 1。带离散坐标的 LP 最优证书也可以导出，前提是给出的原始解确实符合这些域。

运行完整 MIP 回归：

```sh
python3 tests/mip_lean_smoke.py
```

回归包含非平凡整数最优、仅整数域不可行、含分数连续坐标的混合解、嵌套二元分支、负数切点与最小化；同时检查结构畸形以及伪造 incumbent、对偶/Farkas 叶、子节点域等错误证据。

## 保证的准确边界

这不是“整个 Rust solver 已经形式化验证”。当前实现仍保留 `kernel_formally_verified: false`，因为该字段描述 Rust 检查器，而不是外部 Lean 证书。普通终端求解仍使用 Rust 的精确证书检查；只有 `--check` 成功的导出文件，才获得额外的具体 Lean 定理。

LP 与完整 MIP 树的数学 soundness 已在 Lean 中证明。连续坐标目前形式化为任意有理数，尚未在 Lean 中扩展到实数域。输入 JSON 的解析、Python 规范化和从扁平节点数组到归纳树的翻译、Rust 的解析与 `i128` 算术实现、模型与自然语言需求之间的对应关系都尚未形式化证明。具体定理陈述的是生成文件中的规范模型；矩阵、上下界、目标、变量域及输入摘要需要与预期模型对应，摘要本身不证明翻译正确。

通用定理使用任意精度有理数，Rust 的中间算术仍可能达到资源上限。Lean 证明检查也有时间和内存成本，复杂树可能超过验证预算；超时表示尚未验证，不表示原问题不可行。完整理论证明不等于所有运行结果都自动经过 Lean，也不保证搜索总能及时产生完整证书。

## RSI 的准入原则

求解策略可以搜索 pivot 选择、分支顺序和数据结构；证书语义、检查器与证明门禁不应由同一个候选自行降低。候选先通过独立正确性测试，再比较性能。对 LP / MIP 评测结果，应对实际证据运行上述 Lean 检查，而不仅是编译通用定理。

后续需要完成规范化正确性、实数域扩展，以及 Rust checker 与形式化语义之间的连接，才能扩大对外声称的形式化保证范围。
