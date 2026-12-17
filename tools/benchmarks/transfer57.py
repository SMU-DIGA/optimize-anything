"""Isolate the new projection on 24 fresh cases, independently of CLI dispatch.

The model generator was prepared after the packaged binary was frozen.
This diagnostic excludes LP seeding and the older portfolio. No timing
or claim about the full solver is derived from these cases.
"""
import argparse
from fractions import Fraction
import json
from pathlib import Path
import sys
from time import monotonic
from unittest.mock import patch

from . import cases57, final_catalog as c, final_runner
from .peers import digest, require

sys.path.insert(0, str(c.ROOT/'tools/rsi'))
from advance import batch55, check, project57
from milp import verify

PIN = '597c9254b31261bc05828125550138d444ae720cf2243b653c9cf29fed4939ee'
PUBLIC = c.ROOT/'docs/rsi-v57/transfer.json'


def check_package(binary):
    """The diagnostic imports Python locally and invokes the packaged Rust kernel."""
    raw = binary.read_bytes()
    for source in ('advance/project57', 'advance/support57', 'advance/sparse56',
                   'advance/batch55', 'advance/check', 'milp/verify', 'milp/dual', 'milp/primal'):
        path = c.ROOT/'tools/rsi'/(source+'.py')
        require(path.read_bytes() in raw, 'Python module differs from evaluated package: '+source)
    return digest(raw)


def examples():
    models = list(cases57.cases())
    require(len(models)==24 and len({k for k, _, _ in models})==24 and
            digest(b''.join(raw for _, raw, _ in models))==PIN, 'Unexpected generated instances')
    for key, raw, planted in models:
        p = check.read(raw)
        require(set(p['names'])==set(planted), 'Missing planted components')
        verify.objective(p, [Fraction(planted[name]) for name in p['names']])
        yield key, digest(raw), p


def isolate(p):
    """No key, known objective, or planted witness is passed to the search."""
    log, points = {}, []

    def offer(x):
        if x is None:
            return False
        try:
            verify.objective(p, x)
        except ValueError:
            return False
        points.append(list(map(str, x)))
        return True

    end = monotonic()+1.6
    found = project57.supported(p, end, log)
    if found is None:
        project57.attempt(p, end, log, offer)
    else:
        offer(list(map(Fraction, found[0]['point'])))
    info = log.get('projection', {})
    return dict(active=bool(info), method=info.get('method'), completion=info.get('completion'),
                point=points[-1] if points else None)


def counts(records):
    result = {}
    for key, row in records.items():
        family = key.split('_')[0]
        out = result.setdefault(family, dict(models=0, active=0, feasible=0))
        out['models'] += 1
        out['active'] += int(row['active'])
        out['feasible'] += int(row['point'] is not None)
    return result


def collect(binary):
    binary = binary.resolve(strict=True)
    ident = check_package(binary)
    with patch.object(batch55, 'EXECUTABLE', str(binary)):
        rows = {key:dict(sha256=sha, **isolate(p)) for key, sha, p in examples()}
    require(ident==final_runner.file_sha(binary), 'Binary changed')
    return dict(purpose='Projection only, no LP seed. Development diagnostic.',
                version='v57', generator_output=PIN, binary_sha256=ident,
                families=counts(rows), records=rows)


def replay(data):
    require(data['generator_output']==PIN and data['version']=='v57', 'Incorrect run')
    records = data['records']
    require(len(records)==24 and counts(records)==data['families'], 'Stale diagnostic totals')
    for key, sha, p in examples():
        row = records[key]
        require(row['sha256']==sha and row['active']==bool(project57.structure(p)),
                'Projection or input changed')
        if row['point'] is not None:
            require(row['active'] and row['method'], 'Missing projection identity')
            x = list(map(Fraction, row['point']))
            verify.objective(p, x)
            check.report(p, dict(point=row['point'], prices=None))
    return data['families']


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--binary', type=Path)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    if args.binary or args.output:
        if not (args.binary and args.output):
            parser.error('Pass --binary and --output together to collect')
        data = collect(args.binary)
        replay(data)
        with args.output.open('xb') as f:
            f.write(c.formatted(data))
    else:
        data = json.loads(PUBLIC.read_bytes())
    print(replay(data))


if __name__ == '__main__':
    main()
