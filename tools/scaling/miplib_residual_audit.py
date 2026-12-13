#!/usr/bin/env python3
"""Independent, instance-specific optimality audit for markshare_4_0.

The original equations are A x + s = b, x binary, s continuous nonnegative.
All entries of A and b are integers, so any feasible s is integral. Thus a
unit-cost point is optimal if no binary subset of columns sums exactly to b.
The standalone enumeration is not a solver claim or an RSI acceptance rule.
"""
import argparse
from collections import defaultdict
import gzip
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile

NAME = 'markshare_4_0'
PIN = '1a1feb04f5637db9f69be53bd6224fcd9fe5b8d750870d9b2002b535d25f4353'
MAX_BITS = 30


def require(ok, message):
    if not ok:
        raise ValueError(message)


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def digest(data):
    return sha256(data).hexdigest()


def source(cache):
    data = (cache / (NAME + '.mps.gz')).read_bytes()
    require(digest(data) == PIN, 'wrong compressed MPS hash')
    return gzip.decompress(data)


def structure(raw):
    """Read only this MPS layout. Use original integers, never rounded floats."""
    lines = [line.split() for line in raw.decode('ascii').splitlines() if line.strip()]
    sections = [lines.index([key]) for key in ('ROWS', 'COLUMNS', 'RHS', 'BOUNDS', 'ENDATA')]
    r, c, h, b, e = sections
    require(lines[0] == ['NAME', NAME] and r == 1 and r < c < h < b < e == len(lines)-1,
            'unexpected MPS sections')
    rows = [v[1] for v in lines[r+1:c] if len(v) == 2 and v[0] == 'E']
    require(1 <= len(rows) <= 8 and len(set(rows)) == len(rows)
            and lines[r+1:c] == [['E', row] for row in rows] + [['N', 'MINIMIZE']]
            and 'MINIMIZE' not in rows, 'expected equalities and a single cost row')

    def entries(records):
        values = defaultdict(dict)
        for record in records:
            require(len(record) in (3, 5), 'unexpected MPS record')
            column = values[record[0]]
            for row, value in zip(record[1::2], record[2::2], strict=True):
                require(row in rows + ['MINIMIZE'] and row not in column, 'duplicate or unknown row')
                column[row] = int(value)
        return values

    columns = lines[c+1:h]
    markers = [i for i, line in enumerate(columns) if "'MARKER'" in line]
    require(len(markers) == 2, 'expected one integer block')
    first, last = markers
    require(columns[first][1:] == ["'MARKER'", "'INTORG'"] and
            columns[last][1:] == ["'MARKER'", "'INTEND'"] and last == len(columns)-1,
            'invalid integer markers')
    slacks = entries(columns[:first])
    bits = entries(columns[first+1:last])
    require(0 < len(bits) <= MAX_BITS and not (bits.keys() & slacks.keys()), 'binary dimension or type')
    require(len(slacks) == len(rows) and all(col == {'MINIMIZE': 1, row: 1}
            for row, col in zip(rows, slacks.values())), 'expected one unit-cost slack per row')
    require(all('MINIMIZE' not in col for col in bits.values()), 'binary cost is not zero')
    require(lines[b+1:e] == [['UP', 'bnd', x, '1'] for x in bits], 'expected free bits and default slacks')
    rhs = entries(lines[h+1:b])
    require(list(rhs) == ['RHS'] and set(rhs['RHS']) == set(rows), 'unexpected RHS or offset')
    return list(slacks), {x: tuple(col.get(r, 0) for r in rows) for x, col in bits.items()}, tuple(
        rhs['RHS'][r] for r in rows)


def audit(raw, point):
    slacks, bits, rhs = structure(raw)
    require(set(point) == set(slacks) | bits.keys() and all(type(x) is int for x in point.values()),
            'invalid point names or values')
    require(all(point[x] in (0, 1) for x in bits) and all(point[s] >= 0 for s in slacks),
            'point violates domain')
    require(all(point[s] + sum(point[x] * col[i] for x, col in bits.items()) == rhs[i]
                for i, s in enumerate(slacks)), 'point violates original equality')
    cost = sum(point[s] for s in slacks)
    require(cost == 1, 'this audit requires a unit-cost feasible point')

    def sums(columns):
        values = [(0,) * len(rhs)]
        for col in columns:
            values += [tuple(a + b for a, b in zip(v, col)) for v in values]
        return values

    columns = list(bits.values())
    split = len(columns) // 2
    left = set(sums(columns[:split]))
    right = sums(columns[split:])
    hits = sum(tuple(b - v for b, v in zip(rhs, y)) in left for y in right)
    # Since cost is a nonnegative integer, eliminating zero raises the lower
    # bound by one. Do not use a published objective to establish either bound.
    lower = 0 if hits else 1
    require(cost == lower, 'a zero-cost feasible solution exists')
    return dict(bits=len(columns), equalities=len(rhs), left_subsets=2**split, distinct_left_sums=len(left),
                right_subsets=len(right), zero_cost_hits=hits, lower_bound=lower,
                feasible_cost=cost, optimal_value=cost)


def imported(raw):
    # Reconstruct the solver input for provenance, never for the mathematical
    # audit. The latter reads original MPS coefficients, types and bounds.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'rsi'))
    from benchmark_mps import load_mps
    return load_mps(raw, NAME)


def generate(raw, solver, checker):
    model = imported(raw)
    data = encode(model)
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / 'model.json'
        path.write_bytes(data)
        reply = json.loads(subprocess.check_output([solver, 'solve', path, '--json'], timeout=10))
        bundle = reply['bundle']
        require(bundle['model'] == model and bundle['feasible_solution'] == reply['result']['solution'],
                'wrong model or witness')
        evidence = encode(bundle)
        path.write_bytes(evidence)
        replay = json.loads(subprocess.check_output([checker, path], timeout=10))
        require(replay.get('accepted') is True and replay['claim'] == 'exact_feasible',
                'unexpected checker result')
    point = {v['name']: int(x) for v, x in zip(model['variables'], bundle['feasible_solution'], strict=True)}
    proof = audit(raw, point)
    require(str(proof['feasible_cost']) == replay['objective'], 'objective mismatch')
    return dict(instance=NAME, source_sha256=PIN, mps_sha256=digest(raw),
                solver_sha256=digest(solver.read_bytes()), checker_sha256=digest(checker.read_bytes()),
                input_sha256=digest(data), bundle_sha256=digest(evidence), checker_claim=replay['claim'],
                point=point, independent_audit=proof)


def verify(raw, record):
    require(record['instance'] == NAME and record['source_sha256'] == PIN
            and record['mps_sha256'] == digest(raw), 'input hash mismatch')
    proof = audit(raw, record['point'])
    require(encode(record['independent_audit']) == encode(proof), 'audit mismatch')
    model = imported(raw)
    bundle = dict(schema_version=2, model=model,
                  feasible_solution=[str(record['point'][v['name']]) for v in model['variables']])
    require(record['checker_claim'] == 'exact_feasible' and digest(encode(model)) == record['input_sha256']
            and digest(encode(bundle)) == record['bundle_sha256'], 'checker claim or evidence hash mismatch')
    return proof


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ('cache', 'output', 'solver', 'checker'):
        parser.add_argument('--' + key, type=Path, required=key in ('cache', 'output'))
    parser.add_argument('--verify', action='store_true', help='recheck point and math from original MPS only')
    args = parser.parse_args()
    raw = source(args.cache)
    if args.verify:
        record = json.loads(args.output.read_text())
    else:
        if not args.solver or not args.checker:
            parser.error('generation requires --solver and --checker')
        record = generate(raw, args.solver, args.checker)
    print(verify(raw, record))
    if not args.verify:
        args.output.write_text(json.dumps(record, indent=2) + '\n')
