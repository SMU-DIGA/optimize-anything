// Compare the submitted model data, without rounding exact numeric strings.
export function describeModelChanges(before, after) {
  if (!before) return ['已建立第一个候选模型，请核对全部变量、目标和限制。'];
  const changes = [];
  const show = (value) => value === '' || value == null ? '未填写' : String(value);
  const field = (label, a, b) => { if (JSON.stringify(a) !== JSON.stringify(b)) changes.push(`${label}：${show(a)} → ${show(b)}`); };
  field('模型名称', before.name, after.name);
  field('优化方向', before.sense === 'max' ? '最大化' : '最小化', after.sense === 'max' ? '最大化' : '最小化');
  field('目标单位', before.objective_unit, after.objective_unit);
  const variableNames = (model) => model.variables.map((v) => v.name);
  if (JSON.stringify(variableNames(before)) !== JSON.stringify(variableNames(after))) changes.push(`变量结构或顺序发生变化：${variableNames(before).join('、')} → ${variableNames(after).join('、')}。请重新审阅全部系数。`);
  const expression = (model, coefficients) => coefficients.map((c, i) => `${c} × ${model.variables[i].name}`).join(' + ');
  field('目标表达式', expression(before, before.objective), expression(after, after.objective));
  after.variables.forEach((variable, index) => {
    const previous = before.variables[index];
    if (!previous || previous.name !== variable.name) return;
    const kind = { continuous: '连续', integer: '整数', binary: '0/1' };
    field(`${variable.name}类型`, kind[previous.kind || 'continuous'], kind[variable.kind || 'continuous']);
    field(`${variable.name}下限`, previous.lower, variable.lower);
    field(`${variable.name}上限`, previous.upper, variable.upper);
    field(`${variable.name}单位`, previous.unit, variable.unit);
  });
  const relation = { le: '≤', ge: '≥', eq: '=' };
  const constraint = (model, c) => `${expression(model, c.coefficients)} ${relation[c.relation]} ${c.rhs}`;
  const unique = (items) => new Set(items.map((c) => c.name)).size === items.length;
  if (unique(before.constraints) && unique(after.constraints)) {
    const old = new Map(before.constraints.map((c) => [c.name, c]));
    const current = new Map(after.constraints.map((c) => [c.name, c]));
    for (const c of before.constraints) if (!current.has(c.name)) changes.push(`删除限制「${c.name}」：${constraint(before, c)}`);
    for (const c of after.constraints) {
      if (!old.has(c.name)) changes.push(`新增限制「${c.name}」：${constraint(after, c)}`);
      else field(`限制「${c.name}」`, constraint(before, old.get(c.name)), constraint(after, c));
    }
  } else if (JSON.stringify(before.constraints) !== JSON.stringify(after.constraints)) changes.push('限制包含重名项，且结构或系数已修改；请展开业务限制逐项审阅。');
  const oldAssumptions = before.assumptions || [], assumptions = after.assumptions || [];
  for (const text of oldAssumptions) if (!assumptions.includes(text)) changes.push(`移除假设：${text}`);
  for (const text of assumptions) if (!oldAssumptions.includes(text)) changes.push(`新增假设：${text}`);
  return changes.length ? changes : ['数学模型没有变化；请检查本轮解释是否符合你的补充。'];
}
