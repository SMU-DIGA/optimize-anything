"""Checker of project schedules and of destructive bounds, and small native runs."""
import copy
from itertools import permutations
import json
import os
from pathlib import Path
import random
import subprocess
import tempfile
import unittest

from tools.tracks.check.rcpsp import Proof, Refuted, check, read

ROOT = Path(__file__).resolve().parents[2]
BINARY = Path(os.environ.get('OA_TRACKS', ROOT/'target/release/oa-tracks'))


def project(duration, demand, capacity, after):
    """PSPLIB text. Job 1 and the last job are the dummies. `after` counts from zero."""
    n, k = len(duration), len(capacity)
    lines = ['*'*72, 'file with basedata            : x', 'initial value random generator: 1', '*'*72,
             'projects                      :  1', f'jobs (incl. supersource/sink ):  {n}',
             f'horizon                       :  {sum(duration)}', 'RESOURCES', f'  - renewable                 :  {k}   R',
             '  - nonrenewable              :  0   N', '  - doubly constrained        :  0   D', '*'*72,
             'PRECEDENCE RELATIONS:', 'jobnr.    #modes  #successors   successors']
    lines += [' '.join(map(str, [j + 1, 1, len(s), *(i + 1 for i in s)])) for j, s in enumerate(after)]
    lines += ['*'*72, 'REQUESTS/DURATIONS:', 'jobnr. mode duration  R 1', '-'*72]
    lines += [' '.join(map(str, [j + 1, 1, duration[j], *(q[j] for q in demand)])) for j in range(n)]
    lines += ['*'*72, 'RESOURCEAVAILABILITIES:', '  R 1', ' '.join(map(str, capacity)), '*'*72, '']
    return '\n'.join(lines).encode()


# Three jobs of which no two fit together, and one that fits beside any of them.
SMALL = project([0, 2, 3, 4, 5, 0], [[0, 3, 3, 3, 2, 0]], [5], [[1, 2, 3, 4], [5], [5], [5], [5], []])
CLIQUE = {'horizon': 8, 'rows': [{'clique': [1, 2, 3]}], 'proof': [0, [1, 0, 8]]}


def brute(duration, demand, capacity, after):
    n, best = len(duration), sum(duration)
    for order in permutations(range(1, n - 1)):
        place = {0: 0, n - 1: n} | {j: i + 1 for i, j in enumerate(order)}
        if any(place[i] > place[j] for i in range(n) for j in after[i]):
            continue
        start = {}
        for j in (0, *order, n - 1):
            t = max((start[i] + duration[i] for i in start if j in after[i]), default=0)
            while any(sum(q[i] for i in start if start[i] <= u < start[i] + duration[i]) + q[j] > c
                      for u in range(t, t + duration[j]) for q, c in zip(demand, capacity)):
                t += 1
            start[j] = t
        best = min(best, start[n - 1])
    return best


def sample(rng, n=7):
    k = rng.randint(1, 2)
    capacity = [rng.randint(3, 6) for _ in range(k)]
    duration = [0, *(rng.randint(0, 5) for _ in range(n - 2)), 0]
    demand = [[0, *(rng.randint(0, c) for _ in range(n - 2)), 0] for c in capacity]
    after = [[j for j in range(i + 1, n - 1) if rng.random() < .2] + [n - 1] for i in range(n - 1)] + [[]]
    after[0] = list(range(1, n))
    return duration, demand, capacity, after


class Checker(unittest.TestCase):
    def test_hand_made_optimum(self):
        start = [0, 0, 2, 5, 0, 9]
        out = check(SMALL, dict(solution=start, bound=9.0, evidence=CLIQUE))
        self.assertEqual((out['objective'], out['bound'], out['bound_kind']), (9, 9, 'destructive'))
        self.assertIsNone(check(SMALL, dict(solution=start, bound=None))['bound'])
        self.assertIsNone(check(SMALL, dict(solution=start, bound=9, evidence=None))['bound'])

    def test_wrong_schedules(self):
        for start in ([0, 0, 1, 5, 0, 9], [0, 0, 2, 5, 0, 8], [0, 0, 2, 5, 0], [0, 0, 2, 5, 0, 9.0],
                      [0, -1, 2, 5, 0, 9], [0, 0, 2, 5, True, 9], 'x', {}):
            with self.assertRaises(ValueError, msg=str(start)):
                check(SMALL, dict(solution=start))

    def test_wrong_evidence(self):
        wrong = []
        for path, value in ((('horizon',), 9), (('horizon',), 7), (('proof',), []), (('proof',), [0]),
                            (('proof', 1), [1, 0, 7]), (('proof', 1), [2, 0, 8]), (('proof', 1), [1, 3, 3]),
                            (('proof', 1), [1, 0, 9]), (('rows', 0), {'clique': [1, 2, 4]}),
                            (('rows', 0), {'clique': [1, 1, 2]}), (('rows', 0), {'resource': 0, 'weights': [1]*5}),
                            (('rows', 0), {'resource': 1, 'weights': [1]*6}),
                            (('proof', 1), {'job': 1, 'below': 9, 'proof': []}),
                            (('proof', 1), {'pair': [1, 4], 'proof': [[0, 0, 8]]})):
            bad = copy.deepcopy(CLIQUE)
            at = bad
            for key in path[:-1]:
                at = at[key]
            at[path[-1]] = value
            wrong.append(bad)
        for bad in (*wrong, {}, [], 'x'):
            with self.assertRaises(ValueError, msg=str(bad)):
                check(SMALL, dict(bound=9, evidence=bad))
        for bound in (10, 9.5):
            with self.assertRaises(ValueError):
                check(SMALL, dict(bound=bound, evidence=CLIQUE | {'horizon': 9}))

    def test_weights_get_the_capacity_of_the_best_subset(self):
        proof = Proof(read(SMALL), 8, [{'resource': 0, 'weights': [0, 1, 1, 1, 0, 0]}])
        self.assertEqual(proof.rows[1][1], 1)

    def test_random_proofs_never_pass_the_optimum(self):
        """Rules applied to the optimal length must leave every optimal schedule in its windows."""
        rng = random.Random(3)
        for _ in range(60):
            data = sample(rng)
            optimum = brute(*data)
            model = read(project(*data))
            rows = [{'resource': 0, 'weights': [rng.randint(0, 3) for _ in data[0]]}]
            proof = Proof(model, optimum, rows)
            early, late = proof.windows()
            try:
                proof.fix(early, late, [])
                for _ in range(300):
                    a, b = sorted(rng.sample(range(optimum + 1), 2))
                    proof.energy([rng.randrange(len(proof.rows)), a, b], early, late)
                    proof.fix(early, late, [])
            except Refuted:
                self.fail('Refuted a possible length')


@unittest.skipUnless(BINARY.exists(), 'needs the oa-tracks binary')
class Native(unittest.TestCase):
    def solve(self, raw, *options):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'x.sm'
            path.write_bytes(raw)
            return subprocess.run([BINARY, 'rcpsp', path, *options], capture_output=True, timeout=20)

    def test_agrees_with_brute_force(self):
        rng = random.Random(8)
        closed = 0
        for k in range(18):
            data = sample(rng)
            raw = project(*data)
            done = self.solve(raw, '--time', '0.3', '--method', ('hga', 'lns', 'fbi')[k % 3])
            out = check(raw, json.loads(done.stdout))
            optimum = brute(*data)
            self.assertEqual(out['objective'], optimum)
            self.assertLessEqual(out['bound'], optimum)
            closed += out['bound'] == optimum
        self.assertGreaterEqual(closed, 16)

    def test_bad_inputs_fail_with_a_message(self):
        data = [0, 2, 0], [[0, 3, 0]], [2], [[1], [2], []]
        for raw in (b'', b'\xff\x00', project(*data), SMALL.replace(b'  - nonrenewable              :  0', b'  - nonrenewable              :  1'),
                    SMALL[:400]):
            done = self.solve(raw)
            self.assertEqual(done.returncode, 2)
            self.assertTrue(done.stderr.strip())
            self.assertNotIn(b'panicked', done.stderr)


if __name__ == '__main__':
    unittest.main()
