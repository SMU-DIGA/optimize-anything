#!/usr/bin/env python3
"""RSI rejection gates exercised against the actual independent Rust checker.

Build first:
  cargo build --locked -j1 -p optimize-cli -p solver-lab --bins
Run: python3 tests/rsi/rsi_smoke.py
"""
import argparse
import contextlib
import copy
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools/rsi'))
import run as rsi


class RsiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.solver = ROOT / 'target/debug/optimize-anything'
        cls.checker = ROOT / 'target/debug/oa-check-all'
        for binary in (cls.solver, cls.checker):
            if not binary.is_file():
                raise RuntimeError('Build CLI and checker first; see this test file header.')
        cls.model = json.loads((ROOT / 'examples/production.json').read_text())
        result = subprocess.run([str(cls.solver), 'solve', str(ROOT / 'examples/production.json'), '--json'],
                                capture_output=True, text=True, check=True)
        cls.valid = json.loads(result.stdout)

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='oa-rsi-test-')
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)
        self.checker_copy = self.directory / 'oa-check'
        shutil.copy2(self.checker, self.checker_copy)
        self.model_path = self.directory / 'model.json'
        self.model_path.write_text(json.dumps(self.model))
        self.protected = {str(path): rsi.digest(path) for path in (self.checker_copy, self.model_path)}
        self.case = {'name': 'production', 'path': self.model_path, 'model': self.model}
        self.args = argparse.Namespace(timeout=3, repeats=1)

    def fixture(self, envelope, ending=''):
        data = self.directory / 'response.json'
        data.write_text(json.dumps(envelope))
        program = self.directory / 'candidate.py'
        program.write_text('from pathlib import Path\nimport sys\nprint(Path(sys.argv[1]).read_text())\n' + ending)
        return rsi.snapshot_command([sys.executable, str(program), str(data)], self.directory, 'fixture')

    def evaluate(self, envelope):
        return rsi.evaluate(self.fixture(envelope), [self.case], self.checker_copy,
                            self.protected, self.directory, self.args)

    def test_uses_independent_checker_not_candidate_verification(self):
        valid = copy.deepcopy(self.valid)
        valid['verification'] = {'accepted': False, 'claim': 'unverified'}
        score = self.evaluate(valid)
        self.assertTrue(score['eligible'])
        self.assertEqual(score['proven'], 1)
        false = copy.deepcopy(self.valid)
        false['verification'] = {'accepted': True, 'claim': 'exact_optimal'}
        false['bundle']['certificate']['primal'][0] = '999'
        score = self.evaluate(false)
        self.assertFalse(score['eligible'])
        self.assertIn('checker rejected', score['rejection'])

    def test_faster_worse_feasible_incumbent_never_passes(self):
        for sense, old, worse in [('min', '1', '2'), ('max', '2', '1')]:
            model = dict(name='choice', sense=sense, objective=['1'], constraints=[],
                         variables=[dict(name='x', kind='integer', lower='0', upper='3')])
            self.model_path.write_text(json.dumps(model))
            self.protected[str(self.model_path)] = rsi.digest(self.model_path)
            self.case['model'] = model
            scores = []
            for value, seconds in [(old, 1), (worse, .1)]:
                envelope = dict(bundle=dict(schema_version=2, model=model, feasible_solution=[value]),
                                result=dict(status='node_limit', objective=value, solution=[value]),
                                verification=dict(claim='exact_optimal', objective='999'))
                score = self.evaluate(envelope)
                self.assertTrue(score['eligible'], score)
                row = score['cases'][0]
                self.assertEqual((row['claim'], row['sense'], row['checked_objective']),
                                 ('exact_feasible', sense, value))
                score['median_total_seconds'] = seconds
                scores.append(score)
            self.assertFalse(rsi.improved(*scores, .05))
            self.assertFalse(rsi.no_regressions(*scores))
            self.assertTrue(rsi.no_regressions(*reversed(scores)))

    def test_rejects_valid_proof_for_a_changed_input_model(self):
        false = copy.deepcopy(self.valid)
        false['bundle']['model']['name'] = 'different input'
        score = self.evaluate(false)
        self.assertFalse(score['eligible'])
        self.assertIn('model differs', score['rejection'])

    def test_reference_cannot_override_checker_or_create_a_proof(self):
        self.case['reference'] = {'minimum': '999', 'tolerance': '0'}
        score = self.evaluate(self.valid)
        self.assertFalse(score['eligible'])
        self.assertIn('published minimum', score['rejection'])
        score = self.evaluate({'result': {'status': 'node_limit'}})
        self.assertTrue(score['eligible'])
        row = score['cases'][0]
        self.assertEqual(row['claim'], 'no_claim')
        self.assertIsNone(row['reference_error'])
        self.assertIsNone(row['checked_objective'])

    def test_rejects_ui_result_that_disagrees_with_certificate(self):
        for mutation in ('objective', 'solution', 'status'):
            with self.subTest(mutation=mutation):
                false = copy.deepcopy(self.valid)
                false['result'][mutation] = {'objective': '999', 'solution': ['0', '0'], 'status': 'infeasible_candidate'}[mutation]
                self.assertFalse(self.evaluate(false)['eligible'])

    def test_a_claim_requires_evidence_but_limits_are_not_infeasibility(self):
        false = copy.deepcopy(self.valid)
        del false['bundle']
        self.assertFalse(self.evaluate(false)['eligible'])
        score = self.evaluate({'result': {'status': 'iteration_limit'}})
        self.assertTrue(score['eligible'])
        self.assertEqual(score['proven'], 0)
        self.assertEqual(score['cases'][0]['claim'], 'no_claim')
        self.assertIsNone(score['cases'][0]['checked_objective'])

    def test_cancelled_solver_is_no_claim_and_cannot_hide_a_result_or_crash(self):
        for code in (0, 1):
            candidate = self.fixture({'result': {'status': 'cancelled'}}, f'raise SystemExit({code})\n')
            score = rsi.evaluate(candidate, [self.case], self.checker_copy,
                                 self.protected, self.directory, self.args)
            self.assertTrue(score['eligible'], score)
            self.assertEqual(score['proven'], 0)
            self.assertEqual(score['cases'][0]['claim'], 'no_claim')
        for field, value in (('solution', ['0', '0']), ('objective', '0')):
            with self.subTest(field=field):
                self.assertFalse(self.evaluate({'result': {'status': 'cancelled', field: value}})['eligible'])
        candidate = self.fixture({'result': {'status': 'cancelled'}}, 'raise SystemExit(17)\n')
        score = rsi.evaluate(candidate, [self.case], self.checker_copy,
                             self.protected, self.directory, self.args)
        self.assertFalse(score['eligible'])
        self.assertIn('abnormal exit', score['rejection'])

    def test_modified_checker_or_input_fails_closed(self):
        candidate = self.fixture(self.valid)
        self.model_path.write_text('{}')
        score = rsi.evaluate(candidate, [self.case], self.checker_copy, self.protected, self.directory, self.args)
        self.assertFalse(score['eligible'])
        self.assertIn('experiment input changed', score['rejection'])

    def test_malformed_status_is_a_rejection_not_an_uncaught_exception(self):
        for status in ([], {}, 42, True, None):
            with self.subTest(status=status):
                score = self.evaluate({'result': {'status': status}})
                self.assertFalse(score['eligible'])
                self.assertIn('string status', score['rejection'])

    def test_budget_stop_cannot_hide_an_abnormal_exit(self):
        for ending, accepted in (
            ('raise SystemExit(0)\n', True), ('raise SystemExit(1)\n', True),
            ('raise SystemExit(17)\n', False),
            ('import os, signal\nsys.stdout.flush()\nos.kill(os.getpid(), signal.SIGTERM)\n', False),
        ):
            with self.subTest(ending=ending):
                candidate = self.fixture({'result': {'status': 'iteration_limit'}}, ending)
                score = rsi.evaluate(candidate, [self.case], self.checker_copy,
                                     self.protected, self.directory, self.args)
                self.assertEqual(score['eligible'], accepted, score)
                if accepted:
                    self.assertEqual(score['proven'], 0)
                else:
                    self.assertIn('abnormal exit', score['rejection'])

    def test_crash_timeout_and_oversized_output_are_rejected(self):
        scripts = ["raise SystemExit(2)", "import time; time.sleep(2)", "print('x' * (9 * 1024 * 1024))"]
        for source in scripts:
            with self.subTest(source=source):
                program = self.directory / 'bad.py'
                program.write_text(source)
                with self.assertRaises(ValueError):
                    rsi.invoke([sys.executable, str(program)], cwd=self.directory, timeout=0.1)

    def test_concrete_lean_audit_rejects_custom_axioms_and_missing_audit(self):
        for theorem in rsi.LEAN_THEOREMS.values():
            accepted = f"'GeneratedCertificate.{theorem}' depends on axioms: [propext, Quot.sound]\nLean accepted the concrete canonical theorem."
            rsi.audit_lean_output(accepted, theorem)
            for text in (accepted.replace('Quot.sound', 'sorryAx'), accepted.replace('Quot.sound', 'custom_axiom'),
                         accepted.replace(theorem, 'other'), 'Lean accepted the concrete canonical theorem.'):
                with self.subTest(output=text), self.assertRaises(ValueError):
                    rsi.audit_lean_output(text, theorem)

    def test_integer_results_must_pass_the_matching_lean_gate(self):
        self.args.require_lean = True
        for infeasible in (False, True):
            model = {'name': 'integer gate', 'sense': 'max',
                     'variables': [{'name': 'x', 'kind': 'integer', 'lower': '-2', 'upper': '3'}],
                     'objective': ['1'], 'constraints': [
                         {'name': 'fractional bound', 'coefficients': ['1'],
                          'relation': 'eq' if infeasible else 'le', 'rhs': '1/2' if infeasible else '3/2'}]}
            self.model_path.write_text(json.dumps(model))
            self.protected[str(self.model_path)] = rsi.digest(self.model_path)
            self.case['model'] = model
            solved = subprocess.run([str(self.solver), 'solve', str(self.model_path), '--json'],
                                    capture_output=True, text=True, check=True)
            envelope = json.loads(solved.stdout)
            claim = 'exact_integer_infeasible' if infeasible else 'exact_integer_optimal'
            with self.subTest(claim=claim), patch.object(rsi, 'check_lean', return_value='witness') as gate:
                score = self.evaluate(envelope)
                self.assertTrue(score['eligible'], score)
                self.assertTrue(score['cases'][0]['lean_checked'])
                self.assertEqual(score['cases'][0]['checked_objective'], None if infeasible else '1')
                self.assertEqual(gate.call_args.args[1], claim)
            with patch.object(rsi, 'check_lean', side_effect=ValueError('kernel rejected')):
                self.assertFalse(self.evaluate(envelope)['eligible'])

    def test_lean_cache_cannot_substitute_another_claim(self):
        bundle = self.valid['bundle']
        encoded = json.dumps(bundle, sort_keys=True, separators=(',', ':')).encode()
        key = rsi.hashlib.sha256(encoded).hexdigest()
        self.args._lean_context = {'cache': {key: 'checked_infeasible'}}
        with self.assertRaisesRegex(ValueError, 'does not establish'):
            rsi.check_lean(bundle, 'exact_optimal', self.protected, self.args)

    def test_failed_baseline_keeps_rejection_report_without_a_champion(self):
        false = copy.deepcopy(self.valid)
        false['bundle']['certificate']['primal'][0] = '999'
        candidate = self.fixture(false)
        destination = self.directory / 'rejected-baseline'
        with self.assertRaisesRegex(ValueError, 'baseline failed validation'):
            rsi.main(['--baseline', json.dumps(candidate['command']),
                      '--checker', str(self.checker), '--cases-per-split', '1', '--repeats', '1',
                      '--output', str(destination)])
        report = json.loads((destination / 'report.json').read_text())
        self.assertEqual(report['status'], 'rejected')
        self.assertFalse(report['baseline']['train']['eligible'])
        self.assertIn('checker rejected', report['baseline']['train']['rejection'])
        self.assertFalse(report['production_modified'])
        self.assertFalse((destination / 'champion.json').exists())

        malformed = self.fixture({'result': {'status': []}})
        destination = self.directory / 'malformed-baseline'
        with self.assertRaisesRegex(ValueError, 'string status'):
            rsi.main(['--baseline', json.dumps(malformed['command']),
                      '--checker', str(self.checker), '--cases-per-split', '1', '--repeats', '1',
                      '--output', str(destination)])
        self.assertEqual(json.loads((destination / 'report.json').read_text())['status'], 'rejected')
        self.assertFalse((destination / 'champion.json').exists())

    def test_selection_requires_coverage_and_measured_improvement(self):
        def score(claims, seconds):
            return {'eligible': True, 'proven': sum(x in rsi.PROVEN for x in claims),
                    'median_total_seconds': seconds, 'cases': [{'claim': claim} for claim in claims]}
        baseline = score(['exact_optimal', 'exact_feasible'], 1.0)
        self.assertFalse(rsi.improved(baseline, score(['exact_feasible', 'exact_optimal'], 0.1), 0.05))
        self.assertFalse(rsi.improved(baseline, score(['exact_optimal', 'exact_feasible'], 0.99), 0.05))
        self.assertTrue(rsi.improved(baseline, score(['exact_optimal', 'exact_feasible'], 0.8), 0.05))
        self.assertTrue(rsi.improved(baseline, score(['exact_optimal', 'exact_optimal'], 2.0), 0.05))

    def test_explicit_agent_flag_uses_adapter_without_a_real_provider_call(self):
        original_invoke = rsi.invoke
        observed = []
        def intercept(command, **kwargs):
            if len(command) > 1 and command[1].endswith('/tools/rsi/agent_propose.py'):
                observed.append((command, kwargs))
                return 0, {'stop': True}, 0.0
            return original_invoke(command, **kwargs)
        with contextlib.redirect_stdout(io.StringIO()), patch.object(rsi, 'invoke', side_effect=intercept):
            self.assertEqual(rsi.main(['--agent', 'codex', '--baseline', json.dumps([str(self.solver)]),
                                      '--checker', str(self.checker), '--cases-per-split', '1', '--repeats', '1',
                                      '--output', str(self.directory / 'agent-hook')]), 0)
        self.assertEqual(len(observed), 1)
        self.assertEqual(observed[0][1]['timeout'], 600)
        self.assertEqual(observed[0][1]['input_value']['round'], 1)
        self.assertNotIn('--scorecard', observed[0][0])
        card = ROOT / 'docs/scorecard/scorecard.json'
        with contextlib.redirect_stdout(io.StringIO()), patch.object(rsi, 'invoke', side_effect=intercept):
            self.assertEqual(rsi.main(['--agent', 'codex', '--agent-scorecard', str(card),
                                      '--baseline', json.dumps([str(self.solver)]),
                                      '--checker', str(self.checker), '--cases-per-split', '1',
                                      '--output', str(self.directory / 'agent-card')]), 0)
        self.assertEqual(observed[1][0][-2:], ['--scorecard', str(card)])
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            rsi.main(['--agent-scorecard', str(card), '--output', str(self.directory / 'no-agent')])
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as error:
            rsi.main(['--agent', 'codex', '--proposer', '["unused"]', '--output', str(self.directory / 'conflict')])
        self.assertEqual(error.exception.code, 2)

    def test_proposer_feedback_loop_retains_only_after_holdout(self):
        slow = self.directory / 'slow.py'
        slow.write_text('import subprocess, sys\nraise SystemExit(subprocess.call(' + repr([str(self.solver)]) + ' + sys.argv[1:]))\n')
        proposer = self.directory / 'proposer.py'
        context_log = self.directory / 'contexts.jsonl'
        proposer.write_text('import json, sys\nfrom pathlib import Path\ncontext=json.load(sys.stdin)\n'
                            'assert not Path("holdout").exists()\n'
                            'assert "corpus_manifest" not in json.loads(Path("report.json").read_text())\n'
                            'with Path(' + repr(str(context_log)) + ').open("a") as out: out.write(json.dumps(context)+"\\n")\n'
                            'print(json.dumps({"stop":True} if context["previous_rounds"] else '
                            '{"name":"remove-fixture-delay","command":' + repr([str(self.solver)]) + '}))\n')
        destination = self.directory / 'experiment'
        actual_invoke = rsi.invoke
        def fixture_timing(command, **kwargs):
            code, value, elapsed = actual_invoke(command, **kwargs)
            # Exercise real solver/checker/proposer calls with controlled timing
            # observations; this workflow regression is not a performance claim.
            if 'solve' in command:
                elapsed = .02 if str(slow) in command else .001
            return code, value, elapsed
        with contextlib.redirect_stdout(io.StringIO()), patch.object(rsi, 'invoke', side_effect=fixture_timing):
            self.assertEqual(rsi.main(['--baseline', json.dumps([sys.executable, str(slow)]),
                                      '--proposer', json.dumps([sys.executable, str(proposer)]),
                                      '--checker', str(self.checker), '--rounds', '3', '--repeats', '1',
                                      '--cases-per-split', '1',
                                      '--timeout', '10', '--output', str(destination)]), 0)
        report = json.loads((destination / 'report.json').read_text())
        self.assertEqual(report['schema_version'], 2)
        self.assertEqual(report['retained']['name'], 'candidate-1', report)
        self.assertEqual(len(report['rounds']), 1)
        self.assertFalse(report['production_modified'])
        self.assertTrue(report['finalist_holdout']['eligible'])
        self.assertEqual(report['split_sizes'], {'train': 1, 'holdout': 1})
        self.assertEqual(report['corpus_sha256'], rsi.manifest_digest(report['corpus_manifest']))
        self.assertEqual(len(list((destination / 'holdout').glob('*.json'))), 1)
        contexts = [json.loads(line) for line in context_log.read_text().splitlines()]
        self.assertEqual(len(contexts), 2)
        self.assertTrue(all('holdout' not in context for context in contexts))
        self.assertTrue((destination / 'champion.json').is_file())


if __name__ == '__main__':
    unittest.main()
