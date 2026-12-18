"""Offline regression tests for the Netlib LP comparison and second verifier."""
from fractions import Fraction as F
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.benchmarks import audit59 as audit


class NetlibAudit(unittest.TestCase):
    def test_partial_and_complete_witnesses(self):
        # Minimize x + 1/4 subject to 3x >= 1 and x >= 0.
        p = dict(cost=[F(1)], lower=[F(0)], upper=[None], integer=[False],
                 offset=F(1, 4), rows=[(F(1), {0: F(3)}, None)])

        def check(x, y):
            return audit.verify_lp(p, dict(evidence=dict(point=x, prices=y)))

        for x, y, claim, upper, lower in (
                (['1/3'], ['1/3'], 'exact_optimal', '7/12', '7/12'),
                (['1'], ['1/3'], 'certified_global_gap', '5/4', '7/12'),
                (['1'], None, 'exact_feasible', '5/4', None),
                (None, ['0'], 'certified_lower_bound', None, '1/4')):
            self.assertEqual(check(x, y), dict(accepted=True, claim=claim,
                                             objective=upper, global_bound=lower))
        for x, y in ((None, None), (['0'], ['0']), (['1'], ['1']), (['1'], ['-1']),
                     ([], None), (['1'], []), (['2/6'], None), (['1'], [None])):
            with self.assertRaises(ValueError):
                check(x, y)

    def test_offline_compare_keeps_missing_endpoints_and_exact_differences(self):
        _, _, rows = audit.load(audit.BASE)
        old = {r['name']: r for r in rows}
        new = old.copy()
        new['qap15'] = dict(old['qap15'], oa_feasible='True', oa_objective='7',
                            oa_bound='1', oa_gap='6/7')
        new['afiro'] = dict(old['afiro'], oa_optimal='False',
                            oa_objective=str(F(old['afiro']['oa_objective']) + F(1, 10**40)))
        study = audit.compare(rows, list(new.values()))
        self.assertEqual(study['changes']['feasible']['gained'], ['qap15'])
        self.assertEqual(study['changes']['optimal']['lost'], ['afiro'])
        self.assertEqual(study['common']['objective']['worse'], ['afiro'])
        self.assertEqual(study['common']['bound']['improved'], ['qap15'])
        self.assertFalse(study['acceptance']['numerical_criteria_met'])
        self.assertFalse(study['acceptance']['criteria']['no_worse_objective'])
        gaps = {r['name']: r['gap'] for r in study['unresolved']}
        self.assertEqual(gaps['qap15'], '6/7')
        self.assertIsNone(gaps['stocfor3'])
        with self.assertRaises(ValueError):
            audit.compare(rows, rows[::-1])

        new['afiro'] = old['afiro']
        new['qap15'].update(oa_optimal='True', oa_bound='7', oa_gap='0', oa_within_1pct='True')
        passed = audit.compare(rows, list(new.values()))['acceptance']
        self.assertTrue(passed['numerical_criteria_met'])
        self.assertTrue(passed['independent_replay_required'])

    def test_refuse_unpublished_comparison(self):
        with patch.dict(audit.report.STANDARD, clear=True), self.assertRaisesRegex(ValueError, 'Unpublished'):
            audit.load(audit.CURRENT)
        with patch.object(audit, 'PIN', '0'*64), self.assertRaisesRegex(ValueError, 'Changed v59 protocol'):
            audit.expected()


if __name__ == '__main__':
    unittest.main()
