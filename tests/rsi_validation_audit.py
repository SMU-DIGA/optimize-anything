"""Corrupt a journal row or a proof and require the validation audit to fail."""
import csv
import gzip
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools/rsi'))
import validation_scale as scale
import validation_scale_audit as audit


class JournalAudit(unittest.TestCase):
    def test_reordered_or_missing_runs(self):
        lines = (scale.PUBLIC/'scale.csv').read_text().splitlines(keepends=True)
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/'partial.csv'
            for broken in (lines[:2], [lines[0], lines[2], lines[1]], [*lines[:2], lines[1]]):
                path.write_text(''.join(broken))
                with self.assertRaises(ValueError):
                    audit.read_trials(path)

    def test_checked_outcomes_and_deadlines(self):
        with (scale.PUBLIC/'scale.csv').open() as f:
            row = next(csv.DictReader(f))
        key, slot = next(scale.design())
        model, optimum = scale.make(*key)
        h = scale.digest(scale.encode(model))
        audit.audit_row(row, key, slot, h, optimum)
        for edit in (dict(solve_us='500001'), dict(check_us='1000001'), dict(model_sha256='0'*64),
                     dict(outcome='timeout'), dict(objective=str(scale.F(optimum) + 1)),
                     dict(bundle_sha256=''), dict(outcome='exact_infeasible')):
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                audit.audit_row({**row, **edit}, key, slot, h, optimum)
        self.assertEqual(audit.cost_us(dict(row, outcome='exact_feasible')), 1000000)
        self.assertEqual(audit.cost_us(dict(row, outcome='timeout')), 1000000)

    def test_substituted_proofs(self):
        key, _ = next(scale.design())
        with gzip.open(scale.PUBLIC/audit.PROOFS, 'rb') as src:
            h, bundle = scale.run.decode_json(src.readline())
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            with gzip.open(root/audit.PROOFS, 'wb') as dest:
                dest.write(scale.encode([h, dict(bundle, schema_version=-1)])+b'\n')
            with self.assertRaisesRegex(ValueError, 'Proof does not belong'):
                audit.replay(root, {h: (key, 'exact_optimal', '0')}, None)


if __name__ == '__main__':
    unittest.main()
