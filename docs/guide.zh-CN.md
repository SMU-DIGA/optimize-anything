# Optimize Anything · 终端使用指南

[English](guide.md) · **简体中文** · [中文项目介绍](../README.zh-CN.md) · [Project overview](../README.md)

你可以从现成的 JSON 模型开始，也可以先说出需要做的决定。终端会展示模型，在本机求解并核验数学证据。需要自由对话建模时再配置建模服务。当前终端界面、提示和大部分示例名称使用中文，两版指南中的命令和 JSON 字段相同。

[首次运行](#首次运行) · [安装](#安装) · [描述问题](#在终端里定义问题) · [命令](#终端速查) · [建模服务](#建模服务与隐私) · [口述需求](#口述需求) · [JSON](#编写模型) · [结果](#阅读和复验结果) · [常见问题](#常见问题)

**[RSI 全量终评标准](benchmarks/final/README.zh-CN.md)** · 12 个赛道、20 组基准、15,885 道题。开发时可以抽样，最终汇报必须跑完对应赛道，超时和不支持的题一并计入。早期抽样结果只用于开发诊断。

**[RSI v57 · 在混合整数规划中识别匹配结构](rsi-v57/README.zh-CN.md)** · MIPLIB 全量 240 题中，两次都有可行解的题数从 v56 打包复测的 95 增至 104，证明最优从 13 增至 14。同轮 HiGHS 分别为 124 和 19 题。

**[RSI v56 · MIPLIB 全量 240 题](rsi-v56/README.zh-CN.md)** · 默认 CLI 两次均有可行解的题数从 72 增至 96，证明最优从 8 增至 13。独立运行的 HiGHS 同轮为 124 和 18。每次限时 10 秒。新增的 5 个最优证明中有 4 个依赖精确覆盖排除。

**[RSI v55 · 多维背包分组剪枝](rsi-v55/README.zh-CN.md)** · 在 12 道新的十资源背包题上，开启 `--adaptive` 后，v55 与 v54 收益相同，证明最优从 0 道增至 12 道，中位耗时从 7.84 秒降至 0.78 秒。HiGHS 在相同墙钟限制下报告 1 道数值最优，给足 10 秒内部求解时间后为 3 道。另测 6 道 250 变量题，三者均未证明最优。默认仍为 v43。

**[RSI v54 · 多维背包的精确收益上界](rsi-v54/README.zh-CN.md)** · 新增 12 道背包题，每题 100 个二元变量，单次限时 10 秒。v54 的 `--adaptive` 证明 6 道最优，HiGHS 报告 4 道数值最优。方案收益 3 胜 9 平，v54 未证明 10 种资源的 6 题最优。此结果仅覆盖多维背包，默认仍为 v43。

**[RSI v44–v53 · 自适应搜索](rsi-v53/README.zh-CN.md)** · 25 道新增 OR-Library 题上，默认 v43 和可选的 `--adaptive` 均证明 19 道最优，HiGHS 报告 22 道数值最优。v53 只收紧了两道背包题的下界，20 道 MIPLIB 旧题上仍未证明最优，保留 v43 为默认。

**[RSI v43 · 可核验的多层分支切割](rsi-v43/README.zh-CN.md)** · 16 道 OR-Library 公开题均达到参考值，精确证明最优从 1 道增至 15 道，HiGHS 报告 16 道最优。另测 20 道 MIPLIB 旧题，5 道下界提高，仍未证明最优。符合条件的 MPS 模型默认启用，可用 `--no-tree` 跳过。

**[RSI v42 · 可核验的流量下界](rsi-v42/README.zh-CN.md)** · 默认 CLI 在 20 道新合成题中收紧 14 道下界，方案成本不变。差距中位数从 9.02% 降至 3.33%。OA 证明 1 题最优，HiGHS 报告 20 题最优。另有 2 道 MIPLIB 旧题成本上升。

**[RSI v41 · 联合调整开关和用量](rsi-v41/README.zh-CN.md)** · 可用 `--joint` 试跑配料示例。20 道新题中，19 题成本与 HiGHS 持平，只有 1 题能自行保证差距不超过 1%。新搜索未能在新题上降低成本。

**[RSI v40 · 采购示例与整数等式证明](rsi-v40/README.zh-CN.md)** · 用两份只差一个库存条件的模型，试试求解和复验。默认 CLI 在旧题中稳定给出方案的从 18/38 升至 22/38。20 道新合成题上，两版均有 19 题稳定有解、5 题证明最优，HiGHS 分别报告 20 题和 15 题。

**[RSI v39 · 整数搜索与 HiGHS](rsi-v39/README.zh-CN.md)** · 默认模式新增二元翻转和线性松弛引导的邻域搜索。新题中三次均距参考值不超过 1% 的题数从 1/38 升至 5/38，HiGHS 为 7/38。发现一处参考冲突，本轮仅作诊断。

**[RSI v24–v38 · 稀疏 MPS](rsi-v38/README.zh-CN.md)** · 在终端中用 `oa solve model.mps --output proof.json` 求解，保留原文件，用 `oa verify proof.json --model model.mps` 复验。这样逐题证明需要 Python、NumPy 和 HiGHS。不加 `--output` 或 `--prove` 时，内置搜索会核验方案并给出经独立检查的下界，不需要这些软件。复验只依赖 Python 标准库。[安装方法及运费示例](rsi-v31/README.zh-CN.md)。

例如，每箱 2 件、需求恰好 3 件、只能按整箱配送的模型无解。用下面两条命令生成和检查不可行证书。两次运行都应返回 `exact_infeasible`。

```sh
oa solve examples/infeasible.mps --output empty.cert.json
oa verify empty.cert.json --model examples/infeasible.mps --json
```

## 首次运行

如果你已经按[项目介绍](../README.zh-CN.md)完成构建，可以直接在下文使用 `./target/debug/oa` 代替 `./target/debug/optimize-anything`，两个可执行文件使用相同的程序入口。

在 macOS 或 Linux 上准备较新的稳定版 Rust 工具链、Cargo、本机编译工具和 Git。macOS 构建还会编译一个用于麦克风的 Objective-C 组件。首次构建需要下载依赖，已缓存全部依赖时可在 Cargo 命令中加 `--offline`。

```sh
git clone https://github.com/SMU-DIGA/optimize-anything.git
cd optimize-anything
cargo build --locked -j1 -p optimize-cli --bin optimize-anything
./target/debug/optimize-anything solve examples/production.json --json --output production.cert.json
./target/debug/optimize-anything verify production.cert.json --json
```

最后一条命令的输出应包含以下字段，完整结果还会逐项列出核验过程。

```json
{
  "accepted": true,
  "claim": "exact_optimal",
  "solution": ["1", "3"],
  "objective": "9",
  "global_bound": "9",
  "absolute_gap": "0"
}
```

[每日产量示例](../examples/production.json)要决定每天生产多少吨甲、乙两种产品。每吨利润分别为 3 千元和 2 千元，工厂每天最多处理 4 吨产品，可用设备时间为 5 个单位。方案 `x = 1`、`y = 3` 恰好用尽两种资源。把 `x + y ≤ 4` 和 `2x + y ≤ 5` 相加就得到 `3x + 2y ≤ 9`。左边正好等于利润，因此这个方案达到了每天 9,000 元的利润上限。

想在终端里逐步操作，可以运行 `./target/debug/optimize-anything --demo production`，启动后逐行输入以下命令。

```text
/model
/solve
/resources
/export demo.cert.json
/verify demo.cert.json
/quit
```

这些示例不需要 API 密钥、Python、Lean 或单独安装的求解器。项目网页用于阅读文档和查看评测，求解在终端里完成。

## 安装

### 从源码安装

想离开仓库目录使用这个命令，可在仓库根目录安装。

```sh
CARGO_BUILD_JOBS=1 ./scripts/install.sh --source
optimize-anything --version
optimize-anything --demo quadratic
```

输入 `/solve`，这个二次规划示例应给出目标值 `−9/2`。源码安装器依次尝试 `CARGO_INSTALL_ROOT`、`CARGO_HOME` 和 `$HOME/.cargo`，在第一个可用目录的 `bin` 子目录中安装命令。可用 `--prefix "$HOME/tools"` 更改安装位置，或用 `--no-shortcut` 跳过 `oa`。只想在仓库内运行优化构建时，用 `CARGO_BUILD_JOBS=1 ./scripts/start.sh --demo production`。

下文统一使用 `optimize-anything`。如果只完成了首次运行，可在仓库根目录换成 `./target/debug/optimize-anything`。只有安装了快捷入口且没有命令冲突时，才可简写为 `oa`。如果 shell 中的别名、函数或其他可执行程序优先匹配，请使用完整命令或路径。两个安装器都不会自动修改 shell 配置。若安装目录未加入 `PATH`，按安装器打印的命令设置即可。

### 从二进制发布包安装

先查看 [GitHub Releases](https://github.com/SMU-DIGA/optimize-anything/releases)，确认实际发布的版本包含 `install.sh`、适配本机的归档和校验文件。在这些文件发布前，请按上文从源码安装。发布流程面向 macOS 和 Linux 的 ARM64、x86-64 平台。

发布后，从**同一个版本**下载 `install.sh` 和 `install.sh.sha256`。先检查脚本内容，再进入下载目录核对校验和。macOS 用 `shasum -a 256 -c install.sh.sha256`，Linux 用 `sha256sum -c install.sh.sha256`。核对通过后运行以下命令。

```sh
bash install.sh
optimize-anything --version
```

安装器需要 `curl`、`tar`、`mktemp` 和 SHA-256 校验工具。它会识别平台、核对归档并安装到 `${OA_INSTALL_PREFIX:-$HOME/.local}` 下。默认下载最新正式版。要安装指定版本，可在 `--version` 后填写已发布的版本号。重新运行即可更新。目标位置已有其他来源的命令时，用 `--prefix` 另选目录。各平台的打包细节见[发布说明](releasing.md)。

## 在终端里定义问题

如果已经有模型，可以用 `optimize-anything --load examples/production.json` 载入并审阅。只有初步想法时，直接启动 `optimize-anything`，说说你最想改善什么。

配置[建模服务](#建模服务与隐私)后，可以从“周末排班总觉得不太合理”开始。先弄清优先考虑的是高峰期人手、公平分班，还是工资成本。下面是一种可能的补充。

> 周六、周日各一个午班，每班至少两人。小林、小李、小陈两天都能来，每人每天最多上一班。每班工资分别是 100 元、120 元和 150 元。人手够的前提下，总工资越低越好。

先用 `/model` 审阅，再输入 `/solve`。检查第三个人是否**也可以上班**、每个排班选择是否为二元变量、两天是否都有人数限制、工资是否按班计算。把“至少两人”写成“恰好两人”可能得到相同的最低工资，却会排除合规方案。试着补充“小林周日不能来”，再看周六的要求是否保留。检查器能核验提交的数学模型，模型是否符合原始需求还要由你确认。

未配置建模服务时，`/guide` 可引导你记录决定、约束和数据。普通笔记仍需进一步建模。新会话还支持一种特定的六字段产量模板。

```text
甲利润=3；乙利润=2；总产量=4；甲工时=2；乙工时=1；总工时=5。
```

六项分别是甲乙两种产品的单位利润、总产量上限、两种产品各自的单位工时和总工时。要从笔记继续自由对话建模，可用 `/save planning.json` 保存，配置好建模服务后运行 `OA_AGENT=codex optimize-anything --load planning.json`，再输入“请根据前面的回答继续建模”。

## 终端速查

| 要做的事 | 命令 |
| --- | --- |
| 查看命令或回顾已记录的需求 | `/help`、`/guide` |
| 载入内置示例或查看当前模型 | `/demo production`、`/model` |
| 求解并核验模型 | `/solve` |
| 求解后查看 LP、MILP 或二次模型中的线性约束用量、余量和紧约束 | `/resources` |
| 查看本进程的运行时间、CPU 和内存 | `/status` |
| 查看模型版本，撤回答案、待处理修改或模型修订 | `/history`、`/undo` |
| 重试失败或已取消的建模请求 | `/retry` |
| 保存会话，或载入会话及模型 | `/save planning.json`、`/load planning.json` |
| 导出已核验的模型和证书，或复验已保存的证书 | `/export plan.cert.json`、`/verify plan.cert.json` |
| 口述并生成可编辑的文字草稿 | `/voice` 或 **F8** |
| 清屏、开始新问题或退出 | `/clear`、`/new`、`/quit` |

**切换问题前请先保存。** 程序不会自动保存。会话包含对话和最近 20 个模型版本。恢复会话后需重新 `/solve`，才能查看结果或导出证书。`/clear` 保留当前工作，`/demo`、`/load` 和 `/new` 会替换当前会话。文件路径相对于启动时的工作目录。导出可能替换已有文件，请为原模型、会话和证书使用不同文件名。

- **F1–F6** 依次切换总览、模型、结果、证据、对话和帮助。输入为空时用 **Tab** 和 **Shift-Tab** 切换页面，用 **Page Up/Down** 滚动。
- 用方向键回顾历史和编辑文字。**Tab** 补全斜杠命令。粘贴多行文字后可先核对，再按 **Enter** 提交。
- **Ctrl-C** 清空输入或取消正在运行的任务。求解通常在下一个迭代边界停止。输入为空时按 **Ctrl-D** 退出。
- `--inline` 保留滚动对话，`--no-color` 关闭颜色。重定向时使用纯文本，批处理 `solve` 和 `verify` 会跳过全屏界面。
- 修改尚未落实时，程序会阻止求解旧模型。可以回答追问、用 `/retry` 重试失败的请求，或用 `/undo` 撤回修改。修改会使旧结果失效。

## 建模服务与隐私

程序读取启动时的进程环境。[`.env.example`](../.env.example) 列出变量名，程序不会自动加载 `.env`。

只想用本地引导时，在当前会话中清除建模服务配置。

```sh
unset OA_AGENT LLM_BASE_URL LLM_MODEL LLM_API_KEY
optimize-anything
```

本地引导、示例、导入、求解和复验都不需要外部服务。**即使在本地引导模式，确认转写也会把录音发给 Codex。** 建模服务可能收到已提交的文字、历史对话和当前模型。建议先用示例数据熟悉流程。会话文件含对话和模型历史，证书包也包含原始问题。分享或提交这两类文件前请检查内容。

### Codex 或 Claude CLI

安装并登录选定的 CLI，确保当前终端能从 `PATH` 找到对应程序。下面两条启动命令任选其一。

```sh
OA_AGENT=codex optimize-anything
OA_AGENT=claude optimize-anything
```

有效的 `OA_AGENT` 优先于 HTTP 配置。适配器请求结构化输出。Codex 使用只读沙箱和临时会话，Claude 禁用工具。本机求解器读取返回的模型数据。

| 可选变量 | 用途 |
| --- | --- |
| `OA_AGENT_MODEL` | 指定模型，省略时使用 CLI 默认模型。若 Codex 配置中的模型不适用于当前账号，会改用账号的默认模型。 |
| `OA_AGENT_TIMEOUT_SECONDS` | 单次 CLI 请求超时，默认 180 秒，限制在 5–600 秒。 |
| `OA_AGENT_RUNS_DIR` | 临时请求目录的父目录，默认使用系统临时目录。 |
| `OA_KEEP_AGENT_RUNS=1` | 保留请求和响应文件供调试，可能含敏感输入。默认在调用结束后删除。 |

### 兼容的 HTTP 服务

通过进程环境或密钥管理工具设置 `LLM_API_KEY`。将 `LLM_MODEL` 换成服务支持的模型标识，并将示例地址换成实际地址。

```sh
unset OA_AGENT
export LLM_BASE_URL='https://provider.example/v1'
export LLM_MODEL='your-model-id'
optimize-anything
```

三个 `LLM_*` 变量都必须非空。客户端在地址末尾追加 `/chat/completions` 并请求 JSON 对象。远程服务需使用 HTTPS，回环地址可用 HTTP。避免在 URL 或仓库中写入凭据。HTTP 客户端超时为 60 秒，响应大小上限为 256 KiB。

## 口述需求

语音输入需要交互终端、麦克风，以及已用支持音频的 ChatGPT 账号登录的 Codex CLI。程序通过 `codex app-server` 转写并消耗 Codex 额度，转写与建模服务的选择相互独立。macOS 上需允许终端使用麦克风，Linux 使用 `arecord`，通常由 `alsa-utils` 提供。

1. 在全屏工作台或 `--inline` 模式中按 **F8**，或输入 `/voice`。等显示 `录音中` 再说话。
2. 按 **F8** 或 **Enter** 停止并发送音频。录满 60 秒会自动停止，等待你确认后才发送。
3. 检查草稿里的数字、否定词、单位和“至少”等关键词。再按 **Enter** 才会将文字提交给建模服务。按 **F8** 可补充口述。
4. 录音或转写时按 **Esc** 或 **Ctrl-C** 取消。音频一旦发出，取消也无法撤回。程序会在完成、失败或取消后清理临时 WAV，会话中保留的是已提交的文字。

如需自定义录音程序，将 `OA_VOICE_RECORDER` 设为可信可执行文件的绝对路径。程序不接收参数，需向标准输出连续写入 16 kHz 单声道、16 位小端有符号 PCM 原始音频。

如需换用其他转写程序（例如离线模型），将 `OA_VOICE_TRANSCRIBER` 设为可信可执行文件的绝对路径。程序会收到 WAV 文件路径作为唯一参数，需把转写文字以 UTF-8 写到标准输出，并在 90 秒内成功退出。设置后录音不会发给 Codex，也不需要登录 ChatGPT。

口述路线问题时，说清每辆车的容量、每位客户的需求、两两之间的距离、往返距离是否相同，以及车辆是否要回到仓库。例如：

> 每辆车最多装十件，车辆数量不限，都从仓库出发并回到仓库。安娜要四件，小本要五件。仓库到安娜七公里，到小本九公里，安娜到小本三公里，往返距离相同。总里程越短越好。

## 求解路线文件

`oa solve` 直接读取 TSPLIB 格式的 `.tsp`，以及 CVRPLIB 和 VRPLIB 格式的 `.vrp`（EUC_2D 距离）。`.vrp` 按文件中的 TYPE 处理：CVRP、VRPTW（时间窗）、PCVRPTW（可放弃的客户）、MDVRPTW（多仓库）、SDVRPTW（限定车辆）、HFVRP（不同车型）、VRPB（回程取货）和 PDPTW（取送货）。

```sh
oa solve examples/depot.vrp --time-limit 30 --output depot.cert.json
oa verify depot.cert.json --model examples/depot.vrp
oa solve examples/cities.tsp
```

结果给出方案的总长，以及任何方案都无法低于的下界。两者相等时方案已证明最优，搜索会提前结束，否则会显示最多还能缩短多少。核验器独立实现，不使用求解器的代码，每次都从原始文件重新计算。时限默认 30 秒，可设为 1 到 3600 秒，核验另需少量时间。下界覆盖最多 1500 位客户的 CVRP 和 2500 座城市的 TSP，更大的文件只核验方案可行。其他 `.vrp` 类型的下界最多覆盖 1000 位客户。时间窗宽、路线长时下界往往较弱，留下的差距不代表方案差。不支持的字段会报错，不会被忽略。

## 编写模型

下面是一个可直接运行的线性模型。把它保存为 `factory.json`，再运行 `optimize-anything solve factory.json --json`。这个版本用 A、B 表示两种产品。

```json
{
  "name": "Daily production",
  "sense": "max",
  "variables": [
    {"name": "A", "lower": "0", "upper": "4"},
    {"name": "B", "lower": "0", "upper": "4"}
  ],
  "objective": ["3", "2"],
  "constraints": [
    {"name": "Capacity", "coefficients": ["1", "1"], "relation": "le", "rhs": "4"},
    {"name": "Machine hours", "coefficients": ["2", "1"], "relation": "le", "rhs": "5"}
  ]
}
```

- 目标方向为 `max` 或 `min`。每个系数数组都按变量声明顺序排列。用 `le`、`ge`、`eq` 分别表示 ≤、≥、=。
- 每个变量都需要有限上下界。默认类型为 `continuous`，也可指定 `integer` 或 `binary`。二元变量的上下界用 `"0"` 和 `"1"`。
- 系数和界值采用精确数字字符串，例如 `"0.1"`、`"2/3"`，不支持科学计数法和无穷大。命令行输入和导出文件各限 8 MiB。稠密 JSON 矩阵可能在达到两个维度上限前先超过文件限制。
- 二次、多项式及组合模型用 `{"kind": "...", "model": {...}}` 包裹各字段。二次目标为 `½ xᵀQx + cᵀx`，其中 `Q = quadratic`、`c = linear.objective`。每个多项式项包含 `coefficient` 和按变量顺序排列的非负整数幂数组 `powers`。完整格式见下方示例。

### 示例与实际限制

在 `--demo NAME` 或 `/demo NAME` 中填入示例文件名，去掉 `.json` 后缀。安装后仍可使用内置示例。下表链接的 JSON 文件位于源码仓库中。

| 模型与示例 | 输入限制与默认搜索预算 |
| --- | --- |
| 连续 LP · [产量](../examples/production.json)、[运输](../examples/transport.json) | 1,024 个变量，2,048 条显式约束，10,000 次枢轴 |
| MILP · [项目选择](../examples/projects.json)、[仓库选址](../examples/facility.json) | 64 个变量，128 条显式约束，512 个节点，合计 20,000 次 LP 枢轴 |
| 凸二次规划 · [资源分配](../examples/quadratic.json) | 8 个变量，KKT 路径最多 64 条规范化不等式（含变量界），10,000 个活跃集 |
| 有界多项式 · [非凸双阱](../examples/nonconvex.json)、[整数二次](../examples/integer-quadratic.json) | 8 个变量，64 条约束，总次数 8，每式 128 项、合计 1,024 项，2,047 个节点，深度 48，绝对误差目标 `1/1000` |
| [背包](../examples/knapsack.json)、[指派](../examples/assignment.json) | 64 个物品，指派最大 8 × 8 |
| 旅行商 · [四城](../examples/tsp.json)、[十城](../examples/tour.json) | 2–7 城支持有向完整图，8–150 城支持对称整数距离 |
| 容量受限车辆路径 · [仓库配送](../examples/cvrp.json) | 1 个仓库，1–256 个客户，车辆容量相同，可选车辆数上限和时间窗 |

求解器自动选择算法。带离散变量的二次模型、非凸二次模型，以及未获得 KKT 证书的连续二次模型，都可能进入多项式路径。多项式搜索和核验各限 2,000,000 个计数算术步骤。采用溢出检查的 `i128` 有理数运算有时会先于搜索预算到达上限。维度上限描述能接收的输入规模，实际成功率见[规模评测](scaling/expanded/README.md)。

Release 构建自动使用[从 RSI v1–v23 移植的部分方法](rsi.md#命令行集成)。连续 LP 触及精确算术上限时，求解器可用浮点计算选择候选基，再用有理数重建并核验原始解和对偶证书。整数搜索可修复候选解、尝试局部交换，并在提前停止时复验全局界。查看 `verification.claim`，区分仅证可行、已知误差上限和已证最优。

运行 `oa solve examples/knapsack.json --json --output pack.json`，再运行 `oa verify pack.json --json`。此例自动选用 `exact_knapsack_branch_and_bound`，证明最优目标值为 16。动态规划给出物品组合，本例由检查器核验整棵证明树来确认最优。提前停止时，也可用独立的整数界证明该组合最优。重量或容量为非整数时，会走[通用整数搜索](../crates/solver-mip/README.zh-CN.md)。

### 路线求解与复验

在终端输入 `/demo tour` 或 `/demo cvrp`，审阅模型后输入 `/solve`。也可以在源码仓库根目录运行以下命令，保存路线证书并独立复验。

```sh
optimize-anything solve examples/tour.json --json --output tour.cert.json
optimize-anything verify tour.cert.json --json
optimize-anything solve examples/cvrp.json --json --output cvrp.cert.json
optimize-anything verify cvrp.cert.json --json
```

两个输入的 `kind` 都是 `combinatorial`。十城示例的最短总距离是 **391**，仓库配送示例为 **308**。这两个示例都返回 `exact_integer_optimal`。自定义模型可能只获得 `certified_global_gap`，此时 `absolute_gap` 是最多还能缩短的距离。

- **旅行商**使用 `type: "traveling_salesperson"`。距离矩阵 `distances` 按 `cities` 排列，用字符串表示数字。8–150 城的矩阵必须对称，对角线为零，距离为 0 到 1,000,000,000 的整数。核验器用最小 1 树和分支证据复算下界。
- **车辆路径**使用 `type: "vehicle_routing"`。用 JSON 整数填写 `capacity`、`demands` 和 `distances`。容量为 1 到 1,000,000。需求数组首项是仓库，值为零，其余各项为 0 到容量之间的客户需求。对称距离矩阵按相同顺序排列，对角线为零，距离为 0 到 1,000,000。每个客户恰好访问一次，每条路线的总需求不能超过容量。可选字段有 `customers`（客户名称，仅供显示）、`vehicles`（车辆数上限）、`windows`（每站 `[最早, 最晚]` 开始服务的时间，首项为仓库的最早出发和最晚返回）和 `service`（每站停留时间）。使用时间窗时，距离即行驶时间，所有时间用同一单位。早到可以等待，每辆车至多走一趟。

查看 `result.routes`，复验时查看顶层 `routes`。路线按从零开始的下标列出，首尾均为 0，代表第一座城市或仓库。2–7 城旅行商仍使用整数规划转换，返回决策变量向量。

## 阅读和复验结果

```sh
optimize-anything solve examples/nonconvex.json --json --output nonlinear.cert.json
optimize-anything verify nonlinear.cert.json --json
```

`solve --json` 将完整结果写到标准输出，`--output` 单独保存包含原始模型的已核验证书包。输出路径要与输入文件不同。将这个证书包传给 `verify` 即可复验，无需重新搜索。

脚本应先检查退出码，再看 `verification.accepted` 和 `verification.claim`，之后读取 `result.solution`、`result.objective`、`result.global_bound` 与 `result.absolute_gap`。`verify --json` 的对应字段位于顶层。非零退出码可能表示输入无效、证据被拒或缺失、文件读写失败。正常退出也可能只证明了不可行或找到了可行点。

| 核验通过的结论 | 含义 |
| --- | --- |
| `exact_optimal`、`exact_integer_optimal`、`exact_convex_quadratic_optimal` | 返回点是全局最优解，误差为零。 |
| `certified_global_gap` | 返回点可行，并有已认证的绝对误差界。 |
| `exact_infeasible`、`exact_integer_infeasible` | 证据排除了模型定义域中的所有可行点。 |
| `exact_feasible` | 只证明该点可行，全局界和误差均为 `null`。 |
| 没有核验通过的结论 | 暂时没有证明。仅凭预算用尽无法断定不可行。 |

最小化时，`global_bound ≤ 最优值 ≤ objective`。最大化时不等号反向。绝对误差与目标的单位一致。非凸双阱示例中，即使可以用其他方法证明最优，目标值 `−1` 对应的证书仍可能带有很小的正误差界。请以检查器实际核验的结论为准。

当前仍需信任检查器、JSON 解码、模型转换和共享算术代码。`kernel_formally_verified` 为 `false`。详见[数学保证](optimization-guarantees.md)和[形式化验证进展](formal-verification.md)。

### 稀疏 MPS

下面的示例在仓库根目录运行。求解使用 Python 3.10 及以上、HiGHS 的 Python 接口和 NumPy。复验只依赖同一 CLI、Python 标准库、原始 MPS 与证书。安装目录可自行选择，`OA_MPS_PYTHON` 指向其中的 Python 解释器。

```sh
python3 -m venv artifacts/rsi/advance/env
export OA_MPS_PYTHON="$PWD/artifacts/rsi/advance/env/bin/python3"
"$OA_MPS_PYTHON" -m pip install highspy==1.10.0 numpy==2.2.6
cargo build --locked --release -p optimize-cli --bin optimize-anything
target/release/optimize-anything solve docs/rsi-v56/cover.mps --json --output proof56.json
target/release/optimize-anything verify proof56.json --model docs/rsi-v56/cover.mps --json
```

示例的最优值和可证下界均为 3。默认求解器会自动识别不超过 128 行的纯二元精确覆盖。MPS 最多 64 MiB、393,216 列、393,216 条约束、2,400,000 个约束非零元。证书最多 24 MiB。详见[精确覆盖算法与全量结果](rsi-v56/README.zh-CN.md)和[新版输入范围](rsi-v61/README.zh-CN.md)。

也可以试一份带相容性要求的匹配模型。每件物品和每个位置都必须恰好选一次。最优值和独立复验的下界均为 4，运行记录中的 `supported_matching` 表示启用了匹配支持传播。

```sh
target/release/optimize-anything solve docs/rsi-v57/ring.mps --rsi-trace --json --output artifacts/proof57.json
target/release/optimize-anything verify artifacts/proof57.json --model docs/rsi-v57/ring.mps --json
```

## 常见问题

| 现象 | 检查方法 |
| --- | --- |
| 提示 `command not found` | 用 `command -v optimize-anything` 检查路径，核对安装目录和 `PATH`。也可在仓库根目录运行首次构建的程序。 |
| 只能使用本地引导 | 检查启动前是否已设置 `OA_AGENT` 或三个 HTTP 变量。确认选定的 CLI 已安装并登录。 |
| 旧模型无法求解 | 回答待澄清的问题，重试已取消的请求，或撤回尚未完成的修改。恢复会话后需再次 `/solve`。 |
| `verify` 拒绝文件 | 使用 `--output` 或 `/export` 保存的证书包。检查是否误传了会话文件或整个标准输出结果。 |
| 维度在限制内仍然失败 | 检查文件大小、数字格式和变量界。触及时间或算术上限时查看停止原因，只保留已通过核验的结论。 |

## 开发与测试

在仓库根目录运行 Rust 测试，并构建 Python 冒烟测试使用的命令。以下独立检查器命令使用前面非凸示例导出的证书。

```sh
cargo test --locked --workspace -j1 -- --test-threads=1
cargo build --locked -j1 -p optimize-cli -p solver-checker -p solver-lab --bins
./target/debug/oa-check-all nonlinear.cert.json
python3 tests/cli/terminal_smoke.py
python3 tests/cli/dashboard_smoke.py
python3 tests/cli/voice_smoke.py
python3 tests/cli/optimization_smoke.py
python3 -S tests/cli/rsi_products.py
python3 -S tests/cli/rsi_routes.py
```

语音测试用合成音频和模拟的 Codex 进程。另见 [CI 检查](../.github/workflows/checks.yml)、[求解器实验](rsi.md)及[项目网页部署](deployment.zh-CN.md)。实验候选补丁与安装版求解器分开维护。
