"""Post-hoc sensitivity of two search components to earlier incumbents on salvage-5.

--check replays all archived vectors and recomputes the table without an LP solver.
--repeat regenerates the starting points and compares every resulting vector.
Neither cross-start selection nor a different default is used in the CLI.
"""
import argparse
from fractions import Fraction
import gzip
from time import monotonic

from . import fresh39, stress41
from .ablation41 import PUBLIC, check, objective, refit41
from .peers import decode, digest, require
from advance import dive39, mip, primal
from milp import neighborhood19

ARCHIVE = 'starts.json.gz'
MODEL = 'a3aeed8181f1a22ef91442039c3b7c78c34a31f5939a235f6d0f8c48556622a4'


def problem():
    raw = next(raw for meta, raw, _ in stress41.generate() if meta['name'] == 'salvage-5')
    require(digest(raw) == MODEL, 'Changed model')
    return check.read(raw)


def collect():
    p = problem()
    deadline = monotonic() + 30
    v27 = list(map(Fraction, mip.solve(p, deadline, 27)['point']))
    points = [v27]
    costs = [objective(p, v27)]

    def offer(x):
        value = objective(p, x)
        if value >= costs[-1]:
            return False
        points.append(x.copy())
        costs.append(value)
        return True

    for search in (neighborhood19.improve, primal.branch):
        search(p, points[-1], deadline, offer)
    require(monotonic() < deadline, 'Starting point collection interrupted')
    rows = []
    for point in points:
        deadline = monotonic() + 30
        dived = dive39.improve(p, point, deadline) or point
        refit = refit41.improve(p, dived, deadline, limit=1600) or dived
        require(monotonic() < deadline, 'Search interrupted')
        rows.append([list(map(str, x)) for x in (point, dived, refit)])
    return dict(model=MODEL, points=rows)


def report(data):
    p = problem()
    rows = data['points']
    require(data == dict(model=MODEL, points=rows) and len(rows) == 21, 'Wrong model or count')
    table = []
    for i, row in enumerate(rows):
        require(len(row) == 3 and all(type(x) is list for x in row), 'Missing vector')
        start, dive, final = (check.canonical(p, dict(point=x, prices=None))[0] for x in row)
        require(start >= dive >= final, 'Lost incumbent')
        require(not i or table[-1]['start'] > start, 'Starting points out of order')
        table.append(dict(index=i, start=start, dive=dive, refit=final))
    return fresh39.csv_bytes(table)


def audit():
    archive = gzip.decompress((PUBLIC/ARCHIVE).read_bytes())
    require(digest(archive) == 'a38e003d51aa97e44d4db9bd42156cb62e0c2ca2e1e8277ab1fb4bbe5aa36ebe',
            'Changed start or continuation')
    data = decode(archive)
    require(report(data) == (PUBLIC/'starts.csv').read_bytes(), 'Changed table')
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--check', action='store_true')
    mode.add_argument('--repeat', action='store_true')
    args = parser.parse_args()
    data = audit()
    if args.repeat:
        require(collect() == data, 'Different generated trajectory')
    print('Checked 21 starting points and 42 continuations on one diagnostic model')


if __name__ == '__main__':
    main()
