#!/usr/bin/env python3
"""Reduce complete JSON parses in the Lean kernel, including rejection cases.

The expected AST comes from an independent strict Python JSON oracle. This is
regression evidence, not a general theorem about JSON's external specification.
No native evaluator or existing compiled project cache is used as proof evidence.
"""
import json
from pathlib import Path
import random
import re
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]


class Number(str):
    """Keep the original numeric token instead of converting through float."""


def pairs(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError("duplicate key")
        result[key] = value
    return result


def reject_constant(value):
    raise ValueError(value)


def oracle(text):
    value = json.loads(text, parse_int=Number, parse_float=Number,
                       parse_constant=reject_constant, object_pairs_hook=pairs)

    def scalar_strings(item):
        if isinstance(item, str):
            if any(0xD800 <= ord(c) <= 0xDFFF for c in item):
                raise ValueError("isolated surrogate")
        elif isinstance(item, list):
            for entry in item:
                scalar_strings(entry)
        elif isinstance(item, dict):
            for key, entry in item.items():
                scalar_strings(key)
                scalar_strings(entry)
    scalar_strings(value)
    return value


def lean_string(text):
    # Character constructors avoid any trust in a Lean string-literal escaper.
    return '(String.ofList [' + ', '.join(f'Char.ofNat {ord(c)}' for c in text) + '])'


def lean_value(value):
    if value is None:
        return 'Value.null'
    if isinstance(value, bool):
        return f'(Value.bool {str(value).lower()})'
    if isinstance(value, Number):
        return f'(Value.num {lean_string(value)})'
    if isinstance(value, str):
        return f'(Value.str {lean_string(value)})'
    if isinstance(value, list):
        return '(Value.arr [' + ', '.join(map(lean_value, value)) + '])'
    if isinstance(value, dict):
        fields = [f'({lean_string(k)}, {lean_value(v)})' for k, v in value.items()]
        return '(Value.obj [' + ', '.join(fields) + '])'
    raise TypeError(type(value))


def cases():
    valid = [
        'null', 'true', 'false', '0', '-0', '123456789012345678901234567890',
        '-12.375', '0.0', '1e9', '-0.01E+23', '1E-0002', '1e9999999999',
        '[]', '{}', '[null,true,false,0,"a"]', '{"a":1,"b":[{},[]]}',
        ' \t\r\n { "a" : "x" , "b" : [ 1 , 2 ] } \r\n',
        '""', '"/"', r'"\"\\\/\b\f\n\r\t"',
        r'"\u0000\u001f\u0020\u007f\u00FF\uFFFF"',
        r'"\uD800\uDC00\ud83d\ude00\uDBFF\uDFFF"',
        '"中文 😀 𝄞"', r'{"\u0061":"\u0062"}',
        '["line\u2028separator","paragraph\u2029separator"]',
    ]
    invalid = [
        '', ' ', 'nil', 'True', 'False', 'NULL', 'NaN', 'Infinity', '-Infinity',
        '00', '01', '-01', '+1', '--1', '.1', '1.', '1.e2', '1e', '1e+', '1e-',
        '1e++2', '0x1', '1_000', '1/2', 'true false', 'nullx', '1 2',
        '[', ']', '[1,]', '[,1]', '[1 2]', '[[0]', '{', '}', '{"a"}',
        '{"a":}', '{"a":1,}', '{a:1}', '{"a":1 "b":2}',
        '{"a":0,"a":1}', r'{"a":0,"\u0061":1}',
        r'{"\ud83d\ude00":0,"😀":1}',
        '"', '"a', '"a"x', '"a\nb"', '"a\tb"', '"a\x00b"',
        r'"\x20"', r'"\v"', r'"\u"', r'"\u000"', r'"\u000g"',
        r'"\ud800"', r'"\udc00"', r'"\ud800\u0041"', r'"\ud800x"',
        r'"\ud800\ud800"', r'"\udfff\ud800"', '\ufeff{}', '\vnull', '\fnull',
    ]
    rng = random.Random(20261212)

    def tree(depth):
        options = [None, True, False, rng.randint(-100000, 100000),
                   ''.join(rng.choices('abcé中😀"\\\n\t', k=rng.randrange(7)))]
        if depth:
            options.extend([
                [tree(depth - 1) for _ in range(rng.randrange(4))],
                {str(i): tree(depth - 1) for i in range(rng.randrange(4))},
            ])
        return rng.choice(options)

    for index in range(48):
        valid.append(json.dumps(tree(3), ensure_ascii=index % 2 == 0,
                                separators=(',', ':')))
    return valid, invalid


def run(args, directory, *, accepted=True):
    result = subprocess.run(args, cwd=directory, text=True, capture_output=True, timeout=180)
    if (result.returncode == 0) != accepted:
        raise AssertionError(f'Unexpected status {result.returncode}: {args}\n{result.stdout}\n{result.stderr}')
    return result


def main():
    valid, invalid = cases()
    source = ['import OptimizeProofs.JsonModel', 'open OptimizeProofs.Json',
              'set_option maxRecDepth 100000', 'set_option maxHeartbeats 20000000']
    # Use the proved byte count and character projection for the exact same input.
    # Avoid expanding a full UTF-8 array inside each of the parser reductions.
    proof = ('by\n  unfold parse parseWithFuel\n  '
             'rw [OptimizeProofs.JsonModel.byte_size, String.toList_ofList] <;> rfl')
    for index, text in enumerate(valid):
        expected = lean_value(oracle(text))
        source.append(f'theorem accepted_{index} : parse {lean_string(text)} = some {expected} := {proof}')
    for index, text in enumerate(invalid):
        try:
            oracle(text)
        except (ValueError, json.JSONDecodeError):
            pass
        else:
            raise AssertionError(f'Invalid fixture accepted by strict oracle: {text!r}')
        source.append(f'theorem rejected_{index} : parse {lean_string(text)} = none := {proof}')
    source.extend([
        'theorem no_fuel : parseWithFuel 0 "null" = none := by rfl',
        'theorem exhausted : parseWithFuel 2 "[[0]]" = none := by rfl',
    ])
    expected_names = {line.split()[1] for line in source if line.startswith('theorem ')}
    source.extend(f'#print axioms {name}' for name in sorted(expected_names))
    with tempfile.TemporaryDirectory(prefix='oa-json-kernel-') as temporary:
        directory = Path(temporary)
        (directory / 'OptimizeProofs').mkdir()
        for name in ('lean-toolchain', 'lakefile.toml'):
            shutil.copy2(ROOT / 'proofs' / name, directory / name)
        for name in ('Json', 'JsonModel', 'Normalization', 'Mip', 'Certificate'):
            shutil.copy2(ROOT / f'proofs/OptimizeProofs/{name}.lean', directory / 'OptimizeProofs')
        (directory / 'OptimizeProofs.lean').write_text('import OptimizeProofs.JsonModel\n')
        (directory / 'Cases.lean').write_text('\n'.join(source) + '\n', encoding='utf-8')
        run(['lake', 'build'], directory)
        checked = run(['lake', 'env', 'lean', '-j1', 'Cases.lean'], directory)
        # Even the direct reduction of parseWithFuel uses Std's logical axioms.
        # Require the same whitelist as the main audit for every generated case.
        seen = set(re.findall(r"'(\w+)' does not depend on any axioms", checked.stdout))
        for name, deps in re.findall(r"'(\w+)' depends on axioms: \[([^\]]*)\]", checked.stdout):
            assert set(map(str.strip, deps.split(','))) <= {'propext', 'Classical.choice', 'Quot.sound'}
            seen.add(name)
        assert seen == expected_names, expected_names ^ seen
        # A translated AST with a changed objective must not follow from the
        # exact source text, even if the changed AST would be valid JSON itself.
        raw = '{"objective":["1"]}'
        changed = {'objective': ['2']}
        (directory / 'Tampered.lean').write_text(
            'import OptimizeProofs.JsonModel\nopen OptimizeProofs.Json\n'
            f'example : parse {lean_string(raw)} = some {lean_value(changed)} := {proof}\n'
        )
        run(['lake', 'env', 'lean', 'Tampered.lean'], directory, accepted=False)
    print(f'PASS: {len(valid)} exact JSON ASTs, {len(invalid)} rejections, fuel bounds, and AST tampering checked by Lean kernel')


if __name__ == '__main__':
    main()
