"""Recompute fresh Netlib counts and check the geometry of both SVGs."""
import csv
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import unittest
from xml.etree import ElementTree as ET

# Keep the local chart script distinct from the optional coverage package.
spec = spec_from_file_location('netlib_plot', Path(__file__).resolve().parents[2] /
                               'tools/benchmarks/coverage.py')
chart = module_from_spec(spec)
spec.loader.exec_module(chart)


class Coverage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with (chart.PUBLIC/'results.csv').open(newline='') as stream:
            cls.data = list(csv.DictReader(stream))
        with (chart.PUBLIC/'lp.csv').open(newline='') as stream:
            cls.manifest = list(csv.DictReader(stream))

    def test_count_only_paired_fresh_lps(self):
        counts = chart.groups(self.data, self.manifest)
        self.assertEqual(counts, [[10, 6, 8], [9, 3, 7], [22, 0, 8], [13, 0, 0], [17, 0, 0]])
        self.assertEqual(chart.groups(reversed(self.data), self.manifest), counts)
        self.assertEqual([sum(r[i] for r in counts) for i in range(3)], [71, 9, 23])

    def test_membership_and_failed_attempts(self):
        fresh = [r for r in self.data if r['family'] == 'lp' and r['split'] == 'fresh']
        failure = next(r for r in fresh if r['proved'] == '0')
        rest = [r for r in fresh if r is not failure]
        with self.assertRaisesRegex(ValueError, 'Incomplete'):
            chart.groups(rest, self.manifest)
        for edits in (dict(scope='outside_dimensions'), dict(proved=''), dict(sha256='bad'),
                      dict(engine='unpaired'), dict(variables='1')):
            with self.subTest(edits=edits), self.assertRaises(ValueError):
                chart.groups([*rest, dict(failure, **edits)], self.manifest)
        with self.assertRaises(ValueError):
            chart.groups([*fresh, failure], self.manifest)
        with self.assertRaisesRegex(ValueError, 'empty range'):
            chart.groups([dict(r, variables='512') for r in fresh],
                         [dict(r, variables='512') for r in self.manifest])

    def test_exact_labels_and_proportional_heights(self):
        counts = chart.groups(self.data, self.manifest)
        for lang, filename in chart.OUTPUTS.items():
            raw = (chart.PUBLIC/filename).read_bytes()
            self.assertEqual(raw, chart.render(counts, lang))
            svg = ET.fromstring(raw)
            self.assertEqual(svg.get('lang'), lang)
            self.assertEqual(svg.get('role'), 'img')
            bars = svg.findall('.//{*}g[@data-engine]')
            self.assertEqual(len(bars), 10)
            for i, group in enumerate(bars):
                n, *scores = counts[i//2]
                score = scores[i%2]
                self.assertEqual(group.get('data-engine'), ('v6', 'v9')[i%2])
                self.assertEqual([t.text for t in group.findall('{*}text')], [f'{score}/{n}'])
                bar = group.find('{*}rect')
                if score:
                    height = float(bar.get('height'))
                    self.assertAlmostEqual(height, 212*score/n, places=3)
                    self.assertAlmostEqual(height+float(bar.get('y')), 340, places=3)
                else:
                    self.assertIsNone(bar)
                    self.assertIsNotNone(group.find('{*}path'))


if __name__ == '__main__':
    unittest.main()
