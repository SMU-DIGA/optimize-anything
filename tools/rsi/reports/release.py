"""Publish the optional MPS runs separately from the full research panels."""
import csv
from hashlib import sha256
from html import escape
import json
from pathlib import Path

from . import ledger, server

DIRECTORY = Path(__file__).resolve().parents[3] / 'docs/rsi-v31'
COMMON = ('summary.json', 'results.csv', 'protocol.json')
ASSETS = {'v31': COMMON, 'v34': COMMON, 'v38': COMMON + ('expanded.csv',), 'v39': COMMON,
          'v40': ('transfer.json', 'transfer.csv', 'transfer-protocol.json', 'strength.json',
                  'regression.json', 'regression.csv', 'ablation.json', 'ablation.csv'),
          'v41': ('transfer.json', 'transfer.csv', 'transfer-protocol.json',
                  'regression.json', 'regression.csv', 'ablation.json', 'ablation.csv'),
          'v42': ('transfer.json', 'transfer.csv', 'transfer-protocol.json', 'public.json', 'public.csv',
                  'ablation.json', 'ablation.csv', 'starts.json', 'starts.csv', 'cli.json', 'cli.csv'),
          'v43': ('external.json', 'external.csv', 'external-protocol.json'),
          'v53': ('external.json', 'external.csv', 'external-protocol.json', 'rounds.json', 'pricing.json', 'package.json'),
          'v54': ('external.json','external.csv','external-protocol.json','ablation.json','ablation.csv','core.mps'),
          'v55': ('external.json','external.csv','external-protocol.json','ablation.json','ablation.csv',
                  'ablation-counts.csv','batch.mps','reserve.csv','stress.csv'),
          'v56': ('cover.mps',), 'v57': ('ring.mps', 'summary.json', 'transfer.json')}
SUPPORT = DIRECTORY.with_name('rsi-v40')


def _transfer(version, baseline):
    """Keep each synthetic panel distinct from the MIPLIB comparisons."""
    source = DIRECTORY.with_name('rsi-' + version)
    data = json.loads((source / 'transfer.json').read_text())
    protocol = json.loads((source / 'transfer-protocol.json').read_text())
    for name in ('transfer.csv', 'transfer-protocol.json'):
        if sha256((source / name).read_bytes()).hexdigest() != data['sha256'][name]:
            raise ValueError(f'Stale {version} transfer summary for ' + name)
    n = data['models']
    if (data['version'] != version or protocol['version'] != version or n != 20
            or len(protocol['models']) != n or data['trials'] != n * 6
            or protocol['engines'] != [baseline, version, 'highs']
            or (protocol['repeats'], protocol['wall_seconds']) != (2, 10)):
        raise ValueError(f'Review the {version} synthetic comparison panel')
    for engine in protocol['engines']:
        r = data[engine]
        if (any(type(r[k]) is not int or not 0 <= r[k] <= n
                for k in ('point', 'bounded', 'optimal', 'tight'))
                or r['tight'] > min(r['point'], r['bounded']) or r['optimal'] > r['point']):
            raise ValueError(f'Inconsistent {version} comparison counts for ' + engine)
    return data


def support():
    return _transfer('v40', 'v39')


def recourse():
    data = _transfer('v41', 'v40')
    # The narrative below discusses the specific outcome on this frozen panel.
    n = data['models']
    if (data['accepted'] is not False or data['v40_cost']['tie'] != n
            or data['v40_bound']['tie'] != n or data['shared_vs_highs']['shared'] != n
            or data['highs_cost']['tie'] != n-1 or data['highs_cost']['loss'] != 1
            or data['highs_delta']['worst_model'] != 'backbone-4'
            or any(sum(data[e+'_cost'].values()) != n for e in ('v40', 'highs'))):
        raise ValueError('Review the v41 decision and cost comparisons')
    return data


def cover():
    data = _transfer('v42', 'v41')
    n = data['models']
    if (not data['accepted'] or data['v41_cost']['tie'] != n
            or data['v41_bound']['loss'] or data['shared_gaps'] != n
            or data['highs_delta']['worst_model'] != 'relief-4'
            or set(data['by_group']) != {'charging', 'filtration', 'leases', 'relief'}):
        raise ValueError('Review the v42 results and interpretation')
    return data


def tree():
    """The OR-Library trial has published optima and its own promotion rule."""
    source = DIRECTORY.with_name('rsi-v43')
    data = json.loads((source / 'external.json').read_text())
    protocol = json.loads((source / 'external-protocol.json').read_text())
    for name in ('external.csv', 'external-protocol.json', 'external-trials.jsonl.gz'):
        if sha256((source / name).read_bytes()).hexdigest() != data['sha256'][name]:
            raise ValueError('Stale v43 external summary for ' + name)
    n = data['models']
    if (data['version'] != 'v43' or protocol['version'] != 'v43'
            or n != 16 or len(protocol['models']) != n or data['trials'] != n * 6
            or protocol['engines'] != ['v42', 'v43', 'highs']
            or protocol['cli_options'] != {'v42': [], 'v43': ['--tree']}
            or (protocol['repeats'], protocol['wall_seconds'], protocol['threads']) != (2, 10, 1)
            or set(data['by_group']) != {'cap', 'gap', 'mknap'}
            or not 0 <= data['multi_level_trials'] <= data['tree_trials'] <= n * 2):
        raise ValueError('Review the v43 OR-Library comparison panel')
    for engine in protocol['engines']:
        r = data[engine]
        if (r['matches_reference'] != n or not 0 <= r['optimal'] <= r['tight'] <= n
                or min(r['point'], r['bounded']) != n):
            raise ValueError('Review the v43 OR-Library results for ' + engine)
    gaps = data['median_gap_pct']
    if (data['accepted'] is not True or data['conflicts'] or any(data['lost'].values())
            or data['v42_cost']['tie'] != n or data['shared_gaps'] != n
            or data['v42_bound']['win'] <= data['v42_bound']['loss']
            or len(data['improved_groups']) < 2 or gaps['v43'] >= gaps['v42']):
        raise ValueError('Review the v43 CLI default and comparison results')
    return data


def adaptive():
    """Independent transfer panel. Keep the predeclared decision and its limitations visible."""
    source = DIRECTORY.with_name('rsi-v53')
    data = json.loads((source / 'external.json').read_text())
    protocol = json.loads((source / 'external-protocol.json').read_text())
    for name in ('external.csv', 'external-protocol.json', 'external-trials.jsonl.gz'):
        if sha256((source / name).read_bytes()).hexdigest() != data['sha256'][name]:
            raise ValueError('Stale v53 external summary for ' + name)
    n = data['models']
    if (data['version'] != 'v53' or protocol['version'] != 'v53'
            or n != 25 or len(protocol['models']) != n or data['trials'] != n * 6
            or protocol['engines'] != ['v43', 'v53', 'highs']
            or protocol['cli_options'] != {'v43': [], 'v53': ['--adaptive']}
            or (protocol['repeats'], protocol['wall_seconds'], protocol['threads']) != (2, 10, 1)
            or set(data['by_group']) != {'cap', 'gap', 'mknap', 'scp'}):
        raise ValueError('Review the v53 OR-Library comparison panel')
    for engine in protocol['engines']:
        row = data[engine]
        if (row['point'] != n or row['bounded'] != n or row['optimum_references'] != 19
                or not 0 <= row['optimal'] <= row['tight'] <= n):
            raise ValueError('Review the v53 coverage for ' + engine)
    if (data['accepted'] is not False or data['conflicts'] or data['regressed']
            or any(data['lost'].values()) or data['shared_gaps'] != n
            or data['v43_cost']['tie'] != n or data['v43_bound']['win'] != 2
            or data['baseline_open_groups'] != ['mknap'] or data['improved_groups'] != ['mknap']
            or data['v43']['optimal'] != data['v53']['optimal']
            or data['mean_gap_pct']['v53'] >= data['mean_gap_pct']['v43']):
        raise ValueError('Review the v53 decision and comparison results')
    return data


def binary_core():
    """Preregistered v54 comparison in one packing family."""
    folder = DIRECTORY.with_name('rsi-v54')
    data = json.loads((folder/'external.json').read_bytes())
    protocol = json.loads((folder/'external-protocol.json').read_bytes())
    for name, expected in data['sha256'].items():
        if sha256((folder/name).read_bytes()).hexdigest() != expected:
            raise ValueError('Stale v54 result for '+name)
    n = data['models']
    engines = ['v53','v54','highs']
    if (n != 12 or data['version'] != 'v54' or data['trials'] != 6*n or
            protocol['engines'] != engines or len(protocol['models']) != n or
            protocol['cli_options'] != {'v53':['--adaptive'],'v54':['--adaptive']} or
            (protocol['repeats'],protocol['wall_seconds'],protocol['threads']) != (2,10,1)
            or data['baseline_open_groups'] != ['m10','m5'] or data['accepted'] is not True
            or data['conflicts'] or any(data['lost'].values()) or data['regressed']
            or data['shared_gaps'] != n or data['improved_by_group'] != {'m5':6,'m10':6}
            or data['v54']['mean_gap_pct'] >= data['v53']['mean_gap_pct']
            or data['by_group']['m10']['v54']['optimal'] != 0):
        raise ValueError('Review the v54 selection, outcomes and decision')
    for key in engines:
        trial = data[key]
        if (trial['point'] != n or trial['bounded'] != n or trial['optimum_references']
                or not 0 <= trial['optimal'] <= trial['tight'] <= n):
            raise ValueError('Review the binary packing evidence for '+key)
    return data


def batch_core():
    """Keep the frozen 100-variable comparison separate from the follow-up tests."""
    folder = DIRECTORY.with_name('rsi-v55')
    data = json.loads((folder/'external.json').read_bytes())
    protocol = json.loads((folder/'external-protocol.json').read_bytes())
    for name, expected in data['sha256'].items():
        if sha256((folder/name).read_bytes()).hexdigest() != expected:
            raise ValueError('Stale v55 result for '+name)
    engines = ['v54','v55','highs']
    n = data['models']
    if (n != 12 or data['trials'] != 6*n or data['version'] != 'v55'
            or protocol['engines'] != engines or len(protocol['models']) != n
            or protocol['cli_options'] != {e:['--adaptive'] for e in engines[:2]}
            or (protocol['repeats'],protocol['wall_seconds'],protocol['threads']) != (2,10,1)
            or data['accepted'] is not True or data['conflicts'] or any(data['lost'].values())
            or data['regressed'] or data['shared_gaps'] != n or data['v54_cost']['tie'] != n
            or data['improved_by_group'] != {'t25':4,'t50':4,'t75':4}
            or [data[k]['optimal'] for k in engines] != [0,12,1]
            or any(data[k]['bounded'] != n or data[k]['point'] != n for k in engines)
            or data['v55']['mean_gap_pct'] != 0):
        raise ValueError('Review the v55 protocol, trial results and decision')
    return data


def miplib(previous='v55', current='v56', tier='quick'):
    return _paired_track('milp', 'miplib2017', 240, previous, current, tier)


def _paired_track(key, suite, n, previous, current, tier):
    """Compare default CLIs on the frozen track and use the newer paired HiGHS run."""
    folder = DIRECTORY.parent / 'benchmarks/final'
    protocol = json.loads((folder / 'protocol.json').read_bytes())
    track, limits = protocol['tracks'][key], protocol['mps']
    quick = limits['tiers']['quick']
    wall = limits['tiers'][tier]
    if (track['models'] != n or track['suites'] != {suite: n}
            or limits['engines'] != ['oa', 'highs']
            or (limits['repeats'], quick, limits['threads'], limits['tiers']['standard']) != (2, 10, 1, 30)):
        raise ValueError('Review the track and limits for ' + suite)
    fields = ('feasible', 'bounded', 'within_1pct', 'optimal', 'infeasible', 'unresolved')
    paired = dict(version=current, models=n, review_required=False)
    stem = 'netlib' if key == 'lp' else 'miplib'
    for version in (previous, current):
        data = json.loads((folder / f'{stem}-{version}.json').read_bytes())
        meta, results = data['meta'], data['results']
        if (data['protocol'] != protocol['version'] or meta['track'] != key
                or meta['population_sha256'] != track['population_sha256'] or meta['cli_flags'] != []
                or any(meta[k] != limits[k] for k in ('repeats', 'threads', 'highs', 'queues'))
                or meta['wall_seconds'] != wall or (tier == 'standard') != (meta.get('tier') == 'standard')
                or data['models'] != n or data['trials'] != 2 * n * limits['repeats']
                or set(results) != set(limits['engines']) or data['suites'] != {suite: results}
                or type(data['review_required']) is not bool):
            raise ValueError(f'Incomplete or mismatched {suite} report for {version}')
        for engine, r in results.items():
            if (r['models'] != n or sum(r['trial_status'].values()) != n * limits['repeats']
                    or any(type(r[k]) is not int or not 0 <= r[k] <= n for k in fields)
                    or max(r['optimal'], r['within_1pct']) > min(r['feasible'], r['bounded'])
                    or r['infeasible'] + r['feasible'] > n
                    or r['unresolved'] + r['optimal'] + r['infeasible'] != n):
                raise ValueError(f'Inconsistent {suite} counts for {version} {engine}')
        paired['review_required'] |= data['review_required']
        paired[version] = results['oa']
        if version == current:
            paired['highs'] = results['highs']
    return paired


def netlib59():
    return _netlib('v57', 'v59')


def netlib():
    return _netlib('v59', 'v60')


def _netlib(baseline, candidate):
    """Compare verified optima model by model on the same standard-tier LP track."""
    folder = DIRECTORY.parent / 'benchmarks/final'
    previous, current = baseline + '-30s', candidate + '-30s'
    data = _paired_track('lp', 'netlib', 98, previous, current, 'standard')
    with (folder / 'linear.csv').open(newline='') as stream:
        roster = [(r['name'], r['sha256']) for r in csv.DictReader(stream) if r['family'] == 'lp']
    if data['review_required'] or len(roster) != data['models']:
        raise ValueError('Review the Netlib track before publishing')
    proofs = {}
    for version in (previous, current):
        with (folder / f'netlib-{version}.csv').open(newline='') as stream:
            rows = list(csv.DictReader(stream))
        proofs[version] = {r['name'] for r in rows if r['oa_optimal'] == 'True'}
        if ([(r['name'], r['sha256']) for r in rows] != roster
                or any(sum(r['oa_' + metric] == 'True' for r in rows) != data[version][metric]
                       for metric in ('feasible', 'bounded', 'within_1pct', 'optimal', 'infeasible'))):
            raise ValueError('Netlib results disagree with the summary for ' + version)
        wide = sorted(r['name'] for r in rows if r['oa_gap'] and r['oa_within_1pct'] == 'False')
        if version == 'v59-30s' and (
                min(data[version]['feasible'], data[version]['bounded']) != data['models']
                or data[version]['within_1pct'] != data['models'] - len(wide)
                or wide != ['qap12', 'qap15']
                or any(r['oa_gap'] != '1' for r in rows if r['name'] in wide)):
            raise ValueError('Review the v59 gap description against the Netlib results')
    old, new = proofs[previous], proofs[current]
    return dict({baseline: data[previous], candidate: data[current]},
                version=candidate, baseline=baseline, models=data['models'], wall_seconds=30,
                highs=data['highs'], gap_over_1pct=wide,
                gained_optima=sorted(new - old), lost_optima=sorted(old - new))


def miplib_status(t, data):
    return t('Review required · Results provisional', '必须复核 · 暂定结果') if data['review_required'] else t(
        'Full MILP track', '混合整数规划全量终评')


def _miplib_row(t, report, previous, current, title, tier='quick'):
    data = miplib(previous, current, tier)
    detail = miplib_status(t, data) + ' · ' + t(
        f'{data[current]["bounded"]} finite bounds and {data[current]["optimal"]} verified optima',
        f'{data[current]["bounded"]} 题有有限下界，{data[current]["optimal"]} 题证明最优')
    return _mps_row(t, report, previous, current, title, data, 'feasible', detail)


def _mps_row(t, report, previous, current, title, data, metric, detail):
    n = data['models']
    baseline = previous.split('-')[0]
    label = current.split('-')[0]
    version = label[1:]
    old, new, peer = (data[k][metric] for k in (previous, current, 'highs'))
    if metric == 'optimal':
        heading = t('Netlib LP · Optimal in both runs', 'Netlib 线性规划 · 两次均最优')
        reference = t('Numerical optima', '数值最优')
    else:
        heading = t('MIPLIB 2017 · Feasible in both runs', 'MIPLIB 2017 · 两次均有可行解')
        reference = t('Numerical solutions', '数值可行解')
    loss = ' class="oa-loss"' if new < old else ''
    return f'''<div class="oa-row oa-proof oa-labels">
        <h3>{heading}
        <small class="oa-compact-note">{baseline} → {label} · {t('Change', '增量')} · HiGHS</small></h3>
        <span>{baseline} → {label}</span><span>{t('Change', '增量')}</span><span>HiGHS</span></div>
      <a class="oa-row oa-proof" data-round="{version}" href="{report}#round-{version}">
        <span class="oa-version">{label}</span><span><b>{title}</b>
        <small>{detail}</small></span>
        <span class="oa-bar">{old} → {new} / {n}
          <span aria-hidden="true"><i style="width:{100*new/n:.3f}%"></i></span></span>
        <strong{loss}>{new-old:+}</strong>
        <span class="oa-cost">{peer} / {n}<small>{reference}</small></span>
        <span aria-hidden="true">↗</span></a>'''


def _server_row(t, report):
    """v61 against v57 on the shared server, three repeats, a v57 copy as noise floor."""
    data = server.acceptance()
    n, counts = data['models'], data['counts']
    old, new, peer = (counts[k]['feasible'] for k in ('baseline', 'candidate', 'highs'))
    return f'''<div class="oa-row oa-proof oa-labels">
        <h3>{t('MIPLIB 2017 · Feasible in all three runs', 'MIPLIB 2017 · 三次均有可行解')}
        <small class="oa-compact-note">v57 → v61 · {t('Change', '增量')} · HiGHS</small></h3>
        <span>v57 → v61</span><span>{t('Change', '增量')}</span><span>HiGHS</span></div>
      <a class="oa-row oa-proof" data-round="61" href="{report}#round-61">
        <span class="oa-version">v61</span><span><b>{t('Integer packing and sparse MILP', '整数装箱与稀疏混合整数规划')}</b>
        <small>{t(f'Passed · Full track · 3 × {data["wall_seconds"]} s · {counts["candidate"]["bounded"]} finite bounds and {counts["candidate"]["optimal"]} verified optima',
                  f'达标 · 全量终评 · 三次各 {data["wall_seconds"]} 秒 · {counts["candidate"]["bounded"]} 题有有限下界，{counts["candidate"]["optimal"]} 题证明最优')}</small></span>
        <span class="oa-bar">{old} → {new} / {n}
          <span aria-hidden="true"><i style="width:{100*new/n:.3f}%"></i></span></span>
        <strong>{new-old:+}</strong>
        <span class="oa-cost">{peer} / {n}<small>{t('Numerical solutions', '数值可行解')}</small></span>
        <span aria-hidden="true">↗</span></a>'''


def _server_evidence(t):
    data = server.acceptance()
    n, counts, change = data['models'], data['counts'], data['comparison']
    order = data['objectives_vs_highs']
    base = data['objectives_vs_baseline']
    if set(base) != {'candidate', 'candidate_only', 'tie', 'neither'}:
        raise ValueError('v61 has a worse plan than v57 on some model. Reword the summary.')
    names = ', '.join(f'<code>{name}</code>' for name in change['optimal']['gained'])
    readme = t('README.md', 'README.zh-CN.md')
    return f'''<h3 id="round-61">v61 · {t('Packing and repeated capacities', '装箱与重复容量约束')}</h3>
      <p><strong>{t('Passed', '达标')} · MIPLIB 2017</strong> · {t(
          f'v61 and v57 ran all {n} models on a shared server with a second copy of v57 and HiGHS 1.10.0 on the same core. Each had three single-threaded cold starts of {data["wall_seconds"]} seconds per model. All three must qualify. The target was more feasible solutions and more finite bounds than v57 beyond the disagreement of the two v57 copies, which was zero.',
          f'v61 与 v57 在共用服务器上跑完 {n} 题，同一个核上还有另一份 v57 和 HiGHS 1.10.0 同场运行。各方每题单线程冷启动三次，每次 {data["wall_seconds"]} 秒，三次都成立才计入。目标是可行解数和有限下界数都比 v57 多，且超过两份 v57 之间的差异，这个差异为零。')}</p>
      <div class="table-wrap" id="v61-comparison">{ledger.table(t, data, (('baseline', 'v57'), ('candidate', 'v61'), ('highs', 'HiGHS'), ('baseline_twin', t('v57 copy', 'v57 副本'))))}</div>
      <p>{t(f'v61 lost no claim of v57. New proofs of optimality cover {names}. Its plans cost less on {base["candidate"]} models, tie on {base["tie"]} and are the only ones on {base["candidate_only"]}. Against HiGHS, plans cost less on {order["candidate"]} models and more on {order["highs"]}, with {order["tie"]} ties. HiGHS alone has a plan on {order["highs_only"]} and OA alone on {order["candidate_only"]}. The {abs(100*data["time"]["candidate_vs_baseline"]):.1f}% shorter mean time is below the 15% needed for a speed claim.',
            f'v57 的结论 v61 一项未失。新增的最优证明为 {names}。与 v57 相比，{base["candidate"]} 题成本更低，{base["tie"]} 题持平，{base["candidate_only"]} 题只有 v61 有方案。与 HiGHS 相比，{order["candidate"]} 题成本更低，{order["highs"]} 题更高，{order["tie"]} 题持平。只有 HiGHS 有方案的 {order["highs_only"]} 题，只有 OA 有的 {order["candidate_only"]} 题。平均耗时少 {abs(100*data["time"]["candidate_vs_baseline"]):.1f}%，不到 15% 的门槛，不作快慢结论。')}</p>
      <p>{t('v61 supports larger sparse matrices and builds candidates from binary implications, time differences and repeated blocks. A new packing bound checks the price of every legal load on the original model. The gains also include the randomized rounding of v58. v61 was developed on this public track.',
            'v61 支持更大的稀疏矩阵，利用二元变量间的蕴含关系、时间差与重复区块构造方案。新的装箱下界证明会逐项核对原模型中每种合法装法的总价。增量也包含 v58 的随机舍入。v61 就是在这份公开题单上开发的。')}</p>
      <p>{ledger.origins(t)}</p>
      <p>{ledger.long_status(t)}</p>
      <p><a href="benchmarks/server/results/{server.ACCEPTANCE}/results.csv">{t('Per model', '逐题结果')} CSV ↓</a> ·
         <a href="benchmarks/server/results/{server.ACCEPTANCE}/summary.json">{t('Summary', '汇总')} JSON ↓</a> ·
         <a href="{server.SOURCE}{readme}">{t('Server protocol', '服务器评测协议')} ↗</a> ·
         <a href="https://github.com/SMU-DIGA/optimize-anything/blob/main/docs/rsi-v61/{readme}">{t('Method and reproduction', '算法与复现')} ↗</a></p>'''


def _mps_table(t, previous, current, data, seconds=10, suite='MIPLIB 2017'):
    n = data['models']
    rows = []
    for key, label in (
            ('feasible', t('Feasible solution', '找到可行解')),
            ('bounded', t('Finite lower bound', '得到有限下界')),
            ('within_1pct', t('Gap ≤ 1%', '上下界差距 ≤ 1%')),
            ('optimal', t('Optimal', '最优')),
            ('infeasible', t('Infeasible', '不可行')),
            ('unresolved', t('Unresolved', '未判定'))):
        cells = ''.join(f'<td>{data[engine][key]}/{n}</td>' for engine in (previous, current, 'highs'))
        rows.append(f'<tr><th scope="row">{label}</th>{cells}</tr>')
    return f'''<div class="table-wrap"><table id="{current.split("-")[0]}-comparison">
        <thead><tr><th scope="col">{suite} · 2 × {seconds} {t('s', '秒')}</th>
        <th scope="col">{previous.split("-")[0]}</th><th scope="col">{current.split("-")[0]}</th><th scope="col">HiGHS</th></tr></thead>
        <tbody>{''.join(rows)}</tbody>
      </table></div>'''


def _miplib_evidence(t):
    data = miplib()
    n = data['models']
    source = 'https://github.com/SMU-DIGA/optimize-anything/blob/main/'
    return f'''<h3 id="round-56">v56 · {t('Larger sparse models and exact cover', '大型稀疏模型与精确覆盖')}</h3>
      <p><strong>{miplib_status(t, data)} · MIPLIB 2017</strong> · {t(
          f'Both default CLIs ran all {n} models. The HiGHS results come from the v56 comparison. Each solver had two single-threaded cold starts per model, with 10 seconds per run. OA certificates underwent separate exact replay. HiGHS reports numerical results.',
          f'两版 CLI 均用默认参数跑完 {n} 题，HiGHS 取自与 v56 同轮的对照。每个求解器每题单线程冷启动两次，每次限时 10 秒。OA 在计时结束后独立精确复验证书。HiGHS 按数值容差报告。')}</p>
      {_mps_table(t, 'v55', 'v56', data)}
      <p>{t('The first five rows require two qualifying runs. The gap uses the worse objective U and the weaker lower bound L. It equals <code>max(0, U − L) / max(1, |U|)</code>. A model remains unresolved unless both runs agree on optimality or infeasibility. Timeouts, failures and unsupported inputs stay in the denominator.',
            '前五项均要求两次达标。取两次中较差的目标值 U 和较弱的下界 L，按 <code>max(0, U − L) / max(1, |U|)</code> 计算差距。两次未能一致判定最优或不可行的题都计入未判定。超时、失败和不支持的输入都保留在分母中。')}</p>
      <p>{t('On large models v56 uses continuous LP prices to propose a direction, then selects a scale with exact rational arithmetic to tighten the lower bound. For binary exact cover, it branches on an uncovered row and uses reduced costs to exclude expensive completions. Lean covers the exact-cover algorithm. Equivalence of the production code remains open.',
            '对大型模型，v56 用连续松弛的价格确定方向，再以有理数精确选择缩放比例，尝试收紧下界。对二元精确覆盖问题，算法选一条未覆盖的约束分支，用约化成本排除代价过高的补全方案。Lean 证明了精确覆盖算法，生产代码的等价性仍待证明。')}</p>
      <p><a href="benchmarks/final/miplib-v55.json">v55 JSON ↓</a> ·
         <a href="benchmarks/final/miplib-v56.json">v56 JSON ↓</a> ·
         <a href="benchmarks/final/miplib-v56-package.json">{t('Packaged v56 rerun', 'v56 打包后复测')} JSON ↓</a> ·
         <a href="rsi-v56/cover.mps">{t('Exact-cover example', '精确覆盖示例')} ↓</a> ·
         <a href="{source}proofs/OptimizeProofs/Cover56.lean">Lean ↗</a> ·
         <a href="{source}docs/rsi-v56/{t('README.md', 'README.zh-CN.md')}">{t('Study and reproduction', '实验与复现')} ↗</a></p>'''


def _projection_evidence(t):
    data = miplib('v56-package', 'v57')
    source = 'https://github.com/SMU-DIGA/optimize-anything/blob/main/'
    summary = json.loads((DIRECTORY.with_name('rsi-v57') / 'summary.json').read_bytes())
    change = summary['changes']['feasible']
    new, lost = len(change['right_only']), len(change['left_only'])
    if (change['both'] + new != data['v57']['feasible'] or
            change['both'] + lost != data['v56-package']['feasible']):
        raise ValueError('Stale v57 comparison')
    return f'''<h3 id="round-57">v57 · {t('Matching inside a larger model', '从原模型中识别匹配结构')}</h3>
      <p><strong>{miplib_status(t, data)} · MIPLIB 2017</strong> · {t(
          f'The default CLI found feasible solutions twice on {new} more models and lost {lost} relative to the packaged v56 rerun. Both solvers had two single-threaded 10-second runs per model. HiGHS 1.10.0 results are from the v57 campaign.',
          f'以 v56 打包复测为基线，默认 CLI 两次均有可行解的题目新增 {new} 道，失去 {lost} 道。每题单线程运行两次，每次限时 10 秒。HiGHS 1.10.0 取 v57 同轮结果。')}</p>
      {_mps_table(t, 'v56-package', 'v57', data)}
      <p>{t('The new optimum was ex9. Both the verified feasible cost and the lower bound were 81. The first v56 run already found a solution on icir97_tension, so the gain in feasible models over that first run was eight.',
             '新增的最优证明来自 ex9，精确核验的可行成本和下界均为 81。v56 首测也曾在 icir97_tension 找到解，因此相对首测，有可行解的题目净增 8 道。')}</p>
      <p>{t('When each group must choose one option, v57 looks for a matching or a local exact cover. If a choice requires another group to select a compatible option, the search removes choices that have lost all support. It then fills the remaining variables and checks every original constraint.',
             '当每组必须恰选一项时，v57 尝试用匹配或局部精确覆盖选出候选。如果一个选择要求另一组提供相容选项，搜索会剔除已失去全部支持的候选。补全剩余变量后，逐条精确检查原模型。')}</p>
      <p>{t('A local match alone cannot establish global optimality. OA checks the full point and bound independently. HiGHS reports numerical results. Some public models were used in development. COPT was untested.',
             '局部匹配本身不能证明全局最优。OA 另行复验完整可行解和下界，HiGHS 按数值容差报告。开发阶段用过部分公开题，本轮未测 COPT。')}</p>
      <p><a href="benchmarks/final/miplib-v57.csv">{t('All 240 models', '全部 240 题')} CSV ↓</a> ·
         <a href="benchmarks/final/miplib-v57.json">v57 JSON ↓</a> ·
         <a href="rsi-v57/ring.mps">{t('Matching example', '匹配示例')} ↓</a> ·
         <a href="{source}proofs/OptimizeProofs/Project57.lean">Lean ↗</a> ·
         <a href="{source}docs/rsi-v57/{t('README.md', 'README.zh-CN.md')}">{t('Study and reproduction', '实验与复现')} ↗</a></p>'''


def _netlib_evidence(t):
    data = netlib59()
    readme = t('README.md', 'README.zh-CN.md')
    docs = 'https://github.com/SMU-DIGA/optimize-anything/blob/main/docs/'
    gains, losses = len(data['gained_optima']), len(data['lost_optima'])
    return f'''<h3 id="round-58">v58 · {t('Randomized rounding for MILP', '混合整数规划的随机舍入')}</h3>
      <p><strong>{t('Development only', '仅作开发诊断')}</strong> · {t(
          'With a longer time limit, v58 uses spare time to round variables from the root relaxation and search for a feasible solution. The full MIPLIB evaluation is incomplete.',
          '时限放宽后，v58 用剩余时间从根节点松弛解出发，多次随机舍入整数变量，寻找可行解。MIPLIB 全量终评尚未完成。')}
        <a href="{docs}benchmarks/feedback/{readme}">{t('Development cases', '开发题集')} ↗</a></p>
      <h3 id="round-59">v59 · {t('Exact optimality proofs for Netlib LP', 'Netlib 线性规划的精确最优证明')}</h3>
      <p>{t(f'Against the archived v57 run at the same limit, v59 gained {gains} optimality proofs and lost {losses}. Each solver had two single-threaded cold starts per model. Both runs must qualify.',
            f'与相同时限下的 v57 归档结果相比，v59 新增 {gains} 道最优证明，失去 {losses} 道。每个求解器每题单线程冷启动两次，两次都达标才计入。')}</p>
      {_mps_table(t, 'v57', 'v59', data, seconds=data['wall_seconds'], suite='Netlib LP')}
      <p>{t('On large sparse LPs, v59 tries to reconstruct an exact solution from the simplex basis returned by HiGHS. When small numerical errors cause bound violations, it can retry with rescaling. If the proof remains incomplete, OA checks the feasible point and lower bound separately.',
            '对于大型稀疏线性规划，v59 尝试从 HiGHS 返回的单纯形基重建精确解。数值误差导致轻微越界时，可调整尺度后重试。如果仍无法证明最优，OA 分别核验可行点与下界。')}</p>
      <p>{t('We replayed each exported certificate against the original model. The HiGHS column shows the numerical results from its separate run alongside v59.',
            '导出的证书逐份在原模型上复验。HiGHS 一列为与 v59 同轮独立运行的数值结果。')}</p>
      <p><a href="benchmarks/final/netlib-v59-30s.csv">{t('Per model', '逐题结果')} CSV ↓</a> ·
         <a href="benchmarks/final/netlib-v59-30s.json">{t('Summary', '汇总')} JSON ↓</a> ·
         <a href="benchmarks/final/netlib-v57-30s.csv">{t('Baseline', '基线')} v57 CSV ↓</a> ·
         <a href="{docs}rsi-v59/{readme}">{t('Method and reproduction', '算法与复现')} ↗</a></p>'''


def _equitable_evidence(t):
    data = netlib()
    docs = 'https://github.com/SMU-DIGA/optimize-anything/blob/main/docs/'
    readme = t('README.md', 'README.zh-CN.md')
    gains, losses = data['gained_optima'], data['lost_optima']
    models = t(', ', '、').join(f'<code>{escape(name)}</code>' for name in gains)
    added = t(f' ({models})', f'（{models}）') if models else ''
    return f'''<h3 id="round-60">v60 · {t('Grouping rows and columns in Netlib LPs', '合并 Netlib 线性规划中的同类行列')}</h3>
      <p>{t(f'Compared with the archived v59 run, v60 proved optimality on {len(gains)} additional models{added} and lost {len(losses)} proofs. Each model had two single-threaded cold starts per solver. Both runs must qualify.',
            f'与 v59 归档结果相比，v60 新增 {len(gains)} 道最优证明{added}，失去 {len(losses)} 道。每个求解器每题单线程冷启动两次，两次都达标才计入。')}</p>
      {_mps_table(t, 'v59', 'v60', data, seconds=data['wall_seconds'], suite='Netlib LP')}
      <p>{t('For LPs of the form <code>Ax = b, x ≥ 0</code>, OA groups rows by right-hand side and columns by cost. It splits groups until rows in each group have matching coefficients and multiplicities in every column group, and vice versa. HiGHS solves the smaller LP with an interior-point method and uses crossover to obtain a simplex basis.',
            '对于形如 <code>Ax = b, x ≥ 0</code> 的线性规划，OA 按右端值给行分组，按成本给列分组。随后逐步细分，直到同组各行在每个列组内的系数及出现次数一致，列也满足相应条件。HiGHS 用内点法求解缩小后的模型，再通过交叉算法得到单纯形基。')}</p>
      <p>{t('OA copies each group value to its original columns and splits each dual price equally among its original rows. For large bases it can also refine the numerical solution to high precision and reconstruct rational values with a shared denominator.',
            'OA 把每组变量的取值复制到原来的各列，把每组对偶价格均分给原来的各行。对于大型基矩阵，OA 还可以通过迭代修正得到高精度数值解，用共同分母恢复有理数。')}</p>
      <p>{t('If the proof is incomplete, OA identifies nearly tight constraints at an interior point with cost capped at <code>c + 10⁻⁷ max(1, |c|)</code>, where c is the simplex objective. It moves toward the cheaper simplex vertex, repairs the point, checks each row and tries a finer grid of dual prices for the lower bound.',
            '若仍未证明最优，OA 将成本上限设为 <code>c + 10⁻⁷ max(1, |c|)</code>（c 为单纯形法所得目标值），在内点识别接近取等的约束。再向成本较低的单纯形顶点插值，修复后逐行核验，另用更细的对偶价格刻度重算下界。')}</p>
      <p>{t('We checked every exported certificate against the original LP. The HiGHS column shows the independent numerical run alongside v60.',
            '所有导出证书都在原模型上逐份复验。HiGHS 一列是与 v60 同轮独立运行的数值结果。')}</p>
      <p><a href="benchmarks/final/netlib-v60-30s.csv">{t('Per model', '逐题结果')} CSV ↓</a> ·
         <a href="benchmarks/final/netlib-v60-30s.json">{t('Summary', '汇总')} JSON ↓</a> ·
         <a href="benchmarks/final/netlib-v59-30s.csv">{t('Baseline', '基线')} v59 CSV ↓</a> ·
         <a href="{docs}rsi-v60/{readme}">{t('Method and reproduction', '算法与复现')} ↗</a></p>'''


def _batch_row(t, report):
    d = batch_core()
    old, new, peer = (d[k]['optimal'] for k in ('v54','v55','highs'))
    n = d['models']
    return f'''<div class="oa-row oa-proof oa-labels">
        <h3>{t('Ten resources · Optimal in both runs', '十种资源 · 两次均判定最优')}
        <small class="oa-compact-note">v54 → v55 · {t('Change','增量')} · HiGHS</small></h3>
        <span>v54 → v55</span><span>{t('Change','增量')}</span><span>HiGHS</span></div>
      <a class="oa-row oa-proof" data-round="55" href="{report}#round-55">
        <span class="oa-version">v55</span><span><b>{t('Rule out entire groups of packing choices','一次排除整组背包方案')}</b>
        <small>{_decision(t,d)} · {t('Same profits as v54. Every new optimum proved.',
                                     '收益与 v54 持平。所有新题均证明最优。')}</small></span>
        <span class="oa-bar">{old} → {new} / {n}
          <span aria-hidden="true"><i style="width:{100*new/n:.3f}%"></i></span></span>
        <strong>{new-old:+}</strong>
        <span class="oa-cost">{peer} / {n}<small>{t('Numerical optima','数值最优')}</small></span>
        <span aria-hidden="true">↗</span></a>'''


def _batch_evidence(t):
    d = batch_core()
    engines = ('v54','v55','highs')
    old, new, peer = (d[k] for k in engines)
    return f'''<h3 id="round-55">v55 · {t('Batch pruning with resource prices','利用资源价格整组剪枝')}</h3>
      <p>{t('Group up to 524,288 assignments of the core variables by loads and profit. If the cheapest change plus the value of unavoidable unused capacity already exceeds the budget, the entire group can be skipped. Extra price vectors can eliminate all completions of a fixed outer assignment. The verifier reconstructs the groups from the original model and checks every remaining leaf with integers.',
             '按资源用量和收益对最多 524,288 种核心变量组合分组。如果最低变更损失加上必然闲置的容量价值已超预算，就排除整组。额外的资源价格还能排除某个外围选择下的全部补全方案。复验从原模型重建分组，用整数检查剩下的叶节点。')}</p>
      <p><strong>{_decision(t,d)}</strong> · {t(
          f'On 12 new ten-resource knapsacks the two CLI versions earned identical profits. Mean gap fell from {old["mean_gap_pct"]:.3f}% to {new["mean_gap_pct"]:.3f}%. HiGHS averaged {peer["mean_gap_pct"]:.3f}%. v55 also proved all six development optima from v54. Those six have separate scores.',
          f'在 12 道新增的十资源背包题上，两版 CLI 的收益逐题相同。平均差距从 {old["mean_gap_pct"]:.3f}% 降至 {new["mean_gap_pct"]:.3f}%，HiGHS 为 {peer["mean_gap_pct"]:.3f}%。v54 留下的 6 道开发题也全部证明最优，单独计分。')}</p>
      <div class="table-wrap"><table id="v55-comparison">
        <thead><tr><th scope="col">{t('Both runs','两次均达标')}</th>
        <th scope="col">v54</th><th scope="col">v55</th><th scope="col">HiGHS</th></tr></thead>
        <tbody>{_application_rows(t, d, engines)}</tbody>
      </table></div>
      <p>{t('Each model has 100 binary variables. Both CLI versions used <code>--adaptive</code> and exact replay. Standalone HiGHS used numerical tolerances. Each ran twice with a 10-second wall limit. v43 was the default in this round.',
            '每题 100 个二元变量。两版 CLI 均用 <code>--adaptive</code> 并精确复验。独立运行的 HiGHS 按数值容差报告。每题各跑两次，每次墙钟限时 10 秒。当时的默认策略为 v43。')}</p>
      <p><a href="rsi-v55/batch.mps">{t('Seven-resource example','七资源示例')} ↓</a> ·
         <a href="https://github.com/SMU-DIGA/optimize-anything/blob/main/proofs/OptimizeProofs/BatchBound.lean">Lean ↗</a> ·
         <a href="https://github.com/SMU-DIGA/optimize-anything/blob/main/docs/rsi-v55/{t('README.md','README.zh-CN.md')}">{t('Full study','完整实验')} ↗</a></p>'''


def _core_row(t, report):
    d = binary_core()
    old, new, peer = (d[k]['optimal'] for k in ('v53','v54','highs'))
    n = d['models']
    return f'''<div class="oa-row oa-proof oa-labels">
        <h3>{t('Multidimensional knapsack · Optimal in both runs', '多维背包 · 两次均判定最优')}
        <small class="oa-compact-note">v53 → v54 · {t('Change','增量')} · HiGHS</small></h3>
        <span>v53 → v54</span><span>{t('Change','增量')}</span><span>HiGHS</span></div>
      <a class="oa-row oa-proof" data-round="54" href="{report}#round-54">
        <span class="oa-version">v54</span><span><b>{t('Certify a binary packing profit ceiling','证明二元背包的收益上限')}</b>
        <small>{_decision(t,d)} · {t('Stronger bounds in both resource groups. One family only.',
                                     '两组下界均有改善，仅测一种题型。')}</small></span>
        <span class="oa-bar">{old} → {new} / {n}
          <span aria-hidden="true"><i style="width:{100*new/n:.3f}%"></i></span></span>
        <strong>{new-old:+}</strong>
        <span class="oa-cost">{peer} / {n}<small>{t('Numerical optima', '数值最优')}</small></span>
        <span aria-hidden="true">↗</span></a>'''


def _core_evidence(t):
    data = binary_core()
    engines = ('v53','v54','highs')
    old, new, peer = (data[k] for k in engines)
    return f'''<h3 id="round-54">v54 · {t('Exact profit bounds from reduced costs','用检验数证明收益上限')}</h3>
      <p>{t('A price on each resource assigns a minimum loss to changing each binary choice. Enumerate affordable changes outside the core. Intersect capacity masks to test up to 8,192 core completions at once. Replay reconstructs the search from the original model, integer prices, width and target.',
             '为每种资源定价后，改变一个二元决策至少要损失相应的收益。枚举核心变量之外仍有可能改进的选择，再把各项容量对应的位集求交，一次检验最多 8,192 种补全方案。复验时只用原模型、整数价格、核心宽度和目标收益重建搜索。')}</p>
      <p><strong>{_decision(t,data)}</strong> · {t(
          f'On 12 new OR-Library knapsacks, v54 improved every bound over v53 and raised {data["v53_cost"]["win"]} profits. The mean gap fell from {old["mean_gap_pct"]:.3f}% to {new["mean_gap_pct"]:.3f}%. HiGHS averaged {peer["mean_gap_pct"]:.3f}%. v54 left six ten-resource models open.',
          f'在 12 道新增 OR-Library 背包题上，v54 比 v53 收紧了全部收益上界，{data["v53_cost"]["win"]} 道题收益提高。平均差距从 {old["mean_gap_pct"]:.3f}% 降到 {new["mean_gap_pct"]:.3f}%，HiGHS 为 {peer["mean_gap_pct"]:.3f}%。v54 没有证明 10 种资源的 6 题最优。')}</p>
      <div class="table-wrap"><table id="v54-comparison">
        <thead><tr><th scope="col">{t('Both runs','两次均达标')}</th>
        <th scope="col">v53</th><th scope="col">v54</th><th scope="col">HiGHS</th></tr></thead>
        <tbody>{_application_rows(t, data, engines)}</tbody>
      </table></div>
      <p>{t('Both CLI versions used <code>--adaptive</code> with two 10-second runs per model. OA proves exact claims. HiGHS reports numerical results. The gain is confined to this test family. v43 remains the default.',
            '两版 CLI 都使用 <code>--adaptive</code>，每题两次，每次 10 秒。OA 对证书精确核验，HiGHS 报告数值结果。本轮只检验了多维背包，默认保留 v43。')}</p>
      <p><a href="rsi-v54/core.mps">{t('Two-resource example','双资源示例')} ↓</a> ·
         <a href="https://github.com/SMU-DIGA/optimize-anything/blob/main/proofs/OptimizeProofs/ReducedCore.lean">Lean ↗</a> ·
         <a href="https://github.com/SMU-DIGA/optimize-anything/blob/main/docs/rsi-v54/{t('README.md','README.zh-CN.md')}">{t('Full study','完整实验')} ↗</a></p>'''


def _levels():
    """Component tests are separate from full CLI trials."""
    source = DIRECTORY.with_name('rsi-v53')
    data = json.loads((source / 'rounds.json').read_text())
    for name in ('rounds.csv', 'rounds-trials.jsonl.gz'):
        if sha256((source / name).read_bytes()).hexdigest() != data['sha256'][name]:
            raise ValueError('Stale v53 tree diagnostics for ' + name)
    levels = data['levels']
    if (set(levels) != {str(i) for i in range(43, 54)} or not data['diagnostic_only']
            or len(data['rows']) != data['trials'] or data['trials'] != 24 * 11):
        raise ValueError('Missing adaptive search stage')
    initial = {r['name'] for r in data['rows'] if str(r['level']) == '43'}
    for i, level in levels.items():
        trials = [r for r in data['rows'] if str(r['level']) == i]
        if (not len(trials) == level['n'] == len(initial) == 24
                or {r['name'] for r in trials} != initial or sum(r['fixed'] for r in trials) != 16
                or sum(r['lp_calls'] for r in trials) != level['lp_calls']
                or sum(r['closed'] for r in trials) != level['closed']
                or sum(r['cost'] is not None for r in trials) != level['plans']):
            raise ValueError('Inconsistent adaptive diagnostics for v' + i)
    return levels


def challenge():
    """The v38 rerun on the v39 panel never replaces the original v38 results."""
    data = json.loads((DIRECTORY.with_name('rsi-v39') / 'summary.json').read_text())
    n, known = data['models'], data['known']
    if (data['version'] != 'v39' or (n, data['groups']) != (42, 30)
            or type(known) is not int or not 0 < known < n):
        raise ValueError('Review the v39 HiGHS comparison panel')
    fields = ('quality', 'point', 'dual', 'closed', 'bounded', 'optimal', 'infeasible')
    for engine in ('v38', 'v39', 'highs'):
        r = data[engine]
        if (any(type(r[k]) is not int or not 0 <= r[k] <= n for k in fields)
                or r['quality'] > min(known, r['point']) or r['dual'] > min(known, r['bounded'])
                or not r['optimal'] <= r['point'] <= known or r['infeasible'] > n-known
                or r['closed'] != r['optimal'] + r['infeasible']):
            raise ValueError('Inconsistent v39 comparison counts for ' + engine)
    ours, peer = data['v39'], data['highs']
    if data['reference_conflicts'] != ['neos-1223462'] or data['diagnostic_only'] is not True:
        raise ValueError('Review the v39 reference conflict explanation')
    passed = not data['diagnostic_only'] and ours['quality'] > peer['quality'] and ours['point'] >= peer['point']
    if data['accepted'] is not passed:
        raise ValueError('The v39 decision disagrees with the protocol')
    return data


def study():
    data = json.loads((DIRECTORY / 'summary.json').read_text())
    protocol = json.loads((DIRECTORY / 'protocol.json').read_text())
    counts = protocol['count']
    if (data['version'] != 'v31' or counts != {'lp': 93, 'mip': 38, 'mip_with_reference': 36}
            or protocol['limits'] != {'threads': 1, 'wall_seconds': 10, 'repeats': {'lp': 2, 'mip': 3},
                                      'shards': {'lp': 1, 'mip': 2}}
            or set(data['stages']) != set(map(str, range(24, 32)))):
        raise ValueError('Review the v24–31 panel and timing descriptions')
    recent = DIRECTORY.with_name('rsi-v34')
    update = json.loads((recent / 'summary.json').read_text())
    retest = json.loads((recent / 'protocol.json').read_text())
    extra = update['stages']
    if (update['version'] != 'v34' or set(extra) != {'30', '32', '33', '34', 'hybrid'}
            or update['v31_summary_sha256'] != sha256((DIRECTORY / 'summary.json').read_bytes()).hexdigest()
            or update['copt'] != data['copt'] or update['near_copt'] != retest['near_copt']
            or retest['count'] != {'mip': 38, 'mip_with_reference': 36}
            or retest['limits'] != {'threads': 1, 'wall_seconds': 10, 'repeats': {'mip': 3},
                                    'shards': {'default': 2, 'hybrid': 2}}):
        raise ValueError('Review the v32–34 panel and timing descriptions')
    latest = DIRECTORY.with_name('rsi-v38')
    followup = json.loads((latest / 'summary.json').read_text())
    experiment = json.loads((latest / 'protocol.json').read_text())
    current = followup['stages']
    if (followup['version'] != 'v38' or followup['trials'] != 414
            or set(current) != {'34', '35', '36', '37', 'hybrid', '38', 'expanded_hybrid'}
            or followup['v34_summary_sha256'] != sha256((recent / 'summary.json').read_bytes()).hexdigest()
            or experiment['limits'] != {'threads': 1, 'wall_seconds': 10, 'repeats': 3,
                                       'queues': {'default': 3, 'hybrid': 3}}):
        raise ValueError('Review the v35–38 panels and timing descriptions')
    # Keep the original checkpoints. A later control or separate hybrid
    # measurement cannot replace the archived result or add another round.
    stages = data['stages'] | {k: extra[k] for k in ('32', '33', '34')}
    stages.update({k: current[k] for k in ('35', '36', '37', '38')})
    for stage, record in current.items():
        size = 31 if stage in ('38', 'expanded_hybrid') else 38
        if (not 0 <= record['bounded'] <= size or not 0 <= record['near'] <= record['references'] <= size or
                (size == 38 and record['references'] != 36) or
                not 0 <= record['infeasible'] <= size - record['feasible']):
            raise ValueError('Inconsistent bounds or infeasibility counts for ' + stage)
    for stage, record in (*data['stages'].items(), *extra.items(), *current.items()):
        size = counts['lp' if stage in ('24', '25') else 'mip']
        if stage in ('38', 'expanded_hybrid'):
            size = 31
        if (record['models'] != size or type(record['accepted']) is not bool
                or not 0 <= record['optimal'] <= record['feasible'] <= size
                or not 0 <= record['near'] <= min(record['feasible'], record.get('references', 36))
                or not 0 <= record['improved'] <= size):
            raise ValueError('Inconsistent MPS measurements for v' + stage)
    for source in ('baseline', 'copt'):
        for family in ('lp', 'mip'):
            if data[source][family]['models'] != counts[family]:
                raise ValueError('MPS comparison panels differ')
    peer = json.loads((DIRECTORY.parent / 'peers/summary.json').read_text())
    copt = peer['families']['mip']['engines']['copt']
    if copt['ran'] != counts['mip']:
        raise ValueError('COPT coverage changed')
    goals = update['near_copt']
    reached = {mode: (stages['25']['optimal'] >= goals['lp_optimal']
                      and current[key]['feasible'] >= goals['mip_feasible']
                      and current[key]['near'] >= goals['mip_within_1pct'])
               for mode, key in (('default', '37'), ('hybrid', 'hybrid'))}
    return {
        'version': followup['version'], 'stages': stages, 'baseline': data['baseline'], 'copt': data['copt'],
        'retests': {k: extra[k] for k in ('30', 'hybrid')}, 'retest_limits': retest['limits'],
        'comparison': {k: current[k] for k in ('34', 'hybrid', 'expanded_hybrid')},
        'comparison_limits': experiment['limits'], 'copt_infeasible': copt['infeasible'],
        'trial_counts': {k: followup[k] for k in ('trials', 'timeouts', 'rejected')},
        'near_copt': goals, 'reached': reached,
        'limits': protocol['limits'], 'mip_with_reference': counts['mip_with_reference'],
        'panel': 'COPT comparison through v37. The 31 additional v38 models are scored separately.'}


def downloads(t, prefix):
    labels = t(('Summary', 'Per-model results', 'Protocol'), ('汇总', '逐题结果', '实验协议'))
    groups = []
    for version, files in ASSETS.items():
        titles = labels
        if version == 'v57':
            titles = (t('Matching example', '匹配示例'), t('All model changes', '逐题变化'),
                      t('Projection diagnostic', '投影算法诊断'))
        elif version == 'v56':
            titles = (t('Exact-cover example', '精确覆盖示例'),)
        elif version == 'v38':
            titles += (t('Additional models', '新增模型'),)
        elif version == 'v55':
            titles += (t('Ablation summary','消融汇总'), t('Earlier models','旧题对照'),
                       t('Pruning counts','剪枝计数'), t('Example','示例'), t('Timing check','时限复测'),
                       t('250 items','250 变量对照'))
        elif version == 'v54':
            titles += (t('Ablation summary','消融汇总'), t('Components','组件对照'), t('Example','示例'))
        elif version == 'v53':
            titles += (t('Tree diagnostics', '逐轮树搜索诊断'), t('Pricing', '定价对照'), t('Package', '打包版复测'))
        elif version == 'v42':
            titles += (t('MIPLIB summary', 'MIPLIB 汇总'), t('MIPLIB bounds', 'MIPLIB 下界'),
                       t('Ablation summary', '消融汇总'), t('Components', '组件对照'),
                       t('Starting plans', '多起点汇总'), t('Paired costs', '起点对照'),
                       t('CLI summary', 'CLI 汇总'), t('CLI trials', 'CLI 复测'))
        elif version in ('v40', 'v41'):
            if version == 'v40':
                titles += (t('Single-row enumeration', '单行穷举'),)
            titles += (t('Regression summary', '旧题汇总'), t('Regressions', '旧题复测'),
                       t('Ablation summary', '消融汇总'), t('Filter comparison', '传播对照')
                       if version == 'v40' else t('Component comparison', '组件对照'))
        links = ' · '.join(f'<a href="{prefix}rsi-{version}/{name}">{label} ({name.split(".")[-1].upper()})</a>'
                           for name, label in zip(files, titles, strict=True))
        groups.append(f'<b>{version}</b> · {links}')
    return '<br>' + '<br>'.join(groups)


def _rounds(t):
    return {
        24: (t('Sparse LP certificates', '稀疏线性规划证书'),
             t('Fit rational values, then reconstruct the simplex basis if needed. The goal was 75 exact proofs.',
               '先拟合有理数解和价格，必要时用单纯形基精确还原。目标是证明 75 题最优。')),
        25: (t('Integer row elimination', '整数行消元'),
             t('Clear row denominators, remove common factors and reverse the row operations to recover prices. The goal was 89 proofs while retaining all earlier successes.',
               '逐行消去分母，约去公因子，再逆推行变换还原对偶价格。目标是保住已有证明，并把最优证明数提高到 89。')),
        26: (t('Integer repair', '整数解修复'),
             t('Fix selected variables in a continuous relaxation and repair the integer solution. The goal was 24 feasible solutions.',
               '从连续松弛出发，固定部分变量并修复整数解。目标是找到 24 个可行解。')),
        27: (t('Feasibility pump', '可行性泵'),
             t('Alternate rounding and continuous optimization to recover a feasible point or improve its cost on at least eight models.',
               '交替进行取整与连续优化，目标是至少在 8 题上新增可行解或降低成本。')),
        28: (t('Neighborhoods and splits', '邻域与分支'),
             t('Search around feasible points and check bounds on disjoint branches. The goals were 28 feasible solutions and improvements on ten models.',
               '围绕可行解搜索，并分支核验下界。目标是找到 28 个可行解，至少在 10 题上改善结果。')),
        29: (t('Packing moves', '装填问题局部调整'),
             t('Exploit the structure of packing constraints. The goal was three better costs with two more within 1% of the reference.',
               '利用装填约束的结构调整解。目标是降低 3 题的成本，其中新增 2 题距参考值不超过 1%。')),
        30: (t('Discrete lower bounds', '离散下界'),
             t('Use integrality to strengthen at least four lower bounds, including a new proof of optimality or infeasibility.',
               '利用整数约束加强至少 4 题的下界，其中至少新增一道最优或不可行证明。')),
        31: (t('Optional HiGHS MIP search', '可选的 HiGHS 整数搜索'),
             t('With <code>--hybrid</code>, HiGHS can also suggest integer solutions. Recover and check each point exactly. The goal was 30 feasible points and 15 within 1% without losing a verified solution.',
               '显式启用 <code>--hybrid</code> 后，HiGHS 还可搜索整数候选解。程序精确还原并核验每个点。目标是保留已有解，找到 30 个可行解，其中 15 个距参考值不超过 1%。')),
        32: (t('First feasible solutions', '构造首个可行解'),
             t('Choose separation directions and propagate bounds in periodic schedules. The target was to find first feasible solutions on at least three more models and reach 31 in default mode.',
               '选择分离方向，在周期调度中传播变量界。目标是让默认搜索新增至少 3 道有可行解的题，合计达到 31 题。')),
        33: (t('Inventory networks', '库存网络优化'),
             t('Choose replenishment periods by dynamic programming, resolve competing setups and refit the flows. The target was three lower costs and two more results within 1% of the reference.',
               '用动态规划选择补货期，处理不同产品的排产冲突，再重算供货量。目标是降低至少 3 题的成本，新增至少 2 题距参考值不超过 1%。')),
        34: (t('Packing bounds from binary codes', '用二元码证明装填上界'),
             t('Label the conflict graph with binary words. The verifier checks the minimum distance between compatible pairs and applies the Plotkin bound to limit how many items can be selected. The target was one more optimality proof and all three COPT count targets with default search.',
               '为互斥图中的顶点分配二元码。核验器检查所有可同时选取的顶点对之间的最小汉明距离，用 Plotkin 界限制入选物品数量。目标是新增 1 题最优证明，并让默认搜索达到与 COPT 对照的三项目标。')),
        35: (t('Inventory optimality proofs', '库存网络最优证明'),
             t('Check the inventory balances and fixed charges. Use exact dynamic programming to bound replenishment costs, accounting for shared suppliers or setup conflicts. The target was at least one more verified optimum.',
               '核对库存平衡与固定费用，用精确动态规划计算补货成本下界，并处理共用供应商或排产冲突。目标是至少新增 1 题最优证明。')),
        36: (t('Infeasibility certificates', '不可行证明'),
             t('Replay contradictions from the original constraints in exact arithmetic. The target was to prove at least one of two known infeasible cases with no false positives.',
               '从原始约束出发，用精确算术复核矛盾。两道已知不可行的题中，目标是至少证明 1 题不可行，且不能误判其他题。')),
        37: (t('Tighter integer bounds', '加强整数下界'),
             t('Price shared resources and the fixed costs of positive flows. The target was to improve three lower bounds by more than one part per million of max(1, |previous bound|), including one more proof of optimality.',
               '计算共用资源和正流量触发的固定费用。目标是加强 3 题下界，增量各超过 max(1, |原下界|) 的百万分之一，并新增 1 题最优证明。')),
        38: (t('Larger sparse MILPs', '更大的稀疏整数规划'),
             t('Raise the size limits and reoptimize sparse LPs. On 31 additional models, the default targets were 24 finite lower bounds and 10 feasible solutions. The hybrid target was 15 feasible solutions.',
               '放宽规模限制并重新优化稀疏线性松弛。在新增的 31 题上，默认模式的目标是得到 24 个有限下界和 10 个可行解，混合模式的目标是得到 15 个可行解。')),
    }


def _decision(t, row):
    return t('Passed', '通过') if row['accepted'] else t('Missed', '未通过')


def _challenge_row(t, report):
    data = challenge()
    before, after, peer = (data[k]['quality'] for k in ('v38', 'v39', 'highs'))
    known = data['known']
    ours, theirs = data['v39']['point'], data['highs']['point']
    note = t(f'Diagnostic only · Feasible · v39 {ours}/{known}, HiGHS {theirs}/{known}',
             f'仅作诊断 · 可行解 v39 {ours}/{known}，HiGHS {theirs}/{known}')
    loss = ' class="oa-loss"' if after < before else ''
    return f'''<div class="oa-row oa-proof oa-labels">
        <h3>{t('MIPLIB · Within 1% of reference in all three runs', 'MIPLIB · 三次均距参考值 ≤ 1%')}
          <small class="oa-compact-note">v38 → v39 · {t('Change', '增量')} · HiGHS</small></h3>
        <span>v38 → v39</span><span>{t('Change', '增量')}</span><span>HiGHS</span></div>
      <a class="oa-row oa-proof" data-round="39" href="{report}#round-39">
        <span class="oa-version">v39</span><span><b>{t('Binary flips and LP-guided search', '二元翻转与线性松弛引导搜索')}</b>
        <small>{_decision(t, data)} · {note}</small></span>
        <span class="oa-bar">{before} → {after} / {known}
          <span aria-hidden="true"><i style="width:{100*min(before,after)/known:.3f}%"></i><i{loss} style="width:{100*abs(after-before)/known:.3f}%"></i></span>
        </span><strong{loss}>{after-before:+}</strong>
        <span class="oa-cost">{peer} / {known}<small>{t('HiGHS · Within 1%', 'HiGHS · 距参考值 ≤ 1%')}</small></span>
        <span aria-hidden="true">↗</span></a>'''


def _support_row(t, report):
    data = support()
    before, after, peer = (data[k]['point'] for k in ('v39', 'v40', 'highs'))
    n = data['models']
    loss = ' class="oa-loss"' if after < before else ''
    return f'''<div class="oa-row oa-proof oa-labels">
        <h3>{t('Synthetic models · Feasible in both runs', '合成题 · 两次均有可行解')}
          <small class="oa-compact-note">v39 → v40 · {t('Change', '增量')} · HiGHS</small></h3>
        <span>v39 → v40</span><span>{t('Change', '增量')}</span><span>HiGHS</span></div>
      <a class="oa-row oa-proof" data-round="40" href="{report}#round-40">
        <span class="oa-version">v40</span><span><b>{t('Pruning with integer equalities', '利用整数等式剪枝')}</b>
        <small>{t('Synthetic models · 2 cold starts × 10 s', '合成题 · 2 次冷启动，每次 10 秒')}</small></span>
        <span class="oa-bar">{before} → {after} / {n}
          <span aria-hidden="true"><i style="width:{100*min(before,after)/n:.3f}%"></i><i{loss} style="width:{100*abs(after-before)/n:.3f}%"></i></span>
        </span><strong{loss}>{after-before:+}</strong>
        <span class="oa-cost">{peer} / {n}<small>{t('HiGHS · Feasible', 'HiGHS · 可行解')}</small></span>
        <span aria-hidden="true">↗</span></a>'''


def _recourse_row(t, report):
    data = recourse()
    n, wins, ties = data['models'], data['v40_cost']['win'], data['highs_cost']['tie']
    tight = data['v41']['tight']
    maximum = data['highs_delta']['worst_pct']
    return f'''<div class="oa-row oa-proof oa-labels">
        <h3>{t('New synthetic models · Worst cost across two runs', '新合成题 · 比较两次中较高的成本')}
          <small class="oa-compact-note">{t('Ties with HiGHS · Own gap ≤ 1% · Worst premium',
          '与 HiGHS 同成本 · 自身差距 ≤ 1% · 最大成本差')}</small></h3>
        <span>{t('Ties with HiGHS', '与 HiGHS 同成本')}</span><span>≤ 1%</span><span>{t('Worst vs HiGHS', '相对 HiGHS 最大成本差')}</span></div>
      <a class="oa-row oa-proof" data-round="41" href="{report}#round-41">
        <span class="oa-version">v41</span><span><b>{t('Joint integer and continuous moves', '联合调整整数选择和连续用量')}</b>
        <small>{_decision(t, data)} · <code>--joint</code> · {t(f'Cheaper than v40 on {wins}/{n}. Our own gap reached 1% or less on {tight}/{n}.',
             f'比 v40 便宜的有 {wins}/{n} 题，自身差距 ≤ 1% 的有 {tight}/{n} 题。')}</small></span>
        <span class="oa-bar">{ties} / {n}
          <span aria-hidden="true"><i style="width:{100*ties/n:.3f}%"></i></span></span>
        <strong>{tight}</strong>
        <span class="oa-cost">{maximum:+.2f}%<small>backbone-4</small></span>
        <span aria-hidden="true">↗</span></a>'''


def _cover_row(t, report):
    data = cover()
    n, wins = data['models'], data['v41_bound']['win']
    old, new = data['median_gap_pct']['v41'], data['median_gap_pct']['v42']
    tight = data['v42']['tight']
    return f'''<div class="oa-row oa-proof oa-labels">
        <h3>{t('New models · Certified gaps', '新题 · 可证明差距')}
        <small class="oa-compact-note">{t('Stronger bounds · Within 1% · Median gap', '下界增强 · 差距 ≤ 1% · 中位差距')}</small></h3>
        <span>{t('Stronger bounds', '下界增强')}</span><span>≤ 1%</span><span>{t('Median gap', '中位差距')}</span></div>
      <a class="oa-row oa-proof" data-round="42" href="{report}#round-42">
        <span class="oa-version">v42</span><span><b>{t('Lower bounds for switches and flows', '开关与流量联动的下界')}</b>
        <small>{_decision(t, data)} · {t(f'Default CLI. Median gap {old:.2f}% → {new:.2f}%. Costs unchanged.',
            f'默认启用。差距中位数 {old:.2f}% → {new:.2f}%，方案成本持平。')}</small></span>
        <span class="oa-bar">{wins} / {n}
          <span aria-hidden="true"><i style="width:{100*wins/n:.3f}%"></i></span></span>
        <strong>{tight}</strong>
        <span class="oa-cost">{new:.2f}%<small>{t('v41', '上轮')} {old:.2f}%</small></span>
        <span aria-hidden="true">↗</span></a>'''


def _tree_row(t, report):
    data = tree()
    n = data['models']
    before, after, peer = (data[e]['optimal'] for e in ('v42', 'v43', 'highs'))
    return f'''<div class="oa-row oa-proof oa-labels">
        <h3>{t('OR-Library · Optimal in both runs', 'OR-Library · 两次均判定最优')}
        <small class="oa-compact-note">v42 → v43 · {t('Change', '增量')} · HiGHS</small></h3>
        <span>v42 → v43</span><span>{t('Change', '增量')}</span><span>HiGHS</span></div>
      <a class="oa-row oa-proof" data-round="43" href="{report}#round-43">
        <span class="oa-version">v43</span><span><b>{t('Verified branch-and-cut trees', '可复验的分支切割树')}</b>
        <small>{_decision(t, data)} · {t(f'Both versions matched all {n} reference costs. The new tree tightened {data["v42_bound"]["win"]} bounds.',
            f'两版均达到全部 {n} 题的参考值。新搜索树收紧了 {data["v42_bound"]["win"]} 题的下界。')}</small></span>
        <span class="oa-bar">{before} → {after} / {n}
          <span aria-hidden="true"><i style="width:{100*before/n:.3f}%"></i><i style="width:{100*(after-before)/n:.3f}%"></i></span></span>
        <strong>{after-before:+}</strong>
        <span class="oa-cost">{peer} / {n}<small>{t('Numerical optima', '数值最优')}</small></span>
        <span aria-hidden="true">↗</span></a>'''


def _adaptive_stages(t):
    return {
        44: (t('Spend less on unproductive cuts', '减少无效割的开销'),
             t('Track the bound gain per added term. Stop separating after repeated weak gains and preserve a path without extra cuts on dense packing models.',
               '按新增非零项计算下界收益。连续多次收益过低就停止加割，在稠密背包问题上保留不加割的搜索路径。')),
        45: (t('Probe both branches', '试探分支两侧'),
             t('At shallow nodes, compare up to three variables. Rank complete child pairs by the weaker verified bound, then the stronger one. Reuse the selected pair.',
               '在浅层节点试探最多三个变量。先比较两侧中较弱的核验下界，再比较较强的一侧，选中后复用两个子节点。')),
        46: (t('Reuse integer row encodings', '复用约束行的整数表示'),
             t('Cache the integer coefficients of each row. At every node combine denominators only for rows with a nonzero price, using the current variable bounds.',
               '逐行缓存系数的整数表示。每个节点只合并非零定价行的分母，按当前变量界重新计算下界。')),
        47: (t('Repair sparse dual prices', '修复稀疏对偶定价'),
             t('Solve small systems of integer equations to repair approximate LP prices. The original rational checker must accept the result.',
               '解小规模整数系数方程组，修复 LP 的近似对偶定价。候选定价仍须通过原有有理数核验。')),
        48: (t('Find a first plan by rounding', '分批舍入寻找首个解'),
             t('When the root has no incumbent, fix several near-integer values and solve another LP. Retry with a single value or the opposite rounding. These restrictions never enter the proof.',
               '根节点还没有可行解时，先固定一批接近整数的取值再求 LP，失败时改单个变量或反向舍入。这些临时限制不进入证明。')),
        49: (t('Check child bounds before solving', '先核对子节点的界'),
             t('Try the parent price with the tighter child bounds. If a single row already contradicts the box, verify its ray. Both checks can save an LP solve.',
               '在收紧后的子节点上重新核算父节点定价。若单条约束已与变量范围矛盾，就核验该行的反证。两种检查都有机会省去一次 LP 求解。')),
        50: (t('Separate short odd cycles', '从短奇环生成割'),
             t('Link pairs of variables with odd coefficients and an odd right-hand side. Sum the rows on a short odd cycle, then divide by two and round using the existing cut checker.',
               '把两个系数均为奇数且右端为奇数的约束连成图。对短奇环的约束求和后除以二，再用已有割核验器检查舍入。')),
        51: (t('Find cuts by parity elimination', '用模二消元寻找割'),
             t('Use elimination over GF(2) to find up to eight rows whose coefficients sum to even numbers but whose right-hand sides sum to an odd number. Rebuild the signed sum from the original rows.',
               '在 GF(2) 上消元，寻找至多八条约束，使每列系数之和为偶数，右端之和为奇数。再从原始约束还原带符号的求和式。')),
        52: (t('Retain evidence across searches', '跨搜索保留最强证据'),
             t('Run independent trees with and without additional cuts within one LP budget. Replay each complete tree. Keep the lowest verified plan cost and the highest verified lower bound, even across trees.',
               '在同一 LP 预算下，分别运行加割和不加割的独立搜索树。逐棵核验完整证据，保留成本最低的可行解和最强下界，二者可以来自不同的树。')),
        53: (t('Stop early on an exact proof', '精确证明后提前结束'),
             t('Skip a redundant restart if no cuts were added. With <code>--adaptive</code>, try a short search first. Exit on a checked optimum or contradiction. Otherwise continue the existing search and retain the strongest verified evidence.',
               '若没有新增割，就省去重复搜索。指定 <code>--adaptive</code> 后，先运行短时搜索。核验到最优或不可行时提前结束，否则继续原有搜索，并保留最强的核验证据。')),
    }


def _adaptive_rows(t, report):
    levels = _levels()
    data = adaptive()
    labels = t(('Optimal', 'Plans', 'LP calls'), ('最优', '有解', 'LP 调用'))
    rows = [f'''<div class="oa-row oa-proof oa-labels">
      <h3>{t('Tree diagnostics · same inputs', '搜索树诊断 · 同一题组')}
        <small class="oa-compact-note">{' · '.join(labels)}</small></h3>
      <span>{labels[0]}</span><span>{labels[1]}</span><span>{labels[2]}</span></div>''']
    base = levels['43']
    rows.append(f'''<p class="oa-foot">{t(
        f'Of {base["n"]} models, 16 start with earlier plans and eight are constructed tests with no initial plan. The v43 tree proved {base["closed"]} optimal using {base["lp_calls"]} LP calls. Each row adds one method. The full CLI has a separate comparison below.',
        f'{base["n"]} 题中，16 道旧题沿用已有解，8 道构造题不提供初始解。v43 搜索树调用 LP {base["lp_calls"]} 次，证明 {base["closed"]} 题最优。下列各轮逐项增加方法。完整 CLI 的对照另列在后。')}</p>''')
    stages = _adaptive_stages(t)
    for i in range(44, 53):
        level = levels[str(i)]
        n, closed = level['n'], level['closed']
        rows.append(f'''<a class="oa-row oa-proof" data-round="{i}" href="{report}#round-{i}">
          <span class="oa-version">v{i}</span><span><b>{stages[i][0]}</b></span>
          <span class="oa-bar">{closed} / {n}<span aria-hidden="true"><i style="width:{100*closed/n:.3f}%"></i></span></span>
          <strong>{level["plans"]}</strong>
          <span class="oa-cost">{level["lp_calls"]}<small>{labels[2]}</small></span>
          <span aria-hidden="true">↗</span></a>''')
    n = data['models']
    before, after, peer = (data[e]['optimal'] for e in ('v43', 'v53', 'highs'))
    rows.append(f'''<div class="oa-row oa-proof oa-labels">
        <h3>{t('New OR-Library models · Optimal in both runs', 'OR-Library 新题 · 两次均判定最优')}
          <small class="oa-compact-note">v43 → v53 · {t('Change', '增量')} · HiGHS</small></h3>
        <span>v43 → v53</span><span>{t('Change', '增量')}</span><span>HiGHS</span></div>
      <a class="oa-row oa-proof" data-round="53" href="{report}#round-53">
        <span class="oa-version">v53</span><span><b>{stages[53][0]}</b>
        <small>{_decision(t, data)} · {t('Two stronger bounds in one family. The rule required gains in two families.',
          '两题下界改善，均来自同一题型。验收要求至少两类题有改善。')}</small></span>
        <span class="oa-bar">{before} → {after} / {n}
          <span aria-hidden="true"><i style="width:{100*after/n:.3f}%"></i></span></span>
        <strong>{after-before:+}</strong>
        <span class="oa-cost">{peer} / {n}<small>{t('Numerical optima', '数值最优')}</small></span>
        <span aria-hidden="true">↗</span></a>''')
    return ''.join(rows)


def overview(t, report):
    data = study()
    rows = []
    for i, (title, _) in _rounds(t).items():
        if i in (24, 26, 35, 38):
            panel = t('Netlib LP · MPS', 'Netlib 线性规划 · MPS') if i == 24 else t(
                'MIPLIB · MPS', 'MIPLIB 混合整数规划 · MPS')
            primary = t('Proved optimal', '证明最优') if i == 24 else t('Feasible', '可行解')
            other = t('Previous count', '上一版题数') if i == 24 else t('Within 1% of ref.', '距参考值 ≤ 1%')
            gain = t('Gains', '改善')
            if i == 35:
                panel = t('MIPLIB · Proofs', 'MIPLIB · 证明')
                primary, other = t('Optimal', '最优'), t('Infeasible', '不可行')
            if i == 38:
                panel = t('MIPLIB · Additional models', 'MIPLIB · 新增模型')
                gain, other = t('Bounds', '下界'), t('Hybrid feasible', '混合模式可行解')
            rows.append(f'''<div class="oa-row oa-proof oa-labels">
              <h3>{panel}<small class="oa-compact-note">{primary} · {gain} · {other}</small></h3>
              <span>{primary}</span><span>{gain}</span><span>{other}</span></div>''')
        stage = data['stages'][str(i)]
        n = stage['models']
        total = stage['optimal' if i < 26 or 35 <= i <= 37 else 'feasible']
        change = stage['improved']
        if i < 26:
            prev = data['baseline']['lp'] if i == 24 else data['stages']['24']
            result = str(prev['optimal'])
            detail = t('Previous proofs', '上一版最优证明数')
            note = t('LP proofs', '线性规划最优证明')
        elif i == 38:
            change = stage['bounded']
            result = f'{data["comparison"]["expanded_hybrid"]["feasible"]} / {n}'
            detail = t('Hybrid feasible', '混合模式可行解')
            note = t(f'{change} finite lower bounds', f'{change} 个有限下界')
        elif i >= 35:
            result = f'{stage["infeasible"]} / {n}'
            detail = t('Proved infeasible', '证明不可行')
            note = t(f'{stage["feasible"]} feasible', f'{stage["feasible"]} 题有可行解')
        else:
            result = f'{stage["near"]} / {data["mip_with_reference"]}'
            detail = t('Within 1% of reference', '距参考值 ≤ 1%')
            note = t(f'{stage["optimal"]} proved optimal', f'{stage["optimal"]} 题证明最优')
        rows.append(f'''<a class="oa-row oa-proof" data-round="{i}" href="{report}#round-{i}">
          <span class="oa-version">v{i}</span><span><b>{title}</b><small>{_decision(t, stage)} · {note}</small></span>
          <span class="oa-bar">{total} / {n}<span aria-hidden="true"><i style="width:{100*total/n:.3f}%"></i></span></span>
          <strong>{change}</strong><span class="oa-cost">{result}<small>{detail}</small></span>
          <span aria-hidden="true">↗</span></a>''')
    note = t('Gains count models improved under each round’s rule. v32 and v35 use fresh v30 and v34 controls respectively. Hybrid retests add no extra rounds. The 31 additional models have their own score.',
             '改善题数按各轮目标分别统计。v32 和 v35 分别以 v30 和 v34 的复测为基线。混合模式复测不另计轮次。新增的 31 题单独计分。')
    rows.append(_challenge_row(t, report))
    rows.append(_support_row(t, report))
    rows.append(_recourse_row(t, report))
    rows.append(_cover_row(t, report))
    rows.append(_tree_row(t, report))
    rows.append(_adaptive_rows(t, report))
    rows.append(_core_row(t, report))
    rows.append(_batch_row(t, report))
    rows.append(_miplib_row(t, report, 'v55', 'v56',
                            t('Larger sparse models and exact cover', '大型稀疏模型与精确覆盖')))
    rows.append(_miplib_row(t, report, 'v56-package', 'v57',
                            t('Matching and local covers vs packaged v56', '匹配与局部覆盖，对照 v56 打包版')))
    rows.append(f'''<a class="oa-row oa-proof" data-round="58" href="{report}#round-58">
        <span class="oa-version">v58</span><span><b>{t('Randomized rounding for MILP', '混合整数规划的随机舍入')}</b>
        <small>{t('Development only · Full MIPLIB evaluation incomplete', '仅作开发诊断 · MIPLIB 全量终评未完成')}</small></span>
        <span aria-hidden="true">—</span><strong aria-hidden="true">—</strong>
        <span class="oa-cost" aria-hidden="true">—</span><span aria-hidden="true">↗</span></a>''')
    for lp, title in (
            (netlib59(), t('Recovering exact solutions from a simplex basis', '从单纯形基重建精确解')),
            (netlib(), t('Grouping rows and columns for exact proofs', '合并同类行列，复验原模型的最优证明'))):
        latest = lp['version']
        open_count = lp[latest]['unresolved']
        detail = t(f'Full track · 2 × {lp["wall_seconds"]} s · {open_count} unresolved',
                   f'全量终评 · 每次 {lp["wall_seconds"]} 秒 · {open_count} 题未终结')
        rows.append(_mps_row(t, report, lp['baseline'], latest, title, lp, 'optimal', detail))
    rows.append(_server_row(t, report))
    return ''.join(rows) + f'<p class="oa-foot">{note} {downloads(t, "../" if report else "")}</p>'


def comparison(t, prefix, table):
    data = study()
    stages = data['stages']
    base, peer = data['baseline'], data['copt']
    old = t('Previous CLI', '旧版 CLI')
    copt = t('COPT report', 'COPT 自报')
    lp_rows, mip_rows = [], []
    for name, row in ((old, base['lp']), ('v24', stages['24']), ('v25', stages['25']), (copt, peer['lp'])):
        lp_rows.append(f'<tr><th scope="row">{name}</th><td>{row["optimal"]}/{row["models"]}</td></tr>')
    repeats, current = data['retests'], data['comparison']
    for name, row in (('v31 hybrid', stages['31']), (t('v34 default', 'v34 默认'), stages['34']),
                      ('v34 hybrid', repeats['hybrid']), (t('v34 rerun', 'v34 复测'), current['34']),
                      (t('v37 default', 'v37 默认'), stages['37']), (t('Latest hybrid', '本次 hybrid'), current['hybrid']),
                      (copt, dict(peer['mip'], infeasible=data['copt_infeasible']))):
        mip_rows.append(f'''<tr><th scope="row">{name}</th><td>{row["feasible"]}/{row["models"]}</td>
            <td>{row["near"]}/{data["mip_with_reference"]}</td><td>{row["optimal"]}/{row["models"]}</td>
            <td>{row.get("infeasible", 0)}/{row["models"]}</td></tr>''')
    lp = table(t('Netlib · LP', 'Netlib · 线性规划'), t(('Method', 'Optimal'), ('方法', '最优')), lp_rows)
    mip = table(t('MIPLIB · MILP', 'MIPLIB · 混合整数规划'),
                t(('Method', 'Feasible', '≤ 1%', 'Optimal', 'Infeasible'),
                  ('方法', '可行', '≤ 1%', '最优', '不可行')), mip_rows)
    extra_rows = []
    for mode, row in ((t('Default', '默认'), stages['38']), ('Hybrid', current['expanded_hybrid'])):
        cells = ''.join(f'<td>{row[k]}/{row["references"] if k=="near" else row["models"]}</td>'
                        for k in ('bounded', 'feasible', 'near', 'optimal', 'infeasible'))
        extra_rows.append(f'<tr><th scope="row">{mode}</th>{cells}</tr>')
    extra = table(t('v38 · 31 additional MILPs', 'v38 · 新增 31 道混合整数规划题'),
                  t(('Mode', 'Finite bound', 'Feasible', '≤ 1%', 'Optimal', 'Infeasible'),
                    ('模式', '有限下界', '可行', '≤ 1%', '最优', '不可行')), extra_rows)
    goals = data['near_copt']
    lp_goal, feasible_goal, quality_goal = (
        goals[k] for k in ('lp_optimal', 'mip_feasible', 'mip_within_1pct'))
    decision = (t('Default search met all three targets.', '默认搜索三项均达标。')
                if data['reached']['default'] else
                t('Default search missed at least one target.', '默认搜索仍有项目未达标。'))
    return f'''<h3 id="mps-comparison">{t('10 seconds on models COPT ran', '只比较 COPT 实际运行的题 · 10 秒')}</h3>
      <p>{t('The CLI checks solutions and proofs exactly. COPT 9.0.1 reported numerical results in an earlier run on the same machine. All inputs were known.',
            'CLI 精确核验解和证明。COPT 9.0.1 的数据来自同机较早一次实验，均为求解器自报的浮点结果。全部是已知题。')}</p>
      <div class="oa-pair oa-current"><div><div>{lp}</div>
        <p><b>{decision}</b> {t(f'The targets are 90% of each COPT count, rounded up. We need {lp_goal} LP proofs, {feasible_goal} MILPs with a feasible point and {quality_goal} MILPs within 1% of the reference.',
            f'目标按 COPT 三项题数的 90% 向上取整。线性规划需证明 {lp_goal} 题最优，混合整数规划需有 {feasible_goal} 题找到可行解，{quality_goal} 题距参考值不超过 1%。')}</p>
        <p>{t('We retain v25 LP results and retest all 38 MILPs. These counts establish neither speed nor performance on other models.',
            '本次对照沿用 v25 的线性规划成绩，复测全部 38 道混合整数规划题。这些题数无法说明速度差异或在其他模型上的表现。')}</p>
      </div><div><div class="oa-scroll">{mip}</div></div></div>
      <p class="oa-foot">{t('Only 36 of 38 MILPs have a reference cost. The 1% column counts results whose absolute error is at most 0.01 × max(1, |reference|). A proof of optimality requires a matching verified bound. The v34 rerun is the control for v35–v37. Only the hybrid rows use HiGHS integer search via <code>--hybrid</code>.',
           '38 道混合整数规划题中只有 36 道有参考值。1% 一栏统计绝对误差不超过 0.01 × max(1, |参考值|) 的题数。要证明最优，还须有与目标值相等的已核验界。v34 复测是 v35–v37 的对照。只有标为 hybrid 的行通过 <code>--hybrid</code> 启用了 HiGHS 整数搜索。')}
        {downloads(t, prefix)}</p>
      <h3 id="mps-expanded">{t('A separate test on larger models', '扩大规模后的独立测试')}</h3>
      <div class="oa-scroll">{extra}</div>
      <p class="oa-foot">{t('We selected the 31 additional models by size alone, outside the earlier 64-model panel. The 1% column uses the 30 models with published optima. We kept the four rejected models in the totals. A finite bound alone does not establish feasibility. This set has no COPT comparison.',
          '从此前计时的 64 题之外，仅按规模筛出 31 道新增模型。1% 一栏使用有公开最优值的 30 题。4 道拒读题仍保留在统计中。仅有有限下界无法说明存在可行解。此组没有 COPT 对照。')}
        <a href="{prefix}rsi-v38/expanded.csv">{t('Model list', '模型清单')} (CSV)</a></p>'''


def _challenge_evidence(t):
    data = challenge()
    n, groups, known = data['models'], data['groups'], data['known']
    labels = (
        ('quality', t('Solution within 1% of reference', '解距参考值 ≤ 1%'), known),
        ('point', t('Feasible solution', '可行解'), known),
        ('dual', t('Lower bound within 1% of reference', '下界距参考值 ≤ 1%'), known),
        ('bounded', t('Finite lower bound', '有限下界'), n),
        ('optimal', t('Optimal', '最优'), known),
        ('infeasible', t('Infeasible', '不可行'), n-known),
        ('closed', t('Optimal or infeasible', '最优或不可行'), n),
    )
    rows = []
    for field, label, total in labels:
        cells = ''.join(f'<td>{data[engine][field]}/{total}</td>' for engine in ('v38', 'v39', 'highs'))
        rows.append(f'<tr><th scope="row">{label}</th>{cells}</tr>')
    def difference(metric):
        delta = data['v39'][metric] - data['highs'][metric]
        if delta == 0:
            return t('the same number of models', '持平')
        unit = 'model' if abs(delta) == 1 else 'models'
        return t(f'{abs(delta)} {"more" if delta > 0 else "fewer"} {unit}',
                 f'{"多" if delta > 0 else "少"} {abs(delta)} 题')

    quality, feasible = difference('quality'), difference('point')
    return f'''<h3 id="round-39">v39 · {t('Default integer search against HiGHS', '默认整数搜索与 HiGHS 同题对照')}</h3>
      <p><strong>{_decision(t, data)}</strong> · {t(
          f'Diagnostic only. Compared with HiGHS, v39 came within 1% of the reference on {quality} and found feasible solutions on {feasible}.',
          f'仅作诊断。与 HiGHS 相比，v39 距参考值不超过 1% 的题数{quality}，有可行解的题数{feasible}。')}</p>
      <p>{t(f'We tested {n} models from {groups} groups. MIPLIB lists reference optima for {known} and marks {n-known} as infeasible. Each model had three cold starts with a 10-second limit per run. A model must qualify in all three runs.',
            f'本轮覆盖 {groups} 组共 {n} 题，MIPLIB 为 {known} 题公布了参考最优值，将 {n-known} 题标为不可行。每题冷启动 3 次，每次限时 10 秒。各项均须 3 次都达标才计入。')}
         {t('To pass, v39 must avoid reference conflicts, beat HiGHS on solutions within 1% and match or beat it on feasible solutions.',
            '通过条件是没有参考值冲突、距参考值不超过 1% 的题数严格多于 HiGHS，且找到可行解的题数至少持平。')}</p>
      <p>{t('One reference conflict stops acceptance. MIPLIB lists an optimum for <code>neos-1223462</code>. Adding 35 equations in its MPS file (R4081 through R4217, step 4) and substituting R4341–R4343 forces the integer sum of C1926 through C1960 to equal 6 × 0.333333333 = 1.999999998. v38 established infeasibility in three runs and v39 in one. The other two v39 runs returned a lower bound. The model stays in the denominator and neither version receives credit for that conclusion.',
            '有一道题的参考值冲突，按协议本轮无法通过验收。MIPLIB 为 <code>neos-1223462</code> 公布了最优值。将原始 MPS 中 R4081 到 R4217 每隔 4 行取一条，共 35 条等式相加，再代入 R4341–R4343，可得整数变量 C1926 到 C1960 的和等于 6 × 0.333333333 = 1.999999998。v38 三次都证明了不可行，v39 有一次证明不可行，另两次只给出下界。此题保留在分母中，两版均不计入不可行或已判定题数。')}</p>
      <div class="table-wrap"><table id="v39-comparison">
        <thead><tr><th scope="col">{t('Criterion', '指标')}</th><th scope="col">{t('v38 rerun', 'v38 复测')}</th>
        <th scope="col">{t('v39 default', 'v39 默认')}</th><th scope="col">HiGHS</th></tr></thead>
        <tbody>{''.join(rows)}</tbody>
      </table></div>
      <p>{t('v39 adds local search by flipping binary variables and uses LP relaxations to guide neighborhood search. Both CLI versions use HiGHS only for continuous relaxations. The CLI checks solutions and bounds exactly. The separate HiGHS run reports numerical results. This comparison applies to this panel and time limit.',
            'v39 增加了二元变量翻转搜索，并用线性松弛引导邻域搜索。两版 CLI 都只用 HiGHS 求连续松弛，解和界均经过精确核验。独立运行的 HiGHS 列采用求解器自报的数值结果。对照结论仅适用于本题组和时限。')}</p>'''


def _application_rows(t, data, engines):
    labels = (
        ('point', t('Feasible solution', '可行解')),
        ('bounded', t('Finite lower bound', '有限下界')),
        ('tight', t('Gap ≤ 1%', '上下界差距 ≤ 1%')),
        ('optimal', t('Optimal', '最优')),
    )
    rows = []
    for field, label in labels:
        cells = ''.join(f'<td>{data[engine][field]}/{data["models"]}</td>' for engine in engines)
        rows.append(f'<tr><th scope="row">{label}</th>{cells}</tr>')
    return ''.join(rows)


def _support_evidence(t):
    data = support()
    n, ties, costs = data['models'], data['v39_cost']['tie'], data['highs_cost']
    strength = json.loads((SUPPORT / 'strength.json').read_text())
    params, levels = strength['protocol'], strength['levels']
    interval, gcd, full = (levels[key]['rejected'] for key in ('interval', 'gcd', 'full'))
    false = levels['full']['false_deletions']
    return f'''<h3 id="round-40">v40 · {t('Integer equality pruning on synthetic models', '整数等式剪枝在合成题上的表现')}</h3>
      <p>{t(f'We generated {n} feasible models for a separate test outside MIPLIB. Each solver had two cold starts per model, with 10 seconds each. Both runs must qualify. The protocol sets no threshold for a win.',
            f'本轮独立生成 {n} 道已知可行的合成题，与 MIPLIB 真题分开统计。每个求解器每题冷启动两次，每次限时 10 秒。两次均达标才计入。实验未预设胜负门槛。')}</p>
      <div class="table-wrap"><table id="v40-comparison">
        <thead><tr><th scope="col">{t('Both runs', '两次均满足')}</th><th scope="col">v39</th>
        <th scope="col">v40</th><th scope="col">HiGHS</th></tr></thead>
        <tbody>{_application_rows(t, data, ('v39', 'v40', 'highs'))}</tbody>
      </table></div>
      <p>{t(f'Comparing the worse cost across two runs, v40 tied v39 on {ties} models. Where both v40 and HiGHS found solutions consistently, v40 had lower cost on {costs["win"]}, tied on {costs["tie"]} and cost more on {costs["loss"]}.',
            f'取两次中较高的成本比较，v40 与 v39 在 {ties} 题上持平。只看 v40 和 HiGHS 都稳定找到解的题，v40 的成本有 {costs["win"]} 题更低、{costs["tie"]} 题持平、{costs["loss"]} 题更高。')}
         {t('The CLI checks solutions and bounds exactly. HiGHS reports numerical results. Without external optima we compare each solver’s worst cost U and weakest lower bound L using |U − L| / max(1, |U|).',
            'CLI 精确核验解和界，HiGHS 自报数值结果。合成题没有外部参考最优值。对每个求解器，取较高成本 U 和较弱下界 L，按 |U − L| / max(1, |U|) 计算差距。')}</p>
      <p><b>{t('What the pruning removes', '剪枝能排除哪些取值')}</b>
         {t('For a bounded integer equality, v40 tries each binary value and asks whether the remaining terms can reach the required sum. It groups equal weights, tests divisibility and tracks reachable sums in a bitset. It keeps a choice if the computation hits its limit.',
            '对有界整数等式，v40 分别试取 0 和 1，检查剩余各项能否凑出所需的和。算法合并相同权重，检查整除性，再用位集记录可达的和。计算触及上限时保留尚未排除的取值。')}</p>
      <p><a href="rsi-v40/strength.json">{t('Single-row enumeration', '单行穷举')} (JSON)</a> · {t(
          f'We enumerated all assignments for up to {params["max_binary_slots"]} binary terms with weights {params["min_weight"]}–{params["max_weight"]}. Of {strength["queries"]:,} target sums tested, {strength["impossible"]:,} were unreachable. Interval checks ruled out {interval:,}, the stronger divisibility stage ruled out {gcd:,} and the full test ruled out {full:,} with {false:,} false exclusions. This measures pruning on one row. It cannot establish feasibility of the full model or a speedup.',
          f'对最多 {params["max_binary_slots"]} 个二元项、权重为 {params["min_weight"]} 至 {params["max_weight"]} 的所有组合，枚举全部赋值。共检查 {strength["queries"]:,} 个目标和，其中 {strength["impossible"]:,} 个不可达。单用区间能排除 {interval:,} 个，加入整除等检查后累计排除 {gcd:,} 个，完整算法累计排除 {full:,} 个，误删 {false:,} 个。这只衡量单行剪枝能力，无法据此断言整题可行或求解更快。')}</p>'''


def _recourse_evidence(t):
    data = recourse()
    n = data['models']
    costs = data['highs_cost']
    common = data['shared_vs_highs']
    typical = common['v41']['median_pct']
    maximum = common['v41']['worst_pct']
    old, new = (data[e]['median_ms']/1000 for e in ('v40', 'v41'))
    return f'''<h3 id="round-41">v41 · {t('Joint integer and continuous moves', '联合调整整数选择和连续用量')}</h3>
      <p><strong>{_decision(t, data)}</strong> · {t(
          f'All {n} new synthetic models had the same worst cost and weakest bound in v40 and v41. v41 retained the v40 default search. Use <code>--joint</code> on MPS models to enable the extra search tested here.',
          f'在 {n} 道新合成题上，v41 和 v40 逐题的最差成本、最弱下界全部相同。v41 保留了 v40 的默认搜索，求解 MPS 时加 <code>--joint</code> 可启用本轮测试的额外搜索。')}</p>
      <p>{t('The panel covers generator dispatch, network capacity, irrigation and media purchases. Each model has a known feasible plan and no external optimum. Each solver had two cold starts of 10 seconds per model.',
            '题组覆盖发电调度、网络容量、灌溉和广告采购。每题已知有可行方案，没有外部参考最优值。每个求解器每题冷启动两次，每次限时 10 秒。')}</p>
      <div class="table-wrap"><table id="v41-comparison">
        <thead><tr><th scope="col">{t('Both runs', '两次均满足')}</th><th scope="col">v40</th>
        <th scope="col">v41</th><th scope="col">HiGHS</th></tr></thead>
        <tbody>{_application_rows(t, data, ('v40', 'v41', 'highs'))}</tbody>
      </table></div>
      <p>{t(f'On {common["shared"]} shared successes, both versions had a median cost difference of {typical:.2f}% against HiGHS. With a relative tolerance of 10⁻⁶, v41 matched HiGHS on {costs["tie"]} models and cost {maximum:.2f}% more on backbone-4. The 1% row compares each solver’s worst cost with its own weakest lower bound. The CLI verifies exact certificates. HiGHS reports numerical results.',
            f'三方稳定交付的 {common["shared"]} 题中，两版相对 HiGHS 的成本差中位数都是 {typical:.2f}%。按 10⁻⁶ 相对容差比较，v41 有 {costs["tie"]} 题成本与 HiGHS 持平，backbone-4 高出 {maximum:.2f}%。表中的 1% 衡量每个求解器自身的最差成本与最弱下界之间的差距。CLI 精确核验证书，HiGHS 自报数值结果。')}
         {t(f'The median of per-model median times rose from {old:.2f} s to {new:.2f} s across separate sessions. Timings are indicative.',
            f'逐题中位时间的中位数从 {old:.2f} 秒升至 {new:.2f} 秒，分批测得的时间仅供参考。')}</p>
      <p><b>{t('What would count as progress', '怎样才算进步')}</b> · {t(
          'The frozen rule requires lower costs in at least two families, more wins than losses against v40, a nonpositive median change and no increase above 1%. Each previous plan, finite bound, tight gap and optimality result must still qualify on the same model. HiGHS is a separate comparison.',
          '预先约定至少两类题有成本下降，对 v40 胜多于负，成本变化中位数不为正，单题涨幅不超过 1%。原先有方案、有限下界、差距不超过 1% 或已判最优的题，须逐题保住相应指标。HiGHS 单独对照。')}</p>
      <p><b>{t('What the algorithm proves', '算法能证明什么')}</b> · {t(
          'Within a block, the search merges partial choices with identical remaining row activities and keeps the lowest cost. If each residual row contains at most one adjustable variable, each bounded response can be optimized at a feasible endpoint. Lean proves optimality for exhaustive block search under these conditions. Truncation and LP refits can propose plans, with no global optimality guarantee.',
          '在局部变量组内，剩余约束中各行贡献完全相同的部分方案只保留最便宜的一个。若剩余每行至多含一个待调变量，且每个变量都有上下界，可在可行区间端点取到最低成本。Lean 证明了满足条件且搜索完整时的局部最优性。截断搜索和线性松弛重算用量只产生候选方案，不能据此断言全局最优。')}</p>'''


def _tree_evidence(t):
    data = tree()
    n = data['models']
    gaps = data['median_gap_pct']
    old, new, peer = (data[e]['median_ms']/1000 for e in ('v42', 'v43', 'highs'))
    with (DIRECTORY.with_name('rsi-v43') / 'external.csv').open(newline='') as stream:
        remaining = [r for r in csv.DictReader(stream) if r['v43_optimal'] == '0']
    if len(remaining) != 1 or remaining[0]['name'] != 'mknap1-6':
        raise ValueError('Review the remaining v43 proof gap')
    profit, ceiling = (-int(remaining[0][k]) for k in ('v43_upper', 'v43_lower'))
    proof = 'https://github.com/SMU-DIGA/optimize-anything/blob/main/proofs/OptimizeProofs/TreeBound.lean'
    return f'''<h3 id="round-43">v43 · {t('Verified branch-and-cut on OR-Library', '在 OR-Library 上检验分支切割树')}</h3>
      <p><strong>{_decision(t, data)}</strong> · {t(
          f'Both CLI versions reached all {n} published optima. The tree raised the number of exact optimality proofs from {data["v42"]["optimal"]} to {data["v43"]["optimal"]}. The median certified gap fell from {gaps["v42"]:.2f}% to {gaps["v43"]:.2f}%.',
          f'两版 CLI 在全部 {n} 题上都达到了公开参考最优值。分支切割树把精确证明最优的题数从 {data["v42"]["optimal"]} 提高到 {data["v43"]["optimal"]}，可证明差距的中位数从 {gaps["v42"]:.2f}% 降至 {gaps["v43"]:.2f}%。')}</p>
      <p>{t('We tested three public groups from OR-Library for the first time in this project. They cover capacitated warehouse location, generalized assignment and multidimensional knapsack. The trial compared the v42 default, the frozen v43 candidate with <code>--tree</code> and standalone HiGHS. HiGHS reports numerical results. The sample is too small to establish performance on large, general MILPs.',
            '本项目首次测试 OR-Library 中的三组公开题，涉及有容量限制的仓库选址、广义指派和多维背包。对照组为 v42 默认模式、加 <code>--tree</code> 的 v43 冻结候选版和独立运行的 HiGHS。HiGHS 按数值容差报告。样本较小，难以据此推断大型通用整数规划的表现。')}</p>
      <p>{t('To isolate the effect of the tree, compare a default solve with <code>--no-tree</code> on the same MPS model.',
            '在同一份 MPS 模型上，可以用 <code>--no-tree</code> 跳过树搜索，与默认求解结果比较。')}</p>
      <div class="table-wrap"><table id="v43-comparison">
        <thead><tr><th scope="col">{t('Both runs', '两次均达标')}</th><th scope="col">v42</th>
        <th scope="col">v43</th><th scope="col">HiGHS</th></tr></thead>
        <tbody>{_application_rows(t, data, ('v42', 'v43', 'highs'))}</tbody>
      </table></div>
      <p>{t(f'One proof remains open. On <code>mknap1-6</code> the plan earned the published profit of {profit:,}, but the certificate only ruled out profits above {ceiling:,}.',
            f'还有一题未证明最优。在 <code>mknap1-6</code> 上，方案收益达到公开参考值 {profit:,}，证书只能排除收益超过 {ceiling:,} 的方案。')}</p>
      <p>{t(f'The median of per-model median times was {old:.2f} s for v42, {new:.2f} s for v43 and {peer:.2f} s for HiGHS. Different sessions make these times indicative. For each engine we measure the gap between its worst cost and weakest bound across the two runs.',
            f'逐题中位时间的中位数为 v42 的 {old:.2f} 秒、v43 的 {new:.2f} 秒和 HiGHS 的 {peer:.2f} 秒。各批次运行时段不同，时间仅供参考。差距按各引擎两次运行中的较高成本和较弱下界计算。')}</p>
      <p>{t('The frozen rule required stronger bounds in at least two groups, more gains than losses, a lower median gap, and no cost increase above 1%. Each earlier success in the table had to survive on the same model. Certificates had to replay without conflicts with other results or reference values. The CLI now runs the tree by default on eligible MPS inputs when time remains.',
            '预设规则要求至少两类题的下界有改善、改善题数多于退步、差距中位数下降、单题成本涨幅不超过 1%，并逐题保留表中原有的达标项。证书须通过复验，结果不得与其他记录或参考值矛盾。通过验收后，CLI 对符合条件且仍有时间的 MPS 模型默认启用这项搜索。')}</p>
      <p>{t(f'Of {2*n} v43 runs, {data["tree_trials"]} exported a tree certificate and {data["multi_level_trials"]} used at least two levels of branching. The deepest proof had {data["max_proof_depth"]} splits along one path. These counts describe the exported evidence. Search can visit additional nodes.',
            f'v43 的 {2*n} 次运行中，{data["tree_trials"]} 次导出了树形证书，其中 {data["multi_level_trials"]} 次至少分支两层。最深的证明沿一条路径分支 {data["max_proof_depth"]} 次。这些数字只统计导出的证据，搜索可能访问更多节点。')}</p>
      <p><a href="{proof}">{t('Lean proof', 'Lean 证明')}</a> · {t(
          'For any valid global cuts, each integer solution must follow one side of every split. Replay checks both sides, discards branches with verified contradictions and takes the weakest remaining bound. If search stops, every surviving leaf needs a checked price witness on its path. The proof covers the mathematical replay rules. Full program equivalence remains open.',
          '在全局割有效的前提下，每个整数解在每次分支时都必定落入其中一侧。复验检查两侧，排除已证明矛盾的分支，取余下分支中最弱的下界。搜索提前停止时，每个尚未排除的叶节点都须在自身或祖先处有通过核验的对偶价格。定理覆盖数学复验规则，完整程序等价仍待证明。')}</p>'''


def _cover_evidence(t):
    data = cover()
    before, after = (data[e]['median_gap_pct'] for e in ('v41', 'v42'))
    base = DIRECTORY.with_name('rsi-v42')
    ab = json.loads((base/'ablation.json').read_bytes())['all']
    old = json.loads((base/'public.json').read_bytes())['all']
    starts = json.loads((base/'starts.json').read_bytes())['mixed']
    changes = ' → '.join(f'{ab[s]["median_gap_pct"]:.2f}%' for s in ('v41', 'single', 'aggregate', 'split'))
    return f'''<h3 id="round-42">v42 · {t('Certified lower bounds for linked flows', '开关与流量联动的可核验下界')}</h3>
      <p><strong>{_decision(t, data)}</strong> · {t(
          f'The default CLI tightened {data["v41_bound"]["win"]} bounds across three of four new application groups. Median gap fell from {before:.2f}% to {after:.2f}%. All plan costs tied v41.',
          f'默认 CLI 在四组新应用中有三组收紧了下界，合计 {data["v41_bound"]["win"]} 题。差距中位数从 {before:.2f}% 降至 {after:.2f}%。方案成本逐题与 v41 持平。')}</p>
      <div class="table-wrap"><table id="v42-comparison">
        <thead><tr><th>{t('Both runs', '两次均达标')}</th><th>v41</th><th>v42</th><th>HiGHS</th></tr></thead>
        <tbody>{_application_rows(t, data, ('v41', 'v42', 'highs'))}</tbody>
      </table></div>
      <p>{t('The frozen test required stronger bounds on more cases than losses, gains in at least two groups, a lower median gap and no cost increase above 1%. Each earlier success in the table had to survive. HiGHS reports numerical results.',
            '预设规则要求下界改善多于退步，覆盖至少两类题，差距中位数下降，单题成本涨幅不超过 1%，并逐题保留表中各项成功记录。HiGHS 按数值容差报告。')}</p>
      <p>{t('Lean proves the rounding rule and how valid cuts combine with dual prices. Replay reconstructs each cut from the original rows, checks both sides of any split and keeps the weaker of the two child bounds. Model parsing and end-to-end program equivalence remain open.',
            'Lean 证明了舍入规则，以及如何用对偶价格组合有效不等式。复验从原始行重建每条不等式，若有分支则两边都检查并取较弱下界。模型解析和完整程序等价仍未证明。')}</p>
      <p>{t(f'With costs fixed on {ab["models"]} earlier cases, median gaps for the baseline, single rows, row aggregation and a further split were {changes}. These variants used different amounts of work.',
            f'固定 {ab["models"]} 道旧题的成本，从基线到单行舍入、合并多行、再加一次分支，中位差距依次为 {changes}。三种方法的求解次数不同。')}</p>
      <p>{t(f'On {old["models"]} earlier MIPLIB models the component applied to {old["eligible"]}, tightened {old["outcomes"]["stronger"]} bounds and added one. A separate equal-budget multi-start trial on 12 earlier models gave {starts["wins"]} win, {starts["ties"]} ties and {starts["losses"]} losses. It stays experimental.',
            f'在 {old["models"]} 道 MIPLIB 旧题中，组件适用 {old["eligible"]} 题，改善 {old["outcomes"]["stronger"]} 题下界并新增 1 题下界。另在 12 道旧题上均分搜索预算给两个起点，{starts["wins"]} 胜 {starts["ties"]} 平 {starts["losses"]} 负，暂不启用。')}</p>'''


def _adaptive_evidence(t):
    levels = _levels()
    data = adaptive()
    source = DIRECTORY.with_name('rsi-v53')
    pricing = json.loads((source / 'pricing.json').read_text())
    package = json.loads((source / 'package.json').read_text())
    for summary, names in ((pricing, ('pricing46.csv', 'pricing47.csv', 'pricing-trials.jsonl.gz')),
                           (package, ('package.csv', 'package-trials.jsonl.gz'))):
        if not summary['diagnostic_only'] or any(
                sha256((source / name).read_bytes()).hexdigest() != summary['sha256'][name]
                for name in names):
            raise ValueError('Review the v53 component experiments')
    price, repair = pricing['v46']['all'], pricing['v47']['history']
    cap = levels['48']
    shortcut = levels['49']
    extras = {
        44: t('The diagnostic ran each stage once with at most 255 LP calls per model. Sixteen familiar OR-Library models start with earlier evidence. Eight constructed models start without a plan or bound. Improvements on these cases require a separate test on new inputs.',
              '各阶段每题测一次，最多调用 LP 255 次。16 道 OR-Library 旧题沿用先前证据，8 道构造题不提供初始解或下界。诊断组的改善还需在新题上检验。'),
        45: t(f'The search used {levels["45"]["probes"]} additional child probes. These count against the same LP limit.',
              f'额外试探了 {levels["45"]["probes"]} 个子节点，求解时占用同一个 LP 预算。'),
        46: t(f'In a separate test of {price["calls"]} pricing calls across {price["trees"]} archived trees, the sum of per-tree median times fell from {price["v43_ms"]:.0f} to {price["v46_ms"]:.0f} ms. This measures pricing alone.',
              f'另测 {price["trees"]} 棵归档树上的 {price["calls"]} 次定价。逐树计时取中位数后加总，从 {price["v43_ms"]:.0f} 毫秒降至 {price["v46_ms"]:.0f} 毫秒。这只衡量定价环节。'),
        47: t(f'Of {repair["optimal_lp"]} solved relaxations in a separate test, the number yielding finite bounds rose from {repair["finite"]["legacy_best"]} to {repair["finite"]["v47_best"]}. Each box was priced independently.',
              f'单独对 {repair["optimal_lp"]} 个已求解的松弛问题定价，不沿用祖先下界。能核验出有限下界的从 {repair["finite"]["legacy_best"]} 个增至 {repair["finite"]["v47_best"]} 个。'),
        48: t(f'The dive found a plan in {cap["dive_found"]} cases. Across all methods, models with a plan rose from {levels["47"]["plans"]} to {cap["plans"]}.',
              f'舍入搜索在 {cap["dive_found"]} 题上找到了可行解。合计所有方法，有解的题数从 {levels["47"]["plans"]} 增至 {cap["plans"]}。'),
        49: t(f'This panel had {shortcut["conflicts"]} single-row contradictions and {shortcut["repriced"]} early closures from reusing a price.',
              f'本组出现 {shortcut["conflicts"]} 次单行反证，复用定价提前结束了 {shortcut["repriced"]} 个子节点。'),
        50: t(f'The tree added {levels["50"]["cycles"]} odd-cycle cuts.',
              f'搜索树加入 {levels["50"]["cycles"]} 条奇环割。'),
        51: t(f'The tree added {levels["51"]["parity"]} more cuts via elimination. The additional proofs came from constructed models.',
              f'通过消元加入 {levels["51"]["parity"]} 条割。新增的最优证明来自构造题。'),
        52: t('A Lean counterexample explains why keeping the earlier tree matters. A valid cut raises the root bound from 5.2 to 7.6 but changes which variable is most fractional. After a single split the bound falls from 9.2 to 8.4.',
              'Lean 中的反例说明了为什么要保留前一棵树。有效割让根下界从 5.2 提高到 7.6，却改变了距整数最远的变量。若只允许分支一次，最终下界从 9.2 降到了 8.4。'),
        53: t('The diagnostic counts below cover the tree alone. The new public panel tests the complete CLI.',
              '下列诊断只统计搜索树。另用公开新题测试完整 CLI。'),
    }
    sections = []
    for i, (title, method) in _adaptive_stages(t).items():
        row = levels[str(i)]
        prev = levels[str(i-1)]
        result = t(f'Tree diagnostic · Optima proved {prev["closed"]} → {row["closed"]} / {row["n"]}. Plans {row["plans"]}. LP calls {row["lp_calls"]}.',
                   f'树搜索诊断 · 证明最优 {prev["closed"]} → {row["closed"]} / {row["n"]} 题。{row["plans"]} 题有解，调用 LP {row["lp_calls"]} 次。')
        sections.append(f'''<h3 id="round-{i}">v{i} · {title}</h3>
          <p>{method} {extras[i]}</p><p><b>{result}</b></p>''')
    n = data['models']
    old, new, peer = (data[e] for e in ('v43', 'v53', 'highs'))
    mean = data['mean_gap_pct']
    times = data['paired_timing']
    mip = package['by_panel']['miplib']
    return f'''{''.join(sections)}
      <p><strong>{_decision(t, data)}</strong> · {t(
          f'On {n} new OR-Library models, v53 matched all v43 costs and improved {data["v43_bound"]["win"]} bounds. Both gains came from multidimensional knapsack. The frozen rule required improvements in at least two families. Only one family had any unproved v43 cases. The default remains v43.',
          f'在 {n} 道 OR-Library 新题上，v53 与 v43 的成本逐题相同，改善了 {data["v43_bound"]["win"]} 题下界。改善都来自多维背包。预先规定至少两类题要有改善，但 v43 只有这一类题尚未全部证明最优。默认策略仍为 v43。')}</p>
      <div class="table-wrap"><table id="v53-comparison">
        <thead><tr><th scope="col">{t('Both runs', '两次均达标')}</th><th scope="col">v43</th>
        <th scope="col">v53</th><th scope="col">HiGHS</th></tr></thead>
        <tbody>{_application_rows(t, data, ('v43', 'v53', 'highs'))}</tbody>
      </table></div>
      <p>{t(
          f'Each solver had 10 seconds per run, twice per model on one thread. The CLI checks exact evidence. HiGHS reports numerical optima. On the {n} shared models the mean gap moved from {mean["v43"]:.6f}% to {mean["v53"]:.6f}%. HiGHS reached {peer["mean_gap_pct"]:.6f}%. The gap uses the worse cost and weaker bound over both runs.',
          f'每个求解器每题单线程运行两次，每次 10 秒。CLI 核验精确证据，HiGHS 按数值容差报告最优。在共同的 {n} 题上，平均差距从 {mean["v43"]:.6f}% 降至 {mean["v53"]:.6f}%，HiGHS 为 {peer["mean_gap_pct"]:.6f}%。逐题使用两次中较差的成本和较弱的下界。')}</p>
      <p>{t(
          f'Against HiGHS, v53 tied on {data["highs_cost"]["tie"]} costs and lost on {data["highs_cost"]["loss"]}. Its worst deficit was {data["highs_delta"]["worst_pct"]:.2f}%. Bounds tied on {data["highs_bound"]["tie"]} models and were weaker on {data["highs_bound"]["loss"]}. The next target is the {n-new["optimal"]} unresolved knapsacks.',
          f'与 HiGHS 相比，v53 的成本有 {data["highs_cost"]["tie"]} 题持平、{data["highs_cost"]["loss"]} 题落后，最大差距 {data["highs_delta"]["worst_pct"]:.2f}%。下界有 {data["highs_bound"]["tie"]} 题持平、{data["highs_bound"]["loss"]} 题较弱。下一步要解决仍未证明最优的 {n-new["optimal"]} 道多维背包题。')}</p>
      <p>{t(
          f'The medians across models were {old["median_ms"]:.0f} ms for v43, {new["median_ms"]:.0f} ms for v53 and {peer["median_ms"]:.0f} ms for HiGHS. Comparing each model separately, v53 was faster than v43 on {times["v43"]["faster"]}/{n} and faster than HiGHS on {times["highs"]["faster"]}/{n}. The median v53/v43 time ratio was {times["v43"]["median_ratio"]:.2f}. This timing comparison was added after scoring and uses separate sessions.',
          f'跨题耗时中位数为 v43 的 {old["median_ms"]:.0f} 毫秒、v53 的 {new["median_ms"]:.0f} 毫秒和 HiGHS 的 {peer["median_ms"]:.0f} 毫秒。逐题比较，v53 只在 {times["v43"]["faster"]}/{n} 题快于 v43，在 {times["highs"]["faster"]}/{n} 题快于 HiGHS。逐题耗时比 v53/v43 的中位数为 {times["v43"]["median_ratio"]:.2f}。这项计时对照在评分后补充，各批次运行时段不同。')}</p>
      <p>{t(
          f'A separate package rerun on {mip["models"]} earlier MIPLIB models also showed regressions. Relative to archived v43 runs, {mip["bound"]["win"]} bounds improved, {mip["bound"]["loss"]} weakened and {mip["cost"]["loss"]} plan cost worsened. This was one run per model.',
          f'另在 {mip["models"]} 道 MIPLIB 旧题上逐题复测打包版一次。相较于归档的 v43 结果，{mip["bound"]["win"]} 题下界改善，{mip["bound"]["loss"]} 题下界变差，还有 {mip["cost"]["loss"]} 题可行解成本上升。')}</p>'''


def evidence(lang):
    def t(en, zh):
        return en if lang == 'en' else zh

    data = study()
    hybrid = data['retests']['hybrid']
    control = data['retests']['30']
    current = data['comparison']
    latest, expanded = current['hybrid'], current['expanded_hybrid']
    larger = data['stages']['38']
    runs = data['trial_counts']
    sections = []
    for i, (title, description) in _rounds(t).items():
        row = data['stages'][str(i)]
        n, opt, gains = row['models'], row['optimal'], row['improved']
        result = t(f'{opt}/{n} proved optimal', f'{opt}/{n} 题证明最优')
        if 26 <= i <= 37:
            feasible, near = row['feasible'], row['near']
            result += t(f', {feasible}/{n} feasible, {near}/36 within 1% of the reference',
                        f'，{feasible}/{n} 题有可行解，{near}/36 题距参考值不超过 1%')
        if i >= 35:
            result += t(f', {row["infeasible"]}/{n} proved infeasible, {row["bounded"]}/{n} finite bounds',
                        f'，{row["infeasible"]}/{n} 题证明不可行，{row["bounded"]}/{n} 题有有限下界')
        if i == 38:
            result += t(f', {row["feasible"]}/{n} feasible', f'，{row["feasible"]}/{n} 题有可行解')
        else:
            result += ' · ' + t(f'{gains} improved', f'{gains} 题改善')
        sections.append(f'''<h3 id="round-{i}">v{i} · {title}</h3>
          <p>{description}</p><p><strong>{_decision(t, row)}</strong> · {result}</p>''')
    return f'''<section class="v5-result" id="mps-release">
      <h2>{t('Sparse MPS in the release CLI', 'Release 命令行中的稀疏 MPS 求解')}</h2>
      <p>{t('The MPS mode needs Python and HiGHS 1.10.0. Default searches use HiGHS for continuous relaxations. Only <code>--hybrid</code> enables its integer search. Every claimed solution and bound must pass exact checks on the original model.',
          'MPS 模式需要 Python 与 HiGHS 1.10.0。默认搜索用 HiGHS 求连续松弛。只有指定 <code>--hybrid</code> 才启用 HiGHS 整数搜索。所有解和界都须在原始模型上通过精确核验。')}</p>
      <p>{t('The CLI comparisons below allow 10 seconds per run through v57 and 30 seconds for the v59 and v60 Netlib comparisons. Time includes cold startup, reading, search, internal checks and export on one thread. External replay is separate. LPs, the synthetic v40–v42 panels and both OR-Library panels require two runs. Earlier MIPLIB regression panels required three runs. Full MIPLIB runs from v56 onward require two. Quality uses the worst verified cost across runs. On the 38-model panel, only the 36 models with a reference cost enter the 1% comparison.',
          '下列 CLI 对照截至 v57 每次限时 10 秒，v59 和 v60 的 Netlib 对照每次限时 30 秒。单线程计时包括冷启动、读取、搜索、内部核验和导出。外部复验另计。线性规划、v40 至 v42 三组合成题和两组 OR-Library 公开题需两次达标。早期 MIPLIB 回归组要求三次达标，从 v56 起的全量终评要求两次。质量按最差一次核验成本计。在 38 题的回归组中，只有 36 道有参考值的题参与 1% 比较。')}</p>
      <p>{t(f'In v38 we ran 414 trials across 38 known models and 31 additional ones. The CLI rejected the input in {runs["rejected"]} trials and {runs["timeouts"]} timed out. All trials count. Each mode had three concurrent queues. The LP results come from v25.',
          f'v38 在 38 道已知题和 31 道新增题上共运行 414 次，其中 {runs["rejected"]} 次拒绝读取输入，{runs["timeouts"]} 次超时，全部计入统计。两种模式各有三个并行队列。线性规划沿用 v25 成绩。')}</p>
      {''.join(sections)}
      <p>{t(f'The v30 control rerun found {control["feasible"]}/38 feasible solutions, with {control["near"]}/36 within 1% of the reference and {control["optimal"]} verified optima. We counted the v32 gains against this rerun.',
            f'v30 对照复测有 {control["feasible"]}/38 题得到可行解，{control["near"]}/36 题距参考值不超过 1%，{control["optimal"]} 题证明最优。v32 的改善题数以这次复测为基线。')}</p>
      <p><b>v34 hybrid</b> · {t(f'The separate <code>--hybrid</code> rerun found {hybrid["feasible"]}/38 feasible solutions, {hybrid["near"]}/36 within 1% and {hybrid["optimal"]} verified optima. It counts as a comparison within v34.',
            f'单独复测 <code>--hybrid</code> 后，{hybrid["feasible"]}/38 题有可行解，{hybrid["near"]}/36 题距参考值不超过 1%，{hybrid["optimal"]} 题证明最优。这次复测只作 v34 轮内对照。')}</p>
      <p><b>{t('Latest hybrid', '本次 hybrid')}</b> · {t(f'On the original 38 MILPs the separate run found {latest["feasible"]} feasible solutions and proved {latest["optimal"]} optimal and {latest["infeasible"]} infeasible. We used a fresh v34 control for the default search.',
            f'原有 38 题中，混合模式单独复测得到 {latest["feasible"]} 个可行解，证明 {latest["optimal"]} 题最优、{latest["infeasible"]} 题不可行。默认搜索以 v34 复测为对照。')}</p>
      <p><b>v38 hybrid</b> · {t(f'The MILP limits rose from 3,072 columns and 6,144 rows to 8,192 columns and 16,384 rows. On the 31 additional models the hybrid run found {expanded["feasible"]} feasible solutions and {expanded["bounded"]} finite lower bounds. Of {larger["references"]} models with a published optimum, {larger["near"]} were within 1% in default mode and {expanded["near"]} in hybrid mode. These cases are scored separately.',
            f'混合整数规划规模上限从 3,072 列、6,144 行放宽到 8,192 列、16,384 行。新增的 31 题中，混合模式有 {expanded["feasible"]} 题找到可行解，{expanded["bounded"]} 题得到有限下界。已公布最优值的 {larger["references"]} 题中，默认模式有 {larger["near"]} 题、混合模式有 {expanded["near"]} 题距参考值不超过 1%。新增题单独计分。')}</p>
      {_challenge_evidence(t)}
      {_support_evidence(t)}
      {_recourse_evidence(t)}
      {_cover_evidence(t)}
      {_tree_evidence(t)}
      {_adaptive_evidence(t)}
      {_core_evidence(t)}
      {_batch_evidence(t)}
      {_miplib_evidence(t)}
      {_projection_evidence(t)}
      {_netlib_evidence(t)}
      {_equitable_evidence(t)}
      {_server_evidence(t)}
      <p>{downloads(t, '')}</p>
    </section>'''
