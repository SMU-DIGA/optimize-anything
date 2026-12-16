"""Exhaustive v40 conditional support experiment on single integer equalities.

    python3 -S -m tools.benchmarks.row_strength40 --check

A trial fixing leaves some bounded integer displacements and a residual demand.
Their unit increments are independent binary choices on this row only. The
oracle enumerates their assignments before any equal weights are merged. No
search, benchmark reference objectives or numerical libraries are involved.
"""
import argparse
from collections import Counter
from hashlib import sha256
from inspect import getsource
from itertools import combinations_with_replacement, compress, product
import json
from math import gcd
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
if not __package__:
    sys.path.insert(0, str(ROOT))
from tools.rsi.advance.support40 import possible

OUTPUT = ROOT / 'docs/rsi-v40/strength.json'
LEVELS = ('interval', 'gcd', 'full')
MAX_TERMS, MAX_WEIGHT, SCALE = 6, 9, 10_007


def reachable(weights):
    """Enumerate individual choices, including distinct slots of equal weight."""
    return {sum(compress(weights, bits)) for bits in product((0, 1), repeat=len(weights))}


def measure():
    stats = {level: dict(rejected=0, false_deletions=0, missed_deletions=0,
                         complement_mismatches=0, scale_mismatches=0) for level in LEVELS}
    rows = assignments = queries = feasible = ordinary = 0
    for n in range(MAX_TERMS + 1):
        for weights in combinations_with_replacement(range(1, MAX_WEIGHT + 1), n):
            truth = reachable(weights)
            counts = dict(Counter(weights))
            scaled = {w * SCALE: u for w, u in counts.items()}
            capacity, step = sum(weights), gcd(*weights)
            demands = range(-1, capacity + 2)
            rows += 1
            assignments += 2 ** n
            queries += len(demands)
            feasible += len(truth)
            # Add whole-row divisibility to the interval test. The production
            # 'gcd' level also folds the demand and drops terms that cannot fit.
            ordinary += sum(not 0 <= d <= capacity or bool(step and d % step) for d in demands)
            for level, record in stats.items():
                keep = [possible(counts, d, level) for d in demands]
                record['rejected'] += keep.count(False)
                record['complement_mismatches'] += sum(a != b for a, b in zip(keep, reversed(keep)))
                for d, allowed in zip(demands, keep):
                    if allowed and d not in truth:
                        record['missed_deletions'] += 1
                    if not allowed and d in truth:
                        record['false_deletions'] += 1
                    if possible(scaled, d * SCALE, level) != allowed:
                        record['scale_mismatches'] += 1
    impossible = queries - feasible
    for level, record in stats.items():
        if (record['false_deletions'] or record['complement_mismatches']
                or record['scale_mismatches'] or
                record['rejected'] + record['missed_deletions'] != impossible):
            raise ValueError(f'Unsafe or inconsistent support filter at {level}')
    if stats['full']['missed_deletions']:
        raise ValueError('Unexpected support gap on these small rows')
    return dict(version='v40',
                scope='Residual demand in one bounded integer equality. No global feasibility claim.',
                protocol=dict(max_binary_slots=MAX_TERMS, min_weight=1, max_weight=MAX_WEIGHT,
                              population='Every multiset, including the empty multiset.',
                              demands='Every integer from -1 to sum(weights)+1 inclusive.',
                              scale=SCALE, oracle='All binary assignments to unmerged slots.',
                              gcd='Mirrored target, eligible weights only, single-weight capacity test.',
                              full='Bounded bitset after the gcd stage. No resource limit binds here.'),
                possible_sha256=sha256(getsource(possible).encode()).hexdigest(),
                rows=rows, assignments=assignments, queries=queries,
                reachable=feasible, impossible=impossible, levels=stats,
                conventional_gcd=dict(rejected=ordinary, missed_deletions=impossible - ordinary,
                                      rule='Interval and divisibility by the gcd of all weights.'))


def encode(data):
    return (json.dumps(data, indent=2, sort_keys=True) + '\n').encode()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument('--write', action='store_true')
    modes.add_argument('--check', action='store_true')
    args = parser.parse_args()
    data = measure()
    if args.write:
        OUTPUT.parent.mkdir(parents=True, exist_ok=True)
        OUTPUT.write_bytes(encode(data))
    elif OUTPUT.read_bytes() != encode(data):
        raise SystemExit('Stale v40 strength.json. Review the domain and filters before --write.')
    print(f"Checked {data['queries']} residual demands across {data['rows']} single rows.")


if __name__ == '__main__':
    main()
