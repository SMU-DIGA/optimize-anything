"""Homepage table of the v0.1 searches against other solvers, counted from the published runs."""
from collections import defaultdict
import csv
from fractions import Fraction as F
from math import comb
from pathlib import Path
from statistics import fmean

DATA = Path(__file__).resolve().parents[2] / 'docs/benchmarks/tracks'
ASSETS = ('runs.csv', 'routing-unseen-1.csv', 'rsi-control.csv')
# The version that the table describes.
SOURCE = 'https://github.com/SMU-DIGA/optimize-anything/blob/ded19e31035ed2614a7ff663d417c46b040c457e/solver-tracks/'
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
    out = dict(total=len(runs), ahead=0, same=0, behind=0, open=0, proved=0)
    for name, rows in runs.items():
        own = rows[ours]
        a = value(own)
        others = [r for m, r in rows.items() if not m.startswith('oa')]
        found = [v for v in map(value, others) if v is not None]
        # With one other solver, its refused plan says nothing about who is better.
        refused = len(others) == 1 and others[0]['status'] != 'ok'
        if a is not None and own['bound'] and abs(F(own['objective']) - F(own['bound'])) <= F(1, 10**6) * max(1, abs(a)):
            out['proved'] += 1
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
                 f'<td>{c["same"]}</td><td>{c["behind"]}</td><td>{c["open"]}</td><td>{c["proved"]}</td>'
                 f'<td class="oa-claimed">{"–" if claims[track] is None else claims[track]}</td></tr>')
    names = {'hgs': 'HGS-CVRP', 'pyvrp': 'PyVRP', 'ortools': 'OR-Tools'}
    kinds = {'CVRP': t('Vehicle routing', '车辆路径'), 'VRPTW': t('With time windows', '带时间窗'), 'PDPTW': t('Pickup and delivery', '取送货')}
    verdicts = {'ahead': t('ahead', '领先'), 'behind': t('behind', '落后'), 'open': t('open', '未定')}
    order = lambda item: (list(kinds).index(item[0][0]), list(names).index(item[0][2]), item[0][1])
    routes = ''.join(f'<tr><th scope="row">{kinds[kind]}<small>{names[other]} · {limit} s</small></th><td class="oa-ahead">{c["ahead"]}</td><td>{c["same"]}</td>'
                     f'<td>{c["behind"]}</td><td>{c["open"]}</td><td>{c["mean"]:+.2f}%</td><td>{verdicts[c["verdict"]]}</td></tr>'
                     for (kind, limit, other), c in sorted(routing().items(), key=order))
    trial = control()
    before, after = count('knapsack', 'oa-before'), counts['knapsack']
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
        <thead><tr><th scope="col">{t('Problems', '问题')}</th><th scope="col">{t('Total', '题数')}</th>{head}<th scope="col">{t('We proved optimal', '我们证明最优')}</th><th scope="col">{t('Others report optimal', '对手自报最优')}</th></tr></thead>
        <tbody>{rows}</tbody></table></div>
      <p class="oa-foot"><b>{t('Good plans, few proofs.', '方案有竞争力，证明还很弱。')}</b> {t(f'Of {after["total"]} knapsacks we proved {counts["knapsack"]["proved"]} optimal, while one other solver reports {claims["knapsack"]}. Only for the TSP and convex QP do we prove most problems. Closing this gap is the next goal. Our count needs a bound that a separate checker recomputed and that agrees with the plan to one part in a million. The last column is the most that any one other solver reports by its own account.',
          f'背包 {after["total"]} 题，我们证明了 {counts["knapsack"]["proved"]} 题最优，而对手中有一个自报 {claims["knapsack"]} 题。只有旅行商和凸二次规划，我们能证明大部分题。这是下一步的重点。我们的数字要求界由独立检查器重算，并且和方案的相对误差不超过百万分之一。最后一列是其他求解器中自报最多的那个。')}</p>
      <p class="oa-foot">{t('These are development runs, one per problem, on a shared server. Our methods were tuned on these same libraries, so this table does not show how they do on new problems. Commercial solvers such as Gurobi did not take part. “Not compared” means that no other solver returned a plan that passed the check, that nobody found a plan, or that the problem has none. On MIPLIB, finding a plan where HiGHS found none counts as ahead. Parts of our mixed-integer solver follow HiGHS.',
            '这是共享服务器上的开发测试，每题只跑一次。我们的方法就是在这些题库上调的，所以这张表不能说明新题上的表现。Gurobi 等商业求解器没有参加。“未比较”指其他求解器没有给出通过检查的方案，或大家都没有找到方案，或题目本身无解。MIPLIB 上，我们找到方案而 HiGHS 没有找到，计为更好。我们的混合整数求解器有一部分参照了 HiGHS。')}</p>
      <h3>{t('Routing on new problems', '路径规划：在全新的题上测试')}</h3>
      <p>{t('To rule out tuning to known problems, we fixed the program and the rule for the verdict first. A public random number drawn later then generated 40 new problems of each kind. For pickup and delivery the other solver, OR-Tools, is a general tool and not a specialist.',
            '为了排除针对已知题目调参，我们先固定程序和判定规则，再用之后才产生的公开随机数，为每类问题生成 40 道新题。取送货的对手 OR-Tools 是通用工具，不是专门的求解器。')}</p>
      <div class="oa-scroll oa-results" role="region" tabindex="0" aria-label="{t('Routing results on new problems', '路径规划新题测试结果')}"><table>
        <thead><tr><th scope="col">{t('Kind and other solver', '问题与对手')}</th>{head}<th scope="col">{t('Mean cost', '平均成本')}</th><th scope="col">{t('Verdict', '结论')}</th></tr></thead>
        <tbody>{routes}</tbody></table></div>
      <h3>{t('Does RSI make the solver better?', 'RSI 真的能改进求解器吗？')}</h3>
      <p>{t(f'On knapsacks, yes. In four rounds an AI agent rewrote the search, without manual edits to the algorithm. On {top["total"]} new problems the best of six final versions was better than the original on <b>{top["ahead"]}</b> and worse on {top["behind"]}. On the public library, the problems where we fall behind the best other solver dropped from <b>{before["behind"]} to {after["behind"]}</b>. The table above uses this version.',
            f'在背包题上可以。AI 用四轮改写了搜索算法，没有人手工修改。在 {top["total"]} 道新题上，六个最终版本中最好的那个有 <b>{top["ahead"]}</b> 题好于原版，{top["behind"]} 题更差。在公开题库上，落后于其他求解器的题从 <b>{before["behind"]} 道降到 {after["behind"]} 道</b>。上表用的就是这个版本。')}</p>
      <p class="oa-foot">{t(f'Whether agents do better when they see earlier rounds is still open. Three chains with earlier rounds ended at mean gaps of {arms["with"]}, three without at {arms["without"]}, and the original at {start:.3f}%. By the rule set beforehand, that settles nothing.',
            f'“看到前几轮的结果会不会更好”还没有定论。能看到的三组，平均差距是 {arms["with"]}；看不到的三组是 {arms["without"]}；原版是 {start:.3f}%。按事先定下的规则，这不足以下结论。')}</p>
      <p class="oa-foot"><a href="../benchmarks/tracks/runs.csv">{t('Every run', '逐题数据')} ↓</a> ·
        <a href="../benchmarks/tracks/routing-unseen-1.csv">{t('Routing test', '路径规划测试')} ↓</a> ·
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
    print(control())
