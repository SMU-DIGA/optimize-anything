"""Render checked solution quality and cumulative time by size from the paired archive."""
import argparse
import json
from pathlib import Path
from xml.sax.saxutils import escape

PUBLIC = Path(__file__).resolve().parents[3]/'docs/rsi-v14'
VERSIONS = ('v12', 'v13', 'v14')


def render(summary, zh):
    def t(en, cn):
        return cn if zh else en

    total = summary['total']
    n = total['v14']['n']
    title = t(f'Solution quality on {n} MIPLIB models', f'{n} 道 MIPLIB 题的解质量')
    body, desc = [], []

    def label(x, y, value, size=16, color='#143831', weight=400, anchor='start'):
        body.append(f'<text x="{x}" y="{y}" text-anchor="{anchor}" font-size="{size}" '
                    f'font-weight="{weight}" fill="{color}">{escape(str(value))}</text>')

    body.extend(['<rect width="900" height="562" fill="white"/>',
                 '<rect width="900" height="82" fill="#103c34"/>'])
    label(24, 31, t('ROUNDS 13 & 14    /    MIXED-INTEGER OPTIMIZATION', '第 13、14 轮    /    混合整数规划'),
          14, '#9ee4c6', 600)
    label(24, 63, title, 26, 'white', 600)
    label(874, 33, t('3 runs per model', '每题 3 次'), 17, 'white', 600, 'end')
    label(874, 60, t('10 s for all three stages', '三个阶段合计限时 10 秒'), 15, '#c1f2dd', 400, 'end')
    for index, (metric, caption, color) in enumerate([
        ('feasible', t('Verified solutions', '可行解'), '#166b56'),
        ('within_1pct', t('Within 1% of reference', '距参考最优值 ≤ 1%'), '#235d9e'),
        ('certified_1pct', t('Certified gap ≤ 1%', '可证明的差距 ≤ 1%'), '#9d4d1c')
    ]):
        left = 300*index
        label(left+23, 120, caption, 19, color, 650)
        for j, version in enumerate(VERSIONS):
            y = 145+j*39
            value = total[version][metric]
            desc.append(f'{version} {caption} {value}/{n}')
            label(left+23, y+15, version)
            body.append(f'<rect x="{left+63}" y="{y}" width="181" height="18" fill="#eaf0ee"/>')
            body.append(f'<rect x="{left+63}" y="{y}" width="{181*value/n:.2f}" height="18" fill="{color}"/>')
            label(left+274, y+15, value, 17, color, 650, 'end')
    label(23, 277, t('Median cumulative time by model size', '按规模统计的累计耗时中位数'), 19, '#143831', 600)
    body.append('<rect x="0" y="293" width="900" height="35" fill="#e3f1ec"/>')
    for x, caption in zip((23, 235, 408, 596, 786), (t('Variables', '变量数'), t('Models', '题数'), *VERSIONS)):
        label(x, 316, caption, 16, '#143831', 600)
    for i, (group, rows) in enumerate(sorted(summary['by_size'].items(), key=lambda p:int(p[0].split('-')[0]))):
        y = 353+i*36
        label(23, y, group.replace('-', '–'))
        label(235, y, rows['v14']['n'])
        for j, version in enumerate(VERSIONS):
            ms = rows[version]['median_ms']
            label(408+189*j, y, f'{ms:,.1f} ms', 16, '#20544a', 600)
            desc.append(f'{group} {version} {ms} ms')
        body.append(f'<path d="M23 {y+10}H877" stroke="#dce8e4"/>')
    label(23, 507, t('All three runs must qualify. Reference distance uses v38. The certified gap uses verified bounds.',
                     '三次均达到要求才计数。参考值取自 MIPLIB v38。可证明的差距由核验后的上下界计算。'), 15)
    label(23, 535, t('Times include earlier stages and unsuccessful attempts. Independent replay is excluded.',
                     '耗时包含此前各阶段和未解出的题，按题取中位数后再按组取中位数。独立复验不计入。'), 15)
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 900 562" role="img" '
            'aria-labelledby="title desc" font-family="system-ui,sans-serif">\n'
            f'<title id="title">{title}</title><desc id="desc">{escape(". ".join(desc))}</desc>\n'
            + '\n'.join(body) + '\n</svg>\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    check = parser.parse_args().check
    summary = json.loads((PUBLIC/'summary.json').read_bytes())
    for zh in (True, False):
        path = PUBLIC/('curves.zh-CN.svg' if zh else 'curves.svg')
        content = render(summary, zh)
        if check:
            if path.read_text() != content:
                raise ValueError('Stale '+path.name)
        else:
            path.write_text(content)
