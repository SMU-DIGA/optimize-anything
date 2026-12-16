"""Exact branch-and-cut replay against enumerated mixed rational programs."""
from copy import deepcopy
from fractions import Fraction as F
from pathlib import Path
from random import Random
import sys
from unittest import TestCase

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/'tools/rsi'))
from advance import check, tree43


def cert(root, rows=None):
    return dict(kind='branch_cut', rows=[] if rows is None else rows, root=root)


def split(j, k, left, right, **fields):
    return dict(fields, split=[str(j), str(k), left, right])


def witness(*items):
    return [[str(i), str(y)] for i, y in sorted(items)]


class Trees(TestCase):
    def test_two_levels_close_both_absolute_values(self):
        # min |x-1/2| + |y-1/2| over two binary choices. Price the active
        # epigraph rows on each side. Interrupted nodes retain the parent.
        p = dict(lower=[0]*4, upper=[1, 1, None, None], integer=[True, True, False, False],
                 cost=[0, 0, 1, 1], offset=0,
                 rows=[(F(a, 2), {i:a, i+2:1}, None) for i in range(2) for a in (1,-1)])
        initial = deepcopy(p)
        root = dict(price=[])
        self.assertEqual(tree43.verify(p, cert(root)), 0)
        children = [dict(price=witness((i, 1))) for i in range(2)]
        root = split(0, 0, *children)
        self.assertEqual(tree43.verify(p, cert(root)), F(1, 2))
        for i, child in enumerate(children):
            leaves = [dict(price=witness((i, 1), (j, 1))) for j in (2, 3)]
            child.update(split(1, 0, *leaves))
            self.assertEqual(tree43.verify(p, cert(root)), F(i+1, 2))
        leaves[0].clear()
        self.assertEqual(tree43.verify(p, cert(root)), F(1, 2))
        leaves[0]['price'] = []  # A weaker local witness cannot erase the ancestor.
        self.assertEqual(tree43.verify(p, cert(root)), F(1, 2))
        del children[1]['price']
        self.assertEqual(tree43.verify(p, cert(root)), 0)
        leaves[0].clear()
        with self.assertRaisesRegex(ValueError, 'Uncovered'):
            tree43.verify(p, cert(root))
        self.assertEqual(p, initial)

    def test_empty_boxes_need_a_strict_ray(self):
        p = dict(lower=[0], upper=[1], integer=[True], cost=[-3], offset=11,
                 rows=[(F(1, 2), {0:1}, F(1, 2))])
        left, right = [dict(ray=witness((0, y))) for y in (1, -1)]
        self.assertIsNone(tree43.verify(p, cert(split(0, 0, left, right, price=[]))))
        self.assertEqual(tree43.verify(p, cert(split(0, 0, left, {'price':[]}))), 8)
        self.assertEqual(tree43.verify(p, cert(split(0, 0, {'price':[]}, right))), 11)
        # The original LP is feasible. Its objective and offset must not
        # contribute to a ray. A zero contradiction margin also fails.
        for bad in [left, right, {'ray':[]}, dict(left, price=[]),
                    split(0, 0, right, left), split(0, 0, left, right, **right)]:
            with self.assertRaises(ValueError):
                tree43.verify(p, cert(bad))
        with self.assertRaises(ValueError):
            tree43.priced(dict(p, lower=[F(1, 2)]), right['ray'], ray=True)
        tiny = dict(p, lower=[F(1, 2)+F(1, 10**70)])
        self.assertEqual(tree43.priced(tiny, right['ray'], ray=True), F(1, 10**70))

    def test_lattice_unbounded_endpoints_and_continuous_cost(self):
        p = dict(lower=[None, 1], upper=[None, 3], integer=[True, False],
                 cost=[F(2, 3), 0], offset=F(-1, 4), rows=[(F(-1, 2), {0:1}, None)])
        y = witness((0, F(2, 3)))
        self.assertEqual(tree43.priced(p, y), F(-1, 4))
        mixed = dict(p, cost=[F(2, 3), F(-2, 3)])
        self.assertEqual(tree43.priced(mixed, y), F(-1, 4) - F(1, 3) - 2)
        for bad in ([], witness((0, -1)), witness((0, F(2, 3) + F(1, 10**26)))):
            with self.assertRaises(ValueError):
                tree43.priced(p, bad)

    def test_global_cuts_price_both_sides_and_use_original_rows_only(self):
        p = check.read((ROOT/'docs/rsi-v42/service.mps').read_bytes())
        specs = [[str(k)] for k in range(4, 8)]
        active = witness(*[(i, 11) for i in range(4)], *[(i, 10) for i in range(8, 12)])
        root = split(0, 0, dict(ray=witness((0, 1), (8, 1))), dict(price=active))
        self.assertEqual(tree43.verify(p, cert(root, specs)), 198)
        for bad in ([], specs[::-1], [['0']], [['4']]*257,
                    specs+[[['9'], [], [], [], '1']]):
            with self.assertRaises(ValueError):
                tree43.verify(p, cert(root, bad))
        # A pure integer row can be rounded even without a linked flow.
        p = dict(lower=[0]*3, upper=[1]*3, cost=[2, 2, 1], offset=0,
                 integer=[True]*3, rows=[(F(1, 2), {0:1, 1:1}, None)])
        self.assertEqual(tree43.priced(p, witness((0, 2))), 1)
        mir = [[['1'], [], [], [], '1']]
        self.assertEqual(tree43.verify(p, cert(dict(price=witness((1, 4))), mir)), 2)
        with self.assertRaises(ValueError):
            tree43.verify(p, cert(dict(price=witness((1, -1))), mir))

    def test_malformed_splits_and_price_forgery(self):
        p = dict(lower=[-1, 0], upper=[1, 1], integer=[True, False], cost=[1, 0],
                 offset=0, rows=[(-1, {0:1}, 1)]*2)
        good = dict(price=[])
        for node in (None, {}, dict(price=None), dict(price=[], lower=99),
                     dict(split=['0', '-1', good]), dict(split=[False, '0', good, good]),
                     split(0, '-0', good, good), split(0, '01', good, good),
                     split(0, -2, good, good), split(0, 1, good, good),
                     split(0, 0, split(0, 0, good, good), good),  # outside local box
                     split(1, 0, good, good), split(2, 0, good, good),
                     split(-1, 0, good, good), split(0, 0, good, {})):
            with self.assertRaises(ValueError):
                tree43.verify(p, cert(node))
        for sparse in ([['0', '1']]*2, [['1','2'],['0','1']], [[0, '1']], [['0', True]],
                       [['0']], ['1'], [['0','1','0']], [['-1','1']], [['2','1']],
                       [['00','1']], [['0','0']], [['0','2/4']], [['0','9'*97]],
                       [['0','1/0']], [['0','1.0']]):
            with self.assertRaises(ValueError):
                tree43.verify(p, cert(dict(price=sparse)))
        for bad in (dict(cert(good), kind='wrong'), dict(cert(good), bound=99),
                    dict(root=good, kind='branch_cut'), cert(good, {})):
            with self.assertRaises(ValueError):
                tree43.verify(p, bad)

    def test_global_work_limits(self):
        p = dict(lower=[0]*128, upper=[32]*128, integer=[True]*128, cost=[1]*128,
                 offset=0, rows=[(F(1, 2), dict.fromkeys(range(128), 1), None)])
        node = {}
        for k in reversed(range(25)):
            node = split(0, k, {}, node, price=[])
        with self.assertRaisesRegex(ValueError, 'excessive tree'):
            tree43.verify(p, cert(node))
        with self.assertRaisesRegex(ValueError, 'aggregation limit'):
            tree43.extend(p, [[['1'], [], [], [], '1']]*251)

        def full(depth, price):
            node = dict(price=price)
            for j in range(depth):
                node = split(j, 0, node, node, price=price)
            return cert(node)

        self.assertEqual(tree43.verify(p, full(7, [])), 0)
        with self.assertRaisesRegex(ValueError, 'excessive tree'):
            tree43.verify(p, full(8, []))
        many = witness(*[(i, 1) for i in range(200)])
        with self.assertRaisesRegex(ValueError, 'price count'):
            tree43.verify(dict(p, rows=[(0, {0:1}, None)]*200), full(7, many))
        with self.assertRaisesRegex(ValueError, 'nonzero limit'):
            tree43.verify(dict(p, rows=p['rows']*180), full(4, many[:180]))
        poles = [i for i in range(150, 300) if all(i%j for j in range(2, i))]
        prices = witness(*[(i, F(1, 2**k-1)) for i, k in enumerate(poles)])
        with self.assertRaisesRegex(ValueError, 'denominator limit'):
            tree43.priced(dict(p, rows=p['rows']*len(prices)), prices)

    def test_exhaustive_discrete_assignments_and_continuous_intervals(self):
        # For each pair of integers, intersect all rational intervals for t.
        # The binding endpoint gives a price. Two crossing endpoints yield
        # a Farkas ray. This reference uses neither an LP nor the replay code.
        rng = Random(43)
        empty, mixed, finite = 0, 0, 0
        for _ in range(180):
            def q():
                return F(rng.choice([-5, -3, -1, 1, 2, 4]), rng.randint(1, 4))

            cost, offset = [q(), q(), q()], q()
            rows = []
            for i in range(rng.randint(1, 6)):
                rhs, row = q(), {0:q(), 1:q(), 2:q()}
                rows.append((rhs, row, None) if i%2 else (None, row, rhs))
            p = dict(lower=[-1, -1, F(-2, 3)], upper=[1, 1, F(3, 2)], cost=cost,
                     offset=offset, integer=[True, True, False], rows=rows)
            values = []

            def leaf(x, y):
                lo, hi = p['lower'][2], p['upper'][2]
                lower = upper = None
                for i, (a, row, b) in enumerate(rows):
                    z = ((a if a is not None else b) - row[0]*x - row[1]*y) / row[2]
                    if (a is not None) == (row[2] > 0):
                        if z > lo:
                            lo, lower = z, i
                    elif z < hi:
                        hi, upper = z, i
                if lo > hi:
                    return dict(ray=witness(*[(i, sign/rows[i][1][2])
                                              for i, sign in ((lower, 1), (upper, -1))
                                              if i is not None]))
                z, i = (lo, lower) if cost[2] > 0 else (hi, upper)
                values.append(offset + cost[0]*x + cost[1]*y + cost[2]*z)
                return dict(price=[] if i is None else witness((i, cost[2]/rows[i][1][2])))

            def branches(j, build):
                return split(j, -1, build(-1), split(j, 0, build(0), build(1)))

            root = branches(0, lambda x: branches(1, lambda y: leaf(x, y)))
            self.assertEqual(tree43.verify(p, cert(root)), min(values, default=None))
            empty += not values
            mixed += 0 < len(values) < 9
            finite += len(values)
        self.assertGreater(empty, 5)
        self.assertGreater(mixed, 50)
        self.assertGreater(finite, 300)
