# 内部 solver 研发与发布验收

RSI 在这里指一个有反馈的开发循环：提出候选 solver → 测量 → 独立检查证据 → 比较 → 保留实验候选。`tools/rsi/run.py` 已实现这条可运行的循环，可通过 `--agent codex` 启用实际编码 agent，或通过 `--proposer` 接入其他候选生成程序。它不会自动替换产品 solver、checker、证明代码或修改生产分支。

这是开发者与 CI 的内部流程。用户只描述问题，产品按模型自动调度随安装包提供的内置实现；用户不需要选择 solver、运行 RSI、编译候选或管理验收密钥。研发候选通过独立验收后，才进入受控的内置代码发布流程。用户端不读取实验目录中的可执行路径，也不在求解时后台调用编码模型或进行性能实验。

**当前开发状态：Lean / Rust 形式化证明任务已暂停，先完成代码实现。** 默认 RSI 依靠独立 Rust checker，不需要或启动 Lean；`--require-lean` 仅保留为恢复证明任务后显式启用的实验选项。新增 JSON 解析/模型翻译与 Rust 算术证明草稿尚未完成验收，不能把它们计作已证明能力。下文的历史实验记录不代表这些新草稿已通过。

本轮开发中，agent 实际实现了 `oa-solver-lab` 的 Dantzig pivot 候选，与现有 Bland 规则进行比较。内置 `tools/rsi/propose.py` 只负责提出这个已有的策略候选、读取反馈并在候选耗尽后停止；它是确定性的策略搜索示例，**不会调用 LLM**。实际调用 Codex 编辑 Rust 的适配器是 `tools/rsi/agent_propose.py`，需要开发者显式启用。产品的线性内核仍使用 Bland；二次、多项式及组合问题由统一入口自动分派。候选设计与防循环回退见 [solver-core](../crates/solver-core/README.md)。

## 内部研发：运行一次小规模实验

需要 Rust 与 Python 开发工具链，不需要 Lean 或登录 Codex。普通用户安装或运行 agent 不需要运行这些工具。先用一轮、每组 3 个实例检查开发流程：

```sh
cargo build --locked --release -j1 -p solver-lab --bins
python3 tools/rsi/run.py --output artifacts/rsi/my-first-run
```

默认仅一轮、每组 3 个实例、每实例 1 次，适合先检查流程，不能据此判断稳定性能，也不能通过发布门槛。完整语料每组 16 个实例，覆盖 `linear_program`、`mixed_integer_linear`、`convex_quadratic`、`bounded_polynomial`、`combinatorial`；维护者需要完整测量时显式增加 `--cases-per-split 16 --repeats 5`。每次实验使用一个新的输出目录。结果在 `report.json`，保留的候选及可复现命令在 `champion.json`；本机原生可执行文件会被复制到该实验的 `executables/` 目录。

默认检查器为开发包中的 `oa-check-all`，可核验旧 LP/MIP 包及 `schema_version: 3` 的原始问题证据包。旧 `oa-check` 继续服务旧 LP/MIP 协议；它不能用来验收扩展问题。实验参数中的 Bland/Dantzig 只控制 LP 候选，其他问题仍走各自的内置求解路径。

候选命令使用 JSON 参数数组，不通过 shell：

```sh
python3 tools/rsi/run.py \
  --baseline '["/absolute/path/oa-solver-lab", "--rule", "bland"]' \
  --candidate '["/absolute/path/oa-solver-lab", "--rule", "dantzig"]' \
  --checker /absolute/path/oa-check-all \
  --rounds 3 --repeats 7 --timeout 30 \
  --output artifacts/rsi/experiment-002
```

runner 在命令后追加 `solve MODEL.json --json`。可以多次提供 `--candidate`，或使用 `--proposer` 在每轮后提出下一个候选。每次最多 20 轮、每实例最多重复 20 次；solver/proposer 有独立超时，runner 监控其标准输出与错误输出的 8 MiB 上限，并在超时后终止作业进程组。Lean 仅在显式启用时运行，也有独立超时。

## 正确性门槛

runner 不相信候选输出的 `verification.accepted` 或自报的耗时。它检查：

1. 旧证书的 `model` 或扩展证书的 `problem` 与固定输入 JSON 完全一致，包括目标方向、系数、边界、变量类型和约束。
2. 将证据单独传给实验开始时复制的 `oa-check-all` 可执行文件。checker 不调用候选 solver。
3. 结果中的状态、方案与精确目标值必须与已检查证据一致；不能把“可行”显示为“最优”。没有证据的预算停止只记录为 `no_claim`。
4. checker、模型、候选可执行文件/脚本的摘要在运行前后保持不变。异常退出、错误证据、模型变化、结果与证据不一致都会淘汰该候选。

扩展结果中的方案、目标值、全局界与 gap 必须与独立 checker 重算的数值一致。`certified_global_gap` 与精确最优分开记录，不计入精确最优/不可行覆盖率；重复运行的 gap 必须一致，后续候选不得增大 gap 或降为仅可行。取消只表示无结论，不能伪装为最优或不可行。

默认模式的 Rust checker **尚未形式化证明**。重复测试与完整证书检查不能等同于所有输入上的程序正确性证明。证书可以保证哪些结论，取决于 checker 的可信边界；请阅读 [形式化证明说明](formal-verification.md)。

### 可选 Lean 门禁（当前暂停）

以下是恢复形式化证明任务后的显式实验用法，需要单独安装匹配的 Lean 工具链。当前新增证明草稿尚未验收，因此这不是本轮推荐运行的开发命令，也不应作为日常构建或测试的前置条件。

```sh
python3 tools/rsi/run.py --require-lean \
  --cases-per-split 3 --repeats 3 --rounds 1 \
  --output artifacts/rsi/lean-checked-run
```

`--require-lean` 是旧 LP/MIP 证书的实验门禁，不支持新增的二次、多项式或组合证据；遇到扩展包会拒绝候选，不能宣称它们已经获得 Lean 证明。当前五类语料的默认研发流程保持关闭此选项。旧门禁先运行通用定理审计，再要求实际最优性或不可行性证据生成具体定理并通过 Lean kernel。exporter 从新的临时工程重建证明源码，不复用工作区 `.olean`；具体定理只允许标准逻辑基础的依赖。历史实现和边界见形式化证明说明。

该模式保护 exporter、Lean 项目源码与配置、已构建的项目证明模块、选中的 Lean/Lake 可执行文件及生成证明的摘要。候选不能静默修改这些门槛。当前具体模型的连续坐标取有理数，尚未证明向实数域推广；JSON 到规范化模型及证明树的 Python 翻译、Lean 工具链及系统环境仍有各自的可信边界。这不是 Rust 实现或自然语言意图的端到端形式化证明。较大的整数证明树可能达到 Lean 时间或资源上限；未通过的证明会使该候选被拒绝，不能当作数学结论。

如果基线自身没有通过证书或 Lean 检查，实验也会停止，并在 `report.json` 留下 `status: rejected` 和具体拒绝原因；不会生成 `champion.json`。完整实验报告的 `lean_evidence` 同时保存证据摘要、生成文件与具体定理名称。

该模式尚未提供仅可行证据的 Lean 定理，因此 `exact_feasible` 会被拒绝。正常预算停止可记录为 `no_claim`，但不计入已证明覆盖率，`lean_checked` 也保持 `false`；异常退出或进程崩溃不会当作正常预算停止。

## 比较与保留

首先要求**逐实例证据保证不退步**：精确最优/不可行不能退化为近似、仅可行或无结论，最优不能变成不可行；已认证的正 gap 不得增大。更多精确结论、从无结论获得全局界，或缩小已认证 gap 都可形成改进；证据质量相同时，训练集所有实例的中位时间之和须至少改善 5%。自报 pivot 数只供观察，不参与可信评分。

训练过程结束后，只对最终胜者评估 holdout，并与原始基线比较。保证覆盖率不能下降，holdout 总延迟不能超过基线 10%。这些阈值可由 `--min-speedup` / `--max-holdout-slowdown` 显式调整。没有足够改善或 holdout 失败时保留基线，不宣称找到更快的 solver。

时间包含进程启动、模型读取、求解与候选自己的输出处理；独立 checker 与 Lean 证明时间不计入 solver 时间。微小 LP 上进程启动与机器负载可能掩盖 pivot 改善，因此一次实验结果不能视为普遍性能优势。当前训练/holdout 是小规模开发语料，需要加入代表真实工作负载的实例后才能作推广决策。

## 内部发布清单与独立 CI 验收

`tools/rsi/registry.py` 提供两个只读验收输入、写出新文件的命令：`attest` 认证受信 CI 的回归记录，`prepare` 生成内部发布清单。它们不会执行候选、测试、模型调用或 Lean，也不会安装或自动发布程序。

发布门槛固定在代码中，不能由 proposer 的 `accepted` 字段或实验参数放宽：必须是 `completed` 且保留了实际改进候选的报告；候选、原基线、checker、模型及回归日志/测试源码摘要均须一致；训练和留出集各至少 3 个不同数学模型、每实例至少 5 次；重新计算逐实例中位数、证据等级及 gap，再应用 5% 训练改进和最多 10% 留出延迟回退门槛。轻量默认运行不具备发布资格。

支持范围从实际原始问题推导。请求的 family 和 claim 必须在训练与留出两组都有对应证据，不能仅通过 `--family` 添加新能力。后续版本还必须以此前清单中的候选为基线，保留其 family、claim 和所有既有实例保证；checker 摘要及证据等级不能静默降低。更换 checker 需要独立的发布治理流程。

独立 CI 测试阶段需要记录 `solver-core`、`solver-mip`、`solver-quadratic`、`solver-global`、`solver-checker`、`solver-lab`、`prototype-api`、`protocol-regression` 八项套件。`CI_RESULTS.json` 的格式如下；每个套件各有一项，示例仅展示一项的结构，不能直接作为完整验收记录：

```json
{
  "schema_version": 1,
  "report_sha256": "实际 report.json 摘要",
  "candidate": {"binary_sha256": "实际候选摘要", "arguments": ["--rule", "bland"]},
  "checker_sha256": "实际冻结 checker 摘要",
  "suites": [{
    "name": "solver-core",
    "status": "passed",
    "exit_code": 0,
    "passed": 24,
    "failed": 0,
    "command": ["cargo", "test", "--locked", "--offline", "-j1", "-p", "solver-core"],
    "test_sources": {"/absolute/ci/source/tests.rs": "实际测试源码摘要"},
    "log": {"path": "/absolute/ci/logs/solver-core.log", "sha256": "实际日志摘要"}
  }]
}
```

这些数量和摘要必须来自实际 CI 结果，不能复制示例数值。CI 负责确保套件运行在对应候选实现上并使用冻结测试；`attest` 不会把 proposer 的改动说明或它自行生成的测试总结当作独立验收。认证阶段使用单独受控环境中的 HMAC-SHA256 密钥，至少 32 字节，密钥不得提供给候选或编码 agent。HMAC 只认证记录出处和完整性，不证明测试报告内容或程序的数学正确性。

```sh
# 仅维护者/CI；评测与独立回归已完成后执行，不会重新运行它们。
python3 tools/rsi/registry.py attest \
  --report /absolute/experiment/report.json --regressions /absolute/ci/CI_RESULTS.json \
  --key-file /run/secrets/rsi-receipt-key --output /absolute/ci/receipt.json
python3 tools/rsi/registry.py prepare \
  --report /absolute/experiment/report.json --receipt /absolute/ci/receipt.json \
  --key-file /run/secrets/rsi-receipt-key --solver-id builtin-linear-v1 \
  --family linear_program --claim exact_optimal \
  --output /absolute/ci/release-manifest.json
```

已有同一 solver 发布清单时必须由发布流水线传入 `--previous`，校验继承关系；首次登记由维护者控制，不能让候选任意创建新 ID 绕过旧版本约束。输出文件已存在时命令拒绝覆盖。清单记录 `formal_verification: false`、`runtime_dynamic_loading: false`，仅供维护者把通过验收的实现编译进产品 Release；产品不会执行清单里的实验路径。当前没有把任何未通过真实评测的候选自动发布。

### 已完成的真实编码实验（2026-12-12）

经用户授权，本机实际运行了一次 Codex proposer，得到仅修改 `Rational::checked_neg` 的候选：保留已约分的分母，省去重复 GCD，继续使用 checked negation。原有 core/lab 的 24 项测试，以及独立 Rust 对照与 Python Fraction 的 53,600 个边界/随机案例全部通过。

为单独评估这项代码改动，原版和候选都使用 Bland，每实例重复 11 次。13 个训练实例的中位耗时之和为原版 **60.701 ms**、候选 **69.605 ms**；候选未达到 5% 提升门槛，保留原版，未进入候选 holdout 评估，也未修改产品 solver。该结果只描述这次本机实验。

基线的 13 个训练和 13 个 holdout 实例共生成 **26 份**不同的 LP/MIP 证据，全部通过具体 Lean 检查，包含 79 节点的项目投资证明树和 17 节点的设施选址证明树。候选的训练证据与已有证据相同时，按完整摘要复用对应证明。报告和源码改动在本机 `artifacts/rsi/real-codex-001/`，其中 `execution-receipt.json` 汇总实际调用，`evaluation/report.json` 保存测量和证明路径；这些实验产物不纳入源码仓库。

## 启用真正的 Codex 编码循环

需要本机安装并登录 Codex，且上述 Cargo 基线构建已经完成；不需要 Lean。显式运行：

```sh
python3 tools/rsi/run.py --agent codex \
  --cases-per-split 3 --rounds 1 --repeats 1 --output artifacts/rsi/codex-improvement-001
```

先用每组 3 个实例、单轮候选检查流程；需要可靠的性能比较时，再显式增加重复次数与代表性实例。即使使用小语料，编码 agent 的调用、候选测试与编译仍会消耗时间和本机资源。这时每轮确实会调用 `codex exec`，而不只是枚举已有策略。它使用 `workspace-write` sandbox、`--ask-for-approval never`、`--ephemeral` 和 `--skip-git-repo-check`，不连接共享后台会话。`--ignore-user-config` 让该适配器使用默认 Codex 提供方配置；登录凭证仍由本机 Codex 管理，不复制到候选源码中。需要指定模型时可直接通过自定义 proposer 调用适配器的 `--model` 参数。

adapter 为每轮创建 `proposals/round-NNNN/source`，仅复制 Cargo 清单/锁文件、crate 源码/测试和示例；不会复制 `.git`、隐藏配置、密钥文件或原始 `target`。如果上轮 agent 候选真正成为 incumbent，本轮从它经过摘要校验的源码继续修改；未被选中的候选不会成为下一轮基底。

普通 RSI 只能修改三个搜索实现：`solver-core/src/simplex.rs`、`solver-quadratic/src/solver.rs`、`solver-global/src/search.rs`。共享有理数与区间算术、checker、模型定义及原始问题转换始终冻结；修改它们需要单独的 checker 发布治理。其他文件的摘要必须保持一致，删除/新增文件及符号链接会被拒绝；三个允许文件中的预算、计数与取消相关行还有保守文本检查。源码副本包含新增 workspace crate，随后 adapter 运行未修改的相关内核、checker、统一 API 和 lab 测试，再以 `--locked --offline --release` 构建独立候选，交给冻结 checker 和训练/holdout 门槛评估。这些文件审计和测试不等同于对任意代码改动的形式化证明。Codex 与 Cargo 子进程还会清除继承的 Git 工作树覆盖变量，并设置 Git 向上探索边界，避免嵌套源码副本意外识别外层仓库；这仍不是操作系统隔离。上文 `checked_neg` 属于此前单独授权、最终未发布的历史实验，不是当前普通 RSI 的允许改动范围。

每轮保存 `manifest.json`、源码摘要、`diff.patch`、agent 最终说明及构建日志。无代码改动时返回停止信号；越界修改、测试或构建失败时不返回可执行候选。原始产品源码不会被 adapter 改写。默认 Codex 超时 240 秒、每个 Cargo 阶段 120 秒；runner 在 `--agent` 模式给整轮 proposer 最多 600 秒，可用 `--proposer-timeout` 显式缩短。默认运行 `run.py` 不会调用 Codex。

候选编译默认使用 `CARGO_BUILD_JOBS=1`，测试默认使用 `RUST_TEST_THREADS=1`；调用者显式设置的值会保留。Codex/Cargo 日志在写入过程中限制为 8 MiB，超限会停止当前作业。Ctrl-C、TERM 和超时都会触发所拥有子进程组的清理；adapter 清理自己的工具组，不会终止父 runner。直接强制杀死 supervisor，或子进程主动另建会话脱离进程组，仍需要外部进程管理。

## 自定义 proposer 接口

`--agent` 与 `--proposer` 互斥。可以选择内置确定性示例，或自己的 agent adapter：

```sh
python3 tools/rsi/run.py \
  --proposer '["python3", "/absolute/path/tools/rsi/propose.py"]' \
  --rounds 4 --output artifacts/rsi/proposer-run
```

proposer 从 stdin 读取 JSON：轮次、剩余轮数、当前 incumbent 的命令/摘要、训练结果及先前候选反馈。它返回：

```json
{"name":"my-candidate","command":["/absolute/path/to/candidate-solver"]}
```

或者返回 `{"stop":true}`。runner 随后评估该可执行程序并把结果反馈给下一轮。内置 Codex adapter 已实现复制源码、提出改动、审计、测试、编译和返回新程序的流程；自定义 adapter 也必须遵守冻结的 checker/证明门槛。训练反馈不会包含 holdout 结果。

**执行边界：**当前 runner 的工作目录和摘要检查不是操作系统安全沙箱。候选和 proposer 以本地用户身份执行，仍能访问该用户的文件和共享工具链；本地文件中的 holdout 也不是对恶意程序保密的。只运行受信任的候选代码。需要执行不受信任的自动生成代码时，应把构建、候选运行、验证器和 holdout 放在分离的容器/用户/远程任务中；本实现不声称提供这种隔离。

## 回归验证

以下是普通代码回归，不调用 Lean、Verus 或真实 Codex 服务。构建和测试按顺序执行即可；证明脚本不属于当前开发检查清单。

```sh
cargo build --locked -j1 -p optimize-cli -p solver-lab --bins
python3 tests/rsi_process_smoke.py
python3 tests/rsi_protocol_smoke.py
python3 tests/rsi_registry_smoke.py
python3 tests/rsi_smoke.py
python3 tests/rsi_agent_smoke.py
```

测试覆盖：伪造自报验证、真实 checker 拒绝、模型替换、结果与证据不一致、证明缺失、输入变化、崩溃/超时/超限、性能/覆盖率门槛，以及 proposer → 反馈 → 停止 → holdout → 保留的完整流程。

编码 agent 回归使用假的 Codex 与 Cargo 检查调用协议、隔离副本、实际文件变更、构建返回、选中源码继承及拒绝路径；测试不会调用真实模型或消耗账户额度。真实 Codex 登录与在线服务由显式启用该模式的开发者环境提供。
