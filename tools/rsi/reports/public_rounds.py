"""Two separate experiments. Only the integer rounds have new held-out inputs."""
from fractions import Fraction

from .milp_rounds import downloads


def _decision(lang, result):
    if lang == 'en':
        return 'Passed' if result['passed'] else 'Missed'
    return '通过' if result['passed'] else '未通过'


def overview(lang, report, lp, mip):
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
    carried = lp['total']['v15']['archived_only']
    return f'''{''.join(linear)}
      <p class="oa-foot">{t(f'We started with the v9 archive. On {carried} models v15 relied on an earlier proof. Only the new attempts have times here.',
          f'从 v9 的证明库起步。v15 有 {carried} 题仅靠旧证明保留，耗时只统计本次尝试。')}
        <a href="{report}#round-15">{t('Fresh proofs and timing rules', '查看本次证明数和计时规则')} →</a></p>
      {''.join(integer)}
      <p class="oa-foot">{t('Counts show models that improved in all three runs, among the 16 held out and across all 64. Each round needs a held-out gain. Times accumulate from launch.',
          '分别列出 16 道留出题和全部 64 道题中连续三次都改善的题数。每轮须在留出题上有进展。耗时从进程启动累计。')}
        <a href="{report}#round-17">{t('Decisions, costs and gaps', '查看验收结果、成本与差距')} →</a></p>'''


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
