"""Full-track RSI standard and its Netlib pilot, shared by both public dashboards."""
import json

from .gap_chart import words
if __package__.startswith('tools.'):
    from ..benchmarks import final_catalog
else:
    from benchmarks import final_catalog

ASSETS = tuple('final/' + name for name in (
    *(k + '.csv' for k in final_catalog.PINS), 'protocol.json', 'netlib.csv', 'netlib.json'))
BASE = '../benchmarks/final/'  # Both project and comparison pages live one level below docs.
REPORT = final_catalog.PUBLIC / 'netlib.json'


def notice(lang):
    t = words(lang)
    return f'''<p class="final-notice">
      <a href="#final-eval">{t('New RSI rule · See the complete tracks and Netlib pilot',
                              'RSI 终评新规 · 查看全量题库和 Netlib 试跑结果')} ↓</a>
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
            state = f'<b>{t("Pilot","试跑")}</b>' if key == 'lp' else t('Untested','未测')
            rows.append(f'''<tr>{cells}<th scope="row">{labels[key]}</th>
              <td>{count:,}</td><td>{state}</td></tr>''')
            cells = ''
        bodies.append('<tbody>' + ''.join(rows) + '</tbody>')
    return f'''<table aria-label="{t('Full evaluation by track','各赛道全量终评进度')}">
          <thead><tr><th scope="col">{t('Rosters (CSV)','题单 CSV')}</th><th scope="col">{t('Track','赛道')}</th>
            <th scope="col">{t('Cases','题数')}</th><th scope="col">{t('Full run','全量测试')}</th></tr></thead>
          {''.join(bodies)}</table>'''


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
      <div class="final-grid">
        <div>
          <h4>{t('Netlib · Full LP pilot','Netlib · 线性规划全量试跑')}</h4>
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
