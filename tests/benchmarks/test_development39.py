"""The published development comparison can be recounted without solvers or MPS files."""
from collections import Counter
import csv
import gzip
import io
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.benchmarks import development39 as study


class Development(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.blob = (study.PUBLIC / study.JOURNAL).read_bytes()
        cls.raw = gzip.decompress(cls.blob)
        cls.lines = cls.raw.splitlines(keepends=True)

    def test_tables_are_reproducible_and_use_all_three_attempts(self):
        files = study.report(self.blob)
        for name, raw in files.items():
            self.assertEqual((study.PUBLIC / name).read_bytes(), raw)
        summary = study.decode(files[study.SUMMARY])
        self.assertTrue(summary['development_only'])
        self.assertEqual((summary['models'], summary['known'], summary['trials']), (55, 50, 495))
        rows = list(csv.DictReader(io.StringIO(files[study.TABLE].decode())))
        self.assertEqual(len({r['name'] for r in rows}), 55)
        known = [r for r in rows if r['reference'] == 'opt']
        self.assertEqual(len(known), 50)
        for engine, points, quality in [('v38', 39, 9), ('v39', 41, 16), ('highs', 46, 22)]:
            stats = summary[engine]
            self.assertEqual((stats['point'], stats['quality']), (points, quality))
            for field, count in [('point', 'points'), ('quality', 'quality_runs'), ('dual', 'dual_runs')]:
                flags = [r[engine + '_' + field] == '1' for r in known]
                self.assertEqual(flags, [r[engine + '_' + count] == '3' for r in known])
                self.assertEqual(sum(flags), stats[field])

    def test_no_missing_versions_or_certificates(self):
        records = list(map(study.decode, self.lines))
        counts = Counter((r['engine'], r['repeat']) for r in records)
        self.assertEqual(counts, {(e, i): 55 for e in ('v38', 'v39', 'highs') for i in range(3)})
        self.assertEqual(sum(r['proof'] is not None for r in records), 330)
        for r in records:
            if r['engine'] == 'highs':
                self.assertIsNone(r['proof'])
            else:
                self.assertEqual(r['proof']['sha256'], r['sha256'])

    def test_damaged_or_reordered_archive_is_rejected(self):
        with self.assertRaisesRegex(ValueError, 'Incomplete development journal'):
            study.audit(b''.join(self.lines[:-1]))
        swapped = self.lines.copy()
        swapped[1], swapped[2] = swapped[2], swapped[1]
        with self.assertRaisesRegex(ValueError, 'trial order'):
            study.audit(b''.join(swapped))
        row = study.decode(self.lines[0])
        row['proof']['sha256'] = '0' * 64
        changed = study.encode(row) + b'\n' + b''.join(self.lines[1:])
        with self.assertRaisesRegex(ValueError, 'misassigned'):
            study.audit(changed)
        with self.assertRaisesRegex(ValueError, 'Frozen source changed'):
            study.report(gzip.compress(changed))


if __name__ == '__main__':
    unittest.main()
