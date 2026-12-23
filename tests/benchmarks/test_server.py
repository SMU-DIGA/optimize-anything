from collections import Counter
from fractions import Fraction as F
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tools.benchmarks import server_report as report, server_runner as runner

ROOT = Path(__file__).resolve().parents[2]
RESULT = ROOT/'docs/benchmarks/server/results/v61-milp-acceptance-2'


class Server(unittest.TestCase):
    def test_population(self):
        rows, panel = runner.population('milp')
        self.assertEqual((len(rows), len(panel)), (240, 27))
        rows, panel = runner.population('milp', 'long')
        self.assertEqual((len(rows), len(panel)), (240, 0))

    def test_plan(self):
        """Every model once per repeat, each arm equally often in each position."""
        for arms, repeats in ((('a', 'b', 'c', 'd'), 3), (('a', 'b'), 1)):
            orders, blocks = runner.plan('ab' * 32, 240, arms, repeats)
            self.assertTrue(all(sorted(o) == list(range(240)) for o in orders))
            for position in range(len(arms)):
                count = Counter(order[position] for order in blocks.values())
                self.assertEqual(set(count.values()), {240 * repeats // len(arms)})
            self.assertEqual((orders, blocks), runner.plan('ab' * 32, 240, arms, repeats))

    def test_journal(self):
        with TemporaryDirectory() as td:
            path = Path(td)/'journal.jsonl'
            journal = runner.Journal(path)
            for i in range(3):
                journal.append(dict(kind='block', i=i))
            journal.stream.close()
            again = runner.Journal(path)
            again.stream.close()
            self.assertEqual([r['i'] for r in again.records], [0, 1, 2])
            path.write_bytes(path.read_bytes().replace(b'"i":1', b'"i":7'))
            with self.assertRaises(ValueError):
                runner.Journal(path)

    def test_summary(self):
        """The worst objective and the weakest bound count, and one miss voids a claim."""
        row = dict(name='x', reference_kind='optimal', reference='100')
        cap = 30 * 10**9
        runs = [('certified_global_gap', F(101), F(99), cap), ('certified_global_gap', F(120), F(90), cap)]
        entry = report.summarize(row, 'oa', runs, cap)
        self.assertEqual((entry['objective'], entry['bound']), (120, 90))
        self.assertFalse(entry['near_reference'])
        entry = report.summarize(row, 'oa', [runs[0], ('no_claim', None, None, cap)], cap)
        self.assertFalse(entry['feasible'] or entry['bounded'])

    def test_sign(self):
        self.assertEqual(report.sign_test(0, 0), 1)
        self.assertEqual(report.sign_test(6, 0), 1/32)

    def test_published(self):
        """The published counts follow from the published table."""
        import csv
        summary = json.loads((RESULT/'summary.json').read_text())
        with (RESULT/'results.csv').open(newline='') as stream:
            rows = [r for r in csv.DictReader(stream) if r['role'] == 'track']
        self.assertEqual(len(rows), summary['models'])
        for arm, counts in summary['counts'].items():
            for metric in report.METRICS:
                self.assertEqual(sum(r[f'{arm}_{metric}'] == 'True' for r in rows), counts[metric], (arm, metric))


if __name__ == '__main__':
    unittest.main()
