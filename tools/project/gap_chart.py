"""An accessible SVG and an equivalent numerical table for each matched panel."""
from html import escape

from .gap_scores import AXES


def words(lang):
    return lambda en, zh: en if lang == 'en' else zh


def labels(lang):
    t = words(lang)
    return {
        'lp_opt': t('LP optimal', 'LP 最优'),
        'lp_fast': t('LP optimal ≤1 s', 'LP 1 秒内最优'),
        'point': t('MILP feasible', 'MILP 有可行解'),
        'quality': t('Cost within 1%', '解距最优 ≤1%'),
        'dual': t('Bound within 1%', '界距最优 ≤1%'),
        'closed': t('MILP concluded', 'MILP 有定论'),
    }


def names(lang):
    return dict(copt='COPT', highs='HiGHS', best=words(lang)('Best observed', '实测最佳'))


def pct(m, engine):
    return 100 * m[engine] / m['total']


def shape(metrics, lang):
    # Fixed coordinates also give byte-identical output on different libm versions.
    vectors = [(0, -150), (129.904, -75), (129.904, 75), (0, 150), (-129.904, 75), (-129.904, -75)]
    positions = [(270, 23), (437, 85), (437, 311), (270, 377), (103, 311), (103, 85)]

    def vertices(level):
        return [(270 + x * v, 194 + y * v) for (x, y), v in zip(vectors, level)]

    def polygon(points):
        return ' '.join(f'{x:.2f},{y:.2f}' for x, y in points)

    parts = []
    for n in (100, 75, 50, 25):
        pts = polygon(vertices([n / 100] * 6))
        color = '#edf3ee' if n in (100, 50) else '#f9fbf7'
        parts.append(f'<polygon fill="{color}" stroke="#c5d6ce" points="{pts}"/>')
    for x, y in vertices([1] * 6):
        parts.append(f'<path stroke="#b7ccc3" d="M270 194 L{x:.2f} {y:.2f}"/>')
    for e, color in [('peer', '#b54c19'), ('oa', '#006b58')]:
        points = vertices([pct(metrics[k], e) / 100 for k in AXES])
        dash = 'stroke-dasharray="7 5"' if e == 'peer' else ''
        parts.append(f'<polygon points="{polygon(points)}" fill="{color}" fill-opacity="0.13" '
                     f'stroke="{color}" stroke-width="3" stroke-linejoin="round" {dash}/>')
        for x, y in points:
            parts.append(f'<circle cx="{x:.2f}" cy="{y:.2f}" r="5.4" fill="white" stroke="{color}" stroke-width="3"/>'
                         if e == 'peer' else f'<rect x="{x-4:.2f}" y="{y-4:.2f}" width="8" height="8" fill="{color}"/>')
    for n in (0, 25, 50, 75, 100):
        parts.append(f'<text x="259" y="{198 - n * 1.5}" font-size="13" text-anchor="end" fill="#48615a" '
                     f'stroke="#fff" stroke-width="3" paint-order="stroke">{n}%</text>')
    for k, (x, y) in zip(AXES, positions):
        parts.append(f'<text x="{x}" y="{y}" text-anchor="middle" font-size="16" '
                     f'font-weight="600">{escape(labels(lang)[k])}</text>')
    return ''.join(parts)


def chart(lang, peer, data, standalone=False):
    t, name = words(lang), names(lang)[peer]
    metrics = data['metrics']
    title = t('Share of models meeting each target', '各项达标题数占比')
    desc = ' · '.join(f'{labels(lang)[k]}  OA {m["oa"]}/{m["total"]}  {name} {m["peer"]}/{m["total"]}'
                      for k, m in metrics.items())
    size = '1100 494' if standalone else '540 389'
    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {size}" role="img"
      font-family="system-ui, sans-serif" fill="#173b34">
      <title>OA / {name} · {title}</title><desc>{desc}</desc>'''
    if not standalone:
        return svg + shape(metrics, lang) + '</svg>'
    svg += f'''<rect width="1100" height="494" fill="#ffffff" rx="14"/>
      <text x="32" y="41" font-weight="700" font-size="24">Optimize Anything × {name}</text>
      <text x="1064" y="40" text-anchor="end" font-size="17">2026-12-16  ·  {data["lp"]} LP  +  {data["mip"]} MILP  ·  10 s</text>
      <path d="M32 64 H1068" stroke="#ccd9d4"/>
      <g transform="translate(0 73)">{shape(metrics, lang)}</g>
      <g font-size="16" font-weight="600"><text x="552" y="106">{t("Target","目标")}</text>
      <text x="830" y="106" text-anchor="end" fill="#006b58">■ OA</text>
      <text x="938" y="106" text-anchor="end" fill="#a94718">○ {name}</text>
      <text x="1060" y="106" text-anchor="end">{t("Δ pp","差值 / 百分点")}</text></g>'''
    for i, k in enumerate(AXES):
        m, y = metrics[k], i * 48 + 139
        delta = f'{m["delta_pp"]:+.1f}' if m['delta_pp'] else '0.0'
        svg += f'''<g font-size="17"><text x="552" y="{y}">{labels(lang)[k]}</text>
          <text x="830" y="{y}" text-anchor="end" fill="#006b58">{m["oa"]}/{m["total"]}</text>
          <text x="938" y="{y}" text-anchor="end" fill="#a94718">{m["peer"]}/{m["total"]}</text>
          <text x="1060" y="{y}" text-anchor="end">{delta}</text>
          <path d="M552 {y+14} H1060" stroke="#e0e9e4"/></g>'''
    svg += f'''<g font-size="15" fill="#425e55">
      <text x="552" y="426">{t("All repeats must pass. Only models COPT could run.","每次重复都须达标。仅比较本次 COPT 许可允许的模型。")}</text>
      <text x="552" y="455">{t("OA checks exact certificates. COPT reports numerical results.","OA 核验精确证书。COPT 为数值报告。有定论指最优或不可行。")}</text></g></svg>'''
    return svg


def details(lang, peer, data):
    t, name = words(lang), names(lang)[peer]
    m = data['metrics']
    if peer == 'best':
        return t('For each target and model, count a pass if either COPT or HiGHS met it in every run. '
                 'This combination does not describe one solver or establish a world record.',
                 '逐题、逐指标取 COPT 与 HiGHS 中的较好结果。至少一家在所有重复中都达标才计入。'
                 '这一列不能代表某个实际求解器，也不能据此认定全球最优水平。')
    lp, cost = m['lp_opt']['both'], data['cost']
    a, b = data['timing_ms']['oa'], data['timing_ms'][peer]
    w, d, l = (cost[k] for k in ('win', 'tie', 'loss'))
    return t(f'On {lp} LPs both called optimal, {data["lp_agree"]} objectives agreed. Median return times were '
             f'{a:g} vs {b:g} ms. On {w+d+l} MILPs with consistent solutions from both, OA cost less on {w}, tied on {d} '
             f'and cost more on {l}. Only OA consistently found a solution on {cost["oa_only"]}, only {name} on '
             f'{cost["peer_only"]}, and neither on {cost["neither"]}.',
             f'双方均判最优的 {lp} 道 LP 中，{data["lp_agree"]} 道目标值一致。返回时间中位数为 OA {a:g} 毫秒、'
             f'{name} {b:g} 毫秒。双方均稳定有解的 {w+d+l} 道 MILP 中，OA 成本更低 {w} 道、持平 {d} 道、更高 {l} 道。'
             f'仅 OA 稳定有解 {cost["oa_only"]} 道，仅 {name} 稳定有解 {cost["peer_only"]} 道，双方均未稳定出解 {cost["neither"]} 道。')


def render(lang, peer, data):
    t, name = words(lang), names(lang)[peer]
    rows = []
    for k in AXES:
        m = data['metrics'][k]
        cells = ''.join(f'<td class="{e}"><strong>{pct(m,e):.1f}%</strong><small>{m[e]}/{m["total"]}</small></td>'
                        for e in ('oa', 'peer'))
        delta = m['delta_pp']
        gap = f'{delta:+.1f}' if delta else '0.0'
        action = t('Show misses', '查看落后题')
        label = labels(lang)[k]
        behind = len(m['behind'])
        link = (f'<button class="jump" data-pick="{peer}-{k}" aria-label="{label} · {action}">'
                f'{behind} ↘</button>' if behind else '0')
        rows.append(f'<tr><th scope="row">{label}</th>{cells}<td class="diff">{gap}</td><td>{link}</td></tr>')
    grid = f'''<div class="chart">{chart(lang, peer, data)}</div>
        <table class="axes"><thead><tr><th>{t('Target', '目标')}</th><th class="oa">OA</th>
        <th class="peer">{name}</th><th>{t('Δ pp', '差值¹')}</th><th>{t('Misses', '落后题')}</th></tr></thead>
        <tbody>{''.join(rows)}</tbody></table>'''
    header = t(f'{data["lp"]} LPs / {data["mip"]} MILPs', f'{data["lp"]} 道 LP / {data["mip"]} 道 MILP')
    def count(k):
        return f'{data["oa"][k]} / {data[peer][k]}'
    outcomes = t(f'MILP counts (OA / {name}) · Optimal {count("optimal")} · Infeasible {count("infeasible")} · '
                 f'Own gap ≤1% {count("tight")}',
                 f'MILP 题数（OA / {name}） · 最优 {count("optimal")} · 判不可行 {count("infeasible")} · '
                 f'自身上下界差 ≤1% {count("tight")}')
    cost_links = ''
    if peer != 'best':
        titles = dict(win=t('OA cheaper','OA 成本低'), tie=t('Tied','成本持平'), loss=t('OA costlier','OA 成本高'))
        cost_links = '<div class="costs">' + ''.join(
            f'<button data-pick="{peer}-{k}">{label} {data["cost"][k]} ↘</button>'
            for k, label in titles.items() if data['cost'][k]) + '</div>'
    return f'''<article id="panel-{peer}" class="panel" aria-label="{name}"{' hidden' if peer != 'copt' else ''}>
        <div class="key"><span class="oa">■ Optimize Anything</span><span class="peer">○ {name}</span>
        <b>{header}</b></div><div class="grid">{grid}</div>
        <p class="note">{t('Δ pp is OA minus the comparator in percentage points. Select a miss count to see models only the comparator passed.', '¹ 差值为 OA 减对照方，单位为百分点。点击落后题数，查看仅对照方达标的模型。')}</p>
        <aside><strong>{outcomes}</strong><p>{details(lang, peer, data)}</p>{cost_links}</aside></article>'''
