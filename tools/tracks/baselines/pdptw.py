"""External solvers for pickup and delivery with time windows. One thread, same limit. PyVRP has no such problem."""
import argparse
import json
from pathlib import Path
import sys
import time

import numpy as np

from . import quiet
from ..check.pdptw import SCALE, read

START = time.monotonic()


def ortools(raw, seconds, seed):
    """OR-Tools routing, cheapest insertion of pairs and guided local search. It takes no seed."""
    from ortools.constraint_solver import pywrapcp, routing_enums_pb2 as enums
    from ortools.util.optional_boolean_pb2 import BOOL_TRUE
    vehicles, capacity, depot, points, rows = read(raw)
    nodes = [depot] + sorted(points.keys() - {depot})
    at = {v: i for i, v in enumerate(nodes)}
    xy = np.array([points[v] for v in nodes], float)
    d = np.floor(SCALE*np.sqrt(((xy[:, None] - xy[None])**2).sum(2)) + 0.5).astype(np.int64)
    t = (d + np.array([rows[v][3] for v in nodes])[:, None]).tolist()
    d = d.tolist()
    fleet = max(1, min(vehicles, len(nodes)//2))
    index = pywrapcp.RoutingIndexManager(len(nodes), fleet, 0)
    routing = pywrapcp.RoutingModel(index)
    routing.SetArcCostEvaluatorOfAllVehicles(routing.RegisterTransitMatrix(d))
    routing.AddDimension(routing.RegisterUnaryTransitVector([rows[v][0] for v in nodes]), 0, capacity, True, 'load')
    _, early, late, _, _ = rows[depot]
    routing.AddDimension(routing.RegisterTransitMatrix(t), max(0, late - early), late, False, 'time')
    clock = routing.GetDimensionOrDie('time')
    for v in nodes[1:]:
        q, early_v, late_v, _, other = rows[v]
        a = index.NodeToIndex(at[v])
        clock.CumulVar(a).SetRange(early_v, late_v)
        if q > 0:
            b = index.NodeToIndex(at[other])
            routing.AddPickupAndDelivery(a, b)
            routing.solver().Add(routing.VehicleVar(a) == routing.VehicleVar(b))
            routing.solver().Add(clock.CumulVar(a) <= clock.CumulVar(b))
    for k in range(fleet):
        clock.CumulVar(routing.Start(k)).SetRange(early, late)
        clock.CumulVar(routing.End(k)).SetRange(early, late)
    trace = []

    def log():
        value = routing.CostVar().Max()
        if not trace or value < trace[-1][1]:
            trace.append((time.monotonic() - START, value))
    routing.AddAtSolutionCallback(log)
    p = pywrapcp.DefaultRoutingSearchParameters()
    p.first_solution_strategy = enums.FirstSolutionStrategy.PARALLEL_CHEAPEST_INSERTION
    p.local_search_metaheuristic = enums.LocalSearchMetaheuristic.GUIDED_LOCAL_SEARCH
    # Two neighbourhoods that are off by default and helped on the development half.
    p.local_search_operators.use_global_cheapest_insertion_close_nodes_lns = BOOL_TRUE
    p.local_search_operators.use_global_cheapest_insertion_expensive_chain_lns = BOOL_TRUE
    p.time_limit.FromMilliseconds(max(1, int(1000*(seconds - (time.monotonic() - START) - 0.05))))
    found = routing.SolveWithParameters(p)
    if found is None:
        raise RuntimeError('Routing found no solution within the limit')
    routes = []
    for k in range(fleet):
        route, i = [], found.Value(routing.NextVar(routing.Start(k)))
        while not routing.IsEnd(i):
            route.append(nodes[index.IndexToNode(i)])
            i = found.Value(routing.NextVar(i))
        if route:
            routes.append(route)
    return dict(objective=found.ObjectiveValue(), solution=routes, trace=trace, stats=dict(status=routing.status()))


METHODS = {'ortools': ortools}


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
