"""Classic applications, with links to the evidence available for each family."""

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


def families(lang):
    def t(en, zh):
        return en if lang == 'en' else zh

    groups = [
        ('linear', t('Linear programming', '线性规划'),
         t('Production planning and transport', '生产计划、运输分配'),
         t('How much should a factory produce with limited machine hours? The CLI can check a plan and its optimality certificate for supported linear models.',
           '机器工时有限，工厂每天该生产多少产品？对支持的线性模型，命令行工具可以核验方案和最优性证书。'),
         [('example', t('Try a production plan', '调整生产计划')), ('benchmarks', 'Netlib LP')]),
        ('integer', t('Mixed-integer programming', '混合整数规划'),
         t('Facility location and project selection', '设施选址、项目选择'),
         t('Which sites should open, and how much should each supply? The CLI supports small mixed-integer linear models. Our experiments test how tightly we can bound the cost when search stops early.',
           '哪些站点该启用，各供应多少货物？命令行工具支持小型混合整数线性模型。实验在检验搜索提前结束时，成本下界能有多紧。'),
         [('round-10', t('Integer bounds', '整数规划下界')), ('benchmarks', 'MIPLIB')]),
        ('convex', t('Convex optimization', '凸优化'),
         t('Portfolio allocation and least squares', '投资组合、最小二乘拟合'),
         t('How can we minimize risk at a target return? Current support covers small convex quadratic programs. The CLI checks optimality conditions for up to eight variables.',
           '给定目标收益，如何把风险降到最低？目前从小型凸二次规划做起，命令行工具可核验最多 8 个变量的最优性条件。'),
         [('sweep-qp', t('Quadratic tests', '二次规划实验')), ('benchmarks', 'Maros–Mészáros')]),
        ('nonconvex', t('Nonconvex optimization', '非凸优化'),
         t('Engineering design and process optimization', '工程设计、工艺优化'),
         t('Could a different design beat the best one found so far? We test bounded polynomials. A feasible design may still lack a global optimality proof.',
           '还有其他设计能超越当前方案吗？我们在有界多项式模型上做实验。找到可行设计后，还需要全局界来说明改进空间。'),
         [('sweep-poly', t('Global bounds', '全局界实验')), ('proof-example', t('A proof example', '证明示例'))]),
        ('combinatorial', t('Combinatorial optimization', '组合优化'),
         t('Packing, assignment, scheduling and routing', '装填、指派、调度、路径规划'),
         t('Which jobs go to which machines, and in what order? The CLI handles small knapsack, assignment and tour problems. Research also covers scheduling and routing heuristics.',
           '任务怎么分配给机器，按什么顺序执行？命令行工具能处理小型背包、指派和旅行商问题。研究还包括调度和路径规划的启发式算法。'),
         [('discrete', t('Explore discrete problems', '查看组合优化实验')), ('tracks', t('Compare methods', '方法对比'))]),
        ('blackbox', t('Black-box optimization', '黑盒优化'),
         t('Parameter tuning and simulation', '参数调优、仿真寻优'),
         t('Which settings work best when each simulation is expensive? We compare search methods using the same number of evaluations. These experiments measure solution quality without proving a global optimum.',
           '每次仿真都很昂贵，怎样找到表现更好的参数？实验给每种方法相同的评估次数，比较解的质量。结果不提供全局最优证明。'),
         [('sweep-bbob', t('COCO / BBOB results', 'COCO / BBOB 实验'))]),
    ]
    rows = []
    for key, title, examples, scope, evidence in groups:
        links = ''.join(f'<a href="#{anchor}">{label} ↓</a>' for anchor,label in evidence)
        rows.append(f'''<details id="family-{key}" class="problem">
        <summary>
          <svg aria-hidden="true" viewBox="0 0 32 32" width="32" height="32">{DIAGRAMS[key]}</svg>
          <span><strong>{title}</strong><small>{examples}</small></span>
        </summary>
        <div class="problem-info"><p>{scope}</p><div>{links}</div></div>
      </details>''')
    return f'''<section class="problem-list" id="problems" aria-labelledby="problems-title">
      <h2 id="problems-title">{t('Classic optimization problems', '经典优化场景')}</h2>
      <p>{t('Select a family to see current support and experiments.', '展开每类问题，了解当前支持范围与实验进展。')}</p>
      {''.join(rows)}
    </section>'''


def discrete(lang, routes):
    def t(en, zh):
        return en if lang == 'en' else zh

    return f'''<details class="oa-chapter" id="discrete">
      <summary>{t('Combinatorial optimization · Packing, assignment, scheduling and routing', '组合优化 · 装填、指派、调度与路径规划')}</summary>
      <div class="discrete-studies">
        <p>{t('For each problem we check feasibility first. We report the quality of a heuristic solution separately from any proof that limits how much it can improve.',
              '各类问题先检查方案能否执行，再分别报告启发式解的质量，以及能否证明最多还能改进多少。')}</p>
        <a href="#round-5">{t('Knapsack', '背包选择')} ↗</a>
        <a href="#round-8">{t('Integer packing', '整数装填')} ↗</a>
        <a href="#tracks">{t('Assignment and traveling salesperson', '指派与旅行商')} ↗</a>
        <a href="#sweep-schedule">{t('Project scheduling', '项目调度')} ↗</a>
        <a href="#cvrp">{t('Vehicle routing', '车辆路径')} ↗</a>
        <details class="route-evidence">
          <summary>{t('Vehicle routing · CVRPLIB X results and route checks', '车辆路径 · CVRPLIB X 结果与路线核验')}</summary>
          {routes}
        </details>
      </div>
    </details>'''
