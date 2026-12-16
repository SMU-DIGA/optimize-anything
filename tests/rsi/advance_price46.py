"""Differential tests against the frozen exact price interpreter."""
from copy import deepcopy
from fractions import Fraction as F
from pathlib import Path
from random import Random
import sys
from unittest import TestCase

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'tools/rsi'))
from advance import cuts, price46, tree43


def result(pricer, box, sparse, ray):
    try:
        return pricer(box, sparse, ray)
    except ValueError:
        return None


class Prices(TestCase):
    def compare(self, engine, box, entries):
        for ray in (False, True):
            self.assertEqual(result(engine.priced, box, entries, ray),
                             result(tree43.priced, box, entries, ray))

    def test_signed_rational_boxes(self):
        rng = Random(46001)

        def coefficient():
            return F(rng.randrange(-15, 16), rng.randrange(1, 11))

        for t in range(120):
            n = rng.randrange(3, 20)
            p = dict(lower=[-2]+[-abs(coefficient()) for _ in range(n-1)],
                     upper=[3]+[abs(coefficient()) for _ in range(n-1)],
                     integer=[True]*n, offset=coefficient(), rows=[],
                     cost=[coefficient() for _ in range(n)])
            if t % 2:
                p['integer'][-1] = False
            if t % 3:
                p['upper'][1] = None
            if t % 5 == 0:
                p['lower'][1] = None
            if t % 7 == 0:
                p['cost'] = [0]*n
            engine = price46.Pricer(p)
            boxes = [p, *cuts.children(p, 0, t % 5 - 2)]
            sparse = []
            for i in range(6):
                row = {j: coefficient() for j in range(n) if rng.randrange(3) == 0}
                p['rows'].append((-abs(coefficient()), row, abs(coefficient())))
                y = coefficient()
                if y:
                    sparse.append([str(i), str(y)])
                before = deepcopy(p)
                for box in boxes:
                    self.compare(engine, box, sparse)
                self.assertEqual(before, p)

    def test_ceil_negative_and_free_residual(self):
        p = dict(cost=[F(-3, 2), 0], lower=[-4, None], upper=[4, None], integer=[True, False],
                 rows=[(None, {0: 1, 1: 2}, F(5, 3)), (0, {1: 1}, None)], offset=F(-7, 3))
        engine = price46.Pricer(p)
        self.assertEqual(engine.priced(p, [['0', '-3/2'], ['1', '3']]), F(-7, 3)-F(3, 2))
        for sparse in [[['0', '-3/2']], [['0', '1']], [['1', '-7']], []]:
            self.compare(engine, p, sparse)
        self.compare(engine, dict(p, offset=0), [])
        self.compare(engine, dict(p, cost=[0, -1]), [])
        self.compare(engine, dict(p, rows=[]), [])

    def test_limits_and_canonical_tokens(self):
        p = dict(cost=[2], lower=[0], upper=[5], rows=[(1, {0: 3}, 2)]*1000, integer=[True], offset=3)
        engine = price46.Pricer(p)
        for bad in (None, {}, [()], [['0']], [[0, '1']], [['00', '1']], [['-1', '1']],
                    [['1000', '1']], [['0', '1']]*2, [['1', '-2'], ['0', '2']],
                    *([['0', y]] for y in (1, '0', '3/0', '1/1', 'NaN', '1'*97))):
            self.assertRaises(ValueError, engine.priced, p, bad)
            self.compare(engine, p, bad)
        prices = [[str(i), '1/'+str(i+2)] for i in range(1000)]
        self.compare(engine, p, prices)  # internal LCM fallback
        p['rows'].extend(p['rows']*3)
        prices.extend([[str(i), '1/'+str(i+2)] for i in range(1000, 4000)])
        self.assertRaises(ValueError, engine.priced, p, prices)
        self.assertRaises(ValueError, tree43.priced, p, prices)

    def test_large_model_denominator_fallback(self):
        tiny = F(1, 2**525)
        p = dict(cost=[tiny], lower=[-3], upper=[5], integer=[True], rows=[(1, {0: tiny}, 2)], offset=1)
        self.compare(price46.Pricer(p), p, [['0', '-2']])
        q = dict(p, cost=[1])
        self.compare(price46.Pricer(q), q, [['0', '-2']])
