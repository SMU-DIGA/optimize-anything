"""Compare published CVRPLIB X median distances and runtimes by customer count."""
import argparse
from html import escape
import json
from math import isfinite, log10
from pathlib import Path

PUBLIC = Path(__file__).resolve().parents[3]/'docs/benchmarks/cvrp'
OUTPUTS = {'en': 'coverage.svg', 'zh-CN': 'coverage.zh-CN.svg'}
METHODS = ('savings', 'descent', 'iterated')
COLORS = ('#ae5819', '#426498', '#006950')
STYLES = ('7 4', '3 4', 'none')
TOP, BOTTOM = 177, 340


def series(summary):
    bins = summary['bins']
    if ([row['up_to'] for row in bins] != [200, 400, 600, 800, 1000]
            or [row['models'] for row in bins] != [22, 37, 18, 13, 10]):
        raise ValueError('Expected all 100 X instances in the frozen size groups')
    for row in bins:
        methods = row['methods']
        if set(methods) != set(METHODS):
            raise ValueError('Unexpected CVRP methods')
        for values in methods.values():
            if values['checked'] != row['models']:
                raise ValueError('Incomplete paired coverage')
            for key in ('median_gap_pct', 'median_ms'):
                v = values[key]
                if type(v) not in (float, int) or not isfinite(v) or (key == 'median_ms' and v <= 0):
                    raise ValueError(f'Invalid {key}')
    return {key: [[row['methods'][method][key] for row in bins] for method in METHODS]
            for key in ('median_gap_pct', 'median_ms')}


def marker(j, x, y):
    color = COLORS[j]
    if j == 0:
        return f'<circle cx="{x}" cy="{y}" r="5" fill="white" stroke="{color}" stroke-width="2.5"/>'
    if j == 1:
        return f'<path d="M{x} {y}m0 -6l6 6 -6 6 -6 -6Z" fill="{color}" stroke="white"/>'
    return f'<rect x="{x-4.5}" y="{y-4.5:.2f}" width="9" height="9" fill="{color}" stroke="white"/>'


def panel(x, heading, ranges, names, values, timing, zh):
    # Fixed axes for the archived measurements. Never silently clip a later run.
    ticks = (2, 5, 10, 20, 50, 100, 200) if timing else (3.5, 4, 4.5, 5, 5.5, 6)
    scale = log10 if timing else float

    def ordinate(v):
        if not ticks[0] <= v <= ticks[-1]:
            raise ValueError('Adjust the CVRP figure scale to include every median')
        position = (scale(v)-scale(ticks[0])) / (scale(ticks[-1])-scale(ticks[0]))
        return round(BOTTOM - (BOTTOM-TOP)*position, 2)

    xs = [x+79*i for i in range(len(ranges))]
    svg = [f'<text x="{x-41}" y="147" font-size="18" font-weight="650">{heading}</text>']
    for tick in ticks:
        y = ordinate(tick)
        label = f'{tick:g}' + ('' if timing else '%')
        svg.extend([f'<path d="M{x-7} {y}h330" stroke="#d8e3df"/>',
                    f'<text x="{x-15}" y="{y+5}" text-anchor="end" fill="#4c6561">{label}</text>'])
    for xx, (label, count) in zip(xs, ranges, strict=True):
        svg.extend([f'<text x="{xx}" y="366" text-anchor="middle">{label}</text>',
                    f'<text x="{xx}" y="388" text-anchor="middle" fill="#526d67">n = {count}</text>'])

    # Separate labels only, leaving every point at the actual measured coordinates.
    ends = sorted((ordinate(ys[-1]), j) for j, ys in enumerate(values))
    labels = {}
    previous = TOP-20
    for i, (y, j) in enumerate(ends):
        previous = min(max(previous+20, y), BOTTOM-20*(len(ends)-1-i))
        labels[j] = previous
    for j, ys in enumerate(values):
        color = COLORS[j]
        points = ' '.join(f'{xx},{ordinate(v)}' for xx, v in zip(xs, ys, strict=True))
        svg.extend([f'<g data-method="{METHODS[j]}" fill="{color}">',
                    f'<polyline points="{points}" fill="none" stroke="{color}" stroke-width="2.6" '
                    f'stroke-dasharray="{STYLES[j]}"/>'])
        for xx, v, (label, _) in zip(xs, ys, ranges, strict=True):
            unit = ' ms' if timing else '%'
            desc = escape(f'{names[j]} · {label} · {v}{unit}')
            svg.append(f'<g><title>{desc}</title>{marker(j, xx, ordinate(v))}</g>')
        end, y = xs[-1], ordinate(ys[-1])
        label = f'{ys[-1]:.1f}' if timing else f'{ys[-1]:.2f}%'
        svg.append(f'<path d="M{end+7} {y} L{end+15} {labels[j]}" stroke="{color}"/>')
        svg.append(f'<text x="{end+18}" y="{labels[j]+5}" font-weight="650">{label}</text></g>')
    # These two X-set medians coincide exactly. Label the shared point explicitly.
    if not timing and values[1][3] == values[2][3]:
        xx, y = xs[3], ordinate(values[1][3])
        label = ('同为 ' if zh else 'Both ') + f'{values[1][3]:.2f}%'
        svg.extend([f'<path d="M{xx} {y+7}V310" stroke="#526d67"/>',
                    f'<text x="{xx}" y="328" text-anchor="middle" font-weight="600">{label}</text>'])
    return svg


def render(summary, lang):
    data = series(summary)
    zh = lang == 'zh-CN'
    names = ('Clarke–Wright + 2-opt', '跨路线局部搜索' if zh else 'Cross-route search',
             '迭代局部搜索' if zh else 'Iterated local search')
    kicker = 'CVRPLIB X   /   UCHOA 等人的 100 道公开题' if zh else 'CVRPLIB X   /   100 UCHOA INSTANCES'
    title = '不同客户规模下的路线质量与耗时' if zh else 'Route quality and time by customer count'
    gap = '相对已知最佳距离的差距中位数' if zh else 'Median gap to the best-known distance'
    time = '耗时中位数（毫秒，对数轴）' if zh else 'Median time in ms · log scale'
    note = ('横轴为客户数，n 为每组题数。距离差距与耗时越低越好。命中参考值不代表已证明最优。'
            if zh else 'n is the number of instances. Lower is better. Matching a reference does not prove optimality.')
    svg = [f'<svg xmlns="http://www.w3.org/2000/svg" lang="{lang}" width="900" height="470" '
           'viewBox="0 0 900 470" font-family="system-ui, sans-serif" font-size="14" '
           'fill="#123832" role="img" aria-labelledby="title description">',
           f'<title id="title">{title}</title>',
           f'<desc id="description">{kicker}. {gap}. {time}. {note}</desc>',
           '<rect width="900" height="470" fill="#fff"/>',
           '<rect width="900" height="80" fill="#0d3934"/>',
           f'<text x="26" y="28" font-size="15" fill="#a8eaca" letter-spacing="1.3">{kicker}</text>',
           f'<text x="26" y="63" font-size="28" fill="#fff" font-weight="700">{title}</text>']
    for j, name in enumerate(names):
        x = 89 + j*283
        svg.extend([f'<path d="M{x} 104h36" stroke="{COLORS[j]}" stroke-width="2.6" '
                    f'stroke-dasharray="{STYLES[j]}"/>', marker(j, x+18, 104),
                    f'<text x="{x+45}" y="110" font-size="16" font-weight="600">{name}</text>'])
    ranges = []
    low = 100
    for row in summary['bins']:
        high = row['up_to']
        ranges.append((f'{low}–{high}', row['models']))
        low = high+1
    svg.extend(panel(64, gap, ranges, names, data['median_gap_pct'], False, zh))
    svg.append('<path d="M452 130V394" stroke="#d8e3df"/>')
    svg.extend(panel(516, time, ranges, names, data['median_ms'], True, zh))
    axis = '每题的客户数' if zh else 'Customers per instance'
    svg.extend([f'<text x="450" y="414" text-anchor="middle" font-size="16" font-weight="600">{axis}</text>',
                '<rect y="427" width="900" height="43" fill="#eff6f3"/>',
                f'<text x="450" y="454" text-anchor="middle" fill="#34564f" font-size="16">{note}</text>',
                '</svg>'])
    return ('\n'.join(svg)+'\n').encode('utf-8')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='Verify the two archived SVGs offline')
    args = parser.parse_args()
    summary = json.loads((PUBLIC/'summary.json').read_bytes())
    for lang, file in OUTPUTS.items():
        path = PUBLIC/file
        raw = render(summary, lang)
        if args.check:
            if path.read_bytes() != raw:
                raise ValueError(f'Stale CVRP figure {path}')
        else:
            path.write_bytes(raw)


if __name__ == '__main__':
    main()
