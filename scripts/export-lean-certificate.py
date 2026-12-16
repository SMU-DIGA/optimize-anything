#!/usr/bin/env python3
"""Translate an LP/MIP evidence bundle into a concrete, kernel-checkable Lean theorem.

No solver status or Rust checker result is trusted. The generated theorem must
still be checked with Lean (--check does this). JSON translation is not proved.
"""
import argparse
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import sys

ROOT = Path(__file__).resolve().parents[1]
LIMIT = 8 * 1024 * 1024
NUMERIC = re.compile(r"[+-]?(?:[0-9]+|[0-9]*\.[0-9]+|[0-9]+/[+-]?[0-9]+)\Z")


def rational(value):
    if not isinstance(value, str) or not NUMERIC.fullmatch(value.strip()):
        raise ValueError("Expected an exact integer, decimal or fraction string")
    text = value.strip()
    if '/' in text:
        numerator, denominator = text.split('/')
        return Fraction(int(numerator), int(denominator))
    return Fraction(text)


def vector(value, size):
    if not isinstance(value, list) or len(value) != size:
        raise ValueError(f"Expected vector with {size} entries")
    return [rational(item) for item in value]


def fields(value, allowed, required):
    if not isinstance(value, dict) or not required <= value.keys() or value.keys() - allowed:
        raise ValueError("Missing or unsupported JSON fields")


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate JSON key: {key}")
        result[key] = value
    return result


def translate(bundle):
    fields(bundle, {'schema_version', 'model', 'certificate', 'infeasibility_certificate',
                    'mip_certificate', 'feasible_solution'}, {'schema_version', 'model'})
    if type(bundle['schema_version']) is not int or bundle['schema_version'] not in (1, 2):
        raise ValueError("Only bundle schemas 1 and 2 are supported")
    evidence = [name for name in ('certificate', 'infeasibility_certificate',
                                 'mip_certificate', 'feasible_solution')
                if bundle.get(name) is not None]
    if len(evidence) != 1 or evidence[0] not in ('certificate', 'infeasibility_certificate', 'mip_certificate'):
        raise ValueError("Lean export requires optimality, Farkas or complete MIP evidence")
    if bundle['schema_version'] == 1 and evidence[0] != 'certificate':
        raise ValueError("Schema 1 requires a primal/dual certificate")
    model = bundle['model']
    fields(model, {'name', 'sense', 'variables', 'objective', 'constraints',
                   'objective_unit', 'assumptions'},
                  {'name', 'sense', 'variables', 'objective', 'constraints'})
    if model['sense'] not in ('max', 'min'):
        raise ValueError("Objective direction must be max or min")
    variables = model['variables']
    constraints = model['constraints']
    if not isinstance(variables, list) or not 1 <= len(variables) <= 64:
        raise ValueError("Expected 1–64 variables")
    if not isinstance(constraints, list) or len(constraints) > 128:
        raise ValueError("Expected at most 128 constraints")
    n = len(variables)
    c = vector(model['objective'], n)
    if model['sense'] == 'min':
        c = [-value for value in c]
    a, b = [], []
    for row in constraints:
        fields(row, {'name', 'coefficients', 'relation', 'rhs'},
                    {'name', 'coefficients', 'relation', 'rhs'})
        coefficients, rhs = vector(row['coefficients'], n), rational(row['rhs'])
        if row['relation'] not in ('le', 'ge', 'eq'):
            raise ValueError("Unsupported constraint relation")
        if row['relation'] in ('le', 'eq'):
            a.append(coefficients)
            b.append(rhs)
        if row['relation'] in ('ge', 'eq'):
            a.append([-value for value in coefficients])
            b.append(-rhs)
    explicit_rows = len(b)
    kinds, bounds = [], []
    for index, variable in enumerate(variables):
        fields(variable, {'name', 'lower', 'upper', 'kind', 'unit'}, {'name', 'lower', 'upper'})
        kind = variable.get('kind', 'continuous')
        if kind not in ('continuous', 'integer', 'binary'):
            raise ValueError('Unsupported variable domain')
        lower, upper = rational(variable['lower']), rational(variable['upper'])
        if kind == 'binary' and not (0 <= lower <= 1 and 0 <= upper <= 1):
            raise ValueError('Binary bounds must be within [0,1]')
        kinds.append(kind)
        bounds.append((lower, upper))
        row = [Fraction(0)] * n
        row[index] = Fraction(1)
        a.extend([row, [-value for value in row]])
        b.extend([rational(variable['upper']), -rational(variable['lower'])])
    certificate = bundle[evidence[0]]
    info = {'a': a, 'b': b, 'c': c, 'kinds': kinds, 'bounds': bounds,
            'explicit_rows': explicit_rows, 'evidence': evidence[0],
            'discrete': any(kind != 'continuous' for kind in kinds)}
    if evidence[0] == 'mip_certificate':
        if not info['discrete']:
            raise ValueError('MIP evidence requires at least one discrete coordinate')
        return parse_tree(certificate, info)
    allowed = {'version', 'primal', 'dual'} if evidence[0] == 'certificate' else {'version', 'dual'}
    fields(certificate, allowed, allowed)
    if type(certificate['version']) is not int or certificate['version'] != 1:
        raise ValueError('Only certificate version 1 is supported')
    info['y'] = vector(certificate['dual'], len(b))
    info['x'] = vector(certificate['primal'], n) if evidence[0] == 'certificate' else None
    return info


def parse_tree(certificate, info):
    fields(certificate, {'version', 'incumbent', 'nodes'}, {'version', 'nodes'})
    if type(certificate['version']) is not int or certificate['version'] != 1:
        raise ValueError('Only MIP certificate version 1 is supported')
    nodes = certificate['nodes']
    if not isinstance(nodes, list) or not 1 <= len(nodes) <= 4095:
        raise ValueError('MIP proof requires 1–4095 nodes')
    n, m = len(info['c']), len(info['b'])
    incumbent = certificate.get('incumbent')
    info['x'] = vector(incumbent, n) if incumbent is not None else None
    stack = [(0, info['bounds'], None, None, 0)]
    visited, ordered = set(), []
    while stack:
        index, bounds, parent, change, depth = stack.pop()
        if type(index) is not int or not 0 <= index < len(nodes) or index in visited:
            raise ValueError('MIP tree contains a missing, shared or cyclic node')
        if depth > 1024:
            raise ValueError('MIP tree exceeds depth 1024')
        visited.add(index)
        node = nodes[index]
        if not isinstance(node, dict):
            raise ValueError('Invalid MIP node')
        item = {'index': index, 'parent': parent, 'change': change, 'bounds': bounds, 'kind': node.get('kind')}
        if node.get('kind') == 'split':
            fields(node, {'kind', 'variable', 'floor', 'left', 'right'}, {'kind', 'variable', 'floor', 'left', 'right'})
            coordinate = node['variable']
            if type(coordinate) is not int or not 0 <= coordinate < n or info['kinds'][coordinate] == 'continuous':
                raise ValueError('Split must select a discrete coordinate')
            floor = rational(node['floor'])
            if floor.denominator != 1:
                raise ValueError('Split point must be an exact integer')
            left, right = node['left'], node['right']
            if type(left) is not int or type(right) is not int or left == right:
                raise ValueError('Split children must be distinct node indices')
            k = floor.numerator
            lower, upper = bounds[coordinate]
            left_bounds, right_bounds = list(bounds), list(bounds)
            left_bounds[coordinate] = (lower, min(upper, floor))
            right_bounds[coordinate] = (max(lower, floor + 1), upper)
            upper_row = info['explicit_rows'] + 2 * coordinate
            left_change = (upper_row, coordinate, k, 'upper') if floor < upper else None
            right_change = (upper_row + 1, coordinate, k, 'lower') if floor + 1 > lower else None
            item.update(coordinate=coordinate, floor=k, left=left, right=right)
            stack.append((right, right_bounds, index, right_change, depth + 1))
            stack.append((left, left_bounds, index, left_change, depth + 1))
        elif node.get('kind') == 'bound':
            fields(node, {'kind', 'dual'}, {'kind', 'dual'})
            if incumbent is None:
                raise ValueError('A bound leaf requires an incumbent')
            item['y'] = vector(node['dual'], m)
        elif node.get('kind') == 'infeasible':
            fields(node, {'kind', 'certificate'}, {'kind', 'certificate'})
            evidence = node['certificate']
            fields(evidence, {'version', 'dual'}, {'version', 'dual'})
            if type(evidence['version']) is not int or evidence['version'] != 1:
                raise ValueError('Only Farkas certificate version 1 is supported')
            item['y'] = vector(evidence['dual'], m)
        else:
            raise ValueError('Unsupported MIP node kind')
        ordered.append(item)
    if len(visited) != len(nodes):
        raise ValueError('MIP tree contains unreachable nodes')
    info['nodes'] = ordered
    return info


def scalar(value):
    if value.denominator == 1:
        return f"({value.numerator} : Rat)"
    return f"(({value.numerator} : Rat) / ({value.denominator} : Rat))"


def values(items):
    return '[' + ', '.join(scalar(value) for value in items) + ']'


def lean_string(value):
    """Quote literal Unicode text without interpreting JSON's own backslashes."""
    return '"' + ''.join('\\\\' if ch == '\\' else '\\"' if ch == '"'
                         else f'\\x{ord(ch):02x}' if ord(ch) < 32 else ch for ch in value) + '"'


def input_source(bundle, info, raw_text):
    model = bundle['model']
    variables = '[' + ', '.join(
        '⟨' + lean_string(v['name']) + ', ' + scalar(rational(v['lower'])) + ', ' +
        scalar(rational(v['upper'])) + ', .' + v.get('kind', 'continuous') + '⟩'
        for v in model['variables']) + ']'
    rows = '[' + ', '.join(
        '⟨' + values(vector(row['coefficients'], len(model['variables']))) + ', .' + row['relation'] + ', ' +
        scalar(rational(row['rhs'])) + '⟩' for row in model['constraints']) + ']'
    point = 'none' if info['x'] is None else 'some ' + values(info['x'])
    # A reduction hint only. The kernel checks the entire list against the
    # original string by definitional equality before the parser can use it.
    codepoints = ', '.join(str(ord(c)) for c in raw_text)
    return f'''
def inputJSON : String := {lean_string(raw_text)}
def decoded : JsonModel.InputWitness := {{
  model := {{ variables := {variables},
             objective := {values(vector(model['objective'], len(model['variables'])))},
             rows := {rows}, sense := .{'maximize' if model['sense'] == 'max' else 'minimize'} }},
  point := {point} }}

def inputChars : List Char := ([{codepoints}] : List Nat).map Char.ofNat
theorem chars_eq : inputJSON.toList = inputChars := String.toList_ofList (l := inputChars)

theorem input_decoded : JsonModel.decode inputJSON = some decoded := by
  unfold JsonModel.decode Json.parse Json.parseWithFuel
  rw [JsonModel.byte_size, chars_eq]
  decide +kernel

def rawModel : RawModel := decoded.model.toRaw
def m : Nat := (normalizeRows rawModel).length
def n : Nat := rawModel.n
def A : Nat → Nat → Rat := normalizedA rawModel
def b : Nat → Rat := normalizedB rawModel
def c : Nat → Rat := normalizedC rawModel
'''


def finish_source(text, expected):
    """The audited declaration depends on both raw-input decoding and soundness."""
    text = text.replace(f'theorem {expected} :', 'theorem canonical_claim :')
    if expected == 'checked_optimum':
        conclusion, bridge = 'RawOptimal rawModel x', '(normalize_optimal_iff rawModel x).mpr canonical_claim'
    elif expected == 'checked_integer_optimum':
        conclusion, bridge = 'RawMixedOptimal rawModel x', '(normalize_mixed_optimal_iff rawModel x).mpr canonical_claim'
    elif expected == 'checked_infeasible':
        conclusion, bridge = '(¬ ∃ z, RawFeasible rawModel z)', '(normalize_infeasible_iff rawModel).mpr canonical_claim'
    else:
        conclusion, bridge = '(¬ ∃ z, RawMixedFeasible rawModel z)', '(normalize_mixed_infeasible_iff rawModel).mpr canonical_claim'
    text += f'''
theorem {expected} : JsonModel.decode inputJSON = some decoded ∧ {conclusion} :=
  ⟨input_decoded, {bridge}⟩

#print axioms {expected}
end GeneratedCertificate
'''
    return text, expected


def source(bundle, digest, raw_text):
    info = translate(bundle)
    a, b, c = info['a'], info['b'], info['c']
    text = f'''import OptimizeProofs.JsonModel

-- SHA-256 of the exact input bundle bytes: {digest}
-- The kernel checks decoding of the literal input and the theorem for its
-- original relations, bounds and objective direction. File I/O remains trusted.
set_option maxRecDepth 200000
set_option maxHeartbeats 20000000
set_option linter.unusedSimpArgs false
namespace GeneratedCertificate
open OptimizeProofs
'''
    text += input_source(bundle, info, raw_text)
    if info['discrete']:
        text += 'def kinds : Nat → VariableKind := rawModel.kinds\n'
    if info['x'] is not None:
        text += 'def x : Nat → Rat := fun i => (decoded.point.getD []).getD i 0\n'
    if info['evidence'] == 'mip_certificate':
        return mip_source(info, text)
    text += f"def y : Nat → Rat := fun i => ({values(info['y'])} : List Rat).getD i 0\n"
    if not info['discrete'] and info['x'] is not None:
        expected = 'checked_optimum'
        text += '''
theorem checked_optimum : IsOptimal m n A b c x :=
  optimality_sound m n A b c x y
    (by unfold Feasible m n; decide +kernel)
    (by unfold DualFeasible m n; decide +kernel)
    (by decide +kernel)
'''
    elif not info['discrete']:
        expected = 'checked_infeasible'
        text += '''
theorem checked_infeasible : ¬ ∃ x, Feasible m n A b x :=
  farkas_sound m n A b y
    (by unfold m; decide +kernel)
    (by unfold n; decide +kernel)
    (by decide +kernel)
'''
    elif info['x'] is not None:
        expected = 'checked_integer_optimum'
        text += '''
theorem root_tree : CertifiedTree m n A c kinds b (some (dot n c x)) :=
  .boundLeaf y (by unfold DualFeasible m n; decide +kernel) (by decide +kernel)
theorem checked_integer_optimum : IsMixedOptimal m n A b c kinds x :=
  mip_optimality_sound m n A b c kinds x
    (by unfold Feasible m n; decide +kernel)
    (by unfold MixedDomain n; decide +kernel) root_tree
'''
    else:
        expected = 'checked_integer_infeasible'
        text += '''
theorem root_tree : CertifiedTree m n A c kinds b none :=
  .infeasible y (by unfold m; decide +kernel) (by unfold n; decide +kernel) (by decide +kernel)
theorem checked_integer_infeasible : ¬ ∃ z, Feasible m n A b z ∧ MixedDomain n kinds z :=
  mip_infeasibility_sound m n A b c kinds root_tree
'''
    return finish_source(text, expected)


def mip_source(info, text):
    cutoff = '(some (dot n c x))' if info['x'] is not None else 'none'
    text += '\ndef b_0 : Nat → Rat := b\n'
    identities = set()
    for node in info['nodes']:
        index, parent, change = node['index'], node['parent'], node['change']
        if parent is not None:
            if change is None:
                text += f'def b_{index} : Nat → Rat := b_{parent}\n'
            else:
                row, coordinate, k, side = change
                rhs = f'(({k} : Int) : Rat)' if side == 'upper' else f'-(({k} + 1 : Int) : Rat)'
                text += f'def b_{index} : Nat → Rat := fun i => if i = {row} then {rhs} else b_{parent} i\n'
                identities.add((row, coordinate, side))
        if 'y' in node:
            text += f"def y_{index} : Nat → Rat := fun i => ({values(node['y'])} : List Rat).getD i 0\n"
    for row, coordinate, side in sorted(identities):
        rhs = f'z {coordinate}' if side == 'upper' else f'-(z {coordinate})'
        coefficients = f'basis {coordinate}' if side == 'upper' else f'(fun j => -(basis {coordinate} j))'
        final = f'dot_basis n {coordinate} z (by decide +kernel)' if side == 'upper' else f'by rw [dot_neg_coefficients, dot_basis n {coordinate} z (by decide +kernel)]'
        text += f'''
theorem row_{row} (z : Nat → Rat) : dot n (A {row}) z = {rhs} := by
  have h : ∀ j : Fin n, A {row} j.val = ({coefficients}) j.val := by unfold n; decide +kernel
  calc
    dot n (A {row}) z = dot n ({coefficients}) z := by
      apply qsum_congr
      intro j hj
      rw [h ⟨j, hj⟩]
    _ = {rhs} := {final}
'''
    by_index = {node['index']: node for node in info['nodes']}
    def inclusion(index):
        node = by_index[index]
        change = node['change']
        if change is None:
            return '(by intro z hz _; exact hz)'
        row, _, k, side = change
        rhs = f'(({k} : Int) : Rat)' if side == 'upper' else f'-(({k} + 1 : Int) : Rat)'
        proof = 'hbranch' if side == 'upper' else 'Rat.neg_le_neg hbranch'
        return f'''(by
      intro z hz hbranch
      apply feasible_replace_row m n A b_{node['parent']} ⟨{row}, by decide⟩ ({rhs}) z hz
      simpa only [row_{row}] using ({proof}))'''
    for node in reversed(info['nodes']):
        index = node['index']
        text += f'\ntheorem tree_{index} : CertifiedTree m n A c kinds b_{index} {cutoff} :=\n'
        if node['kind'] == 'bound':
            text += f'  .boundLeaf y_{index} (by unfold DualFeasible m n; decide +kernel) (by decide +kernel)\n'
        elif node['kind'] == 'infeasible':
            text += f'  .infeasible y_{index} (by unfold m; decide +kernel) (by unfold n; decide +kernel) (by decide +kernel)\n'
        else:
            left, right = node['left'], node['right']
            text += f'''  .split ⟨{node['coordinate']}, by decide⟩ ({node['floor']} : Int) b_{left} b_{right}
    (by decide +kernel)
    {inclusion(left)}
    {inclusion(right)}
    tree_{left} tree_{right}
'''
    if info['x'] is not None:
        expected = 'checked_integer_optimum'
        text += '''
theorem checked_integer_optimum : IsMixedOptimal m n A b c kinds x :=
  mip_optimality_sound m n A b c kinds x
    (by unfold Feasible m n; decide +kernel)
    (by unfold MixedDomain n; decide +kernel) tree_0
'''
    else:
        expected = 'checked_integer_infeasible'
        text += '''
theorem checked_integer_infeasible : ¬ ∃ z, Feasible m n A b z ∧ MixedDomain n kinds z :=
  mip_infeasibility_sound m n A b c kinds tree_0
'''
    return finish_source(text, expected)


def fingerprint(paths):
    return {str(path): hashlib.sha256(path.read_bytes()).hexdigest() for path in paths}


def check_theorem(output, expected):
    """Accept only the exact generated theorem and standard Lean logical axioms."""
    audits = re.findall(r"'GeneratedCertificate\.([^']+)' depends on axioms: \[([^\]]*)\]", output)
    if len(audits) != 1 or audits[0][0] != expected:
        raise ValueError('Missing or unexpected concrete theorem axiom audit')
    axioms = set(filter(None, map(str.strip, audits[0][1].split(','))))
    if axioms - {'propext', 'Classical.choice', 'Quot.sound'}:
        raise ValueError('Concrete theorem depends on unapproved axioms')


def kernel_check(witness, expected):
    # Do not trust workspace .olean caches: another candidate could replace a
    # compiled definition without touching its hashed .lean source. Build this
    # small dependency-free theory from source in a fresh private directory.
    source_files = [ROOT / 'proofs/lean-toolchain', ROOT / 'proofs/lakefile.toml',
                    ROOT / 'proofs/lake-manifest.json', ROOT / 'proofs/OptimizeProofs.lean',
                    ROOT / 'proofs/Audit.lean', ROOT / 'scripts/check-proofs.sh',
                    *sorted((ROOT / 'proofs/OptimizeProofs').rglob('*.lean'))]
    original = fingerprint([*source_files, witness])
    with tempfile.TemporaryDirectory(prefix='oa-lean-kernel-') as temporary:
        isolated = Path(temporary)
        for source_file in source_files:
            target = isolated / source_file.relative_to(ROOT)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source_file, target)
            if hashlib.sha256(target.read_bytes()).hexdigest() != original[str(source_file)]:
                raise ValueError('Proof source changed while copying')
        audited = subprocess.run(['bash', str(isolated / 'scripts/check-proofs.sh')],
                                 cwd=isolated, check=True, text=True, capture_output=True, timeout=120)
        print(audited.stdout, end='')
        if fingerprint([*source_files, witness]) != original:
            raise ValueError('Proof input changed during the generic audit')
        artifact_files = sorted(path for path in (isolated / 'proofs/.lake/build').rglob('*') if path.is_file())
        artifacts = fingerprint(artifact_files)
        result = subprocess.run(['lake', 'env', 'lean', str(witness)], cwd=isolated / 'proofs',
                                check=True, text=True, capture_output=True, timeout=120)
        print(result.stdout, end='')
        check_theorem(result.stdout, expected)
        if fingerprint(artifact_files) != artifacts or fingerprint([*source_files, witness]) != original:
            raise ValueError('Proof input or compiled theory changed during kernel checking')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('bundle', type=Path)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--check', action='store_true', help='build theory and ask Lean to check the generated theorem')
    args = parser.parse_args()
    with args.bundle.open('rb') as stream:
        data = stream.read(LIMIT + 1)
    if len(data) > LIMIT:
        raise ValueError('Evidence bundle exceeds 8 MiB')
    bundle = json.loads(data, object_pairs_hook=unique_object)
    generated, expected = source(bundle, hashlib.sha256(data).hexdigest(), data.decode('utf-8'))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(generated, encoding='utf-8')
    print(f'Generated canonical theorem: {args.output}')
    if args.check:
        kernel_check(args.output.resolve(), expected)
        print('Lean accepted the concrete canonical theorem.')
    else:
        print('Not yet checked. Use --check or run lake env lean on this file in proofs/.')


if __name__ == '__main__':
    try:
        main()
    except (ValueError, OSError, ZeroDivisionError, subprocess.SubprocessError) as error:
        print(f'Lean certificate export failed: {error}', file=sys.stderr)
        sys.exit(1)
