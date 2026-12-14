"""Exact expansion and negative tests for the optional post-run algebraic audit."""
import copy
from fractions import Fraction as F
from pathlib import Path
import random
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools/rsi'))
from registry import load, model_scope
from sos_audit import certify, replay, verify


def model(terms, sense='min'):
    return {'kind': 'polynomial', 'model': dict(
        name='generated', sense=sense, constraints=[],
        variables=[dict(name='x', lower='-5', upper='5')],
        objective=[dict(coefficient=str(c), powers=[k]) for k, c in terms])}


class AuditTests(unittest.TestCase):
    def test_signed_squares_and_offsets(self):
        rng = random.Random(3817)
        for i in range(60):
            center = F(rng.randint(-12, 12), 3)
            offset = F(i, 7)
            weight = F((-1)**i * rng.randint(1, 12), 5)
            problem = model([(0, offset), (2, weight), (1, -2*weight*center), (0, weight*center**2)],
                            'min' if weight > 0 else 'max')
            proof = certify(problem, [str(center)], str(offset))
            self.assertIsNotNone(proof)
            verify(problem, proof)

    def test_only_global_identities(self):
        # A constant is certified with the empty sum. A box-only inequality
        # can lack a global identity even if the given point really is optimal.
        self.assertEqual(certify(model([(0, 5)]), ['1'], '5')['squares'], [])
        self.assertIsNone(certify(model([(2, -1)]), ['5'], '-25'))
        self.assertIsNone(certify(model([(2, 1)]), ['2'], '4'))

    def test_no_trust_in_factorization_or_point(self):
        problem = model([(0, 1), (1, -2), (2, 1)])
        proof = certify(problem, ['1'], '0')
        for change in ({'point': ['2']}, {'point': ['1', '1']}, {'objective': '1'},
                       {'semantic_sha256': '0'*64}, {'squares': []}):
            with self.assertRaises(ValueError):
                verify(problem, {**proof, **change})
        for field in ['weight', 'powers', 'coefficient']:
            fake = copy.deepcopy(proof)
            square = fake['squares'][0]
            if field == 'weight':
                square[field] = '-1'
            else:
                square['terms'][0][field] = [-1] if field == 'powers' else '42'
            with self.assertRaises(ValueError):
                verify(problem, fake)

    def test_domain_and_constraints(self):
        problem = model([(0, 1)])
        problem['model']['variables'][0]['kind'] = 'integer'
        problem['model']['constraints'] = [
            dict(name='cap', polynomial=[dict(coefficient='1', powers=[1])], relation='le', rhs='1')]
        proof = certify(problem, ['1'], '1')
        for x in ['1/2', '-6', '2']:
            with self.assertRaises(ValueError):
                verify(problem, {**proof, 'point': [x]})
        # A fresh digest alone cannot make a changed objective pass.
        problem['model']['objective'].append(dict(coefficient='1', powers=[4]))
        proof.update(semantic_sha256=model_scope(problem)[1], objective='2')
        with self.assertRaisesRegex(ValueError, 'identity'):
            verify(problem, proof)

    def test_archived_proofs(self):
        data = load(ROOT / 'docs/rsi-history/rsi-search-v2-sos.json')
        replay(data)
        self.assertEqual(len(data['checks']), 5)
        for label in ('baseline', 'candidate'):
            self.assertEqual(sum(row['proofs'][label] is not None for row in data['checks']), 4)
        data['checks'].append(data['checks'][0])
        with self.assertRaisesRegex(ValueError, 'duplicate'):
            replay(data)


if __name__ == '__main__':
    unittest.main()
