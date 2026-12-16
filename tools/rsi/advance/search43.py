"""Bounded best-bound tree. Only tree43 can authorize a certificate.

Each open leaf keeps a rational price, or inherits the one on its path.
A new global cut can be priced anywhere. Its row number is append-only, so
all earlier price vectors remain valid with zero multipliers on new rows.
"""
from contextlib import suppress
from math import floor, inf, isfinite
from time import monotonic

from advance import cover42, cuts, separate42, tree43
from milp import dual, primal
from milp.verify import objective

REJECTED = (ArithmeticError, RuntimeError, ValueError)


def eligible(p):
    return (len(p['cost']) <= 1024 and len(p['rows']) <= 2048 and any(p['integer'])
            and sum(len(row) for _, row, _ in p['rows']) <= 24000)


def _sparse(p, y):
    active = [(i, v) for i, v in enumerate(y) if v]
    prices = dual._rationalize([p['rows'][i] for i, _ in active], [v for _, v in active])
    return [[str(i), str(v)] for (i, _), v in zip(active, prices) if v]


class Node:
    def __init__(self, box, depth=0, inherited=-inf):
        self.box = box
        self.depth = depth
        self.bound = inherited
        self.witness = {}
        self.choices = []
        self.pair = None

    def value(self):
        if not self.pair:
            return self.bound
        return min(self.pair[2].value(), self.pair[3].value())

    def extract(self, target):
        # At the weakest live leaf's bound we can stop the proof early on
        # every other path as soon as a single ancestor suffices.
        if self.bound >= target:
            return self.witness
        j, k, left, right = self.pair
        return dict(split=[str(j), str(k), left.extract(target), right.extract(target)])


def _pack(root, specs, m):
    """Project the finished proof onto the union of its nonzero cut supports."""
    target = root.value()
    if target == -inf:
        return None
    node = root.extract(target)
    pending, supports = [node], []
    while pending:
        leaf = pending.pop()
        if 'split' in leaf:
            pending.extend(leaf['split'][2:])
        else:
            supports.extend(leaf.get('price', leaf.get('ray', [])))
    used = sorted({int(i)-m for i, _ in supports if int(i) >= m})
    remap = {str(m+i): str(m+k) for k, i in enumerate(used)}
    for term in supports:
        term[0] = remap.get(term[0], term[0])
    return dict(kind='branch_cut', root=node, rows=[specs[i] for i in used])


def search(p, point, end, stats, *, initial=(), max_nodes=255, use_cuts=True,
           node_cuts=True, clock=monotonic):
    """Return (new point or None, complete proof or None). No numerical pruning."""
    import highspy
    import numpy as np

    stats.update(ran=True, nodes=0, depth=0, splits=0, lp_calls=0, cuts=0, rays=0,
                 feedback=0, stopped='complete')
    if not eligible(p) or not 1 <= max_nodes <= 255 or clock() >= end:
        stats.update(ran=False, stopped='budget_or_size')
        return None, None
    best = inf if point is None else objective(p, point)
    improved = None
    idx = np.flatnonzero(p['integer']).astype(np.int32)
    integers = idx.tolist()
    # Model bounds never come from the numerical LP.
    basis = None
    if use_cuts:
        with suppress(ValueError):
            basis = cover42.Basis(p)
    rows, specs, seen = p['rows'].copy(), [], set()
    aggregate_work = terms = work = 0

    def add(spec):
        nonlocal aggregate_work
        if len(specs) >= 256 or basis is None:
            return False
        cost = (sum(len(p['rows'][abs(int(i))-1][1]) for i in spec[0]) if len(spec) == 5 else 0)
        if aggregate_work + cost > 32000:
            return False
        lo, row, hi = basis.derive(spec)
        key = lo, tuple(sorted(row.items()))
        if key in seen or not row:
            return False
        aggregate_work += cost
        seen.add(key)
        specs.append(spec)
        rows.append((lo, row, hi))
        stats['cuts'] += 1
        return True

    for spec in initial:
        add(spec)
    q = dict(p, rows=rows)
    root = Node(q)
    model = highspy.Highs()
    ok, error = highspy.HighsStatus.kOk, highspy.HighsStatus.kError
    for name, v in [('output_flag', False), ('threads', 1), ('parallel', 'off'),
                    ('solver', 'simplex'), ('presolve', 'off')]:
        if model.setOptionValue(name, v) != ok:
            raise ValueError('Unsupported LP configuration')
    if model.passModel(dual._relaxation(q, None)) == error:
        raise ValueError('Unusable relaxation')

    def separate(x, depth):
        # Only original global rows, even for separation at a local solution.
        if basis is None or len(specs) >= 256:
            return False
        stop = min(end-0.02, clock()+(0.055 if depth == 0 else 0.012))
        if stop <= clock():
            return False
        candidates = list(separate42.separate(basis, x, stop, aggregate=depth == 0))
        start = len(rows)
        for _, spec in sorted(candidates, key=lambda item: -item[0]):
            if len(rows)-start >= (64 if not depth else 12) or clock()+0.01 >= end:
                break
            try:
                added = add(spec)
            except ValueError:
                continue
            if added:
                lo, row, _ = rows[-1]
                # A rejected insertion must never shift the LP row numbers
                # relative to the exact model on a later node.
                stats['stopped'] = 'cut_rejected'
                if model.addRow(float(lo), inf, len(row), list(row),
                                list(map(float, row.values()))) != ok:
                    raise RuntimeError('Unable to insert global cut')
                stats['stopped'] = 'complete'
        if depth:
            stats['feedback'] += len(rows)-start
        return len(rows) != start

    def keep(node, sparse, ray=False):
        nonlocal terms, work
        nnz = sum(len(rows[int(i)][1]) for i, _ in sparse)
        if terms+len(sparse) > 48000 or work+nnz > 350000:
            stats['stopped'] = 'proof_limit'
            return
        value = tree43.priced(node.box, sparse, ray=ray)
        if ray or value > node.bound:
            node.bound = inf if ray else value
            node.witness = dict(ray=sparse) if ray else dict(price=sparse)
            stats['rays'] += int(ray)
            work += nnz
            terms += len(sparse)

    def accept(x):
        nonlocal improved, best
        if x is not None:
            value = objective(p, x)
            if value < best and all(len(str(v)) <= 2048 for v in x):
                best, improved = value, x

    def solve(node):
        box = node.box
        lower = [-inf if box['lower'][j] is None else float(box['lower'][j]) for j in integers]
        upper = [inf if box['upper'][j] is None else float(box['upper'][j]) for j in integers]
        if model.changeColsBounds(len(idx), idx, lower, upper) != ok:
            return
        rounds = 3 if not node.depth else int(node_cuts and stats['nodes'] <= 9)
        for it in range(rounds+1):
            remaining = end-clock()
            if remaining <= 0 or model.setOptionValue('time_limit', model.getRunTime()+remaining) != ok:
                return
            stats['lp_calls'] += 1
            if model.run() == error:
                return
            status = model.getModelStatus()
            if status == highspy.HighsModelStatus.kInfeasible:
                if clock() < end:
                    with suppress(*REJECTED):
                        flag, exists, ray = model.getDualRay()
                        if flag == ok and exists:
                            keep(node, _sparse(box, ray), True)
                return
            if status != highspy.HighsModelStatus.kOptimal:
                return
            sol = model.getSolution()
            if sol.dual_valid:
                with suppress(*REJECTED):
                    keep(node, _sparse(box, sol.row_dual))
            if (not sol.value_valid or node.bound >= best or clock() >= end
                    or stats['stopped'] != 'complete'):
                return
            x = sol.col_value
            if not all(map(isfinite, x)):
                return
            choices = []
            for j in integers:
                k = floor(x[j])
                gap = abs(x[j]-round(x[j]))
                if gap > 1e-7 and (box['lower'][j] is None or box['lower'][j] <= k) and (
                        box['upper'][j] is None or k+1 <= box['upper'][j]):
                    choices.append((gap, j, k))
            node.choices = choices
            # A rounded LP point is only a proposal. Refit basic continuous
            # coordinates on the augmented basis, then audit the original MPS.
            if not choices and node.bound < best and clock()+0.01 < end:
                # If the floating price missed the exact optimum by a tiny
                # amount, recover B^T y = c_B on this box over the rationals.
                with suppress(*REJECTED):
                    exact = dual._basis_prices(box, model.getBasis(), end)
                    if exact is not None:
                        keep(node, [[str(i), str(y)] for i, y in enumerate(exact) if y])
            if len(choices) <= 3:
                with suppress(*REJECTED):
                    accept(primal._recover(box, model, end))
            if not choices or it >= rounds or not separate(x, node.depth):
                return

    frontier, history = [], {}
    def evaluate(node):
        stats['nodes'] += 1
        stats['depth'] = max(stats['depth'], node.depth)
        with suppress(*REJECTED):
            solve(node)
        if node.bound < best and node.choices and node.depth < 24:
            frontier.append(node)

    def merit(choice):
        gap, j, _ = choice
        observations, gain = history.get(j, (0, 0.0))
        return gap*(1.0 + gain/(1+observations)), -j

    evaluate(root)
    while frontier and root.value() < best:
        if stats['nodes']+2 > max_nodes or clock() >= end or stats['stopped'] != 'complete':
            if stats['stopped'] == 'complete':
                stats['stopped'] = 'node_limit' if stats['nodes']+2 > max_nodes else 'time'
            break
        node = min(frontier, key=lambda n: (n.bound, -n.depth))
        frontier.remove(node)
        if node.bound >= best:
            continue
        _, j, k = max(node.choices, key=merit)
        a, b = cuts.children(node.box, j, k)
        left, right = (Node(box, node.depth+1, node.bound) for box in (a, b))
        evaluate(left)
        if clock() >= end or stats['stopped'] != 'complete':
            # The sibling remains unpriced. Retain the unsplit parent.
            if stats['stopped'] == 'complete':
                stats['stopped'] = 'time'
            break
        evaluate(right)
        node.pair = j, k, left, right
        stats['splits'] += 1
        if node.bound != -inf:
            gains = [float(min(1, (child.bound-node.bound)/max(1, abs(node.bound))))
                     if child.bound != inf else 1. for child in (left, right)]
            count, total = history.get(j, (0, 0.0))
            history[j] = count+1, total+8*min(gains)+sum(gains)
    if stats['stopped'] == 'complete' and root.value() < best:
        stats['stopped'] = 'time' if clock() >= end else 'open'
    cert = _pack(root, specs, len(p['rows']))
    return improved, cert
