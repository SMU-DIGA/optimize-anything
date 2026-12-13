# 精确凸二次规划原型

[English](README.md) · **简体中文** · [Optimize Anything 项目介绍](../../README.zh-CN.md)

`QpProblem { linear: solver_core::Model, quadratic: Vec<Vec<String>> }` 表示以下目标函数。

```
f(x) = 1/2 xᵀ Q x + cᵀ x
```

向量 `c`、优化方向、仿射约束和有限的变量上下界均来自 `linear`。矩阵 `Q` 必须严格对称。该后端只接受连续变量。最小化要求 `Q` 半正定，最大化要求 `-Q` 半正定。带离散变量的模型和非凸模型可交由[有界多项式后端](../solver-global/README.zh-CN.md)处理。

求解器枚举规范化约束的活跃子集，用带溢出检查的有理数高斯消元求解对应的 KKT 线性方程组，并跳过奇异系统。默认预算为 10,000 个活跃集，最多 100,000 个。输入上限为 8 个变量和 64 条规范化约束，后者计入等式的两个方向及变量上下界。枚举的成本可呈指数增长，适合小问题。预算耗尽或系统奇异均不能证明不可行。

`solve`、`solve_with_options` 和 `solve_with_options_and_cancellation` 只在独立检查器接受后才返回候选解。算法在活跃集枚举和消元步骤的边界检查取消信号，取消后不返回解或证书。精确运算溢出会停止搜索并返回 `arithmetic_limit`。`nonconvex`、`active_set_limit`、`unknown`、`unsupported` 和 `cancelled` 均不附带最优性证书。

## 证据与独立检查

`verify(&problem, &certificate)` 无需运行搜索、高斯消元或求解器的 LDL 分解，而是逐项核对下列精确等式和不等式。

- `H = L D Lᵀ`，其中 `L` 为单位下三角矩阵，`D` 的每个对角元都非负。最小化时 `H = Q`，最大化时 `H = -Q`。
- 全部原始仿射约束和变量界统一为 `A x ≤ b`。
- 每条规范化约束都有一个非负对偶乘子。
- `H x + g + Aᵀ λ = 0`，其中最小化时 `g = c`，最大化时 `g = -c`。
- 每一行都满足互补条件 `λᵢ (bᵢ − Aᵢ x) = 0`。

对任意其他可行点 `z`，记 `d = z − x`，用 `F` 表示统一为最小化后的目标。上述条件给出

```
F(z) - F(x) = -λᵀ A d + 1/2 dᵀ H d >= 0.
```

根据可行性和互补条件，第一项非负。第二项等于 `1/2 (Lᵀd)ᵀ D (Lᵀd)`，也非负。因此该证据足以推出全局最优性，无需假设严格可行。检查器会根据原问题与给定点，按原始目标方向重新计算目标值。数学背景见 Boyd 与 Vandenberghe 所著的 [《凸优化》第 5.5.3 节](https://web.stanford.edu/~boyd/cvxbook/bv_cvxbook.pdf)。

核验通过时返回 `claim = "exact_convex_quadratic_optimal"` 和 `kernel_formally_verified = false`。Rust 检查器尚未完成形式化验证。它和其他求解组件共享模型解析、仿射规范化和带检查的 `i128` 有理数运算，仍需信任这些实现。数学证书本身无法保证每个代码组件都正确。

## 测试

[测试](tests/quadratic.rs)覆盖内部点与边界点最优、凹函数最大化、负数和分数解、等式与 `ge` 约束、奇异半正定矩阵、零 Hessian 目标、手写 LDL/KKT 证书、伪造证书、输入变更、拒绝非凸问题、取消、资源上限和算术溢出。另有可分离问题的解析解作为独立对照，检查生成的二维模型，无需使用活跃集或消元算法。

从工作区根目录执行 `cargo test --locked -p solver-quadratic -- --test-threads=1`。测试无需外部证明工具。
