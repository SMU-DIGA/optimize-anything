"""Check published X-set figure data, coordinates and reproducibility offline."""
import json
from math import log10
from pathlib import Path
import sys
import unittest
import xml.etree.ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.benchmarks.cvrp import plot


class CvrpPlotTests(unittest.TestCase):
    def setUp(self):
        self.summary = json.loads((plot.PUBLIC / 'summary.json').read_bytes())

    def test_published_medians_and_scales(self):
        for lang, filename in plot.OUTPUTS.items():
            raw = (plot.PUBLIC / filename).read_bytes()
            self.assertEqual(raw, plot.render(self.summary, lang))
            root = ET.fromstring(raw)
            self.assertEqual(root.get('lang'), lang)
            self.assertEqual(root.get('viewBox'), '0 0 900 470')
            labels = [t.text for t in root.findall('.//{*}text')]
            for row in self.summary['bins']:
                self.assertEqual(labels.count(f"n = {row['models']}"), 2)
            self.assertIn('同为 4.69%' if lang == 'zh-CN' else 'Both 4.69%', labels)
            for method in plot.METHODS:
                lines = root.findall(f".//{{*}}g[@data-method='{method}']/{{*}}polyline")
                self.assertEqual(len(lines), 2)
                for i, line in enumerate(lines):
                    points = line.get('points').split()
                    for point, row in zip(points, self.summary['bins'], strict=True):
                        stats = row['methods'][method]
                        height = (log10(stats['median_ms']/2)/2 if i
                                  else (stats['median_gap_pct']-3.5)/2.5)
                        self.assertAlmostEqual(float(point.split(',')[1]), 340-163*height, places=2)

    def test_no_partial_groups(self):
        self.summary['bins'].pop()
        with self.assertRaisesRegex(ValueError, '100 X instances'):
            plot.render(self.summary, 'en')

    def test_reject_missing_or_invisible_data(self):
        stats = self.summary['bins'][0]['methods']['savings']
        for key, value in [('checked', 21), ('median_ms', 0), ('median_ms', 400),
                           ('median_gap_pct', None), ('median_gap_pct', float('nan'))]:
            with self.subTest(key=key, value=value):
                saved = stats[key]
                stats[key] = value
                with self.assertRaises(ValueError):
                    plot.render(self.summary, 'en')
                stats[key] = saved


if __name__ == '__main__':
    unittest.main()
