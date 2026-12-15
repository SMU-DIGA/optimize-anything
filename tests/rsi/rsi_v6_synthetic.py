"""Check the known optima, independent MPS replay and original importer without search."""
from collections import Counter
from fractions import Fraction
from hashlib import sha256
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools/rsi'))
from benchmark_mps import load_mps
from v6.synthetic import _instance, cases
from v6.verify import verify


class ScalingPanel(unittest.TestCase):
    def test_all_model_invariants(self):
        names, digests = set(), set()
        for name, n, raw, optimum in cases():
            with self.subTest(name=name):
                self.assertNotIn(name, names)
                names.add(name)
                digests.add(sha256(raw).digest())
                family, size, seed = name.split('-')
                self.assertEqual(int(size), n)
                source, proof = _instance(family, n, int(seed))
                self.assertEqual(source, raw)
                self.assertEqual(verify(raw, proof), optimum)
                self.assertLess(optimum, 0)
                self.assertNotIn(b'BOUNDS', raw)
                lp = load_mps(raw, name, expanded_lp=True)
                self.assertEqual(len(lp['variables']), n)
                self.assertEqual(len(lp['constraints']), n)
                support = {key for key, x in proof['point'].items() if Fraction(x) > 0}
                self.assertEqual(len(support), n // 2)
                kinds = Counter()
                pivots, covered = set(), set()
                for row in lp['constraints']:
                    price = Fraction(proof['dual'][row['name']])
                    le = row['relation'] == 'le'
                    kinds[le, bool(price)] += 1
                    rhs = Fraction(row['rhs'])
                    self.assertTrue(rhs > 0 if le else rhs < 0)
                    terms = {f'X{i}': int(v) for i, v in enumerate(row['coefficients']) if v != '0'}
                    self.assertEqual(len(terms), 4 if family == 'sparse' else n // 2)
                    self.assertTrue(all(v > 0 if le else v < 0 for v in terms.values()))
                    at_solution = sum(a * Fraction(proof['point'][x]) for x, a in terms.items())
                    self.assertEqual(rhs == at_solution, bool(price))
                    if price:
                        pivot = max(terms, key=lambda x: abs(terms[x]))
                        self.assertGreater(2 * abs(terms[pivot]), sum(map(abs, terms.values())))
                        pivots.add(pivot)
                    elif le:
                        covered.update(terms)
                self.assertEqual(kinds, {(le, bind): n // 4 for le in (True, False) for bind in (True, False)})
                self.assertEqual(pivots, support)
                self.assertEqual(covered, set(proof['point']))
        self.assertEqual(names, {f'{f}-{n}-{seed}' for f in ('sparse', 'dense')
                                 for n in (16, 32, 64, 128, 256) for seed in range(2401, 2407)})
        self.assertEqual(len(digests), 60)


if __name__ == '__main__':
    unittest.main()
