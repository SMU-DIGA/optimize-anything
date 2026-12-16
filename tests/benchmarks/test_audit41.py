"""Offline safeguards for v41 historical comparisons."""
from fractions import Fraction as F
import gzip
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.benchmarks import audit41 as audit


class Historical(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.archive = (audit.cli.PUBLIC/audit.JOURNAL).read_bytes()
        cls.lines = gzip.decompress(cls.archive).splitlines(keepends=True)

    def test_recompute_public_scores(self):
        files = audit.report(self.archive)
        for name, data in files.items():
            self.assertEqual((audit.cli.PUBLIC/name).read_bytes(), data)
        summary = audit.decode(files[audit.SUMMARY])
        self.assertEqual((summary['models'], summary['trials']), (117, 331))
        for key, models, known, repeats in [('apps20', 20, 0, 2), ('prior42', 42, 38, 3), ('dev55', 55, 50, 3)]:
            panel = summary[key]
            self.assertEqual((panel['models'], panel['known'], panel['repeats']), (models, known, repeats))
            self.assertEqual(panel['trials'], models * repeats)
            self.assertEqual(sum(panel['v40_cost'].values()), known or models)
            self.assertEqual(sum(panel['v40_bound'].values()), models)
            costs = panel['v40_cost']
            changes = panel['cost_change_pct']
            self.assertEqual(changes['shared'], costs['win']+costs['tie']+costs['loss'])
            self.assertLessEqual(changes['min'], changes['median'])
            self.assertLessEqual(changes['median'], changes['max'])
            for metric in ('point', 'bounded', 'tight', 'closed', 'quality', 'dual'):
                comparison = panel['v40_'+metric]
                if key == 'apps20' and metric in ('quality', 'dual'):
                    self.assertIsNone(comparison)
                    self.assertIsNone(panel['v41'][metric])
                else:
                    self.assertEqual(panel['v41'][metric], comparison['shared'] + len(comparison['gained']))
                    self.assertEqual(panel['v40'][metric], comparison['shared'] + len(comparison['lost']))
        peer = summary['apps20']['archived_highs']
        self.assertEqual(peer['shared'], peer['win'] + peer['tie'] + peer['loss'])
        self.assertEqual(peer['source'], 'docs/rsi-v40/transfer.csv')
        self.assertLessEqual(peer['median_pct'], peer['max_pct'])
        self.assertNotIn('archived_highs', summary['dev55'])
        self.assertNotIn('archived_highs', summary['prior42'])
        self.assertEqual(summary['prior42']['reference_conflicts'], ['neos-1223462'])
        self.assertEqual(summary['prior42']['v41']['rejected'], 1)

    def test_applications_require_both_repeats(self):
        first = dict(status='exact_integer_optimal', elapsed_s=1., objective='7', bound='7')
        late = dict(status='wall_limit', elapsed_s=10.05, objective=None, bound=None)
        partial = audit.assess('apps20', {}, [first, late])
        self.assertEqual((partial['point'], partial['bounded'], partial['closed']), (False, False, False))
        self.assertEqual(partial['wall_limits'], 1)
        self.assertIsNone(partial['quality'])
        with self.assertRaisesRegex(ValueError, 'Missing transfer repeat'):
            audit.assess('apps20', {}, [first])
        with self.assertRaisesRegex(ValueError, 'feasible construction'):
            audit.assess('apps20', {}, [first, dict(late, status='exact_infeasible')])

    def test_exact_delta_and_direction(self):
        # A lower cost and a higher bound both count as improvements.
        self.assertEqual(audit.compare(F(1, 3), '1/2'), ('win', F(-1, 6)))
        self.assertEqual(audit.compare(F(1, 3), '1/2', maximize=True), ('loss', F(-1, 6)))
        self.assertEqual(audit.compare(F(-4), '-5', maximize=True), ('win', F(1)))
        self.assertEqual(audit.compare(F(0), '0'), ('tie', F(0)))
        for flag in (True, False):
            self.assertEqual(audit.compare(F(0), '', maximize=flag), ('oa_only', None))
            self.assertEqual(audit.compare(None, '0', maximize=flag), ('peer_only', None))
            self.assertEqual(audit.compare(None, '', maximize=flag), ('neither', None))

    def test_schedule_proof_and_deadline_mutations(self):
        panel = 'prior42'
        _, tasks, _ = audit.cli.plan(panel, audit.BINARY)
        i = next(j for j in range(len(tasks)) if audit.decode(self.lines[j])['proof'])
        row = audit.decode(self.lines[i])
        for patch in (dict(binary='changed'), dict(panel='dev55'), dict(repeat=9),
                      dict(proof_sha256='wrong'), dict(result=dict(row['result'], elapsed_s=10.001))):
            with self.assertRaises(ValueError):
                audit.check_trial(audit.encode(dict(row, **patch))+b'\n', panel, tasks[i])
        with self.assertRaisesRegex(ValueError, 'Incomplete regression journal'):
            audit.report(gzip.compress(b''.join(self.lines[:-1])))

    def test_reference_conflict_does_not_earn_credit(self):
        models, _, _ = audit.cli.plan('prior42', audit.BINARY)
        model, = [r for r in models if r['reference_conflict'] == 'True']
        contradiction = dict(status='exact_infeasible', elapsed_s=0.2, objective=None, bound=None)
        stats = audit.assess('prior42', model, [contradiction]*3)
        self.assertFalse(stats['closed'] or stats['infeasible'])
        self.assertEqual(stats['status'], '|'.join(['exact_infeasible']*3))
        with self.assertRaises(ValueError):
            audit.assess('prior42', dict(model, reference_conflict='False'), [contradiction]*3)

    def test_new_bound_cannot_exclude_existing_plan(self):
        model = dict(name='model', sha256='test', group='example', constructed_cost='8',
                     v40_upper='7', v40_lower='6')
        wrong = dict(status='certified_lower_bound', elapsed_s=2, objective=None, bound='8')
        with self.assertRaisesRegex(ValueError, 'Contradictory cost and bound'):
            audit.score('apps20', [model], {'model': [wrong, wrong]})
