"""Offline consistency of full-track journals, reader groups and changed outcomes."""
import json
from pathlib import Path
import unittest
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.benchmarks import audit56 as audit, final_catalog as c, final_report as report, reader56


class Miplib56(unittest.TestCase):
    def test_archives_and_outcomes(self):
        reader56.published()
        rows = c.catalog('milp')
        stats = json.loads((audit.OUT/'summary.json').read_bytes())
        self.assertEqual(stats['archives'], {k: report.MIPLIB_ARCHIVES[k] for k in audit.RUNS})
        self.assertEqual(stats['reader_sha256'], reader56.PIN)
        self.assertEqual(stats['protocol'], c.VERSION)
        results = {}
        for key in audit.RUNS:
            stem = c.PUBLIC/('miplib-'+key)
            meta = json.loads(stem.with_suffix('.json').read_bytes())
            self.assertEqual(meta['archive_sha256'], stats['archives'][key])
            self.assertEqual(meta['trials'], 960)
            self.assertFalse(meta['review_required'])
            self.assertNotIn('invalid_proof', meta['results']['oa']['trial_status'])
            results[key] = audit.read_table(stem.with_suffix('.csv'), rows)
        reader = audit.read_table(audit.OUT/'reader.csv', rows)
        expected = audit.compare(rows, results, reader)
        for key in expected:
            self.assertEqual(stats[key], expected[key])
        self.assertEqual(sum(group['models'] for group in expected['groups'].values()), 240)
        self.assertEqual(set(stats['exclusion']), {r['name'] for r in reader if r['cover_le128']=='1'})
        for entries in stats['exclusion'].values():
            self.assertEqual([e['repeat'] for e in entries], [0,1])
            for entry in entries:
                self.assertEqual(entry['claim'], 'exact_integer_optimal')
                self.assertEqual(entry['price_claim'], 'certified_global_gap')
                self.assertEqual(entry['certified_bound'], entry['objective'])
        with self.assertRaises(ValueError):
            report.report('lp', c.PUBLIC/'miplib-v56.jsonl.xz', replay=False)
        with self.assertRaises(ValueError):
            report.report('milp', report.NETLIB, replay=False)

    def test_package_repeat(self):
        first, repeat = (json.loads((c.PUBLIC/f'miplib-{k}.json').read_bytes())
                         for k in ('v56', 'v56-package'))
        self.assertEqual(repeat['archive_sha256'], report.MIPLIB_ARCHIVES['v56-package'])
        self.assertEqual(repeat['protocol'], c.VERSION)
        self.assertEqual((repeat['models'], repeat['trials']), (240, 960))
        self.assertFalse(repeat['review_required'])
        self.assertNotIn('invalid_proof', repeat['results']['oa']['trial_status'])
        self.assertNotEqual(first['meta'].pop('binary_sha256'), repeat['meta'].pop('binary_sha256'))
        self.assertEqual(first['meta'], repeat['meta'])

    def test_replay_input_limit(self):
        def row(data):
            return {'sha256': c.digest(data), 'bytes': str(len(data))}
        data = b'x' * ((16 << 20) + 1)
        self.assertIs(report.model_bytes(data, row(data)), data)
        with self.assertRaisesRegex(ValueError, 'input size limit'):
            report.model_bytes(data, dict(row(data), bytes=str((64 << 20)+1)))


if __name__ == '__main__':
    unittest.main()
