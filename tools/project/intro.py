"""Shared, server-free shell and content of the public project pages."""
from html import escape
import json
from pathlib import Path
import re

from . import benchmarks, scorecard, story, vision

ROOT = Path(__file__).resolve().parents[2]
REPO = 'https://github.com/SMU-DIGA/optimize-anything'
# Page key, file stem and the label in the site navigation.
SITE = [('home', 'index', 'Home', '首页'), ('progress', 'progress', 'Progress', '进展'),
        ('roadmap', 'roadmap', 'Plan', '计划')]


def filename(key, lang):
    stem = next(stem for page, stem, _, _ in SITE if page == key)
    return stem + ('.html' if lang == 'en' else '.zh-CN.html')


def first_run(lang):
    """Show the commands of the guide, so the page and the guide cannot drift apart."""
    guide = (ROOT / 'docs' / ('guide.md' if lang == 'en' else 'guide.zh-CN.md')).read_text()
    section = guide.split('\n## First run\n' if lang == 'en' else '\n## 首次运行\n', 1)[1]
    commands = re.search(r'```sh\n(.*?)\n```', section, re.S)[1]
    # plan.js swaps these two file names when the reader changes the example.
    if (not all(word in commands for word in ('git clone', 'cargo build', ' verify '))
            or commands.count(' solve examples/production.json ') != 1 or commands.count('production.cert.json') != 2):
        raise ValueError('Review the first-run commands shown on the site')
    return escape(commands)


def render(lang, rounds, comparison, upcoming, dashboard):
    """Return each page of the site in one language, keyed as in SITE."""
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
    report = t('../rsi.en.html', '../rsi.html')
    readme = t('README.md', 'README.zh-CN.md')
    public = benchmarks.render(lang, resource('benchmarks/' + readme), report, card['families'], dashboard)
    languages = [('en', 'en', 'English'), ('zh', 'zh-CN', '中文')]
    locale = t('en', 'zh-CN')

    def shell(key, title, description, body, assets=''):
        links = ''.join(f'<a href="{filename(page, lang)}" data-page="{page}"'
                        + (' aria-current="page"' if page == key else '') + f'>{t(en, zh)}</a>'
                        for page, _, en, zh in SITE)
        switch = ''.join(f'<a lang="{code}" hreflang="{code}" href="{filename(key, other)}"'
                         + (' aria-current="page"' if lang == other else '') + f'>{name}</a>'
                         for other, code, name in languages)
        alternates = ''.join(f'\n  <link rel="alternate" hreflang="{code}" href="{filename(key, other)}">'
                             for other, code, _ in languages)
        home = '#main' if key == 'home' else filename('home', lang)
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
  <meta name="theme-color" content="#103d36">{alternates}
  <link rel="alternate" hreflang="x-default" href="{filename(key, 'en')}">
  <link rel="icon" type="image/svg+xml" href="mark.svg">
  <link rel="stylesheet" href="plan.css">
  <link rel="stylesheet" href="progress.css">
  <link rel="stylesheet" href="landing.css">{assets}
</head>
<body>
<a class="skip" href="#main">{t('Skip to main content', '跳到正文')}</a>
<header class="mast">
  <div class="mast-inner">
    <a class="wordmark" href="{home}"><img width="34" height="34" alt="" src="mark.svg">Optimize Anything</a>
    <nav id="sections" aria-label="{t('Site pages', '站内页面')}">{links}</nav>
    <div class="language" role="group" aria-label="{t('Language', '语言')}">{switch}</div>
    <a class="repo" href="{REPO}" aria-label="GitHub"><span>GitHub</span><span aria-hidden="true">↗</span></a>
  </div>
  <div class="scroll-progress" aria-hidden="true"><i id="reading-progress"></i></div>
</header>
<main id="main">
  {body}
    <footer>
      <a id="full-report" href="{report}">{t('Full RSI report', '完整 RSI 报告')} ↗</a>
      <a href="{REPO}">GitHub ↗</a>
      <a href="#main">{t('Back to top', '返回顶部')} ↑</a>
    </footer>
  </div>
</main>
<script src="plan.js"></script>
</body>
</html>
'''

    def subpage(key, name, heading, deck, content, description, assets=''):
        """A short title band, then the sections that used to follow the introduction."""
        body = f'''<div class="cover oa-page-head">
    <div class="oa-page-title">
      <p class="kicker">{name}</p>
      <h1>{heading}</h1>
      <p class="deck">{deck}</p>
    </div>
  </div>
  <div class="content">
    {content}'''
        return shell(key, heading, description, body, assets)

    guide = resource(t('guide.md#first-run', 'guide.zh-CN.md#首次运行'))
    model = json.loads((ROOT / 'examples/production.json').read_text())
    if (model['sense'] != 'max' or model['objective'] != ['3', '2']
            or [(v['kind'], v['lower'], v['upper']) for v in model['variables']]
            != [('continuous', '0', '4')] * 2
            or [(r['coefficients'], r['relation'], r['rhs']) for r in model['constraints']]
            != [(['1', '1'], 'le', '4'), (['2', '1'], 'le', '5')]):
        raise ValueError('Update the interactive example to match production.json')
    template = json.dumps(model, ensure_ascii=False, separators=(',', ':')).replace('<', r'\u003c')
    plan = resource(t('plan.md', 'plan.zh-CN.md'))
    lead = f'''<div class="progress-story oa-lead">
    {vision.render(lang, resource)}
    {vision.proof(lang, resource)}
    {story.board(lang, 'results')}
    {vision.solver_updates(lang, resource, latest)}
  </div>'''
    grid = ''.join(f'<path d="M{40+92*i} 22V214M40 {214-48*i}H424"/>' for i in range(5))
    ticks = ''.join(f'<text x="{40+i*92}" y="235">{i}</text>'
                    f'<text x="22" y="{219-48*i}">{i}</text>' for i in range(1, 5))
    money = t('Profit per day', '每日利润')
    label = t('Production plan', '每日生产计划')
    home = f'''<div class="cover">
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
            <a class="manual" href="#quickstart">{t('Run it locally', '在本机试用')} <span aria-hidden="true">↓</span></a>
          </div>
        </div>
      </div>
      {vision.demo(lang)}
    </div>
    {vision.storyline(lang)}
  </div>
  <div class="content">
    {lead}
    <section class="section" id="quickstart">
      <div class="start-grid">
        <div>
          <div class="section-heading">
            <div class="eyebrow oa-chapter"><b aria-hidden="true">▶</b>{t('Try it', '试用')}</div>
            <h2>{t('Try it here, then run it locally', '先在网页上试，再到本机运行')}</h2>
            <p>{t('Take a production plan. A factory can make four tonnes a day. A earns ¥3,000 per tonne and needs two machine hours. B earns ¥2,000 and needs one hour. Vary the hours to see the best mix.',
                  '以生产计划为例。工厂每天最多生产 4 吨。甲产品每吨利润 3,000 元，占用机器 2 小时。乙产品每吨利润 2,000 元，占用 1 小时。调整工时，看看最优产量如何变化。')}</p>
            <p>{t('Adding the two constraints gives a profit ceiling of', '把两条约束相加，得到利润上限')}
              <strong id="ceiling">¥9,000</strong>{t('. The plan reaches it, proving optimality.', '。图中的方案达到这个上限，因此是最优解。')}</p>
          </div>
          <a class="manual" href="#local-run">{t('Run this model and verify its proof', '在本地求解并复验这个模型')} ↓</a>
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
      <div class="oa-local" id="local-run">
        <div>
          <h3>{t('Run it on your machine', '在本机求解并复验')}</h3>
          <p>{t('You need Git and a recent Rust toolchain. The last command checks the certificate without repeating the search and should report',
                '需要 Git 和较新的 Rust 工具链。最后一条命令不重跑搜索，只复验证书，应返回')} <code>exact_optimal</code>{t('.', '。')}</p>
          <p>{t('Importing JSON, solving and verifying all work offline. Dictation needs Codex with audio, and conversational modeling needs a model service.',
                '导入 JSON、求解和复验都可以离线进行。口述需要支持音频的 Codex，对话建模需要配置模型服务。')}</p>
          <p id="local-model">{t('These commands solve the 5-hour model in the repository. The result should show',
                                  '这组命令求解仓库自带的 5 小时模型，输出的')} <code>objective</code> {t('as', '应为')} <code>9</code>{t(', which is ¥9,000 a day.', '，即每天 ¥9,000。')}</p>
          <a class="manual" href="{guide}">{t('First-run guide', '首次运行指南')} ↗</a>
        </div>
        <pre tabindex="0" aria-label="{t('First-run commands', '首次运行命令')}"><code id="local-commands">{first_run(lang)}</code></pre>
      </div>
    </section>'''
    title = t('Describe a problem. Get an answer with proof.', '说出问题，答案自带证明')
    description = t(f'Speak or type an optimization problem. It is modeled and solved for you, and the answer comes with a proof you can verify. For hard problems, the plan is to connect your own model, improve the algorithm with RSI and contribute it to the community.',
                    f'用语音或文字描述优化问题，自动建模和求解，答案附带可复验的证明。遇到难题，计划支持接入自己的模型，用 RSI 改进算法并自愿贡献给社区。')
    dashboard_assets = '''
  <link rel="stylesheet" href="../comparison/dashboard.css">
  <script src="../comparison/dashboard.js" defer></script>'''
    return {
        'home': shell('home', title, description, home),
        'progress': subpage(
            'progress', t('Progress', '进展'), t('How good is it, and how did it get here?', '现在到什么水平，怎么走到这里'),
            t(f'First the comparison with other solvers and what is proved about the methods, then the steps of {latest} rounds of recursive self-improvement (RSI). All results follow at the end.',
              f'先看和其他求解器的差距，以及算法本身证明了什么，再看 {latest} 轮递归自我改进（RSI）怎样一步步走来。全部评测结果放在最后。'),
            f'''<div class="progress-story oa-lead">
    {story.board(lang, 'standing')}
    {story.methods(lang)}
    {story.evolution(lang, report)}
  </div>
    {story.full(lang, comparison, scorecard.render(lang, plan, card), public, rounds, report)}''',
            t(f'Where the solver stands against other solvers, how {latest} RSI rounds got it there, and all evaluation results.',
              f'求解器与其他求解器相比的水平，{latest} 轮 RSI 的演化过程，以及全部评测结果。'),
            dashboard_assets),
        'roadmap': subpage(
            'roadmap', t('Plan', '计划'), t('Five milestones', '接下来的五项里程碑'),
            t('Two for using the assistant and three for updating the solver. Each has an acceptance test and its status today.',
              '两项关于日常使用，三项关于求解器更新。每项都写明怎样验收，以及今天做到了哪一步。'),
            f'''<div class="progress-story">
    {upcoming}
  </div>''',
            t('Five milestones for the assistant and for solver updates, each with an acceptance test and its current status.',
              '优化助手和求解器更新的五项里程碑，各有验收条件和现状。')),
    }
