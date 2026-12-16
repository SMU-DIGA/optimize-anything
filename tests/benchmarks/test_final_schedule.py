"""Offline checks of all single-mode PSPLIB group and replicate identities."""
from collections import Counter
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase, main
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from tools.benchmarks import final_schedule as ps


class SchedulingRoster(TestCase):
    def test_full_grid_and_proven_counts(self):
        rows = ps.catalog()
        self.assertEqual(sum(int(r['bytes']) for r in rows),15_511_766)
        self.assertEqual(len({r['sha256'] for r in rows}),2040)
        self.assertEqual(Counter(r['reference_kind'] for r in rows),dict(optimal=1327,feasible=713))
        for n, groups, solved in [(30,48,480),(60,48,382),(90,48,375),(120,60,90)]:
            subset = [r for r in rows if r['suite']==f'psplib-j{n}']
            self.assertEqual([r['name'] for r in subset],
                             [f'j{n}{a}_{b}' for a in range(1,groups+1) for b in range(1,11)])
            self.assertEqual(sum(r['reference_kind']=='optimal' for r in subset),solved)
            for row in subset:
                self.assertTrue(row['source'].endswith('#'+row['name']+'.sm'))
                self.assertEqual((row['family'],row['sense'],row['format']),('rcpsp','min','sm'))
        by_name = {r['name']:r for r in rows}
        self.assertEqual(by_name['j1201_1']['reference_kind'],'feasible')
        self.assertEqual(by_name['j12018_3']['reference_kind'],'optimal')
        self.assertEqual(by_name['j12018_3']['reference'],'100')

    def test_missing_or_duplicate_references(self):
        with self.assertRaisesRegex(ValueError,'Repeated'):
            ps._table(b'  3  4   81\n  3  4   82\n')
        with patch.object(ps,'_references',return_value={}):
            with self.assertRaisesRegex(ValueError,'Missing'):
                list(ps.iter_models(suites=['psplib-j90']))
        with self.assertRaisesRegex(ValueError,'Unknown'):
            list(ps.iter_models(suites=['psplib-j100']))

    def test_changed_files_rejected(self):
        with TemporaryDirectory() as temp:
            bad = Path(temp)/'j60.sm.zip'
            bad.write_bytes(b'invalid zip')
            with patch.object(ps,'CACHE',Path(temp)), self.assertRaisesRegex(ValueError,'source'):
                ps._source(bad.name,False)
            with self.assertRaisesRegex(ValueError,'manifest'):
                ps.catalog(bad)

    def test_no_extra_or_omitted_member(self):
        with patch.object(ps,'_read',return_value=[]), self.assertRaises(ValueError):
            list(ps.iter_models(suites=['psplib-j120']))


if __name__ == '__main__':
    main()
