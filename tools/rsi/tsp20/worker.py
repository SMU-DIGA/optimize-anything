"""One cold worker. Read a single TSPLIB instance on stdin. No reference cost input."""
from pathlib import Path
import sys
from time import monotonic

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from track_combinatorial import _hungarian, _local_tour
from tsp20.panel import digest, encode, parse
from tsp20.verify import check


def solve(raw, start):
    _, _, cost = parse(raw)
    checkpoints = {}

    def record(stage, witness, previous=None):
        endpoints = check(cost, stage, witness, previous)
        checkpoints[stage] = dict(cost=endpoints[0], lower=endpoints[1],
                                  seconds=monotonic()-start, witness=witness)
        return endpoints

    _, u, v = _hungarian(cost, forbid_self=True)
    base = dict(tour=_local_tour(cost), row_dual=u, col_dual=v)
    a = record('base', base)

    from tsp20 import search20
    first = search20.improve(cost, base['tour'].copy(), a[1])
    b = record('v20', first, a)

    from tsp20 import search21
    final = search21.improve(cost, first['tour'].copy(), b[1])
    record('v21', final, b)
    return dict(input_sha256=digest(raw), matrix_sha256=digest(encode(cost)), stages=checkpoints)


if __name__ == '__main__':
    sys.stdout.buffer.write(encode(solve(sys.stdin.buffer.read(), float(sys.argv[1]))))
