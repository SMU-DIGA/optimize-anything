"""Price two-way load flows and separate rounded capacity inequalities.

The LP is only a source of multipliers. Missing columns are charged in full
in the integer bound, even on an unfinished separation pass.
"""
import json
import math
import sys
from time import monotonic

import highspy
import numpy as np

SCALE = 1000000


def problem(raw):
    header, body = raw.split('NODE_COORD_SECTION')
    cap = int(next(s.split(':')[1] for s in header.splitlines() if s.strip().startswith('CAPACITY')))
    points, loads = body.split('DEMAND_SECTION')
    coords = np.fromstring(points, dtype=np.int64, sep=' ').reshape(-1, 3)[:, 1:]
    q = np.fromstring(loads.split('DEPOT_SECTION')[0], dtype=np.int64, sep=' ').reshape(-1, 2)[:, 1]
    x, y = coords.T
    d = np.rint(np.sqrt((x[:, None] - x) ** 2 + (y[:, None] - y) ** 2)).astype(np.int64)
    return d, q, cap


def separate(edges, values, q, cap, limit):
    # Grow a set from each customer by adding the vertex with the largest
    # fractional link to the current set. Track x(E(S)) incrementally.
    adj = [{} for _ in q]
    for (i, j), w in zip(edges, values, strict=True):
        if i and w > 1.0e-7:
            adj[i][j] = adj[j][i] = float(w)
    found = {}
    for root in range(1, len(q)):
        group, links = {root}, adj[root].copy()
        load, internal = int(q[root]), 0.0
        while links and len(group) < limit:
            j = max(links, key=links.get)
            internal += links.pop(j)
            group.add(j)
            load += int(q[j])
            rhs = len(group) - (load + cap - 1) // cap
            if internal > rhs + 1.0e-6:
                found[tuple(sorted(group))] = internal - rhs
            for i, x in adj[j].items():
                if i not in group:
                    links[i] = links.get(i, 0.0) + x
    return sorted(found, key=found.get, reverse=True)


class Relaxation:
    def __init__(self, d, q, cap, routes=()):
        self.n, self.cap = len(q) - 1, cap
        self.d, self.q = d, q
        self.edges, self.cuts = [], {}
        self.incident = [[] for _ in q]
        self.inside = [set() for _ in q]
        self.available = np.triu(q[:, None] + q <= cap, k=1)
        self.h = h = highspy.Highs()
        for key, value in [
            ('output_flag', False),
            ('threads', 1),
            ('parallel', 'off'),
            ('solver', 'simplex'),
            ('presolve', 'off'),
        ]:
            if h.setOptionValue(key, value) != highspy.HighsStatus.kOk:
                raise ValueError(key)
        rhs = np.r_[np.full(self.n, 2.0), 2 * q[1:] / cap]
        h.addRows(len(rhs), rhs, rhs, 0, [], [], [])
        near = np.argsort(d, axis=1)[:, :10]
        pick = np.zeros_like(self.available)
        pick[np.arange(len(q))[:, None], near] = True
        pick[0, :] = True
        # Price all incumbent adjacencies immediately. Each depot return
        # is already present, including two visits on a singleton route.
        for route in routes:
            for i, j in zip(route, route[1:]):
                pick[i, j] = True
        self.add_edges((pick | pick.T) & self.available)
        self.add_cut(tuple(range(1, self.n + 1)))

    def add_edges(self, mask):
        rows, coefficients, starts, costs = [], [], [], []
        n = self.n
        for i, j in zip(*np.where(mask)):
            i, j = int(i), int(j)
            k = 2 * len(self.edges)
            self.edges.append((i, j))
            self.incident[i].append((j, k))
            self.available[i, j] = False
            cuts = sorted(self.inside[i] & self.inside[j])
            # Two columns interpolate the extreme signed flows at unit usage.
            for flow in (2 * int(self.q[i]) / self.cap - 1, 1 - 2 * int(self.q[j]) / self.cap):
                starts.append(len(rows))
                costs.append(self.d[i, j])
                if i:
                    rows.extend((i - 1, n + i - 1))
                    coefficients.extend((1.0, flow))
                rows.extend((j - 1, n + j - 1))
                coefficients.extend((1.0, -flow))
                rows.extend(cuts)
                coefficients.extend([1.0] * len(cuts))
        m = len(costs)
        if (
            m
            and self.h.addCols(
                m, costs, np.zeros(m), np.full(m, math.inf), len(rows), starts, rows, coefficients
            )
            == highspy.HighsStatus.kError
        ):
            raise ValueError('Bad columns')
        return m

    def add_cut(self, side):
        if side in self.cuts:
            return False
        group, cols = set(side), []
        rhs = len(side) - (sum(int(self.q[i]) for i in side) + self.cap - 1) // self.cap
        row = 2 * self.n + len(self.cuts)
        self.cuts[side] = rhs
        for i in side:
            self.inside[i].add(row)
            for j, k in self.incident[i]:
                if j in group:
                    cols.extend((k, k + 1))
        if (
            self.h.addRow(-math.inf, rhs, len(cols), cols, np.ones(len(cols)))
            == highspy.HighsStatus.kError
        ):
            raise ValueError('Bad row')
        return True

    def price(self, dual):
        n, cap, q = self.n, self.cap, self.q
        degree = np.r_[0, dual[:n]]
        load = np.r_[0, dual[n : 2 * n]]
        value = 2 * sum(map(int, degree)) * cap + 2 * sum(int(a) * int(b) for a, b in zip(q, load))
        delta = load[:, None] - load
        residual = (self.d * SCALE - degree[:, None] - degree) * cap
        residual -= np.maximum(delta * (cap - 2 * q), -delta * (cap - 2 * q[:, None]))
        active = []
        for (side, rhs), y in zip(self.cuts.items(), dual[2 * n :], strict=True):
            mu = -int(y)
            if mu > 0:
                value -= mu * cap * rhs
                residual[np.ix_(side, side)] += mu * cap
                active.append([list(side), mu])
        residual[0] *= 2
        residual[q[:, None] + q > cap] = 0
        # Sum only losses using unbounded integers. Fall back instead of
        # exporting a certificate if even per-edge arithmetic could overflow.
        value += sum(map(int, residual[np.triu(residual < 0, k=1)]))
        bound = -(-value // (SCALE * cap))
        return bound, dict(degree=degree.tolist(), load=load.tolist(), cuts=active), residual

    def search(self, budget):
        n = self.n
        best = None
        for step in range(min(32, max(5, 5500 // n))):
            if (
                self.h.setOptionValue(
                    'time_limit', max(0.01, budget - monotonic() + self.h.getRunTime())
                )
                != highspy.HighsStatus.kOk
            ):
                raise ValueError('Bad time limit')
            self.h.run()
            if self.h.getModelStatus() != highspy.HighsModelStatus.kOptimal:
                break
            sol = self.h.getSolution()
            dual = np.rint(np.array(sol.row_dual) * SCALE).astype(np.int64)
            if (
                not np.isfinite(sol.row_dual).all()
                or np.max(np.abs(sol.row_dual)) > 1.0e5
                or self.cap > 10**5
                or self.cap
                * (int(self.d.max()) * SCALE + (6 + len(self.cuts)) * int(np.abs(dual).max()))
                >= 2**62
            ):
                break
            value, witness, residual = self.price(dual)
            if best is None or value > best[0]:
                best = value, witness
            if monotonic() >= budget:
                break
            weights = np.array(sol.col_value).reshape(-1, 2).sum(axis=1)
            cuts = separate(self.edges, weights, self.q, self.cap, min(n, max(15, 8000 // n)))
            cols = self.add_edges((residual < -10 * self.cap) & self.available)
            rows = sum(self.add_cut(side) for side in cuts[: max(0, 5 * n - len(self.cuts))])
            if not (rows or cols):
                break
        return best


if __name__ == '__main__':
    data = json.load(sys.stdin)
    model = Relaxation(*problem(data['raw']), routes=data['routes'])
    print(json.dumps(model.search(data['until'])))
