"""Frozen public benchmark populations and a paired retrospective of archived RSI workers."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PUBLIC = ROOT/'docs/benchmarks'
CACHE = ROOT/'artifacts/benchmarks'
sys.path.insert(0, str(HERE))
import convex
import lp
import mip
import nonconvex

SUITES = dict(lp=lp, mip=mip, convex=convex, nonconvex=nonconvex)
ENGINES = dict(lp=('v6','v9'), mip=('v8','v10'), convex=(), nonconvex=())
WALL = 10
RESERVE = .25
REPEATS = 2


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(data):
    return sha256(data).hexdigest()


def encode(data):
    return json.dumps(data, sort_keys=True, allow_nan=False, separators=(',', ':')).encode()


def unique(items):
    obj = dict(items)
    require(len(obj)==len(items), 'Duplicate JSON key')
    return obj


def decode(data):
    return json.loads(data, object_pairs_hook=unique)


def models():
    result = {}
    for family, module in SUITES.items():
        for r in module.catalog():
            key = family, r['name']
            require(key not in result and r['family'] == family, 'Repeated or misplaced model')
            n, m = int(r['variables']), int(r['constraints'])
            if family == 'lp':
                scope = 'attempt'
            elif family == 'mip':
                scope = 'attempt' if n <= 256 and m <= 512 else 'outside_dimensions'
            elif family == 'convex':
                scope = convex.eligibility(r)
            else:
                scope = 'unsupported_variables' if n > 8 else 'unassessed'
            result[key] = dict(family=family, name=r['name'], variables=n, constraints=m,
                               split='prior' if r['prior']=='1' else 'fresh',
                               sha256=r['sha256'], scope=scope)
    return result


def schedule(data):
    for repeat in range(1, REPEATS+1):
        def order(key):
            return digest(encode([repeat, *key]))
        for key in sorted(data, key=order):
            if data[key]['scope'] != 'attempt':
                continue
            engines = ENGINES[key[0]]
            reverse = (int(digest(encode(key)), 16) + repeat) % 2
            for position, engine in enumerate(engines[::-1] if reverse else engines, 1):
                yield *key, repeat, position, engine


def inventory():
    fixed = {}
    for version in ('v9', 'v10'):
        path = ROOT/f'docs/rsi-{version}/run.json'
        manifest = decode(path.read_bytes())
        for key in ('source', 'v7', 'v8', 'v9', 'v10'):
            for name, sha in manifest.get(key, {}).items():
                require(digest((ROOT/name).read_bytes())==sha, 'Changed archived worker '+name)
                fixed[name] = sha
    return fixed


def protocol(data):
    sequence = list(schedule(data))
    catalogs = {k:digest((PUBLIC/(k+'.csv')).read_bytes()) for k in SUITES}
    require(len(data)==578 and len(sequence)==444, 'Population changed')
    return dict(catalogs=catalogs, source=inventory(), schedule_sha256=digest(encode(sequence)),
                screen_sha256=digest(encode(list(data.values()))), attempts=len(sequence),
                engines=ENGINES, repetitions=REPEATS, wall_s=WALL, reserve_s=RESERVE, threads=1,
                independent_point_tolerance=1e-6,
                purpose='Retrospective of archived RSI releases. No new optimization or official rank.',
                primary='Previously unused public models in each family. Count checked points and '
                        'exact optima on both runs. Compare worst upper and weakest lower endpoints. '
                        'Keep all dimension exclusions, timeouts and rejected evidence in the denominator.',
                regression='Prior development and evaluation models are separate, including MAT aliases.',
                scope='All 98 Netlib LPs. MIPLIB 2017 Benchmark v2 with its 240 entries, 13 attempted '
                      'within the 256-column, 512-row MIP reader cap. No claims for screened models. '
                      'Convex QP and nonconvex continuous QPLIB are dimension screens only.',
                controls='No synthetic cases. No peer runs. No tuning, no reference values or warm starts. '
                         'Serial fresh processes with reversed solver order. External replay outside wall time. '
                         'Input counts and solver statuses are not evidence of optimality.')


def frozen():
    data = models()
    require(encode(protocol(data))+b'\n' == (PUBLIC/'protocol.json').read_bytes(),
            'Public protocol has changed')
    return data


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--freeze', action='store_true')
    group.add_argument('--check', action='store_true')
    group.add_argument('--fetch', action='store_true')
    group.add_argument('--verify', action='store_true')
    parser.add_argument('--cache', type=Path, default=CACHE)
    args = parser.parse_args()
    if args.freeze:
        with (PUBLIC/'protocol.json').open('xb') as out:
            out.write(encode(protocol(models()))+b'\n')
    data = frozen()
    for family, module in SUITES.items():
        rows = [m for m in data.values() if m['family']==family]
        if args.fetch or args.verify:
            paths = module.originals(args.cache/family, fetch=args.fetch)
            require(set(paths)=={r['name'] for r in rows}, 'Incomplete cache')
        print(family, len(rows), 'entries,', sum(m['split']=='prior' for m in rows), 'prior,',
              sum(m['scope']=='attempt' for m in rows), 'scheduled')
