"""Render bilingual, accessible scaling plots from the fixed validation panels."""
from collections import Counter
import csv
from html import escape
import json
from math import log
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / 'docs/rsi-validation'
SHEETS = {'en': 'curves.svg', 'zh': 'curves.zh-CN.svg'}
ASSETS = (*SHEETS.values(), 'scale.csv', 'scale-summary.csv', 'scale.json', 'scale-proofs.jsonl.gz',
          'scale-repeat.csv', 'scale-repeat-summary.csv', 'scale-intervals.json',
          'poly.csv', 'poly-evidence.json', 'schedule.csv', 'schedule-summary.csv',
          'schedule.json', 'bbob.csv', 'bbob-summary.json')
COLORS = ('#ae5819', '#006950', '#4665ab')


def rows(path, count):
    with (DATA/path).open(newline='') as stream:
        data = list(csv.DictReader(stream))
    if len(data) != count:
        raise ValueError(f'Incomplete {path}')
    return data


def plot(title, axis, xs, ys, series, *, log_x=False, log_y=False):
    """Keep coincident values visible with nested markers and dashed lines."""
    def scale(v, ticks, logarithmic):
        transform = log if logarithmic else float
        a, b = transform(ticks[0]), transform(ticks[-1])
        return (transform(v)-a)/(b-a)

    def x(v):
        return 44 + 372*scale(v, xs, log_x)

    def y(v):
        return 182 - 158*scale(v, ys, log_y)

    svg = [f'<svg role="img" viewBox="0 0 446 232" aria-label="{escape(title)}">']
    for tick in ys:
        svg.append(f'<path d="M44 {y(tick):.1f}h372" stroke="#dae4e1"/>'
                   f'<text x="33" y="{y(tick)+5:.1f}" text-anchor="end">{tick}</text>')
    for tick in xs:
        svg.append(f'<text x="{x(tick):.1f}" y="205" text-anchor="middle">{tick}</text>')
    svg.append(f'<text x="230" y="229" text-anchor="middle">{axis}</text>')
    legend = []
    for i, (name, values) in enumerate(series):
        color = COLORS[i]
        legend.append(f'<span style="--series:{color}">{("○", "●", "◇")[i]} {name}</span>')
        points = []
        for tick, value in zip(xs, values, strict=True):
            if not ys[0] <= value <= ys[-1]:
                raise ValueError(f'Off-scale value {value} on {title}')
            points.append(f'{x(tick):.2f},{y(value):.2f}')
        dash = ('', '8 4', '2 5')[i]
        svg.append(f'<g stroke="{color}" fill="none"><polyline points="{" ".join(points)}" '
                   f'stroke-width="2.5" stroke-dasharray="{dash}"/>')
        for tick, value in zip(xs, values):
            shape = ('<circle r="6" stroke-width="2"/>', '<circle r="3.7" fill="currentColor"/>',
                     '<path d="M0 -9 9 0 0 9 -9 0Z" stroke-width="1.8"/>')[i]
            svg.append(f'<g transform="translate({x(tick):.2f} {y(value):.2f})" color="{color}">'
                       f'<title>{name} · {tick} → {value:g}</title>{shape}</g>')
        svg.append('</g>')
    image = ''.join(svg) + '</svg>'
    figure = (f'<figure><figcaption>{title}</figcaption><div class="sweep-key">{"".join(legend)}</div>'
              f'{image}</figure>')
    return figure, title, [name for name, _ in series], image


def poster(t, pairs):
    """Reuse the page's point coordinates in a single GitHub-readable SVG."""
    heading = t('Scaling and verification across 1,500 problems', '1,500 个问题的规模曲线与验证结果')
    note = t('First sweep · 500 ms per solve · PAR-2 charges 1,000 ms for each unproved attempt in the first four panels.',
             '前四组展示首次扫描，每次求解限 500 毫秒。PAR-2 为每次未证明最优的运行计入 1,000 毫秒。')
    parts = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1080 2746" width="1080" height="2746" '
        'font-family="system-ui, sans-serif" fill="#123832" font-size="15" role="img" aria-labelledby="heading">',
        f'<title id="heading">{heading}</title>',
        '<rect width="1080" height="2746" fill="#f6f9f7"/>',
        '<rect width="1080" height="150" fill="#0d3934"/>',
        '<text x="36" y="38" font-size="17" fill="#a8eaca" letter-spacing="2">OPTIMIZE ANYTHING  /  RSI</text>',
        f'<text x="36" y="84" font-size="32" font-weight="700" fill="white">{heading}</text>',
        f'<text x="36" y="122" fill="#daeee8" font-size="17">{note}</text>']
    for i, (label, title, charts) in enumerate(pairs):
        parts.extend([f'<g transform="translate(0 {i*366+154})">',
                      f'<text x="36" y="36" font-size="21" font-weight="650">{i+1:02d}   {label} · {title}</text>'])
        for col, (_, caption, names, image) in enumerate(charts):
            parts.extend([f'<g transform="translate({30 + 518*col} 52)">',
                          '<rect width="500" height="307" fill="white" rx="12" stroke="#d0ded9"/>',
                          f'<text x="20" y="30" font-size="18" font-weight="600">{caption}</text>'])
            for j, name in enumerate(names):
                symbol = ('○', '●', '◇')[j]
                parts.append(f'<text x="{20+(155 if len(names)==3 else 210)*j}" y="54" '
                             f'fill="{COLORS[j]}" font-weight="600">{symbol}  {name}</text>')
            parts.append(image.replace('<svg ', '<svg x="22" y="62" width="456" height="237" ', 1))
            parts.append('</g>')
        parts.append('</g>')
    return '\n'.join([*parts, '</svg>', ''])


def table(headers, body):
    head = ''.join(f'<th scope="col">{h}</th>' for h in headers)
    lines = ''.join(f'<tr><th scope="row">{key}</th>' +
                    ''.join(f'<td>{v}</td>' for v in values) + '</tr>' for key, *values in body)
    return f'<div class="table-wrap" tabindex="0"><table><thead><tr>{head}</tr></thead><tbody>{lines}</tbody></table></div>'


def render(lang, *, sheet=False):
    def t(en, zh):
        return en if lang == 'en' else zh

    def panel(key, label, title, charts, text, data, downloads):
        pairs.append((label, title, charts))
        tabs.append(f'<button type="button" role="tab" id="tab-{key}" data-panel="{key}" '
                    f'aria-controls="{key}" aria-selected="{str(not tabs).lower()}">{label}</button>')
        links = ''.join(f'<a download href="docs/rsi-validation/{filename}">↓ {name}</a>'
                        for name, filename in downloads)
        panels.append(f'''<div class="tab-panel sweep-view" id="{key}" data-group="validation" role="tabpanel" tabindex="0" aria-labelledby="tab-{key}">
        <h3>{title}</h3>
        <div class="sweep-plots">{"".join(chart[0] for chart in charts)}</div>
        <p>{text}</p>
        <details><summary>{t("Values behind the curves", "曲线逐点数据")}</summary>{data}</details>
        <div class="sweep-links"><a href="#{key}">{t("Link to this plot", "此图链接")}</a>{links}</div>
      </div>''')

    tabs, panels, pairs = [], [], []
    sizes = rows('scale-summary.csv', 75)
    repetition = rows('scale-repeat-summary.csv', 75)
    intervals = json.loads((DATA/'scale-intervals.json').read_text())
    if len(intervals) != 2:
        raise ValueError('Missing repeat interval')
    variables = t('Variables', '变量数')
    log_size = t('Variables · log scale', '变量数 · 对数轴')
    full = t('Per-run CSV', '逐次运行 CSV')
    hard = t('Proof archive', '证书存档')
    families = [
        ('ring', t('Ring LP', '环图 LP'), t('One constraint per variable on a shuffled cycle', '环图线性规划，每个变量对应一条边约束')),
        ('capacity', t('Capacity LP', '容量 LP'), t('One capacity constraint shared by all variables', '容量线性规划，所有变量共享一条容量约束')),
        ('binary', t('Binary MIP', '0–1 整数'), t('Binary knapsack checked against exact dynamic programming', '0–1 背包，用精确动态规划核对最优值')),
        ('qp', t('Convex QP', '凸二次'), t('Convex quadratic programs with known optimality conditions', '凸二次规划，按最优性条件构造精确答案')),
    ]
    for family, label, title in families:
        part = [r for r in sizes if r['family'] == family]
        engines = [('original', t('Original', '原版')), ('v4', 'v4'), ('v3', 'v3')]
        groups = [[r for r in part if r['engine'] == e] for e, _ in engines]
        x = [int(r['n']) for r in groups[0]]
        if not x or any([int(r['n']) for r in g] != x for g in groups):
            raise ValueError('Wrong scaling grid')

        def metric(k):
            return [(name, [float(r[k]) for r in g]) for (_, name), g in zip(engines, groups)]

        log_axis = family != 'qp'
        axis = log_size if log_axis else variables
        charts = [
            plot(t('Proved in all 3 runs · out of 12', '三次都证明最优 · 每档 12 题'), axis,
                 x, [0, 3, 6, 9, 12], metric('proven'), log_x=log_axis),
            plot(t('Penalized time · PAR-2, ms · log scale', '含失败惩罚的耗时 · PAR-2，毫秒，对数轴'), axis,
                 x, [1, 10, 100, 1000], metric('par2_ms'), log_x=log_axis, log_y=True),
        ]
        def total(g, k):
            return sum(int(r[k]) for r in g)

        original, v4, v3 = [total(g, 'proven') for g in groups]
        new, regress = [total(groups[1], k) for k in ('gained', 'lost')]
        text = t(f'Out of {len(x)*12} models, the original proved {original}, v3 proved {v3} and v4 proved {v4}. '
                 f'Compared with the original, v4 gained {new} and lost {regress}.',
                 f'共 {len(x)*12} 题，原版、v3 和 v4 分别稳定证明了 {original}、{v3}、{v4} 题。相对原版，v4 新增 {new} 题，失去 {regress} 题。')
        again = [sum(int(r['proven']) for r in repetition if r['family'] == family and r['engine'] == e)
                 for e in ('original', 'v3', 'v4')]
        text += t(f' Repeating the full sweep gave {again[0]}, {again[1]} and {again[2]} respectively.',
                  f' 同条件完整复测，三版分别为 {again[0]}、{again[1]}、{again[2]} 题。')
        text += t(' Each trial gets 500 ms to solve and 1 s for external verification. The time plot charges 1,000 ms for any trial without a checked optimum. The plots show the first sweep.',
                  ' 每次求解限 500 毫秒，独立复验另限 1 秒。没有通过最优性复验的每次运行按 1,000 毫秒计。图中展示首轮扫描。')
        data = table([variables, t('Version', '版本'), t('Proved', '稳定证明'), t('Timeout¹', '超时¹'),
                      'PAR-2 (ms)', t('Common', '共同证明'), t('Median (ms)', '中位数 (ms)')],
                     [[r[k] or '—' for k in ('n', 'engine', 'proven', 'timed_out', 'par2_ms', 'common', 'median_common_ms')]
                      for r in part])
        data += '<p class="note">' + t('¹ Models with at least one solve or verification timeout. Median uses only models proved in every run by all three versions. We take the median of the per-model medians. Timing covers process launch through solver exit, excluding the external checker.',
              '¹ 至少一次求解或核验超时的题数。中位数只取三版每次都证明最优的题，先取每题中位数，再取跨题中位数。计时从进程启动到求解器退出，独立复验另计。') + '</p>'
        panel('sweep-'+family, label, title, charts, text, data,
              [(full, 'scale.csv'), (t('Summary', '汇总'), 'scale-summary.csv'),
               (t('Repeat', '复测明细'), 'scale-repeat.csv'), (t('Repeat summary', '复测汇总'), 'scale-repeat-summary.csv'),
               (hard, 'scale-proofs.jsonl.gz')])

    poly = rows('poly.csv', 168)
    dims = list(range(2, 9))
    cells = [[r for r in poly if int(r['dimension']) == d] for d in dims]
    if any(len(group) != 24 for group in cells):
        raise ValueError('Incomplete polynomial grid')
    base, specialist = 'v4', t('Specialist', '专用算法')
    proof, hits = [], []
    for name, side in [(base, 'baseline'), (specialist, 'candidate')]:
        proof.append((name, [sum(r[side+'_status'] == 'exact' for r in g) for g in cells]))
        hits.append((name, [sum(r[side+'_objective'] == r['reference'] for r in g) for g in cells]))
    original_hits, new_hits, original_proven, new_proven = [sum(vals) for _, vals in hits+proof]
    loss = Counter(r['comparison'] for r in poly)['loss']
    panel('sweep-poly', t('Nonconvex', '非凸多项式'),
          t('Finding the right value and proving it', '找到最优值和证明最优是两件事'),
          [plot(t('Reference matches · out of 24', '达到参考最优值 · 每档 24 题'), variables, dims, [0, 6, 12, 18, 24], hits),
           plot(t('Verified global optima · out of 24', '证明全局最优 · 每档 24 题'), variables, dims, [0, 6, 12, 18, 24], proof)],
          t(f'Four synthetic polynomial families, six models per family and dimension. Under a 10 s ceiling per solve the specialist matched the known optimum on {new_hits}/168, up from {original_hits}, but left {new_hits-new_proven} proofs open. Its bounds weakened on {loss} cases. Search work differs, so these curves measure quality.',
            f'4 类合成多项式，每类每档 6 题。每次求解上限 10 秒，达到已知最优值的题数由 {original_hits} 增至 {new_hits}/168，其中 {new_hits-new_proven} 题仍未证明最优，有 {loss} 题的界比基线更弱。两种算法的搜索工作量不同，这里只比较质量。'),
          table([variables, t('v4 hits', 'v4 达标'), t('New hits', '专用达标'), t('v4 proofs', 'v4 证明'), t('New proofs', '专用证明')],
                zip(dims, *(v for _, v in hits+proof))), [(full, 'poly.csv'), (t('Witnesses', '证据'), 'poly-evidence.json')])

    schedule = rows('schedule-summary.csv', 4)
    counts = [int(r['constructions']) for r in schedule]
    cap = schedule[-1]
    names = [(t('Random restarts', '随机重启'), 'restart'), ('LNS', 'lns')]
    gap = [(name, [round(float(r[k+'_gap_pct']), 3) for r in schedule]) for name, k in names]
    closed = [(name, [int(r[k+'_proved']) for r in schedule]) for name, k in names]
    low, high = (float(cap[k]) for k in ('gain_low_pp', 'gain_high_pp'))
    axis = t('Schedules constructed · log scale', '排程构造次数 · 对数轴')
    panel('sweep-schedule', t('Scheduling', '项目调度'),
          t('PSPLIB J30 · 432 new schedules from 48 groups', 'PSPLIB J30 · 48 个参数组的 432 道新题'),
          [plot(t('Mean excess over optimum (%) ↓', '平均超出已知最优值 (%) ↓'), axis, counts, [0, 2, 4, 6, 8, 10], gap, log_x=True),
           plot(t('Verified optima · out of 432', '证明最优 · 共 432 题'), axis, counts, [0, 100, 200, 300], closed, log_x=True)],
          t(f'At 64 constructions, large neighborhood search (LNS) won {cap["wins"]}, tied {cap["ties"]} and lost {cap["losses"]}. The mean gap fell by {float(cap["gain_pp"]):.2f} percentage points (95% group bootstrap interval {low:.2f} to {high:.2f}). Both methods start with the same serial schedule. Their CPU costs may differ.',
            f'每种方法构造 64 次排程时，大邻域搜索（LNS）取得 {cap["wins"]} 胜、{cap["ties"]} 平、{cap["losses"]} 负。平均差距下降 {float(cap["gain_pp"]):.2f} 个百分点，按参数组重采样的 95% 区间为 {low:.2f} 至 {high:.2f} 个百分点。两者从同一份串行排程出发，实际计算耗时可能不同。'),
          table([t('Budget', '预算'), t('Win', '胜'), t('Tie', '平'), t('Loss', '负'),
                 t('Restart gap %', '重启差距 %'), t('LNS gap %', 'LNS 差距 %'), t('Restart proofs', '重启证明'), t('LNS proofs', 'LNS 证明')],
                [[x, r['wins'], r['ties'], r['losses'], gap[0][1][i], gap[1][1][i], closed[0][1][i], closed[1][1][i]]
                 for i, (x, r) in enumerate(zip(counts, schedule))]),
          [(t('All schedules', '逐题排程'), 'schedule.csv'), (t('Intervals', '区间估计'), 'schedule-summary.csv')])

    report = json.loads((DATA/'bbob-summary.json').read_text())
    by_dim = report['dimensions']
    dims = [d['dimension'] for d in by_dim]
    cma = report['overall']['cma_vs_de']
    low, high = cma['win_rate_ci95']
    names = [('DE', 'de_vs_random'), (t('Diagonal CMA-ES', '对角 CMA-ES'), 'cma_vs_random')]
    random_wins = [(name, [v[group]['wins'] for v in by_dim]) for name, group in names]
    versus = [(name, [v['cma_vs_de'][key] for v in by_dim])
              for name, key in [('DE', 'losses'), (names[1][0], 'wins')]]
    axis = t('Dimensions · log scale', '维度 · 对数轴')
    panel('sweep-bbob', t('Black box', '黑箱优化'), t('COCO BBOB · 600 problems, 3 paired seeds each', 'COCO BBOB · 600 个问题，每题 3 个配对种子'),
          [plot(t('Wins against uniform sampling / 360', '胜过均匀随机采样 · 每档 360 次'), axis, dims, [0, 90, 180, 270, 360], random_wins, log_x=True),
           plot(t('Head-to-head wins / 360', '两种算法直接交手胜场 · 每档 360 次'), axis, dims, [0, 90, 180, 270, 360], versus, log_x=True)],
          t(f'Diagonal CMA-ES beat differential evolution (DE) in {cma["wins"]:,} of 1,800 trials, tied {cma["ties"]} and lost {cma["losses"]}. It trailed overall on functions 11 and 23. The 95% win-rate interval is {low:.1%} to {high:.1%}, resampling all 24 functions as groups. Each method uses 100 × dimension calls. The lower final value wins. No optimality guarantee follows.',
            f'对角 CMA-ES 与差分进化（DE）直接比较，{cma["wins"]:,} 胜、{cma["ties"]} 平、{cma["losses"]} 负，在函数 11 和 23 上总体落后。以 24 个函数为单位重采样，胜率的 95% 区间为 {low:.1%} 至 {high:.1%}。每种方法调用目标函数 100 × 维度次，以最终值较低为胜。胜场不代表最优性证明。'),
          table([t('Dimension', '维度'), t('Calls', '调用'), t('DE vs random', 'DE 胜随机'), t('CMA vs random', 'CMA 胜随机'),
                 t('CMA wins', 'CMA 胜'), t('Ties', '平'), t('DE wins', 'DE 胜')],
                [[r['dimension'], r['budget'], r['de_vs_random']['wins'], r['cma_vs_random']['wins'],
                  *(r['cma_vs_de'][k] for k in ('wins', 'ties', 'losses'))] for r in by_dim]),
          [(t('Trials and points', '逐次结果与解'), 'bbob.csv'), (t('By function', '按函数汇总'), 'bbob-summary.json')])

    if sheet:
        return poster(t, pairs)
    methods = 'https://github.com/SMU-DIGA/optimize-anything/blob/main/docs/rsi-validation/' + t('README.md', 'README.zh-CN.md')
    totals = [sum(int(r['proven']) for r in sizes if r['engine'] == e) for e in ('original', 'v3', 'v4')]
    total = ' → '.join(map(str, totals))
    again = ' → '.join(str(sum(int(r['proven']) for r in repetition if r['engine'] == e))
                       for e in ('original', 'v3', 'v4'))
    intervals_text = [f'{item["reduction"]:.1%} ({item["low"]:.1%} – {item["high"]:.1%})' for item in intervals]
    return f'''<section class="section" id="validation" aria-labelledby="validation-title">
      <div class="section-heading">
        <div class="eyebrow">{t("Expanded validation · 1,500 new problems", "扩展验证 · 1,500 个新问题")}</div>
        <h2 id="validation-title">{t("Do the gains hold as problems grow?", "规模变大后，RSI 的收益还在吗？")}</h2>
        <p class="lede">{t(f"On 300 new linear, binary and quadratic models, the original, v3 and v4 proved <strong>{total}</strong> optima in all three runs. A full repeat gave <strong>{again}</strong>. A timeout explains v4’s one extra proof in the first sweep. The earlier 55% saving used 45 different problems and a different timing metric.", f"在 300 个新的线性、整数和二次模型上，原版、v3、v4 连续三次证明最优的题数为 <strong>{total}</strong>。完整复测为 <strong>{again}</strong>。首轮 v4 比原版多证明的一题来自一次超时。此前约 55% 的耗时降幅来自另一组 45 道题，计时方式也不同。")}</p>
        <p>{t(f"Across these 300 models, v4 reduced mean failure-penalized time against the original by <strong>{intervals_text[0]}</strong> in the first sweep and <strong>{intervals_text[1]}</strong> in the repeat. Parentheses show paired 95% bootstrap intervals within each family and size.",
               f"这 300 题计入失败惩罚后，v4 相比原版的平均耗时降幅首轮为 <strong>{intervals_text[0]}</strong>，复测为 <strong>{intervals_text[1]}</strong>。括号内是按模型类型和规模分层、按题配对重采样的 95% 区间。")}</p>
      </div>
      <div class="sweep-caps">
        <a href="#sweep-poly"><b>{original_proven} → {new_proven} / 168</b>{t("Nonconvex global proofs", "非凸问题的全局最优证明")}</a>
        <a href="#sweep-schedule"><b>{cap["wins"]} / {cap["ties"]} / {cap["losses"]}</b>{t("Scheduling wins / ties / losses", "调度胜 / 平 / 负")}</a>
        <a href="#sweep-bbob"><b>{cma["wins"]:,} / 1,800</b>{t("CMA-ES wins over DE", "CMA-ES 胜过差分进化的次数")}</a>
      </div>
      <p class="note">{t("Four separate experiments. The three specialist comparisons use their own baselines. The count of 1,500 excludes repeated runs, search seeds and budget checkpoints. No overall win rate or new commercial comparison is implied.", "四项实验各自计分。三个专用算法实验各有自己的对照组。1,500 个问题不重复计入多次运行、搜索种子或不同预算检查点。本轮没有把它们合并成一个胜率，也没有新增商业求解器对照。")}</p>
      <div class="tabs" hidden data-tab-group="validation" role="tablist" aria-label="{t("Scaling experiments", "规模与预算实验")}">{"".join(tabs)}</div>
      {"".join(panels)}
      <p class="note"><a href="docs/rsi-validation/{SHEETS[lang]}">{t("All 14 plots in one image", "14 张曲线总览图")} ↗</a> · <a href="{methods}">{t("Methods, losses and reproduction commands", "实验设计、退步案例与复现命令")} ↗</a> · <a download href="docs/rsi-validation/scale-intervals.json">{t("Paired intervals", "配对区间")}</a> · <a download href="docs/rsi-validation/scale.json">{t("Build fingerprints", "构建指纹")}</a></p>
    </section>'''
