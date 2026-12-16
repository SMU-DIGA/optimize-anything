"""Render the CVRPLIB X and XML100 medians from the audited RSI summary."""
import argparse
import json
from math import isfinite
from pathlib import Path

from tools.rsi.round_charts import BLUE, DARK, GREEN, MUTED, PALE, RUST, Chart

PUBLIC = Path(__file__).resolve().parents[3] / 'docs/rsi-v23'
GROUPS = (('regression', 'X', 100), ('held_out', 'XML100', 54))
STAGES = ('base', 'v22', 'v23')
METRICS = ('median_error_pct', 'median_gap_pct', 'median_ms')


def scales(panels):
    """Use the same linear scale for both panels within each column."""
    values = {key: [0] for key in METRICS}
    for split, _, n in GROUPS:
        for stage in STAGES:
            row = panels[split][stage]
            if row['n'] != n or (stage != 'base' and not 0 <= row['improved'] <= n):
                raise ValueError(f'Invalid CVRPLIB counts for {split} {stage}')
            for key in METRICS:
                v = row[key]
                if (type(v) not in (int, float) or not isfinite(v)
                        or (key == 'median_ms' and v <= 0)
                        or (key == 'median_gap_pct' and not 0 <= v <= 100)):
                    raise ValueError(f'Invalid {key} for {split} {stage}')
                values[key].append(v)
    return {key: (min(v), max(v) - min(v) or 1) for key, v in values.items()}


def render(summary, zh):
    def t(en, cn):
        return cn if zh else en

    panels = summary['by_split']
    limits = scales(panels)
    chart = Chart(t('Vehicle routing on 154 CVRPLIB instances', '154 道 CVRPLIB 车辆路径题'),
                  t('RSI   /   ROUNDS 22 & 23', 'RSI   /   第 22、23 轮'),
                  t('3 seeds per instance', '每题 3 个种子'))
    headings = (t('Reference deviation', '相对参考值的偏差'),
                t('Certified gap', '可证明差距'),
                t('Cumulative time (ms)', '累计耗时（毫秒）'))
    chart.text(25, 114, t('Stage', '阶段'), 16, MUTED, 600)
    for col, heading in enumerate(headings):
        chart.text(111 + col*258, 114, heading, 17, DARK, 650)

    for k, (split, name, n) in enumerate(GROUPS):
        panel = panels[split]
        top = 128 + 154*k
        group = t('Held out', '留出题') if k else t('Regression', '回归题')
        shorter, tighter = (panel[v]['improved'] for v in ('v22', 'v23'))
        label = f'{name}  ·  {group}  ·  {n}'
        wins = t(f'v22 shorter routes  {shorter}/{n}  ·  v23 stronger bounds  {tighter}/{n}',
                 f'v22 缩短总里程  {shorter}/{n}  ·  v23 提高下界  {tighter}/{n}')
        chart.rect(0, top, 900, 35, PALE)
        chart.text(25, top+24, label, 17, DARK, 650)
        chart.text(874, top+24, wins, 16, DARK, 500, 'end')
        chart.desc.append(f'{label}. {wins}')
        for i, stage in enumerate(STAGES):
            y = top + 64 + 35*i
            version = t('Base', '基线') if i == 0 else stage
            chart.text(25, y, version, 16, DARK, 650)
            for j, (key, color) in enumerate(zip(METRICS, (BLUE, GREEN, RUST), strict=True)):
                v = panel[stage][key]
                lo, span = limits[key]
                x = 111 + j*258
                # Percentage deviations may be negative for an improved best-known route.
                chart.rect(x, y-13, 139, 14, PALE)
                chart.rect(x + 139*(min(v, 0)-lo)/span, y-13, 139*abs(v)/span, 14, color)
                value = f'{v:,.1f}' if key == 'median_ms' else f'{v:.2f}%'
                if key != 'median_ms' and 0 < abs(v) < 0.005:
                    value = '<0.01%' if v > 0 else '>−0.01%'
                chart.text(x+246 if j == 2 else x+216, y, value, 16, color, 650, 'end')
                chart.desc.append(f'{name} {version} {headings[j]} {value}')

    note = t('Bars show medians on a shared scale per column. A win requires improvement in all three runs.',
             '条形图显示中位数，同一列的两组题使用相同刻度。三次都比上一阶段好才计为改善。')
    chart.rect(25, 439, 850, 1, PALE)
    chart.text(25, 466, note, 15, MUTED)
    chart.desc.append(note)
    chart.footer(t('U is the highest route cost, L the lowest verified bound and R the published reference.',
                   'U 为三次中最高的总里程，L 为最低的核验下界，R 为公开参考值。'),
                 t('Deviation = (U − R) / R. Certified gap = (U − L) / U. Timing excludes independent replay.',
                   '偏差为 (U − R) / R，可证明差距为 (U − L) / U。计时从启动开始，独立复验另计。'))
    return chart.svg()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='Check both figures offline')
    args = parser.parse_args()
    summary = json.loads((PUBLIC / 'summary.json').read_bytes())
    for lang, filename in ((False, 'curves.svg'), (True, 'curves.zh-CN.svg')):
        path = PUBLIC / filename
        content = render(summary, lang)
        if args.check:
            if path.read_text(encoding='utf-8') != content:
                raise ValueError(f'Stale CVRPLIB chart {path}')
        else:
            path.write_text(content, encoding='utf-8')


if __name__ == '__main__':
    main()
