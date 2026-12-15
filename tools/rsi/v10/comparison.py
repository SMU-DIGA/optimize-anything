"""Describe peer bounds beside verified endpoints without changing the v10 score."""
import argparse
import csv
from decimal import Decimal, localcontext
from fractions import Fraction as F
from io import StringIO
from math import isfinite
from pathlib import Path
from statistics import median
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from v10 import audit
from v10.panel10 import OA, PEERS, PUBLIC, REPEATS, digest, frozen, inputs, read, require


def decimal(q):
    # The measured public bounds have terminating decimal expansions.
    with localcontext() as ctx:
        ctx.prec = 128
        d = Decimal(q.numerator) / Decimal(q.denominator)
    return format(d, 'f') if F(d) == q else str(q)


def rows(groups, names):
    for name in sorted(names):
        for engine in (*OA, *PEERS):
            attempts = groups[name, engine]
            require(len(attempts) == REPEATS, 'Incomplete comparison')
            exact = engine in OA
            field = 'objective' if exact else 'checked_objective'
            hi, lo, gap = '', '', ''
            if all('checked_objective' in r for r in attempts):
                worst = max(F(str(r[field])) for r in attempts)
                hi = decimal(worst)
                values = ([audit.prior.bound(r) for r in attempts] if exact else
                          [F(str(r['bound'])) if type(r.get('bound')) in (float, int)
                           and isfinite(r['bound']) else None for r in attempts])
                if None not in values:
                    weakest = min(values)
                    lo = decimal(weakest)
                    # Numerical solvers can differ by floating-point dust.
                    gap = decimal(max(F(0), worst-weakest))
            yield dict(name=name, engine=engine,
                       bound_kind='certified' if exact else 'reported_numerical',
                       worst_objective=hi, weakest_lower=lo, open_gap=gap,
                       median_ms=round(1000*median(r['elapsed_s'] for r in attempts), 3))


def render():
    files = read(PUBLIC/'summary.json')['files']
    for name in audit.FILES:
        require(digest((PUBLIC/name).read_bytes()) == files[name], 'Changed archive')
    data = inputs(public=False)
    models = frozen(data)
    groups = audit.replay(PUBLIC, models, data)
    items = list(rows(groups, [n for n,m in models.items() if m['panel'] == 'public']))
    stream = StringIO()
    writer = csv.DictWriter(stream, fieldnames=list(items[0]), lineterminator='\n')
    writer.writeheader()
    writer.writerows(items)
    return stream.getvalue().encode()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    path = PUBLIC/'bounds.csv'
    payload = render()
    if args.check:
        require(path.read_bytes() == payload, 'Stale public comparison')
    else:
        path.write_bytes(payload)
