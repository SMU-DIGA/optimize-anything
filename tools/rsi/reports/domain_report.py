"""Shared English and Chinese rendering of the measured specialist panel."""
import csv
from collections import Counter
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path


def render(docs, lang, *, landing=False):
    directory = docs / 'rsi-tracks'
    report = json.loads((directory / 'summary.json').read_text())
    if sha256((directory / 'evidence.jsonl').read_bytes()).hexdigest() != report['evidence_sha256']:
        raise ValueError('Stale track data')
    with (directory / 'results.csv').open(newline='') as f:
        rows = list(csv.DictReader(f))
    with (directory / 'schedule.csv').open(newline='') as f:
        matched = list(csv.DictReader(f))

    def t(en, zh):
        return en if lang == 'en' else zh

    def select(route):
        return [r for r in rows if r['route'] == route]

    def proofs(group):
        return [sum(r[f'{key}_status'] == 'exact' for r in group) for key in ('baseline', 'candidate')]

    def matches(group):
        return [sum(Fraction(r[f'{key}_objective']) == Fraction(r['reference']) for r in group)
                for key in ('baseline', 'candidate')]

    decisions = {name: info['retained'] for name, info in report['decisions'].items()}
    polynomials = select('nonconvex')
    nonlinear = [r for r in polynomials if r['family'] in ('CUTEst', 'MINLPLib')]
    discrete = select('combinatorial')
    common = [r for r in discrete if r['baseline_method'] == 'v4']
    j30 = [r for r in select('schedule') if r['name'].startswith('j30')]
    originals = {r['name']: r for r in j30}
    if len({r['name'] for r in matched}) != 48 or len(matched) != 48:
        raise ValueError('Expected 48 matched J30 cases')
    results = Counter()
    for row in matched:
        original = originals[row['name']]
        a, b, ref, lower, bound = (int(row[k]) for k in ('restart', 'lns', 'reference',
                                                          'initial_bound', 'propagated_bound'))
        outcome = 'win' if b < a else 'loss' if a < b else 'tie'
        if not (row['constructions'] == '64' and row['lns_result'] == outcome and
                row['lns'] == original['candidate_objective'] and row['reference'] == original['reference']
                and row['initial_bound'] == original['candidate_bound'] and lower <= bound <= ref <= min(a, b)):
            raise ValueError('Invalid scheduling audit')
        results[outcome] += 1
        results['tightened'] += bound > lower
        results['restart_proofs'] += a == bound
        results['lns_proofs'] += b == bound
    if results != Counter(win=18, tie=26, loss=4, tightened=21, restart_proofs=24, lns_proofs=30):
        raise ValueError('Review matched scheduling claims')
    cma = [r for r in select('blackbox') if r['algorithm'] == 'cma']
    bbob = [r for r in cma if r['family'].startswith('bbob')]
    if not (len(rows) == 263 and len({r['name'] for r in rows}) == report['cases'] == 211 and
            report['regression'] == dict(total=45, losses=[]) and
            decisions == dict(linear='specialist', convex=None, nonconvex='specialist',
                              combinatorial='specialist', blackbox='cma') and
            proofs(polynomials) == [3, 22] and len(polynomials) == 29 and
            proofs(nonlinear) == [1, 3] and len(nonlinear) == 9 and
            len(discrete) == 25 and len(common) == 11 and proofs(discrete) == [10, 19] and
            sum(r['comparison'] == 'extension' for r in discrete) == 14 and
            len(j30) == 48 and matches(j30) == [16, 30] and proofs(j30) == [16, 23] and
            len(cma) == 52 and sum(r['comparison'] == 'win' for r in cma) == 48 and
            len(bbob) == 16 and sum(r['comparison'] == 'win' for r in bbob) == 12):
        raise ValueError('Revisit the interpretation of the specialist experiments')

    bars = []
    for label, group in [(t('LP / MILP', '线性与混合整数'), select('linear')),
                         (t('Convex QP', '凸二次规划'), select('convex')),
                         (t('Polynomials', '有界多项式'), polynomials),
                         (t('Discrete', '离散组合'), common),
                         (t('PSPLIB J30', 'PSPLIB J30'), j30)]:
        before, after = proofs(group)
        n = len(group)
        bars.append(f'''<div class="proof-row"><span>{label}</span>
<div class="proof-rail" aria-hidden="true"><i class="prior" style="width:{100*before/n:.4f}%"></i><i class="extra" style="width:{100*(after-before)/n:.4f}%"></i></div>
<strong>{before} → {after} / {n}</strong></div>''')
    url = ('../' if landing else '') + 'rsi-tracks/'
    guide = 'https://github.com/SMU-DIGA/optimize-anything/blob/main/docs/rsi-tracks/' + t('README.md', 'README.zh-CN.md')
    return f'''<section class="section" id="tracks" aria-labelledby="tracks-title">
<div class="eyebrow">{t('Solver lab · Five research tracks', '求解实验室 · 五条研究路线')}</div>
<h2 class="panel-title" id="tracks-title">{t('Where can we now prove optimality?', '哪些题现在能证明最优？')}</h2>
<p class="track-lede">{t('The largest increase came from bounded polynomials. The candidate proved 22 of 29 optima, up from 3. On the nine new MINLPLib and CUTEst cases alone, proofs rose from 1 to 3.', '提升最大的是有界多项式组。29 道题中，能证明全局最优的从 3 道增至 22 道。单看新增的 9 道 MINLPLib 和 CUTEst 题，最优证明从 1 道增至 3 道。')}</p>
<div class="track-grid">
<figure class="proof-panel">
<h3>{t('Verified optima on comparable inputs', '相同输入上的最优证明数')}</h3>
<div class="proof-key"><span><i class="prior"></i>{t('Baseline', '基线')}</span><span><i class="extra"></i>{t('Additional proofs', '新增证明')}</span></div>
{''.join(bars)}
<figcaption>{t('Each bar spans one group. The first four compare against RSI v4. J30 compares one serial schedule with a search over 64 schedules. Counts include unsuccessful inputs in each denominator. The two LP infeasibility proofs are separate.', '每条横轴代表该组全部题目，分母保留失败项。前四组对照 RSI v4。J30 对比一次串行调度和搜索 64 份日程的结果。两道 LP 的不可行证明另计。')}</figcaption>
</figure>
<div class="reading">
<h3>{t('Beyond the proof count', '证明数之外的变化')}</h3>
<p>{t('<b>14 larger inputs</b> exceeded v4 limits. All returned a checked solution. Across all 25 knapsack, assignment and TSP cases, 19 have a proof.', '<b>14 道更大规模的题</b>超出 v4 输入上限，新算法均给出了可核验解。全部 25 道背包、指派和旅行商题中，19 道有最优证明。')}</p>
<p>{t('<b>30 of 48 schedules</b> matched the published optimum, up from 16. The initial bound proved 23. A separate constraint propagation check proved all 30.', '<b>48 道调度题中有 30 道</b>达到公开最优值，原来为 16 道。初始下界证明了 23 道，另做约束传播后，这 30 道全部证明最优。')}</p>
<p>{t('<b>48 of 52 black-box trials</b> favored diagonal CMA-ES over uniform sampling at equal evaluation counts. It won 12 of 16 COCO/BBOB trials. These are numerical wins.', '<b>52 次黑盒试验中有 48 次</b>，对角 CMA-ES 在相同调用次数下优于均匀随机采样。COCO/BBOB 子集为 12/16。这些胜场只比较数值。')}</p>
</div></div>
<div class="schedule-note">
<h3>{t('What if both methods build 64 schedules?', '如果两种方法都构造 64 份日程呢？')}</h3>
<p>{t('On the same 48 J30 problems, large neighborhood search beat random restarts 18 times, tied 26 and lost 4. After constraint propagation the two methods proved 30 and 24 optima respectively. The four losses rule out replacing random restarts across the board.', '同一批 48 道 J30 题上，大邻域搜索对随机重启取得 18 胜、26 平、4 负。约束传播后，双方分别证明 30 道和 24 道最优。由于仍有 4 道回退，暂时不能全面替代随机重启。')}</p>
<a href="{url}schedule.csv" download>{t('Compare schedules and bounds · CSV', '查看工期与下界对照 · CSV')}</a>
</div>
<p class="track-limit">{t('Four tracks advanced in the lab. Convex QP stayed on v4 because its only gain came on holdout. All 45 legacy checks passed. The 211 entries include repeated seeds and development cases. These track-specific methods remain experimental. Commercial comparisons use a separate set of models.', '实验室保留了四条路线的新候选。凸二次规划唯一的改进出现在留出集，训练集无提升，沿用 v4。原 45 道回归检查全通过。211 个条目包含重复随机种子和开发用题。这些分领域方法仍处于实验阶段。商业求解器对照使用另一套题。')}</p>
<div class="track-links"><a href="{url}results.csv" download>{t('263 comparisons · CSV', '263 条对照 · CSV')}</a><a href="{url}summary.json" download>{t('Selection results · JSON', '晋级明细 · JSON')}</a><a href="{guide}">{t('Methods and reproduction', '方法与复现步骤')}</a></div>
</section>'''
