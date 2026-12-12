#!/usr/bin/env python3
"""Validate a complete scaling sweep and render its CSV and scientific figures."""
import argparse
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
from statistics import median, quantiles

from bench import GRIDS, digest, encode, model, schedule

LABELS = {
    'pairs': ('成对约束 LP', '变量数  n', '2n 行，每行两个 1'),
    'sparse': ('四项稀疏 LP', '变量数  n', '2n 行，每行四个权重'),
    'dense': ('稠密 LP', '变量数  n', '2n 行，每行 n 个权重'),
    'binary': ('0/1 项目选择', '变量数  n', '3 条资源约束'),
    'mixed': ('混合整数规划', '变量数  n', '一半变量连续'),
    'knapsack': ('0/1 背包', '物品数', '1 条容量约束'),
    'rows': ('稠密 LP', '显式约束数  m', '固定 32 个变量'),
    'parity': ('整数压力测试', '二元变量数  n', '同一模型重复计时'),
    'qp': ('凸二次规划', '变量数  n', '箱约束和总量限制'),
    'assignment': ('方阵指派', '人数  n', 'n 人分配 n 项任务'),
    'tsp': ('有向旅行商', '城市数', '随机非对称距离'),
    'quartic': ('非凸四次多项式', '变量数  n', '双阱函数的加权和'),
}
OUTCOMES = {
    'exact': ('精确最优', '#087D69'), 'bounded': ('误差已证 ≤ 0.001', '#469EE0'),
    'feasible': ('仅证可行', '#EDAD3D'), 'unproven': ('无证书', '#8777B3'),
    'timeout': ('超时', '#D55045'),
}


def summarize(directory):
    meta = json.loads((directory/'meta.json').read_text())
    with (directory/'runs.csv').open() as stream:
        runs = list(csv.DictReader(stream))
    keys = schedule(meta['seeds'])
    if len(runs) != len(keys) or len(keys) != meta['total']:
        raise ValueError('incomplete sweep')
    groups = defaultdict(list)
    for row, key in zip(runs, keys):
        if (row['family'], int(row['size']), int(row['seed'])) != key:
            raise ValueError(f'unexpected case order at {key}')
        if row['input_sha256'] != digest(encode(model(*key))):
            raise ValueError(f'wrong input for {key}')
        if row['outcome'] not in OUTCOMES:
            raise ValueError(f'unknown outcome for {key}')
        if (row['outcome'] in ('exact','bounded','feasible')) != bool(row['bundle_sha256'] and row['replay_ms']):
            raise ValueError(f'bad proof record for {key}')
        groups[key[:2]].append(row)
    summary = {}
    for family in LABELS:
        summary[family] = []
        for size in GRIDS[family]:
            batch = groups[family, size]
            counts = Counter(r['outcome'] for r in batch)
            record = dict(family=family, size=size, n=batch[0]['n'], m=batch[0]['m'],
                          attempts=len(batch), **{k: counts[k] for k in OUTCOMES})
            # Capped time measures wall time spent per attempt, not time to a proof.
            for column in ['elapsed_ms', 'rss_mib']:
                values = [float(r[column]) for r in batch]
                if column == 'elapsed_ms':
                    values = [min(x, 1000*meta['timeout_seconds']) for x in values]
                q = quantiles(values, n=4, method='inclusive') if len(batch) > 1 else values*3
                for pct, value in zip((25,50,75), q):
                    record[f'{column}_p{pct}'] = round(value, 4)
            record['rss_mib_max'] = max(float(r['rss_mib']) for r in batch)
            exact = [float(r['elapsed_ms']) for r in batch if r['outcome']=='exact']
            record['exact_ms_p50'] = round(median(exact),4) if exact else None
            summary[family].append(record)
    return meta, summary


def figures(directory, meta, summary):
    import matplotlib
    matplotlib.use('Agg')
    from matplotlib import pyplot as plt, font_manager
    from matplotlib.patches import Patch
    from matplotlib.ticker import NullLocator, ScalarFormatter

    installed = {f.name for f in font_manager.fontManager.ttflist}
    fonts = ('PingFang SC','Heiti TC','Heiti SC','Noto Sans CJK SC','Source Han Sans SC','Microsoft YaHei','SimHei')
    font = next((f for f in fonts if f in installed), None)
    if not font:
        raise RuntimeError('install a Chinese font, e.g. Noto Sans CJK SC')
    ink, muted, grid, blue = '#152B43', '#4B6478', '#D5E1E7', '#155EA1'
    plt.rcParams.update({'font.family': ['DejaVu Sans',font], 'axes.unicode_minus': False,
                         'text.color':ink, 'xtick.color':muted, 'ytick.color':muted,
                         'axes.labelcolor':muted, 'font.size':10, 'axes.spines.top':False,
                         'axes.spines.left':False, 'axes.spines.right':False, 'axes.edgecolor':grid,
                         'xtick.major.size':0, 'ytick.major.size':0, 'xtick.major.pad':5,
                         'ytick.major.pad':5, 'axes.axisbelow':True})
    cap = meta['timeout_seconds']*1000
    trials = meta['seeds']

    def trend(ax, data, key):
        xs = [r['size'] for r in data]
        def values(p):
            return [r[f'{key}_p{p}'] for r in data]
        ax.fill_between(xs, values(25), values(75), color=blue, alpha=.15, linewidth=0)
        ax.plot(xs, values(50), 'o-', markersize=5.3, color=blue,
                markeredgewidth=.9, markeredgecolor='white', linewidth=1.9)
        pad = .045*(max(xs)-min(xs)) + .35
        ax.set_xlim(min(xs)-pad, max(xs)+pad)
        ticks = xs if len(xs) <= 10 else [v for v in xs if v not in (6,10)]
        ax.set_xticks(ticks)
        ax.grid(axis='y', color=grid, linewidth=.65)
        ax.tick_params(labelsize=9)
        return xs

    for name, items, title in [
        ('linear', list(LABELS)[:6], '线性与整数规划'),
        ('special', list(LABELS)[6:], '约束数、压力测试与专用模型')]:
        fig = plt.figure(figsize=(15.4,9.0))
        fig.text(.052,.942, title+'  /  规模、用时与证明结果', fontsize=22, weight='bold')
        fig.text(.052,.893, f'每点 {trials} 次  ·  线为单次命令耗时中位数，阴影为中间 50%  ·  纵轴为对数刻度，超时按 {cap:g} ms 计入  ·  柱形保留全部结果', fontsize=12, color=muted)
        fig.legend(handles=[Patch(color=color, label=label) for label,color in OUTCOMES.values()],
                   loc='upper left', bbox_to_anchor=(.05,.872), ncol=5, frameon=False,
                   handlelength=1.0, columnspacing=2.5, fontsize=11, borderaxespad=0)
        outer = fig.add_gridspec(2,3,left=.063,right=.98,bottom=.092,top=.764,hspace=.60,wspace=.23)
        for index, family in enumerate(items):
            sub = outer[index].subgridspec(2,1,height_ratios=[2.9,1],hspace=.09)
            ax = fig.add_subplot(sub[0])
            bars = fig.add_subplot(sub[1],sharex=ax)
            data = summary[family]
            label, unit, detail = LABELS[family]
            ax.set_title(label, loc='left', fontsize=14, pad=11, weight='bold')
            ax.set_title(detail, loc='right', fontsize=10, color=muted, pad=11)
            ax.set_yscale('log')
            lower = min(2, min(r['elapsed_ms_p25'] for r in data)*.8)
            ax.set_ylim(lower, max(2600, cap*1.3))
            ax.set_yticks([3,10,100,1000,2000])
            ax.yaxis.set_major_formatter(ScalarFormatter())
            ax.yaxis.set_minor_locator(NullLocator())
            xs = trend(ax,data,'elapsed_ms')
            ax.tick_params(labelbottom=False)
            ax.set_ylabel('毫秒')
            totals = [0]*len(xs)
            width = .69*min(b-a for a,b in zip(xs,xs[1:]))
            for outcome, (_, color) in OUTCOMES.items():
                ys = [r[outcome] for r in data]
                bars.bar(xs, ys, width=width, color=color, bottom=totals)
                totals = [a+b for a,b in zip(totals,ys)]
            bars.set_yticks([0,trials])
            bars.set_ylim(0,trials)
            bars.set_ylabel('次数')
            bars.set_xlabel(unit, labelpad=3)
            bars.tick_params(labelsize=9)
        fig.text(.052,.018, 'oa solve --json   /   release     •     包含进程启动、求解和内置核验。额外的独立复验单独计时。', color=muted)
        fig.savefig(directory/f'{name}.png', dpi=155)
        plt.close(fig)

    fig, axes = plt.subplots(4,3,figsize=(15.4,11.2))
    fig.subplots_adjust(left=.066,right=.98,top=.865,bottom=.06,hspace=.94,wspace=.24)
    fig.text(.052,.947,'各规模求解进程的峰值内存', fontsize=22,weight='bold')
    fig.text(.052,.903,'蓝线为峰值 RSS 的中位数，阴影为中间 50%，橙色三角为各组最高值。含超时和未取得最优证书的样本。',fontsize=12,color=muted)
    ymax = max(r['rss_mib_max'] for items in summary.values() for r in items)*1.10
    for ax, (family, data) in zip(axes.flat,summary.items()):
        xs = trend(ax, data, 'rss_mib')
        ax.plot(xs, [r['rss_mib_max'] for r in data], '^', color='#BF6411',markersize=4)
        label,unit,detail = LABELS[family]
        ax.set_title(label, loc='left', weight='bold', pad=7)
        ax.set_title(detail, loc='right',fontsize=10,color=muted,pad=7)
        ax.set_ylim(0,ymax)
        ax.set_xlabel(unit, labelpad=2)
        ax.set_ylabel('MiB')
    fig.savefig(directory/'memory.png',dpi=155)
    plt.close(fig)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('directory', type=Path)
    args = p.parse_args()
    meta, summary = summarize(args.directory)
    rows = [record for series in summary.values() for record in series]
    with (args.directory/'summary.csv').open('w',newline='') as f:
        writer = csv.DictWriter(f,fieldnames=rows[0].keys(),lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)
    figures(args.directory, meta, summary)


if __name__ == '__main__':
    main()
