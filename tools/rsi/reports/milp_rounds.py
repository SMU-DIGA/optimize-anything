"""Present the new public panel separately from earlier proof and speed tests."""
import json
from pathlib import Path

DATA = Path(__file__).resolve().parents[3]/'docs/rsi-v12'


def read():
    summary = json.loads((DATA/'summary.json').read_bytes())
    if summary['attempts'] != 252 or summary['by_split']['held_out']['v12']['n'] != 11:
        raise ValueError('Review MIPLIB coverage and splits')
    return summary


def overview(lang, report):
    def t(en, zh):
        return en if lang == 'en' else zh

    summary = read()
    group = summary['by_split']['held_out']
    rows = []
    for i, field, label in [
            (11, 'bounded', t('Certified lower bounds', '有可核验下界')),
            (12, 'feasible', t('Verified feasible solutions', '有整数可行解'))]:
        old, new = group[f'v{i-1}'], group[f'v{i}']
        a, b, n = old[field], new[field], new['n']
        rows.append(f'''<a class="oa-row oa-proof" data-round="{i}" href="{report}#round-{i}">
          <span class="oa-version">v{i}</span><span><b>{label}</b><small>{t('vs', '对照')} v{i-1}</small></span>
          <span class="oa-bar">{a} → {b} / {n}
            <span aria-hidden="true"><i style="width:{100*a/n:.3f}%"></i><i style="width:{100*(b-a)/n:.3f}%"></i></span>
          </span><strong>{b-a:+d}</strong>
          <span class="oa-cost">{old['median_ms']:.0f} → {new['median_ms']:.0f} ms<small>{t('All 11 models','全部 11 题')}</small></span>
          <span aria-hidden="true">↗</span></a>''')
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
    guide = 'https://github.com/SMU-DIGA/optimize-anything/blob/main/docs/rsi-v12/' + t('README.md','README.zh-CN.md')
    links = ' · '.join(f'<a href="{path}{file}" download>{label}</a>' for file,label in [
        ('results.csv', t('Per model','逐题结果')), ('protocol.json', t('Protocol','实验协议')),
        ('reference.csv',t('v38 comparison','v38 参考值')), ('run.json',t('Versions','版本')), ('summary.json',t('Summary','汇总')),
        ('trials.jsonl.gz',t('Trials','计时记录')), ('proofs.jsonl.gz',t('Certificates','证书'))])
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
      <p class="note"><a href="{guide}">{t('Methods and reproduction','方法和复现')}</a> · {links}</p>
    </section>'''
