"""The peer schedule, its timing moments and the comparison after timing must work offline."""
from collections import Counter
from pathlib import Path
import sys
from time import monotonic
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'tools/benchmarks'))
import peers
import peers_report
import peers_worker


class PeerProtocol(unittest.TestCase):
    def test_every_timed_model_meets_both_solvers_on_every_repeat(self):
        data = peers.models()
        self.assertEqual(Counter(family for family, _ in data), peers.SIZES)
        sequence = list(peers.schedule(data))
        self.assertEqual(len(sequence), 2*98*2 + 3*64*2)
        seen = Counter((a['family'], a['name'], a['engine']) for a in sequence)
        self.assertEqual(set(seen), {(*key, engine) for key in data for engine in peers.ENGINES})
        self.assertTrue(all(count == peers.REPEATS[family] for (family, _, _), count in seen.items()))
        # Repeats run in order and each solver goes first about half the time.
        self.assertEqual([a['repeat'] for a in sequence], sorted(a['repeat'] for a in sequence))
        first = Counter(a['engine'] for a in sequence if a['position'] == 0)
        self.assertLess(abs(first['highs'] - first['copt']), len(sequence) // 8)

    def test_frozen_protocol_and_public_journal(self):
        data, trials = peers.archive()
        self.assertEqual(len(trials), 776)
        self.assertEqual(peers.decode((peers.PUBLIC/'protocol.json').read_bytes())['limits'],
                         dict(threads=1, wall_s=10, worker_reserve_s=0.5, repetitions=dict(lp=2, mip=3)))
        for name, payload in peers_report.render().items():
            self.assertEqual((peers.PUBLIC/name).read_bytes(), payload, name)

    def test_changed_journal_is_rejected(self):
        data, trials = peers.archive()
        with self.assertRaises(ValueError):
            peers.validate(trials[:-1], data)
        with self.assertRaises(ValueError):
            peers.validate([dict(trials[0], engine='other'), *trials[1:]], data)


class PeerMoments(unittest.TestCase):
    def test_first_solution_and_target_gap(self):
        clock = peers_worker.Clock(monotonic())
        clock.see(float('inf'), 0.0)
        clock.see(1e30, 0.0)
        self.assertIsNone(clock.first)
        clock.see(100.0, None)
        self.assertIsNotNone(clock.first)
        clock.see(100.0, 98.0)
        self.assertIsNone(clock.target)
        clock.see(100.0, 99.0)
        first, target = clock.first, clock.target
        self.assertLessEqual(first, target)
        clock.see(90.0, 90.0)
        self.assertEqual((clock.first, clock.target), (first, target))
        # Small objectives use an absolute gap of 1%.
        small = peers_worker.Clock(monotonic())
        small.see(0.0, -0.02)
        self.assertIsNone(small.target)
        small.see(0.0, -0.01)
        self.assertIsNotNone(small.target)


class PeerReport(unittest.TestCase):
    def rows(self, family, attempts, reference):
        data = {(family, 'm'): dict(variables=3, constraints=2)}
        trials = [dict(family=family, name='m', engine=engine, result=result)
                  for engine, results in attempts.items() for result in results]
        return {r['engine']: r for r in peers_report.rows(data, trials, {(family, 'm'): reference})}

    def test_worst_objective_weakest_bound_and_every_repeat(self):
        run = lambda objective, bound, first: dict(status='time_limit', objective=objective, bound=bound,
                                                   elapsed_s=10.0, first_s=first, target_s=None, proof_s=None)
        missing = dict(status='time_limit', objective=None, bound=3.0, elapsed_s=10.0,
                       first_s=None, target_s=None, proof_s=None)
        refused = dict(status='license_limit', objective=None, bound=None, elapsed_s=0.1,
                       first_s=None, target_s=None, proof_s=None)
        rows = self.rows('mip', dict(highs=[run(5.0, 4.0, 0.5), run(5.2, 4.5, 1.5), run(5.1, 4.2, 1.0)],
                                     copt=[run(5.0, 4.0, 0.5), missing, refused]),
                         dict(v38_status='opt', v38_value='5'))
        highs, copt = rows['highs'], rows['copt']
        self.assertEqual((highs['objective'], highs['bound'], highs['first_ms']), ('5.2', '4.0', 1000.0))
        self.assertAlmostEqual(float(highs['gap']), 1.2/5.2)
        self.assertEqual((highs['ran'], highs['solved'], highs['optimal'], highs['within_1pct']), (1, 1, 0, 0))
        self.assertEqual((copt['ran'], copt['solved'], copt['objective'], copt['first_ms']), (0, 0, '', ''))

    def test_reference_checks_after_timing(self):
        done = lambda objective: dict(status='optimal', objective=objective, bound=objective, elapsed_s=0.2,
                                      first_s=0.1, target_s=0.1, proof_s=0.1)
        rows = self.rows('lp', dict(highs=[done(10.0), done(10.0)], copt=[done(9.9), done(10.0)]),
                         dict(objective='10'))
        self.assertEqual((rows['highs']['optimal'], rows['highs']['matched'], rows['highs']['below_reference']), (1, 1, 0))
        self.assertEqual((rows['copt']['matched'], rows['copt']['below_reference']), (1, 1))
        unknown = self.rows('lp', dict(highs=[done(10.0), done(10.0)], copt=[done(10.0), done(10.0)]),
                            dict(objective=''))
        self.assertEqual((unknown['highs']['reference'], unknown['highs']['matched']), ('', 0))

    def test_head_to_head_keeps_every_model(self):
        self.assertEqual(peers_report.split([True, True, False, False], [True, False, True, False]),
                         dict(both=1, peer_only=1, ours_only=1, neither=1))
        self.assertEqual(peers_report.pace([('', 3), (2, '')]), dict(models=0))
        pace = peers_report.pace([(100, 50), (300, 100), (500, 500)])
        self.assertEqual((pace['models'], pace['ours_median_ms'], pace['peer_median_ms'], pace['median_ratio']),
                         (3, 300, 100, 2))


if __name__ == '__main__':
    unittest.main()
