"""Offline mutation tests for exact replay against the original, unbounded-above LP."""
from copy import deepcopy
from fractions import Fraction
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools/rsi'))
from v6.verify import verify


def entry(name, row, value, other=None, second=None):
    text = f'    {name:<8}  {row:<8}  {value:>12}'
    return text + (f'   {other:<8}  {second:>12}' if other else '')


# min 2x - 3y - z + w with 3x >= 1, y <= 2, z = 1/2, w >= 0.
# The free equality multiplier is negative. The unused w has a positive reduced cost.
MODEL = '\n'.join([
    'NAME          MIXED', '* ordinary comment', 'ROWS',
    ' G  LO', ' N  COST', ' L  HI', ' E  FIX', 'COLUMNS',
    entry('x', 'LO', '3.', 'COST', '2'),
    entry('y', 'COST', '-3', 'HI', '1'),
    entry('z', 'FIX', '1'), entry('z', 'COST', '-1'),
    entry('w', 'COST', '1e+0'), 'RHS',
    entry('B', 'HI', '2', 'LO', '1'), entry('B', 'FIX', '.5'), 'ENDATA',
]).encode()
PROOF = dict(point=dict(x='1/3', y='2', z='1/2', w='0'),
             dual=dict(LO='2/3', HI='-3', FIX='-1'), objective='-35/6')


def single(kind, cost, rhs='1'):
    return '\n'.join(['NAME          T', 'ROWS', ' N  P', f' {kind}  A',
                      'COLUMNS', entry('X', 'P', cost, 'A', '1'), 'RHS',
                      entry('', 'A', rhs), 'ENDATA']).encode()


class Replay(unittest.TestCase):
    def test_exact_signed_and_fractional(self):
        self.assertEqual(verify(MODEL, PROOF), Fraction(-35, 6))
        self.assertEqual(verify(MODEL.replace(b'\n', b'\r\n'), PROOF), Fraction(-35, 6))
        for kind, cost in [('L', '-1'), ('G', '1'), ('E', '1'), ('E', '-1')]:
            proof = dict(point={'X': '1'}, dual={'A': cost}, objective=cost)
            self.assertEqual(verify(single(kind, cost), proof), Fraction(cost))

    def test_weak_duality_requires_signs_and_nonnegative_domain(self):
        # Both objective sums agree and Aᵀy = c. The signs alone expose the forgery.
        for kind, cost in [('L', '1'), ('G', '-1')]:
            proof = dict(point={'X': '1'}, dual={'A': cost}, objective=cost)
            with self.subTest(kind=kind), self.assertRaisesRegex(ValueError, 'multiplier'):
                verify(single(kind, cost), proof)
        with self.assertRaisesRegex(ValueError, 'Negative primal'):
            verify(single('E', '1', '-1'), dict(point={'X': '-1'}, dual={'A': '1'}, objective='-1'))

    def test_gap_and_dual_violation(self):
        with self.assertRaisesRegex(ValueError, 'gap'):
            verify(single('G', '2'), dict(point={'X': '2'}, dual={'A': '2'}, objective='4'))
        # A nonbasic column still needs its own dual inequality.
        with self.assertRaisesRegex(ValueError, 'Dual column'):
            verify(MODEL.replace(entry('w', 'COST', '1e+0').encode(),
                                 entry('w', 'COST', '-1').encode()), PROOF)
        with self.assertRaisesRegex(ValueError, 'objective'):
            verify(MODEL, dict(PROOF, objective='-5833333333333333/1000000000000000'))

    def test_zero_rhs_and_exact_inequalities(self):
        raw = single('G', '1').replace(entry('', 'A', '1').encode(), b'')
        self.assertEqual(verify(raw, dict(point={'X': '0'}, dual={'A': '0'}, objective='0')), 0)
        for kind, x in [('G', '0.99999999999999999999999'),
                        ('L', '1.00000000000000000000001'), ('E', '0'), ('E', '2')]:
            with self.subTest(kind=kind, x=x), self.assertRaisesRegex(ValueError, 'Primal row'):
                verify(single(kind, '0'), dict(point={'X': x}, dual={'A': '0'}, objective='0'))

    def test_every_label_and_field_required(self):
        for field in PROOF:
            proof = deepcopy(PROOF)
            del proof[field]
            with self.assertRaises(ValueError):
                verify(MODEL, proof)
        for field in ('point', 'dual'):
            for key in PROOF[field]:
                changed = deepcopy(PROOF)
                value = changed[field].pop(key)
                with self.assertRaises(ValueError):
                    verify(MODEL, changed)
                changed[field]['substitution'] = value
                with self.assertRaises(ValueError):
                    verify(MODEL, changed)
            with self.assertRaises(ValueError):
                verify(MODEL, dict(PROOF, **{field: list(PROOF[field])}))
        with self.assertRaises(ValueError):
            verify(MODEL, dict(PROOF, status='optimal'))
        with self.assertRaises(ValueError):
            verify(MODEL.replace(b'    x ', b'    u '), PROOF)

    def test_malformed_proof_tokens(self):
        for token in (None, False, 0, 0.0, [], {}, '0/0', '0/-1', '0_0', 'NaN', '00e5',
                      '０', '0 ', '0\n', '0' * 4097):
            with self.subTest(value=str(token)[:12]), self.assertRaises(ValueError):
                verify(MODEL, dict(PROOF, point=dict(PROOF['point'], w=token)))

    def test_reject_unmodeled_features_and_substitutions(self):
        for text in ('BOUNDS', 'RANGES', 'OBJSENSE', 'SOS', 'QUADOBJ', 'RHS',
                     entry('C', 'COST', '0'), entry('B', 'COST', '1'),
                     entry('B', 'UNKNOWN', '1'), entry('B', 'LO', '1')):
            with self.subTest(text=text), self.assertRaises(ValueError):
                verify(MODEL.replace(b'ENDATA', text.encode()+b'\nENDATA'), PROOF)
        for before, after in [
            ('ROWS', 'ROWS\n N  OTHER'), ('ROWS', 'ROWS\n G  LO'),
            ('ROWS', 'ROWS\n B  OTHER'), ('COLUMNS', 'ROWS'),
            ('COLUMNS', 'COLUMNS\n    MARK0000  \'MARKER\'                 \'INTORG\''),
            ('RHS', entry('x', 'COST', '0')+'\nRHS'),
            ('RHS', entry('w', 'COST', '0')+'\nRHS'),
            ('1e+0', ' NaN'), ('1e+0', ' 1/2'), ('1e+0', '1e99x'),
            ('    x ', '   x  '), ('    z ', '\t   z '), ('ENDATA', ''),
            ('ENDATA', 'ENDATA\nENDATA'), ('ENDATA', 'ENDATA\n    BAD'),
        ]:
            with self.subTest(change=after), self.assertRaises(ValueError):
                verify(MODEL.replace(before.encode(), after.encode()), PROOF)


if __name__ == '__main__':
    unittest.main()
