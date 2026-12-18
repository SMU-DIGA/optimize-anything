"""Acceptance and independent-replay checks for the v60 Netlib comparison."""
from contextlib import redirect_stderr
import csv
from fractions import Fraction as F
from io import StringIO
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.benchmarks import audit60 as audit


def row(name, upper=10, lower=0):
    gap = None if upper is None or lower is None else F(upper - lower, max(1, abs(upper)))
    status = ('certified_lower_bound' if upper is None else 'exact_feasible' if lower is None
              else 'exact_optimal' if gap == 0 else 'certified_global_gap')
    return dict(name=name, sha256=name, oa_status_1=status, oa_status_2=status,
                oa_feasible=str(upper is not None), oa_bounded=str(lower is not None),
                oa_within_1pct=str(gap is not None and gap <= F(1, 100)),
                oa_optimal=str(gap == 0), oa_infeasible='False',
                oa_objective='' if upper is None else str(upper),
                oa_bound='' if lower is None else str(lower),
                oa_gap='' if gap is None else str(gap))


class Netlib60(unittest.TestCase):
    def test_strict_improvement_without_a_new_optimum(self):
        base = [row('a')]
        self.assertFalse(audit.compare(base, base)['acceptance']['numerical_criteria_met'])
        tiny = F(1, 10**40)
        for candidate, expected_gap_change in ((row('a', lower=tiny), 'improved'),
                                               (row('a', upper=10-tiny), 'tied')):
            with self.subTest(candidate=candidate):
                study = audit.compare(base, [candidate])
                self.assertEqual(study['strictly_improved'], ['a'])
                self.assertFalse(study['changes']['optimal']['gained'])
                self.assertTrue(study['acceptance']['numerical_criteria_met'])
                self.assertTrue(study['acceptance']['independent_replay_required'])
                # A better point with a zero lower bound still has a 100% gap.
                self.assertTrue(study['common']['gap'][expected_gap_change])
        gained = audit.compare(base, [row('a', upper=7, lower=7)])
        self.assertEqual(gained['strictly_improved'], ['a'])
        self.assertEqual(gained['changes']['optimal']['gained'], ['a'])
        for key in ('objective', 'bound', 'gap'):
            self.assertEqual(gained['common'][key]['improved'], ['a'])

    def test_one_gain_cannot_offset_a_lost_proof_or_a_worse_endpoint(self):
        old = [row('a'), row('b'), row('c', 3, 3)]
        gain = row('a', lower=8)
        tiny = F(1, 10**40)
        for criterion, b, c in (
                ('retained_points', row('b', upper=None), old[2]),
                ('retained_bounds', row('b', lower=None), old[2]),
                ('retained_optima', old[1], row('c', upper=3, lower=2)),
                ('no_worse_objective', row('b', upper=10+tiny), old[2]),
                ('no_weaker_bound', row('b', lower=-tiny), old[2])):
            with self.subTest(criterion=criterion):
                study = audit.compare(old, [gain, b, c])
                self.assertFalse(study['acceptance']['criteria'][criterion])
                self.assertFalse(study['acceptance']['numerical_criteria_met'])
        for changed in (old[::-1], old[:-1], [dict(old[0], sha256='other'), *old[1:]]):
            with self.assertRaises(ValueError):
                audit.compare(old, changed)

    def test_writing_requires_complete_replay(self):
        errors = StringIO()
        with redirect_stderr(errors), self.assertRaises(SystemExit):
            audit.main(['--write'])
        self.assertIn('--write requires --replay', errors.getvalue())
        # Isolate the replay gate by supplying the same complete trial counts twice.
        fixture = json.loads((audit.c.PUBLIC/'netlib-v59-30s.json').read_bytes())
        for counts, missing in (([195], 'v59'), ([196, 195], 'v60')):
            with patch.object(audit, 'load', side_effect=lambda v: (v, fixture, [])), \
                    patch.object(audit.audit59, 'replay', side_effect=counts) as replay, \
                    self.assertRaisesRegex(ValueError, 'Incomplete replay ' + missing):
                audit.analyze(replay_proofs=True)
            self.assertEqual([call.args[0] for call in replay.call_args_list], ['v59','v60'][:len(counts)])

    def test_frozen_scope(self):
        with patch.object(audit, 'PIN', '0'*64), self.assertRaisesRegex(ValueError, 'Changed v60 protocol'):
            audit.expected()
        with patch.dict(audit.report.STANDARD, clear=True), self.assertRaisesRegex(ValueError, 'Unpublished'):
            audit.load(audit.CURRENT)

    def test_published_transitions(self):
        study = audit.analyze()
        self.assertEqual(study, json.loads((audit.OUT/'summary.json').read_bytes()))
        self.assertEqual((study['models'], study['wall_seconds'], study['baseline']), (98, 30, 'v59'))
        tables = {}
        for version in ('v59', 'v60'):
            with (audit.c.PUBLIC/f'netlib-{version}-30s.csv').open(newline='') as stream:
                tables[version] = rows = list(csv.DictReader(stream))
            self.assertEqual(len(rows), 98)
            self.assertEqual(study['certificates'][version],
                             sum(r['oa_status_'+i].startswith(('exact_', 'certified_'))
                                 for r in rows for i in ('1', '2')))
        gains = set(study['changes']['optimal']['gained'])
        for key, sign in (('objective', -1), ('bound', 1), ('gap', -1)):
            field = 'oa_' + key
            better = {a['name'] for a, b in zip(tables['v59'], tables['v60'], strict=True)
                      if a[field] and b[field] and sign * F(b[field]) > sign * F(a[field])}
            self.assertEqual(set(study['common'][key]['improved']), better)
            if key != 'gap':
                gains |= better
        self.assertEqual(study['strictly_improved'], sorted(gains))


if __name__ == '__main__':
    unittest.main()
