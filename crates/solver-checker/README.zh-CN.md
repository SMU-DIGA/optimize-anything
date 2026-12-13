# 独立证书检查器

[English](README.md) · **简体中文** · [项目概览](../../README.zh-CN.md) · [核心证书规范](../solver-core/README.zh-CN.md) · [混合整数搜索](../solver-mip/README.zh-CN.md)

`oa-check` 核验线性规划的原始与对偶证书、Farkas 不可行性证书、可行解和完整的混合整数证明树。它直接检查等式与不等式，不调用优化搜索、单纯形法或高斯消元。其他问题类型生成的第 3 版证书包可用产品命令 `oa verify` 或开发工具 [`oa-check-all`](../solver-lab/README.zh-CN.md) 核验。

## 运行示例

在仓库根目录创建临时目录并导出证书包，然后分别从文件和标准输入读取同一份证书包进行核验。

```sh
work=$(mktemp -d)
cargo run --locked -p optimize-cli --bin oa -- solve examples/production.json --json --output "$work/proof.json"
cargo run --locked -p solver-checker --bin oa-check -- "$work/proof.json"
cargo run --locked -p solver-checker --bin oa-check -- - < "$work/proof.json"
```

省略路径也会从标准输入读取。输入上限为 8 MiB。核验通过时进程退出码为 0，证据遭拒绝、输入格式错误或版本不受支持时为 1。模型或证书中出现未知字段会导致拒绝。

**请把证书包中的模型与原始需求逐项核对。** 证书通过核验，只能说明结论对包中的模型成立。它无法认证数据来源，也无法确认模型是否准确表达了你的需求。

## 证书包格式

检查器兼容包含 `schema_version: 1`、`model` 和 `certificate` 的旧版 JSON 证书包。第 2 版包含 `model`，并且以下证据字段中必须恰有一个非空。

| 字段 | 核验内容 |
| --- | --- |
| `certificate` | LP 的原始与对偶最优性条件。原始解还必须满足模型中的整数或二元限制。 |
| `infeasibility_certificate` | 含 `dual` 向量的第 1 版 Farkas 证据。对变量符号自由的规范形式 `Ax ≤ b`，要求 `y ≥ 0`、`Aᵀy = 0` 和 `bᵀy < 0`。 |
| `feasible_solution` | 由精确数值字符串构成的向量，需满足约束、上下界和变量类型。通过时结论为 `exact_feasible`，最优性仍未确定。 |
| `mip_certificate` | 下文所述的完整分支定界证明树。 |

## 完整的整数规划证明

`mip_certificate` 包含 `version: 1`、可选的当前最佳可行解 `incumbent`，以及根节点索引为 0 的扁平数组 `nodes`。每个节点都必须被访问且仅访问一次。存在环、共享或缺失的子节点、与根不连通的节点均会使证明失效。

下面每行分别示意一种节点的结构。实际对偶向量的长度必须与该节点模型规范化后的总行数一致。

```text
{"kind":"split","variable":0,"floor":"2","left":1,"right":2}
{"kind":"bound","dual":["1","0"]}
{"kind":"infeasible","certificate":{"version":1,"dual":["1","1"]}}
```

分支节点选择一个离散变量和精确整数 `k`。检查器将父节点的变量界分别与 `x ≤ k`、`x ≥ k + 1` 取交集，重建两个子节点。两者合起来覆盖父节点允许的全部整数取值。检查器从原模型和分支信息推导各节点模型。

界剪枝叶节点需要非负对偶乘子。在内部最大化约定下，须满足 `Aᵀy = c` 和 `bᵀy ≤ incumbent_objective`。不可行叶节点须给出 Farkas 矛盾。若已有核验通过的整数可行解，完整证明可得到 `exact_integer_optimal`。没有当前可行解时，必须证明**每个叶节点都不可行**，才能得到 `exact_integer_infeasible`。不完整的搜索树无法证明最优性。

证明树最多 4,095 个节点，深度上限为 1,024。检查器使用受检查的 `i128` 有理数算术，溢出时拒绝接受结论。需要信任的部分仍包括解析、规范化、算术、编译器、运行时和检查器代码。

## 形式化验证进展

[形式化验证工作](../../docs/formal-verification.md)已暂停。已有 Lean 定理在各自假设下证明了规范有理数 LP 证书和完整混合整数证明树的可靠性。可选导出器能生成具体 Lean 证据，供内核另行检查。Rust 实现以及从 JSON 到模型和证明树的翻译仍未得到证明，核验 JSON 中的 `kernel_formally_verified` 仍为 `false`。
