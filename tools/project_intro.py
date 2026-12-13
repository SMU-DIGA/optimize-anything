"""Shared, server-free introduction to the two public project pages."""
from html import escape
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO = 'https://github.com/SMU-DIGA/optimize-anything'
COMMANDS = f"""git clone {REPO}.git
cd optimize-anything
cargo build --locked -p optimize-cli --bin oa
./target/debug/oa solve examples/production.json --output production-proof.json
./target/debug/oa verify production-proof.json --json"""


def introduction(lang, impact):
    def t(en, zh):
        return en if lang == 'en' else zh

    def resource(path):
        return f'{REPO}/blob/main/docs/{path}'

    guide = resource(t('guide.md', 'guide.zh-CN.md'))
    guarantees = resource(t('optimization-guarantees.en.md', 'optimization-guarantees.md'))
    model = json.loads((ROOT / 'examples/production.json').read_text())
    if (model['sense'] != 'max' or model['objective'] != ['3', '2']
            or [(v['kind'], v['lower'], v['upper']) for v in model['variables']]
            != [('continuous', '0', '4')] * 2
            or [(r['coefficients'], r['relation'], r['rhs']) for r in model['constraints']]
            != [(['1', '1'], 'le', '4'), (['2', '1'], 'le', '5')]):
        raise ValueError('Update the interactive example to match production.json')
    template = json.dumps(model, ensure_ascii=False, separators=(',', ':')).replace('<', r'\u003c')
    nav = [('impact', 'Results', '实测结论'), ('quickstart', 'Quickstart', '快速开始'), ('architecture', 'Capabilities', '功能'),
           ('acceptance', 'Benchmarks', '评测'), ('commercial', 'Comparison', '商业对照'),
           ('evolution', 'RSI', 'RSI'), ('roadmap', 'Roadmap', '计划')]
    links = ''.join(f'<a href="#{key}">{t(en, zh)}</a>' for key, en, zh in nav)
    languages = ''.join(
        f'<a lang="{locale}" hreflang="{locale}" href="{page}"'
        + (' aria-current="page"' if lang == key else '') + f'>{name}</a>'
        for key, locale, page, name in [('en', 'en', 'solver-plan.html', 'English'),
                                         ('zh', 'zh-CN', 'solver-plan.zh.html', '中文')])
    grid = ''.join(f'<path d="M{40+92*i} 22V214M40 {214-48*i}H424"/>' for i in range(5))
    ticks = ''.join(f'<text x="{40+i*92}" y="235">{i}</text>'
                    f'<text x="22" y="{219-48*i}">{i}</text>' for i in range(1, 5))
    money = t('Profit per day', '每日利润')
    label = t('Production plan', '每日生产计划')
    proof = t('Why this is optimal', '为什么这是最优解')
    return f'''<header class="mast">
  <div class="mast-inner">
    <a class="wordmark" href="#main"><img width="34" height="34" alt="" src="docs/project/mark.svg">Optimize Anything</a>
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
        <p class="kicker">{t('Optimization in the terminal', '终端优化助手')}</p>
        <h1>{t('Solve locally.', '本地求解，')}<br><em>{t('Verify the result.', '结果可复验。')}</em></h1>
        <p class="deck">{t('Turn a decision into a model you can inspect. Solve it in Rust, export the evidence and check exactly what your solution proves.', '把生产安排、项目选择或配送需求写成可审阅的数学模型。用 Rust 在本地求解，导出证书，再独立核验结果。')}</p>
        <div class="actions">
          <a class="button primary" href="#quickstart">{t('Run the example', '运行示例')} <span aria-hidden="true">↓</span></a>
          <a class="manual" href="#impact">{t('RSI &amp; solver gap', 'RSI 收益与商业差距')} <span aria-hidden="true">↓</span></a>
          <a class="manual" href="{guide}">{t('User guide', '使用指南')} <span aria-hidden="true">↗</span></a>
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
  </div>
  <div class="content">
    {impact}
    <section class="section" id="quickstart">
      <div class="start-grid">
        <div class="section-heading">
          <div class="eyebrow">{t('Quickstart', '快速开始')}</div>
          <h2>{t('From model to certificate', '从模型到证书')}</h2>
          <p>{t('Start with Git and stable Rust. These commands build the CLI, solve the five-hour production example and recheck its certificate. The first build downloads dependencies.', '准备好 Git 和稳定版 Rust。运行这组命令，构建终端程序，求解机器可用 5 小时的原始示例，再复验证书。首次构建需要下载依赖。')}</p>
          <p class="note">{t('The terminal uses Chinese prompts. Commands and JSON fields are in English.', '终端使用中文提示，命令与 JSON 字段使用英文。')}</p>
        </div>
        <div class="runbook">
          <div class="shell-head"><span>{t('Terminal', '终端')}</span><button type="button" id="copy-run" hidden>{t('Copy commands', '复制命令')}</button></div>
          <pre tabindex="0"><code id="run-commands">{escape(COMMANDS)}</code></pre>
          <div class="checked"><b>✓ exact_optimal</b><span>{t('Objective 9 · Gap 0', '目标值 9 · 差距 0')}</span></div>
        </div>
      </div>
      <details id="first-loop">
        <summary>{t('How the two constraints prove the upper bound', '两条约束如何证明利润上界')}</summary>
        <p>{t('Let x and y be tonnes of products A and B. Assume that quantities can be fractional and everything sells. Processing allows four tonnes. A uses two machine hours per tonne and B uses one. Profits are ¥3,000 and ¥2,000 per tonne.', '用 x、y 表示甲和乙的吨数。假定产量允许小数且都能售出，每天最多处理 4 吨。每吨甲和乙分别需要 2 小时和 1 小时，利润分别为 3,000 元和 2,000 元。')}</p>
        <div class="formula" id="proof-sum">3x + 2y = (x + y) + (2x + y) ≤ 4 + 5 = 9</div>
        <p id="proof-text">{t('At 5 hours, x = 1 and y = 3 use both resources fully. The profit reaches the upper bound of ¥9,000, so no feasible plan does better.', '机器可用 5 小时时，甲 1 吨、乙 3 吨正好用完两种资源，利润达到 9,000 元的上界，因此没有更好的可行方案。')}</p>
        <p class="note">{t('This illustration uses the exact formula for this model. Download your chosen hours and run the CLI to generate the corresponding certificate.', '图表用这个模型的精确公式计算。可以下载当前工时对应的模型，在终端生成证书。')}</p>
        <a id="save-example" href="examples/production.json" download="production.json">{t('Download model', '下载模型')} · JSON</a>
        <p class="note">{t('Save the file in the project root and run', '把文件保存在项目根目录，运行')} <code id="custom-command">./target/debug/oa solve production.json --output plan-proof.json</code></p>
      </details>
      <div class="guide-links"><a href="{guide}">{t('Install and configure', '安装与配置')} ↗</a><a href="{REPO}/tree/main/examples">{t('Explore 10 examples', '查看 10 个示例')} ↗</a><a href="{guarantees}">{t('Read the proof guarantees', '了解证书保证')} ↗</a></div>
    </section>'''
