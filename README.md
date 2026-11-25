# Optimize Anything

一个可以实际运行的优化工具原型：在网页中描述或编辑问题，调用自研 Rust 线性规划内核，并用独立检查器核验结果证书。它还演示了“需求收集 → 声明式候选 → 数学检查 → 注册可复用模板”的流程。

目前支持 **1–4 个连续变量、最多 12 条显式线性约束、每个变量都有有限上下界的 LP**。这是小规模参考实现，尚不是 BARON、Knitro 或 CPLEX 的替代品。完整产品与研发路线见 [solver-plan.html](solver-plan.html)。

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

打开 <http://127.0.0.1:8788>，点击“求解并核验”。默认产量例子的目标值应为 **9**，结果应显示精确证书核验通过。修改限制后可以重新确认、求解和导出证书。

`build-web.sh` 会把编译得到的内核复制到 `prototype/dist/core.wasm`。部署时应包含整个 `prototype/dist`；请通过 HTTP(S) 访问，直接双击 `index.html` 的 `file://` 方式不在支持范围内。

### 本机服务：共享需求与真实 LLM 接入

需要已安装的 Rust 工具链和 Cargo。首次编译需要下载依赖；依赖齐备后可离线编译。

```sh
./scripts/start.sh
```

打开 <http://127.0.0.1:8787>。该脚本在仓库根目录编译并启动 `prototype-server`，网页会自动采用原生 Rust API。启动本机服务不要求先构建 WASM。默认未配置 LLM 时，建模走受限模板；原生求解和独立证书检查依然可用。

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

- 支持 `max` / `min`、线性目标、`le` / `ge` / `eq` 约束及有限变量上下界；变量为连续量。
- 系数和界用字符串表示，支持整数、有限十进制和整数分数，例如 `"0.1"`、`"2/3"`。不支持科学计数法、无穷大、整数决策或非线性表达式。
- 自研核心枚举活跃约束集合，用精确高斯消元产生候选。它是小规模参考算法，不是面向大规模模型的单纯形或内点法实现。
- 有理数算术采用约分和 checked `i128`。任何所需中间运算超出范围会返回 `arithmetic_limit`，不会偷偷使用浮点数近似后继续认证。
- 独立 checker 重算原始可行性、对偶可行性及目标相等。通过表示证书支持**包内形式模型的精确最优性**；不表示自然语言与业务现实已经被证明一致。
- `optimal_candidate` 仍需 checker 接受。`no_feasible_vertex` 不带不可行性证书，不能解释为“已认证无解”。

**精确证书核验不等于检查器实现已经形式化证明。** 当前所有核验报告均明确返回 `kernel_formally_verified: false`。checker 不调用求解搜索或高斯消元，但与核心共享解析、模型规范化和有理算术；这些代码属于当前可信计算基。

证书版本、规范化约束顺序、最小化转换和边界条件详见 [solver-core 说明](crates/solver-core/README.md)。

## 导出与独立核验

在求解结果中点击“导出模型与证书”，得到包含 `schema_version`、`model` 和 `certificate` 的 JSON。可以在网页“核验证书”入口导入，也可以用单独的 Rust 命令检查：

```sh
cargo run --locked -p solver-checker --bin oa-check -- optimization-certificate.json
```

从标准输入读取：

```sh
cargo run --locked -p solver-checker --bin oa-check -- - < optimization-certificate.json
```

`oa-check` 接受时退出码为 0；拒绝、输入错误或不支持的版本均退出 1。CLI 的证书包大小上限为 1 MiB；网页/WASM/API 的实际输入预算还受各入口限制。核验针对包内模型，调用者仍应确认它就是自己想解决的问题。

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

脚本不启动服务器、不模拟求解 API。它验证真实求解、修改后重算、分数最小化、证书导出重验和篡改拒绝；静态模式另测模板自动发布、支持去重和不支持需求。它检查 1440、390、320 像素布局及未捕获 JavaScript 错误，保存截图和 Playwright trace。

当前验证记录：

| 项目 | 已知状态 |
| --- | --- |
| Rust 核心、checker 与 `oa-check` | 21 项测试已通过，覆盖退化、分数、最小化、溢出、证书篡改与 CLI 退出码。 |
| Codex CLI | 真实本机服务端到端通过：中文建模、Rust 最优值 9、证书复验；2 个测试浏览器 ID 自动触发候选、通过门禁并注册共享能力，载入后再次求解核验成功。 |
| Claude CLI | 当前环境未安装，未做真实提供方调用验证。 |
| OpenAI 兼容 HTTP 提供方 | 本机 HTTP mock 实测请求传输、建模、求解与核验通过；没有可用密钥，未做真实远程调用验证。 |
| 全 workspace | 35 项 Rust 测试通过，含取消请求、持久化失败后恢复与重试。 |
| 浏览器 | 静态 WASM 与原生服务两模式端到端通过；1440 / 390 / 320px 无页面横向溢出，无未捕获 JavaScript 错误。静态模式的模板发布、去重、不支持需求也通过。 |

## 代码结构与 API

```text
crates/
  solver-core/        精确有理数、Model 协议、自研 LP 搜索
  solver-checker/     独立证书核验库和 oa-check CLI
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
| `POST /api/solve` | `{ "model": … }`，求解并返回核验结果与证书包。 |
| `POST /api/verify` | `{ "bundle": … }`，独立核验证书包。 |
| `GET /api/requests`、`POST /api/requests` | 列出需求；提交 `{ "text": "…", "visitor_id": "…" }`。 |
| `POST /api/requests/{id}/support` | 按 `visitor_id` 记录支持。 |
| `POST /api/requests/{id}/evolve` | 运行受限候选生成与发布检查。 |
| `GET /api/capabilities` | 列出同一本机服务已注册的模板。 |
