"""Bounded, exact completion of squares for a polynomial objective difference.

This proposes a global identity. No box constraints or floating point solves are
used. Failure to find an identity says nothing about nonnegativity.
"""
from fractions import Fraction


Polynomial = dict[tuple[int, ...], Fraction]


def _order(power):
    return sum(power), power


def _add(a, b):
    return tuple(x + y for x, y in zip(a, b))


def _extend(remainder, weight, factor, term, cross):
    """Subtract the change in weight * factor**2 when adding c*x**term."""
    updated = remainder.copy()
    c = cross / (2 * weight)
    for other, coefficient in factor.items():
        key = _add(term, other)
        updated[key] = updated.get(key, 0) - cross * coefficient
    key = _add(term, term)
    updated[key] = updated.get(key, 0) - weight * c**2
    return {k: v for k, v in updated.items() if v}, (weight, {**factor, term: c})


def propose(polynomial: Polynomial) -> list[tuple[Fraction, Polynomial]] | None:
    """Return positive weights and square factors, [] for zero, or None on failure."""
    if not polynomial:
        return []
    n = len(next(iter(polynomial)))
    if not 1 <= n <= 8 or len(polynomial) > 128 or any(
            len(p) != n or min(p) < 0 or sum(p) > 8 for p in polynomial):
        return None
    remaining = 256

    def search(residual, squares, ceiling):
        nonlocal remaining
        if not residual:
            return squares
        if remaining == 0 or len(residual) > 128 or any(
                max(v.numerator.bit_length(), v.denominator.bit_length()) > 256
                for v in residual.values()):
            return None
        remaining -= 1
        if all(v > 0 and all(k % 2 == 0 for k in p) for p, v in residual.items()):
            return squares + [(v, {tuple(k // 2 for k in p): Fraction(1)})
                              for p, v in sorted(residual.items())]

        if squares:
            weight, factor = squares[-1]
            anchor = max(factor, key=_order)
            # Work downwards. New cross terms are strictly below the term
            # being cancelled, so previously resolved coefficients stay fixed.
            power = max((p for p in residual if _order(p) < ceiling
                         and all(a <= b for a, b in zip(anchor, p))),
                        key=_order, default=None)
            if power is not None:
                term = tuple(b-a for a, b in zip(anchor, power))
                # Even powers can mix a cross term and a diagonal. Try keeping
                # a diagonal with the same weight as the current square.
                value = residual[power]
                choices = [value, 0]
                if value != weight and all(k % 2 == 0 for k in power):
                    choices.append(value - weight)
                for cross in choices:
                    if cross:
                        rest, square = _extend(residual, weight, factor, term, cross)
                        result = search(rest, squares[:-1] + [square], _order(power))
                    else:
                        result = search(residual, squares, _order(power))
                    if result is not None:
                        return result
                return None

        # A sum of positive squares must have an even leading monomial with
        # positive coefficient. Try putting its entire weight in one square.
        lead = max(residual, key=_order)
        if residual[lead] < 0 or any(k % 2 for k in lead):
            return None
        rest = residual.copy()
        square = rest.pop(lead), {tuple(k // 2 for k in lead): Fraction(1)}
        return search(rest, squares + [square], _order(lead))

    return search({p: Fraction(c) for p, c in polynomial.items() if c}, [], None)
