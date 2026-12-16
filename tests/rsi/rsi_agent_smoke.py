#!/usr/bin/env python3
"""No real provider calls: exercise Codex proposal isolation/audits with fixtures."""
import csv
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
ADAPTER = ROOT / 'tools/rsi/agent_propose.py'
ALLOWED = 'crates/solver-core/src/simplex.rs'
MARKER = '// candidate-local optimization fixture\n'


class CodingAgentTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix='oa-agent-proposer-')
        self.addCleanup(self.temporary.cleanup)
        self.directory = Path(self.temporary.name)
        self.tools = self.directory / 'tools'
        self.tools.mkdir()
        self.experiment = self.directory / 'experiment'
        self.experiment.mkdir()
        self.calls = self.directory / 'calls.jsonl'
        self.env = dict(os.environ, PATH=str(self.tools) + os.pathsep + os.environ['PATH'],
                        OA_TEST_AGENT_CALLS=str(self.calls))
        self.env.pop('OA_TEST_AGENT_MODE', None)
        self.env.pop('OA_TEST_CARGO_FAIL', None)
        self.env.pop('CARGO_BUILD_JOBS', None)
        self.env.pop('RUST_TEST_THREADS', None)
        self.original = hashlib.sha256((ROOT / ALLOWED).read_bytes()).hexdigest()
        self.program('codex', r'''
import json, os, sys
from pathlib import Path
args=sys.argv[1:]
prompt=sys.stdin.read()
with Path(os.environ['OA_TEST_AGENT_CALLS']).open('a') as log:
    log.write(json.dumps({'tool':'codex','args':args,'cwd':str(Path.cwd()),'prompt':prompt,'git_ceiling':os.environ.get('GIT_CEILING_DIRECTORIES'),'git_dir':os.environ.get('GIT_DIR'),'git_global':os.environ.get('GIT_CONFIG_GLOBAL')})+'\n')
if os.environ.get('OA_TEST_GIT_PROBE') == '1':
    import subprocess
    probe=subprocess.run(['git','rev-parse','--show-toplevel'],capture_output=True,text=True)
    with Path(os.environ['OA_TEST_AGENT_CALLS']).open('a') as log:
        log.write(json.dumps({'tool':'git-probe','exit':probe.returncode,'stdout':probe.stdout})+'\n')
mode=os.environ.get('OA_TEST_AGENT_MODE','allowed')
path=Path('crates/solver-core/src/simplex.rs')
if mode == 'fail': raise SystemExit(21)
if mode == 'protected': path=Path('crates/solver-checker/src/lib.rs')
if mode == 'rational': path=Path('crates/solver-core/src/rational.rs')
if mode == 'interval': path=Path('crates/solver-global/src/interval.rs')
if mode == 'conversion': path=Path('crates/prototype-api/src/optimization.rs')
if mode == 'quadratic': path=Path('crates/solver-quadratic/src/solver.rs')
if mode == 'global': path=Path('crates/solver-global/src/search.rs')
if mode == 'added': path=Path('crates/solver-core/src/extra.rs')
if mode == 'symlink':
    path.unlink()
    path.symlink_to(os.environ['OA_TEST_LINK_TARGET'])
elif mode == 'budget':
    path.write_text(path.read_text().replace('result.iterations >= budget','result.iterations > budget'))
elif mode != 'unchanged':
    with path.open('a') as out: out.write('// candidate-local optimization fixture\n')
summary=Path(args[args.index('--output-last-message')+1])
summary.write_text('A small local candidate change; tests and proof gate still required.\n')
''')
        self.program('cargo', r'''
import json, os, sys
from pathlib import Path
args=sys.argv[1:]
with Path(os.environ['OA_TEST_AGENT_CALLS']).open('a') as log:
    log.write(json.dumps({'tool':'cargo','args':args,'cwd':str(Path.cwd()),'target':os.environ.get('CARGO_TARGET_DIR'),'git_ceiling':os.environ.get('GIT_CEILING_DIRECTORIES'),'git_dir':os.environ.get('GIT_DIR'),'jobs':os.environ.get('CARGO_BUILD_JOBS'),'test_threads':os.environ.get('RUST_TEST_THREADS')})+'\n')
if os.environ.get('OA_TEST_CARGO_FAIL') == '1': raise SystemExit(42)
if args[0] == 'build':
    target=Path(os.environ['CARGO_TARGET_DIR'])/'release/oa-solver-lab'
    target.parent.mkdir(parents=True)
    target.write_text('#!/bin/sh\nprintf \'{"fixture":true}\\n\'\n')
    target.chmod(0o755)
''')

    def program(self, name, source):
        path = self.tools / name
        path.write_text(f'#!{sys.executable}\n' + source)
        path.chmod(0o755)

    def context(self, number=1, selected=None):
        return {'round': number, 'remaining': 3 - number,
                'incumbent': {'name': 'baseline'} if selected is None else {'name': 'candidate-1', 'proposal_name': selected['name']},
                'train': {'eligible': True, 'proven': 1, 'median_total_seconds': .01, 'cases': []},
                'previous_rounds': []}

    def propose(self, context=None, success=True):
        result = subprocess.run([sys.executable, str(ADAPTER), '--repo', str(ROOT)],
                                cwd=self.experiment, input=json.dumps(context or self.context()),
                                env=self.env, capture_output=True, text=True, timeout=15,
                                start_new_session=True)
        if success:
            self.assertEqual(result.returncode, 0, result.stderr)
            return json.loads(result.stdout)
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        response = json.loads(result.stdout)
        self.assertIn('error', response)
        self.assertNotIn('command', response, 'rejected proposal must not emit a candidate command')
        return result

    def read_calls(self):
        return [json.loads(line) for line in self.calls.read_text().splitlines()] if self.calls.exists() else []

    def manifest(self, proposal):
        return json.loads((self.experiment / proposal['name'].removeprefix('agent:')).read_text())

    def test_agent_edits_isolated_source_builds_and_emits_candidate(self):
        proposal = self.propose()
        manifest = self.manifest(proposal)
        source = Path(manifest['source_root'])
        calls = self.read_calls()
        codex = calls[0]
        self.assertEqual(codex['tool'], 'codex')
        for flag in ('--ask-for-approval', 'never', '--sandbox', 'workspace-write', '--ephemeral',
                     '--skip-git-repo-check', '--output-last-message', '--ignore-user-config'):
            self.assertIn(flag, codex['args'])
        self.assertEqual(Path(codex['cwd']), source)
        self.assertEqual(Path(codex['git_ceiling']), source.parent)
        self.assertEqual(codex['git_global'], os.devnull)
        self.assertIsNone(codex['git_dir'])
        self.assertFalse((source / '.git').exists())
        self.assertFalse((source / '.env').exists())
        self.assertFalse((source / 'target').exists())
        self.assertFalse((source / 'proofs').exists())
        self.assertFalse((source / '.codex').exists())
        self.assertTrue((source / 'crates/solver-quadratic/src/solver.rs').is_file())
        self.assertTrue((source / 'crates/solver-global/src/search.rs').is_file())
        for protected in ('crates/solver-core/src/rational.rs', 'crates/solver-quadratic/src/checker.rs', 'crates/solver-global/src/interval.rs',
                          'crates/prototype-api/src/optimization.rs'):
            self.assertEqual((source / protected).read_bytes(), (ROOT / protected).read_bytes())
        self.assertEqual(manifest['changed_files'], [ALLOWED])
        self.assertIn(MARKER.strip(), Path(manifest['diff']).read_text())
        self.assertFalse(manifest['production_modified'])
        self.assertEqual(hashlib.sha256((ROOT / ALLOWED).read_bytes()).hexdigest(), self.original)
        self.assertEqual([call['args'][0] for call in calls[1:]], ['test', 'build'])
        for call in calls[1:]:
            self.assertIn('--locked', call['args'])
            self.assertIn('--offline', call['args'])
            self.assertFalse(Path(call['target']).is_relative_to(source))
            self.assertEqual(Path(call['git_ceiling']), source.parent)
            self.assertIsNone(call['git_dir'])
            self.assertEqual(call['jobs'], '1')
            self.assertEqual(call['test_threads'], '1')
        self.assertEqual(proposal['command'][1:], ['--rule', 'dantzig'])
        output = subprocess.run(proposal['command'], capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(output.stdout), {'fixture': True})

    def test_agent_receives_the_published_scorecard(self):
        feedback = self.manifest(self.propose())['feedback']
        card = feedback['scorecard']
        self.assertEqual(set(feedback['round_targets']), {'quality', 'coverage', 'speed', 'breadth'})
        prompt = self.read_calls()[0]['prompt']
        self.assertIn('minimum number of affected cases', prompt)
        self.assertIn('claim for all admissible inputs', prompt)
        self.assertIn('invariant, termination argument', prompt)
        self.assertIn('open proof obligations', prompt)
        self.assertIn('Use small samples for development only', prompt)
        self.assertEqual(card['final_evaluation']['tracks']['knapsack']['models'], 325)
        self.assertIn(json.dumps(feedback['round_targets']), prompt)
        self.assertNotIn('one small', prompt)
        published = (ROOT / 'docs/scorecard/scorecard.json').read_bytes()
        self.assertEqual(card['sha256'], hashlib.sha256(published).hexdigest())
        self.assertEqual({key: value for key, value in card.items() if key != 'sha256'}, json.loads(published))
        # Held-out models reach the agent only as counts.
        with (ROOT / 'docs/rsi-v19/results.csv').open(newline='') as stream:
            hidden = {r['name'] for r in csv.DictReader(stream) if r['split'] == 'held_out'}
        self.assertTrue(hidden)
        self.assertFalse(hidden & {item['name'] for item in card['families']['mip']['worklist']})
        result = subprocess.run([sys.executable, str(ADAPTER), '--repo', str(ROOT), '--scorecard', os.devnull],
                                cwd=self.experiment, input=json.dumps(self.context(2)), env=self.env,
                                capture_output=True, text=True, timeout=15, start_new_session=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('error', json.loads(result.stdout))

    def test_explicit_build_and_test_concurrency_is_preserved(self):
        self.env['CARGO_BUILD_JOBS'] = '2'
        self.env['RUST_TEST_THREADS'] = '3'
        self.propose()
        builds = [call for call in self.read_calls() if call['tool'] == 'cargo']
        self.assertEqual(len(builds), 2)
        self.assertTrue(all(call['jobs'] == '2' and call['test_threads'] == '3' for call in builds))

    def test_git_does_not_discover_or_inherit_the_enclosing_worktree(self):
        subprocess.run(['git', 'init', '--quiet', str(self.experiment)], check=True, capture_output=True)
        self.env['GIT_DIR'] = str(self.experiment / '.git')
        self.env['GIT_WORK_TREE'] = str(self.experiment)
        self.env['OA_TEST_GIT_PROBE'] = '1'
        self.propose()
        probe = next(call for call in self.read_calls() if call['tool'] == 'git-probe')
        self.assertNotEqual(probe['exit'], 0)
        self.assertEqual(probe['stdout'], '')

    def test_selected_source_is_used_as_next_round_parent(self):
        first = self.propose()
        second = self.propose(self.context(2, selected=first))
        first_manifest, second_manifest = self.manifest(first), self.manifest(second)
        self.assertEqual((Path(first_manifest['source_root']) / ALLOWED).read_text().count(MARKER), 1)
        self.assertEqual((Path(second_manifest['source_root']) / ALLOWED).read_text().count(MARKER), 2)
        self.assertEqual(Path(second_manifest['parent_manifest']), (self.experiment / first['name'].removeprefix('agent:')).resolve())

    def test_rejected_candidate_is_not_used_as_next_round_parent(self):
        self.propose()
        second = self.propose(self.context(2))
        manifest = self.manifest(second)
        self.assertIsNone(manifest['parent_manifest'])
        self.assertEqual((Path(manifest['source_root']) / ALLOWED).read_text().count(MARKER), 1)

    def test_protected_path_new_file_budget_and_symlink_changes_are_rejected(self):
        for number, mode in enumerate(('protected', 'rational', 'interval', 'conversion', 'added', 'budget', 'symlink'), 1):
            with self.subTest(mode=mode):
                self.env['OA_TEST_AGENT_MODE'] = mode
                sentinel = self.directory / 'sentinel'
                sentinel.write_text('unchanged')
                self.env['OA_TEST_LINK_TARGET'] = str(sentinel)
                result = self.propose(self.context(number), success=False)
                self.assertIn('rejected', result.stderr)
                self.assertEqual(sentinel.read_text(), 'unchanged')
        self.assertFalse(any(call['tool'] == 'cargo' for call in self.read_calls()))

    def test_new_search_implementations_can_change_without_changing_shared_math(self):
        for number, (mode, path) in enumerate((('quadratic', 'crates/solver-quadratic/src/solver.rs'),
                                              ('global', 'crates/solver-global/src/search.rs')), 1):
            self.env['OA_TEST_AGENT_MODE'] = mode
            manifest = self.manifest(self.propose(self.context(number)))
            self.assertEqual(manifest['changed_files'], [path])
            source = Path(manifest['source_root'])
            self.assertEqual((source / 'crates/solver-core/src/rational.rs').read_bytes(),
                             (ROOT / 'crates/solver-core/src/rational.rs').read_bytes())

    def test_no_implementation_change_stops_without_build(self):
        self.env['OA_TEST_AGENT_MODE'] = 'unchanged'
        self.assertEqual(self.propose(), {'stop': True})
        self.assertEqual(len(self.read_calls()), 1)

    def test_provider_and_build_failure_do_not_return_candidates(self):
        self.env['OA_TEST_AGENT_MODE'] = 'fail'
        self.propose(success=False)
        self.env['OA_TEST_AGENT_MODE'] = 'allowed'
        self.env['OA_TEST_CARGO_FAIL'] = '1'
        self.propose(self.context(2), success=False)

    def test_selected_source_tampering_and_manifest_escape_are_rejected(self):
        first = self.propose()
        manifest = self.manifest(first)
        (Path(manifest['source_root']) / ALLOWED).write_text('tampered')
        self.assertIn('changed since validation', self.propose(self.context(2, selected=first), success=False).stderr)
        context = self.context(3, selected={'name': 'agent:../../outside.json'})
        self.assertIn('inside this experiment', self.propose(context, success=False).stderr)


if __name__ == '__main__':
    unittest.main()
