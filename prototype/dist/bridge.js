// One UI, two honest execution modes: shared native service or browser-local Rust/WASM.
let environment;
let worker;
let nextId = 1;
const pending = new Map();
const LOCAL_STATE = 'oa.prototype.state.v1';
const VISITOR = 'oa.prototype.visitor.v1';
let volatileState = { requests: [], capabilities: [] };
let volatileVisitor;

function visitorId() {
  try {
    let id = localStorage.getItem(VISITOR);
    if (!id) { id = crypto.randomUUID(); localStorage.setItem(VISITOR, id); }
    return id;
  } catch {
    return volatileVisitor ||= crypto.randomUUID();
  }
}

async function http(path, body, timeout = 240000) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeout);
  try {
    const response = await fetch(path, {
      method: body === undefined ? 'GET' : 'POST',
      headers: body === undefined ? { Accept: 'application/json' } : { 'Content-Type': 'application/json', Accept: 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
      signal: controller.signal,
      credentials: 'same-origin',
    });
    if (!response.headers.get('content-type')?.includes('application/json')) throw new Error('此地址未运行本地 API 服务。');
    const value = await response.json();
    if (!response.ok || value.error) throw new Error(value.error || value.message || `请求失败 (${response.status})`);
    return value;
  } catch (error) {
    if (error.name === 'AbortError') throw new Error('请求超时。没有将未通过验证的候选标为已发布。');
    throw error;
  } finally { clearTimeout(timer); }
}

async function health() {
  if (!environment) {
    environment = (async () => {
      try {
        const result = await http('/api/health', undefined, 1800);
        if (result.ok !== true) throw new Error('Invalid health response');
        return { ...result, runtime: 'native_rust', engine: 'Rust 原生服务', transport: 'server' };
      } catch {
        await invoke({ action: 'parse', text: '甲利润=3；乙利润=2；总产量=4；甲工时=2；乙工时=1；总工时=5' });
        return {
          ok: true, runtime: 'rust_wasm', engine: 'Rust · WebAssembly', transport: 'wasm',
          mode: 'template', provider: 'template', evolution_mode: 'builtin_recipe', llm_configured: false,
          scope: 'browser_local_demo', kernel_formally_verified: false,
          solver_version: '0.2.0',
          limits: { max_variables: 64, max_constraints: 128, mip_node_limit: 512 },
          solvers: [{ id: 'exact_simplex', name: '精确两阶段单纯形', problems: ['lp'] }, { id: 'exact_branch_and_bound', name: '精确分支定界', problems: ['milp', 'binary'] }],
          message: '浏览器内真实 Rust 求解与精确核验；自然语言为受限模板，未调用 LLM。需求和演进只保存在当前浏览器，单人门槛仅用于演示。真实 Codex / Claude / API 和共享能力请启动本地服务。',
        };
      }
    })().catch(error => { environment = undefined; throw error; });
  }
  return environment;
}

function resetWorker(error) {
  worker?.terminate(); worker = undefined;
  for (const job of pending.values()) { clearTimeout(job.timer); job.reject(error); }
  pending.clear();
}

function invoke(request) {
  if (!worker) {
    worker = new Worker(new URL('./engine-worker.js', import.meta.url), { type: 'module' });
    worker.onmessage = ({ data }) => {
      const job = pending.get(data.id);
      if (!job) return;
      clearTimeout(job.timer); pending.delete(data.id);
      data.error ? job.reject(new Error(data.error)) : job.resolve(data.result);
    };
    worker.onerror = () => resetWorker(new Error('Rust 引擎未能完成运行。可重新加载后重试。'));
  }
  return new Promise((resolve, reject) => {
    const id = nextId++;
    const timer = setTimeout(() => resetWorker(new Error('计算超过 120 秒，已停止。可缩小模型后重试；此任务未返回已核验结果。')), 120000);
    pending.set(id, { resolve, reject, timer });
    worker.postMessage({ id, request });
  });
}

function readState() {
  try {
    const state = JSON.parse(localStorage.getItem(LOCAL_STATE) || 'null');
    if (state && Array.isArray(state.requests) && Array.isArray(state.capabilities)) return state;
  } catch { /* Private browsing can disable persistent storage. */ }
  return volatileState;
}

function saveState(state) {
  volatileState = state;
  try { localStorage.setItem(LOCAL_STATE, JSON.stringify(state)); } catch { /* Session memory still works. */ }
}

const identityNotice = '当前浏览器个人演示：1 位浏览器访客即可试验固定模板。此计数不是独立真人验证，能力不会发布给其他用户；本地服务提供共享版本。';
function requestResponse(request) { return { request, threshold: 1, identity_notice: identityNotice }; }
function classify(text) {
  if (/整数|二进制|非线性|二次|平方|integer|binary|nonlinear|quadratic|执行代码/i.test(text)) return 'unsupported';
  const targetRequest = /target_balance|绝对偏差|absolute deviation/i.test(text)
    || (/目标/.test(text) && /接近|偏差|差距|平衡/.test(text))
    || (/target/i.test(text) && /deviation|balance|close/i.test(text));
  return targetRequest ? 'target_balance' : 'unsupported';
}

async function localEvolve(id) {
  let state = readState();
  let request = state.requests.find(item => item.id === id);
  if (!request) throw new Error('需求不存在。');
  if (request.kind !== 'target_balance') throw new Error('当前演进门禁只开放“最小总绝对偏差”模板；其他需求保留为待研究，不会被强行改成这一模板。');
  const previous = state.capabilities.find(item => item.id === 'target_balance');
  if (previous) return { ...requestResponse(request), capability: previous };
  if (request.status === 'evolving') throw new Error('这个候选正在验证，请稍候。');
  request.status = 'evolving'; request.message = '正在执行固定模板的 Rust 验收门禁；未调用 LLM。'; saveState(state);
  try {
    const result = await invoke({ action: 'validate_capability', spec: {
      kind: 'target_balance', title: '让产量贴近目标',
      description: '在总产量固定时，最小化甲乙产品产量与目标之间的总绝对偏差。当前是预置配方演示，不是 LLM 代码生成。',
      example: { target_a: 3, target_b: 2, total: 4 },
    } });
    state = readState(); request = state.requests.find(item => item.id === id);
    const capability = {
      id: 'target_balance', ...result.spec, model: result.model, evidence: result.evidence,
      source: 'builtin_recipe', generation_provider: 'template', version: 1, status: 'published',
      scope: 'browser_local_demo', published_at: Date.now(), request_id: id,
    };
    if (!state.capabilities.some(item => item.id === capability.id)) state.capabilities.push(capability);
    request.status = 'published'; request.source = 'builtin_recipe'; request.capability_id = capability.id;
    request.message = '固定配方通过精确证书与已知最优值检查，已在此浏览器激活；未进行 LLM 研发或公共发布。';
    saveState(state);
    return { ...requestResponse(request), capability };
  } catch (error) {
    state = readState(); request = state.requests.find(item => item.id === id);
    if (request) { request.status = 'blocked'; request.message = error.message; saveState(state); }
    throw error;
  }
}

export const api = {
  health,
  async model(text, context) {
    const payload = context === undefined ? { text } : { text, context };
    if ((await health()).transport === 'server') return http('/api/model', payload);
    if (context !== undefined) {
      return {
        mode: 'template', model: null,
        questions: ['浏览器受限模板不能结合历史修改模型。请连接已配置 Codex、Claude 或兼容 API 的本地服务后继续；也可以直接编辑当前模型或导入模型 JSON。'],
        message: '本轮没有生成替代模型，也没有更改当前模型；没有把历史需求重新拼成模板来假装完成修改。',
      };
    }
    return invoke({ action: 'parse', text });
  },
  async solve(model, options) {
    return (await health()).transport === 'server' ? http('/api/solve', { model, options }, 120000) : invoke({ action: 'solve', model, options });
  },
  async verify(bundle) {
    return (await health()).transport === 'server' ? http('/api/verify', { bundle }, 120000) : invoke({ action: 'verify', bundle });
  },
  async requests() {
    return (await health()).transport === 'server' ? http('/api/requests') : { requests: readState().requests, threshold: 1, identity_notice: identityNotice };
  },
  async request(text) {
    if ((await health()).transport === 'server') return http('/api/requests', { text, visitor_id: visitorId() });
    text = text.trim();
    if (!text || text.length > 1200) throw new Error('请输入 1–1200 个字符的需求。');
    const state = readState();
    const kind = classify(text);
    const existing = state.requests.find(item => kind === 'target_balance' ? item.kind === kind : item.text === text);
    if (existing) return requestResponse(existing);
    if (state.requests.length >= 30) throw new Error('此浏览器演示最多保存 30 条需求。');
    const request = {
      id: crypto.randomUUID(), text, kind, support_count: 1, supporters: [visitorId()],
      status: kind === 'target_balance' ? 'ready' : 'collecting', created_at: Date.now(),
      message: kind === 'target_balance' ? '已达到单人演示门槛；可运行预置模板的真实 Rust 门禁。' : '已记录；超出当前自动演进范围，需要新的实现与验证规则。',
    };
    state.requests.unshift(request); saveState(state); return requestResponse(request);
  },
  async support(id) {
    if ((await health()).transport === 'server') return http(`/api/requests/${encodeURIComponent(id)}/support`, { visitor_id: visitorId() });
    const state = readState();
    const request = state.requests.find(item => item.id === id);
    if (!request) throw new Error('需求不存在。');
    const visitor = visitorId();
    if (!request.supporters.includes(visitor)) { request.supporters.push(visitor); request.support_count = request.supporters.length; saveState(state); }
    return requestResponse(request);
  },
  async evolve(id) {
    return (await health()).transport === 'server' ? http(`/api/requests/${encodeURIComponent(id)}/evolve`, {}) : localEvolve(id);
  },
  async capabilities() {
    return (await health()).transport === 'server' ? http('/api/capabilities') : { capabilities: readState().capabilities, scope: 'browser_local_demo' };
  },
};
