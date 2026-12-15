"""Compare measured time savings in each pair of builds on the 45-case suite."""
import csv
import json
from math import ceil
from statistics import median

from . import history_path


def recovery(lang):
    if lang == 'en':
        return ('<strong>Checked solutions rose from 3 to 5 of 11.</strong> After an arithmetic limit, '
                'v4 tries bounded integer moves and checks the resulting point. On gen-ip002 this gave '
                '−4,595.5351, 3.93% above the reference. On gen-ip054 the importer also needed an optional '
                'cost bound that preserves every minimizer. The solver returned 7,366.6827, 7.68% above the '
                'reference. Both searches still stopped at the arithmetic limit. Reference matches stayed '
                'at 2 and exact optimality proofs at 1 (SC105).')
    return ('<strong>返回核验可行解的题数从 3/11 增至 5/11。</strong>触及算术上限后，v4 尝试有限次整数移动，再核验得到的点。'
            'gen-ip002 返回 −4,595.5351，比参考值高 3.93%。gen-ip054 还需要在导入时启用可选的成本上界，'
            '保留全部最优解。求解器返回 7,366.6827，比参考值高 7.68%。两次搜索仍因算术上限停止。'
            '达到参考值的仍为 2 题，精确最优证书仍为 1 份（SC105）。')


def changes(directory):
    results = [[], []]
    names = None
    for version in range(1, 5):
        with history_path(directory, f'rsi-search-v{version}.csv').open(newline='') as f:
            rows = list(csv.DictReader(f))
        if len(rows) != 180:
            raise ValueError('Expected two complete pairs of builds')
        for index, count in enumerate((9, 7), 1):
            sides = []
            for side in ('baseline', 'candidate'):
                times = {}
                for row in rows:
                    if row['run'] != str(index) or row['solver'] != side:
                        continue
                    samples = json.loads(row['samples_seconds'])
                    if len(samples) != count or median(samples) != float(row['median_seconds']):
                        raise ValueError('Incorrect median in round chart')
                    times[row['name']] = median(samples)
                if names is None:
                    names = set(times)
                if len(times) != 45 or times.keys() != names or not all(t > 0 for t in times.values()):
                    raise ValueError('Incomplete timing series')
                sides.append(sum(times.values()))
            results[index - 1].append(100 * (1 - sides[1] / sides[0]))
    return results


def chart(series, lang):
    """Show savings against each round's own predecessor. Label points directly."""
    def t(en, zh):
        return en if lang == 'en' else zh

    labels = [t('Initial', '首测'), t('Rebuild', '独立重建')]
    description = ' · '.join(label + ' ' + ', '.join(f'v{i} {p:.2f}%' for i, p in enumerate(line, 1))
                             for label, line in zip(labels, series))
    top = max(30, 10 * ceil((max(map(max, series)) + 3) / 10))
    if min(map(min, series)) < 0:
        raise ValueError('Review axis range and regression commentary')
    grid, plots = [], []
    for tick in range(0, top + 1, 10):
        y = 198 - tick * 162 / top
        grid.append(f'<path d="M51 {y}H480" stroke="#d6e2e0"/><text x="42" y="{y+5}" text-anchor="end">{tick}%</text>')
    for i in range(4):
        grid.append(f'<text x="{83+121*i}" y="224" text-anchor="middle">v{i+1}</text>')
    for k, (line, color) in enumerate(zip(series, ('#245376', '#007563'))):
        points = [(83 + 121*i, 198 - p * 162 / top) for i, p in enumerate(line)]
        coords = ' '.join(f'{x},{y:.2f}' for x, y in points)
        dash = ' stroke-dasharray="6 4"' if k else ''
        plots.append(f'<g fill="{color}"><polyline points="{coords}" fill="none" stroke="{color}" stroke-width="2.6"{dash}/>')
        for i, ((x, y), pct) in enumerate(zip(points, line)):
            offset = -12 if pct > series[1-k][i] or (k == 0 and pct == series[1][i]) else 22
            plots.append(f'<circle cx="{x}" cy="{y:.2f}" r="4"/>'
                         f'<text x="{x}" y="{y+offset:.2f}" text-anchor="middle" font-weight="600">{pct:.2f}%</text>')
        plots.append('</g>')
    return f'''<figure id="timing-chart" style="max-width:570px;margin:0 auto;width:100%;break-inside:avoid">
  <figcaption style="font-size:.94rem;font-weight:600">{t("Time saved on 45 cases against each round’s baseline", "45 题合计耗时相对各轮基线的降幅")}</figcaption>
  <svg style="width:100%;display:block" viewBox="0 0 500 236" font-size="16" fill="#526765" role="img" aria-label="{description}">
    {''.join(grid)}{''.join(plots)}
  </svg>
  <div style="text-align:center;font-size:.88rem"><span style="color:#245376">━━ {labels[0]}</span> &nbsp; <span style="color:#007563">┄┄ {labels[1]}</span></div>
</figure>'''
