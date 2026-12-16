"""Public Netlib, MIPLIB, TSPLIB and CVRPLIB experiments with separate evaluation rules."""
from fractions import Fraction

from . import routing
from .milp_rounds import downloads


def _decision(lang, result):
    if lang == 'en':
        return 'Passed' if result['passed'] else 'Missed'
    return '通过' if result['passed'] else '未通过'


def overview(lang, report, lp, mip, tsp):
    def t(en, zh):
        return en if lang == 'en' else zh

    def heading(title, measure, count):
        return f'''<div class="oa-row oa-proof oa-labels">
        <h3>{title}<small class="oa-compact-note">{measure} · {count} · {t('Median time', '耗时中位数')}</small></h3>
        <span>{measure}</span><span>{count}</span><span>{t('Median time', '耗时中位数')}</span>
      </div>'''

    def row(i, label, detail, measure, previous, gained, n, count, stats):
        total = stats['n']
        return f'''<a class="oa-row oa-proof" data-round="{i}" href="{report}#round-{i}">
          <span class="oa-version">v{i}</span><span><b>{label}</b><small>{detail}</small></span>
          <span class="oa-bar">{measure}
            <span aria-hidden="true"><i style="width:{100*previous/n:.3f}%"></i><i style="width:{100*gained/n:.3f}%"></i></span>
          </span><strong>{count}</strong>
          <span class="oa-cost">{stats['median_ms']:.0f} ms<small>{t(f'All {total} models',f'全部 {total} 题')}</small></span>
          <span aria-hidden="true">↗</span></a>'''

    linear = [heading(t('Netlib · regression only', 'Netlib · 仅回归测试'),
                      t('Proofs in archive', '累计已有证明'), t('New', '新增'))]
    for i, old, label in [(15, 'v9', t('Rational recovery', '还原有理数解与对偶价格')),
                          (16, 'v15', t('Exact sparse basis solve', '稀疏基精确求解'))]:
        new = f'v{i}'
        stats = lp['total'][new]
        a, b, n = lp['total'][old]['proved'], stats['proved'], stats['n']
        detail = _decision(lang, lp[new]) + ' · ' + t(f'{stats["fresh"]} proved twice', f'本次两遍均证明 {stats["fresh"]} 题')
        linear.append(row(i, label, detail, f'{a} → {b} / {n}', a, b-a, n, f'+{b-a}', stats))
    integer = [heading(t('MIPLIB · 16 held out', 'MIPLIB · 16 道留出题'),
                       t('Held-out gains', '留出题改善数'), t('All 64', '全组'))]
    for i, old, label in [(17, 'v14', t('Stronger lower bounds', '加强下界')),
                          (18, 'v17', t('Feasibility pump', '可行性泵')),
                          (19, 'v18', t('Restricted branching', '局部分支搜索'))]:
        new = f'v{i}'
        decision = mip[new]
        gains = len(decision['gains'])
        n = mip['by_split']['held_out'][new]['n']
        total = sum(map(len, decision['improved_by_split'].values()))
        detail = _decision(lang, decision) + ' · ' + t(f'vs {old}', f'对照 {old}')
        integer.append(row(i, label, detail, f'{gains} / {n}', 0, gains, n, total, mip['total'][new]))
    tours = [heading(t('Traveling salesperson · TSPLIB', '组合优化 · 旅行商'),
                     t('Proved optimal', '证明最优'), t('New', '新增'))]
    for i, prev, label in [(20, 'base', t('Tour search and 1-tree bounds', '路线搜索与 1-树下界')),
                           (21, 'v20', t('Branch and cut', '分支切割'))]:
        stage = f'v{i}'
        stats = tsp['total'][stage]
        a, b, n = tsp['total'][prev]['optimal'], stats['optimal'], stats['n']
        detail = _decision(lang, tsp[stage]) + ' · ' + t(
            f'{stats["matched"]} matched the reference', f'{stats["matched"]} 题达到参考值')
        tours.append(row(i, label, detail, f'{a} → {b} / {n}', min(a, b), abs(b-a), n, f'{b-a:+}', stats))
    routes, _ = routing.study()
    group = routes['by_split']
    vehicles = [heading(t('Vehicle routing · CVRPLIB', '组合优化 · 车辆路径'),
                        t('Improved · X', '改善题数 · X'), 'XML100')]
    for i, prev, metric, label in [
            (22, 'base', 'median_error_pct', t('Shorter routes', '缩短总里程')),
            (23, 'v22', 'median_gap_pct', t('Higher lower bounds', '提高下界'))]:
        version = f'v{i}'
        detail = _decision(lang, routes['gates'][version]) + ' · ' + ' · '.join(
            f'{name} {group[key][prev][metric]:.2f}% → {group[key][version][metric]:.2f}%'
            for key, name in routing.PANELS.items())
        n = group['regression'][version]['n']
        improved = group['regression'][version]['improved']
        held = group['held_out'][version]
        vehicles.append(row(i, label, detail, f'{improved} / {n}', 0, improved, n,
                            f'{held["improved"]}/{held["n"]}', routes['total'][version]))
    carried = lp['total']['v15']['archived_only']
    return f'''{''.join(linear)}
      <p class="oa-foot">{t(f'We started with the v9 archive. On {carried} models v15 relied on an earlier proof. Only the new attempts have times here.',
          f'从 v9 的证明库起步。v15 有 {carried} 题仅靠旧证明保留，耗时只统计本次尝试。')}
        <a href="{report}#round-15">{t('Fresh proofs and timing rules', '查看本次证明数和计时规则')} →</a></p>
      {''.join(integer)}
      <p class="oa-foot">{t('Counts show models that improved in all three runs, among the 16 held out and across all 64. Each round needs a held-out gain. Times accumulate from launch.',
          '分别列出 16 道留出题和全部 64 道题中连续三次都改善的题数。每轮须在留出题上有进展。耗时从进程启动累计。')}
        <a href="{report}#round-17">{t('Decisions, costs and gaps', '查看验收结果、成本与差距')} →</a></p>
      {''.join(tours)}
      <p class="oa-foot">{t('A tour can match the published distance while the proof is still open. We count a proof only when the tour length equals the verified lower bound in all three runs. Times accumulate from launch.',
          '路线达到公开最短距离时，可能仍缺少证明。只有三次运行中路线长度都等于独立核验的下界，才计作证明最优。耗时从启动累计。')}
        <a href="{report}#round-20">{t('Tour lengths and proofs', '查看路线长度和最优证明')} →</a></p>
      {''.join(vehicles)}
      <p class="oa-foot">{t('On both X and the held-out XML100 sample, v22 aimed to halve the median distance from the reference and v23 to halve the median certified gap. Improvements must hold for all three seeds on at least 85 X and 38 XML100 problems. Times include all earlier stages in this experiment.',
          'X 回归组和 XML100 留出组各自都要把差距中位数减半。v22 衡量路线与参考值的偏差，v23 衡量可证明差距。每轮至少 85 道 X 组题、38 道 XML100 题在三种种子下都要改善。耗时从本次实验的基线启动时累计。')}
        <a href="{report}#round-22">{t('Routes and certificates', '查看路线和证书')} →</a></p>'''


def _assets(lang, version, alt):
    chart = f'rsi-v{version}/curves' + ('.svg' if lang == 'en' else '.zh-CN.svg')
    return f'''<a href="{chart}"><img style="width:100%;max-width:900px" loading="lazy" src="{chart}" alt="{alt}"></a>
      {downloads(lang, version)}'''


def lp_evidence(lang, summary):
    def t(en, zh):
        return en if lang == 'en' else zh

    total = summary['total']
    rows = []
    for v in ('v15', 'v16'):
        r = total[v]
        rows.append(f'''<tr><th scope="row">{v} · {_decision(lang, summary[v])}</th>
          <td>{r["fresh"]}</td><td>{r["archived_only"]}</td><td>{r["proved"]}</td>
          <td>+{len(summary[v]["gains"])}</td><td>{r["under_1s"]}</td><td>{r["median_ms"]:.1f}</td></tr>''')
    retained = total['v9']['proved']
    latest = total['v16']
    return f'''<section class="v5-result" id="round-15">
      <h3>{t('Round 15 · Recover exact proofs from floating-point solutions', '第 15 轮 · 从浮点解还原精确证明')}</h3>
      <p class="lede">{t(f'The v9 archive held {retained} proofs for 98 Netlib models. We ran the same 98 again. v15 reads sparse MPS data and uses HiGHS 1.10.0 simplex to propose a point and dual prices. A rational approximation counts only when an independent check on the original model proves a zero gap.',
          f'98 道 Netlib 旧题中，v9 已有 {retained} 份证明。这一轮重测全部旧题。v15 稀疏读入 MPS，用 HiGHS 1.10.0 单纯形法提出解和对偶价格，再还原为有理数。只有在原模型上独立核验可行且差距为零才计入。')}</p>
      <h3 id="round-16">{t('Round 16 · Solve the basis in exact arithmetic', '第 16 轮 · 用精确算术重解单纯形基')}</h3>
      <p>{t(f'v16 keeps each v15 success. When the fit fails it tightens tolerances and solves the sparse basis with rational elimination. It proved {latest["fresh"]} optima in both runs, including {latest["under_1s"]} within one second both times.',
          f'v16 保留 v15 本次成功的证明。还原失败时收紧容差，用有理数消元重解稀疏基。两次都证明最优的有 {latest["fresh"]} 题，其中 {latest["under_1s"]} 题两次都在 1 秒内完成。')}</p>
      <div class="table-scroll"><table><thead><tr><th>Netlib · 98</th>
        <th>{t('Proved twice','本次两遍均证明')}</th><th>{t('Earlier proof only','仅旧证明')}</th>
        <th>{t('Archive total','累计证明')}</th><th>{t('Added','新增')}</th>
        <th>{t('Both ≤ 1 s','两遍均 ≤ 1 秒')}</th><th>{t('Median (ms)','耗时中位数（毫秒）')}</th>
      </tr></thead><tbody>{''.join(rows)}</tbody></table></div>
      <p class="note">{t('Each round must add at least one proof to the archive, preserve all earlier proofs without contradiction and have no worker error. These are regression results. There were no unseen LPs.',
          '每轮须在原证明库上新增至少一份证明，旧证明不能丢失或出现矛盾，工作进程不能报错。这里只做回归测试，没有新的留出题。')}</p>
      <p class="note">{t(f'{summary["attempts"]} cold processes, one thread and 10 seconds each. Times include startup, preceding stages and failed attempts. We take a median per model, then across models. Earlier proofs earn no timing credit. Neither v9 nor COPT was timed alongside these runs.',
          f'{summary["attempts"]} 次冷启动，每次单线程限时 10 秒。从启动累计计时，包含前置阶段和失败尝试。先对每题取中位数，再对全组取中位数。旧证明没有计时成绩。v9 和 COPT 均未同场计时。')}</p>
      {_assets(lang, 16, t('Netlib proofs and elapsed time', 'Netlib 证明数与耗时'))}
    </section>'''


def cascade_evidence(lang, summary, results):
    def t(en, zh):
        return en if lang == 'en' else zh

    def result(v):
        entry = summary[v]
        groups = entry['improved_by_split']
        reg, related, held = (len(groups[k]) for k in ('regression', 'related', 'held_out'))
        failures, losses = len(entry['failures']), len(entry['lost_endpoints'])
        label = _decision(lang, entry)
        return f'<b>{label}</b> · ' + t(
            f'Gains on {held}/16 held out, {related}/6 related and {reg}/42 regression models. '
            f'{failures} failed runs and {losses} losses of prior results.',
            f'改善了 {held}/16 道留出题、{related}/6 道关联题和 {reg}/42 道回归题。运行失败 {failures} 次，原结果退步或丢失 {losses} 项。')

    rows = []
    for version in ('v14', 'v17', 'v18', 'v19'):
        group = summary['total'][version]
        cells = ''.join(f'<td>{group[field]:.0f}</td>' for field in
                        ('feasible', 'within_1pct', 'bounded', 'certified_1pct', 'optimal', 'median_ms'))
        rows.append(f'<tr><th scope="row">{version}</th>{cells}</tr>')
    latest = summary['total']['v19']
    # Contrast a new proof, a reference match and a cheaper solution with no finite bound.
    example = {(r['name'], r['engine']): r for r in results}
    proof = example['enlight_hard', 'v17']
    match = example['p200x1188c', 'v18']
    improved = [example['binkar10_1', v] for v in ('v17', 'v18', 'v19')]
    if (proof['optimal'] != '1' or example['enlight_hard', 'v14']['optimal'] != '0'
            or match['cost'] != match['v38_value'] or match['optimal'] != '0'
            or improved[-1]['bounded'] != '0'):
        raise ValueError('Review example claims for rounds 17–19')
    costs = ' → '.join(f'{float(Fraction(r["cost"])):,.2f}' for r in improved)
    return f'''<section class="v5-result" id="round-17">
      <h3>{t('Round 17 · Can we raise the lower bound?', '第 17 轮 · 下界能否提高？')}</h3>
      <p class="lede">{t('We reran v14 on 42 previous models and added 22 larger models. We froze all three proposals together. Six new models may be related to earlier ones, leaving 16 for acceptance tests.',
          '在原有的 42 题上重跑 v14，再增加 22 道较大的题。三个方案同时冻结。新增题中 6 道可能与旧题有关联，余下 16 道用于验收。')}</p>
      <p>{t('v17 checks dual prices, binary parity and lower bounds on both sides of an integer split. A gain means a first finite bound, a closed gap or a rise of at least 10⁻⁶ × max(1, |previous bound|).',
          'v17 核验对偶价格、二元变量的奇偶约束和整数分支两侧的下界。首次给出有限下界、消除原有差距，或下界提高至少 10⁻⁶ × max(1, |原下界|) 才算改善。')} {result('v17')}</p>
      <p>{t(f'On the regression model <code>enlight_hard</code>, the bound reached the verified cost of {proof["cost"]}. This closed the gap and proved optimality.',
            f'在回归题 <code>enlight_hard</code> 上，下界提高到已核验的成本 {proof["cost"]}，从而证明了最优性。')}</p>
      <h3 id="round-18">{t('Round 18 · Search for feasible points', '第 18 轮 · 寻找可行解')}</h3>
      <p>{t('A feasibility pump alternates rounding with continuous LP projections that consider both distance and cost. For v18 and v19 a gain means a first verified solution or a strictly cheaper one.',
          '可行性泵交替取整并解连续线性规划，投影时兼顾距离和成本。v18 和 v19 以首次得到核验通过的解或严格降低成本为改善。')} {result('v18')}</p>
      <p>{t(f'On the held-out model <code>p200x1188c</code>, v18 matched the reference cost of {match["cost"]}. Its lower bound was {match["lower"]}, leaving optimality open.',
            f'在留出题 <code>p200x1188c</code> 上，v18 达到参考最优值 {match["cost"]}，但下界为 {match["lower"]}，尚未证明最优。')}</p>
      <h3 id="round-19">{t('Round 19 · Search near an existing solution', '第 19 轮 · 在已有解附近搜索')}</h3>
      <p>{t('v19 frees a subset of integer variables and branches on fractional values in the LP relaxation. HiGHS solves continuous LPs only. Every retained point and bound undergoes exact replay.',
          'v19 放开部分整数变量，在连续松弛的非整数值上分支。HiGHS 只解连续线性规划。每个保留的解和下界都要精确复验。')} {result('v19')}</p>
      <p>{t(f'On <code>binkar10_1</code>, costs fell from v17 through v19 ({costs}). This is the one model without a verified finite lower bound. Across the panel, v19 lowered costs without increasing the number within 1% of the reference.',
            f'<code>binkar10_1</code> 从 v17 到 v19 的成本逐步下降（{costs}）。这是唯一没有核验出有限下界的题。v19 降低了部分题目的成本，全组距参考最优值 1% 以内的题数保持不变。')}</p>
      <p class="note">{t('Each stage needs an improvement on the same held-out model in all three paired runs. A failed process or a weaker or missing result against the preceding stage or published v14 results disqualifies it. Each later stage runs on the complete preceding pipeline even if an earlier stage misses.',
          '每个阶段都须在同一道留出题上连续三次对照均有改善。进程失败、相对上一阶段或已公布 v14 的解或下界变差或丢失，均不通过。前一阶段未通过，后续实验仍沿用完整流程。')}</p>
      <div class="table-scroll"><table><thead><tr><th>MIPLIB · 64</th>
        <th>{t('Feasible','可行解')}</th><th>{t('Within 1% of ref.','距参考值 ≤ 1%')}</th>
        <th>{t('Finite bounds','有限下界')}</th><th>{t('Certified gap ≤ 1%','核验差距 ≤ 1%')}</th>
        <th>{t('Proved optimal','已证最优')}</th><th>{t('Median (ms)','耗时中位数（毫秒）')}</th>
      </tr></thead><tbody>{''.join(rows)}</tbody></table></div>
      <p class="note">{t(f'We take the worst cost and weakest bound across runs. MIPLIB v38 optima enter only after timing. The denominator includes {latest["reference_infeasible"]} models listed as infeasible. Our certified gap uses verified values (U − L) / max(1, |U|). Only equality proves optimality.',
          f'每题取三次中最差的成本和最弱的下界。计时完成后才比对 MIPLIB v38 最优值，分母保留官方标记为不可行的 {latest["reference_infeasible"]} 题。核验差距仅用已验证的成本 U 和下界 L 计算，公式为 (U − L) / max(1, |U|)。两者相等才证明最优。')}</p>
      <p class="note">{t(f'{summary["attempts"]} cold processes, one thread each. All stages share 10 seconds. Time runs from launch to each checked result. We take medians per model, then over models. Progress inside v12 is hidden. Offline replay is separate.',
          f'{summary["attempts"]} 次冷启动，单线程，各阶段合计限时 10 秒。从启动计时到各阶段交回核验结果。先逐题取中位数，再取全组中位数。v12 内部进展不可见，离线复验另计。')}</p>
      {_assets(lang, 19, t('MIPLIB quality and cumulative time', 'MIPLIB 解质量与累计耗时'))}
    </section>'''


def tsp_evidence(lang, summary, results):
    """Score TSPLIB tours and lower bounds separately, including reference matches without proofs."""
    def t(en, zh):
        return en if lang == 'en' else zh

    groups = summary['by_split']
    engines = ('base', 'v20', 'v21')
    if (summary['attempts'] != 120 or any(summary['total'][v]['n'] != 40 for v in engines)
            or any(groups[split][v]['n'] != n for v in engines
                   for split, n in [('regression', 2), ('related', 6), ('held_out', 32)])):
        raise ValueError('Review the TSPLIB panel and protocol')

    def decision(v):
        record = summary[v]
        shorter, stronger, closed = (len(record[key]) for key in ('tour_gains', 'bound_gains', 'new_proofs'))
        return f'''<p><strong>{v} · {_decision(lang, record)}</strong> · {t(
            f'On 32 held-out problems, {shorter} tours became shorter and {stronger} lower bounds rose. The checker proved {closed} more optima. These counts overlap.',
            f'32 道留出题中，{shorter} 道路线变短，{stronger} 道下界提高，新增 {closed} 份最优证明。同一道题可以计入多项。')}</p>'''

    rows = []
    for v in engines:
        r = summary['total'][v]
        label = t('Baseline', '基线') if v == 'base' else v
        gap = '—' if r['median_gap_pct'] is None else f'{r["median_gap_pct"]:.2f}%'
        rows.append(f'''<tr><th scope="row">{label}</th>
          <td>{r["feasible"]}</td><td>{r["matched"]}</td><td>{r["optimal"]}</td>
          <td>{groups["held_out"][v]["optimal"]} / 32</td><td>{gap}</td>
          <td>{r["median_ms"]:.1f}</td></tr>''')

    # The two earlier tours had matching references but their lower bounds did not close.
    examples = {(r['name'], r['engine']): r for r in results if r['name'] in ('gr17', 'fri26')}
    latest = summary['total']['v21']
    open_count = latest['n'] - latest['optimal']
    unproved_matches = latest['matched'] - latest['optimal']
    unfinished = [r for r in results if r['engine'] == 'v21' and r['matched'] == '0']
    if len(unfinished) != 1 or unfinished[0]['name'] != 'kroB150' or unfinished[0]['feasible'] != '1':
        raise ValueError('Review the remaining TSPLIB tour gap')
    lower, ref, cost = (int(unfinished[0][k]) for k in ('lower', 'reference', 'cost'))
    diagram = 'rsi-v21/tours' + t('.svg', '.zh-CN.svg')
    tours = {r['engine']: r for r in results if r['name'] == 'ch150'}
    lengths = ' → '.join(tours[v]['cost'] for v in engines)
    if tours['v21']['optimal'] != '1':
        raise ValueError('Review the ch150 diagram and caption')
    pairs = []
    for name in ('gr17', 'fri26'):
        old = examples[name, 'base']
        if old['matched'] != '1' or old['optimal'] != '0':
            raise ValueError('Review the historical TSPLIB comparison')
        bounds = ' → '.join(examples[name, v]['lower'] or '—' for v in engines)
        pairs.append(f'<code>{name}</code> ({old["cost"]}) · {bounds}')
    return f'''<section class="v5-result" id="round-20">
      <h3>{t('Round 20 · Shorter tours and stronger lower bounds', '第 20 轮 · 缩短旅行商路线，收紧下界')}</h3>
      <p class="lede">{t('How do you know a round trip through every city is as short as possible? The previous search matched the published distance on two problems. It still left room for improvement under our own bounds. Compare the verified lower bounds from the baseline, v20 and v21. The tour length is in parentheses.',
          '一条路线经过每座城市恰好一次，再回到起点。怎样证明它已经最短？此前两道题的路线都达到了公开最优值，但当时的下界还不足以证明最优。括号里是路线长度，右侧依次是基线、v20 和 v21 的核验下界。')}</p>
      <p>{"<br>".join(pairs)}</p>
      <p>{t('The baseline runs the earlier six-start 2-opt search and assignment bound on up to 150 cities, up from 96. v20 reconnects three edges at a time and computes a minimum 1-tree. Set aside one city, span the others with a minimum tree, then add the two cheapest edges back to that city. Every tour is a 1-tree. Adjusting vertex penalties can raise the bound while keeping every tour’s cost unchanged after correction.',
          '基线沿用六个起点的 2-opt 搜索和指派下界，把输入上限从 96 个城市扩大到 150 个。v20 尝试断开三条边再重新连接，并计算最小 1-树。先移出一座城市，在其余城市上求最小生成树，再接回连接该城市的两条最便宜的边。每条完整路线都是一棵 1-树。调整顶点权重可以收紧下界，扣回权重后，完整路线的成本保持不变。')}</p>
      {decision('v20')}
      <h3 id="round-21">{t('Round 21 · Rule out disconnected cycles', '第 21 轮 · 通过分支切割排除孤立子回路')}</h3>
      <p>{t('A tour has two edges at each city. It crosses the boundary of any nonempty proper subset of cities an even number of times, at least twice. v21 adds cuts based on these rules and can branch on whether a tour uses a given edge. HiGHS solves continuous relaxations. The checker uses integer arithmetic to verify the lower bounds and covers both branches at every split.',
          '每座城市都接两条边。任取非空且不含全部城市的集合，完整路线穿过其边界的次数必为偶数，至少两次。v21 据此加入割平面，还可以按是否经过某条边分支。HiGHS 求解连续松弛。核验器用整数算术复验下界，每次分支都检查两侧。')}</p>
      {decision('v21')}
      <p><code>ch150</code> · {t('Tour length', '路线长度')} <strong>{lengths}</strong>{t('.', '。')}
        {t('The v21 lower bound reaches the length of the new tour, proving optimality. Open the diagram to compare the edges that changed.',
           'v21 的下界提高到新路线的长度，证明了最优。打开大图查看替换了哪些边。')}</p>
      <a href="{diagram}"><img style="width:100%;max-width:1080px" loading="lazy" src="{diagram}"
        alt="{t('Tours of the same 150 cities at the baseline, v20 and v21', '同一组 150 个城市在基线、v20 和 v21 中的路线')}"></a>
      <div class="table-scroll"><table><thead><tr><th>TSPLIB · 40</th>
        <th>{t('Valid tours','可行路线')}</th><th>{t('Reference matches','达到参考值')}</th>
        <th>{t('Proved optimal','证明最优')}</th><th>{t('Held-out proofs','留出题证明')}</th>
        <th>{t('Median certified gap','可证明差距中位数')}</th><th>{t('Median time (ms)','耗时中位数（毫秒）')}</th>
      </tr></thead><tbody>{''.join(rows)}</tbody></table></div>
      <p>{t(f'v21 certified a gap of at most 1% on {latest["certified_1pct"]} problems. Of the {open_count} still missing proofs, {unproved_matches} already have a tour that matches the published optimum. '
          f'On <code>kroB150</code> the tour length of {cost:,} exceeds the reference of {ref:,} by {cost-ref}. Our lower bound of {lower:,} leaves room for a saving of up to {cost-lower}.',
          f'v21 能证明 {latest["certified_1pct"]} 道题的差距不超过 1%。仍缺最优证明的 {open_count} 道题中，{unproved_matches} 道的路线已经达到公开最优值。'
          f'另一道 <code>kroB150</code> 的路线长度为 {cost:,}，比参考值 {ref:,} 多 {cost-ref}。按我们自己的下界 {lower:,}，最多还可能缩短 {cost-lower}。')}</p>
      <p class="note">{t('The panel covers all 40 symmetric TSPLIB problems with 15–150 cities. We kept the two earlier problems and six other gr instances separate from the 32 held out. Grouping by name cannot guarantee independence. v20 needed gains on at least four held-out problems, with at least one shorter tour and one stronger bound. v21 needed a new proof on a held-out problem. Gains must hold in all three runs. A failed run, a weaker result or a change in cost or bound between repeats blocks acceptance.',
          'TSPLIB 中有 40 道 15 至 150 个城市的对称旅行商题，全部计时。除两道旧题和另外六道 gr 系列题，余下 32 道用于留出验收。按题名分组无法保证来源独立。v20 须改善至少四道留出题，其中至少一道路线变短、一道下界提高。v21 须在留出题中新增至少一份证明。三次运行都要改善才计数。只要有一次失败、已有解或下界变差，或重复运行时成本或下界不一致，该轮就不能通过。')}</p>
      <p class="note">{t('Each of 120 cold starts gives the three stages a shared 10 seconds. The table reports cumulative time, taking a median per problem and then across problems. The certified gap is the tour length minus the verified lower bound, divided by the tour length. Only equality proves optimality. There was no peer run.',
          '120 次冷启动，单次三个阶段共用 10 秒。累计耗时先按题取中位数，再跨题取中位数。可证明差距等于路线长度减去下界，再除以路线长度。只有两者相等才算证明最优。本次没有同场求解器对照。')}
        <a href="rsi-v21/instances.csv" download>{t('Instance list','题目清单')}</a></p>
      {_assets(lang, 21, t('TSPLIB tour quality, proofs and time', 'TSPLIB 路线质量、证明和耗时'))}
    </section>'''


def routing_evidence(lang):
    def t(en, zh):
        return en if lang == 'en' else zh

    report, stages = routing.study()
    groups = report['by_split']
    sample = 'X-n101-k25'
    old, route, bound = (stages[key][sample] for key in routing.STAGES)
    latest = report['total']['v23']
    rows = []
    for split, name in routing.PANELS.items():
        for stage in routing.STAGES:
            s = groups[split][stage]
            label = t('Baseline', '基线') if stage == 'base' else stage
            rows.append(f'''<tr><th scope="row">{name} · {label}</th>
              <td>{s["median_error_pct"]:.2f}%</td><td>{s["within_1pct"]}/{s["n"]}</td>
              <td>{s["median_gap_pct"]:.2f}%</td><td>{s["certified_1pct"]}/{s["n"]}</td>
              <td>{s["optimal"]}/{s["n"]}</td><td>{s["median_ms"]:.1f}</td></tr>''')
    return f'''<section class="v5-result" id="round-22">
      <h3>{t('Round 22 · Shorter delivery routes under capacity limits', '第 22 轮 · 在载重限制内缩短配送里程')}</h3>
      <p class="lede">{t(f'Each customer needs one visit. Every vehicle leaves and returns to the depot without exceeding capacity. We want the shortest total distance across all vehicles. On <code>{sample}</code>, v22 changed the longest distance across three seeds from {int(old["cost"]):,} to {int(route["cost"]):,}. The reference is {int(route["reference"]):,}.',
          f'每位客户只服务一次，车辆从仓库出发并返回，全程不能超载。目标是让所有车辆的总里程最短。以 <code>{sample}</code> 为例，取三种种子中的最长里程，v22 把 {int(old["cost"]):,} 缩短到 {int(route["cost"]):,}，参考值是 {int(route["reference"]):,}。')}</p>
      <p><strong>v22 · {_decision(lang, report['gates']['v22'])}</strong> · {t('From the earlier iterated search, v22 rebuilds groups of nearby routes, moves customers between vehicles and exchanges route segments. Penalties let the search explore overloaded routes temporarily. Only feasible plans can replace the best plan. The target was to halve the median deviation from the reference in each group.',
          'v22 从原有迭代搜索的解出发，重建邻近的一组路线，跨车移动客户、交换路段。搜索时对超载加罚，允许暂时超载，只有可行方案才能替换已保留的最佳方案。目标是让两组题各自与参考值的偏差中位数至少减半。')}</p>
      <h3 id="round-23">{t('Round 23 · How much distance could we still save?', '第 23 轮 · 还可能节省多少里程？')}</h3>
      <p><strong>v23 · {_decision(lang, report['gates']['v23'])}</strong> · {t(f'v23 keeps the v22 routes. On <code>{sample}</code> the verified lower bound changed from {int(route["lower"]):,} to {int(bound["lower"]):,}. That leaves at most {int(bound["cost"])-int(bound["lower"]):,} distance units to save. The target was to halve the median certified gap in each group.',
          f'v23 保留 v22 的路线。<code>{sample}</code> 的可核验下界从 {int(route["lower"]):,} 变为 {int(bound["lower"]):,}，最多还能节省 {int(bound["cost"])-int(bound["lower"]):,} 个距离单位。目标是让两组题各自的可证明差距中位数至少减半。')}</p>
      <p>{t('A group of customers requires at least its total demand divided by vehicle capacity, rounded up, in trips. Each of these trips must enter and leave the group. v23 combines these restrictions with load flow equations in a continuous LP. HiGHS proposes multipliers. An independent checker uses integer arithmetic to account for every possible edge, including those left out of the LP.',
          '一组客户至少需要多少趟车？把总需求除以单车容量，向上取整。每一趟都要进出这组客户。v23 把这个限制和载重流量等式放入连续线性规划，用 HiGHS 提出乘子。独立核验器用整数算术复算所有可能的边，包括求解时省略的边。')}</p>
      <div class="table-scroll"><table><thead><tr><th>CVRPLIB</th>
        <th>{t('Median vs reference','参考偏差中位数')}</th><th>{t('Within 1% of reference','距参考值 ≤ 1%')}</th>
        <th>{t('Median certified gap','可证明差距中位数')}</th><th>{t('Certified within 1%','可证明差距 ≤ 1%')}</th>
        <th>{t('Proved optimal','证明最优')}</th><th>{t('Median time (ms)','累计中位耗时（毫秒）')}</th>
      </tr></thead><tbody>{''.join(rows)}</tbody></table></div>
      <p>{t(f'Across {latest["n"]} problems, {latest["matched"]} matched the reference and {latest["optimal"]} have independent proofs of optimality. For distance U, reference R and lower bound L, the two gaps are (U−R)/R and (U−L)/U. On 39 of the X problems the library lists a best known solution without an optimality guarantee.',
          f'全部 {latest["n"]} 道题中，{latest["matched"]} 道达到参考值，{latest["optimal"]} 道独立证明最优。以 U 表示总里程，R 表示参考值，L 表示下界。参考偏差为 (U−R)/R，可证明差距为 (U−L)/U。X 组有 39 道题的参考值只代表最佳已知解。')}</p>
      <p class="note">{t('The 100 X problems are regression cases. We held out 54 of the 10,000 XML100 problems, covering three depot placements, three customer distributions and six route length classes. The two sets have related generators. Each round also required strict gains across all three seeds on at least 85 X problems and 38 XML100 problems, with no failures or weaker results.',
          '100 道 X 组题用于回归。从 10,000 道 XML100 题中留出 54 道，覆盖三种仓库位置、三种客户分布和六类路线长度。两组题的生成方式相关。每轮还须在至少 85 道 X 组题和 38 道 XML100 题上取得严格改善，三种种子下都要成立。任何失败或退步都会导致验收不通过。')}</p>
      <p class="note">{t(f'{report["attempts"]} cold starts, one thread per run. The three stages share 10 seconds. Each problem uses its highest distance and weakest bound. We take a median time per problem and then across the group. Independent replay is separate.',
          f'{report["attempts"]} 次单线程冷启动，每次三个阶段共用 10 秒。每题取最长里程与最弱下界。累计耗时先按题取中位数，再跨题取中位数。独立复验另计。')}
        <a href="benchmarks/cvrp/instances.csv">{t('X instances', 'X 组清单')}</a> ·
        <a href="#gap">{t('PyVRP comparison', 'PyVRP 对照')}</a></p>
      {_assets(lang, 23, t('CVRPLIB route quality, verified bounds and time', 'CVRPLIB 路线质量、核验下界与耗时'))}
    </section>'''
