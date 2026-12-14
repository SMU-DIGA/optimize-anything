"""Experimental continuous bounded polynomials, separate from the oa proof protocol.

Local float iterates only propose points. Replay uses rational coefficients,
positive weighted square identities or complete dyadic Bernstein subdivisions.
Booth is retained as the convex control among the five SFU polynomials.
"""
from collections import defaultdict
from fractions import Fraction as F
import heapq
from itertools import combinations, product
from math import ceil, comb, floor, isfinite, prod
from pathlib import Path
import runpy

from registry import model_scope, rational, require

MAX_SPLITS = 128
MAX_DEPTH = 40


def _terms(poly):
    return [dict(coefficient=str(c), powers=list(p)) for p, c in sorted(poly.items()) if c]


def cases():
    """Keep all external reference values outside the JSON sent to either solver."""
    from benchmark_functions import functions
    from public_benchmarks import FUNCTIONS

    result = []

    def add(problem, split, family, reference, source):
        body = problem["model"]
        result.append(dict(name=body["name"], split=split, family=family, sense=body["sense"],
                           model=problem, reference=str(reference), source=source))

    public = functions()
    for split, names in FUNCTIONS.items():
        for name in names:
            problem, optimum, url = public[name]
            if problem["kind"] == "polynomial":
                add(problem, split, "sfu-convex" if name == "sfu-booth" else "sfu", optimum, url)

    source = Path(__file__).resolve().parents[1] / "scaling/cases.py"
    scaling = runpy.run_path(str(source))["model"]
    for n in range(2, 9):
        problem = scaling("quartic", n, 0)
        # Sum of w_i ((x_i^2 - 1)^2 - 1) has minimum -sum(w_i).
        optimum = -sum(F(t["coefficient"]) for t in problem["model"]["objective"]
                       if sum(t["powers"]) == 4)
        add(problem, "train" if n <= 4 else "holdout", "double-well", optimum,
            "tools/scaling/cases.py (quartic, seed 0)")

    def generated(family, sense, lower, objective, reference, constraints=()):
        body = dict(name=f"{family}-{split}", sense=sense, objective=_terms(objective),
                    variables=[dict(name=v, lower=lower, upper="2", kind="continuous") for v in "xy"],
                    constraints=list(constraints))
        add(dict(kind="polynomial", model=body), split, family, reference, "tools/rsi/track_nonconvex.py")

    for split, (a, b, c), k in (("train", (3, 4, 5), 1), ("holdout", (5, 12, 13), 2)):
        # Rotate (u^2 - 1)^2 + (v^2 - 1)^2 - 2 by an exact orthogonal matrix.
        rotated = {(2, 0): -2, (0, 2): -2}
        for j in range(5):
            rotated[j, 4-j] = F(comb(4, j) * (a**j*b**(4-j) + (-b)**j*a**(4-j)), c**4)
        generated("rotated-well", "min", "-2", rotated, -2)
        # With x,y >= 0 both maxima follow by AM-GM on k*x and y.
        for family, degree, rhs, optimum in (("ellipse", 2, 2, F(1, k)),
                                            ("linear-budget", 1, 1, F(1, 4*k))):
            row = dict(name="capacity", relation="le", rhs=str(rhs),
                       polynomial=_terms({(degree, 0): k**degree, (0, degree): 1}))
            generated(family, "max", "0", {(1, 1): 1}, optimum, [row])
    return result


def algorithm(model):
    method = "SLSQP" if model["model"]["constraints"] else "L-BFGS-B"
    return f"Multistart {method} + SOS/Bernstein"


def _number(token):
    return F(rational(token))


def _poly(terms, sign=1):
    result = defaultdict(F)
    for term in terms:
        result[tuple(term["powers"])] += sign * _number(term["coefficient"])
    return result


def _parse(model):
    require(isinstance(model, dict) and model.get("kind") == "polynomial", "expected a polynomial")
    try:
        model_scope(model)
    except (KeyError, TypeError) as error:
        raise ValueError("malformed polynomial model") from error
    body = model["model"]
    require(all(v.get("kind", "continuous") == "continuous" for v in body["variables"]),
            "this track only supports continuous boxes")
    require(len(body["objective"]) + sum(len(r["polynomial"]) for r in body["constraints"]) <= 1024,
            "too many input terms")
    box = [(_number(v["lower"]), _number(v["upper"])) for v in body["variables"]]
    sign = 1 if body["sense"] == "min" else -1
    rows = []
    for row in body["constraints"]:
        # All inequalities are g >= 0. Equality multipliers may have either sign.
        orientation = -1 if row["relation"] == "le" else 1
        g = _poly(row["polynomial"], orientation)
        g[(0,) * len(box)] -= orientation * _number(row["rhs"])
        rows.append((g, row["relation"] == "eq"))
    return sign, box, _poly(body["objective"], sign), rows


def _value(poly, point):
    return sum((c * prod(x**p for x, p in zip(point, powers)) for powers, c in poly.items()), F(0))


def _derivative(poly, j):
    return {p[:j] + (p[j]-1,) + p[j+1:]: p[j]*c for p, c in poly.items() if p[j]}


def _secants(box, rows, candidates):
    """Restore a quadratic equality through rational lines from an integer zero.

    For q(a)=0 and d=b-a, the second intersection of a+t*d is at
    -grad(q)(a)·d / q2(d). All other constraints are checked afterwards.
    """
    domains = [range(ceil(lo), floor(hi)+1) for lo, hi in box]
    if not 1 <= prod(max(0, d.stop-d.start) for d in domains) <= 4096:
        return
    for g, eq in rows:
        if not eq or max(map(sum, g), default=0) != 2:
            continue
        quadratic = {p: c for p, c in g.items() if sum(p) == 2}
        for a in (p for p in product(*domains) if not _value(g, p)):
            yield a
            gradient = [_value(_derivative(g, j), a) for j in range(len(a))]
            for b in candidates:
                d = [x-y for x, y in zip(b, a)]
                curvature = _value(quadratic, d)
                if curvature:
                    t = -sum(x*y for x, y in zip(gradient, d)) / curvature
                    yield tuple(x + t*y for x, y in zip(a, d))
            break
        break


def _local(box, objective, rows):
    """Rationalize several resolutions, accepting only points feasible in exact arithmetic."""
    import random
    from scipy.optimize import minimize

    def compile_function(poly):
        terms = [(float(c), [(j, k) for j, k in enumerate(p) if k]) for p, c in poly.items() if c]
        return lambda x: sum(c * prod(x[j]**k for j, k in factors) for c, factors in terms)

    def gradient(poly):
        partials = [compile_function(_derivative(poly, j)) for j in range(len(box))]
        return lambda x: [partial(x) for partial in partials]

    constraints = [dict(type="eq" if eq else "ineq", fun=compile_function(g), jac=gradient(g))
                   for g, eq in rows]
    fun, jac = compile_function(objective), gradient(objective)
    bounds = [(float(lo), float(hi)) for lo, hi in box]
    rng = random.Random(419)
    starts = [[(lo+hi)/2 for lo, hi in bounds]]
    starts += [[rng.uniform(lo, hi) for lo, hi in bounds] for _ in range(9)]
    candidates = set()
    for start in starts:
        result = minimize(fun, start, jac=jac, bounds=bounds, constraints=constraints,
                          method="SLSQP" if rows else "L-BFGS-B",
                          options=dict(maxiter=150, ftol=1e-13))
        for trial in (start, result.x):
            if all(isfinite(v) for v in trial):
                for limit in (1, 32, 1024, 10**6):
                    candidates.add(tuple(max(lo, min(hi, F(float(x)).limit_denominator(limit)))
                                         for x, (lo, hi) in zip(trial, box)))
    for p in _secants(box, rows, tuple(candidates)):
        if all(lo <= x <= hi and len(str(x)) <= 256 for x, (lo, hi) in zip(p, box)):
            candidates.add(p)
    feasible = (p for p in candidates if all((_value(g, p) == 0 if eq else _value(g, p) >= 0)
                                             for g, eq in rows))
    return min(((_value(objective, p), p) for p in feasible), default=None)


def _subtract_square(poly, weight, factor):
    for p, a in factor.items():
        for q, b in factor.items():
            poly[tuple(i+j for i, j in zip(p, q))] -= weight * a * b


def _identities(objective, rows, point, value):
    """Try no multiplier, then one exact active-row multiplier from stationarity."""
    zeros = (0,) * len(point)
    residual = objective.copy()
    residual[zeros] -= value
    yield [F(0)] * len(rows), residual
    for i, (g, eq) in enumerate(rows):
        if _value(g, point):
            continue
        for j in range(len(point)):
            slope = _value(_derivative(g, j), point)
            if not slope:
                continue
            weight = _value(_derivative(objective, j), point) / slope
            if weight and (eq or weight > 0):
                multipliers = [F(0)] * len(rows)
                multipliers[i] = weight
                reduced = residual.copy()
                for p, c in g.items():
                    reduced[p] -= weight * c
                yield multipliers, reduced
            break


def _squares(residual, n):
    from sos_propose import propose

    squares = propose(residual)
    if squares is not None:
        return squares
    # Complete the constant first in c + Q_2 + Q_4. This also works for
    # rotated wells whose mixed quartics defeat leading-monomial completion.
    zeros = (0,) * n
    c = residual.get(zeros, 0)
    if c > 0 and all(sum(p) in (0, 2, 4) for p in residual):
        factor = {p: v / (2*c) for p, v in residual.items() if sum(p) == 2 and v}
        factor[zeros] = F(1)
        rest = residual.copy()
        _subtract_square(rest, c, factor)
        tail = propose(rest)
        if tail is not None:
            return [(c, factor)] + tail
    return None


def _controls(poly, box, degrees):
    """Exact tensor Bernstein coefficients after mapping the box to [0,1]^2.

    In degree d the coefficient of t^m at index i is C(i,m)/C(d,m).
    All basis functions are nonnegative and their sum is one.
    """
    def basis(lo, hi, d):
        return [[sum(comb(k, m)*lo**(k-m)*(hi-lo)**m * F(comb(i, m), comb(d, m))
                     for m in range(min(k, i)+1)) for k in range(d+1)] for i in range(d+1)]

    x, y = [basis(lo, hi, d) for (lo, hi), d in zip(box, degrees)]
    return [[sum((c*u[i]*v[j] for (i, j), c in poly.items()), F(0)) for v in y] for u in x]


def _split(grid, axis):
    # de Casteljau subdivision at the midpoint preserves the complete cover.
    left, right = [], []
    for line in (grid if axis else zip(*grid)):
        a, b = [line[0]], [line[-1]]
        while len(line) > 1:
            line = [(x+y)/2 for x, y in zip(line, line[1:])]
            a.append(line[0])
            b.append(line[-1])
        left.append(a)
        right.append(b[::-1])
    if not axis:
        return list(zip(*left)), list(zip(*right))
    return left, right


def _lower(grids, rows):
    """A lower bound for minimization, or None on a strictly infeasible box."""
    f, *slacks = [[x for line in grid for x in line] for grid in grids]
    lower = min(f)
    for g, (_, eq) in zip(slacks, rows):
        if max(g) < 0 or (eq and min(g) > 0):
            return None
        # In a common Bernstein basis, f - lambda*g minorizes f on g >= 0.
        # For bilinear functions the four coefficients are the rectangle's
        # vertices (McCormick hull). Try the dual envelope breakpoints.
        if len(f) <= 9:
            for i, j in combinations(range(len(f)), 2):
                if g[i] != g[j]:
                    weight = (f[i]-f[j]) / (g[i]-g[j])
                    if eq or weight > 0:
                        lower = max(lower, min(a-weight*b for a, b in zip(f, g)))
    return lower


def _root(objective, box, rows):
    polys = [objective] + [g for g, _ in rows]
    if len(box) == 1:
        # A constant second axis lets the univariate case use the same replay.
        polys = [{(p[0], 0): c for p, c in poly.items()} for poly in polys]
        box = [*box, (F(0), F(1))]
    degrees = [max((p[j] for poly in polys for p in poly), default=0) for j in range(2)]
    return [_controls(poly, box, degrees) for poly in polys]


def _partition(objective, box, rows, value):
    grids = _root(objective, box, rows)
    heap = [(_lower(grids, rows), "", grids)]
    cuts = []
    for _ in range(MAX_SPLITS):
        lower, path, grids = heapq.heappop(heap)
        if value - lower <= F(1, 10**10) or len(path) == MAX_DEPTH:
            break
        cuts.append(path)
        for side, child in enumerate(zip(*(_split(g, len(path) % len(box)) for g in grids))):
            bound = _lower(child, rows)
            if bound is not None:
                heapq.heappush(heap, (bound, path + str(side), child))
    return cuts


def _interval(poly, box):
    """Always valid on the full box, including when constraints are ignored."""
    lower = F(0)
    for powers, c in poly.items():
        a = b = c
        for (lo, hi), k in zip(box, powers):
            values = [lo**k, hi**k]
            if k and lo <= 0 <= hi:
                values.append(F(0))
            ends = [v * s for v in values for s in (a, b)]
            a, b = min(ends), max(ends)
        lower += a
    return lower


def solve(model):
    _, box, objective, rows = _parse(model)
    result = _local(box, objective, rows)
    if result is None:
        return None
    value, point = result
    for multipliers, residual in _identities(objective, rows, point, value):
        squares = _squares(residual, len(box))
        if squares is not None:
            proof = dict(kind="sos", multipliers=list(map(str, multipliers)),
                         squares=[dict(weight=str(w), terms=_terms(f)) for w, f in squares])
            break
    else:
        if len(box) <= 2 and len(rows) <= 4:
            proof = dict(kind="bernstein", cuts=_partition(objective, box, rows, value))
        else:
            proof = dict(kind="interval")
    return dict(point=list(map(str, point)), proof=proof)


def _check_identity(proof, objective, rows, value, n):
    require(set(proof) == {"kind", "squares", "multipliers"}, "invalid SOS fields")
    weights = proof["multipliers"]
    require(isinstance(weights, list) and len(weights) == len(rows), "wrong multiplier count")
    residual = objective.copy()
    residual[(0,) * n] -= value
    for token, (g, eq) in zip(weights, rows):
        weight = _number(token)
        require(eq or weight >= 0, "negative inequality multiplier")
        for p, c in g.items():
            residual[p] -= weight*c
    squares = proof["squares"]
    require(isinstance(squares, list) and len(squares) <= 256, "invalid squares")
    remaining = 512
    for square in squares:
        require(isinstance(square, dict) and set(square) == {"weight", "terms"}, "invalid square")
        weight = _number(square["weight"])
        terms = square["terms"]
        require(weight > 0 and isinstance(terms, list) and 0 < len(terms) <= remaining,
                "invalid square weight or size")
        remaining -= len(terms)
        for t in terms:
            require(isinstance(t, dict) and set(t) == {"coefficient", "powers"}, "invalid term")
            p = t["powers"]
            require(isinstance(p, list) and len(p) == n and all(type(k) is int and 0 <= k <= 4 for k in p)
                    and sum(p) <= 4, "invalid factor powers")
        _subtract_square(residual, weight, _poly(terms))
    require(not any(residual.values()), "polynomial identity failed")


def _check_partition(proof, objective, box, rows):
    require(len(box) <= 2 and len(rows) <= 4 and set(proof) == {"kind", "cuts"}, "invalid partition")
    paths = proof["cuts"]
    require(isinstance(paths, list) and len(paths) <= MAX_SPLITS and
            all(isinstance(p, str) and len(p) < MAX_DEPTH and set(p) <= {"0", "1"} for p in paths),
            "invalid split paths")
    cuts = set(paths)
    require(len(cuts) == len(paths) and all(not p or p[:-1] in cuts for p in paths), "broken cut tree")
    stack = [("", _root(objective, box, rows))]
    leaves = []
    while stack:
        path, grids = stack.pop()
        if path in cuts:
            children = zip(*(_split(g, len(path) % len(box)) for g in grids))
            stack.extend((path + str(side), child) for side, child in enumerate(children))
        else:
            bound = _lower(grids, rows)
            if bound is not None:
                leaves.append(bound)
    require(leaves, "no feasible leaf for the supplied point")
    return min(leaves)


def verify(model, evidence):
    """Replay from original terms without the optimizer, search, or reference minima."""
    sign, box, objective, rows = _parse(model)
    require(isinstance(evidence, dict) and set(evidence) == {"point", "proof"}, "invalid evidence")
    require(isinstance(evidence["point"], list) and len(evidence["point"]) == len(box), "wrong dimension")
    point = [_number(x) for x in evidence["point"]]
    require(all(lo <= x <= hi for x, (lo, hi) in zip(point, box)), "point outside box")

    def evaluate(terms):
        return sum((_number(t["coefficient"]) * prod(x**k for x, k in zip(point, t["powers"]))
                    for t in terms), F(0))

    for row in model["model"]["constraints"]:
        lhs, rhs = evaluate(row["polynomial"]), _number(row["rhs"])
        require({"le": lhs <= rhs, "ge": lhs >= rhs, "eq": lhs == rhs}[row["relation"]],
                "constraint violated")
    value = evaluate(model["model"]["objective"])
    proof = evidence["proof"]
    require(isinstance(proof, dict), "invalid proof")
    if proof.get("kind") == "sos":
        _check_identity(proof, objective, rows, sign*value, len(box))
        lower = sign*value
    elif proof.get("kind") == "bernstein":
        lower = _check_partition(proof, objective, box, rows)
    else:
        require(proof == {"kind": "interval"}, "unknown proof")
        lower = _interval(objective, box)
    require(lower <= sign*value, "global bound contradicts witness")
    return dict(objective=str(value), bound=str(sign*lower))
