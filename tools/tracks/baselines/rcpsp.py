"""External solvers for single-mode project scheduling. One thread, same limit."""
import argparse
import json
from pathlib import Path
import time

from . import quiet
from ..check.rcpsp import read

START = time.monotonic()


def cpsat(model, seconds, seed):
    """OR-Tools CP-SAT with intervals, cumulatives and a makespan variable.

    The bound comes without evidence that the checker can repeat, so it is only a statistic.
    """
    from ortools.sat.python import cp_model
    duration, demand, capacity, after = model
    horizon = sum(duration)
    m = cp_model.CpModel()
    start = [m.new_int_var(0, horizon - d, f's{j}') for j, d in enumerate(duration)]
    task = [m.new_fixed_size_interval_var(s, d, f'i{j}') for j, (s, d) in enumerate(zip(start, duration))]
    end = m.new_int_var(0, horizon, 'makespan')
    for i, succ in enumerate(after):
        m.add(start[i] + duration[i] <= end)
        for j in succ:
            m.add(start[i] + duration[i] <= start[j])
    for q, cap in zip(demand, capacity):
        jobs = [j for j, x in enumerate(q) if x]
        m.add_cumulative([task[j] for j in jobs], [q[j] for j in jobs], cap)
    m.minimize(end)
    trace = []

    class Log(cp_model.CpSolverSolutionCallback):
        def on_solution_callback(self):
            trace.append((time.monotonic() - START, self.objective_value))

    s = cp_model.CpSolver()
    s.parameters.num_workers = 1
    s.parameters.interleave_search = True  # One worker alone would use a single strategy and no large neighbourhoods.
    s.parameters.random_seed = seed
    s.parameters.max_time_in_seconds = max(0.01, seconds - (time.monotonic() - START) - 0.05)
    status = s.solve(m, Log())
    found = status in (cp_model.OPTIMAL, cp_model.FEASIBLE)
    return dict(objective=s.objective_value if found else None,
                solution=[s.value(x) for x in start] if found else None, trace=trace,
                stats=dict(status=s.status_name(status), unchecked_bound=s.best_objective_bound))


METHODS = {'cpsat': cpsat}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('method', choices=METHODS)
    parser.add_argument('input', type=Path)
    parser.add_argument('--time', type=float, default=30)
    parser.add_argument('--seed', type=int, default=1)
    args = parser.parse_args()
    answer = quiet()
    result = METHODS[args.method](read(args.input.read_bytes()), args.time, args.seed)
    print(json.dumps(dict(method=args.method, bound=None, evidence=None) | result), file=answer, flush=True)


if __name__ == '__main__':
    main()
