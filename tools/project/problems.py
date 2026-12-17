"""Six problem families behind one entry point: what you might ask, and what the solver handles today."""

# The small diagrams distinguish model structure from application examples.
DIAGRAMS = {
    'linear': '''<path d="M4 4v24h25M2 14l25 13M9 3l16 26"/>
        <path d="M4 28V15l13 7 3 6Z" fill="currentColor" fill-opacity=".24" stroke="none"/>
        <circle cx="17" cy="22" r="2.5" class="dot"/>''',
    'integer': '''<path d="M4 4v24h25M6 6l21 19"/>
        <path d="M10 10v13h14" stroke-dasharray="2 3"/>
        <path d="M10 10v.01M10 17v.01M10 24v.01M17 17v.01M17 24v.01M24 24v.01" stroke-width="3.8"/>
        <circle cx="17" cy="17" r="2.5" class="dot"/>''',
    'convex': '''<g transform="rotate(-35 16 16)">
        <ellipse cx="16" cy="16" rx="15" ry="10"/><ellipse cx="16" cy="16" rx="9" ry="6"/>
        </g><circle cx="16" cy="16" r="2.5" class="dot"/>''',
    'nonconvex': '''<path d="M2 6c2 22 7 23 12 10S24 33 30 5"/>
        <circle cx="8.5" cy="23.2" r="2.5" class="dot"/>''',
    'combinatorial': '''<path d="M7 6l18 10M7 16 25 6M7 26h18"/>
        <g fill="#103d36"><circle cx="7" cy="6" r="2.8"/><circle cx="7" cy="16" r="2.8"/>
        <circle cx="7" cy="26" r="2.8"/><circle cx="25" cy="6" r="2.8"/>
        <circle cx="25" cy="16" r="2.8" class="dot"/><circle cx="25" cy="26" r="2.8"/></g>''',
    'blackbox': '''<path d="M3 9q4 22 15 7t11-9" stroke-dasharray="2 3"/>
        <circle cx="4" cy="12" r="2"/><circle cx="10" cy="20" r="2.5" class="dot"/>
        <circle cx="19" cy="15" r="2"/><circle cx="26" cy="7" r="2"/>''',
}


def families(lang, resource):
    def t(en, zh):
        return en if lang == 'en' else zh

    # The last field names what `oa solve` accepts today. Black-box methods exist only in the RSI lab.
    groups = [
        ('linear', t('Linear programming', '线性规划'),
         t('How much of each product should we make, and where should it ship?', '每种产品生产多少、运往哪里，利润最高？'),
         t('continuous linear models', '连续线性模型')),
        ('integer', t('Mixed-integer programming', '混合整数规划'),
         t('Which warehouses should open? Which projects fit the budget?', '启用哪些仓库？预算内选哪些项目？'),
         t('mixed-integer linear models', '混合整数线性模型')),
        ('convex', t('Convex optimization', '凸优化'),
         t('How should we split resources when costs are quadratic?', '成本是二次函数时，资源怎么分配？'),
         t('convex quadratic programs', '凸二次规划')),
        ('nonconvex', t('Nonconvex optimization', '非凸优化'),
         t('Which settings cost the least when there are several local minima?', '存在多个局部最优时，哪组参数成本最低？'),
         t('bounded polynomials', '有界多项式')),
        ('combinatorial', t('Combinatorial optimization', '组合优化'),
         t('Which items, assignments or routes should we choose?', '物品怎么选、任务怎么分、路线怎么走？'),
         t('knapsack, assignment, TSP and vehicle routing', '背包、指派、旅行商、车辆路径')),
        ('blackbox', t('Black-box optimization', '黑盒优化'),
         t('How do we tune the parameters when every simulation is expensive?', '每次仿真都很昂贵，参数怎么调？'), None),
    ]
    ready, later = t('Solvable today', '今天可解'), t('In research', '研究中')
    pending = t('not in the solver yet', '尚未接入求解器')
    items = ''.join(f'''<li id="family-{key}"{'' if today else ' class="oa-later"'}>
          <svg aria-hidden="true" viewBox="0 0 32 32" width="32" height="32">{DIAGRAMS[key]}</svg>
          <strong>{title}</strong><p>{t('“', '“')}{question}{t('”', '”')}</p>
          <small><b>{ready if today else later}</b>{today or pending}</small>
        </li>''' for key, title, question, today in groups)
    limits = resource(t('guide.md#examples-and-practical-limits', 'guide.zh-CN.md#示例与实际限制'))
    solvable = sum(bool(today) for *_, today in groups)
    count = t(('zero', 'one', 'two', 'three', 'four', 'five', 'six')[solvable], '零一二三四五六'[solvable])
    return f'''<div class="problem-list" id="problems" role="group" aria-labelledby="problems-title">
      <div class="problem-head">
        <h3 id="problems-title">{t('Six families of optimization problems, one entry point', '六类优化问题，一个入口')}</h3>
        <a href="#scorecard">{t('Where each family stands today', '各类问题今天做到哪一步')} ↓</a>
      </div>
      <ul>{items}</ul>
      <p class="oa-foot">{t(f'The command line already solves the first {count} and exports a certificate for each answer, at limited scale. <a href="{limits}">See the limits ↗</a> Black-box optimization is still evaluated in the lab.',
           f'前{count}类今天已能在命令行求解并导出证书，规模有限，<a href="{limits}">上限见使用指南 ↗</a>。黑盒优化还在实验室评测。')}</p>
    </div>'''
