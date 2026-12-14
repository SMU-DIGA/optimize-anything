"""Fixed protocol for v5. No solver calls, tuning or reference values in model files."""
from hashlib import sha256
import json
from pathlib import Path

from registry import require
from validation_scale import encode, make

PUBLIC = Path(__file__).resolve().parents[2] / 'docs/rsi-v5'
SIZES = (8, 16, 32, 48, 64)
FAMILIES = ('independent', 'correlated', 'subset')
SEEDS = range(1601, 1613)
SOLVE_MS = 500
CHECK_MS = 1000
MIN_GAIN = 6
ENGINES = ('v4', 'v5')


def sample(family, n, seed):
    # Independent streams, exact reproducibility across Python random implementations.
    def number(label, i, limit):
        raw = f'oa-v5-1/{family}/{n}/{seed}/{label}/{i}'.encode()
        return int.from_bytes(sha256(raw).digest()[:8], 'big') % limit

    weights = [3+number('w', i, 98) for i in range(n)]
    if family == 'independent':
        profits = [1+number('p', i, 150) for i in range(n)]
    elif family == 'correlated':
        profits = [w+10 for w in weights]
    else:
        require(family == 'subset', 'Unknown family')
        profits = weights[:]
    # Each family and dimension has four replicates of each fill ratio.
    cap = sum(weights)*(3, 5, 7)[(seed-SEEDS.start) % 3]//10
    return dict(name='packing', sense='max', variables=[
        dict(name=f'x{i}', kind='binary', lower='0', upper='1') for i in range(n)],
        objective=list(map(str, profits)), constraints=[
            dict(name='capacity', coefficients=list(map(str, weights)), relation='le', rhs=str(cap))])


def oracle(model):
    """Independent reference. Bit k records whether that total profit is reachable.

    For each exact weight, shift the previous layer by this item's profit.
    Descending weights ensure a binary item can only be used once.
    """
    row, = model['constraints']
    cap = int(row['rhs'])
    reach = [1] + [0]*cap
    for w, p in zip(map(int, row['coefficients']), map(int, model['objective']), strict=True):
        for j in range(cap, w-1, -1):
            reach[j] |= reach[j-w] << p
    return max(reach).bit_length()-1


def models():
    def signature(m):
        row, = m['constraints']
        # Ignore labels and permutations when testing uniqueness.
        return row['rhs'], tuple(sorted(zip(row['coefficients'], m['objective'])))

    old = {('regression', n, seed): make('binary', n, seed)[0]
           for n in (4, 8, 16, 32, 64) for seed in range(701, 713)}
    fresh = {(f, n, s): sample(f, n, s) for f in FAMILIES for n in SIZES for s in SEEDS}
    require(len(set(map(signature, [*old.values(), *fresh.values()]))) == 240, 'Duplicate model')
    return {**old, **fresh}


def design(panel):
    for block in (1, 2):
        keys = sorted(panel, key=lambda k: sha256(encode([block, *k])).digest())
        for key in keys:
            for rep in (1, 2):
                order = ENGINES if (block+rep+key[-1]) % 2 == 0 else ENGINES[::-1]
                for pos, engine in enumerate(order, 1):
                    yield block, key, rep, pos, engine


def protocol():
    panel = models()
    return dict(
        design='v5-1', regression=60, fresh=180, families=FAMILIES, sizes=SIZES,
        fresh_seeds=list(SEEDS), fresh_capacity_percent=[30, 50, 70],
        solve_ms=SOLVE_MS, check_ms=CHECK_MS, nodes=512, simplex_pivots=20000,
        builds=2, repetitions_per_build=2, warmup='One 8-variable regression per engine and build',
        primary='Number of fresh 64-variable models with checker-accepted integer optima on all four runs',
        min_net_primary_gain=MIN_GAIN,
        safeguards='No lost stable proofs or lower worst checked objective on either set. '
                   'No invalid evidence. All 45 prior control outcomes must be preserved or improved.',
        timing='Raw solve and external verification separately. Unproved solves cost twice the solve cap for PAR-2.',
        order_sha256=sha256(encode(list(design(panel)))).hexdigest(),
        inputs_sha256=sha256(encode([[*k, v] for k, v in panel.items()])).hexdigest())


def frozen():
    expected = json.loads((PUBLIC/'protocol.json').read_text())
    require(encode(expected) == encode(protocol()), 'Changed v5 panel or acceptance protocol')
    return expected


if __name__ == '__main__':
    print(json.dumps(protocol(), indent=2))
