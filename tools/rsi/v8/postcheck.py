"""Reproduce the untimed follow-up on the one open packing case, without changing scores."""
import argparse
from fractions import Fraction
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from v8.audit import check_source, prior
from v8.panel8 import PUBLIC, REPEATS, digest, encode, frozen, inputs, read, require
from v8.verify import verify
from v7.mps import parse


def follow_up():
    check_source(PUBLIC)
    data = inputs(public=False)
    models = frozen(data)
    scores = read(PUBLIC/'summary.json')
    for path, sha in scores['files'].items():
        require(path in ('trials.jsonl.gz', 'proofs.jsonl.gz', 'run.json')
                and digest((PUBLIC/path).read_bytes()) == sha, 'Changed evidence')
    trials = [r for r in prior.records(PUBLIC/'trials.jsonl.gz')
              if models[r['name']]['panel'] == 'fresh' and r['engine'] == 'v8'
              and r.get('claim') not in prior.EXACT]
    require(scores['fresh']['v8']['proved'] == 19 and len(trials) == REPEATS and
            sorted(r['repeat'] for r in trials) == list(range(1, REPEATS+1)), 'Expected one open case')
    name, sha = trials[0]['name'], trials[0]['proof_sha256']
    raw = data[name]
    require(all(r['name'] == name and r['mps_sha256'] == digest(raw)
                and r['proof_sha256'] == sha and r['route'] == 'lp' for r in trials),
            'Trials do not share one LP certificate')
    original, = (p for p in prior.records(PUBLIC/'proofs.jsonl.gz') if digest(encode(p)) == sha)
    problem = parse(raw)
    hi, lo = verify(problem, original)
    require(lo < hi and all(Fraction(r['objective']) == hi and Fraction(r['lower']) == lo
                            for r in trials), 'Expected a verified open gap')
    # Retain the archived point and prices. Ask the existing checker to
    # exclude every cheaper feasible solution, outside the timed protocol.
    proof = dict(original, rule='packing')
    require(verify(problem, proof) == (hi, hi), 'Exclusion failed')
    return dict(name=name, mps_sha256=digest(raw), timed_proof_sha256=sha,
                timed_cost_interval=[str(lo), str(hi)], verified_cost=str(hi),
                included_in_score=False, proof=proof)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--write', action='store_true', help='Create a separate, new JSON file')
    args = parser.parse_args()
    result = follow_up()
    path = PUBLIC/'postcheck.json'
    body = json.dumps(result, indent=2, sort_keys=True) + '\n'
    if args.write:
        with path.open('x') as stream:
            stream.write(body)
    else:
        require(path.read_text() == body, 'Changed post-run evidence')
    print('Untimed proof only:', result['name'], 'minimum', result['verified_cost'])
