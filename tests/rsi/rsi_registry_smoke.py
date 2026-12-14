#!/usr/bin/env python3
"""Release-gate fixtures only: no solver, compiler, proof, or provider execution.

All binaries, timings, test logs and CI keys here are synthetic fixtures. They
test acceptance/rejection logic and do not constitute a real release experiment.
"""
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools/rsi'))
import registry


class ModelScopeTests(unittest.TestCase):
    @staticmethod
    def linear(n, m, kind='continuous'):
        variables = [dict(name=f'x{i}', lower='0', upper='1') for i in range(n)]
        variables[-1]['kind'] = kind
        rows = [dict(name=f'r{i}', coefficients=['1'] * n, relation='le', rhs='1') for i in range(m)]
        return dict(name='scope', sense='min', variables=variables, objective=['1'] * n, constraints=rows)

    def test_continuous_lp_dimensions(self):
        # Exercise both limits without constructing a two-million-entry matrix.
        for n, m in [(1024, 1), (1, 2048), (65, 129)]:
            self.assertEqual(registry.model_scope(self.linear(n, m))[0], 'linear_program')
        for n, m in [(1025, 1), (1, 2049)]:
            with self.subTest(n=n, m=m), self.assertRaises(ValueError):
                registry.model_scope(self.linear(n, m))

    def test_one_discrete_variable_keeps_the_mip_limits(self):
        for kind in ('integer', 'binary'):
            self.assertEqual(registry.model_scope(self.linear(64, 128, kind))[0], 'mixed_integer_linear')
            for n, m in [(65, 1), (1, 129)]:
                with self.subTest(kind=kind, n=n, m=m), self.assertRaisesRegex(ValueError, 'mixed-integer'):
                    registry.model_scope(self.linear(n, m, kind))

    def test_quadratic_linear_part_does_not_get_lp_limits(self):
        for n, m in [(9, 1), (1, 65)]:
            problem = dict(kind='quadratic', model=dict(linear=self.linear(n, m),
                                                        quadratic=[['0'] * n for _ in range(n)]))
            with self.subTest(n=n, m=m), self.assertRaisesRegex(ValueError, 'quadratic dimensions'):
                registry.model_scope(problem)


class RegistryTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix='oa-registry-')
        self.addCleanup(self.temporary.cleanup)
        self.directory = Path(self.temporary.name).resolve()
        self.report_path = self.directory / 'report.json'
        self.receipt_path = self.directory / 'regression-receipt.json'
        self.regressions_path = self.directory / 'ci-regressions.json'
        self.key = b'fixture-ci-key-not-a-real-secret!' * 2
        binaries = self.directory / 'executables'
        binaries.mkdir()
        self.checker = binaries / 'oa-check'
        self.checker.write_bytes(b'\x7fELFfixture-independent-checker')
        self.baseline = self.candidate('baseline', b'original')
        self.candidate_info = self.candidate('candidate-1', b'improved')
        protected = {str(self.checker): registry.digest(self.checker)}
        self.names = {}
        for split, offset in (('train', 0), ('holdout', 20)):
            (self.directory / split).mkdir()
            self.names[split] = []
            for index in range(3):
                name = f'{split}-{index}'
                self.names[split].append(name)
                model = {'name': name, 'sense': 'max', 'variables': [
                    {'name': 'x', 'kind': 'integer' if index == 2 else 'continuous', 'lower': '0',
                     'upper': str(offset + index + 3)}], 'objective': ['1'],
                    'constraints': [{'name': 'cap', 'coefficients': ['1'], 'relation': 'le',
                                     'rhs': '-1' if index == 1 else str(offset + index + 2)}]}
                path = self.directory / split / f'{name}.json'
                self.write(path, model)
                protected[str(path)] = registry.digest(path)
        self.report = {'schema_version': 2, 'status': 'completed', 'production_modified': False,
                       'config': {'repeats': 5, 'min_speedup': .05, 'max_holdout_slowdown': .10},
                       'checker_sha256': registry.digest(self.checker), 'protected_inputs_sha256': protected,
                       'baseline': {'candidate': self.baseline, 'train': self.score('train', .01)},
                       'rounds': [{'candidate': self.candidate_info, 'train': self.score('train', .008),
                                   'selected_on_train': True}],
                       'baseline_holdout': self.score('holdout', .01),
                       'finalist_holdout': self.score('holdout', .008), 'retained': self.candidate_info}
        self.sign_current()

    def write(self, path, value):
        path.write_text(json.dumps(value, indent=2) + '\n')

    def candidate(self, name, content):
        path = self.directory / 'executables' / name
        path.write_bytes(b'\x7fELFfixture-' + content)
        return {'name': name, 'command': [str(path), '--rule', 'bland'],
                'files': {str(path): registry.digest(path)}}

    def score(self, split, seconds):
        claims = ['exact_optimal', 'exact_infeasible', 'exact_integer_optimal']
        values = ['2', None, '4'] if split == 'train' else ['22', None, '24']
        return {'eligible': True, 'proven': 3, 'median_total_seconds': seconds * 3,
                'cases': [{'name': name, 'claim': claim, 'median_seconds': seconds,
                           'sense': 'max', 'checked_objective': value, 'objective_samples': [value] * 5,
                           'samples_seconds': [seconds] * 5, 'reported_pivots': [1] * 5, 'lean_checked': False}
                          for name, claim, value in zip(self.names[split], claims, values)]}

    def feasible(self, score, value, sense='max'):
        row = score['cases'][2]
        score['proven'] -= row['claim'] in registry.PROVEN
        row.update(claim='exact_feasible', sense=sense, checked_objective=value, objective_samples=[value]*5)

    def sign_current(self):
        self.write(self.report_path, self.report)
        suites = []
        for name in sorted(registry.REQUIRED_SUITES):
            source = self.directory / f'{name}-test.py'
            log = self.directory / f'{name}.log'
            source.write_text('# synthetic regression source\n')
            log.write_text('synthetic fixture: 1 passed, 0 failed\n')
            suites.append({'name': name, 'status': 'passed', 'exit_code': 0, 'passed': 1, 'failed': 0,
                           'command': ['fixture-test', name], 'test_sources': {str(source): registry.digest(source)},
                           'log': {'path': str(log), 'sha256': registry.digest(log)}})
        self.regressions = {'schema_version': 1, 'report_sha256': registry.digest(self.report_path),
                            'candidate': registry.candidate_identity(self.report['retained']),
                            'checker_sha256': self.report['checker_sha256'], 'suites': suites}
        self.write(self.regressions_path, self.regressions)
        self.write(self.receipt_path, registry.attest(self.report_path, self.regressions_path, self.key))

    def prepare(self, *, families=None, claims=None, previous=None):
        return registry.prepare(self.report_path, self.receipt_path, self.key, solver_id='builtin-linear-v1',
                                families=families or ['linear_program', 'mixed_integer_linear'],
                                claims=claims or ['exact_optimal', 'exact_infeasible', 'exact_integer_optimal'],
                                previous_path=previous)

    def test_completed_independently_attested_candidate_produces_internal_manifest(self):
        result = self.prepare()
        payload = registry.authenticated(result, self.key, 'rsi-release-manifest')
        self.assertEqual(payload['sequence'], 1)
        self.assertFalse(payload['formal_verification'])
        self.assertFalse(payload['runtime_dynamic_loading'])
        self.assertFalse(payload['production_modified'])
        self.assertEqual(payload['scope']['mixed_integer_linear'], ['exact_integer_optimal'])
        self.assertEqual(payload['candidate'], self.regressions['candidate'])
        self.assertEqual(len(payload['case_guarantees']['holdout']), 3)

    def test_unsigned_self_approval_wrong_key_and_modified_receipt_are_rejected(self):
        original = registry.load(self.receipt_path)
        for forged in ({'accepted': True}, registry.sign(original['payload'], b'x' * 32), copy.deepcopy(original)):
            if forged == original:
                forged['payload']['suites'][0]['passed'] = 999
            with self.subTest(forged=forged.get('accepted')):
                self.write(self.receipt_path, forged)
                with self.assertRaises(ValueError):
                    self.prepare()

    def test_changed_candidate_checker_report_or_regression_evidence_fails(self):
        paths = [Path(self.candidate_info['command'][0]), self.checker, self.report_path,
                 Path(self.regressions['suites'][0]['log']['path']),
                 Path(next(iter(self.regressions['suites'][0]['test_sources'])))]
        for path in paths:
            with self.subTest(path=path.name):
                before = path.read_bytes()
                path.write_bytes(before + b' ')
                with self.assertRaises(ValueError):
                    self.prepare()
                path.write_bytes(before)

    def test_pending_failed_or_missing_holdout_reports_cannot_publish(self):
        for mutation in ('status', 'holdout', 'retained'):
            changed = copy.deepcopy(self.report)
            if mutation == 'status':
                changed['status'] = 'running'
            elif mutation == 'holdout':
                changed.pop('finalist_holdout')
            else:
                changed['retained'] = changed['baseline']['candidate']
            self.write(self.report_path, changed)
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                self.prepare()

    def test_missing_failed_or_mismatched_independent_suite_is_not_attested(self):
        for mutation in ('missing', 'failed', 'candidate'):
            changed = copy.deepcopy(self.regressions)
            if mutation == 'missing':
                changed['suites'].pop()
            elif mutation == 'failed':
                changed['suites'][0]['failed'] = 1
            else:
                changed['candidate']['arguments'] = ['--rule', 'dantzig']
            self.write(self.regressions_path, changed)
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                registry.attest(self.report_path, self.regressions_path, self.key)

    def test_lightweight_runs_and_relaxed_development_thresholds_do_not_publish(self):
        for mutation in ('repeats', 'speedup', 'slowdown'):
            changed = copy.deepcopy(self.report)
            if mutation == 'repeats':
                changed['config']['repeats'] = 1
            elif mutation == 'speedup':
                changed['config']['min_speedup'] = 0
                changed['rounds'][0]['train'] = self.score('train', .0099)
            else:
                changed['config']['max_holdout_slowdown'] = .9
                changed['finalist_holdout'] = self.score('holdout', .015)
            self.write(self.report_path, changed)
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                self.prepare()

    def test_scope_and_claim_labels_cannot_invent_unmeasured_support(self):
        with self.assertRaises(ValueError):
            self.prepare(families=['convex_quadratic'])
        with self.assertRaises(ValueError):
            self.prepare(claims=['exact_integer_infeasible'])
        with self.assertRaises(ValueError):
            self.prepare(families=['linear_program'], claims=['exact_integer_optimal'])

    def test_worse_checked_objective_fails_before_attestation(self):
        for split, sense, old, new in [('train', 'min', '1', '2'), ('holdout', 'max', '2', '1')]:
            before = self.report['baseline']['train'] if split == 'train' else self.report['baseline_holdout']
            after = self.report['rounds'][0]['train'] if split == 'train' else self.report['finalist_holdout']
            path = self.directory / split / f'{split}-2.json'
            model = registry.load(path)
            self.write(path, dict(model, sense=sense))
            self.report['protected_inputs_sha256'][str(path)] = registry.digest(path)
            self.feasible(before, old, sense)
            self.feasible(after, new, sense)
            self.write(self.report_path, self.report)
            with self.subTest(split=split), self.assertRaisesRegex(ValueError, split + '.*regressed'):
                registry.inspect_report(self.report_path)
            self.feasible(after, old, sense)
            self.sign_current()

    def test_report_cannot_choose_direction_or_hide_bad_repeats(self):
        for fields in [dict(sense='min'), dict(checked_objective=None), dict(objective_samples=['4']*4),
                       dict(objective_samples=['4']*4 + ['3']), dict(checked_objective='1/0')]:
            report = copy.deepcopy(self.report)
            report['rounds'][0]['train']['cases'][2].update(fields)
            self.write(self.report_path, report)
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                registry.inspect_report(self.report_path)
        self.report['baseline_holdout']['cases'][1].update(checked_objective='0', objective_samples=['0']*5)
        self.write(self.report_path, self.report)
        with self.assertRaisesRegex(ValueError, 'without a solution'):
            registry.inspect_report(self.report_path)

    def test_legacy_reports_remain_readable_without_inventing_incumbents(self):
        self.report['schema_version'] = 1
        for score in (self.report['baseline']['train'], self.report['rounds'][0]['train'],
                      self.report['baseline_holdout'], self.report['finalist_holdout']):
            self.feasible(score, '1')
            for row in score['cases']:
                for field in ('sense', 'checked_objective', 'objective_samples'):
                    del row[field]
        self.write(self.report_path, self.report)
        registry.inspect_report(self.report_path)
        with self.assertRaisesRegex(ValueError, 'legacy report'):
            self.sign_current()

    def test_new_families_need_real_problem_fixtures_and_gap_cannot_regress(self):
        for split, offset in (('train', 0), ('holdout', 10)):
            linear = {'name': f'{split}-qp', 'sense': 'min', 'variables': [
                {'name': 'x', 'kind': 'continuous', 'lower': '0', 'upper': str(3 + offset)}],
                'objective': ['-2'], 'constraints': []}
            fixtures = [
                ('qp', {'kind': 'quadratic', 'model': {'linear': linear, 'quadratic': [['2']]}},
                 'exact_convex_quadratic_optimal'),
                ('poly', {'kind': 'polynomial', 'model': {'name': f'{split}-poly', 'sense': 'min',
                    'variables': linear['variables'], 'objective': [{'coefficient': '1', 'powers': [2]}],
                    'constraints': []}}, registry.GAP),
                ('comb', {'kind': 'combinatorial', 'model': {'type': 'knapsack', 'name': f'{split}-comb',
                    'items': [{'name': 'a', 'value': str(2 + offset), 'weight': '1'}], 'capacity': '1'}},
                 'exact_integer_optimal'),
            ]
            before = self.report['baseline']['train'] if split == 'train' else self.report['baseline_holdout']
            after = self.report['rounds'][0]['train'] if split == 'train' else self.report['finalist_holdout']
            for suffix, model, claim in fixtures:
                name = f'{split}-{suffix}'
                path = self.directory / split / f'{name}.json'
                self.write(path, model)
                self.report['protected_inputs_sha256'][str(path)] = registry.digest(path)
                for score, seconds, gap in ((before, .01, '1/100'), (after, .008, '1/200')):
                    value = {'qp': '-1', 'poly': '0', 'comb': str(2+offset)}[suffix]
                    score['cases'].append({'name': name, 'claim': claim, 'median_seconds': seconds,
                                           'sense': 'max' if suffix == 'comb' else 'min',
                                           'checked_objective': value, 'objective_samples': [value]*5,
                                           'samples_seconds': [seconds] * 5,
                                           'absolute_gap': gap if claim == registry.GAP else None})
                    score['proven'] += claim in registry.PROVEN
                before['median_total_seconds'] = sum(row['median_seconds'] for row in before['cases'])
                after['median_total_seconds'] = sum(row['median_seconds'] for row in after['cases'])
        self.sign_current()
        manifest = self.prepare(families=sorted(registry.SUPPORTED), claims=sorted(registry.PROVEN -
            {'exact_integer_infeasible'} | {registry.GAP}))
        self.assertEqual(set(manifest['payload']['scope']), registry.SUPPORTED)
        self.assertEqual(manifest['payload']['scope']['bounded_polynomial'], [registry.GAP])
        row = next(row for row in self.report['finalist_holdout']['cases'] if row['name'] == 'holdout-poly')
        row['absolute_gap'] = '1/50'
        self.write(self.report_path, self.report)
        with self.assertRaisesRegex(ValueError, 'regressed'):
            self.prepare(families=sorted(registry.SUPPORTED))

    def test_coverage_loss_contradiction_and_sample_tampering_are_rejected(self):
        for mutation in ('loss', 'contradiction', 'median', 'duplicate'):
            changed = copy.deepcopy(self.report)
            score = changed['rounds'][0]['train']
            if mutation == 'loss':
                score['cases'][0]['claim'] = 'no_claim'
                score['proven'] -= 1
            elif mutation == 'contradiction':
                score['cases'][0]['claim'] = 'exact_infeasible'
            elif mutation == 'median':
                score['cases'][0]['samples_seconds'] = [.2] * 5
            else:
                score['cases'][1]['name'] = score['cases'][0]['name']
            self.write(self.report_path, changed)
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                self.prepare()

    def test_renaming_a_training_model_does_not_make_it_a_holdout_model(self):
        model = registry.load(self.directory / 'train/train-0.json')
        model['name'] = 'renamed clone'
        model['variables'][0]['name'] = 'different label'
        model['objective'] = ['1/1']
        path = self.directory / 'holdout/holdout-0.json'
        self.write(path, model)
        self.report['protected_inputs_sha256'][str(path)] = registry.digest(path)
        self.write(self.report_path, self.report)
        with self.assertRaisesRegex(ValueError, 'distinct mathematical'):
            self.prepare()

    def next_release(self):
        previous = self.directory / 'previous-manifest.json'
        self.write(previous, self.prepare())
        old = copy.deepcopy(self.candidate_info)
        self.candidate_info = self.candidate('candidate-2', b'improved-again')
        self.report['baseline'] = {'candidate': old, 'train': self.score('train', .008)}
        self.report['baseline_holdout'] = self.score('holdout', .008)
        self.report['retained'] = self.candidate_info
        self.report['rounds'] = [{'candidate': self.candidate_info, 'train': self.score('train', .006),
                                  'selected_on_train': True}]
        self.report['finalist_holdout'] = self.score('holdout', .006)
        self.sign_current()
        return previous

    def test_previous_release_is_the_baseline_and_scope_cannot_shrink(self):
        previous = self.next_release()
        self.assertEqual(self.prepare(previous=previous)['payload']['sequence'], 2)
        with self.assertRaisesRegex(ValueError, 'scope'):
            self.prepare(previous=previous, families=['linear_program'], claims=['exact_optimal', 'exact_infeasible'])
        self.report['baseline']['candidate'] = self.baseline
        self.sign_current()
        with self.assertRaisesRegex(ValueError, 'previous released candidate'):
            self.prepare(previous=previous)

    def test_previous_incumbent_survives_a_weaker_remeasured_baseline(self):
        for score in (self.report['baseline']['train'], self.report['rounds'][0]['train'],
                      self.report['baseline_holdout'], self.report['finalist_holdout']):
            self.feasible(score, '2')
        self.sign_current()
        previous = self.directory / 'previous-manifest.json'
        claims = ['exact_optimal', 'exact_infeasible', 'exact_feasible']
        self.write(previous, self.prepare(claims=claims))
        self.report['baseline']['candidate'] = self.candidate_info
        candidate = self.candidate('candidate-2', b'faster')
        self.report['retained'] = self.report['rounds'][0]['candidate'] = candidate
        self.feasible(self.report['baseline_holdout'], '1')
        self.feasible(self.report['finalist_holdout'], '1')
        self.sign_current()
        with self.assertRaisesRegex(ValueError, 'removed or weakened'):
            self.prepare(previous=previous, claims=claims)

    def test_previous_checker_and_case_guarantees_cannot_be_silently_replaced(self):
        previous = self.next_release()
        path = self.directory / 'holdout/holdout-0.json'
        model = registry.load(path)
        model['objective'] = ['7']
        self.write(path, model)
        self.report['protected_inputs_sha256'][str(path)] = registry.digest(path)
        self.sign_current()
        with self.assertRaisesRegex(ValueError, 'removed or weakened'):
            self.prepare(previous=previous)
        self.checker.write_bytes(b'\x7fELFdifferent-checker')
        self.report['checker_sha256'] = registry.digest(self.checker)
        self.report['protected_inputs_sha256'][str(self.checker)] = registry.digest(self.checker)
        self.sign_current()
        with self.assertRaisesRegex(ValueError, 'checker upgrades'):
            self.prepare(previous=previous)

    def test_existing_release_file_is_never_overwritten(self):
        output = self.directory / 'release.json'
        output.write_text('existing release\n')
        with self.assertRaises(FileExistsError):
            registry.write_new(output, self.prepare())
        self.assertEqual(output.read_text(), 'existing release\n')


if __name__ == '__main__':
    unittest.main()
