#!/usr/bin/env python3
"""Export paired measurements for an accepted search experiment and its rebuild."""
import argparse
import csv
import json
from pathlib import Path

from protocol import EXACT
from registry import inspect_report, load


def measurements(paths):
    series, samples = [], []
    corpus = None
    for run, path in enumerate(paths, start=1):
        inspect_report(path)  # Recheck frozen inputs, timing, coverage and selection.
        report = load(path)
        if (report['config']['corpus'] != 'combined' or len(report['rounds']) != 1
                or report['baseline']['candidate']['command'][1:] != report['retained']['command'][1:]):
            raise ValueError('expected one paired, same-policy candidate on the combined corpus')
        corpus = corpus or report['corpus_sha256']
        if report['corpus_sha256'] != corpus:
            raise ValueError('different benchmark splits')
        for split, before, after in [('train', report['baseline']['train'], report['rounds'][0]['train']),
                                     ('holdout', report['baseline_holdout'], report['finalist_holdout'])]:
            series.append((run, split, report['config']['repeats'], before, after))
            for role, group in [('baseline', before), ('candidate', after)]:
                for row in group['cases']:
                    if len(row['reported_termination']) != len(row['samples_seconds']):
                        raise ValueError('missing stop reason')
                    samples.append([run, split, role, row['name'], row['family'], row['claim'],
                                    row.get('checked_objective'), row.get('reference_minimum'),
                                    row.get('reference_error'), '|'.join(row['reported_termination']),
                                    row['median_seconds'], json.dumps(row['samples_seconds'])])
    return series, samples


def plot(series, destination, version='v1'):
    import matplotlib
    matplotlib.use('Agg')
    from matplotlib import font_manager, pyplot as plt

    fonts = {f.name for f in font_manager.fontManager.ttflist}
    cjk = next((s for s in ('PingFang SC', 'Heiti TC', 'Heiti SC', 'Noto Sans CJK SC',
                            'Microsoft YaHei', 'SimHei') if s in fonts), None)
    if cjk is None:
        raise RuntimeError('a Chinese font is required to plot')
    ink, muted, grid = '#152B43', '#456078', '#DAE4E9'
    plt.rcParams.update({'font.family': ['DejaVu Sans', cjk], 'font.size': 11, 'text.color': ink,
                         'axes.labelcolor': muted, 'xtick.color': muted, 'ytick.color': ink,
                         'xtick.major.size': 0, 'ytick.major.size': 0, 'axes.axisbelow': True})
    fig = plt.figure(figsize=(12, 5.8))
    title = {'v1': '整数搜索与全局优化', 'v2': '整数分支预处理  ·  v1 → v2',
             'v3': '复用松弛模型与整数分支  ·  v2 → v3',
             'v4': '精确乘加与整数可行解恢复  ·  v3 → v4'}[version]
    fig.text(.035, .91, title + '  /  两次独立构建', size=19, weight='bold')
    fig.text(.035, .85, '节点与迭代上限不变   ·   每题先取耗时中位数，再按组求和   ·   不含独立证书复验时间', color=muted)
    left = fig.add_axes([.125, .17, .405, .54])
    right = fig.add_axes([.62, .23, .345, .47])
    for ax in (left, right):
        for spine in ax.spines.values():
            spine.set_visible(False)
    labels = []
    maximum = max(g['median_total_seconds'] for *_, b, c in series for g in (b, c)) * 1000
    for i, (run, split, repeats, before, after) in enumerate(series):
        group = '训练' if split == 'train' else '留出'
        labels.append(f'{group} {len(before["cases"])} 题\n第 {run} 轮 · {repeats} 次')
        for delta, record, color, name in [(-.155, before, '#91A9BA', '基线'), (.155, after, '#087D69', '候选')]:
            ms = record['median_total_seconds'] * 1000
            left.barh(i+delta, ms, height=.245, color=color, label=name if i == 0 else None)
            left.text(ms+maximum*.017, i+delta, f'{ms:,.0f}', va='center', size=10)
    left.set(xlim=(0, 1.19*maximum), ylim=(3.52, -.52), xlabel='逐题耗时中位数之和（ms）')
    left.set_yticks(range(len(labels)), labels, size=10)
    left.grid(axis='x', color=grid, linewidth=.6)
    left.legend(loc='lower left', bbox_to_anchor=(0, 1), frameon=False, borderaxespad=0, ncol=2)

    def quality(run, index):
        rows = [r for entry in series if entry[0] == run for r in entry[index]['cases']
                if 'reference_error' in r]
        if any(r['claim'] not in EXACT | {'exact_feasible', 'no_claim'} for r in rows):
            raise ValueError('this chart requires separate handling for certified positive gaps')
        exact = sum(r['claim'] in EXACT for r in rows)
        matches = sum(r['reference_error'] == '0' for r in rows)
        unknown = sum(r['claim'] == 'no_claim' for r in rows)
        return [exact, matches - exact, len(rows) - matches - unknown, unknown]

    names = ['已证最优', '值吻合，仅证可行', '值未吻合，仅证可行', '无结论']
    colors = ['#145A93', '#50B8A5', '#F0B760', '#CBD6DF']
    for i, role in enumerate(['基线', '候选']):
        values = quality(1, i+3)
        if values != quality(2, i+3):
            raise ValueError('rebuild has different quality counts')
        start = 0
        for j, count in enumerate(values):
            right.barh(i, count, left=start, height=.42, color=colors[j], label=names[j] if not i else None)
            if count:
                right.text(start + count/2, i, str(count), va='center', ha='center', color='white' if not j else ink)
            start += count
    right.set(ylim=(1.53, -.53), xlim=(0, start), xticks=[])
    right.set_yticks([0, 1], ['基线', '候选'])
    right.set_title(f'公开基准 {start} 题  ·  Rust 证书与目标值', loc='left', fontsize=13, pad=18)
    right.legend(frameon=False, loc='upper center', bbox_to_anchor=(.5, .02), ncol=2,
                 handlelength=1, columnspacing=1.25, fontsize=10)
    fig.savefig(destination, dpi=165)
    plt.close(fig)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('reports', type=Path, nargs=2)
    parser.add_argument('--version', choices=['v1', 'v2', 'v3', 'v4'], default='v1')
    parser.add_argument('--output', type=Path, required=True, help='file prefix for CSV and PNG')
    args = parser.parse_args()
    groups, records = measurements(args.reports)
    with args.output.with_suffix('.csv').open('w', newline='') as stream:
        writer = csv.writer(stream, lineterminator='\n')
        writer.writerow('run split solver name family claim checked_objective reference_minimum reference_error reported_termination median_seconds samples_seconds'.split())
        writer.writerows(records)
    plot(groups, args.output.with_suffix('.png'), args.version)
