"""Offline checks for the MPS development panel, using small local fixtures."""
from collections import Counter
import csv
import gzip
from io import BytesIO
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.benchmarks import feedback_mps as panel, final_catalog, final_or, lp, mip
from tools.benchmarks.peers import digest


class FeedbackMPS(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for module, folder in ((lp, 'lp'), (mip, 'mip'), (final_or, 'or')):
            change = patch.object(module, 'CACHE', self.root / folder)
            change.start()
            self.addCleanup(change.stop)

    def test_roster_is_offline_and_spans_all_mps_suites(self):
        cases = panel.cases()
        self.assertEqual(Counter(c['track'] for c in cases),
                         {'lp': 3, 'milp': 6, 'knapsack': 3, 'assignment': 2,
                          'facility': 2, 'set-cover': 2})
        self.assertEqual(len({c['sha256'] for c in cases}), 18)
        self.assertEqual({c['suite'] for c in cases},
                         {s for t in final_catalog.MPS for s in final_catalog.TRACKS[t][1]})
        for c in cases:
            self.assertEqual(set(c), {'track', 'name', 'suite', 'sha256', 'reason',
                                      'reference_kind', 'reference', 'format', 'sense'})
            self.assertEqual((c['format'], c['sense']), ('mps', 'min'))
            self.assertTrue(c['reason'].endswith('.'))
        self.assertEqual(list(self.root.iterdir()), [])

    def test_linear_outcomes_match_the_archived_baseline(self):
        cases = panel.cases()
        for track, archive, statuses in (
            ('lp', 'netlib', {'exact_optimal', 'no_claim'}),
            ('milp', 'miplib', {'exact_integer_optimal', 'exact_infeasible', 'exact_feasible',
                                'certified_lower_bound', 'certified_global_gap', 'rejected'}),
        ):
            with (final_catalog.PUBLIC / (archive + '-v57-30s.csv')).open() as source:
                rows = {r['sha256']: r for r in csv.DictReader(source)}
            for repeat in ('1', '2'):
                self.assertEqual({rows[c['sha256']]['oa_status_' + repeat]
                                  for c in cases if c['track'] == track}, statuses)

    def test_fetch_individual_sources_and_stage_offline(self):
        items, sources = [], {}
        for name, track in [('afiro', 'lp'), ('stocfor3', 'lp'), ('ex9', 'milp')]:
            raw = ('NAME ' + name + '\nENDATA\n').encode()
            row = next(r for r in final_catalog.catalog(track) if r['name'] == name)
            row.update(sha256=digest(raw), bytes=str(len(raw)))
            url = row['source'] if track == 'lp' else mip.HOST + 'WebData/instances/ex9.mps.gz'
            sources[url] = gzip.compress(raw) if url.endswith('.gz') else raw
            items.append((dict(name=name, sha256=row['sha256']), row))
        with patch.object(panel, '_selected', return_value=items), \
                patch.object(lp, 'urlopen', side_effect=lambda url, timeout: BytesIO(sources[url])) as fetch:
            output = self.root / 'out'
            with self.assertRaises(FileNotFoundError):
                panel.stage(panel.cases(), output)
            fetch.assert_not_called()
            self.assertEqual(panel.prepare(), 3)
            self.assertEqual(fetch.call_count, 3)
            self.assertEqual(panel.prepare(download=False), 3)
            panel.stage(reversed(panel.cases()), output)
            self.assertEqual(fetch.call_count, 3)
            for case, _ in items:
                path = output / (case['sha256'] + '.mps')
                self.assertEqual(digest(path.read_bytes()), case['sha256'])
            with self.assertRaises(FileExistsError):
                panel.stage(panel.cases(), output)

    def test_bad_download_or_cached_input_is_never_published(self):
        row = next(r for r in final_catalog.catalog('lp') if r['name'] == 'afiro')
        with patch.object(lp, 'urlopen', return_value=BytesIO(gzip.compress(b'changed'))):
            with self.assertRaisesRegex(ValueError, 'Changed MPS'):
                panel._read(row, download=True)
        path = lp.CACHE / 'afiro.mps'
        self.assertFalse(path.exists())
        path.write_bytes(b'x' * int(row['bytes']))
        output = self.root / 'out'
        with self.assertRaisesRegex(ValueError, 'Changed MPS'):
            panel.stage(panel.cases()[:1], output)
        self.assertEqual(list(output.iterdir()), [])

    def test_or_library_checks_original_and_conversion(self):
        source = b'1 2 1 4 4 3 1 1 1\n'
        file = final_or.CACHE / 'source' / 'mknap1.txt'
        file.parent.mkdir(parents=True)
        file.write_bytes(source)
        with patch.dict(final_or.PINS, mknap1=digest(source)):
            row, raw = next(final_or._convert('or-mknap1', 'mknap1', {}))
            self.assertEqual(panel._read(row), raw)
            with self.assertRaisesRegex(ValueError, 'Changed OR-Library conversion'):
                panel._read(dict(row, reference='-7'))
            file.write_bytes(source + b' ')
            with self.assertRaisesRegex(ValueError, 'Changed local OR-Library source'):
                panel._read(row)

    def test_case_identity_is_checked_before_reading_sources(self):
        case = panel.cases()[0]
        with patch.object(panel, '_read') as read:
            for modified in (dict(case, reference='0'), dict(case, sha256='../wrong')):
                with self.assertRaisesRegex(ValueError, 'modified MPS case'):
                    panel.stage([modified], self.root)
            read.assert_not_called()


if __name__ == '__main__':
    unittest.main()
