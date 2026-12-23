"""Full-track RSI standard and full runs, shared by both public dashboards."""
from collections import Counter
import csv
from fractions import Fraction
from html import escape
import json

from .gap_chart import words
if __package__.startswith('tools.'):
    from ..benchmarks import final_catalog
    from ..rsi.reports import release
else:
    from benchmarks import final_catalog
    from rsi.reports import release

REPORT = final_catalog.PUBLIC / 'netlib-v60-30s.json'
ASSETS = (*('final/' + name for name in (
    *(k + '.csv' for k in final_catalog.PINS), 'protocol.json',
    *(f'{name}.{ext}' for name in ('netlib', 'netlib-v57-30s', 'netlib-v59-30s', REPORT.stem, 'miplib-v57-30s',
                                   *(f'miplib-v{v}' for v in ('55', '56', '56-package', '57')))
      for ext in ('csv','json')))), *release.server.FILES)
BASE = '../benchmarks/final/'  # Both project and comparison pages live one level below docs.
QUICK = final_catalog.PUBLIC / 'netlib.json'
FEEDBACK = 'feedback/protocol.json'
FEEDBACK_V2 = 'feedback/protocol-120.json'
SIZE_BANDS = ('small', 'medium', 'large')
MIPLIB_V61_DEVELOPMENT = dict(models=81, population=240, trials=324, final_evaluation_complete=False)


def development_panel(manifest=FEEDBACK):
    """Describe the development inputs separately from every scored population."""
    spec = json.loads((final_catalog.PUBLIC.parent / manifest).read_bytes())
    cases = spec['cases']
    formats = Counter(row['format'] for row in cases)
    if (spec['development_only'] is not True or spec['publishable'] is not False
            or set(formats) != {'mps', 'json', 'research'}
            or {c['track'] for c in cases if c['format'] == 'research'} != {'scheduling', 'bbob'}):
        raise ValueError('Review the RSI development panel description')
    data = dict(version=spec['version'], development_only=True, publishable=False,
                protocol='docs/benchmarks/' + manifest, areas=len({r['track'] for r in cases}),
                cases=len(cases), cli_cases=formats['mps'] + formats['json'], research_cases=formats['research'])
    if manifest == FEEDBACK_V2:
        groups = {}
        for case in cases:
            band = case['size_band']
            if band not in SIZE_BANDS or type(case['boundary']) is not bool or (case['boundary'] and band != 'large'):
                raise ValueError('Review the development size bands and input limit checks')
            counts = groups.setdefault(case['track'], dict.fromkeys((*SIZE_BANDS, 'boundary'), 0))
            counts[band] += 1
            counts['boundary'] += case['boundary']
        data.update(by_area=groups, boundary_cases=sum(r['boundary'] for r in cases),
                    size_bands={k: sum(row[k] for row in groups.values()) for k in SIZE_BANDS})
    return data


def development_note(t, folder):
    data = development_panel(FEEDBACK_V2)
    n, areas = data['cases'], data['areas']
    cli, research = data['cli_cases'], data['research_cases']
    small, medium, large = (data['size_bands'][k] for k in SIZE_BANDS)
    boundary = data['boundary_cases']
    return f'''<p><a href="{folder}{t('README.md', 'README.zh-CN.md')}">{t(
        f'Run the {n} RSI development cases', f'运行 {n} 道 RSI 开发题')} ↗</a>
      {t(f'The {areas} development areas differ from the final tracks. Use {cli} cases to compare two CLI builds and {research} to compare scheduling and black-box research methods. Sizes are relative to each area. The set includes {small} small, {medium} medium and {large} large cases. Of the large cases, {boundary} test how the solver handles inputs beyond its limits. Final reports still require full tracks.',
         f'开发集的 {areas} 个方向与终评赛道划分不同。{cli} 题对比两版 CLI，{research} 题比较调度和黑盒优化的研究方法。各方向分别划分规模，共有小型 {small} 题、中型 {medium} 题、大型 {large} 题。大型题中有 {boundary} 题检查求解器如何处理超限输入。这些题仅用于开发诊断，终评仍须跑完相关赛道。')}
      <a href="../benchmarks/{FEEDBACK_V2}" download>{t('120 cases', '120 题清单')} JSON ↓</a> ·
      <a href="../benchmarks/{FEEDBACK}" download>{t('Original 38 cases', '原 38 题清单')} JSON ↓</a></p>'''


def development_sizes(t):
    """The boundary column is a subset of large cases, never a fourth size."""
    data = development_panel(FEEDBACK_V2)
    labels = {
        'lp': t('LP', '线性规划'), 'milp': t('MILP', '混合整数规划'),
        'knapsack': t('Knapsack', '多维背包'), 'assignment': t('Assignment', '广义指派'),
        'facility': t('Facility location', '选址'), 'set-cover': t('Set cover', '集合覆盖'),
        'convex-qp': t('Convex QP', '凸二次规划'), 'nonconvex': t('Nonconvex and<br>integer polynomials', '非凸及整数多项式'),
        'tsp': t('TSP', '旅行商'), 'cvrp': t('CVRP', '车辆路径'),
        'scheduling': t('Scheduling', '项目调度'), 'bbob': t('Black-box', '黑盒优化'),
    }
    headers = t(('Area', 'Small', 'Medium', 'Large', 'Limit checks', 'Total'),
                ('开发方向', '小型', '中型', '大型', '其中超限', '总计'))
    head = ''.join(f'<th scope="col">{label}</th>' for label in headers)
    rows = []
    for area, counts in data['by_area'].items():
        sizes = [counts[k] for k in SIZE_BANDS]
        cells = ''.join(f'<td>{n}</td>' for n in (*sizes, counts['boundary'], sum(sizes)))
        rows.append(f'<tr><th scope="row">{labels[area]}</th>{cells}</tr>')
    totals = [data['size_bands'][band] for band in SIZE_BANDS] + [data['boundary_cases'], data['cases']]
    return f'''<div class="oa-scroll oa-statistics" tabindex="0" role="region"
        aria-label="{t('Development cases by size', '开发题规模分布')}">
      <table class="oa-development"><caption>{t('Large cases include the limit checks', '超限检查已计入大型题')}</caption>
        <thead><tr>{head}</tr></thead><tbody>{''.join(rows)}</tbody>
        <tfoot><tr><th scope="row">{headers[-1]}</th>{''.join(f'<td>{n}</td>' for n in totals)}</tr></tfoot>
      </table>
    </div>'''


def notice(lang):
    t = words(lang)
    return f'''<p class="final-notice">
      <a href="#final-eval">{t('Full results · MIPLIB and Netlib at 30 s',
                              '全量终评 · 查看 MIPLIB 和 Netlib 的 30 秒结果')} ↓</a>
      {t('Final reports must include every problem in the track. The v55 and earlier samples below are development diagnostics only.',
         '终评必须覆盖对应赛道的全部题目。下方 v55 及历轮抽样结果仅用于开发诊断。')}</p>'''


def roster(t, protocol):
    """Link each group of tracks to its shared manifest exactly once."""
    sources = {'linear':t('Linear','线性'), 'or':'OR-Library', 'qp':t('Quadratic','二次'),
               'routes':t('Routing','路线'), 'schedule':'PSPLIB', 'bbob':'COCO'}
    labels = {
        'lp': 'Netlib LP', 'milp':'MIPLIB 2017',
        'knapsack':t('Knapsack','多维背包'), 'assignment':t('Generalized assignment','广义指派'),
        'facility':t('Facility location','设施选址'), 'set-cover':t('Set covering','集合覆盖'),
        'convex-qp':'Maros–<wbr>Mészáros', 'qplib':'QPLIB', 'tsp':'TSPLIB95 TSP',
        'cvrp':'CVRPLIB X + XML100', 'scheduling':'J30 · J60 · J90 · J120',
        'bbob':t('Noiseless BBOB','无噪声 BBOB'),
    }
    groups = {}
    seconds = protocol['mps']['wall_seconds']
    for track, entry in protocol['tracks'].items():
        groups.setdefault(entry['manifest'], []).append((track, entry['models']))
    bodies = []
    for filename, tracks in groups.items():
        name = sources[filename.removesuffix('.csv')]
        cells = f'''<th scope="rowgroup" rowspan="{len(tracks)}">
            <a href="{BASE}{filename}" download>{name} ↓</a></th>'''
        rows = []
        for key, count in tracks:
            version = {'lp': 'v60', 'milp': 'v61'}.get(key)
            state = f'<b>{version} · {seconds} {t("s","秒")}</b>' if version else t('Untested','未测')
            rows.append(f'''<tr>{cells}<th scope="row">{labels[key]}</th>
              <td>{count:,}</td><td>{state}</td></tr>''')
            cells = ''
        bodies.append('<tbody>' + ''.join(rows) + '</tbody>')
    return f'''<table aria-label="{t('Full evaluation by track','各赛道全量终评进度')}">
          <thead><tr><th scope="col">{t('Rosters (CSV)','题单 CSV')}</th><th scope="col">{t('Track','赛道')}</th>
            <th scope="col">{t('Cases','题数')}</th><th scope="col">{t('Full run','全量测试')}</th></tr></thead>
          {''.join(bodies)}</table>'''


def boards(t, protocol):
    """State how each track relates to a public ranking, from the frozen protocol."""
    kinds = Counter(entry['leaderboard']['instances'] if entry['leaderboard'] else 'unranked'
                    for entry in protocol['tracks'].values())
    tracks = protocol['tracks']
    milp, lp = tracks['milp']['leaderboard'], tracks['lp']['leaderboard']
    if (milp['instances'], lp['instances']) != ('same', 'none') or kinds['same'] + kinds['none'] != 2:
        raise ValueError('Review the leaderboard mapping text')
    seconds = protocol['mps']['wall_seconds']
    return f'''<p><b>{t('How do the tracks map to public rankings?', '这些赛道对应哪些公开榜单？')}</b> {t(
        f'The MIPLIB track uses the same models as the <a href="{milp["url"]}">Mittelmann MILP table</a>, which allows 2 hours on 12 threads. Netlib is outside the <a href="{lp["url"]}">LPopt</a> set. {kinds["unranked"]} OR-Library tracks have no maintained ranking. The other {kinds["partial"]} share a library with a ranking under different limits or splits. Counts at {seconds} s show early progress and are not ranking positions.',
        f'MIPLIB 赛道与 <a href="{milp["url"]}">Mittelmann MILP 榜</a>是同一组题，但榜单每题给 2 小时、12 线程。Netlib 不在 <a href="{lp["url"]}">LPopt 榜</a>的题集内。OR-Library 的 {kinds["unranked"]} 个赛道没有在维护的榜单。其余 {kinds["partial"]} 个赛道只与榜单共用题库，时限或分组不同。{seconds} 秒内的题数只反映早期进展，不等于榜单名次。')}</p>'''


def quality(t, n, new, peer):
    """Plan quality against listed values and the ranking-style time, from the same runs."""
    with (final_catalog.PUBLIC/'miplib-v57.json').open() as f:
        order = json.load(f)['objectives']
    listed = new['reference_values']
    both = order['oa'] + order['highs'] + order['tie']
    if (sum(order.values()) != n or both + order['oa_only'] != new['feasible']
            or both + order['highs_only'] != peer['feasible'] or peer['reference_values'] != listed):
        raise ValueError('MIPLIB plan comparison disagrees with the summary')
    a, b = (f'{r["shifted_geomean_ms"]/1000:.2f}' for r in (new, peer))
    return f'''<p><b>{t('How good are the plans?', '方案质量如何？')}</b> {t(
        f'{listed} models list a reference objective. Within 1% of it, v57 has {new["near_reference"]} plans and HiGHS {peer["near_reference"]}. Within 10%, they have {new["reference_10pct"]} and {peer["reference_10pct"]}. On the {both} models where both found a plan, HiGHS costs less on {order["highs"]}, OA on {order["oa"]} and {order["tie"]} tie. The shifted geometric mean time is {a} s for OA and {b} s for HiGHS. Both sit near the limit because few models finish.',
        f'{listed} 题有参考目标值。成本与参考值相差不超过 1% 的，v57 有 {new["near_reference"]} 题，HiGHS 有 {peer["near_reference"]} 题。放宽到 10%，分别为 {new["reference_10pct"]} 题和 {peer["reference_10pct"]} 题。双方都有方案的 {both} 题中，HiGHS 成本更低 {order["highs"]} 题，OA 更低 {order["oa"]} 题，持平 {order["tie"]} 题。偏移几何平均耗时 OA 为 {a} 秒，HiGHS 为 {b} 秒。终结的题很少，所以两者都接近时限。')}</p>'''


def acceptance61(t, level, src='https://github.com/SMU-DIGA/optimize-anything/blob/main/'):
    """The accepted server session, apart from the runs collected on the earlier PC."""
    data = release.server.acceptance()
    n, old, new, peer = data['models'], *(data['counts'][k] for k in ('baseline', 'candidate', 'highs'))
    return f'''<{level}>RSI v61 · MIPLIB 2017 · {t(f'All {n} models', f'全量 {n} 题')} · {data['repeats']} × {data['wall_seconds']} s</{level}>
      <p>{t(f'v61 replaced v57 on this track. On the same server and in all three runs, OA has feasible solutions on <b>{new["feasible"]}/{n}</b> models, up from {old["feasible"]}, finite bounds on {new["bounded"]}, up from {old["bounded"]}, and proves <b>{new["optimal"]}/{n}</b> optimal, up from {old["optimal"]}. HiGHS reports {peer["feasible"]} feasible solutions, {peer["bounded"]} bounds and {peer["optimal"]} numerical optima. Within 1% of the reference objective, OA has {new["near_reference"]} plans and HiGHS {peer["near_reference"]}.',
            f'v61 在这条赛道上取代了 v57。同一台服务器上三次运行都成立的，OA 有可行解 <b>{new["feasible"]}/{n}</b> 题，此前 {old["feasible"]} 题。有有限下界 {new["bounded"]} 题，此前 {old["bounded"]} 题。证明最优 <b>{new["optimal"]}/{n}</b> 题，此前 {old["optimal"]} 题。HiGHS 报告可行解 {peer["feasible"]} 题、下界 {peer["bounded"]} 题、数值最优 {peer["optimal"]} 题。成本与参考值相差不超过 1% 的，OA 有 {new["near_reference"]} 题，HiGHS 有 {peer["near_reference"]} 题。')}
        <a href="{src}docs/benchmarks/server/{t('README.md', 'README.zh-CN.md')}">{t('Server protocol', '服务器评测协议')} ↗</a> ·
        <a href="{src}docs/rsi-v61/{t('README.md', 'README.zh-CN.md')}">{t('v61 method and results', 'v61 算法与结果')} ↗</a></p>'''


def headline(t):
    """Section 03 results at the final limit, keeping LP and MILP separate."""
    lp = release.netlib()
    m, before, now, highs = lp['models'], lp['v59'], lp['v60'], lp['highs']
    run = json.loads((final_catalog.PUBLIC/'miplib-v57-30s.json').read_bytes())
    n, s = run['models'], run['meta']['wall_seconds']
    oa, peer = run['results']['oa'], run['results']['highs']
    return f'''{acceptance61(t, 'h3')}
      <h3>RSI v60 · Netlib LP · {t(f'All {m} models', f'全量 {m} 题')} · 2 × {lp["wall_seconds"]} s</h3>
      <p>{t(f'In both runs, v60 proved <b>{now["optimal"]}/{m}</b> models optimal, compared with {before["optimal"]}/{m} for v59 at the same limit. Within one second in both runs, v59 proved {before["solved_within_ms"]["1000"]} optima and v60 proved {now["solved_within_ms"]["1000"]}. Standalone HiGHS reported {highs["optimal"]}/{m} numerical optima.',
            f'相同时限下，v60 两次都证明最优的有 <b>{now["optimal"]}/{m}</b> 题，v59 为 {before["optimal"]}/{m} 题。两次都在 1 秒内完成证明的题数，v59 为 {before["solved_within_ms"]["1000"]} 题，v60 为 {now["solved_within_ms"]["1000"]} 题。独立运行的 HiGHS 报告数值最优 {highs["optimal"]}/{m} 题。')}
        <a href="#netlib-standard">{t('See the proofs and timing', '查看证明与耗时')} →</a></p>
      <h3>RSI v57 · MIPLIB 2017 · {t(f'All {n} models', f'全量 {n} 题')} · 2 × {s} s</h3>
      <p>{t(f'With {s} s per run, OA proved <b>{oa["optimal"]}/{n}</b> optima and found feasible solutions on <b>{oa["feasible"]}/{n}</b> models in both runs. Standalone HiGHS reported {peer["optimal"]} numerical optima and {peer["feasible"]} feasible solutions. Within 1% of the reference objective, OA has {oa["near_reference"]} plans and HiGHS {peer["near_reference"]}.',
            f'每次限时 {s} 秒，OA 两次均证明最优的有 <b>{oa["optimal"]}/{n}</b> 题，均找到可行解的有 <b>{oa["feasible"]}/{n}</b> 题。独立运行的 HiGHS 报告数值最优 {peer["optimal"]} 题，有可行解 {peer["feasible"]} 题。成本与参考值相差不超过 1% 的，OA 有 {oa["near_reference"]} 题，HiGHS 有 {peer["near_reference"]} 题。')}
        {t('This run used the earlier PC. Its counts cannot be compared with the v61 session on the server.',
           '这一轮在旧的个人电脑上完成，题数不能与服务器上的 v61 会话比较。')}
        <a href="#miplib-standard">{t('Compare with 10 s', '与 10 秒对照')} →</a></p>'''


def standard(t, protocol):
    """MIPLIB at the final limit, beside the archived quick run of the same search."""
    limits = protocol['mps']
    runs = {}
    for tier, name in (('quick', 'miplib-v57'), ('standard', 'miplib-v57-30s')):
        runs[tier] = json.loads((final_catalog.PUBLIC/(name + '.json')).read_bytes())
    old, new = runs['quick'], runs['standard']
    n, meta = new['models'], new['meta']
    if (new['protocol'] != protocol['version'] or new['review_required'] or old['models'] != n
            or meta['population_sha256'] != protocol['tracks']['milp']['population_sha256']
            or meta['wall_seconds'] != limits['wall_seconds'] or meta['tier'] != 'standard'
            or old['meta']['wall_seconds'] != limits['tiers']['quick']):
        raise ValueError('MIPLIB run does not match the final evaluation protocol')
    a, b = limits['tiers']['quick'], limits['wall_seconds']
    rows = []
    for key, label in [('feasible', t('Feasible','可行解')),
                       ('near_reference', t('Within 1% of reference','距参考值 ≤ 1%')),
                       ('reference_10pct', t('Within 10% of reference','距参考值 ≤ 10%')),
                       ('optimal', t('Optimal','最优')), ('unresolved', t('Unresolved','未终结'))]:
        cells = ''.join(f'<td class="{color}"><b>{run["results"][engine][key]}</b></td>'
                        for engine, color in (('oa','oa'), ('highs','peer')) for run in (old, new))
        rows.append(f'<tr><th scope="row">{label}</th>{cells}</tr>')
    order = new['objectives']
    oa, peer = new['results']['oa'], new['results']['highs']
    both = order['oa'] + order['highs'] + order['tie']
    with (final_catalog.PUBLIC/'miplib-v57-30s.csv').open(newline='') as f:
        table = list(csv.DictReader(f))
    ran = [r for r in table if not {r['oa_status_1'], r['oa_status_2']} <= {'rejected', 'unsupported_size'}]
    early = sum(max(int(r['oa_elapsed_ns_1']), int(r['oa_elapsed_ns_2'])) <= b * 10**9 // 2 for r in ran)
    kept = peer['trial_status'].get('checkpoint', 0)
    if (sum(order.values()) != n or both + order['oa_only'] != oa['feasible']
            or both + order['highs_only'] != peer['feasible'] or len(table) != n):
        raise ValueError('MIPLIB plan comparison disagrees with the summary')
    x, y = (f'{r["shifted_geomean_ms"]/1000:.2f}' for r in (oa, peer))
    gain = {(engine, key): new['results'][engine][key] - old['results'][engine][key]
            for engine in ('oa', 'highs') for key in ('feasible', 'optimal')}
    if min(gain.values()) < 0:
        raise ValueError('A longer limit lowered a MIPLIB count. Reword the summary.')
    return f'''<div id="miplib-standard">
      <h4>RSI v57 · MIPLIB 2017 · {t(f'All {n} models at {b} s', f'全量 {n} 题 · {b} 秒')}</h4>
      <table id="mip-standard" aria-label="{t(f'MIPLIB results at {a} s and {b} s', f'MIPLIB {a} 秒与 {b} 秒评测结果')}">
        <thead><tr><th scope="col">{t('Models','题数')} / {n}</th>
          <th scope="col">OA {a} {t('s','秒')}</th><th scope="col">OA {b} {t('s','秒')}</th>
          <th scope="col">HiGHS {a} {t('s','秒')}</th><th scope="col">HiGHS {b} {t('s','秒')}</th></tr></thead>
        <tbody>{''.join(rows)}</tbody>
      </table>
      <p><b>{t(f'What changes at {b} s?', f'放宽到 {b} 秒后怎样？')}</b> {t(
        f'Feasible counts rise by {gain["oa","feasible"]} for OA and {gain["highs","feasible"]} for HiGHS. Optimal counts rise by {gain["oa","optimal"]} and {gain["highs","optimal"]}. On the {both} models where both found a plan, HiGHS costs less on {order["highs"]}, OA on {order["oa"]} and {order["tie"]} tie. The shifted geometric mean time is {x} s for OA and {y} s for HiGHS.',
        f'可行题数 OA 增加 {gain["oa","feasible"]}，HiGHS 增加 {gain["highs","feasible"]}。最优题数 OA 增加 {gain["oa","optimal"]}，HiGHS 增加 {gain["highs","optimal"]}。双方都有方案的 {both} 题中，HiGHS 成本更低 {order["highs"]} 题，OA 更低 {order["oa"]} 题，持平 {order["tie"]} 题。偏移几何平均耗时 OA 为 {x} 秒，HiGHS 为 {y} 秒。')}</p>
      <p>{t(f'OA ran the v57 search with every stage allowance stretched in proportion to the limit, without retuning. Many stages stop on a work limit, so on {early} of the {len(ran)} models it accepted, both runs ended within {b//2} s. HiGHS kept the last plan of {kept} attempts stopped at the limit. The {a} s run discarded such plans, so the two HiGHS columns differ in more than time.',
            f'OA 沿用 v57 的求解流程，各阶段时间配额随时限等比放大，没有重新调参。不少阶段按工作量结束，在它接收的 {len(ran)} 题中，有 {early} 题两次运行都在 {b//2} 秒内结束。HiGHS 有 {kept} 次运行在时限处被终止，其最后一个方案得到保留。{a} 秒那一轮没有保留这类方案，所以 HiGHS 的两列除时限外还有这一点不同。')}</p>
      <div class="downloads">
        <a href="{BASE}miplib-v57-30s.csv" download>{t('Per model','逐题')} · {b} {t('s','秒')} CSV ↓</a>
        <a href="{BASE}miplib-v57-30s.json" download>{t('Summary','汇总')} JSON ↓</a>
      </div>
    </div>'''


def outcome(row, engine, t):
    """Conservative two-run outcome, retaining timeouts and one-sided bounds."""
    def amount(key):
        value = Fraction(row[engine+'_'+key])
        return f'{float(value):,.9g}' if abs(value) < 10**300 else t('See CSV', '见 CSV')
    if row[engine+'_optimal'] == 'True':
        return t('Optimal', '最优') + ' · ' + amount('objective')
    if row[engine+'_infeasible'] == 'True':
        return t('Infeasible', '不可行')
    if row[engine+'_gap']:
        gap = 100 * Fraction(row[engine+'_gap'])
        digits = f'{float(gap):.3g}%' if gap <= 10**6 else '> 10⁶%'
        return amount('objective') + t(' · Gap ', ' · 差距 ') + digits
    if row[engine+'_feasible'] == 'True':
        return t('Point only', '仅有可行解') + ' · ' + amount('objective')
    if row[engine+'_bounded'] == 'True':
        return t('Bound only', '仅有下界') + ' · ' + amount('bound')
    states = {row[engine+'_status_'+k] for k in ('1', '2')}
    if states <= {'rejected', 'unsupported_size'}:
        return t('Rejected', '未接收')
    if states <= {'time_limit', 'wall_limit'}:
        return t('Time limit', '超时')
    return t('No paired result', '两次未同时达标')


def explorer(t):
    """Use the same rows and paired outcomes for the filters and change counts."""
    choices = []
    counts = Counter()
    tables = []
    for key in ('v56-package', 'v57'):
        with (final_catalog.PUBLIC/f'miplib-{key}.csv').open(newline='') as f:
            tables.append(list(csv.DictReader(f)))
    labels = [('', t('All models','全部题目')), ('gain', t('New solutions','新增可行解')),
              ('loss', t('Lost solutions','失去可行解')),
              ('higher', t('Higher cost','成本上升')), ('lower', t('Lower cost','成本下降')),
              ('wider', t('Wider gap','差距扩大')), ('narrower', t('Narrower gap','差距缩小')),
              ('bound', t('v57 bound only','v57 仅有下界')),
              ('oa-point', t('Only OA feasible','仅 OA 有解')),
              ('peer-point', t('Only HiGHS feasible','仅 HiGHS 有解')),
              ('oa', t('Only OA finished','仅 OA 终结')),
              ('peer', t('Only HiGHS finished','仅 HiGHS 终结')),
              ('open', t('Both unresolved','双方均未终结'))]
    for item, old, new in zip(final_catalog.catalog('milp'), *tables, strict=True):
        if not all(item[k] == old[k] == new[k] for k in ('name','sha256')):
            raise ValueError('MIPLIB order or input changed')
        groups = []
        if old['oa_feasible'] != new['oa_feasible']:
            groups.append('gain' if new['oa_feasible'] == 'True' else 'loss')
        if new['oa_feasible'] != new['highs_feasible']:
            groups.append('oa-point' if new['oa_feasible'] == 'True' else 'peer-point')
        if old['oa_objective'] and new['oa_objective']:
            counts['paired'] += 1
            delta = Fraction(new['oa_objective']) - Fraction(old['oa_objective'])
            if delta:
                groups.append('higher' if delta > 0 else 'lower')
        if old['oa_gap'] and new['oa_gap']:
            delta = Fraction(new['oa_gap']) - Fraction(old['oa_gap'])
            if delta:
                groups.append('wider' if delta > 0 else 'narrower')
        if new['oa_bound'] and not new['oa_objective']:
            groups.append('bound')
        a, b = (any(new[e+'_'+k]=='True' for k in ('optimal','infeasible')) for e in ('oa','highs'))
        if not (a and b):
            groups.append('oa' if a else 'peer' if b else 'open')
        counts.update(groups)
        states = [outcome(old,'oa',t), outcome(new,'oa',t), outcome(new,'highs',t)]
        attrs = ' '.join(f'data-{k}="{escape(v)}"' for k,v in zip(('old','new','peer'),states))
        choices.append(f'<option data-groups="{" ".join(groups)}" {attrs}>{escape(item["name"])}</option>')
    counts[''] = len(choices)
    options = ''.join(f'<option value="{k}">{v} ({counts[k]})</option>' for k,v in labels)
    return counts, f'''<div id="mip-picker" hidden>
      <div class="mip-select">
        <select id="mip-subset" aria-label="{t('Filter MIPLIB models','筛选 MIPLIB 题目')}">{options}</select>
        <div><button type="button" aria-label="{t('Previous model','上一题')}">←</button>
          <select id="mip-model" aria-label="{t('MIPLIB model','MIPLIB 题目')}">{''.join(choices)}</select>
          <button type="button" aria-label="{t('Next model','下一题')}">→</button></div>
        <span id="mip-count"></span>
      </div>
      <output id="mip-outcomes" for="mip-model mip-subset" aria-live="polite">
        <span>v56 <b></b></span><span class="oa">v57 <b></b></span><span class="peer">HiGHS <b></b></span>
      </output>
    </div>'''


def projection_diagnostic(t):
    """Keep the post-freeze diagnostic separate from full-track CLI totals."""
    families = json.loads((final_catalog.ROOT/'docs/rsi-v57/transfer.json').read_bytes())['families']
    if (set(families) != {'resource','matching','network','recourse'}
            or any(d['models'] != 6 for d in families.values())):
        raise ValueError('Unexpected projection diagnostics')
    solved = families['matching']['feasible']
    other = sum(d['feasible'] for k,d in families.items() if k != 'matching')
    return f'''<p><b>{t('How well does it transfer?', '换一批题还有效吗？')}</b> {t(
        f'We tested the new projection alone. On 6 of the 9 gains it found solutions under all three random reorderings. On 24 fresh synthetic models it succeeded on {solved}/6 matching models and {other}/18 across resource allocation, network flows and continuous recourse. These diagnostics are outside the CLI scores.',
        f'单独运行新增模块，9 道新增可行题中有 6 道在三次随机重排后都找到了解。另测 24 道新生成的题，匹配题成功 {solved}/6，资源分配、网络流和连续补全合计 {other}/18。这两组诊断不计入 CLI 成绩。')}
      <a href="../rsi-v57/transfer.json">{t('Diagnostic data','诊断数据')} ↗</a></p>'''


def miplib(t, src):
    d = release.miplib('v56-package', 'v57')
    n = d['models']
    old, new, peer = (d[k] for k in ('v56-package', 'v57', 'highs'))
    counts, selector = explorer(t)
    if (counts[''] != n or counts['paired'] + counts['gain'] != new['feasible']
            or counts['paired'] + counts['loss'] != old['feasible']
            or counts['oa-point'] - counts['peer-point'] != new['feasible'] - peer['feasible']
            or counts['open'] + counts['peer'] != new['unresolved']
            or counts['open'] + counts['oa'] != peer['unresolved']):
        raise ValueError('MIPLIB model outcomes disagree with the summary')
    rows = []
    for key, label in [('feasible',t('Feasible','可行解')),
                       ('near_reference',t('Within 1% of reference','距参考值 ≤ 1%')),
                       ('bounded',t('Lower bound','有限下界')),
                       ('within_1pct',t('Proven gap ≤ 1%','自证差距 ≤ 1%')), ('optimal',t('Optimal','最优')),
                       ('infeasible',t('Infeasible','不可行')), ('unresolved',t('Unresolved','未终结'))]:
        cells = []
        for result, color in [(old,'old'), (new,'oa'), (peer,'peer')]:
            count = result[key]
            cells.append(f'<td class="{color}"><b>{count}</b><i aria-hidden="true" style="width:{100*count/n:.3f}%"></i></td>')
        rows.append(f'<tr><th scope="row">{label}</th>{"".join(cells)}</tr>')
    gaps = []
    for key, label in [('feasible', t('Feasible','有可行解')), ('optimal', t('Optimal','最优')),
                       ('near_reference', t('Near reference','接近参考值'))]:
        delta = new[key] - peer[key]
        value = f'{delta:+}' if delta else '0'
        gaps.append(f'<span>{label} <b>{value}</b></span>')
    late = peer['trial_status'].get('wall_limit',0)
    readme = t('README.md', 'README.zh-CN.md')
    first = release.miplib()['v56']
    return f'''<div id="miplib-study">
      <h4>RSI v57 · MIPLIB 2017 · {t(f'All {n} models at 10 s',f'全量 {n} 题 · 10 秒')}</h4>
      <div class="mip-change">
        <strong>{t('v57 − HiGHS · models', 'v57 − HiGHS · 题数')}</strong>
        {''.join(gaps)}
      </div>
      <table id="mip-totals" aria-label="{t('MIPLIB results','MIPLIB 评测结果')}">
        <thead><tr><th scope="col">{t('Models','题数')} / {n}</th><th scope="col">v56</th>
          <th scope="col">v57</th><th scope="col">HiGHS</th></tr></thead>
        <tbody>{''.join(rows)}</tbody>
      </table>
      <p>{t(f'Compared with the packaged v56 rerun, v57 gained feasible solutions on <b>{counts["gain"]}</b> models and lost them on <b>{counts["loss"]}</b>. Of the {counts["paired"]} models with solutions in both versions, {counts["lower"]} cost less and {counts["higher"]} cost more.',
            f'对比 v56 打包复测，仅 v57 找到可行解的有 <b>{counts["gain"]}</b> 题，仅 v56 找到的有 <b>{counts["loss"]}</b> 题。两版均有解的 {counts["paired"]} 题中，成本下降 {counts["lower"]} 题，上升 {counts["higher"]} 题。')}</p>
      <p>{t(f'Only OA found a feasible solution on {counts["oa-point"]} models, only HiGHS on {counts["peer-point"]}. Both left {counts["open"]} models unresolved. An optimum or an infeasibility result counts as finished.',
            f'仅 OA 找到可行解的有 {counts["oa-point"]} 题，仅 HiGHS 找到的有 {counts["peer-point"]} 题。判定最优或不可行就算终结，双方均未终结的有 {counts["open"]} 题。')}</p>
      <p>{t(f'Both single-threaded 10 s runs must qualify. We used the worse feasible cost and weaker lower bound. OA used the default CLI and its certificates passed exact replay. Standalone HiGHS 1.10.0 reported numerical results in the v57 run and missed the process deadline on {late} of {2*n} attempts. That collector discarded the plans those attempts had found. The 30 s run above keeps them. COPT was untested.',
            f'单线程每次限时 10 秒，两次都达标才计入。差距按较差成本和较弱下界计算。OA 使用默认 CLI，证书经精确复验。HiGHS 1.10.0 取 v57 同轮独立运行的数值报告，{2*n} 次运行中有 {late} 次未按时退出。当时的采集器丢弃了这些运行已找到的方案，上面的 30 秒运行已改为保留。COPT 未测。')}</p>
      {quality(t, n, new, peer)}
      <p>{t('To select one option per group, v57 can penalize choices that violate other constraints, solve a minimum-cost bipartite matching or local exact cover, then use a continuous LP to fill in missing variables. Every candidate must pass the original constraints. We used some public models during development, so performance on unseen models remains open.',
            '为在每组中恰选一项，v57 可对违反其他约束的选项加罚，用最小费用二分图匹配或局部精确覆盖生成候选，再按需用连续线性规划补全变量。局部结果仍须通过原模型的全部约束。开发中用过部分公开题，无法据此判定对新题的表现。')}
        <a href="{src}docs/rsi-v57/{readme}">{t('Method, proofs and trial records','算法、证明与运行记录')} ↗</a></p>
      {selector}
      {projection_diagnostic(t)}
      <div class="downloads">
        <a href="{BASE}miplib-v57.csv" download>{t('Exact OA values','OA 精确值')} · v57 CSV ↓</a>
        <a href="{BASE}miplib-v57.json" download>{t('Summary','汇总')} JSON ↓</a>
        <a href="{BASE}miplib-v56-package.csv" download>{t('Baseline','基线')} · v56 CSV ↓</a>
      </div>
      <div class="downloads">
        <a href="{src}docs/rsi-v56/{readme}">{t('Earlier comparison','历史对照')} ↗</a>
        <a href="{BASE}miplib-v55.csv" download>v55 CSV ↓</a>
        <a href="{BASE}miplib-v56.csv" download>{t(f'First v56 run · {first["feasible"]}/{n} feasible',
            f'v56 首测 · {first["feasible"]}/{n} 题有解')} CSV ↓</a>
      </div>
    </div>'''


def _open_lp(t, result):
    """Keep tiny positive certified gaps distinct from proofs of optimality."""
    with REPORT.with_suffix('.csv').open(newline='') as stream:
        rows = [r for r in csv.DictReader(stream)
                if r['oa_optimal'] == r['oa_infeasible'] == 'False']
    if len(rows) != result['unresolved']:
        raise ValueError('Netlib unresolved count differs from the per-model report')
    if not rows:
        return ''
    names = t(', ', '、').join(escape(r['name']) for r in rows)
    note = t(f'Optimality remains unproved on {len(rows)} models ({names}).',
             f'仍有 {len(rows)} 题未证明最优（{names}）。')
    gaps = []
    for row in rows:
        if not row['oa_gap']:
            continue
        upper, lower = Fraction(row['oa_objective']), Fraction(row['oa_bound'])
        gap = (upper - lower) / max(1, abs(upper))
        if gap != Fraction(row['oa_gap']):
            raise ValueError('Inconsistent Netlib gap for ' + row['name'])
        gaps.append(gap)
    if len(gaps) == len(rows) and all(0 < gap < Fraction(1, 10**8) for gap in gaps):
        note += t(' Each relative gap is positive and below 0.000001%.',
                  '这些题的相对差距均大于 0 且小于 0.000001%。')
    return note


def render(lang, src):
    t = words(lang)
    protocol = final_catalog.check()
    study = release.netlib()
    lp, limits = protocol['tracks']['lp'], protocol['mps']
    n, repeats, seconds = lp['models'], limits['repeats'], limits['wall_seconds']
    starts = n * repeats * len(limits['engines'])
    history = release.netlib59()['v57']
    old, now, peer = (study[key] for key in ('v59', 'v60', 'highs'))
    gained = t(', ', '、').join(map(escape, study['gained_optima']))
    added = t(f' ({gained})', f'（{gained}）') if gained else ''
    retained = old['optimal'] - len(study['lost_optima'])
    bars = []
    for result, label, color in [
            (now, t('OA · Verified exact optima','OA · 精确最优证明复验通过'), 'oa'),
            (peer, t('HiGHS · Reported numerical optima','HiGHS · 自报数值最优'), 'peer')]:
        count = result['optimal']
        bars.append(f'''<div class="final-bar {color}"><span>{label}</span><strong>{count}/{n}</strong>
            <span aria-hidden="true"><i style="width:{100*count/n:.3f}%"></i></span></div>''')
    quick = json.loads(QUICK.read_bytes())
    before = [quick['results'][k]['optimal'] for k in ('oa', 'highs')]
    models, suites, tracks = protocol['models'], protocol['suites'], len(protocol['tracks'])
    repo = src + 'docs/benchmarks/final/'
    return f'''<div class="box" id="final-eval" role="region" aria-labelledby="final-title">
      <div class="kicker">{t('RSI final evaluation','RSI 全量终评')} · {protocol['frozen']}</div>
      <h3 id="final-title">{t(f'{tracks} tracks · {suites} suites · {models:,} problems',
                              f'{tracks} 个赛道 · {suites} 组基准 · {models:,} 道题')}</h3>
      <p>{t('Every final report must cover its entire track, including timeouts and unsupported inputs. Results stay separate by suite. There is no overall score.',
            '终评必须跑完整个赛道，超时和不支持的输入也计入分母。各题组分别报告，不合并成总分。')}</p>
      {development_note(t, src + 'docs/benchmarks/feedback/')}
      {boards(t, protocol)}
      {acceptance61(t, 'h4', src)}
      {standard(t, protocol)}
      {miplib(t, src)}
      <div class="final-grid">
        <div id="netlib-standard">
          <h4>{t(f'RSI v60 · Netlib LP · All {n} models at {seconds} s',f'RSI v60 · Netlib 线性规划 · 全量 {n} 题 · {seconds} 秒')}</h4>
          {''.join(bars)}
          <p>{t(f'At the same limit, v57 proved {history["optimal"]}/{n} models optimal and v59 proved {old["optimal"]}/{n}. The v60 solver retained {retained} of the v59 proofs and added {len(study["gained_optima"])}{added}.',
                f'相同时限下，v57 证明最优 {history["optimal"]}/{n} 题，v59 为 {old["optimal"]}/{n} 题。v60 保留了 v59 的 {retained} 道最优证明，新增 {len(study["gained_optima"])} 道{added}。')}</p>
          <p>{t(f'OA verified a feasible solution and lower bound with a relative gap of at most 1% on {now["within_1pct"]}/{n} models.',
                f'OA 在 {now["within_1pct"]}/{n} 题上核验了可行解和下界，二者的相对差距不超过 1%。')} {_open_lp(t, now)}</p>
          <p>{t(f'Both runs must qualify. Each solver ran each problem {repeats} times on one thread with a {seconds} s time limit per run. That gives {starts} cold starts in total.',
                f'两次都达标才计入。每个求解器每题单线程运行 {repeats} 次，每次限时 {seconds} 秒，合计 {starts} 次冷启动。')}</p>
          <p>{t(f'The shifted geometric mean time was {now["shifted_geomean_ms"]/1000:.2f} s for OA and {peer["shifted_geomean_ms"]/1000:.2f} s for HiGHS. In the v55 pilot at {quick["meta"]["wall_seconds"]} s, OA proved {before[0]} optima and HiGHS reported {before[1]}.',
                f'偏移几何平均耗时 OA 为 {now["shifted_geomean_ms"]/1000:.2f} 秒，HiGHS 为 {peer["shifted_geomean_ms"]/1000:.2f} 秒。早期 v55 试跑限时 {quick["meta"]["wall_seconds"]} 秒，OA 证明最优 {before[0]} 题，HiGHS 报告最优 {before[1]} 题。')}</p>
          <p>{t(f'OA used HiGHS to solve the LPs. We verified the exported proofs outside the timed runs. Standalone HiGHS reserved {limits["highs_exit_reserve_seconds"]} s for exit. COPT was untested.',
                f'OA 用 HiGHS 求解线性规划，导出证明后另行精确复验，复验不计时。独立运行的 HiGHS 为退出预留 {limits["highs_exit_reserve_seconds"]} 秒。COPT 未测。')}</p>
          <div class="downloads">
            <a href="{BASE}{REPORT.stem}.csv" download>{t('Per model','逐题')} CSV ↓</a>
            <a href="{BASE}{REPORT.name}" download>{t('Summary','汇总')} JSON ↓</a>
            <a href="{repo}{REPORT.stem}.jsonl.xz">{t('Trial archive','原始记录')} ↗</a>
            <a href="{BASE}netlib-v59-30s.csv" download>{t('Baseline', '基线')} v59 CSV ↓</a>
            <a href="{BASE}netlib-v57-30s.csv" download>v57 CSV ↓</a>
            <a href="{src}docs/rsi-v60/{t('README.md', 'README.zh-CN.md')}">{t('Method and reproduction', '算法与复现')} ↗</a>
          </div>
        </div>
        {roster(t,protocol)}
      </div>
      <div class="downloads">
        <a href="{BASE}protocol.json" download>{t('Evaluation protocol','终评规则')} JSON ↓</a>
        <a href="{repo}{t('README.md','README.zh-CN.md')}">{t('Sources and reproduction','题库来源和复现方法')} ↗</a>
      </div>
    </div>'''
