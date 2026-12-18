"""Recount public catalogues and archived results without invoking any solver.

The size screens use only necessary conditions visible in the catalogues.
Research runs, release witnesses and public objective values stay separate.
"""
import csv
from fractions import Fraction
from itertools import product
from math import isfinite
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CATALOG = {f: f'docs/benchmarks/{f}.csv' for f in ('lp', 'mip', 'convex', 'nonconvex')}
X = 'docs/benchmarks/cvrp/instances.csv'
XML = 'docs/rsi-v23/heldout.csv'
BBOB = 'docs/rsi-validation/bbob.csv'
TRACKS = 'docs/rsi-tracks/results.csv'
RELEASE = 'docs/rsi-history/native-release.csv'
TOURS = 'docs/rsi-v21/results.csv'
# Keep the historical commercial run's selection independent of new CLI releases.
ARCHIVED = {'lp': (16384, 16384), 'mip': (8192, 16384)}
LIMITS = {'lp': (393_216, 393_216), 'mip': (393_216, 393_216), 'convex': (8, 64), 'nonconvex': (8, 64)}
MPS_NONZEROS = 2_400_000  # Absent from the size catalogues.
CUSTOMERS = 256


def _t(en, zh):
    return {'en': en, 'zh': zh}


def _rows(path):
    with (ROOT / path).open(encoding='utf-8', newline='') as stream:
        return list(csv.DictReader(stream))


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _source(path, en, zh):
    return dict(path=path, label=_t(en, zh))


def _metric(kind, en, zh, done, total, unit=None):
    _require(0 <= done <= total and total > 0, 'Invalid comparison count')
    return dict(kind=kind, label=_t(en, zh), done=done, total=total, unit=unit or _t('models', '题'))


def _models(family):
    unique = {}
    for row in _rows(CATALOG[family]):
        key = row['model_sha256'] if family == 'convex' else row['sha256']
        size = int(row['variables']), int(row['constraints'])
        _require(key and unique.setdefault(key, size) == size, 'Inconsistent catalogue dimensions')
    return list(unique.values())


def _fits(family, n, m, limits=LIMITS):
    cols, rows = limits[family]
    # Each QP variable contributes two bounds. Equality counts are unavailable.
    return n <= cols and m + (2 * n if family == 'convex' else 0) <= rows


def _bbob():
    trials = _rows(BBOB)
    keys = {(int(r['dimension']), int(r['function']), int(r['instance']), int(r['seed'])) for r in trials}
    grid = set(product((2, 3, 5, 10, 20), range(1, 25), range(2, 7), (101, 211, 307)))
    _require(keys == grid and len(keys) == len(trials), 'Incomplete or duplicate BBOB trials')
    _require(all(int(r['budget']) == 100 * int(r['dimension']) for r in trials), 'BBOB budget changed')
    return trials, len({key[:3] for key in keys})


def scope(*, current=False):
    """Keep the archived comparison fixed. Pass current=True to screen the live CLI."""
    names = dict(lp='Netlib', mip='MIPLIB 2017', convex='Maros–Mészáros', nonconvex='QPLIB')
    result = {}
    limits = LIMITS if current else {**LIMITS, **ARCHIVED}
    for family, path in CATALOG.items():
        sizes = _models(family)
        cols, rows = limits[family]
        if current and family in ('lp', 'mip'):
            note = _t(f'MPS ≤ {cols:,} columns and {rows:,} rows. This screen skips the {MPS_NONZEROS:,} '
                      'nonzero limit, file size and parsing.',
                      f'MPS 至多 {cols:,} 列、{rows:,} 行。未检查 {MPS_NONZEROS:,} 个非零元的上限、文件大小和语法。')
        elif family in ('lp', 'mip'):
            note = _t(f'MPS ≤ {cols:,} columns and {rows:,} rows. File size, nonzeros and parsing unchecked.',
                      f'MPS 至多 {cols:,} 列、{rows:,} 行。未检查文件大小、非零项数和解析。')
        elif family == 'convex':
            note = _t(f'Unique models, ≤ {cols} variables and ≤ {rows} rows including variable bounds. '
                      'Equalities may add rows.',
                      f'按模型去重，至多 {cols} 个变量，计入变量界后至多 {rows} 行。等式展开还可能增加行数。')
        else:
            note = _t(f'≤ {cols} variables and {rows} constraints. Finite bounds and term limits unchecked.',
                      f'至多 {cols} 个变量、{rows} 条约束。未检查有限变量界和项数限制。')
        result[family] = dict(name=names[family], path=path, note=note, total=len(sizes),
                              done=sum(_fits(family, n, m, limits) for n, m in sizes))
    routes = _rows(X) + _rows(XML)
    _require(len({r['name'] for r in routes}) == len(routes), 'Duplicate CVRP instance')
    result['combinatorial'] = dict(
        name='CVRPLIB X + XML100', path=X, extra_path=XML, total=len(routes),
        done=sum(1 <= int(r['customers']) <= CUSTOMERS for r in routes),
        note=_t(f'CVRP only, 1–{CUSTOMERS} customers excluding the depot. X plus the XML100 sample.',
                f'仅检查车辆路径客户数（1–{CUSTOMERS}，不含仓库）。包含 X 全集及 XML100 样本。'))
    result['blackbox'] = dict(
        name='BBOB', path=BBOB, done=None, total=_bbob()[1],
        note=_t('Research only. Each function, dimension and instance counts once across seeds.',
                '仅研究版支持。按函数、维度和实例计题，不重复计算随机种子。'))
    return result


def _quadratics(family, screen, tracks):
    convex = family == 'convex'
    groups = ('Maros-Meszaros',) if convex else ('MINLPLib', 'CUTEst')
    rows = [r for r in tracks if r['track'] == family and r['family'] in groups]
    _require(len({r['name'] for r in rows}) == len(rows), 'Duplicate early research model')
    exact = 0
    for row in rows:
        proved = row['candidate_status'] == 'exact'
        objective, bound = Fraction(row['candidate_objective']), Fraction(row['candidate_bound'])
        _require(row['sense'] == 'min' and bound <= objective and
                 row['candidate_status'] in ('exact', 'bounded') and proved == (objective == bound),
                 'Research status disagrees with the recorded bound')
        exact += proved
    if convex:
        title = _t('Convex quadratic programming', '凸二次规划')
        headline = _t('Small QPs have exact KKT evidence.', '小型凸二次规划已有精确 KKT 证据。')
        sample = 'Maros–Mészáros'
        gap = _t('The size screen removes most models. The research sample gives no release timing or conic coverage.',
                 '多数题超出规模上限。研究样本未测发布版耗时，也未覆盖一般锥规划。')
        action = _t('Add sparse KKT solves and exact replay. Test DUALC2, DUALC5 and DUALC8 next.',
                    '实现稀疏 KKT 求解和精确复验，优先测试 DUALC2、DUALC5、DUALC8。')
    else:
        title = _t('Nonconvex optimization', '非凸优化')
        minimum = min(n for n, _ in _models(family))
        headline = _t(f'The smallest QPLIB model here has {minimum} variables.',
                      f'这组 QPLIB 题最少也有 {minimum} 个变量。')
        sample = 'MINLPLib + CUTEst'
        gap = _t('Only small polynomials have research results. QPLIB performance remains unknown.',
                 '现有研究只测了小型多项式，尚无这组 QPLIB 的性能数据。')
        action = _t('Strengthen interval bounds and spatial branching. Target the 30-variable QPLIB_1507 and QPLIB_1922.',
                    '收紧区间界并改进空间分支，先挑战 30 变量的 QPLIB_1507 和 QPLIB_1922。')
    return dict(
        id=family, title=title, status=_t('CLI limits · research sample', 'CLI 上限 · 研究样本'),
        headline=headline, gap=gap, action=action,
        metrics=[_metric('screen', f'{screen["name"]} · size screen', f'{screen["name"]} · 尺寸预筛',
                         screen['done'], screen['total']),
                 _metric('research', f'{sample} · proved optimal', f'{sample} · 证明最优', exact, len(rows))],
        sources=[_source(screen['path'], 'Catalogue', '题库目录'), _source(TRACKS, 'Research results', '研究结果')])


def _routing():
    archived = _rows(RELEASE)
    v21 = [r for r in _rows(TOURS) if r['engine'] == 'v21']
    metrics = []
    for panel, label, manifest in [('tsp', 'TSP', v21), ('cvrp', 'CVRP · XML100', _rows(XML))]:
        rows = [r for r in archived if r['panel'] == panel]
        keys = {(r['name'], r['reference']) for r in rows}
        _require(len(keys) == len(rows) == len(manifest) and
                 keys == {(r['name'], r['reference']) for r in manifest}, 'Route panel or reference changed')
        matched = proved = close = certified = 0
        for row in rows:
            ref, cost, lower, gap = (int(row[k]) for k in ('reference', 'objective', 'lower', 'gap'))
            _require(0 < ref <= cost and lower <= ref and gap == cost - lower and
                     row['claim'] == ('exact_integer_optimal' if gap == 0 else 'certified_global_gap'),
                     'Inconsistent route evidence')
            close += 100 * (cost - ref) <= ref
            matched += cost == ref
            certified += 100 * gap <= cost
            proved += gap == 0
        for en, zh, count in [('within 1% of reference', '距参考值 ≤ 1%', close),
                              ('matched reference', '与参考值相同', matched),
                              ('certified gap ≤ 1%', '证书差距 ≤ 1%', certified),
                              ('proved optimal', '证明最优', proved)]:
            metrics.append(_metric('release', f'{label} · {en}', f'{label} · {zh}', count, len(rows)))
    _require(all(r['feasible'] == '1' and int(r['lower']) <= int(r['reference']) <= int(r['cost'])
                 and r['optimal'] == ('1' if r['cost'] == r['lower'] else '0')
                 for r in v21), 'Inconsistent v21 evidence')
    metrics.append(_metric('research', 'TSP v21 · proved optimal', 'TSP v21 · 证明最优',
                           sum(r['optimal'] == '1' for r in v21), len(v21)))
    return dict(
        id='combinatorial', title=_t('Combinatorial optimization', '组合优化'),
        status=_t('Archived Rust release · v21 research', 'Rust 发布版存档 · v21 研究版'),
        headline=_t('Many routes match the reference while their proofs remain open.',
                    '多条路线已达到参考值，仍缺最优证明。'),
        metrics=metrics,
        gap=_t('Reference error uses the published cost. Certified gap uses our cost and lower bound. '
               'v21 used a different search protocol.',
               '参考误差以公开成本为分母。证书差距为成本与下界之差除以本方成本。v21 的搜索协议不同。'),
        action=_t('Port v21 subtour cuts and strengthen CVRP capacity cuts. Retest proofs under equal budgets.',
                  '移植 v21 子回路割，加强车辆容量割，在同等预算下重测最优证明数。'),
        sources=[_source(RELEASE, 'Rust release', 'Rust 发布版'), _source(TOURS, 'TSP v21', '旅行商 v21'),
                 _source(XML, 'XML100 sample', 'XML100 样本')])


def _blackbox():
    trials, problems = _bbob()
    wins = 0
    balance = {}
    for row in trials:
        cma, de = float(row['cma']), float(row['de'])
        verdict = 'win' if cma < de else 'loss' if cma > de else 'tie'
        _require(isfinite(cma) and isfinite(de) and verdict == row['cma_vs_de'], 'Invalid BBOB verdict')
        function = int(row['function'])
        balance[function] = balance.get(function, 0) + (cma < de) - (cma > de)
        wins += cma < de
    losses = ', '.join(f'F{f}' for f in sorted(balance) if balance[f] < 0)
    return dict(
        id='blackbox', title=_t('Black-box optimization', '黑盒优化'),
        status=_t('Research only · no CLI support', '仅研究版 · CLI 暂不支持'),
        headline=_t(f'BBOB covers {problems} problems and three seeds per problem.',
                    f'BBOB 覆盖 {problems} 题，每题三个随机种子。'),
        metrics=[_metric('research', 'Diagonal CMA-ES beats DE', '对角 CMA-ES 优于差分进化',
                         wins, len(trials), _t('paired trials', '次配对试验'))],
        gap=_t(f'At 100 calls per dimension, DE wins more often on {losses}. '
               'The comparison measures final values only. Commercial performance is unknown.',
               f'每维调用 100 次时，差分进化在 {losses} 上胜场更多。这里只比较最终目标值，与商业求解器的差距未知。'),
        action=_t('Expose CLI budgets and seeds. Measure calls to target against an independent optimizer.',
                  '为 CLI 增加评估预算和种子设置，对比独立优化器达到目标值所需的调用次数。'),
        sources=[_source(BBOB, 'Paired trials', '配对试验'),
                 _source('docs/rsi-validation/bbob-summary.json', 'Protocol and counts', '协议与计数')])


def measure():
    """Bilingual data for the four families without a matched commercial benchmark."""
    screens, tracks = scope(), _rows(TRACKS)
    return [_quadratics(f, screens[f], tracks) for f in ('convex', 'nonconvex')] + [_routing(), _blackbox()]
