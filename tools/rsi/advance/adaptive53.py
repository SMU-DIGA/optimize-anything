"""Experimental search policies on the fixed v43 proof format.

Every proposed point and every complete tree is replayed independently.
Only original global rows enter separation. Branching can look at child
relaxations but cannot discard either side based on a numerical status.
"""
from contextlib import suppress
from math import floor, inf, isfinite
from time import monotonic

from advance import cover42, cuts, search43, separate42, tree43
from milp import dual, primal
from milp.verify import objective

REJECT = (ArithmeticError, RuntimeError, ValueError)


class Separation:
    """v44. Compare useful bound gain to separation and row work."""
    def __init__(self, p, bare):
        self.disabled = bare
        self.strikes = 0
        self.generated = 0
        self.gains = 0
        # On dense packing systems new inequalities couple most choices.
        # Keep a no-cut path available to spend work on branches instead.
        n = len(p['cost'])
        self.dense = (all(p['integer']) and n >= 12 and len(p['rows']) <= n
                      and all(hi is not None and lo is None and len(row)*2 >= n
                              and all(a > 0 for a in row.values()) for lo, row, hi in p['rows']))

    def allow(self, depth, iteration, visited):
        if self.disabled or self.strikes >= 2 or self.dense:
            return False
        if not depth:
            return iteration < (2 if self.strikes else 4)
        return iteration == 0 and visited <= (7 if self.strikes else 17)

    def feedback(self, previous, current, incumbent, nnz):
        self.generated += 1
        if current <= previous:
            self.strikes += 1
            return
        self.gains += 1
        if previous == -inf or current == inf or incumbent == inf:
            self.strikes = 0
            return
        gain = current-previous
        remaining = max(1, incumbent-previous)
        # Use the fraction of the outstanding gap closed per inserted term.
        if gain*1600 < remaining*min(200, nnz):
            self.strikes += 1
        else:
            self.strikes = max(0, self.strikes-1)


class Tree:
    def __init__(self, p, point, end, stats, level, calls, nodes, initial, bare, clock):
        import highspy
        import numpy as np
        self.original = p
        self.rows = p['rows'].copy()
        self.q = dict(p, rows=self.rows)
        self.proof_terms = self.proof_work = self.cut_work = 0
        self.stats, self.level, self.end, self.clock = stats, level, end, clock
        self.calls, self.cap = calls, nodes
        self.best = inf if point is None else objective(p, point)
        self.improved = None
        self.idx = np.flatnonzero(p['integer']).astype(np.int32)
        self.columns = self.idx.tolist()
        self.separation = Separation(p, bare)
        self.specs, self.seen, self.history = [], set(), {}
        self.basis = None
        if not bare:
            with suppress(ValueError):
                self.basis = cover42.Basis(p)
        if self.basis is not None:
            for spec in initial:
                self.add(spec)
        self.price = tree43.priced
        if level >= 46:
            from advance.price46 import Pricer
            self.price = Pricer(self.q).priced
        self.lp, self.hs = highspy.Highs(), highspy
        self.ok, self.error = highspy.HighsStatus.kOk, highspy.HighsStatus.kError
        for name, value in [('output_flag', False), ('threads', 1), ('parallel', 'off'),
                            ('solver', 'simplex'), ('presolve', 'off')]:
            if self.lp.setOptionValue(name, value) != self.ok:
                raise ValueError('Unsupported relaxation')
        if self.lp.passModel(dual._relaxation(self.q, None)) == self.error:
            raise ValueError('Rejected relaxation')

    def add(self, spec):
        if len(self.specs) >= 256:
            return False
        size = sum(len(self.rows[abs(int(i))-1][1]) for i in spec[0]) if len(spec)==5 else 0
        if self.cut_work + size > 32000:
            return False
        lo, row, hi = self.basis.derive(spec)
        key = lo, tuple(sorted(row.items()))
        if not row or key in self.seen:
            return False
        self.seen.add(key)
        self.specs.append(spec)
        self.rows.append((lo, row, hi))
        self.cut_work += size
        self.stats['cuts'] += 1
        return True

    def separate(self, x, node, iteration):
        if self.basis is None or len(self.specs) >= 256:
            return 0
        depth = node.depth
        if not self.separation.allow(depth, iteration, self.stats['nodes']):
            return 0
        stop = min(self.end-0.01, self.clock()+(0.055 if depth == 0 else 0.012))
        if stop <= self.clock():
            return 0
        candidates = []
        if self.level >= 50 and depth == 0:
            from advance import parity51
            for source, score, spec in parity51.separate(self.basis, x, stop, self.level >= 51):
                candidates.append((score, spec, source))
        candidates.extend((score, spec, None) for score,spec in
                          separate42.separate(self.basis, x, stop, aggregate=depth == 0))
        size = 0
        for _, spec, source in sorted(candidates, key=lambda v:-v[0]):
            if self.clock()+0.01 >= self.end or size >= (240 if depth else 1200):
                break
            try:
                if not self.add(spec):
                    continue
            except ValueError:
                continue
            if source:
                self.stats[source] += 1
            lo, row, _ = self.rows[-1]
            if self.lp.addRow(float(lo), inf, len(row), list(row), list(map(float, row.values()))) != self.ok:
                raise RuntimeError('Rejected global row')
            size += len(row)
        return size

    def room(self):
        return (self.stats['lp_calls'] < self.calls and self.clock() < self.end
                and self.stats['stopped'] == 'open')

    def optimize(self, p):
        if not self.room():
            return None
        lo = [-inf if p['lower'][j] is None else float(p['lower'][j]) for j in self.columns]
        hi = [inf if p['upper'][j] is None else float(p['upper'][j]) for j in self.columns]
        if self.lp.changeColsBounds(len(self.columns), self.idx, lo, hi) != self.ok:
            return None
        remaining = self.end-self.clock()
        if remaining <= 0 or self.lp.setOptionValue('time_limit', self.lp.getRunTime()+remaining) != self.ok:
            return None
        self.stats['lp_calls'] += 1
        if self.lp.run() == self.error:
            return None
        return self.lp.getModelStatus()

    def keep(self, node, y, ray=False):
        size = sum(len(self.rows[int(i)][1]) for i, _ in y)
        if self.proof_terms + len(y) > 48000 or self.proof_work + size > 350000:
            self.stats['stopped'] = 'proof_limit'
            return
        value = self.price(node.box, y, ray)
        if ray or value > node.bound:
            node.bound = inf if ray else value
            node.witness = dict(ray=y) if ray else dict(price=y)
            self.proof_terms += len(y)
            self.proof_work += size
            self.stats['rays'] += int(ray)

    def offer(self, trial):
        if trial is not None:
            with suppress(*REJECT):
                value = objective(self.original, trial)
                if value < self.best and max(map(len, map(str, trial))) <= 2048:
                    self.improved, self.best = trial, value
                    return True
        return False

    def dive(self, box, x):
        # v48. Try progressively smaller blocks of near-integral values.
        # These restrictions never enter a proof or the shared row pool.
        for _ in range(10):
            choices = sorted((abs(x[j]-round(x[j])),j) for j in self.columns
                             if abs(x[j]-round(x[j])) > 1e-7)
            if not choices or not self.room() or self.best < inf:
                return
            width = min(48, max(1, (len(choices)+1)//2))
            for attempt in dict.fromkeys((width, 1, -1)):
                if not self.room() or self.stats['dives'] >= 14:
                    return
                trial = dict(box, lower=box['lower'].copy(), upper=box['upper'].copy())
                for _,j in choices[:abs(attempt)]:
                    value = round(x[j]) if attempt > 0 else 2*floor(x[j])+1-round(x[j])
                    trial['lower'][j] = trial['upper'][j] = value
                self.stats['dives'] += 1
                if self.optimize(trial) != self.hs.HighsModelStatus.kOptimal:
                    continue
                if self.offer(primal._recover(trial, self.lp, self.end)):
                    self.stats['dive_found'] = True
                    return
                x = self.lp.getSolution().col_value
                if not all(map(isfinite, x)):
                    return
                box = trial
                break
            else:
                return

    def shortcut(self, node, parent, column):
        # v49. A price may become conclusive after a split even before
        # reoptimization. Copy the terms because _pack renumbers them.
        if self.best != inf and 'price' in parent.witness:
            y = parent.witness['price']
            with suppress(*REJECT):
                if self.price(node.box, y) >= self.best:
                    self.keep(node, [term.copy() for term in y])
                    if node.bound >= self.best:
                        self.stats['repriced'] += 1
                        return True
        if self.separation.dense:
            return False
        lo, hi = node.box['lower'], node.box['upper']
        work = 0
        for i,(lb, a, ub) in enumerate(self.rows):
            if column not in a:
                continue
            work += len(a)
            if work > 360:
                break
            for s, rhs in ((1,lb),(-1,ub)):
                if rhs is None:
                    continue
                total = 0
                for j, v in a.items():
                    endpoint = hi[j] if s*v > 0 else lo[j]
                    if endpoint is None:
                        break
                    total += v*endpoint
                else:
                    if s*total < s*rhs:
                        self.keep(node, [[str(i),str(s)]], True)
                        if node.bound == inf:
                            self.stats['conflicts'] += 1
                            return True
        return False

    def evaluate(self, node, probe=False, parent=None, column=None):
        stats, box = self.stats, node.box
        stats['evaluated'] += 1
        node.estimate = -inf
        if self.level >= 49 and parent is not None and self.shortcut(node, parent, column):
            return
        inserted = 0
        for iteration in range(5):
            last = node.bound
            status = self.optimize(box)
            if status == self.hs.HighsModelStatus.kInfeasible:
                if self.clock() < self.end:
                    with suppress(*REJECT):
                        flag, exists, ray = self.lp.getDualRay()
                        if flag == self.ok and exists:
                            self.keep(node, search43._sparse(box, ray), True)
                return
            if status != self.hs.HighsModelStatus.kOptimal:
                return
            sol = self.lp.getSolution()
            node.estimate = self.lp.getObjectiveValue()
            if sol.dual_valid:
                sparse = search43._sparse(box, sol.row_dual)
                with suppress(*REJECT):
                    self.keep(node, sparse)
                if (self.level >= 47 and node.bound < node.estimate-1e-9
                        and (node.bound == -inf or stats['evaluated'] <= 4) and self.room()):
                    from advance import repair47
                    with suppress(*REJECT):
                        fixed = repair47.propose(box, self.lp, sparse, node.bound, self.end)
                        if fixed is not None:
                            self.keep(node, fixed)
                            stats['repaired'] += 1
            if inserted:
                self.separation.feedback(last, node.bound, self.best, inserted)
            if not sol.value_valid or node.bound >= self.best or self.clock() >= self.end:
                return
            x = sol.col_value
            if not all(map(isfinite, x)):
                return
            node.choices = []
            for j in self.columns:
                k = floor(x[j])
                gap = abs(x[j]-round(x[j]))
                if gap > 1e-7 and (box['lower'][j] is None or box['lower'][j] <= k) and (
                        box['upper'][j] is None or k+1 <= box['upper'][j]):
                    node.choices.append((gap,j,k))
            if not node.choices and node.bound < self.best and self.clock()+0.01 < self.end:
                with suppress(*REJECT):
                    exact = dual._basis_prices(box, self.lp.getBasis(), self.end)
                    if exact is not None:
                        self.keep(node, [[str(i),str(y)] for i,y in enumerate(exact) if y])
            if len(node.choices) <= 3:
                with suppress(*REJECT):
                    self.offer(primal._recover(box, self.lp, self.end))
            if not node.choices or probe or not self.room() or node.bound >= self.best:
                return
            inserted = self.separate(x, node, iteration)
            if not inserted:
                if self.level >= 48 and not node.depth and self.best == inf:
                    with suppress(*REJECT):
                        self.dive(box,x)
                return

    def merit(self, choice):
        gap, j, _ = choice
        observations, gain = self.history.get(j, (0, 0.0))
        return gap*(1.0 + gain/(1+observations)), -j

    def split(self, node):
        # v45. Price both sides of a few unreliable candidates. Keep the
        # strongest complete pair. Only the chosen split consumes tree nodes.
        count = 1
        if self.level >= 45 and node.depth <= 5 and self.stats['probes'] < 32:
            count = min(3 if node.depth < 2 else 2, max(1,(self.calls-self.stats['lp_calls'])//2))
        ranked = sorted(node.choices, key=self.merit, reverse=True)[:count]
        pair, best_score = None, None
        for i, (_, j, k) in enumerate(ranked):
            if not self.room():
                break
            children = cuts.children(node.box, j, k)
            a,b = (search43.Node(p, node.depth+1, node.bound) for p in children)
            self.evaluate(a, probe=i>0, parent=node, column=j)
            if not self.room():
                break
            self.evaluate(b, probe=i>0, parent=node, column=j)
            if i:
                self.stats['probes'] += 2
            low, high = sorted((a.bound,b.bound))
            if node.bound != -inf:
                gains = [float(min(1, (v-node.bound)/max(1,abs(node.bound)))) if v != inf else 1.
                         for v in (low, high)]
                n, total = self.history.get(j, (0,0.))
                self.history[j] = n+1, total+8*min(gains)+sum(gains)
            # Exact gains choose the split. Floats only distinguish tied scores.
            score = low, high, min(a.estimate, b.estimate)
            if best_score is None or score > best_score:
                best_score, pair = score, (j,k,a,b)
            if low >= self.best or self.history.get(j, (0,))[0] >= 3:
                break
        return pair

    def run(self):
        stats = self.stats
        root = search43.Node(self.q)
        self.evaluate(root)
        frontier = [root] if root.choices else []
        while frontier and self.room() and stats['nodes']+2 <= self.cap:
            node = min(frontier, key=lambda n:(n.bound,-n.depth))
            frontier.remove(node)
            if node.bound >= self.best:
                break
            pair = self.split(node)
            if not pair:
                break
            node.pair = pair
            stats['nodes'] += 2
            stats['depth'] = max(stats['depth'],node.depth+1)
            for child in pair[2:]:
                if child.bound < self.best and child.choices and child.depth < 24:
                    frontier.append(child)
        if root.value() >= self.best:
            stats['stopped'] = 'complete'
        elif stats['stopped'] == 'open':
            if self.clock() >= self.end:
                stats['stopped'] = 'time'
            elif stats['lp_calls'] >= self.calls:
                stats['stopped'] = 'lp_limit'
            elif stats['nodes']+2 > self.cap:
                stats['stopped'] = 'node_limit'
        stats.update(cut_batches=self.separation.generated, productive=self.separation.gains,
                     dense=self.separation.dense)
        return self.improved, search43._pack(root,self.specs,len(self.original['rows']))


def search(p, point, end, stats, *, level=53, initial=(), calls=255, nodes=255, bare=False, clock=monotonic):
    stats.update(ran=False, nodes=1, evaluated=0, depth=0, lp_calls=0, probes=0, repaired=0,
                 cuts=0, rays=0, dives=0, dive_found=False, repriced=0, conflicts=0,
                 cycles=0, parity=0, stopped='open')
    if not search43.eligible(p) or clock() >= end or not 1 <= nodes <= 255 or calls < 1:
        return None, None
    stats['ran'] = True
    return Tree(p, point, end, stats, level, calls, nodes, initial, bare, clock).run()


def merge(p, previous, point, cert):
    """Keep each exact endpoint separately. A tree may improve only one."""
    from advance import check
    if previous and 'contradiction' in previous:
        return previous
    upper, lower = check.canonical(p, previous) if previous else (None, None)
    proof = previous
    if point is not None:
        value = objective(p, point)
        if (upper is None or value < upper) and (lower is None or lower <= value):
            trial = dict(proof or {'prices': None}, point=list(map(str,point)))
            upper, lower = check.canonical(p, trial)
            proof = trial
    if cert is not None:
        with suppress(*REJECT):
            bound = tree43.verify(p, cert)
            if bound is None and upper is None:
                return dict(contradiction=cert)
            if (bound is not None and (lower is None or bound > lower)
                    and (upper is None or bound <= upper)):
                trial = dict(point=proof['point'] if proof else None, prices=None, cuts=cert)
                check.canonical(p, trial)
                return trial
    return proof


def closed(p, proof):
    from advance import check
    if not proof:
        return False
    if 'contradiction' in proof:
        return check.report(p, proof)['claim'] == 'exact_infeasible'
    cost, bound = check.canonical(p, proof)
    return cost is not None and cost == bound


def portfolio(p, point, end, stats, *, calls=255, initial=(), level=53):
    """v52. Independent global trees share incumbents, never local bounds.

    v53 spends the remainder on a restart only if the first attempt could
    benefit from changing its cut policy. Preserve time for original replay.
    """
    from fractions import Fraction
    stats.update(ran=False, attempts=[], lp_calls=0, nodes=0, depth=0, cuts=0)
    if not search43.eligible(p) or monotonic() >= end or calls < 1:
        return None, None
    proof = dict(point=list(map(str,point)), prices=None) if point is not None else None
    improved = None
    dense = Separation(p, False).dense
    first = calls if level >= 53 and dense and not initial else (calls*2+2)//3
    for bare in (False, True):
        left = calls-stats['lp_calls']
        if monotonic() >= end or not left:
            break
        t = {}
        stats['ran'] = True
        stats['attempts'].append(t)
        try:
            y, cert = search(p, point, end, t, level=level, calls=left if bare else first,
                             initial=() if bare else initial, bare=bare)
            proof = merge(p, proof, y, cert)
            if y is not None and proof and proof.get('point') == list(map(str,y)):
                point = improved = list(map(Fraction,proof['point']))
        except REJECT:
            t['stopped'] = 'rejected'
        for key in ('lp_calls','nodes','cuts'):
            stats[key] += t[key]
        stats['depth'] = max(stats['depth'],t['depth'])
        if closed(p, proof) or (level >= 53 and not t['cuts']):
            break
    stats['stopped'] = 'complete' if closed(p, proof) else 'open'
    return improved, (proof or {}).get('cuts') or (proof or {}).get('contradiction')
