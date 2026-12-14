"""Single-mode resource-constrained project scheduling, integer time, renewable resources.

The serial baseline builds one schedule in job order. LNS spends 64 schedule
constructions including that baseline and a longest-tail priority schedule.
The checker computes event loads and lower bounds without the schedule builder.
"""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from random import Random
from urllib.request import urlopen
from zipfile import ZipFile

SOURCE = 'https://www.om-db.wi.tum.de/psplib/'
FILES = {
    'j30.sm.zip': ('download_dataset.php?format=zip&mode=sm&set=j30',
                   'acd65524b95108a7ba08c1e512ffc6d028e9ba86a2a898b4462f71953e0f8467'),
    'j30.opt': ('download_solution.php?mode=sm&set=j30&type=opt',
                '9036456d909d5d2102975c13dd6fe36fe503b3ed1df5b91fa652aa7dc9648ee3'),
}
LNS_BUDGET = 64


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _source(directory, name, fetch=False):
    path = Path(directory) / name
    url, digest = FILES[name]
    missing = fetch and not path.exists()
    if missing:
        with urlopen(SOURCE + url, timeout=30) as response:
            data = response.read(5_000_000)
    else:
        data = path.read_bytes()
    _require(sha256(data).hexdigest() == digest, f'Unexpected PSPLIB file {name}')
    if missing:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open('xb') as f:
            f.write(data)
    return data


def download(directory):
    """Explicitly fetch missing sources. Never replace a mismatched cache."""
    for name in FILES:
        _source(directory, name, True)


def _parse_j30(raw, seed):
    """The pinned .sm records are numbered topologically, including two dummy jobs."""
    lines = raw.decode('ascii').splitlines()
    _require(len(lines) == 91 and lines[16] == 'PRECEDENCE RELATIONS:' and
             lines[51] == 'REQUESTS/DURATIONS:' and lines[87] == 'RESOURCEAVAILABILITIES:' and
             lines[14].split()[:3] == ['1', '30', '0'], 'Expected a single project released at zero')
    parents = [[] for _ in range(32)]
    durations, demands = [], []
    for j in range(32):
        idx, modes, count, *after = map(int, lines[18+j].split())
        _require(idx == j+1 and modes == 1 and len(after) == count and
                 all(idx < s <= 32 for s in after), 'Invalid J30 precedence record')
        for s in after:
            parents[s-1].append(j)
        job, mode, duration, *request = map(int, lines[54+j].split())
        _require(job == idx and mode == 1 and len(request) == 4, 'Invalid J30 resource record')
        durations.append(duration)
        demands.append(request)
    _require(sum(durations) == int(lines[6].split()[-1]), 'Unexpected project horizon')
    return dict(parents=parents, durations=durations, demands=demands,
                capacities=list(map(int, lines[89].split())), seed=seed)


def library_cases(directory):
    """First replicate of all 48 J30 parameter sets, odd sets for training."""
    archive = _source(directory, 'j30.sm.zip')
    opt = _source(directory, 'j30.opt').decode('ascii')
    references = {(int(g), int(i)): cost for g, i, cost, _ in
                  (line.split() for line in opt.splitlines()[20:])}
    _require(len(references) == 480, 'Incomplete J30 reference table')
    cases = []
    with ZipFile(BytesIO(archive)) as z:
        for group in range(1, 49):
            name = f'j30{group}_1'
            model = _parse_j30(z.read(name + '.sm'), 7000 + group)
            _validate(model)
            cases.append(dict(name=name, family='rcpsp', split='train' if group % 2 else 'holdout',
                              sense='min', model=model, reference=references[group, 1],
                              source=SOURCE + 'getdata.php?mode=sm'))
    return cases


def cases():
    """Small local examples, independent of the PSPLIB panel."""
    result = []
    for n in (8, 12, 16, 20):
        rng = Random(100 + n)
        parents = [[]] + [[i for i in range(1, j) if rng.random() < 0.15] or [0]
                          for j in range(1, n+1)] + [list(range(1, n+1))]
        model = dict(parents=parents, seed=100+n, capacities=[5, 6],
                     durations=[0] + [rng.randint(1, 7) for _ in range(n)] + [0],
                     demands=[[0, 0]] + [[rng.randint(1, 3), rng.randint(0, 4)]
                                         for _ in range(n)] + [[0, 0]])
        result.append(dict(name=f'local-rcpsp-{n}', split='train' if n < 16 else 'holdout',
                           sense='min', family='rcpsp', source='Local renewable-resource DAG', model=model))
    return result


def _validate(model):
    _require(type(model) is dict and set(model) == {'parents', 'durations', 'demands', 'capacities', 'seed'}
             and type(model['seed']) is int, 'Bad scheduling model')
    parents, durations, demands, caps = (model[k] for k in ('parents', 'durations', 'demands', 'capacities'))
    _require(all(type(a) is list for a in (parents, durations, demands, caps))
             and 3 <= len(parents) == len(durations) == len(demands) <= 128
             and 1 <= len(caps) <= 16 and all(type(c) is int and c > 0 for c in caps),
             'Bad dimensions or capacities')
    n = len(parents)
    for j, (pred, duration, row) in enumerate(zip(parents, durations, demands)):
        dummy = j in (0, n-1)
        _require(type(pred) is list and bool(pred) == (j > 0)
                 and all(type(i) is int and 0 <= i < j for i in pred)
                 and len(set(pred)) == len(pred), 'Expected topological job numbers')
        _require(type(duration) is int and (duration == 0 if dummy else duration > 0)
                 and type(row) is list and len(row) == len(caps)
                 and all(type(x) is int and 0 <= x <= c for x, c in zip(row, caps))
                 and (not dummy or not any(row)), 'Bad duration or demand')
    _require(sum(durations) <= 10000 and set().union(*parents) == set(range(n-1)),
             'Unsupported horizon or disconnected project')
    return parents, durations, demands, caps


def _serial(order, parents, durations, demands, caps):
    """Assign each job its earliest available consecutive time slots."""
    free = [caps.copy() for _ in range(sum(durations))]
    starts = [0]*len(order)
    for j in order:
        start = max((starts[i] + durations[i] for i in parents[j]), default=0)
        needed = [(r, q) for r, q in enumerate(demands[j]) if q]
        t = start
        while t < start + durations[j]:
            if any(free[t][r] < q for r, q in needed):
                start = t + 1
            t += 1
        for t in range(start, start + durations[j]):
            for r, q in needed:
                free[t][r] -= q
        starts[j] = start
    return starts


def _repair(order, masks, rng):
    """Release a subset of priorities, preserving the others' relative order."""
    k = rng.randint(1, max(1, (len(order)-2)//2))
    released = rng.sample(order[1:-1], k)
    fixed = [j for j in reversed(order) if j not in released]
    completed, result = 0, []
    while fixed or released:
        choices = [j for j in released if masks[j] & completed == masks[j]]
        if fixed and masks[fixed[-1]] & completed == masks[fixed[-1]]:
            choices.append(fixed[-1])
        j = rng.choice(choices)
        if fixed and j == fixed[-1]:
            fixed.pop()
        else:
            released.remove(j)
        completed |= 1 << j
        result.append(j)
    return result


def solve(model, method='lns'):
    _require(method in ('serial', 'lns'), 'Unknown scheduling method')
    parents, durations, demands, caps = _validate(model)
    order = list(range(len(parents)))
    best = _serial(order, parents, durations, demands, caps)
    if method == 'lns':
        rng = Random(model['seed'])
        masks = [sum(1 << i for i in pred) for pred in parents]
        tails = durations.copy()
        for j in reversed(order):
            for i in parents[j]:
                tails[i] = max(tails[i], durations[i] + tails[j])
        for step in range(1, LNS_BUDGET):
            trial = sorted(order, key=lambda j: -tails[j]) if step == 1 else _repair(order, masks, rng)
            starts = _serial(trial, parents, durations, demands, caps)
            if starts[-1] <= best[-1]:
                best, order = starts, trial
    return dict(starts=best)


def verify(model, evidence):
    """Independently sweep half-open intervals. Bounds use precedence and resource work."""
    parents, durations, demands, caps = _validate(model)
    _require(type(evidence) is dict and set(evidence) == {'starts'}, 'Expected only start times')
    starts = evidence['starts']
    _require(type(starts) is list and len(starts) == len(parents)
             and all(type(t) is int and 0 <= t <= sum(durations) for t in starts)
             and starts[0] == 0, 'Invalid start times')
    earliest, events = [], {}
    for j, pred in enumerate(parents):
        _require(all(starts[i] + durations[i] <= starts[j] for i in pred), 'Precedence violation')
        earliest.append(max((earliest[i] for i in pred), default=0) + durations[j])
        for t, sign in ((starts[j], 1), (starts[j] + durations[j], -1)):
            delta = events.setdefault(t, [0]*len(caps))
            for r, q in enumerate(demands[j]):
                delta[r] += sign*q
    load = [0]*len(caps)
    for t in sorted(events):
        for r, cap in enumerate(caps):
            load[r] += events[t][r]
            _require(0 <= load[r] <= cap, 'Renewable capacity exceeded')
    bound = earliest[-1]
    for r, cap in enumerate(caps):
        work = sum(d*q[r] for d, q in zip(durations, demands))
        bound = max(bound, (work + cap - 1)//cap)
    return dict(objective=str(starts[-1]), bound=str(bound))
