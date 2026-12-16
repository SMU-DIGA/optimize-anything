"""Public interfaces compared with the COPT 9.0 manuals, independent of timings."""
from html import escape

GUIDE = 'https://guide.coap.online/copt/{lang}-doc/'
REPO = 'https://github.com/SMU-DIGA/optimize-anything/blob/8cb26f0ddbdabe4dca4158e734569f0fdbefba34/'
CLI = 'crates/optimize-cli/src/lib.rs#L371-L449'
SCHEMA = 'crates/solver-core/src/lib.rs#L75-L105'
PROBLEMS = 'crates/prototype-api/src/optimization.rs#L27-L43'
GUARANTEES = {'en': 'docs/optimization-guarantees.en.md', 'zh': 'docs/optimization-guarantees.md'}


def render(lang):
    """Render a standalone three-column table with product and CLI sources on each row."""
    if lang not in GUARANTEES:
        raise ValueError('Expected en or zh')

    def t(en, zh):
        return escape(en if lang == 'en' else zh)

    partial = t('Partial', '部分支持')
    absent = t('No CLI option', '无公开入口')
    untested = t('Untested', '未实测')

    def row(page, feature, source, status, current, action):
        manual = GUIDE.format(lang=lang) + page + '.html'
        return (f'<tr><th scope="row"><a href="{manual}">{feature}</a></th>'
                f'<td><a href="{REPO}{source}">{status}</a> · {current}</td><td>{action}</td></tr>')

    rows = [
        row('fileformats', t('LP, MPS and gzip input', 'LP、MPS 及压缩模型导入'), CLI, partial,
            t('The CLI reads JSON and a subset of uncompressed linear MPS.',
              '支持 JSON 以及部分未压缩的线性 MPS 文件。'),
            t('Add bounded gzip decoding and LP import. Cross-check objectives, bounds and variable types.',
              '限制解压后文件大小，增加 LP 文件导入，逐项核对目标、边界和变量类型。')),
        row('infeasible', t('Irreducible conflicts (IIS) and feasibility relaxation', '不可约不可行子系统（IIS）与可行性松弛'),
            GUARANTEES[lang], partial,
            t('Some models have infeasibility proofs. The CLI does not extract an IIS or price repairs.',
              '部分模型可证明无解，尚不能提取 IIS 或计算放宽约束的代价。'),
            t('Identify conflicting rows and bounds. Verify that removing any one restores feasibility.',
              '定位冲突的约束和变量界，逐一验证删去其中任一项后子系统可行。')),
        row('mipstart', t('User-supplied MIP starts', '用户指定整数初始解'), CLI, absent,
            t('Solving cannot start from a supplied assignment.',
              '求解时无法传入已有的变量取值。'),
            t('Validate a previous plan against the new model and measure time to the first feasible solution.',
              '用新模型验证旧方案，测量首次找到可行解的耗时。')),
        row('callback', t('MIP callbacks, lazy constraints and user cuts', '整数搜索回调、惰性约束和用户割'), CLI, absent,
            t('Users cannot inspect search nodes or inject cuts during a solve.',
              '用户无法通过回调查看搜索节点或在求解中追加割平面。'),
            t('Stream incumbent and bound changes first. Require a validity check for each submitted cut.',
              '先输出可行解和全局界的变化，再为每条外部割平面增加有效性检查。')),
        row('constant', t('Indicator constraints and SOS1/SOS2', '指示约束和特殊有序集 SOS1/SOS2'), SCHEMA, absent,
            t('The linear schema accepts rows and variable bounds without native indicator or SOS fields.',
              '线性模型可写普通约束和变量界，缺少指示约束与特殊有序集字段。'),
            t('Add explicit types and verify the original logic after any reformulation.',
              '添加原生类型，在模型转换后按原始逻辑复核候选解。')),
        row('multiobj', t('Weighted and hierarchical linear objectives', '线性多目标加权与分层优化'), SCHEMA, absent,
            t('The model has one objective vector. Users supply their own weighted sum.',
              '模型只接收一个目标向量，加权和需自行计算。'),
            t('Solve by priority and certify that later stages preserve the earlier optima.',
              '按优先级逐层求解，验证后续求解保留了前序最优值。')),
        row('solutionpool', t('MIP solution pool', '整数规划解池'), CLI, absent,
            t('There is no option to retrieve a list of alternative feasible plans.',
              '没有批量获取备选可行方案的选项。'),
            t('Retain distinct plans under a memory limit and verify each plan separately.',
              '在内存预算内保留不同方案，逐个核验可行性。')),
        row('intro', t('Quadratic objectives and constraints', '二次目标与二次约束'), GUARANTEES[lang], partial,
            t('Quadratic objectives and bounded polynomial constraints allow up to eight variables.',
              '二次目标和有界多项式约束最多支持 8 个变量。'),
            t('Add sparse quadratic rows. Compare primal residuals and global bounds on the same QPLIB inputs.',
              '增加稀疏二次约束，在同一批 QPLIB 输入上比较原始可行性残差和全局界。')),
        row('intro', t('Second-order cones, exponential cones and SDP', '二阶锥、指数锥与半定规划'), PROBLEMS, absent,
            t('The model schema has no cone or positive semidefinite matrix variable type.',
              '模型缺少锥约束和半正定矩阵变量类型。'),
            t('Start with second-order cones and check primal and dual cone membership independently.',
              '先支持二阶锥，分别检查原始解和对偶解是否落在对应锥内。')),
        row('modeling', t('Nonlinear expressions including exp and log', '含指数、对数的非线性表达式'),
            'crates/solver-global/src/lib.rs#L17-L55', partial,
            t('The nonlinear path accepts bounded polynomials of degree up to eight.',
              '非线性路径支持有界域上总次数不超过 8 的多项式。'),
            t('Implement interval bounds for exp and log. Test invalid domains and separate local from global claims.',
              '实现指数与对数的区间界，测试定义域错误，分别报告局部结果和全局保证。')),
        row('intro', t('GPU barrier and first-order methods for LP', '线性规划 GPU 内点法与一阶算法'), CLI, untested,
            t('The CLI has no GPU selector. This comparison measures no GPU speedup.',
              'CLI 未提供 GPU 选择开关，本次未测 GPU 加速比。'),
            t('Test large sparse LPs on the same machine, including transfer and certificate verification time.',
              '在同机上测试大型稀疏 LP，计入数据传输和证书核验时间。')),
    ]
    columns = [t('COPT 9.0 manual', 'COPT 9.0 官方手册'), t('Release CLI', '当前发布版 CLI'),
               t('What to build and test', '改进与验证建议')]
    head = ''.join(f'<th scope="col">{label}</th>' for label in columns)
    return (f'<div class="scroll"><table><thead><tr>{head}</tr></thead>'
            f'<tbody>{"".join(rows)}</tbody></table></div>')
