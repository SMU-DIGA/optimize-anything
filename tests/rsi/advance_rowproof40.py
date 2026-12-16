"""Reject invalid v40 support certificates without loading any numerical solver."""
from copy import deepcopy
from fractions import Fraction as F
from itertools import product
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools/rsi'))
from advance.rowproof40 import verify


def proof(row='0', *steps):
    return dict(kind='equality_support', row=row, trail=list(steps))


def binary(n, *equations):
    return dict(integer=[True]*n, lower=[0]*n, upper=[1]*n,
                rows=[(rhs, terms, rhs) for terms, rhs in equations])


def chain():
    # -x/2 + 3z/4 = -5/4 forces x = 1 and z = -1. Then x+y=1 forces
    # y=0, conflicting with y=1. No individual row is empty in isolation.
    p = binary(3, ({0: F(-1, 2), 2: F(3, 4)}, F(-5, 4)),
               ({0: 1, 1: 1}, 1), ({1: 1}, 1))
    p.update(lower=[F(-1, 2), 0, F(-7, 3)], upper=[F(4, 3), 1, F(5, 2)])
    return p, proof('2', ['0', '0', '1'], ['1', '1', '0'])


class RowProof(unittest.TestCase):
    def test_exact_rational_trail(self):
        p, cert = chain()
        original = deepcopy((p, cert))
        self.assertIs(verify(p, cert), True)
        self.assertEqual(original, (p, cert))
        for invalid in (
                proof('2'), proof('2', *cert['trail'][::-1]),
                proof('2', ['0', '0', '0'], ['1', '1', '0']),
                proof('2', ['0', '0', '1'], ['1', '1', '1']),
                proof('2', ['0', '1', '1'], *cert['trail']),
                proof('2', ['0', '2', '1'], *cert['trail']),
                proof('2', cert['trail'][0], *cert['trail'])):
            with self.assertRaises(ValueError):
                verify(p, invalid)
        p['rows'][2] = (0, {1: 1}, 0)
        with self.assertRaises(ValueError):
            verify(p, cert)

    def test_nondivisibility_and_interior_holes(self):
        p = binary(3, ({0: 2, 1: 3, 2: 5}, 4), ({0: 2, 1: 4}, 3))
        self.assertTrue(verify(p, proof()))
        self.assertTrue(verify(p, proof('1')))
        # The extra copy of weight 2 makes the first equality feasible.
        p['upper'][0] = 2
        with self.assertRaises(ValueError):
            verify(p, proof())

    def test_exhaustive_signed_rows_against_unmerged_domains(self):
        lo, hi = [-2, 0, 1], [3, 1, 4]
        assignments = list(product(*(range(l, h+1) for l, h in zip(lo, hi))))
        for weights in product((-3, -1, 1, 2), repeat=3):
            truth = {sum(c*v for c, v in zip(weights, x)) for x in assignments}
            for target in range(min(truth)-1, max(truth)+2):
                p = binary(3, (dict(enumerate(weights)), target))
                p.update(lower=lo, upper=hi)
                if target in truth:
                    with self.assertRaises(ValueError):
                        verify(p, proof())
                else:
                    self.assertIs(verify(p, proof()), True)

    def test_schema_and_canonical_indices(self):
        p, cert = chain()
        for malformed in (None, [], {}, dict(cert, kind='integer_rows'), dict(cert, extra=True),
                          dict(cert, trail=tuple(cert['trail'])), dict(cert, trail=[None]),
                          dict(cert, trail=[['0', '0']]), dict(cert, trail=[['0', '0', '1']]*513)):
            with self.assertRaises(ValueError):
                verify(p, malformed)
        for invalid in (None, True, [], 0, '', '00', '01', '-0', '+1', '1.0', '１', '1\n',
                        '3', '1'*10_000):
            with self.assertRaises(ValueError):
                verify(p, dict(cert, row=invalid))
            for position in range(3):
                altered = deepcopy(cert)
                altered['trail'][0][position] = invalid
                with self.assertRaises(ValueError):
                    verify(p, altered)

    def test_row_domain_and_size_limits(self):
        p, cert = chain()
        for field, value in [('integer', False), ('upper', None), ('lower', None),
                             ('lower', -1), ('upper', 2)]:
            bad = deepcopy(p)
            bad[field][0] = value
            with self.assertRaises(ValueError):
                verify(bad, cert)
        for p in (binary(1, ({0: 1 << 256}, 1)),
                  binary(2, ({0: F(1, 2**150), 1: F(1, 3**100)}, 1)),
                  binary(4097, (dict.fromkeys(range(4097), 1), -1)),
                  dict(binary(1), rows=[(None, {0: 1}, -1)]),
                  dict(binary(1), rows=[(3, {0: 1}, 4)]),
                  dict(binary(1, ({0: 1}, -1)), upper=[1 << 128])):
            with self.assertRaises(ValueError):
                verify(p, proof())

    def test_resource_limits_refuse_to_prove(self):
        # Even a true hole is rejected if exact replay exceeds the target cap.
        row = dict(enumerate((2, 4, 4095, 5000)))
        with self.assertRaisesRegex(ValueError, 'target limit'):
            verify(binary(4, (row, 4098)), proof())
        p = binary(4096, (dict.fromkeys(range(4096), 1), 0), ({0: 1}, 1))
        steps = [['0', str(j), '0'] for j in range(40)]
        self.assertTrue(verify(p, proof('1', steps[0])))
        with self.assertRaisesRegex(ValueError, 'work limit'):
            verify(p, proof('1', *steps))


if __name__ == '__main__':
    unittest.main()
