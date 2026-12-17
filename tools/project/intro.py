"""Shared, server-free introduction to the two public project pages."""
import json
from pathlib import Path

from . import benchmarks, problems, scorecard, vision

ROOT = Path(__file__).resolve().parents[2]
REPO = 'https://github.com/SMU-DIGA/optimize-anything'


def render(lang, progress, dashboard):
    def t(en, zh):
        return en if lang == 'en' else zh

    def resource(path):
        return f'{REPO}/blob/main/docs/{path}'

    guide = resource(t('guide.md#first-run', 'guide.zh-CN.md#首次运行'))
    readme = t('README.md', 'README.zh-CN.md')
    model = json.loads((ROOT / 'examples/production.json').read_text())
    if (model['sense'] != 'max' or model['objective'] != ['3', '2']
            or [(v['kind'], v['lower'], v['upper']) for v in model['variables']]
            != [('continuous', '0', '4')] * 2
            or [(r['coefficients'], r['relation'], r['rhs']) for r in model['constraints']]
            != [(['1', '1'], 'le', '4'), (['2', '1'], 'le', '5')]):
        raise ValueError('Update the interactive example to match production.json')
    template = json.dumps(model, ensure_ascii=False, separators=(',', ':')).replace('<', r'\u003c')
    plan = resource(t('plan.md', 'plan.zh-CN.md'))
    card = scorecard.measure()
    latest = card['latest_round']
    lead = f'''<div class="progress-story oa-lead">
    {vision.render(lang, resource)}
    {vision.solver_updates(lang, resource, latest)}
    {scorecard.render(lang, plan, card)}
  </div>'''
    nav = [('vision', 'Use', '使用'), ('solver-updates', 'Improve', '共建'),
           ('scorecard', 'Scores', '评测'), ('benchmarks', 'Time', '时限'),
           ('progress', 'Rounds', '进展'), ('gap', 'Solvers', '对照'),
           ('next', 'Plan', '计划'), ('quickstart', 'Try it', '试用')]
    report = t('../rsi.en.html', '../rsi.html')
    public = benchmarks.render(lang, resource('benchmarks/' + readme), report, card['families'], dashboard)
    links = ''.join(f'<a href="#{key}">{t(en, zh)}</a>' for key, en, zh in nav)
    languages = ''.join(
        f'<a lang="{locale}" hreflang="{locale}" href="{page}"'
        + (' aria-current="page"' if lang == key else '') + f'>{name}</a>'
        for key, locale, page, name in [('en', 'en', 'index.html', 'English'),
                                         ('zh', 'zh-CN', 'index.zh-CN.html', '中文')])
    grid = ''.join(f'<path d="M{40+92*i} 22V214M40 {214-48*i}H424"/>' for i in range(5))
    ticks = ''.join(f'<text x="{40+i*92}" y="235">{i}</text>'
                    f'<text x="22" y="{219-48*i}">{i}</text>' for i in range(1, 5))
    money = t('Profit per day', '每日利润')
    label = t('Production plan', '每日生产计划')
    title = t('Describe a problem. Get an answer with proof.', '说出问题，答案自带证明')
    description = t(f'Speak or type an optimization problem. It is modeled and solved for you, and the answer comes with a proof you can verify. For hard problems, the plan is to connect your own model, improve the algorithm with RSI and contribute it to the community. See {latest} RSI rounds.',
                    f'用语音或文字描述优化问题，自动建模和求解，答案附带可复验的证明。遇到难题，计划支持接入自己的模型，用 RSI 改进算法并自愿贡献给社区。了解 {latest} 轮 RSI 实验。')
    locale = t('en', 'zh-CN')
    return f'''<!doctype html>
<html lang="{locale}">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Optimize Anything · {title}</title>
  <meta name="description" content="{description}">
  <meta property="og:title" content="Optimize Anything · {title}">
  <meta property="og:description" content="{description}">
  <meta property="og:type" content="website">
  <meta name="theme-color" content="#103d36">
  <link rel="alternate" hreflang="en" href="index.html">
  <link rel="alternate" hreflang="zh-CN" href="index.zh-CN.html">
  <link rel="alternate" hreflang="x-default" href="index.html">
  <link rel="icon" type="image/svg+xml" href="mark.svg">
  <link rel="stylesheet" href="plan.css">
  <link rel="stylesheet" href="progress.css">
  <link rel="stylesheet" href="landing.css">
  <link rel="stylesheet" href="../comparison/dashboard.css">
  <script src="../comparison/dashboard.js" defer></script>
</head>
<body>
<a class="skip" href="#main">{t('Skip to main content', '跳到正文')}</a>
<header class="mast">
  <div class="mast-inner">
    <a class="wordmark" href="#main"><img width="34" height="34" alt="" src="mark.svg">Optimize Anything</a>
    <nav id="sections" aria-label="{t('On this page', '章节导航')}">{links}</nav>
    <div class="language" role="group" aria-label="{t('Language', '语言')}">{languages}</div>
    <a class="repo" href="{REPO}" aria-label="GitHub"><span>GitHub</span><span aria-hidden="true">↗</span></a>
  </div>
  <div class="scroll-progress" aria-hidden="true"><i id="reading-progress"></i></div>
</header>
<main id="main">
  <div class="cover">
    <div class="opening">
      <div class="pitch">
        <p class="kicker">{t('Research prototype', '优化助手 · 研究原型')}</p>
        <h1>{t('Describe a problem.', '说出问题，')}<br><em>{t('Get an answer<br>with proof.', '答案自带证明。')}</em></h1>
        <p class="deck">{t('Speak or type your request. You need no modeling skills and no solver to choose. Each answer comes with evidence you can verify yourself and states plainly what remains unproven. For a hard problem, connect your own model to improve the algorithm, then share it if you wish.',
          '用语音或文字描述需求，不用懂建模，也不用选求解器。答案附带可以独立复验的证明，证明不了的地方会如实标明。遇到难题，接入你自己的模型改进算法，好的改进可以贡献给所有人。')}</p>
        <div class="actions">
          <a class="button primary" href="#vision">{t('Try an example', '试算一个问题')} <span aria-hidden="true">↓</span></a>
          <div class="manuals">
            <a class="manual" href="#solver-updates">{t('When a problem is hard', '难题如何改进算法')} <span aria-hidden="true">↓</span></a>
            <a class="manual" href="#gap">{t('HiGHS and COPT comparison', 'HiGHS 与 COPT 对照')} <span aria-hidden="true">↓</span></a>
          </div>
        </div>
      </div>
      {vision.demo(lang)}
    </div>
    {vision.pillars(lang, resource)}
    {problems.families(lang)}
  </div>
  <div class="content">
    {lead}
    {public}
    {progress}
    <section class="section" id="quickstart">
      <div class="start-grid">
        <div>
          <div class="section-heading">
            <div class="eyebrow">{t('Interactive example', '交互示例')}</div>
            <h2>{t('How do we know this plan is optimal?', '怎么知道生产计划已经最优？')}</h2>
            <p>{t('A factory can make four tonnes a day. A earns ¥3,000 per tonne and needs two machine hours. B earns ¥2,000 and needs one hour. Vary the hours to see the best mix.',
                  '工厂每天最多生产 4 吨。甲产品每吨利润 3,000 元，占用机器 2 小时。乙产品每吨利润 2,000 元，占用 1 小时。调整工时，看看最优产量如何变化。')}</p>
            <p>{t('Adding the two constraints gives a profit ceiling of', '把两条约束相加，得到利润上限')}
              <strong id="ceiling">¥9,000</strong>{t('. The plan reaches it, proving optimality.', '。图中的方案达到这个上限，因此是最优解。')}</p>
          </div>
          <a class="manual" href="{guide}">{t('Run the example and verify its proof', '在本地求解并复验证书')} ↗</a>
        </div>
      <figure class="planner" id="example" aria-labelledby="plan-title">
        <figcaption>
          <div><h2 id="plan-title">{label}</h2><span id="mix">{t('A 1 t · B 3 t', '甲 1 吨 · 乙 3 吨')}</span></div>
          <div class="payoff"><span>{money}</span><output id="daily" for="hours">¥9,000</output></div>
        </figcaption>
        <svg viewBox="0 0 460 246" role="img" aria-labelledby="plot-label">
          <title id="plot-label">{t('A and B output in tonnes. The maximum occurs at A = 1 and B = 3.', '横轴为甲的吨数，纵轴为乙的吨数。甲 1 吨、乙 3 吨时利润最大。')}</title>
          <defs>
            <pattern id="hatch" width="7" height="7" patternUnits="userSpaceOnUse" patternTransform="rotate(32)"><path d="M0 0V7" stroke="#9de9cd" stroke-opacity=".38" stroke-width="2"/></pattern>
          </defs>
          <g stroke="#36605c" fill="none" stroke-width=".8">{grid}</g>
          <path id="feasible" d="M40 214H270L132 70L40 22Z" fill="#207762"/>
          <path id="stripes" d="M40 214H270L132 70L40 22Z" fill="url(#hatch)"/>
          <path d="M40 22L408 214" stroke="#a4f0c9" stroke-width="2.5" fill="none"/>
          <path id="machine" d="M86 22L270 214" stroke="#fff7dd" stroke-width="2.5" fill="none"/>
          <path d="M40 10V214H428" fill="none" stroke="#83aba1"/>
          <g fill="#b9d3ce" font-size="14" text-anchor="middle">{ticks}<text x="25" y="235">0</text><text x="442" y="219">{t('A', '甲')}</text><text x="40" y="14">{t('B', '乙')}</text></g>
          <path id="projection" d="M40 70H132V214" fill="none" stroke="#ffd198" stroke-dasharray="4 5"/>
          <g id="best" transform="translate(132 70)">
            <circle r="14" fill="#ffbb76" fill-opacity=".20"/><circle r="7" fill="#ffbb76" stroke="#153d36" stroke-width="2"/>
            <text id="coords" x="18" y="-6" fill="#ffcf98" stroke="#103e39" stroke-width="5" paint-order="stroke" font-size="17" font-weight="600">(1, 3)</text>
          </g>
        </svg>
        <div class="legend-lp"><span>x + y ≤ 4</span><span id="hours-constraint">2x + y ≤ 5</span></div>
        <div class="hours-control" hidden>
          <label for="hours">{t('Machine hours', '机器工时')}</label>
          <input type="range" id="hours" min="4" max="8" value="5" step=".5" aria-describedby="proof-equation">
          <output for="hours" id="hour-value">5 h</output>
        </div>
        <div class="visual-note">
          <span id="proof-equation">3x + 2y ≤ 4 + 5 = 9</span>
          <a id="save-example" href="../../examples/production.json" download="production.json">{t('Download model', '下载当前模型')} ↓</a>
        </div>
        <script id="example-model" type="application/json">{template}</script>
      </figure>
      </div>
    </section>
    <footer>
      <a href="{report}">{t('Full RSI report', '完整 RSI 报告')} ↗</a>
      <a href="{REPO}">GitHub ↗</a>
      <a href="#main">{t('Back to top', '返回顶部')} ↑</a>
    </footer>
  </div>
</main>
<script src="plan.js"></script>
</body>
</html>
'''
