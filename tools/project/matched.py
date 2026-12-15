"""Render the same-machine comparison from its complete, validated run journal."""
from collections import defaultdict
import csv
from html import escape
from io import StringIO
from statistics import median

from scaling.matched_replay import validate
from scaling import round4

ENGINES = ('product', 'v3', 'copt', 'highs')


def results(path):
    meta, rows = validate(path)
    if (meta['solvers'] != {'coptpy': '9.0.1', 'highspy': '1.10.0'}
            or meta['platform'] != 'macOS-15.7.9-arm64-arm-64bit'):
        raise ValueError('Review the machine and solver labels')
    groups = defaultdict(list)
    for row in rows:
        groups[row['name'], row['engine']].append(row)
    # Keep the bilingual interpretation in sync with the runs. Reference
    # matching and an engine's stopping status are independent outcomes.
    for key, expected in zip(ENGINES, ((3, 1, 1), (3, 2, 1), (11, 8, 8), (11, 7, 7))):
        series = [groups[name, key] for name in meta['models']]
        covered = sum(grade(s) != 'miss' for s in series)
        matched = sum(grade(s) == 'hit' for s in series)
        optimal = sum(all(r['status'] in ('optimal', 'optimal_candidate') for r in s) for s in series)
        if (covered, matched, optimal) != expected:
            raise ValueError(f'Review the matched results for {key}')
    shared = [name for name in meta['models'] if all(grade(groups[name, k]) == 'hit' for k in ENGINES)]
    if shared != ['netlib-sc105']:
        raise ValueError('Review the shared reference matches')
    return meta['models'], groups


def summary_csv(path, validator=validate):
    """Flatten the public journal without duplicating large primal vectors."""
    meta, rows = validator(path)
    output = StringIO()
    keys = ('name engine repeat order status elapsed_s reference reference_tolerance objective '
            'checked_objective reference_hit max_violation bound nodes iterations claim '
            'proof_sha256 mps_sha256').split()
    writer = csv.DictWriter(output, fieldnames=keys, extrasaction='ignore', lineterminator='\n')
    writer.writeheader()
    for row in rows:
        writer.writerow({**meta['models'][row['name']], **row})
    return output.getvalue()


def grade(runs):
    if all(r.get('reference_hit') for r in runs):
        return 'hit'
    if all('checked_objective' in r for r in runs):
        return 'feasible'
    return 'miss'


def names(lang):
    return ('Product' if lang == 'en' else '产品版', 'RSI v3', 'COPT 9.0.1', 'HiGHS 1.10.0')


def round4_results(path, previous):
    """Link the two-version replay to the published matched panel."""
    models, original = previous
    meta, records = round4.validate(path)
    if models != meta['models'] or meta['platform'] != 'macOS-15.7.9-arm64-arm-64bit':
        raise ValueError('Review the matched models or machine')
    groups = defaultdict(list)
    for row in records:
        groups[row['name'], row['engine']].append(row)

    def outcomes(rows):
        keys = ('status', 'claim', 'objective', 'checked_objective', 'reference_hit', 'converted_sha256')
        return {tuple(r.get(k) for k in keys) for r in rows}

    for name in models:
        before, after = groups[name, 'v3'], groups[name, 'v4']
        if outcomes(before) != outcomes(original[name, 'v3']) or len(outcomes(after)) != 1:
            raise ValueError(f'Review the replay on {name}')
        if name in ('gen-ip002', 'gen-ip054'):
            expected = -4595.5350893 if name == 'gen-ip002' else 7366.682710761
            if (grade(before) != 'miss' or grade(after) != 'feasible'
                    or after[0]['checked_objective'] != expected or after[0]['status'] != 'arithmetic_limit'):
                raise ValueError(f'Review the recovered integer point on {name}')
        elif outcomes(before) != outcomes(after):
            raise ValueError(f'Review the v4 outcome on {name}')
    return groups


def scoreboard(data, replay, lang):
    def t(en, zh):
        return en if lang == 'en' else zh

    models, groups = data
    labels = dict(hit=t('Reached reference', '达到参考值'), feasible=t('Other feasible', '其他可行解'),
                  miss=t('No checked point', '未取得核验解'))
    rows = []
    entries = list(zip(ENGINES, names(lang)))
    entries.insert(2, ('v4', 'RSI v4'))
    for key, label in entries:
        source = replay if key == 'v4' else groups
        marks = [grade(source[name, key]) for name in models]
        cells = ''.join(f'<i class="{mark}" title="{name} · {labels[mark]}"></i>'
                        for name, mark in zip(models, marks))
        rows.append(f'<div class="match-row"><span>{label}</span><div aria-hidden="true">{cells}</div>'
                    f'<b>{len(marks) - marks.count("miss")}</b><b>{marks.count("hit")}</b></div>')
    legend = ''.join(f'<span><i class="{key}"></i>{label}</span>' for key, label in labels.items())
    return f'''<article>
    <div class="eyebrow">{t('Commercial solver · Same machine', '商业求解器对照 · 同机实测')}</div>
    <h2>{t('Round 4 · Checked solutions on 5 of 11 vs COPT’s 11', '第 4 轮 · 核验可行解从 3 题增至 5 题，COPT 为 11 题')}</h2>
    <p>{t('Experimental v4 recovered two integer solutions. It still missed six linear models. We used the same 4 MIPLIB and 7 Netlib files, one solver thread and 10 seconds per attempt. Each metric requires four passes.', '实验版 v4 多找回 2 道整数题的可行解，仍有 6 道线性题没有结果。相同的 4 道 MIPLIB 题和 7 道 Netlib 题，每次单求解线程，限时 10 秒。每项指标均要求同一题 4 次都通过。')}</p>
    <div class="match-board">
      <div class="match-row"><span>{t('Solver', '求解器')}</span><div>{t('11 files', '11 个模型')}</div><span>{t('Feasible', '可行')}</span><span>{t('Matched', '达标')}</span></div>
      {''.join(rows)}
      <div class="match-legend">{legend}</div>
    </div>
    <p class="takeaway">{t('<strong>Two reference matches for v4, eight for COPT.</strong> Both new points missed the minimum. Only SC105 has a Rust optimality proof on this panel.', '<strong>v4 有 2 题达到参考值，COPT 有 8 题。</strong>新增的两个可行解都没有达到最小值。这组题中仅 SC105 有 Rust 最优证书。')}</p>
    <p class="note">{t('Each square is one model. We retested v3 and v4 separately. COPT and HiGHS results come from the earlier four-way run. Only 4 of 240 MIPLIB models fit the size limits.', '每格一题。v3 与 v4 单独复测，COPT 和 HiGHS 沿用上轮四方结果。MIPLIB 2017 的 240 题仅 4 题符合尺寸上限。')}</p>
    <div class="impact-links"><a href="#round-6">{t('Round 6 comparison', '第 6 轮同机对照')} ↑</a><a href="#round-4">{t('88 new attempts', '本轮 88 次测试')} ↓</a><a href="#earlier">{t('Earlier 176 attempts', '上轮 176 次测试')} ↓</a></div>
  </article>'''


def detail_table(data, lp, lang, replay=None):
    def t(en, zh):
        return en if lang == 'en' else zh

    models, groups = data
    labels = names(lang)
    engines = ENGINES
    if replay is not None:
        groups = {**groups, **replay}
        labels = ('RSI v3', 'RSI v4', *labels[2:])
        engines = ('v3', 'v4', 'copt', 'highs')
    stops = {'time_limit': t('Time limit', '到时限'), 'wall_limit': t('Wall limit', '硬时限'),
             'arithmetic_limit': t('Arithmetic limit', '算术上限'), 'import_error': t('Import failed', '无法导入'),
             'iteration_limit': t('LP limit', '迭代上限'), 'node_limit': t('Node limit', '节点上限'),
             'optimal': t('Numeric optimum', '数值最优'), 'optimal_candidate': t('Exact proof', '精确最优证书')}

    def slot(name, key, label):
        runs = groups[name, key]
        times = median(r['elapsed_s'] for r in runs)
        values = [r['checked_objective'] for r in runs if 'checked_objective' in r]
        status = ' / '.join(stops[s] for s in sorted({r['status'] for r in runs}))
        estimate = '—' if not values else f'{median(values):,.8f}'.rstrip('0').rstrip('.')
        duration = f'{times * 1000:.0f} ms' if times < 1 else f'{times:.2f} s'
        if any(r['status'] == 'optimal_candidate' and r.get('claim') != 'exact_optimal' for r in runs):
            raise ValueError('Review the reported optimum')
        hits = sum(bool(r.get('reference_hit')) for r in runs)
        detail = t(f'{hits}/4 matched', f'{hits}/4 达标') if values else t('No point', '无可行点返回')
        return (f'<td data-label="{label}"><b class="{grade(runs)}">{estimate}</b>'
                f'<small>{status}</small><small>{detail} · {duration}</small></td>')

    rows = []
    for name, case in models.items():
        if lp != name.startswith('netlib-'):
            continue
        label = name.removeprefix('netlib-').upper() if lp else name
        cells = ''.join(slot(name, key, label) for key, label in zip(engines, labels))
        rows.append(f'<tr><th scope="row">{escape(label)}<small>{case["reference"]}</small></th>{cells}</tr>')
    header = ''.join(f'<th scope="col">{k}</th>' for k in (t('Model · reference', '模型 · 参考值'), *labels))
    return f'''<div class="table-wrap local-results" role="region" tabindex="0" aria-label="{'Netlib' if lp else 'MIPLIB 2017'}">
  <table><thead><tr>{header}</tr></thead><tbody>
  {''.join(rows)}
  </tbody></table>
</div>'''


def common_timing(data, lang):
    """Restrict timing comparisons to the single all-solver reference match."""
    groups = data[1]
    order = zip(ENGINES, names(lang))
    cells = []
    for key, label in order:
        values = [r['elapsed_s'] * 1000 for r in groups['netlib-sc105', key]]
        cells.append(f'<li><span>{label}</span><b>{median(values):.0f} ms</b>'
                     f'<small>{min(values):.0f}–{max(values):.0f} ms</small></li>')
    return '<ul class="new-matches">' + ''.join(cells) + '</ul>'
