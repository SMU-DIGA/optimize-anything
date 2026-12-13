#!/usr/bin/env python3
"""Synthetic protocol checks only; no native solver, proofs, or model calls."""
import argparse
import copy
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools/rsi'))
import run as rsi
from corpus import corpus
from protocol import GAP, family, no_weaker, objective_sense, validate_advanced


def linear(kind='continuous'):
    return {'name': 'fixture', 'sense': 'min',
            'variables': [{'name': 'x', 'kind': kind, 'lower': '0', 'upper': '2'}],
            'objective': ['-2'], 'constraints': []}


class ProtocolTests(unittest.TestCase):
    def setUp(self):
        self.qp = {'kind': 'quadratic', 'model': {'linear': linear(), 'quadratic': [['2']]}}
        self.polynomial = {'kind': 'polynomial', 'model': {'name': 'fixture', 'sense': 'min',
            'variables': linear()['variables'], 'objective': [{'coefficient': '1', 'powers': [2]}], 'constraints': []}}
        self.knapsack = {'kind': 'combinatorial', 'model': {'type': 'knapsack', 'name': 'fixture',
            'items': [{'name': 'item', 'value': '2', 'weight': '1'}], 'capacity': '1'}}

    def qp_response(self):
        bundle = {'schema_version': 3, 'problem': self.qp,
                  'evidence': {'type': 'quadratic', 'certificate': {'primal': ['1']}}}
        envelope = {'bundle': bundle, 'result': {'status': 'optimal_candidate', 'solution': ['1'], 'objective': '-1'},
                    'verification': {'accepted': True, 'claim': 'untrusted-self-report'}}
        checked = {'accepted': True, 'claim': 'exact_convex_quadratic_optimal', 'solution': ['1'],
                   'objective': '-1', 'global_bound': '-1', 'absolute_gap': '0'}
        return envelope, checked

    def gap_response(self):
        envelope = {'bundle': {'schema_version': 3, 'problem': self.polynomial,
                    'evidence': {'type': 'polynomial', 'certificate': {'incumbent': ['1/10']}}},
                    'result': {'status': 'proven_gap', 'solution': ['1/10'], 'objective': '1/100',
                               'global_bound': '0', 'absolute_gap': '1/100'}}
        checked = {'accepted': True, 'claim': GAP, 'solution': ['1/10'], 'objective': '1/100',
                   'global_bound': '0', 'absolute_gap': '1/100'}
        return envelope, checked

    def evaluate(self, problem, envelope, checked, *more):
        with tempfile.TemporaryDirectory(prefix='oa-protocol-') as temporary:
            directory = Path(temporary)
            args = argparse.Namespace(timeout=1, repeats=1+len(more))
            replies = [(0, item, .001) for pair in [(envelope, checked), *more] for item in pair]
            with patch.object(rsi, 'invoke', side_effect=replies):
                return rsi.evaluate({'command': ['fixture-native'], 'files': {}},
                    [{'name': 'fixture', 'model': problem, 'path': directory / 'input.json'}],
                    directory / 'fixture-checker', {}, directory, args)

    def test_five_families_have_separate_train_and_holdout_fixtures(self):
        expected = {'linear_program', 'mixed_integer_linear', 'convex_quadratic', 'bounded_polynomial', 'combinatorial'}
        self.assertEqual({family(linear()), family(linear('integer')), family(self.qp),
                          family(self.polynomial), family(self.knapsack)}, expected)
        for split in corpus(ROOT).values():
            self.assertEqual({family(problem) for _, problem in split}, expected)

    def test_nonconvex_or_integer_quadratics_are_not_labelled_convex_qp(self):
        changed = copy.deepcopy(self.qp)
        changed['model']['quadratic'] = [['-2']]
        self.assertEqual(family(changed), 'bounded_polynomial')
        changed['model']['quadratic'] = [['2']]
        changed['model']['linear']['variables'][0]['kind'] = 'integer'
        self.assertEqual(family(changed), 'bounded_polynomial')

    def test_sense_uses_original_model_and_template_semantics(self):
        self.assertEqual(objective_sense(self.knapsack), 'max')
        for kind in ('assignment', 'traveling_salesperson'):
            self.assertEqual(objective_sense(dict(kind='combinatorial', model=dict(type=kind))), 'min')
        self.assertEqual(objective_sense(self.polynomial), 'min')
        self.qp['model']['linear']['sense'] = 'max'
        self.assertEqual(objective_sense(self.qp), 'max')

    def test_repeated_checked_values_must_agree_without_a_reference(self):
        def response(x, value):
            bundle = dict(schema_version=3, problem=self.polynomial)
            fields = dict(solution=[x], objective=value)
            return (dict(bundle=bundle, result=dict(status='feasible', **fields)),
                    dict(accepted=True, claim='exact_feasible', **fields))
        first = response('1', '1')
        score = self.evaluate(self.polynomial, *first, response('1', '2/2'))
        self.assertEqual(score['cases'][0]['objective_samples'], ['1', '1'])
        score = self.evaluate(self.polynomial, *first, response('2', '4'))
        self.assertFalse(score['eligible'])
        self.assertIn('inconsistent checked objectives', score['rejection'])

    def test_solver_cannot_supply_a_missing_or_conflicting_checker_value(self):
        problem = linear('integer')
        envelope = dict(bundle=dict(schema_version=2, model=problem, feasible_solution=['1']),
                        result=dict(status='node_limit', objective='-2', solution=['1']))
        for value in (None, '1', '-2/0', -2):
            checked = dict(accepted=True, claim='exact_feasible', objective=value)
            with self.subTest(value=value):
                self.assertFalse(self.evaluate(problem, envelope, checked)['eligible'])

    def test_smaller_gap_cannot_hide_worse_incumbent(self):
        old = dict(claim=GAP, absolute_gap='1/4', checked_objective='-1/2', sense='min')
        better = dict(old, absolute_gap='1/8', checked_objective='-2/4')
        self.assertTrue(no_weaker(old, better))
        for change in [dict(checked_objective='-7/16'), dict(checked_objective=None), dict(sense='max')]:
            self.assertFalse(no_weaker(old, dict(better, **change)))

    def test_advanced_exact_result_uses_independent_numeric_details(self):
        envelope, checked = self.qp_response()
        envelope['verification']['accepted'] = False
        score = self.evaluate(self.qp, envelope, checked)
        self.assertTrue(score['eligible'], score)
        self.assertEqual(score['proven'], 1)
        self.assertEqual(score['cases'][0]['family'], 'convex_quadratic')
        for field, value in (('solution', ['0']), ('objective', '0')):
            changed = copy.deepcopy(envelope)
            changed['result'][field] = value
            self.assertFalse(self.evaluate(self.qp, changed, checked)['eligible'])

    def test_original_problem_replacement_is_rejected_for_advanced_evidence(self):
        envelope, checked = self.qp_response()
        envelope['bundle']['problem'] = copy.deepcopy(self.qp)
        envelope['bundle']['problem']['model']['quadratic'] = [['4']]
        self.assertFalse(self.evaluate(self.qp, envelope, checked)['eligible'])

    def test_gap_is_scored_from_checker_not_candidate_verification(self):
        envelope, checked = self.gap_response()
        score = self.evaluate(self.polynomial, envelope, checked)
        self.assertTrue(score['eligible'], score)
        self.assertEqual(score['proven'], 0)
        self.assertEqual(score['cases'][0]['absolute_gap'], '1/100')
        changed = copy.deepcopy(envelope)
        changed['result']['absolute_gap'] = '0'
        self.assertFalse(self.evaluate(self.polynomial, changed, checked)['eligible'])
        for field in ('solution', 'objective', 'global_bound', 'absolute_gap'):
            missing = copy.deepcopy(checked)
            missing.pop(field)
            self.assertFalse(self.evaluate(self.polynomial, envelope, missing)['eligible'])

    def test_gap_direction_and_false_exact_status_are_rejected(self):
        envelope, checked = self.gap_response()
        checked['global_bound'] = '1/50'
        envelope['result']['global_bound'] = '1/50'
        with self.assertRaises(ValueError):
            validate_advanced(envelope, self.polynomial, checked)
        envelope, checked = self.gap_response()
        envelope['result']['status'] = 'optimal'
        self.assertFalse(self.evaluate(self.polynomial, envelope, checked)['eligible'])

    def test_gap_may_shrink_or_become_exact_but_never_increase(self):
        old = {'claim': GAP, 'absolute_gap': '1/100'}
        self.assertTrue(no_weaker(old, {'claim': GAP, 'absolute_gap': '1/200'}))
        self.assertFalse(no_weaker(old, {'claim': GAP, 'absolute_gap': '1/50'}))
        self.assertFalse(no_weaker(old, {'claim': 'exact_feasible'}))
        self.assertTrue(no_weaker(old, {'claim': 'exact_optimal'}))
        self.assertFalse(no_weaker(old, {'claim': 'exact_infeasible'}))
        self.assertFalse(no_weaker({'claim': 'exact_optimal'}, old))
        self.assertFalse(no_weaker({'claim': 'exact_optimal'}, {'claim': 'exact_infeasible'}))

    def test_nonfinite_numeric_and_ambiguous_json_fail_closed(self):
        for text in ('{"objective":1e999}', '{"objective":NaN}', '{"objective":Infinity}',
                     '{"status":"optimal","status":"unknown"}', '[' * 2000 + '0' + ']' * 2000):
            with self.subTest(text=text[:80]), self.assertRaises(ValueError):
                rsi.decode_json(text)
        self.assertEqual(rsi.decode_json('{"elapsed":0.5,"objective":"1/2"}'),
                         {'elapsed': .5, 'objective': '1/2'})

    def test_json_depth_counts_arrays_and_objects_including_empty_containers(self):
        for start, end in (('[', ']'), ('{"child":', '}')):
            with self.subTest(start=start):
                # 126 wrappers plus an empty container is within the limit.
                allowed = start * 126 + '[]' + end * 126
                rsi.decode_json(allowed)
                rsi.decode_json(allowed.encode())
                with self.assertRaises(ValueError):
                    rsi.decode_json('[' + allowed + ']')
                with self.assertRaises(ValueError):
                    rsi.decode_json(('{"root":' + allowed + '}').encode())

    def test_json_depth_ignores_brackets_in_strings_and_sibling_count(self):
        text = '[{"label":"' + '[{' * 200 + '"},' + '[],' * 500 + '{}]'
        self.assertEqual(len(rsi.decode_json(text)), 502)

    def test_advanced_numeric_values_require_exact_strings(self):
        envelope, checked = self.qp_response()
        for field, value in (('objective', float('inf')), ('objective', -1), ('solution', [1]),
                             ('absolute_gap', float('nan')), ('global_bound', ['-1'])):
            changed = copy.deepcopy(envelope)
            changed['result'][field] = value
            score = self.evaluate(self.qp, changed, checked)
            self.assertFalse(score['eligible'], (field, score))


if __name__ == '__main__':
    unittest.main()
