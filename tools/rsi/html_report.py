#!/usr/bin/env python3
"""Rebuild the standalone December RSI report from the checked-in measurements."""
import argparse
import csv
from html import escape
import json
import math
from pathlib import Path
from statistics import median
from string import Template

from reports import (direct_summary, domain_report, history_path, milp_rounds, progress, proof_rounds, public_rounds,
                     release, round_chart, v5_report, v6_report, v7_report)
from benchmark_functions import functions
from protocol import EXACT, OBJECTIVE_CLAIMS, no_weaker
from public_benchmarks import FUNCTIONS, MPS, reference_error
from sos_audit import replay

DOCS = Path(__file__).resolve().parents[2] / 'docs'
OUTPUT = DOCS / 'rsi.html'
TRAIN, HOLDOUT = 'train', 'holdout'
SPLITS = {TRAIN: '训练', HOLDOUT: '留出'}
FAMILIES = {'linear_program': '线性', 'mixed_integer_linear': '混合整数', 'convex_quadratic': '凸二次',
            'bounded_polynomial': '多项式', 'combinatorial': '组合'}
MARK, FLUG, STEIN = 'miplib3-markshare1', 'miplib3-flugpl', 'miplib3-stein27'
LABELS = {'sfu-three-hump-camel': 'Three-Hump Camel', 'sfu-goldstein-price': 'Goldstein–Price',
          'sfu-rosenbrock-2d': 'Rosenbrock 2D'}


def label(name):
    if name.startswith(('netlib-', 'miplib3-')):
        return name.split('-', 1)[1].upper()
    return LABELS.get(name, name[4:].title() if name.startswith('sfu-') else name)


def rows(file):
    with history_path(DOCS, file).open(encoding='utf-8', newline='') as stream:
        yield from csv.DictReader(stream)


def read_runs():
    """Index both CSV formats by experiment, case and side, checking all recorded medians."""
    reference = {name: (split, dict(minimum=value, tolerance=tol))
                 for name, split, _, value, tol, _ in MPS}
    sfu = functions()
    for split, names in FUNCTIONS.items():
        for name in names:
            reference[name] = split, dict(minimum=sfu[name][1], tolerance='0')
    runs = {}
    sample_count = 0
    for version in ('trial', 'v1', 'v2', 'v3', 'v4'):
        trial = version == 'trial'
        for r in rows('rsi-public-v1.csv' if trial else f'rsi-search-{version}.csv'):
            name = r['name']
            if trial:
                key = 'trial'
                side = {'baseline': 0, 'candidate-1': 1}[r['run']]
                samples = [float(r[f'sample_{i}_ms']) for i in range(1, 6)]
                recorded = float(r['median_ms'])
            else:
                key = version + '-' + r['run']
                side = {'baseline': 0, 'candidate': 1}[r['solver']]
                samples = [1000 * t for t in json.loads(r['samples_seconds'])]
                recorded = 1000 * float(r['median_seconds'])
                if (len(samples) != {'1': 9, '2': 7}[r['run']]
                        or len(r['reported_termination'].split('|')) != len(samples)):
                    raise ValueError(f'{key}: wrong sample count for {name}')
            sample_count += len(samples)
            if (not all(math.isfinite(t) and t > 0 for t in samples)
                    or not math.isclose(median(samples), recorded, rel_tol=0, abs_tol=1e-9)):
                raise ValueError(f'{key}: invalid timing for {name}')
            if name in reference:
                split, ref = reference[name]
                error = '' if r['claim'] == 'no_claim' else reference_error(
                    ref, dict(claim=r['claim'], objective=r['checked_objective']))
                if (r['split'], r['reference_minimum'], r['reference_error']) != (split, ref['minimum'], error):
                    raise ValueError(f'{key}: invalid reference for {name}')
            elif r['reference_minimum'] or r['reference_error']:
                raise ValueError(f'{key}: unknown reference for {name}')
            pair = runs.setdefault(key, {}).setdefault(name, [None, None])
            if pair[side] is not None:
                raise ValueError(f'{key}: duplicate measurement for {name}')
            pair[side] = {**r, 'ms': median(samples)}

    # Narrative, labels and evidence counts below describe this particular experiment.
    # Fail on a missing pair or changed conclusion instead of silently reusing that text.
    if set(runs) != {'trial'} | {f'v{i}-{j}' for i in range(1, 5) for j in (1, 2)}:
        raise ValueError('missing or unexpected build')
    original = runs['v1-1']
    if len(original) != 45 or sum(a['split'] == TRAIN for a, _ in original.values()) != 23:
        raise ValueError('unexpected combined benchmark size')
    for key, data in runs.items():
        if data.keys() != original.keys():
            raise ValueError(f'{key}: mismatched cases')
        for name, (a, b) in data.items():
            old, v1 = original[name]
            missing = key == 'trial' and old['split'] == HOLDOUT
            if a is None or (b is None) != missing:
                raise ValueError(f'{key}: unpaired result for {name}')
            if key.startswith('v4-'):
                previous = runs['v3-1'][name][1]
                for row in (a, b):
                    if any(row[k] != previous[k] for k in ('family', 'split', 'claim', 'checked_objective')):
                        raise ValueError(f'{key}: review changed v4 outcome for {name}')
                continue
            if key.startswith('v3-'):
                # The new evaluator also records checked values for built-in problems.
                # The old files only carry those values for public minimization cases.
                for row, first in zip((a, b), runs['v3-1'][name]):
                    if (any(row[k] != old[k] for k in ('family', 'split', 'claim'))
                            or bool(row['checked_objective']) != (row['claim'] in OBJECTIVE_CLAIMS)
                            or row['checked_objective'] != first['checked_objective']):
                        raise ValueError(f'{key}: review changed outcome for {name}')
                if name in reference:
                    if (a['checked_objective'] != v1['checked_objective']
                            or not no_weaker(public_score(a), public_score(b))):
                        raise ValueError(f'{key}: review changed public result for {name}')
                elif a['checked_objective'] != b['checked_objective']:
                    raise ValueError(f'{key}: review changed built-in result for {name}')
                continue
            for side, row in enumerate([a] if missing else [a, b]):
                expected = v1 if key.startswith('v2') or (side and key != 'trial') else old
                if (any(row[k] != old[k] for k in ('family', 'split', 'claim'))
                        or row['checked_objective'] != expected['checked_objective']):
                    raise ValueError(f'{key}: review changed results for {name}')
    return runs, sample_count


def public_score(row):
    return dict(claim=row['claim'], sense='min', checked_objective=row['checked_objective'] or None,
                reference_error=row['reference_error'] or None)


def totals(data, split, exclude=()):
    pairs = [pair for name, pair in data.items()
             if name not in exclude and (split is None or pair[0]['split'] == split)]
    before = sum(a['ms'] for a, _ in pairs)
    after = sum(b['ms'] for _, b in pairs)
    return before, after, 100 * (before - after) / before


def faster(data, split):
    return sum(a['ms'] > b['ms'] for a, b in data.values() if a['split'] == split)


def progress_lines(runs, run, tr=str):
    """Chain within-build ratios. The intermediate v1 was timed again in round two."""
    lines = []
    for split, label in [(TRAIN, '训练'), (None, '全部'), (HOLDOUT, '留出')]:
        original, v1, _ = totals(runs['v1-' + run], split)
        baseline, v2, _ = totals(runs['v2-' + run], split)
        first = 1 - v1 / original
        cumulative = 1 - (v1 / original) * (v2 / baseline)
        if not 0 <= first <= cumulative <= .5:
            raise ValueError('review the progress chart range')
        # The plot covers 0–50%. Labels use the same coordinates as the SVG.
        y1, y2 = (100 - 200 * value for value in (first, cumulative))
        description = tr('{label}题目，原版 0%，v1 实测降低 {first:.2%}，v2 估算累计降低 {cumulative:.2%}')
        lines.append(f'''<div class="series {split or 'all'}" role="img"
            aria-label="{description.format(label=tr(label), first=first, cumulative=cumulative)}">
          <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
            <line x1="0" y1="100" x2="50" y2="{y1:.4f}"/>
            <line x1="50" y1="{y1:.4f}" x2="100" y2="{y2:.4f}" stroke-dasharray="6 5"/>
          </svg>
          <span class="mid" style="top:{y1:.4f}%">{first:.2%}</span>
          <span class="end" style="top:{y2:.4f}%">{tr(label)} <b>{cumulative:.2%}</b></span>
        </div>''')
    return '\n'.join(lines)


def bars(runs, version, tr=str, limit=40):
    groups = []
    for split, name in SPLITS.items():
        lines = []
        for run, title in [('1', '首测'), ('2', '重建')]:
            a, b, pct = totals(runs[version + '-' + run], split)
            if not (-10 if split == HOLDOUT else 5) <= pct <= limit:
                raise ValueError('review recorded decision and axis range')
            lines.append(f'''<div class="metric run{run}{' slower' if pct < 0 else ''}">
              <span>{tr(title)}</span><span class="measure">{a:.2f} <i>→</i> {b:.2f}</span>
              <div class="track" aria-hidden="true"><div style="width:{abs(pct) / limit:.3%}"></div></div>
              <strong>{pct:.2f}%</strong></div>''')
        groups.append(f'''<div class="group"><h4>{tr(name + '集')} <small>{23 if split == TRAIN else 22} {tr('题')}</small></h4>
            {''.join(lines)}</div>''')
    return '\n'.join(groups)


def latest_summary(runs, tr):
    """Compare the newly built pair directly, independently of the historical trend."""
    builds = [runs['v3-' + run] for run in ('1', '2')]
    peak = max(totals(data, split)[2] for data in builds for split in SPLITS)
    limit = max(40, 10 * math.ceil(peak / 10))
    result = dict(v3_bars=bars(runs, 'v3', tr, limit), v3_scale=limit)
    lines = []
    for name in (MARK, FLUG, None):
        cells = []
        for data in builds:
            if name:
                a, b = (side['ms'] for side in data[name])
            else:
                a, b, _ = totals(data, HOLDOUT, [MARK, FLUG])
            change = b / a - 1
            color = 'good' if change < 0 else 'loss' if change > 0 else ''
            cells.append(f'<td>{a:.2f} → {b:.2f}</td><td class="{color}">{change:+.2%}</td>')
        heading = label(name) if name else tr('其余 20 题')
        lines.append(f'<tr><th scope="row">{heading}</th>{"".join(cells)}</tr>')
    result['v3_drivers'] = '\n'.join(lines)
    for i, data in enumerate(builds, 1):
        gain = totals(data, None)[2]
        if gain <= 0:
            raise ValueError('review the round 3 overall timing summary')
        result[f'v3_fast{i}'] = faster(data, HOLDOUT)
        result[f'v3_total{i}'] = f'{gain:.2f}%'
    public = [pair for pair in builds[0].values() if pair[0]['reference_minimum']]
    result['v3_matches'] = sum(b['reference_error'] == '0' for _, b in public)
    return result


def attribution(runs, version, tr=str):
    first, second = runs[version + '-1'], runs[version + '-2']
    lines = []
    for group, name in [(TRAIN, STEIN), (HOLDOUT, MARK)]:
        shares = []
        for data in (first, second):
            a, b, _ = totals(data, group)
            old, new = data[name]
            saving = old['ms'] - new['ms']
            shares.append(f'{100 * saving / (a - b):.1f}%')
        a, b, _ = totals(first, group)
        old, new = first[name]
        lines.append(f'''<tr><td>{tr(SPLITS[group] + '集')}</td><th scope="row">{label(name)}</th>
          <td>{old["ms"] - new["ms"]:.2f} / {a - b:.2f} ms</td>
          <td>{shares[0]}</td><td>{shares[1]}</td></tr>''')
    return ''.join(lines)


def public_table(runs, tr=str):
    audit = json.loads(history_path(DOCS, 'rsi-search-v2-sos.json').read_text(encoding='utf-8'))
    replay(audit)
    proved = set()
    for entry in audit['checks']:
        name = entry['name']
        for i, side in enumerate(('baseline', 'candidate')):
            proof = entry['proofs'][side]
            if proof:
                row = runs['v2-1'][name][i]
                if (entry['split'], proof['objective']) != (row['split'], row['checked_objective']):
                    raise ValueError(f'proof does not match result for {name}')
                if not all(entry['proofs'].values()):
                    raise ValueError('review version-specific SOS result')
                proved.add(name)
    public = [(name, a, b) for name, (a, b) in runs['v1-1'].items() if a['reference_minimum']]
    if (len(public), sum(a['reference_error'] == '0' for _, a, b in public),
            sum(b['reference_error'] == '0' for _, a, b in public),
            sum(b['claim'] in EXACT for _, a, b in public), len(proved)) != (13, 6, 10, 4, 4):
        raise ValueError('review public benchmark totals')
    lines = []
    # Lead with newly matched cases, then existing matches, then remaining misses.
    for name, a, previous in sorted(public, key=lambda item: (
            item[2]['reference_error'] != '0', item[1]['reference_error'] == '0')):
        b = runs['v4-1'][name][1]
        changed = a['reference_error'] != '0' and b['reference_error'] == '0'
        rust = '最优' if b['claim'] in EXACT else '可行' if b['claim'] == 'exact_feasible' else '无结论'
        result = '新增吻合' if changed else '吻合' if b['reference_error'] == '0' else (
            '未吻合' if b['checked_objective'] else '无核验值')
        cls = 'new' if changed else 'warn' if b['reference_error'] != '0' else ''
        sos = '已证最优' if name in proved else '未证明' if name == 'sfu-goldstein-price' else '—'
        lines.append(f'''<tr class="{cls}"><th scope="row">{escape(label(name))}</th>
          <td>{tr(SPLITS[a['split']])}</td><td>{escape(a['checked_objective']) or '—'}</td>
          <td>{escape(previous['checked_objective']) or '—'}</td><td>{escape(b['checked_objective']) or '—'}</td>
          <td>{escape(b['reference_minimum'])}</td>
          <td class="result">{tr(result)}</td><td>{tr(rust)}</td><td>{tr(sos)}</td></tr>''')
    return '\n'.join(lines)


def pilot_table(tr=str):
    def pair(r, split):
        a = float(r[split + '_before_ms'])
        if not r[split + '_after_ms']:
            return f"{a:.3f} → {tr('未测')}"
        b = float(r[split + '_after_ms'])
        return f'{a:.3f} → {b:.3f} <b class="{"good" if b < a else "loss"}">{(b/a-1):+.2%}</b>'

    return '\n'.join(f'''<tr><th scope="row">{escape(tr(r['method']))}</th>
        <td>{int(r['train_n'])} / {int(r['holdout_n'])}</td><td>{int(r['repeats'])}</td>
        <td>{pair(r, TRAIN)}</td><td>{pair(r, HOLDOUT)}</td>
        <td>{tr('保留试跑' if r['accepted'] == '1' else '未入选')}</td></tr>''' for r in rows('rsi-pilots.csv'))


def detail_data(runs, tr=str):
    cases = []
    for name, (row, _) in runs['v1-1'].items():
        times = {key: [side['ms'] if side else None for side in data[name]] for key, data in runs.items()}
        cases.append(dict(name=label(name), split=row['split'], family=tr(FAMILIES[row['family']]), times=times))
    return json.dumps(cases, ensure_ascii=False, indent=None).replace('<', r'\u003c')


def render(template='report_template.html', tr=str):
    runs, count = read_runs()
    lang = 'en' if template == 'report_template.en.html' else 'zh'
    defaults = history_path(DOCS, 'rsi-defaults.csv')
    direct = direct_summary.load(defaults)
    trial_a, trial_b, trial_gain = totals(runs['trial'], TRAIN)
    values = dict(trial_a=f'{trial_a:.3f}', trial_b=f'{trial_b:.3f}', trial_gain=f'{trial_gain:.2f}%',
                  public_table=public_table(runs, tr), pilots=pilot_table(tr), samples=f'{count:,}',
                  trend_first=progress_lines(runs, '1', tr), trend_rebuild=progress_lines(runs, '2', tr),
                  direct_chart=direct_summary.chart(*direct, lang, defaults.parent), cases=detail_data(runs, tr))
    values.update(latest_summary(runs, tr))
    values['progress_content'] = progress.render(lang, homepage=False)
    values['milp_evidence'] = milp_rounds.evidence(lang)
    values['quality_evidence'] = milp_rounds.quality_evidence(lang)
    values['lp_evidence'] = public_rounds.lp_evidence(lang, progress.summary(16))
    values['cascade_evidence'] = public_rounds.cascade_evidence(
        lang, progress.summary(19), progress.rows('rsi-v19/results.csv'))
    values['tsp_evidence'] = public_rounds.tsp_evidence(
        lang, progress.summary(21), progress.rows('rsi-v21/results.csv'))
    values['routing_evidence'] = public_rounds.routing_evidence(lang)
    values['advance_evidence'] = release.evidence(lang)
    values['progress_styles'] = (DOCS / 'project/progress.css').read_text(encoding='utf-8')
    values['track_styles'] = (DOCS / 'project/tracks.css').read_text()
    for version in proof_rounds.DATA:
        values[f'v{version}_content'] = proof_rounds.render(version, lang)
    values['v7_content'] = v7_report.render(lang)
    values['v6_content'] = v6_report.render(lang)
    values['v5_content'] = v5_report.render(lang)
    values['v5_styles'] = (DOCS/'project/validation.css').read_text()
    values['domain_results'] = domain_report.render(DOCS, lang)
    values['round_chart'] = round_chart.chart(round_chart.changes(DOCS), lang)
    values['v4_defaults'] = direct_summary.v4_defaults(DOCS, lang)
    values['recovery'] = round_chart.recovery(lang)
    values['v4_bars'] = bars(runs, 'v4', tr, 50)
    for i in (1, 2):
        data = runs[f'v4-{i}']
        if totals(data, None)[2] <= 0:
            raise ValueError('Review the round 4 overall timing summary')
        values[f'v4_total{i}'] = f'{totals(data, None)[2]:.2f}%'
        values[f'v4_fast{i}'] = faster(data, HOLDOUT)
    for version in ('v1', 'v2'):
        values[version + '_bars'] = bars(runs, version, tr)
        values[version + '_drivers'] = attribution(runs, version, tr)
        for run in ('1', '2'):
            data = runs[version + '-' + run]
            values[f'{version}_fast{run}'] = faster(data, HOLDOUT)
            if version == 'v2':
                _, _, gain = totals(data, HOLDOUT, [MARK, FLUG])
                values['rest' + run] = f'{-gain:.2f}%'
    return Template((Path(__file__).with_name("reports") / template).read_text(encoding='utf-8')).substitute(values)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='fail if the checked-in report is stale')
    args = parser.parse_args()
    report = render()
    if args.check:
        if not OUTPUT.exists() or OUTPUT.read_text(encoding='utf-8') != report:
            parser.error('stale docs/rsi.html, run python3 tools/rsi/html_report.py')
        print('RSI report up to date')
    else:
        OUTPUT.write_text(report, encoding='utf-8')
