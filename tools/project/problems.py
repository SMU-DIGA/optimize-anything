"""One example for each research direction."""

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
        ('linear', t('Linear programming', '线性规划'), t('Production planning', '生产计划')),
        ('integer', t('Mixed-integer programming', '混合整数规划'), t('Facility location', '设施选址')),
        ('convex', t('Convex optimization', '凸优化'), t('Portfolio allocation', '投资组合配置')),
        ('nonconvex', t('Nonconvex optimization', '非凸优化'), t('Engineering design', '工程设计')),
        ('combinatorial', t('Combinatorial optimization', '组合优化'), t('Job scheduling', '任务调度')),
        ('blackbox', t('Black-box optimization', '黑盒优化'), t('Simulation tuning', '仿真调参')),
    ]
    items = ''.join(f'''<li id="family-{key}">
          <svg aria-hidden="true" viewBox="0 0 32 32" width="32" height="32">{DIAGRAMS[key]}</svg>
          <span><strong>{title}</strong><small>{example}</small></span>
        </li>''' for key, title, example in groups)
    return f'''<div class="problem-list" id="problems" role="group" aria-labelledby="problems-title">
      <div class="problem-head">
        <h3 id="problems-title"><span>{t('Research scope', '研究范围')}</span>{t('One entry point, with six problem families as the goal', '一个入口，目标覆盖六类问题')}</h3>
        <a href="#scorecard">{t('Where each family stands today', '各类问题今天做到哪一步')} ↓</a>
      </div>
      <ul>{items}</ul>
    </div>'''
