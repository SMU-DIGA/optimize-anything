#!/usr/bin/env python3
"""Second implementation of the v54 packing proof for the archived test set.

    python3 -S -m tools.benchmarks.external54 --download
    python3 -S tests/proofs/core54_archive.py --run

The archive audit reads only the benchmark's canonical dense MPS layout.
It deliberately does not call the solver, the MPS parser or the proof checker.
"""
import argparse
from bisect import bisect_right
from collections import Counter
from fractions import Fraction
import gzip
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.benchmarks import external54

D = 1_000_000


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read_panel_mps(raw):
    """Parse the pinned panel's specific MPS dialect and require every token."""
    lines = iter(s.split() for s in raw.decode('ascii').splitlines())

    def expect(*tokens):
        require(next(lines) == list(tokens), 'Unexpected MPS record')

    def integer(*tokens):
        *head, value = next(lines)
        require(head == list(tokens) and str(int(value)) == value, 'Unexpected coefficient')
        return int(value)

    expect('NAME', 'INPUT')
    expect('ROWS')
    expect('N', 'COST')
    rows = []
    for fields in lines:
        if fields == ['COLUMNS']:
            break
        name = 'R' + str(len(rows))
        require(fields == ['L', name], 'Bad resource row')
        rows.append(name)
    require(len(rows) in (5,10), 'Unexpected number of capacities')
    expect('M0', "'MARKER'", "'INTORG'")
    columns = []
    for j in range(100):
        name = f'X{j}'
        columns.append((-integer(name, 'COST'), *(integer(name, row) for row in rows)))
    expect('M1', "'MARKER'", "'INTEND'")
    expect('RHS')
    capacities = tuple(integer('RHS1', row) for row in rows)
    expect('BOUNDS')
    for j in range(100):
        expect('UP', 'LIMIT', f'X{j}', '1')
    expect('ENDATA')
    require(next(lines, None) is None and min(capacities) > 0 and
            all(min(col) > 0 for col in columns), 'Not a dense integer packing')
    return columns, capacities


def totals(cols, chosen):
    return tuple(sum(a for a,bit in zip(row,chosen,strict=True) if bit) for row in zip(*cols))


def allowed(values):
    """Bit i denotes assignment i in lexicographic binary order for every row."""
    groups = {}
    for index, value in enumerate(values):
        groups[value] = groups.get(value, 0) | (1 << index)
    keys = sorted(groups)
    prefix = [0]
    for value in keys:
        prefix.append(prefix[-1] | groups[value])
    return lambda maximum: prefix[bisect_right(keys, maximum)]


def tail_states(penalties, deltas, initial, budget):
    """Extend the frontier by one item at a time, largest penalty first.

    Each existing state supplies the unchanged decision and, if affordable,
    exactly one new state with this item flipped. Columns are never revisited.
    """
    frontier = [(budget, initial)]
    for cost, delta in reversed(list(zip(penalties,deltas,strict=True))):
        if cost > budget:
            continue
        for pos in range(len(frontier)):
            left, bound = frontier[pos]
            if cost <= left:
                frontier.append((left-cost, tuple(a+b for a,b in zip(bound,delta,strict=True))))
                require(len(frontier) <= 180_000, 'Visit limit exceeded')
    return frontier


class ProfitableCompletion(Exception):
    """A concrete surviving bit contradicts target exclusion."""


class Audit:
    def __init__(self, cols, capacity, cert, point):
        require(set(cert) == {'kind','width','target','weights'} and
                cert['kind'] == 'binary_core' and cert['width'] == '13', 'Unexpected proof')
        prices = list(map(int,cert['weights']))
        require(list(map(str,prices)) == cert['weights'] and len(prices)==len(capacity) and
                all(0 <= y <= 10**15 for y in prices), 'Bad multiplier')
        require(len(point) == len(cols) and all(b in ('0','1') for b in point), 'Bad point')
        selected = list(map(int,point))
        self.profit, *loads = totals(cols, selected)
        require(all(v <= cap for v,cap in zip(loads,capacity,strict=True)), 'Infeasible plan')

        # Each column is represented by (profit, row 0, ..., row m-1).
        # The resources and profits use opposite signs in the residual tests.
        r = [D*c - sum(a*y for a,y in zip(w,prices,strict=True)) for c,*w in cols]
        self.ceiling = sum(y*b for y,b in zip(prices,capacity,strict=True))+sum(x for x in r if x>0)
        order = sorted(range(len(cols)), key=lambda j: abs(r[j]))
        core, tail = order[:13], order[13:]
        self.penalties = [abs(r[j]) for j in tail]
        # A removal reduces available profit but increases free capacity.
        self.deltas = [tuple((-a if i == 0 else a) * (1 if r[j]>0 else -1)
                             for i,a in enumerate(cols[j])) for j in tail]
        outside = [cols[j] for j in tail]
        self.initial = totals(outside, [r[j]>0 for j in tail])
        self.plan_tail = totals(outside, [selected[j] for j in tail])
        self.capacity = capacity
        self.plan_loss = sum(abs(r[j]) for j in tail if (r[j]>0) != bool(selected[j]))
        self.plan_index = int(''.join(point[j] for j in core), 2)
        core_cols = [cols[j] for j in core]
        outcomes = [totals(core_cols,x) for x in product((0,1), repeat=len(core))]
        profit, *weights = zip(*outcomes)
        self.masks = [allowed([-v for v in profit]), *map(allowed,weights)]

    def residual(self, target, chosen):
        return (chosen[0]-target, *(b-a for b,a in zip(self.capacity,chosen[1:],strict=True)))

    def bits(self, limits):
        mask = self.masks[0](limits[0])
        for i in range(1, len(limits)):
            if not mask:
                break
            mask &= self.masks[i](limits[i])
        return mask

    def exclude(self, target):
        budget = self.ceiling-D*target
        # Try the submitted plan's tail first. A forged target equal to
        # its profit must leave at least that plan's core bit set.
        if self.plan_loss <= budget:
            mask = self.bits(self.residual(target,self.plan_tail))
            if mask & (1 << self.plan_index):
                raise ProfitableCompletion(self.plan_index)
        if budget < 0:
            return 0
        states = tail_states(self.penalties, self.deltas, self.residual(target,self.initial), budget)
        for _,limits in states:
            if self.bits(limits):
                raise ProfitableCompletion('Nonempty core intersection')
        return len(states)


def run(cache):
    inputs = external54.inputs(cache)
    blob = (external54.PUBLIC/external54.JOURNAL).read_bytes()
    require(sha256(blob).hexdigest() == external54.ARCHIVE, 'Changed archive')
    seen, counts = set(), Counter()
    for line in gzip.decompress(blob).splitlines()[1:]:
        t = json.loads(line)
        if t['engine'] != 'v54':
            continue
        key = t['name'], t['repeat']
        require(key not in seen, 'Repeated trial')
        seen.add(key)
        raw = inputs[t['name']]
        bundle = t['proof']
        require(bundle['format'] == 'oa-mps-1' and
                sha256(raw).hexdigest() == bundle['sha256'] == t['sha256'], 'Wrong model')
        proof = bundle['evidence']
        require(set(proof)=={'point','prices','cuts'} and proof['prices'] is None, 'Extra proof')
        checker = Audit(*read_panel_mps(raw), proof['cuts'], proof['point'])
        target = int(proof['cuts']['target'])
        require(str(target) == proof['cuts']['target'] and target >= 1, 'Invalid target')
        visits = checker.exclude(target)
        result = t['result']
        optimal = target-1 == checker.profit
        require(Fraction(result['objective']) == -checker.profit and
                Fraction(result['bound']) == 1-target and checker.profit < target and
                result['status'] == ('exact_integer_optimal' if optimal else 'certified_global_gap'),
                'Endpoint mismatch')
        counts.update(proofs=1, optimal=int(optimal), tails=visits)
        try:
            checker.exclude(checker.profit)
        except ProfitableCompletion as exc:
            require(exc.args == (checker.plan_index,), 'Expected the actual submitted plan')
            counts.update(tampered=1)
        else:
            raise ValueError('Missed false exclusion at the submitted profit')
        print(*key, 'tail assignments', visits, flush=True)
    require(seen == set(product(inputs, (0,1))) and counts['proofs'] == 24, 'Incomplete panel')
    print(f"PASS: {counts['proofs']} proofs, {counts['optimal']} optimal, {counts['tails']:,} tails, "
          f"{counts['tampered']} false exclusions rejected with explicit witnesses")


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run', action='store_true', required=True)
    parser.add_argument('--cache', type=Path, default=external54.CACHE)
    run(parser.parse_args().cache)
