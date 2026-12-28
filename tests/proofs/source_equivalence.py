#!/usr/bin/env python3
"""Exercise the source -> Lean boundary, including a previous CLI overflow counterexample."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))
CHECK = runpy.run_path(str(ROOT / 'scripts/check-equivalence.py'))
BIN = Path(os.environ.get('OA_BIN', ROOT / 'target/debug/optimize-anything')).resolve()


def width_case(tmp, upper):
    limit = str(2**127 - 1)
    value = str(upper)
    bundle = {
        'schema_version': 1,
        'model': {'name': 'exact width', 'sense': 'max',
                  'variables': [{'name': 'x', 'kind': 'continuous',
                                 'lower': '0', 'upper': value}],
                  'constraints': [], 'objective': [limit]},
        'certificate': {'version': 1, 'primal': [value], 'dual': [limit, '0']},
    }
    path = tmp / f'cap{upper}.json'
    path.write_text(json.dumps(bundle))
    result = subprocess.run([BIN, 'verify', path, '--json'], capture_output=True, text=True)
    report = json.loads(result.stdout)
    assert report['kernel_formally_verified'] is False
    assert result.returncode == 0 and report['accepted'], report
    assert report['claim'] == 'exact_optimal', report
    assert report['objective'] == report['global_bound'] == str(upper * int(limit)), report
    assert report['absolute_gap'] == '0', report
    assert all(c['passed'] for c in report['checks']), report
    # Even the objective of the suboptimal witness overflows when upper=3.
    bundle['certificate']['primal'] = [str(upper - 1)]
    bad = tmp / f'suboptimal{upper}.json'
    bad.write_text(json.dumps(bundle))
    result = subprocess.run([BIN, 'verify', bad, '--json'], capture_output=True, text=True)
    report = json.loads(result.stdout)
    assert result.returncode and not report['accepted'] and report['objective'] is None, report
    assert report['checks'][-1]['name'] == 'objective_equality', report
    assert not report['checks'][-1]['passed'], report
    proof = tmp / f'Cap{upper}.lean'
    subprocess.run([sys.executable, '-S', ROOT / 'scripts/export-lean-certificate.py',
                    path, '--output', proof], check=True, stdout=subprocess.PIPE)
    out = subprocess.check_output(['lake', 'env', 'lean', proof],
                                  cwd=ROOT / 'proofs', text=True)
    assert 'GeneratedCertificate.checked_optimum' in out, out


@contextmanager
def replace(path, before, after):
    source = path.read_text()
    assert source.count(before) == 1, before
    path.write_text(source.replace(before, after))
    try:
        yield
    finally:
        path.write_text(source)


def check_theorem(translation, language, valid):
    # Compile the actual bridge against the new extraction in memory. Never
    # import the stored module containing the definitions under test.
    bridge = (ROOT / f'proofs/OptimizeProofs/{language}Equivalence.lean').read_text()
    imports, body = bridge.split('\n\n', 1)
    imports = imports.replace(f'import OptimizeProofs.From{language}', '').strip()
    # Stop after the affected lemma. A failing arithmetic definition would
    # otherwise trigger cascading errors throughout every downstream proof.
    next_lemma = 'sub_eq' if language == 'Rust' else 'cols_eq'
    body = body.split(f'theorem {next_lemma} ', 1)[0] + f'end OptimizeProofs.{language}Equivalence\n'
    src = '\n'.join([imports, translation, body])
    result = subprocess.run(['lake', 'env', 'lean', '--stdin'], input=src,
                            cwd=ROOT / 'proofs', capture_output=True, text=True)
    out = result.stdout + result.stderr
    if valid:
        assert not result.returncode, out
    else:
        assert result.returncode and 'error' in out and 'rfl' in out, out
        assert 'unknown identifier' not in out and 'unexpected token' not in out, out


def mutations(tmp):
    for name in CHECK['SOURCES']:
        dest = tmp / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, dest)
    pristine = CHECK['generate'](tmp)
    for name, source in pristine.items():
        assert source == (ROOT / name).read_text(), name
    for lang in ['Rust', 'Python']:
        check_theorem(pristine[f'proofs/OptimizeProofs/From{lang}.lean'], lang, True)

    verify = tmp / 'tools/rsi/milp/verify.py'
    with replace(verify, 'lo if y > 0 else hi', 'lo if y < 0 else hi'):
        check_theorem(CHECK['extract'](tmp), 'Python', False)
    with replace(tmp / 'crates/solver-core/src/rational.rs',
                 'left.checked_add(right)', 'left.checked_mul(right)'):
        check_theorem(CHECK['rust_source'](tmp / 'crates/solver-core/src'), 'Rust', False)

    for old, new in [('reduced[j] -=', 'reduced[j] +='),
                     ('value.denominator == 1', 'value.denominator == (1 - 2 + 1)')]:
        with replace(verify, old, new):
            try:
                CHECK['extract'](tmp)
            except ValueError:
                continue
            raise AssertionError(f'Unsupported Python edit went undetected: {new}')

    for path, old, new, error in [
        ('lib.rs', 'primal_objective == dual_objective',
         'primal_objective != dual_objective', 'unsupported check'),
        ('exact.rs', 'lift(a) * lift(b)', 'lift(a) + lift(b)', 'unsupported control flow'),
        ('exact.rs', 'self.wide() + other.wide()', 'self.wide() - other.wide()', 'unsupported control flow'),
        ('mip.rs', '!bound.compare(incumbent).is_gt()', 'bound.compare(incumbent).is_gt()', 'unsupported check'),
    ]:
        with replace(tmp / 'crates/solver-checker/src' / path, old, new):
            result = subprocess.run([ROOT / 'target/lift/debug/oa-lift',
                                     tmp / 'crates/solver-core/src'], capture_output=True, text=True)
            assert result.returncode and error in result.stderr, result.stderr

    # The tree search: a changed loop either cannot be read or breaks the proof of its bound.
    branch = tmp / 'solver-tracks/src/mip/branch.rs'
    for old, new in [('at < low || high <= at', 'at < low'), ('stack.push(node);', ''),
                     ('while let Some(mut node) = stack.pop()', 'while let Some(mut node) = stack.first()')]:
        with replace(branch, old, new):
            try:
                changed = CHECK['rust_source'](branch)
            except subprocess.CalledProcessError:
                continue
            assert changed != pristine['proofs/OptimizeProofs/FromTracks.lean'], old

    # Imports fall outside the language subset. The complete-file digest still changes.
    with replace(verify, 'import ceil, gcd', 'import floor as ceil, gcd'):
        assert CHECK['extract'](tmp) == pristine['proofs/OptimizeProofs/FromPython.lean']
        assert CHECK['snapshot'](tmp) != json.loads(pristine['proofs/sources.json'])


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as path:
        tmp = Path(path)
        width_case(tmp, 1)
        width_case(tmp, 2)
        width_case(tmp, 3)
        print('PASS: Lean and CLI agree at caps 1, 2 and 3, including exact wide objectives and gap rejection.')
        mutations(tmp)
        print('PASS: two changed translations fail Lean, six edits fail extraction, three changed tree searches are noticed, changed import fails digest')
