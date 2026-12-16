#!/usr/bin/env python3
"""Ask Lean's kernel to check real solver certificates and reject tampering."""
import copy
import json
import os
import shutil
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
BINARY = Path(os.environ.get('OA_BIN', str(ROOT / 'target/debug/optimize-anything'))).resolve()
EXPORTER = ROOT / 'scripts/export-lean-certificate.py'


def run(args, *, success=True, cwd=ROOT):
    result = subprocess.run(args, cwd=cwd, text=True, capture_output=True, timeout=120)
    if (result.returncode == 0) != success:
        raise AssertionError(f'Unexpected status {result.returncode}: {args}\n{result.stdout}\n{result.stderr}')
    return result


def check(bundle, directory, label, *, accepted=True):
    path = directory / f'{label}.json'
    output = directory / f'{label}.lean'
    path.write_text(json.dumps(bundle), encoding='utf-8')
    result = run([sys.executable, str(EXPORTER), str(path), '--output', str(output), '--check'], success=accepted)
    if accepted:
        assert 'Lean accepted the concrete canonical theorem.' in result.stdout
        assert 'sorryAx' not in result.stdout
    return result


def solve(model, directory, label):
    path = directory / f'model-{label}.json'
    path.write_text(json.dumps(model), encoding='utf-8')
    result = run([str(BINARY), 'solve', str(path), '--json'])
    bundle = json.loads(result.stdout)['bundle']
    assert bundle is not None
    return bundle


def rejects_forged_cache(bundle, directory):
    checkout = directory / 'forged-cache-checkout'
    shutil.copytree(ROOT / 'proofs', checkout / 'proofs', ignore=shutil.ignore_patterns('.lake', 'Generated'))
    (checkout / 'scripts').mkdir()
    for name in ('check-proofs.sh', 'export-lean-certificate.py'):
        shutil.copy2(ROOT / 'scripts' / name, checkout / 'scripts' / name)
    proof_dir = checkout / 'proofs'
    run(['lake', 'build'], cwd=proof_dir)
    source_file = proof_dir / 'OptimizeProofs/Certificate.lean'
    original_source = source_file.read_text()
    source_file.write_text("""import Std
namespace OptimizeProofs
def dot (_ : Nat) (_ _ : Nat → Rat) : Rat := 0
def Feasible (m n : Nat) (_ : Nat → Nat → Rat) (_ _ : Nat → Rat) : Prop := m = m ∧ n = n
def DualFeasible (m n : Nat) (_ : Nat → Nat → Rat) (_ _ : Nat → Rat) : Prop := m = m ∧ n = n
def IsOptimal (_ _ : Nat) (_ : Nat → Nat → Rat) (_ _ _ : Nat → Rat) : Prop := False
axiom forged : False
theorem optimality_sound (m n : Nat) (A : Nat → Nat → Rat) (b c x y : Nat → Rat)
    (_ : Feasible m n A b x) (_ : DualFeasible m n A c y)
    (_ : dot n c x = dot m y b) : IsOptimal m n A b c x := forged
end OptimizeProofs
""")
    run(['lake', 'env', 'lean', '-o', '.lake/build/lib/lean/OptimizeProofs/Certificate.olean',
         'OptimizeProofs/Certificate.lean'], cwd=proof_dir)
    source_file.write_text(original_source)
    altered = copy.deepcopy(bundle)
    altered['certificate']['primal'][0] = '999'
    path, witness = directory / 'cache-forgery.json', directory / 'CacheForgery.lean'
    path.write_text(json.dumps(altered))
    exporter = checkout / 'scripts/export-lean-certificate.py'
    command = [sys.executable, str(exporter), str(path), '--output', str(witness)]
    run(command)
    # Demonstrate that the forged cache accepts an impossible claim if reused.
    forged = run(['lake', 'env', 'lean', str(witness)], cwd=proof_dir)
    assert 'forged' in forged.stdout, f'Forged cache was not actually loaded: {forged.stdout}'
    # The production exporter rebuilds from authentic sources in isolation.
    hardened = run([*command, '--check'], success=False)
    assert 'Lean accepted the concrete canonical theorem.' not in hardened.stdout, hardened.stdout


def main():
    run([str(ROOT / 'scripts/check-proofs.sh')])
    with tempfile.TemporaryDirectory(prefix='oa-lean-') as temporary:
        directory = Path(temporary)
        production = json.loads((ROOT / 'examples/production.json').read_text())
        bundle = solve(production, directory, 'production')
        check(bundle, directory, 'production')
        print('PASS: actual production optimum checked by Lean')
        # A different string can describe the identical model. Changing only
        # whitespace must still invalidate the proposed character projection.
        original = (directory / 'production.lean').read_text().splitlines()
        projection = next(line for line in original if line.startswith('theorem chars_eq '))
        changed = directory / 'mismatched-input.lean'
        changed.write_text('import OptimizeProofs.JsonModel\n'
                           'def inputJSON : String := " {}"\n'
                           'def inputChars : List Char := ([123, 125] : List Nat).map Char.ofNat\n'
                           + projection + '\n')
        result = run(['lake', 'env', 'lean', str(changed)], cwd=ROOT / 'proofs', success=False)
        assert 'inputChars' in result.stdout and 'inputJSON' in result.stdout, result.stdout
        print('PASS: kernel rejected character list for a different raw string')
        altered = copy.deepcopy(bundle)
        altered['certificate']['primal'][0] = '999'
        check(altered, directory, 'bad-primal', accepted=False)
        altered = copy.deepcopy(bundle)
        altered['certificate']['dual'][0] = '-1'
        check(altered, directory, 'bad-dual', accepted=False)
        print('PASS: tampered primal and dual rejected by Lean')

        impossible = copy.deepcopy(production)
        impossible['constraints'][0]['rhs'] = '-1'
        infeasible = solve(impossible, directory, 'infeasible')
        check(infeasible, directory, 'infeasible')
        altered = copy.deepcopy(infeasible)
        altered['infeasibility_certificate']['dual'] = ['0'] * len(altered['infeasibility_certificate']['dual'])
        check(altered, directory, 'bad-farkas', accepted=False)
        print('PASS: actual Farkas infeasibility accepted; false contradiction rejected')

        fractional = {
            'name': 'fractional negative minimization', 'sense': 'min',
            'variables': [{'name': 'x', 'lower': '-2', 'upper': '2'}],
            'objective': ['3/2'],
            'constraints': [{'name': 'equality', 'coefficients': ['3'], 'relation': 'eq', 'rhs': '-1'}],
        }
        check(solve(fractional, directory, 'fractional'), directory, 'fractional')
        print('PASS: rational values, negative bounds, equality and minimization')

        discrete = copy.deepcopy(bundle)
        discrete['model']['variables'][0]['kind'] = 'integer'
        result = check(discrete, directory, 'integral-lp')
        assert 'checked_integer_optimum' in result.stdout
        print('PASS: integral LP optimum also certifies its discrete domain')
        rejects_forged_cache(bundle, directory)
        print('PASS: forged compiled proof cache cannot turn a false certificate into acceptance')


if __name__ == '__main__':
    try:
        main()
    except (AssertionError, OSError, subprocess.SubprocessError) as error:
        print(f'FAIL: {error}', file=sys.stderr)
        sys.exit(1)
