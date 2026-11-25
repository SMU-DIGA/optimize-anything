import { api } from './bridge.js';
import { EXAMPLES, DEFAULT_EXAMPLE_ID } from './examples.js';
import { attachVoiceInput } from './voice.js';

const $ = (id) => document.getElementById(id);
const clone = (value) => JSON.parse(JSON.stringify(value));
const DEFAULT_EXAMPLE = EXAMPLES.find((example) => example.id === DEFAULT_EXAMPLE_ID);
const EXAMPLE_TEXT = DEFAULT_EXAMPLE.prompt;
const EXAMPLE = DEFAULT_EXAMPLE.model;
const MODEL_FILE_LIMIT = 512 * 1024;
const CERTIFICATE_FILE_LIMIT = 7 * 1024 * 1024;
const KIND_LABELS = { continuous: '连续', integer: '整数', binary: '0/1' };
const OPTIMAL_CLAIMS = new Set(['exact_optimal', 'exact_integer_optimal']);
const INFEASIBLE_CLAIMS = new Set(['exact_infeasible', 'exact_integer_infeasible']);
const state = { model: clone(EXAMPLE), exampleId: DEFAULT_EXAMPLE_ID, limits: { variables: 64, constraints: 128 }, health: null, busy: false, descriptionNeedsModel: false, bundle: null, lastResult: null, modelVersion: 0, view: 'workspace', requests: [], capabilities: [], threshold: null, evolving: new Set(), autoAttempted: new Set(), poll: null, refreshInFlight: false };
let toastTimer;
let voiceInput;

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
function refreshSolveAvailability() {
  $('solve-button').disabled = state.busy || state.descriptionNeedsModel || Boolean(voiceInput?.isActive());
}
function setView(view, updateHash = true) {
  const valid = ['workspace', 'evolution', 'verify'].includes(view) ? view : 'workspace';
  state.view = valid;
  if (valid !== 'workspace') voiceInput?.suspend();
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
  voiceInput?.setDisabled(busy);
  for (const id of ['solve-button', 'build-model', 'load-example', 'example-select', 'apply-json', 'add-variable', 'add-constraint']) $(id).disabled = busy;
  for (const control of $('model-card').querySelectorAll('input,select,textarea,button')) control.disabled = busy;
  $('problem-text').disabled = busy;
  $('solve-button').textContent = busy && operation === 'solve' ? '正在求解…' : '求解并核验';
  $('build-model').textContent = busy && operation === 'model' ? '正在建模…' : '生成模型';
  if (!busy) {
    $('add-variable').disabled = state.model.variables.length >= state.limits.variables;
    $('add-constraint').disabled = state.model.constraints.length >= state.limits.constraints;
    if (state.model.variables.length === 1) $('variable-rows').querySelector('.remove-row').disabled = true;
  }
  refreshSolveAvailability();
}
function refreshModelSummary() {
  const model = state.model; const integers = model.variables.filter((variable) => ['integer', 'binary'].includes(variable.kind)).length;
  const binary = model.variables.filter((variable) => variable.kind === 'binary').length;
  const kind = integers ? (integers === model.variables.length && binary === integers ? '0/1 整数规划' : '混合整数线性规划') : '连续线性规划';
  $('model-summary').textContent = `${model.variables.length} 个变量 · ${model.constraints.length} 条业务限制`;
  $('variables-summary').textContent = `${model.variables.length} 个变量${integers ? ` · ${integers} 个整数 / 0/1` : ' · 连续'}`;
  $('constraints-summary').textContent = `${model.constraints.length} 条限制`;
  $('model-overview').replaceChildren(badge(kind), badge(model.sense === 'max' ? '目标最大化' : '目标最小化', 'neutral'), badge(`${model.variables.length} 变量 / ${model.constraints.length} 限制`, 'neutral'));
  $('variable-limit').textContent = `最多 ${state.limits.variables} 个`;
  $('constraint-limit').textContent = `最多 ${state.limits.constraints} 条`;
  $('model-limit-info').textContent = `当前预算支持最多 ${state.limits.variables} 个变量、${state.limits.constraints} 条业务限制的有界线性模型，可含整数和 0/1 决策。达到计算预算时会明确报告；可行方案不等于已证明最优。`;
}
function modelChanged() {
  state.modelVersion++;
  $('model-confirmed').checked = false;
  $('model-json').value = JSON.stringify(state.model, null, 2);
  refreshModelSummary();
  refreshSolveAvailability();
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
function expressionPreview(constraint, variables) {
  const terms = constraint.coefficients.map((value, index) => ({ value, name: variables[index]?.name || `x${index + 1}` })).filter((term) => numeric(term.value) !== 0);
  const preview = terms.slice(0, 3).map((term) => `${term.value} × ${term.name}`).join(' + ') || '0';
  return `${preview}${terms.length > 3 ? ` + 其余 ${terms.length - 3} 项` : ''} ${{ le: '≤', ge: '≥', eq: '=' }[constraint.relation]} ${constraint.rhs}`;
}
function renderModel(confirmed = false) {
  const model = state.model;
  $('model-name').value = model.name || '未命名模型'; $('model-sense').value = model.sense;
  $('variable-rows').replaceChildren();
  model.variables.forEach((variable, index) => {
    const tr = node('tr'); const nameCell = node('td'); const names = node('div', null, 'variable-name-wrap');
    names.append(input(variable.name, `变量 ${index + 1} 名称`, (value) => { variable.name = value; }), input(variable.unit || '', `变量 ${index + 1} 单位`, (value) => { variable.unit = value; }, 'variable-unit'));
    nameCell.append(names); tr.append(nameCell);
    const kindCell = node('td'); const kind = node('select'); kind.setAttribute('aria-label', `${variable.name}变量类型`);
    for (const [value, label] of Object.entries(KIND_LABELS)) { const option = node('option', label); option.value = value; kind.append(option); }
    kind.value = variable.kind || 'continuous'; kind.addEventListener('change', () => {
      variable.kind = kind.value;
      if (kind.value === 'binary') { variable.lower = '0'; variable.upper = '1'; toast('已设为 0/1 变量，边界调整为 0–1。请重新确认业务含义。'); }
      modelChanged(); renderModel(false);
    }); kindCell.append(kind); tr.append(kindCell);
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
    const row = node('details', null, 'constraint-editor'); const summary = node('summary'); const title = node('strong', constraint.name || `限制 ${index + 1}`); const expression = node('span', expressionPreview(constraint, model.variables)); summary.append(title, expression); row.append(summary);
    const updatePreview = () => { title.textContent = constraint.name || `限制 ${index + 1}`; expression.textContent = expressionPreview(constraint, model.variables); };
    const body = node('div', null, 'constraint-editor-body'); const fields = node('div', null, 'constraint-fields');
    const nameLabel = node('label', '限制名称'); nameLabel.append(input(constraint.name, `限制 ${index + 1} 名称`, (value) => { constraint.name = value; updatePreview(); })); fields.append(nameLabel);
    const relationLabel = node('label', '关系'); const relation = node('select'); relation.setAttribute('aria-label', `${constraint.name}关系`);
    for (const [value, label] of [['le', '≤'], ['ge', '≥'], ['eq', '=']]) { const option = node('option', label); option.value = value; relation.append(option); }
    relation.value = constraint.relation; relation.addEventListener('change', () => { constraint.relation = relation.value; updatePreview(); modelChanged(); }); relationLabel.append(relation); fields.append(relationLabel);
    const rhsLabel = node('label', '右侧值'); rhsLabel.append(input(constraint.rhs, `${constraint.name}右侧值`, (value) => { constraint.rhs = value; updatePreview(); })); fields.append(rhsLabel); body.append(fields);
    body.append(node('p', '各变量的系数（0 表示这条限制不涉及该变量）', 'fine-print'));
    const coefficients = node('div', null, 'coefficient-grid');
    constraint.coefficients.forEach((value, variableIndex) => { const label = node('label', model.variables[variableIndex].name); label.append(input(value, `${constraint.name}中${model.variables[variableIndex].name}的系数`, (newValue) => { constraint.coefficients[variableIndex] = newValue; updatePreview(); })); coefficients.append(label); });
    body.append(coefficients); const remove = button('删除这条限制', 'text-button danger-text', () => { model.constraints.splice(index, 1); modelChanged(); renderModel(); }); body.append(remove); row.append(body); $('constraint-rows').append(row);
  });
  $('assumptions-list').replaceChildren();
  const assumptions = Array.isArray(model.assumptions) && model.assumptions.length ? model.assumptions : ['变量类型以变量表为准；每项约束都是必须满足的硬限制。', '输入值按精确数字处理；业务含义需要你确认。'];
  assumptions.forEach((text) => $('assumptions-list').append(node('li', text)));
  $('model-json').value = JSON.stringify(model, null, 2); $('model-confirmed').checked = confirmed;
  refreshModelSummary();
  $('add-variable').disabled = model.variables.length >= state.limits.variables; $('add-constraint').disabled = model.constraints.length >= state.limits.constraints;
  refreshSolveAvailability();
}
function validateModel(model) {
  if (!model || typeof model !== 'object' || Array.isArray(model)) throw new Error('模型必须是一个 JSON 对象。');
  if (!['max', 'min'].includes(model.sense)) throw new Error('sense 必须为 max 或 min。');
  if (!Array.isArray(model.variables) || model.variables.length < 1 || model.variables.length > state.limits.variables) throw new Error(`当前内核支持 1–${state.limits.variables} 个变量。`);
  const count = model.variables.length;
  if (!Array.isArray(model.objective) || model.objective.length !== count) throw new Error('目标系数数量必须与变量数量一致。');
  if (!Array.isArray(model.constraints) || model.constraints.length > state.limits.constraints) throw new Error(`constraints 必须是数组，且最多包含 ${state.limits.constraints} 条限制。`);
  const checkNumeric = (value, label) => {
    if (typeof value !== 'string' || value.length > 100 || !/^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:\/[-+]?\d+)?$/.test(value.trim())) throw new Error(`${label}需要精确数字字符串，例如 "3"、"0.5" 或 "1/2"。`);
  };
  model.variables.forEach((variable, index) => {
    if (!variable || typeof variable.name !== 'string' || !variable.name.trim()) throw new Error(`变量 ${index + 1} 缺少名称。`);
    if (variable.integer || variable.binary || ['integer', 'binary', 'int', 'bool'].includes(variable.type)) throw new Error('请用 kind: "integer" 或 kind: "binary" 声明离散变量；不会忽略旧字段。');
    if (variable.kind !== undefined && !Object.hasOwn(KIND_LABELS, variable.kind)) throw new Error(`${variable.name}的 kind 必须为 continuous、integer 或 binary。`);
    checkNumeric(variable.lower, `${variable.name}下限`); checkNumeric(variable.upper, `${variable.name}上限`); checkNumeric(model.objective[index], `${variable.name}目标系数`);
  });
  model.constraints.forEach((constraint, index) => {
    if (!constraint || !Array.isArray(constraint.coefficients) || constraint.coefficients.length !== count) throw new Error(`限制 ${index + 1} 的系数数量与变量数量不一致。`);
    if (!['le', 'ge', 'eq'].includes(constraint.relation)) throw new Error(`限制 ${index + 1} 的 relation 必须为 le、ge 或 eq。`);
    constraint.coefficients.forEach((value) => checkNumeric(value, `限制 ${index + 1} 系数`)); checkNumeric(constraint.rhs, `限制 ${index + 1} 右侧值`);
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
function claimPresentation(verification) {
  const accepted = verification?.accepted === true; const claim = verification?.claim;
  if (accepted && claim === 'exact_integer_optimal') return { title: '整数全局最优 · 精确核验通过', heading: '整数最优性已得到核验', variant: '' };
  if (accepted && claim === 'exact_optimal') return { title: '精确证书核验通过', heading: '全局最优性已得到核验', variant: '' };
  if (accepted && claim === 'exact_feasible') return { title: '仅可行 · 未证明最优', heading: '方案可行，最优性尚未证明', variant: 'warning' };
  if (accepted && INFEASIBLE_CLAIMS.has(claim)) return { title: '不可行性证书核验通过', heading: '已证明当前约束无法同时满足', variant: '' };
  return { title: accepted ? '声明已核验；未证明最优' : '结果尚未通过独立核验', heading: accepted ? '请查看本次核验声明的范围' : '不能据此声明最优或不可行', variant: 'warning' };
}
function solutionRows(model, solution, indices) {
  const list = node('div', null, 'solution-list');
  for (const index of indices) {
    const variable = model.variables[index]; const row = node('div', null, 'solution-row'); row.append(node('span', variable.name));
    const exact = solution[index] ?? '—'; const value = node('strong', variable.kind === 'binary' && ['0', '1'].includes(exact) ? `${exact === '1' ? '选择' : '不选'}（${exact}）` : exact);
    if (variable.unit && variable.kind !== 'binary') value.append(node('small', variable.unit)); row.append(value); list.append(row);
  }
  return list;
}
function constraintActivities(model, solution) {
  const activities = node('div', null, 'activity-list');
  model.constraints.forEach((constraint) => {
    const value = constraint.coefficients.reduce((sum, coefficient, index) => sum + numeric(coefficient) * numeric(solution[index]), 0); const rhs = numeric(constraint.rhs);
    const row = node('div', null, 'activity-row'); const top = node('div', null, 'activity-top'); top.append(node('span', constraint.name || '未命名限制'), node('span', `${displayNumber(value)} ${{ le: '≤', ge: '≥', eq: '=' }[constraint.relation]} ${constraint.rhs}`, 'activity-value')); row.append(top);
    if (rhs > 0 && value >= 0 && Number.isFinite(value)) { const track = node('div', null, 'activity-track'); const fill = node('div', null, 'activity-fill'); fill.style.width = `${Math.min(100, Math.max(0, value / rhs * 100))}%`; track.append(fill); row.append(track); }
    activities.append(row);
  });
  return activities;
}
function renderResult(response, model) {
  const result = response?.result; if (!result || typeof result.status !== 'string') throw new Error('求解接口没有返回有效状态。');
  const verification = response.verification; state.lastResult = response;
  const optimal = verification?.accepted === true && OPTIMAL_CLAIMS.has(verification.claim);
  const infeasible = verification?.accepted === true && INFEASIBLE_CLAIMS.has(verification.claim);
  const feasibleOnly = verification?.accepted === true && verification.claim === 'exact_feasible';
  const hasSolution = Array.isArray(result.solution) && result.solution.length === model.variables.length;
  const integerModel = model.variables.some((variable) => ['integer', 'binary'].includes(variable.kind));
  const presentation = claimPresentation(verification);
  $('result-content').replaceChildren(); $('result-content').hidden = false; $('result-empty').hidden = true; $('result-loading').hidden = true;
  const content = $('result-content'); $('result-subtitle').textContent = model.name || '当前模型';
  if (hasSolution && !infeasible) {
    const panel = node('div', null, 'objective-panel');
    panel.append(node('div', optimal ? (model.sense === 'max' ? '已核验的最大目标值' : '已核验的最小目标值') : feasibleOnly ? '已核验可行方案的目标值' : '未核验候选方案的目标值', 'result-label'));
    const objective = node('div', result.objective ?? '—', 'objective-number'); if (model.objective_unit) objective.append(node('span', model.objective_unit, 'objective-unit')); panel.append(objective);
    if (String(result.objective).includes('/')) panel.append(node('p', `约 ${displayNumber(numeric(result.objective))}；上方保留精确分数`, 'fine-print'));
    const statuses = node('div', null, 'result-status-row'); statuses.append(badge(presentation.title, presentation.variant)); panel.append(statuses); content.append(panel);
    if (!optimal) {
      const warning = node('div', null, 'notice warning'); warning.append(node('strong', '这不是已证明的最优解。'), node('p', result.message || '搜索尚未完成，当前方案可能仍可改进。')); content.append(warning);
    }
    content.append(node('h3', integerModel ? '关键选择与分配' : '有分配的决策', 'result-section-label'));
    const allIndices = model.variables.map((_, index) => index); const nonzero = allIndices.filter((index) => numeric(result.solution[index]) !== 0); const keyIndices = (nonzero.length ? nonzero : allIndices).slice(0, 6);
    content.append(solutionRows(model, result.solution, keyIndices));
    if (model.variables.length > keyIndices.length) {
      const details = node('details', null, 'solution-details'); details.append(node('summary', `查看全部 ${model.variables.length} 项决策（${nonzero.length} 项非零）`), solutionRows(model, result.solution, allIndices)); content.append(details);
    }
    if (model.constraints.length) {
      const details = node('details', null, 'activity-details'); details.append(node('summary', `查看约束满足情况（${model.constraints.length} 项）`), constraintActivities(model, result.solution), node('p', '此处活动值为显示近似；证书检查使用精确算术。', 'fine-print')); content.append(details);
    }
    const summary = node('div', null, 'verification-summary'); summary.append(node('h3', presentation.heading, 'result-section-label'));
    summary.append(node('p', verification?.message || '当前结果没有通过独立证书检查，不能据此声明最优。'));
    if (integerModel) summary.append(node('p', optimal ? '整数搜索的覆盖与剪枝证据已被接受；没有将 LP 松弛解冒充整数最优解。' : '整数可行性与整数最优性分别判断；搜索未完成时不会声明全局最优。'));
    if (verification?.checks) summary.append(checksDetails(verification.checks));
    summary.append(node('p', '检查器实现尚未形式化证明；此结论针对当前确认的模型。')); content.append(summary);
  } else if (infeasible) {
    content.append(badge(presentation.title), node('h3', presentation.heading, 'failure-title'), node('p', verification.message || result.message, 'result-message'), node('p', '请检查业务限制、变量边界与离散性要求；修改限制后需要重新求解。', 'failure-help'));
    if (verification.checks) content.append(checksDetails(verification.checks));
  } else {
    const names = { infeasible_candidate: '求解器报告不可行，但证据尚未被接受', no_feasible_vertex: '未找到可行顶点', node_limit: '搜索达到节点预算', iteration_limit: '求解达到迭代预算', arithmetic_limit: '精确算术达到当前限制', unsupported: '这个模型超出当前支持范围', unknown: '当前还不能确定结论' };
    content.append(badge('没有已核验的最优或不可行结论', 'warning'), node('h3', names[result.status] || '本次未得到可接受的结果证据', 'failure-title'), node('p', result.message || '请检查模型或调整范围后重试。', 'result-message'));
    content.append(node('p', '停止搜索或未找到可行方案，不等于已经证明问题无解。', 'failure-help'));
    if (verification?.checks) content.append(checksDetails(verification.checks));
  }
  const actions = node('div', null, 'result-actions');
  if (hasSolution) actions.append(button('导出变量解 CSV', 'button secondary small', () => downloadSolution(model, result, verification)));
  if (response.bundle) {
    state.bundle = response.bundle; $('use-last-bundle').disabled = false;
    actions.append(button('导出模型与证据', 'button secondary small', () => downloadBundle()), button('独立复查', 'text-button', () => { fillBundle(); setView('verify'); }));
  }
  if (actions.childElementCount) content.append(actions);
  const statistics = [];
  const algorithmNames = { exact_two_phase_simplex: '精确两阶段单纯形', exact_branch_and_bound: '精确分支定界' };
  if (result.algorithm) statistics.push(algorithmNames[result.algorithm] || result.algorithm);
  if (result.nodes_explored !== undefined) statistics.push(`${result.nodes_explored} 个搜索节点`);
  const iterations = result.lp_iterations ?? result.iterations;
  if (iterations !== undefined) statistics.push(`${iterations} 次 LP 迭代`);
  if (result.open_nodes) statistics.push(`${result.open_nodes} 个节点未完成`);
  if (!statistics.length && result.vertices_checked) statistics.push(`检查 ${result.vertices_checked} 个候选顶点`);
  if (statistics.length) content.append(node('p', statistics.join(' · '), 'result-meta'));
  if (result.termination_reason) content.append(node('p', `停止原因：${result.termination_reason}`, 'result-meta'));
}
function downloadFile(filename, text, mime) {
  const blob = new Blob([text], { type: mime }); const url = URL.createObjectURL(blob); const link = node('a'); link.href = url; link.download = filename; document.body.append(link); link.click(); link.remove(); setTimeout(() => URL.revokeObjectURL(url), 5000);
}
function downloadBundle() {
  if (!state.bundle) return;
  downloadFile('optimization-certificate.json', JSON.stringify(state.bundle, null, 2), 'application/json'); toast('已导出模型与结果证据，包含本次声明的实际范围。');
}
function downloadSolution(model, result, verification) {
  const cell = (value, exactNumber = false) => {
    let text = String(value ?? '');
    if (!exactNumber && /^[=+@\-\t\r]/.test(text)) text = `'${text}`;
    return `"${text.replaceAll('"', '""')}"`;
  };
  const rows = [['变量', '类型', '精确值', '单位', '核验声明'].map((value) => cell(value)).join(',')];
  const claim = verification?.accepted ? verification.claim : 'unverified';
  model.variables.forEach((variable, index) => rows.push([cell(variable.name), cell(KIND_LABELS[variable.kind || 'continuous']), cell(result.solution[index], true), cell(variable.unit || ''), cell(claim)].join(',')));
  downloadFile('optimization-solution.csv', '\ufeff' + rows.join('\r\n') + '\r\n', 'text/csv;charset=utf-8'); toast('已导出所有变量的精确值与核验声明。');
}
function fillBundle() { if (state.bundle) { $('certificate-json').value = JSON.stringify(state.bundle, null, 2); $('file-name').textContent = '已载入上次求解的模型与证据。'; } }

async function solveModel() {
  if (state.busy) return;
  if (state.descriptionNeedsModel) { showNotice('model-feedback', '问题描述已更新。请先生成模型，或导入／应用对应的模型 JSON，再求解。', 'warning'); return; }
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
    if (response.model) { state.model = clone(validateModel(response.model)); state.descriptionNeedsModel = false; state.exampleId = null; modelChanged(); renderModel(false); setExampleContext(null); showNotice('model-feedback', response.message || '已生成候选模型。请检查下方的变量、限制与假设，并明确确认。'); }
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
  state.limits.variables = Number(health.limits?.max_variables ?? health.limits?.variables ?? 64);
  state.limits.constraints = Number(health.limits?.max_constraints ?? health.limits?.constraints ?? 128);
  refreshModelSummary();
  const browser = localScope(health.scope); const provider = health.provider || health.mode || (health.llm_configured ? 'llm' : 'template');
  const template = provider === 'template' || provider === 'builtin_recipe';
  $('engine-badge').textContent = browser ? 'Rust / WebAssembly' : 'Rust / 本地服务'; $('engine-badge').className = 'badge';
  $('model-mode-badge').textContent = providerLabel(provider); $('input-mode').textContent = providerLabel(provider);
  $('connection-note').textContent = browser ? '当前在浏览器中运行 Rust WASM；无需安装。需求与能力只保存在当前浏览器。' : '已连接本地 Rust 服务；需求与发布能力由这个服务共享保存。';
  $('modeling-hint').textContent = template ? '当前不是 LLM：自然语言仅识别两产品固定模板。上方业务实例已有完整模型，可直接求解、编辑或导入 JSON。' : '由已配置的真实模型生成候选；求解前仍需确认业务含义。';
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
      try { if (!capability.model) throw new Error('该能力没有返回可载入模型，请刷新后重试。'); voiceInput?.cancel(); state.model = clone(validateModel(capability.model)); state.descriptionNeedsModel = false; state.exampleId = null; modelChanged(); renderModel(false); setExampleContext(null); $('problem-text').value = capability.description || capability.title || '目标平衡模板'; showNotice('model-feedback', '已载入发布模板的模型。可以修改目标和限制；确认业务含义后再求解。'); setView('workspace'); toast('模板已载入工作台，请审阅后求解。'); }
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
    if (new Blob([text]).size > CERTIFICATE_FILE_LIMIT) throw new Error('证据内容超过 7 MiB，请使用较小的证据包。');
    let bundle; try { bundle = JSON.parse(text); } catch { throw new Error('JSON 格式不正确，请检查括号、逗号和引号。'); }
    const result = unwrapVerification(await api.verify(bundle)); if (typeof result?.accepted !== 'boolean') throw new Error('核验接口没有返回有效结论。');
    const presentation = claimPresentation(result);
    output.replaceChildren(badge(result.accepted ? presentation.title : '检查未通过', result.accepted ? presentation.variant : 'error'), node('h3', result.accepted ? presentation.heading : '不能接受这份证据'), node('p', result.message || (result.accepted ? '当前证据已被检查器接受。' : '模型、证据或数学条件没有通过检查。')), checksDetails(result.checks));
    if (result.claim) output.append(node('p', `核验声明：${result.claim}`, 'fine-print'));
  } catch (error) { output.replaceChildren(badge('核验未完成', 'error'), node('h3', '请检查证书输入'), node('p', errorMessage(error))); }
  finally { $('verify-button').disabled = false; $('verify-button').textContent = '核验证书'; }
}

function setExampleContext(example) {
  $('example-select').value = example ? example.id : 'custom';
  $('example-category').textContent = example ? example.category : '自定义模型';
  $('example-description').textContent = example ? example.description : '当前使用导入或编辑的模型。请检查变量类型、边界和业务限制后求解。';
  $('example-facts').replaceChildren();
  for (const fact of example?.facts || []) $('example-facts').append(node('span', fact));
  $('load-example').textContent = example ? '重置当前示例' : '载入默认示例';
}
function loadExample(id, notify = true) {
  voiceInput?.cancel();
  const example = EXAMPLES.find((entry) => entry.id === id) || DEFAULT_EXAMPLE;
  state.exampleId = example.id; state.model = clone(example.model); state.descriptionNeedsModel = false; state.modelVersion++; state.lastResult = null;
  $('problem-text').value = example.prompt; renderModel(true); setExampleContext(example);
  $('variables-details').open = example.model.variables.length <= 4; $('constraints-details').open = example.model.variables.length <= 4;
  $('result-content').hidden = true; $('result-empty').hidden = false; $('result-loading').hidden = true; $('result-subtitle').textContent = '求解结果会显示在这里。';
  $('model-file-name').textContent = '模型文件最大 512 KiB；导入后需要确认模型。'; showNotice('model-feedback', ''); $('model-questions').hidden = true;
  if (notify) toast('完整业务模型已载入，可以直接求解。');
}
function importModelText(text, sourceName) {
  if (new Blob([text]).size > MODEL_FILE_LIMIT) throw new Error('模型文件超过 512 KiB，请缩小模型或减少无关内容。');
  let parsed; try { parsed = JSON.parse(text); } catch { throw new Error('模型 JSON 格式不正确，请检查括号、逗号和引号。'); }
  const model = validateModel(parsed?.model || parsed); voiceInput?.cancel(); state.model = clone(model); state.descriptionNeedsModel = false; state.exampleId = null; modelChanged(); renderModel(false); setExampleContext(null);
  showNotice('model-feedback', '已应用数学模型。请确认它与当前问题描述一致，再求解。');
  $('model-file-name').textContent = sourceName ? `已导入：${sourceName}。请确认模型后求解。` : '已应用编辑后的模型。请重新确认。';
  $('variables-details').open = model.variables.length <= 4; $('constraints-details').open = model.variables.length <= 4;
}

voiceInput = attachVoiceInput({
  problem: $('problem-text'), toggle: $('voice-toggle'), language: $('voice-language'), panel: $('voice-panel'),
  transcript: $('voice-transcript'), status: $('voice-status'), replace: $('voice-replace'), append: $('voice-append'), cancel: $('voice-cancel'),
  onActiveChange(active) { $('build-model').disabled = state.busy || active; $('solve-button').disabled = state.busy || active || state.descriptionNeedsModel; },
  onApply() {
    showNotice('model-feedback', '语音已填入问题描述，现有数学模型尚未更新。请点击“生成模型”，或导入／应用对应的模型 JSON，再核对变量和限制。', 'warning');
  },
});
$('problem-text').addEventListener('input', () => {
  state.descriptionNeedsModel = true; modelChanged(); $('model-questions').hidden = true;
  showNotice('model-feedback', '问题描述已修改。请生成模型，或导入／应用对应的模型 JSON，再求解。', 'warning');
});
for (const example of EXAMPLES) { const option = node('option', example.title); option.value = example.id; $('example-select').append(option); }
const customOption = node('option', '自定义模型'); customOption.value = 'custom'; customOption.disabled = true; $('example-select').append(customOption);
document.querySelectorAll('[data-view]').forEach((item) => item.addEventListener('click', () => setView(item.dataset.view)));
window.addEventListener('hashchange', () => { const view = location.hash.slice(1); if (['workspace', 'evolution', 'verify'].includes(view)) setView(view, false); });
document.addEventListener('visibilitychange', () => { if (document.hidden) stopPolling(); else if (state.view === 'evolution') refreshEvolution(); });
$('solve-button').addEventListener('click', solveModel); $('build-model').addEventListener('click', buildModel);
$('load-example').addEventListener('click', () => loadExample(state.exampleId || DEFAULT_EXAMPLE_ID));
$('example-select').addEventListener('change', (event) => loadExample(event.target.value));
$('model-name').addEventListener('change', (event) => { state.model.name = event.target.value.trim(); modelChanged(); }); $('model-sense').addEventListener('change', (event) => { state.model.sense = event.target.value; modelChanged(); });
$('add-variable').addEventListener('click', () => { if (state.model.variables.length >= state.limits.variables) return; state.model.variables.push({ name: `变量 ${state.model.variables.length + 1}`, lower: '0', upper: '10', unit: '', kind: 'continuous' }); state.model.objective.push('0'); state.model.constraints.forEach((constraint) => constraint.coefficients.push('0')); modelChanged(); renderModel(); });
$('add-constraint').addEventListener('click', () => { if (state.model.constraints.length >= state.limits.constraints) return; state.model.constraints.push({ name: `限制 ${state.model.constraints.length + 1}`, coefficients: state.model.variables.map(() => '0'), relation: 'le', rhs: '0' }); modelChanged(); renderModel(); });
$('apply-json').addEventListener('click', () => { try { importModelText($('model-json').value); $('json-feedback').textContent = ''; toast('JSON 已应用，请重新确认模型。'); } catch (error) { $('json-feedback').textContent = errorMessage(error); } });
$('model-file').addEventListener('change', async (event) => {
  const file = event.target.files?.[0]; if (!file) return;
  try { if (file.size > MODEL_FILE_LIMIT) throw new Error('模型文件超过 512 KiB。'); importModelText(await file.text(), file.name); showNotice('model-feedback', '模型已导入。请核对变量类型、限制与假设后确认。'); }
  catch (error) { showNotice('model-feedback', errorMessage(error), 'error'); }
  finally { event.target.value = ''; }
});
$('export-model').addEventListener('click', () => { downloadFile('optimization-model.json', JSON.stringify(state.model, null, 2), 'application/json'); toast('已导出当前模型 JSON；导出不代表求解或核验通过。'); });
$('submit-request').addEventListener('click', submitRequest); $('refresh-evolution').addEventListener('click', refreshEvolution); $('verify-button').addEventListener('click', verifyBundle); $('use-last-bundle').addEventListener('click', fillBundle);
$('certificate-file').addEventListener('change', async (event) => {
  const file = event.target.files?.[0]; if (!file) return;
  try { if (file.size > CERTIFICATE_FILE_LIMIT) throw new Error('证据文件超过 7 MiB，请选择较小的文件。'); $('certificate-json').value = await file.text(); $('file-name').textContent = `已载入：${file.name}（${(file.size / 1024).toFixed(1)} KiB）`; }
  catch (error) { $('file-name').textContent = errorMessage(error); }
  finally { event.target.value = ''; }
});
loadExample(DEFAULT_EXAMPLE_ID, false);
setView(location.hash.slice(1) || 'workspace', false);
await loadHealth();
await refreshEvolution();
