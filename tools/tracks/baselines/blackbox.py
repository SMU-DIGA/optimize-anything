"""External black-box optimisers behind the ask and tell protocol of `oa-tracks blackbox`.

One line per point on stdout, one value per line on stdin, an empty line means stop.
"""
import argparse
import math
import sys
import time

import numpy as np

from . import quiet

LOW, HIGH = -5.0, 5.0


class Stop(Exception):
    pass


class Problem:
    def __init__(self, dimension, budget, seconds):
        self.n, self.left, self.end = dimension, budget, time.monotonic() + seconds

    def __call__(self, x):
        if self.left <= 0 or time.monotonic() > self.end:
            raise Stop
        self.left -= 1
        x = np.clip(np.nan_to_num(np.asarray(x, float)), LOW, HIGH)
        print(' '.join(f'{v:.16e}' for v in x), file=self.answer, flush=True)
        line = sys.stdin.readline().strip()
        if not line:
            raise Stop
        return float(line)

    def start(self, rng, first):
        """The middle of the box, then random points."""
        return np.zeros(self.n) if first else rng.uniform(-4, 4, self.n)


def cma(f, seed):
    """pycma with BIPOP restarts and its own treatment of bounds."""
    import cma as pycma
    rng = np.random.default_rng(seed)
    options = dict(bounds=[LOW, HIGH], seed=seed % 2**31 + 1, verbose=-9, maxfevals=f.left)
    if f.n == 1:
        raise ValueError('pycma needs two dimensions')
    while f.left:
        pycma.fmin2(f, lambda: rng.uniform(-4, 4, f.n), 2, options | dict(maxfevals=f.left), restarts=9, bipop=True)


def lqcma(f, seed):
    """pycma's own surrogate method lq-CMA-ES, restarted from random points."""
    import cma as pycma
    rng = np.random.default_rng(seed)
    first = True
    while f.left:
        pycma.fmin_lq_surr2(f, f.start(rng, first), 2, dict(bounds=[LOW, HIGH], seed=int(rng.integers(1, 2**31)),
                                                           verbose=-9, maxfevals=f.left))
        first = False


def scipy_local(method, **options):
    def run(f, seed):
        from scipy.optimize import minimize
        rng = np.random.default_rng(seed)
        first = True
        while f.left:
            minimize(f, f.start(rng, first), method=method, bounds=[(LOW, HIGH)]*f.n, options=options)
            first = False
    run.__doc__ = f'scipy {method} with restarts, derivatives by finite differences where needed.'
    return run


def scipy_de(f, seed):
    """scipy differential evolution, population for about 20 generations, polished by L-BFGS-B."""
    from scipy.optimize import differential_evolution
    while f.left:
        size = max(5, f.left//20)
        differential_evolution(f, [(LOW, HIGH)]*f.n, popsize=size/f.n, maxiter=18, seed=seed, init='sobol', tol=1e-10)
        seed += 1


def nlopt(f, seed):
    """NLopt BOBYQA with restarts."""
    import nlopt as lib
    rng = np.random.default_rng(seed)
    first = True
    while f.left:
        o = lib.opt(lib.LN_BOBYQA, f.n)
        o.set_lower_bounds(LOW)
        o.set_upper_bounds(HIGH)
        o.set_min_objective(lambda x, _: f(x))
        o.set_initial_step(1.0)
        o.set_xtol_abs(1e-8)
        o.set_maxeval(f.left)
        try:
            o.optimize(f.start(rng, first))
        except (lib.RoundoffLimited, RuntimeError, ValueError):
            pass  # A failed local search is followed by the next start.
        first = False


METHODS = {'cma': cma, 'lq-cma': lqcma, 'scipy': scipy_local('L-BFGS-B'), 'powell': scipy_local('Powell'),
           'scipy-de': scipy_de, 'nlopt': nlopt}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('method', choices=METHODS)
    parser.add_argument('--dimension', type=int, required=True)
    parser.add_argument('--budget', type=int, required=True)
    parser.add_argument('--time', type=float, default=math.inf)
    parser.add_argument('--seed', type=int, default=1)
    args = parser.parse_args()
    Problem.answer = quiet()
    try:
        METHODS[args.method](Problem(args.dimension, args.budget, args.time), args.seed)
    except (Stop, BrokenPipeError):
        pass


if __name__ == '__main__':
    main()
