"""Comparable RSI results shared by both public pages and both reports."""
import csv
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR
from html import escape
import json
from pathlib import Path

from . import round_chart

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

    labels = [t('Product', '产品版'), 'v3', 'v4', 'v5', 'v6']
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


def headline(lang):
    data = summary(10)
    if data['score_gates_pass'] or data['fresh']['v8']['proved'] != 20:
        raise ValueError('Revisit the v10 baseline and missed proof target')
    stress = summary(10, 'stress')['stress']
    old, new = stress['v8']['proved'], stress['v10']['proved']
    if lang == 'en':
        return (f'<a href="#round-10">Round 10</a> missed its proof target on generated mixed-integer problems. '
                f'On a separate, <a href="#stress-10">harder follow-up</a>, v8 proved <strong>{old}/20</strong> optima '
                f'and v10 proved <strong>{new}/20</strong>.')
    return (f'<a href="#round-10">第 10 轮</a>在混合整数规划合成题上未达到预设证明目标。'
            f'在随后单独设计的 <a href="#stress-10">20 道压力测试题</a>上，v8 证明了 <strong>{old} 题</strong>最优，'
            f'v10 证明了 <strong>{new} 题</strong>最优。')


def rounds(lang, homepage, panels, generated):
    def t(en, zh):
        return en if lang == 'en' else zh

    report = t('../rsi.en.html', '../rsi.html') if homepage else ''

    def link(i):
        # The home page's legacy #round-4 covers MPS recovery, not this timing run.
        return f'{report}#round-{i}' if i <= 4 else f'#round-{i}'

    speedups = round_chart.changes(DOCS)
    methods = [
        t('Better integer starts. Public reference matches rose from 6/13 to 10/13.', '改进整数初解。公开题达到参考值的从 6/13 增至 10/13。'),
        t('Remove redundant constraints using variable bounds', '用变量界剔除冗余约束'),
        t('Reuse the LP matrix across search nodes', '在搜索节点间复用 LP 矩阵'),
        t('Reduce exact pivot arithmetic and repair integer solutions', '简化精确枢轴运算，修复整数解'),
    ]
    timing = []
    for i, (method, first, repeat) in enumerate(zip(methods, *speedups), 1):
        timing.append(f'''<a class="oa-row oa-time" data-round="{i}" href="{link(i)}">
          <span class="oa-version">v{i}</span><span>{method}</span>
          <strong>−{first:.2f}%</strong><span class="oa-repeat">−{repeat:.2f}%</span>
          <span aria-hidden="true">↗</span></a>''')

    mixed = summary(10)
    pack = summary(8)
    bounded = summary(9)['panels']
    pack_count = pack['regression']['v8']['proved']
    if (pack_count != 20 or [round(pack['fresh'][k]['median_ms']) for k in ('v7', 'v8')] != [202, 295]
            or pack['additional']['proved'] != 11):
        raise ValueError('Review the v8 outcome and timing')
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
         t(f'One solution improved. Median time rose from 202 to 295 ms. All {pack_count} earlier cases now have proofs.',
           f'1 题的解更好。中位耗时从 202 增至 295 毫秒。另测的 {pack_count} 道旧题均已证明最优。')),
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
        proofs.append(f'''<a class="oa-row oa-proof" data-round="{i}" href="{link(i)}">
          <span class="oa-version">v{i}</span><span><b>{name}</b><small>{note}</small></span>
          <span class="oa-bar">{before} → {after} / {n}
            <span aria-hidden="true"><i style="width:{100*min(before,after)/n:.3f}%"></i><i{loss} style="width:{100*abs(delta)/n:.3f}%"></i></span>
          </span><strong{loss}>{change}</strong><span aria-hidden="true">↗</span></a>''')

    return f'''<section id="progress" aria-labelledby="progress-title">
      <span class="oa-index">{t('01 / RSI progress', '01 / RSI 进展')}</span>
      <h2 id="progress-title">{t('What changed in each round?', '十轮 RSI，分别改进了什么？')}</h2>
      <p>{t('In recursive self-improvement (RSI), AI proposes changes to the solver. We test each candidate against the last version for its problem type and verify the results independently. These changes remain experimental. The released CLI is unchanged.',
            '递归自我改进（RSI）让 AI 提出算法改动。我们把候选算法与同类问题的上一版算法逐题对比，再独立核验结果。以下是实验成绩，发布版命令行工具仍使用原算法。')}</p>
      <div class="oa-row oa-time oa-labels">
        <h3>{t('Runtime change · same 45 problems', '耗时变化 · 同一批 45 题')}</h3>
        <span>{t('First run', '首测')}</span><span>{t('Rebuild', '重编复测')}</span>
      </div>
      {''.join(timing)}
      <p class="oa-foot">{t('Each percentage compares the sum of per-problem median times with that round’s baseline. In a separate direct test, v4 took <b>55.62% less time</b> than the product. Four problems accounted for about 96% of the saving.',
                           '逐题取耗时中位数再加总，与各轮基线对比。另一次直接对照中，v4 比产品版<b>少用 55.62% 的时间</b>，约 96% 的节省来自 4 道题。')}
        <a href="#timing-chart">{t('Timing chart', '计时曲线')} →</a> · <a href="#defaults-v4">{t('Direct comparison', '查看直接对照')} →</a></p>
      <div class="oa-row oa-proof oa-labels">
        <h3>{t('Proven optima · different test sets', '已证明最优 · 每轮题集不同')}</h3>
        <span>{t('Before → after / total', '之前 → 之后 / 总数')}</span><span>{t('Change', '变化')}</span>
      </div>
      {''.join(proofs)}
      <p class="oa-foot">{t('Compare counts within each row. In v7 we proved a lower bound on all 60 cases but optimality on only 46. In v8 through v10 the main score uses new problems. Earlier cases are separate checks for regressions.',
                         '每行只比较同一批题。在第 7 轮的 60 题中，全部都有可验证下界，只有 46 题证明最优。第 8 至 10 轮以新题计分，旧题单独检查是否退步。')}</p>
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


def comparison(lang, homepage, panels):
    def t(en, zh):
        return en if lang == 'en' else zh

    prefix = '../' if homepage else ''
    public = summary(10)['public']
    models, records = public_mips(public)
    totals = []
    for peer, name in [('copt', 'COPT'), ('highs', 'HiGHS')]:
        counts = records[peer]
        labels = t(('better', 'tied', 'worse'), ('胜', '平', '负'))
        cells = ''.join(f'<span>{n} {label}</span>' for n, label in zip(counts, labels))
        totals.append(f'''<div class="oa-record" data-peer="{peer}" data-record="{'/'.join(map(str, counts))}">
          <b>vs {name}</b>{cells}</div>''')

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

    lp = panels['netlib27']
    latency = summary(9)['shared_lp_ms']
    ours, copt, highs = (latency[k]['elapsed_s'] for k in ('v9', 'copt', 'highs'))
    if (any(lp[e]['checked'] != 27 for e in ('v9', 'copt', 'highs'))
            or any(lp[e]['reported_optimal'] != 27 for e in ('copt', 'highs'))
            or latency['n'] != 27 or ours <= copt):
        raise ValueError('Review v9 commercial comparison')
    gap = ours / copt - 1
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
    mip = public['v10']
    if any(public['wtl']['v10'][peer]['losses'] != ['gen-ip054'] for peer in ('copt', 'highs')):
        raise ValueError('Review where v10 still trails COPT or HiGHS')
    shortfall = models['gen-ip054']['v10'] - models['gen-ip054']['copt']
    unpaired = [len(public['wtl']['v10'][p]['unpaired']) for p in ('copt', 'highs')]
    pairing = ''
    if any(unpaired):
        pairing = t(f' Missing paired results against COPT and HiGHS on {unpaired[0]} and {unpaired[1]} cases respectively. Dashes indicate missing results.',
                    f' 与 COPT、HiGHS 分别有 {unpaired[0]} 和 {unpaired[1]} 题无法配对，横线为缺失值。')
    tightened = len(public['stronger_bounds'])
    improved = len(public['improved'])
    more = (f'<a href="#trajectory">{t("Compare proof counts over time", "回看最优证明进展曲线")} ↑</a>' if homepage else
            f'<details><summary>{t("Compare proof counts over time", "查看最优证明进展曲线")}</summary>{trajectory(lang)}</details>')
    return f'''<section id="gap" aria-labelledby="gap-title">
      <span class="oa-index">{t('02 / Commercial comparison', '02 / 商业求解器对照')}</span>
      <h2 id="gap-title">{t('How far are we from COPT?', '我们离 COPT 还有多远？')}</h2>
      <p>{t('We compared v9 on linear programs and v10 on mixed-integer programs. The LP comparison measures coverage and speed. The integer comparison measures the quality of solutions within the time limit.',
            '第 9 轮在线性规划上比较覆盖率和速度。第 10 轮在混合整数规划上比较相同时限内找到的解的质量。')}</p>
      <div class="oa-pair">
        <div>
          <h3>{t('Linear programs · v9', '线性规划 · v9')}</h3>
          <h4>{gap_title}</h4>
          <p>{t('Checked solutions on 27 small Netlib problems', '27 道小型 Netlib 题中通过可行性核验的题数')}</p>
          {''.join(bars)}
          <p>{t(f"v9 proved {lp['v9']['proved']} optima. Both peers reported numerical optimality on all 27. Median time before external checks was {ours:.2f} ms for v9, {copt:.2f} for COPT and {highs:.2f} for HiGHS.",
                f"v9 给出 {lp['v9']['proved']} 份精确最优证明。两家对照都报告 27 题数值最优。不计外部核验，v9 中位耗时 {ours:.2f} 毫秒，COPT 为 {copt:.2f} 毫秒，HiGHS 为 {highs:.2f} 毫秒。")}</p>
          <a href="#round-9">{t('Inspect the LP results', '查看 LP 实验')} →</a>
        </div>
        <div>
          <h3>{t('v10 · Six MIPLIB 2017 development cases', 'v10 · 6 道 MIPLIB 2017 开发题')}</h3>
          <h4>{t(f"{mip['checked']}/6 feasible, {mip['proved']}/6 proven optimal", f"{mip['checked']}/6 有可行解，{mip['proved']}/6 证明最优")}</h4>
          <p>{t('Mixed-integer programs · Objective quality', '混合整数规划 · 比较可行解的目标值')}</p>
          {''.join(totals)}
          <p>{t(f"Compared with v8, v10 found better solutions on {improved} models and stronger lower bounds on {tightened}. Both peers beat v10 on gen-ip054, where our cost exceeded COPT’s by {shortfall:.2f}.",
                 f"与 v8 相比，v10 在 {improved} 题上找到了更好的解，在 {tightened} 题上收紧了下界。两家对照都在 gen-ip054 上领先，v10 的成本比 COPT 高 {shortfall:.2f}。")}{pairing}</p>
          <a href="#round-10">{t('Inspect the matched integer results', '查看整数规划同场实验')} →</a>
        </div>
      </div>
      <p class="oa-foot">{t('<b>Matched tests.</b> Commercial COPT 9.0.1 and open-source HiGHS 1.10.0 ran on the same inputs and machine as each candidate. One thread, 10 seconds per attempt, four checked attempts required. All 27 LPs and six MIPLIB cases were known to us. The other 234 MIPLIB cases have no matched comparison with these peers. We have no matched runs with Gurobi, CPLEX or BARON.',
            '<b>同场条件。</b>商业求解器 COPT 9.0.1、开源求解器 HiGHS 1.10.0 与相应的实验版使用相同机器和输入，单线程，每次限时 10 秒，四次均通过核验才计入。27 道 LP 和 6 道 MIPLIB 题均为已知题，其余 234 道 MIPLIB 题没有这组同场对照。尚无 Gurobi、CPLEX 或 BARON 的同场成绩。')}</p>
      <p class="oa-foot">{bound_note}
        <a href="{prefix}rsi-v10/bounds.csv">{t('Bounds and gaps', '下界与差距')} · CSV</a>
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
        <a href="{prefix}rsi-v10/results.csv">{t('Per-model results', '完整数值')} · CSV</a> ·
        <a href="#round-7">{t('Earlier comparison in v7', '回看第 7 轮同场对照')} →</a>
      </details>
      <details id="prior-comparison">
        <summary>{t('Historical comparison on 11 public problems through v6', '截至 v6 的原始 11 题对照')}</summary>
        {original_comparison(lang)}
      </details>
      <div class="oa-back">{more}</div>
    </section>'''


def render(lang, homepage=False):
    def t(en, zh):
        return en if lang == 'en' else zh

    plan = 'https://github.com/SMU-DIGA/optimize-anything/blob/main/docs/' + t('plan.md', 'plan.zh-CN.md')
    panels = summary(9)['panels']
    retained = panels['netlib27']['v9']['proved']
    open_mips = 6 - summary(10)['public']['v10']['proved']
    return f'''<div class="progress-story">
    {rounds(lang, homepage, summary(6)['panels'], summary(7)['generated'])}
    {comparison(lang, homepage, panels)}
    <section id="next" aria-labelledby="next-title"><span id="decision"></span>
      <span class="oa-index">{t('03 / Next experiments', '03 / 下一轮实验')}</span>
      <h2 id="next-title">{t('What would count as progress?', '接下来，怎样才算有进展？')}</h2>
      <ol>
        <li><b>{t('Integer programs', '整数规划')}</b><span>{t(f'Tighten the bounds on the {open_mips} open MIPLIB cases. Compare with COPT and HiGHS on larger public models held out from development.',
              f'收紧 {open_mips} 道尚未证明最优的 MIPLIB 题的上下界。在未参与开发、更大规模的公开题上与 COPT 和 HiGHS 同场对照。')}</span></li>
        <li><b>{t('Linear programs', '线性规划')}</b><span>{t(f'Test larger public LPs under the same time limit and keep all {retained} Netlib proofs. Report solve time and proof verification time separately.',
              f'在相同时限下测试更大的公开 LP，保住现有 {retained} 份 Netlib 最优证明，分别报告求解和复验耗时。')}</span></li>
        <li><b>{t('Nonconvex problems', '非凸优化')}</b><span>{t('We matched all 168 polynomial reference values but proved only 91 optima. Tighten global bounds on the 42 coupled cases.',
              '168 道多项式题全部达到参考值，但只有 91 题证明了最优。下一步收紧 42 道耦合问题的全局下界。')}</span></li>
      </ol>
      <a href="{plan}">{t('Full research plan on GitHub', '在 GitHub 查看完整计划')} ↗</a>
    </section>
  </div>'''
