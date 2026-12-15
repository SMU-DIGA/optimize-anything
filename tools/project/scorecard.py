"""Evaluation scorecard: what the archived public results can tell the next RSI round.

Six problem families by seven feedback dimensions. A cell is `full` when the latest research
version has the measurement for every timed public model of that family, `part` when only a
subset, an earlier method or a proxy was measured, and `none` otherwise.
"""
import csv
import gzip
import json
from pathlib import Path

DOCS = Path(__file__).resolve().parents[2] / 'docs'
OUTPUT = DOCS / 'scorecard/scorecard.json'
FAMILIES = ('lp', 'mip', 'convex', 'nonconvex', 'combinatorial', 'blackbox')
DIMENSIONS = ('panel', 'quality', 'proof', 'time', 'peers', 'unseen', 'diagnosis')
NEAR = 0.01
# Proposed milestone: both measured families complete, plus a frozen public panel with
# solution quality for each of the other four.
TARGET = 2 * len(DIMENSIONS) + 2 * 4


def load(path):
    return json.loads((DOCS / path).read_bytes())


def table(path):
    with (DOCS / path).open(newline='') as stream:
        return list(csv.DictReader(stream))


def trials(path):
    with gzip.open(DOCS / path, 'rt') as stream:
        return [json.loads(line) for line in stream]


def require(ok, message):
    if not ok:
        raise ValueError(message + '. Review tools/project/scorecard.py and both plans')


def cell(state, done=None, total=None):
    return {'state': state, 'done': done, 'total': total}


def linear():
    catalog = table('benchmarks/lp.csv')
    rows = [r for r in table('benchmarks/results.csv') if (r['family'], r['engine']) == ('lp', 'v9')]
    require(len(rows) == len(catalog) and all(r['scope'] == 'attempt' for r in rows), 'Netlib population changed')
    proved = sum(r['proved'] == '1' for r in rows)
    require(proved == sum(r['checked'] == '1' for r in rows), 'A Netlib solution lacks its proof')
    reasons = {}
    for run in trials('benchmarks/trials.jsonl.gz'):
        if (run['family'], run['engine']) == ('lp', 'v9') and run['status'] != 'optimal_candidate':
            text = run.get('reason', '')
            kind = ('time_limit' if run['status'] == 'wall_limit' else
                    'size_limit' if 'dimensions exceed' in text else 'reader' if text else None)
            require(kind and reasons.setdefault(run['name'], kind) == kind, 'A Netlib failure has no stable reason')
    failed = len(rows) - proved
    require(len(reasons) == failed, 'Netlib failures and reasons disagree')
    fast = [r for r in table('benchmarks/deadlines.csv') if (r['budget_s'], r['split']) == ('1', 'all')]
    fresh = load('benchmarks/summary.json')['families']['lp']['fresh']
    matched = load('rsi-v9/summary.json')['panels']['netlib27']['n']
    timing = {r['engine']: r for r in table('rsi-history/quality-time.csv') if r['panel'] == 'v9-netlib'}
    count = lambda kind: sum(value == kind for value in reasons.values())
    return {
        'version': 'v9', 'library': 'Netlib', 'catalog': len(catalog),
        'cells': {
            'panel': cell('full', len(rows), len(catalog)),
            'quality': cell('full', proved, len(rows)),
            'proof': cell('full', proved, len(rows)),
            # Only the end of each run is timed. A proof arrives with its solution.
            'time': cell('part', int(fast[0]['v9_proved']), len(rows)),
            'peers': cell('part', matched, len(rows)),
            'unseen': cell('full', fresh['engines']['v9']['proved'], fresh['total']),
            'diagnosis': cell('full', len(reasons), failed),
        },
        'feedback': [{'key': key, 'models': count(key)} for key in ('size_limit', 'reader', 'time_limit')],
        'peer_median_ms': {engine: float(row['solve_ms']) for engine, row in timing.items()},
    }


def integer():
    catalog = table('benchmarks/mip.csv')
    rows = [r for r in table('rsi-v12/results.csv') if r['engine'] == 'v12']
    reference = {r['name']: r for r in table('rsi-v12/reference.csv')}
    require(set(reference) == {r['name'] for r in rows}, 'MIPLIB reference rows changed')
    solved = [r for r in rows if r['feasible'] == '1']
    near = sum(float(reference[r['name']]['scaled_error']) <= NEAR for r in solved)
    optimal = sum(r['optimal'] == '1' for r in rows)
    held_out = [r for r in rows if r['split'] == 'held_out']
    matched = {r['name'] for r in table('rsi-v10/bounds.csv') if r['engine'] == 'copt'}
    require(matched <= {r['name'] for r in rows}, 'A peer model left the MIPLIB panel')
    unsolved = {r['name'] for r in rows} - {r['name'] for r in solved}
    explained = {run['name'] for run in trials('rsi-v12/trials.jsonl.gz')
                 if run['engine'] == 'v12' and run['name'] in unsolved and run['result'].get('reason')}
    bounded = sum(r['bounded'] == '1' for r in rows)
    require(bounded == len(rows), 'A MIPLIB model lost its bound')
    return {
        'version': 'v12', 'library': 'MIPLIB 2017', 'catalog': len(catalog),
        'cells': {
            'panel': cell('part', len(rows), len(catalog)),
            'quality': cell('full', near, len(rows)),
            'proof': cell('full', optimal, len(rows)),
            # The protocol records when a run returns, not when the first solution appears.
            'time': cell('part'),
            # COPT and HiGHS ran against v10 on these models. v12 has no matched run yet.
            'peers': cell('part', len(matched), len(rows)),
            'unseen': cell('full', sum(r['feasible'] == '1' for r in held_out), len(held_out)),
            'diagnosis': cell('part' if explained else 'none', len(explained), len(unsolved)),
        },
        'feedback': [
            {'key': 'no_proof', 'models': len(rows) - optimal},
            {'key': 'far_from_reference', 'models': len(solved) - near},
            {'key': 'no_solution', 'models': len(unsolved)},
            {'key': 'box_bound_only', 'models': sum(r['box_only'] == '1' for r in rows)},
        ],
        'solutions': len(solved),
        'reference_infeasible': sum(reference[name]['v38_status'] == 'inf' for name in unsolved),
    }


def exploratory():
    """Earlier single experiments on the other four families. None follows the frozen public protocol."""
    tracks = table('rsi-tracks/results.csv')
    quadratic = [r for r in tracks if (r['track'], r['family']) == ('convex', 'Maros-Meszaros')]
    polynomial = [r for r in tracks if r['track'] == 'nonconvex' and r['family'] in ('MINLPLib', 'CUTEst')]
    screen = load('benchmarks/summary.json')['families']
    for key in ('convex', 'nonconvex'):
        require(not any(group['attempted'] for group in screen[key].values()), f'{key} models were timed')
    scheduling = {int(r['n']) for r in table('rsi-validation/schedule-summary.csv')}
    blackbox = load('rsi-validation/bbob-summary.json')
    require(len(scheduling) == 1, 'Scheduling panel changed')
    half, empty = cell('part'), cell('none')
    sizes = {key: sum(group['total'] for group in screen[key].values()) for key in ('convex', 'nonconvex')}
    return {
        'convex': {'library': 'Maros–Mészáros', 'catalog': sizes['convex'], 'measured': len(quadratic),
                   'cells': dict(panel=cell('part', len(quadratic), sizes['convex']), quality=half, proof=half,
                                 time=empty, peers=empty, unseen=empty, diagnosis=empty)},
        'nonconvex': {'library': 'QPLIB', 'catalog': sizes['nonconvex'], 'measured': len(polynomial),
                      'cells': dict(panel=cell('none', 0, sizes['nonconvex']), quality=half, proof=half,
                                    time=empty, peers=empty, unseen=empty, diagnosis=empty)},
        # Heuristics were compared at equal construction counts on held-back PSPLIB instances.
        'combinatorial': {'library': 'PSPLIB J30', 'measured': scheduling.pop(),
                          'cells': dict(panel=half, quality=half, proof=half, time=half, peers=empty,
                                        unseen=half, diagnosis=empty)},
        # Black-box search carries no optimality proof, so that cell does not apply.
        'blackbox': {'library': 'COCO BBOB', 'measured': sum(row['problems'] for row in blackbox['dimensions']),
                     'cells': dict(panel=half, quality=half, proof=cell('n/a'), time=empty, peers=empty,
                                   unseen=half, diagnosis=empty)},
    }


def measure():
    families = {'lp': linear(), 'mip': integer(), **exploratory()}
    states = [c['state'] for key in FAMILIES for c in (families[key]['cells'][d] for d in DIMENSIONS)]
    totals = {state: states.count(state) for state in ('full', 'part', 'none', 'n/a')}
    applicable = len(states) - totals['n/a']
    require(totals['full'] < TARGET <= applicable, 'The scorecard reached its target')
    return {'families': families, 'full': totals['full'], 'part': totals['part'], 'none': totals['none'],
            'applicable': applicable, 'target': TARGET}


def document():
    """Machine-readable copy for the next round's proposer. It names counts, never single answers."""
    data = measure()
    return json.dumps({
        'purpose': 'Feedback for the next RSI round, rebuilt from archived public results by tools/project_page.py.',
        'states': {'full': 'latest research version, every timed public model of the family',
                   'part': 'a subset, an earlier method or a proxy', 'none': 'not measured',
                   'n/a': 'does not apply'},
        'dimensions': list(DIMENSIONS), **data}, indent=2, ensure_ascii=False) + '\n'


def render(lang, plan):
    def t(en, zh):
        return en if lang == 'en' else zh

    data = measure()
    families = data['families']
    lp, mip = families['lp'], families['mip']
    names = {
        'lp': t('Linear programming', '线性规划'), 'mip': t('Mixed-integer programming', '混合整数规划'),
        'convex': t('Convex optimization', '凸优化'), 'nonconvex': t('Nonconvex optimization', '非凸优化'),
        'combinatorial': t('Combinatorial optimization', '组合优化'), 'blackbox': t('Black-box optimization', '黑盒优化'),
    }
    scope = {
        'lp': t(f'{lp["version"]} · all {lp["catalog"]} Netlib models', f'{lp["version"]} · 全部 {lp["catalog"]} 道 Netlib 题'),
        'mip': t(f'{mip["version"]} · {mip["cells"]["panel"]["done"]} of {mip["catalog"]} MIPLIB models',
                 f'{mip["version"]} · {mip["catalog"]} 道 MIPLIB 题中的 {mip["cells"]["panel"]["done"]} 道'),
        'convex': t(f'Early test on {families["convex"]["measured"]} of {families["convex"]["catalog"]} Maros–Mészáros models',
                    f'早期测过 {families["convex"]["catalog"]} 道 Maros–Mészáros 题中的 {families["convex"]["measured"]} 道'),
        'nonconvex': t(f'All {families["nonconvex"]["catalog"]} QPLIB models exceed the size limit. Early test on {families["nonconvex"]["measured"]} small polynomial models',
                       f'{families["nonconvex"]["catalog"]} 道 QPLIB 题全部超出规模上限，早期测过 {families["nonconvex"]["measured"]} 道小型多项式题'),
        'combinatorial': t(f'Early heuristics on {families["combinatorial"]["measured"]} PSPLIB scheduling models',
                           f'早期启发式实验，{families["combinatorial"]["measured"]} 道 PSPLIB 调度题'),
        'blackbox': t(f'Early comparison on {families["blackbox"]["measured"]} COCO BBOB problems',
                      f'早期对照实验，{families["blackbox"]["measured"]} 道 COCO BBOB 题'),
    }
    columns = [
        ('panel', t('Public test set', '公开题库'), t('timed / in library', '已测 / 题库')),
        ('quality', t('Solution quality', '解的质量'), t('within 1% of best known', '距已知最优 1% 以内')),
        ('proof', t('Bounds and proofs', '界与证明'), t('proved optimal', '证明最优')),
        ('time', t('Time to target', '达标时间'), t('first solution, 1% gap, proof', '首个解、1% 差距、证明')),
        ('peers', t('Peer solvers', '同场对照'), t('also run by COPT and HiGHS', 'COPT、HiGHS 同场')),
        ('unseen', t('Unseen models', '未见过的题'), t('solved among held-out models', '留出题中解出')),
        ('diagnosis', t('Failure reasons', '失败原因'), t('failures with a recorded reason', '有记录原因的失败')),
    ]
    words = {'full': t('complete', '完整'), 'part': t('partial', '部分'), 'none': t('not measured', '未测'),
             'n/a': t('does not apply', '不适用')}
    notes = {('lp', 'time'): t('end of run only', '仅结束时间'), ('mip', 'time'): t('end of run only', '仅结束时间')}

    def figure(key, dimension):
        entry = families[key]['cells'][dimension]
        state = entry['state']
        text = notes.get((key, dimension)) or (f'{entry["done"]} / {entry["total"]}' if entry['total'] else
                                               words[state] if state != 'full' else '')
        label = f'{names[key]} · {dict((k, title) for k, title, _ in columns)[dimension]} · {words[state]}'
        return (f'<td class="oa-{state.replace("/", "")}" aria-label="{label}">'
                f'<i aria-hidden="true"></i><span>{text}</span></td>')

    head = ''.join(f'<th scope="col">{title}<small>{caption}</small></th>' for _, title, caption in columns)
    body = ''.join(f'<tr><th scope="row">{names[key]}<small>{scope[key]}</small></th>'
                   + ''.join(figure(key, dimension) for dimension, _, _ in columns) + '</tr>' for key in FAMILIES)

    labels = {
        'size_limit': t('exceed the reader’s size limit', '超出读入规模上限'),
        'reader': t('use MPS records the reader rejects', '含读取器不支持的 MPS 记录'),
        'time_limit': t('run out of the 10 s limit', '10 秒内没有算完'),
        'no_proof': t('have no optimality proof', '没有最优性证明'),
        'far_from_reference': t('have a solution more than 1% from the reference', '解距参考值超过 1%'),
        'no_solution': t(f'have no verified solution. MIPLIB lists {mip["reference_infeasible"]} of them as infeasible',
                         f'没有可核验的解，其中 {mip["reference_infeasible"]} 题官方标为不可行'),
        'box_bound_only': t('have a bound no better than the variable ranges', '下界不比变量取值范围更强'),
    }

    def findings(key, title):
        family = families[key]
        total = family['cells']['quality']['total']
        rows = ''.join(f'''<div class="oa-finding"><b>{item["models"]}</b><span><i style="width:{100*item["models"]/total:.1f}%"></i></span>
            <em>{labels[item["key"]]}</em></div>''' for item in family['feedback'] if item['models'])
        return f'<div><h3>{title}</h3>{rows}</div>'

    lists = (findings('lp', t(f'Linear programs · {lp["version"]} on {lp["catalog"]} models',
                              f'线性规划 · {lp["version"]}，{lp["catalog"]} 道题'))
             + findings('mip', t(f'Mixed-integer programs · {mip["version"]} on {mip["cells"]["quality"]["total"]} models',
                                 f'混合整数规划 · {mip["version"]}，{mip["cells"]["quality"]["total"]} 道题')))
    archive = '../scorecard/scorecard.json'
    return f'''<section id="scorecard" aria-labelledby="scorecard-title">
      <span class="oa-index">{t('02 / Evaluation', '02 / 评测')}</span>
      <h2 id="scorecard-title">{t('How complete is the feedback RSI gets?', 'RSI 得到的反馈有多全面？')}</h2>
      <p>{t(f'RSI improves only what its evaluation measures. Each round so far scored one kind of problem on one or two numbers. '
            f'We are widening the evaluation to six problem families and seven dimensions. Of {data["applicable"]} cells, '
            f'<strong>{data["full"]} are complete</strong> for the latest version and {data["part"]} are partial.',
            f'RSI 只会朝评测量得出来的方向改进。此前每一轮只测一类题，只看一两个指标。我们要把评测扩展到六类问题、七个维度。'
            f'{data["applicable"]} 格中，最新版本只有 <strong>{data["full"]} 格数据完整</strong>，{data["part"]} 格只有部分数据。')}</p>
      <div class="oa-grid-scroll">
        <table class="oa-scorecard">
          <caption>{t('Latest research version on public test sets, by feedback dimension', '最新实验版本在公开题库上的评测覆盖')}</caption>
          <thead><tr><td></td>{head}</tr></thead>
          <tbody>{body}</tbody>
        </table>
      </div>
      <p class="oa-key"><span class="oa-full"><i></i>{t('Complete: every timed public model, latest version', '完整：最新版本测了该类全部计时公开题')}</span>
        <span class="oa-part"><i></i>{t('Partial: a subset, an earlier method or a proxy', '部分：只测了一部分，或用的是早期方法、替代指标')}</span>
        <span class="oa-none"><i></i>{t('Not measured', '未测')}</span></p>
      <div class="oa-feedback">
        <div class="oa-feedback-intro">
          <h3>{t('What the evaluation tells the next round', '评测给下一轮的反馈')}</h3>
          <p>{t('Counting failures by cause shows where a change would help most. A model can appear under more than one cause.',
                '按原因统计失败题数，就能看出改哪里收益最大。同一道题可能计入多个原因。')}</p>
          <a href="{archive}">{t('Scorecard data', '记分卡数据')} ↓</a>
          <a href="{plan}{t('#evaluation-scorecard', '#评测记分卡')}">{t('How each cell is defined', '每一格的定义')} ↗</a>
        </div>
        {lists}
      </div>
    </section>'''
