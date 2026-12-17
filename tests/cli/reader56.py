"""Offline regression tests for the bounded sparse MPS reader."""
from fractions import Fraction as F
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools/rsi'))
from advance import model56 as model
from milp import model as archived


SAMPLE = b"""NAME sample
OBJNAME cost
ROWS
 N unused
 N cost
 E r
COLUMNS
 x unused -2 cost 0.10000000000000001
 x r 1
 y cost 1 r 0
RHS
 rhs cost -1 r 2
BOUNDS
 FR b x .000000
 BV b y 1.000000
ENDATA
"""


class BoundedReader(unittest.TestCase):
    def test_vintage_reader_uses_original_language(self):
        with self.assertRaises(ValueError):
            archived.parse(SAMPLE)
        plain = SAMPLE.replace(b'x .000000', b'x').replace(b'y 1.000000', b'y')
        self.assertEqual(archived.parse(plain), model.parse(plain))

    def test_exact_boundary_and_named_bound_placeholders(self):
        p = model.parse(SAMPLE, limits=(2, 1, 1))
        plain = SAMPLE.replace(b'x .000000', b'x').replace(b'y 1.000000', b'y')
        self.assertEqual(p, model.parse(plain))
        self.assertEqual(p['names'], ['x', 'y'])
        self.assertEqual(p['cost'], [F(10000000000000001, 10**17), F(1)])
        self.assertEqual(p['offset'], F(1))
        self.assertEqual(p['integer'], [False, True])
        self.assertEqual(p['lower'], [None, F(0)])
        self.assertEqual(p['upper'], [None, F(1)])
        self.assertEqual(p['rows'], [(F(2), {0: F(1)}, F(2))])
        self.assertIs(type(p['rows'][0][1][0]), F)

    def test_invalid_flags_and_coefficients(self):
        for old, new in (
            (b'FR b x .000000', b'FR b x 1e-999'),
            (b'BV b y 1.000000', b'BV b y 1.00000000000000001'),
            (b'BV b y 1.000000', b'BV b y NaN'),
            (b'BV b y 1.000000', b'BV b y 1 1'),
            (b'FR b x', b'MI b x'),
            (b'FR b x', b'FR c x'),
            (b'FR b x', b'LO b x 0\n FR b x'),
            (b'y cost 1 r 0', b'y r 0 r 1'),
            (b'x r 1', b'x r 1\n x r 0'),
            (b'x r 1', b'x r 1\x00'),
            (b'x r 1', b'x r 1 absent 0'),
        ):
            with self.subTest(new=new), self.assertRaises(ValueError):
                model.parse(SAMPLE.replace(old, new), limits=(10, 10, 10))

    def test_stop_at_first_excess_before_reading_invalid_tail(self):
        # A late check after parsing would see the invalid byte first.
        bad_tail = SAMPLE.split(b'RHS')[0] + b'\xff\n'
        for limits in ((1, 1, 1), (2, 0, 1), (2, 1, 0)):
            with self.subTest(limits=limits), self.assertRaises(model.SizeLimit):
                model.parse(bad_tail, limits=limits)
        with self.assertRaises(model.SizeLimit):
            model.parse(bad_tail.replace(b'N unused', b'N extra\n N unused'), limits=(2, 1, 1))
        with self.assertRaises(model.SizeLimit):
            model.parse(SAMPLE.replace(b'r 0', b'r 1e-999'), limits=(2, 1, 1))

    def test_records_and_comments(self):
        data = SAMPLE.replace(b'x r 1', b'x\tr 1 $ r 2').replace(b'\n', b'\r\n')
        self.assertEqual(model.parse(data, limits=(2, 1, 1)), model.parse(SAMPLE))
        line = b'*' + b' ' * (64*1024 - 2) + b'\n'
        self.assertEqual(model.parse(line + SAMPLE, limits=(2, 1, 1)), model.parse(SAMPLE))
        with self.assertRaises(model.SizeLimit):
            model.parse(b'*' + line + SAMPLE, limits=(2, 1, 1))
        self.assertEqual(model.parse(b'*' + line + SAMPLE), model.parse(SAMPLE))

    def test_sparse_integer_columns_beyond_previous_cap(self):
        n = 8193
        raw = ("NAME\nROWS\n N c\n G r\nCOLUMNS\n m1 'MARKER' 'INTORG'\n"
               + ''.join(f' x{i} c -1 r 1\n' for i in range(n))
               + " m2 'MARKER' 'INTEND'\nENDATA\n").encode()
        p = model.parse(raw, limits=(n, 1, n))
        self.assertEqual(p['names'][-1], f'x{n-1}')
        self.assertEqual(len(p['rows'][0][1]), n)
        self.assertEqual(p['rows'][0][1][n-1], F(1))
        self.assertTrue(all(p['integer']))
        self.assertEqual(p['upper'], [F(1)] * n)
        with self.assertRaises(model.SizeLimit):
            model.parse(raw, limits=(n-1, 1, n))


if __name__ == '__main__':
    unittest.main()
