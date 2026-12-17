"""Show the solver journey with a real knapsack and the proposed contribution workflow."""
import json
from pathlib import Path


def render(lang, resource):
    def t(en, zh):
        return en if lang == 'en' else zh

    plan = resource(t('plan.md#from-a-spoken-request-to-a-proof', 'plan.zh-CN.md#从一句话到一份证明'))
    voice = resource(t('guide.md#dictation', 'guide.zh-CN.md#口述需求'))
    proof = resource(t('formal-verification.en.md', 'formal-verification.md'))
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
         t('Can a project be partially funded? You confirm each is all or nothing, at most once. The assistant shows the goal of maximizing return and the spending cap of 5.',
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
    return f'''<section id="vision" aria-labelledby="vision-title">
      <span class="oa-index">{t('01A / Using the assistant', '01A / 用户怎么用')}</span>
      <h2 id="vision-title">{t('Which projects should I fund?', '预算有限，选哪些项目？')}</h2>
      <p>{t('You work with the assistant. Review the requirements and check the result. You can change a constraint and solve again without choosing an algorithm or changing the installed solver.',
            '你只需和助手核对需求、查看方案和证明。条件变了，修改后重新求解即可。全程无需选择算法，也不会改动已安装的求解器。')}</p>
      <div class="oa-goals">{cards}</div>
      <fieldset id="project-choices" disabled>
        <legend>{t('Try a different selection · Budget 5', '试选其他组合 · 预算 5 万元')}</legend>
        <div>{choices}</div>
        <output id="choice-result" aria-live="polite">{t('Cost 5 · Return 16 · Proven optimal', '花费 5 万元 · 收益 16 万元 · 已证明最优')}</output>
      </fieldset>
      <p class="oa-foot">{t('A proof applies to the confirmed model. If an optimum is out of reach, the goal is to bound the remaining improvement. A feasible solution alone leaves the gap unknown.',
           '证明适用于你确认的模型。无法证明最优时，目标是给出剩余改进空间的上限。只有可行解时，差距仍未知。')}
        <a href="{proof}">{t('What do the proofs cover?', '证明覆盖哪些范围？')} ↗</a></p>
    </section>'''


def solver_updates(lang, resource):
    def t(en, zh):
        return en if lang == 'en' else zh

    rsi = resource(t('rsi.en.md#run-a-small-experiment', 'rsi.md#内部研发运行一次小规模实验'))
    plan = resource(t('plan.md#how-a-hard-problem-can-improve-the-shared-solver', 'plan.zh-CN.md#难题如何推动社区改进'))
    install = resource(t('guide.md#installation', 'guide.zh-CN.md#安装'))
    steps = [
        ('dev', t('Development', '开发版试验'),
         t('Freeze each candidate and the original solver. Compare both under the same limits. Only developers testing the candidate run it.',
           '固定候选代码和原版，在相同预算下对照。只有主动试用的人才会运行开发版候选。')),
        ('check', t('Independent checks', '独立验收'),
         t('Review the algorithm proof and replay individual certificates. Run each affected benchmark in full. Report regressions and test unseen cases separately.',
           '检查算法证明，独立复验逐题证书。跑完受影响的全量基准，列出退步，另测未见题。')),
        ('stable', t('Maintainer decision', '维护者决定是否发布'),
         t('Maintainers may decline, request changes or merge. They build and test the stable package before release.',
           '维护者可以拒绝、要求修改或批准合入。获批算法编入新的稳定版，验证安装包后发布。')),
        ('install', t('User upgrade', '用户选择升级'),
         t('Install the new version to use the change. Existing installations keep working. Saved proofs still refer to the original problems.',
           '安装新版本后，后续求解才会用到新算法。未升级的用户继续使用原版，旧证书仍对应原题。')),
    ]
    loop = ''.join(f'''<div class="oa-step oa-{key}" role="listitem"><small>{i}</small><h3>{title}</h3><p>{body}</p></div>'''
                   for i, (key, title, body) in enumerate(steps, 1))
    return f'''<section id="solver-updates" aria-labelledby="solver-updates-title">
      <span class="oa-index">{t('01B / Solver development', '01B / 求解器研发')}</span>
      <h2 id="solver-updates-title">{t('How does the solver change?', '求解器如何更新？')}</h2>
      <p>{t('Recursive self-improvement (RSI) runs separately. Its experiments produce candidate algorithms. Solving a problem never starts an experiment or submits it to the community.',
           '团队通过独立的递归自我改进（RSI）实验开发候选算法。日常求解不会启动实验，也不会把你的问题发到社区。')}</p>
      <div class="oa-sources">
        <article id="team-research">
          <h3>{t('Project research', '来源一 · 团队研发')}</h3>
          <p>{t('The team studies timeouts, missing solutions and weak proofs in public benchmarks. It proposes improvements, tests them and uses the failures to guide the next round.',
             '团队从公开基准中找出超时、缺解或证明薄弱的问题。每轮提出算法和证明，复现实验，再用失败案例指导下一轮。')}</p>
          <a href="#progress">{t('See the research rounds', '查看逐轮实验')} ↓</a>
        </article>
        <article id="private-experiments">
          <h3>{t('Optional community contributions · Planned', '来源二 · 自愿贡献（规划中）')}</h3>
          <p>{t('Volunteers could connect a GPT or RM for a private experiment. After a reproducible gain, they could keep it private or preview a contribution. Only explicitly approved code and evidence would be shared.',
             '用户可选择接入自己的 GPT 或 RM 做私人实验。改进能复现后，系统才会询问是否贡献。默认仅自己使用，只有明确授权的代码和证据才会公开。')}</p>
          <a href="{plan}">{t('See a sample invitation', '查看贡献邀请示例')} ↗</a>
        </article>
      </div>
      <div class="oa-loop-frame">
        <h3 id="loop-title">{t('Planned path from candidate to installed version', '发布计划 · 候选算法怎样到达用户手中')}</h3>
        <div class="oa-loop" role="list" aria-labelledby="loop-title">{loop}</div>
        <p class="oa-return">{t(f'Today, <a href="{rsi}">RSI runs from source</a>. Source users <a href="{install}">rebuild or reinstall</a> to upgrade. A joint release of the solver and optional RSI tools is planned. <a href="#next">Milestones ↓</a>',
            f'目前 <a href="{rsi}">RSI 从源码运行</a>，源码用户通过<a href="{install}">重新构建或安装</a>升级。求解器与可选 RSI 工具的配套发布仍在规划中。<a href="#next">查看里程碑 ↓</a>')}</p>
      </div>
    </section>'''
