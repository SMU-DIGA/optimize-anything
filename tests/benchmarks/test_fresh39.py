"""Round 39 public selection and cold HiGHS replay must work without a solver or network."""
from collections import Counter
import csv
import gzip
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools/benchmarks'))
import fresh39
import fresh39_deadline as deadline
import fresh39_reserve as reserve
import peers


class Fresh39(unittest.TestCase):
    def test_disjoint_from_both_measured_panels(self):
        with gzip.open(fresh39.PUBLIC / 'catalog.csv.gz', 'rt', encoding='utf-8') as source:
            catalog = {r['name']: r for r in csv.DictReader(source)}
        benchmark = {r['name']: r['sha256'] for r in peers.table(peers.BENCH / 'mip.csv')}
        measured = {r['name'] for r in peers.table(peers.ROOT / 'docs/comparison/models.csv')
                    if r['family'] == 'mip'}
        prior = {n for n, r in catalog.items() if n not in benchmark and n != 'markshare1'
                 and r['suitable'] == '1' and max(int(r['variables']), int(r['constraints'])) <= 2000}
        self.assertEqual((len(catalog), len(benchmark), len(measured), len(prior)), (1065, 240, 95, 55))
        excluded = {catalog[n]['group'] for n in prior | measured} | {'', '-', '–'}
        candidates = {n for n, r in catalog.items() if n not in benchmark and n not in prior
                      and n != 'markshare1' and int(r['variables']) <= 8192 and int(r['constraints']) <= 16384
                      and r['suitable'] == r['known'] == '1' and r['group'] not in excluded}
        models = fresh39.models()
        self.assertEqual({m['name'] for m in models}, candidates)
        self.assertTrue(set(benchmark.values()).isdisjoint(m['sha256'] for m in models))
        self.assertEqual(len({m['group'] for m in models}), 30)
        self.assertEqual(Counter(m['scale'] for m in models), {'base': 17, 'large': 25})

    def test_every_repeat_and_queue(self):
        data, trials = fresh39.archive()
        expected = {(r['name'], i) for r in data for i in range(3)}
        self.assertEqual(len(trials), len(expected))
        self.assertEqual({(t['name'], t['repeat']) for t in trials}, expected)
        self.assertEqual([t['queue'] for t in trials], [0, 1, 2] * 42)
        self.assertEqual(list(fresh39.schedule(data)), list(fresh39.schedule(data[::-1])))

    def test_changed_uncompressed_input(self):
        raw = b'NAME EXAMPLE\nENDATA\n'
        item = dict(name='example', sha256=peers.digest(raw))
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'example.mps.gz'
            path.write_bytes(gzip.compress(raw))
            self.assertEqual(fresh39.original(Path(tmp), item), raw)
            path.write_bytes(gzip.compress(raw + b' '))
            with self.assertRaises(ValueError):
                fresh39.original(Path(tmp), item)

    def test_reordered_missing_or_corrupted_attempt_even_with_recomputed_digest(self):
        _, trials = fresh39.archive()
        meta = peers.decode((fresh39.PUBLIC / 'highs-run.json').read_bytes())
        first = trials[0]
        malformed = dict(first, result=dict(first['result'], elapsed_s=-1))
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for changed in [trials[:-1], [trials[1], first, *trials[2:]], [malformed, *trials[1:]]]:
                raw = b''.join(peers.encode(t) + b'\n' for t in changed)
                (root / 'highs.jsonl').write_bytes(raw)
                (root / 'highs-run.json').write_bytes(peers.encode(dict(meta, journal_sha256=peers.digest(raw))))
                with self.assertRaises(ValueError):
                    fresh39.archive(root)

    def test_late_result_reconstructs_original_journal(self):
        _, trials = deadline.archive()
        audit = peers.decode((fresh39.PUBLIC / deadline.SIDE).read_bytes())
        self.assertEqual(len(audit['late']), 1)
        record = audit['late'][0]
        self.assertGreater(record['trial']['result']['elapsed_s'], peers.WALL)
        self.assertEqual(trials[record['index']]['result']['status'], 'wall_limit')
        trials[record['index']] = record['trial']
        self.assertEqual(peers.digest(deadline.canonical(trials)),
                         'b215bc87882d50333a2b673134b28d4d17fd1c8c993357302a493923c81a3500')

    def test_only_strictly_late_results_lose_endpoints(self):
        blank = dict.fromkeys(fresh39.gap_copt.FIELDS)
        timely = dict(blank, status='time_limit', elapsed_s=peers.WALL, objective=3, bound=1)
        late = dict(timely, elapsed_s=peers.WALL + 0.001)
        stopped = dict(blank, elapsed_s=late['elapsed_s'], status='wall_limit')
        raw = deadline.canonical([dict(result=r) for r in (timely, late, stopped)])
        files = deadline.convert(raw, dict(journal_sha256=peers.digest(raw)))
        self.assertEqual([peers.decode(line)['result'] for line in files[deadline.JOURNAL].splitlines()],
                         [timely, stopped, stopped])
        self.assertEqual(peers.decode(files[deadline.SIDE])['late'], [dict(index=1, trial=dict(result=late))])

    def test_sensitivity_keeps_late_and_failed_attempts_in_denominator(self):
        models = fresh39.models()
        blank = dict.fromkeys(fresh39.gap_copt.FIELDS)
        stopped = dict(blank, status='wall_limit', elapsed_s=10.05)
        trials = [dict(item, engine='highs', result=stopped) for item in fresh39.schedule(models)]
        trials[0]['result'] = dict(stopped, status='time_limit', objective=123)
        raw = deadline.canonical(trials)
        run = dict(fresh39.protocol(models), platform='test', python='test', journal_sha256=peers.digest(raw))
        with self.assertRaises(ValueError):
            reserve.evaluate(raw, run)  # The original 0.5 s campaign cannot stand in for this one.
        run['reserve_seconds'] = 1.3
        _, normalized, report = reserve.evaluate(raw, run)
        self.assertEqual(report['late_indices'], [0])
        self.assertIsNone(normalized[0]['result']['objective'])
        self.assertEqual(report['summary']['models'], 42)
        self.assertEqual(report['summary']['wall_limits'], 126)
        self.assertEqual(report['summary']['point'], 0)
        for rejected in (raw + b'\n', deadline.canonical(trials[1:])):
            with self.assertRaises(ValueError):
                reserve.evaluate(rejected, run)
        self.assertEqual(peers.RESERVE, 0.5)

    def test_sensitivity_replays_the_independent_raw_journal(self):
        models, trials, summary = reserve.archive()
        raw = (fresh39.PUBLIC / reserve.JOURNAL).read_bytes()
        self.assertEqual(peers.digest(raw), 'c2bb27a559a719bc1eca1ea1675e12bae2f203934e94d35a5b9392559f2ea16c')
        self.assertEqual(len(trials), 126)
        self.assertEqual(summary['known'], sum(m['reference'] == 'opt' for m in models))
        self.assertEqual(summary['wall_limits'], sum(t['result']['status'] == 'wall_limit' for t in trials))
        for line, trial in zip(raw.splitlines(), trials):
            original = peers.decode(line)
            if original['result']['elapsed_s'] > peers.WALL:
                self.assertEqual(trial['result']['status'], 'wall_limit')
                self.assertIsNone(trial['result']['objective'])
            else:
                self.assertEqual(trial, original)
        self.assertEqual(peers.RESERVE, 0.5)
