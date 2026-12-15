"""Plot verified MIPLIB coverage and v12 worker times from the audited summary."""
import argparse
import json
from pathlib import Path
from xml.sax.saxutils import escape


PUBLIC = Path(__file__).resolve().parents[3] / 'docs/rsi-v12'
VERSIONS = ('v10', 'v11', 'v12')
METRICS = (
    ('bounded', '#006950', 'Finite lower bound', '有限下界'),
    ('feasible', '#225c9d', 'Feasible solution', '可行解'),
    ('optimal', '#a04a11', 'Proved optimal', '精确证明最优'),
)
SIZES = ('1-256', '257-512', '513-1024')


def validate(summary):
    """Keep the fixed axis and cohort labels tied to this specific experiment."""
    for version in VERSIONS:
        total = summary['total'][version]
        if (total['n'] != 28 or
                any(summary['by_split'][split][version]['n'] != n
                    for split, n in [('regression', 13), ('related', 4), ('held_out', 11)])):
            raise ValueError('Unexpected MIPLIB panel')
        for metric, *_ in METRICS:
            if not 0 <= total[metric] <= total['n']:
                raise ValueError(f'Invalid {version} {metric} count')
    sizes = [summary['by_size'][key]['v12'] for key in SIZES]
    for field in ('n', 'feasible'):
        if sum(s[field] for s in sizes) != summary['total']['v12'][field]:
            raise ValueError(f'Inconsistent v12 size groups for {field}')
    for group in sizes:
        if (not 0 <= group['feasible'] <= group['n'] or
                (group['point_ms'] is None) != (group['feasible'] == 0)):
            raise ValueError('Inconsistent v12 point times')


def render(summary, lang):
    zh = lang == 'zh-CN'
    title = '同一批 28 道 MIPLIB 题的核验结果' if zh else 'Verified results on 28 MIPLIB models'
    split = ('MILP    ·    13 道回归题，4 道同系列题，11 道留出题' if zh else
             'MILP    ·    13 regression models, 4 related, 11 held out')
    repeats = '每题每版各 3 次' if zh else '3 runs per version'
    limit = '每次限时 10 秒' if zh else '10 s limit per run'
    headings = ('v12 按变量数分组', '可行解通过核验的题数', '进程耗时中位数') if zh else (
        'v12 by variable count', 'Models with a verified solution', 'Median worker time')
    notes = (
        '每项指标须在 3 次运行中均通过核验才计入。精确最优要求上下界相等。',
        '耗时仅统计 v12 三次均给出可行解并通过核验的题。先取每题中位数，再取组内中位数。',
        '独立复核耗时另计。此表无法用于比较版本间的速度。',
    ) if zh else (
        'Each result must hold on all three runs. Optimality requires equal upper and lower bounds.',
        'Times are medians of per-model medians for v12 models with verified solutions.',
        'Independent replay is excluded. These times do not compare speed across versions.',
    )
    description = [split, repeats, limit]
    body = []

    def text(x, y, value, size=16, color='#123832', weight=400, anchor='start', halo=False):
        stroke = ' stroke="#fff" stroke-width="4" paint-order="stroke"' if halo else ''
        body.append(f'<text x="{x}" y="{y}" text-anchor="{anchor}" font-size="{size}" '
                    f'font-weight="{weight}" fill="{color}"{stroke}>{escape(str(value))}</text>')

    body += ['<rect width="900" height="548" fill="#fff"/>',
             '<rect width="900" height="84" fill="#0d3934"/>',
             '<path d="M688 19V65" stroke="#54847a"/>']
    text(25, 29, split, 16, '#a8eaca', 500)
    text(25, 64, title, 27, '#fff', 700)
    text(874, 36, repeats, 17, '#fff', 600, 'end')
    text(874, 61, limit, 16, '#cef0df', 400, 'end')

    # Separate panels preserve equal or nearly equal counts without jitter.
    for i, (metric, color, en, cn) in enumerate(METRICS):
        name = cn if zh else en
        counts = [summary['total'][v][metric] for v in VERSIONS]
        description.append(name + ' ' + ', '.join(f'{v} {c}' for v, c in zip(VERSIONS, counts)))
        body.append(f'<g transform="translate({300*i} 0)">')
        if i:
            body.append('<path d="M0 105V308" stroke="#d8e3df"/>')
        text(150, 121, name, 20, color, 700, 'middle')
        for tick in (0, 14, 28):
            y = 280 - 4.25 * tick
            text(40, y+5, tick, 14, '#526d64', 400, 'end')
            body.append(f'<path d="M50 {y}H276" stroke="#ceddd7"/>')
        points = [(68+95*j, 280-4.25*count) for j, count in enumerate(counts)]
        coords = ' '.join(f'{x},{y}' for x, y in points)
        body.append(f'<polyline points="{coords}" fill="none" stroke="{color}" stroke-width="3.5"/>')
        for (x, y), version, count in zip(points, VERSIONS, counts):
            body.append(f'<circle cx="{x}" cy="{y}" r="6" fill="{color}" stroke="#fff" stroke-width="2"/>')
            text(x, y-11, count, 19, color, 700, 'middle', halo=True)
            text(x, 306, version, 17, '#123832', 600, 'middle')
        body.append('</g>')

    body.append('<rect y="326" width="900" height="36" fill="#e8f2ef"/>')
    for x, label, anchor in zip((25, 450, 875), headings, ('start', 'middle', 'end')):
        text(x, 350, label, 16, '#123832', 650, anchor)
    description.extend(headings)
    for i, key in enumerate(SIZES):
        group = summary['by_size'][key]['v12']
        n, count, ms = group['n'], group['feasible'], group['point_ms']
        timing = '—' if ms is None else f'{ms:,.1f} ms'
        coverage = f'{count}/{n}'
        variables = key.replace('-', '–')
        description.append(f'{variables} {coverage} {timing}')
        y = 388 + 36*i
        text(25, y, variables, 17, '#123832', 500)
        text(361, y, coverage, 17, '#225c9d', 700, 'end')
        if n:
            body.append(f'<rect x="382" y="{y-11}" width="193" height="10" rx="5" fill="#e2ecf6"/>')
            if count:
                body.append(f'<rect x="382" y="{y-11}" width="{193*count/n:.2f}" height="10" '
                            'rx="5" fill="#225c9d"/>')
        text(875, y, timing, 17, '#123832', 600, 'end')
        body.append(f'<path d="M25 {y+10}H875" stroke="#d8e3df"/>')
    body.append('<rect y="470" width="900" height="78" fill="#eff6f3"/>')
    for i, line in enumerate(notes):
        text(25, 494 + i*21, line, 15, '#34564f')

    svg = ['<svg xmlns="http://www.w3.org/2000/svg" width="900" height="548" viewBox="0 0 900 548" '
           f'lang="{lang}" font-family="system-ui, sans-serif" role="img" aria-labelledby="title desc">',
           f'<title id="title">{escape(title)}</title>',
           f'<desc id="desc">{escape(" · ".join(description + list(notes)))}</desc>',
           *body, '</svg>']
    return ('\n'.join(svg) + '\n').encode()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='Check both published SVGs offline')
    args = parser.parse_args()
    summary = json.loads((PUBLIC / 'summary.json').read_bytes())
    validate(summary)
    for lang, name in [('en', 'curves.svg'), ('zh-CN', 'curves.zh-CN.svg')]:
        data = render(summary, lang)
        path = PUBLIC / name
        if args.check:
            if path.read_bytes() != data:
                raise ValueError(f'Stale MIPLIB plot {name}')
        else:
            path.write_bytes(data)


if __name__ == '__main__':
    main()
