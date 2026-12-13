#!/usr/bin/env python3
"""Offline benchmark gates. With a prepared cache, also exercise the complete corpus."""
import argparse
import copy
from fractions import Fraction
import gzip
import hashlib
import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools/rsi'))
import public_benchmarks as public
import registry
import run


class PublicTests(unittest.TestCase):
    def test_no_implicit_download_or_replacement(self):
        raw = gzip.compress(b'sample')
        sha = hashlib.sha256(raw).hexdigest()
        with tempfile.TemporaryDirectory() as tmp, patch('urllib.request.urlopen') as download:
            directory = Path(tmp)
            with self.assertRaisesRegex(ValueError, '--fetch'):
                public.read_source(directory, 'netlib-afiro', sha)
            download.assert_not_called()
            download.return_value = io.BytesIO(raw)
            self.assertEqual(public.read_source(directory, 'netlib-afiro', sha, True), b'sample')
            self.assertEqual(public.read_source(directory, 'netlib-afiro', sha), b'sample')
            cached = directory / 'afiro.mps.gz'
            cached.write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError, 'SHA-256'):
                public.read_source(directory, 'netlib-afiro', sha, True)
            self.assertEqual(cached.read_bytes(), b'changed')
            download.assert_called_once_with(public.NETLIB + 'afiro.mps.gz', timeout=30)

    def test_public_splits_are_fixed(self):
        names = {key: list(value) for key, value in public.FUNCTIONS.items()}
        for name, split, _, _, _, sha in public.MPS:
            self.assertRegex(sha, r'^[0-9a-f]{64}$')
            self.assertRegex(public.source(name), r'/[0-9a-f]{40}/')
            names[split].append(name)
        self.assertEqual((len(names['train']), len(names['holdout'])), (7, 6))
        self.assertEqual(len(set(names['train'] + names['holdout'])), 13)
        self.assertTrue({'netlib-sc50a', 'netlib-sc50b'} <= set(names['train']))
        with patch('sys.stderr', new=io.StringIO()), self.assertRaises(SystemExit):
            run.main(['--corpus', 'public', '--cases-per-split', '3', '--output', 'unused'])

    def test_reference_is_a_consistency_check(self):
        reference = dict(minimum='-464.75314286', tolerance='0.000000005')
        self.assertEqual(public.reference_error(reference, dict(claim='exact_optimal', objective='-406659/875')), '0')
        reference = dict(minimum='18', tolerance='0')
        self.assertEqual(public.reference_error(reference, dict(claim='exact_feasible', objective='19')), '1')
        self.assertEqual(public.reference_error(reference, dict(claim='certified_global_gap',
                                                               objective='19', global_bound='17')), '1')
        for evidence in [dict(claim='exact_integer_infeasible'), dict(claim='exact_feasible', objective='17'),
                         dict(claim='exact_integer_optimal', objective='19'),
                         dict(claim='certified_global_gap', objective='20', global_bound='19')]:
            with self.subTest(evidence=evidence), self.assertRaises(ValueError):
                public.reference_error(reference, evidence)

    def test_speed_cannot_mask_a_worse_solution(self):
        def score(error, seconds):
            return dict(eligible=True, median_total_seconds=seconds,
                        cases=[dict(claim='exact_feasible', reference_error=error)])
        baseline = score('1', 1)
        for error in ('2', '-1', 'bad', None):
            self.assertFalse(run.improved(baseline, score(error, .1), .05))
        self.assertTrue(run.improved(baseline, score('0', .9), .05))
        self.assertFalse(run.improved(baseline, score('0', 1), .05))

    def test_registry_rechecks_reference(self):
        model = dict(family='mixed_integer_linear', sense='min', reference=dict(minimum='18', tolerance='0'))
        row = dict(name='case', claim='exact_feasible', samples_seconds=[1]*5, median_seconds=1,
                   sense='min', objective_samples=['19']*5,
                   checked_objective='19', reference_minimum='18', reference_error='1')
        score = dict(eligible=True, cases=[row], proven=0, median_total_seconds=1)
        result = registry.checked_score(score, {'case': model}, 5)
        self.assertEqual(result['cases']['case']['reference_error'], '1')
        row['reference_error'] = '0'
        with self.assertRaisesRegex(ValueError, 'inconsistent reference error'):
            registry.checked_score(score, {'case': model}, 5)

    def test_disjoint_even_after_renaming(self):
        model = dict(name='a', sense='min', objective=['1'], constraints=[],
                     variables=[dict(name='x', lower='0', upper='1')])
        samples = {'train': [('a', model)], 'holdout': [('b', dict(model, name='b', objective=['2/2']))]}
        with patch.object(run, 'corpus', return_value=samples), self.assertRaisesRegex(ValueError, 'duplicate'):
            run.select_cases(argparse.Namespace(corpus='builtin', cases_per_split=1))


@unittest.skipUnless((public.CACHE / 'sc50a.mps.gz').is_file(), 'optional real MPS cache unavailable')
class PreparedTests(unittest.TestCase):
    def test_full_manifest(self):
        for corpus, sizes in [('public', [7, 6]), ('combined', [23, 22])]:
            selected, manifest = run.select_cases(argparse.Namespace(
                corpus=corpus, cases_per_split=None, benchmark_cache=public.CACHE))
            self.assertEqual(list(map(len, selected.values())), sizes)
            models = {split: {case['name']: dict(semantic_sha256=registry.model_scope(case['model'])[1])
                              for case in cases} for split, cases in selected.items()}
            report = dict(config=dict(corpus=corpus), corpus_manifest=manifest,
                          corpus_sha256=public.manifest_digest(manifest))
            registry.check_manifest(report, models)
            changed = copy.deepcopy(manifest)
            changed[-1]['reference']['minimum'] = '-1'
            with self.assertRaisesRegex(ValueError, 'benchmark split'):
                registry.check_manifest(dict(report, corpus_manifest=changed,
                                             corpus_sha256=public.manifest_digest(changed)), models)

    def test_original_mps_against_independent_reader(self):
        try:
            import highspy
        except ImportError:
            self.skipTest('optional HiGHS cross-check requires highspy')
        with tempfile.TemporaryDirectory() as tmp:
            for _, name, model, ref in public.mps_cases(public.CACHE):
                with self.subTest(name=name):
                    path = Path(tmp) / 'source.mps'
                    path.write_bytes(public.read_source(public.CACHE, name, ref['source_sha256']))
                    solver = highspy.Highs()
                    solver.setOptionValue('output_flag', False)
                    self.assertEqual(solver.readModel(str(path)), highspy.HighsStatus.kOk)
                    lp = solver.getLp()
                    self.assertEqual(lp.sense_, highspy.ObjSense.kMinimize)
                    self.assertEqual(lp.offset_, 0)
                    self.assertEqual(lp.col_names_, [v['name'] for v in model['variables']])
                    self.assertEqual(lp.row_names_, [r['name'] for r in model['constraints']])
                    for j, v in enumerate(model['variables']):
                        self.assertAlmostEqual(lp.col_cost_[j], float(Fraction(model['objective'][j])))
                        self.assertAlmostEqual(lp.col_lower_[j], float(Fraction(v['lower'])))
                        if lp.col_upper_[j] != highspy.kHighsInf:
                            self.assertAlmostEqual(lp.col_upper_[j], float(Fraction(v['upper'])))
                        kind = lp.integrality_[j] if lp.integrality_ else highspy.HighsVarType.kContinuous
                        self.assertEqual(kind == highspy.HighsVarType.kInteger, v['kind'] != 'continuous')
                    for i, row in enumerate(model['constraints']):
                        rhs = float(Fraction(row['rhs']))
                        self.assertEqual(lp.row_lower_[i], -highspy.kHighsInf if row['relation'] == 'le' else rhs)
                        self.assertEqual(lp.row_upper_[i], highspy.kHighsInf if row['relation'] == 'ge' else rhs)
                        _, columns, values = solver.getRowEntries(i)
                        coefficients = dict(zip(columns, values))
                        for j, c in enumerate(row['coefficients']):
                            self.assertAlmostEqual(coefficients.get(j, 0), float(Fraction(c)), delta=1e-9)


if __name__ == '__main__':
    unittest.main()
