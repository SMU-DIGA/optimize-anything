import assert from 'node:assert/strict';
import test from 'node:test';
import { describeModelChanges } from '../prototype/dist/model-diff.js';

const fixture = () => ({
  name: '生产安排',
  sense: 'max',
  variables: [
    { name: '甲', lower: '0', upper: '10', unit: '件' },
    { name: '乙', lower: '0', upper: '8', unit: '件', kind: 'continuous' },
  ],
  objective: ['3', '7'],
  objective_unit: '元',
  constraints: [
    { name: '总产量', coefficients: ['1', '1'], relation: 'le', rhs: '12' },
    { name: '工时', coefficients: ['2', '1'], relation: 'le', rhs: '18' },
  ],
  assumptions: ['产量可分割', '单价固定'],
});

const clone = (value) => structuredClone(value);
const lineStarting = (changes, prefix) => {
  const matches = changes.filter((line) => line.startsWith(prefix));
  assert.equal(matches.length, 1, `Expected one change starting with ${prefix}: ${changes.join('\n')}`);
  return matches[0];
};

test('distinct huge rational strings survive objective, bound and constraint comparisons exactly', () => {
  const before = fixture();
  const oldValue = '9007199254740992/7';
  const newValue = '9007199254740993/7';
  // A float-based comparison would lose this distinction.
  assert.equal(Number(oldValue.split('/')[0]), Number(newValue.split('/')[0]));
  before.objective[0] = oldValue;
  before.variables[0].upper = oldValue;
  before.constraints[0].coefficients[1] = oldValue;
  before.constraints[0].rhs = oldValue;
  const after = clone(before);
  after.objective[0] = newValue;
  after.variables[0].upper = newValue;
  after.constraints[0].coefficients[1] = newValue;
  after.constraints[0].rhs = newValue;
  const changes = describeModelChanges(before, after);
  assert.equal(changes.length, 3);
  assert.equal(lineStarting(changes, '目标表达式：'), `目标表达式：${oldValue} × 甲 + 7 × 乙 → ${newValue} × 甲 + 7 × 乙`);
  assert.equal(lineStarting(changes, '甲上限：'), `甲上限：${oldValue} → ${newValue}`);
  assert.equal(lineStarting(changes, '限制「总产量」：'), `限制「总产量」：1 × 甲 + ${oldValue} × 乙 ≤ ${oldValue} → 1 × 甲 + ${newValue} × 乙 ≤ ${newValue}`);
});

test('constraint additions, removals and coefficient/relation/rhs edits are individually reviewable', () => {
  const before = fixture();
  const after = clone(before);
  after.constraints = [
    { name: '最低订单', coefficients: ['0', '1'], relation: 'ge', rhs: '3' },
    { name: '工时', coefficients: ['3/2', '1'], relation: 'eq', rhs: '15' },
  ];
  const changes = describeModelChanges(before, after);
  assert.equal(changes.length, 3);
  assert.ok(changes.includes('删除限制「总产量」：1 × 甲 + 1 × 乙 ≤ 12'));
  assert.ok(changes.includes('新增限制「最低订单」：0 × 甲 + 1 × 乙 ≥ 3'));
  assert.ok(changes.includes('限制「工时」：2 × 甲 + 1 × 乙 ≤ 18 → 3/2 × 甲 + 1 × 乙 = 15'));
});

test('reordering uniquely named constraints alone does not invent a model change', () => {
  const before = fixture();
  const after = clone(before);
  after.constraints.reverse();
  assert.deepEqual(describeModelChanges(before, after), ['数学模型没有变化；请检查本轮解释是否符合你的补充。']);
});

test('variable reorder warns and shows objective/constraints against each model’s own names', () => {
  const before = fixture();
  const after = clone(before);
  after.variables.reverse();
  after.objective.reverse();
  after.constraints.forEach((constraint) => constraint.coefficients.reverse());
  const changes = describeModelChanges(before, after);
  assert.match(lineStarting(changes, '变量结构或顺序发生变化：'), /甲、乙 → 乙、甲。请重新审阅全部系数。/u);
  assert.equal(lineStarting(changes, '目标表达式：'), '目标表达式：3 × 甲 + 7 × 乙 → 7 × 乙 + 3 × 甲');
  assert.equal(lineStarting(changes, '限制「工时」：'), '限制「工时」：2 × 甲 + 1 × 乙 ≤ 18 → 1 × 乙 + 2 × 甲 ≤ 18');
  assert.ok(!changes.some((line) => /(?:甲|乙)(?:下限|上限|类型|单位)：/u.test(line)), 'Reordered variables must not be compared as if they were the same variable.');

  // If the caller forgets to remap coefficients, the changed association must remain visible.
  after.objective = clone(before.objective);
  assert.equal(lineStarting(describeModelChanges(before, after), '目标表达式：'), '目标表达式：3 × 甲 + 7 × 乙 → 3 × 乙 + 7 × 甲');
});

test('variable types, units, exact bounds and model metadata each appear in the review', () => {
  const before = fixture();
  const after = clone(before);
  after.name = '整数生产安排';
  after.sense = 'min';
  after.objective_unit = '千元';
  Object.assign(after.variables[0], { kind: 'integer', lower: '1/3', upper: '19/2', unit: '箱' });
  Object.assign(after.variables[1], { kind: 'binary', upper: '1' });
  assert.deepEqual(new Set(describeModelChanges(before, after)), new Set([
    '模型名称：生产安排 → 整数生产安排',
    '优化方向：最大化 → 最小化',
    '目标单位：元 → 千元',
    '甲类型：连续 → 整数',
    '甲下限：0 → 1/3',
    '甲上限：10 → 19/2',
    '甲单位：件 → 箱',
    '乙类型：连续 → 0/1',
    '乙上限：8 → 1',
  ]));
});

test('explicit continuous kind matches its default and omitted assumptions match an empty list', () => {
  const before = fixture();
  delete before.assumptions;
  const after = clone(before);
  after.variables[0].kind = 'continuous';
  after.assumptions = [];
  assert.deepEqual(describeModelChanges(before, after), ['数学模型没有变化；请检查本轮解释是否符合你的补充。']);
});

test('added and removed assumptions are reported without repeating unchanged assumptions', () => {
  const before = fixture();
  const after = clone(before);
  after.assumptions = ['单价固定', '全部订单当天交付'];
  assert.deepEqual(new Set(describeModelChanges(before, after)), new Set([
    '移除假设：产量可分割',
    '新增假设：全部订单当天交付',
  ]));
});

test('duplicate constraint names trigger an explicit review warning when edited', () => {
  const before = fixture();
  before.constraints[1].name = before.constraints[0].name;
  const after = clone(before);
  after.constraints[1].rhs = '17';
  assert.deepEqual(describeModelChanges(before, after), ['限制包含重名项，且结构或系数已修改；请展开业务限制逐项审阅。']);
});

test('initial and unchanged models give useful review guidance without mutating inputs', () => {
  const before = fixture();
  const after = clone(before);
  const snapshot = JSON.stringify({ before, after });
  assert.deepEqual(describeModelChanges(null, after), ['已建立第一个候选模型，请核对全部变量、目标和限制。']);
  assert.deepEqual(describeModelChanges(before, after), ['数学模型没有变化；请检查本轮解释是否符合你的补充。']);
  assert.equal(JSON.stringify({ before, after }), snapshot);
});
