"""Show the solver journey with a real knapsack and the proposed contribution workflow."""
import json
from pathlib import Path


def render(lang, resource):
    def t(en, zh):
        return en if lang == 'en' else zh

    plan = resource(t('plan.md#from-a-spoken-request-to-a-proof', 'plan.zh-CN.md#从一句话到一份证明'))
    voice = resource(t('guide.md#dictation', 'guide.zh-CN.md#口述需求'))
    proof = resource(t('formal-verification.en.md', 'formal-verification.md'))
    rsi = resource(t('rsi.en.md#run-a-small-experiment', 'rsi.md#内部研发运行一次小规模实验'))
    example = Path(__file__).resolve().parents[2] / 'examples/knapsack.json'
    model = json.loads(example.read_text())['model']
    items = [(v['name'], int(v['weight']), int(v['value'])) for v in model['items']]
    if (model['type'] != 'knapsack' or model['capacity'] != '5'
            or items != [('A', 2, 6), ('B', 3, 10), ('C', 4, 12)]):
        raise ValueError('Update the project choice and its proof to match knapsack.json')
    choices = ''.join(f'''<label><input type="checkbox" value="{cost}" data-return="{value}"{' checked' if name in ('A', 'B') else ''}>
          <strong>{name}</strong> {t(f'Cost {cost} · Return {value}', f'花费 {cost} · 收益 {value}')}</label>'''
                      for name, cost, value in items)

    goals = [
        (t('Describe the decision', '说出你的需求'),
         t('“I have a budget of 5. A, B and C cost 2, 3 and 4. They return 6, 10 and 12. Which projects should I fund?”',
           '“我有 5 万元。A、B、C 三个项目要花 2、3、4 万元，预计收益分别是 6、10、12 万元。怎么选收益最高？”'),
         t(f'<a href="{voice}">Dictate</a> with Codex or type. Review the draft before sending it for modeling.',
           f'可打字或用 Codex <a href="{voice}">转写语音</a>。先核对草稿，再提交建模。')),
        (t('Confirm the model', '核对数学模型'),
         t('Can a project be partially funded? You confirm each is all or nothing, at most once. Maximize total return while spending at most 5.',
           '“能只投一部分吗？”你确认每项只能全投或不投，最多一次。助手把目标写成总收益最大，约束是花费不超过 5 万元。'),
         t('A modeling service can ask follow-up questions. You check the numbers, units and rules.',
           '对话建模需接入模型服务。数字、单位和规则由你确认。')),
        (t('Check the answer', '拿到方案和证明'),
         t('Fund A and B. They cost 5 and return 16. Every project returns three times its cost, plus one extra unit for B. No selection within budget can beat 3 × 5 + 1 = 16.',
           '选 A 和 B，花 5 万元，预计收益 16 万元。收益是总花费的 3 倍，选 B 再多 1 万元。方案达到上界 3 × 5 + 1 = 16，已证明最优。'),
         t(f'The CLI picks the algorithm. <a href="{plan}">Verify this certificate offline</a> without repeating the search.',
           f'命令行自动选算法。可<a href="{plan}">离线复验证书</a>，无需重跑搜索。')),
    ]
    cards = ''.join(f'''<article><b aria-hidden="true">0{i}</b><h3>{title}</h3><p>{body}</p>
          <p class="oa-now"><span>{t('Today', '现状')}</span>{today}</p></article>''' for i, (title, body, today) in enumerate(goals, 1))
    steps = [
        ('experiment', t('Try a new algorithm', '用自己的模型改算法'),
         t('Connect your own GPT or RM. Authorize the inputs and budget. Compare each candidate with the original on the same problem and feed checked results into the next round.',
           '接入自己的 GPT 或 RM，确认可发送的数据和预算。每轮与原版同题对照，用核验结果指导下一轮。')),
        ('consent', t('Choose whether to share', '由你决定是否分享'),
         t('If the gain holds up, would you like to contribute the algorithm? Preview the patch and evidence. Decline to keep it private.',
           '改进可复现后，系统会问“愿意把算法贡献给社区吗？”你可以先看补丁和证据，也可以只留给自己用。')),
        ('dev', t('Test in development', '在开发版试用'),
         t('Only approved materials enter dev. Leave out private data and credentials. Others can reproduce the gain and check for regressions.',
           '只有你确认的内容才进入开发版。排除业务数据、录音和密钥。社区可以复现实验，查找退步。')),
        ('stable', t('Review for stable', '维护者决定是否合入'),
         t('Review proofs and rerun every affected benchmark in full. Maintainers decide whether to ship the change in the next stable release.',
           '独立复核证明，跑完受影响的全量基准。即使评测通过，也由维护者决定是否合入稳定版。')),
    ]
    loop = ''.join(f'''<div class="oa-step oa-{key}" role="listitem"><small>{i}</small><h3>{title}</h3><p>{body}</p></div>'''
                   for i, (key, title, body) in enumerate(steps, 1))
    return f'''<section id="vision" aria-labelledby="vision-title">
      <span class="oa-index">{t('01 / Goal', '01 / 目标')}</span>
      <h2 id="vision-title">{t('Which projects should I fund?', '预算有限，选哪些项目？')}</h2>
      <p>{t('We plan to release the solver and recursive self-improvement (RSI) tools together. For everyday decisions, describe the problem and confirm the formulation. The solver handles the search.',
            '我们计划一起发布求解器和递归自我改进工具（RSI）。日常使用只需把问题讲清楚，确认模型。怎么求解，交给系统。')}</p>
      <div class="oa-goals">{cards}</div>
      <fieldset id="project-choices" disabled>
        <legend>{t('Try a different selection · Budget 5', '试选其他组合 · 预算 5 万元')}</legend>
        <div>{choices}</div>
        <output id="choice-result" aria-live="polite">{t('Cost 5 · Return 16 · Proven optimal', '花费 5 万元 · 收益 16 万元 · 已证明最优')}</output>
      </fieldset>
      <p class="oa-foot">{t('For combinatorial problems, we aim to prove optimality or give a theoretical bound on how much you could still save. Feasibility alone leaves the gap unknown. Proofs apply to the model you confirmed.',
           '组合问题的目标是证明最优，或至少给出理论保证，说明最多还能改善多少。只证明可行时，差距仍未知。证明适用于你确认的模型。')}
        <a href="{proof}">{t('Which algorithms have Lean proofs?', '哪些算法已有 Lean 证明？')} ↗</a></p>
      <div class="oa-loop-frame">
        <h3 id="loop-title">{t('Planned · How a hard case could improve the solver for everyone', '产品计划 · 遇到难题，如何让更多人受益？')}</h3>
        <div class="oa-loop" role="list" aria-labelledby="loop-title">{loop}</div>
        <p class="oa-return">{t(f'Today, <a href="{rsi}">RSI runs from source</a>. Private experiments from a session and community submissions are planned. <a href="#next">See the release plan →</a>',
            f'目前 <a href="{rsi}">RSI 需要从源码运行</a>。从会话发起私人实验和向社区投稿仍在规划中。<a href="#next">查看发布计划 →</a>')}</p>
      </div>
    </section>'''
