"""Where the solver stands against other solvers, and the steps that led there.

Both parts count from published results. Texts that state a count of verdicts are checked against it.
"""
from collections import Counter
import json
import re

from . import tracks
if __package__.startswith('tools.'):
    from ..rsi.reports import ledger, server
else:
    from rsi.reports import ledger, server

NETLIB = tracks.DATA.parent / 'final/netlib-v60-30s.json'
MARKS = {'ahead': '▲', 'level': '●', 'behind': '▼', 'none': '–'}
COMBINATORIAL = ('knapsack', 'assignment', 'facility', 'set-cover')
# First and last round of a step, the round whose result it shows, and the texts.
STEPS = (
    (1, 10, 6, 'Start small, with exact answers', '从小题开始，答案必须精确',
     'Every solution is checked in exact arithmetic. Linear programs, knapsacks and packing get their first certificates.',
     '每个解都用精确算术复核。线性规划、背包和装箱有了第一批证书。'),
    (11, 19, 16, 'Meet real problems', '第一次面对真实难题',
     'First bounds and solutions on MIPLIB. Exact bounds are recovered from fast floating-point results.',
     '在 MIPLIB 的真实题上拿到首批下界和可行解，并从快速的浮点结果恢复精确的界。'),
    (20, 23, 21, 'Add routes', '学会规划路线',
     'Tours and vehicle routes get a search and lower bounds of their own.',
     '旅行商和车辆路径有了专门的搜索和下界。'),
    (24, 43, 43, 'From the lab to the command line', '从实验代码到命令行工具',
     'Users can run it. A second program can replay every step of the search tree.',
     '用户可以直接运行，搜索树的每一步都能由另一个程序重查。'),
    (44, 55, 55, 'Ten rounds stall, then a new idea', '连续十轮收效甚微，换思路后突破',
     'Rounds 44 to 53 tuned the general search and gained in one problem family only. With a certificate made for knapsacks, the bounds then met on all twelve new test problems.',
     'v44 到 v53 反复改进通用搜索，只在一类题上有收获。随后专为背包设计证书，12 道新题的上下界全部相等。'),
    (56, 61, 61, 'Test on whole libraries', '不再挑题，跑完整题库',
     'All 240 MIPLIB models, next to HiGHS and a second copy of the old version that measures noise.',
     '240 道 MIPLIB 全部参加，与 HiGHS 同场，另跑一份旧版测量噪声。'),
)


def grade(better, worse):
    """Ahead or behind only if a sign test says so, as in the registered routing test."""
    if tracks.sign(better, worse) >= .01:
        return 'level'
    return 'ahead' if better > worse else 'behind'


def share(ours, theirs, total):
    """Models with a plan are compared by count. Two percent of the test set count as level."""
    return 'level' if abs(ours - theirs) <= .02 * total else 'ahead' if ours > theirs else 'behind'


def standing(t):
    """Rows of the overview: key, name, test set, others, evidence, plan with a verdict, and certified optima."""
    count = {name: tracks.count(name) for name in tracks.TRACKS}
    claims = {name: tracks.claimed(name) for name in tracks.TRACKS}
    routes = tracks.routing()
    lost = [key for key, cell in routes.items() if cell['verdict'] != 'ahead']
    if lost != [('CVRP', 300, 'hgs')] or routes[lost[0]]['verdict'] != 'open':
        raise ValueError('Reword the routing row')
    lp = json.loads(NETLIB.read_bytes())
    ours, highs, duel = lp['results']['oa'], lp['results']['highs'], lp['objectives']
    if set(duel) != {'tie', 'oa_only'} or highs['shifted_geomean_ms'] >= ours['shifted_geomean_ms']:
        raise ValueError('Reword the linear programming row')
    mip = server.acceptance()['counts']
    a, b = mip['candidate'], mip['highs']
    tested = tracks.proofs()
    group = {key: sum(tested[name][key] for name in COMBINATORIAL) for key in ('total', 'ahead', 'same', 'behind', 'proved', 'equal', 'claimed')}

    def plans(c):
        return grade(c['ahead'], c['behind']), t(f'better on {c["ahead"]}, same on {c["same"]}, worse on {c["behind"]}',
                                                 f'{c["ahead"]} 题更好，{c["same"]} 题相同，{c["behind"]} 题更差')

    def proofs(c, claimed):
        """Two different things, so there is no verdict: bounds with a checked certificate, and what others say of themselves."""
        strict = c.get('equal', c['proved'])
        note = '' if strict == c['proved'] else t(f'{strict} strictly equal, the others within 1e-6<br>', f'其中 {strict} 题严格相等，其余相差在百万分之一以内<br>')
        return (c['proved'], c['total'], note + t(f'others report up to {claimed}', f'对手自报最多 {claimed} 题'))

    new, dev, accepted = (t('New problems, registered test', '全新题 · 事先登记'), t('Public problems, development run', '公开题 · 开发测试'),
                          t('Public problems, accepted round', '公开题 · 正式验收'))
    silent = t('others do not report optimality', '对手不判断是否最优')
    return (
        ('routes', t('Vehicle routing', '车辆路径'), '', 'HGS-CVRP, PyVRP, OR-Tools', new,
         ('ahead', t(f'cheaper in {len(routes) - 1} of {len(routes)} comparisons, undecided against HGS-CVRP at 300 s',
                     f'{len(routes)} 组对比 {len(routes) - 1} 组领先，300 秒时与 HGS-CVRP 未分胜负')), (None, None, t('Has lower bounds, which rarely meet the plan. Not counted in this test.', '有下界，但很少和方案成本相遇。这组测试没有统计'))),
        ('combinatorial', t('Knapsack, assignment, facility, covering', '背包、指派、选址、覆盖'), group['total'], 'HiGHS, SCIP, CP-SAT', new,
         plans(group), proofs(group, group['claimed'])),
        ('nonconvex', t('Nonconvex', '非凸优化'), count['qplib']['total'], 'SCIP, CP-SAT, HiGHS', dev, plans(count['qplib']), proofs(count['qplib'], claims['qplib'])),
        ('tours', t('Traveling salesman', '旅行商'), count['tsp']['total'], 'LKH, OR-Tools', dev, plans(count['tsp']),
         (count['tsp']['proved'], count['tsp']['total'], silent)),
        ('convex', t('Convex quadratic', '凸二次规划'), count['convex-qp']['total'], 'HiGHS, OSQP, Clarabel, PIQP', dev,
         plans(count['convex-qp']), proofs(count['convex-qp'], claims['convex-qp'])),
        ('linear', t('Linear', '线性规划'), lp['results']['oa']['models'], 'HiGHS', accepted,
         ('level', t(f'same on {duel["tie"]}, HiGHS timed out on {duel["oa_only"]} but is faster', f'{duel["tie"]} 题相同，HiGHS 另有 {duel["oa_only"]} 题超时，但它更快')),
         proofs(dict(proved=ours['optimal'], total=ours['models']), highs['optimal'])),
        ('integer', t('Mixed-integer', '混合整数'), 240, 'HiGHS', accepted,
         (share(a['feasible'], b['feasible'], 240), t(f'plans on {a["feasible"]}, HiGHS on {b["feasible"]}', f'{a["feasible"]} 题有方案，HiGHS {b["feasible"]} 题')),
         proofs(dict(proved=a['optimal'], total=240), b['optimal'])),
    )


def terms(t, short):
    """Four words that must not be mixed up."""
    words = [
        (t('Solving', '求解'), t('Find a plan. A second program recomputes its cost. That shows how good the plan is, not that no better one exists.',
                               '找到一个方案，成本由另一个程序重算。这说明方案有多好，不说明没有更好的。')),
        (t('Bounds meet', '上下界相遇'), t('The cost of the plan is an upper bound, and the search also gives a lower bound. If both are equal, this problem has no better plan. Most solvers compute them with rounding and report the result themselves.',
                                      '方案的成本是上界，搜索同时给出下界。两者相等，这道题就没有更好的方案。多数求解器带着舍入误差计算，自己报告结论。')),
        (t('Certificate', '证书'), t('The derivation of the lower bound, written down. Another program checks it against the problem, in exact arithmetic. It holds for this one problem.',
                                  '把下界的推导写下来，由另一个程序对照原题精确复查。它只对这一道题有效。')),
        (t('Theorem', '定理'), t('A mathematical proof for all problems. In Lean we proved that the rules for checking certificates of integer programs never accept a wrong lower bound. We did not prove that the search always finds the best plan.',
                              '对所有题都成立的数学证明。我们在 Lean 里证明了：整数规划证书的检查规则不会接受错误的下界。我们没有证明搜索一定能找到最好的方案。')),
    ]
    more = '' if short else t('<p class="oa-foot">Which other certificates have a theorem is listed in the <a href="SCOPE.en.md">proof scope</a>. The fast checker of the tests is a separate Rust program, not proved line by line. It agreed with the proved one on 3,000 certificates. In the older records below, “proved optimal” means that the bounds are strictly equal and the certificate was accepted.</p>',
                              '<p class="oa-foot">还有哪些证书有对应的定理，见<a href="SCOPE.md">证明范围</a>。测试里用的快速检查器是另一个 Rust 程序，没有逐行证明，在 3,000 份证书上与证明过的版本结论一致。下面较早的记录里，“证明最优”指上下界严格相等，而且证书通过了复查。</p>')
    more = more.replace('SCOPE', tracks.SOURCE.replace('solver-tracks/', 'docs/formal-verification'))
    return '<dl class="oa-terms">' + ''.join(f'<div><dt>{a}</dt><dd>{b}</dd></div>' for a, b in words) + '</dl>' + more


def board(lang, anchor):
    """The answer to the first question of a visitor, on the home page and on top of the progress page."""
    def t(en, zh):
        return en if lang == 'en' else zh

    rows = standing(t)
    plan = Counter(row[5][0] for row in rows)
    tested, count = tracks.proofs(), {name: tracks.count(name) for name in ('qplib', 'milp')}
    better = [name for name, c in tested.items() if c['proved'] > c['claimed']]
    if plan != dict(ahead=3, level=3, behind=1) or sorted(better) != ['facility', 'knapsack'] or any(c['proved'] >= tracks.claimed(name) for name, c in count.items()):
        raise ValueError('Reword the summary of the overview')
    words = {'ahead': t('Ahead', '领先'), 'level': t('Level', '持平'), 'behind': t('Behind', '落后')}

    def cell(verdict):
        key, text = verdict
        return f'<td class="oa-{key}"><b><i aria-hidden="true">{MARKS[key]}</i>{words[key]}</b><small>{text}</small></td>'

    def certified(found):
        proved, total, text = found
        head = '' if proved is None else f'<b>{proved} / {total}</b>'
        return f'<td class="oa-certified">{head}<small>{text}</small></td>'

    body = ''.join(f'<tr data-family="{key}"><th scope="row">{name}<small>{others}</small><small>{evidence}{t(f", {total} problems", f" · {total} 题") if total else ""}</small></th>'
                   f'{cell(quality)}{certified(proved)}</tr>' for key, name, total, others, evidence, quality, proved in rows)
    mip = tracks.count('milp')
    tested = tracks.proofs().values()
    exact, certified = sum(c['exact']['proved'] for c in tested), sum(c['proved'] for c in tested)
    home = anchor == 'results'
    more = (f'<a href="#evolution">{t("How it got here", "怎样一步步走到这里")} →</a> · <a href="#full-results">{t("All results", "全部评测结果")} →</a>' if home else
            f'<a href="#library-results">{t("Every test set in numbers", "各题库的完整数字")} ↓</a>')
    return f'''<section id="{anchor}" aria-labelledby="{anchor}-title">
      <span class="oa-index">{t('Today, against other solvers', '现在的水平 · 和其他求解器比')}</span>
      <h2 id="{anchor}-title">{t('Solving has mostly caught up, and our bounds come with certificates', '求解大多已经追上，下界附证书可查')}</h2>
      <p>{t(f'Against widely used open-source solvers, our plans are ahead on {plan["ahead"]} kinds of problems, level on {plan["level"]} and behind on {plan["behind"]}. To say that no better plan exists, a solver also needs a lower bound that meets the cost of its plan. We write a certificate for that bound, which anyone can check again. On knapsacks and facility location our bounds meet more often than others report, on nonconvex and general mixed-integer problems far less often.',
            f'和常用的开源求解器比，我们找到的方案在 {plan["ahead"]} 类问题上领先，{plan["level"]} 类持平，{plan["behind"]} 类落后。要说没有更好的方案，还需要一个和方案成本相遇的下界，我们把这个下界写成别人可以重新检查的证书。背包和选址上，我们做到的题比对手自报的还多；非凸和一般混合整数则少得多。')}</p>
      <div class="oa-scroll oa-board" role="region" tabindex="0" aria-label="{t('Standing against other solvers', '与其他求解器相比的水平')}"><table>
        <thead><tr><th scope="col">{t('Problem', '问题')}</th><th scope="col">{t('Solving: how good are the plans?', '求解：方案好不好')}</th><th scope="col">{t('Guarantee: bounds meet, certificate checked', '保证：上下界相遇，证书已复查')}</th></tr></thead>
        <tbody>{body}</tbody></table></div>
      {terms(t, home)}
      <p class="oa-foot">{t(f'What others report rests on trust in the program and its rounding. Linear and convex solvers also return dual values, which we did not check. SCIP has an exact mode that writes certificates too: on the 192 new problems {exact} were accepted, ours {certified}. Gurobi and Concorde did not take part. Development runs use libraries on which we tuned, so they do not predict new problems. A newer mixed-integer search does better there (better on {mip["ahead"]}, worse on {mip["behind"]}) but is not accepted yet, so it does not count here.',
                            f'对手自报的结论，要靠相信程序和它的舍入误差。线性规划和凸优化求解器还会返回对偶值，我们没有检查。SCIP 有一种精确模式，也能输出证书：在那 192 道新题上，它有 {exact} 题通过复查，我们有 {certified} 题。Gurobi 和 Concorde 没有参加。“开发测试”用的是我们调参的题库，不能说明新题上的表现。混合整数有一个更新的搜索，在开发测试中 {mip["ahead"]} 题更好、{mip["behind"]} 题更差，但还没有正式验收，所以这里不算。')}</p>
      <p class="oa-foot">{more}</p>
    </section>'''


def evolution(lang, report):
    """Eight steps, each with the change of one published result."""
    def t(en, zh):
        return en if lang == 'en' else zh

    rounds = ledger.load()
    latest = len(rounds)
    if [first for first, *_ in STEPS] != [1, *(last + 1 for _, last, *_ in STEPS[:-1])] or STEPS[-1][1] != latest:
        raise ValueError('Every round belongs to one step')

    def bar(before, after, total):
        return (f'<span class="oa-gain" aria-hidden="true"><i style="width:{100 * before / total:.1f}%"></i>'
                f'<b style="width:{100 * (after - before) / total:.1f}%"></b></span>')

    def step(when, title, text, result, before, after, total):
        return (f'<li><div><small>{when}</small><h3>{title}</h3><p>{text}</p></div>'
                f'<div class="oa-effect" title="{before} → {after} / {total}"><p><strong>{before} → {after}</strong><span>/ {total}</span></p>'
                f'{bar(before, after, total)}<small>{result}</small></div></li>')

    items = ''
    for first, last, shown, en, zh, text, text_zh in STEPS:
        entry = rounds[shown - 1]
        found = re.fullmatch(r'(.+?)\s*(\d+) → (\d+) / (\d+)', entry['result'][lang])
        if not found:
            raise ValueError(f'Round {shown} has no counts to show')
        # A result that names no library gets its kind of problem.
        label = found[1] if re.search('Netlib|LIB|Library', found[1]) else f'{t(*ledger.AREAS[entry["area"]])} · {found[1]}'
        items += step(f'v{first}–v{last}', t(en, zh), t(text, text_zh), f'{label} · <a href="{report}#round-{shown}">v{shown}</a>', *map(int, found.groups()[1:]))
    old, new = tracks.count('knapsack', 'oa-before'), tracks.count('knapsack', 'oa-first')
    trial = tracks.control()['with-2']
    items += step(t('v0.1, in development', 'v0.1 · 开发版'), t('One search per kind of problem', '一类问题配一种专用搜索'),
                  t(f'Vehicle routing now beats PyVRP and OR-Tools on new problems. An AI agent improved the knapsack search in four rounds, without manual edits, and it beat the original on {trial["ahead"]} of {trial["total"]} new problems.',
                    f'车辆路径在全新的题上超过了 PyVRP 和 OR-Tools。AI 用四轮自主改进背包搜索，没有人手工修改，在 {trial["total"]} 道新题上有 {trial["ahead"]} 题好于原版。'),
                  t('Knapsacks where no other solver is better', '背包：没有对手比我们更好的题'), old['total'] - old['behind'], new['total'] - new['behind'], new['total'])
    first, last = ([tracks.count(name, ours) for name in COMBINATORIAL] for ours in ('oa-first', 'oa'))
    items += step(t('v0.1, in development', 'v0.1 · 开发版'), t('Lower bounds with a certificate', '下界附上可以复查的证书'),
                  t('One kind of certificate now covers knapsacks, assignment, set cover and facility location. A theorem in Lean says that its rules never accept a wrong lower bound. On new knapsacks and facility location problems our bounds meet more often than other solvers report.',
                    '背包、指派、集合覆盖和设施选址共用一种下界证书，Lean 里的定理保证检查规则不会接受错误的下界。在全新的背包和选址题上，上下界相遇的题比对手自报的还多。'),
                  t('Bounds meet, certificate checked, public problems', '公开题：上下界相遇，证书已复查'), *(sum(c['proved'] for c in part) for part in (first, last)), sum(c['total'] for c in last))
    kind = {'passed': 'met', 'missed': 'missed'}
    strip = ''.join(f'<li class="oa-{kind.get(r["verdict"], "other")}"><a href="{report}#round-{r["round"]}" title="v{r["round"]} · {r["change"][lang]} · {t(*ledger.VERDICTS[r["verdict"]])}">'
                    f'<span>v{r["round"]} {t(*ledger.VERDICTS[r["verdict"]])}</span></a></li>' for r in rounds)
    tally = Counter(kind.get(r['verdict'], 'other') for r in rounds)
    return f'''<section id="evolution" aria-labelledby="evolution-title">
      <span class="oa-index">{t('How it got here', '一步步怎么走来')}</span>
      <h2 id="evolution-title">{t('Eight steps from round 1 to v0.1', '从第 1 轮到 v0.1，一共八步')}</h2>
      <p>{t('In each round AI agents change the algorithm, and a fixed checker decides whether the result counts. Each step below shows one result before and after. The test sets differ, so compare a step only with itself.',
            '每一轮由 AI 智能体修改算法，再由固定的检查器判定结果算不算数。下面每一步给出一项前后对比。各步的题组不同，只能和自己的上一版比。')}</p>
      <ol class="oa-steps">{items}</ol>
      <div class="oa-rounds"><p>{t('All rounds, one square each', '全部轮次，一格一轮')}
        <span class="oa-met"><i></i>{t('Target met', '达标')} {tally["met"]}</span><span class="oa-missed"><i></i>{t('Missed', '未达标')} {tally["missed"]}</span><span class="oa-other"><i></i>{t('No target of its own', '没有单独设目标')} {tally["other"]}</span></p>
        <ol class="oa-strip">{strip}</ol></div>
    </section>'''


def fold(anchor, title, gist, body, shown=False):
    return f'''<details class="oa-fold" data-holds="{anchor}"{" open" if shown else ""}><summary><strong>{title}</strong><span>{gist}</span></summary>
    {body}
    </details>'''


def full(lang, comparison, card, deadlines, rounds, report):
    """All detailed results. The main tables are open, the long lists wait until a reader or a link asks for them."""
    def t(en, zh):
        return en if lang == 'en' else zh

    def wrap(body):
        return f'<div class="progress-story">\n{body}\n</div>'

    latest, every = ledger.latest(lang), ledger.overview(lang, report)
    total = len(ledger.load())
    return f'''<section class="section oa-full" id="full-results" aria-labelledby="full-title">
      <div class="section-heading"><div class="eyebrow">{t('Everything else', '完整结果')}</div>
      <h2 id="full-title">{t('All evaluation results', '全部评测结果')}</h2>
      <p>{t('The main tables come first, and the closed parts have the details for each model and round. Nothing was left out, including timeouts, missing solutions and weaker bounds.', '主要的对照表直接列出，逐题和逐轮的明细按需展开。超时、缺解和更弱的界都如实列出。')}
        {t(f'The <a href="{report}">full report</a> has the evidence for each round.', f'逐轮证据见<a href="{report}">完整报告</a>。')}</p></div>
      <h3>{t('Compared with other solvers', '和其他求解器对照')}</h3>
      {fold('library-results', t('Eight public test sets and two tests on new problems', '八个公开题库与两组全新题测试'),
            t('Against LKH, HiGHS, SCIP, CP-SAT, PyVRP and more', '对手有 LKH、HiGHS、SCIP、CP-SAT、PyVRP 等'), wrap(tracks.render(lang)), True)}
      {fold('gap', t('Model by model against HiGHS and COPT', '与 HiGHS、COPT 逐题对照'), t('Same models and limits, with search and filters', '同样的题和时限，可搜索筛选'), wrap(comparison))}
      {fold('benchmarks', t('Proved optimal within each time limit', '各档时限内证明最优的题数'), t('From one second up', '从 1 秒起'), deadlines)}
      {fold('scorecard', t('What has been measured', '哪些测过，哪些还没测'), t('Six problem families, ten dimensions', '六类问题，十个维度'), f'<div class="progress-story oa-lead">{card}</div>')}
      <h3>{t('Round by round', '逐轮结果')}</h3>
      {fold('latest-round', t(f'Latest round, v{total}', f'最新一轮 v{total}'), t('Acceptance on all 240 MIPLIB models', '240 道 MIPLIB 全量验收'), wrap(latest), True)}
      {fold('all-rounds', t(f'All {total} rounds in one table', f'全部 {total} 轮一览'), t('What changed, result and verdict', '改了什么、结果和判定'), wrap(every), True)}
      {fold('progress', t('Charts for each round', '每轮的图表'), t('Quality and time next to the previous version', '与上一版对比的质量和耗时'), wrap(rounds))}
    </section>'''
