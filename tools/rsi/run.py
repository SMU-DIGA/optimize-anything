#!/usr/bin/env python3
"""Bounded solver experiments with independently checked results.

Candidates receive: <command prefix> solve <model.json> --json.
An optional proposer reads one JSON context on stdin and returns
{"name": "candidate", "command": ["/absolute/program", ...]} or {"stop": true}.
No candidate may replace the trusted checker or promote itself into production.
"""
import argparse
import hashlib
import json
import math
import re
from pathlib import Path
import shutil
import statistics
import sys
import tempfile
from fractions import Fraction

from corpus import corpus
from process_control import Cancelled, run_bounded
from protocol import (EXACT, GAP, OBJECTIVE_CLAIMS, better_guarantee, family, no_weaker,
                      objective_sense, original_problem, validate_advanced)
from public_benchmarks import CACHE, manifest_digest, public_cases, reference_error, validate_public_manifest
from registry import NAME, model_scope, rational

ROOT = Path(__file__).resolve().parents[2]
MAX_OUTPUT = 8 * 1024 * 1024
# Match the default container limit in the Rust checker's serde_json decoder.
MAX_JSON_DEPTH = 127
PROVEN = EXACT
LEAN_THEOREMS = {
    "exact_optimal": "checked_optimum",
    "exact_infeasible": "checked_infeasible",
    "exact_integer_optimal": "checked_integer_optimum",
    "exact_integer_infeasible": "checked_integer_infeasible",
}
LIMITS = {"iteration_limit", "node_limit", "arithmetic_limit", "unsupported", "unknown", "cancelled",
          "active_set_limit", "depth_limit", "arithmetic_work_limit"}


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def check_json_depth(value):
    """Count open containers without depending on Python's recursion limit."""
    # One iterator per ancestor keeps memory proportional to depth, even for
    # certificates with large, flat node arrays. The root container is level 1.
    stack = [iter((value,))]
    while stack:
        for item in stack[-1]:
            if isinstance(item, (list, dict)):
                if len(stack) > MAX_JSON_DEPTH:
                    raise ValueError('JSON nesting limit exceeded')
                stack.append(iter(item.values() if isinstance(item, dict) else item))
                break
        else:
            stack.pop()


def decode_json(data):
    def finite_float(token):
        value = float(token)
        if not math.isfinite(value):
            raise ValueError('non-finite JSON number')
        return value

    def invalid_constant(_token):
        raise ValueError('non-standard JSON number')

    def unique_fields(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError('duplicate JSON field')
            result[key] = value
        return result

    try:
        value = json.loads(data, parse_float=finite_float, parse_constant=invalid_constant,
                           object_pairs_hook=unique_fields)
        check_json_depth(value)
        return value
    except (ValueError, UnicodeDecodeError, RecursionError, OverflowError) as error:
        raise ValueError('invalid, ambiguous or excessively nested JSON') from error


def json_command(value):
    try:
        command = decode_json(value) if isinstance(value, str) else value
    except ValueError as error:
        raise ValueError(f"command must be a JSON array: {error}") from error
    if not isinstance(command, list) or not command or not all(isinstance(x, str) and x for x in command):
        raise ValueError("command must be a nonempty JSON array of nonempty strings")
    executable = shutil.which(command[0])
    if not executable:
        raise ValueError(f"executable not found: {command[0]}")
    return [str(Path(executable).resolve()), *command[1:]]


def invoke(command, *, cwd, timeout, input_value=None, expect_json=True):
    """Limit wall time, output size and descendants; never use a shell."""
    with tempfile.TemporaryFile() as stdout, tempfile.TemporaryFile() as stderr:
        code, elapsed = run_bounded(command, cwd=cwd, timeout=timeout, stdout=stdout, stderr=stderr,
                                    limit=MAX_OUTPUT,
                                    input_data=None if input_value is None else json.dumps(input_value).encode(),
                                    cleanup_grace=1.0)
        stdout.seek(0)
        stderr.seek(0)
        data = stdout.read(MAX_OUTPUT + 1)
        error = stderr.read(MAX_OUTPUT + 1)
        if len(data) >= MAX_OUTPUT or len(error) >= MAX_OUTPUT:
            raise ValueError("process output exceeded 8 MiB")
        if expect_json:
            try:
                value = decode_json(data)
            except ValueError as exc:
                raise ValueError(f"process returned invalid JSON (exit {code})") from exc
        else:
            value = (data + error).decode('utf-8', errors='replace')
        return code, value, elapsed


def snapshot_command(command, directory, name):
    """Freeze native executables; record hashes of script/interpreter inputs too."""
    command = json_command(command)
    source = Path(command[0])
    magic = source.read_bytes()[:4]
    interpreter = source.name.startswith(('python', 'node', 'ruby', 'perl')) or source.name in ('bash', 'sh', 'zsh')
    if not interpreter and magic in (b'\x7fELF', b'\xcf\xfa\xed\xfe', b'\xfe\xed\xfa\xcf', b'\xca\xfe\xba\xbe'):
        destination = directory / name
        shutil.copy2(source, destination)
        destination.chmod(0o500)
        command[0] = str(destination)
    files = {str(Path(arg).resolve()): digest(arg) for arg in command if Path(arg).is_file()}
    return {"name": name, "command": command, "files": files}


def assert_unchanged(files):
    for path, expected in files.items():
        if not Path(path).is_file() or digest(path) != expected:
            raise ValueError(f"experiment input changed: {path}")


def validate_result(envelope, model, checker_claim):
    """The result shown to a user must agree with the independently checked proof."""
    result = envelope.get("result")
    if not isinstance(result, dict):
        raise ValueError("missing result object")
    expected_status = ("infeasible_candidate" if "infeasible" in checker_claim else
                       "optimal_candidate" if checker_claim in PROVEN else None)
    if expected_status and result.get("status") != expected_status:
        raise ValueError("result status disagrees with checked certificate")
    if checker_claim == "exact_feasible" and result.get("status") not in LIMITS:
        raise ValueError("a feasible-only certificate cannot establish optimality")
    bundle = envelope["bundle"]
    if "infeasible" in checker_claim:
        if result.get("solution") is not None or result.get("objective") is not None:
            raise ValueError("infeasibility result contains a claimed solution")
        return
    certificate = bundle.get("certificate") or {}
    mip = bundle.get("mip_certificate") or {}
    point = certificate.get("primal", bundle.get("feasible_solution", mip.get("incumbent")))
    solution = result.get("solution")
    try:
        if not isinstance(point, list) or not isinstance(solution, list) or len(solution) != len(model["variables"]):
            raise ValueError("result has no matching solution")
        if list(map(Fraction, point)) != list(map(Fraction, solution)):
            raise ValueError("result solution differs from its certificate")
        objective = sum(Fraction(a) * Fraction(b) for a, b in zip(model["objective"], point))
        if Fraction(result["objective"]) != objective:
            raise ValueError("result objective differs from exact model objective")
        return str(objective)
    except (TypeError, KeyError, ZeroDivisionError) as error:
        raise ValueError("invalid exact solution or objective") from error


def audit_lean_output(output, theorem):
    if 'Lean accepted the concrete canonical theorem.' not in output:
        raise ValueError('Lean did not report concrete theorem acceptance')
    audits = re.findall(r"'GeneratedCertificate\.([^']+)' depends on axioms: \[([^\]]*)\]", output)
    if len(audits) != 1 or audits[0][0] != theorem:
        raise ValueError('missing or ambiguous concrete Lean axiom audit')
    axioms = set(filter(None, map(str.strip, audits[0][1].split(','))))
    if axioms - {'propext', 'Classical.choice', 'Quot.sound'}:
        raise ValueError('concrete theorem depends on an unapproved axiom')


def check_lean(bundle, claim, protected, args):
    if claim not in LEAN_THEOREMS:
        raise ValueError('required Lean gate does not support this claim')
    encoded = json.dumps(bundle, sort_keys=True, separators=(',', ':')).encode()
    key = hashlib.sha256(encoded).hexdigest()
    context = args._lean_context
    theorem = LEAN_THEOREMS[claim]
    if key in context['cache'] and context['cache'][key] != theorem:
        raise ValueError('cached Lean theorem does not establish the checked claim')
    if key not in context['cache']:
        bundle_path = Path(context['directory']) / f'{key}.json'
        witness = bundle_path.with_suffix('.lean')
        bundle_path.write_bytes(encoded)
        code, output, _ = invoke([sys.executable, context['exporter'], str(bundle_path),
                                  '--output', str(witness), '--check'], cwd=ROOT,
                                 timeout=args.lean_timeout, expect_json=False)
        assert_unchanged(protected)
        if code != 0:
            raise ValueError('Lean kernel did not accept the concrete certificate: ' + output[-1000:])
        audit_lean_output(output, theorem)
        protected[str(bundle_path)] = digest(bundle_path)
        protected[str(witness)] = digest(witness)
        context['cache'][key] = theorem
    return key


def evaluate(candidate, cases, checker, protected, directory, args):
    rows = []
    for case in cases:
        elapsed = []
        claims = []
        gaps = []
        work = []
        observations = []
        polynomial_point = None
        reasons = []
        for repetition in range(args.repeats):
            try:
                assert_unchanged({**protected, **candidate["files"]})
                code, envelope, seconds = invoke(candidate["command"] + ["solve", str(case["path"]), "--json"],
                                                 cwd=directory, timeout=args.timeout)
                assert_unchanged({**protected, **candidate["files"]})
                if not isinstance(envelope, dict):
                    raise ValueError("solver output must be a JSON object")
                result = envelope.get('result')
                if not isinstance(result, dict) or not isinstance(result.get('status'), str):
                    raise ValueError('solver result must contain a string status')
                bundle = envelope.get("bundle")
                status = result['status']
                reason = result.get('termination_reason') or result.get('termination')
                reasons.append(reason if isinstance(reason, str) and 0 < len(reason) <= 64 else status[:64])
                if bundle is None:
                    if code not in (0, 1):
                        raise ValueError(f'candidate failed with abnormal exit {code}')
                    if status not in LIMITS:
                        raise ValueError("claim without a certificate")
                    if any((envelope.get("result") or {}).get(field) is not None for field in ('solution', 'objective', 'global_bound', 'absolute_gap')):
                        raise ValueError("solution or objective without a certificate")
                    claims.append("no_claim")
                    gaps.append(None)
                    observations.append((None, None))
                else:
                    if code != 0:
                        raise ValueError(f"candidate failed with exit {code}")
                    if original_problem(bundle) != case["model"]:
                        raise ValueError("certificate model differs from the input model")
                    checked_code, verified, _ = invoke([str(checker), "-"], cwd=directory,
                                                       timeout=args.timeout, input_value=bundle)
                    assert_unchanged(protected)
                    if checked_code != 0 or verified.get("accepted") is not True:
                        raise ValueError("independent checker rejected certificate")
                    claim = verified.get("claim")
                    if claim not in PROVEN | {"exact_feasible", GAP}:
                        raise ValueError("checker returned unsupported claim")
                    if bundle.get('schema_version') == 3:
                        gaps.append(validate_advanced(envelope, case['model'], verified))
                        if repetition == 0 and case['model'].get('kind') == 'polynomial':
                            # Retain the checked witness for optional post-run algebraic audits.
                            polynomial_point = verified.get('solution')
                    else:
                        if claim == GAP:
                            raise ValueError('legacy certificate cannot establish a global gap')
                        point_value = validate_result(envelope, case["model"], claim)
                        gaps.append(None)
                        # The legacy Lean gate can use oa-check. It validates
                        # the LP/MIP witness but omits its numeric details.
                        if getattr(args, 'require_lean', False) and 'objective' not in verified:
                            verified = dict(verified, objective=point_value)
                    objective = None
                    if claim in OBJECTIVE_CLAIMS:
                        objective = rational(verified.get('objective'))
                        if Fraction(result['objective']) != Fraction(objective):
                            raise ValueError('result objective differs from checker')
                    elif verified.get('objective') is not None:
                        raise ValueError('infeasibility cannot carry an objective')
                    error = reference_error(case['reference'], verified) if case.get('reference') else None
                    observations.append((objective, error))
                    if getattr(args, 'require_lean', False):
                        if bundle.get('schema_version') == 3:
                            raise ValueError('Lean experiment does not support advanced problem families')
                        check_lean(bundle, claim, protected, args)
                    claims.append(claim)
                elapsed.append(seconds)
                work.append((envelope.get("result") or {}).get("iterations"))
            except (ValueError, OSError, AttributeError) as error:
                return {"eligible": False, "rejection": f'{case["name"]}: {error}', "cases": rows}
        if len(set(claims)) != 1 or len(set(gaps)) != 1:
            return {"eligible": False, "rejection": f'{case["name"]}: inconsistent repeated claims', "cases": rows}
        if len(set(observations)) != 1:
            return {"eligible": False, "rejection": f'{case["name"]}: inconsistent checked objectives', "cases": rows}
        objective, error = observations[0]
        rows.append({"name": case["name"], "family": family(case['model']), "claim": claims[0],
                     "sense": objective_sense(case['model']), "checked_objective": objective,
                     "objective_samples": [value for value, _ in observations],
                     "absolute_gap": gaps[0], "median_seconds": statistics.median(elapsed),
                     "samples_seconds": elapsed, "reported_pivots": work,
                     "reported_termination": reasons,
                     "lean_checked": bool(getattr(args, 'require_lean', False) and claims[0] in PROVEN)})
        if polynomial_point is not None:
            rows[-1]['checked_solution'] = polynomial_point
        if case.get('reference'):
            rows[-1].update(reference_minimum=case['reference']['minimum'], reference_error=error)
    return {"eligible": True, "proven": sum(row["claim"] in PROVEN for row in rows),
            "median_total_seconds": sum(row["median_seconds"] for row in rows), "cases": rows}


def no_regressions(before, after):
    return after["eligible"] and len(before["cases"]) == len(after["cases"]) and all(no_weaker(old, new)
                                     for old, new in zip(before["cases"], after["cases"]))


def improved(before, after, fraction):
    if not no_regressions(before, after):
        return False
    return (any(better_guarantee(old, new) for old, new in zip(before['cases'], after['cases'])) or
            after["median_total_seconds"] <= before["median_total_seconds"] * (1 - fraction))


def write_report(path, report):
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(report, indent=2, ensure_ascii=False) + '\n')
    temporary.replace(path)


def select_cases(args):
    selected = {'train': [], 'holdout': []}
    if args.corpus != 'public':
        for split, items in corpus(ROOT).items():
            for name, model in items[:args.cases_per_split]:
                selected[split].append({'name': name, 'model': model})
    if args.corpus != 'builtin':
        for split, name, model, reference in public_cases(args.benchmark_cache):
            selected[split].append(dict(name=name, model=model, reference=reference))
    seen = set()
    manifest = []
    for split, items in selected.items():
        for case in items:
            name = case['name']
            _, semantic = model_scope(case['model'])
            if not NAME.fullmatch(name) or name in seen or semantic in seen:
                raise ValueError(f'duplicate or invalid benchmark: {name}')
            seen.update((name, semantic))
            manifest.append(dict(split=split, name=name, semantic_sha256=semantic,
                                 reference=case.get('reference')))
    if args.corpus != 'builtin':
        validate_public_manifest(manifest)
    return selected, manifest


def freeze_split(directory, items, protected):
    directory.mkdir()
    for case in items:
        path = directory / (case['name'] + '.json')
        path.write_text(json.dumps(case['model'], indent=2) + '\n')
        path.chmod(0o400)
        protected[str(path)] = digest(path)
        case['path'] = path


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    lab = str(ROOT / 'target/release/oa-solver-lab')
    parser.add_argument('--baseline', default=json.dumps([lab, '--rule', 'bland']), help='JSON argv prefix')
    parser.add_argument('--candidate', action='append', default=[], help='JSON argv prefix; may repeat')
    proposer_choice = parser.add_mutually_exclusive_group()
    proposer_choice.add_argument('--proposer', help='JSON argv; receives training observations on stdin')
    proposer_choice.add_argument('--agent', choices=['codex'], help='explicitly enable the Codex coding-agent proposer')
    parser.add_argument('--agent-scorecard', type=Path,
                        help='local development scorecard for an explicitly enabled agent')
    parser.add_argument('--checker', default=str(ROOT / 'target/release/oa-check-all'))
    parser.add_argument('--rounds', type=int, default=1)
    parser.add_argument('--repeats', type=int, default=1)
    parser.add_argument('--timeout', type=float, default=30)
    parser.add_argument('--proposer-timeout', type=float, help='default 600s with --agent, 120s otherwise')
    parser.add_argument('--min-speedup', type=float, default=0.05)
    parser.add_argument('--max-holdout-slowdown', type=float, default=0.10)
    parser.add_argument('--require-lean', action='store_true', help='every accepted LP/MIP proof also checked by Lean')
    parser.add_argument('--lean-timeout', type=float, default=180)
    parser.add_argument('--lean-exporter', type=Path, default=ROOT / 'scripts/export-lean-certificate.py')
    parser.add_argument('--corpus', choices=['builtin', 'public', 'combined'], default='builtin',
                        help='built-in development cases, fixed public benchmarks, or both full sets')
    parser.add_argument('--benchmark-cache', type=Path, default=CACHE, help='offline COIN-OR archive directory')
    parser.add_argument('--cases-per-split', type=int, help='prefix length for builtin only (default 3)')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args(argv)
    if args.corpus == 'builtin' and args.cases_per_split is None:
        args.cases_per_split = 3
    if args.corpus != 'builtin' and args.cases_per_split is not None:
        parser.error('public and combined use fixed full splits; omit --cases-per-split')
    if args.proposer_timeout is None:
        args.proposer_timeout = 600 if args.agent else 120
    if args.agent_scorecard and not args.agent:
        parser.error('--agent-scorecard requires --agent')
    if args.agent == 'codex':
        proposer = [sys.executable, str(ROOT / 'tools/rsi/agent_propose.py')]
        if args.agent_scorecard:
            if not args.agent_scorecard.is_file():
                parser.error('missing --agent-scorecard file')
            proposer.extend(['--scorecard', str(args.agent_scorecard.resolve())])
        args.proposer = json.dumps(proposer)
    if not 1 <= args.rounds <= 20 or not 1 <= args.repeats <= 20:
        parser.error('rounds and repeats must be between 1 and 20')
    if not 0 < args.timeout <= 300 or not 0 < args.proposer_timeout <= 600:
        parser.error('timeouts must be positive and bounded (300s solver / 600s proposer)')
    if not 0 <= args.min_speedup < 1 or not 0 <= args.max_holdout_slowdown < 1:
        parser.error('speedup and slowdown thresholds must be in [0, 1)')
    if (args.cases_per_split is not None and not 1 <= args.cases_per_split <= 100) or not 0 < args.lean_timeout <= 600:
        parser.error('cases-per-split must be 1–100; Lean timeout must be 0–600s')
    args.lean_exporter = args.lean_exporter.resolve()
    args.benchmark_cache = args.benchmark_cache.resolve()
    cases, manifest = select_cases(args)
    args.output = args.output.resolve()
    args.output.mkdir(parents=True, exist_ok=False)
    binaries = args.output / 'executables'
    binaries.mkdir()
    checker = binaries / 'oa-check'
    shutil.copy2(args.checker, checker)
    checker.chmod(0o500)
    protected = {str(checker): digest(checker)}
    if args.require_lean:
        proof_files = [args.lean_exporter, ROOT / 'scripts/check-proofs.sh',
                       ROOT / 'proofs/lean-toolchain', ROOT / 'proofs/lakefile.toml',
                       ROOT / 'proofs/lake-manifest.json', *sorted((ROOT / 'proofs').rglob('*.lean'))]
        proof_files = [path for path in proof_files if '.lake' not in path.parts]
        protected.update({str(path): digest(path) for path in proof_files})
        code, output, _ = invoke(['bash', str(ROOT / 'scripts/check-proofs.sh')], cwd=ROOT,
                                 timeout=args.lean_timeout, expect_json=False)
        assert_unchanged(protected)
        if code != 0 or 'sorryAx' in output:
            raise ValueError('generic Lean proof audit failed: ' + output[-1000:])
        # Lake normally reuses compiled proof modules. Protect those too, and
        # audit each concrete theorem's dependencies rather than only sorryAx.
        protected.update({str(path): digest(path) for path in (ROOT / 'proofs/.lake/build/lib/lean').rglob('*') if path.is_file()})
        for tool in ('lean', 'lake'):
            tool_code, tool_path, _ = invoke(['lake', 'env', 'which', tool], cwd=ROOT / 'proofs',
                                             timeout=args.lean_timeout, expect_json=False)
            if tool_code != 0:
                raise ValueError(f'cannot resolve pinned {tool} executable')
            path = Path(tool_path.strip()).resolve()
            protected[str(path)] = digest(path)
        launcher = Path(shutil.which('lake')).resolve()
        protected[str(launcher)] = digest(launcher)
        protected[str(Path(sys.executable).resolve())] = digest(sys.executable)
        lean_directory = args.output / 'lean'
        lean_directory.mkdir()
        args._lean_context = {'exporter': str(args.lean_exporter), 'directory': str(lean_directory), 'cache': {}}
    freeze_split(args.output / 'train', cases['train'], protected)
    baseline = snapshot_command(args.baseline, binaries, 'baseline')
    candidate_queue = list(args.candidate)
    if not candidate_queue and not args.proposer:
        candidate_queue = [json.dumps([lab, '--rule', 'dantzig'])]
    report = {'schema_version': 2, 'config': {key: str(value) if isinstance(value, Path) else value
                                            for key, value in vars(args).items() if not key.startswith('_')},
              'checker_sha256': digest(checker), 'protected_inputs_sha256': dict(protected),
              'corpus_sha256': manifest_digest(manifest),
              'split_sizes': {split: len(items) for split, items in cases.items()},
              'trust': 'Rust checker is independently executed but not formally verified; candidates execute as local user, not in an OS security sandbox.',
              'status': 'running', 'production_modified': False,
              'rounds': []}
    write_report(args.output / 'report.json', report)
    baseline_train = evaluate(baseline, cases['train'], checker, protected, args.output, args)
    report['baseline'] = {'candidate': baseline, 'train': baseline_train}
    if not baseline_train['eligible']:
        report.update(status='rejected', decision='Baseline failed validation; no candidate retained.')
        write_report(args.output / 'report.json', report)
        raise ValueError(f"baseline failed validation: {baseline_train['rejection']}")
    incumbent, incumbent_train = baseline, baseline_train
    for round_index in range(args.rounds):
        try:
            if candidate_queue:
                proposal = {'name': f'candidate-{round_index + 1}', 'command': json_command(candidate_queue.pop(0))}
            elif args.proposer:
                code, proposal, _ = invoke(json_command(args.proposer), cwd=args.output, timeout=args.proposer_timeout,
                                          input_value={'round': round_index + 1, 'remaining': args.rounds - round_index,
                                                       'incumbent': incumbent, 'train': incumbent_train,
                                                       'previous_rounds': report['rounds'],
                                                       'protocol': '<command> solve MODEL.json --json; return command argv or stop=true'})
                assert_unchanged(protected)
                if not isinstance(proposal, dict):
                    raise ValueError('proposer returned a non-object')
                if code != 0 or proposal.get('error') is not None:
                    raise ValueError('proposer rejected: ' + str(proposal.get('error', f'exit {code}')))
                if proposal.get('stop') is True:
                    break
            else:
                break
            candidate = snapshot_command(proposal['command'], binaries, f'candidate-{round_index + 1}')
            candidate['proposal_name'] = str(proposal.get('name', candidate['name']))
            score = evaluate(candidate, cases['train'], checker, protected, args.output, args)
            selected = improved(incumbent_train, score, args.min_speedup)
            report['rounds'].append({'candidate': candidate, 'train': score, 'selected_on_train': selected})
            if selected:
                incumbent, incumbent_train = candidate, score
        except (ValueError, OSError, KeyError) as error:
            report['rounds'].append({'proposal_error': str(error), 'selected_on_train': False})
        write_report(args.output / 'report.json', report)
    # Commit to the entire split before training, but only materialize holdout
    # inputs and reference values once all proposal rounds have finished.
    freeze_split(args.output / 'holdout', cases['holdout'], protected)
    report.update(corpus_manifest=manifest, protected_inputs_sha256=dict(protected))
    baseline_holdout = evaluate(baseline, cases['holdout'], checker, protected, args.output, args)
    report['baseline_holdout'] = baseline_holdout
    if not baseline_holdout['eligible']:
        report.update(status='rejected', decision='Baseline holdout failed validation; no candidate retained.')
        write_report(args.output / 'report.json', report)
        raise ValueError(f"baseline holdout failed validation: {baseline_holdout['rejection']}")
    retained = baseline
    reason = 'No training candidate exceeded the required improvement threshold.'
    if incumbent is not baseline:
        candidate_holdout = evaluate(incumbent, cases['holdout'], checker, protected, args.output, args)
        report['finalist_holdout'] = candidate_holdout
        if (no_regressions(baseline_holdout, candidate_holdout) and
            candidate_holdout['median_total_seconds'] <= baseline_holdout['median_total_seconds'] * (1 + args.max_holdout_slowdown)):
            retained = incumbent
            reason = 'Training improvement retained after a separate holdout evaluation.'
        else:
            reason = 'Training winner failed holdout coverage or latency constraints; baseline retained.'
    report.update({'status': 'completed', 'retained': retained, 'decision': reason,
                   'production_modified': False, 'lean_witnesses': len(args._lean_context['cache']) if args.require_lean else 0,
                   'lean_evidence': [{'bundle_sha256': key, 'bundle': str(args.output / 'lean' / f'{key}.json'),
                                      'theorem': str(args.output / 'lean' / f'{key}.lean'),
                                      'declaration': 'GeneratedCertificate.' + args._lean_context['cache'][key]}
                                     for key in sorted(args._lean_context['cache'])] if args.require_lean else [],
                   'formal_scope': 'Concrete canonical LP/MIP theorems checked in Lean over rational continuous coordinates and integer/binary domains; JSON translation, real-valued extension and Rust implementation unproved.' if args.require_lean else 'Rust certificate checker only; not formally verified.'})
    write_report(args.output / 'report.json', report)
    write_report(args.output / 'champion.json', {'candidate': retained, 'reason': reason, 'checker_sha256': digest(checker),
                                              'production_modified': False, 'report': str(args.output / 'report.json')})
    print(json.dumps({'retained': retained['name'], 'decision': reason, 'report': str(args.output / 'report.json')}, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except Cancelled as error:
        print(f'RSI experiment {error}.', file=sys.stderr)
        raise SystemExit(error.exit_code)
    except KeyboardInterrupt:
        print('RSI experiment cancelled.', file=sys.stderr)
        raise SystemExit(130)
    except (OSError, ValueError) as error:
        print(f'RSI experiment failed: {error}', file=sys.stderr)
        raise SystemExit(1)
