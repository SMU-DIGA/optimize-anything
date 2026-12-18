"""Small MPS diagnostics drawn from the frozen final catalogs.

The linear cases span outcomes in netlib-v57-30s.csv and miplib-v57-30s.csv.
The OR-Library cases span input structures and all eight suites. Selection
uses no candidate outcomes. These public cases are for development only.

Run python3 -S -m tools.benchmarks.feedback_mps prepare once to fetch
only missing files. Use verify for offline checks against the same digests.
"""
import argparse
import gzip
from pathlib import Path
from tempfile import TemporaryDirectory

from . import final_catalog, final_or, lp, mip
from .peers import digest, require


SELECTION = {
    'lp': {
        'afiro': 'Check a small LP for which v57 proved optimality quickly.',
        'standgub': 'Check exact optimality with no listed reference value.',
        'stocfor3': 'Recover an LP certificate where v57 made no claim in either run.',
    },
    'milp': {
        'ex9': 'Preserve the integer optimum proved by v57 using matching structure.',
        'neos859080': 'Preserve the exact infeasibility proof from v57.',
        'binkar10_1': 'Seek a bound where v57 had only a feasible point.',
        'drayage-25-23': 'Reduce a certified gap where v57 missed the reference by over 10%.',
        'neos-3083819-nubu': 'Find a feasible point where v57 produced only a lower bound.',
        'neos-4300652-rahue': 'Track a reader rejection in v57 below the file size limit.',
    },
    'knapsack': {
        'mknap1-1': 'Check the six-item problem with ten resource constraints.',
        'mknap2-WEISH13': 'Test the classic fifty-item packing problem with five capacities.',
        'mknapcb1-11': 'Test half-capacity packing of 100 items with a feasible reference.',
    },
    'assignment': {
        'gap1-1': 'Maximize profit on fifteen jobs using the negated objective.',
        'gapd-1': 'Minimize cost on 100 jobs with no listed reference value.',
    },
    'facility': {
        'cap41': 'Test fractional shipments with sixteen warehouse opening decisions.',
        'cap131': 'Increase to fifty candidate warehouses for fifty customers.',
    },
    'set-cover': {
        'scp41': 'Test a 200-row covering problem with a published optimum.',
        'rail516': 'Exercise sparse railway covering with 47,311 columns.',
    },
}


def _selected():
    for track, reasons in SELECTION.items():
        roster = {r['name']: r for r in final_catalog.catalog(track)}
        for name, reason in reasons.items():
            row = roster[name]
            fields = ('suite', 'name', 'sha256', 'sense', 'reference_kind', 'reference', 'format')
            yield dict(track=track, reason=reason, **{k: row[k] for k in fields}), row


def cases():
    """Read the committed rosters only, without touching the input cache."""
    return [case for case, _ in _selected()]


def _checked(row, raw):
    require(len(raw) == int(row['bytes']) and digest(raw) == row['sha256'],
            'Changed MPS input ' + row['name'])
    return raw


def _linear(row, download):
    name, suite = row['name'], row['suite']
    if suite == 'netlib':
        path = lp.CACHE / (name + '.mps')
        url = row['source']
    else:
        path = mip.CACHE / (name + '.mps.gz')
        url = mip.HOST + 'WebData/instances/' + path.name

    def read(source):
        with (gzip.open if source.suffix == '.gz' else open)(source, 'rb') as stream:
            return _checked(row, stream.read(int(row['bytes']) + 1))

    if not download or path.exists():
        return read(path)
    # Check the exact decompressed MPS from the individual mirror before
    # exposing it in the shared cache. MIPLIB keeps its gzip container.
    path.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=path.parent) as tmp:
        source = lp.cached(Path(tmp) / Path(url).name, url, fetch=True)
        raw = read(source)
        if suite == 'netlib':
            source = Path(tmp) / path.name
            source.write_bytes(raw)
        path.hardlink_to(source)
        return raw


def _read(row, download=False):
    suite, name = row['suite'], row['name']
    if suite in ('netlib', 'miplib2017'):
        return _linear(row, download)
    # Convert only the relevant source file, including its pinned reference
    # table. In particular, avoid expanding the other six railway models.
    key = Path(row['source']).stem
    if download:
        final_or._source(key, download=True)
        if suite in final_or.AUX:
            final_or._source(final_or.AUX[suite], download=True)
    for actual, raw in final_or._convert(suite, key, final_or._references(suite)):
        if actual['name'] == name:
            require(actual == row, 'Changed OR-Library conversion for ' + name)
            return _checked(row, raw)
    raise ValueError('Missing OR-Library input ' + name)


def prepare(download=True):
    """Verify the panel, optionally fetching missing source files first."""
    rows = [row for _, row in _selected()]
    for row in rows:
        _read(row, download=download)
    return len(rows)


def stage(cases, directory):
    """Stage selected inputs offline under their uncompressed MPS digests."""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    selected = {case['sha256']: (case, row) for case, row in _selected()}
    for case in cases:
        expected, row = selected.pop(case['sha256'], (None, None))
        require(case == expected, 'Unknown, duplicate or modified MPS case')
        dest = directory / (row['sha256'] + '.mps')
        raw = _read(row)
        with dest.open('xb') as output:
            output.write(raw)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=('prepare', 'verify'))
    args = parser.parse_args()
    print('Verified', prepare(download=args.command == 'prepare'), 'MPS development inputs.')
