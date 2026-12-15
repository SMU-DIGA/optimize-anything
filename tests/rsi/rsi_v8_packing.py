"""Small exhaustive oracles for the integer search and independent strict-cutoff replay."""
from fractions import Fraction as F
from itertools import product
from pathlib import Path
from random import Random
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'tools/rsi'))
from v8.search import search
from v8.verify import WorkLimit, verify
from v8.worker import refine


def model(profit, limits, rows):
    size = len(profit)
    return dict(names=[str(j) for j in range(size)], integer=[True]*size, upper=limits,
                cost=[-v for v in profit], rows=[('L', a, b) for a, b in rows])


def proof(point, dual, rule='packing'):
    return dict(rule=rule, point=list(map(str, point)), dual=list(map(str, dual)))


def optimum(p):
    def dot(row, point):
        return sum(a*b for a, b in zip(row, point, strict=True))

    return min(dot(p['cost'], x) for x in product(*(range(u+1) for u in p['upper']))
               if all(dot(a, x) <= b for _, a, b in p['rows']))


class Packing(unittest.TestCase):
    def test_random_boxes_against_full_enumeration(self):
        rng = Random(810)
        for n in range(1, 9):
            for case in range(5):
                profit = [rng.randrange(16) for _ in range(n)]
                limits = [rng.randrange(4) for _ in range(n)]
                rows = [([rng.randrange(9) for _ in range(n)], rng.randrange(n*6)) for _ in range(3)]
                prices = [-F(rng.randrange(7), rng.randrange(1, 10)) for _ in rows]
                p = model(profit, limits, rows)
                start = proof([0]*n, prices, 'lp')
                x, finished = search(p, start)
                expected = optimum(p)
                with self.subTest(n=n, case=case):
                    self.assertTrue(finished)
                    self.assertEqual(verify(p, proof(x, prices)), (expected, expected))
                    if expected < 0:
                        with self.assertRaisesRegex(ValueError, 'better packing'):
                            verify(p, dict(start, rule='packing'))

    def test_prefix_and_tail_use_the_same_assignment(self):
        # More assignments than fit in one 4096-bit suffix. The two rows
        # individually allow four units, but their intersection allows only two.
        p = model([1]*14, [1]*14, [([2, 1]*7, 4), ([1, 2]*7, 4)])
        self.assertEqual(optimum(p), -2)
        for prices in ([0, 0], ['-1/3', '-1/3'], ['-1/9999999', '-99']):
            x, done = search(p, proof([0]*14, prices, 'lp'))
            self.assertTrue(done)
            self.assertEqual(verify(p, proof(x, prices)), (-2, -2))
            with self.assertRaisesRegex(ValueError, 'better packing'):
                verify(p, proof([1]+[0]*13, prices))

    def test_reject_bad_witness_and_unsupported_models(self):
        p = model([1, 5], [1, 2], [([1, 3], 5)])
        w = proof([1, 1], ['-5/3'])
        self.assertEqual(verify(p, w), (-6, -6))
        for changed in (dict(point=['1', '2']), dict(point=['0', '3/2']),
                        dict(dual=['2']), dict(extra=4), dict(point=['0', '1'])):
            with self.assertRaises(ValueError):
                verify(p, dict(w, **changed))
        for changed in (dict(upper=[1, None]), dict(upper=[1, 9]), dict(cost=[-1, F(-3, 2)]),
                        dict(rows=[('G', [1, 1], 1)]), dict(rows=[('L', [1, -1], 2)]),
                        dict(integer=[True, False]), dict(upper=[1, F(3, 2)])):
            with self.assertRaises(ValueError):
                verify(dict(p, **changed), w)

    def test_work_limits_cannot_close_an_open_interval(self):
        p = model([1, 5], [1, 2], [([1, 3], 5)])
        w = proof([0, 0], ['-5/3'], 'lp')
        self.assertEqual(search(p, w, limit=0), ([0, 0], False))
        prior = dict(proof=w, route='lp', claim='certified_interval', objective='0', lower='-8')
        with patch('v8.worker.search', return_value=([0, 0], False)):
            self.assertIs(refine(p, prior, float('inf')), prior)
        with patch('v8.verify._exclude', side_effect=WorkLimit('stop')):
            record = refine(p, prior, float('inf'))
            self.assertEqual((record['claim'], record['lower'], record['objective']),
                             ('certified_interval', '-8', '-6'))
            self.assertEqual(record['proof']['rule'], 'lp')


if __name__ == '__main__':
    unittest.main()
