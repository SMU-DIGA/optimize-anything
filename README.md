# Optimize Anything

一个可以实际运行的优化工具原型：在网页中描述或编辑问题，调用自研 Rust 线性规划内核，并用独立检查器核验结果证书。它还演示了“需求收集 → 声明式候选 → 数学检查 → 注册可复用模板”的流程。

v0.2 支持 **最多 64 个变量、128 条显式线性约束**，变量可以是连续、整数或 0/1。连续模型使用自研精确两阶段单纯形，混合整数模型使用自研分支定界；每个变量需要有限上下界。这仍是有明确计算预算的早期实现，尚未覆盖非线性与工业规模优化。完整产品与研发路线见 [solver-plan.html](solver-plan.html)。

工作台提供可编辑的运输分配、生产组合、项目选择和仓库选址实例，可以导入/导出模型 JSON、导出变量解 CSV，并独立复验最优性、不可行性或仅可行性证据。

## 逐步定义问题

不必一次提供完整需求。先在“问题的起点”里描述目标，再点击“生成模型”；信息不足时，助手会列出需要澄清的问题。随后在“继续完善这个问题”里直接回答，或提出修改，例如“预算改成 10 万”“甲至少生产 2 吨”。也可以点“语音补充”，校对识别草稿后再提交。

每轮会携带此前的描述、追问和当前实际模型，包含已经手工修改的系数。成功后展示逐项模型差异，重新确认后才能求解；仍需澄清或请求失败时，保留原模型并阻止把它当作新问题的答案。失败的输入可直接重试，旧版本可连同对应描述与讨论恢复。页面保留最近 20 个模型版本，刷新后讨论与版本不保留；需要长期保存时请导出模型 JSON。

修改“问题的起点”会在下次提交时开始新的定义；增量修改请使用下方补充框。恢复版本后可从该版本继续讨论。未应用的 JSON 草稿须先应用或放弃，避免迭代时遗漏手工编辑。

**多轮自然语言修改需要配置真实 Codex / Claude CLI 或 OpenAI 兼容提供方。** 静态 WASM 演示与未配置提供方的本机服务会明确说明此限制，仍可编辑数学模型和求解。LLM 对需求的解释仍需人工确认，数学证书不证明自然语言与模型之间的语义等价。

浏览器多轮交互回归使用模拟建模响应，不冒充真实 LLM 测试：

```sh
OA_TEST_URL=http://127.0.0.1:8787 python3 tests/refinement_smoke.py
```

## 语音描述问题

问题输入框下方有“语音输入”。选择普通话或英语，点击后允许浏览器使用麦克风；说完点击“停止识别”。文字先保留为独立草稿，结束后可以修改，确认数字、单位和约束方向，再点“替换问题”或“追加到问题”。最后点击“生成模型”，审阅模型后求解。语音不会自动发送到建模接口，也不会直接覆盖现有问题；应用草稿后，旧模型的确认状态会被清除。

语音使用浏览器的 [SpeechRecognition 服务](https://developer.mozilla.org/en-US/docs/Web/API/SpeechRecognition)，需要 HTTPS 或本机 localhost。部分浏览器可能联网处理音频，本应用不录制或保存音频，不能保证离线识别。浏览器不支持或权限被拒绝时会给出说明，仍可使用系统键盘听写或手工输入。单次最长两分钟，不自动重启；切换页面或隐藏标签页会停止收音并保留已有草稿。自然语言建模仍需要下文配置的真实提供方；无提供方时保持受限模板模式。描述修改后，要先生成新模型或明确导入／应用对应的模型 JSON，才可再次求解，避免误用旧模型。

语音交互回归测试使用模拟浏览器识别事件，覆盖状态、文字合并和权限错误，**不代表已经验证真实麦克风或识别服务的转写准确率**：

```sh
OA_TEST_URL=http://127.0.0.1:8787 python3 tests/voice_smoke.py
```

## 先运行一个例子

### 浏览器入口：使用者无需安装求解器

静态网页位于 [`prototype/dist/`](prototype/dist/)。它通过 Web Worker 运行真实 Rust/WebAssembly 求解和证书检查；没有连接原生服务时，自然语言入口使用明确标注的受限模板。

私有演示入口：[Optimize Anything](https://optimize-anything-prototype-1125.smu-diga-8356.chatgpt.site)。此入口运行浏览器个人演示，真实 CLI 接入使用下面的本机服务。

浏览器使用者只需要访问部署该目录的 HTTP(S) 地址，不需要安装求解器或配置 API Key。托管入口可能需要所属账户登录。仓库已包含构建好的 `core.wasm`，开发者可直接用下面的 Python 静态服务预览；修改 Rust 后才需要重新编译：

```sh
rustup target add wasm32-unknown-unknown
./scripts/build-web.sh
python3 -m http.server 8788 --bind 127.0.0.1 --directory prototype/dist
```

打开 <http://127.0.0.1:8788>，点击“求解并核验”。默认 12 变量运输例子的目标值应为 **140**；生产组合的精确目标为 **15095/11**，12 项目 0/1 选择为 **70**，28 变量仓库选址与配送为 **160**。这些值用于验收，页面实际执行 Rust 求解后才显示结果。修改限制后可以重新确认、求解和导出证据。

`build-web.sh` 会把编译得到的内核复制到 `prototype/dist/core.wasm`。部署时应包含整个 `prototype/dist`；请通过 HTTP(S) 访问，直接双击 `index.html` 的 `file://` 方式不在支持范围内。

### 本机服务：共享需求与真实 LLM 接入

需要已安装的 Rust 工具链和 Cargo。首次编译需要下载依赖；依赖齐备后可离线编译。

```sh
./scripts/start.sh
```

打开 <http://127.0.0.1:8787>。该脚本在仓库根目录以 release 模式编译并启动 `prototype-server`，网页会自动采用原生 Rust API。启动本机服务不要求先构建 WASM。默认未配置 LLM 时，建模走受限模板；原生求解和独立证书检查依然可用。

服务默认仅监听 `127.0.0.1:8787`。可以通过 `PROTOTYPE_ADDR` 改变监听地址，通过 `PROTOTYPE_ROOT` 指定仓库根目录。该原型没有完整的账号、权限和生产运维能力；当前“共享”指连接同一个本机服务的浏览器，不表示已经发布到公共互联网。

## 配置真实建模提供方

可选择已登录的 Codex CLI、Claude CLI，或者支持 Chat Completions 的 OpenAI 兼容服务。每种方式都只生成模型或声明式候选；数值求解由 Rust 完成。模型必须经过用户审阅，LLM 输出不会直接成为已核验的结果。

### Codex CLI 或 Claude CLI

先独立安装所选 CLI，完成其登录，并确认 `codex` 或 `claude` 能从当前终端运行。然后选择一种方式启动：

```sh
OA_AGENT=codex ./scripts/start.sh
```

```sh
OA_AGENT=claude ./scripts/start.sh
```

服务调用真实 CLI，要求返回结构化 JSON；不会把生成的 Rust、JavaScript 或 shell 代码作为产品能力执行。Codex 适配器使用只读 sandbox 和临时会话；Claude 适配器关闭工具并使用 JSON schema。

可选环境变量：

| 变量 | 用途 |
| --- | --- |
| `OA_AGENT_MODEL` | 传给所选 CLI 的模型名称；省略则使用 CLI 默认模型。 |
| `OA_AGENT_TIMEOUT_SECONDS` | 单次 CLI 超时，默认 180 秒，允许 5–600 秒。 |
| `OA_AGENT_RUNS_DIR` | 临时调用目录的父目录；默认使用系统临时目录。 |
| `OA_KEEP_AGENT_RUNS=1` | 保留请求和响应文件以便调试；默认调用结束后删除。 |

若同时配置了有效的 `OA_AGENT` 和 HTTP 提供方，CLI 优先。CLI 未安装、未登录、超时或返回错误时会报告失败，不冒充成功调用 LLM。

### OpenAI 兼容 HTTP 服务

取消 CLI 选择，并在启动进程的环境中设置这三个变量：

```sh
unset OA_AGENT
export LLM_BASE_URL='https://api.openai.com/v1'
export LLM_MODEL='你的兼容模型名称'
export LLM_API_KEY='替换为自己的密钥'
./scripts/start.sh
```

服务向 `LLM_BASE_URL/chat/completions` 发请求，使用 JSON object 响应格式。提供方及模型需要兼容当前请求参数；仅配置了 URL、模型名和密钥不代表连接已经验证。远程地址要求 HTTPS，本机地址可用 HTTP。
请求使用提供方默认的采样设置与输出预算，不固定 `temperature` 或 `max_tokens`；模型对这些参数的支持存在差异，见 [OpenAI Chat Completions 参数文档](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create)。

**项目不会自动读取 `.env` 文件**；上述值必须是启动服务时实际存在的环境变量。密钥由服务端持有，不嵌入静态页面。修改环境变量后需要重启服务。

没有配置真实提供方时，受限产量模板可识别六个明确字段，例如：

```text
甲利润=3；乙利润=2；总产量=4；甲工时=2；乙工时=1；总工时=5。
```

此路径没有调用 LLM，也不能理解任意自然语言。其他问题可以通过表单或高级 JSON 编辑器建模；缺失参数和不支持的模型会返回说明。

## “能力演进”当前做到什么

当前只开放 `target_balance` 声明式模板：两个非负连续产量之和固定，最小化它们与两个目标值的**总绝对偏差**。它被确定性地转换成 4 个变量的 LP；生成器可以提供标题、说明和受限示例参数，不能修改转换规则、求解器、checker 或发布门槛。

| 运行模式 | 触发与候选来源 | 发布范围 |
| --- | --- | --- |
| 静态 Rust/WASM | 1 个浏览器 ID 即可自动运行内置配方与检查；没有调用 LLM。 | 当前浏览器的个人演示；保存在该浏览器。 |
| 本机服务，已配置真实提供方 | 2 个不同浏览器 ID 支持后，自动调用提供方生成声明式候选，再执行固定检查。 | 通过后注册到同一个本机服务，连接它的浏览器均可使用。 |
| 本机服务，未配置真实提供方 | 同样需要 2 个浏览器 ID；达到门槛后可手动运行内置模板演示。 | 同一个本机服务；明确标注 `builtin_recipe`。 |

浏览器 ID 用于演示去重，不等于经过验证的独立真人；同一 ID 重复支持不会加票。不支持的需求会保留为能力缺口，不会被自动替换成目标平衡模板。

发布前会检查候选协议和参数范围，对示例及固定测试案例运行 Rust 求解、独立证书核验和已知最优值检查。通过后可在能力库点击“使用这个能力”，再修改参数并求解。这验证了一个受限的可复用模板流程，**没有实现任意新算法的自动研发、任意代码部署或公共发布**。

本机需求与能力保存在 `.local/prototype-state.json`；静态模式保存在浏览器本地存储。个人模型、导出的证书包和共享需求是不同对象；提交需求时不要把私人业务数据当成公共描述。

## 数学范围与保证

- 支持 `max` / `min`、线性目标、`le` / `ge` / `eq` 约束及有限变量上下界；`kind` 为 `continuous`、`integer` 或 `binary`，旧模型省略时默认连续。
- 系数和界用字符串表示，支持整数、有限十进制和整数分数，例如 `"0.1"`、`"2/3"`。不支持科学计数法、无穷大或非线性表达式。0/1 变量的显式边界必须在 `[0,1]` 内。
- 连续内核使用两阶段单纯形和 Bland 规则；整数层对连续松弛进行分支定界，整数要求不会被静默丢弃。求解运行时不依赖第三方 solver、Python 或 SciPy。
- 有理数算术采用约分和 checked `i128`。任何所需中间运算超出范围会返回 `arithmetic_limit`，不会偷偷使用浮点数近似后继续认证。
- LP checker 重算原始可行性、对偶可行性及目标相等；MIP checker 另外核验整数可行解、完整分支覆盖及每个叶节点的精确界或矛盾证书。通过最优性检查表示证据支持**包内模型的精确全局最优性**，不表示自然语言与业务现实已被证明一致。
- 无解需要 Farkas 矛盾证书，整数无解需要完整树覆盖。`optimal_candidate` / `infeasible_candidate` 仍需 checker 接受；搜索未完成不得解释为已证明最优或无解。

默认 LP 预算为 10000 次枢轴迭代；MIP 为 512 个节点、总计 20000 次 LP 枢轴。HTTP 或 WASM 的求解请求可传 `options: {"node_limit":512,"iteration_limit":20000}`；MIP 上限分别为 4095 和 100000。达到预算后，有可行方案时只返回 `exact_feasible` 证据，没有完整最优性证明。浏览器计算另有 120 秒等待上限。模型规模上限是输入预算，不能保证每个该规模实例都能在预算内求完。

**精确证书核验不等于检查器实现已经形式化证明。** 当前所有核验报告均明确返回 `kernel_formally_verified: false`。checker 不调用单纯形或分支搜索，但与核心共享解析、模型规范化和有理算术；这些代码属于当前可信计算基。

证书版本、规范化约束顺序、最小化转换和边界条件详见 [solver-core 说明](crates/solver-core/README.md)。

## 导出与独立核验

在求解结果中点击“导出模型与证据”，得到包含 `schema_version`、`model` 和一种证据的 JSON。旧版 v1 LP 证书仍可复验；v2 支持 MIP 证明树、不可行证据或仅可行方案，检查报告用 `claim` 区分。可以在网页“核验证书”入口导入，也可以用单独的 Rust 命令检查：

```sh
cargo run --locked -p solver-checker --bin oa-check -- optimization-certificate.json
```

从标准输入读取：

```sh
cargo run --locked -p solver-checker --bin oa-check -- - < optimization-certificate.json
```

`oa-check` 接受时退出码为 0；拒绝、输入错误或不支持的版本均退出 1。退出 0 表示报告中的 `claim` 成立；`exact_feasible` 不等于最优。CLI、WASM/API 输入上限 8 MiB；网页证据文件上限 7 MiB、模型文件上限 512 KiB。核验针对包内模型，调用者仍应确认它就是自己想解决的问题。

## 开发与验证

运行 Rust 测试；`--offline` 需要依赖已经在本机缓存中：

```sh
cargo test --workspace --offline
```

构建浏览器内核：

```sh
./scripts/build-web.sh
```

安装了 Python Playwright 及其 Chromium 后，先按前述方式单独启动静态服务，再运行真实 UI 测试：

```sh
OA_TEST_URL=http://127.0.0.1:8788 \
OA_SCREENSHOT_DIR=/tmp/oa-static-smoke \
python3 tests/browser_smoke.py
```

也可以对已启动的原生服务运行：

```sh
OA_TEST_URL=http://127.0.0.1:8787 \
OA_SCREENSHOT_DIR=/tmp/oa-native-smoke \
python3 tests/browser_smoke.py
```

脚本不启动服务器、不模拟求解 API。它验证业务实例、修改后重算、模型导入导出、变量 CSV、LP/MIP 证据导出重验和篡改拒绝；静态模式另测模板自动发布、支持去重和不支持需求。它检查 1440、390、320 像素布局及未捕获 JavaScript 错误，保存截图和 Playwright trace。

另有独立数值对照测试，开发测试环境需要 NumPy/SciPy。它使用 [SciPy/HiGHS](https://docs.scipy.org/doc/scipy/reference/generated/scipy.optimize.milp.html) 作为测试参照，并用精确分数重算返回解的约束、调用独立证书核验。HiGHS 的浮点数值对照本身不构成形式化保证：

```sh
OA_TEST_URL=http://127.0.0.1:8787 python3 tests/solver_integration.py
```

当前验证记录：

| 项目 | 已知状态 |
| --- | --- |
| 全 workspace | 54 项 Rust 测试通过；其中随机对照还覆盖 180 个小 LP 与 24 个二元穷举案例。 |
| 精确 LP 内核 | 21 项测试通过；包含 180 个固定种子小 LP 的独立顶点对照、64 变量运输、128 约束、退化循环、负界、分数、Farkas 与迭代预算。 |
| 独立求解对照 | 64 变量运输、28 变量混合选址、16 个随机 LP、16 个随机 MILP、4 个不可行案例与 HiGHS 一致，证据逐个独立复验。 |
| Codex CLI | v0.2 真实中文项目选择需求产生 binary 模型，Rust 求得 21，整数最优性核验通过；原有需求触发模板发布链路保留。 |
| Claude CLI | 当前环境未安装，未做真实提供方调用验证。 |
| OpenAI 兼容 HTTP 提供方 | 本机 HTTP mock 实测请求传输、建模、求解与核验通过；没有可用密钥，未做真实远程调用验证。 |
| 证明边界 | 回归覆盖整数证明树篡改、分支遗漏、整数性、计算预算停止、取消请求、持久化失败后恢复与重试。 |
| 浏览器 | 静态 WASM 与原生服务两模式端到端通过；1440 / 390 / 320px 无页面横向溢出，无未捕获 JavaScript 错误。静态模式的模板发布、去重、不支持需求也通过。 |

## 代码结构与 API

```text
crates/
  solver-core/        精确有理数、Model 协议、两阶段单纯形
  solver-mip/         有限预算整数分支定界、完整证明树生成
  solver-checker/     独立 LP/MIP/不可行证据核验与 oa-check CLI
  prototype-api/      原生/WASM 共用边界、受限模板、发布检查
  prototype-server/   HTTP 服务、真实提供方接入、需求与能力存储
  prototype-wasm/     浏览器 WASM JSON ABI
prototype/dist/      网页、Web Worker、运行时选择、构建后的 core.wasm
scripts/             本机启动与 WASM 构建脚本
tests/browser_smoke.py
solver-plan.html     长期产品与研发计划
```

本机服务提供以下 JSON 接口；完整字段以源码中的 schema 为准：

| 接口 | 用途 |
| --- | --- |
| `GET /api/health` | 当前运行模式、提供方与能力限制。 |
| `POST /api/model` | `{ "text": "…" }`，生成待审阅模型或澄清问题。 |
| `POST /api/solve` | `{ "model": …, "options": {"node_limit":512,"iteration_limit":20000} }`，options 可省略；自动路由 LP/MIP 并返回核验及证据包。 |
| `POST /api/verify` | `{ "bundle": … }`，独立核验证书包。 |
| `GET /api/requests`、`POST /api/requests` | 列出需求；提交 `{ "text": "…", "visitor_id": "…" }`。 |
| `POST /api/requests/{id}/support` | 按 `visitor_id` 记录支持。 |
| `POST /api/requests/{id}/evolve` | 运行受限候选生成与发布检查。 |
| `GET /api/capabilities` | 列出同一本机服务已注册的模板。 |
