"""External solvers for capacitated vehicle routing. One thread, same limit."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time

import numpy as np

from . import quiet
from ..check.cvrp import read

START = time.monotonic()


def model(raw):
    """(capacity, node numbers with the depot first, coordinates, demands, rounded distance matrix)."""
    capacity, depot, points, demand = read(raw)
    nodes = [depot] + sorted(points.keys() - {depot})
    p = np.array([points[v] for v in nodes])
    r = np.sqrt((p[:, None, 0] - p[None, :, 0])**2 + (p[:, None, 1] - p[None, :, 1])**2)
    return capacity, nodes, p, [demand[v] for v in nodes], np.floor(r + 0.5).astype(np.int64)


def pyvrp(raw, seconds, seed):
    """PyVRP, an open hybrid genetic search, with default parameters and as many vehicles as customers."""
    import pyvrp as lib
    from pyvrp.stop import MaxRuntime
    capacity, nodes, points, demand, d = model(raw)
    # Costs come from the matrix. SWAP* and the crossover use the coordinates to find routes that overlap.
    at = np.rint(1000*(points - points.min(0))).astype(int).tolist()
    clients = [lib.Client(x, y, delivery=[q]) for (x, y), q in zip(at[1:], demand[1:])]
    data = lib.ProblemData(clients, [lib.Depot(*at[0])], [lib.VehicleType(len(clients), [capacity])], [d], [np.zeros_like(d)])
    left = max(0.01, seconds - (time.monotonic() - START) - 0.1)
    result = lib.solve(data, MaxRuntime(left), seed=seed, collect_stats=False, display=False)
    if not result.is_feasible():
        raise RuntimeError('PyVRP found no feasible routes within the limit')
    routes = [[nodes[v] for v in route] for route in result.best.routes()]
    return dict(objective=int(result.cost()), solution=routes, trace=[], stats=dict(iterations=result.num_iterations))


def ortools(raw, seconds, seed):
    """OR-Tools routing, savings start and guided local search. It takes no seed."""
    from ortools.constraint_solver import pywrapcp, routing_enums_pb2 as enums
    capacity, nodes, _, demand, d = model(raw)
    # Unused vehicles slow the search down, so the fleet is about a third above the least number.
    fleet = min(len(nodes) - 1, -(-13*sum(demand)//(10*max(1, capacity))) + 3)
    index = pywrapcp.RoutingIndexManager(len(nodes), fleet, 0)
    routing = pywrapcp.RoutingModel(index)
    routing.SetArcCostEvaluatorOfAllVehicles(routing.RegisterTransitMatrix(d.tolist()))
    routing.AddDimension(routing.RegisterUnaryTransitVector(demand), 0, capacity, True, 'load')
    trace = []

    def log():
        value = routing.CostVar().Max()
        if not trace or value < trace[-1][1]:
            trace.append((time.monotonic() - START, value))
    routing.AddAtSolutionCallback(log)
    p = pywrapcp.DefaultRoutingSearchParameters()
    p.first_solution_strategy = enums.FirstSolutionStrategy.SAVINGS
    p.local_search_metaheuristic = enums.LocalSearchMetaheuristic.GUIDED_LOCAL_SEARCH
    p.time_limit.FromMilliseconds(max(1, int(1000*(seconds - (time.monotonic() - START) - 0.05))))
    found = routing.SolveWithParameters(p)
    if found is None:
        raise RuntimeError('Routing found no solution within the limit')
    routes = []
    for v in range(fleet):
        route, at = [], found.Value(routing.NextVar(routing.Start(v)))
        while not routing.IsEnd(at):
            route.append(nodes[index.IndexToNode(at)])
            at = found.Value(routing.NextVar(at))
        if route:
            routes.append(route)
    return dict(objective=found.ObjectiveValue(), solution=routes, trace=trace, stats=dict(status=routing.status()))


def hgs(raw, seconds, seed):
    """HGS-CVRP of Vidal (2022) in C++, the reference implementation of hybrid genetic search, default parameters.

    Built from https://github.com/vidalt/HGS-CVRP at commit 1a927955 with `g++ -O3 -std=c++17 -DNDEBUG`.
    Its limit counts processor time, which on a busy host is no less than what the others get.
    """
    program = Path(__file__).resolve().parents[3]/'artifacts/tracks/ext/hgs-cvrp'
    capacity, nodes, points, demand, _ = model(raw)
    with tempfile.TemporaryDirectory() as folder:
        source, target = Path(folder)/'in.vrp', Path(folder)/'out.sol'
        rows = ''.join(f'{i} {x} {y}\n' for i, (x, y) in enumerate(points.tolist(), 1))
        loads = ''.join(f'{i} {q}\n' for i, q in enumerate(demand, 1))
        source.write_text(f'NAME : x\nCOMMENT : x\nTYPE : CVRP\nDIMENSION : {len(nodes)}\nEDGE_WEIGHT_TYPE : EUC_2D\nCAPACITY : {capacity}\n'
                          f'NODE_COORD_SECTION\n{rows}DEMAND_SECTION\n{loads}DEPOT_SECTION\n1\n-1\nEOF\n')
        left = max(0.01, seconds - (time.monotonic() - START) - 0.1)
        subprocess.run([program, source, target, '-t', f'{left:.2f}', '-seed', str(seed)], check=True, stdout=subprocess.DEVNULL)
        lines = target.read_text().splitlines()
    routes = [[nodes[int(v)] for v in line.split(':')[1].split()] for line in lines if line.startswith('Route')]
    return dict(objective=int(float(lines[-1].split()[-1])), solution=routes, trace=[], stats={})


METHODS = {'pyvrp': pyvrp, 'ortools': ortools, 'hgs': hgs}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('method', choices=METHODS)
    parser.add_argument('input', type=Path)
    parser.add_argument('--time', type=float, default=30)
    parser.add_argument('--seed', type=int, default=1)
    args = parser.parse_args()
    answer = quiet()
    try:
        result = METHODS[args.method](args.input.read_bytes(), args.time, args.seed)
    except (RuntimeError, ValueError) as error:
        sys.exit(str(error))
    print(json.dumps(dict(method=args.method, bound=None, evidence=None) | result), file=answer, flush=True)


if __name__ == '__main__':
    main()
