"""Tiny convex QPs. A floating primal-dual search orders exact KKT trials.

The independent replay consumes only original rows, box limits and rational
multipliers. Objective offsets of converted benchmarks remain metadata.
"""
from fractions import Fraction as F
from itertools import combinations, islice

from registry import model_scope, rational, require
from track_linear import check_point, dot


def cases():
    from benchmark_functions import functions
    from track_sources import qp_cases

    panel = list(qp_cases())
    problem, minimum, url = functions()["sfu-matyas"]
    panel.append(dict(name="sfu-matyas", family="sfu", split="train", sense="min",
                      model=problem, source=url, reference=minimum))
    for n in (2, 4, 6, 8):
        # Weighted projection onto the box with a budget and a service floor.
        # x_i = 1/3 is feasible. Both senses use the x'Qx/2 convention.
        sign = 1 if n in (2, 6) else -1
        name, sense = f"diagonal-qp-{n}", "min" if sign == 1 else "max"
        diagonal = [sign * (2+j) for j in range(n)]
        costs = [str(-F(d * (2 + (3*j+5) % 7), 4)) for j, d in enumerate(diagonal)]
        variables = [dict(name=f"x{j}", lower="0", upper="1", kind="continuous") for j in range(n)]
        rows = [dict(name="budget", coefficients=["1"]*n, relation="le", rhs=str(F(n, 3))),
                dict(name="service", coefficients=[str(1 + 2*j % 3) for j in range(n)],
                     relation="ge", rhs=str(F(n, 2)))]
        linear = dict(name=name, sense=sense, objective=costs, constraints=rows, variables=variables)
        matrix = [[str(d if i == j else 0) for j in range(n)] for i, d in enumerate(diagonal)]
        model = dict(kind="quadratic", model=dict(linear=linear, quadratic=matrix))
        panel.append(dict(name=name, family="diagonal-qp", split="train" if n <= 4 else "holdout",
                          sense=sense, model=model, source="tools/rsi/track_convex.py"))
    return panel


def algorithm(model):
    return "Primal-dual interior point + exact KKT"


def _validate(model):
    require(isinstance(model, dict) and model.get("kind") == "quadratic", "expected quadratic input")
    try:
        family, _ = model_scope(model)
    except (KeyError, TypeError) as error:
        raise ValueError("malformed quadratic input") from error
    require(family == "convex_quadratic", "continuous convex QP required")
    body = model["model"]
    return body["linear"], body["quadratic"]


def _constraints(linear):
    """Original rows, followed by the lower and upper bound for each column."""
    rows = []
    for row in linear["constraints"]:
        sign = -1 if row["relation"] == "ge" else 1
        rows.append(([sign*F(x) for x in row["coefficients"]], sign*F(row["rhs"]), row["relation"] == "eq"))
    variables = linear["variables"]
    for j, v in enumerate(variables):
        for sign, key in ((-1, "lower"), (1, "upper")):
            a = [F(0)] * len(variables)
            a[j] = F(sign)
            rows.append((a, sign*F(v[key]), False))
    return rows


def _equalities(rows):
    """Keep independent equality normals. Every omitted row is still checked."""
    pivots = {}
    for i, (a, _, eq) in enumerate(rows):
        if eq:
            for j, v in pivots.items():
                a = [x - a[j]*y for x, y in zip(a, v)]
            pivot = next((j for j, t in enumerate(a) if t), None)
            if pivot is not None:
                pivots[pivot] = [x/a[pivot] for x in a]
                yield i


def _predict(hessian, cost, rows, equalities):
    """Infeasible-start primal-dual predictor/corrector for the order of active rows."""
    import numpy as np

    # Only the hint ignores large upper sentinels. The exact solve and verifier
    # always operate on the entire finite model, including these inequalities.
    ids = [i for i, (_, b, eq) in enumerate(rows) if not eq and b != 10**20]
    if not ids:
        return []
    n, m, k = len(cost), len(ids), len(equalities)
    h, c = np.asarray(hessian, float), np.asarray(cost, float)
    scale = max(1.0, np.max(abs(h)), np.max(abs(c)))
    h, c = h/scale, c/scale

    def matrix(indices):
        a = np.asarray([rows[i][0] for i in indices], float).reshape((-1, n))
        b = np.asarray([rows[i][1] for i in indices], float)
        norm = np.maximum(1, np.linalg.norm(a, axis=1))
        return a/norm[:, None], b/norm

    a, b = matrix(ids)
    e, d = matrix(equalities)
    x, y = np.zeros(n), np.zeros(k)
    s, z = np.maximum(b, 1.0), np.ones(m)

    def step(t, delta):
        negative = delta < 0
        return np.min(-t[negative]/delta[negative], initial=1.0)

    with np.errstate(over="raise", invalid="raise", divide="raise"):
        for _ in range(40):
            primal = a @ x + s - b
            equality = e @ x - d
            dual = h @ x + c + a.T @ z + e.T @ y
            mu = s @ z / m
            if mu < 1e-9 and np.max(abs(np.r_[primal, equality, dual])) < 1e-8:
                break
            # Eliminate ds,dz in A dx + ds = -primal and Z ds + S dz = rhs.
            augmented = h + a.T @ ((z/s)[:, None]*a)
            system = np.block([[augmented, e.T], [e, np.zeros((k, k))]])

            def direction(rhs):
                shift = (rhs + z*primal)/s
                delta = np.linalg.solve(system, np.r_[-dual - a.T @ shift, -equality])
                dx, dy = delta[:n], delta[n:]
                ds = -primal - a @ dx
                dz = (rhs - z*ds)/s
                return dx, dy, ds, dz

            _, _, ds, dz = direction(-s*z)
            mu_aff = (s + step(s, ds)*ds) @ (z + step(z, dz)*dz) / m
            sigma = min(1.0, max(0.0, mu_aff/mu))**3
            dx, dy, ds, dz = direction(-s*z + sigma*mu - ds*dz)
            alpha, beta = 0.995*step(s, ds), 0.995*step(z, dz)
            x, s = x + alpha*dx, s + alpha*ds
            y, z = y + beta*dy, z + beta*dz
        return [ids[i] for i in np.argsort(-(z/s), kind="stable")]


def _eliminate(matrix, rhs):
    """Square rational Gaussian elimination. A singular trial proves nothing."""
    a = [row + [v] for row, v in zip(matrix, rhs)]
    n = len(a)
    for i in range(n):
        pivot = next((j for j in range(i, n) if a[j][i]), None)
        if pivot is None:
            return None
        a[pivot], a[i] = a[i], a[pivot]
        divisor = a[i][i]
        a[i] = [v/divisor for v in a[i]]
        for j in range(i+1, n):
            if a[j][i]:
                a[j] = [v - a[j][i]*u for v, u in zip(a[j], a[i])]
    x = [F(0)]*n
    for i in reversed(range(n)):
        x[i] = a[i][-1] - dot(a[i][i+1:n], x[i+1:])
    return x


def _trial(hessian, cost, rows, active):
    n, k = len(cost), len(active)
    # [H A' ; A 0] [x ; lambda] = [-c ; b].
    matrix = [row + [rows[i][0][j] for i in active] for j, row in enumerate(hessian)]
    matrix += [rows[i][0] + [F(0)]*k for i in active]
    result = _eliminate(matrix, [-t for t in cost] + [rows[i][1] for i in active])
    if result is None:
        return None
    point = result[:n]
    dual = [F(0)] * len(rows)
    for i, weight in zip(active, result[n:]):
        if weight < 0 and not rows[i][2]:
            return None
        dual[i] = weight
    for a, b, eq in rows:
        slack = b - dot(a, point)
        if slack < 0 or (eq and slack):
            return None
    if any(len(str(t)) > 256 for t in result):
        return None
    return dict(point=list(map(str, point)), dual=list(map(str, dual)))


def solve(model):
    import numpy as np

    linear, matrix = _validate(model)
    sign = 1 if linear["sense"] == "min" else -1
    hessian = [[sign*F(v) for v in row] for row in matrix]
    cost = [sign*F(v) for v in linear["objective"]]
    rows = _constraints(linear)
    equalities = tuple(_equalities(rows))
    try:
        order = _predict(hessian, cost, rows, equalities)
    except (np.linalg.LinAlgError, FloatingPointError, OverflowError):
        order = []
    order.extend(i for i, (_, _, eq) in enumerate(rows) if not eq and i not in order)
    capacity = min(len(order), len(cost) - len(equalities))
    # Test prefixes of the predicted order first, then a bounded enumeration
    # allowing weakly active or redundant inequalities to be skipped.
    for size in range(capacity+1):
        result = _trial(hessian, cost, rows, equalities + tuple(order[:size]))
        if result is not None:
            return result
    rest = (ids for size in range(1, capacity+1) for ids in combinations(order, size)
            if ids != tuple(order[:size]))
    for ids in islice(rest, 192):
        result = _trial(hessian, cost, rows, equalities + ids)
        if result is not None:
            return result
    return None


def verify(model, evidence):
    """For a PSD minimization Hessian, exact KKT conditions suffice globally."""
    linear, matrix = _validate(model)
    require(isinstance(evidence, dict) and set(evidence) == {"point", "dual"}, "wrong QP evidence")
    x = check_point(linear, evidence["point"])
    m, n = len(linear["constraints"]), len(x)
    tokens = evidence["dual"]
    require(isinstance(tokens, list) and len(tokens) == m + 2*n, "wrong dual size")
    weights = [F(rational(t)) for t in tokens]
    c = list(map(F, linear["objective"]))
    hx = [dot(map(F, row), x) for row in matrix]
    value = dot(c, x) + dot(x, hx)/2
    sign = 1 if linear["sense"] == "min" else -1
    gradient = [sign*(a+b) for a, b in zip(c, hx)]
    for row, weight in zip(linear["constraints"], weights[:m]):
        normal, rhs = list(map(F, row["coefficients"])), F(row["rhs"])
        if row["relation"] != "eq":
            require(weight >= 0, "negative row multiplier")
            require(weight*(dot(normal, x) - rhs) == 0, "row complementarity failed")
        if row["relation"] == "ge":
            weight = -weight
        gradient = [v + weight*a for v, a in zip(gradient, normal)]
    for i, var in enumerate(linear["variables"]):
        lower, upper = weights[m+2*i:m+2*i+2]
        require(lower >= 0 and upper >= 0, "negative bound multiplier")
        require(lower*(x[i]-F(var["lower"])) == upper*(F(var["upper"])-x[i]) == 0,
                "bound complementarity failed")
        require(gradient[i] - lower + upper == 0, "stationarity failed")
    return dict(objective=str(value), bound=str(value))
