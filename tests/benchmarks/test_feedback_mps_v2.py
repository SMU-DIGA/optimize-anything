"""Offline checks for the stratified MPS panel. No solver or model cache needed."""
from collections import Counter
import csv
import gzip
from io import BytesIO
from itertools import product
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.benchmarks import feedback_mps, feedback_mps_v2 as panel, final_catalog, lp, mip
from tools.benchmarks.peers import digest


class FeedbackMPSV2(unittest.TestCase):
    def test_splits_and_identity_without_source_cache(self):
        with patch.object(feedback_mps, '_read', side_effect=AssertionError):
            cases = panel.cases()
        self.assertEqual(len(cases), 54)
        self.assertEqual(len({c['sha256'] for c in cases}), 54)
        self.assertEqual(len({c['sha256'] for c in feedback_mps.cases()}
                             & {c['sha256'] for c in cases}), 16)
        self.assertEqual({c['name'] for c in cases if c['boundary']},
                         {'capa-8000', 'neos-4300652-rahue'})
        for track in final_catalog.MPS:
            selected = [c for c in cases if c['track'] == track]
            expected = {'lp': (3, 3, 3), 'milp': (4, 6, 8), 'knapsack': (3, 3, 3)}
            bands = ('small', 'medium', 'large')
            self.assertEqual(Counter(c['size_band'] for c in selected),
                             dict(zip(bands, expected.get(track, (2, 2, 2)))))
            self.assertEqual({c['size_band'] for c in selected if not c['boundary']}, set(bands))
            self.assertEqual({c['difficulty'] for c in selected}, {'easy', 'medium', 'hard'})
            roster = {r['name']: r for r in final_catalog.catalog(track)}
            for case in selected:
                row = roster[case['name']]
                for key in ('suite', 'sha256', 'sense', 'format', 'reference_kind', 'reference'):
                    self.assertEqual(case[key], row[key])
                self.assertTrue(case['reason'])

    def test_linear_dimensions(self):
        for track, roster in [('lp', lp.catalog()), ('milp', mip.catalog())]:
            dims = {r['sha256']: (int(r['variables']), int(r['constraints'])) for r in roster}
            for c in panel.cases():
                if c['track'] == track:
                    n, m = dims[c['sha256']]
                    self.assertEqual(c['size'], f'{n} vars × {m} rows')

    def test_searchable_upper_quartile(self):
        with (final_catalog.PUBLIC / 'miplib-v57-30s.csv').open() as archive:
            baseline = {r['sha256']: r for r in csv.DictReader(archive)}
        widths = {r['sha256']: int(r['variables']) for r in mip.catalog()}
        large = 0
        for case in panel.cases():
            if case['track'] != 'milp':
                continue
            row = baseline[case['sha256']]
            n = widths[case['sha256']]
            for repeat in ('1', '2'):
                rejected = row['oa_status_' + repeat] in ('rejected', 'unsupported_size')
                self.assertEqual(rejected, case['boundary'])
            if case['size_band'] == 'large' and not case['boundary'] and n > 40000:
                self.assertGreaterEqual(sum(v <= n for v in widths.values()), 0.75 * len(widths))
                large += 1
        self.assertGreaterEqual(large, 5)

    def test_packing_grid_and_capacity_rotation(self):
        entries = panel.SELECTION['knapsack']
        self.assertEqual({(n, m) for _, n, m, *_ in entries},
                         set(product((100, 250, 500), (5, 10, 30))))
        for name, n, m, *_ in entries:
            source, _ = name.removeprefix('mknapcb').split('-')
            group = int(source) - 1
            self.assertEqual((n, m), ((100, 250, 500)[group % 3], (5, 10, 30)[group // 3]))
        for field in (1, 2):
            self.assertEqual(len({(entry[field], (int(entry[0].split('-')[1]) - 1) // 10)
                                  for entry in entries}), 9)

    def test_prepare_fetches_only_the_requested_files_and_keeps_stage_offline(self):
        raw = b'NAME INPUT\nROWS\n N COST\nENDATA\n'
        case, row = next((c, r) for c, r in panel._selected() if c['name'] == 'nw04')
        case = dict(case, sha256=digest(raw))
        row = dict(row, sha256=digest(raw), bytes=str(len(raw)))
        with TemporaryDirectory() as tmp, patch.object(mip, 'CACHE', Path(tmp) / 'cache'), \
                patch.object(panel, '_selected', return_value=[(case, row)]), \
                patch.object(lp, 'urlopen', return_value=BytesIO(gzip.compress(raw))) as fetch:
            with self.assertRaises(FileNotFoundError):
                panel.prepare(download=False)
            fetch.assert_not_called()
            self.assertEqual(panel.prepare(), 1)
            self.assertEqual(panel.prepare(download=False), 1)
            panel.stage([case], tmp)
            fetch.assert_called_once_with(mip.HOST + 'WebData/instances/nw04.mps.gz', timeout=120)
            self.assertEqual((Path(tmp) / (digest(raw) + '.mps')).read_bytes(), raw)
            with self.assertRaises(FileExistsError):
                panel.stage([case], tmp)
            with self.assertRaisesRegex(ValueError, 'modified MPS case'):
                panel.stage([dict(case, boundary=True)], tmp)


if __name__ == '__main__':
    unittest.main()
