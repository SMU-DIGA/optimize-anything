#!/usr/bin/env python3
"""Exercise the source -> Lean boundary, including a real CLI counterexample."""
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
    if upper == 1:
        assert result.returncode == 0 and report['accepted'], report
        assert report['claim'] == 'exact_optimal', report
    else:
        assert result.returncode == 1 and not report['accepted'], report
        assert report['claim'] == 'unverified' and 'i128' in report['message'], report
        assert all(c['passed'] for c in report['checks']), report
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
        check_theorem(CHECK['rust_source'](tmp), 'Rust', False)

    for old, new in [('reduced[j] -=', 'reduced[j] +='),
                     ('value.denominator == 1', 'value.denominator == (1 - 2 + 1)')]:
        with replace(verify, old, new):
            try:
                CHECK['extract'](tmp)
            except ValueError:
                continue
            raise AssertionError(f'Unsupported Python edit went undetected: {new}')

    with replace(tmp / 'crates/solver-checker/src/lib.rs',
                 'primal_objective == dual_objective', 'primal_objective != dual_objective'):
        result = subprocess.run([ROOT / 'target/lift/debug/oa-lift',
                                 tmp / 'crates/solver-core/src'], capture_output=True, text=True)
        assert result.returncode and 'unsupported check' in result.stderr, result.stderr

    # Imports fall outside the language subset. The complete-file digest still changes.
    with replace(verify, 'import ceil, gcd', 'import floor as ceil, gcd'):
        assert CHECK['extract'](tmp) == pristine['proofs/OptimizeProofs/FromPython.lean']
        assert CHECK['snapshot'](tmp) != json.loads(pristine['proofs/sources.json'])


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as path:
        tmp = Path(path)
        width_case(tmp, 1)
        width_case(tmp, 2)
        print('PASS: Lean proves both optima. The CLI accepts cap=1, rejects overflow at cap=2.')
        mutations(tmp)
        print('PASS: two changed translations fail Lean, three edits fail extraction, changed import fails digest')
