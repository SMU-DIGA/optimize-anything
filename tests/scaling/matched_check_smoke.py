"""Test a solver-independent MPS point check using a tiny model."""
from importlib.util import find_spec
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools/scaling'))
from matched_check import check_point
from matched_replay import audit_record, replay, validate


MPS = """NAME tiny
ROWS
 N obj
 E budget
 G minx
COLUMNS
 x obj 2 budget 1
 x minx 1
 y obj 3 budget 3
RHS
 rhs obj -7 budget 2
 rhs minx 0
BOUNDS
 LI b x 0
 UI b x 1
 UP b y 2
ENDATA
"""


@unittest.skipUnless(find_spec('highspy'), 'Requires the optional HiGHS MPS reader')
class MatchedCheck(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / 'tiny.mps'
        self.path.write_text(MPS)

    def test_fractional_point_and_objective_offset(self):
        point = {'y': '1/3', 'x': '1'}
        result = check_point(self.path, point, '10', '9')
        self.assertEqual(result, dict(checked_objective=10.0, reference_hit=False, max_violation=0.0))
        json.dumps(result, allow_nan=False)
        self.assertTrue(check_point(self.path, {'x': 0.0, 'y': 2/3}, 9.0, '9')['reference_hit'])

    def test_tolerance_and_reference_use_recomputed_cost(self):
        point = {'x': 1.0, 'y': '1/3'}
        result = check_point(self.path, point, 10.000001, '10.000002')
        self.assertEqual(result['max_violation'], 1e-6)
        self.assertIs(result['reference_hit'], False)
        self.assertIs(check_point(self.path, point, '10', '10.000001')['reference_hit'], True)
        with self.assertRaises(ValueError):
            check_point(self.path, point, '10.0000011', '10')

    def test_unrounded_rows_bounds_and_integrality(self):
        # Keep the answer within integer tolerance. Rounding before the row
        # check would conceal the actual 1.2e-6 equality residual.
        for x, y, objective in [(1.0000006, '0.333333533333333333', '10.0000018'),
                                (2, 0, 11), (0.5, 0.5, 9.5), (1, 0, 9), (1, 1, 12)]:
            with self.subTest(x=x, y=y), self.assertRaises(ValueError):
                check_point(self.path, {'x': x, 'y': y}, objective, 9)

    def test_reject_incomplete_or_nonfinite_values(self):
        valid = {'x': 1, 'y': '1/3'}
        for point in [{'x': 1}, {**valid, 'z': 0}, {'x': 1, 'z': 0},
                      *[dict(valid, y=v) for v in ('1/0', 'nan', float('inf'), None, True)]]:
            with self.subTest(point=point), self.assertRaises(ValueError):
                check_point(self.path, point, 10, 9)
        for objective, reference in [(float('nan'), 9), (10, '-inf')]:
            with self.assertRaises(ValueError):
                check_point(self.path, valid, objective, reference)

    def test_replay_keeps_rejected_points_and_netlib_precision(self):
        name = 'netlib-example'
        model = dict(reference='10.000004', reference_tolerance=5e-6, cols=2, rows=2)
        raw = {name: self.path.read_bytes()}
        base = dict(name=name, engine='copt', status='time_limit', cols=2, rows=2,
                    elapsed_s=9.8, objective=10.0)
        accepted = dict(base, point={'x': 1, 'y': '1/3'}, checked_objective=10.0,
                        reference_hit=True, max_violation=0.0)
        rejected = dict(base, point={'x': 1, 'y': 0}, reference_hit=False)
        with self.assertRaises(ValueError) as error:
            check_point(self.path, rejected['point'], 10, model['reference'])
        rejected['rejected'] = str(error.exception)
        for row in (accepted, rejected):
            audit_record(row, model, {})
        replay([accepted, rejected], {name: model}, raw)
        with self.assertRaises(ValueError):
            replay([dict(accepted, point=rejected['point'])], {name: model}, raw)
        with self.assertRaises(ValueError):
            replay([dict(rejected, point=accepted['point'])], {name: model}, raw)


class MatchedJournal(unittest.TestCase):
    journal = ROOT / 'docs/scaling/commercial/matched.jsonl'

    def test_published_schedule_and_detected_changes(self):
        meta, records = validate(self.journal)
        self.assertEqual(len(records), 4 * 4 * len(meta['models']))
        with TemporaryDirectory() as tmp:
            target = Path(tmp) / 'altered.jsonl'
            for change in (lambda rows: rows.pop(),
                           lambda rows: rows.append(rows[-1]),
                           lambda rows: rows[1].update(order=2),
                           lambda rows: rows[0].update(threads=2),
                           lambda rows: rows[0].update(reserve_s=0),
                           lambda rows: rows[0]['sha256'].update(worker='not-a-digest'),
                           lambda rows: rows[0]['models']['neos5'].update(source_sha256='0' * 64),
                           lambda rows: rows[0]['models']['neos5'].update(mps_sha256='1' * 64)):
                rows = [json.loads(line) for line in self.journal.read_text().splitlines()]
                change(rows)
                target.write_text('\n'.join(map(json.dumps, rows)))
                with self.assertRaises(ValueError):
                    validate(target)

    def test_budget_and_unscored_outcomes(self):
        base = dict(engine='highs', status='wall_limit', elapsed_s=10.03)
        audit_record(base, {}, {})
        audit_record(dict(base, status='time_limit', elapsed_s=9.9), {}, {})
        audit_record(dict(base, status='import_error', elapsed_s=0.1), {}, {})
        for row in [dict(base, elapsed_s=3), dict(base, status='time_limit'),
                    dict(base, objective=2), dict(base, reference_hit=False),
                    dict(base, status='optimal', elapsed_s=1, cols=1, rows=1)]:
            with self.assertRaises(ValueError):
                audit_record(row, dict(cols=1, rows=1), {})

    def test_unverified_reference_or_inconsistent_certificate(self):
        model = dict(cols=1, rows=1, reference='1', reference_tolerance=1e-6)
        row = dict(name='example', engine='v3', status='iteration_limit', elapsed_s=1.3,
                   point={'x': '1'}, objective='1', checked_objective=1.0, max_violation=0.0,
                   reference_hit=True, claim='exact_feasible', converted_sha256='0' * 64,
                   proof_sha256='1' * 64)
        converted = {}
        audit_record(row, model, converted)
        for edit in [dict(reference_hit=False), dict(checked_objective=1.1), dict(max_violation=1e-5),
                     dict(converted_sha256='f' * 64), dict(claim='exact_integer_optimal'),
                     dict(point={}), dict(rejected='invalid'), dict(bound=2)]:
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                audit_record({**row, **edit}, model, converted)


if __name__ == '__main__':
    unittest.main()
