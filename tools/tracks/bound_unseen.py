"""Runs without a proof on instances that did not exist when the program was frozen: how tight is the free bound?

    python3 -m tools.tracks.bound_unseen register REGISTRATION.json --binary NEW --old OLD --after 2026-12-26T12:00:00+00:00
    nice python3 -m tools.tracks.bound_unseen run REGISTRATION.json --binary NEW --old OLD --output FOLDER --jobs 7
    python3 -m tools.tracks.bound_unseen report REGISTRATION.json --output FOLDER

Both programs of ours only solve (`--bound no --until quiet`) and stop by themselves. Then every other solver gets the
time that the new program took on the same instance, at least one second. The seed is a round of the public randomness
beacon drand after the registration, see `unseen`. It also draws the sizes. For development, `run` takes `--seed`.

**A bound of ours counts only as far as `tree-checker` or the exact checker of row prices accepts it.** The other
solvers count with their own claim of an optimal solution, so that comparison favours them.
"""
import argparse
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone
from fractions import Fraction as F
import json
import os
from pathlib import Path
import random
from statistics import fmean, median
import subprocess
import urllib.request

from .proof_unseen import CHECKER, proved
from .routing_duel import one
from .run import ROOT
from .structured_random import MAKE, mps
from .unseen import CHAIN, GENESIS, PERIOD, digest, sign

OTHERS = ('highs', 'scip', 'cpsat')
QUIET = ('--bound', 'no', '--until', 'quiet')
RULE = ('New against old program, per problem: ahead if the checked relative gap between plan and bound is smaller by more than one '
        'millionth on more instances, with a two-sided exact sign test below 0.01 over the instances where it differs by more than that. '
        'New program against each other solver, per problem: ahead if its checked bound meets its plan up to one millionth on more '
        'instances than the other claims optimal in the same time, with the same test over the instances that exactly one of both has. '
        'Behind if the same holds the other way round, otherwise open. The fifteen comparisons are tested one by one, without a correction. '
        'A run that fails, is refused or is stopped has an infinite gap and no claim. Plans count apart: a lower cost by more than one millionth is better.')
FILES = [f'tools/tracks/{f}.py' for f in ('bound_unseen', 'proof_unseen', 'structured_random', 'unseen', 'routing_duel', 'run', 'check/mip',
                                          'check/tree', 'baselines/__init__', 'baselines/mip')] + ['tree-checker/src/lib.rs', 'tree-checker/src/main.rs']


def between(rng, low, high):
    """A whole number whose logarithm is uniform."""
    return round(low*(high/low)**rng.random())


def generate(track, seed, index):
    """Name and MPS text. Types take turns, the seed draws the sizes."""
    rng = random.Random(f'bound {track} {seed} {index}')
    if track == 'knapsack':
        size = (between(rng, 5, 30), between(rng, 100, 500))
    elif track == 'assignment':
        size = ('abcd'[index % 4], between(rng, 5, 20), between(rng, 50, 200))
    elif track == 'set-cover':
        size = (between(rng, 100, 800), between(rng, 500, 5000), round(rng.uniform(.02, .05), 3))
    else:
        size = (between(rng, 16, 100), between(rng, 50, 1000))
    rows, cost, *shares = MAKE[track](rng, *size)
    if track == 'set-cover' and index % 4 == 3:
        # All columns cost the same.
        cost, size = [1]*len(cost), (*size, 'equal')
    return f'{track}-{index:03}-' + '-'.join(map(str, size)), mps(rows, cost, *shares)


def register(args):
    after = datetime.fromisoformat(args.after)
    if after <= datetime.now(timezone.utc):
        raise SystemExit('The round has to lie in the future')
    number = int((after.timestamp() - GENESIS)//PERIOD) + 2
    versions = subprocess.run([ROOT/'artifacts/tracks/env/bin/python', '-c', 'import importlib.metadata as m, json; '
                               'print(json.dumps({k: m.version(k) for k in ("highspy", "pyscipopt", "ortools")}))'], capture_output=True, text=True, check=True)
    commit = [subprocess.run(['git', 'rev-parse', c], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip() for c in ('HEAD', args.old_commit)]
    data = dict(source_commit=commit[0], binary=digest(args.binary), old_commit=commit[1], old_binary=digest(args.old),
                files={f: digest(ROOT/f) for f in FILES}, others=json.loads(versions.stdout),
                beacon=dict(chain=CHAIN, round=number, time=datetime.fromtimestamp(GENESIS + (number - 1)*PERIOD, timezone.utc).isoformat()),
                count=args.count, limit=args.limit, seed=1, options=QUIET, rule=RULE)
    args.registration.write_text(json.dumps(data, indent=1) + '\n')
    print(json.dumps(data['beacon']))


def instance(name, track, path, data, new, old):
    """All runs on one instance, one after the other. Which of our programs starts is random."""
    ours = {'new': new, 'old': old}
    out = {}
    for m in random.Random(name).sample(sorted(ours), 2):
        out[m] = one('mip', name, path, 'native:', data['limit'], data['seed'], ours[m], QUIET)
    seconds = max(1.0, out['new']['elapsed'])
    for m in OTHERS:
        if not (track == 'facility' and m == 'cpsat'):
            out[m] = one('mip', name, path, f'base:{m}', seconds, data['seed'], new)
    return [r | dict(solver=m) for m, r in out.items()]


def run(args):
    if args.seed:
        data, value = dict(count=args.count, limit=args.limit, seed=1), args.seed
    else:
        data = json.loads(args.registration.read_text())
        changed = [f for f, h in data['files'].items() if digest(ROOT/f) != h]
        if changed or digest(args.binary) != data['binary'] or digest(args.old) != data['old_binary']:
            raise SystemExit(f'Not the registered state: {changed or "a program"}')
        with urllib.request.urlopen(f'https://api.drand.sh/{CHAIN}/public/{data["beacon"]["round"]}', timeout=30) as answer:
            beacon = json.load(answer)
        value = beacon['randomness']
        args.output.mkdir(parents=True, exist_ok=True)
        (args.output/'beacon.json').write_text(json.dumps(beacon) + '\n')
    (args.output/'instances').mkdir(parents=True, exist_ok=True)
    os.environ['OA_TREE_CHECKER'] = str(CHECKER)
    log = args.output/'runs.jsonl'
    seen = {json.loads(line)['name'] for line in log.read_text().splitlines()} if log.exists() else set()
    work = []
    for track in MAKE:
        for k in range(data['count']):
            name, text = generate(track, value, k)
            path = args.output/'instances'/f'{name}.mps'
            path.write_text(text)
            if name not in seen:
                work.append((name, track, path))
    random.Random(value).shuffle(work)
    with ProcessPoolExecutor(args.jobs) as pool, log.open('a') as out:
        for rows in pool.map(instance, *zip(*work), *([x]*len(work) for x in (data, args.binary.resolve(), args.old.resolve()))) if work else ():
            out.write(''.join(json.dumps(r) + '\n' for r in rows))
            out.flush()
    report(args)


def gap(r):
    """Checked gap in percent of the cost, infinite without a plan and a bound."""
    if r['status'] != 'ok' or r['bound'] is None:
        return float('inf')
    cost = F(r['objective'])
    return float(100*(cost - F(r['bound']))/abs(cost)) if cost else 0.0 if F(r['bound']) == 0 else float('inf')


def verdict(wins, losses):
    p = sign(wins, losses)
    return p, 'open' if p >= .01 else 'ahead' if wins > losses else 'behind'


def plans(pairs):
    cost = [[F(r['objective']) if r['status'] == 'ok' else None for r in pair] for pair in pairs]
    better = sum(a is not None and (b is None or a < b - abs(b)/10**6) for a, b in cost)
    return better, sum(b is not None and (a is None or b < a - abs(a)/10**6) for a, b in cost)


def report(args):
    rows = {}
    for r in map(json.loads, (args.output/'runs.jsonl').read_text().splitlines()):
        rows.setdefault(r['name'], {})[r['solver']] = r
    number = lambda v: f'{v:.3f} %'  # noqa: E731
    lines = ['| Problem | Instances | Mean gap, old | new | Median gap, old | new | Bounds meet, old | new | Mean seconds, old | new | gap smaller | larger | p | verdict | plan better | worse |',
             '|' + '---|'*16]
    for track in MAKE:
        pairs = [(g['new'], g['old']) for name, g in sorted(rows.items()) if name.startswith(track)]
        gaps = [(gap(a), gap(b)) for a, b in pairs]
        wins, losses = sum(a < b - 1e-4 for a, b in gaps), sum(b < a - 1e-4 for a, b in gaps)
        p, word = verdict(wins, losses)
        new, old = ([g[k] for g in gaps] for k in (0, 1))
        met = [sum(proved(r) for r in side) for side in zip(*pairs)]
        spent = [fmean(r['elapsed'] for r in side) for side in zip(*pairs)]
        better, worse = plans(pairs)
        lines.append(f'| {track} | {len(pairs)} | {number(fmean(old))} | {number(fmean(new))} | {number(median(old))} | {number(median(new))} | {met[1]} | {met[0]} '
                     f'| {spent[1]:.2f} | {spent[0]:.2f} | {wins} | {losses} | {p:.2g} | {word} | {better} | {worse} |')
    lines += ['', '| Problem | Instances | Bounds of ours meet | Other solver | Claims in the same time | only ours | only other | p | verdict | plan better | worse |', '|' + '---|'*11]
    for track in MAKE:
        for other in OTHERS:
            pairs = [(g['new'], g[other]) for name, g in sorted(rows.items()) if name.startswith(track) and other in g]
            if not pairs:
                continue
            claims = [(proved(a), proved(b)) for a, b in pairs]
            wins, losses = sum(a and not b for a, b in claims), sum(b and not a for a, b in claims)
            p, word = verdict(wins, losses)
            better, worse = plans(pairs)
            lines.append(f'| {track} | {len(pairs)} | {sum(a for a, _ in claims)} | {other} | {sum(b for _, b in claims)} | {wins} | {losses} | {p:.2g} | {word} | {better} | {worse} |')
    # A plan below a checked bound would show a fault on one of the sides.
    for name, group in rows.items():
        top = max((F(group[m]['bound']) for m in ('new', 'old') if group[m].get('bound')), default=None)
        for m, r in group.items():
            if top is not None and r['status'] == 'ok' and F(r['objective']) < top - abs(top)/10**6:
                lines.append(f'**Conflict**: {name} has a plan of {m} below our bound.')
    failed = [(r['name'], r['solver'], r['status'], r.get('message')) for g in rows.values() for r in g.values() if r['status'] in ('rejected', 'error', 'timeout')]
    print('\n'.join([*lines, '', f'Refused, failed or stopped: {failed or "none"}']))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('action', choices=('register', 'run', 'report'))
    parser.add_argument('registration', type=Path, nargs='?')
    parser.add_argument('--binary', type=Path, help='The new program')
    parser.add_argument('--old', type=Path, help='The program before the change')
    parser.add_argument('--old-commit', default='310a4bf')
    parser.add_argument('--after', help='Time with zone. The beacon round is the first one after it')
    parser.add_argument('--seed', help='For development, instead of a registration')
    parser.add_argument('--count', type=int, default=48)
    parser.add_argument('--limit', type=int, default=30)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--jobs', type=int, default=7)
    args = parser.parse_args()
    if args.action != 'report' and not (args.binary and args.old):
        parser.error('--binary and --old are needed')
    if args.action != 'register' and not args.output:
        parser.error('--output is needed')
    if args.registration is None and not (args.action == 'report' or args.seed):
        parser.error('a registration or --seed is needed')
    dict(register=register, run=run, report=report)[args.action](args)


if __name__ == '__main__':
    main()
