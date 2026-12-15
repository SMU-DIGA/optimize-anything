"""Plot exact proof rates by variable count on the additional Netlib LPs."""
import argparse
from bisect import bisect_left
import csv
from html import escape
from pathlib import Path

PUBLIC = Path(__file__).resolve().parents[2]/'docs/benchmarks'
LIMITS = (512, 1024, 2048, 4096)
ENGINES = ('v6', 'v9')
COLORS = ('#ae5819', '#006950')
OUTPUTS = {'en': 'coverage.svg', 'zh-CN': 'coverage.zh-CN.svg'}


def groups(results, manifest):
    """Pair both versions by original model. All failures remain in the denominator."""
    fresh = {r['name']: r for r in manifest if r['prior'] == '0'}
    if len(fresh) != 71 or len({r['sha256'] for r in fresh.values()}) != len(fresh):
        raise ValueError('Unexpected fresh Netlib population')
    scores = {name: {} for name in fresh}
    for r in results:
        if (r['family'], r['split']) != ('lp', 'fresh'):
            continue
        name, engine = r['name'], r['engine']
        if (name not in fresh or engine not in ENGINES or engine in scores[name]
                or r['scope'] != 'attempt' or r['proved'] not in ('0', '1')
                or any(r[k] != fresh[name][k] for k in ('variables', 'constraints', 'sha256'))):
            raise ValueError(f'Invalid Netlib result for {name} / {engine}')
        scores[name][engine] = int(r['proved'])

    counts = [[0, 0, 0] for _ in range(len(LIMITS)+1)]
    for name, pair in scores.items():
        if set(pair) != set(ENGINES):
            raise ValueError(f'Incomplete comparison for {name}')
        bucket = counts[bisect_left(LIMITS, int(fresh[name]['variables']))]
        bucket[0] += 1
        for i, engine in enumerate(ENGINES, 1):
            bucket[i] += pair[engine]
    if any(n == 0 for n, _, _ in counts):
        raise ValueError('Cannot plot an empty range as zero proofs')
    return counts


def render(counts, lang):
    """Grouped bars have a common zero baseline and no interpolation across sizes."""
    zh = lang == 'zh-CN'
    n = sum(c[0] for c in counts)
    title = '各规模线性规划的最优证明率' if zh else 'Proven optima by LP size'
    subtitle = (f'NETLIB LP   /   {n} 道新增公开题' if zh else f'NETLIB LP   /   {n} NEW PUBLIC CASES')
    note = ('标注为证明最优的题数 / 该组总题数。两次均通过核验才计分，导入失败和超时计入分母。'
            if zh else 'Labels show proofs / cases. Both runs must verify. Import failures and timeouts count.')
    axis = '原模型变量数' if zh else 'Variables in the original LP'
    svg = [f'<svg xmlns="http://www.w3.org/2000/svg" lang="{lang}" width="900" height="456" '
           'viewBox="0 0 900 456" font-family="system-ui, sans-serif" font-size="17" '
           'fill="#123832" role="img" aria-labelledby="title description">',
           f'<title id="title">{title}</title>', f'<desc id="description">{subtitle}. {axis}. {note}</desc>',
           '<rect width="900" height="456" fill="#fff"/>',
           '<rect width="900" height="96" fill="#0d3934"/>',
           f'<text x="28" y="33" font-size="16" fill="#a8eaca" letter-spacing="1.4">{subtitle}</text>',
           f'<text x="28" y="72" font-size="30" fill="#fff" font-weight="700">{title}</text>']

    for i, engine in enumerate(ENGINES):
        x = 600 + 145*i
        total = sum(c[i+1] for c in counts)
        svg.extend([f'<rect x="{x}" y="31" width="11" height="34" rx="3" fill="{COLORS[i]}" '
                    'stroke="#fff" stroke-width="1.25"/>',
                    f'<text x="{x+20}" y="55" font-size="19" fill="#fff">{engine}  '
                    f'<tspan font-weight="700">{total}/{n}</tspan></text>'])

    floor, scale = 340, 212
    for percent in range(0, 101, 25):
        y = floor - scale*percent//100
        color = '#91ada5' if percent == 0 else '#d8e3df'
        svg.extend([f'<path d="M84 {y}H874" stroke="{color}"/>',
                    f'<text x="71" y="{y+6}" text-anchor="end" fill="#4c6561">{percent}%</text>'])

    labels = [f'≤ {LIMITS[0]}', *(f'{a+1:,}–{b:,}' for a,b in zip(LIMITS, LIMITS[1:])),
              f'> {LIMITS[-1]:,}']
    for i, (label, (size, *proved)) in enumerate(zip(labels, counts, strict=True)):
        center = 163 + 158*i
        svg.append(f'<g text-anchor="middle" aria-label="{escape(label)}">')
        for j, (engine, hits) in enumerate(zip(ENGINES, proved, strict=True)):
            x = center - 31 + 62*j
            height = scale*hits/size
            y = floor-height
            svg.append(f'<g fill="{COLORS[j]}" data-engine="{engine}">')
            if hits:
                svg.append(f'<rect x="{x-24}" y="{y:.3f}" width="48" height="{height:.3f}" rx="4"/>')
            else:
                svg.append(f'<path d="M{x-24} {floor}h48" stroke="{COLORS[j]}" stroke-width="3"/>')
            svg.append(f'<text x="{x}" y="{y-10:.3f}" font-weight="700">{hits}/{size}</text></g>')
        svg.append(f'<text x="{center}" y="368">{escape(label)}</text></g>')
    svg.extend([f'<text x="479" y="397" text-anchor="middle" font-weight="600">{axis}</text>',
                '<rect y="412" width="900" height="44" fill="#eff6f3"/>',
                f'<text x="450" y="440" text-anchor="middle" fill="#34564f" font-size="16">{note}</text>',
                '</svg>'])
    return ('\n'.join(svg)+'\n').encode('utf-8')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='Check both published files offline')
    args = parser.parse_args()
    with (PUBLIC/'results.csv').open(newline='') as data, (PUBLIC/'lp.csv').open(newline='') as lp:
        counts = groups(csv.DictReader(data), csv.DictReader(lp))
    for lang, filename in OUTPUTS.items():
        path = PUBLIC/filename
        payload = render(counts, lang)
        if args.check:
            if path.read_bytes() != payload:
                raise ValueError(f'Stale Netlib coverage chart {path}')
        else:
            path.write_bytes(payload)


if __name__ == '__main__':
    main()
