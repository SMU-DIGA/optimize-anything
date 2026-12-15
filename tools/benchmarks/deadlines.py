"""Plot Netlib time to checked optimality from archived ten-second runs."""
import argparse
from bisect import bisect_right
import csv
from io import StringIO
from math import log
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from audit import audit, describe, replay
from protocol import ENGINES, PUBLIC, WALL, frozen

BUDGETS = (0.1, 0.25, 0.5, 1, 2, 5, 10)
MODELS = {'all': 98, 'fresh': 71, 'prior': 27}
VERSIONS = ENGINES['lp']
COLORS = ('#ae5819', '#006950')
OUTPUTS = {'en': 'deadlines.svg', 'zh-CN': 'deadlines.zh-CN.svg'}
START = 0.05


def curves(data, groups):
    """One event per proved LP, at the later of two verified completion times."""
    times = {split: {v: [] for v in VERSIONS} for split in MODELS}
    counts = dict.fromkeys(MODELS, 0)
    for (family, name), spec in data.items():
        if family != 'lp':
            continue
        split = spec['split']
        counts['all'] += 1
        counts[split] += 1
        for engine in VERSIONS:
            runs = groups[family, name, engine]
            if describe(runs)['proved']:
                elapsed = max(r['elapsed_s'] for r, _ in runs)
                times[split][engine].append(elapsed)
                times['all'][engine].append(elapsed)
    if counts != MODELS:
        raise ValueError('Unexpected Netlib population')
    for series in times.values():
        for events in series.values():
            events.sort()
    return times


def archive():
    # The audit checks the published hashes, score tables and frozen run order.
    # Recover its per-trial groups as the summary stores only aggregate results.
    audit(PUBLIC)
    data = frozen()
    groups, _ = replay(PUBLIC, data)
    return curves(data, groups)


def table(times):
    stream = StringIO()
    rows = csv.writer(stream, lineterminator='\n')
    rows.writerow(('budget_s', 'split', 'models', 'v6_proved', 'v9_proved'))
    for budget in BUDGETS:
        for split, total in MODELS.items():
            counts = [bisect_right(times[split][v], budget) for v in VERSIONS]
            rows.writerow((budget, split, total, *counts))
    return stream.getvalue().encode()


def marker(engine, x, y):
    if engine == 'v6':
        return (f'<circle cx="{x}" cy="{y}" r="4.5" fill="white" '
                f'stroke="{COLORS[0]}" stroke-width="2.3"/>')
    return (f'<rect x="{x-3.5:.3f}" y="{y-3.5:.3f}" width="7" height="7" '
            f'fill="{COLORS[1]}" stroke="white"/>')


def panel(times, split, left, title):
    """Draw each event at its actual time, independent of the CSV cutoffs."""
    total = MODELS[split]

    def x(t):
        if not START <= t <= WALL:
            raise ValueError('Expand horizontal axis to show all proof events')
        return round(left + 316*log(t/START)/log(WALL/START), 3)

    def y(proofs):
        if proofs/total > 0.6:
            raise ValueError('Expand vertical axis to show all proof events')
        return round(340-200*(proofs/total)/0.6, 3)

    lines = [f'<g data-split="{split}">',
             f'<text x="{left-40}" y="118" font-size="19" font-weight="650">{title}</text>']
    for pct in range(0, 61, 20):
        yy = round(340-200*pct/60, 3)
        lines.extend([f'<path d="M{left} {yy}h316" stroke="#d8e3df"/>',
                      f'<text x="{left-9}" y="{yy+5:.3f}" text-anchor="end" fill="#4c6561">{pct}%</text>'])
    for budget in (START, *BUDGETS):
        xx = x(budget)
        lines.extend([f'<path d="M{xx} 140V340" stroke="#e3ece9"/>',
                      f'<text x="{xx}" y="367" text-anchor="middle">{budget}</text>'])

    for engine, color in zip(VERSIONS, COLORS, strict=True):
        events = times[split][engine]
        path = [f'M{left} 340']
        for n, elapsed in enumerate(events, 1):
            path.append(f'H{x(elapsed)}V{y(n)}')
        path.append(f'H{x(WALL)}')
        steps = ''.join(path)
        lines.extend([f'<g data-engine="{engine}" fill="{color}">',
                      f'<path d="{steps}" fill="none" stroke="{color}" stroke-width="2.6"/>'])
        for b in BUDGETS:
            n = bisect_right(events, b)
            xx, yy = x(b), y(n)
            count = f'{n}/{total}'
            lines.append(f'<g><title>{engine} · {b} s · {count}</title>{marker(engine, xx, yy)}</g>')
            if b == 1:
                offset = 24 if engine == 'v6' else -16
                lines.append(f'<text x="{xx}" y="{yy+offset:.3f}" text-anchor="middle" '
                             'stroke="white" stroke-width="4" paint-order="stroke" '
                             f'font-size="16" font-weight="700">{count}</text>')
            elif b == WALL:
                lines.append(f'<text x="{xx+10}" y="{yy+5:.3f}" font-size="16" '
                             f'font-weight="700">{count}</text>')
        lines.append('</g>')
    return [*lines, '</g>']


def render(times, lang):
    zh = lang == 'zh-CN'
    title = '各时间点已证明最优的题目占比' if zh else 'Share of LPs proved optimal over time'
    subtitle = 'NETLIB LP   /   单次运行上限 10 秒' if zh else 'NETLIB LP   /   10 s PER RUN'
    all_title = '全部 98 道公开题' if zh else 'All 98 public LPs'
    new_title = '其中 71 道新增公开题' if zh else 'Subset of 71 new public LPs'
    axis = '求解进程实际用时（秒，对数轴）' if zh else 'Worker wall time in seconds · log scale'
    note = ('两次运行均在所示时间内提交通过核验的证明才计入，取较慢一次的用时。' if zh else
            'Both runs must return an accepted proof by the time shown. Each step marks the slower finish.')
    scope = ('各时间点均从同一批历史记录统计，未按时限重跑。独立核验耗时不计入图中。' if zh else
             'Cutoffs use the same archived runs. No reruns at shorter limits. External verification time is excluded.')
    svg = [f'<svg xmlns="http://www.w3.org/2000/svg" lang="{lang}" width="900" height="470" '
           'viewBox="0 0 900 470" font-family="system-ui, sans-serif" font-size="15" '
           'fill="#123832" role="img" aria-labelledby="title description">',
           f'<title id="title">{title}</title>',
           f'<desc id="description">{subtitle}. {all_title}. {new_title}. {axis}. {note} {scope}</desc>',
           '<rect width="900" height="470" fill="#fff"/>',
           '<rect width="900" height="82" fill="#0d3934"/>',
           f'<text x="26" y="28" font-size="15" fill="#a8eaca" letter-spacing="1.3">{subtitle}</text>',
           f'<text x="26" y="64" font-size="28" fill="#fff" font-weight="700">{title}</text>']
    for i, engine in enumerate(VERSIONS):
        xx = 640 + 125*i
        svg.extend([f'<rect x="{xx}" y="24" width="96" height="36" rx="8" fill="#fff"/>',
                    f'<path d="M{xx+10} 42h32" stroke="{COLORS[i]}" stroke-width="2.6"/>',
                    marker(engine, xx+26, 42),
                    f'<text x="{xx+54}" y="49" font-size="19" font-weight="700">{engine}</text>'])
    svg.extend(panel(times, 'all', 62, all_title))
    svg.append('<path d="M450 100V374" stroke="#d8e3df"/>')
    svg.extend(panel(times, 'fresh', 511, new_title))
    svg.extend([f'<text x="450" y="396" text-anchor="middle" font-size="16" font-weight="600">{axis}</text>',
                '<rect y="408" width="900" height="62" fill="#eff6f3"/>',
                f'<text x="450" y="433" text-anchor="middle" fill="#34564f">{note}</text>',
                f'<text x="450" y="455" text-anchor="middle" fill="#34564f">{scope}</text>',
                '</svg>'])
    return ('\n'.join(svg)+'\n').encode()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='Verify the CSV and both plots offline')
    args = parser.parse_args()
    times = archive()
    files = {'deadlines.csv': table(times)}
    files.update({filename: render(times, lang) for lang, filename in OUTPUTS.items()})
    for name, payload in files.items():
        path = PUBLIC/name
        if args.check:
            if path.read_bytes() != payload:
                raise ValueError(f'Stale Netlib deadline report {path}')
        else:
            path.write_bytes(payload)


if __name__ == '__main__':
    main()
