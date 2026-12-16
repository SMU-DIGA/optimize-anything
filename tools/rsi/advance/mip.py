"""Budgeted sparse MILP proposals. Acceptance always uses the original rational model."""
from contextlib import suppress
from time import monotonic

from milp import bounds17, check17, dual, neighborhood19, polish, primal, refine, repair18
from milp.verify import bound, objective
from advance.primal import branch, residual


def _tokens(vector):
    try:
        tokens = list(map(str, vector))
    except ValueError:
        return None  # Python also limits the size of integer conversions.
    return tokens if all(len(token) <= 2048 for token in tokens) else None


def solve(p, end, stage, checkpoint=None):
    """Return checked original-coordinate points, row prices and optional split proof."""
    start = monotonic()
    result = dict(point=None, prices=None, bound17=None)
    if start >= end:
        return result
    end = min(end, start + 5)
    budget = end - start
    prices = [0] * len(p['rows'])
    lower = bound(p, prices)
    if lower is not None:
        result['prices'] = _tokens(prices)
    seed = None
    # Numerical failures and rejected witnesses must preserve checked endpoints.
    with suppress(ValueError, ArithmeticError):
        prices, seed = dual.propose(p, start + 0.34 * budget)
        if prices is not None:
            value = bound(p, prices)
            tokens = _tokens(prices)
            if tokens is not None and value is not None and (lower is None or value > lower):
                lower, result['prices'] = value, tokens

    point = cost = None

    def offer(trial):
        nonlocal point, cost
        if trial is None or monotonic() >= end:
            return False
        try:
            value = objective(p, trial)
        except ValueError:
            return False
        if cost is not None and value >= cost:
            return False
        tokens = _tokens(trial)
        if tokens is None:
            return False
        point, cost, result['point'] = trial.copy(), value, tokens
        return True

    with suppress(ValueError, ArithmeticError):
        offer(primal.propose(p, seed, start + 0.55 * budget))
    if checkpoint:
        checkpoint(26, result.copy())
    if stage < 27:
        return result

    def run(search, fraction):
        now = monotonic()
        if now < end and (cost is None or cost != lower):
            with suppress(ValueError, ArithmeticError):
                search(p, point, min(end, now + budget * fraction), offer)

    run(residual, 0.12)
    run(polish.improve, 0.09)
    run(refine.improve, 0.21)
    run(repair18.improve, 0.18)
    if checkpoint:
        checkpoint(27, result.copy())
    if stage < 28:
        return result
    run(neighborhood19.improve, 0.20)
    # With many fractional columns the depth-first tree rarely reaches a leaf.
    if seed is not None and sum(flag and abs(v - round(v)) > 1e-7
                                for flag, v in zip(p['integer'], seed)) <= 80:
        run(branch, 0.31)
    if monotonic() < end and (cost is None or cost != lower):
        with suppress(ValueError, ArithmeticError):
            cert = bounds17.propose(p, lower, end)
            if cert is not None:
                value = check17.verify(p, cert)
                if (lower is None or value > lower) and (cost is None or value <= cost):
                    result['bound17'] = cert
    return result
