"""Post-hoc MIPLIB reader diagnostics for the archived v8/v10 comparison.

Both workers try the legacy oa adapter first. v7.worker.improve can return
that result unchanged if the v7 MPS reader rejects the input, if there is no
usable relaxation or if no incumbent is available. A final import_error
therefore identifies the adapter's first objection only. A successful v7
parse establishes reader support. The trial logs cannot locate a later
failure or establish infeasibility.

--check checks the published table against the archived trials offline.
--verify also parses the 13 cached originals. --csv emits a fresh table.
No solver, search, reference values or network access are used.
"""
import argparse
from collections import Counter
import csv
from io import StringIO
from pathlib import Path
import sys

from audit import replay
from protocol import CACHE, ENGINES, PUBLIC, ROOT, digest, frozen, require
from run import payload

sys.path.append(str(ROOT/'tools/rsi'))
from benchmark_mps import load_mps
from v7.mps import parse

TABLE = PUBLIC/'mip-diagnostics.csv'
PIN = '6b13b50abd271a3376e8de5122090dfe90f8cdb47e79f5d25e985530f68b8b93'


def readers(raw, spec, initial):
    detail = ''
    if initial == 'import_error':
        # These objections precede any optional positive-cost repair. Keep
        # repair disabled and never re-run it on the four accepted imports.
        try:
            load_mps(raw, 'model', positive_cost_box=False)
        except ValueError as error:
            detail = str(error)
        require(detail, 'Expected oa rejection for '+spec['name'])
    try:
        model = parse(raw)
    except ValueError as error:
        if str(error) != 'Multiple objectives':
            raise
        # Additional N rows may just be free rows in an MPS file.
        return detail, 'multiple_N_rows'
    require((len(model['names']), len(model['rows'])) ==
            (spec['variables'], spec['constraints']), 'MIP dimensions changed')
    return detail, 'accepted'


def objection(detail):
    if not detail:
        return ''
    if detail == 'MPS dimensions exceed oa limits':
        return 'dimensions'
    if detail.startswith('unsupported MPS number '):
        return 'number_format'
    if detail.startswith('unsupported or ambiguous MPS record at line '):
        return 'record'
    raise ValueError('Unexpected oa rejection '+detail)


def rows(cache=None):
    data = frozen()
    groups, _ = replay(PUBLIC, data)
    if cache is None:
        raw = TABLE.read_bytes()
        require(digest(raw) == PIN, 'Changed MIP diagnostics')
        saved = {r['name']: r for r in csv.DictReader(StringIO(raw.decode()))}
    for (family, name), spec in data.items():
        if family != 'mip' or spec['scope'] != 'attempt':
            continue
        trials = [pair for e in ENGINES[family] for pair in groups[family, name, e]]
        outcomes = {(r.get('initial_status', r['status']), r['status'], r.get('reason', ''), v)
                    for r, v in trials}
        require(len(outcomes) == 1, 'Cannot summarize divergent trials for '+name)
        initial, status, reason, verdict = outcomes.pop()
        if cache is None:
            detail, reader = saved[name]['oa_detail'], saved[name]['v7_reader']
        else:
            detail, reader = readers(payload(cache, spec), spec, initial)
        require(bool(detail) == (initial == 'import_error') and
                (status != 'import_error' or reason == detail), 'Wrong oa reason for '+name)
        yield dict(name=name, split=spec['split'], sha256=spec['sha256'], oa_status=initial,
                   oa_rejection=objection(detail), oa_detail=detail, v7_reader=reader,
                   final_status=status, checked=int(verdict == 'accepted'))


def encode_table(records):
    out = StringIO()
    writer = csv.DictWriter(out, fieldnames=records[0].keys(), lineterminator='\n')
    writer.writeheader()
    writer.writerows(records)
    return out.getvalue().encode()


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument('--check', action='store_true')
    mode.add_argument('--verify', action='store_true')
    mode.add_argument('--csv', action='store_true')
    p.add_argument('--cache', type=Path, default=CACHE)
    args = p.parse_args()
    records = list(rows(None if args.check else args.cache))
    table = encode_table(records)
    if args.csv:
        sys.stdout.buffer.write(table)
    else:
        require(table == TABLE.read_bytes(), 'Stale MIP diagnostics')
        for split in ('fresh', 'prior'):
            cases = [r for r in records if r['split'] == split]
            reasons = Counter(r['oa_rejection'] for r in cases if r['oa_rejection'])
            print(split, len(cases), 'oa rejections', dict(reasons), 'v7 reader accepted',
                  sum(r['v7_reader'] == 'accepted' for r in cases), 'checked points',
                  sum(r['checked'] for r in cases))
