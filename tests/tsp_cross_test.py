"""Independent TSPLIB distances, permutation checks and cycle closure."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'tools/rsi'))
from tsp20.cross import _coordinate_edges, _explicit, _tour


MATRIX = [[0, 2, 3], [2, 0, 9], [3, 9, 0]]
TOUR = b'NAME : demo.opt.tour\nTYPE: TOUR\nTOUR_SECTION\n'


class Cross(unittest.TestCase):
    def test_matrix_offsets(self):
        for fmt, values in [('UPPER_ROW', '2 3 9'), ('LOWER_DIAG_ROW', '0 2 0 3 9 0'),
                            ('FULL_MATRIX', '0 2 3 2 0 9 3 9 0')]:
            tokens = values.split() + ['DISPLAY_DATA_SECTION', '1', '2', '3']
            self.assertEqual(_explicit(fmt, 3, tokens), MATRIX)
            with self.assertRaises(ValueError):
                _explicit(fmt, 3, tokens[1:])

    def test_exact_half_up_and_ceiling(self):
        points = '2 1.5 0 3 4.00 0 1 0 0'.split()
        self.assertEqual(_coordinate_edges('EUC_2D', 3, points),
                         [[0, 2, 4], [2, 0, 3], [4, 3, 0]])
        # sqrt(10/10) is integral, sqrt(13/10) rounds up to two.
        points = '1 0 0 2 3 1 3 3 2'.split()
        self.assertEqual(_coordinate_edges('ATT', 3, points),
                         [[0, 1, 2], [1, 0, 1], [2, 1, 0]])

    def test_signed_geo_minutes(self):
        points = '1 0 -1.30 2 0 -2.30 3 0 0'.split()
        self.assertEqual(_coordinate_edges('GEO', 3, points),
                         [[0, 112, 167], [112, 0, 279], [167, 279, 0]])

    def test_require_complete_cycle_and_sentinel(self):
        for tail in (b'2 1 3 -1', b'2\n1 3\n-1\nEOF'):
            self.assertEqual(_tour('demo', TOUR + tail, MATRIX), 14)
        for tail in (b'2 1 1 -1', b'2 3 -1', b'0 1 2 -1', b'1 2 3 EOF', b'1 2 3 -1 junk'):
            with self.assertRaises(ValueError):
                _tour('demo', TOUR + tail, MATRIX)


if __name__ == '__main__':
    unittest.main()
