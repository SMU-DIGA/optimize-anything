// Reusable business models. Expected objectives are regression oracles, never shown as computed results.
const strings = (values) => values.map(String);
const variable = (name, upper, unit, kind = 'continuous') => ({ name, lower: '0', upper: String(upper), unit, kind });
const row = (name, coefficients, relation, rhs) => ({ name, coefficients: strings(coefficients), relation, rhs: String(rhs) });

const supply = [20, 30, 25];
const demand = [10, 20, 25, 20];
const warehouses = ['北仓', '东仓', '南仓'];
const destinations = ['甲店', '乙店', '丙店', '丁店'];
const transport = {
  name: '三仓四店 · 最低配送成本', sense: 'min',
  variables: warehouses.flatMap((warehouse, i) => destinations.map((destination, j) => variable(`${warehouse} → ${destination}`, Math.min(supply[i], demand[j]), '吨'))),
  objective: strings([2, 4, 5, 2, 3, 1, 3, 6, 4, 3, 2, 5]),
  constraints: [
    ...warehouses.map((name, i) => row(`${name}库存`, Array.from({ length: 12 }, (_, k) => Number(Math.floor(k / 4) === i)), 'le', supply[i])),
    ...destinations.map((name, j) => row(`${name}需求`, Array.from({ length: 12 }, (_, k) => Number(k % 4 === j)), 'ge', demand[j])),
  ],
  objective_unit: '百元',
  assumptions: ['决策是各仓库向各门店配送的吨数，允许小数。', '三仓库存分别为 20、30、25 吨；四店至少需要 10、20、25、20 吨。', '全部路线可用；运输成本与吨数成正比，不计固定启运费用。', '每条路线的上限取对应库存与需求的较小值；数据均为精确值。'],
};

const production = {
  name: '八产品 · 有限资源生产组合', sense: 'max',
  variables: [20, 18, 16, 15, 25, 12, 10, 20].map((upper, i) => variable(`产品 ${String.fromCharCode(65 + i)}`, upper, '吨/周')),
  objective: strings([18, 25, 22, 32, 16, 28, 35, 24]),
  constraints: [row('工时预算', [2, 3, 2, 4, 1, 3, 4, 2], 'le', 120), row('设备机时', [1, 2, 3, 2, 1, 4, 3, 2], 'le', 100), row('原料储量', [3, 2, 4, 5, 2, 3, 6, 3], 'le', 180)],
  objective_unit: '千元/周',
  assumptions: ['八种散装产品产量均为连续量；上界分别对应本周销量上限。', '单位利润分别为 18、25、22、32、16、28、35、24 千元/吨。', '工时、设备机时与原料消耗均与产量线性相关，没有固定开机成本。', '允许小数产量；若业务要求整批生产，请将变量类型改为整数再求解。'],
};

const projectCosts = [4, 6, 5, 7, 3, 8, 4, 6, 9, 5, 7, 4];
const projects = {
  name: '十二项目 · 预算内投资组合', sense: 'max',
  variables: projectCosts.map((_, i) => variable(`项目 ${String.fromCharCode(65 + i)}`, 1, '是否选择', 'binary')),
  objective: strings([8, 13, 10, 16, 6, 17, 9, 12, 20, 11, 15, 8]),
  constraints: [
    row('投资预算（百万元）', projectCosts, 'le', 32),
    row('最多并行 6 项', Array(12).fill(1), 'le', 6),
    row('E 依赖 A', [-1, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0], 'le', 0),
    row('J 依赖 C', [0, 0, -1, 0, 0, 0, 0, 0, 0, 1, 0, 0], 'le', 0),
    row('D 与 H 互斥', [0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 0], 'le', 1),
  ],
  objective_unit: '收益分',
  assumptions: ['每个项目必须完整选择或不选，0 表示不选、1 表示选择，不能用小数代替。', '预算最多 32 百万元，同时推进的项目不超过 6 个。', '选择 E 必须选择 A；选择 J 必须选择 C；D 与 H 不能同时选择。', '收益分是事先给定的加性评分，不代表已实现的现金收益。可能存在多个同样好的方案。'],
};

const facilityCapacities = [30, 25, 40, 35];
const facilityDemand = [5, 8, 7, 6, 9, 10];
const facilityCosts = [[2, 4, 6, 8, 3, 6], [5, 2, 4, 3, 6, 5], [4, 5, 2, 6, 3, 2], [7, 4, 5, 2, 5, 3]];
const facility = {
  name: '仓库启用与六店配送 · 固定费与运费联合优化', sense: 'min',
  variables: [
    ...facilityCapacities.map((_, i) => variable(`启用仓库 ${i + 1}`, 1, '是否启用', 'binary')),
    ...facilityCapacities.flatMap((_, i) => facilityDemand.map((amount, j) => variable(`仓 ${i + 1} → 店 ${j + 1}`, amount, '吨'))),
  ],
  objective: strings([30, 20, 25, 35, ...facilityCosts.flat()]),
  constraints: [
    ...facilityCapacities.map((capacity, i) => row(`仓库 ${i + 1} 启用后容量`, Array.from({ length: 28 }, (_, k) => k === i ? -capacity : k >= 4 && Math.floor((k - 4) / 6) === i ? 1 : 0), 'le', 0)),
    ...facilityDemand.map((amount, j) => row(`门店 ${j + 1} 精确需求`, Array.from({ length: 28 }, (_, k) => Number(k >= 4 && (k - 4) % 6 === j)), 'eq', amount)),
  ],
  objective_unit: '百元',
  assumptions: ['四个仓库只有启用后才能配送；启用是 0/1 决策，配送量为连续吨数。', '四仓容量为 30、25、40、35 吨，启用固定费为 30、20、25、35 百元。', '六店需求分别为 5、8、7、6、9、10 吨，每家必须精确满足，不接受缺货或超配。', '总成本包含所启用仓库的固定费与各路线线性运费；没有跨仓转运。'],
};

const smallProduction = {
  name: '每日产量规划', sense: 'max',
  variables: [variable('甲产量', 4, '吨/天'), variable('乙产量', 4, '吨/天')],
  objective: ['3', '2'],
  constraints: [row('每日处理量', [1, 1], 'le', 4), row('设备运行时间', [2, 1], 'le', 5)],
  objective_unit: '千元/天',
  assumptions: ['产量允许小数；全部产品可以售出。', '利润为恒定净利润；模型覆盖一天。', '处理量与设备时间都是必须满足的硬限制。', '所有输入数字按精确值理解。'],
};

export const EXAMPLES = [
  {
    id: 'transport', title: '多仓配送 · 12 个变量', category: '运输 LP', model: transport, expectedObjective: '140',
    description: '从 3 个仓库向 4 家门店配货，在满足库存与需求的同时，使总运输成本最低。',
    facts: ['3 个仓库', '4 个目的地', '75 吨需求'],
    prompt: '三个仓库的库存分别为：北仓 20 吨、东仓 30 吨、南仓 25 吨。甲、乙、丙、丁四店至少需要 10、20、25、20 吨。每吨运输成本（百元）按门店顺序为：北仓 [2,4,5,2]，东仓 [3,1,3,6]，南仓 [4,3,2,5]。允许小数吨数，求总成本最低的配送方案。完整模型已载入，可直接求解。',
  },
  {
    id: 'production', title: '多产品生产 · 8 个变量', category: '生产 LP', model: production, expectedObjective: '15095/11',
    description: '协调工时、设备和原料三项资源，为 8 种产品分配产量，并遵守各自销量上限。',
    facts: ['8 种产品', '3 类资源', '精确分数解'],
    prompt: '安排 8 种散装产品 A–H 的周产量，使净利润最高。各产品销量上限和单位利润、三类资源消耗系数已写入下方模型。本周工时不超过 120，设备机时不超过 100，原料不超过 180；产量允许小数。请检查模型与假设后直接求解。',
  },
  {
    id: 'projects', title: '项目选择 · 12 个二元变量', category: '0/1 整数规划', model: projects, expectedObjective: '70',
    description: '从 12 个项目中做完整选择，同时满足预算、并行数量、前置依赖和互斥关系。',
    facts: ['12 个项目', '预算 32 百万元', '依赖与互斥'],
    prompt: '在 12 个候选项目 A–L 中选择本期实施项目。预算不超过 32 百万元，最多同时推进 6 项。E 依赖 A，J 依赖 C，D 和 H 互斥。费用和收益分已经写入模型。每个项目只能完整选择或不选，目标是总收益分最高。',
  },
  {
    id: 'facility', title: '仓库选址与配送 · 28 个混合变量', category: '混合整数规划', model: facility, expectedObjective: '160',
    description: '同时决定启用哪些仓库、各路线配送多少货物，在满足 6 家门店需求的同时控制固定费和运输费。',
    facts: ['4 个启用开关', '24 条配送路线', '固定费 + 运费'],
    prompt: '四个候选仓库的容量分别为 30、25、40、35 吨，启用费为 30、20、25、35 百元。六家门店需要 5、8、7、6、9、10 吨，每家精确满足需求。只有启用仓库才能从该仓配送；配送量允许小数。四组路线成本已载入模型，同时决定仓库启用与配送量，使固定费和运费总和最低。',
  },
  {
    id: 'small-production', title: '入门产量 · 2 个变量', category: '入门 LP', model: smallProduction, expectedObjective: '9',
    description: '两种产品共享处理量和设备工时，适合手工检查模型与最优性依据。',
    facts: ['2 种产品', '2 项限制', '可手工复核'],
    prompt: '安排甲、乙两种产品的每日产量，让净利润最高。甲利润=3；乙利润=2；总产量=4；甲工时=2；乙工时=1；总工时=5。利润单位：千元/吨，产量单位：吨/天，工时单位：小时/天。产量允许小数，全部可售，两个资源上限都是硬约束。',
  },
];

export const DEFAULT_EXAMPLE_ID = 'transport';
