"""Search dense binary packing problems. Every returned recipe needs fresh replay."""
from contextlib import suppress
from fractions import Fraction
from math import isfinite
from time import monotonic

from advance import batch55, clock, core54, coreprimal54, prices55, scan54
from milp import dual
from milp.verify import objective, require


def eligible(p):
    n = len(p['cost'])
    return (batch55.EXECUTABLE is not None and 7 <= len(p['rows']) <= 12 and 20 <= n <= 128
            and all(2*len(a) >= n for _,a,_ in p['rows']) and batch55.eligible(p))


def propose(p, end, stats):
    stats.update(ran=True, lp_calls=1, primal={}, method='batch_core')
    model = dual.solve_lp(p,end)
    if model is None:
        return None
    sol = model.getSolution()
    if not sol.dual_valid or not all(map(isfinite, sol.row_dual)):
        return None
    scale = core54.SCALE
    weights = [min(core54.MAX_DATA, max(0,round(-v*scale))) for v in sol.row_dual]
    until = min(end-0.2, monotonic()+0.85)
    point = coreprimal54.propose(p,until,[Fraction(v,scale) for v in weights],stats['primal'])
    if point is None:
        return None
    best = int(p['offset']-objective(p,point))
    width = min(19, (len(p['cost'])+1)//2)
    ceiling, *_, changes = core54.partition(p,weights,width)
    budget = scan54._budget([t[0] for t in changes],ceiling-scale*(best+1),batch55.MAX_VISITS)
    target = max(best+1,(ceiling-budget+scale-1)//scale)
    stats.update(start_profit=best, width=width, root_profit_bound=ceiling//scale, first_target=target)
    prices = []
    if len(changes) >= 16 and budget >= 0:
        with suppress(ValueError, ArithmeticError, RuntimeError):
            prices = prices55.propose(p, weights, end, limit=24, target=target, width=width, stats=stats)
    require(monotonic() < end, 'No time for batch search')
    result = batch55._run(p,weights,prices,width,target,timeout=clock.real(max(0.01,end-monotonic())))
    match = result.pop('point')
    if match is not None:
        profit = int(p['offset']-objective(p,match))
        require(profit >= target and profit+1 == result['target'], 'Invalid batch improvement')
        point, best = match, profit
    target = result.pop('target')
    stats.update(**result, prices=len(prices), profit=best, profit_bound=target-1,
                 stopped='optimal' if target == best+1 else 'partial')
    cert = dict(kind='batch_core', weights=list(map(str,weights)), width=str(width),
                prices=[list(map(str,y)) for y in prices], target=str(target))
    return dict(point=list(map(str,point)), prices=None, cuts=cert)
