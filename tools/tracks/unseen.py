"""A comparison on instances that did not exist when the program was frozen.

    python3 -m tools.tracks.unseen register REGISTRATION.json --binary PATH --after 2026-12-24T12:00:00+00:00
    nice python3 -m tools.tracks.unseen run REGISTRATION.json --output FOLDER --jobs 40
    python3 -m tools.tracks.unseen report REGISTRATION.json --output FOLDER

The registration has the hash of the program, of the generators, the checkers and the interfaces to the other
solvers, the plan of the runs, the rule for the verdict, and a round of the public randomness beacon drand that
lies in the future. It has to be published before that round. The value of the round is the seed of all
instances, so nobody can choose or see them before the program is fixed.

Each plan counts with the cost that the checker recomputes from the input. All runs are reported. A run of
another solver without a plan is counted apart and never as a win. The unit of the test is the instance.
"""
import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import datetime, timezone
from fractions import Fraction as F
import hashlib
import json
from math import comb
from pathlib import Path
import random
from statistics import fmean, median
import subprocess
import sys
import urllib.request

from .cvrp_random import generate as cvrp
from .routing_duel import one
from .routing_random import generate as timed
from .run import ROOT

# drand quicknet: one round every three seconds.
CHAIN, GENESIS, PERIOD = '52db9ba70e0cc0f6eaf7803dd07447a1f5477735fd3f661792ba94600c84e971', 1692803367, 3
PLAN = {
    'CVRP': dict(scenario='cvrp', sizes=[100, 1000], others=['base:hgs', 'base:pyvrp']),
    'VRPTW': dict(scenario='vrp', sizes=[200, 1000], others=['base:pyvrp']),
    'PDPTW': dict(scenario='pdptw', sizes=[200, 1000], others=['base:ortools']),
}
RULE = ('For each kind, limit and other solver: ours is ahead if it has the cheaper plan on more instances than the other, '
        'with a two-sided exact sign test below 0.01, ties and runs without a plan left out, and the mean relative difference '
        'in cost has the same sign. It is behind if the same holds the other way round. Otherwise the result is open.')
FILES = ['tools/tracks/unseen.py', 'tools/tracks/routing_duel.py', 'tools/tracks/run.py', 'tools/tracks/cvrp_random.py',
         'tools/tracks/routing_random.py', 'tools/tracks/check/cvrp.py', 'tools/tracks/check/vrp.py', 'tools/tracks/check/pdptw.py',
         'tools/tracks/baselines/__init__.py', 'tools/tracks/baselines/cvrp.py', 'tools/tracks/baselines/vrp.py', 'tools/tracks/baselines/pdptw.py']


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def register(args):
    after = datetime.fromisoformat(args.after)
    if after <= datetime.now(timezone.utc):
        raise SystemExit('The round has to lie in the future')
    number = int((after.timestamp() - GENESIS)//PERIOD) + 2
    versions = subprocess.run([ROOT/'artifacts/tracks/env/bin/python', '-c', 'import importlib.metadata as m, json; '
                               'print(json.dumps({k: m.version(k) for k in ("pyvrp", "ortools")}))'], capture_output=True, text=True, check=True)
    commit = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()
    data = dict(source_commit=commit, binary=digest(args.binary), files={f: digest(ROOT/f) for f in FILES},
                others=json.loads(versions.stdout) | {'hgs-cvrp': digest(ROOT/'artifacts/tracks/ext/hgs-cvrp')},
                beacon=dict(chain=CHAIN, round=number, time=datetime.fromtimestamp(GENESIS + (number - 1)*PERIOD, timezone.utc).isoformat()),
                count=args.count, limits=args.limits, seed=1, plan=PLAN, rule=RULE)
    args.registration.parent.mkdir(parents=True, exist_ok=True)
    args.registration.write_text(json.dumps(data, indent=1) + '\n')
    print(json.dumps(data['beacon']))


def instances(data, value, folder):
    """The instances of the beacon value, written once. A second call has to give the same files."""
    out = []
    for kind, plan in data['plan'].items():
        rng = random.Random(f'{value}/{kind}')
        for k in range(data['count']):
            n = rng.randint(*plan['sizes'])
            text, _ = cvrp(n, rng) if kind == 'CVRP' else timed(kind, n, rng)
            path = folder/'instances'/kind/f'{k:02}.vrp'
            path.parent.mkdir(parents=True, exist_ok=True)
            if path.exists() and path.read_text() != text:
                raise SystemExit(f'{path} differs from the instance of the beacon')
            path.write_text(text)
            out.append((kind, f'{kind}/{k:02}', path))
    return out


def run(args):
    data = json.loads(args.registration.read_text())
    changed = [f for f, h in data['files'].items() if digest(ROOT/f) != h]
    if changed or digest(args.binary) != data['binary'] or digest(ROOT/'artifacts/tracks/ext/hgs-cvrp') != data['others']['hgs-cvrp']:
        raise SystemExit(f'Not the registered state: {changed or "a program"}')
    with urllib.request.urlopen(f'https://api.drand.sh/{CHAIN}/public/{data["beacon"]["round"]}', timeout=30) as answer:
        beacon = json.load(answer)
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output/'beacon.json').write_text(json.dumps(beacon) + '\n')
    log = args.output/'runs.jsonl'
    seen = {(r['name'], r['method'], r['seconds']) for r in map(json.loads, log.read_text().splitlines())} if log.exists() else set()
    work = [(kind, name, path, method, limit) for kind, name, path in instances(data, beacon['randomness'], args.output)
            for limit in data['limits'] for method in ['native:auto', *data['plan'][kind]['others']] if (name, method, limit) not in seen]
    # A random order spreads the load of the host over all methods.
    random.Random(beacon['randomness']).shuffle(work)
    with ProcessPoolExecutor(args.jobs) as pool, log.open('a') as out:
        jobs = [pool.submit(one, data['plan'][kind]['scenario'], name, path, method, limit, data['seed'], args.binary.resolve())
                for kind, name, path, method, limit in work]
        for job in as_completed(jobs):
            out.write(json.dumps(job.result()) + '\n')
            out.flush()
    report(args)


def sign(wins, losses):
    n = wins + losses
    return min(1.0, 2*sum(comb(n, k) for k in range(min(wins, losses) + 1))/2**n)


def report(args):
    data = json.loads(args.registration.read_text())
    rows = {(r['name'], r['method'], r['seconds']): r for r in map(json.loads, (args.output/'runs.jsonl').read_text().splitlines())}
    lines = ['| Kind | Limit | Other solver | Ours better | same | worse | only ours | only other | mean difference | median | p | verdict |',
             '|---|---|---|---|---|---|---|---|---|---|---|---|']
    for kind, plan in data['plan'].items():
        for limit in data['limits']:
            for other in plan['others']:
                pairs = [(rows.get((f'{kind}/{k:02}', 'native:auto', limit)), rows.get((f'{kind}/{k:02}', other, limit))) for k in range(data['count'])]
                if any(r is None for p in pairs for r in p):
                    lines.append(f'| {kind} | {limit} s | {other[5:]} | incomplete |' + ' |'*8)
                    continue
                cost = [[F(r['objective']) if r['status'] == 'ok' else None for r in p] for p in pairs]
                both = [(a, b) for a, b in cost if a is not None and b is not None]
                wins, losses = sum(a < b for a, b in both), sum(a > b for a, b in both)
                away = [float(100*(a/b - 1)) for a, b in both] or [0]
                p, mean = sign(wins, losses), fmean(away)
                verdict = 'ahead' if p < .01 and wins > losses and mean < 0 else 'behind' if p < .01 and wins < losses and mean > 0 else 'open'
                lines.append(f'| {kind} | {limit} s | {other[5:]} | {wins} | {len(both) - wins - losses} | {losses} '
                             f'| {sum(a is not None and b is None for a, b in cost)} | {sum(a is None and b is not None for a, b in cost)} '
                             f'| {mean:+.2f} % | {median(away):+.2f} % | {p:.2g} | {verdict} |')
    print('\n'.join(lines))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('action', choices=('register', 'run', 'report'))
    parser.add_argument('registration', type=Path)
    parser.add_argument('--binary', type=Path)
    parser.add_argument('--after', help='Time with zone. The beacon round is the first one after it')
    parser.add_argument('--count', type=int, default=40)
    parser.add_argument('--limits', type=int, nargs='*', default=[60, 300])
    parser.add_argument('--output', type=Path)
    parser.add_argument('--jobs', type=int, default=16)
    args = parser.parse_args()
    if args.action != 'report' and not args.binary:
        parser.error('--binary is needed')
    if args.action != 'register' and not args.output:
        parser.error('--output is needed')
    dict(register=register, run=run, report=report)[args.action](args)


if __name__ == '__main__':
    sys.exit(main())
