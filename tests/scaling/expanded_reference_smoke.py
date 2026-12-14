#!/usr/bin/env python3
"""Small numerical and failure-path checks. No full benchmark runs."""
import csv
from fractions import Fraction
from itertools import islice
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools/scaling'))
import expanded_reference as ref


class ExpandedReference(unittest.TestCase):
    def test_min_max_equalities_and_contradiction(self):
        for case in islice(ref.cases(0), 4):
            row = ref.reference(*case)
            self.assertEqual(row['input_sha256'], ref.digest(ref.encode(case[3])))
            self.assertTrue(row['highs_version'])
            if case[4] == 'infeasible':
                self.assertEqual((row['status'], row['scipy_status']), ('infeasible', 2))
                self.assertNotIn('objective', row)
            else:
                self.assertEqual(row['status'], 'optimal', row)
                self.assertAlmostEqual(row['objective'], float(Fraction(case[4])), delta=ref.TOL)
                self.assertLessEqual(row['max_violation'], ref.TOL)

    def test_original_constraints_and_bounds(self):
        lp = dict(sense='min', variables=[dict(kind='continuous', lower='-2', upper='2')],
                  objective=['3/2'], constraints=[dict(coefficients=['2'], relation='ge', rhs='-1')])
        matrix, rhs = ref.matrix(lp, False)
        self.assertEqual((matrix.format, matrix[0, 0], rhs), ('csr', -2, [1]))
        self.assertEqual(ref.residuals(lp, [-1]), (-1.5, 1))
        self.assertEqual(ref.residuals(lp, [3]), (4.5, 1))
        self.assertEqual(ref.reference('tiny', 1, 0, lp, '-3/4')['status'], 'optimal')
        self.assertEqual(ref.reference('tiny', 1, 0, lp, '3/4')['status'], 'error')
        lp['constraints'][0]['relation'] = 'eq'
        self.assertEqual(ref.residuals(lp, [1]), (1.5, 3))
        lp['constraints'][0]['relation'] = 'le'
        self.assertEqual(ref.residuals(lp, [-3]), (-4.5, 1))
        with self.assertRaises(ValueError):
            ref.residuals(lp, [float('nan')])

    def test_keep_all_seeds_and_failures(self):
        generate = ref.cases

        def tiny(seed):
            yield next(generate(seed))

        with tempfile.TemporaryDirectory() as directory, patch.object(ref, 'cases', tiny), \
                patch.object(ref, 'linprog', side_effect=RuntimeError('numerical failure')):
            path = Path(directory) / 'reference.csv'
            self.assertEqual(ref.write_reference(path), {'error': 3})
            with path.open(newline='') as stream:
                rows = list(csv.DictReader(stream))
            self.assertEqual([r['seed'] for r in rows], ['0', '41', '73'])
            self.assertTrue(all(r['message'] == 'numerical failure' for r in rows))


if __name__ == '__main__':
    unittest.main()
