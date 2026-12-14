"""Replayable necessary conditions for a single-mode RCPSP makespan.

Every rejected integer deadline contradicts precedence, capacity or a resource
work inequality. A surviving deadline is a lower bound, not a feasible schedule.
"""
if __package__:
    from .track_schedule import _validate
else:
    from track_schedule import _validate

MAX_PASSES = 32
MAX_DEADLINES = 128


def _timetable(early, late, duration, resources, horizon):
    """Remove starts that overlap excess compulsory demand. All intervals are half-open."""
    blocked = [0]*len(duration)
    for capacity, jobs in resources:
        load = [0]*horizon
        for j, demand in jobs:
            # Every possible execution covers [latest start, earliest finish).
            for t in range(late[j], early[j] + duration[j]):
                load[t] += demand
                if load[t] > capacity:
                    return False
        peak = max(load)
        masks = {}
        for j, demand in jobs:
            if peak + demand <= capacity:
                continue
            if demand not in masks:
                masks[demand] = sum(1 << t for t, used in enumerate(load) if used + demand > capacity)
            # On this job's compulsory part its demand is already in load.
            width = max(0, early[j] + duration[j] - late[j])
            own = ((1 << width) - 1) << late[j]
            blocked[j] |= masks[demand] & ~own

    for j, slots in enumerate(blocked):
        if not slots:
            continue
        # A blocked slot t rules out start times t, t-1, ..., t-duration+1.
        forbidden = slots
        for offset in range(1, duration[j]):
            forbidden |= slots >> offset
        starts = (((1 << (late[j] - early[j] + 1)) - 1) << early[j]) & ~forbidden
        if not starts:
            return False
        early[j] = (starts & -starts).bit_length() - 1
        late[j] = starts.bit_length() - 1
    return True


def _overloaded(early, late, duration, resources):
    """Check mandatory resource work in windows delimited by releases and deadlines."""
    for capacity, jobs in resources:
        releases = sorted({early[j] for j, _ in jobs})
        deadlines = sorted({late[j] + duration[j] for j, _ in jobs})
        for a in releases:
            # For [a,b), the least overlap occurs at one of the two extreme
            # starts. Its length is max(0, min(p, b-a, early+p-a, b-late)).
            terms = [(min(duration[j], early[j] + duration[j] - a), late[j], q)
                     for j, q in jobs if early[j] + duration[j] > a]
            for b in deadlines:
                width = b - a
                if width <= 0:
                    continue
                available = width * capacity
                for amount, last, q in terms:
                    if last < b:
                        available -= min(amount, width, b - last)*q
                        if available < 0:
                            return True
    return False


def _excluded(horizon, parents, duration, resources, conflicts):
    early = [0]*len(duration)
    late = [horizon - p for p in duration]
    late[0] = 0
    for _ in range(MAX_PASSES):
        previous = (early.copy(), late.copy())
        for j, pred in enumerate(parents):
            for i in pred:
                early[j] = max(early[j], early[i] + duration[i])
        for j in reversed(range(len(duration))):
            for i in parents[j]:
                late[i] = min(late[i], late[j] - duration[i])
        # Incompatible jobs must run in one order or the other. If one
        # ordering cannot fit even at the window extremes, enforce the other.
        for i, j in conflicts:
            if early[i] + duration[i] > late[j]:
                early[i] = max(early[i], early[j] + duration[j])
                late[j] = min(late[j], late[i] - duration[j])
            elif early[j] + duration[j] > late[i]:
                early[j] = max(early[j], early[i] + duration[i])
                late[i] = min(late[i], late[j] - duration[i])
        if any(a > b for a, b in zip(early, late)):
            return True
        if not _timetable(early, late, duration, resources, horizon):
            return True
        if previous == (early, late):
            break
    return _overloaded(early, late, duration, resources)


def tighten(model, lower: int, upper: int) -> int:
    """Strengthen the basic bound up to the caller's independently verified makespan."""
    parents, duration, demands, capacities = _validate(model)
    if not (type(lower) is int and type(upper) is int and 0 <= lower <= upper <= sum(duration)):
        raise ValueError('Invalid schedule bounds')
    resources = [(c, [(j, row[r]) for j, row in enumerate(demands) if row[r]])
                 for r, c in enumerate(capacities)]
    finish = []
    for j, pred in enumerate(parents):
        finish.append(duration[j] + max((finish[i] for i in pred), default=0))
    base = finish[-1]
    for cap, jobs in resources:
        work = sum(duration[j]*q for j, q in jobs)
        base = max(base, (work + cap - 1)//cap)
    if lower > base or upper < base:
        raise ValueError('Bounds inconsistent with the critical path and resource work')
    if base == upper:
        return base
    conflicts = sorted({(i, j) for cap, jobs in resources
                        for i, qi in jobs for j, qj in jobs if i < j and qi + qj > cap})
    bound = base
    while bound < min(upper, base + MAX_DEADLINES):
        if not _excluded(bound, parents, duration, resources, conflicts):
            break
        bound += 1
    return bound
