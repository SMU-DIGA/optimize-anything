"""Structural binary packing searches. Floating proposals are replayed over rationals."""
from fractions import Fraction
from time import monotonic

from milp.verify import objective


def _split(p):
    """Recognize one-sided resource rows with one positively priced overflow variable."""
    items, aux = [], set()
    for j, integral in enumerate(p['integer']):
        if p['lower'][j] != 0:
            return
        if integral and p['upper'][j] == 1:
            items.append(j)
        elif not integral and p['cost'][j] > 0:
            aux.add(j)
        else:
            return
    if not items or not aux or len({p['cost'][j] for j in items}) != 1:
        return
    hard, resources = [], []
    for lo, row, hi in p['rows']:
        slacks = aux.intersection(row)
        if not slacks:
            if any(a != 1 for a in row.values()):
                return
            hard.append((lo, list(row), hi))
            continue
        if len(slacks) != 1 or (lo is None) == (hi is None):
            return
        y = slacks.pop()
        if (row[y] > 0) != (lo is not None):
            return
        resources.append((y, lo if hi is None else hi, row))
    if resources and hard:
        return items, hard, resources


def _exchange(p, point, end, items, count, resources):
    """Evaluate every possible exchange in parallel, retaining the least maximum deficit."""
    import numpy as np
    from milp.dual import solve_lp

    n = len(items)
    model = solve_lp(p, end)
    if model is None:
        return
    lp = model.getSolution()
    rank = np.array([lp.col_dual[j] for j in items])
    weight = np.array([lp.col_value[j] for j in items])
    a = np.array([[float(row.get(j, 0) / row[y]) for j in items]
                  for y, rhs, row in resources])
    b = np.array([float(rhs / row[y]) for y, rhs, row in resources])
    if not np.isfinite(a).all() or not np.isfinite(b).all():
        return
    rng = np.random.default_rng(0)
    delta = np.ascontiguousarray(a.T[:, :, None] - a[None, :, :])
    best = float('inf')
    answer = None
    tenure = np.zeros(n, dtype=int)
    # LP prices diversify restarts among columns close to the relaxed basis.
    scale = max(1e-10, np.sort(rank)[min(n-1, 2*count)])
    for step in range(12000):
        if step % 8 == 0 and monotonic() >= end:
            break
        if step % 120 == 0:
            tenure.fill(0)
            noise = rng.standard_normal(n) * (0.65 if step else 0)
            selected = np.argsort(rank / scale - weight + noise)[:count]
            if step == 6000 and point is not None:
                warm = [k for k, j in enumerate(items) if point[j]]
                if len(warm) == count:
                    selected = np.asarray(warm)
        residual = b - a[:, selected].sum(axis=1)
        val = residual.max()
        if val < best:
            best, answer = val, selected.copy()
        scores = (delta[selected] + residual[None, :, None]).max(axis=1)
        # Reduced costs favor moves that keep the relaxed bound near its
        # optimum. Then remove the bias to investigate less likely moves.
        if step < 6000:
            scores += rank[None, :] - rank[selected, None]
        scores[:, selected] = np.inf
        forbidden = (tenure[selected, None] > step) | (tenure[None, :] > step)
        scores[forbidden & (scores >= best)] = np.inf
        i, j = divmod(int(scores.argmin()), n)
        if np.isfinite(scores[i, j]):
            tenure[selected[i]] = step + rng.integers(5, 15)
            tenure[j] = step + rng.integers(1, min(6, count+1))
            selected[i] = j
    if answer is not None:
        return {items[k] for k in answer}


def _level(p, point, items, hard, resources, end):
    """Balance a shared capacity across many resources by parallel best responses."""
    import numpy as np
    groups = [g for lo, g, hi in hard if lo == hi == 1 and g]
    if (len(groups) != len(hard) or len(groups) > 80 or
            sum(map(len, groups)) != len(items) or set().union(*groups) != set(items)):
        return
    loads = np.zeros((len(p['cost']), len(resources)))
    base = np.zeros(len(resources))
    for i, (y, rhs, row) in enumerate(resources):
        base[i] = float(rhs / row[y])
        for j, value in row.items():
            if j != y:
                loads[j, i] = float(-value / row[y])
    scale = max(abs(loads).max(), abs(base).max())
    if scale == 0 or not np.isfinite(scale):
        return
    # Use the separability exp(t*(a+b)) = exp(t*a)*exp(t*b) to score all
    # options without constructing a trajectories x choices x resources cube.
    groups = [np.asarray(group) for group in groups]
    rng = np.random.default_rng(0)
    count = 96
    choices = np.zeros((len(groups), count), dtype=int)
    profile = np.tile(base, (count, 1))
    for i, group in enumerate(groups):
        choices[i] = rng.choice(group, count)
        if point is not None:
            choices[i, 0] = next((j for j in group if point[j]), choices[i, 0])
        profile += loads[choices[i]]
    best, answer = float('inf'), None
    for iteration in range(180):
        if monotonic() >= end:
            break
        t = (5 + 3*(iteration % 4))/scale
        weights = np.exp(loads*t)
        for i in rng.permutation(len(groups)):
            if monotonic() >= end:
                break
            group = groups[i]
            profile -= loads[choices[i]]
            centered = profile - profile.max(axis=1, keepdims=True)
            scores = np.exp(t * centered) @ weights[group].T
            # Shocks diversify each trajectory. Pure descent restores good
            # assignments between shocks.
            next_col = scores.argmin(axis=1)
            if iteration % 4 == 0:
                changes = rng.random(count) < 0.22
                next_col[changes] = rng.integers(len(group), size=changes.sum())
            choices[i] = group[next_col]
            profile += loads[choices[i]]
        peaks = profile.max(axis=1)
        k = peaks.argmin()
        if peaks[k] < best:
            best, answer = peaks[k], set(choices[:, k])
        if iteration % 8 == 7:
            keep = np.argsort(peaks)[:count//4]
            parents = rng.choice(keep, count)
            choices = choices[:, parents]
            profile = profile[parents]
    return answer


def _patterns(p, items, hard, resources, end):
    """Relax a set partitioning model on singleton and pair configurations per bin."""
    import highspy
    import numpy as np
    jobs = [row for lo, row, hi in hard if lo == hi == 1]
    bins = [row for lo, row, hi in hard if lo == 1 and hi is None]
    m, n = len(bins), len(jobs)
    if not (m and m <= n <= 2*m and n <= 64 and m+n == len(hard)):
        return
    owner = {j: i for i, row in enumerate(jobs) for j in row}
    if (set(owner) != set(items) or sum(map(len, jobs)) != len(items) or
            len(items) != n*m or set().union(*bins) != set(items) or
            len({r[0] for r in resources}) != len(resources)):
        return
    # Every assignment belongs to one job and one bin. Resource costs must
    # separate by bin, so a pattern can carry its full overflow charge.
    where = {j: i for i, row in enumerate(bins) for j in row}
    if sum(map(len, bins)) != len(items):
        return
    by_bin = [[] for _ in bins]
    for y, rhs, row in resources:
        touched = {where[j] for j in row if j != y}
        if len(touched) != 1 or p['upper'][y] is not None:
            return
        by_bin[touched.pop()].append((y, rhs, row))

    a, b = np.triu_indices(n)
    cost = []
    order = []
    for i, row in enumerate(bins):
        if len({owner[j] for j in row}) != n or len(row) != n:
            return
        columns = sorted(row, key=owner.get)
        order.append(columns)
        price = np.zeros(len(a))
        for y, rhs, coefs in by_bin[i]:
            v = np.array([float(coefs.get(j, 0) / coefs[y]) for j in columns])
            slack = float(rhs / coefs[y]) - v[a] - (a != b)*v[b]
            price += float(p['cost'][y])*np.maximum(slack, 0)
        cost.append(price)
    if monotonic() >= end or not np.isfinite(cost).all():
        return
    # A bin picks one configuration and every job must be used exactly once.
    lp = highspy.HighsLp()
    size = m*len(a)
    lp.num_col_, lp.num_row_ = size, m+n
    lp.col_cost_ = np.ravel(cost)
    lp.col_lower_, lp.col_upper_ = np.zeros(size), np.ones(size)
    lp.row_lower_, lp.row_upper_ = np.ones(m+n), np.ones(m+n)
    table = np.stack([np.repeat(np.arange(m), len(a)),
                      m+np.tile(a, m), m+np.tile(b, m)], axis=1)
    keep = table[:, 1] != table[:, 2]
    table[~keep, 2] = -1
    entries = table[table >= 0]
    lp.a_matrix_.format_ = highspy.MatrixFormat.kColwise
    lp.a_matrix_.start_ = np.r_[0, np.cumsum(2 + keep)]
    lp.a_matrix_.index_, lp.a_matrix_.value_ = entries, np.ones(len(entries))
    model = highspy.Highs()
    for name, value in (('output_flag', False), ('threads', 1), ('solver', 'simplex'),
                        ('presolve', 'off')):
        model.setOptionValue(name, value)
    if model.passModel(lp) == highspy.HighsStatus.kError:
        return
    # Dive by fixing the most confident fractional pattern and re-optimizing
    # the continuous model. A dead end simply yields no candidate.
    for _ in range(m+1):
        remaining = end - monotonic()
        if remaining <= 0:
            return
        model.setOptionValue('time_limit', remaining)
        model.run()
        if model.getModelStatus() != highspy.HighsModelStatus.kOptimal:
            return
        x = np.array(model.getSolution().col_value)
        fractional = np.flatnonzero((x > 1e-7) & (x < 1-1e-7))
        if not len(fractional):
            chosen = set()
            for k in np.flatnonzero(x > 0.5):
                i, pattern = divmod(k, len(a))
                chosen.update((order[i][a[pattern]], order[i][b[pattern]]))
            return chosen
        k = int(fractional[x[fractional].argmax()])
        model.changeColBounds(k, 1., 1.)


def improve(p, point, end):
    """Return a checked, strictly better proposal or None. Never mutate the incumbent."""
    if monotonic() >= end or len(p['cost']) > 4000 or len(p['rows']) > 512:
        return
    parsed = _split(p)
    if not parsed:
        return
    items, hard, resources = parsed
    n = len(items)
    chosen = None
    # Leave time for original-coordinate replay here and by the caller.
    end -= 0.02 + 0.000004*sum(len(row) for _, _, row in resources)
    if monotonic() >= end:
        return
    try:
        if len(hard) == 1 and len(hard[0][1]) == n and hard[0][2] is not None:
            count = int(hard[0][2])
            if (len({r[0] for r in resources}) == 1 and 0 < count < n and
                    n*n*len(resources) <= 2_000_000):
                chosen = _exchange(p, point, end, items, count, resources)
        elif len({r[0] for r in resources}) == 1:
            chosen = _level(p, point, items, hard, resources, end)
        elif len(hard) > 1:
            chosen = _patterns(p, items, hard, resources, end)
        if not chosen:
            return
        x = [Fraction(int(j in chosen)) for j in range(len(p['cost']))]
        for y, rhs, row in resources:
            used = sum(a for j, a in row.items() if j in chosen)
            x[y] = max(x[y], Fraction(rhs - used) / row[y])
        value = objective(p, x)
        if point is None or value < objective(p, point):
            return x
    except (ImportError, OverflowError, FloatingPointError, ValueError):
        return

