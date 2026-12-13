# 有界多项式的精确区间搜索

[English](README.md) · **简体中文** · [Optimize Anything 项目介绍](../../README.zh-CN.md)

`solver-global` 在各变量具有有限上下界的盒域内搜索，使用带溢出检查的 `i128` 有理数进行精确区间运算。变量可以是连续、整数或二元变量。目标和约束写成单项式之和，`powers[i]` 是变量 `i` 的非负整数指数。支持非凸多项式，暂不处理无界定义域或超越函数。

```rust
let options = solver_global::GlobalOptions::default();
let cancel = std::sync::atomic::AtomicBool::new(false);
let result = solver_global::solve(&problem, &options, &cancel);
if let Some(certificate) = &result.certificate {
    let independently_checked = solver_global::verify(&problem, certificate);
    assert!(independently_checked.accepted);
}
```

`validate_problem` 只检查模型。`verify` 和 `verify_with_cancel` 独立遍历证书树，根据原问题重算各个区间和目标界。`verify_feasible` 直接检查给定点是否满足原始上下界、整数和二元取值限制以及多项式约束。

证书是一棵完整的有根树。连续变量切分后的两段是 `[lo, at]` 与 `[at, hi]`。整数变量按整数切点 `at` 分成 `[lo, at]` 与 `[at+1, hi]`。整数上下界向内取整，二元变量的取值区间还要与 `[0,1]` 取交集。每个叶子必须证明以下三种情况之一。

- 子域为空。
- 至少一条约束的精确区间与可行条件严格矛盾。
- 在当前可行解的指定绝对容差内，目标界已经足够紧。

缺失、共享、成环或孤立的节点，非法切点、错误的叶子结论、无效候选点以及负值或超过容差的误差都会被拒绝。没有可行解时，只有所有叶子都为空或矛盾，才能证明不可行。

| 搜索状态 | 独立检查结论 | 含义 |
| --- | --- | --- |
| `optimal` | `exact_optimal` | 证书树完整，目标值绝对误差为零 |
| `proven_gap` | `certified_global_gap` | 证书树完整，已有可行点，绝对误差不超过 `epsilon` |
| `infeasible` | `exact_infeasible` | 完整证书树排除了定义域内所有点 |
| `feasible` | `exact_feasible` | 仅核验了可行点，搜索停止时还没有全局证明 |
| `unknown` | 无 | 没有经核验的可行点或全局结论 |
| `cancelled` | 取消信号仍有效时无结论 | 如需保留可行点，须另行通过可行性核验 |

`global_bound` 使用原始目标的方向。最大化问题给出**上界**，最小化问题给出**下界**。`absolute_gap` 是精确的非负数。因预算、取消或溢出停止时，不会返回残缺证书、全局界或全局误差。只有通过独立点核验的可行解才会保留。

预处理会精确合并幂向量相同的项并去掉零系数。常数项中各变量的零次幂均为 1。奇次幂单调，偶次幂的变量区间跨过零时取零为下界。一般区间乘法比较四种端点乘积。比较、加法、乘法和乘幂全部使用检查溢出的有理数运算，发生溢出会停止相应证明。

规模上限为 8 个变量、64 条约束、总次数 8、每式 128 项、输入总计 1,024 项、证书树 4,095 个节点和深度 64。默认搜索使用 2,047 个节点、深度 48 和 `epsilon = 1/1000`。搜索与核验各有 2,000,000 个算术工作步骤的预算。搜索统计不含独立核验。算法会试探中点、端点和初始盒域的至多 256 个角点。采样只用于寻找可行解。可行域狭窄或区间界较松时可能用完预算，连续模型要求零误差时尤其如此。

示例包括最小值为 `−1` 的双阱四次函数 `x⁴ − 2x²`，以及展开后的二元 Rosenbrock 多项式。区间依赖性会使 Rosenbrock 的界很松。在 `[0,1]²` 上，根区间给出下界 `−201`，点 `(1,1)` 的目标值是 `0`。容差 `256` 足以认证这个较粗的误差 `201`，精确最优性仍未得到证明。更小的容差需要进一步分支，可能耗尽预算。这个示例只说明证据含义。

当前仍需信任 Rust 编译、模型解析与规范化、共享的 `solver_core::Rational` 运算、区间运算和检查器实现。现有 LP/MIP 的 Lean 证明没有覆盖多项式证书的检查器和树语义。核验报告保留 `kernel_formally_verified = false`。

[回归测试](tests/global.rs)覆盖混合取值域、非线性约束、算术上限、取消和伪造证书。在工作区根目录执行 `cargo test --locked -p solver-global`。
