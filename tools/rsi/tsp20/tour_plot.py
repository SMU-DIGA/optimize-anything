"""Show verified ch150 tours on identical axes, highlighting undirected edge changes."""
import argparse
import csv
import gzip
from html import escape
import json
from pathlib import Path

if __package__:
    from . import panel, verify
else:
    import panel
    import verify

NAME = 'ch150'
STAGES = ('base', 'v20', 'v21')
INK = '#113a34'
ROUTE = '#34796b'
NEW = '#145bb3'
OLD = '#bd541d'


def data(cache):
    raw = panel.originals(cache)[NAME]
    spec = panel.models()[NAME]
    name, kind, cost = panel.parse(raw)
    key = spec['matrix_sha256']
    panel.require(name == NAME and kind == 'EUC_2D' and len(cost) == 150
                  and panel.digest(raw) == spec['input_sha256']
                  and panel.digest(panel.encode(cost)) == key, 'Unexpected ch150 model')
    items = raw.split(b'NODE_COORD_SECTION')[1].split(b'EOF')[0].split()
    triples = zip(items[::3], items[1::3], items[2::3], strict=True)
    coords = {int(i)-1: (float(x), float(y)) for i, x, y in triples}
    points = [coords[i] for i in range(len(cost))]
    with (panel.PUBLIC/'results.csv').open() as stream:
        scores = {r['engine']: r for r in csv.DictReader(stream) if r['name'] == NAME}
    with gzip.open(panel.PUBLIC/'proofs.jsonl.gz', 'rb') as stream:
        records = [r for r in map(json.loads, stream) if r['model'] == key]
    witnesses = {r['stage']: r['witness'] for r in records}
    panel.require(len(records) == len(STAGES) and set(witnesses) == set(STAGES),
                  'Expected one distinct archived witness per stage')
    previous, prior, results = set(), None, []
    for stage in STAGES:
        witness, score = witnesses[stage], scores[stage]
        prior = verify.check(cost, stage, witness, prior)
        upper, lower = prior
        panel.require(prior == (int(score['cost']), int(score['lower']))
                      and score['same_witness'] == '1', 'Conflicting tour evidence')
        tour = witness['tour']
        edges = {tuple(sorted((tour[i-1], j))) for i, j in enumerate(tour)}
        added = edges-previous if previous else set()
        results.append((upper, lower, edges-added, added, previous-edges))
        previous = edges
    return points, results


def render(points, results, zh):
    def t(en, cn):
        return cn if zh else en

    labels = (t('Baseline', '基线'), 'v20', 'v21')
    title = t('A shorter tour and a proof of optimality', '缩短路线，证明最优')
    caption = t('Changes refer to the previous panel. Each edge is undirected. The gap is tour length minus lower bound.',
                '新增和移除的边均与前一幅图比较，每条边不区分方向。差距等于路线长度减去下界。')
    desc = [t('The same 150 cities at each stage.', '三幅图中 150 个城市的位置相同。')]
    for label, (upper, lower, _, added, _) in zip(labels, results):
        desc.append(t(f'{label} length {upper}, lower bound {lower}, {len(added)} replaced edges.',
                      f'{label} 路线长度 {upper}，下界 {lower}，替换 {len(added)} 条边。'))
    desc.append(caption)
    out = ['<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
           'viewBox="0 0 1080 680" role="img" aria-labelledby="title desc" font-family="system-ui, sans-serif">',
           f'<title id="title">TSPLIB ch150 · {title}</title><desc id="desc">{" ".join(desc)}</desc>',
           '<rect width="1080" height="680" fill="white"/>',
           f'<rect width="1080" height="93" fill="{INK}"/>']

    def text(x, y, content, size=16, color=INK, weight=500, anchor='start'):
        out.append(f'<text x="{x}" y="{y}" fill="{color}" font-size="{size}" '
                   f'font-weight="{weight}" text-anchor="{anchor}">{escape(content)}</text>')

    def stroke(path, color, width, dashed=False):
        dash = ' stroke-dasharray="4 3"' if dashed else ''
        out.append(f'<path d="{path}" fill="none" stroke="{color}" stroke-width="{width}" '
                   f'stroke-linecap="round"{dash}/>')

    text(28, 32, 'TSPLIB   /   ch150   /   EUC_2D', 16, '#b2e9d8', 600)
    text(28, 69, title, 29, 'white', 650)
    text(1052, 65, t('150 cities', '150 个城市'), 19, '#c5e9db', 500, 'end')
    out.append(f'<circle cx="36" cy="122" r="3.5" fill="{INK}"/>')
    text(50, 128, t('City', '城市'))
    for x, color, label, width in (
            (209, ROUTE, t('Original or retained edge', '基线或保留的边'), 1.7),
            (569, NEW, t('New edge', '新增的边'), 3.1),
            (820, OLD, t('Removed edge', '移除的边'), 1.9)):
        stroke(f'M{x} 122h40', color, width, color == OLD)
        text(x+53, 128, label)
    stroke('M20 148H1060 M360 164V625 M720 164V625 M20 641H1060', '#d4e2dd', 1)
    xs, ys = zip(*points)
    scale = 300/max(max(xs)-min(xs), max(ys)-min(ys))
    cx, cy = (min(xs)+max(xs))/2, (min(ys)+max(ys))/2
    xy = [(180+scale*(x-cx), 350-scale*(y-cy)) for x, y in points]
    out.append(f'<defs><g id="cities" fill="{INK}" stroke="white" stroke-width=".45">')
    for i, (x, y) in enumerate(xy, 1):
        out.append(f'<circle cx="{x:.2f}" cy="{y:.2f}" r="2.25"><title>{i}</title></circle>')
    out.append('</g></defs>')

    for index, (upper, lower, kept, added, removed) in enumerate(results):
        out.append(f'<g transform="translate({360*index} 0)">')
        text(28, 180, labels[index], 21, INK, 700)
        changes = t(f'{len(added)} edges replaced', f'替换 {len(added)} 条边') if index else t('150 edges', '150 条边')
        text(332, 180, changes, 15, NEW if index else ROUTE, 550, 'end')
        for edges, color, width in ((kept, ROUTE, 1.7), (removed, OLD, 1.9), (added, NEW, 3.1)):
            if edges:
                path = ''.join(f'M{xy[i][0]:.2f} {xy[i][1]:.2f}L{xy[j][0]:.2f} {xy[j][1]:.2f}'
                               for i, j in sorted(edges))
                stroke(path, color, width, color == OLD)
        out.append('<use xlink:href="#cities"/>')
        for x, label, value in ((28, t('Tour length', '路线长度'), upper),
                                (192, t('Lower bound', '核验下界'), lower)):
            text(x, 540, label, 16, '#47625d')
            text(x, 575, f'{value:,}', 29, INK, 650)
        gap = upper-lower
        text(28, 614, t(f'Gap  {gap:,}', f'差距  {gap:,}'), 17, INK, 600)
        if gap == 0:
            text(332, 614, t('Proved optimal', '已证明最优'), 17, '#007359', 700, 'end')
        out.append('</g>')
    text(28, 666, caption, 15, '#47625d')
    return '\n'.join([*out, '</svg>', ''])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cache', type=Path, default=panel.CACHE)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    points, results = data(args.cache)
    for zh in (False, True):
        path = panel.PUBLIC / ('tours.zh-CN.svg' if zh else 'tours.svg')
        svg = render(points, results, zh).encode()
        if args.check:
            panel.require(path.read_bytes() == svg, 'Stale ' + path.name)
        else:
            path.write_bytes(svg)
    print('Verified ch150 tour costs, bounds and replaced edges', [(u, l, len(a)) for u, l, _, a, _ in results])
