#!/usr/bin/env python3
"""Fixed Netlib compatibility screen. Read the original MPS independently with HiGHS."""
import argparse
import csv
from fractions import Fraction
from pathlib import Path
import sys
import json
import tempfile

from expanded_audit import prove, require
from expanded_bench import digest, encode, run

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'rsi'))
from public_benchmarks import load_mps, read_source, source

# From https://netlib.org/lp/data/readme. The row counts below exclude the cost row.
# Keep the original summary even when an independent solve disagrees (SCAGR7).
# name, columns, constraints, summary minimum, half unit of last digit, gzip SHA-256
MODELS = (
    ('adlittle', 97, 56, '225494.96316', '0.000005', '9c9e7581b9157b13ba6985783f4ece702b478b53b813205d14c807aa6e5233c3'),
    ('blend', 83, 74, '-30.812149846', '0.0000000005', '57e8b96633bcb03d7b98ca65880855ecabd3a515dfac6110aaaddd3a1876d244'),
    ('sc105', 103, 105, '-52.202061212', '0.0000000005', 'b2320addf4775365c33e110567df671b25f7a452e68ecc008d83e5dd759bc8d0'),
    ('sc205', 203, 205, '-52.202061212', '0.0000000005', 'a41b5ca6df66e99504d53768bc6bc09301794c53c58f1da13b52eeb205f9e57a'),
    ('scagr7', 140, 129, '-2331389.2548', '0.00005', '1d80cf3cb7ff6da78f68b5f335baa7117bd8a3e933132a55b53b6ebda467fa01'),
    ('share2b', 79, 96, '-415.73224074', '0.000000005', '573557d02b54af88d86266ba505df2859264f84362f430c09c09891a823d49a1'),
    ('stocfor1', 111, 117, '-41131.976219', '0.0000005', '9a2c578541c2bc4030455f6954b75a8ae9b0a2debb4720290afd30f65ea986e2'),
)
FIELDS = ('name n m summary tolerance source source_sha256 highs_version highs_optimum highs_matches_summary '
          'import_status input_sha256 baseline candidate objective proof_sha256').split()


def independent(raw, target, n, m):
    import highspy
    target.write_bytes(raw)
    h = highspy.Highs()
    h.setOptionValue('output_flag', False)
    h.setOptionValue('threads', 1)
    require(h.readModel(str(target)) == highspy.HighsStatus.kOk, 'HiGHS cannot read MPS')
    require((h.getNumCol(), h.getNumRow()) == (n, m), 'unexpected input dimensions')
    h.run()
    require(h.getModelStatus() == highspy.HighsModelStatus.kOptimal, 'missing numerical reference')
    require(h.getInfo().max_primal_infeasibility <= 1e-6, 'excessive numerical residual')
    return h.version(), h.getObjectiveValue()


def screen(args, work):
    for key, n, m, minimum, tolerance, sha in MODELS:
        name = 'netlib-' + key
        raw = read_source(args.cache, name, sha, args.fetch)
        version, value = independent(raw, work / 'raw.mps', n, m)
        row = dict(name=key, n=n, m=m, summary=minimum, tolerance=tolerance,
                   source=source(name), source_sha256=sha, highs_version=version, highs_optimum=value,
                   highs_matches_summary=abs(Fraction(str(value)) - Fraction(minimum)) <= Fraction(tolerance))
        try:
            model = load_mps(raw, name, expanded_lp=True)
        except ValueError as exc:
            yield dict(row, import_status=str(exc), baseline='not_run', candidate='not_run')
            continue
        require((len(model['variables']), len(model['constraints'])) == (n, m), 'import dimension mismatch')
        data = encode(model)
        row.update(import_status='ok', input_sha256=digest(data))
        for side in ('baseline', 'candidate'):
            result = dict(n=n, m=m, input_sha256=row['input_sha256'], expected=None)
            run(result, data, work / 'input.json', getattr(args, side), args.checker, work, 2)
            row[side] = result.get('reason') or result['outcome']
            if result['outcome'] == 'exact':
                original = (work / result['bundle_path']).read_bytes()
                bundle = json.loads(original)
                answer = prove(bundle)
                require(answer == result['objective'], 'different exact objectives')
                require(abs(Fraction(answer) - Fraction(minimum)) <= Fraction(tolerance), 'summary mismatch')
                require(abs(float(Fraction(answer)) - value) <= 1e-6, 'HiGHS mismatch')
                (args.output.parent / f'{key}-{side}.json').write_bytes(original)
                row.update(objective=answer, proof_sha256=result['bundle_sha256'])
        yield row


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ('baseline', 'candidate', 'checker', 'cache', 'output'):
        parser.add_argument('--' + key, type=Path, required=True)
    parser.add_argument('--fetch', action='store_true', help='fetch missing pinned sources')
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp, args.output.open('x', newline='') as out:
        work = Path(tmp)
        (work / 'bundles').mkdir()
        writer = csv.DictWriter(out, fieldnames=FIELDS, lineterminator='\n')
        writer.writeheader()
        for row in screen(args, work):
            writer.writerow(row)
            print(row['name'], row['import_status'], row['baseline'], row['candidate'], row.get('objective', ''))
