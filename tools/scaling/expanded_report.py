#!/usr/bin/env python3
"""Publish compact, fully replayable LP evidence, or check it without SciPy/Rust."""
import argparse
from collections import Counter, defaultdict
import csv
from fractions import Fraction
import io
import json
from math import isfinite
from pathlib import Path
import re
import shutil
from statistics import median

from expanded_audit import audit, require
from expanded_bench import encode

SEEDS = (0, 41, 73)
SIDES = ('baseline', 'candidate')
PROVEN = ('exact', 'infeasible')
ROOT = Path(__file__).resolve().parents[2] / 'docs/scaling/expanded'


def records(path):
    with path.open(newline='', encoding='utf-8') as stream:
        return list(csv.DictReader(stream))


def archive(source, dest):
    """Keep proof coefficients once. The original model is deterministic."""
    for seed in SEEDS:
        folder = f'seed-{seed}'
        src, out = source / folder, dest / folder
        audit(src)
        out.mkdir(parents=True, exist_ok=True)
        proofs = {}
        for row in records(src / 'runs.csv'):
            sha = row['bundle_sha256']
            if sha and sha not in proofs:
                bundle = json.loads((src / row['bundle_path']).read_bytes())
                del bundle['model']
                proofs[sha] = bundle
        (out / 'proofs.json').write_bytes(encode(proofs) + b'\n')
        for name in ('runs.csv', 'meta.json'):
            shutil.copyfile(src / name, out / name)
    shutil.copyfile(source / 'reference.csv', dest / 'reference.csv')


def reference_check(run, ref):
    require(all(run[k] == ref[k] for k in ('family', 'size', 'seed', 'n', 'm', 'expected', 'input_sha256')),
            'wrong numerical reference')
    tol = 1e-6
    require(float(ref['tolerance']) == tol and ref['highs_version'] and ref['scipy_version'],
            'wrong reference configuration')
    if run['expected'] == 'infeasible':
        require((ref['status'], ref['scipy_status']) == ('infeasible', '2'), 'expected infeasibility')
        return
    require((ref['status'], ref['scipy_status']) == ('optimal', '0'), 'missing numerical optimum')
    value = float(ref['objective'])
    require(isfinite(value) and all(0 <= float(ref[k]) <= tol for k in ('max_violation', 'objective_error')),
            'invalid numerical residual')
    for field in ('expected', 'objective'):
        if run[field]:
            require(abs(float(Fraction(run[field])) - value) <= tol, 'objective mismatch with HiGHS')


def summarize(rows, ref):
    """An input only counts if every run met the deadline with a proof."""
    row = rows[0]
    summary = {k: row[k] for k in ('seed', 'family', 'n', 'm', 'input_sha256')}
    summary['highs'] = ref['status']
    for side in SIDES:
        runs = [r for r in rows if r['solver'] == side]
        require(len(runs) == 5, 'incomplete pair')
        outcomes = Counter(r['outcome'] for r in runs)
        for r in runs:
            reference_check(r, ref)
            require(all(isfinite(float(r[k])) and float(r[k]) >= 0 for k in ('rss_mib', 'cpu_ms')),
                    'invalid resource measurement')
        proven = sum(outcomes[k] for k in PROVEN)
        summary[side] = next(iter(outcomes)) if len(outcomes) == 1 else 'mixed'
        summary[side + '_proofs'] = proven
        summary[side + '_median_ms'] = median(float(r['elapsed_ms']) for r in runs) if proven == 5 else ''
        summary[side + '_peak_mib'] = max(float(r['rss_mib']) for r in runs)
    return summary


def verify(root):
    refs = records(root / 'reference.csv')
    by_key = {r['input_sha256']: r for r in refs}
    require(len(refs) == len(by_key) == 117, 'duplicate or missing numerical reference')
    summaries = []
    common = None
    for seed in SEEDS:
        folder = root / f'seed-{seed}'
        meta = json.loads((folder / 'meta.json').read_bytes())
        require((meta['case_seed'], meta['repeats'], meta['timeout_seconds'], meta['cases']) == (seed, 5, 2, 39),
                'unexpected experiment setup')
        binaries = [meta[label + '_sha256'] for label in (*SIDES, 'checker')]
        require(len(set(binaries)) == 3 and all(re.fullmatch('[a-f0-9]{64}', sha) for sha in binaries),
                'missing or identical executable fingerprints')
        fixed = {k: v for k, v in meta.items() if k not in ('manifest_sha256', 'case_seed')}
        require(common is None or fixed == common, 'inconsistent binaries or conditions across seeds')
        common = fixed
        stats = audit(folder)
        print(folder.name, stats)
        groups = defaultdict(list)
        for row in records(folder / 'runs.csv'):
            groups[row['input_sha256']].append(row)
        for key, rows in sorted(groups.items(), key=lambda pair: (pair[1][0]['family'], int(pair[1][0]['n']))):
            require(key in by_key, 'unknown reference input')
            summaries.append(summarize(rows, by_key.pop(key)))
    require(not by_key, 'unmatched reference inputs')
    return summaries


def describe(rows):
    for side in SIDES:
        print(side, dict(Counter(r[side] for r in rows)))
    both = [r for r in rows if all(r[s] in PROVEN for s in SIDES)]
    sums = [sum(r[s + '_median_ms'] for r in both) for s in SIDES]
    print('common proofs', len(both), 'sum of medians (ms)', sums)
    for family in sorted({r['family'] for r in rows}):
        subset = [r for r in rows if r['family'] == family]
        print(family, len(subset), [dict(Counter(r[s] for r in subset)) for s in SIDES])


def chart(rows, path):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.ticker import ScalarFormatter
    families = ('path', 'blocks', 'transport', 'unbalanced')
    fig, axes = plt.subplots(1, 3, figsize=(13.3, 4.35), gridspec_kw={'width_ratios': [1, 1, 1.25]})
    fig.subplots_adjust(left=.061, bottom=.25, right=.98, top=.79, wspace=.31)
    fig.suptitle('Continuous LP   /   2 s per solve, 5 repeats, evaluation seeds 41 and 73',
                 x=.035, y=.96, ha='left', fontsize=15, fontweight='bold')
    colors = ['#11665c', '#aa4c0e', '#375caa', '#773584']
    for i, ax in enumerate(axes):
        ax.set_xscale('log', base=2)
        ax.tick_params(labelsize=9)
        ax.spines[['top', 'right']].set_visible(False)
        ax.grid(axis='y', color='#d6dce1', linewidth=.65)
        ax.set_xlabel('Variables', fontsize=10)
        group = families if i != 1 else ('sparse', 'dense')
        selected = [r for r in rows if r['family'] in group]
        sizes = sorted({int(r['n']) for r in selected})
        ax.set_xticks(sizes, sizes)
        if i < 2:
            ax.set_title(('Structured LPs  ·  8 per size', 'Random packing  ·  4 per size')[i], fontsize=11)
            ax.set_ylim(-5, 105)
            ax.set_yticks(range(0, 101, 25))
            if i == 0:
                ax.set_ylabel('Proved in all 5 runs (%)')
            for side, color, style, label in [('candidate', colors[0], 'o-', 'New'), ('baseline', '#6d737b', 'x--', 'Old')]:
                bins = [[r for r in selected if int(r['n']) == n] for n in sizes]
                rates = [100 * sum(r[side] in PROVEN for r in b) / len(b) for b in bins]
                ax.plot(sizes, rates, style, label=label, color=color, lw=1.8, ms=6)
            ax.legend(loc='center right', frameon=False, fontsize=9)
        else:
            ax.set_title('New solver  ·  structured LPs (ms)', fontsize=11)
            ax.set_yscale('log')
            ax.yaxis.set_major_formatter(ScalarFormatter())
            for f, color, marker in zip(families, colors, ('o', 's', '^', 'D')):
                points = []
                for n in sizes:
                    vals = [r['candidate_median_ms'] for r in selected if r['family'] == f and int(r['n']) == n]
                    points.append(median(vals) if len(vals) == 2 and all(vals) else float('nan'))
                ax.plot(sizes, points, marker=marker, color=color, label=f.capitalize(), ms=4, lw=1.7)
            ax.legend(loc='upper left', frameon=False, fontsize=8)
    fig.text(.035, .055, 'Coverage includes timeouts, arithmetic stops and input refusals.  Time is the median of two per-input medians.  Boundary probes are separate.', fontsize=9.5)
    fig.savefig(path, dpi=155)
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=ROOT)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--publish', type=Path, help='directory containing three benchmark runs and reference.csv')
    mode.add_argument('--check', action='store_true', help='replay compact proofs and compare summary.csv')
    args = parser.parse_args()
    if args.publish:
        archive(args.publish, args.root)
    results = verify(args.root)
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=list(results[0]), lineterminator='\n')
    writer.writeheader()
    writer.writerows(results)
    dest = args.root / 'summary.csv'
    evaluation = [row for row in results if row['seed'] != '0']
    if args.check:
        require(buf.getvalue() == dest.read_text(), 'stale summary')
    else:
        dest.write_text(buf.getvalue())
        chart(evaluation, args.root / 'scaling.png')
    for name, rows in [('development', results[:39]), ('evaluation', evaluation)]:
        print(name)
        describe(rows)


if __name__ == '__main__':
    main()
