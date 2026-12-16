"""Bound component comparison on all 32 v41 applications, holding plans fixed.

Certified v41 endpoints come from both old runs. Every returned candidate,
including a tie or weaker bound, is replayed on the model. Timings do not
rank components. --check needs only the standard library.
"""
import argparse
import csv
from fractions import Fraction
import gzip
import json
from pathlib import Path
from statistics import median
import sys
from time import monotonic

from . import fresh39, stress41, transfer41
from .peers import ROOT, decode, digest, encode, require
from .starts42 import count_runs
from advance import check, cover42, separate42

PUBLIC = ROOT / 'docs/rsi-v42'
ARCHIVE = 'ablation-trials.jsonl.gz'
STAGES = dict(single=(False, False), aggregate=(True, False), split=(True, True))
PASSES = 6
GUARD = 30
PRIOR = dict(transfer='fcd873d24377984f40cb17919d9859a0c3abfffae0c625056f5993d9307ad0c6',
             stress='2d077b2b6bd57ab5515f9ccbcb59a5b37f31059d24504291df066270d7f29369')


def inputs():
    for name, panel in [('transfer', transfer41), ('stress', stress41)]:
        # Regenerate the v41 endpoints, checking the original rational bundles.
        journal = (panel.PUBLIC / panel.JOURNAL).read_bytes()
        csv_bytes = panel.report(journal, verify=True)[panel.RESULTS]
        require(digest(csv_bytes) == PRIOR[name] and csv_bytes == (panel.PUBLIC / panel.RESULTS).read_bytes(),
                'Changed reference results')
        records = {r['name']: r for r in csv.DictReader(csv_bytes.decode().splitlines())}
        for meta, raw, _ in panel.generate():
            entry = records.pop(meta['name'])
            require(entry['sha256'] == digest(raw), 'Wrong model')
            yield (dict(panel=name, name=meta['name'], sha256=entry['sha256']),
                   raw, Fraction(entry['v41_upper']), Fraction(entry['v41_lower']))
        require(not records, 'Missing model')


def collect(panel):
    for meta, raw, _, _ in panel:
        for stage, (aggregate, branch) in STAGES.items():
            p = check.read(raw)
            end = monotonic() + GUARD
            with count_runs() as calls:
                cert = separate42.propose(p, end, aggregate=aggregate, branch=branch,
                                          passes=PASSES, pass_seconds=GUARD)
            require(monotonic() + 0.25 < end, 'Guard may have interrupted search')
            yield encode(dict(meta, stage=stage, calls=len(calls), cert=check.wire(cert))) + b'\n'


def verify(line, meta, raw, stage, upper):
    item = decode(line)
    calls, cert = item['calls'], item['cert']
    # One root, up to six reoptimizations and, only for the last stage,
    # up to 24 pairs of child probes and two pairs of exact recoveries.
    limit = 1 + PASSES + (52 if STAGES[stage][1] else 0)
    require(type(calls) is int and 0 <= calls <= limit and
            line == encode(dict(meta, stage=stage, calls=calls, cert=cert)) + b'\n', 'Unexpected trial')
    if cert is None:
        return calls, None
    require(calls >= 2 and cert.get('kind') == 'residual_cover', 'Wrong evidence')
    if not STAGES[stage][1]:
        require('prices' in cert, 'Unexpected split')
    if not STAGES[stage][0]:
        require(all(len(spec) == 1 or len(spec[0]) == 1 for spec in cert['rows']), 'Unexpected row sum')
    bundle = dict(format=check.SCHEMA, sha256=meta['sha256'],
                  evidence=dict(point=None, prices=None, cuts=cert))
    result = check.replay(raw, bundle)
    bound = Fraction(result['global_bound'])
    require(result['accepted'] and bound <= upper, 'Conflicting candidate')
    return calls, bound


def gap(upper, lower):
    return 100 * (upper - lower) / max(1, abs(upper))


def summary(rows):
    result = dict(models=len(rows))
    previous = 'v41'
    for stage in ('v41', *STAGES):
        gaps = [gap(r['upper'], r[stage+'_lower']) for r in rows]
        change = [g - gap(r['upper'], r['v41_lower']) for r, g in zip(rows, gaps, strict=True)]
        result[stage] = dict(
            median_gap_pct=round(float(median(gaps)), 6),
            median_change_pp=round(float(median(change)), 6),
            tight=sum(g <= 1 for g in gaps), optimal=gaps.count(0),
            wins=sum(x < 0 for x in change),
            better_than_previous=sum(r[stage+'_lower'] > r[previous+'_lower'] for r in rows),
            worse_than_previous=sum(r[stage+'_lower'] < r[previous+'_lower'] for r in rows))
        if stage in STAGES:
            result[stage].update(calls=sum(r[stage+'_calls'] for r in rows),
                                 certificates=sum(r[stage+'_proposed'] is not None for r in rows))
        previous = stage
    return result


def report(panel, blob):
    lines = gzip.decompress(blob).splitlines(keepends=True)
    require(len(lines) == len(panel) * len(STAGES), 'Unexpected number of slots')
    trials = iter(lines)
    rows = []
    for meta, raw, upper, lower in panel:
        row = dict(meta, upper=upper, v41_lower=lower, v41_gap_pct=round(float(gap(upper, lower)), 6))
        for stage in STAGES:
            calls, value = verify(next(trials), meta, raw, stage, upper)
            accepted = lower if value is None else max(value, lower)
            row[stage+'_calls'] = calls
            row[stage+'_proposed'] = value
            row[stage+'_lower'] = accepted
            row[stage+'_gap_pct'] = round(float(gap(upper, accepted)), 6)
        rows.append(row)
    table = fresh39.csv_bytes(rows)
    info = dict(diagnostic_only=True, prior_csv_sha256=PRIOR, trials=len(lines), passes=PASSES,
                guard_seconds=GUARD, all=summary(rows),
                by_panel={k: summary([r for r in rows if r['panel'] == k]) for k in PRIOR},
                scope='Each variant starts independently at the weaker v41 bound and worse verified cost. '
                      'Retain the stronger of the old and proposed bounds. Wins compare to v41. '
                      'Adjacent comparisons use the order v41, single, aggregate, split. '
                      'Paired changes are percentage points versus v41. LP call counts can differ.',
                sha256={ARCHIVE: digest(blob), 'ablation.csv': digest(table)},
                sources={Path(m.__file__).name: digest(Path(m.__file__).read_bytes())
                         for m in (sys.modules[__name__], cover42, separate42)})
    return {'ablation.csv': table, 'ablation.json': (json.dumps(info, sort_keys=True, indent=2)+'\n').encode()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--check', action='store_true')
    mode.add_argument('--collect', type=Path)
    args = parser.parse_args()
    panel = list(inputs())
    if args.collect:
        blob = gzip.compress(b''.join(collect(panel)), mtime=0)
        files = report(panel, blob)
        args.collect.mkdir(parents=True, exist_ok=False)
        for name, raw in {ARCHIVE: blob, **files}.items():
            (args.collect / name).write_bytes(raw)
    else:
        for name, raw in report(panel, (PUBLIC / ARCHIVE).read_bytes()).items():
            require((PUBLIC / name).read_bytes() == raw, 'Changed ' + name)
    print(f'Checked {len(panel)*len(STAGES)} bound proposals on {len(panel)} earlier applications')


if __name__ == '__main__':
    main()
