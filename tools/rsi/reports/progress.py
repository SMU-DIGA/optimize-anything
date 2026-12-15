"""Comparable RSI results shared by both public pages and both reports."""
import csv
from html import escape
import json
from pathlib import Path

from . import round_chart

DOCS = Path(__file__).resolve().parents[3] / 'docs'


def rows(filename):
    with (DOCS / filename).open(newline='') as stream:
        return list(csv.DictReader(stream))


def summary(version):
    return json.loads((DOCS / f'rsi-v{version}/summary.json').read_bytes())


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


def trajectory(lang):
    def t(en, zh):
        return en if lang == 'en' else zh

    labels = [t('Product', '产品版'), 'v3', 'v4', 'v5', 'v6']
    charts = []
    for metric, values in zip(('feasible', 'matches'), zip(*history())):
        *samples, target = values
        description = ', '.join(f'{label} {v}/11' for label, v in zip(labels + ['COPT'], values))
        points, dots = [], []
        for i, (label, value) in enumerate(zip(labels, samples)):
            x, y = 42 + 94*i, 188 - 14*value
            points.append(f'{x},{y}')
            dots.append(f'<circle cx="{x}" cy="{y}" r="5" fill="#8df0bf" stroke="#103d36" stroke-width="2"/>'
                        f'<text x="{x}" y="{y-13}" font-weight="700" fill="white">{value}</text>'
                        f'<text x="{x}" y="213" fill="#c7dbd7">{label}</text>')
        level = 188 - target*14
        message = (t('v6 returned a feasible solution on all 11, matching COPT.',
                     'v6 和 COPT 都在 11 题上交出了核验通过的可行解。') if metric == 'feasible' else
                   t('v6 matched 7 targets, COPT 8. All solvers missed the old SCAGR7 target.',
                     'v6 有 7 题达到参考值，COPT 有 8 题。各家均未命中 SCAGR7 的旧参考值。'))
        charts.append(f'''<div class="oa-plot oa-{metric}">
          <svg viewBox="0 0 462 225" role="img" aria-label="{description}" font-size="16" text-anchor="middle">
            <path d="M20 188H442 M20 132H442 M20 76H442" stroke="#375e56" fill="none"/>
            <path d="M20 {level}H442" stroke="#ffd096" stroke-width="2" stroke-dasharray="6 5"/>
            <text x="22" y="{level-11}" fill="#ffd096" text-anchor="start">COPT · {target}/11</text>
            <polyline points="{' '.join(points)}" stroke-width="3" stroke="#8df0bf" fill="none"/>
            {''.join(dots)}
          </svg>
          <p>{message}</p>
        </div>''')
    return f'''<div class="oa-history" id="trajectory">
      <h2>{t('Progress on 11 public problems', '同一组 11 道公开题上的进展')}</h2>
      <div class="oa-switch" role="group" aria-label="{t('Choose a metric', '选择指标')}">
        <input type="radio" id="oa-points" name="oa-history" checked>
        <label for="oa-points">{t('Checked solutions', '核验可行解')}</label>
        <input type="radio" id="oa-hits" name="oa-history">
        <label for="oa-hits">{t('Reference matches', '达到参考值')}</label>
        {''.join(charts)}
      </div>
      <small>{t('7 linear and 4 integer models, tested in separate rounds. The dashed line shows COPT in v6. Only integer models were retested in v7.',
                '7 道线性规划、4 道整数规划，分轮复测。虚线为 v6 同场的 COPT 成绩。v7 只复测了整数规划。')}</small>
    </div>'''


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

    trials = [
        (summary(5)['fresh']['overall'], t('Binary knapsack', '0–1 背包'),
         t('Dynamic programming found all 180 reference values. 35 still lack a proof.',
           '动态规划找到全部 180 个参考值，其中 35 题仍缺最优证明。')),
        (panels['netlib27'], t('Netlib linear programs', 'Netlib 线性规划'),
         t('Exact arithmetic verified the LP solutions. Eight of 17 additional models passed.',
           '用有理数复核单纯形法的解，新增的 17 题中有 8 题通过。')),
        (generated, t('Generated integer programs', '合成整数规划'),
         t('All 14 new proofs came from residual minimization. Packing stayed at 6/20.',
           '14 个新证明全部来自残差最小化，装填问题仍只证明了 6/20。')),
    ]
    proofs = []
    for i, (panel, name, note) in enumerate(trials, 5):
        n = panel['n']
        before, after = (panel[f'v{v}']['proved'] for v in [i-1, i])
        proofs.append(f'''<a class="oa-row oa-proof" data-round="{i}" href="{link(i)}">
          <span class="oa-version">v{i}</span><span><b>{name}</b><small>{note}</small></span>
          <span class="oa-bar">{before} → {after} / {n}
            <span aria-hidden="true"><i style="width:{100*before/n:.3f}%"></i><i style="width:{100*(after-before)/n:.3f}%"></i></span>
          </span><strong>+{after-before}</strong><span aria-hidden="true">↗</span></a>''')

    return f'''<section id="progress" aria-labelledby="progress-title">
      <span class="oa-index">{t('01 / RSI progress', '01 / RSI 进展')}</span>
      <h2 id="progress-title">{t('What improved in each round?', '七轮 RSI，分别改进了什么？')}</h2>
      <p>{t('In recursive self-improvement (RSI), AI proposes changes to the solver. We test each candidate against its predecessor and verify the results independently. These changes remain experimental. The released CLI is unchanged.',
            '递归自我改进（RSI）让 AI 提出算法改动。我们把候选版本与上一版逐题对比，再独立核验结果。以下是实验成绩，发布版命令行工具仍使用原算法。')}</p>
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
        <span>{t('Before → after / total', '之前 → 之后 / 总数')}</span><span>{t('Added', '新增')}</span>
      </div>
      {''.join(proofs)}
      <p class="oa-foot">{t('In v7 the number of certified lower bounds rose from 32 to 60. Median time rose from 108 to 152 ms. A lower bound proves optimality only when it meets the feasible objective.',
                         'v7 把有可验证下界的题数从 32 提高到 60，中位耗时从 108 增至 152 毫秒。对最小化问题，下界与可行解的目标值相等，才能据此证明最优。')}</p>
    </section>'''


def public_mips():
    """Compare worst checked objectives for minimization, before display rounding."""
    models, baseline = {}, {}
    for record in rows('rsi-v7/results.csv'):
        if record['family'] != 'public':
            continue
        engine = record['engine']
        if engine == 'v6':
            if record['checked'] == '1':
                baseline[record['name']] = float(record['worst_objective'])
            continue
        scores = models.setdefault(record['name'], {})
        if record['checked'] != '1' or engine in scores:
            raise ValueError('Expected one checked result per model and engine')
        scores[engine] = float(record['worst_objective'])
        if engine == 'v7':
            scores['lower'] = float(record['verified_lower'])

    def outcome(delta):
        if abs(delta) <= 1e-6:
            return 0
        return 1 if delta > 0 else -1

    records = {}
    for peer in ('copt', 'highs', 'best'):
        outcomes = []
        for score in models.values():
            reference = min(score['copt'], score['highs']) if peer == 'best' else score[peer]
            outcomes.append(outcome(score['v7'] - reference))
        records[peer] = tuple(outcomes.count(i) for i in (-1, 0, 1))
    if records != {'copt': (2, 2, 2), 'highs': (1, 1, 4), 'best': (0, 2, 4)}:
        raise ValueError('Review the integer comparison and the conclusion about the better peer')
    if len(baseline) != 4 or sum(models[name]['v7'] < value - 1e-6 for name, value in baseline.items()) != 3:
        raise ValueError('Review the change in integer objectives since v6')
    return models, baseline, records


def comparison(lang, homepage, panels):
    def t(en, zh):
        return en if lang == 'en' else zh

    prefix = '../' if homepage else ''
    models, baseline, records = public_mips()
    totals = []
    for peer, name in [('copt', 'COPT'), ('highs', 'HiGHS')]:
        counts = records[peer]
        labels = t(('better', 'tied', 'worse'), ('胜', '平', '负'))
        cells = ''.join(f'<span>{n} {label}</span>' for n, label in zip(counts, labels))
        totals.append(f'''<div class="oa-record" data-peer="{peer}" data-record="{'/'.join(map(str, counts))}">
          <b>vs {name}</b>{cells}</div>''')

    def fmt(value):
        return f'{value:.3f}'.rstrip('0').rstrip('.').replace('-', '−')

    lines = []
    for name, score in models.items():
        delta = score['v7'] - score['copt']
        sign = '+' if delta > 1e-6 else ''
        diff = t('Tie', '持平') if abs(delta) <= 1e-6 else sign + fmt(delta)
        cells = ''.join(f'<td>{fmt(score[key])}</td>' for key in ('v7', 'copt', 'highs', 'lower'))
        previous = fmt(baseline[name]) if name in baseline else '—'
        lines.append(f'<tr data-model="{escape(name)}"><th scope="row">{escape(name)}</th>'
                     f'<td>{previous}</td>{cells}<td>{diff}</td></tr>')

    latency = summary(6)['shared_lp_ms']
    ours, copt = (f"{latency[k]['elapsed_s']:.2f}" for k in ('v6', 'copt'))
    lp = panels['netlib27']
    bars = []
    for engine, name in [('v5', 'v5'), ('v6', 'v6'), ('copt', 'COPT'), ('highs', 'HiGHS')]:
        n = lp[engine]['checked']
        bars.append(f'''<div class="oa-lp"><span>{name}</span>
          <span aria-hidden="true"><i style="width:{100*n/lp['n']:.3f}%"></i></span>
          <b>{n}/{lp['n']}</b></div>''')

    more = (f'<a href="#trajectory">{t("See the 11-model trend", "回看 11 题进展曲线")} ↑</a>' if homepage else
            f'<details><summary>{t("Compare the same 11 problems over time", "查看同一组 11 题的历次成绩")}</summary>{trajectory(lang)}</details>')
    return f'''<section id="gap" aria-labelledby="gap-title">
      <span class="oa-index">{t('02 / Commercial comparison', '02 / 商业求解器对照')}</span>
      <h2 id="gap-title">{t('How far are we from COPT?', '我们离 COPT 还有多远？')}</h2>
      <p>{t('On the original 11 problems, v6 matched COPT on feasibility (11/11) and trailed by one reference match (7 vs 8). The gap widens on a larger set of linear programs.',
            '原来 11 题上，v6 和 COPT 都有 11 道核验可行解，达到参考值的题数是 7 比 8。扩展到更多线性规划题后，差距明显增大。')}</p>
      <div class="oa-pair">
        <div>
          <h3>{t('Linear programs · v6', '线性规划 · v6')}</h3>
          <h4>{t('9 fewer feasible solutions', '少解出 9 题')}</h4>
          <p>{t('Checked solutions on 27 small Netlib problems', '27 道小型 Netlib 题中通过可行性核验的题数')}</p>
          {''.join(bars)}
          <p>{t(f'We proved all 18 optima. Both peers reported numerical optimality on all 27. On the shared 18 only, median runtime before external checks was {ours} ms for v6 and {copt} ms for COPT.',
                f'v6 的 18 个解均有精确最优证明。两家对照都报告 27 题数值最优。只看共同解出的 18 题，不计外部核验，v6 中位耗时 {ours} 毫秒，COPT 为 {copt} 毫秒。')}</p>
          <a href="#round-6">{t('Inspect the LP results', '查看 LP 实验')} →</a>
        </div>
        <div>
          <h3>{t('Mixed-integer programs · v7', '混合整数规划 · v7')}</h3>
          <h4>{t('2 wins, 2 ties, 2 losses vs COPT', '对 COPT，2 胜 2 平 2 负')}</h4>
          <p>{t('Objective quality on 6 MIPLIB 2017 problems', '6 道 MIPLIB 2017 题，比较可行解的目标值')}</p>
          {''.join(totals)}
          <p>{t('v7 improved three of v6’s four solutions and solved two more. All three solvers found six feasible solutions. On four, at least one rival did better. We proved one optimum.',
                 'v7 改进了 v6 的 4 个解中的 3 个，又解出 2 题。三方均有 6 个可行解。逐题取两家对照中较好的成绩，v7 有 4 题落后，只证明了 1 题最优。')}</p>
          <a href="#round-7">{t('Inspect the integer results', '查看整数规划实验')} →</a>
        </div>
      </div>
      <p class="oa-foot">{t('<b>Matched tests.</b> Commercial COPT 9.0.1 and open-source HiGHS 1.10.0 ran on the same inputs and machine as each candidate. One thread, 10 seconds per attempt, four checked attempts required. v7 tested integer programs only. All six MIPLIB cases were used in development. The other 234 remain untested. We have no matched runs with Gurobi, CPLEX or BARON.',
            '<b>同场条件。</b>商业求解器 COPT 9.0.1、开源求解器 HiGHS 1.10.0 与相应的实验版使用相同机器和输入，单线程，每次限时 10 秒，四次均通过核验才计入。v7 只测了整数规划。6 道 MIPLIB 题均参与过开发，其余 234 题未测。尚无 Gurobi、CPLEX 或 BARON 的同场成绩。')}</p>
      <details id="objectives">
        <summary>{t('Compare all six objective values and our certified bounds', '逐题比较 6 个目标值和我们的可验证下界')}</summary>
        <p>{t('Lower is better. We take the worst objective over four runs. A difference of at most 10⁻⁶ counts as a tie before rounding. A dash means no checked solution. The last column compares v7 with COPT.',
              '目标值越小越好，每题取四次中最差的值。四舍五入前绝对差不超过 10⁻⁶ 计平。横线表示没有通过核验的解，末列为 v7 减去 COPT。')}</p>
        <div class="oa-scroll" tabindex="0" role="region" aria-label="{t('Integer objectives', '整数规划目标值')}">
          <table><thead><tr><th scope="col">{t('Model', '模型')}</th><th scope="col">v6</th><th scope="col">v7</th>
          <th scope="col">COPT</th><th scope="col">HiGHS</th><th scope="col">{t('v7 lower bound', 'v7 下界')}</th><th scope="col">v7 − COPT</th>
          </tr></thead><tbody>{''.join(lines)}</tbody></table>
        </div>
        <p>{t('On neos5 all three got 15, but the v7 proof only narrows the optimum to [13, 15]. On pk1 our 19 costs 26.7% more than COPT’s 15.',
              'neos5 上三方都得到 15，但 v7 只能证明最优值在 [13, 15] 之间。pk1 上我们的成本为 19，比 COPT 的 15 高 26.7%。')}</p>
        <a href="{prefix}rsi-v7/results.csv">{t('Per-model results', '完整数值')} · CSV</a>
      </details>
      <div class="oa-back">{more}</div>
    </section>'''


def render(lang, homepage=False):
    def t(en, zh):
        return en if lang == 'en' else zh

    plan = 'https://github.com/SMU-DIGA/optimize-anything/blob/main/docs/' + t('plan.md', 'plan.zh-CN.md')
    panels = summary(6)['panels']
    generated = summary(7)['generated']
    return f'''<div class="progress-story">
    {rounds(lang, homepage, panels, generated)}
    {comparison(lang, homepage, panels)}
    <section id="next" aria-labelledby="next-title"><span id="decision"></span>
      <span class="oa-index">{t('03 / Next experiments', '03 / 下一轮实验')}</span>
      <h2 id="next-title">{t('What would count as progress?', '接下来，怎样才算有进展？')}</h2>
      <ol>
        <li><b>{t('Integer programs', '整数规划')}</b><span>{t('Test verifiable cuts on the 14 packing problems still missing a proof. Preserve every previous solution and score fresh cases separately.',
              '在还缺最优证明的 14 道装填题上测试可复核的割平面。保住已有解的质量，另用新题单独计分。')}</span></li>
        <li><b>{t('Linear programs', '线性规划')}</b><span>{t('Handle explicit bounds and fixed variables on the 9 open Netlib cases. Keep all 18 existing proofs.',
              '处理剩余 9 道 Netlib 题中的显式边界和固定变量，同时保留已有的 18 个最优证明。')}</span></li>
        <li><b>{t('Nonconvex problems', '非凸优化')}</b><span>{t('We matched all 168 polynomial reference values but proved only 91 optima. Tighten global bounds on the 42 coupled cases.',
              '168 道多项式题全部达到参考值，但只有 91 题证明了最优。下一步收紧 42 道耦合问题的全局下界。')}</span></li>
      </ol>
      <a href="{plan}">{t('Full research plan on GitHub', '在 GitHub 查看完整计划')} ↗</a>
    </section>
  </div>'''
