#!/usr/bin/env python3
"""Audit a matched JSONL journal, optionally replaying every stored primal point.

The journal alone cannot authenticate elapsed time or reconstruct certificate
bundles. Full replay reads local MPS files with HiGHS and never runs a solver.
"""
import argparse
from hashlib import sha256
import json
from math import isfinite, ulp
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory

if __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
from matched import RESERVE, WALL, benchmark_mps, encode, fixtures, inputs, schedule
from matched_check import TOLERANCE, _number, check_point


# SHA-256 of the canonical JSON map {model name: decompressed MPS SHA-256}.
# Each original .gz is pinned separately in the MIPLIB and Netlib fixtures.
RAW_DIGEST = 'e8cd90d3f1e8bfaaa1c3b30833fb39f8adcd00e4dce862dff22f57f4336743c6'


def require(condition, message):
    if not condition:
        raise ValueError(message)


def unique(pairs):
    data = dict(pairs)
    require(len(data) == len(pairs), 'Duplicate JSON key')
    return data


def digest(value):
    return isinstance(value, str) and re.fullmatch('[0-9a-f]{64}', value)


def finite(value):
    return type(value) in (int, float) and isfinite(value)


def matches_reference(cost, model):
    if model['reference_tolerance'] > float(TOLERANCE):
        # The Netlib table rounds some objectives more coarsely than 1e-6.
        return abs(cost - float(model['reference'])) <= model['reference_tolerance']
    return abs(_number(cost) - _number(model['reference'])) <= TOLERANCE


def metadata(meta):
    conditions = dict(threads=1, wall_s=WALL, reserve_s=RESERVE, feasibility=float(TOLERANCE), mip_gap=0)
    require(all(finite(meta[k]) and meta[k] == v for k, v in conditions.items()), 'Unexpected test settings')
    require(set(meta['solvers']) == {'highspy', 'coptpy'} and
            all(isinstance(s, str) and s.strip() for s in (meta['platform'], meta['python'],
                                                          *meta['solvers'].values())), 'Missing versions')
    hashes = meta['sha256']
    require(set(hashes) == {'product', 'v3', 'checker', 'worker', 'runner', 'importer', 'point_check'}
            and all(map(digest, hashes.values())) and len(set(hashes.values())) == len(hashes),
            'Invalid build or code hashes')
    models = meta['models']
    raw = {}
    for name, _, n, m, ref, tol, source in fixtures(Path(), Path()):
        model = models[name]
        require(model == dict(cols=n, rows=m, reference=ref, reference_tolerance=tol,
                              source_sha256=source, mps_sha256=model['mps_sha256']),
                f'Unexpected fixture for {name}')
        raw[name] = model['mps_sha256']
    require(list(models) == list(raw) and sha256(encode(raw)).hexdigest() == RAW_DIGEST,
            'Unexpected model set or raw MPS hashes')
    return list(schedule(raw))


def audit_record(r, model, converted, *, allow_arithmetic_incumbent=False):
    status, engine, elapsed = r['status'], r['engine'], r['elapsed_s']
    oa = engine in ('product', 'v3') or (engine == 'v4' and allow_arithmetic_incumbent)
    require(finite(elapsed) and elapsed > 0 and
            (elapsed >= WALL if status == 'wall_limit' else elapsed <= WALL), 'Inconsistent wall time')
    require(isinstance(status, str) and status.strip(), 'Missing status')
    if not oa:
        require(status in {'optimal', 'import_error', 'time_limit', 'wall_limit'}
                or (engine == 'copt' and re.fullmatch('copt_[0-9]+', status))
                or (engine == 'highs' and status in {'Unknown', 'Unbounded', 'Infeasible',
                                                      'Solve error', 'Iteration limit reached'}),
                'Unknown external solver status')
    if 'converted_sha256' in r:
        value = r['converted_sha256']
        require(oa and digest(value) and converted.setdefault(r['name'], value) == value,
                'Inconsistent OA input')
    if status in ('import_error', 'wall_limit'):
        require(not {'point', 'bound', 'iterations', 'nodes', 'cols', 'rows'} & r.keys(),
                'Unexpected solver output after failure')
        if status == 'import_error':
            require('converted_sha256' not in r and (not oa or r.get('reason')), 'Unexpected import result')
            if oa:
                require(converted.setdefault(r['name'], None) is None, 'Inconsistent OA import')
    elif oa:
        require(status in {'time_limit', 'optimal_candidate', 'node_limit', 'iteration_limit',
                           'arithmetic_limit', 'unsupported', 'unknown'}
                and 'converted_sha256' in r, 'Invalid OA status or missing input')
    elif status != 'time_limit' or 'point' in r or 'cols' in r or 'rows' in r:
        require((r['cols'], r['rows']) == (model['cols'], model['rows']), 'Unexpected dimensions')
    for k in ('nodes', 'iterations'):
        if r.get(k) is not None:
            require(type(r[k]) is int and r[k] >= 0, 'Invalid search count')
    if r.get('bound') is not None:
        _number(r['bound'])
    if 'point' not in r:
        require(status not in ('optimal', 'optimal_candidate') and not
                {'reference_hit', 'objective', 'checked_objective', 'max_violation', 'claim',
                 'proof_sha256', 'rejected'} & r.keys(), 'Missing point or spurious outcome')
        return
    if oa:
        optimal = 'exact_optimal' if r['name'].startswith('netlib-') else 'exact_integer_optimal'
        # v4 can recover a feasible integer point after arithmetic stops the search.
        recovered = (allow_arithmetic_incumbent and engine == 'v4' and status == 'arithmetic_limit'
                     and not r['name'].startswith('netlib-'))
        require((status in ('optimal_candidate', 'node_limit', 'iteration_limit') or recovered)
                and digest(r['proof_sha256']) and
                r['claim'] == (optimal if status == 'optimal_candidate' else 'exact_feasible'),
                'Missing or inconsistent OA evidence')
    else:
        require(not {'proof_sha256', 'claim'} & r.keys(), 'Unexpected OA proof')
    require(isinstance(r['point'], dict) and type(r['reference_hit']) is bool, 'Malformed point or hit flag')
    objective = _number(r['objective'])
    for x in r['point'].values():
        _number(x)
    if 'rejected' in r:
        require(isinstance(r['rejected'], str) and r['rejected'] and not r['reference_hit']
                and not {'checked_objective', 'max_violation'} & r.keys(), 'Inconsistent rejection')
        return
    cost, violation = r['checked_objective'], r['max_violation']
    require(len(r['point']) == model['cols'] and finite(cost) and finite(violation)
            and 0 <= violation <= float(TOLERANCE), 'Invalid checked point')
    # The checker stores its rational recomputation as binary64.
    require(abs(cost - float(objective)) <= violation + ulp(cost) + ulp(float(objective)),
            'Objective exceeds recorded violation')
    if r.get('bound') is not None:
        require(float(_number(r['bound'])) <= cost + float(TOLERANCE), 'Lower bound exceeds primal objective')
    require(r['reference_hit'] == matches_reference(cost, model),
            'Inconsistent reference match')


def replay(records, models, raw):
    with TemporaryDirectory() as tmp:
        for name, data in raw.items():
            path = Path(tmp) / (name + '.mps')
            path.write_bytes(data)
            model = models[name]
            try:
                converted = benchmark_mps.load_mps(data, name, expanded_lp=name.startswith('netlib-'))
                input_hash = sha256(encode(converted)).hexdigest()
                import_error = None
            except ValueError as exc:
                input_hash = None
                import_error = str(exc)
            for r in records:
                if r['name'] != name:
                    continue
                if 'converted_sha256' in r:
                    require(r['converted_sha256'] == input_hash, f'Converted model mismatch for {name}')
                if r['engine'] in ('product', 'v3') and r['status'] == 'import_error':
                    require(r['reason'] == import_error, f'Import error changed for {name}')
                if 'point' not in r:
                    continue
                try:
                    check = check_point(path, r['point'], r['objective'], model['reference'])
                except ValueError as exc:
                    require(r.get('rejected') == str(exc), f'Unexpected rejection for {name}: {exc}')
                    continue
                if model['reference_tolerance'] > float(TOLERANCE):
                    check['reference_hit'] = matches_reference(check['checked_objective'], model)
                require(all(r.get(k) == v for k, v in check.items()), f'Point replay mismatch for {name}')


def validate(data_path, mips=None, netlib=None):
    """Check the entire schedule offline. Pass both cache directories for point replay."""
    require((mips is None) == (netlib is None), 'Provide both original input directories')
    line = 1
    try:
        with Path(data_path).open(encoding='utf-8') as f:
            meta = json.loads(f.readline(), object_pairs_hook=unique)
            expected = metadata(meta)
            records, converted = [], {}
            for line, (text, slot) in enumerate(zip(f, expected, strict=True), 2):
                r = json.loads(text, object_pairs_hook=unique)
                require((r['name'], r['repeat'], r['order'], r['engine']) == slot
                        and type(r['repeat']) is int and type(r['order']) is int, 'Out of sequence')
                audit_record(r, meta['models'][r['name']], converted)
                records.append(r)
    except (KeyError, TypeError, ValueError, OverflowError, AttributeError) as exc:
        raise ValueError(f'Invalid matched journal at line {line}: {exc}') from exc
    if mips is not None:
        raw, models = inputs(Path(mips), Path(netlib))
        require(models == meta['models'], 'Raw input hashes differ')
        replay(records, models, raw)
    return meta, records


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('journal', type=Path)
    parser.add_argument('--mips', type=Path, required=True)
    parser.add_argument('--netlib', type=Path, required=True)
    args = parser.parse_args()
    _, rows = validate(args.journal, args.mips, args.netlib)
    points = sum('point' in row for row in rows)
    rejected = sum('rejected' in row for row in rows)
    print(f'Checked {len(rows)} attempts, replayed {points} points including {rejected} rejections.')
