"""Render bilingual, accessible scaling plots from the fixed validation panels."""
import csv
import json
from pathlib import Path

from rsi.reports.curves import plot, sheet

DATA = Path(__file__).resolve().parents[2] / 'docs/rsi-validation'
SHEETS = {'en': 'curves.svg', 'zh': 'curves.zh-CN.svg'}
ASSETS = (*SHEETS.values(), 'scale.csv', 'scale-summary.csv', 'scale.json', 'scale-proofs.jsonl.gz',
          'scale-repeat.csv', 'scale-repeat-summary.csv', 'scale-intervals.json',
          'poly.csv', 'poly-evidence.json', 'schedule.csv', 'schedule-summary.csv',
          'schedule.json', 'bbob.csv', 'bbob-summary.json')


def rows(path, count):
    with (DATA/path).open(newline='') as stream:
        data = list(csv.DictReader(stream))
    if len(data) != count:
        raise ValueError(f'Incomplete {path}')
    return data


def poster(t, pairs):
    """Combine the seven validation panels in a single GitHub-readable SVG."""
    heading = t('Scaling and verification across 1,500 problems', '1,500 个问题的规模曲线与验证结果')
    note = t('First sweep · 500 ms per solve · PAR-2 charges 1,000 ms for each unproved attempt in the first four panels.',
             '前四组展示首次扫描，每次求解限 500 毫秒。PAR-2 为每次未证明最优的运行计入 1,000 毫秒。')
    return sheet(heading, note, pairs)


def render(lang):
    def t(en, zh):
        return en if lang == 'en' else zh

    pairs = []
    sizes = rows('scale-summary.csv', 75)
    rows('scale-repeat-summary.csv', 75)
    intervals = json.loads((DATA/'scale-intervals.json').read_text())
    if len(intervals) != 2:
        raise ValueError('Missing repeat interval')
    variables = t('Variables', '变量数')
    log_size = t('Variables · log scale', '变量数 · 对数轴')
    families = [
        ('ring', t('Ring LP', '环图 LP'), t('One constraint per variable on a shuffled cycle', '环图线性规划，每个变量对应一条边约束')),
        ('capacity', t('Capacity LP', '容量 LP'), t('One capacity constraint shared by all variables', '容量线性规划，所有变量共享一条容量约束')),
        ('binary', t('Binary MIP', '0–1 整数'), t('Binary knapsack checked against exact dynamic programming', '0–1 背包，用精确动态规划核对最优值')),
        ('qp', t('Convex QP', '凸二次'), t('Convex quadratic programs with known optimality conditions', '凸二次规划，按最优性条件构造精确答案')),
    ]
    for family, label, title in families:
        part = [r for r in sizes if r['family'] == family]
        engines = [('original', t('Original', '原版')), ('v4', 'v4'), ('v3', 'v3')]
        groups = [[r for r in part if r['engine'] == e] for e, _ in engines]
        x = [int(r['n']) for r in groups[0]]
        if not x or any([int(r['n']) for r in g] != x for g in groups):
            raise ValueError('Wrong scaling grid')

        def metric(k):
            return [(name, [float(r[k]) for r in g]) for (_, name), g in zip(engines, groups)]

        log_axis = family != 'qp'
        axis = log_size if log_axis else variables
        charts = [
            plot(t('Proved in all 3 runs · out of 12', '三次都证明最优 · 每档 12 题'), axis,
                 x, [0, 3, 6, 9, 12], metric('proven'), log_x=log_axis),
            plot(t('Penalized time · PAR-2, ms · log scale', '含失败惩罚的耗时 · PAR-2，毫秒，对数轴'), axis,
                 x, [1, 10, 100, 1000], metric('par2_ms'), log_x=log_axis, log_y=True),
        ]
        pairs.append((label, title, charts))

    poly = rows('poly.csv', 168)
    dims = list(range(2, 9))
    cells = [[r for r in poly if int(r['dimension']) == d] for d in dims]
    if any(len(group) != 24 for group in cells):
        raise ValueError('Incomplete polynomial grid')
    base, specialist = 'v4', t('Specialist', '专用算法')
    proof, hits = [], []
    for name, side in [(base, 'baseline'), (specialist, 'candidate')]:
        proof.append((name, [sum(r[side+'_status'] == 'exact' for r in g) for g in cells]))
        hits.append((name, [sum(r[side+'_objective'] == r['reference'] for r in g) for g in cells]))
    pairs.append((t('Nonconvex', '非凸多项式'),
          t('Finding the right value and proving it', '找到最优值和证明最优是两件事'),
          [plot(t('Reference matches · out of 24', '达到参考最优值 · 每档 24 题'), variables, dims, [0, 6, 12, 18, 24], hits),
           plot(t('Verified global optima · out of 24', '证明全局最优 · 每档 24 题'), variables, dims, [0, 6, 12, 18, 24], proof)]))

    schedule = rows('schedule-summary.csv', 4)
    counts = [int(r['constructions']) for r in schedule]
    names = [(t('Random restarts', '随机重启'), 'restart'), ('LNS', 'lns')]
    gap = [(name, [round(float(r[k+'_gap_pct']), 3) for r in schedule]) for name, k in names]
    closed = [(name, [int(r[k+'_proved']) for r in schedule]) for name, k in names]
    axis = t('Schedules constructed · log scale', '排程构造次数 · 对数轴')
    pairs.append((t('Scheduling', '项目调度'),
          t('PSPLIB J30 · 432 new schedules from 48 groups', 'PSPLIB J30 · 48 个参数组的 432 道新题'),
          [plot(t('Mean excess over optimum (%) ↓', '平均超出已知最优值 (%) ↓'), axis, counts, [0, 2, 4, 6, 8, 10], gap, log_x=True),
           plot(t('Verified optima · out of 432', '证明最优 · 共 432 题'), axis, counts, [0, 100, 200, 300], closed, log_x=True)]))

    report = json.loads((DATA/'bbob-summary.json').read_text())
    by_dim = report['dimensions']
    dims = [d['dimension'] for d in by_dim]
    names = [('DE', 'de_vs_random'), (t('Diagonal CMA-ES', '对角 CMA-ES'), 'cma_vs_random')]
    random_wins = [(name, [v[group]['wins'] for v in by_dim]) for name, group in names]
    versus = [(name, [v['cma_vs_de'][key] for v in by_dim])
              for name, key in [('DE', 'losses'), (names[1][0], 'wins')]]
    axis = t('Dimensions · log scale', '维度 · 对数轴')
    pairs.append((t('Black box', '黑箱优化'), t('COCO BBOB · 600 problems, 3 paired seeds each', 'COCO BBOB · 600 个问题，每题 3 个配对种子'),
          [plot(t('Wins against uniform sampling / 360', '胜过均匀随机采样 · 每档 360 次'), axis, dims, [0, 90, 180, 270, 360], random_wins, log_x=True),
           plot(t('Head-to-head wins / 360', '两种算法直接交手胜场 · 每档 360 次'), axis, dims, [0, 90, 180, 270, 360], versus, log_x=True)]))

    return poster(t, pairs)
