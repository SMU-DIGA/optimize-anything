"""Time to a checked result on the same panels as the homepage scorecard."""
from collections import defaultdict
from fractions import Fraction
from hashlib import sha256
from math import inf, log10

from . import final_standard, scorecard
from rsi.reports import release

SUITES = ('lp', 'mip', 'convex', 'nonconvex')
# Retain previously published evidence paths for links outside the landing page.
ROUTING_FILES = ('instances.csv', 'protocol.json', 'summary.json', 'results.csv', 'run.json',
                 'routes.jsonl.gz', 'checks.json.gz', 'coverage.svg', 'coverage.zh-CN.svg')
ASSETS = (*(key+'.csv' for key in SUITES), 'protocol.json', 'summary.json', 'results.csv', 'mip-diagnostics.csv',
          'mip-relaxations.csv', 'reference-check.json', 'coverage.svg', 'coverage.zh-CN.svg',
          'deadlines.csv', 'deadlines.svg', 'deadlines.zh-CN.svg',
          *('cvrp/'+name for name in ROUTING_FILES), final_standard.FEEDBACK, final_standard.FEEDBACK_V2,
          *final_standard.ASSETS)


BUDGETS = ('0.1', '0.25', '0.5', '1', '2', '5', '10')
PANELS = {'lp': 'Netlib · LP', 'mip': 'MIPLIB · MILP', 'tsp': 'TSPLIB · TSP', 'cvrp': 'CVRPLIB · CVRP'}


def integer_events(result):
    """Replay visible improvements only. The v12 baseline has no internal timestamps."""
    base = result['v12']
    record = base['record']
    cost = Fraction(record['objective']) if 'objective' in record else None
    lower = Fraction(record['lower']) if 'lower' in record else None
    if lower is None and record.get('claim') in ('exact_optimal', 'exact_integer_optimal'):
        lower = cost
    yield base['seconds'], cost, lower
    stages = [key for key in result if key.startswith('v') and key != 'v12']
    for stage in sorted(stages, key=lambda key: int(key[1:])):
        part = result[stage]
        if 'lower' in part:
            lower = Fraction(part['lower'])
            yield part['seconds'], cost, lower
        for event in part.get('events', []):
            cost = Fraction(event['objective'])
            yield event['seconds'], cost, lower


def first_times(family, version, row, reference=None):
    """Seconds from launch. The reference target is distinct from a certified gap."""
    result = row.get('result', row)
    if result['status'] != 'ok':
        return {}
    if family == 'lp':
        # The final stage keeps the earlier proof time when the first method succeeds.
        point = result[version]
        return {'proof': point['seconds']} if point['status'] == 'proved' else {}
    if family == 'mip':
        events = integer_events(result)
    else:
        stages = result['stages']
        events = ((s['seconds'], s['cost'], s['lower'])
                  for s in sorted(stages.values(), key=lambda s: s['seconds']))
    times = {}
    for seconds, cost, lower in events:
        if cost is None:
            continue
        times.setdefault('feasible', seconds)
        if reference is not None and 100 * cost <= 101 * reference:
            times.setdefault('near', seconds)
        if lower is not None:
            if lower > cost:
                raise ValueError('Contradictory bounds in timing archive')
            if 100 * (cost - lower) <= max(1, abs(cost)):
                times.setdefault('certified', seconds)
            if cost == lower:
                times.setdefault('proof', seconds)
    return times


def deadlines(family, panel):
    version = panel['version']
    summary = scorecard.load(f'rsi-{version}/summary.json')
    journal = scorecard.DOCS / f'rsi-{version}/trials.jsonl.gz'
    if sha256(journal.read_bytes()).hexdigest() != summary['archive'][journal.name]:
        raise ValueError(f'{version} trial archive differs from the verified run')
    references = {}
    if family == 'cvrp':
        references = {r['name']: int(r['reference']) for r in scorecard.table(f'rsi-{version}/results.csv')
                      if r['engine'] == version}
    runs = defaultdict(list)
    for row in scorecard.journal(journal):
        name = row['name']
        runs[name].append((row['repeat'], first_times(family, version, row, references.get(name))))
    repeats = [0, 1] if family == 'lp' else [0, 1, 2]
    cells = panel['cells']
    if len(runs) != cells['proof']['total'] or any(
            sorted(i for i, _ in trials) != repeats for trials in runs.values()):
        raise ValueError(f'Incomplete {version} timing panel')

    # Each model must qualify on every run. Published median times cannot answer this.
    metrics = ('proof',) if family == 'lp' else ('proof', 'feasible', 'certified')
    if family == 'cvrp':
        if set(runs) != set(references):
            raise ValueError('CVRPLIB reference and timing panels differ')
        metrics += ('near',)
    counts = {}
    for metric in metrics:
        worst = [max(t.get(metric, inf) for _, t in trials) for trials in runs.values()]
        counts[metric] = {b: sum(s <= float(b) for s in worst) for b in BUDGETS}
    timing_cell = counts['proof']['1'] if family == 'lp' else counts['certified']['10']
    if counts['proof']['10'] != cells['proof']['done'] or timing_cell != cells['time']['done']:
        raise ValueError(f'{version} deadline counts disagree with the scorecard')
    if family != 'lp' and counts['feasible']['10'] != summary['total'][version]['feasible']:
        raise ValueError(f'{version} solution counts disagree with the archive')
    if family == 'cvrp' and counts['near']['10'] != cells['quality']['done']:
        raise ValueError(f'{version} reference matches disagree with the scorecard')
    return counts


def budget_id(budget):
    return 'oa-budget-' + str(int(float(budget) * 1000))


def proof_chart(t, families, data):
    """Use a log time axis and a separate denominator for each family."""
    xs = {b: round(60 + 222 * (1 + log10(float(b))), 2) for b in BUDGETS}
    grid = ''.join(f'<path d="M60 {236-2*p}H504"/><text x="48" y="{241-2*p}">{p}%</text>'
                   for p in range(0, 101, 25))
    ticks = ''.join(f'<text x="{x}" y="263">{b}</text>' for b, x in xs.items())
    guides = ''.join(f'<path class="{budget_id(b)}" d="M{x} 36V236"/>' for b, x in xs.items())
    lines = []
    for family in PANELS:
        n = families[family]['cells']['proof']['total']
        points = [(x, round(236 - 200*data[family]['proof'][b]/n, 2)) for b, x in xs.items()]
        path = ' '.join(f'{x},{y}' for x, y in points)
        dots = ''.join(f'<circle cx="{x}" cy="{y}" r="4.5"/>' for x, y in points)
        lines.append(f'<g class="oa-series-{family}"><polyline points="{path}"/>{dots}</g>')
    title = t('Share proved optimal by each deadline', '各时限内证明最优的题目占比')
    axis = t('Seconds per run · log scale', '单次时限（秒，对数刻度）')
    return f'''<svg class="oa-curve" viewBox="0 0 530 308" role="img" aria-label="{title}">
          <text class="oa-chart-title" x="60" y="17">{title}</text>
          <g text-anchor="end">{grid}</g>
          <g text-anchor="middle">{ticks}<text x="282" y="295">{axis}</text></g>
          <g class="oa-guides">{guides}</g>
          {''.join(lines)}
        </svg>'''


def render(lang, guide, report, families, dashboard):
    def t(en, zh):
        return en if lang == 'en' else zh

    routes = families['combinatorial']
    families = {'lp': families['lp'], 'mip': families['mip'], 'tsp': routes['tsp'], 'cvrp': routes}
    data = {key: deadlines(key, families[key]) for key in PANELS}
    choices = []
    for budget in BUDGETS:
        key = budget_id(budget)
        label = budget + t(' s', ' 秒')
        rows = []
        for family in PANELS:
            stats, panel = data[family], families[family]
            proof, total = stats['proof'][budget], panel['cells']['proof']['total']
            detail = t('Only proof times recorded', '仅记录最优证明时间')
            if family != 'lp':
                feasible, certified = stats['feasible'][budget], stats['certified'][budget]
                detail = t(f'{feasible} feasible · {certified} certified within 1%',
                           f'{feasible} 题有解 · {certified} 题可证明差距 ≤ 1%')
            if family == 'cvrp':
                near = stats['near'][budget]
                detail += t(f'<br>{near} within 1% of reference', f'<br>{near} 题距参考值 ≤ 1%')
            rows.append(f'''<div class="oa-series-{family}"><span>{PANELS[family]} · {panel['version']}</span>
              <b>{proof} / {total}</b><small>{detail}</small></div>''')
        choices.append(f'''<input id="{key}" type="radio" name="deadline" value="{budget}" aria-describedby="{key}-counts"{" checked" if budget == "1" else ""}>
            <label for="{key}">{label}</label>
            <div class="oa-counts" data-budget="{budget}" id="{key}-counts">{''.join(rows)}</div>''')
    links = ' · '.join(f'<a href="{report}#round-{v[1:]}">{v}</a>'
                       for v in (families[key]['version'] for key in PANELS))
    chart = '../benchmarks/deadlines' + t('', '.zh-CN') + '.svg'
    lp, mip, tsp = (data[k]['proof'] for k in ('lp', 'mip', 'tsp'))
    solutions = data['mip']['feasible']
    routing = data['cvrp']['near']
    cli = release.study()
    linear, standard = cli['stages']['25'], cli['stages']['37']
    hybrid = cli['comparison']['hybrid']
    extra, extra_hybrid = cli['stages']['38'], cli['comparison']['expanded_hybrid']
    full = dashboard['comparisons']['highs']
    timed = full['metrics']
    trial = release.challenge()
    current, peer, known = trial['v39'], trial['highs'], trial['known']
    apps = release.support()
    candidate, rival, size = apps['v40'], apps['highs'], apps['models']
    measured = release.miplib('v56-package', 'v57')
    old, new, peer57 = (measured[k] for k in ('v56-package','v57','highs'))
    n = measured['models']
    batch = release.batch_core()
    before, after, rival55 = (batch[k]['median_ms']/1000 for k in ('v54','v55','highs'))
    core = release.binary_core()
    light, heavy = (core['by_group'][g] for g in ('m5','m10'))
    adaptive = release.adaptive()
    base, opt, peer53 = (adaptive[k] for k in ('v43','v53','highs'))
    paired = adaptive['paired_timing']['v43']
    tree = release.tree()
    ta, tb, th = (tree[k]['median_ms']/1000 for k in ('v42', 'v43', 'highs'))
    cover = release.cover()
    a, b, h = (cover[k]['median_ms']/1000 for k in ('v41', 'v42', 'highs'))
    joint = release.recourse()
    base_time, joint_time, peer_time = (joint[k]['median_ms']/1000 for k in ('v40', 'v41', 'highs'))
    return f'''<div class="progress-story oa-benchmarks">
    <section id="benchmarks" aria-labelledby="benchmarks-title">
      <span class="oa-index">{t('03 / Time', '03 / 时间')}</span>
      <h2 id="benchmarks-title">{t('How many problems can we prove optimal in time?', '限时内能证明多少题最优？')}</h2>
      {final_standard.headline(t)}
      <h3>RSI v57 · MIPLIB 2017 · {t(f'All {n} models', f'全量 {n} 题')} · 2 × 10 s</h3>
      <p>{t(f'The default CLI proved <b>{new["optimal"]}/{n}</b> optima and found feasible solutions on <b>{new["feasible"]}/{n}</b> models. The packaged v56 rerun reached {old["optimal"]} and {old["feasible"]} respectively. Standalone HiGHS reported {peer57["optimal"]} numerical optima and {peer57["feasible"]} feasible solutions alongside v57. Both single-threaded runs must qualify.',
            f'默认 CLI 单线程运行两次，均证明最优的有 <b>{new["optimal"]}/{n}</b> 题，均找到可行解的有 <b>{new["feasible"]}/{n}</b> 题。v56 打包版复测分别为 {old["optimal"]} 和 {old["feasible"]} 题。与 v57 同轮独立运行的 HiGHS 报告数值最优 {peer57["optimal"]} 题，有可行解 {peer57["feasible"]} 题。')}
        <a href="#miplib-study">{t('Compare each model', '逐题比较')} →</a></p>
      <p>{t('v57 looks for groups of binary choices where exactly one must be selected. It tries to satisfy those groups together, fills in the remaining variables and checks every original constraint.',
            'v57 找出要求“每组恰选一项”的二元变量，尝试同时满足各组要求，再补全其余变量，逐条核对原模型的全部约束。')}
        <a href="{report}#round-57">{t('Method and proof scope', '算法与证明范围')} →</a></p>
      {final_standard.development_note(t, guide.rsplit('/', 1)[0] + '/feedback/')}
      {final_standard.development_sizes(t)}
      {final_standard.notice(lang)}
      <h3>RSI v55 · {t('12 new ten-resource knapsacks','12 道新增十资源背包题')} · 2 × 10 s</h3>
      <p>{t(f'Median time fell from {before:.2f} s to <b>{after:.2f} s</b> with <code>--adaptive</code>. The CLI proved {batch["v55"]["optimal"]}/12 optimal, up from {batch["v54"]["optimal"]}/12 at the same profits. HiGHS reported {batch["highs"]["optimal"]}/12 numerical optima in a median {rival55:.2f} s. Timings came from separate sessions.',
           f'开启 <code>--adaptive</code> 后，中位耗时从 {before:.2f} 秒降至 <b>{after:.2f} 秒</b>。方案收益相同，证明最优从 {batch["v54"]["optimal"]}/12 增至 {batch["v55"]["optimal"]}/12。HiGHS 报告数值最优 {batch["highs"]["optimal"]}/12，中位耗时 {rival55:.2f} 秒。各版本分批计时。')}
        <a href="#batch-study">{t('See all 12 gaps','查看 12 道题的差距')} →</a></p>
      <h3>RSI v54 · {t('12 new multidimensional knapsacks', '12 道新增多维背包题')} · 2 × 10 s</h3>
      <p>{t(f'With five resources, median time fell from {light["v53"]["median_ms"]/1000:.2f} s to <b>{light["v54"]["median_ms"]/1000:.2f} s</b>. With ten it rose from {heavy["v53"]["median_ms"]/1000:.2f} s to <b>{heavy["v54"]["median_ms"]/1000:.2f} s</b>. v54 proved {core["v54"]["optimal"]}/12 optimal and HiGHS reported {core["highs"]["optimal"]}/12 numerical optima. Each CLI used <code>--adaptive</code>. Timings came from separate sessions.',
          f'5 种资源的题，耗时中位数从 {light["v53"]["median_ms"]/1000:.2f} 秒降到 <b>{light["v54"]["median_ms"]/1000:.2f} 秒</b>。10 种资源的题从 {heavy["v53"]["median_ms"]/1000:.2f} 秒升到 <b>{heavy["v54"]["median_ms"]/1000:.2f} 秒</b>。v54 证明 {core["v54"]["optimal"]}/12 道最优，HiGHS 报告数值最优 {core["highs"]["optimal"]}/12。两版 CLI 都启用 <code>--adaptive</code>，分批计时。')}
        <a href="#core-study">{t('Compare the two groups','对照两组差距')} →</a></p>
      <h3>RSI v53 · {t('25 new OR-Library models', '25 道新增 OR-Library 公开题')} · 2 × 10 s</h3>
      <p>{t(f'v43 and v53 both proved <b>{opt["optimal"]}/25</b> optimal. HiGHS reported <b>{peer53["optimal"]}/25</b> numerical optima. Median times were {base["median_ms"]/1000:.2f} s, {opt["median_ms"]/1000:.2f} s and {peer53["median_ms"]/1000:.2f} s respectively. Comparing the same models, v53 beat v43 on time in {paired["faster"]}/25 cases. Its median time ratio was {paired["median_ratio"]:.2f}×. Timings come from separate sessions.',
          f'v43 和 v53 均精确证明 <b>{opt["optimal"]}/25</b> 道最优，HiGHS 报告数值最优 <b>{peer53["optimal"]}/25</b>。三者耗时中位数依次为 {base["median_ms"]/1000:.2f} 秒、{opt["median_ms"]/1000:.2f} 秒、{peer53["median_ms"]/1000:.2f} 秒。逐题对照，v53 仅在 {paired["faster"]}/25 题上快于 v43，两者耗时比的中位数为 {paired["median_ratio"]:.2f} 倍。分批计时仅供参考。')}
        <a href="#adaptive-study">{t('Where the gaps remain','查看差距集中在哪些题')} →</a></p>
      <h3>RSI v43 · {t('16 public models from OR-Library', '16 道 OR-Library 公开题')} · 2 × 10 s</h3>
      <p>{t(f'Exact optimality proofs rose from <b>{tree["v42"]["optimal"]}/16</b> to <b>{tree["v43"]["optimal"]}/16</b>. HiGHS reported {tree["highs"]["optimal"]}/16 numerical optima. Median cold-start times in separate sessions were {ta:.2f} s for v42, {tb:.2f} s for v43 and {th:.2f} s for HiGHS.',
            f'精确证明最优的题数从 <b>{tree["v42"]["optimal"]}/16</b> 升至 <b>{tree["v43"]["optimal"]}/16</b>，HiGHS 报告数值最优 {tree["highs"]["optimal"]}/16。分批冷启动中位用时为 v42 {ta:.2f} 秒、v43 {tb:.2f} 秒、HiGHS {th:.2f} 秒。')}
        <a href="#tree-study">{t('Compare three applications','对照三类公开题')} →</a></p>
      <h3>RSI v42 · {t('Lower bounds on 20 new problems', '20 道新题的下界')} · 2 × 10 s</h3>
      <p>{t(f'Cold-start medians were {a:.2f} s for v41, {b:.2f} s for v42 and {h:.2f} s for HiGHS in separate sessions. The number of models with a gap at most 1% rose from <b>{cover["v41"]["tight"]}/20</b> to <b>{cover["v42"]["tight"]}/20</b>. HiGHS reported {cover["highs"]["tight"]}/20.',
            f'分批冷启动中位用时为 v41 {a:.2f} 秒、v42 {b:.2f} 秒、HiGHS {h:.2f} 秒。可证明差距不超过 1% 的题数从 <b>{cover["v41"]["tight"]}/20</b> 升至 <b>{cover["v42"]["tight"]}/20</b>，HiGHS 报告 {cover["highs"]["tight"]}/20。')}
        <a href="#cover-study">{t('Compare four applications', '对照四类应用')} →</a></p>
      <h3>RSI v41 · {t('20 new applications', '20 道新应用题')} · 2 × 10 s</h3>
      <p>{t(f'Median times across separate sessions were {base_time:.2f} s for v40, {joint_time:.2f} s for v41 and {peer_time:.2f} s for HiGHS. Both CLI versions always delivered a plan and proved <b>0/20</b> optimal. HiGHS reported <b>20/20</b> optimal. The extra search is optional with <code>--joint</code>.',
            f'分批冷启动中位用时为 v40 {base_time:.2f} 秒、v41 {joint_time:.2f} 秒、HiGHS {peer_time:.2f} 秒。两版 CLI 都交付了全部方案，证明最优均为 <b>0/20</b>。HiGHS 报告最优 <b>20/20</b>。额外搜索需指定 <code>--joint</code>。')}
        <a href="#joint-study">{t('Compare costs and guarantees', '对照成本与证明差距')} →</a></p>
      <h3>RSI v40 · {t('Synthetic applications', '合成应用题')} · 2 × 10 s</h3>
      <p>{t(f'The default CLI delivered feasible plans twice on <b>{candidate["point"]}/{size}</b> and proved optimality twice on <b>{candidate["optimal"]}/{size}</b>. HiGHS reported {rival["point"]}/{size} and {rival["optimal"]}/{size}. Median times were {candidate["median_ms"]/1000:.2f} s and {rival["median_ms"]/1000:.2f} s across separate sessions. A solver can return early with an open gap.',
            f'默认 CLI 两次都能给出可行方案的有 <b>{candidate["point"]}/{size}</b>，两次都能证明最优的有 <b>{candidate["optimal"]}/{size}</b>。HiGHS 分别报告 {rival["point"]}/{size} 和 {rival["optimal"]}/{size}。两批运行的中位用时分别为 {candidate["median_ms"]/1000:.2f} 秒和 {rival["median_ms"]/1000:.2f} 秒，提前返回时可能仍未证明最优。')}
        <a href="#equality-study">{t('Compare quality and costs', '查看质量与成本差距')} →</a></p>
      <h3>RSI v39 · {t('10 seconds on each held-out MILP', '混合整数留出题，每次 10 秒')}</h3>
      <p>{t(f'Across {trial["models"]} models, the default CLI reached {current["closed"]} undisputed optimal or infeasible conclusions in every repeat. HiGHS reported {peer["closed"]}. On the {known} with published optima, the CLI returned solutions within 1% on <b>{current["quality"]}/{known}</b>, against <b>{peer["quality"]}/{known}</b> for HiGHS. One reference conflict limits these figures to diagnostics.',
            f'{trial["models"]} 道新题中，三次都能判定最优或不可行且与参考结论一致的，默认 CLI 有 {current["closed"]} 题，HiGHS 报告 {peer["closed"]} 题。在 {known} 道有公开参考最优值的题中，三次都能交付距参考值 1% 以内解的，默认 CLI 有 <b>{current["quality"]}/{known}</b>，HiGHS 有 <b>{peer["quality"]}/{known}</b>。一题存在参考冲突，本轮仅作诊断。')}
        <a href="#highs-challenge">{t('See the new models', '查看新题对照')} →</a></p>
      <h3>{dashboard['date']} · {t('Default Release CLI · cold starts', 'Release 命令行默认模式 · 冷启动实测')} · {t('v38 regression panel', 'v38 回归题')}</h3>
      <p>{t(f'Across {full["lp"]} LPs, {timed["lp_fast"]["oa"]} returned a verified optimum within one second and {timed["lp_opt"]["oa"]} within ten. In ten seconds the CLI proved {full["oa"]["optimal"]} of {full["mip"]} MILPs optimal and {full["oa"]["infeasible"]} infeasible. Every repeat must qualify.',
            f'{full["lp"]} 道线性规划题中，1 秒内返回已核验最优解的有 {timed["lp_fast"]["oa"]} 道，10 秒内有 {timed["lp_opt"]["oa"]} 道。{full["mip"]} 道混合整数题中，10 秒内证明 {full["oa"]["optimal"]} 道最优、{full["oa"]["infeasible"]} 道不可行。每题所有重复都须达标。')}
        <a href="#gap">{t('Compare COPT and HiGHS', '查看 COPT 与 HiGHS 同题对照')} →</a></p>
      <h3>{t('Earlier release experiments · 10 seconds per MPS model', '早期发布版实验 · MPS 每题 10 秒')}</h3>
      <p>{t(f'On models COPT ran, <b>v25 proved {linear["optimal"]}/93 LPs optimal</b>. On 38 MILPs, <b>v37 proved {standard["optimal"]} optimal and {standard["infeasible"]} infeasible</b> by default. It found {standard["feasible"]}/38 feasible solutions, with {standard["near"]}/36 within 1% of the reference.',
            f'在 COPT 实际运行的题中，<b>v25 证明了 {linear["optimal"]}/93 道线性规划题最优</b>。38 道混合整数规划题中，<b>v37 默认模式证明 {standard["optimal"]} 题最优、{standard["infeasible"]} 题不可行</b>。共有 {standard["feasible"]}/38 题找到可行解，{standard["near"]}/36 题距参考值不超过 1%。')}</p>
      <p>{t(f'In a separate run on the same MILPs, <code>--hybrid</code> found {hybrid["feasible"]}/38 feasible solutions, {hybrid["near"]}/36 within 1% of reference costs, {hybrid["optimal"]} verified optima and {hybrid["infeasible"]} proofs of infeasibility.',
            f'在同一组题上单独复测 <code>--hybrid</code>，有 {hybrid["feasible"]}/38 题找到可行解，{hybrid["near"]}/36 题距参考值不超过 1%，证明 {hybrid["optimal"]} 题最优、{hybrid["infeasible"]} 题不可行。')}</p>
      <p>{t(f'<b>v38 tested 31 additional MILPs separately.</b> Default search established {extra["bounded"]} finite lower bounds and found {extra["feasible"]} feasible points. Hybrid search found {extra_hybrid["feasible"]} feasible points.',
            f'<b>v38 另测了 31 道新增的混合整数规划题。</b>默认模式得到 {extra["bounded"]} 个有限下界和 {extra["feasible"]} 个可行解，混合模式得到 {extra_hybrid["feasible"]} 个可行解。')}
        <a href="#mps-expanded">{t('Additional results', '查看新增题成绩')} →</a></p>
      <p class="oa-foot">{t('Each run includes cold startup, reading the file, search, checking and export. Both LP runs or all three MILP runs must qualify. Only the 10-second results are shown for this regression set.',
           '每次从冷启动计时，含读取文件、搜索、核验和导出。线性规划两次、混合整数规划三次均达标才计数。这组回归题只展示 10 秒结果。')}
        <a href="#mps-comparison">{t('Compare the same models', '查看同题对照')} →</a></p>
      <h3>{t('Earlier timing curves · v16, v19, v21 and v23', '早期实验的时限曲线 · v16、v19、v21、v23')}</h3>
      <p>{t(f'Extending the deadline from 1 to 10 seconds adds {lp["10"]-lp["1"]} proofs for linear programs and {tsp["10"]-tsp["1"]} for traveling salesman problems. For mixed-integer programs, the number with solutions rises from {solutions["1"]} to {solutions["10"]}, with {mip["10"]} proofs at 10 seconds.',
            f'把时限从 1 秒延长到 10 秒，线性规划多证明了 {lp["10"]-lp["1"]} 题最优，旅行商多证明了 {tsp["10"]-tsp["1"]} 题。混合整数规划中，有可行解的题目从 {solutions["1"]} 道增至 {solutions["10"]} 道，10 秒内证明最优的有 {mip["10"]} 道。')}
        {t(f'For vehicle routing, {routing["1"]} of {routes["measured"]} solutions were within 1% of the reference in one second and {routing["10"]} in ten seconds.',
           f'{routes["measured"]} 道车辆路径题中，1 秒内有 {routing["1"]} 题距参考值不超过 1%，10 秒内有 {routing["10"]} 题。')}</p>
      <div id="deadlines" class="oa-deadlines">
        <div>
          <h3>{t('Proved optimal by the deadline', '按时证明最优的题数')}</h3>
          <div class="oa-budgets" role="group" aria-label="{t('Time per run', '单次求解时限')}">{''.join(choices)}</div>
        </div>
        {proof_chart(t, families, data)}
      </div>
      <p class="oa-foot">{t('These are checkpoints from 10-second runs. Every run must meet the cutoff, twice for LPs and three times for the other problems. Vehicle routing uses three seeds. Times include startup and internal checks. External replay is separate. A certified 1% gap uses the solver’s own lower bound. Reference distances measure route quality only.',
          '七档时限取自 10 秒实验的记录。线性规划每题跑两次，其余每题三次，车辆路径使用三个种子。每次都按时达标才计数。计时含启动和内部核验，外部复验另计。可证明差距由求解器自己的下界计算，参考距离只用于评价路线质量。')}</p>
      <p class="oa-foot">{t('Round reports', '逐轮报告')} · {links} ·
        <a href="{chart}">{t('Historical v6 vs v9 curve', 'v6 与 v9 历史曲线')}</a> ·
        <a href="{guide}">{t('Original benchmarks', '早期基准实验')} ↗</a></p>
    </section>
  </div>'''
