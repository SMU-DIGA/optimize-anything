"""Adversarial replay of box and ranged-row LP certificates."""
from fractions import Fraction as F
from importlib.util import find_spec
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools/rsi'))
from v9.check import read_lp, verify


def pair(name, row, value):
    return f'    {name:<8}  {row:<8}  {value!s:>12}'


def fixture(kind='E', width=-4):
    # -1 <= X + Z <= 3, -1 <= X <= 2, F = -3 and Z free.
    # Minimize -4X + 3F + 2Z. Optimum X=2,F=-3,Z=-3 with cost -23.
    lines = ['NAME          T', 'ROWS', ' N  COST', f' {kind}  R', 'COLUMNS',
             pair('X', 'COST', -4), pair('X', 'R', 1), pair('F', 'COST', 3),
             pair('Z', 'R', 1), pair('Z', 'COST', 2), 'RHS', pair('B', 'R', 3),
             'RANGES', pair('H', 'R', width), 'BOUNDS',
             ' LO ' + pair('V','X',-1)[4:], ' UP ' + pair('V','X',2)[4:],
             ' FX ' + pair('V','F',-3)[4:], ' FR V         Z', 'ENDATA', '']
    return '\n'.join(lines).encode()


PROOF = dict(point={'X':'2','F':'-3','Z':'-3'}, dual={'R':'2'}, objective='-23')


class BoundedLP(unittest.TestCase):
    def test_witness(self):
        self.assertEqual(verify(fixture(), PROOF), -23)
        self.assertEqual(verify(fixture('L', 4), PROOF), -23)
        reverse = dict(point={'X':'2','F':'-3','Z':'1'}, dual={'R':'2'}, objective='-15')
        for kind, width in [('E', 4), ('G', -4), ('G', 4)]:
            self.assertEqual(verify(fixture(kind, width), reverse), -15)

    def test_reject_unbound_or_false_claim(self):
        for change in [dict(dual={'R':'-2'}), dict(dual={'R':'0'}), dict(dual={}),
                       dict(dual={'R':2}), dict(objective='-23.00000000001'),
                       dict(point={'F':'-3', 'X':'2', 'Z':'-3', 'W':'0'}),
                       dict(point={'F':'-3', 'X':'1', 'Z':'-2'}, objective='-17'),
                       dict(point={'F':'-3', 'X':'2', 'Z':'-4'}, objective='-25'),
                       dict(point={'F':'-4', 'X':'2', 'Z':'-3'}, objective='-26'),
                       dict(point={'F':'-3', 'X':'3', 'Z':'-4'}, objective='-29'),
                       dict(point={'F':'-3', 'X':'2', 'Z':'1/0'}), dict(lower='-23')]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                verify(fixture(), dict(PROOF, **change))
        # Wider column or row upper/lower interval. Existing x remains feasible,
        # but y no longer certifies the old optimum.
        for raw in [fixture(width=-5),
                    fixture().replace(pair('V', 'X', 2)[4:].encode(), pair('V', 'X', 3)[4:].encode())]:
            with self.assertRaises(ValueError):
                verify(raw, PROOF)

    def test_reject_bad_input(self):
        raw = fixture()
        for bad in [raw.replace(b' LO ', b' LI '), raw.replace(b' FX ', b' BV '),
                    raw.replace(b' UP V ', b' UP Q '), raw.replace(b' FX V ', b' FX VY'),
                    raw.replace(b'ENDATA', b' FR V         X\nENDATA'),
                    raw.replace(b'ENDATA', b'BOUNDS\nENDATA'),
                    raw.replace(b'FR V', b'XX V'),
                    raw.replace(b' E  R', b" E  'MARKER'"),
                    raw.replace(b'BOUNDS', b'    H         R                    2\nBOUNDS'),
                    raw.replace(b'ENDATA', b''), raw.replace(b' E  R', b' E  COST')]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                read_lp(bad)

    def test_default_lower_bound_and_unbounded_upper(self):
        raw = b'NAME          TEST\nROWS\n N  COST\n G  R\nCOLUMNS\n'
        raw += ('\n'.join([pair('X','COST',1), pair('X','R',1), 'RHS', pair('B','R','1.25'),
                           'ENDATA', ''])).encode()
        good = dict(point=dict(X='5/4'), dual={'R':'1'}, objective='5/4')
        self.assertEqual(verify(raw, good), F(5,4))
        # Negative reduced cost would need a finite upper bound.
        with self.assertRaises(ValueError):
            verify(raw, dict(good, dual={'R':'2'}))
        with self.assertRaises(ValueError):
            verify(raw, dict(good, dual={'R':'-1'}))



@unittest.skipUnless(find_spec('numpy'), 'NumPy is needed only for the candidate search')
class BoundedSearch(unittest.TestCase):
    def test_original_coordinates_after_reduction(self):
        from v9.bounded import expand, propose
        for kind,width in [('E', -4), ('E',4), ('L',4), ('G',4)]:
            raw = fixture(kind, width)
            model, *_ = expand(raw)
            self.assertEqual(model['names'], [('X', 1), ('Z', 1), ('Z', -1)])
            proof, iterations = propose(raw)
            self.assertEqual(verify(raw, proof), -23 if kind == 'L' or width < 0 else -15)
            self.assertEqual(proof['point']['F'], '-3')
            self.assertGreater(iterations, 0)

    def test_all_columns_fixed(self):
        from v9.bounded import propose
        fixed = ('\n'.join(['NAME          TEST', 'ROWS', ' N  COST', ' L  R', 'COLUMNS',
                             pair('J', 'COST', '-1'), pair('J', 'R', 2), 'RHS', pair('B', 'R', '4.5'),
                             'BOUNDS', ' FX ' + pair('BND','J',2)[4:], 'ENDATA',''])).encode()
        proof, pivots = propose(fixed)
        self.assertEqual((verify(fixed, proof), pivots), (-2, 0))
        self.assertIsNone(propose(fixed.replace(b'4.5', b'3.5')))

    def test_both_families_on_separate_seeds(self):
        from v9.generated import generate
        from v9.bounded import propose
        for family in ('dense', 'sparse'):
            for seed in range(30, 40):
                raw, expected = generate(family, 16, seed)
                proof, _ = propose(raw)
                self.assertEqual(verify(raw, proof), expected)

if __name__ == '__main__':
    unittest.main()
