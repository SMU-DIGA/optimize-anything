"""Independent CVRPLIB route replay, including rejected certificate mutations."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'tools/benchmarks'))
from cvrp.verify import check, check_solution


# The filename's k is not a limit. Coordinate and demand rows may be out of
# order. Route labels are customer indices, one less than the file node ids.
INSTANCE = b"""NAME : X-n4-k1
COMMENT : test
TYPE : CVRP
DIMENSION : 4
EDGE_WEIGHT_TYPE : EUC_2D
CAPACITY : 5
NODE_COORD_SECTION
1 0 0
3 2 2
2 1 1
4 3 4
DEMAND_SECTION
4 5
2 2
3 3
1 0
DEPOT_SECTION
1
-1
EOF
"""
ROUTES = [[1, 2], [3]]
SOLUTION = b'Route #1: 1 2\nRoute #2: 3\nCost 15\n'


class RouteReplay(unittest.TestCase):
    def test_round_each_edge_and_include_depot_returns(self):
        # First round trip costs 1 + 1 + 3, second costs 5 + 5.
        expected = dict(customers=3, capacity=5, vehicles=2, peak_load=5)
        self.assertEqual(check(INSTANCE, ROUTES, 15), expected)
        self.assertEqual(check(INSTANCE, [[2, 1], [3]], 15), expected)
        self.assertEqual(check(INSTANCE, [[1], [2], [3]], 18)['vehicles'], 3)
        for bad_cost in (7, 14, 16, -1, True, 15.0, '15'):
            with self.subTest(cost=bad_cost), self.assertRaises(ValueError):
                check(INSTANCE, ROUTES, bad_cost)

    def test_integer_rounding_beyond_float_precision(self):
        # With t = 10^18, t^2+t is just below (t+1/2)^2. Increasing the
        # second coordinate by one places the edge just above the threshold.
        t = 10**18
        for y, length in ((10**9, t), (10**9+1, t+1)):
            model = INSTANCE.replace(b'4 3 4', f'4 {t} {y}'.encode())
            self.assertEqual(check(model, ROUTES, 5+2*length)['vehicles'], 2)

    def test_no_wrong_or_duplicate_customer(self):
        for invalid in (None, (), [], [[], [1, 2, 3]], [(1, 2), [3]], [[1], [2]],
                        [[1, 1], [3]], [[1, 2], [1, 3]], [[0, 1, 2], [3]],
                        [[-1, 2], [3]], [[4, 2], [3]], [[True, 2], [3]],
                        [[1.0, 2], [3]], [['1', 2], [3]], [[[], 2], [3]]):
            with self.subTest(routes=invalid), self.assertRaises(ValueError):
                check(INSTANCE, invalid, 15)
        with self.assertRaisesRegex(ValueError, 'capacity'):
            check(INSTANCE, [[1, 3], [2]], 16)

    def test_model_rejections(self):
        for before, after in [
            (b'TYPE : CVRP', b'TYPE : VRPTW'),
            (b'EUC_2D', b'CEIL_2D'),
            (b'COMMENT : test', b'DISTANCE : 8'),
            (b'CAPACITY : 5', b'CAPACITY : 5\nCAPACITY : 9'),
            (b'DIMENSION : 4', b'DIMENSION : 4000000000'),
            (b'CAPACITY : 5', b'CAPACITY : 0'),
            (b'2 1 1', b'3 1 1'),
            (b'2 1 1', b'2 1.5 1'),
            (b'2 1 1', b'2 1 1 0'),
            (b'2 2\n3 3', b'2 2\n2 3'),
            (b'4 5', b'4 -1'),
            (b'4 5', b'4 6'),
            (b'1 0\nDEPOT_SECTION', b'1 1\nDEPOT_SECTION'),
            (b'DEPOT_SECTION\n1', b'DEPOT_SECTION\n2'),
            (b'1\n-1', b'1\n2\n-1'),
            (b'-1\nEOF', b'EOF'),
            (b'EOF', b'EOF\nSERVICE_TIME_SECTION'),
            (b'DEMAND_SECTION', b'EDGE_WEIGHT_SECTION'),
        ]:
            self.assertIn(before, INSTANCE)
            with self.subTest(before=before, after=after), self.assertRaises(ValueError):
                check(INSTANCE.replace(before, after), ROUTES, 15)

    def test_solution_format_and_reference_binding(self):
        for token in (b'15', b'15.0', b'15.000000'):
            solution = SOLUTION.replace(b'15', token).replace(b'\n', b'\r\n')
            self.assertEqual(check_solution(INSTANCE, solution, 15), check(INSTANCE, ROUTES, 15))
        for bad in (b'', SOLUTION.replace(b'15', b'15.000001'),
                    SOLUTION.replace(b'15', b'15e0'), SOLUTION.replace(b'15', b'16'),
                    SOLUTION.replace(b'#2', b'#1'), SOLUTION.replace(b'#1', b'#0'),
                    SOLUTION.replace(b'1 2', b'1 1'), SOLUTION.replace(b'1 2', b'0 1 2'),
                    SOLUTION.replace(b': 3', b':'), SOLUTION+b'Cost 15\n'):
            with self.subTest(solution=bad), self.assertRaises(ValueError):
                check_solution(INSTANCE, bad, 15)
        with self.assertRaisesRegex(ValueError, 'Reference'):
            check_solution(INSTANCE, SOLUTION, 16)
        with self.assertRaisesRegex(ValueError, 'total distance'):
            check_solution(INSTANCE, SOLUTION.replace(b'15', b'16'), 16)


if __name__ == '__main__':
    unittest.main()
