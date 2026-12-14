"""Bilingual mission and a self-contained illustration of a checked global bound."""
from fractions import Fraction


def mission(lang):
    en = lang == 'en'
    goals = [
        ('research-plan', 'Discover new algorithms.', '让算法能够被发现'),
        ('proof-example', 'Prove their correctness.', '让正确性能够被证明'),
        ('first-loop', 'Let anyone verify the results.', '让结果能够被任何人验证'),
        ('quickstart', 'Make the product usable by everyone.', '让产品能够被任何人使用'),
    ]
    items = ''.join(
        f'<li><a href="#{target}"><span aria-hidden="true">{i:02d}</span>'
        f'{english if en else chinese}</a></li>'
        for i, (target, english, chinese) in enumerate(goals, 1))
    return f'''<section class="section" id="mission" aria-labelledby="mission-title">
      <div class="mission-heading">
        <h2 class="eyebrow" id="mission-title">{'Our mission' if en else '我们的使命'}</h2>
        <a href="#research-plan">{'Our research plan' if en else '了解研究计划'} <span aria-hidden="true">↓</span></a>
      </div>
      <ol>{items}</ol>
    </section>'''


def witness_choices(lang):
    """Compute all displayed fractions at build time. The example works without JS."""
    def t(en, zh):
        return en if lang == 'en' else zh

    def number(q):
        return str(q).replace('-', '−')

    controls, explanations = [], []
    lower = Fraction(-20, 3)
    for x, y in [(6, Fraction(2, 3)), (4, 1), (6, 1)]:
        feasible = 0 <= x <= 6 and 0 <= y <= 4 and x*y <= 4
        value = -(x+y)
        if not feasible:
            key = 'rejected'
            title = t('Constraint violated', '违反约束')
            text = t('Here xy = 6 exceeds 4. This point gives no valid upper bound.',
                     '这个点的 xy = 6，超过了上限 4，无法用它给出有效的目标上界。')
        elif value == lower:
            key = 'optimal'
            title = t('Proven optimal', '已证明全局最优')
            text = t('Here xy = 4. The objective reaches the proven lower bound.',
                     '这个点满足 xy = 4，目标值恰好达到已证明的下界。')
        else:
            key = 'feasible'
            title = t('Feasible', '可行')
            text = t('Here xy = 4. The point is feasible, but the objective can still improve.',
                     '这个点满足 xy = 4，是可行解，目标值仍有改进空间。')
        selected = ' checked' if key == 'optimal' else ''
        controls.append(f'<input type="radio" name="witness" id="point-{key}"{selected}>'
                        f'<label for="point-{key}">({x}, {y})</label>')
        entries = [(t('Lower bound', '全局下界'), number(lower)),
                   (t('Feasible value', '可行解目标值'), number(value) if feasible else '—'),
                   (t('Gap', '绝对间隙'), number(value-lower) if feasible else '—')]
        values = ''.join(f'<div><dt>{label}</dt><dd>{n}</dd></div>' for label, n in entries)
        explanations.append(f'<div class="witness-outcome {key}"><dl>{values}</dl>'
                            f'<p><strong>{title}</strong> {text}</p></div>')
    return f'''<fieldset class="witness">
        <legend>{t('Choose a point (x, y)', '选择一个点 (x, y)')}</legend>
        {''.join(controls)}
        <div class="witness-results" aria-live="polite" aria-atomic="true">{''.join(explanations)}</div>
      </fieldset>'''


def research_plan(lang):
    def t(en, zh):
        return en if lang == 'en' else zh

    repo = 'https://github.com/SMU-DIGA/optimize-anything/blob/main/'
    verification = repo + t('docs/formal-verification.en.md', 'docs/formal-verification.md')
    plan = repo + t('docs/plan.md', 'docs/plan.zh-CN.md')
    return f'''<section class="section" id="research-plan" aria-labelledby="research-title">
  <div class="section-heading">
    <div class="eyebrow">{t('Research plan', '研究计划')}</div>
    <h2 id="research-title">{t('How much better could a solution be?', '这个方案还有多少改进空间？')}</h2>
    <p class="lede">{t('We want anyone facing a decision to get a usable plan, see how close it is to the best possible outcome and check the evidence independently.', '我们希望任何人都能从自己的实际需求出发，得到可执行的方案，看懂它离最优还有多远，并亲自核验支撑结论的证据。')}</p>
  </div>
  <div class="research-columns">
    <div class="research-roles">
      <h3>{t('How the system fits together', '产品、求解器与研究系统如何协作')}</h3>
      <dl>
        <dt>Optimize Anything</dt>
        <dd>{t('The product helps people describe a decision, clarify missing constraints and review the model. A proof applies to the model a person confirms. Only they can say whether it reflects their intent.', '产品帮助用户描述需求、补全约束、审阅模型，并用日常语言解释结果。证明针对用户确认的模型，模型是否符合原意仍需用户判断。')}</dd>
        <dt>Solver Core</dt>
        <dd>{t('The solver searches for a feasible solution and bounds how much better any solution could be. When it cannot establish a bound, it should say what remains unknown.', '求解核心搜索可行解，并尝试证明任何其他方案最多还能好多少。无法给出全局界时，结果要明确说明哪些问题仍无定论。')}</dd>
        <dt>{t('Recursive Self-Improvement (RSI)', '递归自我改进（RSI）')}</dt>
        <dd>{t('RSI tests changes to Solver Core. Our next goal is for it to discover new algorithms, state when they apply and produce both a correctness proof and a way to generate certificates for individual runs.', 'RSI 负责研究和改进 Solver Core。下一步要让它发现新算法，说明适用条件，给出算法正确性证明，并设计每次求解时生成证书的方法。')}</dd>
      </dl>
      <div class="research-trust">
        <h3>{t('Who checks the evidence?', '谁来核验证据？')}</h3>
        <p>{t('A separate checker evaluates the result against the original model. RSI can propose new verification rules. They need independent review before they can decide which candidates pass.', '独立检查器对照原模型核验证据。RSI 可以提出新的验证规则，但这些规则须经独立审查才能用于候选验收。')}</p>
      </div>
      <details id="guarantee-levels">
        <summary>{t('Five levels of evidence we plan to report', '计划如何区分五个证据等级')}</summary>
        <ol start="0">
          <li><b>L0</b> {t('A measured value from a run.', '一次实验观测到的数值。')}</li>
          <li><b>L1</b> {t('The solution satisfies the original constraints.', '已核验解满足原模型的约束。')}</li>
          <li><b>L2</b> {t('A checked bound limits how much the solution could improve.', '经核验的全局界说明解最多还能改善多少。')}</li>
          <li><b>L3</b> {t('An independent checker verifies a certificate of global optimality.', '独立检查器已核验全局最优性证书。')}</li>
          <li><b>L4</b> {t('A proof assistant checks the mathematical argument for the stated claim.', '证明助手已核验支持这项结论的数学推理。')}</li>
        </ol>
        <p>{t('The claim itself still matters. A formal proof of feasibility alone leaves optimality open.', '还需注明证明的具体结论。即使形式化证明了可行性，最优性也可能仍然未知。')}</p>
      </details>
      <details id="candidate-review">
        <summary>{t('What an RSI proposal should include', '每份 RSI 候选方案要公开什么')}</summary>
        <p>{t('Publish the algorithm, its assumptions, the correctness theorem and any proof steps still open. Include the certificate generator, instructions for independent checks, known counterexamples and a comparison on held-out problems.', '公开算法、适用条件、正确性定理和仍未完成的证明步骤。随附证书生成器、独立核验步骤、已知反例和留出集对照结果。')}</p>
        <p>{t('A heuristic may suggest a point. Any claim that a better point cannot exist needs a proof.', '启发式方法可以提出候选点。若要断言不存在更优解，就必须给出证明。')}</p>
      </details>
    </div>
    <article id="proof-example" aria-labelledby="proof-example-title">
      <div class="eyebrow">{t('Worked example', '证明示例')} · MINLPLib / st_e01</div>
      <h3 id="proof-example-title">{t('One bound, three candidate solutions', '用同一个全局界检查三个候选点')}</h3>
      <p>{t('Minimize <b>−(x + y)</b> with 0 ≤ x ≤ 6, 0 ≤ y ≤ 4 and xy ≤ 4.', '在 0 ≤ x ≤ 6、0 ≤ y ≤ 4 且 xy ≤ 4 的条件下，求 <b>−(x + y)</b> 的最小值。')}</p>
      {witness_choices(lang)}
      <h4>{t('Why no feasible point can beat −20/3', '为什么全局下界是 −20/3')}</h4>
      <div class="bound-identity"><span>(6 − x)(6 − y) + (4 − xy)</span> <span>= 40 − 6(x + y) ≥ 0</span></div>
      <p>{t('Both terms on the left are nonnegative for every feasible point. So x + y ≤ 20/3. The point (6, 2/3) attains that limit, proving global optimality.', '对所有可行点，等式左侧两项都非负，因此 x + y ≤ 20/3。点 (6, 2/3) 达到这个界，因而是全局最优解。')}</p>
      <details id="proof-replay">
        <summary>{t('Check the proof yourself with Lean', '用 Lean 独立复验证明')}</summary>
        <p>{t('Download the file and run the command below with Lean 4.34.1. Its standard library is sufficient. Lean checks the general rule and its application to this example.', '下载证明文件，在文件所在目录用 Lean 4.34.1 执行下方命令。只需自带的标准库，即可核验通用定理及其在本题上的应用。')}</p>
        <pre><code>lean StE01.lean</code></pre>
        <p>{t('The rule applies to box limits a ≥ b ≥ 0 with a &gt; 0 and a product cap 0 ≤ c ≤ ab. It proves that (a, c/a) minimizes −(x + y).', '将两个变量的上界换成 a ≥ b ≥ 0，且 a &gt; 0，乘积上限换成 0 ≤ c ≤ ab，定理就能证明 (a, c/a) 使 −(x + y) 最小。')}</p>
      </details>
      <div class="example-links"><a href="StE01.lean" download="StE01.lean">{t('Download Lean proof', '下载 Lean 证明')} ↓</a><a href="https://minlplib.org/gms/st_e01.gms">{t('Original model', '原始模型')} ↗</a></div>
      <p class="note">{t('We transcribed this model by hand. The proof covers the mathematics in the file. The CLI does not yet generate this Lean proof automatically.', '本例由人工转录模型，证明覆盖文件中的数学命题。当前命令行产品尚不能自动生成这份 Lean 证明。')}</p>
    </article>
  </div>
  <div class="research-test">
    <h3>{t('How we will measure progress', '如何判断研究取得了进展')}</h3>
    <p>{t('Our goal is to outperform leading open-source and commercial solvers on unseen problems with the same hardware, time limits and thread counts. We will report time to a solution and time to a verified result separately, along with proof coverage, remaining gaps, certificate size and failures.', '我们的目标是在相同硬件、时限和线程数下，在未参与开发的题目上超越领先的开源与商业求解器。我们会分别报告找到解和完成独立核验所需的时间，并公开证明覆盖率、剩余间隙、证书大小和失败案例。')}</p>
    <p>{t('Today the Rust checker remains trusted code. We plan to extend formal proofs to model translation and certificate checking, and publish the algorithms, proofs, tests and data needed to reproduce the results.', '目前仍需信任 Rust 检查器的实现。计划将形式化证明扩展到模型转换和证书核验，并开放算法、证明、测试与复现实验所需的数据。')}</p>
    <div class="guide-links"><a href="#roadmap">{t('Acceptance criteria', '验收条件')} ↓</a><a href="#commercial">{t('Current comparison', '当前对照结果')} ↓</a><a href="{verification}">{t('Proof coverage', '形式化证明范围')} ↗</a><a href="{plan}">{t('Full plan', '完整计划')} ↗</a></div>
  </div>
</section>'''
