"""Propose a continuous point by splitting residuals in equality rows.

If k unassigned columns have the same coefficient a, give each the
residual divided by (k * a). Later passes can split that amount in other
rows. Failure of this heuristic says nothing about feasibility.
"""
from fractions import Fraction
from time import monotonic

from advance.exact56 import objective

MAX_WORK = 500_000
MAX_BITS = 192  # Both parts of a rational fit together in 128 characters.


def _small(v):
    return max(v.numerator.bit_length(), v.denominator.bit_length()) <= MAX_BITS


def point(p, end):
    """Return a fully checked point or None. Costs do not guide the split."""
    if monotonic() >= end or not p['cost'] or any(p['integer']):
        return None
    # Reserve one scan of the entire matrix for exact feasibility replay.
    work = MAX_WORK - sum(len(row) + 1 for _, row, _ in p['rows'])
    if work < 0:
        return None
    x = [Fraction(lo) if lo is not None and lo == hi else None
         for lo, hi in zip(p['lower'], p['upper'], strict=True)]
    pending = [(lo, row) for lo, row, hi in p['rows'] if lo is not None and lo == hi]
    while pending:
        # Commit a pass together so row ordering cannot break a tie.
        updates, deferred = {}, []
        for rhs, row in pending:
            work -= len(row) + 1
            if work < 0 or monotonic() >= end:
                return None
            residual, coefficient, free = rhs, None, []
            for j, a in row.items():
                if x[j] is not None:
                    residual -= a * x[j]
                    if not _small(residual):
                        return None
                elif coefficient is None or coefficient == a:
                    coefficient = a
                    free.append(j)
                else:
                    deferred.append((rhs, row))
                    break
            else:
                if not free:
                    if residual:
                        return None
                    continue
                if not coefficient:
                    return None
                share = Fraction(residual, coefficient * len(free))
                if not _small(share):
                    return None
                for j in free:
                    if updates.setdefault(j, share) != share:
                        return None
        if not updates:
            break
        for j, value in updates.items():
            x[j] = value
        pending = deferred
    if monotonic() >= end or any(v is None or not _small(v) for v in x):
        return None
    try:
        objective(p, x)  # Includes every original row, inequality and box.
    except ValueError:
        return None
    return x if monotonic() < end else None
