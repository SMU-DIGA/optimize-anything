"""Generate the bilingual comparison and the inline homepage dashboard from the same measurements."""
from collections import Counter
import csv
from fractions import Fraction
from html import escape
import json
from statistics import median

from . import final_standard, gap_chart, gap_families, gap_features, gap_scores

DATA = gap_scores.DATA
SITE = 'https://smu-diga.github.io/optimize-anything/'
REPO = 'https://github.com/SMU-DIGA/optimize-anything/'
SRC = REPO + 'blob/main/'
PAGES = {'en': 'index.html', 'zh': 'index.zh-CN.html'}
CHARTS = {'en': 'copt.svg', 'zh': 'copt.zh-CN.svg'}
ASSETS = [*PAGES.values(), *CHARTS.values(), 'summary.json', 'models.csv', 'dashboard.css', 'dashboard.js']


def findings(lang, data):
    t = gap_chart.words(lang)
    copt = data['comparisons']['copt']
    lp, mip = copt['metrics']['lp_opt'], copt['metrics']['quality']
    large = data['scale']['expanded']
    return t(f'On the {lp["total"]} LPs COPT could run, OA proved {lp["oa"]} optimal and COPT reported {lp["peer"]}. '
             f'On the {mip["total"]} shared MILPs with known optima, OA reached the 1% target on {mip["oa"]} '
             f'and COPT on {mip["peer"]}. Only {mip["both"]} overlapped. '
             f'On {large["known"]} larger MILPs outside the license, OA met that target on '
             f'<strong>{large["oa"]["quality"]}/{large["known"]}</strong> and HiGHS on {large["highs"]["quality"]}/{large["known"]}.',
             f'同测 {lp["total"]} 道线性规划题，OA 证明 {lp["oa"]} 道最优，COPT 报告 {lp["peer"]} 道最优。'
             f'同测的 {mip["total"]} 道已知最优值的混合整数题中，达到 1% 目标的有 OA {mip["oa"]} 道、'
             f'COPT {mip["peer"]} 道，重合 {mip["both"]} 道。'
             f'换到 COPT 许可外的 {large["known"]} 道已知最优值的大题，'
             f'<strong>OA 达标 {large["oa"]["quality"]} 道，HiGHS 达标 {large["highs"]["quality"]} 道</strong>。')


def batch_study(lang):
    """One column per model. The complete summary stays visible without JS."""
    t = gap_chart.words(lang)
    folder = DATA.parent / 'rsi-v55'
    d = json.loads((folder/'external.json').read_bytes())
    reserve = json.loads((folder/'reserve.json').read_bytes())['highs_full']
    stress = json.loads((folder/'stress.json').read_bytes())
    engines = ('v54','v55','highs')
    labels = ('v54','v55','HiGHS')
    summary = []
    for field, title, fmt in [
            ('optimal', t('Optimal','最优'), lambda x: f'{x}/12'),
            ('tight', t('Gap ≤ 1%','差距 ≤ 1%'), lambda x: f'{x}/12'),
            ('mean_gap_pct', t('Mean gap','平均差距'), lambda x: f'{x:.3f}%'),
            ('worst_gap_pct', t('Largest gap','最大差距'), lambda x: f'{x:.3f}%'),
            ('median_ms', t('Median time','中位耗时'), lambda x: f'{x/1000:.2f} s')]:
        values = ''.join(f'<td>{fmt(d[k][field])}</td>' for k in engines)
        summary.append(f'<tr><th scope="row">{title}</th>{values}</tr>')
    with (folder/'external.csv').open(newline='') as stream:
        rows = list(csv.DictReader(stream))
    buttons = []
    chosen = max(rows, key=lambda r: Fraction(r['v54_gap_pct']))
    for row in rows:
        name = escape(row['name'])
        values = [float(Fraction(row[k+'_gap_pct'])) for k in engines]
        if max(values) > 2 or min(values) < 0:
            raise ValueError('Review axis range in v55 plot')
        detail = name + '  ·  ' + '  ·  '.join(f'{label} {gap:.3f}%' for label,gap in zip(labels,values))
        if row is chosen:
            initial = detail
        bars = ''.join(f'<i class="{engine}" style="height:{50*v:.4f}%"></i>'
                       for engine,v in zip(engines,values))
        buttons.append(f'''<button type="button" aria-pressed="{str(row is chosen).lower()}"
            aria-label="{detail}" aria-controls="batch-detail"><span aria-hidden="true">{bars}</span>
            {name.split('-')[-1]}</button>''')
    cost = d['highs_cost']
    return f'''<div class="box" id="batch-study">
      <div class="kicker">{t('Development sample','开发样本')} · RSI v55 · OR-Library · {t('100 binary choices and 10 resources','100 个二元变量，10 种资源')} · 2 × 10 s</div>
      <h3>{t('Proved optimal on all 12 new knapsacks','12 道新背包题全部证明最优')}</h3>
      <div class="cover-grid">
        <div class="batch-chart">
          <div class="batch-key">{t('Gap by model · 0–2%','逐题差距 · 0–2%')}
            <b class="v54">v54</b><b class="v55">v55</b><b class="highs">HiGHS</b></div>
          <div class="batch-bars" role="group" aria-label="{t('Select a model to see exact gap values','选择题号查看具体差距')}">{''.join(buttons)}</div>
          <div class="batch-groups">{''.join(f'<span>{t("Capacity","容量")} {v}%</span>' for v in (25,50,75))}</div>
          <output id="batch-detail" aria-live="polite">{initial}</output>
        </div>
        <table aria-label="{t('Both runs count on each of 12 models','12 道题均要求两次运行都达标')}">
          <thead><tr><th scope="col">{t('Metric','指标')}</th><th scope="col">v54</th>
            <th scope="col">v55</th><th scope="col">HiGHS</th></tr></thead>
          <tbody>{''.join(summary)}</tbody>
        </table>
      </div>
      <p><b>{t(f'Profit vs HiGHS · {cost["win"]} wins, {cost["tie"]} ties, {cost["loss"]} losses.',
                f'方案收益对比 HiGHS，{cost["win"]} 胜、{cost["tie"]} 平、{cost["loss"]} 负。')}</b> {t(
          'v54 and v55 earned the same profit on every model. v55 ruled out every better plan by checking whole groups of assignments. On mknapcb4-10 this lowered the profit ceiling from 22,887 to the achieved 22,702.',
          '两版 CLI 的收益逐题相同。v55 通过分组剪枝，证明没有更好的方案。以 mknapcb4-10 为例，可证收益上限从 22,887 降到了实际收益 22,702。')}</p>
      <p>{t('Select a model number for its gap. Both CLI versions used <code>--adaptive</code> and exact verification. HiGHS reported numerical results. Each gap uses the weaker endpoints over two runs. The six development models are scored separately. The default remains v43.',
            '选择题号可看具体差距。两版 CLI 均启用 <code>--adaptive</code> 并精确复验，HiGHS 按数值容差报告。每题取两次运行中较低的收益和较高的上限计算差距。6 道开发题单独计分。默认保留 v43。')}</p>
      <p><b>{t('Where the result stops','适用范围')}</b> · {t(
          f'With ten full seconds inside HiGHS, its numerical optima rose to {reserve["optimal"]}/12. At 250 items the CLI falls back to v54. All three solvers closed 0/{stress["models"]} models. v55 returned plans on {stress["v55"]["point"]}/6 and HiGHS on {stress["highs"]["point"]}/6.',
          f'给 HiGHS 完整的 10 秒内部求解时间，数值最优增至 {reserve["optimal"]}/12。另测 250 个变量时，CLI 退回 v54 算法，三者最优均为 0/{stress["models"]}。v55 稳定给出方案 {stress["v55"]["point"]}/6，HiGHS 为 {stress["highs"]["point"]}/6。')}</p>
      <p><a href="../rsi-v55/external.csv">{t('All 12 models','12 道逐题结果')} ↓</a> ·
         <a href="../rsi-v55/reserve.csv">{t('Timing check','时限复测')} ↓</a> ·
         <a href="../rsi-v55/stress.csv">{t('250 items','250 变量对照')} ↓</a> ·
         <a href="../rsi-v55/ablation-counts.csv">{t('Pruning counts','剪枝计数')} ↓</a> ·
         <a href="{SRC}docs/rsi-v55/{t('README.md','README.zh-CN.md')}">{t('Algorithm and evidence','算法与证据')} ↗</a></p>
    </div>'''


def core_study(lang):
    """Show absolute gaps on one scale. Both groups are the same family."""
    t = gap_chart.words(lang)
    folder = DATA.parent / 'rsi-v54'
    d = json.loads((folder/'external.json').read_bytes())
    new,peer = (d[e] for e in ('v54','highs'))
    extra = json.loads((folder/'reserve.json').read_bytes())['highs_full']
    labels = [('v53','v53'),('v54','v54'),('highs','HiGHS')]
    groups = []
    for key, name in [('m5',t('5 resources','5 种资源')),('m10',t('10 resources','10 种资源'))]:
        g = d['by_group'][key]
        bars = []
        for engine,label in labels:
            pct = g[engine]['mean_gap_pct']
            if not 0 <= pct <= 1:
                raise ValueError('Check the displayed gap range')
            bars.append(f'''<div class="gap-line {engine}"><span>{label}</span>
              <span aria-hidden="true"><i style="width:{pct*100:.3f}%"></i></span>
              <b>{pct:.3f}%</b></div>''')
        groups.append(f'''<div><b>{name}</b> · v54 {t('optimal','最优')} {g['v54']['optimal']}/6
          {''.join(bars)}</div>''')
    body = []
    for key,title in [('reached_reference',t('At reference','达到参考值')),('tight',t('Gap ≤ 1%','差距 ≤ 1%')),
                      ('optimal',t('Optimal','最优')),('mean_gap_pct',t('Mean gap','平均差距')),
                      ('median_ms',t('Median time','耗时中位数'))]:
        values = []
        for engine,_ in labels:
            v = d[engine][key]
            display = f'{v/1000:.2f} s' if key == 'median_ms' else f'{v:.3f}%' if key == 'mean_gap_pct' else f'{v}/12'
            values.append(f'<td>{display}</td>')
        body.append(f'<tr><th scope="row">{title}</th>{"".join(values)}</tr>')
    with (folder/'external.csv').open(newline='') as stream:
        worst = max(csv.DictReader(stream), key=lambda r: float(Fraction(r['v54_gap_pct'])))
    name = escape(worst['name'])
    plan, ceiling = (-int(worst['v54_'+k]) for k in ('upper','lower'))
    cost = d['highs_cost']
    return f'''<div class="box" id="core-study">
      <div class="kicker">RSI v54 · OR-Library · {t('12 new multidimensional knapsacks','12 道新增多维背包题')} · 2 × 10 s</div>
      <h3>{t('Optimal results','最优题数')} &nbsp; <span><strong>v54 {new['optimal']}/12</strong> · HiGHS {peer['optimal']}/12</span></h3>
      <div class="cover-grid">
        <div class="core-bars">
          <small>{t('Mean gap · shorter is better · scale 0–1%', '平均差距 · 越短越好 · 刻度 0–1%')}</small>
          {''.join(groups)}
        </div>
        <table aria-label="{t('Two successful runs required per model','达标题数要求两次运行均成功')}">
          <thead><tr><th scope="col">{t('Metric','指标')}</th><th scope="col">v53</th>
            <th scope="col">v54</th><th scope="col">HiGHS</th></tr></thead>
          <tbody>{''.join(body)}</tbody>
        </table>
      </div>
      <p><b>{t(f'Profit against HiGHS · {cost["win"]} wins, {cost["tie"]} ties, {cost["loss"]} losses.',
                f'方案收益对比 HiGHS，{cost["win"]} 胜、{cost["tie"]} 平、{cost["loss"]} 负。')}</b> {t(
          f'v54 tightened all {d["v53_bound"]["win"]} profit ceilings over v53. Both CLI versions used <code>--adaptive</code> and verified exact certificates. HiGHS reported numerical results. Published reference profits are feasible plans.',
          f'v54 比 v53 收紧了全部 {d["v53_bound"]["win"]} 道题的收益上界。两版 CLI 均使用 <code>--adaptive</code> 并精确复验证书，HiGHS 按数值容差报告。公开参考值来自可行方案。')}</p>
      <p><b>{t('Ten resources · no optimum proved.', '10 种资源的 6 题均未证明最优。')}</b> {t(
          f'The largest v54 gap is on {name}. Profit is {plan:,} with a verified ceiling of {ceiling:,}, leaving {ceiling-plan} units. Every model here has 100 binary variables. This result covers one family. The default remains v43.',
          f'v54 差距最大的是 {name}，收益 {plan:,}，可证上限 {ceiling:,}，仍差 {ceiling-plan}。本组只测一种题型，每题 100 个二元变量。默认保留 v43。')}</p>
      <p>{t(f'Giving HiGHS 10 full seconds of internal solve time in a separate check left the count at {extra["optimal"]}/12 and reduced its mean gap to {extra["mean_gap_pct"]:.3f}%.',
            f'另给 HiGHS 整整 10 秒内部求解时间，数值最优仍为 {extra["optimal"]}/12，平均差距缩至 {extra["mean_gap_pct"]:.3f}%。')}
        <a href="{SRC}docs/rsi-v54/{t('reserve.md','reserve.zh-CN.md')}">{t('Timing check','时限复测')} ↗</a></p>
      <p><a href="../rsi-v54/external.csv">{t('All 12 comparisons','12 道逐题结果')} ↓</a> ·
        <a href="../rsi-v54/ablation.csv">{t('Six development cases','6 道开发题')} ↓</a> ·
        <a href="{SRC}docs/rsi-v54/{t('README.md','README.zh-CN.md')}">{t('Algorithm and evidence','算法与证据')} ↗</a></p>
    </div>'''


def adaptive_study(lang):
    """Keep the new transfer set and the historical package checks separate."""
    t = gap_chart.words(lang)
    folder = DATA.parent / 'rsi-v53'
    d = json.loads((folder / 'external.json').read_bytes())
    mip = json.loads((folder / 'package.json').read_bytes())['by_panel']['miplib']
    with (folder / 'external.csv').open(newline='') as stream:
        records = list(csv.DictReader(stream))
    n = d['models']
    if (d['accepted'] or d['baseline_open_groups'] != ['mknap'] or
            any(r['v53_optimal'] > r['highs_optimal'] for r in records) or mip['v53']['optimal']):
        raise ValueError('Review the v53 comparison and recommendation')
    groups = []
    for key, label in [('cap', t('Warehouse location', '仓库选址')),
                       ('gap', t('Generalized assignment', '广义指派')),
                       ('scp', t('Set covering', '集合覆盖')),
                       ('mknap', t('Multidimensional knapsack', '多维背包'))]:
        g = d['by_group'][key]
        marks = []
        for r in records:
            if r['group'] == key:
                state = 'both' if int(r['v53_optimal']) else 'peer' if int(r['highs_optimal']) else 'open'
                marks.append(f'<i class="{state}" title="{escape(r["name"])}"></i>')
        groups.append(f'''<div><span>{label}</span>
          <b><strong>{g["v53"]["optimal"]}</strong> / {g["highs"]["optimal"]} / {g["models"]}</b>
          <span class="marks" aria-hidden="true">{''.join(marks)}</span></div>''')
    rows = []
    for key,label in [('point',t('Plan','有方案')), ('tight',t('Gap ≤ 1%', '差距 ≤ 1%')),
                      ('optimal',t('Optimal','最优')), ('mean_gap_pct',t('Mean gap','平均差距')),
                      ('median_ms',t('Median time','耗时中位数'))]:
        values = []
        for engine in ('v43','v53','highs'):
            v = d[engine][key]
            item = f'{v/1000:.2f} s' if key == 'median_ms' else f'{v:.3f}%' if key == 'mean_gap_pct' else f'{v}/{n}'
            values.append(f'<td>{item}</td>')
        rows.append(f'<tr><th scope="row">{label}</th>{"".join(values)}</tr>')
    a,b = d['v53']['optimal'],d['highs']['optimal']
    prev, now = (d[e]['mean_gap_pct'] for e in ('v43','v53'))
    wins = d['v43_bound']['win']
    faster,peer = (d['paired_timing'][e]['faster'] for e in ('v43','highs'))
    return f'''<div class="box" id="adaptive-study">
      <div class="kicker">RSI v44–v53 · OR-Library · {t('25 new models','25 道新增公开题')} · 2 × 10 s</div>
      <h3>{t('Optimal results', '最优题数')} &nbsp; <span><strong>v53 {a}/{n}</strong> · HiGHS {b}/{n}</span></h3>
      <div class="cover-grid">
        <div class="transfer-marks">
          <small>{t('Optimal counts','最优题数')} · v53 / HiGHS / {t('total','总题数')}</small>
          {''.join(groups)}
          <small class="legend"><i class="both"></i>{t('Both','双方')} <i class="peer"></i>{t('HiGHS only','仅 HiGHS')} <i class="open"></i>{t('Neither','均未证明')}</small>
        </div>
        <table aria-label="{t('Counts require success in both runs', '题数要求两次运行都达标')}">
          <thead><tr><th scope="col">{t('Metric','指标')}</th><th scope="col">v43</th>
            <th scope="col">v53</th><th scope="col">HiGHS</th></tr></thead>
          <tbody>{''.join(rows)}</tbody>
        </table>
      </div>
      <p><b>{t('All six open cases are knapsacks.', '六道未证明最优的题全是背包题。')}</b> {t(
      f'Against HiGHS, v53 tied on {d["highs_cost"]["tie"]} costs and lost on {d["highs_cost"]["loss"]}. The worst deficit was {d["highs_delta"]["worst_pct"]:.2f}%. OA replays exact certificates. HiGHS uses numerical tolerances. Counts require two successful runs.',
      f'与 HiGHS 相比，v53 方案成本 {d["highs_cost"]["tie"]} 平、{d["highs_cost"]["loss"]} 负，最差一题高出 {d["highs_delta"]["worst_pct"]:.2f}%。OA 精确复验证书，HiGHS 按数值容差报告。题数要求两次运行均达标。')}</p>
      <p><b>{t('v43 remains the default.', '默认保留 v43。')}</b> {t(
      f'<code>--adaptive</code> raised {wins} lower bounds. Mean gap moved from {prev:.6f}% to {now:.6f}%. The test required gains in two groups, but v43 already proved every optimum outside knapsack. v53 was faster on {faster}/{n} models against v43 and {peer}/{n} against HiGHS in separate sessions.',
      f'<code>--adaptive</code> 提高了 {wins} 道题的下界，平均差距从 {prev:.6f}% 降至 {now:.6f}%。验收要求至少两类题有提升，v43 已证明背包以外的全部题最优。分批计时，v53 逐题快于 v43 的有 {faster}/{n}，快于 HiGHS 的有 {peer}/{n}。')}</p>
      <p><b>{t('Harder models', '难题复测')}</b> · {t(
      f'On {mip["models"]} earlier MIPLIB cases, the package proved no optima. Compared with archived v43 runs, {mip["bound"]["win"]} bounds improved, {mip["bound"]["loss"]} weakened and {mip["cost"]["loss"]} plan cost more. The count within 1% fell from {mip["v43"]["tight"]} to {mip["v53"]["tight"]}.',
      f'打包版复测 {mip["models"]} 道 MIPLIB 旧题，仍未证明任何一道最优。与 v43 存档相比，{mip["bound"]["win"]} 道下界提高，{mip["bound"]["loss"]} 道下界变弱，{mip["cost"]["loss"]} 道方案成本升高。差距在 1% 内的题数从 {mip["v43"]["tight"]} 降到 {mip["v53"]["tight"]}。')}</p>
      <p><a href="../rsi-v53/external.csv">{t('All 25 comparisons','25 道逐题结果')} ↓</a> ·
         <a href="{SRC}docs/rsi-v53/package.csv">{t('Package check','打包复测')} ↗</a> ·
         <a href="{SRC}docs/rsi-v53/{t('README.md','README.zh-CN.md')}">{t('Ten rounds and proofs','十轮实验与证明')} ↗</a></p>
    </div>'''


def tree_study(lang):
    """Use the frozen OR-Library sample separately from the v38 radar."""
    t = gap_chart.words(lang)
    panel = DATA.parent / 'rsi-v43'
    d = json.loads((panel / 'external.json').read_bytes())
    previous = json.loads((panel / 'package.json').read_bytes())['by_panel']
    mip = previous['miplib']
    synthetic = previous['synthetic']
    if mip['after']['optimal'] or mip['models'] != 20 or synthetic['models'] != 20:
        raise ValueError('Review package comparisons')
    n = d['models']
    engines = ('v42', 'v43', 'highs')
    bars = []
    for key, label in [('cap', t('Warehouse location', '仓库选址')),
                       ('gap', t('Generalized assignment', '广义指派')),
                       ('mknap', t('Multidimensional knapsack', '多维背包'))]:
        group = d['by_group'][key]
        a, b = (group[e]['optimal'] for e in engines[:2])
        total = group['models']
        bars.append(f'''<div><b>{label}</b><span>{a}/{total} → <strong>{b}/{total}</strong></span>
          <i aria-hidden="true"><i style="width:{100*a/total:.3f}%"></i><i style="width:{100*b/total:.3f}%"></i></i></div>''')
    body = []
    for key, label in [('matches_reference', t('At reference cost', '达到参考值')),
                       ('tight', t('Own gap ≤ 1%', '自身差距 ≤ 1%')),
                       ('optimal', t('Optimal', '判定最优')),
                       ('median_ms', t('Median time', '中位用时'))]:
        cells = []
        for engine in engines:
            value = d[engine][key]
            text = f'{value/1000:.2f} s' if key == 'median_ms' else f'{value}/{n}'
            cells.append(f'<td>{text}</td>')
        body.append(f'<tr><th scope="row">{label}</th>{"".join(cells)}</tr>')
    with (panel/'external.csv').open(newline='') as f:
        unproven, = (r for r in csv.DictReader(f) if not int(r['v43_optimal']))
    if unproven['name'] != 'mknap1-6' or d['highs_cost']['tie'] != n or not d['accepted']:
        raise ValueError('Update the v43 interpretation')
    profit, upper = (-int(unproven[k]) for k in ('v43_upper','v43_lower'))
    return f'''<div class="box" id="tree-study">
      <div class="kicker">RSI v43 · OR-Library · {t('16 new public models','16 道新公开题')} · 2 × 10 s</div>
      <h3>{t('Exact optimality proofs', '精确证明最优')} <span>{d["v42"]["optimal"]}/{n} → <strong>{d["v43"]["optimal"]}/{n}</strong></span></h3>
      <div class="cover-grid">
        <div class="cover-bars">
          <small>{t('Exact proofs by application · v42 → v43', '各类问题证明最优的题数 · v42 → v43')}</small>
          {''.join(bars)}
        </div>
        <table aria-label="{t('Both runs must qualify', '两次冷启动均达标')}">
          <thead><tr><th scope="col">{t('Both runs','两次均达标')}</th>
            <th scope="col">v42</th><th scope="col">v43</th><th scope="col">HiGHS</th></tr></thead>
          <tbody>{''.join(body)}</tbody>
        </table>
      </div>
      <p><b>{t('One gap remains', '还有 1 题未证明最优')}</b> · {t(
        f'On mknap1-6, the plan earns {profit:,}. The verified ceiling is {upper:,}, a difference of {upper-profit}. All three solvers reached the same objective values on these models.',
        f'在多维背包题 mknap1-6 上，方案收益为 {profit:,}，证明给出的上限为 {upper:,}，还差 {upper-profit}。三方在这批题上的方案目标值全部持平。')}</p>
      <p>{t('The frozen candidate ran with <code>--tree</code>. Eligible MPS models now use this search by default. OA checks rational certificates. HiGHS uses numerical tolerances. Separate runs give indicative times. These small groups do not measure large-scale performance.',
            '冻结版用 <code>--tree</code> 参测，适用的 MPS 模型现已默认启用。OA 精确复验证书，HiGHS 按数值容差报告。不同批次的用时仅供参考，这三组题未检验大规模表现。')}</p>
      <p><b>{t('How about harder models?', '更难的题表现如何？')}</b> {t(
        f'In a separate package check, {mip["bound_change"]["win"]} of 20 earlier MIPLIB cases gained a stronger bound. None had an optimality proof. Of {mip["paired"]} with both endpoints, the median gap fell from {mip["before"]["median_gap_pct"]:.2f}% to {mip["after"]["median_gap_pct"]:.2f}%. On 20 earlier synthetic cases the tree cut costs on {synthetic["cost_change"]["win"]} and the CLI proved {synthetic["after"]["optimal"]} optimal.',
        f'另用打包版复测 20 道 MIPLIB 旧题，{mip["bound_change"]["win"]} 道下界提高，没有一道证明最优。{mip["paired"]} 道同时有方案和下界的题，差距中位数从 {mip["before"]["median_gap_pct"]:.2f}% 降至 {mip["after"]["median_gap_pct"]:.2f}%。在 20 道合成旧题上，树搜索降低了 {synthetic["cost_change"]["win"]} 道题的成本，最终证明 {synthetic["after"]["optimal"]} 道最优。')}</p>
      <p><a href="../rsi-v43/external.csv">{t('Results by model','逐题结果')} ↓</a> ·
        <a href="{SRC}docs/rsi-v43/package.csv">{t('Package check','打包复测')} ↗</a> ·
        <a href="{SRC}docs/rsi-v43/depth.csv">{t('Effect of cuts','加割效果')} ↗</a> ·
        <a href="{SRC}docs/rsi-v43/{t('README.md','README.zh-CN.md')}">{t('Proofs and examples','证明与示例')} ↗</a></p>
    </div>'''


def cover_study(lang):
    """Show the v42 synthetic panel independently of the v43 public benchmark."""
    t = gap_chart.words(lang)
    panel = DATA.parent / 'rsi-v42'
    d = json.loads((panel / 'transfer.json').read_bytes())
    starts = json.loads((panel / 'starts.json').read_bytes())['mixed']
    names = [('charging', t('EV charging', '车辆充电')), ('filtration', t('Water treatment', '水处理')),
             ('leases', t('Cloud storage', '云存储')), ('relief', t('Relief transport', '救灾运输'))]
    n = d['models']
    before, after = (d[k]['median_gap_pct'] for k in ('v41', 'v42'))
    scale = 30
    charts = []
    for key, label in names:
        group = d['by_group'][key]
        a, b = (group[k]['median_gap_pct'] for k in ('v41', 'v42'))
        if not 0 <= b <= a <= scale:
            raise ValueError('Review the v42 chart range')
        charts.append(f'''<div><b>{label}</b><span>{a:.2f}% → <strong>{b:.2f}%</strong></span>
          <i aria-hidden="true"><i style="width:{100*a/scale:.3f}%"></i><i style="width:{100*b/scale:.3f}%"></i></i></div>''')
    body = []
    for key, label in [('point', t('Plan delivered', '交付方案')),
                       ('within_one_pct', t('Cost within 1% of HiGHS', '成本距 HiGHS ≤ 1%')),
                       ('tight', t('Own gap ≤ 1%', '自身差距 ≤ 1%')),
                       ('optimal', t('Optimal', '判定最优'))]:
        cells = []
        for engine in ('v41', 'v42', 'highs'):
            if key == 'within_one_pct':
                value = d['shared_vs_highs'][engine][key] if engine != 'highs' else None
            else:
                value = d[engine][key]
            cells.append(f'<td>{value}/{n}</td>' if value is not None else f'<td>{t("Reference","参照")}</td>')
        body.append(f'<tr><th scope="row">{label}</th>{"".join(cells)}</tr>')
    wins = d['v41_bound']['win']
    loss = d['highs_cost']['loss']
    worst = d['highs_delta']['worst_pct']
    return f'''<div class="box" id="cover-study">
      <div class="kicker">RSI v42 · {t('Default CLI · 20 new synthetic models', '默认 CLI · 20 道新合成题')} · 2×10 s</div>
      <h3>{t('Median certified gap', '可证明差距中位数')} <span>{before:.2f}% → <strong>{after:.2f}%</strong></span></h3>
      <div class="cover-grid">
        <div class="cover-bars">
          <small>{t('Median gap by application · v41 → v42 · lower is better', '各类差距中位数 · v41 → v42 · 越低越好')}</small>
          {''.join(charts)}
        </div>
        <table aria-label="{t('Results across both runs', '两次冷启动均达标')}">
          <thead><tr><th scope="col">{t('Both runs', '两次均达标')}</th>
            <th scope="col">v41</th><th scope="col">v42</th><th scope="col">HiGHS</th></tr></thead>
          <tbody>{''.join(body)}</tbody>
        </table>
      </div>
      <p><b>{t('Passed the frozen test', '通过预设验收')}</b> · {t(
          f'Tighter lower bounds on {wins} models. All {n} plan costs stayed the same. OA matched {n-loss} HiGHS costs and paid more on {loss}. On relief-4 the premium reached {worst:.2f}%. HiGHS reports numerical optima. OA verifies exact rational certificates.',
          f'{wins} 题的下界提高，{n} 题的方案成本都没变。OA 与 HiGHS 成本持平 {n-loss} 题，更贵 {loss} 题，最大差距为 relief-4 的 {worst:.2f}%。HiGHS 按数值容差报告最优，OA 精确核验证书。')}</p>
      <p>{t('Own gap uses the cost and the solver’s own lower bound. On 20 previously seen MIPLIB models, four bounds improved. Two costs rose across cold launches, with differences already present before the new stage.',
            '自身差距按方案成本和求解器自己的下界计算。另测 20 道已见 MIPLIB 题，4 题下界提高。两版分别冷启动时有 2 题成本上升，差异在新阶段开始前已出现。')}
          {t(f'An equal-budget multi-start test on 12 earlier cases gave {starts["wins"]} win and {starts["losses"]} losses. It stays experimental.',
             f'在 12 道旧题上均分预算给两个起点，{starts["wins"]} 胜 {starts["losses"]} 负，暂不启用。')}</p>
      <p><a href="../rsi-v42/transfer.csv">{t('New models','新题')} ↓</a> ·
        <a href="../rsi-v42/cli.csv">MIPLIB ↓</a> ·
        <a href="../rsi-v42/ablation.csv">{t('Components','消融')} ↓</a> ·
        <a href="../rsi-v42/starts.csv">{t('Starts','起点')} ↓</a> ·
        <a href="{SRC}docs/rsi-v42/{t('README.md','README.zh-CN.md')}">{t('Run and verify','复验与证明')} ↗</a></p>
    </div>'''


def joint_study(lang):
    """New applications, targeted diagnostics and historical runs have distinct denominators."""
    t = gap_chart.words(lang)
    panel = DATA.parent / 'rsi-v41'
    results = json.loads((panel / 'transfer.json').read_bytes())
    old = json.loads((panel / 'regression.json').read_bytes())
    stress = json.loads((panel / 'stress.json').read_bytes())
    control = json.loads((panel / 'ablation.json').read_bytes())['comparisons']
    with (panel / 'transfer.csv').open(newline='') as stream:
        models = list(csv.DictReader(stream))
    gaps = []
    for r in models:
        u, l = Fraction(r['v41_upper']), Fraction(r['v41_lower'])
        gaps.append((100*abs(u-l)/max(1, abs(u)), r['name']))
    worst, name = max(gaps)
    typical = float(median(v for v, _ in gaps))
    n = results['models']
    common = results['shared_vs_highs']
    body = []
    for field, label in [('point', t('Plan delivered', '交付可行方案')),
                         ('within_one_pct', t('Cost within 1% of HiGHS', '成本距 HiGHS ≤ 1%')),
                         ('tight', t('Own gap ≤ 1%', '自身差距 ≤ 1%')),
                         ('optimal', t('Optimal', '判定最优'))]:
        cells = []
        for engine in ('v40', 'v41', 'highs'):
            if field == 'within_one_pct':
                value = common[engine][field] if engine != 'highs' else None
            else:
                value = results[engine][field]
            cells.append(f'<td>{t("Reference","参照")}</td>' if value is None else
                         f'<td>{value}/{n}<i aria-hidden="true" style="width:{100*value/n:.2f}%"></i></td>')
        body.append(f'<tr><th scope="row">{label}</th>{"".join(cells)}</tr>')
    apps = old['apps20']
    fewer = stress['v40_cost']['win']
    tail = stress['shared_vs_highs']
    premium = ' → '.join(f'{tail[v]["worst_pct"]:.2f}%' for v in ('v40', 'v41'))
    losses = sum(old[key]['v40_cost']['loss'] for key in ('prior42', 'dev55'))
    return f'''<div id="joint-study" class="box">
      <div class="kicker">RSI v41 · {t('New applications', '新应用题')} · 2×10&nbsp;s</div>
      <h3>{t('OA matched HiGHS on cost in 19 cases and proved optimality in none', '<span>19 题成本与 HiGHS 持平，</span><span>OA 未能证明最优</span>')}</h3>
      <table aria-label="{t('Both cold runs must qualify', '两次冷启动均须达标')}">
        <thead><tr><th scope="col">{t('Both runs', '两次均达标')}</th>
          <th scope="col">v40</th><th scope="col">v41</th><th scope="col">HiGHS</th></tr></thead>
        <tbody>{''.join(body)}</tbody>
      </table>
      <p>{t(f'Power dispatch, network capacity, irrigation and advertising. OA’s median certified gap was <b>{typical:.2f}%</b>. On {name}, costs matched but OA’s bound left a {float(worst):.2f}% gap. HiGHS reports numerical optima. OA verifies rational certificates.',
            f'发电调度、网络带宽、农田灌溉和广告投放各 5 题。OA 自身的可证明差距中位数为 <b>{typical:.2f}%</b>。{name} 的成本与 HiGHS 持平，但 OA 的下界仍留下 {float(worst):.2f}% 的差距。HiGHS 按数值容差报告最优，OA 精确核验证书。')}</p>
      <p><b>{t('Prespecified test failed', '未通过预设验收')}</b> · {t(
          'Neither cost nor bounds changed on the 20 new models. v41 retained the default search from v40. Try <code>--joint</code> to adjust discrete choices and continuous quantities together.',
          '20 道新合成题的成本和下界均未改变。v41 保留 v40 的默认搜索，可用 <code>--joint</code> 联合调整整数决策和连续用量。')}</p>
      <p><b>{t('Separate comparisons', '分组复测')}</b> · {t(
          f'On {stress["models"]} targeted follow-up cases, {fewer} plans cost less. The largest premium over HiGHS fell ({premium}). Six reruns on that case each showed a 31.67% premium. On {apps["models"]} earlier applications, {apps["v40_cost"]["win"]} cost less and one more got a plan. On previously seen MIPLIB problems, {losses} shared plans got worse.',
          f'追加 {stress["models"]} 道针对性测试，{fewer} 题成本降低。相对 HiGHS 的最大超支为 {premium}。同一题再跑 6 次，每次都超支 31.67%。原有 {apps["models"]} 道应用题中，{apps["v40_cost"]["win"]} 题成本降低，新增 1 题有方案。已见 MIPLIB 题中有 {losses} 题成本上升。')}</p>
      <p>{t(f'On ten earlier mixed models, keeping response variables fixed improved {control["frozen"]["improved"]} plan. Reoptimizing them improved {control["joint"]["improved"]}. v42 then targeted lower bounds.',
             f'在 10 道已见混合题上，固定关联用量和开关只改善了 {control["frozen"]["improved"]} 题，允许一起调整则改善了 {control["joint"]["improved"]} 题。v42 随后重点收紧下界。')}</p>
      <p><a href="../rsi-v41/transfer.csv">{t('New cases', '新题')} ↓</a> ·
        <a href="../rsi-v41/stress.csv">{t('Follow-up', '补测')} ↓</a> ·
        <a href="../rsi-v41/regression.csv">{t('Regressions', '旧题')} ↓</a> ·
        <a href="../rsi-v41/ablation.csv">{t('Ablation', '消融')} ↓</a> ·
        <a href="{SRC}docs/rsi-v41/{t('README.md','README.zh-CN.md')}">{t('Run and verify', '运行与证明')} ↗</a></p>
    </div>'''


def equality_study(lang):
    """Keep new applications, previous models and fixed-work controls separate."""
    t = gap_chart.words(lang)
    panel = DATA.parent / 'rsi-v40'
    d = json.loads((panel / 'transfer.json').read_bytes())
    old = json.loads((panel / 'regression.json').read_bytes())['prior42']
    peer = json.loads((DATA.parent / 'rsi-v39/reserve.json').read_bytes())['summary']
    strength = json.loads((panel / 'strength.json').read_bytes())['levels']
    pilot = json.loads((panel / 'ablation.json').read_bytes())['comparisons']['pilot']
    n, k = d['models'], old['known']
    rows = []
    for field, label in [('point', t('Feasible plan', '交付可行方案')),
                         ('tight', t('Own gap ≤ 1%', '自身差距 ≤ 1%')),
                         ('optimal', t('Optimal', '判定最优'))]:
        cells = []
        for engine in ('v39', 'v40', 'highs'):
            value = d[engine][field]
            cells.append(f'<td>{value}/{n}<i aria-hidden="true" style="width:{100*value/n:.2f}%"></i></td>')
        rows.append(f'<tr><th scope="row">{label}</th>{"".join(cells)}</tr>')
    costs = d['highs_cost']
    delta = d['highs']['optimal'] - d['v40']['optimal']
    with (panel / 'transfer.csv').open(newline='') as stream:
        differences = [(100*(Fraction(r['v40_upper'])/Fraction(r['highs_upper']) - 1), r['name'])
                       for r in csv.DictReader(stream) if r['v40_upper'] and r['highs_upper']]
    typical = float(median(x for x, _ in differences))
    worst, name = max(differences)
    extra = strength['full']['rejected'] - strength['gcd']['rejected']
    return f'''<div id="equality-study" class="box">
      <div class="kicker">RSI v40 · {t(f'{n} new synthetic MILPs', f'{n} 道合成应用题')} · 2×10&nbsp;s</div>
      <h3>{t(f'HiGHS reported {delta} more optima on the new applications',
             f'HiGHS 多判定 {delta} 题最优')}</h3>
      <table aria-label="{t('Two runs on each synthetic application', '每道合成应用题运行两次')}">
        <thead><tr><th scope="col">{t('Both runs', '两次均达标')}</th>
        <th scope="col">v39</th><th scope="col">v40</th><th scope="col">HiGHS</th></tr></thead>
        <tbody>{''.join(rows)}</tbody>
      </table>
      <p>{t(f'Staffing, production, shipping and blending. Results held steady from v39. By worst cost, v40 beat HiGHS on {costs["win"]}, tied on {costs["tie"]} and lost on {costs["loss"]}. Only HiGHS delivered a plan for the remaining blending model. OA checks exact certificates. HiGHS reports numerical results. Each gap uses that solver’s own bound.',
            f'排班、生产、运输、配料各 5 题。v40 与 v39 持平。按两次中较高的成本比较，v40 对 HiGHS 为 {costs["win"]} 胜、{costs["tie"]} 平、{costs["loss"]} 负，另有 1 道配料题只有 HiGHS 交付方案。OA 精确验证证书，HiGHS 报告数值结果。差距按各自的下界计算。')}</p>
      <p><b>{t('Cost to the user', '方案成本')}</b> · {t(
             f'Across {len(differences)} shared successes, the median v40 premium over HiGHS was {typical:.2f}%. It reached {float(worst):.1f}% on {name}.',
             f'双方都稳定有解的 {len(differences)} 题中，v40 相对 HiGHS 的成本差中位数为 +{typical:.2f}%，最差的 {name} 高出 {float(worst):.1f}%。')}</p>
      <p><b>{t('Previously seen MILPs · 3 × 10 s', '已见混合整数题 · 3 × 10 秒')}</b> · {t(
             f'Consistent plans rose from {old["v39"]["point"]}/{k} to {old["v40"]["point"]}/{k}. Within 1% of published optima stayed at {old["v40"]["quality"]}/{k}. The earlier HiGHS rerun reached {peer["point"]}/{k} and {peer["quality"]}/{k}. One disputed reference remains in the denominator.',
             f'稳定交付方案从 {old["v39"]["point"]}/{k} 升到 {old["v40"]["point"]}/{k}，距公开最优值 1% 以内仍为 {old["v40"]["quality"]}/{k}。HiGHS 此前复测分别为 {peer["point"]}/{k} 和 {peer["quality"]}/{k}。分母保留了有争议的 1 题。')}</p>
      <p><b>{t('What the algorithm adds', '算法贡献')}</b> · {t(
             f'On small equalities, the bitset ruled out {extra:,} more impossible sums than the strengthened gcd test. On {pilot["off"]["models"]} earlier misses, interval filtering alone reduced LP calls from {pilot["off"]["solves"]} to {pilot["interval"]["solves"]}. The bitset added no further savings. Improving cost after the first plan remains the priority.',
             f'在小型整数等式穷举中，位集比强化的最大公约数检查多排除 {extra:,} 个不可能的和。在此前没解出的 {pilot["off"]["models"]} 题上，只开区间传播就把 LP 调用从 {pilot["off"]["solves"]} 次降到 {pilot["interval"]["solves"]} 次，位集没有再减少调用。下一步优先降低首个方案的成本。')}</p>
      <p><a href="../rsi-v40/transfer.csv">{t('New applications', '新应用题')} ↓</a> ·
        <a href="../rsi-v40/regression.csv">{t('Earlier models', '旧题复测')} ↓</a> ·
        <a href="../rsi-v40/ablation.csv">{t('Filter comparison', '消融实验')} ↓</a> ·
        <a href="{SRC}docs/rsi-v40/{t('README.md','README.zh-CN.md')}">{t('Examples and proof', '示例与证明')} ↗</a></p>
    </div>'''


def challenge(lang):
    """Keep the disjoint MILP panel separate from the earlier 193-model radar."""
    t = gap_chart.words(lang)
    d = json.loads((DATA.parent / 'rsi-v39/summary.json').read_text())
    dev = json.loads((DATA.parent / 'rsi-v39/development.json').read_text())
    reserve = json.loads((DATA.parent / 'rsi-v39/reserve.json').read_text())['summary']
    k, n = d['known'], d['models']
    gap = d['highs']['quality'] - d['v39']['quality']
    title = t(f'HiGHS reached the 1% target on {gap} more models',
              f'距参考值 1% 以内，HiGHS 多达标 {gap} 题') if gap > 0 else t(
        f'1% target · OA {d["v39"]["quality"]}, HiGHS {d["highs"]["quality"]}',
        f'距最优值 1% 以内 · OA {d["v39"]["quality"]} 题，HiGHS {d["highs"]["quality"]} 题')
    body = []
    for field, label, total in [('quality', t('Within 1% of reference', '解距参考值 ≤ 1%'), k),
                                ('point', t('Feasible', '有可行解'), k),
                                ('dual', t('Bound within 1%', '下界距参考值 ≤ 1%'), k),
                                ('closed', t('Optimal or infeasible', '最优或不可行'), n)]:
        cells = []
        for engine in ('v38', 'v39', 'highs'):
            value = d[engine][field]
            cells.append(f'<td>{value}/{total}<i aria-hidden="true" style="width:{100*value/total:.2f}%"></i></td>')
        body.append(f'<tr><th scope="row">{label}</th>{"".join(cells)}</tr>')
    pairs = d['highs_cost']
    common = sum(pairs[key] for key in ('win', 'tie', 'loss'))
    return equality_study(lang) + f'''<div id="highs-challenge" class="box">
        <div class="kicker">RSI v39 · {t(f'{n} new MILPs across {d["groups"]} held-out groups', f'{d["groups"]} 个留出题组，{n} 道混合整数新题')} · 3 × 10 s · {t('Diagnostic only','仅作诊断')}</div>
        <h3>{title}</h3>
        <table aria-label="{t('All three runs must qualify', '三次都达标才计数')}">
          <thead><tr><th scope="col">{t('All 3 runs', '三次均达标')}</th>
          <th scope="col">v38</th><th scope="col">v39</th><th scope="col">HiGHS</th></tr></thead>
          <tbody>{''.join(body)}</tbody>
        </table>
        <p>{t(f'On the {common} shared successes, v39 recorded {pairs["win"]} wins, {pairs["tie"]} ties and {pairs["loss"]} losses by worst cost. HiGHS alone delivered consistent solutions on {pairs["peer_only"]} other models. On all {pairs["oa_only"]} where only v39 delivered a solution every time, HiGHS missed a hard deadline.',
              f'双方都稳定有解的 {common} 题，按三次最差目标值比较，v39 为 {pairs["win"]} 胜、{pairs["tie"]} 平、{pairs["loss"]} 负。另有 {pairs["peer_only"]} 题仅 HiGHS 稳定有解。仅 v39 稳定有解的 {pairs["oa_only"]} 题，HiGHS 都出现过硬超时。')}</p>
        <p><b>{t('Timing sensitivity.', '时限敏感性。')}</b> {t(
              f'With the same 10 s cap and 1.3 s instead of 0.5 s reserved for shutdown, a separate HiGHS rerun delivered {reserve["point"]}/{k} feasible solutions and {reserve["quality"]}/{k} within 1%.',
              f'总时限仍为 10 秒，将 HiGHS 的退出预留时间从 0.5 秒增至 1.3 秒，单独复测有 {reserve["point"]}/{k} 题稳定有解，{reserve["quality"]}/{k} 题距参考值不超过 1%。')}</p>
        <p>{t(f'On the earlier development set, the 1% count rose from {dev["v38"]["quality"]} to {dev["v39"]["quality"]} out of {dev["known"]}. HiGHS reached {dev["highs"]["quality"]}. Two of the four new gains above came from a single group.',
              f'开发集 {dev["known"]} 道有参考值的题中，1% 达标题数从 {dev["v38"]["quality"]} 升到 {dev["v39"]["quality"]}，HiGHS 为 {dev["highs"]["quality"]}。新题组里新增达标的 4 题中，有 2 题来自同一组。')}</p>
        <p>{t('One model has a published optimum but is infeasible under exact decimal arithmetic. It stays in the totals and earns no credit for infeasibility. The CLI uses HiGHS for continuous relaxations only and verifies certificates exactly. Standalone HiGHS reports numerical results.',
              '有 1 题虽有公开参考最优值，但按原文件精确小数计算不可行。此题保留在分母中，不计不可行得分。默认 CLI 只借助 HiGHS 解连续松弛并精确核验证书，独立运行的 HiGHS 按数值容差报告。')}
          <a href="../rsi-v39/results.csv">{t('Results by model', '逐题结果')} ↓</a> ·
          <a href="{SRC}docs/rsi-v39/development.csv">{t('Development set', '开发集')} ↗</a> ·
          <a href="{SRC}docs/rsi-v39/{t('README.md','README.zh-CN.md')}">{t('Reproduce', '复核方法')} ↗</a></p>
      </div>'''


def inline_dashboard(lang, data, rows):
    t = gap_chart.words(lang)
    return f'''<div id="oa-dashboard">
      {final_standard.render(lang, SRC)}
      {batch_study(lang)}
{core_study(lang)}
{adaptive_study(lang)}
{tree_study(lang)}
{cover_study(lang)}
      <div class="overview">
        <b>{t("Earlier regression panel · Development diagnostics", "此前的回归测试 · 开发诊断")} · {data['date']} · Release CLI {data["versions"]["oa"]} · {len(rows)} {t("models","题")} · <span>{data["trials"]:,} {t("attempts", "次尝试")}</span></b>
        <p>{findings(lang, data)}</p>
      </div>
      {compare(lang, data, inline=True)}
      {joint_study(lang)}
      {challenge(lang)}
      <div class="folds">
        {explorer(lang, data, rows, inline=True)}
        {roadmap(lang, data, rows, inline=True)}
        {size_table(lang, data, inline=True)}
        {families(lang, data, inline=True)}
        {methodology(lang, data, inline=True)}
      </div>
    </div><h3>{t('Earlier release experiments by RSI round', '此前各轮 RSI 的发布版实验')}</h3>'''


def block(key, number, label, title, body, inline, action=''):
    if inline:
        # Keep the homepage's #next target for its project roadmap.
        anchor = 'gap-next' if key == 'next' else key
        return f'''<details id="{anchor}" class="fold">
          <summary><strong>{label}</strong><span>{title}</span></summary>
          <div class="fold-body">{action}{body}</div>
        </details>'''
    heading = f'<h2>{title}</h2>'
    if action:
        heading = f'<div class="bar">{heading}{action}</div>'
    return f'''<section id="{key}"><div class="kicker">{number} / {label}</div>
      {heading}{body}</section>'''


def compare(lang, data, inline=False):
    t = gap_chart.words(lang)
    panels = data['comparisons']
    c, full = panels['copt'], panels['highs']
    refused_lp, refused_mip = full['lp'] - c['lp'], full['mip'] - c['mip']
    toggles = ''.join(f'<button data-panel="{key}" aria-controls="panel-{key}" '
                      f'aria-pressed="{str(key == "copt").lower()}">{label}</button>'
                      for key, label in gap_chart.names(lang).items())
    tag, heading = ('div', 'h3') if inline else ('section', 'h2')
    sample = t(f'COPT and Best observed cover {c["lp"]+c["mip"]} licensed models. HiGHS covers all {full["lp"]+full["mip"]}. Every repeat must pass.',
               f'COPT 和实测最佳仅比较许可内的 {c["lp"]+c["mip"]} 题，HiGHS 覆盖全部 {full["lp"]+full["mip"]} 题。每题所有重复均须达标。')
    if not inline:
        sample = t(f'COPT and Best observed use the same subset. The local COPT license blocked {refused_lp} LPs and {refused_mip} MILPs, including all {data["scale"]["expanded"]["total"]} larger additions. Select HiGHS for the full set. Every repeat must pass.',
                   f'COPT 与实测最佳使用相同子集。受本机许可限制，COPT 未跑 {refused_lp} 道 LP、{refused_mip} 道 MILP，含全部 {data["scale"]["expanded"]["total"]} 道新增大题。选 HiGHS 查看全部题目。每题所有重复均达标才计入。')
    return f'''<{tag} class="box" id="compare">
      <div class="bar"><{heading}>{t('Share meeting each target in 10 seconds', '10 秒内各项目标的达标率')}</{heading}>
      <div class="tabs" role="group" aria-label="{t("Comparator","选择对照方")}">{toggles}</div></div>
      <p class="sub">{sample}</p>
      {''.join(gap_chart.render(lang, peer, p) for peer, p in panels.items())}
      <p class="note">{t('Further out is better. The 1% targets compare cost and bound separately with the optimum. When its magnitude is below 1, the limit is 0.01 in absolute units. A conclusion means optimal or infeasible. OA checks exact certificates. Peers report numerical results.',
         '越靠外达标率越高。两个 1% 指标分别对照公开最优值。最优值绝对值低于 1 时，要求绝对误差不超过 0.01。“有定论”指最优或不可行。OA 复验精确证书，对照方采用其数值报告。')}</p>
      </{tag}>'''


def size_table(lang, data, inline=False):
    t = gap_chart.words(lang)
    s = data['scale']
    names = dict(base=t('Original set', '原有样本'), expanded=t('Larger models', '扩大规模后新增'), all=t('Combined', '合计'))
    head = [t('MILP sample', 'MILP 样本'), t('Feasible', '有可行解'), t('Cost within 1%', '解距最优 ≤1%'),
            t('Bound within 1%', '界距最优 ≤1%'), t('Concluded', '最优或不可行')]
    body = []
    for cohort, group in s.items():
        cells = []
        for key in ('point', 'quality', 'dual', 'closed'):
            n = group['total' if key == 'closed' else 'known']
            counts = [group[e][key] for e in ('oa', 'highs')]
            pair = ''.join(f'<span class="{e}">{v}/{n}<i style="width:{v*100/n:.2f}%"></i></span>'
                           for v, e in zip(counts, ('oa', 'peer')))
            cells.append(f'<td>{pair}</td>')
        body.append(f'<tr><th scope="row"><button class="jump" data-pick="{cohort}">{names[cohort]} '
                    f'· {group["total"]} ↘</button></th>{"".join(cells)}</tr>')
    a = s['all']
    retained = data['scope']['mip']
    n, m = s['base'], s['expanded']
    title = t(f'From {n["oa"]["point"]}/{n["known"]} to {m["oa"]["point"]}/{m["known"]} with a feasible solution',
              f'扩大规模后，稳定有解从 {n["oa"]["point"]}/{n["known"]} 降至 {m["oa"]["point"]}/{m["known"]}')
    content = f'''
      <p>{t(f'The earlier commercial comparison selected all {a["total"]} MIPLIB models within the CLI limits at that time. The remaining {retained["total"] - retained["done"]} were outside those limits. The two groups contain different models, so the difference also reflects problem mix.',
         f'早期商业求解器对照纳入了当时 CLI 行列数限制内的全部 {a["total"]} 道 MIPLIB 题，其余 {retained["total"] - retained["done"]} 题超出限制。两组题型也有差异，不能把落差全部归因于规模。')}</p>
      <div class="box"><div class="key"><span class="oa">■ Optimize Anything</span><span class="peer">■ HiGHS</span></div>
      <div class="scroll"><table class="scale"><thead><tr>{''.join(f'<th>{label}</th>' for label in head)}</tr></thead>
      <tbody>{''.join(body)}</tbody></table></div>
      <p class="note">{t(f'Feasibility and both 1% columns exclude {a["total"]-a["known"]} known infeasible cases. The final column includes them. {a["oa"]["rejected"]} CLI input rejections stay in the sample. OA returned a solution on only some repeats on {a["oa"]["partial"]} models. HiGHS did so on {a["highs"]["partial"]}.',
          f'前三项排除 {a["total"]-a["known"]} 道已知不可行题，最后一项包含它们。分母保留 CLI 读入失败的 {a["oa"]["rejected"]} 题。仅部分重复能得出可行解的题，OA 有 {a["oa"]["partial"]} 道，HiGHS 有 {a["highs"]["partial"]} 道。')}</p></div>'''
    return block('scale', '01', t('Scale', '规模差距'), title, content, inline)


def stages(lang):
    t = gap_chart.words(lang)
    return {
        'quality': (t('Improve a feasible solution', '降低已有可行解的成本'),
                    t('Try local branching and fix-and-optimize. Keep improvements only after exact checks. Count how many cross the 1% line in all three runs.',
                      '尝试局部分支和分块固定优化，改进后做精确复验。统计三次都进入最优值 1% 内的新增题数。')),
        'point': (t('Find a first solution reliably', '稳定找到首个可行解'),
                  t('Refine rounding, constraint repair and the feasibility pump. Track new three-run successes within ten seconds.',
                    '改进舍入后的约束修复和已有的可行性泵。检查有多少题能在三次运行中都于十秒内给出可行解。')),
        'bound': (t('Close the gap on near-optimal solutions', '为接近最优的解收紧下界'),
                  t('Try stronger valid inequalities and replayable branching. Require the solver’s own bound gap to fall to 1% or less.',
                    '尝试更强的有效不等式和可复验分支。在保留好解的前提下，把自身上下界差收紧到 1% 以内。')),
        'proof': (t('Finish the optimality proof', '补齐最优证明'),
                  t('Check exact dual recovery and integer rounding. Require matching bounds in every run.',
                    '检查对偶恢复和整数舍入，要求每次上下界精确相等。')),
        'input': (t('Read more models', '让更多题能读入'),
                  t('v56 added support for the BOUNDS records in leo1 and leo2. After the v61 size increase, check memory use and the reason for each remaining rejection.',
                    'v56 已支持 leo1 和 leo2 的变量界写法。v61 放宽规模上限后，逐题检查内存用量和仍被拒绝的原因。')),
        'lp': (t('Recover more LP optima', '提高 LP 最优证书恢复率'),
               t('Separate timeouts from reconstruction failures. Profile basis recovery and check exact primal and dual equality.',
                 '分开追踪超时和重建失败。测量基恢复耗时，并复验原始、对偶目标精确相等。')),
        'infeasible': (t('Prove infeasibility', '证明不可行'),
                       t('Export a checkable contradiction or a complete branch tree. A timeout never counts as a proof.',
                         '导出可复验的矛盾证据或完整分支树。超时不算证明。')),
        'closed': (t('Concluded', '已有定论'), ''),
    }


def roadmap(lang, data, rows, inline=False):
    t = gap_chart.words(lang)
    counts = data['stages']
    cards = []
    for k, (label, text) in stages(lang).items():
        if k == 'closed' or not counts.get(k):
            continue
        models = [r['name'] for r in rows if r['stage'] == k]
        cards.append(f'''<article><button class="jump" data-pick="stage-{k}">{label}
          <b>{counts[k]} ↘</b></button><p>{text}</p><small>{' · '.join(map(escape, models[:3]))}</small></article>''')
    total = len(rows) - counts['closed']
    current = data['scale']['all']
    target = data['scale']['expanded']
    metrics = data['comparisons']['copt']['metrics']
    missed = ', '.join(metrics['quality']['behind'])
    priority = t(
        f'Target the {len(metrics["quality"]["behind"])} cases where only COPT reached 1% ({missed}). '
        f'On this historical sample, aim to raise OA from {current["oa"]["quality"]} to the HiGHS count of '
        f'{current["highs"]["quality"]}/{current["known"]} on the selected set, including at least '
        f'{target["highs"]["quality"]}/{target["known"]} on the larger set. Retain all {counts["closed"]} verified conclusions.',
        f'先复查仅 COPT 达到 1% 目标的 {len(metrics["quality"]["behind"])} 题（{missed}）。'
        f'在此历史样本内，以当时 HiGHS 为对照，争取把已知最优整数题的达标数从 {current["oa"]["quality"]} 提至 '
        f'{current["highs"]["quality"]}/{current["known"]}，其中新增大题至少 {target["highs"]["quality"]}/{target["known"]}。'
        f'同时保住已有的 {counts["closed"]} 道可核验结论。')
    speed = metrics['lp_fast']
    latency = t(f'In parallel, profile startup, parsing and certificate recovery on the {len(speed["behind"])} LPs '
                f'where only COPT finished optimally within one second. Aim for {speed["peer"]}/{speed["total"]} '
                'without losing any ten-second optima.',
                f'并行排查仅 COPT 在一秒内得出最优结果的 {len(speed["behind"])} 道 LP，分段计时启动、解析和证书恢复。'
                f'争取一秒内达到 {speed["peer"]}/{speed["total"]}，保留十秒内已证明的全部最优结果。')
    title = t('Improve incumbents first, then expand coverage', '先改进已有解，再扩大稳定有解的范围')
    content = f'''
      <p>{t(f'Of {len(rows)} models, {counts["closed"]} have a verified conclusion. Each of the other {total} appears once below by first unmet target. Select a count for examples. These are proposed experiments. Recheck on unseen models before promotion.',
          f'{len(rows)} 道题中有 {counts["closed"]} 道已有可核验的定论。其余 {total} 道按首个未达到的目标各归一类。点击可查看具体题目。以下是建议实验，合入前还需在未参与开发的新题上复测。')}</p>
      <aside><b>{t("Proposed acceptance criteria", "建议验收目标")}</b><p>{priority}</p>
        <p>{latency}</p><div class="costs">
        <button data-pick="copt-quality">{t("Inspect cost misses", "查看成本落后题")} ↘</button>
        <button data-pick="copt-lp_fast">{t("Inspect slow LPs", "查看一秒内未达标题")} ↘</button>
        </div></aside>
      <div class="cards">{''.join(cards)}</div>'''
    return block('next', '02', t('Next experiments', '改进计划'), title, content, inline)


def families(lang, data, inline=False):
    t = gap_chart.words(lang)
    scope = []
    screens = gap_families.scope(current=True)
    screen, total = screens['mip']['done'], screens['mip']['total']
    admitted = json.loads((DATA.parent/'rsi-v56/summary.json').read_bytes())['reader']['v56']['read']
    for key, s in screens.items():
        value = t('No CLI', '无 CLI') if s['done'] is None else f'{s["done"]}/{s["total"]}'
        bar = '' if s['done'] is None else f'<i style="width:{s["done"]*100/s["total"]:.2f}%"></i>'
        extra = f' · <a href="{SRC+s["extra_path"]}">XML100</a>' if 'extra_path' in s else ''
        scope.append(f'''<tr><th><a href="{SRC+s["path"]}">{s["name"].split(" + ")[0]}</a>{extra}</th>
          <td><strong>{value}</strong><div class="meter">{bar}</div></td><td>{s["note"][lang]}</td></tr>''')
    more = []
    kinds = dict(screen=t('Size screen', '规模筛查'), release=t('Release', '发布版'), research=t('Research', '研究版'))
    for item in data['families']:
        metrics = ''.join(f'<li><span>{kinds[m["kind"]]} · {m["label"][lang]}</span> '
                          f'<b>{m["done"]}/{m["total"]} {m["unit"][lang]}</b></li>' for m in item['metrics'])
        links = ' · '.join(f'<a href="{SRC + src["path"]}">{src["label"][lang]}</a>' for src in item['sources'])
        more.append(f'''<details><summary><b>{item['title'][lang]}</b> {item["headline"][lang]}</summary>
            <small>{item["status"][lang]}</small><ul>{metrics}</ul><p>{item["gap"][lang]}</p><p>{item["action"][lang]}</p>
            <small>{links}</small></details>''')
    coverage = f'''
      <p>{t(f'Of {total} MIPLIB models, {screen} fit the v61 row and column limits. Reading the files also depends on their size, syntax and number of nonzeros. The earlier v56 reader accepted {admitted} models. Only LP and MILP were timed against commercial software.',
            f'MIPLIB 共 {total} 题，{screen} 题符合 v61 的行列上限。能否读入还取决于文件大小、语法和非零项数。早期的 v56 实际读入 {admitted} 题。只有 LP 和 MILP 做过本页的商业求解器同题计时。')}</p>
      <div class="box"><div class="scroll"><table class="sizes"><thead><tr>
      <th>{t('Catalogue', '题库')}</th><th>{t('At most','最多符合')}</th><th>{t('Screen', '筛查条件')}</th></tr></thead>
      <tbody>{''.join(scope)}</tbody></table></div>
      <h3>{t('Other problem families · archived evidence', '其他四类问题 · 展开查看已有证据')}</h3>{''.join(more)}</div>
      '''
    features = f'''
      <p>{t('Compare the documented COPT 9.0 interfaces with public commands and model types at the tested revision. A missing switch says nothing about internal routines or their speed.',
            '按 COPT 9.0 官方手册，对照实测版本公开的命令与模型类型。缺少公开入口不能用来推断内部算法是否存在或运行快慢。')}</p>
      <div class="box">{gap_features.render(lang)}</div>'''
    return (block('scope', '03', t('Coverage', '能力边界'),
                  t('Which problems fit the current limits?', '六类优化问题中，哪些超过了当前规模限制？'), coverage, inline)
            + block('features', '04', t('Product features', '产品功能'),
                    t('What does the CLI still lack?', '与商用产品相比，CLI 还缺什么？'), features, inline))


def endpoint(lang, result):
    t = gap_chart.words(lang)
    if not result['licensed']:
        return t('License limit', '许可受限')
    if result['reason']:
        return {'file_limit': t('File too large', '文件超限'), 'dimension_limit': t('Size limit', '规模超限'),
                'unsupported_bound': t('Bounds syntax', '变量界格式')}[result['reason']]
    if result['infeasible']:
        return t('Infeasible', '不可行')
    if result['optimal']:
        title = t('Optimal', '最优')
    elif result['point']:
        title = t('Feasible', '可行')
    elif result['points']:
        title = t('Some runs only', '部分有解')
    elif result['bounded']:
        title = t('Bound only', '仅有界')
    elif 'wall_limit' in result['status'] or 'time_limit' in result['status']:
        title = t('Time limit', '超时')
    else:
        title = t('No claim', '无结论')
    value = ''
    if result['upper'] is not None:
        value = f' {float(result["upper"]):.7g}'
    if result['lower'] is not None and not result['optimal']:
        value += f'<small>{t("Bound","下界")} {float(result["lower"]):.7g}</small>'
    return title + value


def filters(lang, data, rows):
    t = gap_chart.words(lang)
    picks = {'': t('All models', '全部题目'), 'lp': 'Netlib', 'all': 'MIPLIB',
             'base': t('Original MILPs', '原有 MILP'), 'expanded': t('Larger MILPs', '新增大题'),
             'refused': t('COPT license limit', 'COPT 许可受限'), 'unstable': t('OA status changed', 'OA 状态波动')}
    picks.update({'stage-' + k: v[0] for k, v in stages(lang).items() if k in data['stages']})
    members = {r['name']: [r['cohort'], 'all' if r['family'] == 'mip' else 'lp', 'stage-' + r['stage']]
               for r in rows}
    for r in rows:
        if not r['copt']['licensed']:
            members[r['name']].append('refused')
        if r['oa']['unstable']:
            members[r['name']].append('unstable')
    for peer, name in gap_chart.names(lang).items():
        record = data['comparisons'][peer]
        for metric, item in record['metrics'].items():
            for side, label in [('behind', t('OA missed', '仅对照达标')), ('ahead', t('OA only', '仅 OA 达标'))]:
                if not item[side]:
                    continue
                key = f'{peer}-{metric}' + ('' if side == 'behind' else '-ahead')
                picks[key] = f'{name} · {gap_chart.labels(lang)[metric]} · {label}'
                for model in item[side]:
                    members[model].append(key)
        for key, label in costs(lang).items():
            if record.get('cost', {}).get(key):
                picks[f'{peer}-{key}'] = f'{name} · {label}'
                for r in rows:
                    if r[peer + '_cost'] == key:
                        members[r['name']].append(f'{peer}-{key}')
    counts = Counter(k for keys in members.values() for k in set(keys))
    counts[''] = len(rows)
    options = ''.join(f'<option value="{key}">{label} ({counts[key]})</option>' for key, label in picks.items())
    return members, options


def costs(lang):
    t = gap_chart.words(lang)
    return dict(win=t('OA cheaper', 'OA 成本低'), tie=t('Tied', '成本持平'), loss=t('OA costlier', 'OA 成本高'),
                oa_only=t('OA alone feasible', '仅 OA 稳定有解'), peer_only=t('Peer alone feasible', '仅对照稳定有解'),
                neither=t('Neither consistently feasible', '双方均未稳定有解'))


def explorer(lang, data, rows, inline=False):
    t = gap_chart.words(lang)
    members, options = filters(lang, data, rows)
    results = []
    for r in rows:
        name = escape(r['name'])
        ref = t('Infeasible', '不可行') if r['reference'] == 'inf' else (
            '—' if r['value'] is None else f'{float(r["value"]):.7g}')
        cells = ''.join(f'<td>{endpoint(lang, r[e])}<small>{r[e]["median_ms"]:g} ms</small></td>'
                        if r[e]['licensed'] else f'<td>{endpoint(lang, r[e])}</td>' for e in gap_scores.ENGINES)
        err = r['oa']['error']
        quality = '—' if err is None else f'{float(err)*100:.3g}%'
        tags = ' '.join(sorted(set(members[r['name']])))
        results.append(f'''<tr data-tags="{tags}" data-name="{name}"><th scope="row">{name}
          <small>{'LP' if r['family']=='lp' else 'MILP'} · {r["variables"]} × {r["constraints"]}</small></th>
          <td>{ref}</td>{cells}<td>{quality}</td><td>{stages(lang)[r["stage"]][0]}</td></tr>''')
    prefix = '../comparison/' if inline else ''
    download = f'<a href="{prefix}models.csv" download>{t("Download CSV", "下载逐题 CSV")} ↓</a>'
    title = t(f'Search and filter all {len(rows)} models', f'搜索和筛选全部 {len(rows)} 道题')
    content = f'''
      <div class="box"><div class="controls">
      <select id="pick" aria-label="{t('Filter models','筛选题目')}">{options}</select>
      <input type="search" id="search" aria-label="{t('Model name','题目名称')}" placeholder="{t('Model name','搜索题名')}">
      <button id="clear">{t('Reset', '重置')}</button><output id="count">{len(rows)} / {len(rows)}</output></div>
      <p class="note">{t('Columns × rows. Worst cost and weakest bound over repeats, median wall time. An optimal result has matching bounds within the solver’s tolerance. OA error is the scaled distance to the reference. Times on rejections measure input handling.',
         '题名下为列数 × 行数。显示各次中最高成本、最弱下界和耗时中位数。最优时上下界在各自容差内相等。OA 误差按参考值归一化。拒收耗时只反映读入过程。')}</p>
      <div class="scroll ledger" tabindex="0"><table><thead><tr><th>{t('Model', '题名')}</th><th>{t('Reference', '参考值')}</th>
        <th class="oa">OA</th><th>COPT</th><th>HiGHS</th><th>{t('OA error', 'OA 误差')}</th><th>{t('OA next step', 'OA 下一步')}</th>
        </tr></thead><tbody>{''.join(results)}</tbody></table>
        <p id="empty" hidden>{t("No matching models. Clear the filters and try again.", "没有符合条件的题目，请重置筛选。")}</p>
      </div></div>'''
    return block('cases', '05', t('Model explorer', '逐题结果'), title, content, inline, download)


def methodology(lang, data, inline=False):
    t = gap_chart.words(lang)
    v = data['versions']
    prefix = '../comparison/' if inline else ''
    links = [(f'{REPO}tree/{data["git"]}', data['git'][:7]),
             (SRC+'docs/comparison/'+t('README.md','README.zh-CN.md'), t('Reproduce', '复现方法')),
             (prefix + 'summary.json', t('Summary JSON', '汇总 JSON')), (prefix + 'models.csv', t('Models CSV', '逐题 CSV')),
             (prefix + CHARTS[lang], t('Chart SVG', '雷达图 SVG')), (REPO+'tree/main/docs/comparison', t('Trials & proofs', '原始记录与证书')),
             (SRC+'tools/project/gap_scores.py', t('Scoring code', '计分代码'))]
    source = '<a href="https://miplib.zib.de/">MIPLIB 2017</a>'
    archive = f'<a href="{SRC}docs/rsi-v19/results.csv">v19</a> + <a href="{SRC}docs/rsi-v38/reference.csv">v38</a>'
    content = f'''
      <p>{t(f'Release CLI {v["oa"]} in default MPS mode uses HiGHS for continuous relaxations. Integer search via --hybrid was off. COPT {v["copt"]} ran in size-limited mode. HiGHS {v["highs"]} also ran independently as an open-source baseline. The tested models include development cases. These results cannot establish the global state of the art.',
          f'Release CLI {v["oa"]} 用默认 MPS 模式，由 HiGHS 求连续松弛。未开 --hybrid 整数搜索。COPT {v["copt"]} 有许可规模限制。HiGHS {v["highs"]} 也单独作为开源基线运行。样本包含开发时用过的题，无法推断全球 SOTA 排名。')}</p>
      <p>{t('Apple M2 Pro, one solver thread per process, three queues per engine with overlapping campaigns. Two cold starts per LP and three per MILP. The 10 s wall limit includes startup, parsing and return, including OA export. Peer workers reserve 0.5 s for shutdown. Input staging and separate proof replay are outside the clock. Timings depend on competing load. Medians use per-model medians.',
          'Apple M2 Pro，每个进程求解单线程，各引擎三队列，测试时段有重叠。LP 冷启动两次，MILP 三次。10 秒墙钟包括启动、解析和返回，OA 计入证书导出。对照程序为退出预留 0.5 秒。输入准备和独立复验不计时。负载会影响速度，耗时先逐题取中位数，再跨题取中位数。')}</p>
      <p>{t(f'Frozen {source} references ({archive}) were used only after solving. LP references are earlier exact certificates where available. The 1% test uses |x − r| / max(1, |r|) ≤ 0.01. Use the published optimum as r for cost and bound, and the solver’s own cost for the gap between its endpoints. An objective tie uses the same scale with the peer cost as r and a threshold of 10⁻⁶.',
          f'{source} 的冻结参考值（{archive}）只在求解后用于评分。LP 参考值来自已有的精确证书，缺失处留空。1% 指 |x − r| / max(1, |r|) ≤ 0.01。解和下界对照公开最优值 r，自身上下界差用本方成本作 r。目标值持平取对照方成本为 r，阈值为 10⁻⁶。')}</p>
      <p>{t(f'All {data["proofs"]} distinct OA certificates were replayed on original inputs. This verifies individual claims. It leaves whole-program equivalence between Rust, Python and Lean open. Peer optima use numerical tolerances. No peer certificate is assumed.',
          f'OA 去重后的 {data["proofs"]} 份证书均在原始输入上回放通过。验证范围是这些实例的结论，Rust、Python 与 Lean 整个实现的等价性仍待证明。对照方按数值容差报告，未声称其结果带精确证书。')}</p>
      <div class="downloads">{''.join(f'<a href="{p}">{label} ↗</a>' for p, label in links)}</div>'''
    return block('method', '06', t('Method', '验证方法'),
                 t('What this test establishes', '如何复核，结论适用到哪里'), content, inline)


def page(lang, data, rows):
    t = gap_chart.words(lang)
    title = t('How close are we to COPT?', '离 COPT 还有多远？')
    links = [('final-eval', t('Final evaluation','全量终评')), ('compare', t('Comparison','同题对照')), ('scale', t('Scale','规模')),
             ('next', t('Next steps','下一步')), ('scope', t('Coverage','能力')), ('features', t('Features','功能')),
             ('cases', t('Models','逐题')), ('method', t('Method','方法'))]
    intro = t('LP coverage is close. Integer solutions need work.', '线性规划接近，<span>大规模整数题差距明显</span>')
    return f'''<!doctype html>
<html lang="{t('en','zh-CN')}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} · Optimize Anything</title><link rel="stylesheet" href="dashboard.css">
<script src="dashboard.js" defer></script></head><body id="oa-dashboard">
<header><div class="wrap"><a class="brand" href="{SITE + t('', 'zh.html')}">← Optimize Anything</a>
<nav>{''.join(f'<a href="#{k}">{v}</a>' for k, v in links)}</nav>
<a href="{t(PAGES['zh'],PAGES['en'])}">{t('中文','English')}</a></div></header>
<main class="wrap"><div class="hero">
<div class="kicker">{title} &nbsp; / &nbsp; {data['date']} <span>· {t("v38 regression panel · Development diagnostics", "v38 回归测试 · 开发诊断")} · {len(rows)} {t("models","题")} · {data['trials']:,} {t("attempts","次尝试")} · 10 s</span></div>
<h1>{intro}</h1><p>{findings(lang,data)}</p></div>
{final_standard.render(lang, SRC)}
{batch_study(lang)}
{core_study(lang)}
{adaptive_study(lang)}
{tree_study(lang)}
{cover_study(lang)}
{compare(lang,data)}
{joint_study(lang)}
{challenge(lang)}
{size_table(lang,data)}
{roadmap(lang,data,rows)}
{families(lang,data)}
{explorer(lang,data,rows)}
{methodology(lang,data)}
<footer><a href="#compare">↑ {t("Back to comparison","回到对照图")}</a></footer></main></body></html>'''


def build(check=False):
    data, rows = gap_scores.score()
    files = {'summary.json': json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False),
             'models.csv': gap_scores.export(rows)}
    for lang in PAGES:
        files[CHARTS[lang]] = gap_chart.chart(lang, 'copt', data['comparisons']['copt'], standalone=True)
        files[PAGES[lang]] = page(lang, data, rows)
    for filename, content in files.items():
        path = DATA / filename
        new = content.rstrip() + '\n'
        if not path.exists() or path.read_text() != new:
            if check:
                raise SystemExit(f'Stale {path.name}. Run python3 tools/project_page.py')
            path.write_text(new)
    return data, rows
