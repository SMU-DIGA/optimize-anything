"""Offline tests of the separate residual-sum argument, without the public MPS."""
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools/scaling'))
import miplib_residual_audit as audit


def fixture(coefficients=(2, 4, 4)):
    lines = ['NAME ' + audit.NAME, 'ROWS', ' E row', ' N MINIMIZE', 'COLUMNS',
             ' s MINIMIZE 1 row 1', " M 'MARKER' 'INTORG'"]
    lines.extend(f' x{i} row {a}' for i, a in enumerate(coefficients))
    lines.extend([" M 'MARKER' 'INTEND'", 'RHS', ' RHS row 3', 'BOUNDS'])
    lines.extend(f' UP bnd x{i} 1' for i in range(len(coefficients)))
    return ('\n'.join(lines + ['ENDATA']) + '\n').encode()


class TestResidualAudit(unittest.TestCase):
    def setUp(self):
        self.point = dict(s=1, x0=1, x1=0, x2=0)

    def test_complements_and_duplicates(self):
        result = audit.audit(fixture(), self.point)
        self.assertEqual((result['left_subsets'], result['right_subsets']), (2, 4))
        self.assertEqual(result['zero_cost_hits'], 0)
        self.assertEqual(result['optimal_value'], result['lower_bound'])
        point = dict(self.point, x3=0)
        result = audit.audit(fixture((2, 2, 4, 4)), point)
        self.assertEqual((result['left_subsets'], result['distinct_left_sums']), (4, 3))

    def test_reject_better_complement(self):
        # Feasible cost one is insufficient if a pair of halves can hit three.
        with self.assertRaisesRegex(ValueError, 'zero-cost'):
            audit.audit(fixture((2, 1, 4)), self.point)

    def test_reject_invalid_assumptions(self):
        raw = fixture()
        for before, after in ((b'E row', b'L row'), (b'row 2', b'row 2.5'),
                              (b's MINIMIZE 1', b's MINIMIZE -1'), (b'x1 1', b'x1 2'),
                              (b'x0 row 2', b'x0 row 2 MINIMIZE 1')):
            with self.subTest(before=before), self.assertRaises(ValueError):
                audit.structure(raw.replace(before, after))
        with self.assertRaisesRegex(ValueError, 'dimension'):
            audit.structure(fixture([1] * (audit.MAX_BITS + 1)))

    def test_modified_source(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            (path / (audit.NAME + '.mps.gz')).write_bytes(b'corrupted')
            with self.assertRaisesRegex(ValueError, 'hash'):
                audit.source(path)

    def test_modified_witness_or_record(self):
        raw = fixture()
        for change in (dict(x1=1), dict(x0=2), dict(s=-1), dict(x1=False), dict(extra=0)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                audit.audit(raw, self.point | change)
        model = audit.imported(raw)
        bundle = dict(schema_version=2, model=model, feasible_solution=['1', '1', '0', '0'])
        record = dict(instance=audit.NAME, source_sha256=audit.PIN, mps_sha256=audit.digest(raw),
                      point=self.point, independent_audit=audit.audit(raw, self.point),
                      checker_claim='exact_feasible', input_sha256=audit.digest(audit.encode(model)),
                      bundle_sha256=audit.digest(audit.encode(bundle)))
        audit.verify(raw, record)
        for change in (dict(bundle_sha256='bad'), dict(mps_sha256='bad'),
                       dict(checker_claim='exact_integer_optimal'),
                       dict(independent_audit=record['independent_audit'] | {'zero_cost_hits': 1})):
            with self.subTest(change=change), self.assertRaises(ValueError):
                audit.verify(raw, record | change)


if __name__ == '__main__':
    unittest.main()
