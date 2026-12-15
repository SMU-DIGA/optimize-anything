"""Shared, server-free introduction to the two public project pages."""
from html import escape
import json
from pathlib import Path

from . import benchmarks, problems
from .mission import mission

ROOT = Path(__file__).resolve().parents[2]
REPO = 'https://github.com/SMU-DIGA/optimize-anything'
COMMANDS = f"""git clone {REPO}.git
cd optimize-anything
cargo build --locked -p optimize-cli --bin oa
./target/debug/oa solve examples/production.json --output production-proof.json
./target/debug/oa verify production-proof.json --json"""


def introduction(lang, progress, latest, impact, validation):
    def t(en, zh):
        return en if lang == 'en' else zh

    def resource(path):
        return f'{REPO}/blob/main/docs/{path}'

    guide = resource(t('guide.md', 'guide.zh-CN.md'))
    readme = t('README.md', 'README.zh-CN.md')
    public = benchmarks.render(lang, resource('benchmarks/' + readme))
    routes = benchmarks.routing(lang, resource('benchmarks/cvrp/' + readme))
    guarantees = resource(t('optimization-guarantees.en.md', 'optimization-guarantees.md'))
    model = json.loads((ROOT / 'examples/production.json').read_text())
    if (model['sense'] != 'max' or model['objective'] != ['3', '2']
            or [(v['kind'], v['lower'], v['upper']) for v in model['variables']]
            != [('continuous', '0', '4')] * 2
            or [(r['coefficients'], r['relation'], r['rhs']) for r in model['constraints']]
            != [(['1', '1'], 'le', '4'), (['2', '1'], 'le', '5')]):
        raise ValueError('Update the interactive example to match production.json')
    template = json.dumps(model, ensure_ascii=False, separators=(',', ':')).replace('<', r'\u003c')
    nav = [('problems', 'Problems', '经典场景'), ('benchmarks', 'Benchmarks', '公开基准'),
           ('progress', 'RSI rounds', '逐轮进展'), ('gap', 'Solver gap', '商业对照'),
           ('next', 'Next steps', '下一步'), ('evidence', 'Evidence', '实验证据'),
           ('project', 'Try it', '试用')]
    report = t('../rsi.en.html', '../rsi.html')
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
    proof = t('Why this is optimal', '为什么这是最优解')

    def chapter(label, content):
        return f'<details class="oa-chapter"><summary>{label}</summary>\n{content}\n</details>'

    experiments = ''.join(chapter(label, body) for label, body in zip([
        t('v10 · Mixed-integer covering and residual minimization', 'v10 · 混合整数覆盖与残差最小化'),
        t('v9 · Linear programs with explicit variable bounds', 'v9 · 带显式变量界的线性规划'),
        t('v8 · Proving optimality in integer packing', 'v8 · 整数装填的最优性证明'),
        t('v7 · Integer programs and certified bounds', 'v7 · 整数规划与可验证下界'),
        t('v6 · Exact proofs on Netlib linear programs', 'v6 · Netlib 线性规划与精确证明'),
        t('v5 · Binary knapsack and proof coverage', 'v5 · 0–1 背包与证明覆盖率'),
    ], latest, strict=True))
    story = f'''<div class="lab-story" id="idea">
        <div class="idea-select" hidden role="tablist" data-tab-group="idea" aria-label="{t('How we improve the solver', '如何改进求解器')}">
          <button type="button" role="tab" id="tab-idea-loop" aria-controls="idea-loop" data-panel="idea-loop" aria-selected="true">{t('Our RSI approach', 'RSI 研究思路')}</button>
          <button type="button" role="tab" id="tab-idea-trial" aria-controls="idea-trial" data-panel="idea-trial" aria-selected="false">{t('A Codex experiment', '一次 Codex 实验')}</button>
        </div>
        <div id="idea-loop" role="tabpanel" tabindex="0" data-group="idea" aria-labelledby="tab-idea-loop">
          <h2>{t('Recursive self-improvement', '递归自我改进（RSI）')}</h2>
          <ol>
            <li><strong>{t('Let AI propose a change', '让 AI 改进算法')}</strong>{t('AI finds a bottleneck, designs a new search strategy and writes the code to test it.', '让 AI 分析求解器在哪些问题上遇到瓶颈，设计新的搜索方法并写成代码。')}</li>
            <li><strong>{t('Check the proof independently', '用独立程序核验证据')}</strong>{t('Can we prove the answer is optimal? If we stop early, can we prove a limit on further gains?', '能否证明这个解已经最优？如果提前停止，能否证明最多还有多少改进空间？')}</li>
            <li><strong>{t('Compete on equal terms', '在同样的条件下比较')}</strong>{t('Test against expert-built solvers on unseen problems with the same time and hardware limits.', '用未参与调优的题目，给新算法和专家开发的求解器相同的时间和硬件资源。')}</li>
          </ol>
          <a class="lab-verdict" href="#round-7"><span aria-hidden="true">↓</span> {t('A round 7 example · Proven optima rose from 32 to 46 on 60 generated integer programs.', '第 7 轮示例 · 60 道合成整数规划中，证明最优的题数从 32 增至 46。')}</a>
        </div>
        <div id="idea-trial" role="tabpanel" tabindex="0" data-group="idea" aria-labelledby="tab-idea-trial">
          <h2>{t('Why we kept the original code', '为什么这次提速没有被采纳')}</h2>
          <p>{t('Codex rewrote a step in the simplex algorithm to compute a reciprocal once and reuse it. Both versions proved optimality or infeasibility on 19 of 23 training problems.', 'Codex 改写了单纯形法的代码，用一次倒数计算减少重复除法。在 23 道训练题中，新旧版本都能对其中 19 道证明最优或不可行。')}</p>
          <dl class="trial-times">
            <div><dt>{t('Original', '原版')}</dt><dd>897.021 ms</dd></div>
            <div><dt>{t('Codex', 'Codex 改动后')}</dt><dd>865.046 ms</dd></div>
          </dl>
          <p class="trial-source">{t('Sum of per-problem medians, five runs each.', '每题运行 5 次，取耗时中位数后求和。')} <a href="../rsi-history/rsi-public-v1.csv" download>{t('Raw data', '原始数据')} ↓ CSV</a></p>
          <p class="lab-verdict">{t('Time fell 3.56%. We required 5% to advance to the held-out test.', '耗时减少 3.56%，未达到进入留出集测试所需的 5% 门槛。')}</p>
        </div>
      </div>'''
    opening = f'''<header class="mast">
  <div class="mast-inner">
    <a class="wordmark" href="#main"><img width="34" height="34" alt="" src="mark.svg">Optimize Anything</a>
    <nav id="sections" aria-label="{t('On this page', '章节导航')}">{links}</nav>
    <div class="language" role="group" aria-label="{t('Language', '语言')}">{languages}</div>
    <button id="menu" type="button" aria-controls="sections" aria-expanded="false" aria-label="{t('Navigation', '导航菜单')}" hidden>
      <svg width="21" height="21" viewBox="0 0 24 24" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><path d="M3 6H21M3 12H21M3 18H21"/></svg>
    </button>
    <a class="repo" href="{REPO}" aria-label="GitHub"><span>GitHub</span><span aria-hidden="true">↗</span></a>
  </div>
  <div class="scroll-progress" aria-hidden="true"><i id="reading-progress"></i></div>
</header>
<main id="main">
  <div class="cover">
    <div class="opening">
      <div class="pitch">
        <p class="kicker">{t('Open solver research · RSI v10', '开源求解器研究 · RSI v10')}</p>
        <h1>{t('Can AI design', 'AI 能设计出')}<br><em>{t('a better solver?', '更好的优化算法吗？')}</em></h1>
        <p class="deck">{t('Our goal is one open solver for the full range of classic optimization problems. How much should a factory produce? Where should a warehouse go? Which jobs should run first?',
          '我们希望用一套开源求解器覆盖各类经典优化场景。工厂每天生产多少？仓库建在哪里？哪些任务先做？')}</p>
        <p class="stakes">{t('We use AI to discover new algorithms. Our goal is to beat expert-built solvers by finding better solutions in the same time or reaching the same quality sooner, with proof anyone can check.',
          '我们希望用 AI 发现新算法，超越专家手工开发的求解器。在同样的时间里找到更好的方案，或更快达到同样的质量，并让任何人都能验证方案离最优还有多远。')}</p>
        <div class="actions">
          <a class="button primary" href="#progress">{t('All ten rounds', '查看十轮进展')} <span aria-hidden="true">↓</span></a>
          <a class="manual" href="#benchmarks">{t('Public benchmarks', '查看公开基准')} <span aria-hidden="true">↓</span></a>
        </div>
      </div>
      {problems.families(lang)}
    </div>
  </div>
  <div class="content">
    {public}
    {progress}
    <div id="evidence" class="oa-library">
      <h2>{t('Explore the evidence', '实验证据')}</h2>
      <a href="{report}#rounds">{t('Full RSI report and data', '完整 RSI 报告与数据')} ↗</a>
    </div>
    {experiments}
    {problems.discrete(lang, routes)}
    <details class="oa-chapter">
      <summary>{t('v1–v4 · Where the time savings came from', 'v1–v4 · 哪些题带来了提速')}</summary>
    {impact}'''
    project = f'''{chapter(t('Scaling curves across seven problem families', '七类问题的规模曲线'), validation)}
    <div id="project" class="oa-library"><h2>{t('Try the solver and follow the project', '试用求解器与了解项目')}</h2>
      <a href="{guide}">{t('Installation guide', '安装指南')} ↗</a>
    </div>
    <details class="oa-chapter">
    <summary>{t('Run the CLI and verify a production plan', '运行命令行工具，验证生产计划')}</summary>
    <section class="section" id="quickstart">
      <div class="start-grid">
        <div>
          <div class="section-heading">
            <div class="eyebrow">{t('Quickstart', '快速开始')}</div>
            <h2>{t('From model to certificate', '从模型到证书')}</h2>
            <p>{t('A factory has five machine hours. How much of each product should it make to maximize profit? Change the hours to see how the best plan changes.', '机器每天能用 5 小时，甲、乙两种产品各生产多少才能让利润最高？调整工时，看看最优方案如何变化。')}</p>
            <p class="note">{t('Start with Git and stable Rust. These commands build the CLI, solve the five-hour production example and recheck its certificate. The first build downloads dependencies.', '准备好 Git 和稳定版 Rust。运行这组命令，构建终端程序，求解机器可用 5 小时的原始示例，再复验证书。首次构建需要下载依赖。')}</p>
            <p class="note">{t('The terminal uses Chinese prompts. Commands and JSON fields are in English.', '终端使用中文提示，命令与 JSON 字段使用英文。')}</p>
          </div>
          <div class="runbook">
            <div class="shell-head"><span>{t('Terminal', '终端')}</span><button type="button" id="copy-run" hidden>{t('Copy commands', '复制命令')}</button></div>
            <pre tabindex="0"><code id="run-commands">{escape(COMMANDS)}</code></pre>
            <div class="checked"><b>✓ exact_optimal</b><span>{t('Objective 9 · Gap 0', '目标值 9 · 差距 0')}</span></div>
          </div>
          <p class="platform">{t('macOS and Linux · No AI account needed for local models', 'macOS 与 Linux · 本地模型无需 AI 账号')}</p>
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
        <div class="visual-note"><span id="proof-equation">3x + 2y ≤ 4 + 5 = 9</span><a href="#first-loop">{proof} ↓</a></div>
        <script id="example-model" type="application/json">{template}</script>
      </figure>
      </div>
      <details id="first-loop">
        <summary>{t('How the two constraints prove the upper bound', '两条约束如何证明利润上界')}</summary>
        <p>{t('Let x and y be tonnes of products A and B. Assume that quantities can be fractional and everything sells. Processing allows four tonnes. A uses two machine hours per tonne and B uses one. Profits are ¥3,000 and ¥2,000 per tonne.', '用 x、y 表示甲和乙的吨数。假定产量允许小数且都能售出，每天最多处理 4 吨。每吨甲和乙分别需要 2 小时和 1 小时，利润分别为 3,000 元和 2,000 元。')}</p>
        <div class="formula" id="proof-sum">3x + 2y = (x + y) + (2x + y) ≤ 4 + 5 = 9</div>
        <p id="proof-text">{t('At 5 hours, x = 1 and y = 3 use both resources fully. The profit reaches the upper bound of ¥9,000, so no feasible plan does better.', '机器可用 5 小时时，甲 1 吨、乙 3 吨正好用完两种资源，利润达到 9,000 元的上界，因此没有更好的可行方案。')}</p>
        <p class="note">{t('This illustration uses the exact formula for this model. Download your chosen hours and run the CLI to generate the corresponding certificate.', '图表用这个模型的精确公式计算。可以下载当前工时对应的模型，在终端生成证书。')}</p>
        <a id="save-example" href="../../examples/production.json" download="production.json">{t('Download model', '下载模型')} · JSON</a>
        <p class="note">{t('Save the file in the project root and run', '把文件保存在项目根目录，运行')} <code id="custom-command">./target/debug/oa solve production.json --output plan-proof.json</code></p>
      </details>
      <div class="guide-links"><a href="{guide}">{t('Install and configure', '安装与配置')} ↗</a><a href="{REPO}/tree/main/examples">{t('Explore 10 examples', '查看 10 个示例')} ↗</a><a href="{guarantees}">{t('Read the proof guarantees', '了解证书保证')} ↗</a></div>
    </section>
    </details>
    {chapter(t('The RSI process and a rejected experiment', 'RSI 如何运作，为什么有些改动会被淘汰'), story)}
    {chapter(t('The four project goals', '项目的四个目标'), mission(lang))}'''
    return opening, project
