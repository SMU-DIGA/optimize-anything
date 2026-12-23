"""Comparable RSI results shared by both public pages and both reports."""
import csv
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR
from html import escape
import json
from pathlib import Path

from . import ledger, milp_rounds, peer_comparison, public_rounds, release, round_chart, timing

DOCS = Path(__file__).resolve().parents[3] / 'docs'


def rows(filename):
    with (DOCS / filename).open(newline='') as stream:
        return list(csv.DictReader(stream))


def summary(version, subdir=''):
    return json.loads((DOCS / f'rsi-v{version}' / subdir / 'summary.json').read_bytes())


def history():
    """Require all four attempts on the same 11 models. No LP extrapolation to v7."""
    original = rows('scaling/commercial/matched.csv')
    replay = rows('scaling/commercial/round4.csv')
    models = {r['name'] for r in rows('rsi-v6/results.csv') if r['panel'] in ('netlib7', 'mip4')}

    def counts(records, engine):
        runs = {model: [] for model in models}
        for r in records:
            if r['engine'] == engine:
                runs[r['name']].append(r)
        if len(models) != 11 or any({r['repeat'] for r in sample} != set('1234') or len(sample) != 4
                                    for sample in runs.values()):
            raise ValueError('Incomplete history for ' + engine)
        return (sum(all(r['checked_objective'] for r in sample) for sample in runs.values()),
                sum(all(r['reference_hit'] == 'True' for r in sample) for sample in runs.values()))

    matched = summary(6)['panels']['matched11']
    series = [counts(original, 'product'), counts(original, 'v3'), counts(replay, 'v4')]
    series.extend((matched[engine]['checked'], matched[engine]['hit']) for engine in ('v5', 'v6', 'copt'))
    if series != [(3, 1), (3, 2), (5, 2), (5, 2), (11, 7), (11, 8)]:
        raise ValueError('Review the claims about the shared 11 models')
    return series


def _line(metric, labels, samples, total, message, target=None):
    """A fixed denominator per series. The optional dashed line is a matched COPT score."""
    description = ', '.join(f'{label} {value}/{total}' for label, value in zip(labels, samples, strict=True))
    points, dots = [], []
    for i, (label, value) in enumerate(zip(labels, samples)):
        x, y = 42 + 376*i//(len(labels)-1), 188 - 154*value/total
        points.append(f'{x},{y:.2f}')
        dots.append(f'<circle cx="{x}" cy="{y:.2f}" r="5" fill="#8df0bf" stroke="#103d36" stroke-width="2"/>'
                    f'<text x="{x}" y="{y-13:.2f}" font-weight="700" fill="white">{value}</text>'
                    f'<text x="{x}" y="213" fill="#c7dbd7">{label}</text>')
    rule = ''
    if target is not None:
        level = 188 - 154*target/total
        rule = (f'<path d="M20 {level:.2f}H442" stroke="#ffd096" stroke-width="2" stroke-dasharray="6 5"/>'
                f'<text x="22" y="{level-11:.2f}" fill="#ffd096" text-anchor="start">COPT · {target}/{total}</text>')
        description += f', COPT {target}/{total}'
    return f'''<div class="oa-plot oa-{metric}">
      <svg viewBox="0 0 462 225" role="img" aria-label="{description}" font-size="16" text-anchor="middle">
        <path d="M20 188H442 M20 137H442 M20 85H442 M20 34H442" stroke="#375e56" fill="none"/>
        {rule}<polyline points="{' '.join(points)}" stroke-width="3" stroke="#8df0bf" fill="none"/>
        {''.join(dots)}
      </svg>
      <p>{message}</p>
    </div>'''


def _switch(key, title, choices, plots, note):
    radios = ''.join(f'<input type="radio" id="oa-{metric}" name="{key}"{" checked" if i == 0 else ""}>'
                     f'<label for="oa-{metric}">{label}</label>'
                     for i, (metric, label) in enumerate(choices))
    return f'''<div class="oa-history" id="{key}">
      <h2>{title}</h2>
      <div class="oa-switch" role="group" aria-label="{title}">{radios}{''.join(plots)}</div>
      <small>{note}</small>
    </div>'''


def original_comparison(lang):
    def t(en, zh):
        return en if lang == 'en' else zh

    labels = [t('Old CLI', '原 CLI'), 'v3', 'v4', 'v5', 'v6']
    points, matches = zip(*history())
    charts = [
        _line('feasible', labels, points[:-1], 11,
              t('v6 returned a feasible solution on all 11, matching COPT.',
                'v6 和 COPT 都在 11 题上交出了核验通过的可行解。'), points[-1]),
        _line('matches', labels, matches[:-1], 11,
              t('v6 matched 7 targets, COPT 8. All solvers missed the old SCAGR7 target.',
                'v6 有 7 题达到参考值，COPT 有 8 题。各家均未命中 SCAGR7 的旧参考值。'), matches[-1])]
    return _switch('original-panel', t('The original 11 problems', '原始 11 道公开题'),
                   [('points', t('Checked solutions', '核验可行解')), ('hits', t('Reference matches', '达到参考值'))],
                   charts, t('7 linear and 4 integer models, tested in separate rounds. The dashed line shows COPT in v6.',
                             '7 道线性规划、4 道整数规划，分轮复测。虚线为 v6 同场的 COPT 成绩。'))


def trajectory(lang):
    def t(en, zh):
        return en if lang == 'en' else zh

    def counts(old, current, baseline, shared, newest):
        if old['n'] != current['n'] or old[shared]['proved'] != current[shared]['proved']:
            raise ValueError('Display the old and rerun baselines separately')
        return [old[baseline]['proved'], current[shared]['proved'], current[newest]['proved']]

    lp = counts(summary(6)['panels']['netlib27'], summary(9)['panels']['netlib27'], 'v5', 'v6', 'v9')
    mip = counts(summary(7)['families']['packing'], summary(8)['regression'], 'v6', 'v7', 'v8')
    fresh = summary(10)['fresh']
    stress = summary(10, 'stress')['stress']
    cover = [fresh[engine]['proved'] for engine in ('v8', 'v10')]
    followup = [stress[engine]['proved'] for engine in ('v8', 'v10')]
    charts = [
        _line('cover', ['v8', 'v10'], cover, 20,
              t('The baseline already proved all 20 covering optima. This test left no room to improve.',
                '原定的 20 道多重覆盖题，基线已全部证明最优，无法再增加证明数。')),
        _line('stress', ['v8', 'v10'], followup, 20,
              t('A harder follow-up on 20 new covering problems. We designed this test after seeing the baseline and scored it separately.',
                '看到基线成绩后，我们另设了 20 道更难的多重覆盖新题，单独计分。')),
        _line('netlib', ['v5', 'v6', 'v9'], lp, 27,
              t(f'v9 proved {lp[-1]} of 27 Netlib optima, compared with {lp[1]} in v6.',
                f'同一组 27 道 Netlib 题，v6 证明了 {lp[1]} 题最优，v9 证明了 {lp[-1]} 题。')),
        _line('packing', ['v6', 'v7', 'v8'], mip, 20,
              t(f'v8 proved {mip[-1]} of 20 packing optima, compared with {mip[1]} in v7.',
                f'同一组 20 道装填题，v7 证明了 {mip[1]} 题最优，v8 证明了 {mip[-1]} 题。'))]
    return _switch('trajectory', t('Optima proved in earlier RSI trials', '历轮 RSI 实验中证明最优的题数'),
                   [('cover', t('MILP', '混合整数')), ('stress', t('Follow-up', '补测')),
                    ('netlib', t('Netlib LP', '线性规划')), ('packing', t('Packing', '整数装填'))],
                   charts, t('These trials used generated problems and 27 known Netlib models. A proof had to pass independent checks in all four runs.',
                             '这些实验使用合成题和 27 道已用过的 Netlib 题。每题运行 4 次，证明必须全部通过独立核验才计入成绩。'))


def headline(lang, report):
    data = summary(10)
    if data['score_gates_pass'] or data['fresh']['v8']['proved'] != 20:
        raise ValueError('Revisit the v10 baseline and missed proof target')
    stress = summary(10, 'stress')['stress']
    old, new = stress['v8']['proved'], stress['v10']['proved']
    if lang == 'en':
        return (f'v10 missed its target of four extra proofs. '
                f'<a href="{report}#stress-10">Separate stress test · {old} → {new} / 20</a>')
    return (f'v10 未达到新增 4 份证明的目标。'
            f'<a href="{report}#stress-10">另行补测 · {old} → {new} / 20</a>')


def time_details(lang, homepage, measurements, *, peers):
    """Use a separate denominator for common proofs and for checked peer outputs."""
    def t(en, zh):
        return en if lang == 'en' else zh

    if peers:
        key = 'peer-times'
        title = t('Solve and verification times · Netlib and MIPLIB',
                  '求解与核验耗时 · Netlib 与 MIPLIB')
        note = t('All solvers returned checked feasible solutions in all four runs. The objective values and stopping rules differ. COPT and HiGHS report numerical optimality. Our counts require exact proofs.',
                 '各方在四次运行中都交出了通过核验的可行解，解的质量和停止条件各异。COPT 和 HiGHS 的最优数来自数值报告，我们的最优数要求精确证明。')
    else:
        key = 'round-times'
        title = t('Solve time, verification and slower cases · v5–v10',
                  '分开看求解、核验与较慢题目的耗时 · v5–v10')
        note = t('Time covers only the problems both versions proved optimal in all four attempts. The proof count covers the whole set. The separate v10 follow-up shares only two proven cases.',
                 '耗时只统计两版各跑四次都证明最优的题，证明数统计整组。v10 单独补测的两版仅有两道题共同证明最优。')
    labels = {'v10-stress': t('v10 follow-up', 'v10 补测'), 'v9-netlib': 'Netlib', 'v10-miplib': 'MIPLIB'}
    headers = t(('Test · solver', 'Optima', 'Timed', 'Solve', 'Check', 'Total', 'Total P90'),
                ('题组 · 求解器', '最优数', '计时题数', '求解', '核验', '合计', '合计 P90'))
    columns = ''.join(f'<th scope="col">{name}</th>' for name in headers)
    lines = []
    for (panel, engine), row in measurements.items():
        if (row['criterion'] == 'checked') != peers:
            continue
        solver = {'copt': 'COPT', 'highs': 'HiGHS'}.get(engine, engine)
        score = row['reported_optimal'] if row['proved'] is None else row['proved']
        times = ''.join(f'<td>{row[field]:.1f}</td>'
                        for field in ('solve_ms', 'check_ms', 'total_ms', 'total_p90_ms'))
        lines.append(f'<tr data-timing="{panel}/{engine}"><th scope="row">{labels.get(panel, panel)} · {solver}</th>'
                     f'<td>{score}/{row["n"]}</td><td>{row["common"]}</td>{times}</tr>')
    prefix = '../' if homepage else ''
    return f'''<details id="{key}">
        <summary>{title}</summary>
        <p class="oa-foot">{note}</p>
        <div class="oa-scroll oa-statistics" tabindex="0" role="region" aria-label="{title}">
          <table><caption>{t('Milliseconds · median unless marked P90', '单位为毫秒，除 P90 外均为中位数')}</caption>
          <thead><tr>{columns}</tr></thead><tbody>{''.join(lines)}</tbody></table>
        </div>
        <p class="oa-foot">{t('We add solve and external check time per attempt, then take the median of four attempts per model. Across models we show the median and the 90th percentile. With fewer than ten models, P90 is the slowest model. Checks include evidence handling where applicable.',
            '每次先把求解和外部核验时间相加，每题取四次的中位数，再跨题取中位数和第 90 百分位数。少于 10 题时，P90 就是最慢一题的中位耗时。核验包含相应的证据处理。')}
          <a href="{prefix}rsi-history/quality-time.csv" download>{t('All timings', '完整计时表')} · CSV ↓</a></p>
      </details>'''


def rounds(lang, homepage, panels, generated, measurements):
    def t(en, zh):
        return en if lang == 'en' else zh

    report = t('../rsi.en.html', '../rsi.html') if homepage else ''

    speedups = round_chart.changes(DOCS)
    methods = [
        t('Better integer starts. Public reference matches rose from 6/13 to 10/13.', '改进整数初解。公开题达到参考值的从 6/13 增至 10/13。'),
        t('Remove redundant constraints using variable bounds', '用变量界剔除冗余约束'),
        t('Reuse the LP matrix across search nodes', '在搜索节点间复用 LP 矩阵'),
        t('Reduce exact pivot arithmetic and repair integer solutions', '简化精确枢轴运算，修复整数解'),
    ]
    if homepage:
        methods[0] = t('Better integer starts', '改进整数初解')
    early_rounds = []
    for i, (method, first, repeat) in enumerate(zip(methods, *speedups), 1):
        early_rounds.append(f'''<a class="oa-row oa-time" data-round="{i}" href="{report}#round-{i}">
          <span class="oa-version">v{i}</span><span>{method}</span>
          <strong>−{first:.2f}%</strong><span class="oa-repeat">−{repeat:.2f}%</span>
          <span aria-hidden="true">↗</span></a>''')

    mixed = summary(10)
    pack = summary(8)
    bounded = summary(9)['panels']
    pack_count = pack['regression']['v8']['proved']
    if pack_count != 20 or pack['additional']['proved'] != 11:
        raise ValueError('Review the v8 outcome')
    lp_count = bounded['netlib27']['v9']['proved']
    trials = [
        ('v4', summary(5)['fresh']['overall'], t('Binary knapsack', '0–1 背包'),
         t('Dynamic programming found all 180 reference values. 35 still lack a proof.',
           '动态规划找到全部 180 个参考值，其中 35 题仍缺最优证明。')),
        ('v5', panels['netlib27'], t('Netlib linear programs', 'Netlib 线性规划'),
         t('Exact arithmetic verified the LP solutions. Eight of 17 additional models passed.',
           '用有理数复核单纯形法的解，新增的 17 题中有 8 题通过。')),
        ('v6', generated, t('Generated integer programs', '合成整数规划'),
         t('All 14 new proofs came from residual minimization. Packing stayed at 6/20.',
           '14 个新证明全部来自残差最小化，装填问题仍只证明了 6/20。')),
        ('v7', pack['fresh'], t('New integer packing problems', '整数装填新题'),
         t(f'One solution improved. All {pack_count} earlier cases now have proofs.',
           f'1 题的解更好。另测的 {pack_count} 道旧题均已证明最优。')),
        ('v6', bounded['synthetic60'], t('New LPs with explicit bounds', '带显式边界的线性规划新题'),
         t(f'Compared with the previous LP method, v6. On Netlib, v9 proved {lp_count}/27.',
           f'对照上一版线性规划算法 v6。另测 27 道 Netlib 旧题，v9 证明了 {lp_count} 题最优。')),
        ('v8', mixed['fresh'], t('New mixed-integer covering problems', '混合整数覆盖新题'),
         t(f"Missed the target of four more proofs. On a separate set of 12 residual problems, v10 cut costs on {len(mixed['residual']['improved'])}.",
           f"未达到新增 4 份证明的门槛。另测 12 道残差最小化新题，其中 {len(mixed['residual']['improved'])} 题成本降低。")),
    ]
    proofs = []
    for i, (baseline, panel, name, note) in enumerate(trials, 5):
        n = panel['n']
        before, after = panel[baseline]['proved'], panel[f'v{i}']['proved']
        delta = after - before
        change = f'+{delta}' if delta > 0 else str(delta).replace('-', '−')
        loss = ' class="oa-loss"' if delta < 0 else ''
        a, b = (measurements[f'v{i}', engine] for engine in (baseline, f'v{i}'))
        common = a['common']
        subset = t(f'{common} shared proofs', f'共同证明最优 {common} 题')
        if homepage:
            note = t(f'vs {baseline}', f'对照 {baseline}')
        proofs.append(f'''<a class="oa-row oa-proof" data-round="{i}" href="{report}#round-{i}">
          <span class="oa-version">v{i}</span><span><b>{name}</b><small>{note}</small></span>
          <span class="oa-bar">{before} → {after} / {n}
            <span aria-hidden="true"><i style="width:{100*min(before,after)/n:.3f}%"></i><i{loss} style="width:{100*abs(delta)/n:.3f}%"></i></span>
          </span><strong{loss}>{change}</strong>
          <span class="oa-cost">{a['total_ms']:.1f} → {b['total_ms']:.1f} ms<small>{subset}</small></span>
          <span aria-hidden="true">↗</span></a>''')

    intro = t('In recursive self-improvement (RSI), AI proposes changes. We test each against the previous method and verify its results independently. The charts show the original trials.',
              '递归自我改进（RSI）由 AI 提出算法改动。每轮与同类问题的上一版对照，独立核验结果。图表展示各轮实验成绩。')
    archive = ('../' if homepage else '') + 'rsi-history/'
    native = rows('rsi-history/native-release.csv')
    packs = [r for r in rows('rsi-history/native-controls.csv') if r['panel'] == 'knapsack']

    def change(panel):
        cases = packs if panel == 'knapsack' else [r for r in native if r['panel'] == panel]
        keys = ('before_claim', 'after_claim' if panel == 'knapsack' else 'claim')
        before, after = (sum(r[key] in ('exact_optimal', 'exact_integer_optimal') for r in cases) for key in keys)
        return f'{before} → {after} / {len(cases)}'

    def routes(panel):
        cases = [r for r in native if r['panel'] == panel]
        matches = sum(r['objective'] == r['reference'] for r in cases)
        proofs = sum(r['claim'] == 'exact_integer_optimal' for r in cases)
        return t(f'{matches}/{len(cases)} reference costs and proved {proofs} optima',
                 f'{matches}/{len(cases)} 题达到参考值，{proofs} 题证明最优')

    lp, mip, pack = map(change, ('lp', 'milp', 'knapsack'))
    tour, vehicle = map(routes, ('tsp', 'cvrp'))
    if homepage:
        early_note = t('We compare the sum of per-problem median solve times against each round’s baseline.',
                       '先对每道题的求解耗时取中位数，再加总，与该轮基线比较。')
        proof_note = t('Each row uses a different set. Only v6 uses public models here. Times cover cases both versions proved optimal in all four runs.',
                       '各轮题组不同，表中仅 v6 使用公开题。证明数统计整组，耗时只比较两版各跑四次都证明最优的题。')
        detail = f'<p class="oa-foot">{headline(lang, report)}</p>'
    else:
        early_note = t('Each percentage compares the sum of per-problem median times with that round’s baseline. In a separate direct test, v4 took <b>55.62% less time</b> than the original CLI. Four problems accounted for about 96% of the saving.',
                       '逐题取耗时中位数再加总，与各轮基线对比。另一次直接对照中，v4 比当时的产品版<b>少用 55.62% 的时间</b>，约 96% 的节省来自 4 道题。')
        proof_note = t('Read each row from baseline to candidate. Counts include every problem. Times compare only problems both versions proved optimal in all four runs. The test sets differ across rounds. In v7, 14 more proofs came with longer waits on the 32 shared problems.',
                       '每行从基线读到候选版。证明数以全组为分母，时间只比较两版各跑四次都证明最优的题。各轮题组不同。例如 v7 多证明了 14 题，在共同证明的 32 题上耗时也增加了。')
        detail = time_details(lang, homepage, measurements, peers=False)
    tree = release.tree()
    n, first, second = tree['models'], tree['v42']['optimal'], tree['v43']['optimal']
    track = release.miplib('v56-package', 'v57')
    earlier, netlib = release.netlib59(), release.netlib()
    server = release.server.acceptance()
    base61, now61, peer61 = (server['counts'][k] for k in ('baseline', 'candidate', 'highs'))
    before, after, highs = (track[k]['feasible'] for k in ('v56-package', 'v57', 'highs'))
    batch = release.batch_core()
    core = release.binary_core()
    panel = release.adaptive()
    total = panel['models']
    old, new, peer = (panel[e]['optimal'] for e in ('v43', 'v53', 'highs'))
    mean = panel['mean_gap_pct']
    faster = panel['paired_timing']['v43']['faster']
    benchmark = '#final-eval' if homepage else ('https://github.com/SMU-DIGA/optimize-anything/blob/main/docs/benchmarks/final/'
                                                + t('README.md','README.zh-CN.md'))
    return f'''<section id="progress" aria-labelledby="progress-title">
      <span class="oa-index">{t('04 / RSI progress', '04 / RSI 进展') if homepage else t('01 / RSI progress', '01 / RSI 进展')}</span>
      <h2 id="progress-title">{t('What changed in each round?', '每轮 RSI 分别改进了什么？')}</h2>
      <p><b>{t('Development experiments', '开发实验')}</b> · {t('Samples help diagnose changes. Final results require every problem in the relevant track.',
          '各轮样本用于诊断改动。最终汇报须覆盖对应赛道的全部题目。')}
        <a href="{benchmark}">{t('Final evaluation criteria', '终评标准')} →</a></p>
      <p>{intro}</p>
      <p><b>{t('RSI v24–v61 develop sparse MPS solving in the Release CLI.', 'RSI v24–v61 研究了命令行 Release 构建中的稀疏 MPS 求解。')}</b></p>
      <p><b>RSI v61 · MIPLIB 2017</b> · {t(
          f'Accepted against v57 on all {server["models"]} models. With {server["wall_seconds"]} seconds per run and three runs each on a shared server, verified feasible solutions rose from {base61["feasible"]} to {now61["feasible"]}, finite bounds from {base61["bounded"]} to {now61["bounded"]} and proved optima from {base61["optimal"]} to {now61["optimal"]}. HiGHS reported {peer61["feasible"]}, {peer61["bounded"]} and {peer61["optimal"]}.',
          f'在全部 {server["models"]} 题上以 v57 为基线通过验收。共用服务器上每次限时 {server["wall_seconds"]} 秒，各跑三次。经核验的可行解从 {base61["feasible"]} 题增至 {now61["feasible"]} 题，有限下界从 {base61["bounded"]} 题增至 {now61["bounded"]} 题，最优证明从 {base61["optimal"]} 题增至 {now61["optimal"]} 题。HiGHS 依次为 {peer61["feasible"]}、{peer61["bounded"]} 和 {peer61["optimal"]} 题。')}
        <a href="{report}#round-61">{t('v61 results and method', 'v61 完整结果与算法')} →</a></p>
      <p><b>RSI v60 · Netlib LP</b> · {t(
          f'On LPs with repeated structure, v60 can group rows and columns, solve a smaller LP and verify the proof on the original model. With {netlib["wall_seconds"]} seconds per run, it proved {netlib["v60"]["optimal"]}/{netlib["models"]} optimal twice. Standalone HiGHS reported {netlib["highs"]["optimal"]}/{netlib["models"]} numerical optima twice.',
          f'对于结构重复的线性规划，v60 可以合并同类行列，求解缩小后的问题，再回到原模型核验证明。每次限时 {netlib["wall_seconds"]} 秒，v60 两次都证明最优的有 {netlib["v60"]["optimal"]}/{netlib["models"]} 题。独立运行的 HiGHS 两次都报告数值最优的有 {netlib["highs"]["optimal"]}/{netlib["models"]} 题。')}
        <a href="{report}#round-60">{t('v60 results and proofs', 'v60 完整结果与证明')} →</a></p>
      <p><b>RSI v59 · Netlib LP</b> · {t(
          f'With {earlier["wall_seconds"]} seconds per run, v59 proved {earlier["v59"]["optimal"]}/{earlier["models"]} optimal twice. The archived v57 run proved {earlier["v57"]["optimal"]} at this limit. The v58 experiment focused on MILP and has no final score.',
          f'每次限时 {earlier["wall_seconds"]} 秒，v59 两次都证明最优的有 {earlier["v59"]["optimal"]}/{earlier["models"]} 题。相同时限下，v57 归档记录为 {earlier["v57"]["optimal"]} 题。v58 研究混合整数规划，暂无终评成绩。')}
        <a href="{report}#round-59">{t('v59 results and proofs', 'v59 完整结果与证明')} →</a></p>
      <p><b>{release.miplib_status(t, track)} · MIPLIB 2017</b> · {t(
          f'With default settings, the packaged v56 rerun found verified feasible solutions twice on {before} of {track["models"]} models and v57 on {after}. HiGHS reported numerical solutions in both runs on {highs} models in the v57 comparison. Each run had a 10-second limit.',
          f'两版 CLI 都用默认参数跑完 {track["models"]} 题，每次限时 10 秒。两次都找到可行解且通过精确复验的题数，v56 打包复测为 {before} 题，v57 为 {after} 题。与 v57 同轮的 HiGHS 在 {highs} 题上两次都报告了数值可行解。')}
        <a href="{report}#round-57">{t('v57 results and bounds', 'v57 完整结果与下界')} →</a></p>
      <p><b>{t('Earlier diagnostic · v55', '此前开发诊断 · v55')}</b> ·
        {t(f'On {batch["models"]} new ten-resource knapsacks, v55 proved {batch["v55"]["optimal"]} optimal. v54 proved {batch["v54"]["optimal"]} and HiGHS reported {batch["highs"]["optimal"]} numerical optimum. Both CLI versions found the same profits.',
           f'在 {batch["models"]} 道新增十资源背包题上，v55 证明 {batch["v55"]["optimal"]} 道最优，v54 证明 {batch["v54"]["optimal"]} 道，HiGHS 报告 {batch["highs"]["optimal"]} 道数值最优。两版 CLI 的方案收益逐题一致。')}
        <a href="{report}#round-55">{t('v55 algorithm and tests','v55 算法与实测')} →</a></p>
      <p>{t(f'On {core["models"]} earlier knapsacks, v54 proved {core["v54"]["optimal"]} optimal and HiGHS reported {core["highs"]["optimal"]} numerical optima. The CLI reached the published feasible profit on all {core["models"]}.',
           f'在此前 {core["models"]} 道背包题上，v54 证明 {core["v54"]["optimal"]} 道最优，HiGHS 报告 {core["highs"]["optimal"]} 道数值最优。CLI 在全部 {core["models"]} 道题上均达到公开可行收益。')}
        <a href="{report}#round-54">{t('v54 algorithm and tests','v54 算法与实测')} →</a></p>
      <p>{t(f'On {total} earlier OR-Library models, v43 proved {old} optimal and v53 <code>--adaptive</code> proved {new}. HiGHS reported {peer} numerical optima. v53 improved two bounds in one family, short of the required two families. Mean gap fell from {mean["v43"]:.6f}% to {mean["v53"]:.6f}%. v53 was faster than v43 on {faster}/{total} models. The option remains experimental.',
           f'在先前 {total} 道 OR-Library 题上，v43 证明 {old} 题最优，v53 加 <code>--adaptive</code> 证明 {new} 题最优。HiGHS 报告 {peer} 题数值最优。v53 收紧了两题下界，但只涉及一类题，没有达到至少两类题改善的要求。平均差距从 {mean["v43"]:.6f}% 降至 {mean["v53"]:.6f}%，有 {faster}/{total} 题比 v43 快。该选项仍处于实验阶段。')}
        <a href="{report}#round-53">{t('v53 results and limitations', 'v53 实测和局限')} →</a></p>
      <p>{t(f'On {n} earlier OR-Library models both v42 and v43 matched every reference cost. The number proved optimal rose from {first} to {second}. The CLI now runs branch-and-cut by default on eligible inputs when time remains. Use <code>--tree</code> to request it explicitly or <code>--no-tree</code> to skip it.',
           f'在先前的 {n} 道 OR-Library 公开题上，v42 与 v43 逐题达到参考值，证明最优的题数从 {first} 增至 {second}。CLI 现在对符合条件且仍有时间的模型默认运行分支切割搜索。可用 <code>--tree</code> 显式启用，或加 <code>--no-tree</code> 跳过。')}
        <a href="{report}#round-43">{t('v43 results and proof', 'v43 实测和证明')} →</a></p>
      <p>{t('MPS solving needs Python and HiGHS. Only <code>--hybrid</code> enables HiGHS integer search. v42 strengthened bounds for linked flows. v41 added optional joint moves with <code>--joint</code>. v40 tested integer equality pruning. v39 compared default search with HiGHS on 42 new MIPLIB models.',
           'MPS 求解需要 Python 和 HiGHS。只有指定 <code>--hybrid</code> 才启用 HiGHS 整数搜索。v42 收紧了开关与流量联动时的下界，v41 加入可选的 <code>--joint</code> 联合搜索，v40 测试整数等式剪枝，v39 在 42 道 MIPLIB 新题上对照默认搜索与 HiGHS。')}
        <a href="{report}#round-24">{t('MPS results', 'MPS 实测结果')} →</a></p>
      <p><b>{t('The native Rust solver uses selected methods from RSI v1–v23.', '原生 Rust 求解器采用了 RSI v1–v23 中的部分方法。')}</b>
        {t(f'We counted verified optima on generated problems before and after upgrading the v1–v5 CLI. Bounded sparse LPs {lp}, MILPs {mip}, knapsacks {pack}.',
           f'与 v1–v5 版 CLI 相比，生成题中证明最优的题数分别为有界稀疏 LP {lp}，混合整数规划 {mip}，背包 {pack}。')}
        {t(f'On TSPLIB tours the CLI matched {tour}. On XML100 vehicle routes it matched {vehicle}.',
           f'另测公开路线题。TSPLIB 旅行商有 {tour}。XML100 车辆路径有 {vehicle}。')}
        <a href="{archive}native-release.csv">{t('LP, MILP and routes (CSV)', '线性、整数与路线逐题数据（CSV）')} ↓</a> ·
        <a href="{archive}native-controls.csv">{t('Controls and knapsacks (CSV)', '综合题与背包对照（CSV）')} ↓</a></p>
      <div class="oa-row oa-time oa-labels">
        <h3>{t('Runtime change · same 45 problems', '耗时变化 · 同一批 45 题')}</h3>
        <span>{t('First run', '首测')}</span><span>{t('Rebuild', '重编复测')}</span>
      </div>
      {''.join(early_rounds)}
      <p class="oa-foot">{early_note}
        <a href="{report}#timing-chart">{t('Timing chart', '计时曲线')} →</a> · <a href="{report}#defaults-v4">{t('Direct comparison', '查看直接对照')} →</a></p>
      <div class="oa-row oa-proof oa-labels">
        <h3>{t('Quality and time by round', '各轮解质量与耗时')}
          <small class="oa-compact-note">{t('Optima proved · Median solve + check time on shared problems', '证明最优题数 · 同题求解与核验合计耗时的中位数')}</small></h3>
        <span>{t('Proven optima', '证明最优 / 总数')}</span><span>{t('Gain', '增量')}</span>
        <span>{t('Median solve + check', '求解与核验合计中位数')}</span>
      </div>
      {''.join(proofs)}
      <p class="oa-foot">{proof_note}</p>
      {detail}
      {milp_rounds.overview(lang, report)}
      {milp_rounds.quality_overview(lang, report)}
      {public_rounds.overview(lang, report, summary(16), summary(19), summary(21))}
      {release.overview(t, report)}
    </section>'''


def public_mips(public):
    """Keep baseline, candidate and both peers in the same v10 run."""
    models = {}
    for record in rows('rsi-v10/bounds.csv'):
        engine = record['engine']
        scores = models.setdefault(record['name'], {})
        kind = 'certified' if engine in ('v8', 'v10') else 'reported_numerical'
        if engine in scores or record['bound_kind'] != kind:
            raise ValueError('Duplicate solver record or inconsistent bound provenance')
        scores[engine] = Decimal(record['worst_objective']) if record['worst_objective'] else None
        scores[engine + '_lower'] = Decimal(record['weakest_lower']) if record['weakest_lower'] else None
    expected = {e + suffix for e in ('v8', 'v10', 'highs', 'copt') for suffix in ('', '_lower')}
    if len(models) != 6 or any(set(r) != expected for r in models.values()):
        raise ValueError('Expected the full v10 MIPLIB comparison')
    records = {}
    for peer, record in public['wtl']['v10'].items():
        counts = tuple(len(record[k]) for k in ('wins', 'ties', 'losses'))
        if len(record['unpaired']) + sum(counts) != 6:
            raise ValueError('Review unpaired objectives')
        records[peer] = counts
    return models, records


def comparison(lang, homepage, panels, measurements, preview):
    def t(en, zh):
        return en if lang == 'en' else zh

    current = peer_comparison.render(lang, homepage, preview)
    if homepage:
        return f'''<section id="gap" aria-labelledby="gap-title">
      {current}
    </section>'''

    public = summary(10)['public']
    models, records = public_mips(public)
    totals = []
    for peer, name in [('copt', 'COPT'), ('highs', 'HiGHS')]:
        counts = records[peer]
        labels = t(('better', 'tied', 'worse'), ('胜', '平', '负'))
        cells = ''.join(f'<span>{n} {label}</span>' for n, label in zip(counts, labels))
        totals.append(f'''<div class="oa-record" data-peer="{peer}" data-record="{'/'.join(map(str, counts))}">
          <b>vs {name}</b>{cells}</div>''')

    lp = panels['netlib27']
    latency = summary(9)['shared_lp_ms']
    ours, copt, highs = (latency[k]['elapsed_s'] for k in ('v9', 'copt', 'highs'))
    if (any(lp[e]['checked'] != 27 for e in ('v9', 'copt', 'highs'))
            or any(lp[e]['reported_optimal'] != 27 for e in ('copt', 'highs'))
            or latency['n'] != 27 or ours <= copt):
        raise ValueError('Review v9 commercial comparison')
    our_tail, peer_tail = (measurements['v9-netlib', engine]['solve_p90_ms'] for engine in ('v9', 'copt'))
    gap = ours / copt - 1
    mip = public['v10']
    if any(public['wtl']['v10'][peer]['losses'] != ['gen-ip054'] for peer in ('copt', 'highs')):
        raise ValueError('Review where v10 still trails COPT or HiGHS')
    shortfall = models['gen-ip054']['v10'] - models['gen-ip054']['copt']
    v8, v10 = (measurements['v10-miplib', engine]['solve_ms'] for engine in ('v8', 'v10'))

    def fmt(value, key=''):
        if value is None:
            return '—'
        # Keep rounded intervals conservative, also for negative objectives.
        if key.endswith('_lower'):
            value = value.quantize(Decimal('.001'), rounding=ROUND_FLOOR)
        elif key in ('v8', 'v10'):
            value = value.quantize(Decimal('.001'), rounding=ROUND_CEILING)
        return f'{value:.3f}'.rstrip('0').rstrip('.').replace('-', '−')

    lines = []
    for name, score in models.items():
        diff = '—'
        if score['v10'] is not None and score['copt'] is not None:
            delta = score['v10'] - score['copt']
            sign = '+' if delta > Decimal('1e-6') else ''
            diff = t('Tie', '持平') if abs(delta) <= Decimal('1e-6') else sign + fmt(delta)
        cells = ''.join(f'<td>{fmt(score[key], key)}</td>'
                        for key in ('v8', 'v10', 'copt', 'highs', 'v8_lower', 'v10_lower'))
        lines.append(f'<tr data-model="{escape(name)}"><th scope="row">{escape(name)}</th>'
                     f'{cells}<td>{diff}</td></tr>')

    gap_title = t(f'Same coverage, {gap:.1%} more time',
                  f'覆盖率持平，中位耗时多 {gap:.1%}')
    bars = []
    for engine, name in [('v6', 'v6'), ('v9', 'v9'), ('copt', 'COPT'), ('highs', 'HiGHS')]:
        n = lp[engine]['checked']
        bars.append(f'''<div class="oa-lp"><span>{name}</span>
          <span aria-hidden="true"><i style="width:{100*n/lp['n']:.3f}%"></i></span>
          <b>{n}/{lp['n']}</b></div>''')

    neos = models['neos5']
    if neos['v8'] != neos['v10'] or not neos['v8_lower'] < neos['v10_lower'] < neos['v10']:
        raise ValueError('Revisit the neos5 example')
    cost = fmt(neos['v10'], 'v10')
    old, new = (fmt(neos[k], k) for k in ('v8_lower', 'v10_lower'))
    bound_note = t(f'On <b>neos5</b>, both versions found a solution costing {cost}. The verified lower bound rose from {old} to {new}.',
                   f'<b>neos5</b> 上，两版的成本同为 {cost}，可核验的下界从 {old} 提升到 {new}。')
    if neos['copt_lower'] is not None:
        reported = fmt(neos['copt_lower'])
        bound_note += t(f' COPT reported a numerical lower bound of {reported}.',
                        f'COPT 自报的数值下界为 {reported}。')
    unpaired = [len(public['wtl']['v10'][p]['unpaired']) for p in ('copt', 'highs')]
    pairing = ''
    if any(unpaired):
        pairing = t(f' Missing paired results against COPT and HiGHS on {unpaired[0]} and {unpaired[1]} cases respectively. Dashes indicate missing results.',
                    f' 与 COPT、HiGHS 分别有 {unpaired[0]} 和 {unpaired[1]} 题无法配对，横线为缺失值。')
    tightened = len(public['stronger_bounds'])
    improved = len(public['improved'])
    more = f'<details><summary>{t("Compare proof counts over time", "查看最优证明进展曲线")}</summary>{trajectory(lang)}</details>'
    return f'''<section id="gap" aria-labelledby="gap-title">
      {current}
      <details id="legacy-gap">
      <summary>{t('Earlier v9 and v10 comparison · 27 LPs and 6 MILPs', '早期 v9、v10 对照 · 27 道线性规划和 6 道混合整数规划题')}</summary>
      <p>{t('On 27 linear programs, v9 matched COPT on coverage and took longer. On six mixed-integer programs we compare costs and bounds under a common 10-second limit.',
            '27 道线性规划题上，v9 与 COPT 的覆盖率持平，耗时更长。6 道混合整数规划题上，我们对照 10 秒限制内取得的成本和界。')}</p>
      <div class="oa-pair">
        <div>
          <h3>{t('Linear programs · v9', '线性规划 · v9')}</h3>
          <h4>{gap_title}</h4>
          <p>{t('Checked solutions on 27 small Netlib problems', '27 道小型 Netlib 题中通过可行性核验的题数')}</p>
          {''.join(bars)}
          <p>{t(f"v9 proved {lp['v9']['proved']} optima. Both peers reported numerical optimality on all 27. Before external checks, median times were {ours:.2f} ms for v9, {copt:.2f} for COPT and {highs:.2f} for HiGHS. At the 90th percentile, v9 took <b>{our_tail:.1f} ms</b> and COPT <b>{peer_tail:.1f} ms</b>.",
                f"v9 给出 {lp['v9']['proved']} 份精确最优证明。两家对照都报告 27 题数值最优。不计外部核验，v9 中位耗时 {ours:.2f} 毫秒，COPT 为 {copt:.2f} 毫秒，HiGHS 为 {highs:.2f} 毫秒。看较慢题目的第 90 百分位耗时，v9 为 <b>{our_tail:.1f} 毫秒</b>，COPT 为 <b>{peer_tail:.1f} 毫秒</b>。")}</p>
          <a href="#round-9">{t('Inspect the LP results', '查看 LP 实验')} →</a>
        </div>
        <div>
          <h3>{t('v10 · Six MIPLIB 2017 development cases', 'v10 · 6 道 MIPLIB 2017 开发题')}</h3>
          <h4>{t(f"{mip['checked']}/6 feasible, {mip['proved']}/6 proven optimal", f"{mip['checked']}/6 有可行解，{mip['proved']}/6 证明最优")}</h4>
          <p>{t('Mixed-integer programs · Objective quality', '混合整数规划 · 比较可行解的目标值')}</p>
          {''.join(totals)}
          <p>{t(f"Compared with v8, v10 found better solutions on {improved} models and stronger lower bounds on {tightened}. Both peers beat v10 on gen-ip054, where our cost exceeded COPT’s by {shortfall:.2f}.",
                 f"与 v8 相比，v10 在 {improved} 题上找到了更好的解，在 {tightened} 题上收紧了下界。两家对照都在 gen-ip054 上领先，v10 的成本比 COPT 高 {shortfall:.2f}。")}{pairing}</p>
          <p>{t(f'Median solve time rose from <b>{v8:.1f} to {v10:.1f} ms</b>. Our search can stop at a work limit. Peers often used the full time budget. These completion times cannot tell us who reached the same quality first.',
              f'求解中位耗时从 <b>{v8:.1f} 增至 {v10:.1f} 毫秒</b>。我们的搜索可能达到工作量上限就停止，对照经常用尽时限。仅凭结束时间无法判断谁先达到同样的质量。')}</p>
          <a href="#round-10">{t('Inspect the matched integer results', '查看整数规划同场实验')} →</a>
        </div>
      </div>
      <p class="oa-foot">{t('<b>Matched tests.</b> Commercial COPT 9.0.1 and open-source HiGHS 1.10.0 ran on the same inputs and machine as each candidate. One thread, 10 seconds per attempt, four checked attempts required. All 27 LPs and six MIPLIB cases were known to us. That experiment included no other MIPLIB cases.',
            '<b>同场条件。</b>商业求解器 COPT 9.0.1、开源求解器 HiGHS 1.10.0 与相应的实验版使用相同机器和输入，单线程，每次限时 10 秒，四次均通过核验才计入。27 道 LP 和 6 道 MIPLIB 题均为已知题，这次早期实验只测试了这 6 道 MIPLIB 题。')}</p>
      {time_details(lang, homepage, measurements, peers=True)}
      <p class="oa-foot">{bound_note}
        <a href="rsi-v10/bounds.csv">{t('Bounds and gaps', '下界与差距')} · CSV</a>
      </p>
      <details id="objectives">
        <summary>{t('Compare all six objective values and our certified bounds', '逐题比较 6 个目标值和我们的可验证下界')}</summary>
        <p>{t('Lower costs and higher lower bounds are better. We use the worst cost and weakest bound over four runs. The v8 and v10 intervals round outwards. A difference of at most 10⁻⁶ counts as a tie before rounding.',
              '成本越低越好，下界越高越好。每题取四次中最差的成本和最弱的下界。v8 和 v10 的区间向外舍入，舍入前绝对差不超过 10⁻⁶ 计平。')}</p>
        <div class="oa-scroll" tabindex="0" role="region" aria-label="{t('Integer objectives', '整数规划目标值')}">
          <table><thead><tr><th scope="col">{t('Model', '模型')}</th><th scope="col">v8</th><th scope="col">v10</th>
          <th scope="col">COPT</th><th scope="col">HiGHS</th><th scope="col">{t('v8 bound', 'v8 下界')}</th><th scope="col">{t('v10 bound', 'v10 下界')}</th><th scope="col">v10 − COPT</th>
          </tr></thead><tbody>{''.join(lines)}</tbody></table>
        </div>
        <p>{t(f"COPT reported numerical optimality on {public['copt']['native_optimal']}/6 and HiGHS on {public['highs']['native_optimal']}/6. When a lower bound matches the feasible cost exactly, we have an optimality proof.",
              f"COPT 和 HiGHS 分别在 {public['copt']['native_optimal']}/6 和 {public['highs']['native_optimal']}/6 题上报告数值最优。如果经过核验的下界与可行解成本严格相等，就证明了最优。")}</p>
        <a href="rsi-v10/results.csv">{t('Per-model results', '完整数值')} · CSV</a> ·
        <a href="#round-7">{t('Earlier comparison in v7', '回看第 7 轮同场对照')} →</a>
      </details>
      </details>
      <details id="prior-comparison">
        <summary>{t('Historical comparison on 11 public problems through v6', '截至 v6 的原始 11 题对照')}</summary>
        {original_comparison(lang)}
      </details>
      <div class="oa-back">{more}</div>
    </section>'''


def render(lang, homepage=False, roadmap=None, preview=''):
    """The report shows the rounds, the solver comparison and the next experiments as one story."""
    return '''<div class="progress-story">
    {}
    {}
    {}
  </div>'''.format(*parts(lang, homepage, roadmap, preview))


def parts(lang, homepage=False, roadmap=None, preview=''):
    """The project site gives each of the three sections its own page.

    `roadmap` renders the site milestones from the plan URL. The report keeps its list by family.
    """
    def t(en, zh):
        return en if lang == 'en' else zh

    plan = 'https://github.com/SMU-DIGA/optimize-anything/blob/main/docs/' + t('plan.md', 'plan.zh-CN.md')
    panels = summary(9)['panels']
    measurements = {(row['panel'], row['engine']): row for row in timing.rows()}
    more = f"""
      <a href="{plan}">{t('Full research plan on GitHub', '在 GitHub 查看完整计划')} ↗</a>"""
    index = t('03 / Next experiments', '03 / 下一轮实验')
    question = t('What would count as progress?', '接下来，怎样才算有进展？')
    if homepage:
        if roadmap is None:
            raise ValueError('The homepage needs its milestones')
        steps, more = roadmap(lang, plan), ''
        index = t('06 / Plan', '06 / 计划')
        question = t('What comes next?', '接下来做什么？')
    else:
        track = release.miplib('v56-package', 'v57')
        retained = release.netlib()['v60']['optimal']
        steps = f'''<p>{t('Before testing, set deadlines and quality targets for each problem family. Compare quality at the same time and time to the same target. Track the first feasible solution, the target gap, the proof and its independent check. Count missed deadlines.',
            '测试前按问题类型约定时限和质量目标。同一时限比较解的质量，同一目标比较谁更快。分别记录首次可行解、达到指定差距、给出证明和完成独立核验的时间，保留所有超时记录。')}</p>
      <ol>
        <li><b>{t('Integer programs', '整数规划')}</b><span>{t(
              f'Investigate the {track["v57"]["unresolved"]} unresolved MIPLIB 2017 cases in v57. Separate input limits, missing solutions and weak bounds. Repeat the comparison with HiGHS on all {track["models"]} models and add COPT under the same limits.',
              f'逐题分析 v57 在 MIPLIB 2017 上未判定的 {track["v57"]["unresolved"]} 题，区分输入规模受限、缺少可行解和下界过弱。在全部 {track["models"]} 题上与 HiGHS 复测，并在相同时限下加入 COPT 对照。')}</span></li>
        <li><b>{t('Linear programs', '线性规划')}</b><span>{t(f'Test larger public LPs under the same time limit and keep all {retained} Netlib proofs. Report solve time and proof verification time separately.',
              f'在相同时限下测试更大的公开 LP，保住现有 {retained} 份 Netlib 最优证明，分别报告求解和复验耗时。')}</span></li>
        <li><b>{t('Nonconvex problems', '非凸优化')}</b><span>{t('We matched all 168 polynomial reference values but proved only 91 optima. Tighten global bounds on the 42 coupled cases.',
              '168 道多项式题全部达到参考值，但只有 91 题证明了最优。下一步收紧 42 道耦合问题的全局下界。')}</span></li>
        <li><b>{t('Combinatorial optimization', '组合优化')}</b><span>{t('Compare vehicle routing with PyVRP under equal time limits on new problems. Keep the 154 CVRPLIB and 40 TSPLIB problems for regression tests and try tours above 150 cities.',
              '用新题在相同时限下与 PyVRP 比较车辆路径。保留 154 道 CVRPLIB 题和 40 道 TSPLIB 题做回归，另测超过 150 个城市的旅行商题。')}</span></li>
        <li><b>{t('Convex optimization', '凸优化')}</b><span>{t('Expand beyond eight variables and verify optimality certificates on larger public quadratic programs.',
              '突破 8 个变量的限制，在更大的公开二次规划题上核验最优性证书。')}</span></li>
        <li><b>{t('Black-box optimization', '黑盒优化')}</b><span>{t('Compare tuning algorithms on unseen functions and seeds. Track how often each method reaches a target within the same evaluation budget.',
              '用未测的函数和种子对照调参方法，固定评估次数，统计各算法达到目标的频率。')}</span></li>
      </ol>'''
    return (rounds(lang, homepage, summary(6)['panels'], summary(7)['generated'], measurements),
            comparison(lang, homepage, panels, measurements, preview),
            f'''<section id="next" aria-labelledby="next-title"><span id="decision"></span>
      <span class="oa-index">{index}</span>
      <h2 id="next-title">{question}</h2>
      {steps}{more}
    </section>''')
