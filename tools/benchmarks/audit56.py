"""Compare two complete MIPLIB campaigns and isolate the effect of exclusion.

The official scores come only from final_report. Reader groups explain
coverage. Removing the new proof field holds the point and prices fixed.
"""
import argparse
from collections import Counter
import csv
from fractions import Fraction
import gzip
import json
import lzma
from pathlib import Path
import shutil

from . import final_catalog as c, final_report as report, final_runner as runner
from .peers import require

OUT = c.ROOT/'docs/rsi-v56'
METRICS = ('feasible', 'bounded', 'within_1pct', 'optimal', 'infeasible')
RUNS = ('v55', 'v56')


def save(journal, binary, dest):
    """Compress first, then bind summary and CSV to the actual published bytes."""
    with gzip.open(journal, 'rb') as src, lzma.open(dest.with_suffix('.jsonl.xz'), 'xb') as dst:
        shutil.copyfileobj(src, dst)
    summary, table = report.report('milp', dest.with_suffix('.jsonl.xz'), checker=binary)
    require(summary['meta']['binary_sha256'] == runner.file_sha(binary), 'Incorrect binary')
    for suffix, data in (('.json', c.formatted(summary)), ('.csv', table)):
        with dest.with_suffix(suffix).open('xb') as file:
            file.write(data)
    return summary


def read_table(path, rows):
    with path.open(newline='') as stream:
        entries = list(csv.DictReader(stream))
    require([(r['name'], r['sha256']) for r in entries] ==
            [(r['name'], r['sha256']) for r in rows], 'Incomplete or reordered table')
    return entries


def transition(entries, left, right):
    out = {}
    for key in METRICS:
        a = {r['name'] for r in entries if r[left+'_'+key] == 'True'}
        b = {r['name'] for r in entries if r[right+'_'+key] == 'True'}
        out[key] = dict(both=len(a & b), left_only=sorted(a-b), right_only=sorted(b-a),
                        neither=len(entries)-len(a | b))
    return out


def exclusion(rows, archive, checker):
    """Replay without the discrete exclusion for every certificate using it."""
    inputs = dict((row['name'], source) for row, source in c.sources('milp'))
    groups = {}
    with lzma.open(archive, 'rb') as stream, report.verifier(checker) as verify:
        report.header(report.record(stream), 'milp', rows)
        for i, row in enumerate(rows):
            raw = None
            for rep, engine in runner.order(i):
                trial = report.record(stream)
                require((trial['sha256'], trial['engine'], trial['repeat']) ==
                        (row['sha256'], engine, rep), 'Unexpected trial')
                bundle = trial['proof']
                if engine != 'oa' or not bundle or 'cover56' not in bundle['evidence']:
                    continue
                if raw is None:
                    raw = report.model_bytes(inputs[row['name']], row)
                evidence = bundle['evidence'].copy()
                del evidence['cover56']
                weaker = verify(raw, dict(bundle, evidence=evidence))
                require(weaker['objective'] == trial['objective'] and
                        Fraction(weaker['global_bound']) <= Fraction(trial['bound']),
                        'Unexpected change when removing exclusion')
                groups.setdefault(row['name'], []).append(
                    dict(repeat=rep, price_bound=weaker['global_bound'], certified_bound=trial['bound'],
                         objective=trial['objective'], price_claim=weaker['claim'], claim=trial['status']))
    return groups


def compare(rows, results, reader, versions=RUNS):
    """Keep every timeout, rejection and no-claim model in its original group."""
    baseline, candidate = versions
    pairs = []
    common = {key:dict(improved=[], worse=[], tied=0) for key in ('objective', 'bound', 'gap')}
    for row, old, new, diagnostic in zip(rows, results[baseline], results[candidate], reader, strict=True):
        entry = dict(name=row['name'], sha256=row['sha256'])
        group = ('previous' if diagnostic['v55'] == 'read' else
                 'expanded' if diagnostic['v56'] == 'read' else 'unsupported')
        entry['reader'] = group
        for key, source, prefix in [(baseline, old, 'oa'), (candidate, new, 'oa'), ('highs', new, 'highs')]:
            for metric in METRICS:
                value = source[prefix+'_'+metric]
                require(value in ('True', 'False'), 'Invalid outcome flag')
                entry[key+'_'+metric] = value
        for key, categories in common.items():
            a, b = old['oa_'+key], new['oa_'+key]
            if a and b:
                improvement = (Fraction(b)-Fraction(a)) * (1 if key == 'bound' else -1)
                if improvement:
                    categories['improved' if improvement > 0 else 'worse'].append(row['name'])
                else:
                    categories['tied'] += 1
        pairs.append(entry)
    groups = {}
    for group in ('previous', 'expanded', 'unsupported'):
        subset = [r for r in pairs if r['reader'] == group]
        groups[group] = dict(models=len(subset))
        for key in (baseline, candidate, 'highs'):
            groups[group][key] = {m:sum(r[key+'_'+m] == 'True' for r in subset) for m in METRICS}
    return dict(models=len(pairs), groups=groups, common=common, reader={k:dict(Counter(r[k] for r in reader)) for k in RUNS},
                changes=transition(pairs, baseline, candidate), peer=transition(pairs, candidate, 'highs'))


def analyze(binary):
    rows = c.catalog('milp')
    results = {}
    meta = {}
    for key in RUNS:
        stem = c.PUBLIC/('miplib-'+key)
        results[key] = read_table(stem.with_suffix('.csv'), rows)
        meta[key] = json.loads(stem.with_suffix('.json').read_bytes())
        require(meta[key]['archive_sha256'] == runner.file_sha(stem.with_suffix('.jsonl.xz')),
                'Journal changed')
    a, b = (meta[k]['meta'].copy() for k in RUNS)
    require(a.pop('binary_sha256') != b.pop('binary_sha256') and a == b and not a['cli_flags'],
            'Expected distinct default binaries and the same protocol')
    reader = read_table(OUT/'reader.csv', rows)
    data = compare(rows, results, reader)
    data.update(version='v56', protocol=c.VERSION, reader_sha256=runner.file_sha(OUT/'reader.csv'),
                archives={k:meta[k]['archive_sha256'] for k in RUNS},
                exclusion=exclusion(rows, c.PUBLIC/'miplib-v56.jsonl.xz', binary))
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--binary', type=Path, required=True)
    parser.add_argument('--save', type=Path, metavar='JOURNAL')
    parser.add_argument('--dest', type=Path, metavar='STEM')
    parser.add_argument('--write', action='store_true')
    args = parser.parse_args()
    if args.save or args.dest:
        if not args.save or not args.dest or args.write:
            parser.error('Use --save and --dest together, without --write')
        print(json.dumps(save(args.save, args.binary, args.dest), indent=2))
        return
    summary = c.formatted(analyze(args.binary))
    path = OUT/'summary.json'
    if args.write:
        path.write_bytes(summary)
    require(path.read_bytes() == summary, 'Stale v56 analysis')
    print('Checked both MIPLIB campaigns and replayed the price-only witnesses.')


if __name__ == '__main__':
    main()
