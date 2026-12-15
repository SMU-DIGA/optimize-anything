"""Netlib proof counts by elapsed time and links to the archived benchmarks."""
import csv
import json
from pathlib import Path
from statistics import median

DATA = Path(__file__).resolve().parents[2] / 'docs/benchmarks'
SUITES = ('lp', 'mip', 'convex', 'nonconvex')
# Retain previously published evidence paths for links outside the landing page.
ROUTING_FILES = ('instances.csv', 'protocol.json', 'summary.json', 'results.csv', 'run.json',
                 'routes.jsonl.gz', 'checks.json.gz', 'coverage.svg', 'coverage.zh-CN.svg')
ASSETS = (*(key+'.csv' for key in SUITES), 'protocol.json', 'summary.json', 'results.csv', 'mip-diagnostics.csv',
          'mip-relaxations.csv', 'reference-check.json', 'coverage.svg', 'coverage.zh-CN.svg',
          'deadlines.csv', 'deadlines.svg', 'deadlines.zh-CN.svg',
          *('cvrp/'+name for name in ROUTING_FILES))


def load_results():
    families = json.loads((DATA/'summary.json').read_text())['families']
    protocol = json.loads((DATA/'protocol.json').read_text())
    if ((protocol['repetitions'], protocol['wall_s'], protocol['threads']) != (2, 10, 1)
            or protocol['independent_point_tolerance'] != 1e-6):
        raise ValueError('Review benchmark conditions')
    for key in SUITES:
        with (DATA/(key+'.csv')).open(newline='') as stream:
            catalog = list(csv.DictReader(stream))
        for group, prior in [('fresh', '0'), ('prior', '1')]:
            rows = [r for r in catalog if r['prior'] == prior]
            n = sum(key == 'lp' or (key == 'mip' and int(r['variables']) <= 256
                                    and int(r['constraints']) <= 512) for r in rows)
            sample = families[key][group]
            if (sample['total'], sample['attempted']) != (len(rows), n):
                raise ValueError(f'Review the {key} {group} denominator')
            if set(sample['engines']) != set(protocol['engines'][key]):
                raise ValueError(f'Review the {key} engine pair')
            for stats in sample['engines'].values():
                if not 0 <= stats['proved'] <= stats['bounded'] <= stats['checked'] <= n:
                    raise ValueError(f'Inconsistent {key} {group} coverage')
    return families


def proof_deadlines(lang, groups):
    def t(en, zh):
        return en if lang == 'en' else zh

    with (DATA/'deadlines.csv').open(newline='') as stream:
        counts = {(r['budget_s'], r['split']): tuple(int(r[k]) for k in ('models', 'v6_proved', 'v9_proved'))
                  for r in csv.DictReader(stream)}
    for split, group in groups.items():
        if counts['10', split] != (group['total'], *(group['engines'][v]['proved'] for v in ('v6', 'v9'))):
            raise ValueError('Netlib time curve and coverage disagree')

    # A cutoff counts reliable finishes. A latency comparison needs matched inputs.
    paired = {'v6': {}, 'v9': {}}
    with (DATA/'results.csv').open(newline='') as stream:
        for row in csv.DictReader(stream):
            if row['family'] == 'lp' and row['proved'] == '1':
                paired[row['engine']][row['sha256']] = float(row['median_ms'])
    shared = paired['v6'].keys() & paired['v9'].keys()
    old, new = (median(times[k] for k in shared) for times in paired.values())
    _, a, b = counts['1', 'all']
    if counts['0.1', 'all'][1] != counts['0.1', 'all'][2] or a >= b:
        raise ValueError('Revisit the Netlib timing description')

    choices = []
    for budget in ('0.1', '0.25', '0.5', '1', '2', '5', '10'):
        key = 'oa-budget-' + str(int(float(budget)*1000))
        label = budget + t(' s', ' 秒')
        results = []
        for split, title in [('all', t('All LPs', '全部题')), ('fresh', t('New LPs', '其中新题'))]:
            n, before, after = counts[budget, split]
            results.append(f'<div><small>{title} · v6 → v9</small><b>{before} → {after} / {n}</b></div>')
        choices.append(f'''<input id="{key}" type="radio" name="deadline" value="{budget}" aria-describedby="{key}-counts"{" checked" if budget == "1" else ""}>
            <label for="{key}">{label}</label>
            <div class="oa-counts" data-budget="{budget}" id="{key}-counts">{''.join(results)}</div>''')
    chart = '../benchmarks/deadlines' + t('', '.zh-CN') + '.svg'
    alt = t('Netlib LPs proved optimal over time by v6 and v9, for all models and the new subset.',
            'v6 与 v9 随时间证明最优的 Netlib 题目占比，分别统计全部题目和其中的新题。')
    return f'''<div id="deadlines" class="oa-deadlines">
        <div>
          <p>{t(f'In the Netlib retest, v6 and v9 tied at 100 ms. By one second, v9 proved <strong>{b-a} more LPs</strong> optimal.',
                f'复测 Netlib 线性规划时，v6 和 v9 在 100 毫秒内打平。到 1 秒时，v9 <strong>多证明了 {b-a} 题最优</strong>。')}</p>
          <div class="oa-budgets" role="group" aria-label="{t('Time per run', '单次求解时限')}">{''.join(choices)}</div>
          <p class="oa-foot">{t(f'On the {len(shared)} LPs both versions proved optimal, median time barely changed, from <b>{old:.1f} to {new:.1f} ms</b>.',
              f'在两版都证明最优的 {len(shared)} 题上，耗时中位数从 <b>{old:.1f} 到 {new:.1f} 毫秒</b>，几乎不变。')}</p>
        </div>
        <a href="{chart}"><img src="{chart}" width="900" height="470" loading="lazy" alt="{alt}"></a>
      </div>
      <p class="oa-foot">{t('All cutoffs use the same two 10 s runs per LP and version. Both proofs must arrive in time and pass independent checks. Timing includes startup and I/O and excludes verification. Failures stay in the totals.',
          '每版每题跑两次，每次限时 10 秒。各时点取自同一批记录，两次均按时提交证明并通过独立核验才计分。计时含启动和读写，核验另计，失败题保留在分母中。')}</p>'''


def render(lang, guide, report):
    def t(en, zh):
        return en if lang == 'en' else zh

    families = load_results()
    mip = families['mip']['fresh']
    if any(s['checked'] or s['statuses'] != {'import_error': 2*mip['attempted']}
           for s in mip['engines'].values()):
        raise ValueError('Revisit the reported MIPLIB statuses')
    title = t('How many LPs did v6 and v9 prove in time?', 'v6 和 v9 在限时内证明了多少题最优？')
    scope = t(f'Of {mip["total"]} additional MIPLIB models, {mip["attempted"]} fit the earlier size limits. v10 found no verified solution on those seven. v12 found six. Convex and nonconvex models were screened for size only.',
              f'MIPLIB 的 {mip["total"]} 道新增题中，{mip["attempted"]} 道符合旧规模限制。这 7 题中，v10 没有可核验的解，v12 找到了 6 个。凸二次与连续非凸题只做了规模筛查。')
    return f'''<div class="progress-story oa-benchmarks">
    <section id="benchmarks" aria-labelledby="benchmarks-title">
      <span class="oa-index">{t('03 / Time', '03 / 时间')}</span>
      <h2 id="benchmarks-title">{title}</h2>
      <p>{t('This historical comparison excludes checking time. The latest Netlib runs include it.',
            '这组历史对照不计核验耗时。最新的 Netlib 实验将核验计入时限。')}
         <a href="{report}#round-15">{t('See v15 and v16 results', '查看 v15 和 v16 的成绩')} →</a></p>
      {proof_deadlines(lang, families['lp'])}
      <p class="oa-foot">{scope} <a href="{guide}">{t('Benchmarks, results and reproduction', '查看题库、结果与复现步骤')} ↗</a></p>
    </section>
  </div>'''
