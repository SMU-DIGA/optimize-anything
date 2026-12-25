"""Homepage table of the v0.1 searches against other solvers, counted from the published runs."""
from collections import Counter, defaultdict
import csv
from fractions import Fraction as F
from math import comb
from pathlib import Path
from statistics import fmean

DATA = Path(__file__).resolve().parents[2] / 'docs/benchmarks/tracks'
ASSETS = ('runs.csv', 'routing-unseen-1.csv', 'proof-unseen-1.csv', 'proof-scip-exact.csv', 'rsi-control.csv')
# The version that the table describes.
SOURCE = 'https://github.com/SMU-DIGA/optimize-anything/blob/a668559f151c3aea1cc46efbc956d3516d6bb421/solver-tracks/'
# Relative tolerance of a tie. Zero where all objectives are integers.
TRACKS = {
    'tsp': (0, 'TSP · TSPLIB', '旅行商 · TSPLIB', 'LKH, OR-Tools'),
    'assignment': (0, 'Assignment · OR-Library', '指派 · OR-Library', 'HiGHS, SCIP, CP-SAT'),
    'facility': (F(1, 10**7), 'Facility location · OR-Library', '设施选址 · OR-Library', 'HiGHS, SCIP'),
    'set-cover': (0, 'Set cover · OR-Library', '集合覆盖 · OR-Library', 'HiGHS, SCIP, CP-SAT'),
    'knapsack': (0, 'Knapsack · OR-Library', '背包 · OR-Library', 'HiGHS, SCIP, CP-SAT'),
    'convex-qp': (F(1, 10**6), 'Convex QP · Maros–Mészáros', '凸二次规划 · Maros–Mészáros', 'HiGHS, OSQP, Clarabel, PIQP'),
    'qplib': (F(1, 10**6), 'Nonconvex · QPLIB', '非凸 · QPLIB', 'SCIP, CP-SAT, HiGHS'),
    'milp': (F(1, 10**6), 'Mixed integer · MIPLIB 2017', '混合整数 · MIPLIB 2017', 'HiGHS'),
}
PROOF_VERDICTS = {'knapsack': {'ahead'}, 'facility': {'ahead'}, 'assignment': {'open'}, 'set-cover': {'open', 'ahead'}}
EXACT_VERDICTS = {'knapsack': 'ahead', 'facility': 'ahead', 'assignment': 'ahead', 'set-cover': 'open'}
# Our point is far below the published one and seems to have no limit, so it is no evidence of a better plan.
UNBOUNDED = {'QPLIB_3337'}


def table(name):
    with (DATA / name).open(newline='') as stream:
        return list(csv.DictReader(stream))


def sign(better, worse):
    n, k = better + worse, min(better, worse)
    return min(1.0, 2 * sum(comb(n, i) for i in range(k + 1)) / 2**n) if n else 1.0


def value(row):
    if row['status'] != 'ok' or not row['objective']:
        return None
    return F(row['objective']) * (1 if row['sense'] == 'min' else -1)


def count(track, ours='oa'):
    """Inputs by the best checked objective of all other solvers."""
    tolerance = TRACKS[track][0]
    runs = defaultdict(dict)
    for row in table('runs.csv'):
        if row['track'] == track:
            runs[row['input']][row['method']] = row
    out = dict(total=len(runs), ahead=0, same=0, behind=0, open=0, proved=0, equal=0)
    for name, rows in runs.items():
        own = rows[ours]
        a = value(own)
        others = [r for m, r in rows.items() if not m.startswith('oa')]
        found = [v for v in map(value, others) if v is not None]
        # With one other solver, its refused plan says nothing about who is better.
        refused = len(others) == 1 and others[0]['status'] != 'ok'
        if a is not None and own['bound'] and abs(F(own['objective']) - F(own['bound'])) <= F(1, 10**6) * max(1, abs(a)):
            out['proved'] += 1
            out['equal'] += F(own['objective']) == F(own['bound'])
        if name in UNBOUNDED or refused or own['reference_kind'] == 'infeasible' or (a is None and not found):
            out['open'] += 1
        elif not found:
            out['ahead' if track == 'milp' else 'open'] += 1
        elif a is None:
            out['behind'] += 1
        else:
            b = min(found)
            tie = abs(a - b) <= tolerance * max(1, abs(a), abs(b))
            out['same' if tie else 'ahead' if a < b else 'behind'] += 1
    if sum(out[k] for k in ('ahead', 'same', 'behind', 'open')) != out['total']:
        raise ValueError(f'Incomplete count for {track}')
    return out


def claimed(track):
    """The most problems that any one other solver reports as solved to optimality. LKH and OR-Tools claim no optimal tours."""
    if track == 'tsp':
        return None
    claims = defaultdict(int)
    for row in table('runs.csv'):
        if row['track'] == track:
            claims[row['method']] += row['solver_status'].lower() in ('optimal', 'solved', 'status.piqp_solved')
    return max(claims.values())


def routing():
    costs = defaultdict(dict)
    for row in table('routing-unseen-1.csv'):
        costs[row['kind'], int(row['limit']), row['input']][row['method']] = int(row['cost']) if row['status'] == 'ok' and row['cost'] else None
    out = {}
    for (kind, limit, _), found in costs.items():
        for other in found.keys() - {'oa'}:
            cell = out.setdefault((kind, limit, other), dict(ahead=0, same=0, behind=0, open=0, change=[]))
            a, b = found['oa'], found[other]
            if a is None or b is None:
                cell['open'] += 1
                continue
            cell['same' if a == b else 'ahead' if a < b else 'behind'] += 1
            cell['change'].append(100 * (a - b) / b)
    for cell in out.values():
        cell['mean'] = fmean(cell['change'])
        clear = sign(cell['ahead'], cell['behind']) < .01
        cell['verdict'] = ('ahead' if clear and cell['ahead'] > cell['behind'] and cell['mean'] < 0
                           else 'behind' if clear and cell['ahead'] < cell['behind'] and cell['mean'] > 0 else 'open')
    return out


def proofs():
    """The registered test. `best`: plans as good as the best of all. `proved`: the bounds meet, for ours and exact SCIP
    in a certificate that a checker accepted, for the others by their own claim. `equal`: they are the same number."""
    exact = {row['input']: row['certificate'] == 'accepted' for row in table('proof-scip-exact.csv')}
    plans = {row['input']: F(row['primal']) for row in table('proof-scip-exact.csv') if row['primal'].lstrip('-')[:1].isdigit()}
    runs = defaultdict(dict)
    for row in table('proof-unseen-1.csv'):
        runs[row['track'], row['input']][row['method']] = row
    out = {}
    for (track, name), rows in runs.items():
        cell = out.setdefault(track, dict(total=0, proved=0, equal=0, ahead=0, same=0, behind=0, exact=dict(proved=0, ahead=0, behind=0), others={}, best=Counter()))
        own = rows['oa']
        a = F(own['objective'])
        good = bool(own['bound']) and abs(a - F(own['bound'])) <= abs(a) / 10**6
        cell['total'] += 1
        cell['proved'] += good
        cell['equal'] += good and a == F(own['bound'])
        cell['exact']['proved'] += exact[name]
        cell['exact']['ahead'] += good and not exact[name]
        cell['exact']['behind'] += exact[name] and not good
        found = []
        for method, row in rows.items():
            if method != 'oa':
                other = cell['others'].setdefault(method, dict(proved=0, ahead=0, behind=0))
                claim = row['solver_status'].lower() == 'optimal'
                other['proved'] += claim
                other['ahead'] += good and not claim
                other['behind'] += claim and not good
                found.append(F(row['objective']))
        b = min(found)
        values = {m: F(r['objective']) for m, r in rows.items() if r['status'] == 'ok'} | ({'exact': plans[name]} if name in plans else {})
        least = min(values.values())
        cell['best'].update(m for m, v in values.items() if abs(v - least) <= abs(least) / 10**6)
        cell['same' if abs(a - b) <= abs(b) / 10**6 else 'ahead' if a < b else 'behind'] += 1
    for cell in out.values():
        for other in [cell['exact'], *cell['others'].values()]:
            clear = sign(other['ahead'], other['behind']) < .01
            other['verdict'] = 'open' if not clear else 'ahead' if other['ahead'] > other['behind'] else 'behind'
        cell['claimed'] = max(other['proved'] for other in cell['others'].values())
    return out


def control():
    """Mean gaps and wins over the original in the experiment with and without earlier rounds."""
    profit, best = defaultdict(lambda: defaultdict(dict)), defaultdict(int)
    for row in table('rsi-control.csv'):
        profit[row['version']][row['input']][row['seed']] = int(row['profit'])
        best[row['input']] = max(best[row['input']], int(row['profit']))
    out = {}
    for version, inputs in profit.items():
        gaps = [100 * (best[i] - p) / best[i] for i, runs in inputs.items() for p in runs.values()]
        pairs = [(sum(inputs[i][s] for s in inputs[i]), sum(profit['original'][i][s] for s in inputs[i])) for i in inputs]
        out[version] = dict(gap=fmean(gaps), ahead=sum(a > b for a, b in pairs), behind=sum(a < b for a, b in pairs), total=len(inputs))
    return out


def render(lang):
    def t(en, zh):
        return en if lang == 'en' else zh

    counts = {track: count(track) for track in TRACKS}
    claims = {track: claimed(track) for track in TRACKS}
    rows = ''
    for track, (_, en, zh, peers) in TRACKS.items():
        c = counts[track]
        rows += (f'<tr data-track="{track}"><th scope="row">{t(en, zh)}<small>{peers}</small></th><td>{c["total"]}</td><td class="oa-ahead">{c["ahead"]}</td>'
                 f'<td>{c["same"]}</td><td>{c["behind"]}</td><td>{c["open"]}</td><td>{c["proved"]}{"" if c["equal"] == c["proved"] else f"<small>{t('equal', '严格相等')} {c['equal']}</small>"}</td>'
                 f'<td class="oa-claimed">{"–" if claims[track] is None else claims[track]}</td></tr>')
    names = {'hgs': 'HGS-CVRP', 'pyvrp': 'PyVRP', 'ortools': 'OR-Tools'}
    kinds = {'CVRP': t('Vehicle routing', '车辆路径'), 'VRPTW': t('With time windows', '带时间窗'), 'PDPTW': t('Pickup and delivery', '取送货')}
    verdicts = {'ahead': t('ahead', '领先'), 'behind': t('behind', '落后'), 'open': t('open', '未定')}
    order = lambda item: (list(kinds).index(item[0][0]), list(names).index(item[0][2]), item[0][1])
    routes = ''.join(f'<tr><th scope="row">{kinds[kind]}<small>{names[other]} · {limit} s</small></th><td class="oa-ahead">{c["ahead"]}</td><td>{c["same"]}</td>'
                     f'<td>{c["behind"]}</td><td>{c["open"]}</td><td>{c["mean"]:+.2f}%</td><td>{verdicts[c["verdict"]]}</td></tr>'
                     for (kind, limit, other), c in sorted(routing().items(), key=order))
    trial = control()
    before, after = count('knapsack', 'oa-before'), count('knapsack', 'oa-first')
    tested = proofs()
    if {k: {v['verdict'] for v in c['others'].values()} for k, c in tested.items()} != PROOF_VERDICTS or {k: c['exact']['verdict'] for k, c in tested.items()} != EXACT_VERDICTS:
        raise ValueError('Reword the test of proofs')
    solvers = {'highs': 'HiGHS', 'scip': 'SCIP', 'cpsat': 'CP-SAT'}
    titles = {'knapsack': t('Knapsack', '背包'), 'assignment': t('Assignment', '指派'), 'set-cover': t('Set cover', '集合覆盖'), 'facility': t('Facility location', '设施选址')}
    marks = {'ahead': t('ours clearly more', '我们明显更多'), 'behind': t('ours clearly fewer', '我们明显更少'), 'open': t('no clear difference', '没有明显差别')}
    found = ''.join(f'<tr><th scope="row">{titles[k]}</th><td>{c["total"]}</td><td class="oa-ahead">{c["best"]["oa"]}</td>'
                    + ''.join(f'<td>{c["best"][s]}</td>' if s in c['others'] or s == 'exact' else '<td>–</td>' for s in ('exact', *solvers))
                    + '</tr>' for k, c in ((k, tested[k]) for k in titles))
    if any(c['equal'] != (0 if k == 'facility' else c['proved']) for k, c in tested.items()):
        raise ValueError('Reword the note on equal bounds')
    near = t('within 1e-7, not equal', '相差千万分之一以内，未严格相等')
    proved = ''.join(f'<tr><th scope="row">{titles[k]}</th><td>{c["total"]}</td><td class="oa-ahead">{c["proved"]}{"" if c["equal"] else f"<small>{near}</small>"}</td>'
                     f'<td>{c["exact"]["proved"]}<small>{marks[c["exact"]["verdict"]]}</small></td>'
                     + ''.join(f'<td>{c["others"][s]["proved"]}<small>{marks[c["others"][s]["verdict"]]}</small></td>' if s in c['others'] else '<td>–</td>' for s in solvers)
                     + '</tr>' for k, c in ((k, tested[k]) for k in titles))
    top = trial['with-2']
    arms = {arm: ', '.join(f'{trial[f"{arm}-{k}"]["gap"]:.3f}%' for k in (1, 2, 3)) for arm in ('with', 'without')}
    start = trial['original']['gap']
    head = ''.join(f'<th scope="col">{v}</th>' for v in (t('Ahead', '更好'), t('Same', '相同'), t('Behind', '更差'), t('Not compared', '未比较')))
    return f'''<section id="library-results" aria-labelledby="library-title">
      <div class="eyebrow">{t('Development version v0.1 · December 2026', '开发版 v0.1 · 2026 年 12 月')}</div>
      <h2 id="library-title">{t('How good are the plans, compared with other solvers?', '和其他求解器比，方案好不好？')}</h2>
      <p>{t('Our result against the <b>best</b> result of all other solvers listed, on whole public test sets. Each solver had one thread and 30 seconds per problem, 60 for MIPLIB. A separate checker recomputed every plan.',
            '在完整的公开题库上，用我们的结果对比所列求解器中<b>最好的</b>那个。每个求解器单线程，每题 30 秒，MIPLIB 为 60 秒。每个方案都由独立的检查器重新核算。')}</p>
      <div class="oa-scroll oa-results" role="region" tabindex="0" aria-label="{t('Results against other solvers', '与其他求解器对比的结果')}"><table>
        <thead><tr><th scope="col">{t('Problems', '问题')}</th><th scope="col">{t('Total', '题数')}</th>{head}<th scope="col">{t('Bounds meet, certificate checked (ours)', '上下界相遇，证书已复查（我们）')}</th><th scope="col">{t('Optimal, self-reported (others)', '自报最优（对手）')}</th></tr></thead>
        <tbody>{rows}</tbody></table></div>
      <p class="oa-foot"><b>{t('The last two columns are different things.', '最后两列不是一回事。')}</b> {t(f'For ours, the lower bound has to meet the cost of the plan, and a separate checker has to accept the certificate of that bound. The last column is the most that any one other solver reports by its own account, without evidence that we could check. On knapsacks it is {counts["knapsack"]["proved"]} against {claims["knapsack"]}, on nonconvex problems it is {counts["qplib"]["proved"]} against {claims["qplib"]}, on MIPLIB {counts["milp"]["proved"]} against {claims["milp"]}. “Meet” allows one part in a million. Where fewer are strictly equal, the table says how many.',
          f'我们的要下界和方案成本相遇，而且下界的证书被独立检查器接受才算；最后一列是对手中自报最多的那个，没有可供我们检查的证据。背包是 {counts["knapsack"]["proved"]} 比 {claims["knapsack"]}，非凸问题是 {counts["qplib"]["proved"]} 比 {claims["qplib"]}，MIPLIB 是 {counts["milp"]["proved"]} 比 {claims["milp"]}。“相遇”允许百万分之一的误差；不是全部严格相等的，表里另外注明题数。')}</p>
      <p class="oa-foot">{t('These are development runs, one per problem, on a shared server. Our methods were tuned on these same libraries, so this table does not show how they do on new problems. Commercial solvers such as Gurobi did not take part. “Not compared” means that no other solver returned a plan that passed the check, that nobody found a plan, or that the problem has none. On MIPLIB, finding a plan where HiGHS found none counts as ahead. Parts of our mixed-integer solver follow HiGHS.',
            '这是共享服务器上的开发测试，每题只跑一次。我们的方法就是在这些题库上调的，所以这张表不能说明新题上的表现。Gurobi 等商业求解器没有参加。“未比较”指其他求解器没有给出通过检查的方案，或大家都没有找到方案，或题目本身无解。MIPLIB 上，我们找到方案而 HiGHS 没有找到，计为更好。我们的混合整数求解器有一部分参照了 HiGHS。')}</p>
      <h3>{t('Routing on new problems', '路径规划：在全新的题上测试')}</h3>
      <p>{t('To rule out tuning to known problems, we fixed the program and the rule for the verdict first. A public random number drawn later then generated 40 new problems of each kind. For pickup and delivery the other solver, OR-Tools, is a general tool and not a specialist.',
            '为了排除针对已知题目调参，我们先固定程序和判定规则，再用之后才产生的公开随机数，为每类问题生成 40 道新题。取送货的对手 OR-Tools 是通用工具，不是专门的求解器。')}</p>
      <div class="oa-scroll oa-results" role="region" tabindex="0" aria-label="{t('Routing results on new problems', '路径规划新题测试结果')}"><table>
        <thead><tr><th scope="col">{t('Kind and other solver', '问题与对手')}</th>{head}<th scope="col">{t('Mean cost', '平均成本')}</th><th scope="col">{t('Verdict', '结论')}</th></tr></thead>
        <tbody>{routes}</tbody></table></div>
      <h3>{t('Solving and closing the bounds, on new problems', '全新的题：求解，和上下界相遇')}</h3>
      <p>{t('Rules first, then 48 new problems of each kind, 30 seconds each. The first table is about solving: who found the best plan that any solver found?',
            '同样先登记规则，再生成新题，每类 48 道，每题 30 秒。第一张表只看求解：谁找到了所有求解器中最好的方案？')}</p>
      <div class="oa-scroll oa-results" role="region" tabindex="0" aria-label="{t('Best plans found on new problems', '新题上找到最好方案的题数')}"><table>
        <thead><tr><th scope="col">{t('Best plan found', '找到最好方案')}</th><th scope="col">{t('Total', '题数')}</th><th scope="col">{t('Ours', '我们')}</th><th scope="col">{t('Exact SCIP', 'SCIP 精确模式')}</th>{''.join(f'<th scope="col">{s}</th>' for s in solvers.values())}</tr></thead>
        <tbody>{found}</tbody></table></div>
      <p>{t('The second table is about the guarantee: on how many problems did a lower bound meet the cost of the plan? Ours and exact SCIP write a certificate of the bound, which a separate program checked. The others report the result themselves, which is easier.',
            '第二张表看保证：有多少题的下界和方案成本相遇，说明没有更好的方案？我们和 SCIP 精确模式把下界写成证书，由另一个程序复查。其余几列是自己报告的，标准更宽。')}</p>
      <div class="oa-scroll oa-results" role="region" tabindex="0" aria-label="{t('Bounds that meet on new problems', '新题上上下界相遇的题数')}"><table>
        <thead><tr><th scope="col">{t('Bounds meet', '上下界相遇')}</th><th scope="col">{t('Total', '题数')}</th><th scope="col">{t('Ours, checked', '我们，已复查')}</th><th scope="col">{t('Exact SCIP, checked', 'SCIP 精确模式，已复查')}</th>{''.join(f'<th scope="col">{s}{t(", self-reported", " 自报")}</th>' for s in solvers.values())}</tr></thead>
        <tbody>{proved}</tbody></table></div>
      <p class="oa-foot">{t(f'<b>On facility location our bounds are not strictly equal.</b> They stop within one part in ten million of the plan. The rule set beforehand allows one part in a million. Exact SCIP closes its {tested["facility"]["exact"]["proved"]} completely, and by strict equality it would lead there by {tested["facility"]["exact"]["proved"]} to {tested["facility"]["equal"]}. In the other three kinds all our certified bounds equal the plan.',
            f'<b>设施选址上，我们的上下界没有严格相等，</b>相差在千万分之一以内；事先登记的规则允许百万分之一。SCIP 精确模式的 {tested["facility"]["exact"]["proved"]} 题是严格相等的，如果只认严格相等，这一类是它 {tested["facility"]["exact"]["proved"]} 比 {tested["facility"]["equal"]} 领先。另外三类，我们复查过的下界都和方案成本严格相等。')}</p>
      <p class="oa-foot">{t('The other solvers are general ones, ours has a method for each kind. Exact SCIP was added after the test. Our program and runs had been fixed before. The checker refused one more of its certificates, for facility location, because of a rounding error in the file. CP-SAT did not take part in facility location, whose shares are continuous. The sizes are those where bounds can meet in this time. On the 12 hardest assignment problems no solver got there.',
            '对手是通用求解器，我们对每类问题有专门的方法。SCIP 精确模式是测试之后加的，我们的程序和结果在那之前已经固定；它另有一份选址证书因文件里的舍入误差被检查器拒绝。设施选址含连续变量，CP-SAT 没有参加。题目规模选在这个时限内上下界有可能相遇的范围。最难的 12 道指派题，没有一个求解器做到。')}</p>
      <h3>{t('Does RSI make the solver better?', 'RSI 真的能改进求解器吗？')}</h3>
      <p>{t(f'On knapsacks, yes. In four rounds an AI agent rewrote the search, without manual edits to the algorithm. On {top["total"]} new problems the best of six final versions was better than the original on <b>{top["ahead"]}</b> and worse on {top["behind"]}. On the public library, the problems where we fall behind the best other solver dropped from <b>{before["behind"]} to {after["behind"]}</b>. The version in the table above adds certificates to it.',
            f'在背包题上可以。AI 用四轮改写了搜索算法，没有人手工修改。在 {top["total"]} 道新题上，六个最终版本中最好的那个有 <b>{top["ahead"]}</b> 题好于原版，{top["behind"]} 题更差。在公开题库上，落后于其他求解器的题从 <b>{before["behind"]} 道降到 {after["behind"]} 道</b>。上面题库表里的版本在它的基础上加入了证书。')}</p>
      <p class="oa-foot">{t(f'Whether agents do better when they see earlier rounds is still open. Three chains with earlier rounds ended at mean gaps of {arms["with"]}, three without at {arms["without"]}, and the original at {start:.3f}%. By the rule set beforehand, that settles nothing.',
            f'“看到前几轮的结果会不会更好”还没有定论。能看到的三组，平均差距是 {arms["with"]}；看不到的三组是 {arms["without"]}；原版是 {start:.3f}%。按事先定下的规则，这不足以下结论。')}</p>
      <p class="oa-foot"><a href="../benchmarks/tracks/runs.csv">{t('Every run', '逐题数据')} ↓</a> ·
        <a href="../benchmarks/tracks/routing-unseen-1.csv">{t('Routing test', '路径规划测试')} ↓</a> ·
        <a href="../benchmarks/tracks/proof-unseen-1.csv">{t('Test of bounds', '上下界测试')} ↓</a> ·
        <a href="../benchmarks/tracks/proof-scip-exact.csv">{t('Exact SCIP', 'SCIP 精确模式')} ↓</a> ·
        <a href="../benchmarks/tracks/rsi-control.csv">{t('RSI experiment', 'RSI 实验')} ↓</a> ·
        <a href="{SOURCE}README.md">{t('Methods and limits', '方法与局限')} ↗</a> ·
        <a href="{SOURCE}registrations">{t('Rules set beforehand', '事先登记的规则')} ↗</a></p>
    </section>'''


if __name__ == '__main__':
    for name in TRACKS:
        print(name, count(name))
    print(count('knapsack', 'oa-before'))
    for key, cell in routing().items():
        print(key, {k: v for k, v in cell.items() if k != 'change'})
    print(proofs())
    print(control())
