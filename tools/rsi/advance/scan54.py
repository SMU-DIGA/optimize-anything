"""Time-bounded binary packing search. Verification has no numerical dependencies."""
from fractions import Fraction
from math import isfinite
from time import monotonic

from advance import core54
from milp import dual
from milp.verify import objective


def _budget(losses, wanted, visits):
    """Bound the number of tail subsets before an exact scan.

    Rounding each loss down overcounts potentially eligible subsets. Select
    the last full bucket fitting the allowance. This controls work only. A
    valid certificate must still exclude every completion by exact replay.
    """
    if wanted < 0:
        return -1
    k = visits.bit_length()
    if len(losses) >= k:
        # At this cost even all 2^k subsets of the cheapest k would fit.
        wanted = min(wanted, sum(losses[:k])-1)
    if wanted < 0:
        return -1
    unit = wanted//2048+1
    last = wanted//unit
    count = [1] + [0]*last
    for loss in losses:
        step = loss//unit
        if step > last:
            break
        for i in range(last,step-1,-1):
            count[i] = min(visits+1,count[i]+count[i-step])
    for i, number in enumerate(count):
        visits -= number
        if visits < 0:
            return i*unit-1
    return wanted


def _scan(p, y, incumbent, end, stats, max_visits):
    width = min(len(p['cost']), 13 if len(y) <= 10 else 12)
    ceiling, core, profits, columns, selected, base, free, changes = core54.partition(p,y,width)
    scale = core54.SCALE
    best = int(p['offset']-objective(p,incumbent))
    budget = _budget([d[0] for d in changes], ceiling-scale*(best+1), max_visits)
    target = max(best+1, (ceiling-budget+scale-1)//scale)
    stats.update(width=width, root_profit_bound=ceiling//scale, visits=0, first_target=target)
    if ceiling >= scale*target:
        masks = core54.Masks(profits,columns)
        # The stack represents subsets of flips by an increasing sequence
        # of column positions. New feasible plans can only raise the target.
        stack = [(0,0,base,free,())]
        while stack:
            first, spent, value, slack, flips = stack.pop()
            if spent > ceiling-scale*target:
                continue
            if stats['visits'] >= max_visits or (stats['visits'] % 128 == 0 and monotonic() >= end):
                stats['stopped'] = 'interrupted'
                return incumbent, None
            stats['visits'] += 1
            # Also take a better plan below the proof target if available.
            match = masks.best(slack, best+1-value)
            if match is not None:
                gain, index = match
                x = [0]*len(p['cost'])
                for j in selected:
                    x[j] = 1
                for j in flips:
                    x[j] ^= 1
                for i,j in enumerate(core):
                    x[j] = (index >> i) & 1
                if objective(p,x) != p['offset']-(value+gain):
                    raise ValueError('Invalid binary completion')
                incumbent, best = x, value+gain
                target = max(target,best+1)
            left = ceiling-scale*target-spent
            for i in range(first,len(changes)):
                loss, delta, loads, j = changes[i]
                if loss > left:
                    break
                stack.append((i+1,spent+loss,value+delta,tuple(b-a for b,a in zip(slack,loads)),
                              flips+(j,)))
    cert = dict(kind='binary_core', weights=list(map(str,y)), width=str(width), target=str(target))
    stats.update(stopped='optimal' if best+1==target else 'partial', profit=best, profit_bound=target-1)
    return incumbent, cert


def propose(p, end, stats, *, use_primal=True, max_visits=core54.MAX_VISITS):
    """Only an exactly checked plan can reduce what remains to be searched."""
    if not core54.eligible(p) or monotonic() >= end:
        return None
    model = dual.solve_lp(p,end)
    if model is None:
        return None
    sol = model.getSolution()
    if not sol.dual_valid or not all(map(isfinite,sol.row_dual)):
        return None
    y = [min(10**15, max(0,round(-v*core54.SCALE))) for v in sol.row_dual]
    point = [0]*len(p['cost'])
    stats.update(ran=True,primal={})
    if use_primal:
        from advance import coreprimal54
        stop = min(end-0.1, monotonic()+(0.2 if len(y)<=6 else 0.8))
        if monotonic() < stop:
            trial = coreprimal54.propose(p,stop,[Fraction(v,core54.SCALE) for v in y],stats['primal'])
            if trial is not None and objective(p,trial) < p['offset']:
                point = trial
    stats['start_profit'] = int(p['offset']-objective(p,point))
    limit = min(max_visits, core54.MAX_VISITS, 840_000//len(y))
    point, cert = _scan(p,y,point,end,stats,limit)
    proof = dict(point=list(map(str,point)), prices=None)
    if cert is not None:
        proof['cuts'] = cert
    return proof
