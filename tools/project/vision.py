"""Tell the project as one story in three steps, with a real knapsack and the proposed contribution workflow."""
import json
from pathlib import Path

from . import problems

MICROPHONE = '<rect x="12" y="3.5" width="8" height="15" rx="4"/><path d="M7 15a9 9 0 0 0 18 0M16 24v4.5M11 28.5h10"/>'
WAVE = (4, 9, 13, 7, 11, 5, 12, 8, 3, 10, 6)


def knapsack():
    """The opening example and the walk-through share examples/knapsack.json."""
    example = Path(__file__).resolve().parents[2] / 'examples/knapsack.json'
    model = json.loads(example.read_text())['model']
    items = [(v['name'], int(v['weight']), int(v['value'])) for v in model['items']]
    if (model['type'] != 'knapsack' or model['capacity'] != '5'
            or items != [('A', 2, 6), ('B', 3, 10), ('C', 4, 12)]):
        raise ValueError('Update the project choice and its proof to match knapsack.json')
    return items


def demo(lang):
    """One request, the confirmed model and the certified answer, at a glance."""
    def t(en, zh):
        return en if lang == 'en' else zh

    items = knapsack()
    names = ', '.join(name.lower() for name, _, _ in items)
    gain = ' + '.join(f'{value}{name.lower()}' for name, _, value in items)
    spend = ' + '.join(f'{cost}{name.lower()}' for name, cost, _ in items)
    bars = ''.join(f'<rect x="{4*i}" y="{(14-h)/2:g}" width="2" height="{h}" rx="1"/>' for i, h in enumerate(WAVE))
    return f'''<figure class="oa-demo" id="demo" aria-labelledby="demo-title">
      <figcaption id="demo-title">{t('Example · from one sentence to a proof', '示例 · 从一句话到一份证明')}</figcaption>
      <ol>
        <li class="oa-say">
          <span class="oa-tag"><svg aria-hidden="true" viewBox="0 0 32 32" width="17" height="17">{MICROPHONE}</svg>{t('You say', '你说')}
            <svg class="oa-wave" aria-hidden="true" viewBox="0 0 42 14" width="42" height="14">{bars}</svg></span>
          <p>{t('“I have a budget of 5. A, B and C cost 2, 3 and 4. They return 6, 10 and 12. Which should I fund?”',
                '“我有 5 万元。A、B、C 三个项目要花 2、3、4 万元，收益 6、10、12 万元。怎么选收益最高？”')}</p>
        </li>
        <li class="oa-model">
          <span class="oa-tag">{t('The assistant drafts the model. You confirm it.', '助手整理成数学模型，由你确认')}</span>
          <div class="oa-math">
            <span>{t('maximize', '最大化')}</span><code>{gain}</code>
            <span>{t('subject to', '满足')}</span><code>{spend} ≤ 5</code>
            <span></span><code>{names} ∈ {{0, 1}}</code>
          </div>
          <small>{t('Recognized as a knapsack problem. The algorithm is chosen for you.', '识别为背包问题，自动选择算法，无需指定求解器')}</small>
        </li>
        <li class="oa-answer">
          <span class="oa-tag">{t('Plan and proof', '方案和证明')}</span>
          <strong>{t('Fund A and B · Return 16', '选 A 和 B · 收益 16 万元')}</strong>
          <p><b>{t('Proven optimal', '已证明最优')}</b><code>{t('any selection', '任何组合')} ≤ 3 × 5 + 1 = 16</code></p>
          <small>{t('Anyone can verify the certificate offline, without repeating the search.', '证书可在另一台机器上离线复验，无需重跑搜索')}</small>
        </li>
      </ol>
    </figure>'''


def steps(lang):
    """The storyline and the three chapters below it share these names and numbers."""
    def t(en, zh):
        return en if lang == 'en' else zh

    return [
        ('say', 'vision', 'draft', t('Prototype', '已有原型'), t('Say the problem', '说出问题'),
         t('Speak or type. One entry point serves six families of optimization problems. The assistant drafts the model and picks the algorithm, so you never choose a solver.',
           '语音或文字都可以。一个入口面向六类优化问题，助手整理成数学模型并自动选择算法，你不用懂建模，也不用选求解器。')),
        ('proof', 'guarantees', 'ready', t('Available · small scale', '已可用 · 规模有限'),
         t('Get an answer with proof', '拿到答案和证明'),
         t('A proof of optimality, or a bound on the remaining gap. Combinatorial problems aim for at least a guarantee backed by theory. Anyone can verify the certificate.',
           '证明最优，或给出差距上限。组合优化至少要给出有理论保证的质量界。证书可以独立复验。')),
        ('improve', 'solver-updates', 'planned', t('Planned', '规划中'),
         t('Hard problems improve the solver', '难题让求解器变强'),
         t('Connect your own model and improve the algorithm with RSI. When it is verifiably better, you decide whether to contribute it. Maintainers decide what reaches the stable version.',
           '接入自己的模型，用 RSI 改进算法。确实更好时，由你决定是否贡献给社区，维护者决定是否合入稳定版。')),
    ]


def chapter(lang, number):
    name = steps(lang)[number - 1][4]
    return f'<span class="oa-index oa-chapter"><b aria-hidden="true">{number}</b>{name}</span>'


def storyline(lang):
    """The whole method at a glance: three steps and the way back to the first."""
    def t(en, zh):
        return en if lang == 'en' else zh

    items = ''.join(f'''<li id="step-{key}">
          <h3><a href="#{anchor}">{title} <span aria-hidden="true">↓</span></a></h3>
          <p>{body}</p><span class="oa-status oa-{state}">{status}</span>
        </li>''' for key, anchor, state, status, title, body in steps(lang))
    cycle = t('Upgrade, and your next solve uses the improved algorithm',
              '升级到新的稳定版，下一次求解就用上改进后的算法')
    return f'''<div class="oa-storyline" id="highlights">
      <div class="oa-storyline-head">
        <p class="kicker">{t('How it works', '我们的方法')}</p>
        <h2>{t('Three steps, one loop', '三步，一个闭环')}</h2>
      </div>
      <ol>{items}</ol>
      <p class="oa-cycle"><span>{cycle}</span></p>
    </div>'''


def render(lang, resource):
    """Step 1. Six problem families behind one entry point, then how a request becomes a confirmed model."""
    def t(en, zh):
        return en if lang == 'en' else zh

    plan = resource(t('plan.md#from-a-spoken-request-to-a-proof', 'plan.zh-CN.md#从一句话到一份证明'))
    voice = resource(t('guide.md#dictation', 'guide.zh-CN.md#口述需求'))
    choices = ''.join(f'''<label><input type="checkbox" value="{cost}" data-return="{value}"{' checked' if name in ('A', 'B') else ''}>
          <strong>{name}</strong> {t(f'Cost {cost} · Return {value}', f'花费 {cost} · 收益 {value}')}</label>'''
                      for name, cost, value in knapsack())
    return f'''<section id="vision" aria-labelledby="vision-title">
      {chapter(lang, 1)}
      <h2 id="vision-title">{t('Say the problem. The assistant does the rest.', '说出问题，其余交给助手')}</h2>
      <p class="oa-scope">{t('You do not need to know which kind of problem you have, and you never choose a solver. One entry point serves the six families below. The system recognizes the structure and picks the algorithm.',
            '不用先分辨问题属于哪一类，也不用选求解器。同一个入口面向下面六类优化问题，系统识别问题结构并自动选择算法。')}</p>
      {problems.families(lang, resource)}
      <div class="oa-say-grid">
        <div>
          <h3>{t('After you speak', '说完之后，助手做什么')}</h3>
          <p>{t('Describe what you need by voice or text. The assistant asks about missing conditions and turns your words into an objective, variables and constraints for you to confirm. When a condition changes, edit it and solve again. The installed solver stays as it is.',
                '用语音或文字描述需求。助手追问缺失的条件，把你的话整理成目标、变量和约束，由你确认。条件变了，修改后重新求解即可，不会改动已安装的求解器。')}</p>
          <p class="oa-now"><span>{t('Today', '现状')}</span>{t(f'Type, or <a href="{voice}">dictate</a> with Codex. Conversational modeling needs a model service. The CLI already picks the algorithm, and the certificate can be <a href="{plan}">verified offline</a>.',
              f'可打字，或用 Codex <a href="{voice}">转写语音</a>。对话建模需接入模型服务。命令行已能自动选算法，证书可以<a href="{plan}">离线复验</a>。')}</p>
        </div>
        <fieldset id="project-choices" disabled>
          <legend>{t('Try the opening example · Budget 5', '用开头的例子试试 · 预算 5 万元')}</legend>
          <div>{choices}</div>
          <output id="choice-result" aria-live="polite">{t('Cost 5 · Return 16 · Proven optimal', '花费 5 万元 · 收益 16 万元 · 已证明最优')}</output>
        </fieldset>
      </div>
    </section>'''


def proof(lang, resource):
    """Step 2. What each answer can claim, from a proof of optimality down to no claim."""
    def t(en, zh):
        return en if lang == 'en' else zh

    scope = resource(t('formal-verification.en.md', 'formal-verification.md'))
    levels = [
        ('optimal', t('Proven optimal', '已证明最优'),
         t('The plan reaches a verified bound. Nothing better exists.', '方案达到经过核验的界，不存在更好的方案。'),
         t('Project choice · return 16 = bound 3 × 5 + 1 = 16', '项目组合 · 收益 16 = 上界 3 × 5 + 1 = 16')),
        ('gap', t('Proven gap', '已证差距上限'),
         t('Not yet proven optimal, but the remaining improvement is bounded.', '还没证明最优，但知道最多还能改进多少。'),
         t('A 105 km route · every valid route is at least 100 km · at most 5 km left to save',
           '路线长 105 公里 · 任何合法路线至少 100 公里 · 最多再省 5 公里')),
        ('infeasible', t('Proven infeasible', '已证明无解'),
         t('The evidence rules out every possibility. The requirements contradict each other.', '证据排除了所有可能，说明条件互相矛盾。'),
         t('A timeout never implies infeasibility', '超时不能推出无解')),
        ('open', t('Feasible only, or no claim', '仅可行或无结论'),
         t('Only feasibility is confirmed, or nothing reliable is known.', '只确认方案满足条件，或没有任何可靠结论。'),
         t('Labeled as such and never presented as optimal', '如实标明，不当作最优')),
    ]
    ladder = ''.join(f'<li class="oa-g-{key}"><b>{title}</b><p>{body}</p><small>{note}</small></li>'
                     for key, title, body, note in levels)
    return f'''<section id="guarantees" aria-labelledby="guarantees-title">
      {chapter(lang, 2)}
      <h2 id="guarantees-title">{t('Every answer states how much has been proven', '每个答案都写明证明到了哪一步')}</h2>
      <p>{t('Each answer carries a certificate that anyone can verify offline on another machine, without repeating the search or trusting the solver. Combinatorial problems are no exception. The goal is a proof of optimality, or at least a quality guarantee that is backed by theory and can be verified.',
            '答案附带证书，任何人都能在另一台机器上离线复验，不用重跑搜索，也不必相信求解过程。组合优化也不例外。目标是证明最优，至少给出有理论保证、可以核验的质量界。')}</p>
      <ul class="oa-guarantees">{ladder}</ul>
      <p class="oa-foot">{t('A proof applies to the confirmed model. It cannot promise that real returns match the forecast. An approximation algorithm must state its theorem and assumptions, and the problem must be shown to meet them.',
           '证明适用于你确认的模型，不保证实际收益符合预测。若使用有理论保证的近似算法，要列出定理和适用前提，并核实本题满足这些前提。')}
        <a href="#method-guarantees">{t('Six kinds of problems have such a theorem', '六类问题已有这样的定理')} ↓</a> ·
        <a href="{scope}">{t('What do the proofs cover?', '证明覆盖哪些范围？')} ↗</a></p>
    </section>'''


def solver_updates(lang, resource, rounds):
    """Step 3. A private experiment on one hard problem, then the shared path to a stable version."""
    def t(en, zh):
        return en if lang == 'en' else zh

    rsi = resource(t('rsi.en.md#run-a-small-experiment', 'rsi.md#内部研发运行一次小规模实验'))
    plan = resource(t('plan.md#how-a-hard-problem-can-improve-the-shared-solver', 'plan.zh-CN.md#难题如何推动社区改进'))
    install = resource(t('guide.md#installation', 'guide.zh-CN.md#安装'))
    path = [
        (t('Connect your own GPT or RM', '接入自己的 GPT 或 RM'),
         t('Start from one hard problem. Set a goal and a spending limit. You approve each piece of data sent to the model service.',
           '从一道难题开始，设定目标和调用预算。发给模型服务的数据由你逐项授权。')),
        (t('RSI proposes and tests new algorithms', 'RSI 提出并检验新算法'),
         t('Each candidate runs against the original solver under the same limits. An independent checker verifies every result. A failed or cancelled experiment leaves the stable solver untouched.',
           '候选算法和原版在相同预算下对照，独立检查器核验每个结果。实验失败或取消，原来的稳定版不受影响。')),
        (t('A confirmed gain prompts one question', '确认更好，才问你是否贡献'),
         t('Private use is the default. If you agree, only the code, conditions and proofs you previewed are submitted. Business data, recordings and conversations stay out.',
           '默认仅自己使用。同意后只提交你预览过的代码、适用条件和证明，不包含业务数据、录音和对话。')),
    ]
    experiment = ''.join(f'<li><h3>{title}</h3><p>{body}</p></li>' for title, body in path)
    marks = ''.join(f'<span class="oa-at-{key}"><b>{value}</b><small>{label}</small></span>' for key, value, label in [
        ('bound', 100, t('Proven bound', '已证下界')), ('new', 102, t('New', '新算法')), ('old', 105, t('Before', '原算法'))])
    stages = [
        ('dev', t('Development version', '进入开发版'),
         t('Team proposals and approved contributions first become development candidates. Each is frozen and compared with the original solver under the same limits. Only people who opt in run it.',
           '团队提出的算法和用户授权的贡献，都先成为开发版候选。固定候选代码和原版，在相同预算下对照。只有主动试用的人才会运行它。')),
        ('check', t('Independent checks', '独立验收'),
         t('Review the algorithm proof and replay individual certificates. Run each affected benchmark in full. Report regressions and test unseen cases separately.',
           '检查算法证明，独立复验逐题证书。跑完受影响的全量基准，列出退步，另测未见题。')),
        ('stable', t('Maintainers decide', '维护者决定是否合入稳定版'),
         t('Maintainers may decline, request changes or merge. They build and test the stable package before release.',
           '维护者可以拒绝、要求修改或批准合入。获批算法编入新的稳定版，验证安装包后发布。')),
        ('install', t('Users upgrade', '用户选择升级'),
         t('Install the new version to use the change. Existing installations keep working. Saved proofs still refer to the original problems.',
           '安装新版本后，后续求解才会用到新算法。未升级的用户继续使用原版，旧证书仍对应原题。')),
    ]
    # The private experiment has three steps. The shared pipeline continues the count.
    loop = ''.join(f'''<div class="oa-step oa-{key}" role="listitem"><small>{i}</small><h3>{title}</h3><p>{body}</p></div>'''
                   for i, (key, title, body) in enumerate(stages, len(path) + 1))
    return f'''<section id="solver-updates" aria-labelledby="solver-updates-title">
      {chapter(lang, 3)}
      <h2 id="solver-updates-title">{t('Hard problem? Connect your own model and improve the algorithm.', '遇到难题？接入自己的模型，改进算法')}</h2>
      <p>{t('Recursive self-improvement (RSI) lets a model propose new algorithms and proofs for a hard problem. A fixed checker judges them. Experiments start separately. Solving a problem never starts one or submits anything to the community.',
           '递归自我改进（RSI）让模型针对难题提出新算法和证明，再由固定的检查器验收。实验需要单独启动。日常求解不会启动实验，也不会把你的问题发到社区。')}</p>
      <div class="oa-hard" id="private-experiments">
        <div>
          <ol class="oa-path">{experiment}</ol>
          <p class="oa-now"><span>{t('Planned', '规划中')}</span>{t('Private experiments cannot be started from a session yet.', '还不能从会话启动私人实验。')}
            <a href="{plan}">{t('Read the full example', '查看完整示例')} ↗</a></p>
        </div>
        <figure class="oa-invite" aria-labelledby="invite-caption">
          <span class="oa-invite-tag">{t('Private experiment · gain reproduced', '私人实验 · 改进已复现')}</span>
          <strong>{t('3 km shorter per trip. At most 2 km left to save.', '每趟少走 3 公里，最多还能缩短 2 公里。')}</strong>
          <div class="oa-line" role="img" aria-label="{t('Proven lower bound 100 km, new algorithm 102 km, original algorithm 105 km',
                                                         '已证下界 100 公里，新算法 102 公里，原算法 105 公里')}"><i></i>{marks}</div>
          <p>{t('Reproduced on your problem. The effect on other delivery problems is unknown.', '效果已在你的问题上复现，对其他配送问题的效果还未知。')}</p>
          <p class="oa-ask">{t('Would you like to contribute this algorithm to the community?', '愿意把这个算法贡献给社区吗？')}</p>
          <div class="oa-choices"><span>{t('Keep it private', '仅自己使用')}</span><span>{t('Preview the contribution', '预览贡献内容')}</span></div>
          <figcaption id="invite-caption">{t('Mock-up of the planned invitation. Declining, not answering or only previewing submits nothing.',
                                             '规划中的邀请示意。拒绝、不回答或只看预览，都不会提交任何内容。')}</figcaption>
        </figure>
      </div>
      <div class="oa-loop-frame">
        <h3 id="loop-title">{t('Community pipeline: how a contribution reaches the stable version', '社区共建：贡献怎样进入所有人的稳定版')}</h3>
        <p class="oa-feeds" id="team-research">{t(f'Candidates come from two sources. The team runs the same RSI process on public benchmarks and has reached round {rounds}. Voluntary user contributions are planned.',
            f'开发版候选有两个来源。团队用同一套 RSI 在公开基准上持续研发，已进行到第 {rounds} 轮。用户自愿贡献的入口仍在规划中。')}
          <a href="#evolution">{t('See the research rounds', '查看逐轮实验')} ↓</a></p>
        <div class="oa-loop" role="list" aria-labelledby="loop-title">{loop}</div>
        <p class="oa-return">{t(f'Today, <a href="{rsi}">RSI runs from source</a>. Source users <a href="{install}">rebuild or reinstall</a> to upgrade. The solver and the optional RSI tools are planned to ship together, and each works on its own. <a href="#next">Milestones ↓</a>',
            f'目前 <a href="{rsi}">RSI 从源码运行</a>，源码用户通过<a href="{install}">重新构建或安装</a>升级。求解器和可选的 RSI 工具计划配套发布，两者可以单独使用。<a href="#next">查看里程碑 ↓</a>')}</p>
      </div>
    </section>'''
