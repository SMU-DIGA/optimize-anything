"""Check component accounting and tamper rejection on the six v53 knapsacks."""
import gzip
from pathlib import Path
import sys
from unittest import TestCase

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.benchmarks import ablation54 as study


class PackingComponents(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.blob = (study.PUBLIC/study.JOURNAL).read_bytes()

    def test_frozen_report(self):
        self.assertEqual(study.digest(self.blob), study.ARCHIVE)
        files = study.report(self.blob)
        for name, data in files.items():
            self.assertEqual((study.PUBLIC/name).read_bytes(), data)
        summary = study.decode(files['ablation.json'])
        self.assertEqual((summary['models'],summary['trials']), (6,24))
        methods = summary['methods']
        self.assertEqual([methods[k]['optimal'] for k in ('v53', *study.STAGES)], [0,0,0,6,6])
        self.assertEqual([methods[k]['matches_reference'] for k in ('v53', *study.STAGES)], [2,2,6,6,6])
        self.assertEqual([methods[k]['visits'] for k in ('scan','combined')], [218405,154390])
        for row in summary['rows']:
            self.assertEqual(row['combined_profit'], row['scan_bound'])
            self.assertEqual(row['primal_profit'], row['combined_profit'])
            self.assertEqual(row['root_bound'], row['primal_bound'])
            self.assertLessEqual(row['combined_visits'], row['scan_visits'])

    def test_reject_missing_or_changed_records(self):
        lines = gzip.decompress(self.blob).splitlines()
        with self.assertRaisesRegex(ValueError, 'Missing trial'):
            study.report(gzip.compress(b'\n'.join(lines[:-1])))
        case = next(study.models(None))
        for field, value in [('start_profit',1), ('visits',study.core54.MAX_VISITS+1), ('profit_bound',0)]:
            record = study.decode(lines[0])
            record['records']['combined']['stats'][field] = value
            with self.assertRaisesRegex(ValueError,'Invalid scan accounting'):
                study.audit(record,*case)
        record = study.decode(lines[0])
        record['records']['scan']['proof']['evidence']['cuts']['weights'][0] = '0'
        with self.assertRaisesRegex(ValueError,'Different search prices'):
            study.audit(record,*case)
        record = study.decode(lines[0])
        record['records']['root']['proof']['sha256'] = '0'*64
        with self.assertRaisesRegex(ValueError,'Changed identity'):
            study.audit(record,*case)
