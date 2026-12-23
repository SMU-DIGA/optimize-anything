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

    def test_watch(self):
        """One admitted core is enough. Pool cores come first and the pool limit holds."""
        cores = {cpu: ((cpu, cpu + 10), 0) for cpu in range(4)}
        watch = runner.Watch(cores)
        idle = {cpu: 0.0 for cpu in range(20)}
        # Core 1 misses 12 windows, core 2 misses 13, core 3 is busy on its sibling at the end.
        for i in range(runner.ADMISSION_WINDOWS):
            self.assertEqual(watch.candidates([], set(), 32), [])
            last = i == runner.ADMISSION_WINDOWS - 1
            watch.observe(idle | {1: 0.5 * (i < 12), 2: 0.5 * (i < 13), 13: 0.5 * last})
        self.assertEqual(watch.candidates([], set(), 32), [0, 1])
        self.assertEqual(watch.candidates([2], set(), 32), [2, 0, 1])
        self.assertEqual(watch.candidates([2], {0}, 32), [2, 1])
        self.assertEqual(watch.candidates([2], {0}, 2), [2])
        self.assertEqual(watch.candidates([3], set(), 1), [])

    def test_close(self):
        """Only failing cores are measured again, at most three times, and a resume keeps the count."""
        pool = [dict(cpu=1), dict(cpu=2)]
        for slow, rounds, failing in ((0, 1, []), (2, 3, []), (9, 4, ['2'])):
            with TemporaryDirectory() as td:
                path, seen, naps = Path(td)/'journal.jsonl', [], []

                def measure(cores):
                    seen.append([core['cpu'] for core in cores])
                    if len(seen) == 2 and slow == 9:
                        raise KeyboardInterrupt
                    late = sum(2 in cpus for cpus in seen) <= slow
                    return {str(core['cpu']): dict(median_ns=1100 if core['cpu'] == 2 and late else 1000)
                            for core in cores}

                journal = runner.Journal(path)
                args = pool, measure, lambda cpu: 1000, 0.07, lambda *x: None, naps.append
                try:
                    closing, drift = runner.close(journal, *args)
                except KeyboardInterrupt:
                    journal.stream.close()
                    journal = runner.Journal(path)
                    closing, drift = runner.close(journal, *args)
                journal.stream.close()
                self.assertEqual(sum(r['kind'] == 'closing' for r in journal.records), rounds)
                self.assertEqual((list(drift), set(closing)), (failing, {'1', '2'}))
                self.assertEqual(seen[0], [1, 2])
                self.assertTrue(all(cpus == [2] for cpus in seen[1:]))
                self.assertTrue(all(0 < nap <= runner.BACKOFF for nap in naps))

    def test_protocol(self):
        """The published acceptance session follows rules that are still current. The failed long one does not."""
        path = ROOT/'docs/benchmarks/server/registrations'
        cited = {name: json.loads((path/f'{name}.json').read_text())['protocol_sha256']
                 for name in ('v61-milp-acceptance-2', 'v61-milp-long')}
        self.assertIn(cited['v61-milp-acceptance-2'], report.protocols('acceptance'))
        self.assertNotIn(cited['v61-milp-long'], report.protocols('long'))
        self.assertEqual(len(report.protocols('acceptance')), 2)
        self.assertEqual(runner.host_reference(json.loads(runner.HOST.read_text())), 993012342)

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
