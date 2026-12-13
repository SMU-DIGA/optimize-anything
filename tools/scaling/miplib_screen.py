#!/usr/bin/env python3
"""Replay the four dimension-eligible MIPLIB 2017 benchmark cases offline.

Supply original <name>.mps.gz files in --cache. Each imported model gets one
default product solve and each certificate one independent checker invocation,
with a separate ten-second wall limit on each process. This is a compatibility
and quality check, with no timing score or commercial solver invocations.
"""
import argparse
from collections import Counter
import csv
from fractions import Fraction
import gzip
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'rsi'))
import benchmark_mps

# https://miplib.zib.de/tag_benchmark.html
# Name, columns, rows, binaries, general integers, published minimum, gzip digest.
CASES = (
    ('gen-ip002', 41, 24, 0, 41, '-4783.733392',
     'cb37e723fa2187947981215bf9c8ba40d452984d7b9be3467e9f9d18f0343f78'),
    ('gen-ip054', 30, 27, 0, 30, '6840.96564179',
     'b5089ebc97c43bd583fcadf30955b8800861044d632d747c0b7ac73f19b9e6f3'),
    ('markshare_4_0', 34, 4, 30, 0, '1',
     '1a1feb04f5637db9f69be53bd6224fcd9fe5b8d750870d9b2002b535d25f4353'),
    ('neos5', 63, 63, 53, 0, '15',
     '2888e9aeb10a4cf16d3b9ad221302fd3de815ce1454b31e660ebd060589c1072'),
)
FIELDS = ('name n m binary general_integer reference source source_sha256 mps_sha256 '
          'import_status solve_status replay record input_sha256 termination bundle_sha256 '
          'claim objective solver_sha256 checker_sha256 importer_sha256 '
          'nodes_explored lp_iterations mps_point_check').split()
LIMITS = {'unsupported', 'unknown', 'arithmetic_limit', 'iteration_limit', 'node_limit'}


def digest(data):
    return sha256(data).hexdigest()


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def invoke(work, command):
    proc = subprocess.run(command, cwd=work, timeout=10, stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if proc.returncode not in (0, 1) or not proc.stdout:
        raise ValueError(f'{command[0]} exited {proc.returncode}: {proc.stderr[:250]!r}')
    return proc.returncode, json.loads(proc.stdout)


def check_point(raw, work, model, solution, objective):
    """Use HiGHS as an independent MPS reader only. Check the point without solving."""
    import highspy
    path = work / 'source.mps'
    path.write_bytes(raw)
    reader = highspy.Highs()
    reader.setOptionValue('output_flag', False)
    if reader.readModel(str(path)) != highspy.HighsStatus.kOk:
        raise ValueError('Cannot read the original MPS')
    lp = reader.getLp()
    matrix = lp.a_matrix_
    point = {v['name']: Fraction(x) for v, x in zip(model['variables'], solution, strict=True)}
    if (set(point) != set(lp.col_names_) or len(point) != lp.num_col_
            or lp.sense_ != highspy.ObjSense.kMinimize or matrix.format_ != highspy.MatrixFormat.kColwise):
        raise ValueError('Original MPS and converted variables or sense disagree')
    values = [Fraction(0)] * lp.num_row_
    cost = Fraction(float(lp.offset_))
    for k, name in enumerate(lp.col_names_):
        x = point[name]
        if not lp.col_lower_[k] <= x <= lp.col_upper_[k]:
            raise ValueError(f'Bound violation for {name}')
        if lp.integrality_[k] == highspy.HighsVarType.kInteger and x.denominator != 1:
            raise ValueError(f'Noninteger value for {name}')
        cost += Fraction(float(lp.col_cost_[k])) * x
        for j in range(matrix.start_[k], matrix.start_[k + 1]):
            values[matrix.index_[j]] += Fraction(float(matrix.value_[j])) * x
    if cost != objective or any(not lo <= x <= hi for lo, x, hi in
                                zip(lp.row_lower_, values, lp.row_upper_, strict=True)):
        raise ValueError('Original MPS row violation or objective mismatch')
    return 'passed (HiGHS ' + reader.version() + ' reader)'


def solve(row, model, solver, checker, work, raw=None):
    name = row['name']
    data = encode(model)
    path = work / 'model.json'
    path.write_bytes(data)
    row['input_sha256'] = digest(data)
    try:
        code, reply = invoke(work, [solver, 'solve', path, '--json'])
    except subprocess.TimeoutExpired:
        row.update(solve_status='timeout', claim='no_claim')
        return
    result = reply['result']
    status = result['status']
    row.update(nodes_explored=result.get('nodes_explored'), lp_iterations=result.get('lp_iterations'))
    row.update(solve_status=status, termination=result.get('termination_reason')
               or result.get('termination') or '')
    bundle = reply.get('bundle')
    internal = reply.get('verification') or {}
    if bundle is None:
        if status not in LIMITS or internal.get('accepted'):
            raise ValueError(f'{name}: missing evidence for {status}')
        row['claim'] = 'no_claim'
        return
    if code != 0 or internal.get('accepted') is not True or encode(bundle['model']) != data:
        raise ValueError(f'{name}: failed solve or changed input model')
    evidence = encode(bundle)
    path = work / 'proof.json'
    path.write_bytes(evidence)
    code, replay = invoke(work, [checker, path])
    claim = replay.get('claim')
    if (code != 0 or replay.get('accepted') is not True or claim != internal.get('claim')
            or claim not in ('exact_feasible', 'exact_integer_optimal')):
        raise ValueError(f'{name}: unexpected or rejected proof')
    objective = Fraction(replay['objective'])
    if objective != Fraction(result['objective']):
        raise ValueError(f'{name}: solver and checker objectives disagree')
    # The two generated instances have rounded published minima.
    ref = row['reference']
    tolerance = Fraction(1, 2 * 10 ** len(ref.split('.')[1])) if '.' in ref else 0
    delta = objective - Fraction(ref)
    if delta < -tolerance or (claim == 'exact_integer_optimal' and delta > tolerance):
        raise ValueError(f'{name}: checked objective contradicts the published minimum')
    row.update(replay='accepted', bundle_sha256=digest(evidence), claim=claim,
               objective=replay['objective'])
    if raw is not None:
        row['mps_point_check'] = check_point(raw, work, model, result['solution'], objective)


def screen(args, case):
    name, n, m, binary, integer, reference, expected = case
    path = args.cache / f'{name}.mps.gz'
    source = f'https://miplib.zib.de/WebData/instances/{path.name}'
    data = path.read_bytes()
    if digest(data) != expected:
        raise ValueError(f'{name}: expected original gzipped MPS from {source}')
    raw = gzip.decompress(data)
    row = dict(name=name, n=n, m=m, binary=binary, general_integer=integer,
               reference=reference, source=source, source_sha256=expected,
               mps_sha256=digest(raw), import_status='ok', solve_status='not_run',
               replay='not_run')
    try:
        model = benchmark_mps.load_mps(raw, name)
    except ValueError as exc:
        row['import_status'] = str(exc)
        line = re.search(r'line (\d+)', str(exc))
        if line:
            row['record'] = raw.decode('ascii').splitlines()[int(line[1]) - 1].strip()
        return row
    kinds = Counter(var['kind'] for var in model['variables'])
    if (model['sense'] != 'min' or len(model['constraints']) != m
            or len(model['variables']) != n or kinds['binary'] != binary
            or kinds['integer'] != integer or kinds['continuous'] != n - binary - integer):
        raise ValueError(f'{name}: imported model disagrees with published dimensions or types')
    with tempfile.TemporaryDirectory() as directory:
        solve(row, model, args.solver.resolve(), args.checker.resolve(), Path(directory),
              raw if args.check_mps else None)
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check-mps', action='store_true',
                        help='Cross-check feasible points against the raw MPS with highspy')
    for flag in ('cache', 'output', 'solver', 'checker'):
        parser.add_argument('--' + flag, type=Path, required=True)
    args = parser.parse_args()
    files = dict(solver=args.solver, checker=args.checker, importer=Path(benchmark_mps.__file__))
    hashes = {key + '_sha256': digest(path.read_bytes()) for key, path in files.items()}
    rows = [screen(args, case) for case in CASES]
    if any(digest(path.read_bytes()) != hashes[key + '_sha256'] for key, path in files.items()):
        raise ValueError('A binary or the importer changed during the screen')
    with args.output.open('x', newline='', encoding='utf-8') as out:
        writer = csv.DictWriter(out, fieldnames=FIELDS, lineterminator='\n')
        writer.writeheader()
        for row in rows:
            writer.writerow({**row, **hashes})
            print(row['name'], row['import_status'], row['solve_status'], row['replay'],
                  row.get('objective', '') or '-')


if __name__ == '__main__':
    main()
