"""One development table over all tracks with file inputs, on a random sample fixed by its seed.

Methods run at default settings, one process and one thread each. A gap is
measured to the better of the reference and the best checked value of the run.
MILP leaves out the models that were used while the native methods were written.
The other tracks have no such set: their methods were tuned on the same libraries.

    nice python3 -m tools.tracks.compare --time 10 --jobs 16 --output artifacts/tracks/compare/t10.jsonl
"""
import argparse
from concurrent.futures import ProcessPoolExecutor
from fractions import Fraction as F
import json
from pathlib import Path
from random import Random
from statistics import median

from . import run
from .data import cases

PLAN = {
    'tsp': (12, 'native:,base:lkh,base:ortools'),
    'cvrp': (12, 'native:,base:pyvrp,base:ortools'),
    'scheduling': (20, 'native:,base:cpsat'),
    'qplib': (24, 'native:,base:scip,base:cpsat,base:highs'),
    'convex-qp': (20, 'native:,base:highs,base:osqp,base:clarabel,base:piqp'),
    'lp': (20, 'native:,base:highs,base:highs-ipm,base:clarabel,base:piqp'),
    'milp': (36, 'native:,base:highs,base:scip,base:cpsat'),
    'knapsack': (12, 'native:,base:highs,base:scip,base:cpsat'),
    'assignment': (12, 'native:,base:highs,base:scip,base:cpsat'),
    'facility': (8, 'native:,base:highs,base:scip'),
    'set-cover': (14, 'native:,base:highs,base:scip,base:cpsat'),
}
SEEN = set('''CMS750_4 traininstance2 neos-873061 piperout-08 neos-662469 supportcase10 sing44 thor50dday co-100
neos-2657525-crna neos-950242 uccase9 uccase12 neos-848589 cbs-cta neos-4722843-widden rocII-5-11 rd-rplusc-21 roll3000
b1c1s1 glass4 bnatt400 50v-10 air05 binkar10_1 csched007 drayage-100-23 exp-1-500-5-5 gmu-35-40 h80x6320d mas76 mc11
mik-250-20-75-4 neos-1122047 neos-911970 neos17 neos5 p200x1188c pk1 rail507 swath1 timtab1 tr12-30 supportcase33
physiciansched6-2 trento1 irp rocI-4-11 neos-3216931-puriri leo1 leo2 square47'''.split())


def sample(track, count, seed, spent=()):
    """Inputs of a seed. A model of an earlier sample, given by its seed, is no longer unseen and can be left out."""
    if spent:
        used = {r['name'] for s in spent for r in sample(track, count, s)}
        rows = [r for r in cases(track) if r['name'] not in used and (track != 'milp' or r['name'] not in SEEN)
                and r['reference_kind'] != 'infeasible']
        return Random(f'{seed}/{track}').sample(rows, count)
    rows = [r for r in cases(track) if track != 'milp' or r['name'] not in SEEN and r['reference_kind'] != 'infeasible']
    return Random(f'{seed}/{track}').sample(rows, count)


def gaps(records):
    """Gap in percent by (name, method) of every counted point, and the points that beat a proven bound."""
    out, bad = {}, set()
    for name in {r['name'] for r in records}:
        group = [r for r in records if r['name'] == name]
        beyond = {group[k]['method'] for k in run.beyond(group)}
        bad |= {(name, m) for m in beyond}
        sign = 1 if group[0]['sense'] == 'min' else -1
        value = {r['method']: sign*F(r['objective']) for r in group
                 if r['status'] == 'ok' and r.get('objective') is not None and r['method'] not in beyond}
        best = min([*value.values(), *([sign*F(group[0]['reference'])] if group[0]['reference'] else [])], default=None)
        out |= {(name, m): float(100*(v - best)/max(1, abs(best))) for m, v in value.items()}
    return out, bad


def summary(track, records):
    gap, bad = gaps(records)
    methods = list(dict.fromkeys(r['method'] for r in records))
    names = {r['name'] for r in records}
    print(f'\n{track}, {len(names)} inputs')
    print(f'{"":18}{"points":>8}{"best":>8}{"<=0.01%":>9}{"<=1%":>7}{"median gap":>12}{"beyond":>8}  native better/worse/same')
    for m in methods:
        mine = {n: g for (n, k), g in gap.items() if k == m}
        best = sum(g <= 1e-4 + min(v for (a, _), v in gap.items() if a == n) for n, g in mine.items())
        # A missing point counts as an infinite gap.
        middle = median([mine.get(n, float('inf')) for n in names])
        ours, inf = {n: g for (n, k), g in gap.items() if k == 'native:'}, float('inf')
        pairs = [(ours.get(n, inf), mine.get(n, inf)) for n in names]
        better, worse = sum(b > a + 1e-4 for a, b in pairs), sum(a > b + 1e-4 for a, b in pairs)
        duel = '' if m == 'native:' else f'{better}/{worse}/{len(names) - better - worse}'
        print(f'{m:18}{len(mine):8}{best:8}{sum(g <= .01 for g in mine.values()):9}{sum(g <= 1 for g in mine.values()):7}'
              f'{middle:11.3f}%{sum(k == m for _, k in bad):8}  {duel:>24}')


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--tracks', default=','.join(PLAN))
    parser.add_argument('--time', type=float, default=10)
    parser.add_argument('--seed', type=int, default=20261223)
    parser.add_argument('--spent', type=int, nargs='*', default=(), help='Seeds of earlier samples to leave out')
    parser.add_argument('--jobs', type=int, default=8)
    parser.add_argument('--binary', type=Path, default=run.BINARY)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    tracks = args.tracks.split(',')
    with ProcessPoolExecutor(args.jobs) as pool, args.output.open('w') as stream:
        jobs = {t: [pool.submit(run.one, t, row, m, args.time, 7, args.binary)
                    for row in sample(t, PLAN[t][0], args.seed, args.spent) for m in PLAN[t][1].split(',')] for t in tracks}
        for t in tracks:
            records = [j.result() for j in jobs[t]]
            stream.writelines(json.dumps(r) + '\n' for r in records)
            stream.flush()
            summary(t, records)


if __name__ == '__main__':
    main()
