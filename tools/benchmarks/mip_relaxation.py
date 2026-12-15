"""Post-hoc MIPLIB root LP experiment. Does not change any timed result.

Replay a relaxation certificate on the original rows and bounds without using
the proposal code. For feasible x >= 0, signed row and upper-bound prices give
b'y + u'z <= x'(A'y + z) <= c'x. Equality at a feasible *continuous* point
proves the relaxation optimum, even when the integer problem is infeasible.
"""
import argparse
import csv
from fractions import Fraction as F
from io import StringIO
from pathlib import Path
import sys

from protocol import CACHE, PUBLIC, ROOT, decode, digest, encode, frozen, require
from run import payload

sys.path.append(str(ROOT/'tools/rsi'))
from v7.mps import parse

ARCHIVE = PUBLIC/'mip-relaxations.jsonl'
TABLE = PUBLIC/'mip-relaxations.csv'
PIN = '640a63de7c53794dfc86060a15faa4041a252a44fb5f7689c167b18e06475e64'


def number(s):
    require(type(s) is str and 0 < len(s) <= 4096, 'Invalid rational')
    value = F(s)
    require(str(value) == s, 'Noncanonical rational')
    return value


def verify(problem, proof):
    """Check a relaxation point and dual, and count nonintegral integer columns."""
    names, rows, upper = problem['names'], problem['rows'], problem['upper']
    prices = proof['dual']
    expected = {str(i) for i in range(len(rows))} | {
        f'u{j}' for j, u in enumerate(upper) if u is not None}
    require(set(proof)=={'point','dual','objective'} and set(proof['point'])==set(names)
            and set(prices)==expected, 'Wrong relaxation proof dimensions')
    x = [number(proof['point'][k]) for k in names]
    reduced = list(problem['cost'])
    lower = F(0)
    for j, (v, u) in enumerate(zip(x, upper, strict=True)):
        require(v >= 0 and (u is None or v <= u), 'Invalid variable bound')
        if u is not None:
            y = number(prices[f'u{j}'])
            require(y <= 0, 'Wrong upper bound price')
            reduced[j] -= y
            lower += u*y
    for i, (kind, a, b) in enumerate(rows):
        y = number(prices[str(i)])
        slack = b - sum(v*c for v,c in zip(x, a, strict=True) if c)
        require((kind=='L' and slack>=0 and y<=0) or (kind=='G' and slack<=0 and y>=0)
                or (kind=='E' and slack==0), 'Invalid row or price')
        lower += b*y
        for j, coeff in enumerate(a):
            if coeff:
                reduced[j] -= y*coeff
    require(min(reduced) >= 0, 'Dual infeasible')
    value = sum(c*v for c,v in zip(problem['cost'], x, strict=True))
    require(value == lower == number(proof['objective']), 'Nonzero gap or incorrect objective')
    return sum(integer and v.denominator!=1 for integer,v in zip(problem['integer'], x, strict=True))


def cases():
    return [r for r in frozen().values() if r['family']=='mip' and r['split']=='fresh'
            and r['scope']=='attempt']


def read_problem(cache, model):
    try:
        return parse(payload(cache, model))
    except ValueError as err:
        if str(err) != 'Multiple objectives':
            raise
        return None


def propose(cache):
    """Run the archived root solver in isolation. No integer search or reference values."""
    from v7.root import _relax

    for spec in cases():
        p = read_problem(cache, spec)
        row = dict(name=spec['name'], sha256=spec['sha256'])
        if p is None:
            yield dict(row, status='reader_rejected')
            continue
        proof = _relax(p)
        if proof is None:
            yield dict(row, status='no_root_certificate')
            continue
        proof.pop('iterations')
        yield dict(row, status='lp_optimal', proof=proof, fractional=verify(p,proof))


def summarize(raw, cache=None):
    out = StringIO()
    w = csv.writer(out, lineterminator='\n')
    w.writerow(('name', 'sha256', 'root_status', 'lp_objective', 'fractional_integer_columns'))
    for spec, line in zip(cases(), raw.splitlines(), strict=True):
        row = decode(line)
        require(encode(row)==line and row['name']==spec['name'] and row['sha256']==spec['sha256'],
                'Wrong diagnostic input or order')
        ok = row['status']=='lp_optimal'
        require(row['status'] in ('lp_optimal','no_root_certificate','reader_rejected')
                and set(row)==({'name','sha256','status'} | ({'proof','fractional'} if ok else set())),
                'Unexpected diagnostic result')
        if cache is not None:
            p = read_problem(cache, spec)
            require((p is None)==(row['status']=='reader_rejected'), 'Reader outcome changed')
            if ok:
                require(verify(p, row['proof']) == row['fractional'], 'Wrong fractional count')
        w.writerow((row['name'],row['sha256'],row['status'],
                    row['proof']['objective'] if ok else '',row.get('fractional','')))
    return out.getvalue().encode()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_mutually_exclusive_group(required=True)
    commands.add_argument('--check', action='store_true', help='Check published files offline')
    commands.add_argument('--verify', action='store_true', help='Replay with original MPS files')
    commands.add_argument('--run', type=Path, help='Recompute in a new directory with NumPy')
    parser.add_argument('--cache', type=Path, default=CACHE)
    args = parser.parse_args()
    if args.run:
        data = b''.join(encode(r)+b'\n' for r in propose(args.cache))
        table = summarize(data, args.cache)
        args.run.mkdir(parents=True, exist_ok=False)
        (args.run/ARCHIVE.name).write_bytes(data)
        (args.run/TABLE.name).write_bytes(table)
    else:
        data = ARCHIVE.read_bytes()
        require(digest(data)==PIN, 'Changed relaxation archive')
        table = summarize(data, args.cache if args.verify else None)
        require(table==TABLE.read_bytes(), 'Stale relaxation diagnostics')
    print(table.decode(), end='')
