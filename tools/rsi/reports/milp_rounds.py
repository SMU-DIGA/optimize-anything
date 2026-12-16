"""Show the two MIPLIB experiments with their own splits and timing methods."""
import csv
import json
from pathlib import Path
from statistics import median

DATA = Path(__file__).resolve().parents[3]/'docs/rsi-v12'
QUALITY = DATA.parent / 'rsi-v14'


def read():
    summary = json.loads((DATA/'summary.json').read_bytes())
    if summary['attempts'] != 252 or summary['by_split']['held_out']['v12']['n'] != 11:
        raise ValueError('Review MIPLIB coverage and splits')
    return summary


def quality():
    summary = json.loads((QUALITY/'summary.json').read_bytes())
    counts = {'held_out': 9, 'related': 5, 'regression': 28}
    for version in ('v12', 'v13', 'v14'):
        groups = summary['by_split']
        if ({key: part[version]['n'] for key, part in groups.items()} != counts
                or summary['total'][version]['n'] != sum(counts.values())):
            raise ValueError('Review rounds 13–14 MIPLIB coverage and splits')
    return summary


def _row(lang, report, group, i, field, label, detail):
    old, new = group[f'v{i-1}'], group[f'v{i}']
    a, b, n = old[field], new[field], new['n']
    delta = f'{b-a:+d}'.replace('-', '−') if b != a else '0'
    loss = ' class="oa-loss"' if a > b else ''
    caption = f'All {n} models' if lang == 'en' else f'全部 {n} 题'
    return f'''<a class="oa-row oa-proof" data-round="{i}" href="{report}#round-{i}">
          <span class="oa-version">v{i}</span><span><b>{label}</b><small>{detail}</small></span>
          <span class="oa-bar">{a} → {b} / {n}
            <span aria-hidden="true"><i style="width:{100*min(a,b)/n:.3f}%"></i><i{loss} style="width:{100*abs(b-a)/n:.3f}%"></i></span>
          </span><strong{loss}>{delta}</strong>
          <span class="oa-cost">{old['median_ms']:.0f} → {new['median_ms']:.0f} ms<small>{caption}</small></span>
          <span aria-hidden="true">↗</span></a>'''


def overview(lang, report):
    def t(en, zh):
        return en if lang == 'en' else zh

    summary = read()
    group = summary['by_split']['held_out']
    rows = []
    for i, field, label in [
            (11, 'bounded', t('Certified lower bounds', '有可核验下界')),
            (12, 'feasible', t('Verified feasible solutions', '有整数可行解'))]:
        rows.append(_row(lang, report, group, i, field, label, f"{t('vs', '对照')} v{i-1}"))
    extra = len(summary['v11']['gains'])
    return f'''<div class="oa-row oa-proof oa-labels">
        <h3>{t('MIPLIB · 11 held-out models', 'MIPLIB · 11 道留出题')}
          <small class="oa-compact-note">{t('Coverage · Median runtime including failures','覆盖题数 · 含失败的耗时中位数')}</small></h3>
        <span>{t('Coverage', '覆盖 / 总数')}</span><span>{t('Gain', '增量')}</span>
        <span>{t('Median runtime', '耗时中位数')}</span>
      </div>
      {''.join(rows)}
      <p class="oa-foot">{t(f'On {extra} models v11 improved on variable bounds alone. None of the six new solutions reached the reference optimum. Times include startup and failed attempts.',
           f'v11 有 {extra} 题的下界强于只用变量界的结果。v12 的 6 个新解均未达到参考最优值。耗时包含启动和失败尝试。')}
        <a href="{report}#round-12">{t('All 28 models and timing by size', '查看全部 28 题和分规模耗时')} →</a></p>'''


def quality_overview(lang, report):
    def t(en, zh):
        return en if lang == 'en' else zh

    summary = quality()
    group = summary['by_split']['regression']
    held = summary['by_split']['held_out']['v14']
    with (QUALITY/'results.csv').open(newline='') as stream:
        errors = {(r['name'], r['engine']): float(r['scaled_error']) for r in csv.DictReader(stream)
                  if r['split'] == 'regression' and r['scaled_error']}
    original = [name for name, engine in errors if engine == 'v12']
    if len(original) != group['v12']['feasible']:
        raise ValueError('A v12 solution lacks a reference optimum')
    trend = ' → '.join(f'{median(errors[name, v] for name in original):.2%}' for v in ('v12','v13','v14'))
    rows = []
    for i, label in [(13, t('Discrete local search', '离散局部搜索')),
                     (14, t('Continuous LP refinement', '连续松弛再优化'))]:
        decision = summary[f'v{i}']
        result = t('Passed', '通过') if decision['passed'] else t('Missed', '未通过')
        gains = len(decision['gains'])
        detail = t(f'{result} · Gains on {gains}/9 held out vs v{i-1}',
                   f'{result} · 比 v{i-1} 改善了 {gains}/9 道留出题')
        rows.append(_row(lang, report, group, i, 'within_1pct', label, detail))
    return f'''<div class="oa-row oa-proof oa-labels">
        <h3>{t('MIPLIB · 28 regression models', 'MIPLIB · 28 道回归题')}
          <small class="oa-compact-note">{t('Within 1% of reference · Cumulative median time','距参考值 1% 以内 · 累计耗时中位数')}</small></h3>
        <span>{t('Within 1% of ref.', '距参考值 ≤ 1%')}</span><span>{t('Gain', '增量')}</span>
        <span>{t('Cumulative median', '累计耗时中位数')}</span>
      </div>
      {''.join(rows)}
      <p class="oa-foot">{t(f'On the {len(original)} regression models with a v12 solution, median deviation from the reference fell across the three stages (<b>{trend}</b>). Times include earlier stages. Acceptance was based on held-out improvements and preserving all previous solutions and bounds. On held-out models, v14 found {held["feasible"]} solutions, with {held["within_1pct"]} within 1% of the reference.',
            f'在 v12 已找到解的 {len(original)} 道回归题上，与参考最优值的偏差中位数逐轮下降（<b>{trend}</b>）。耗时包含前面各阶段。验收看留出题的改善，同时要求保住全部题的解质量和下界。v14 在留出题中找到 {held["feasible"]} 个可行解，其中 {held["within_1pct"]} 个距参考值 1% 以内。')}
        <a href="{report}#round-13">{t('Results for all 42 models', '查看全部 42 题')} →</a></p>'''


def downloads(lang, version):
    def t(en, zh):
        return en if lang == 'en' else zh

    path = f'rsi-v{version}/'
    guide = 'https://github.com/SMU-DIGA/optimize-anything/blob/main/docs/' + path + t('README.md','README.zh-CN.md')
    extra = {12: ('reference.csv', t('v38 comparison', 'v38 参考值')),
             23: ('heldout.csv', t('XML100 sample', 'XML100 留出题'))}.get(
                 version, ('feedback.json', t('Input scorecard', '本轮输入记分卡')))
    links = ' · '.join(f'<a href="{path}{file}" download>{label}</a>' for file, label in [
        ('results.csv', t('Per model','逐题结果')), ('protocol.json', t('Protocol','实验协议')),
        extra, ('run.json', t('Versions','版本')), ('summary.json', t('Summary','汇总')),
        ('trials.jsonl.gz', t('Trials','计时记录')), ('proofs.jsonl.gz', t('Certificates','证书'))])
    return f'''<p class="note"><a href="{guide}">{t('Methods and reproduction','方法和复现')}</a> · {links}</p>'''


def evidence(lang):
    def t(en, zh):
        return en if lang == 'en' else zh

    summary = read()
    groups = summary['by_split']
    a, b = groups['held_out']['v11'], groups['held_out']['v12']
    gains = len(summary['v11']['gains'])
    rows = []
    for key, label in [('held_out',t('Held out','留出题')), ('related',t('Related','同系列')),
                       ('regression',t('Regression','回归题')), ('total',t('All','合计'))]:
        part = groups[key] if key != 'total' else summary['total']
        def series(metric):
            return ' → '.join(str(part[e][metric]) for e in ('v10','v11','v12'))
        rows.append(f'''<tr><th scope="row">{label} · {part["v12"]["n"]}</th>
          <td>{series("bounded")}</td><td>{series("feasible")}</td><td>{series("optimal")}</td>
          <td>{part["v12"]["median_ms"]:.0f} ms</td></tr>''')
    def outcome(v):
        return t('Passed', '通过') if summary[v]['passed'] else t('Missed', '未通过')
    chart = t('curves.svg', 'curves.zh-CN.svg')
    path = 'rsi-v12/'
    return f'''<section class="v5-result" id="round-11">
      <h3>{t('Round 11 · How low could the cost go?', '第 11 轮 · 成本最低可能是多少？')}</h3>
      <p class="lede">{t(f'On 11 held-out MIPLIB models, v11 returned {a["bounded"]} finite lower bounds. Of these, {gains} were stronger than using variable limits alone and {a["box_only"]} used only those limits. These bounds do not establish that a feasible solution exists.',
           f'在 11 道 MIPLIB 留出题中，v11 给出 {a["bounded"]} 个有限下界。其中 {gains} 个比单用变量界更强，{a["box_only"]} 个仅来自变量界。有下界仍不能确定可行解存在。')}</p>
      <p>{t('HiGHS solves the continuous relaxation. We reconstruct rational row prices, account for every residual coefficient and round up only when the objective has a known discrete step.',
           'HiGHS 求连续松弛。我们恢复有理数对偶乘子，逐列计入残差，只在目标值的离散步长已知时向上取整。')}</p>
      <p class="note">{t('Target · At least one new bound beyond variable limits.','门槛为至少新增一个强于单用变量界的下界。')} <b>{outcome('v11')}</b></p>
      <h3 id="round-12">{t('Round 12 · Can we construct a feasible plan?', '第 12 轮 · 能找到满足整数约束的方案吗？')}</h3>
      <p class="lede">{t(f'We fix sets of near-integer variables, solve smaller continuous problems and check every original constraint exactly. On the same 11 models, v12 found {b["feasible"]} feasible solutions and proved {b["optimal"]} optima.',
           f'逐批固定接近整数的变量，重解连续问题，按原始约束精确核验。在同一批 11 题上，v12 找到 {b["feasible"]} 个可行解，证明了 {b["optimal"]} 题最优。')}</p>
      <p class="note">{t('Target · At least one new feasible solution. Neither round may lose or weaken an earlier endpoint on any run.',
           '门槛为至少新增一个可行解。两轮都要求全部题目每次运行均保住上一版的解质量和下界。')} <b>{outcome('v12')}</b></p>
      <p class="note">{t('For sp150x300d the new solution cost 70 against the reference 69, but the verified lower bound was only 5. For ran14x18-disj-8 the cost was 12,254 against 3,712. All six new solutions missed the reference optimum.', 'sp150x300d 的新解成本为 70，参考最优值为 69，但我们只能证明下界为 5。ran14x18-disj-8 的成本为 12,254，参考最优值为 3,712。留出题上的 6 个新解均未达到参考最优值。')}</p>
      <div class="table-scroll"><table><thead><tr><th>v10 → v11 → v12</th>
        <th>{t('Finite bounds','有限下界')}</th><th>{t('Feasible','可行解')}</th>
        <th>{t('Proved optimal','已证最优')}</th><th>{t('v12 median','v12 中位耗时')}</th>
      </tr></thead><tbody>{''.join(rows)}</tbody></table></div>
      <p class="note">{t('All 28 of 240 models within 1,024 variables and 2,048 rows. The 13 earlier models and four related names are separate from the 11 held out for both rounds. Three cold runs per version, one thread, 10 s per run. All three must pass. Table times include failed attempts and exclude offline replay. They do not measure speed to a shared target. No commercial solver ran on this panel.',
         '240 题中，28 题满足变量不超过 1,024、约束不超过 2,048。13 道旧题、4 道同系列题和两轮共用的 11 道留出题分开计分。每版单线程冷启动三次，每次限时 10 秒，全部通过才计数。表中耗时含失败，不含离线复验，无法比较达到同一目标的速度。这组题没有商业求解器对照。')}</p>
      <p class="note"><a href="{path}{chart}">{t('Open full chart','放大查看图表')} ↗</a> · {t('The chart times cover only models with verified solutions on all three runs.', '图中耗时只统计三次都返回可核验可行解的题。')}</p>
      <a href="{path}{chart}"><img style="width:100%;max-width:900px" loading="lazy" src="{path}{chart}" alt="{t('MIPLIB progress and time by size', 'MIPLIB 逐轮进展和分规模耗时')}"></a>
      {downloads(lang, 12)}
    </section>'''


def quality_evidence(lang):
    def t(en, zh):
        return en if lang == 'en' else zh

    summary = quality()
    groups = summary['by_split']
    chart = 'rsi-v14/' + t('curves.svg', 'curves.zh-CN.svg')
    with (QUALITY/'results.csv').open(newline='') as stream:
        example = {r['engine']: r for r in csv.DictReader(stream) if r['name'] == 'tr12-30'}
    costs = ' → '.join(f'{int(example[v]["cost"]):,}' for v in ('v12','v13','v14'))
    error = float(example['v14']['scaled_error'])

    def decision(i):
        record = summary[f'v{i}']
        gains, regression = len(record['gains']), len(record['improved_by_split']['regression'])
        status = t('Passed', '通过') if record['passed'] else t('Missed', '未通过')
        return t(f'<b>{status}</b> · Compared with v{i-1}, v{i} improved {gains} of 9 held-out models and {regression} of 28 regression models.',
                 f'<b>{status}</b> · 与 v{i-1} 相比，v{i} 在 9 道留出题中改善了 {gains} 道，在 28 道回归题中改善了 {regression} 道。')

    rows = []
    for key, label in [('held_out', t('Held out','留出题')), ('related', t('Related','同系列')),
                       ('regression', t('Regression','回归题')), ('total', t('All','合计'))]:
        part = groups[key] if key != 'total' else summary['total']
        cells = []
        for field in ('feasible', 'within_1pct', 'bounded', 'certified_1pct', 'optimal', 'median_ms'):
            values = [part[e][field] for e in ('v12', 'v13', 'v14')]
            cells.append('<td>' + ' → '.join(f'{v:.0f}' for v in values) + '</td>')
        rows.append(f'''<tr><th scope="row">{label} · {part["v14"]["n"]}</th>{''.join(cells)}</tr>''')

    return f'''<section class="v5-result" id="round-13">
      <h3>{t('Round 13 · Can local moves lower the cost?', '第 13 轮 · 局部调整能降低成本吗？')}</h3>
      <p class="lede">{t('The v12 scorecard flagged 15 solutions more than 1% from the reference and seven models without a verified solution. We kept all 28 models for regression and added 14 larger ones. Five might share a source or application with earlier models. We reserved the other nine for acceptance tests.',
            'v12 的记分卡显示，15 个解与参考值相差超过 1%，另有 7 题没有可核验的解。原 28 题全部用作回归测试。新增的 14 道较大题中，有 5 道可能与旧题同源或应用相近，另 9 道留作验收。')}</p>
      <p>{t('v13 avoids conflicts in packing models and tries single-variable moves and binary exchanges. Each proposed solution must pass an exact check against the original constraints.',
            'v13 在装填问题中避开互相冲突的选项，也尝试单变量调整和二元变量交换。每个候选解都须按原始约束用精确算术核验。')} {decision(13)}</p>
      <h3 id="round-14">{t('Round 14 · Can reoptimizing the LP improve the solution?', '第 14 轮 · 重解连续松弛能进一步改善解吗？')}</h3>
      <p>{t('v14 builds on v13. It changes bounds on integer variables and reuses a simplex basis to solve nearby continuous relaxations. HiGHS only solves continuous problems.',
            'v14 接着 v13 搜索。调整整数变量的界后，复用单纯形基重解相近的线性松弛。HiGHS 仅用于连续问题。')} {decision(14)}</p>
      <p>{t(f'On the held-out model <code>tr12-30</code>, costs fell across the three stages from v12 to v14 ({costs}). The final solution was still {error:.2%} above the reference optimum.',
            f'留出题 <code>tr12-30</code> 的成本从 v12 到 v14 逐步下降（{costs}），最终仍比参考最优值高 {error:.2%}。')}</p>
      <p class="note">{t('Each stage needs a cheaper solution or a first solution on the same held-out model in all three runs. Every run must finish and preserve all previous solutions and bounds, including the published v12 results.',
            '每个阶段都须在同一道留出题上连续三次降低成本或首次找到解。所有运行均须顺利完成，并保住此前的解质量和下界，包括已公布的 v12 结果。')}</p>
      <div class="table-scroll"><table><thead><tr><th>v12 → v13 → v14</th>
        <th>{t('Feasible','可行解')}</th><th>{t('Within 1% of ref.','距参考值 ≤ 1%')}</th>
        <th>{t('Finite bounds','有限下界')}</th><th>{t('Certified gap ≤ 1%','核验差距 ≤ 1%')}</th>
        <th>{t('Proved optimal','已证最优')}</th>
        <th>{t('Median time (ms)','耗时中位数（毫秒）')}</th>
      </tr></thead><tbody>{''.join(rows)}</tbody></table></div>
      <p class="note">{t('We compare the worst verified cost with the MIPLIB v38 optimum after the run. The certified gap uses only the verified cost U and lower bound L. It is (U − L) / max(1, |U|). Equality proves optimality.',
            '计时结束后用三次中最差的核验成本对照 MIPLIB v38 最优值。核验差距只用已核验的成本 U 和下界 L 计算，公式为 (U − L) / max(1, |U|)。两者相等才算证明最优。')}</p>
      <p class="note">{t('Each cold process runs all three stages on one thread within 10 seconds. Times accumulate from launch to each checked output. Internal v12 progress is hidden. Offline replay is separate.',
            '每次冷启动后单线程依次运行三个阶段，合计限时 10 秒。时间从启动累计到各阶段交出结果，v12 内部进展不可见，离线复验另计。')}</p>
      <a href="{chart}"><img style="width:100%;max-width:900px" loading="lazy" src="{chart}" alt="{t('MIPLIB solution quality and cumulative time', 'MIPLIB 解质量和累计耗时')}"></a>
      {downloads(lang, 14)}
    </section>'''
