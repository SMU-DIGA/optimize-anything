"""Three replays of priced trees agree: the Python reference, `tree-checker` in Rust and the program proved in Lean.

    python3 -S tests/proofs/priced_tree_smoke.py

Random small programs with integer and continuous columns, open sides, forms and lemmas get certificates from
a simple search written here. Most of them are then altered: bytes, targets, scales and the order of lemmas.
All programs must give the same verdict on every certificate, and no accepted claim may exceed the
cost of a feasible point. Some certificates count in tiny parts, so scales, targets and prices need more than 64 bits.
"""
from itertools import product
from pathlib import Path
import os
import random
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.tracks.check import tree  # noqa: E402

CASES = 3000
PARTS = (1, 1, 3**12, 10**19, 7**35)
os.environ.pop('OA_TREE_CHECKER', None)


def natural(v):
    out = bytearray()
    while v > 127:
        out.append(v & 127 | 128)
        v >>= 7
    return bytes([*out, v])


def integer(v):
    return natural(2*v if v >= 0 else -2*v - 1)


def program(rng):
    """Data as in `tree.problem`. Every box is finite for enumeration, but some rows are one-sided."""
    n, m, forms = rng.randint(1, 4), rng.randint(1, 3), rng.randint(0, 2)
    integral = [rng.random() < .8 for _ in range(n)]
    box = []
    for _ in range(n):
        low = rng.randint(-2, 1)
        box.append((low, low + rng.choice((0, 1, 1, 1, 2, 3))))
    entries = [[(i, a) for i in range(m + forms) if (a := rng.randint(-4, 6))] for _ in range(n)]
    point = [rng.randint(*b) for b in box]
    sides = []
    for i in range(m):
        at = sum(a*v for e, v in zip(entries, point) for k, a in e if k == i)
        low, high = at - rng.randint(0, 3), at + rng.randint(0, 3)
        sides.append(rng.choice(((low, high), (low, None), (None, high), (at, at))))
    cost = [rng.randint(-9, 9) for _ in range(n)]
    return (cost, sides + [(None, None)]*forms, entries, box, integral), m


def points(data):
    """Feasible points with integer values. Continuous columns have more, so only a side of the truth is here."""
    cost, sides, entries, box, _ = data
    for x in product(*(range(a, b + 1) for a, b in box)):
        for i, (low, high) in enumerate(sides):
            v = sum(a*w for e, w in zip(entries, x) for k, a in e if k == i)
            if low is not None and v < low or high is not None and v > high:
                break
        else:
            yield x


class Search:
    """Writes a tree with prices from a random ascent. Gives up below a certain depth."""

    def __init__(self, rng, data, rows, scale, target, by=1):
        # All prices are written `by` times as large. With scale and target alike, the tree stays the same.
        self.by = by
        self.rng, self.data, self.rows, self.scale, self.target = rng, data, rows, scale, target
        self.out = bytearray()

    def bound(self, free, sides, paid, y):
        cost, _, entries, _, _ = self.data
        value = self.scale*paid
        for p, (low, high) in zip(y, sides):
            if p:
                value += p*(low if p > 0 else high)
        reduced = []
        for j, low, high in free:
            r = self.scale*cost[j] - sum(y[i]*a for i, a in entries[j])
            value += r*(low if r > 0 else high)
            reduced.append(r)
        return value, reduced

    def node(self, free, sides, paid, y, depth):
        rng = self.rng
        for _ in range(rng.choice((0, 1, 1, 2))):
            best, new = self.bound(free, sides, paid, [0]*len(y))[0], [0]*len(y)
            for _ in range(60):
                i = rng.randrange(len(y))
                step = rng.choice((-1, 1))*rng.choice((1, 1, 2, self.scale))
                trial = new[:i] + [new[i] + step] + new[i + 1:]
                if trial[i] and sides[i][0 if trial[i] > 0 else 1] is None:
                    continue
                value, _ = self.bound(free, sides, paid, trial)
                if value >= best:
                    best, new = value, trial
            change = [a - b for a, b in zip(new, y)]
            if rng.random() < .5:
                self.out += b'\x00' + b''.join(integer(d*self.by) for d in change)
            else:
                places = [i for i, d in enumerate(change) if d]
                self.out += b'\x01' + natural(len(places))
                for last, i in zip([-1, *places], places):
                    self.out += natural(i - last - 1) + integer(change[i]*self.by)
            y = new
            gap = self.target - best
            if gap <= 0:
                return
            _, reduced = self.bound(free, sides, paid, y)
            kept, settled = [], []
            for (j, low, high), r in zip(free, reduced):
                if self.data[4][j] and r:
                    room = (gap - 1)//abs(r)
                    low, high = (low, min(high, low + room)) if r > 0 else (max(low, high - room), high)
                (settled if low == high else kept).append((j, low, high))
            free, (sides, paid) = kept, tree.settle(self.data[0], self.data[2], sides, paid, [(j, a) for j, a, _ in settled])
        if depth == 0:
            raise ValueError('too deep')
        forms = [f for f in range(self.rows, len(sides)) if tree.integral(self.data, f)]
        if forms and rng.random() < .3:
            f, k = rng.choice(forms), rng.randint(-4, 6)
            self.out += natural(2) + natural(f - self.rows) + integer(k)
            low, high = sides[f]
            for side in ((low, k if high is None else min(k, high)), (k + 1 if low is None else max(k + 1, low), high)):
                self.node(free, sides[:f] + [side] + sides[f + 1:], paid, y, depth - 1)
            return
        places = [p for p, (j, _, _) in enumerate(free) if self.data[4][j]]
        if not places:
            raise ValueError('nothing to split')
        p, upper = rng.choice(places), rng.randrange(2)
        j, low, high = free[p]
        if low == high:
            raise ValueError('nothing to split')
        k = rng.randint(low, high - 1)
        self.out += natural(3 + 2*p + upper) + (natural(k - low) if high - low > 1 else b'')
        for a, b in ((k + 1, high), (low, k)) if upper else ((low, k), (k + 1, high)):
            if a == b:
                below = tree.settle(self.data[0], self.data[2], sides, paid, [(j, a)])
                self.node(free[:p] + free[p + 1:], *below, y, depth - 1)
            else:
                self.node([*free[:p], (j, a, b), *free[p + 1:]], sides, paid, y, depth - 1)

    def proof(self, tries=6):
        for _ in range(tries):
            self.out = bytearray()
            try:
                self.node([(j, *b) for j, b in enumerate(self.data[3])], self.data[1], 0, [0]*len(self.data[1]), 7)
                return bytes(self.out)
            except ValueError:
                pass
        return None


def certificate(rng, data, rows):
    """Lemmas, scale, target and proof, or None if the search gives up."""
    lemmas, known = [], data
    found = list(points(data))
    for f in range(len(data[1]) - rows):
        if rng.random() < .7:
            least = min(sum(a*x[j] for j, e in enumerate(data[2]) for i, a in e if i == rows + f) for x in found)
            scale = rng.choice((1, 1, 3))
            row = [sum(a for i, a in e if i == rows + f) for e in data[2]]
            target = scale*least - rng.choice((0, 0, 1, scale))
            by = rng.choice(PARTS)
            proof = Search(rng, (row, *known[1:]), rows, scale, target, by).proof(2)
            if proof is not None:
                lemma = (f, scale*by, target*by, proof)
                try:
                    known = tree.learn(known, rows, lemma)
                except ValueError:
                    continue
                lemmas.append(lemma)
    least = min(sum(c*v for c, v in zip(data[0], x)) for x in found)
    scale = rng.choice((1, 2, 5))
    target = scale*least - rng.choice((0, 0, 1, scale))
    by = rng.choice(PARTS)
    proof = Search(rng, known, rows, scale, target, by).proof()
    return None if proof is None else (lemmas, scale*by, target*by, proof)


def altered(rng, lemmas, scale, target, proof):
    kind = rng.randrange(7)

    def broken(p):
        p = bytearray(p)
        for _ in range(rng.randint(1, 2)):
            at = rng.randrange(len(p) + 1)
            action = rng.randrange(3)
            if action == 0 and at < len(p):
                p[at] = rng.choice((p[at] ^ 1, p[at] ^ 2, rng.randrange(256)))
            elif action == 1:
                p.insert(at, rng.randrange(8))
            elif at < len(p):
                del p[at]
        return bytes(p)
    if kind == 0:
        target += rng.choice((1, scale))
    elif kind == 1 and lemmas:
        lemmas = lemmas[::-1] if rng.random() < .5 else lemmas[1:]
    elif kind == 2 and lemmas:
        f, s, t, p = lemmas[0]
        lemmas = [(f, *rng.choice(((s, t + 1), (s + 1, t), (0, t), (-s, t))), p), *lemmas[1:]]
    elif kind == 3 and lemmas:
        lemmas = [(*lemmas[0][:3], broken(lemmas[0][3])), *lemmas[1:]]
    elif kind == 4:
        scale = rng.choice((0, -scale, scale + 1))
    else:
        proof = broken(proof)
    return lemmas, scale, target, proof


def reference(data, rows, lemmas, scale, target, proof):
    try:
        if scale <= 0:
            return False
        for lemma in lemmas:
            data = tree.learn(data, rows, lemma)
        tree.replay(data, rows, scale, target, proof)
        return True
    except (ValueError, IndexError):
        return False


def main():
    lake, cargo = shutil.which('lake'), shutil.which('cargo')
    subprocess.run([lake, 'build', 'priced-tree'], cwd=ROOT/'proofs', check=True, stdout=subprocess.DEVNULL)
    subprocess.run([cargo, 'build', '--release', '--locked', '--quiet'], cwd=ROOT/'tree-checker', check=True)
    programs = [ROOT/'proofs/.lake/build/bin/priced-tree', ROOT/'tree-checker/target/release/tree-checker']
    rng = random.Random(3)
    count = {True: 0, False: 0}
    kinds = dict(lemmas=0, plain=0)
    with tempfile.TemporaryDirectory() as folder:
        model, steps = Path(folder)/'model', Path(folder)/'proof'
        while count[True] + count[False] < CASES:
            data, rows = program(rng)
            made = certificate(rng, data, rows)
            if made is None:
                continue
            best = min(sum(c*v for c, v in zip(data[0], x)) for x in points(data))
            for k in range(3):
                lemmas, scale, target, proof = made if k == 0 else altered(rng, *made)
                verdict = reference(data, rows, lemmas, scale, target, proof)
                if k == 0 and not verdict:
                    raise SystemExit('The reference refuses an unaltered certificate')
                if verdict and target > scale*best:
                    raise SystemExit(f'A claim above the cost of a feasible point: {data} {made}')
                model.write_text(tree.written(data, rows, scale, target, lemmas))
                steps.write_bytes(b''.join([*(p for *_, p in lemmas), proof]))
                for p in programs:
                    done = subprocess.run([p, model, steps], capture_output=True, text=True)
                    if done.returncode not in (0, 1) or (done.returncode == 0) != verdict:
                        raise SystemExit(f'{p.name} says {done.returncode} {done.stderr}, the reference {verdict}: '
                                         f'{data} {rows} {lemmas} {scale} {target} {proof.hex()}')
                count[verdict] += 1
                kinds['lemmas' if lemmas else 'plain'] += verdict
    if min(count.values()) < CASES//10 or min(kinds.values()) < CASES//10:
        raise SystemExit(f'The cases are one-sided: {count} {kinds}')
    print(f'Priced trees: {count[True]} accepted and {count[False]} refused alike by Python, Rust and Lean, {kinds["lemmas"]} accepted with lemmas.')


if __name__ == '__main__':
    main()
