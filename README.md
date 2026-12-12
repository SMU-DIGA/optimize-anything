# Optimize Anything

`optimize-anything`（快捷命令 `oa`）是一个在终端里工作的优化助手：描述目标，逐步补充约束，审阅数学模型，再求解并核验结果。交互采用全屏工作台与斜杠命令；直接运行本机 Rust 内核。产品仅提供终端入口，已移除网页前端、网页部署配置和独立 HTTP 服务器启动入口。

自然语言建模可接入已登录的 Codex / Claude CLI，或 OpenAI 兼容服务。统一入口自动调度精确 LP / MIP、凸二次和有界多项式全局求解，也支持背包、指派和旅行商。独立检查器核验可导出的证据，明确区分全局最优、已认证误差、不可行和仅可行。当前面向小规模问题，实际支持的子类、上限及可信代码边界见 [优化范围与保证](docs/optimization-guarantees.md)。尚不能声称覆盖任意优化模型或已证明全部实现。

## 快速体验

已有源码和 Rust 工具链时，在仓库根目录运行单任务开发构建，不需要配置 LLM 或安装 Lean：

```sh
cargo run --locked -j1 -- --demo quadratic
```

进入工作台后输入 `/solve`。这个凸二次例子的精确目标值为 **−9/2**；模型页显示 Q 矩阵，结果页显示方案与核验结论。还可以输入 `/demo nonconvex` 再 `/solve`，查看非凸多项式的已认证全局界与误差。

首次构建需要下载依赖；已经缓存依赖时可加 `--offline`。正式安装后的启动命令是 `optimize-anything`，没有命令冲突时也可使用 `oa`。普通用户的预编译安装方式见下文。

## 当前支持范围

| 问题类型 | 支持内容 | 当前规模上限 |
| --- | --- | --- |
| 线性规划 LP | 连续变量、线性目标及等式/不等式 | 64 变量、128 条显式约束 |
| 整数与混合整数线性规划 MILP | 连续、整数和 0/1 变量混合 | 64 变量、128 条显式约束 |
| 凸二次规划 QP | 连续变量、半正定二次目标、线性约束；支持对应的凹目标最大化 | 8 变量；KKT 路径最多 64 条标准化约束，包含变量界 |
| 有界多项式优化 | 连续、离散或混合变量；凸/非凸目标及多项式约束 | 8 变量、64 约束、总次数 8；每式 128 项、合计 1,024 项 |
| 组合优化 | 0/1 背包、矩形指派、有向完整旅行商 | 背包 64 物品；指派 8×8；旅行商 2–7 城市 |

所有变量都需要有限上下界。非凸或含离散变量的二次模型会自动转入有界多项式求解；无法取得 KKT 证据的连续二次模型也会尝试该路径。用户只需审阅问题模型，不需要选择算法。

这些是已实现的优化子类，尚不包括任意锥规划、半正定规划、超越或黑盒函数、无界变量，以及随机/鲁棒优化的专门输入语言。受支持的模型也可能因预算或算术上限而返回“尚无结论”。完整限制及证据的数学依据见 [范围与保证](docs/optimization-guarantees.md)。

## 安装与启动

普通用户使用预编译安装包，**不需要安装 Rust、Cargo 或 Node.js，也不需要克隆源码**。支持 macOS（Apple Silicon / Intel）与 Linux（ARM64 / x86-64）。

**发布状态：无需 Rust 的安装器与自动构建流程已准备好，但本次改动尚未发布首个二进制 Release。以下在线下载命令在维护者完成首个 Release 后可用。** 发布步骤见 [发布说明](docs/releasing.md)。

发布后，在任意目录下载安装器并运行：

```sh
curl -fL https://github.com/SMU-DIGA/optimize-anything/releases/latest/download/install.sh -o install-optimize-anything.sh
bash install-optimize-anything.sh
optimize-anything
# 如果 oa 没有被占用，也可以：
oa
```

安装器自动选择系统与 CPU 架构，下载发布包并校验 SHA-256。默认安装到 `${OA_INSTALL_PREFIX:-$HOME/.local}/bin`；如果该目录不在 PATH，按安装器打印的 `export PATH=...` 命令配置后即可启动，也可将它加入 shell 启动文件。安装器不会自动修改 shell 配置。

正式命令始终是 `optimize-anything`。只有 PATH 中没有其他 `oa` 命令、且目标位置未被占用时，才创建 `oa` 快捷入口。已有命令或文件会保留。两个入口使用同一个 agent，参数和交互完全一致。若 shell 中自行定义了 `oa` alias 或函数，它仍由 shell 优先处理；可以使用正式命令，或用 `--no-shortcut` 禁用快捷入口。

```sh
bash install-optimize-anything.sh --version 0.1.0   # 安装指定的已发布版本
bash install-optimize-anything.sh --no-shortcut     # 只提供正式命令
bash install-optimize-anything.sh --prefix "$HOME/tools"
```

再次运行安装器可更新到最新正式版；下载或校验失败时保留已有安装。如果安装目录已有其他来源的 `optimize-anything`，安装器会停止并提示选择另一目录。预编译程序不依赖仓库中的文件，安装后可在任意工作目录启动。

先体验一个不需要 LLM 的本地例子：

```sh
optimize-anything --demo production
```

终端会展示目标、变量、约束和假设。审阅后输入 `/solve`，运行求解与独立核验。这个例子的精确目标值应为 **9**，甲、乙产量分别为 **1、3**。自然语言建模仍需配置下文的 Codex / Claude 或兼容 API 提供方。

### 开发者：从源码运行或安装

只有源码构建需要 Rust 工具链和 Cargo。获取本仓库后运行：

```sh
cargo run --locked -j1              # 开发构建，启动全屏终端
CARGO_BUILD_JOBS=1 ./scripts/start.sh  # release 构建后启动
CARGO_BUILD_JOBS=1 ./scripts/install.sh --source  # 编译安装到 Cargo bin 目录
# 或只安装正式命令：
cargo install --path crates/optimize-cli --locked -j1 --bin optimize-anything
```

源码安装默认目录为 `${CARGO_INSTALL_ROOT:-${CARGO_HOME:-$HOME/.cargo}}/bin`，也支持 `--prefix` 和 `--no-shortcut`。首次编译需要下载依赖。二进制安装失败不会自动切换成源码编译。

## 在终端里定义问题

配置真实提供方后，可以直接输入需求，也可以将第一句话放在启动参数中：

```sh
OA_AGENT=codex optimize-anything '我想安排两种产品的产量，让利润最高。'
```

助手会追问缺少的数据。继续输入单位利润、资源上限等信息，形成模型后审阅并输入 `/solve`。之后可以继续说“总工时改成 8 小时”“甲至少生产 2 吨”，生成新的模型版本，再求解。自然语言解释与数学模型是否一致仍需使用者审阅；证书核验针对模型本身。

| 命令 | 用途 |
| --- | --- |
| `/help` | 查看终端命令。 |
| `/demo production` | 还支持 `transport`、`projects`、`facility`、`quadratic`、`nonconvex`、`integer-quadratic`、`knapsack`、`assignment`、`tsp`。 |
| `/model` | 查看当前模型、变量边界和假设。 |
| `/solve` | 求解当前模型并核验结果。 |
| `/resources` | 查看 LP/MILP 或二次模型中线性约束的实际用量、余量和紧约束。 |
| `/status` | 查看本机 `oa` 进程的 CPU、内存和运行时间。 |
| `/clear` | 清理当前屏幕，保留会话和求解结果。 |
| `/retry` | 重试失败的建模请求。 |
| `/history` | 查看模型版本。 |
| `/undo` | 撤回待澄清或失败的修改，或恢复上一模型版本及其对话。 |
| `/new` | 开始一个新问题。 |
| `/save session.json` | 保存会话，便于继续处理。 |
| `/load session.json` | 载入会话或模型 JSON。 |
| `/export certificate.json` | 导出当前已核验结果的模型与证书包。 |
| `/verify certificate.json` | 独立核验证书包。 |
| `/quit` | 退出。 |

文件路径相对于启动时的工作目录。也可以用 `oa --load session.json` 恢复会话，用 `oa --no-color` 关闭颜色。

交互终端默认进入全屏工作台：左侧导航，宽屏并排展示模型与结果，底部固定对话输入。**F1–F6** 切换总览、模型、结果、核验证据、对话、帮助；空输入时 **Tab / Shift-Tab** 切换页面，**PgUp / PgDn** 滚动当前页面。窄窗口会收起侧栏，缩放不会提交或清空输入。

支持 ↑ / ↓ 查看输入历史、← / → 移动光标、Tab 补全斜杠命令；Ctrl-C 清空当前输入，空输入时 Ctrl-D 退出。粘贴多行文字后仍需按 Enter 提交。退出全屏会恢复原来的终端画面与输入设置。需要保留滚动对话时可使用 `optimize-anything --inline`；重定向输出和批处理自动保持普通文本模式，`--no-color` 关闭颜色。

建模或求解过程中按 Ctrl-C 会取消当前任务并保留会话。建模需求可用 `/retry` 重试；求解会在迭代边界停止，再输入 `/solve` 即可重算。取消本地 agent 请求也会清理它的子进程和临时请求文件；只有显式设置 `OA_KEEP_AGENT_RUNS=1` 才保留文件。

模型页显示实际线性约束、二次目标的 Q 矩阵、多项式幂次或组合问题的成本矩阵；结果页显示可行方案和已认证的目标界。修改需求后旧结果会失效。核验证据页区分 Rust 独立检查与形式化实现证明，不会把“检查通过”标成“整个 solver 已形式化证明”。底部 CPU / RSS 仅统计当前进程，不包含建模子进程或远程服务。

LP/MILP 和二次模型求解后，可查看其原始线性约束的实际用量与余量，也可用 `/resources` 再看一次。非负容量上限会显示用量比例；最低需求、等式平衡和依赖关系按各自约束显示。数值由实际解重算，余量为零的约束标为紧约束。多项式和组合模型暂不提供通用资源余量图，可在模型、结果及证据页审阅对应条件。

会话保留最近 20 个模型版本；需要继续使用时请主动 `/save`，不会自动保存。尚有待澄清或失败的修改时，`/solve` 会阻止使用旧模型作答；可以继续补充、`/retry`，或用 `/undo` 恢复对应模型与对话。

没有配置提供方时，可以加载示例、导入模型 JSON、求解和核验。初次建模还支持一个明确标注的六字段产量模板：

```text
甲利润=3；乙利润=2；总产量=4；甲工时=2；乙工时=1；总工时=5。
```

模板没有调用 LLM，只识别这些命名字段，不能理解任意自然语言或结合历史修改模型。多轮对话建模需要配置真实提供方。

## 结果与正确性保证

已接受结果的方案、目标值、全局界和误差由独立 checker 核验或重算。证据保留原始问题；复验时重新检查二次展开或组合问题的固定转换，避免把另一个模型的证据用于当前问题。核验不运行搜索算法。

| `verification.claim` | 能说明什么 |
| --- | --- |
| `exact_optimal` / `exact_integer_optimal` / `exact_convex_quadratic_optimal` | 方案可行且已核验全局最优 |
| `certified_global_gap` | 方案可行，且有已认证的全局界和绝对误差；不等于精确最优 |
| `exact_infeasible` / `exact_integer_infeasible` | 证据排除了完整定义域中的可行解 |
| `exact_feasible` | 只保证方案可行，不保证最优或误差范围 |
| 没有已接受的 claim | 尚无已核验结论 |

对于最小化问题，`global_bound ≤ 最优值 ≤ objective`；最大化方向相反。`absolute_gap` 是两端之差，以原目标的单位表示。达到搜索预算不等于不可行，也不能把找到的一个方案直接标为最优。

**Rust checker、JSON 解码、模型转换和共享算术尚未获得端到端形式化证明，`kernel_formally_verified` 仍为 `false`。** 当前保证依赖这些可信代码的正确性。自然语言与数学模型是否一致仍需审阅；证据不能证明 LLM 完全理解了现实需求。

Lean / Rust 形式化证明任务当前暂停。日常构建、交互求解和默认 RSI 不需要或启动 Lean；新增 JSON 与 Rust 算术证明文件仍是未完成验收的草稿。已有 LP/MIP 通用定理、历史证据检查及限制见 [形式化证明说明](docs/formal-verification.md)，新证据的数学依据见 [优化范围与保证](docs/optimization-guarantees.md)。

## 内部 RSI 开发流程

RSI（递归自我改进）用于维护者的算法研发：提出搜索实现候选 → 固定训练集测量 → 独立证据检查 → 留出集复测 → 内部发布验收。普通用户只安装或更新产品，不需要运行实验、选择算法或编译候选；终端不会在求解时后台修改自身代码。

评测协议已覆盖线性、混合整数线性、凸二次、有界多项式及组合优化五类问题。候选不能降低逐实例保证、把最优变成不可行，或增大已认证的 gap。普通编码候选只允许修改三个搜索实现；共享有理数/区间算术、JSON 与模型转换、checker 和测试保持冻结。

维护者可用 Rust 和 Python 运行一轮小规模实验，不需要 Lean 或登录 Codex：

```sh
cargo build --locked --release -j1 -p solver-lab --bins
python3 tools/rsi/run.py --output artifacts/rsi/first-run
```

默认只有 1 轮、每组 3 个实例、每实例 1 次，使用冻结的 `oa-check-all` 检查证据。这适合检查流程，不能据此宣称稳定性能优势或通过发布门槛。完整语料每组 16 个实例；实例数、重复次数和验收方式见 [RSI 文档](docs/rsi.md)。

内置候选是 Bland/Dantzig 线性策略比较，不调用 LLM。显式增加 `--agent codex` 才会使用已登录的 Codex 修改独立源码副本、构建候选并读取上一轮反馈；这会调用在线服务。实验通过后还需独立 CI 回归和发布验收，`registry.py` 生成的认证清单不等于已发布，也不会更新用户安装。CI 认证说明记录来源，不是数学证明。

`--require-lean` 仅保留为恢复形式化任务后的旧 LP/MIP 实验选项，不支持新增的二次、多项式或组合证据，也不是日常开发的前置条件。

## 批处理与文件

已经准备好模型 JSON 时，可以直接求解，不进入交互会话：

```sh
oa solve examples/production.json
oa solve examples/projects.json --json --output projects-certificate.json
oa verify projects-certificate.json --json
oa solve examples/nonconvex.json --json --output nonlinear-certificate.json
oa verify nonlinear-certificate.json --json
```

`--json` 适合脚本读取，`--output` 保存证书包。`verify --json` 还返回独立重算的方案、目标值和适用的全局界、误差。应同时检查 `accepted`、`claim` 与误差，不应只看是否有一个数值结果。`examples/` 路径属于源码仓库；预编译安装后可以用 `--demo` 加载内置示例，或传入自己的 JSON 路径。

JSON 文件输入上限为 8 MiB。`oa solve` 和 `oa verify` 遇到输入错误、核验拒绝或未获核验的结果时返回非零退出码。

仓库提供以下可直接求解的模型文件：

| 文件 | 问题 | 已知精确目标值 |
| --- | --- | --- |
| [production.json](examples/production.json) | 两种产品的每日产量；2 个连续变量 | 9 |
| [transport.json](examples/transport.json) | 三仓四店配送；12 个连续变量 | 140 |
| [projects.json](examples/projects.json) | 预算、依赖和互斥下的项目选择；12 个二元变量 | 70 |
| [facility.json](examples/facility.json) | 仓库启用与配送；28 个混合变量 | 160 |
| [quadratic.json](examples/quadratic.json) | 凸二次目标与资源约束 | −9/2 |
| [nonconvex.json](examples/nonconvex.json) | 非凸多项式双阱 | −1；求解器报告实际认证 gap |
| [integer-quadratic.json](examples/integer-quadratic.json) | 整数二次目标 | −2 |
| [knapsack.json](examples/knapsack.json) | 0/1 背包 | 16 |
| [assignment.json](examples/assignment.json) | 三人三任务指派 | 9 |
| [tsp.json](examples/tsp.json) | 四城旅行商 | 80 |

证书也可以用只依赖求解协议与检查器的独立命令复验：

```sh
cargo run --locked -j1 -p solver-lab --bin oa-check-all -- nonlinear-certificate.json
```

`oa-check-all` 覆盖全部当前证据类型，接受时退出码为 0，拒绝或输入错误时退出 1。旧 `solver-checker` 提供的 `oa-check` 仍可检查旧 LP/MIP 证据；扩展模型应使用 `oa verify` 或 `oa-check-all`。

## 配置建模提供方

### Codex CLI 或 Claude CLI

先安装所选 CLI 并完成登录，确保 `codex` 或 `claude` 可以从当前终端运行，再选择一种启动方式：

```sh
OA_AGENT=codex ./scripts/start.sh
# 或
OA_AGENT=claude ./scripts/start.sh
```

适配器请求结构化模型，生成的代码不会作为产品能力执行。Codex 使用只读 sandbox 和临时会话；Claude 关闭工具并使用 JSON schema。

| 环境变量 | 用途 |
| --- | --- |
| `OA_AGENT` | `codex` 或 `claude`。 |
| `OA_AGENT_MODEL` | 可选模型名称；省略时使用 CLI 默认值。 |
| `OA_AGENT_TIMEOUT_SECONDS` | 单次调用超时，默认 180 秒，范围 5–600 秒。 |
| `OA_AGENT_RUNS_DIR` | 临时调用目录的父目录，默认系统临时目录。 |
| `OA_KEEP_AGENT_RUNS=1` | 保留请求与响应供调试，默认调用结束后删除。 |

CLI 未安装、未登录、超时或返回无效数据时会报告失败，不会把模板结果冒充为 LLM 输出。保留的调用文件可能包含业务需求。

### OpenAI 兼容 HTTP 服务

```sh
unset OA_AGENT
export LLM_BASE_URL='https://api.openai.com/v1'
export LLM_MODEL='你的兼容模型名称'
export LLM_API_KEY='替换为自己的密钥'
./scripts/start.sh
```

提供方需支持 Chat Completions 和 JSON object 响应。请求发送到 `LLM_BASE_URL/chat/completions`，远程地址需要 HTTPS，本机地址可用 HTTP。有效的 `OA_AGENT` 优先于 HTTP 配置。

**项目不会自动读取 `.env` 文件。** [.env.example](.env.example) 仅供参考，设置必须存在于启动进程的环境中。密钥留在本机进程环境，不应写进模型或会话文件。

## 模型格式与计算预算

旧 LP/MIP 模型保持原 JSON 格式。扩展模型包含 `kind` 和 `model` 两个字段；`kind` 可为 `quadratic`、`polynomial` 或 `combinatorial`，具体结构见上方示例。二次目标严格定义为 `1/2 xᵀQx + cᵀx`，其中 `Q = quadratic`、`c = linear.objective`。多项式每项由 `coefficient` 与按变量顺序排列的非负整数 `powers` 表示，不执行任意表达式字符串。

一般模型使用 `max` / `min` 目标、`le` / `ge` / `eq` 约束，以及 `continuous`、`integer` 或 `binary` 变量；省略变量 `kind` 时默认连续。系数与边界使用精确数字字符串，例如 `"0.1"`、`"2/3"`，不支持科学计数法或无穷大。组合模板的目标和变量由固定转换定义。

| 求解路径 | 默认计算预算 |
| --- | --- |
| LP | 10,000 次枢轴 |
| MILP | 512 个节点，总计 20,000 次 LP 枢轴 |
| 凸 QP | 10,000 个活跃集 |
| 有界多项式 | 2,047 个树节点、深度 48；绝对目标误差目标 `1/1000` |

全局多项式搜索和核验还有每次 2,000,000 个计数算术工作步骤的上限。有理数采用检查溢出的 `i128` 运算，不会改用浮点近似后继续宣称精确。预算耗尽时只保留能独立认证的结论；没有完整证据就不宣称全局最优。数值求解不依赖第三方 solver、Python 或 SciPy。

协议及算法说明见 [solver-core](crates/solver-core/README.md)、[solver-mip](crates/solver-mip/README.md)、[solver-quadratic](crates/solver-quadratic/README.md)、[solver-global](crates/solver-global/README.md) 和 [solver-checker](crates/solver-checker/README.md)。

## 开发

```sh
cargo test --locked --workspace -j1 -- --test-threads=1
cargo run --locked -j1 -- --demo production
```

日常检查不运行 Lean。依赖已缓存时可为 Cargo 命令加 `--offline`。主要代码结构：

```text
crates/optimize-cli/     oa 终端交互、会话与批处理入口
crates/solver-core/      精确有理数、Model 协议、两阶段单纯形
crates/solver-mip/       有限预算整数分支定界与证明树
crates/solver-quadratic/ 凸二次搜索与独立 PSD/KKT 检查
crates/solver-global/    有界多项式搜索与独立区间树检查
crates/solver-checker/   LP/MIP 独立证书检查与旧 oa-check
crates/solver-lab/       研发候选入口与全类型 oa-check-all
crates/prototype-api/    自动调度、原始问题证据、组合转换、受限模板
crates/prototype-server/ 终端内嵌建模服务库，无独立服务器可执行文件
tools/rsi/              内部候选开发、评测与发布验收
examples/               可直接加载的模型 JSON
scripts/start.sh        终端入口
scripts/install.sh      无需 Rust 的二进制安装器
scripts/install-source.sh  开发者源码安装
scripts/package-release.sh  预编译发布包与 SHA-256 校验
.github/workflows/release.yml  四平台自动构建与发布
.github/workflows/checks.yml   普通 Rust、终端、RSI 与安装检查
```

macOS / Linux 的真实终端交互回归仅需 Python 标准库：

```sh
cargo build --locked -j1 -p optimize-cli -p solver-checker -p solver-lab --bins
python3 tests/terminal_smoke.py
python3 tests/dashboard_smoke.py
python3 tests/optimization_smoke.py
```

脚本通过 PTY 检查中文编辑、历史、粘贴、窗口缩放、资源输出、非线性会话和终端状态恢复。取消测试使用本地模拟 HTTP/CLI 提供方，不联系外部模型。可设置 `OA_BIN` 指定待测二进制，或 `OA_TERMINAL_LOG=/tmp/oa-terminal.txt` 保存滚动模式记录。

内部 RSI 回归使用上述开发二进制或模拟程序，不调用真实编码模型或证明工具：

```sh
python3 tests/rsi_process_smoke.py
python3 tests/rsi_agent_smoke.py
python3 tests/rsi_smoke.py
python3 tests/rsi_protocol_smoke.py
python3 tests/rsi_registry_smoke.py
```

安装器回归运行 `python3 tests/binary_install_smoke.py` 和 `python3 tests/install_smoke.py`，分别检查无需 Rust 的安装路径和开发者源码路径，包括平台选择、下载校验、命令冲突、升级与 PATH 提示。测试使用临时目录，不修改用户的实际安装。

可选的数值对照测试 `python3 tests/solver_integration.py` 直接调用本地终端程序，与 SciPy/HiGHS 比较结果；需要额外安装 NumPy 和 SciPy，仅用于开发测试。可用 `OA_BIN` 指定程序路径，测试不启动网页或 HTTP 服务。
