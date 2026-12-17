"""Full-track RSI standard and full runs, shared by both public dashboards."""
import csv
from fractions import Fraction
from html import escape
import json

from .gap_chart import words
if __package__.startswith('tools.'):
    from ..benchmarks import final_catalog
else:
    from benchmarks import final_catalog

ASSETS = tuple('final/' + name for name in (
    *(k + '.csv' for k in final_catalog.PINS), 'protocol.json', 'netlib.csv', 'netlib.json',
    *(f'miplib-v{v}.{ext}' for v in ('55', '56', '56-package') for ext in ('csv','json'))))
BASE = '../benchmarks/final/'  # Both project and comparison pages live one level below docs.
REPORT = final_catalog.PUBLIC / 'netlib.json'


def notice(lang):
    t = words(lang)
    return f'''<p class="final-notice">
      <a href="#final-eval">{t('Full results · MIPLIB and Netlib',
                              '全量终评 · 查看 MIPLIB 和 Netlib 结果')} ↓</a>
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
    for track, entry in protocol['tracks'].items():
        groups.setdefault(entry['manifest'], []).append((track, entry['models']))
    bodies = []
    for filename, tracks in groups.items():
        name = sources[filename.removesuffix('.csv')]
        cells = f'''<th scope="rowgroup" rowspan="{len(tracks)}">
            <a href="{BASE}{filename}" download>{name} ↓</a></th>'''
        rows = []
        for key, count in tracks:
            state = f'<b>{t("Pilot","试跑")}</b>' if key == 'lp' else (
                '<b>v56</b>' if key == 'milp' else t('Untested','未测'))
            rows.append(f'''<tr>{cells}<th scope="row">{labels[key]}</th>
              <td>{count:,}</td><td>{state}</td></tr>''')
            cells = ''
        bodies.append('<tbody>' + ''.join(rows) + '</tbody>')
    return f'''<table aria-label="{t('Full evaluation by track','各赛道全量终评进度')}">
          <thead><tr><th scope="col">{t('Rosters (CSV)','题单 CSV')}</th><th scope="col">{t('Track','赛道')}</th>
            <th scope="col">{t('Cases','题数')}</th><th scope="col">{t('Full run','全量测试')}</th></tr></thead>
          {''.join(bodies)}</table>'''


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
    choices = []
    tables = []
    for key in ('v55', 'v56'):
        with (final_catalog.PUBLIC/f'miplib-{key}.csv').open(newline='') as f:
            tables.append(list(csv.DictReader(f)))
    labels = [('', t('All models','全部题目')), ('gain', t('New feasible points','新增可行解')),
              ('higher', t('Higher cost than v55','成本高于 v55')), ('lower', t('Lower cost than v55','成本低于 v55')),
              ('wider', t('Wider gap than v55','差距大于 v55')), ('bound', t('v56 bound only','v56 仅有下界')),
              ('oa', t('Only OA finished','仅 OA 终结')),
              ('peer', t('Only HiGHS finished','仅 HiGHS 终结')),
              ('open', t('Both unresolved','双方均未终结'))]
    for item, old, new in zip(final_catalog.catalog('milp'), *tables, strict=True):
        if not all(item[k] == old[k] == new[k] for k in ('name','sha256')):
            raise ValueError('MIPLIB order or input changed')
        groups = []
        if old['oa_feasible'] == 'False' and new['oa_feasible'] == 'True':
            groups.append('gain')
        if old['oa_objective'] and new['oa_objective']:
            delta = Fraction(new['oa_objective']) - Fraction(old['oa_objective'])
            if delta:
                groups.append('higher' if delta > 0 else 'lower')
        if old['oa_gap'] and new['oa_gap'] and Fraction(new['oa_gap']) > Fraction(old['oa_gap']):
            groups.append('wider')
        if new['oa_bound'] and not new['oa_objective']:
            groups.append('bound')
        a, b = (any(new[e+'_'+k]=='True' for k in ('optimal','infeasible')) for e in ('oa','highs'))
        if not (a and b):
            groups.append('oa' if a else 'peer' if b else 'open')
        states = [outcome(old,'oa',t), outcome(new,'oa',t), outcome(new,'highs',t)]
        attrs = ' '.join(f'data-{k}="{escape(v)}"' for k,v in zip(('old','new','peer'),states))
        choices.append(f'<option data-groups="{" ".join(groups)}" {attrs}>{escape(item["name"])}</option>')
    options = ''.join(f'<option value="{k}">{v}</option>' for k,v in labels)
    return f'''<div id="mip-picker" hidden>
      <div class="mip-select">
        <select id="mip-subset" aria-label="{t('Filter MIPLIB models','筛选 MIPLIB 题目')}">{options}</select>
        <div><button type="button" aria-label="{t('Previous model','上一题')}">←</button>
          <select id="mip-model" aria-label="{t('MIPLIB model','MIPLIB 题目')}">{''.join(choices)}</select>
          <button type="button" aria-label="{t('Next model','下一题')}">→</button></div>
        <span id="mip-count"></span>
      </div>
      <output id="mip-outcomes" for="mip-model mip-subset" aria-live="polite">
        <span>v55 <b></b></span><span class="oa">v56 <b></b></span><span class="peer">HiGHS <b></b></span>
      </output>
    </div>'''


def package_repeat(t):
    data = json.loads((final_catalog.PUBLIC/'miplib-v56-package.json').read_bytes())
    n = data['models']
    oa, peer = (data['results'][k] for k in ('oa', 'highs'))
    return f'''<p>{t(f'The packaged v56 rerun covered all {n} models. OA found {oa["feasible"]} feasible solutions and proved {oa["optimal"]} optima. HiGHS reported {peer["feasible"]} feasible solutions and {peer["optimal"]} numerical optima.',
                    f'打包后另行复测全部 {n} 题。OA 有 {oa["feasible"]} 题找到可行解，{oa["optimal"]} 题证明最优。HiGHS 有 {peer["feasible"]} 题找到可行解，{peer["optimal"]} 题报告数值最优。')}
      <a href="{BASE}miplib-v56-package.csv" download>{t('Rerun CSV','复测 CSV')} ↓</a></p>'''


def miplib(t, src):
    from rsi.reports import release
    d = release.miplib()
    n = d['models']
    results = json.loads((final_catalog.ROOT/'docs/rsi-v56/summary.json').read_bytes())
    if results['models'] != n or results['protocol'] != final_catalog.VERSION:
        raise ValueError('Stale v56 diagnosis')
    rows = []
    for key, label in [('feasible',t('Feasible','可行解')), ('bounded',t('Lower bound','有限下界')),
                       ('within_1pct',t('Gap ≤ 1%','差距 ≤ 1%')), ('optimal',t('Optimal','最优')),
                       ('infeasible',t('Infeasible','不可行')), ('unresolved',t('Unresolved','未终结'))]:
        cells = []
        for k, color in [('v55','old'), ('v56','oa'), ('highs','peer')]:
            count = d[k][key]
            cells.append(f'<td class="{color}"><b>{count}</b><i aria-hidden="true" style="width:{100*count/n:.3f}%"></i></td>')
        rows.append(f'<tr><th scope="row">{label}</th>{"".join(cells)}</tr>')
    change = results['changes']['feasible']
    won, retained = len(change['right_only']), change['both']
    expanded = results['groups']['expanded']
    if expanded['v56']['bounded'] != expanded['models'] or expanded['v56']['feasible'] != won:
        raise ValueError('Review new MIPLIB coverage')
    worse = len(results['common']['objective']['worse'])
    bound_only = expanded['models'] - expanded['v56']['feasible']
    peer = results['peer']['optimal']
    same, only_oa, only_peer = peer['both'], len(peer['left_only']), len(peer['right_only'])
    late = d['highs']['trial_status'].get('wall_limit',0)
    review = t('Some results require review.', '部分结果需要复查。') if d['review_required'] else ''
    return f'''<div id="miplib-study">
      <h4>RSI v56 · MIPLIB 2017 · {t(f'All {n} models',f'全量 {n} 题')}</h4>
      <p>{t(f'Both solvers reached optimality on {same} models. OA alone did so on {only_oa}, HiGHS alone on {only_peer}. v56 retained {retained} feasible results from v55 and added {won}.',
            f'双方都达到最优的有 {same} 题，仅 OA 达到最优的有 {only_oa} 题，仅 HiGHS 达到最优的有 {only_peer} 题。v56 保住了 v55 有可行解的 {retained} 题，另有 {won} 题首次交回可行解。')} {review}</p>
      <table id="mip-totals" aria-label="{t('MIPLIB results','MIPLIB 评测结果')}">
        <thead><tr><th scope="col">{t('Models','题数')} / {n}</th><th scope="col">v55</th>
          <th scope="col">v56</th><th scope="col">HiGHS</th></tr></thead>
        <tbody>{''.join(rows)}</tbody>
      </table>
      <p>{t('Both 10 s runs must qualify. The gap uses the weaker bound and worse feasible objective. Optimal and infeasible results both count as finished. OA replayed exact certificates. HiGHS 1.10.0 reported numerical results in the v56 campaign. COPT was untested.',
          '单线程每次限时 10 秒，两次都达标才计入。差距按较弱下界和较差可行目标计算。最优和不可行都算终结。OA 的证书已精确复验，HiGHS 1.10.0 取 v56 同轮的数值报告。COPT 未测。')}</p>
      <p>{t(f'All {won} gains came from newly readable models. Of the {expanded["models"]} new inputs, {bound_only} still have a bound without a feasible point. On {worse} previously readable models the cost rose. Use the filter to inspect them.',
            f'新增的 {won} 题可行解都来自读取范围扩展。新增可读的 {expanded["models"]} 题里，仍有 {bound_only} 题只有下界。在原来能读的题里，{worse} 题的成本上升了。可用下方筛选器逐题查看。')}</p>
      <p>{t(f'HiGHS missed the process deadline on {late} of {2*n} attempts. The selector shows rounded costs or bounds. The CSV retains exact OA values.',
            f'HiGHS 在 {2*n} 次运行中有 {late} 次未按时退出。下方逐题显示的目标值或下界经过舍入，CSV 保留 OA 精确值。')}</p>
      {package_repeat(t)}
      {explorer(t)}
      <div class="downloads">
        <a href="{BASE}miplib-v56.csv" download>{t('All 240 models','全 240 题')} CSV ↓</a>
        <a href="{BASE}miplib-v55.csv" download>{t('Baseline','基线')} CSV ↓</a>
        <a href="{BASE}miplib-v56.json" download>{t('Summary','汇总')} JSON ↓</a>
        <a href="{src}docs/rsi-v56/{t('README.md','README.zh-CN.md')}">{t('Proofs and trial archives','证明与运行记录')} ↗</a>
      </div>
    </div>'''


def render(lang, src):
    t = words(lang)
    protocol = final_catalog.check()
    pilot = json.loads(REPORT.read_bytes())
    lp, limits = protocol['tracks']['lp'], protocol['mps']
    n, repeats, seconds = lp['models'], limits['repeats'], limits['wall_seconds']
    starts = n * repeats * len(limits['engines'])
    if (pilot['protocol'] != protocol['version'] or pilot['models'] != n or pilot['trials'] != starts
            or pilot['meta']['population_sha256'] != lp['population_sha256'] or pilot['review_required']
            or any(pilot['meta'][k] != limits[k] for k in ('repeats', 'wall_seconds', 'threads', 'highs'))):
        raise ValueError('Netlib pilot does not match the final evaluation protocol')
    bars = []
    for key, label, color in [
            ('oa', t('OA · Verified exact optima','OA · 精确最优证明复验通过'), 'oa'),
            ('highs', t('HiGHS · Reported numerical optima','HiGHS · 自报数值最优'), 'peer')]:
        result = pilot['results'][key]
        count = result['optimal']
        if result['models'] != n or not 0 <= count <= n:
            raise ValueError('Incomplete Netlib results for ' + key)
        bars.append(f'''<div class="final-bar {color}"><span>{label}</span><strong>{count}/{n}</strong>
            <span aria-hidden="true"><i style="width:{100*count/n:.3f}%"></i></span></div>''')
    models, suites, tracks = protocol['models'], protocol['suites'], len(protocol['tracks'])
    repo = src + 'docs/benchmarks/final/'
    return f'''<div class="box" id="final-eval" role="region" aria-labelledby="final-title">
      <div class="kicker">{t('RSI final evaluation','RSI 全量终评')} · {protocol['frozen']}</div>
      <h3 id="final-title">{t(f'{tracks} tracks · {suites} suites · {models:,} problems',
                              f'{tracks} 个赛道 · {suites} 组基准 · {models:,} 道题')}</h3>
      <p>{t('Every final report must cover its entire track, including timeouts and unsupported inputs. Results stay separate by suite. There is no overall score.',
            '终评必须跑完整个赛道，超时和不支持的输入也计入分母。各题组分别报告，不合并成总分。')}</p>
      {miplib(t, src)}
      <div class="final-grid">
        <div>
          <h4>{t('v55 · Netlib LP pilot','v55 · Netlib 线性规划全量试跑')}</h4>
          {''.join(bars)}
          <p>{t(f'Both runs must qualify. Each solver ran each problem {repeats} times on one thread with a {seconds} s time limit per run. That gives {starts} cold starts in total.',
                f'两次都达标才计入。每个求解器每题单线程运行 {repeats} 次，每次限时 {seconds} 秒，合计 {starts} 次冷启动。')}</p>
          <p>{t(f'OA used HiGHS to solve the LPs. We verified the exported proofs outside the timed runs. Standalone HiGHS reserved {limits["highs_exit_reserve_seconds"]} s for exit. COPT was untested.',
                f'OA 用 HiGHS 求解线性规划，导出证明后另行精确复验，复验不计时。独立运行的 HiGHS 为退出预留 {limits["highs_exit_reserve_seconds"]} 秒。COPT 未测。')}</p>
          <div class="downloads">
            <a href="{BASE}netlib.csv" download>{t('Per model','逐题')} CSV ↓</a>
            <a href="{BASE}netlib.json" download>{t('Summary','汇总')} JSON ↓</a>
            <a href="{repo}netlib.jsonl.xz">{t('Trial archive','原始记录')} ↗</a>
          </div>
        </div>
        {roster(t,protocol)}
      </div>
      <div class="downloads">
        <a href="{BASE}protocol.json" download>{t('Evaluation protocol','终评规则')} JSON ↓</a>
        <a href="{repo}{t('README.md','README.zh-CN.md')}">{t('Sources and reproduction','题库来源和复现方法')} ↗</a>
      </div>
    </div>'''
