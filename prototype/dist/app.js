import { api } from './bridge.js';

const $ = (id) => document.getElementById(id);
const clone = (value) => JSON.parse(JSON.stringify(value));
const EXAMPLE_TEXT = '安排甲、乙两种产品的每日产量，让净利润最高。甲利润=3；乙利润=2；总产量=4；甲工时=2；乙工时=1；总工时=5。利润单位：千元/吨，产量单位：吨/天，工时单位：小时/天。产量允许小数，全部可售，两个资源上限都是硬约束。';
const EXAMPLE = {
  name: '每日产量规划', sense: 'max',
  variables: [{ name: '甲产量', lower: '0', upper: '4', unit: '吨/天' }, { name: '乙产量', lower: '0', upper: '4', unit: '吨/天' }],
  objective: ['3', '2'],
  constraints: [{ name: '每日处理量', coefficients: ['1', '1'], relation: 'le', rhs: '4' }, { name: '设备运行时间', coefficients: ['2', '1'], relation: 'le', rhs: '5' }],
  objective_unit: '千元/天',
  assumptions: ['产量允许小数；全部产品可以售出。', '利润为恒定净利润；模型覆盖一天。', '处理量与设备时间都是必须满足的硬限制。', '所有输入数字按精确值理解。']
};
const state = { model: clone(EXAMPLE), health: null, busy: false, bundle: null, lastResult: null, modelVersion: 0, view: 'workspace', requests: [], capabilities: [], threshold: null, evolving: new Set(), autoAttempted: new Set(), poll: null, refreshInFlight: false };
let toastTimer;

function node(tag, text, className) {
  const item = document.createElement(tag);
  if (text !== undefined && text !== null) item.textContent = String(text);
  if (className) item.className = className;
  return item;
}
function badge(text, variant = '') { return node('span', text, `badge ${variant}`.trim()); }
function button(text, className, action) {
  const item = node('button', text, className);
  item.type = 'button';
  item.addEventListener('click', action);
  return item;
}
function errorMessage(error) { return error instanceof Error ? error.message : String(error || '发生未知错误，请重试。'); }
function showNotice(id, text, type = '') {
  const element = $(id); element.textContent = text; element.className = `notice ${type}`.trim(); element.hidden = !text;
}
function toast(text) {
  clearTimeout(toastTimer); $('toast').textContent = text; $('toast').hidden = false;
  toastTimer = setTimeout(() => { $('toast').hidden = true; }, 4200);
}
function localScope(scope) { return scope === 'browser_local_demo' || scope === 'browser_local' || scope === 'local'; }
function setView(view, updateHash = true) {
  const valid = ['workspace', 'evolution', 'verify'].includes(view) ? view : 'workspace';
  state.view = valid;
  for (const name of ['workspace', 'evolution', 'verify']) $(`view-${name}`).hidden = name !== valid;
  for (const item of document.querySelectorAll('[data-view]')) {
    const active = item.dataset.view === valid; item.classList.toggle('active', active);
    if (active) item.setAttribute('aria-current', 'page'); else item.removeAttribute('aria-current');
  }
  $('page-title').textContent = { workspace: '优化工作台', evolution: '能力演进', verify: '核验证书' }[valid];
  if (updateHash && location.hash !== `#${valid}`) history.replaceState(null, '', `#${valid}`);
  if (valid === 'evolution') refreshEvolution(); else stopPolling();
}
function setBusy(busy, operation) {
  state.busy = busy;
  for (const id of ['solve-button', 'build-model', 'load-example', 'apply-json', 'add-variable', 'add-constraint']) $(id).disabled = busy;
  for (const input of $('model-card').querySelectorAll('input,select,textarea,button')) input.disabled = busy;
  $('problem-text').disabled = busy;
  $('solve-button').textContent = busy && operation === 'solve' ? '正在求解…' : '求解并核验';
  $('build-model').textContent = busy && operation === 'model' ? '正在建模…' : '生成模型';
  if (!busy) $('add-variable').disabled = state.model.variables.length >= 4;
  if (!busy) $('add-constraint').disabled = state.model.constraints.length >= 12;
  if (!busy && state.model.variables.length === 1) $('variable-rows').querySelector('.remove-row').disabled = true;
}
function modelChanged() {
  state.modelVersion++;
  $('model-confirmed').checked = false;
  $('model-json').value = JSON.stringify(state.model, null, 2);
  $('model-summary').textContent = `${state.model.variables.length} 个变量 · ${state.model.constraints.length} 条业务限制`;
  if (state.lastResult) {
    $('result-subtitle').textContent = '模型已修改；请重新求解。';
    $('result-content').hidden = true; $('result-empty').hidden = false;
    state.lastResult = null;
  }
}
function input(value, label, onChange, extraClass = '') {
  const item = node('input'); item.type = 'text'; item.value = value ?? ''; item.setAttribute('aria-label', label);
  item.spellcheck = false; item.className = extraClass;
  item.addEventListener('change', () => { onChange(item.value.trim()); modelChanged(); });
  return item;
}
function renderModel(confirmed = false) {
  const model = state.model;
  $('model-name').value = model.name || '未命名模型'; $('model-sense').value = model.sense;
  $('variable-rows').replaceChildren();
  model.variables.forEach((variable, index) => {
    const tr = node('tr'); const nameCell = node('td'); const names = node('div', null, 'variable-name-wrap');
    names.append(input(variable.name, `变量 ${index + 1} 名称`, (value) => { variable.name = value; }), input(variable.unit || '', `变量 ${index + 1} 单位`, (value) => { variable.unit = value; }, 'variable-unit'));
    nameCell.append(names); tr.append(nameCell);
    for (const [key, label] of [['lower', '下限'], ['upper', '上限']]) { const td = node('td'); td.append(input(variable[key], `${variable.name}${label}`, (value) => { variable[key] = value; })); tr.append(td); }
    const objectiveCell = node('td'); objectiveCell.append(input(model.objective[index], `${variable.name}目标系数`, (value) => { model.objective[index] = value; })); tr.append(objectiveCell);
    const actionCell = node('td'); const remove = button('×', 'remove-row', () => {
      if (model.variables.length <= 1) return;
      model.variables.splice(index, 1); model.objective.splice(index, 1); model.constraints.forEach((constraint) => constraint.coefficients.splice(index, 1)); modelChanged(); renderModel();
    }); remove.setAttribute('aria-label', `删除${variable.name}`); remove.disabled = model.variables.length <= 1; actionCell.append(remove); tr.append(actionCell);
    $('variable-rows').append(tr);
  });
  $('constraint-rows').replaceChildren();
  model.constraints.forEach((constraint, index) => {
    const row = node('div', null, 'constraint-row');
    row.append(input(constraint.name, `限制 ${index + 1} 名称`, (value) => { constraint.name = value; }));
    const coefficients = node('div', null, 'coefficient-inputs');
    constraint.coefficients.forEach((value, variableIndex) => coefficients.append(input(value, `${constraint.name}中${model.variables[variableIndex].name}的系数`, (newValue) => { constraint.coefficients[variableIndex] = newValue; })));
    row.append(coefficients); const relation = node('select'); relation.setAttribute('aria-label', `${constraint.name}关系`);
    for (const [value, label] of [['le', '≤'], ['ge', '≥'], ['eq', '=']]) { const option = node('option', label); option.value = value; relation.append(option); }
    relation.value = constraint.relation; relation.addEventListener('change', () => { constraint.relation = relation.value; modelChanged(); }); row.append(relation);
    row.append(input(constraint.rhs, `${constraint.name}右侧值`, (value) => { constraint.rhs = value; }));
    const remove = button('×', 'remove-row', () => { model.constraints.splice(index, 1); modelChanged(); renderModel(); }); remove.setAttribute('aria-label', `删除${constraint.name}`); row.append(remove);
    $('constraint-rows').append(row);
  });
  $('assumptions-list').replaceChildren();
  const assumptions = Array.isArray(model.assumptions) && model.assumptions.length ? model.assumptions : ['变量均为连续量；每项约束都是必须满足的硬限制。', '输入值按精确数字处理；业务含义需要你确认。'];
  assumptions.forEach((text) => $('assumptions-list').append(node('li', text)));
  $('model-json').value = JSON.stringify(model, null, 2); $('model-confirmed').checked = confirmed;
  $('model-summary').textContent = `${model.variables.length} 个变量 · ${model.constraints.length} 条业务限制`;
  $('add-variable').disabled = model.variables.length >= 4; $('add-constraint').disabled = model.constraints.length >= 12;
}
function validateModel(model) {
  if (!model || typeof model !== 'object' || Array.isArray(model)) throw new Error('模型必须是一个 JSON 对象。');
  if (!['max', 'min'].includes(model.sense)) throw new Error('sense 必须为 max 或 min。');
  if (!Array.isArray(model.variables) || model.variables.length < 1 || model.variables.length > 4) throw new Error('当前原型只支持 1–4 个连续变量。');
  const count = model.variables.length;
  if (!Array.isArray(model.objective) || model.objective.length !== count) throw new Error('目标系数数量必须与变量数量一致。');
  if (!Array.isArray(model.constraints) || model.constraints.length > 12) throw new Error('constraints 必须是数组，且最多包含 12 条限制。');
  const numeric = (value, label) => {
    if (typeof value !== 'string' || value.length > 100 || !/^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:\/[-+]?\d+)?$/.test(value.trim())) throw new Error(`${label}需要精确数字字符串，例如 "3"、"0.5" 或 "1/2"。`);
  };
  model.variables.forEach((variable, index) => {
    if (!variable || typeof variable.name !== 'string' || !variable.name.trim()) throw new Error(`变量 ${index + 1} 缺少名称。`);
    if (variable.integer || variable.binary || ['integer', 'binary', 'int', 'bool'].includes(variable.type)) throw new Error('当前原型不支持整数或二元变量；不会将其自动放宽为连续变量。');
    numeric(variable.lower, `${variable.name}下限`); numeric(variable.upper, `${variable.name}上限`); numeric(model.objective[index], `${variable.name}目标系数`);
  });
  model.constraints.forEach((constraint, index) => {
    if (!constraint || !Array.isArray(constraint.coefficients) || constraint.coefficients.length !== count) throw new Error(`限制 ${index + 1} 的系数数量与变量数量不一致。`);
    if (!['le', 'ge', 'eq'].includes(constraint.relation)) throw new Error(`限制 ${index + 1} 的 relation 必须为 le、ge 或 eq。`);
    constraint.coefficients.forEach((value) => numeric(value, `限制 ${index + 1} 系数`)); numeric(constraint.rhs, `限制 ${index + 1} 右侧值`);
  });
  if (model.assumptions && (!Array.isArray(model.assumptions) || !model.assumptions.every((value) => typeof value === 'string'))) throw new Error('assumptions 必须是字符串数组。');
  return model;
}

function numeric(value) {
  if (typeof value !== 'string' && typeof value !== 'number') return NaN;
  const parts = String(value).split('/'); return parts.length === 2 ? Number(parts[0]) / Number(parts[1]) : Number(value);
}
function displayNumber(value) { if (!Number.isFinite(value)) return '无法显示'; return Number.isInteger(value) ? String(value) : value.toLocaleString('zh-CN', { maximumSignificantDigits: 8 }); }
function checksList(checks) {
  const list = node('ul', null, 'checks-list');
  for (const check of Array.isArray(checks) ? checks : []) {
    const li = node('li', null, `check-item${check.passed ? '' : ' failed'}`); li.append(node('span', check.passed ? '✓' : '×', 'check-symbol'));
    const body = node('div'); body.append(node('strong', check.name || '检查项')); if (check.detail) body.append(node('p', check.detail)); li.append(body); list.append(li);
  }
  return list;
}
function checksDetails(checks) {
  const details = node('details', null, 'verification-details');
  details.append(node('summary', '查看逐项核验'), checksList(checks));
  return details;
}
function unwrapVerification(value) { return value?.verification || value; }
function renderResult(response, model) {
  const result = response?.result; if (!result || typeof result.status !== 'string') throw new Error('求解接口没有返回有效状态。');
  const verification = response.verification; state.lastResult = response;
  $('result-content').replaceChildren(); $('result-content').hidden = false; $('result-empty').hidden = true; $('result-loading').hidden = true;
  const content = $('result-content');
  const isCandidate = result.status === 'optimal_candidate' && Array.isArray(result.solution);
  $('result-subtitle').textContent = isCandidate ? model.name || '当前模型' : '已返回明确的计算状态';
  if (isCandidate) {
    const panel = node('div', null, 'objective-panel'); panel.append(node('div', verification?.accepted ? (model.sense === 'max' ? '已核验的最大目标值' : '已核验的最小目标值') : '候选方案的目标值', 'result-label'));
    const objective = node('div', result.objective ?? '—', 'objective-number'); if (model.objective_unit) objective.append(node('span', model.objective_unit, 'objective-unit')); panel.append(objective);
    const statuses = node('div', null, 'result-status-row'); statuses.append(badge(verification?.accepted ? '精确证书核验通过' : '候选结果尚未认证', verification?.accepted ? '' : 'warning')); panel.append(statuses); content.append(panel);
    content.append(node('h3', '建议的决策', 'result-section-label')); const solutions = node('div', null, 'solution-list');
    model.variables.forEach((variable, index) => { const row = node('div', null, 'solution-row'); row.append(node('span', variable.name)); const value = node('strong', result.solution[index] ?? '—'); if (variable.unit) value.append(node('small', variable.unit)); row.append(value); solutions.append(row); }); content.append(solutions);
    if (model.constraints.length) {
      content.append(node('h3', '业务限制的使用情况', 'result-section-label')); const activities = node('div', null, 'activity-list');
      model.constraints.forEach((constraint) => {
        const value = constraint.coefficients.reduce((sum, coefficient, index) => sum + numeric(coefficient) * numeric(result.solution[index]), 0); const rhs = numeric(constraint.rhs);
        const row = node('div', null, 'activity-row'); const top = node('div', null, 'activity-top'); top.append(node('span', constraint.name || '未命名限制'), node('span', `${displayNumber(value)} ${ { le: '≤', ge: '≥', eq: '=' }[constraint.relation] } ${constraint.rhs}`, 'activity-value')); row.append(top);
        if (rhs > 0 && value >= 0 && Number.isFinite(value)) { const track = node('div', null, 'activity-track'); const fill = node('div', null, 'activity-fill'); fill.style.width = `${Math.min(100, Math.max(0, value / rhs * 100))}%`; track.append(fill); row.append(track); }
        activities.append(row);
      }); content.append(activities); content.append(node('p', '此处活动值为显示近似；证书检查使用精确算术。', 'fine-print'));
    }
    const summary = node('div', null, 'verification-summary'); summary.append(node('h3', verification?.accepted ? '为什么可以相信这个数值结论' : '核验状态', 'result-section-label'));
    summary.append(node('p', verification?.message || '当前结果没有通过独立证书检查，不能据此声明最优。'));
    if (verification?.checks) summary.append(checksDetails(verification.checks));
    summary.append(node('p', '检查器实现尚未形式化证明；此结果针对当前确认的模型。')); content.append(summary);
  } else {
    const names = { no_feasible_vertex: '未找到可行顶点', arithmetic_limit: '精确算术达到当前限制', unsupported: '这个模型超出当前支持范围' };
    content.append(badge('没有已核验的最优结论', 'warning')); content.append(node('h3', names[result.status] || '本次未得到最优性证书', 'failure-title'));
    content.append(node('p', result.message || '请检查模型或缩小范围后重试。', 'result-message'));
    if (result.status === 'no_feasible_vertex') content.append(node('p', '这不等于已经证明业务约束无解。当前原型没有输出不可行性证书。', 'failure-help'));
    if (result.status === 'arithmetic_limit') content.append(node('p', '尝试减少变量和限制，或简化精确数字。系统不会悄悄改用浮点近似。', 'failure-help'));
    if (result.status === 'unsupported') content.append(node('p', '可返回产量示例继续体验，或在“能力演进”中记录缺少的能力。', 'failure-help'));
  }
  if (response.bundle) {
    state.bundle = response.bundle; $('use-last-bundle').disabled = false;
    const actions = node('div', null, 'result-actions'); actions.append(button('导出模型与证书', 'button secondary small', () => downloadBundle()), button('独立复查', 'text-button', () => { fillBundle(); setView('verify'); })); content.append(actions);
  }
  if (result.vertices_checked !== undefined) content.append(node('p', `检查了 ${result.vertices_checked} 个候选顶点 · ${state.health && localScope(state.health.scope) ? 'Rust / WebAssembly' : 'Rust 内核'}`, 'result-meta'));
}
function downloadBundle() {
  if (!state.bundle) return;
  const blob = new Blob([JSON.stringify(state.bundle, null, 2)], { type: 'application/json' }); const url = URL.createObjectURL(blob);
  const link = node('a'); link.href = url; link.download = 'optimization-certificate.json'; document.body.append(link); link.click(); link.remove(); setTimeout(() => URL.revokeObjectURL(url), 5000); toast('已导出当前模型与证书。');
}
function fillBundle() { if (state.bundle) { $('certificate-json').value = JSON.stringify(state.bundle, null, 2); $('file-name').textContent = '已载入上次求解导出的模型与证书。'; } }

async function solveModel() {
  if (state.busy) return;
  if (!$('model-confirmed').checked) { showNotice('model-feedback', '模型已修改。请先确认变量、限制和假设，再开始求解。', 'warning'); $('model-confirmed').focus(); return; }
  try {
    const model = clone(validateModel(state.model)); setBusy(true, 'solve'); showNotice('model-feedback', '');
    $('result-empty').hidden = true; $('result-content').hidden = true; $('result-loading').hidden = false;
    const response = await api.solve(model); renderResult(response, model);
  } catch (error) {
    $('result-loading').hidden = true; $('result-content').hidden = false; $('result-content').replaceChildren(node('h3', '本次没有完成求解', 'failure-title'), node('p', errorMessage(error), 'result-message')); $('result-subtitle').textContent = '可以调整模型后重试';
  } finally { setBusy(false); }
}
async function buildModel() {
  if (state.busy) return;
  const text = $('problem-text').value.trim(); if (!text) { showNotice('model-feedback', '请先描述你希望优化的目标和限制。', 'warning'); return; }
  setBusy(true, 'model'); $('model-questions').hidden = true; showNotice('model-feedback', '');
  try {
    const response = await api.model(text); const questions = Array.isArray(response.questions) ? response.questions : [];
    $('questions-list').replaceChildren(); questions.forEach((question) => $('questions-list').append(node('li', question))); $('model-questions').hidden = !questions.length;
    if (response.model) { state.model = clone(validateModel(response.model)); modelChanged(); renderModel(false); showNotice('model-feedback', response.message || '已生成候选模型。请检查下方的变量、限制与假设，并明确确认。'); }
    else showNotice('model-feedback', response.message || '信息不足，暂未生成模型。请补齐下列内容后重试。', 'warning');
    if (response.mode === 'template') $('input-mode').textContent = '受限模板 · 非 LLM';
    else if (response.mode) $('input-mode').textContent = providerLabel(response.mode);
  } catch (error) { showNotice('model-feedback', errorMessage(error), 'error'); }
  finally { setBusy(false); }
}
function providerLabel(provider) {
  return ({ llm: '真实 LLM', openai_compatible: '真实 LLM', codex_cli: 'Codex CLI', claude_cli: 'Claude CLI', template: '受限模板 · 非 LLM', builtin_recipe: '内置模板 · 非 LLM' })[provider] || String(provider || '受限模板 · 非 LLM');
}
function automaticEvolutionAllowed() {
  if (!state.health) return false;
  if (localScope(state.health.scope)) return true;
  const provider = state.health.provider || state.health.mode;
  return provider !== 'template' && provider !== 'builtin_recipe';
}
function renderHealth(health) {
  state.health = health;
  const browser = localScope(health.scope); const provider = health.provider || health.mode || (health.llm_configured ? 'llm' : 'template');
  const template = provider === 'template' || provider === 'builtin_recipe';
  $('engine-badge').textContent = browser ? 'Rust / WebAssembly' : 'Rust / 本地服务'; $('engine-badge').className = 'badge';
  $('model-mode-badge').textContent = providerLabel(provider); $('input-mode').textContent = providerLabel(provider);
  $('connection-note').textContent = browser ? '当前在浏览器中运行 Rust WASM；无需安装。需求与能力只保存在当前浏览器。' : '已连接本地 Rust 服务；需求与发布能力由这个服务共享保存。';
  $('modeling-hint').textContent = template ? '当前为固定模板解析，不是 LLM。使用示例中的六个明确字段；也可直接编辑下方模型。' : '由已配置的真实模型生成候选；求解前仍需确认业务含义。';
  $('evolution-mode').textContent = template ? '内置声明式模板 · 非 LLM' : `${providerLabel(health.evolution_provider || provider)} 生成候选`;
  $('evolution-scope').textContent = browser ? '个人演示模式：需求和能力只对当前浏览器可见。单人演示门槛用于跑通流程，不代表真实公共需求或对外发布。' : '共享本地服务模式：通过门禁的模板会对连接此服务的用户可用。当前原型没有自动部署任意代码，也未发布到公共互联网。';
  $('footer-runtime').textContent = browser ? 'Rust WASM · 浏览器本地计算' : 'Rust 服务 · 精确证书检查';
}
async function loadHealth() {
  try { const health = await api.health(); if (health?.ok === false) throw new Error(health.message || '内核未就绪。'); renderHealth(health || {}); }
  catch (error) { $('engine-badge').textContent = '内核暂不可用'; $('engine-badge').className = 'badge warning'; $('model-mode-badge').textContent = '模式未知'; $('input-mode').textContent = '模式未知'; $('connection-note').textContent = '未能连接计算内核。模型仍可查看，求解需要内核就绪。'; $('modeling-hint').textContent = errorMessage(error); showNotice('global-error', errorMessage(error), 'error'); }
}

const statusNames = { collecting: '收集支持', ready: '等待自动演进', evolving: '正在演进', published: '已发布', blocked: '暂时阻塞' };
function renderRequests() {
  const list = $('request-list'); list.replaceChildren();
  if (!state.requests.length) { list.append(node('div', '还没有需求。提交一个目标平衡需求，观察完整演进流程。', 'empty-list')); return; }
  for (const request of state.requests) {
    const card = node('article', null, 'request-item'); const top = node('div', null, 'request-top'); const currentStatus = state.evolving.has(request.id) ? 'evolving' : request.status;
    top.append(node('h3', request.text || '未命名需求'), badge(statusNames[currentStatus] || currentStatus, currentStatus === 'blocked' ? 'warning' : currentStatus === 'published' ? '' : 'neutral')); card.append(top);
    const meta = node('div', null, 'request-meta'); const count = node('div', null, 'support-number'); count.append(node('strong', request.support_count || 0), node('span', `/ ${state.threshold ?? '—'} 个浏览器标识`)); meta.append(count);
    const actions = node('div', null, 'request-buttons');
    if (!['published', 'evolving'].includes(currentStatus)) {
      const support = button('我也需要', 'button secondary small', async () => {
        support.disabled = true;
        try { const response = await api.support(request.id); toast(response.request?.message || '已记录这个浏览器的支持；重复支持不会累加。'); await refreshEvolution(); if (response.request?.status === 'ready' && automaticEvolutionAllowed()) await evolveRequest(request.id); }
        catch (error) { showNotice('request-feedback', errorMessage(error), 'error'); } finally { support.disabled = false; }
      }); actions.append(support);
    }
    if (currentStatus === 'blocked' || currentStatus === 'ready') actions.append(button(automaticEvolutionAllowed() ? '重试演进' : '运行内置模板演示', 'text-button', () => evolveRequest(request.id)));
    if (currentStatus === 'evolving') actions.append(node('span', '生成与核验中…', 'fine-print'));
    meta.append(actions); card.append(meta);
    if (request.message) card.append(node('p', request.message, 'request-message'));
    if (request.kind === 'unsupported') card.append(node('p', '已记录缺口；当前演进器只支持目标平衡模板，不能自动实现任意新算法。', 'request-message'));
    list.append(card);
  }
}
function renderCapabilities() {
  const list = $('capability-list'); list.replaceChildren(); $('published-count').textContent = `${state.capabilities.length} 项`; $('capability-count').textContent = String(state.capabilities.length); $('capability-count').hidden = !state.capabilities.length;
  if (!state.capabilities.length) { list.append(node('div', '通过门禁的能力会出现在这里。', 'empty-list')); return; }
  for (const capability of state.capabilities) {
    const card = node('article', null, 'capability-item'); card.append(badge(`已发布 · v${capability.version || 1}`), node('h3', capability.title || '目标平衡模板'), node('p', capability.description || '在总量约束下尽量接近两个目标值。'));
    card.append(node('p', `候选来源：${providerLabel(capability.generation_provider || capability.source)}。${localScope(capability.scope) ? '仅当前浏览器可用。' : '连接此服务的用户可用。'}`, 'fine-print'));
    if (capability.evidence?.checks) { const details = node('details'); details.append(node('summary', '查看发布门禁证据'), checksList(capability.evidence.checks), node('p', '精确核验通过不等于检查器已经形式化证明。', 'fine-print')); card.append(details); }
    const use = button('使用这个能力', 'button secondary', () => {
      try { if (!capability.model) throw new Error('该能力没有返回可载入模型，请刷新后重试。'); state.model = clone(validateModel(capability.model)); modelChanged(); renderModel(false); $('problem-text').value = capability.description || capability.title || '目标平衡模板'; showNotice('model-feedback', '已载入发布模板的模型。可以修改目标和限制；确认业务含义后再求解。'); setView('workspace'); toast('模板已载入工作台，请审阅后求解。'); }
      catch (error) { showNotice('request-feedback', errorMessage(error), 'error'); }
    }); card.append(use); list.append(card);
  }
}
function stopPolling() { if (state.poll) { clearTimeout(state.poll); state.poll = null; } }
function schedulePolling() {
  stopPolling();
  if (state.view !== 'evolution' || document.hidden) return;
  if (state.requests.some((request) => request.status === 'evolving' || (request.status === 'ready' && automaticEvolutionAllowed() && !state.autoAttempted.has(request.id))) || state.evolving.size) state.poll = setTimeout(() => refreshEvolution(), 3000);
}
async function refreshEvolution() {
  if (state.refreshInFlight) return;
  state.refreshInFlight = true;
  try {
    const results = await Promise.allSettled([api.requests(), api.capabilities()]);
    if (results[0].status === 'fulfilled') {
      const response = results[0].value; state.requests = Array.isArray(response?.requests) ? response.requests : []; state.threshold = response.threshold ?? state.threshold;
      $('identity-notice').textContent = response.identity_notice || '支持按浏览器标识去重，不等同于经过验证的独立用户。';
      $('threshold-description').textContent = state.threshold === 1 ? '当前为 1 个浏览器支持的个人演示门槛，不是公共需求证据。' : automaticEvolutionAllowed() ? `达到 ${state.threshold ?? 2} 个浏览器标识的演示门槛后自动启动。` : `达到 ${state.threshold ?? 2} 个浏览器标识后可运行内置模板演示；真实 LLM 尚未配置。`;
      renderRequests();
    } else showNotice('request-feedback', `需求列表读取失败：${errorMessage(results[0].reason)}`, 'error');
    if (results[1].status === 'fulfilled') { state.capabilities = Array.isArray(results[1].value?.capabilities) ? results[1].value.capabilities : []; renderCapabilities(); }
    else showNotice('request-feedback', `能力列表读取失败：${errorMessage(results[1].reason)}`, 'error');
  } finally {
    state.refreshInFlight = false; schedulePolling();
    if (state.view === 'evolution' && automaticEvolutionAllowed()) for (const request of state.requests) if (request.status === 'ready' && !state.evolving.has(request.id) && !state.autoAttempted.has(request.id)) evolveRequest(request.id);
  }
}
async function evolveRequest(id) {
  if (state.evolving.has(id)) return;
  state.evolving.add(id); state.autoAttempted.add(id); renderRequests(); schedulePolling();
  const provider = state.health?.provider || state.health?.mode;
  showNotice('request-feedback', provider === 'template' || provider === 'builtin_recipe' ? '正在运行内置声明式模板演示与数学门禁。这次没有调用 LLM，也没有生成新算法代码。' : '需求已达到门槛，正在自动生成声明式候选并执行门禁。真实 LLM / CLI 可能需要几十秒；你可以继续使用工作台。');
  try {
    const response = await api.evolve(id);
    if (response.request?.status === 'published' || response.capability) { showNotice('request-feedback', '候选通过门禁，已发布到当前环境的能力库。'); toast('新能力已可使用。'); }
    else if (response.request?.status === 'blocked') showNotice('request-feedback', response.request.message || '候选未通过门禁，没有发布。', 'warning');
    else if (response.request?.message) showNotice('request-feedback', response.request.message);
  } catch (error) { showNotice('request-feedback', `演进尚未完成：${errorMessage(error)}`, 'error'); }
  finally { state.evolving.delete(id); await refreshEvolution(); }
}
async function submitRequest() {
  const text = $('request-text').value.trim(); if (!text) { showNotice('request-feedback', '请描述你希望增加的能力。', 'warning'); return; }
  $('submit-request').disabled = true;
  try {
    const response = await api.request(text); showNotice('request-feedback', response.request?.message || '需求已记录。达到门槛会自动开始演进。'); $('request-text').value = ''; await refreshEvolution();
    if (response.request?.status === 'ready' && automaticEvolutionAllowed()) await evolveRequest(response.request.id);
  } catch (error) { showNotice('request-feedback', errorMessage(error), 'error'); }
  finally { $('submit-request').disabled = false; }
}

async function verifyBundle() {
  const text = $('certificate-json').value.trim(); if (!text) { toast('请先选择文件或粘贴证书 JSON。'); $('certificate-json').focus(); return; }
  $('verify-button').disabled = true; $('verify-button').textContent = '正在核验…'; const output = $('verification-output'); output.className = 'verify-report'; output.replaceChildren(node('p', '正在用 Rust 检查内核复查模型与证书…'));
  try {
    if (new Blob([text]).size > 60 * 1024) throw new Error('证书内容超过 60 KiB，请使用较小的原型实例。');
    let bundle; try { bundle = JSON.parse(text); } catch { throw new Error('JSON 格式不正确，请检查括号、逗号和引号。'); }
    const result = unwrapVerification(await api.verify(bundle)); if (typeof result?.accepted !== 'boolean') throw new Error('核验接口没有返回有效结论。');
    output.replaceChildren(badge(result.accepted ? '精确检查通过' : '检查未通过', result.accepted ? '' : 'error'), node('h3', result.accepted ? '这份证书支持所声明的结论' : '不能接受这份证书'), node('p', result.message || (result.accepted ? '当前证书已被检查器接受。' : '模型、证书或数学条件没有通过检查。')), checksDetails(result.checks));
    if (result.claim) output.append(node('p', `核验声明：${result.claim}`, 'fine-print'));
  } catch (error) { output.replaceChildren(badge('核验未完成', 'error'), node('h3', '请检查证书输入'), node('p', errorMessage(error))); }
  finally { $('verify-button').disabled = false; $('verify-button').textContent = '核验证书'; }
}

document.querySelectorAll('[data-view]').forEach((item) => item.addEventListener('click', () => setView(item.dataset.view)));
window.addEventListener('hashchange', () => setView(location.hash.slice(1), false));
document.addEventListener('visibilitychange', () => { if (document.hidden) stopPolling(); else if (state.view === 'evolution') refreshEvolution(); });
$('solve-button').addEventListener('click', solveModel); $('build-model').addEventListener('click', buildModel);
$('load-example').addEventListener('click', () => { state.model = clone(EXAMPLE); state.modelVersion++; state.lastResult = null; $('problem-text').value = EXAMPLE_TEXT; renderModel(true); $('result-content').hidden = true; $('result-empty').hidden = false; $('result-subtitle').textContent = '求解结果会显示在这里。'; showNotice('model-feedback', ''); $('model-questions').hidden = true; toast('示例已就绪，可以直接求解。'); });
$('model-name').addEventListener('change', (event) => { state.model.name = event.target.value.trim(); modelChanged(); }); $('model-sense').addEventListener('change', (event) => { state.model.sense = event.target.value; modelChanged(); });
$('add-variable').addEventListener('click', () => { if (state.model.variables.length >= 4) return; state.model.variables.push({ name: `变量 ${state.model.variables.length + 1}`, lower: '0', upper: '10', unit: '' }); state.model.objective.push('0'); state.model.constraints.forEach((constraint) => constraint.coefficients.push('0')); modelChanged(); renderModel(); });
$('add-constraint').addEventListener('click', () => { if (state.model.constraints.length >= 12) return; state.model.constraints.push({ name: `限制 ${state.model.constraints.length + 1}`, coefficients: state.model.variables.map(() => '0'), relation: 'le', rhs: '0' }); modelChanged(); renderModel(); });
$('apply-json').addEventListener('click', () => { try { const model = validateModel(JSON.parse($('model-json').value)); state.model = clone(model); modelChanged(); renderModel(false); $('json-feedback').textContent = ''; toast('JSON 已应用，请重新确认模型。'); } catch (error) { $('json-feedback').textContent = errorMessage(error); } });
$('submit-request').addEventListener('click', submitRequest); $('refresh-evolution').addEventListener('click', refreshEvolution); $('verify-button').addEventListener('click', verifyBundle); $('use-last-bundle').addEventListener('click', fillBundle);
$('certificate-file').addEventListener('change', async (event) => {
  const file = event.target.files?.[0]; if (!file) return;
  try { if (file.size > 60 * 1024) throw new Error('文件超过 60 KiB，请选择较小的证书。'); $('certificate-json').value = await file.text(); $('file-name').textContent = `已载入：${file.name}（${(file.size / 1024).toFixed(1)} KiB）`; }
  catch (error) { $('file-name').textContent = errorMessage(error); }
});
$('problem-text').value = EXAMPLE_TEXT;
renderModel(true);
setView(location.hash.slice(1) || 'workspace', false);
await loadHealth();
await refreshEvolution();
