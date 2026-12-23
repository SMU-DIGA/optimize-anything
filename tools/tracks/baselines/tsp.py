"""External solvers for the symmetric travelling salesman problem. One thread, same limit."""
import argparse
import json
from multiprocessing import get_context
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import time

from . import quiet
from ..check.tsp import read

START = time.monotonic()
# Routing keeps a full matrix, which fills most of a short limit beyond this size.
ROUTING_LIMIT = 6000


def matrix(raw):
    """Full distance matrix. Coordinates go through numpy, the rest through the checker's function."""
    import numpy as np
    n, d, fixed = read(raw)
    text = raw.decode()
    kind = next(l.split(':', 1)[1].strip() for l in text.splitlines() if l.startswith('EDGE_WEIGHT_TYPE'))
    if kind not in ('EUC_2D', 'CEIL_2D'):
        return np.array([[d(i, j) if i != j else 0 for j in range(n)] for i in range(n)], np.int64), fixed
    values = np.array(text.split('NODE_COORD_SECTION', 1)[1].split()[:3*n], float).reshape(n, 3)
    p = values[np.argsort(values[:, 0]), 1:]
    r = np.sqrt((p[:, None, 0] - p[None, :, 0])**2 + (p[:, None, 1] - p[None, :, 1])**2)
    return (np.ceil(r) if kind == 'CEIL_2D' else np.floor(r + 0.5)).astype(np.int64), fixed


def ortools(raw, seconds, seed):
    """OR-Tools routing, cheapest arc start and guided local search. It takes no seed."""
    from ortools.constraint_solver import pywrapcp, routing_enums_pb2 as enums
    n = read(raw)[0]
    if n > ROUTING_LIMIT:
        raise ValueError(f'The routing model needs a full matrix. Limit {ROUTING_LIMIT} cities')
    m, fixed = matrix(raw)
    index = pywrapcp.RoutingIndexManager(n, 1, 0)
    model = pywrapcp.RoutingModel(index)
    model.SetArcCostEvaluatorOfAllVehicles(model.RegisterTransitMatrix(m.tolist()))
    for a, b in fixed:
        options = []
        for i, j in ((a, b), (b, a)):
            target = model.End(0) if j == 0 else index.NodeToIndex(j)
            options.append(model.NextVar(index.NodeToIndex(i)) == target)
        model.solver().Add(options[0] + options[1] >= 1)
    trace = []

    def log():
        trace.append((time.monotonic() - START, model.CostVar().Max()))
    model.AddAtSolutionCallback(log)
    p = pywrapcp.DefaultRoutingSearchParameters()
    p.first_solution_strategy = enums.FirstSolutionStrategy.PATH_CHEAPEST_ARC
    p.local_search_metaheuristic = enums.LocalSearchMetaheuristic.GUIDED_LOCAL_SEARCH
    p.time_limit.FromMilliseconds(max(1, int(1000*(seconds - (time.monotonic() - START) - 0.05))))
    found = model.SolveWithParameters(p)
    if found is None:
        raise RuntimeError('Routing found no tour within the limit')
    tour, at = [], model.Start(0)
    while not model.IsEnd(at):
        tour.append(index.IndexToNode(at) + 1)
        at = found.Value(model.NextVar(at))
    best = []
    for t, v in trace:
        if not best or v < best[-1][1]:
            best.append((t, v))
    return dict(objective=found.ObjectiveValue(), solution=tour, trace=best, stats=dict(status=model.status()))


def _lkh(problem, params, pipe):
    from elkai import _elkai
    os.dup2(os.open(os.devnull, os.O_WRONLY), 1)
    pipe.send(_elkai.solve_problem(params, problem))


def lkh(raw, seconds, seed):
    """LKH with default parameters through elkai (LKH is free for academic and non-commercial use only).

    Coordinates go in unchanged. This build reads explicit weights only as a full
    matrix and stops at FIXED_EDGES_SECTION, so those become a matrix in which a
    fixed edge is far cheaper than any other. LKH looks at its time limit only between
    trials, not during preprocessing, so the run is a child process that is
    stopped at the limit. A run stopped before its first complete run has no tour.
    """
    n, _, fixed = read(raw)
    lines = [l.rstrip() for l in raw.decode().splitlines()]
    if fixed or any('EXPLICIT' in l for l in lines):
        m, _ = matrix(raw)
        discount = 10*int(abs(m).max())
        for a, b in fixed:
            m[a, b] -= discount
            m[b, a] -= discount
        lines = ['TYPE : TSP', f'DIMENSION : {n}', 'EDGE_WEIGHT_TYPE : EXPLICIT', 'EDGE_WEIGHT_FORMAT : FULL_MATRIX',
                 'EDGE_WEIGHT_SECTION', *(' '.join(map(str, row)) for row in m.tolist())]
    # Only the plain type name is accepted.
    lines = ['TYPE : TSP' if l.startswith('TYPE') else l for l in lines]
    with TemporaryDirectory() as folder:
        file = Path(folder)/'best.tour'
        left = seconds - (time.monotonic() - START) - 0.1
        params = (f'PROBLEM_FILE = :stdin:\nRUNS = 100000\nSEED = {seed}\nTOUR_FILE = {file}\n'
                  f'TIME_LIMIT = {left:.2f}\nTOTAL_TIME_LIMIT = {left:.2f}\n')
        context = get_context('fork')
        ours, theirs = context.Pipe(False)
        child = context.Process(target=_lkh, args=('\n'.join(lines) + '\n', params, theirs))
        child.start()
        theirs.close()
        tour, early = None, True
        try:
            if ours.poll(max(0.0, left + 0.15)):
                tour = ours.recv()
        except EOFError:
            early = False
        child.kill()
        child.join()
        if tour is None and file.exists():
            tokens = file.read_text().split('TOUR_SECTION', 1)[-1].split()
            tour = [int(t) for t in tokens[:n]]
        if not tour or len(tour) != n:
            raise RuntimeError('LKH found no tour within the limit' if early else 'LKH stopped without a tour')
    return dict(solution=tour, objective=None, trace=[], stats=dict(licence='academic'))


METHODS = {'ortools': ortools, 'lkh': lkh}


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
