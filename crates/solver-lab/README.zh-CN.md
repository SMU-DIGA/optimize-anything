# 求解策略实验工具

[English](README.md) · **简体中文** · [Optimize Anything 项目介绍](../../README.zh-CN.md)

`oa-solver-lab` 让开发者在固定预算内比较枢轴规则，已安装的求解器仍按原有策略运行。在工作区根目录执行以下命令。Python 片段会从求解结果中提取证书包，以便独立复验。

```sh
cargo build --locked --release -p solver-lab --bins
target/release/oa-solver-lab --rule bland solve examples/transport.json --json
target/release/oa-solver-lab --rule dantzig solve examples/transport.json --json > result.json
python3 -c 'import json
from pathlib import Path
bundle = json.loads(Path("result.json").read_text())["bundle"]
Path("evidence.json").write_text(json.dumps(bundle))'
target/release/oa-check-all evidence.json
```

两条求解命令都会返回 JSON 结果。核验通过的结果包含原始模型和精确证书包。评测器必须先核对证书包中的模型是否与请求的模型一致，再把证据传给预先冻结的 `oa-check-all` 可执行文件。验收依据来自外部检查器，耗时也应独立测量。候选程序报告的 `verification` 和 `status` 仅用于诊断。

实验工具默认使用 `bland`，选取符合条件且下标最小的变量。`dantzig` 选择正检验数最大的变量，同值时按下标选取。算法记录有序基，若出现重复基，本阶段余下步骤都会切换到 Bland。稀疏后端达到基历史记录上限时也会切换到 Bland。离基变量并列时始终按 Bland 处理。两个阶段与人工变量清理共用一个枢轴预算。连续 LP 实验可选 `--iterations N`，范围为 0–100,000。达到预算或算术上限时不返回证书，并以非零状态退出。证据运算保留精确值。

实验规则只作用于连续 LP。整数和二元模型沿用产品的 MIP 搜索。产品对于不超过 64 个变量且不超过 128 条显式约束的连续 LP 默认使用 Bland，较大的连续 LP 默认使用可回退到 Bland 的 Dantzig。详见[后端限制](../solver-core/README.zh-CN.md)。面向最终用户的发布包不含此实验命令。

同一命令还通过 `prototype_api::optimization::Problem` 支持带 `quadratic`、`polynomial` 和 `combinatorial` 标签的问题，例如 `{"kind":"polynomial","model":{...}}`。这些类型使用产品调度器，枢轴规则实验不影响其算法。除连续 LP 外，其他输入都会拒绝 `--iterations` 参数。输入文件上限为 8 MiB。

原 LP/MIP 证据保留 `bundle.model` 结构。扩展证据采用 `bundle = {schema_version:3, problem:<原始 Problem>, evidence:...}`。独立复验前必须核对完整原问题。`oa-check-all [BUNDLE.json|-]` 接受两种格式，默认从标准输入读取。原有 `oa-check` 命令仍可核验早期 LP/MIP 证据。

多类型检查器只有在核验通过时才返回退出码 0。输出 JSON 顶层包含 `accepted`、`claim`、`checks`、`message`、`kernel_formally_verified`，还会在适用时独立重算 `solution`、`objective`、`global_bound` 和 `absolute_gap`。检查器从原问题重建 API 的固定转换，包括二次到多项式、组合到线性的转换。检查器不读取候选自报的数值和报告。输入错误或核验拒绝时退出码为 1。

`certified_global_gap` 表示经过核验的正绝对误差界。`global_bound` 对最大化问题给出上界，对最小化问题给出下界。仅证明可行时返回 `exact_feasible`，没有全局界或误差。跨类型 RSI 比较必须采用冻结检查器重算的值。现有 LP/MIP 的 Lean 证明不覆盖二次和多项式证据，本协议扩展也未引入新的形式化证明。

Dantzig 在不同实例上的枢轴次数可能增加或减少。保存基和精确比较检验数也要消耗时间与内存。选择候选时需同时查看训练集和留出集的实际结果。Rust 实现仍缺少完整的形式化证明。

执行 `cargo test --locked -p solver-lab` 检查策略和证据回归。候选筛选过程见 [RSI 实验指南](../../docs/rsi.md)。
