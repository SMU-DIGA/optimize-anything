"""Independent checker of single-mode project schedules and destructive lower bounds.

A bound of T + 1 needs a refutation of length T: a list of deductions on the
windows of the start times, described in `crates/solver-tracks/src/rcpsp/bound.rs`.
Every deduction is repeated here with exact integers. A row that is not an
original resource must follow from one, which a subset sum or a test of all
pairs decides. Nothing in the evidence is taken on trust.
"""
LIMIT = 2_000_000  # Largest horizon, profiles are stored per time unit.


def require(test, message):
    if not test:
        raise ValueError(message)


def whole(x):
    return type(x) is int


def read(raw):
    """Durations, demands by resource, capacities and successors of an .sm file."""
    lines = raw.decode('ascii').splitlines()

    def table(title):
        at = [i for i, line in enumerate(lines) if line.strip().startswith(title)]
        require(len(at) == 1, 'Expected one section ' + title)
        rows = []
        for line in lines[at[0] + 1:]:
            words = line.split()
            if words and all(w.isdigit() for w in words):
                rows.append(list(map(int, words)))
            elif rows:
                break
        return rows

    def field(title):
        found = [line.split(':', 1)[1].split()[0] for line in lines if line.strip().startswith(title)]
        require(len(found) == 1 and found[0].isdigit(), 'Expected one field ' + title)
        return int(found[0])

    n, k = field('jobs'), field('- renewable')
    require(field('- nonrenewable') == field('- doubly constrained') == 0, 'Only renewable resources are supported')
    links, demands = table('PRECEDENCE RELATIONS'), table('REQUESTS/DURATIONS')
    capacity = table('RESOURCEAVAILABILITIES')[0] if k else []
    require(n > 0 and len(links) == len(demands) == n and len(capacity) == k, 'Unexpected PSPLIB layout')
    after = []
    for j, (job, modes, count, *succ) in enumerate(links):
        require(job == j + 1 and modes == 1 and count == len(succ) and all(1 <= s <= n for s in succ),
                'Bad precedence line')
        after.append(sorted({s - 1 for s in succ}))
    for j, row in enumerate(demands):
        require(len(row) == k + 3 and row[0] == j + 1 and row[1] == 1, 'Bad duration line')
    duration = [row[2] for row in demands]
    require(sum(duration) <= LIMIT, 'Horizon too large')
    # A job without duration occupies nothing.
    demand = [[row[3 + r] if row[2] else 0 for row in demands] for r in range(k)]
    return duration, demand, capacity, after


def makespan(model, start):
    duration, demand, capacity, after = model
    n = len(duration)
    require(isinstance(start, list) and len(start) == n and all(whole(s) and 0 <= s <= LIMIT for s in start),
            'Expected one start time per job')
    for i in range(n):
        require(all(start[i] + duration[i] <= start[j] for j in after[i]), f'Job {i + 1} ends after a successor starts')
    for r, cap in enumerate(capacity):
        events = sorted([(start[j] + duration[j], -demand[r][j]) for j in range(n) if demand[r][j]]
                        + [(start[j], demand[r][j]) for j in range(n) if demand[r][j]])
        used = 0
        for t, change in events:
            used += change
            require(used <= cap, f'Resource {r + 1} is overloaded at time {t}')
    return max(s + d for s, d in zip(start, duration))


class Refuted(Exception):
    """The windows are contradictory. This is what a proof has to reach."""


class Proof:
    def __init__(self, model, horizon, rows):
        self.duration, self.demand, self.capacity, self.after = model
        self.n, self.horizon = len(self.duration), horizon
        self.busy = [j for j in range(self.n) if self.duration[j]]
        self.order = self._order()
        self.pairs = [(i, j) for a, i in enumerate(self.busy) for j in self.busy[a + 1:] if self.exclusive(i, j)]
        self.rows = [(q, c) for q, c in zip(self.demand, self.capacity)] + [self._row(r) for r in rows]

    def _order(self):
        """Jobs in topological order. A cycle would make every bound meaningless."""
        open_ = [0]*self.n
        for succ in self.after:
            for j in succ:
                open_[j] += 1
        order = [j for j in range(self.n) if not open_[j]]
        for i in order:
            for j in self.after[i]:
                open_[j] -= 1
                if not open_[j]:
                    order.append(j)
        require(len(order) == self.n, 'Precedence relations contain a cycle')
        return order

    def exclusive(self, i, j):
        return any(q[i] + q[j] > c for q, c in zip(self.demand, self.capacity))

    def _row(self, row):
        require(isinstance(row, dict), 'Bad row')
        if set(row) == {'clique'}:
            jobs = row['clique']
            require(isinstance(jobs, list) and all(whole(j) and 0 <= j < self.n for j in jobs)
                    and len(set(jobs)) == len(jobs), 'Bad clique')
            below = self._below()
            for a, i in enumerate(jobs):
                for j in jobs[a + 1:]:
                    require((self.duration[i] and self.duration[j] and self.exclusive(i, j))
                            or j in below[i] or i in below[j], 'Two jobs of a clique can run together')
            members = set(jobs)
            return [int(j in members) for j in range(self.n)], 1
        require(set(row) == {'resource', 'weights'}, 'Bad row')
        r, weights = row['resource'], row['weights']
        require(whole(r) and 0 <= r < len(self.capacity) and isinstance(weights, list) and len(weights) == self.n
                and all(whole(w) and w >= 0 for w in weights), 'Bad weights')
        cap = self.capacity[r]
        require(cap <= 10_000, 'Capacity too large for a derived row')
        # The largest weight of any set of jobs that fits the resource is a valid capacity.
        top = [0]*(cap + 1)
        for j in self.busy:
            q, w = self.demand[r][j], weights[j]
            if w and q <= cap:
                top = [max(x, top[c - q] + w) if c >= q else x for c, x in enumerate(top)]
        return weights, top[cap]

    def _below(self):
        if not hasattr(self, 'below'):
            self.below = [set() for _ in range(self.n)]
            for i in reversed(self.order):
                for j in self.after[i]:
                    self.below[i] |= {j} | self.below[j]
        return self.below

    def windows(self):
        """Earliest and latest starts from the longest paths."""
        early = [0]*self.n
        late = [self.horizon - d for d in self.duration]
        for i in self.order:
            for j in self.after[i]:
                early[j] = max(early[j], early[i] + self.duration[i])
        for i in reversed(self.order):
            for j in self.after[i]:
                late[i] = min(late[i], late[j] - self.duration[i])
        return early, late

    def _nonempty(self, early, late):
        if any(a > b for a, b in zip(early, late)):
            raise Refuted

    def fix(self, early, late, first):
        """Precedence, exclusive pairs and time table until nothing changes.

        `first` holds pairs (i, j) in which i must end before j starts.
        """
        d = self.duration
        while True:
            self._nonempty(early, late)
            before = early[:], late[:]
            arcs = [(i, j) for i in self.order for j in self.after[i]] + first
            for i, j in arcs:
                if early[i] + d[i] > early[j]:
                    early[j] = early[i] + d[i]
            for i, j in reversed(arcs):
                if late[j] - d[i] < late[i]:
                    late[i] = late[j] - d[i]
            self._nonempty(early, late)
            for i, j in self.pairs:
                ij, ji = early[i] + d[i] <= late[j], early[j] + d[j] <= late[i]
                if ij and ji:
                    continue
                if not ij and not ji:
                    raise Refuted
                a, b = (i, j) if ij else (j, i)
                early[b] = max(early[b], early[a] + d[a])
                late[a] = min(late[a], late[b] - d[a])
            self._nonempty(early, late)
            if (early, late) == before:
                for q, cap in zip(self.demand, self.capacity):
                    self._timetable(q, cap, early, late)
                if (early, late) == before:
                    return

    def _timetable(self, q, cap, early, late):
        """Moves the windows out of times where the certain parts of the other jobs leave no room."""
        d = self.duration
        jobs = [j for j in self.busy if q[j]]
        change = {}
        for j in jobs:
            if late[j] < early[j] + d[j]:
                change[late[j]] = change.get(late[j], 0) + q[j]
                change[early[j] + d[j]] = change.get(early[j] + d[j], 0) - q[j]
        times = sorted(change)
        used, level = 0, []
        for t in times:
            used += change[t]
            level.append(used)
            if used > cap:
                raise Refuted
        if not times:
            return
        peak = max(level)
        pieces = list(zip(times, times[1:], level))
        for j in jobs:
            if early[j] == late[j] or q[j] + peak <= cap:
                continue
            own = (late[j], early[j] + d[j])
            # Pieces in which the job cannot run. Its own certain part counts only once.
            blocked = [(a, b) for a, b, u in pieces
                       if u + q[j] - (q[j] if own[0] <= a and b <= own[1] else 0) > cap]
            s = early[j]
            for a, b in blocked:
                if a < s + d[j] and b > s:
                    s = b
            e = late[j]
            for a, b in reversed(blocked):
                if a < e + d[j] and b > e:
                    e = a - d[j]
            early[j], late[j] = s, e
            if s > e:
                raise Refuted

    def energy(self, step, early, late):
        """In [a, b) every job does at least the work of its worse end position."""
        require(len(step) == 3 and all(map(whole, step)), 'Bad energy step')
        r, a, b = step
        require(0 <= r < len(self.rows) and 0 <= a < b <= self.horizon, 'Bad energy interval')
        weight, cap = self.rows[r]
        parts = []
        room = cap*(b - a)
        for j in self.busy:
            w, d = weight[j], self.duration[j]
            if w:
                x = max(0, min(early[j] + d, b) - max(early[j], a))
                y = max(0, min(late[j] + d, b) - max(late[j], a))
                parts.append((j, w, d, x, y))
                room -= w*min(x, y)
        if room < 0:
            raise Refuted
        for j, w, d, x, y in parts:
            # The overlap is a concave function of the start, so too much overlap at one end of the
            # window rules out all starts up to the point where it has dropped far enough.
            most = (room + w*min(x, y))//w
            if x > most:
                early[j] = max(early[j], b - most)
            if y > most:
                late[j] = min(late[j], a + most - d)
        self._nonempty(early, late)

    def refute(self, steps, early, late, first, depth=0):
        """Raises Refuted when the steps reach a contradiction and returns when they do not."""
        require(isinstance(steps, list) and depth <= 100, 'Bad proof')
        self._nonempty(early, late)
        for step in steps:
            if step == 0 and whole(step):
                self.fix(early, late, first)
            elif isinstance(step, list):
                self.energy(step, early, late)
            else:
                require(isinstance(step, dict), 'Bad step')
                e, l, f = early[:], late[:], first[:]
                keys = set(step)
                if keys == {'pair', 'proof'}:
                    pair = step['pair']
                    require(isinstance(pair, list) and len(pair) == 2 and all(whole(j) and 0 <= j < self.n for j in pair)
                            and pair[0] != pair[1] and all(self.duration[j] for j in pair)
                            and self.exclusive(*pair), 'Jobs of a pair may overlap')
                    f.append(tuple(pair))
                    first.append((pair[1], pair[0]))
                else:
                    require(keys in ({'job', 'below', 'proof'}, {'job', 'above', 'proof'}), 'Bad step')
                    j, t = step['job'], step.get('below', step.get('above'))
                    require(whole(j) and 0 <= j < self.n and whole(t), 'Bad case')
                    if 'below' in step:
                        l[j] = min(l[j], t - 1)
                        early[j] = max(early[j], t)
                    else:
                        e[j] = max(e[j], t + 1)
                        late[j] = min(late[j], t)
                try:
                    self.refute(step['proof'], e, l, f, depth + 1)
                except Refuted:
                    pass
                else:
                    raise ValueError('A case of the proof stays open')
                self._nonempty(early, late)


def lower(model, bound, evidence):
    """Confirms that no schedule is shorter than `bound`."""
    require(isinstance(evidence, dict) and set(evidence) == {'horizon', 'rows', 'proof'}
            and whole(evidence['horizon']) and evidence['horizon'] == bound - 1 <= LIMIT
            and isinstance(evidence['rows'], list) and len(evidence['rows']) <= 1000, 'Bad evidence')
    if bound <= 0:
        return bound
    proof = Proof(model, evidence['horizon'], evidence['rows'])
    try:
        proof.refute(evidence['proof'], *proof.windows(), [])
    except Refuted:
        return bound
    raise ValueError('The evidence does not refute the length below the bound')


def check(raw, result):
    model = read(raw)
    out = dict(objective=None, bound=None, bound_kind=None)
    if result.get('solution') is not None:
        out['objective'] = makespan(model, result['solution'])
    bound = result.get('bound')
    if bound is not None and result.get('evidence') is not None:
        require(bound == int(bound), 'A bound on a makespan is an integer')
        out['bound'] = lower(model, int(bound), result['evidence'])
        out['bound_kind'] = 'destructive'
        require(out['objective'] is None or out['bound'] <= out['objective'], 'Bound above a checked schedule')
    return out
