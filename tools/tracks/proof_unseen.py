"""Proofs of optimality on instances that did not exist when the program was frozen.

    python3 -m tools.tracks.proof_unseen register REGISTRATION.json --binary PATH --after 2026-12-26T12:00:00+00:00
    nice python3 -m tools.tracks.proof_unseen run REGISTRATION.json --binary PATH --output FOLDER --jobs 7
    python3 -m tools.tracks.proof_unseen report REGISTRATION.json --output FOLDER

Four structured integer programs from the generators in `structured_random`. The seed is a round of the public
randomness beacon drand after the registration, see `unseen`. For development, `run` takes `--seed` instead.

**Ours counts only with evidence**: `tree-checker` has to replay the certificate from the input, and its bound has
to meet the cost of the plan up to one millionth. The other solvers give no evidence. They count with their own claim
of an optimal solution, so the comparison favours them.
"""
import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import datetime, timezone
from fractions import Fraction as F
import json
import os
from pathlib import Path
import random
from statistics import median
import subprocess
import urllib.request

from .routing_duel import one
from .run import ROOT
from .structured_random import MAKE, generate
from .unseen import CHAIN, GENESIS, PERIOD, digest, sign

OTHERS = ['base:highs', 'base:scip', 'base:cpsat']
RULE = ('For each problem and other solver: ours is ahead if it proves more instances optimal, with a two-sided exact sign test '
        'below 0.01 over the instances that exactly one of both proves. It is behind if the same holds the other way round. '
        'Otherwise the result is open. The eleven comparisons are tested one by one, without a correction. '
        'Plans count apart: a lower cost by more than one millionth is better.')
FILES = [f'tools/tracks/{f}.py' for f in ('proof_unseen', 'structured_random', 'unseen', 'routing_duel', 'run', 'check/mip', 'check/tree',
                                          'baselines/__init__', 'baselines/mip')] + ['tree-checker/src/lib.rs', 'tree-checker/src/main.rs']
CHECKER = ROOT/'tree-checker/target/release/tree-checker'


def register(args):
    after = datetime.fromisoformat(args.after)
    if after <= datetime.now(timezone.utc):
        raise SystemExit('The round has to lie in the future')
    number = int((after.timestamp() - GENESIS)//PERIOD) + 2
    versions = subprocess.run([ROOT/'artifacts/tracks/env/bin/python', '-c', 'import importlib.metadata as m, json; '
                               'print(json.dumps({k: m.version(k) for k in ("highspy", "pyscipopt", "ortools")}))'], capture_output=True, text=True, check=True)
    commit = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()
    data = dict(source_commit=commit, binary=digest(args.binary), files={f: digest(ROOT/f) for f in FILES}, others=json.loads(versions.stdout),
                beacon=dict(chain=CHAIN, round=number, time=datetime.fromtimestamp(GENESIS + (number - 1)*PERIOD, timezone.utc).isoformat()),
                count=args.count, limit=args.limit, seed=1, rule=RULE)
    args.registration.parent.mkdir(parents=True, exist_ok=True)
    args.registration.write_text(json.dumps(data, indent=1) + '\n')
    print(json.dumps(data['beacon']))


def run(args):
    if args.seed:
        data, value = dict(count=args.count, limit=args.limit, seed=1), args.seed
    else:
        data = json.loads(args.registration.read_text())
        changed = [f for f, h in data['files'].items() if digest(ROOT/f) != h]
        if changed or digest(args.binary) != data['binary']:
            raise SystemExit(f'Not the registered state: {changed or "the program"}')
        with urllib.request.urlopen(f'https://api.drand.sh/{CHAIN}/public/{data["beacon"]["round"]}', timeout=30) as answer:
            beacon = json.load(answer)
        value = beacon['randomness']
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output/'seed.json').write_text(json.dumps(dict(seed=value, **{k: data[k] for k in ('count', 'limit')})) + '\n')
    os.environ['OA_TREE_CHECKER'] = str(CHECKER)
    log = args.output/'runs.jsonl'
    seen = {(r['name'], r['method']) for r in map(json.loads, log.read_text().splitlines())} if log.exists() else set()
    work = []
    for track in args.tracks:
        for k in range(data['count']):
            name, text = generate(track, value, k)
            path = args.output/'instances'/f'{name}.mps'
            path.parent.mkdir(exist_ok=True)
            path.write_text(text)
            work += [(name, path, m) for m in ['native:', *OTHERS] if (name, m) not in seen and not (track == 'facility' and m == 'base:cpsat')]
    # A random order spreads the load of the host over all methods.
    random.Random(value).shuffle(work)
    with ProcessPoolExecutor(args.jobs) as pool, log.open('a') as out:
        jobs = [pool.submit(one, 'mip', name, path, m, data['limit'], data['seed'], args.binary.resolve()) for name, path, m in work]
        for job in as_completed(jobs):
            out.write(json.dumps(job.result()) + '\n')
            out.flush()
    report(args)


def proved(r):
    if r['status'] != 'ok':
        return False
    if r['method'] == 'native:':
        return r['bound'] is not None and abs(F(r['objective']) - F(r['bound'])) <= abs(F(r['objective']))/10**6
    return str((r.get('stats') or {}).get('status', '')).lower() == 'optimal'


def report(args):
    rows = {}
    for r in map(json.loads, (args.output/'runs.jsonl').read_text().splitlines()):
        rows.setdefault(r['name'], {})[r['method']] = r
    refused = [(r['name'], r['method'], r.get('message')) for group in rows.values() for r in group.values() if r['status'] in ('rejected', 'error')]
    lines = ['| Problem | Instances | Proved by us | Seconds | Other solver | Claims | Seconds | only ours | only other | p | verdict | plan better | worse |',
             '|---|---|---|---|---|---|---|---|---|---|---|---|---|']
    for track in MAKE:
        for other in OTHERS:
            pairs = [(g['native:'], g[other]) for name, g in sorted(rows.items()) if name.startswith(track) and 'native:' in g and other in g]
            if not pairs:
                continue
            wins, losses = sum(proved(a) and not proved(b) for a, b in pairs), sum(proved(b) and not proved(a) for a, b in pairs)
            p = sign(wins, losses)
            verdict = 'open' if p >= .01 else 'ahead' if wins > losses else 'behind'
            cost = [(F(a['objective']) if a['status'] == 'ok' else None, F(b['objective']) if b['status'] == 'ok' else None) for a, b in pairs]
            better = sum(a is not None and (b is None or a < b - abs(b)/10**6) for a, b in cost)
            worse = sum(b is not None and (a is None or b < a - abs(a)/10**6) for a, b in cost)
            lines.append(f'| {track} | {len(pairs)} | {sum(proved(a) for a, _ in pairs)} | {median(a["elapsed"] for a, _ in pairs):.1f} | {other[5:]} '
                         f'| {sum(proved(b) for _, b in pairs)} | {median(b["elapsed"] for _, b in pairs):.1f} | {wins} | {losses} | {p:.2g} | {verdict} | {better} | {worse} |')
    # A claim above a proved bound would show a fault on one of the sides.
    for name, group in rows.items():
        ours = group.get('native:')
        for r in group.values():
            if ours and ours.get('bound') and r['status'] == 'ok' and F(r['objective']) < F(ours['bound']) - abs(F(ours['bound']))/10**6:
                lines.append(f'**Conflict**: {name} has a plan of {r["method"]} below our bound.')
    print('\n'.join([*lines, f'Refused or failed: {refused or "none"}']))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('action', choices=('register', 'run', 'report'))
    parser.add_argument('registration', type=Path, nargs='?')
    parser.add_argument('--binary', type=Path)
    parser.add_argument('--after', help='Time with zone. The beacon round is the first one after it')
    parser.add_argument('--seed', help='For development, instead of a registration')
    parser.add_argument('--count', type=int, default=48)
    parser.add_argument('--limit', type=int, default=30)
    parser.add_argument('--tracks', nargs='+', default=list(MAKE), choices=list(MAKE))
    parser.add_argument('--output', type=Path)
    parser.add_argument('--jobs', type=int, default=7)
    args = parser.parse_args()
    if args.action != 'report' and not args.binary:
        parser.error('--binary is needed')
    if args.action != 'register' and not args.output:
        parser.error('--output is needed')
    if args.registration is None and not (args.action == 'report' or args.seed):
        parser.error('a registration or --seed is needed')
    dict(register=register, run=run, report=report)[args.action](args)


if __name__ == '__main__':
    main()
