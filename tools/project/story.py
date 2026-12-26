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

# The theorems about whole methods and the shorter runs, at the commit that the texts describe.
METHODS = 'https://github.com/SMU-DIGA/optimize-anything/blob/c91dce2e55f321a4714059684fe3ddfa76f04f9c/'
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
        (t('Theorem', '定理'), t('A mathematical proof for all problems. In Lean we proved that the rules for checking certificates of integer programs never accept a wrong lower bound. For six kinds of problems we also proved how far a plan can be from the best one at most. No theorem says that the fast search always finds the best plan.',
                              '对所有题都成立的数学证明。我们在 Lean 里证明了：整数规划证书的检查规则不会接受错误的下界。对六类问题，还证明了方案离最好的最多差多远。没有定理说快速搜索一定能找到最好的方案。')),
    ]
    more = '' if short else t('<p class="oa-foot">Which other certificates have a theorem is listed in the <a href="SCOPE.en.md">proof scope</a>. The fast checker of the tests is a separate Rust program, not proved line by line. It agreed with the proved one on 3,000 certificates. In the older records below, “proved optimal” means that the bounds are strictly equal and the certificate was accepted.</p>',
                              '<p class="oa-foot">还有哪些证书有对应的定理，见<a href="SCOPE.md">证明范围</a>。测试里用的快速检查器是另一个 Rust 程序，没有逐行证明，在 3,000 份证书上与证明过的版本结论一致。下面较早的记录里，“证明最优”指上下界严格相等，而且证书通过了复查。</p>')
    more = more.replace('SCOPE', tracks.SOURCE.replace('solver-tracks/', 'docs/formal-verification'))
    return '<dl class="oa-terms">' + ''.join(f'<div><dt>{a}</dt><dd>{b}</dd></div>' for a, b in words) + '</dl>' + more


def methods(lang):
    """What holds for every input of a kind, before anything is solved."""
    def t(en, zh):
        return en if lang == 'en' else zh

    metric = t('Distances are symmetric and a detour is never shorter. Rounded distances add a small term.', '距离对称，绕路不会更短。距离取整时要另加一小项。')
    rows = (
        ('GreedyCover', t('Set cover', '集合覆盖'), t('at most 1 + 1/2 + … + 1/d times the best cost', '成本最多是最优的 1 + 1/2 + … + 1/d 倍'),
         t('d is the most rows that one column covers. Costs are not negative.', 'd 是一列最多覆盖的行数。成本非负。')),
        ('TourInsertion', t('Traveling salesman', '旅行商'), t('at most 2 times the shortest tour', '长度最多是最短环游的 2 倍'), metric),
        ('RouteSplit', t('Vehicle routing with capacities', '有载重限制的车辆路径'), t('at most 4 times the best cost', '成本最多是最优的 4 倍'),
         metric + t(' Every order fits a vehicle.', '每个订单都装得进一辆车。')),
        ('KnapsackGreedy', t('Knapsack with m limits', '有 m 条限制的背包'), t('at least 1/(2m) of the best profit', '利润至少是最优的 1/(2m)'),
         t('Weights and profits are not negative. Every item fits alone.', '重量和利润非负，每件物品单独放得下。')),
        ('WarehouseRounding', t('Facility location, demand can be split', '设施选址，需求可以拆分'),
         t('at most the best cost plus the largest fixed cost once per customer', '成本最多比最优多出：每个客户一份最大的固定成本'), t('Fixed costs are not negative.', '固定成本非负。')),
        ('AssignmentRounding', t('Assignment', '指派'), t('no dearer than the best plan, but each agent may get one job too much', '成本不超过最优，但每个执行者可能多接一件工作'),
         t('A plan without overload has no fixed factor, because even finding one is NP-hard.', '不超载的方案没有固定倍数，因为光是找到一个就是 NP 难问题。')),
    )
    body = ''.join(f'<tr><th scope="row"><a href="{METHODS}proofs/OptimizeProofs/{name}.lean">{kind}</a></th><td><b>{bound}</b><small>{condition}</small></td></tr>'
                   for name, kind, bound, condition in rows)
    scope = METHODS + t('docs/formal-verification.en.md#guarantees-of-the-methods', 'docs/formal-verification.md#算法的保证')
    return f'''<section id="method-guarantees" aria-labelledby="method-guarantees-title">
      <span class="oa-index">{t('v0.1, in development', 'v0.1 · 开发版')}</span>
      <h2 id="method-guarantees-title">{t('Theorems about the method, not about one answer', '证明的是算法，不只是某一道题的答案')}</h2>
      <p>{t('A certificate covers one problem. These theorems cover a method on every problem that meets the conditions, and Lean has checked them. They cost no time when you solve. Each method starts from a simple plan with a proved limit. The search then only accepts plans that are no worse, so AI may change the search freely and the limit still holds.',
            '证书只管一道题。下面的定理针对算法，对所有满足条件的题都成立，已由 Lean 检查，求解时不花任何时间。算法先得到一个差距有上限的简单方案，之后的搜索只接受不更差的方案。所以 AI 可以随意改动搜索，这个上限始终有效。')}</p>
      <div class="oa-scroll oa-board oa-methods" role="region" tabindex="0" aria-label="{t('Proved limits of six methods', '六种方法已证明的上限')}"><table>
        <thead><tr><th scope="col">{t('Problem', '问题')}</th><th scope="col">{t('Proved for the worst case', '最坏情况下已证明')}</th></tr></thead>
        <tbody>{body}</tbody></table></div>
      <dl class="oa-terms oa-notes">
        <div><dt>{t('Branch and bound ends.', '分支定界一定会结束。')}</dt><dd>{t('If the integer choices allow N combinations, the search tree has at most 2N − 1 nodes, in any order. The Rust loop that our proofs use is translated to Lean automatically. The main search for general mixed-integer problems is not connected yet. N can be huge, so this is no promise about seconds.',
              '整数变量共有 N 种取值组合时，无论按什么顺序，搜索树最多有 2N − 1 个节点。证明所用的 Rust 循环会自动翻译成 Lean 再核对，一般混合整数的主搜索还没有接上。N 可能非常大，所以这不是对秒数的承诺。')}</dd></div>
        <div><dt>{t('A neural network can take part.', '神经网络可以参与。')}</dt><dd>{t('It only advises where to split, so no weights can break the theorem. In set cover proofs a small network cut the proof time to about a quarter on 56 problems that it was not trained on. A linear model did as well, so the gain comes from the learned rule and not from its depth.',
              '它只建议在哪里分支，权重无论是什么都破坏不了定理。在集合覆盖的证明中，一个小网络把 56 道未参与训练的题的证明时间降到约四分之一。线性模型效果相同，所以收益来自学到的规则，不来自网络结构。')}</dd></div>
        <div><dt>{t('Solving need not wait for a proof.', '求解不必等证明。')}</dt><dd>{t('Without a proof for each problem, 56 other knapsack, assignment, covering and facility problems took 1.5 s on average instead of 4.3 s. 52 plans cost the same, 4 cost more, one of them by 6.4%. Since then such a run also raises its lower bound, for 0.1 s more on average in the registered test. On 48 new facility problems the median gap between plan and bound fell from 29% to 0.05%. Large set covers whose columns all cost the same can keep gaps above 25%.',
              '不逐题证明时，另外 56 道背包、指派、覆盖和选址题平均用时从 4.3 秒降到 1.5 秒。52 题成本相同，4 题更贵，其中一题贵 6.4%。此后这样的求解还会抬高下界，登记测试中平均多用 0.1 秒。在 48 道全新的选址题上，方案与下界的差距中位数从 29% 降到 0.05%。每列成本都相同的大型集合覆盖题，差距仍可能超过 25%。')}</dd></div>
      </dl>
      <p class="oa-foot">{t(f'The limits are classical results of the field. What we add is the check in Lean and programs that start from these plans. They are worst cases, and plans are usually much closer. The theorems assume exact arithmetic and do not cover the Rust programs line by line. <a href="{scope}">All statements and conditions ↗</a>',
                            f'这些上限是领域内的经典结论。我们做的是用 Lean 核对证明，并让程序从这些方案出发。它们说的是最坏情况，实际方案通常近得多。定理假设精确计算，没有逐行覆盖 Rust 程序。<a href="{scope}">全部定理和条件 ↗</a>')}</p>
    </section>'''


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
    more = (f'<a href="#method-guarantees">{t("What is proved about the methods", "算法本身证明了什么")} →</a> · <a href="#evolution">{t("How it got here", "怎样一步步走到这里")} →</a> · <a href="#full-results">{t("All results", "全部评测结果")} →</a>' if home else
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
    """Eleven steps, each with the change of one published result."""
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
    items += step(t('v0.1, in development', 'v0.1 · 开发版'), t('Prove the method', '从证明答案到证明算法'),
                  t('A proof for each problem costs time and says nothing about the next one. Now theorems in Lean limit how far a plan can be from the best one, for every problem of a kind. Later searches cannot break them.',
                    '逐题证明要花时间，对下一道题也没有帮助。现在由 Lean 里的定理限定方案离最优最多差多远，对一类题全部成立，之后怎么改搜索都不会失效。'),
                  t('Kinds of problems in the table above with a proved limit for the method · <a href="#method-guarantees">details</a>',
                    '上面对照表的 10 类问题中，方法有已证上限的类数 · <a href="#method-guarantees">详情</a>'), 0, 6, 10)
    items += step(t('v0.1, in development', 'v0.1 · 开发版'), t('A tight bound without asking for a proof', '不要求证明，也给出很紧的下界'),
                  t('A proof used to be all or nothing. Now a run that only solves spends a little extra time on raising its lower bound step by step, and keeps the last step that holds. If the bound reaches the plan, the plan is optimal. In the registered test the gap got smaller on 159 of 192 problems and larger on 2, but none of the 48 knapsacks closed.',
                    '以前的证明要么全证成，要么什么都不留。现在只求解时，也会多花一点时间把下界逐级抬高，保留最后证成的一级。下界一旦追上方案，就说明方案已是最优。在登记测试的 192 道题里，方案与下界的差距在 159 道上变小，2 道上变大，但 48 道背包题没有一道相遇。'),
                  t('Registered test on new problems, four kinds: bounds meet, certificate checked · <a href="https://github.com/SMU-DIGA/optimize-anything/blob/v0.1/solver-tracks/registrations/README.md#bound-unseen-1">all results</a>',
                    '事先登记的测试，四类全新的题：上下界相遇，证书已复查 · <a href="https://github.com/SMU-DIGA/optimize-anything/blob/v0.1/solver-tracks/registrations/README.md#bound-unseen-1">全部结果</a>'), 14, 56, 192)
    items += step(t('v0.1, in development', 'v0.1 · 开发版'), t('Catch up with HiGHS on general models', '一般混合整数：追赶 HiGHS'),
                  t('Three new kinds of cuts tighten the bound before the search splits anything. On 140 MIPLIB models that played no part in this change, with 30 seconds each, our plan is now better than that of HiGHS 1.16.1 on 65 and worse on 26. Our bound is still behind: better on 29, worse on 70. Earlier rounds had run on these models, so this is not a test on new problems.',
                    '搜索开始分支之前，先用三类新的割平面收紧下界。在没有参与这次改动的 140 道 MIPLIB 题上，每题 30 秒，我们的方案有 65 题好于 HiGHS 1.16.1，26 题更差。下界仍然落后：29 题更好，70 题更差。更早的轮次跑过这些题，所以这不算全新题上的测试。'),
                  t('Development run, 140 MIPLIB models: our bound is no worse than that of HiGHS · <a href="https://github.com/SMU-DIGA/optimize-anything/commit/6d344da">the change</a>',
                    '开发测试，140 道 MIPLIB：下界不差于 HiGHS 的题 · <a href="https://github.com/SMU-DIGA/optimize-anything/commit/6d344da">这次改动</a>'), 61, 70, 140)
    kind = {'passed': 'met', 'missed': 'missed'}
    strip = ''.join(f'<li class="oa-{kind.get(r["verdict"], "other")}"><a href="{report}#round-{r["round"]}" title="v{r["round"]} · {r["change"][lang]} · {t(*ledger.VERDICTS[r["verdict"]])}">'
                    f'<span>v{r["round"]} {t(*ledger.VERDICTS[r["verdict"]])}</span></a></li>' for r in rounds)
    tally = Counter(kind.get(r['verdict'], 'other') for r in rounds)
    return f'''<section id="evolution" aria-labelledby="evolution-title">
      <span class="oa-index">{t('How it got here', '一步步怎么走来')}</span>
      <h2 id="evolution-title">{t('Eleven steps from round 1 to v0.1', '从第 1 轮到 v0.1，一共十一步')}</h2>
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
