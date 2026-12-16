"""Negative checks for the offline COPT and HiGHS comparison."""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools/benchmarks'))
import gap_audit
import gap_copt
import peers


class GapAudit(unittest.TestCase):
    def test_reference_coverage(self):
        refs = gap_audit.targets()
        self.assertEqual(sum(f == 'lp' for f, _ in refs), 92)
        self.assertEqual(sum(f == 'mip' for f, _ in refs), 95)
        self.assertEqual(sum(v is None for v in refs.values()), 3)

    def test_incomplete_or_reassigned_trial(self):
        lines = (gap_copt.PUBLIC / 'copt.jsonl').read_bytes().splitlines(keepends=True)
        changed = peers.encode(dict(peers.decode(lines[0]), sha256='0' * 64)) + b'\n'
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            meta = 'copt-run.json'
            (root / meta).write_bytes((gap_copt.PUBLIC / meta).read_bytes())
            for trials in (lines[:-1], [changed, *lines[1:]], [lines[1], lines[0], *lines[2:]]):
                (root / 'copt.jsonl').write_bytes(b''.join(trials))
                with self.assertRaises(ValueError):
                    gap_audit.audit('copt', root)

    def test_license_refusal_contains_no_solution(self):
        model = dict(family='mip', name='m', variables=3, constraints=2)
        refusal = dict(dict.fromkeys(gap_copt.FIELDS), status='license_limit', elapsed_s=0.1,
                       cols=3, rows=2, integer=True)
        gap_audit.check_result(model, 'copt', refusal, {})
        for engine, fields in [('highs', {}), ('copt', dict(objective=0)), ('copt', dict(bound=0))]:
            with self.assertRaises(ValueError):
                gap_audit.check_result(model, engine, dict(refusal, **fields), {})

    def test_bound_and_timing_consistency(self):
        model = dict(family='mip', name='m', variables=3, constraints=2)
        point = dict(status='time_limit', cols=3, rows=2, integer=True, elapsed_s=9.6,
                     nodes=80, first_s=1, target_s=2, proof_s=None, objective=100, bound=99)
        anchors = {('mip', 'm'): 99.5}
        gap_audit.check_result(model, 'highs', point, anchors)
        for fields in [dict(objective=99.4), dict(bound=99.6), dict(proof_s=3), dict(nodes=-1),
                       dict(target_s=None), dict(target_s=0.5), dict(first_s=-1), dict(elapsed_s=11),
                       dict(objective=float('nan')), dict(bound=float('inf'))]:
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                gap_audit.check_result(model, 'highs', dict(point, **fields), anchors)
