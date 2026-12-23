"""Development inputs of the final tracks, checked against the frozen catalog.

Only the input bytes are authenticated here. Publisher reference tables change
over time, so references come from the catalog and its recorded corrections. They
are for reports and must not reach a solver.
"""
import argparse
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import re
from zipfile import ZipFile

from tools.benchmarks import final_catalog as c
from tools.benchmarks.final_corrections import corrected

INPUTS = c.ROOT/'artifacts/tracks/inputs'
# Scenario of the native solver for every track of the final protocol.
SCENARIO = {'tsp': 'tsp', 'cvrp': 'cvrp', 'scheduling': 'rcpsp', 'qplib': 'qplib', 'convex-qp': 'convex',
            'lp': 'convex', 'milp': 'mip', 'knapsack': 'mip', 'assignment': 'mip', 'facility': 'mip',
            'set-cover': 'mip'}


def natural(name):
    return [int(s) if s.isdigit() else s for s in re.split(r'(\d+)', name)]


def _raw(track, download):
    """(name, bytes) in any order. Every byte string is checked by the caller."""
    if track == 'scheduling':
        from tools.benchmarks import final_schedule as f
        for suite in f.COUNTS:
            with ZipFile(BytesIO(f._source(suite.removeprefix('psplib-') + '.sm.zip', download))) as z:
                for member in z.namelist():
                    yield member.removesuffix('.sm'), z.read(member)
    elif track == 'cvrp':
        from tools.benchmarks.cvrp import catalog as x
        for name, path in x.originals(fetch=download).items():
            yield name, path.read_bytes()
    elif track == 'tsp':
        from tools.benchmarks import final_routes as f
        for row, data in f.iter_models(download, suites=[f.TSP]):
            yield row['name'], data
    elif track in ('convex-qp', 'qplib'):
        from tools.benchmarks import final_qp as f
        for row, data in f.iter_models(download, suites=[f.MAROS if track == 'convex-qp' else 'qplib']):
            yield row['name'], data
    else:
        from tools.benchmarks.final_linear import stage
        from tempfile import TemporaryDirectory
        for row, source in c.sources(track):
            if isinstance(source, Path):
                with TemporaryDirectory() as td:
                    stage(row, source, Path(td)/'x')
                    yield row['name'], (Path(td)/'x').read_bytes()
            else:
                yield row['name'], source


def prepare(track, download=False):
    """Extract the inputs of a track once. XML100 is left out of development."""
    rows = {r['name']: r for r in c.catalog(track) if r['suite'] != 'cvrplib-xml100'}
    folder = INPUTS/track
    folder.mkdir(parents=True, exist_ok=True)
    found = 0
    for name, data in _raw(track, download):
        row = rows[name]
        if sha256(data).hexdigest() != row['sha256']:
            raise ValueError('Input differs from the catalog: ' + name)
        path = folder/f'{name}.{row["format"]}'
        if not path.exists():
            temp = path.with_suffix('.tmp')
            temp.write_bytes(data)
            temp.rename(path)
        found += 1
    if found != len(rows):
        raise ValueError(f'{track}: {found} of {len(rows)} inputs')
    return found


def cases(track, names=None):
    """Catalog rows with their local input path, smallest file first unless names are given."""
    rows = {r['name']: dict(r, path=INPUTS/track/f'{r["name"]}.{r["format"]}')
            for r in corrected(c.catalog(track)) if r['suite'] != 'cvrplib-xml100'}
    if names:
        return [rows[n] for n in names]
    return sorted(rows.values(), key=lambda r: (int(r['bytes']), natural(r['name'])))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('tracks', nargs='+', choices=sorted(SCENARIO))
    parser.add_argument('--download', action='store_true')
    args = parser.parse_args()
    for track in args.tracks:
        print(track, prepare(track, args.download), 'inputs ready')
