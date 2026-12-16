"""Guard denominators, threshold arithmetic and drilldowns in the public release comparison."""
from collections import Counter
import csv
from fractions import Fraction
import io
import json
from pathlib import Path
import re
import sys
import unittest
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.project import comparison, gap_scores as scores


def run(upper, lower, status='time_limit', elapsed=1):
    return dict(objective=upper, bound=lower, status=status, elapsed_s=elapsed)


class Cutoffs(unittest.TestCase):
    def test_worst_repeat_and_missing(self):
        result = scores.conclusion([run('100', '99.9'), run('101', '99'), run('100', '100')], Fraction(100))
        self.assertTrue(result['quality'] and result['dual'])
        self.assertFalse(result['tight'])
        result = scores.conclusion([run('100', '90'), run(None, '100')], Fraction(100))
        self.assertEqual(result['points'], 1)
        self.assertFalse(result['quality'] or result['dual'] or result['point'])
        self.assertTrue(result['bounded'])

    def test_boundary_cases(self):
        for r, value, passed in [(-100, '-99', True), (-100, '-98.9999999999999999999', False),
                                 (0, '0.01', True), (0, '0.010000000000000001', False)]:
            self.assertEqual(scores.conclusion([run(value, r)], Fraction(r))['quality'], passed)
        flags = scores.conclusion([run(10, 10, 'optimal'), run(10, 10, 'optimal', 1.01)], Fraction(10))
        self.assertTrue(flags['closed'])
        self.assertFalse(flags['fast'])
        flags = scores.conclusion([run(None, None, 'exact_infeasible')], None)
        self.assertTrue(flags['closed'])
        self.assertFalse(flags['point'] or flags['quality'] or flags['optimal'])


class Comparison(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.summary, cls.rows = scores.score()
        cls.comparisons = cls.summary['comparisons']

    def test_protocol_and_license_mask(self):
        self.assertEqual(len(self.rows), 193)
        self.assertEqual(self.summary['trials'], 1443)
        self.assertEqual(sum(self.summary['stages'].values()), 193)
        self.assertEqual(sum(not r['copt']['licensed'] for r in self.rows), 62)
        self.assertFalse(any(r['copt']['licensed'] for r in self.rows if r['cohort'] == 'expanded'))
        for peer, totals in [('copt', (93, 93, 36, 36, 36, 38)), ('highs', (98, 98, 92, 92, 92, 95)),
                             ('best', (93, 93, 36, 36, 36, 38))]:
            panel = self.comparisons[peer]
            self.assertEqual(tuple(panel['metrics'][k]['total'] for k in scores.AXES), totals)
            for axis, item in panel['metrics'].items():
                self.assertEqual(item['both'] + len(item['ahead']), item['oa'])
                self.assertEqual(item['both'] + len(item['behind']), item['peer'])
                if peer == 'best':
                    self.assertGreaterEqual(item['peer'], self.comparisons['copt']['metrics'][axis]['peer'])
            if peer != 'best':
                self.assertEqual(sum(panel['cost'].values()), totals[2])

    def test_raw_recount(self):
        # Recompute robust primal success directly from the unrounded logs.
        for engine, file in [('oa', 'cli'), ('highs', 'highs'), ('copt', 'copt')]:
            counts = Counter()
            refs = {r['name']: r['value'] for r in self.rows if r['family'] == 'mip' and r['value'] is not None}
            for line in (scores.DATA / (file + '.jsonl')).read_text().splitlines():
                entry = json.loads(line)
                objective = entry['result']['objective']
                if entry['family'] == 'mip' and entry['name'] in refs and objective is not None:
                    value = refs[entry['name']]
                    if abs(Fraction(str(objective)) - value) * 100 <= max(1, abs(value)):
                        counts[entry['name']] += 1
            actual = {r['name'] for r in self.rows if r['family'] == 'mip' and r[engine]['quality']}
            self.assertEqual(actual, {k for k in counts if counts[k] == 3})

    def test_drilldowns(self):
        for lang, filename in comparison.PAGES.items():
            page = (scores.DATA / filename).read_text()
            members, options = comparison.filters(lang, self.summary, self.rows)
            self.assertEqual(len(members), 193)
            self.assertEqual(page.count('<tr data-tags='), 193)
            for key in re.findall(r'data-pick="([^"]+)"', page):
                self.assertIn(f'value="{key}"', options)
                self.assertTrue(any(key in values for values in members.values()))
            for peer, panel in self.comparisons.items():
                for k, metric in panel['metrics'].items():
                    self.assertEqual({name for name, keys in members.items() if f'{peer}-{k}' in keys},
                                     set(metric['behind']))
            ElementTree.parse(scores.DATA / comparison.CHARTS[lang])
        exported = list(csv.DictReader(io.StringIO(scores.export(self.rows))))
        self.assertEqual(len(exported), 193)
        self.assertEqual(sum(r['copt_licensed'] == '0' for r in exported), 62)
        self.assertEqual(sum(r['stage'] == 'input' for r in exported), 7)


if __name__ == '__main__':
    unittest.main()
