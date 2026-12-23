"""PyVRP for the vehicle routing family. One thread, same limit."""
import argparse
import json
from pathlib import Path
import sys
import time

from . import quiet
from ..check.vrp import SCALE

START = time.monotonic()
ROUNDING = {10: 'dimacs', 1000: 'exact', 1: 'round'}


def pyvrp(path, seconds, seed):
    """PyVRP, an open hybrid genetic search, with default parameters and its own reader."""
    import pyvrp as lib
    from pyvrp.stop import MaxRuntime
    kind = next(line.split(':')[1].strip() for line in path.read_text().splitlines() if line.startswith('TYPE'))
    if kind not in SCALE:
        raise ValueError(f'Unsupported TYPE {kind}')
    data = lib.read(path, ROUNDING[SCALE[kind][0]])
    left = max(0.01, seconds - (time.monotonic() - START) - 0.1)
    result = lib.solve(data, MaxRuntime(left), seed=seed, collect_stats=False, display=False)
    if not result.is_feasible():
        raise RuntimeError('PyVRP found no feasible routes within the limit')
    # The reader keeps the vehicles of a type, counted from zero, in its name.
    free = [iter(t.name.split(',')) for t in data.vehicle_types()]
    routes = [[int(next(free[r.vehicle_type()])) + 1, [v + 1 for v in r.visits()]] for r in result.best.routes()]
    return dict(objective=int(result.cost()), solution=routes, trace=[], stats=dict(iterations=result.num_iterations))


METHODS = {'pyvrp': pyvrp}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('method', choices=METHODS)
    parser.add_argument('input', type=Path)
    parser.add_argument('--time', type=float, default=30)
    parser.add_argument('--seed', type=int, default=1)
    args = parser.parse_args()
    answer = quiet()
    try:
        result = METHODS[args.method](args.input, args.time, args.seed)
    except (RuntimeError, ValueError) as error:
        sys.exit(str(error))
    print(json.dumps(dict(method=args.method, bound=None, evidence=None) | result), file=answer, flush=True)


if __name__ == '__main__':
    main()
