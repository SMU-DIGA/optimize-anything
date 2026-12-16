"""Single fresh PyVRP process, invoked in an empty working directory."""
import json
from pathlib import Path
import sys
from time import monotonic_ns

import pyvrp
from pyvrp.stop import MaxRuntime


def main():
    src = Path('input.vrp')
    src.write_bytes(sys.stdin.buffer.read())
    # Integer coordinates imply no half-integer Euclidean edge lengths.
    data = pyvrp.read(src, round_func='round')
    if data.num_depots != 1 or data.num_vehicles != data.num_clients:
        raise ValueError('Expected one depot and free fleet size')
    stop = MaxRuntime(float(sys.argv[2]))
    start = monotonic_ns()
    result = pyvrp.solve(data, stop, seed=int(sys.argv[1]), collect_stats=False)
    record = dict(solve_ns=monotonic_ns() - start, iterations=result.num_iterations)
    if result.is_feasible():
        record.update(cost=result.cost(), routes=[r.visits() for r in result.best.routes()])
    print(json.dumps(record, allow_nan=False))


if __name__ == '__main__':
    main()
