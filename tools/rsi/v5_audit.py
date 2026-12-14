#!/usr/bin/env python3
"""Check the v5 protocol, replay certificates and derive paired scores from every trial."""
from argparse import ArgumentParser
from collections import defaultdict
import csv
from fractions import Fraction
import gzip
import json
from pathlib import Path
from statistics import mean
import subprocess

from registry import HASH, require
import run
import track_control
import v5
import v5_lean
import v5_verify
from v5_panel import (CHECK_MS, ENGINES, FAMILIES, MIN_GAIN, PUBLIC, SIZES, SOLVE_MS,
                      design, frozen, models, oracle)
from validation_scale import digest, encode

PROTOCOL = '93de292a098a0c133e567324238c099307a797f5c474909f5d2824369598e8cc'
# These measurements belong to the published run. Rebuilds have their own timings.
PUBLISHED = {
    'control.json': 'ceb824d0d798c5865460da375587c928788c5707ac1ffb5a428f7def45919f94',
    'run.json': 'd29c9773ef1d68bcd2b24914293c27785270a4bfb9798a14128c28ffea7c8c2a',
    'paired.csv': 'cb3d8f5f4552a9bbc63c8d327df8b288ea685f8fc2c73d4dda714a44007cedd4',
    'proofs.jsonl.gz': 'b70d209643b5910eaa12ade89b37d7c9b05d37c20308d5be7a33c896bb886c8c',
}


def check_controls(data):
    require(len(data) == 2, 'Missing control runs')
    reference = track_control._published()
    for build in data:
        require(set(build) == set(ENGINES) and build['v4'] == reference, 'Changed v4 control')
        for row, new in zip(reference, build['v5'], strict=True):
            require(set(row) == set(new) and all(new[k] == row[k] for k in
                    ('family', 'name', 'sense', 'semantic_sha256', 'split', 'reference_minimum')),
                    'Wrong control problem')
            require(run.no_weaker(row, new), f'Control regression on {row["name"]}')
    require(data[0] == data[1], 'Control disagreement between builds')
    return sum(r == s for r, s in zip(reference, data[0]['v5']))


def check_metadata(directory):
    require(run.digest(PUBLIC/'protocol.json') == PROTOCOL, 'Protocol changed')
    if directory.resolve() == PUBLIC:
        for filename, expected in PUBLISHED.items():
            require(run.digest(directory/filename) == expected, f'Published {filename} changed')
    meta = run.decode_json((directory/'run.json').read_bytes())
    require(meta['protocol'] == digest(encode(frozen())) and
            meta['runner'] == run.digest(v5.__file__) and meta['patch'] == run.digest(v5.STAGES['v5'][0]),
            'Mismatched runner or patch')
    a, b = meta['builds']
    require(a['sources'] == b['sources'], 'Source mismatch')
    for build in (a, b):
        for k, names in [('sources', {'original', 'baseline', 'candidate'}),
                         ('binaries', {'baseline', 'candidate', 'oa-check-all'})]:
            hashes = build[k]
            require(set(hashes) == names and len(set(hashes.values())) == 3 and
                    all(HASH.fullmatch(v) for v in hashes.values()), 'Invalid fingerprints')
    return check_controls(run.decode_json((directory/'control.json').read_bytes()))


def check_row(row, slot, model_hash, optimum):
    block, key, rep, pos, engine = slot
    require(None not in row and None not in row.values() and
            list(row.values())[:9] == list(map(str, (block, *key, rep, pos, engine, optimum, model_hash))),
            'Missing, substituted or out-of-order observation')
    claim, obj, proof = (row[k] for k in ('outcome', 'objective', 'proof_sha256'))
    solve_us, check_us = int(row['solve_us']), int(row['check_us'])
    require(solve_us > 0 and check_us >= 0 and (solve_us > SOLVE_MS*1000) == (claim == 'timeout')
            and (check_us > CHECK_MS*1000) == (claim == 'check_timeout'), 'Deadline mismatch')
    if claim == 'timeout':
        require(not row['nodes'] and not row['pivots'], 'Work reported after timeout')
    else:
        require(0 < int(row['nodes']) <= 512 and 0 <= int(row['pivots']) <= 20000, 'Invalid work')
        require(engine != 'v5' or int(row['pivots']) == 0, 'Unexpected simplex work in v5')
    if claim in run.LIMITS | {'timeout'}:
        require(not proof and not check_us and not obj, 'Unverified solution')
        return
    require(HASH.fullmatch(proof) and check_us, 'Missing certificate or check')
    if claim == 'check_timeout':
        require(not obj, 'Unverified solution')
        return
    require(claim in (v5.OPT, 'exact_feasible') and
            0 <= int(obj) <= optimum and (claim != v5.OPT or int(obj) == optimum),
            'Wrong claim or oracle mismatch')


def trials(directory, panel):
    refs = {k: oracle(m) for k, m in panel.items()}
    groups, evidence = defaultdict(lambda: defaultdict(list)), {}
    with (directory/'paired.csv').open(newline='') as stream:
        reader = csv.DictReader(stream)
        require(reader.fieldnames == list(v5.FIELDS), 'Wrong trial schema')
        for row, slot in zip(reader, design(panel), strict=True):
            _, key, _, _, engine = slot
            check_row(row, slot, digest(encode(panel[key])), refs[key])
            groups[key][engine].append(row)
            h = row['proof_sha256']
            if h:
                # The runner saves each bundle before external replay. Even a timed-out
                # check must be audited, without earning credit for that trial.
                previous_key, expected = evidence.get(h, (key, None))
                require(previous_key == key, 'Reused proof on a different model')
                if row['outcome'] != 'check_timeout':
                    record = (row['outcome'], int(row['objective']),
                              int(row['nodes']) if row['outcome'] == v5.OPT else 0)
                    require(expected in (None, record), 'Inconsistent repeated proof')
                    expected = record
                evidence[h] = key, expected
    return groups, evidence


def replay(directory, panel, evidence, checker):
    """One proof can serve both engines or multiple repetitions. Check every unique bundle."""
    seen = set()
    with gzip.open(directory/'proofs.jsonl.gz', 'rb') as archive:
        for line in archive:
            bundle = run.decode_json(line)
            raw = encode(bundle)
            h = digest(raw)
            require(h not in seen and h in evidence, 'Unexpected or duplicate bundle')
            seen.add(h)
            key, expected = evidence[h]
            result = v5_verify.verify(panel[key], bundle)
            require(expected is None or result == expected, 'Python replay failed')
            claim, obj, nodes = result
            if checker:
                proc = subprocess.run([checker, '-'], input=raw, capture_output=True, check=True, timeout=60)
                result = run.decode_json(proc.stdout)
                require(result['accepted'] is True and result['claim'] == claim and
                        Fraction(result['objective']) == obj, 'Rust replay failed')
            if key == ('regression', 64, 702) and claim == v5.OPT:
                require(v5_lean.render(bundle, str(obj)) == (PUBLIC/'example.lean').read_text(), 'Stale Lean example')
    require(seen == set(evidence), 'Missing proofs')


def counts(pairs):
    result = dict(n=len(pairs), gained=0, lost=0, improved=0, worse=0)
    for e in ENGINES:
        models = [p[e] for p in pairs]
        flat = [row for group in models for row in group]
        proven = [all(row['outcome'] == v5.OPT for row in group) for group in models]
        values = [min(int(r['objective']) if r['objective'] else -1 for r in group) for group in models]
        hits = sum(value == int(group[0]['reference']) for value, group in zip(values, models))
        costs = [int(r['solve_us'])/1000 if r['outcome'] == v5.OPT else SOLVE_MS*2 for r in flat]
        result[e] = dict(proved=sum(proven), hits=hits, feasible=sum(v >= 0 for v in values),
                         timeouts=sum(r['outcome'].endswith('timeout') for r in flat),
                         par2_ms=round(mean(costs), 3))
        if e == 'v4':
            prior_proofs, prior_values = proven, values
        else:
            for a, b in zip(prior_proofs, proven):
                result['gained'] += b and not a
                result['lost'] += a and not b
            for a, b in zip(prior_values, values):
                result['improved'] += b > a
                result['worse'] += b < a
    return result


def summarize(groups):
    def subset(family, n=None):
        return counts([pair for (f, size, _), pair in groups.items() if
                       (f == family or (family == 'fresh' and f in FAMILIES)) and (not n or n == size)])

    result = {}
    for f in ('regression', 'fresh', *FAMILIES):
        grid = (4, 8, 16, 32, 64) if f == 'regression' else SIZES
        result[f] = dict(overall=subset(f), sizes=[dict(variables=n, **subset(f, n)) for n in grid])
    main = result['fresh']['sizes'][-1]
    passed = main['gained']-main['lost'] >= MIN_GAIN and all(
        not result[f]['overall'][k] for f in ('fresh', 'regression') for k in ('lost', 'worse'))
    result['decision'] = 'retain_in_lab' if passed else 'keep_v4'
    return result


def audit(directory, checker=None, write=False):
    unchanged = check_metadata(directory)
    panel = models()
    groups, evidence = trials(directory, panel)
    replay(directory, panel, evidence, checker)
    summary = dict(summarize(groups), unchanged_controls=unchanged, bundles=len(evidence))
    serialized = json.dumps(summary, indent=2, sort_keys=True)+'\n'
    dest = directory/'summary.json'
    if write:
        with dest.open('x') as stream:
            stream.write(serialized)
    require(dest.read_text() == serialized, 'Stale v5 summary')
    print(summary['decision'], 'Fresh 64:', summary['fresh']['sizes'][-1],
          'checked bundles:', len(evidence), 'controls unchanged:', unchanged)
    return summary


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--directory', type=Path, default=PUBLIC)
    parser.add_argument('--checker', type=Path, help='Replay with oa-check-all in addition to Python')
    parser.add_argument('--write', action='store_true', help='Create summary for a new run')
    args = parser.parse_args()
    audit(args.directory, args.checker, args.write)
