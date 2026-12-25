"""One line per RSI round, newest first, with the current state of the evaluation."""
from collections import Counter
import json
from pathlib import Path

from . import server

ROUNDS = Path(__file__).resolve().parents[3] / 'docs/rsi-history/rounds.json'
VERDICTS = {
    'passed': ('Passed', '达标'), 'missed': ('Missed', '未达标'), 'measured': ('Measured', '仅测量'),
    'stage': ('Stage', '中间阶段'), 'development': ('Development', '仅开发'),
}
AREAS = {
    'lp': ('Linear', '线性规划'), 'milp': ('Mixed-integer', '混合整数'), 'knapsack': ('Knapsack', '背包'),
    'tsp': ('Tours', '旅行商'), 'cvrp': ('Vehicle routes', '车辆路径'),
}


def load():
    rows = json.loads(ROUNDS.read_text())
    if ([r['round'] for r in rows] != list(range(1, len(rows) + 1))
            or any(r['verdict'] not in VERDICTS or r['area'] not in AREAS for r in rows)):
        raise ValueError('Every round needs one line with a known area and verdict')
    counts = server.acceptance()['counts']
    want = f'{counts["baseline"]["feasible"]} → {counts["candidate"]["feasible"]} / 240'
    if any(want not in text for text in rows[60]['result'].values()):
        raise ValueError('The v61 line differs from its accepted session')
    return rows


def table(t, data, arms):
    """Counts of one server session, one column per arm."""
    rows = []
    for key, label in (('feasible', t('Feasible solution', '有可行解')), ('bounded', t('Finite lower bound', '有有限下界')),
                       ('near_reference', t('Within 1% of reference', '距参考值 ≤ 1%')),
                       ('within_1pct', t('Proven gap ≤ 1%', '自证差距 ≤ 1%')),
                       ('optimal', t('Optimal', '最优')), ('infeasible', t('Infeasible', '不可行'))):
        rows.append(f'<tr><th scope="row">{label}</th>'
                    + ''.join(f'<td>{data["counts"][arm][key]}/{data["models"]}</td>' for arm, _ in arms) + '</tr>')
    head = ''.join(f'<th scope="col">{name}</th>' for _, name in arms)
    limit = f'{data["repeats"]} × {data["wall_seconds"]} {t("s", "秒")}'
    return (f'<table><thead><tr><th scope="col">MIPLIB · {limit}</th>{head}</tr></thead>'
            f'<tbody>{"".join(rows)}</tbody></table>')


def long_status(t):
    data = server.long()
    folder = server.SOURCE
    if data is None:
        return t(f'The 600-second run of v61 and HiGHS on the same 240 models is <a href="{folder}registrations/{server.LONG}.json">registered</a> and has no published result yet. A session that does not complete publishes nothing.',
                 f'v61 与 HiGHS 在同样 240 题上的 600 秒长时限测试已<a href="{folder}registrations/{server.LONG}.json">登记</a>，尚无公开结果。跑不完的会话不发布任何成绩。')
    a, b = data['counts']['candidate'], data['counts']['highs']
    return t(f'With 600 seconds per model and one run each, v61 has feasible solutions on {a["feasible"]} models and proves {a["optimal"]} optimal. HiGHS reports {b["feasible"]} and {b["optimal"]}. This tier only reports. It is not compared with the 30-second counts.',
             f'每题 600 秒、各跑一次，v61 有可行解 {a["feasible"]} 题，证明最优 {a["optimal"]} 题。HiGHS 分别为 {b["feasible"]} 题和 {b["optimal"]} 题。这一档只报告，不与 30 秒的题数比较。') + (
             f' <a href="{folder}results/{server.LONG}/summary.json">{t("Summary", "汇总")} JSON ↗</a>')


def origins(t):
    """Separate the wider reader from better search, and name every weaker bound."""
    s = server.sources()
    new, gained = s['gained_newly_read'], s['gained']
    if (new['bounded'], new['optimal']) != (gained['bounded'], 0) or list(s['weaker_bounds']) != ['dano3_5']:
        raise ValueError('Reword where the v61 gains come from')
    old, now = s['weaker_bounds']['dano3_5']
    return t(f'v61 reads {s["newly_read"]} models that v57 rejected for size or syntax. All {gained["bounded"]} new bounds and {new["feasible"]} of the {gained["feasible"]} new solutions come from these. The other {gained["feasible"] - new["feasible"]} solutions and all {gained["optimal"]} new optima are on models both versions read. On those, {s["stronger_bounds"]} bounds got stronger and one got weaker: <code>dano3_5</code> fell from {old} to {now}.',
             f'v57 因规模或语法拒绝的题中，v61 能读入 {s["newly_read"]} 题。新增的 {gained["bounded"]} 个下界全部来自这些题，{gained["feasible"]} 个新可行解中也有 {new["feasible"]} 个。其余 {gained["feasible"] - new["feasible"]} 个可行解和全部 {gained["optimal"]} 个新最优都在两版均能读入的题上。这些题中有 {s["stronger_bounds"]} 题下界变强，1 题变弱：<code>dano3_5</code> 从 {old} 降到 {now}。')


def latest(lang):
    """The accepted session of the newest round."""
    def t(en, zh):
        return en if lang == 'en' else zh

    rows, data = load(), server.acceptance()
    old, new, peer = (data['counts'][k] for k in ('baseline', 'candidate', 'highs'))
    return f'''<section id="latest-round" aria-labelledby="latest-title">
      <span class="oa-index">{t('Latest round', '最新一轮')} · v{len(rows)}</span>
      <h2 id="latest-title">{t(f'v61 was accepted: {old["feasible"]} → {new["feasible"]} MIPLIB models with a verified solution',
                              f'v61 通过验收：有可行解的 MIPLIB 题从 {old["feasible"]} 增至 {new["feasible"]}')}</h2>
      <p>{t(f'On all 240 models, finite lower bounds rose from {old["bounded"]} to {new["bounded"]} and proved optima from {old["optimal"]} to {new["optimal"]}, with no claim lost. A second copy of v57 ran beside it and matched v57 on every count, so machine noise does not explain the gains. HiGHS still finds more solutions ({peer["feasible"]}) and reports more optima ({peer["optimal"]}). v61 was developed on these public models, so this says nothing about unseen ones.',
            f'在全部 240 题上，有有限下界的题从 {old["bounded"]} 增至 {new["bounded"]}，证明最优的题从 {old["optimal"]} 增至 {new["optimal"]}，没有失去任何结论。同场另跑了一份 v57，各项题数与 v57 完全一致，所以这些增量不是机器噪声。HiGHS 找到的可行解（{peer["feasible"]} 题）和报告的最优（{peer["optimal"]} 题）仍然更多。v61 就是在这些公开题上开发的，结果不能推断到没见过的题。')}</p>
      <div class="oa-scroll oa-statistics" tabindex="0" role="region" aria-label="{t('v61 acceptance counts', 'v61 验收题数')}">
      {table(t, data, (('baseline', 'v57'), ('candidate', 'v61'), ('highs', 'HiGHS'), ('baseline_twin', t('v57 copy', 'v57 副本'))))}</div>
      <p class="oa-foot">{t('A model counts only when all three single-threaded runs agree.', '三次单线程运行都成立才计入。')}
        <a href="{server.SOURCE}{t('README.md', 'README.zh-CN.md')}">{t('Protocol', '评测协议')} ↗</a> ·
        <a href="../benchmarks/server/results/{server.ACCEPTANCE}/results.csv" download>{t('Per model', '逐题结果')} CSV ↓</a> ·
        <a href="../benchmarks/server/results/{server.ACCEPTANCE}/summary.json" download>{t('Summary', '汇总')} JSON ↓</a></p>
      <p><b>{t('Where the gains come from.', '增量从哪里来。')}</b> {origins(t)}</p>
      <p>{long_status(t)}</p>
    </section>'''


def overview(lang, report):
    """One line per round."""
    def t(en, zh):
        return en if lang == 'en' else zh

    rows = load()
    counts = Counter(r['verdict'] for r in rows)
    lines = []
    for r in reversed(rows):
        n, verdict = r['round'], r['verdict']
        lines.append(f'<tr class="oa-{verdict}"><th scope="row"><a href="{report}#round-{n}">v{n}</a></th>'
                     f'<td>{t(*AREAS[r["area"]])}</td><td>{r["change"][lang]}</td><td>{r["result"][lang]}</td>'
                     f'<td><span class="oa-verdict">{t(*VERDICTS[verdict])}</span></td></tr>')
    title = t(f'All {len(rows)} rounds', f'全部 {len(rows)} 轮')
    return f'''<section id="all-rounds" aria-labelledby="all-title">
      <span class="oa-index">{t('Overview', '总览')}</span>
      <h2 id="all-title">{title}</h2>
      <p>{t(f'{counts["passed"]} rounds met the target set before the run and {counts["missed"]} missed it. {counts["measured"]} were measured without a pass mark, {counts["stage"]} were stages scored together with v53 and {counts["development"]} never had its own evaluation. Test sets, limits and hosts differ between rounds, so read each line against its own baseline. The lines do not add up to a curve.',
            f'{counts["passed"]} 轮达到运行前设定的目标，{counts["missed"]} 轮未达到。{counts["measured"]} 轮只做测量，没有设合格线。{counts["stage"]} 轮是中间阶段，随 v53 一起验收。{counts["development"]} 轮没有单独评测。各轮的题组、时限和机器不同，每行只与自己的基线比较，不能连成一条曲线。')}</p>
      <div class="oa-scroll oa-ledger" tabindex="0" role="region" aria-label="{title}">
      <table><thead><tr><th scope="col">{t('Round', '轮次')}</th><th scope="col">{t('Area', '问题')}</th>
        <th scope="col">{t('What changed', '改了什么')}</th><th scope="col">{t('Result', '结果')}</th>
        <th scope="col">{t('Verdict', '判定')}</th></tr></thead><tbody>{''.join(lines)}</tbody></table></div>
    </section>'''
