"""Check retrospective Netlib cutoffs and the placement of every proof event."""
import csv
import math
from pathlib import Path
import re
import sys
import unittest
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'tools/benchmarks'))
import deadlines as d


class Deadlines(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.times = d.archive()

    def test_milestones_keep_all_failures_in_denominators(self):
        path = d.PUBLIC/'deadlines.csv'
        self.assertEqual(path.read_bytes(), d.table(self.times))
        with path.open(newline='') as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual(len(rows), 21)
        for split, size, v6, v9 in (
            ('all', 98, [11, 22, 22, 25, 27, 27, 27], [11, 30, 35, 42, 46, 48, 50]),
            ('fresh', 71, [0, 5, 5, 7, 9, 9, 9], [0, 6, 9, 15, 19, 21, 23]),
            ('prior', 27, [11, 17, 17, 18, 18, 18, 18], [11, 24, 26, 27, 27, 27, 27]),
        ):
            block = [row for row in rows if row['split'] == split]
            self.assertEqual([float(r['budget_s']) for r in block], [0.1, 0.25, 0.5, 1, 2, 5, 10])
            self.assertEqual({int(r['models']) for r in block}, {size})
            self.assertEqual([int(r['v6_proved']) for r in block], v6)
            self.assertEqual([int(r['v9_proved']) for r in block], v9)

    def test_slower_repeat_and_rejected_proof(self):
        data = d.frozen()
        groups, _ = d.replay(d.PUBLIC, data)
        key = next(k for k, runs in groups.items()
                   if k[0] == 'lp' and k[2] == 'v9' and d.describe(runs)['proved'])
        fast, slow = [(dict(r, elapsed_s=t), v) for (r, v), t in zip(groups[key], (0.1, 0.5))]
        groups[key] = [fast, slow]
        accepted = d.curves(data, groups)
        groups[key] = [fast, (slow[0], 'rejected: bad proof')]
        rejected = d.curves(data, groups)
        self.assertEqual(accepted['all']['v9'], sorted(rejected['all']['v9'] + [0.5]))
        def overall(times):
            rows = csv.DictReader(d.table(times).decode().splitlines())
            return {row['budget_s']: int(row['v9_proved']) for row in rows if row['split'] == 'all'}
        before, after = overall(rejected), overall(accepted)
        self.assertEqual(after['0.25'], before['0.25'])
        self.assertEqual(after['0.5'], before['0.5'] + 1)
        groups[key] = [fast]
        with self.assertRaisesRegex(ValueError, 'Missing trial'):
            d.curves(data, groups)

    def test_actual_event_steps_in_both_languages(self):
        for lang, filename in d.OUTPUTS.items():
            raw = (d.PUBLIC/filename).read_bytes()
            self.assertEqual(raw, d.render(self.times, lang))
            root = ET.fromstring(raw)
            self.assertEqual(root.get('lang'), lang)
            self.assertEqual(root.get('viewBox'), '0 0 900 470')
            for split, left, total in (('all', 62, 98), ('fresh', 511, 71)):
                panel = root.find(f"{{*}}g[@data-split='{split}']")
                for engine in ('v6', 'v9'):
                    path = panel.find(f"{{*}}g[@data-engine='{engine}']/{{*}}path").get('d')
                    self.assertRegex(path, r'^M\d+ 340(H[\d.]+V[\d.]+)+H[\d.]+$')
                    points = re.findall(r'H([\d.]+)V([\d.]+)', path)
                    events = self.times[split][engine]
                    for n, ((x, y), t) in enumerate(zip(points, events, strict=True), 1):
                        self.assertAlmostEqual(float(x), left+316*math.log(t/0.05, 200), places=3)
                        self.assertAlmostEqual(float(y), 340-200*n/(0.6*total), places=3)


if __name__ == '__main__':
    unittest.main()
