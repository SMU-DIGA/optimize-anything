"""Replay the frozen RSI v4 control. This checks semantics, never timing."""
from argparse import Namespace
import csv
from pathlib import Path
from tempfile import TemporaryDirectory

import run
from direct import CORPUS
from registry import HASH


SOLVER = 'v4-oa-solver-lab'
CHECKER = 'oa-check-all'
# Hash the three source inventories, independent of host and compiler. The
# published build and a rebuild with normalized patch whitespace agree here.
SOURCES = 'f5947b466847fc68e97e4b0ba8e8cb53ace315aa170737c8cfe5ecf3fd6e2c2b'
ORIGINAL_PATCH = '4ac6872edc6d56457ce8517709f4d21bd924405c48935788b3953372108ed921'
SEMANTICS = '981fe5b316ef555af06bef99bd3c0dab14a3dbd6fd9f18d793473ce9d7eabd4b'
SHARED = ('split', 'name', 'family', 'claim', 'checked_objective', 'reference_error')
DIRECT = ('sense', 'absolute_gap', 'semantic_sha256')


def _published():
    """Start with the first nine-repeat v4 candidate. Join missing fields
    from the corresponding v4 lab comparison, checking agreement first.
    """
    def read(filename, **match):
        with (run.ROOT / 'docs' / filename).open(newline='') as f:
            return [row for row in csv.DictReader(f) if all(row.get(k) == v for k, v in match.items())]

    search = read('rsi-search-v4.csv', run='1', solver='candidate')
    direct = read('rsi-defaults-v4.csv', build='1', stage='v4', entry='oa-solver-lab')
    if len(search) != 45 or len(direct) != 45:
        raise ValueError('Expected both published v4 panels of 45 cases')
    rows = []
    for first, other in zip(search, direct):
        if any(first.get(k) != other.get(k) for k in SHARED):
            raise ValueError('Published v4 panels disagree')
        reasons = first.get('reported_termination', '').split('|')
        if len(reasons) != 9 or len(set(reasons)) != 1:
            raise ValueError('Inconsistent published v4 termination')
        rows.append({**{k: first.get(k) or None for k in (*SHARED, 'reference_minimum')},
                     **{k: other.get(k) or None for k in DIRECT},
                     'reported_termination': reasons[0]})
    if run.manifest_digest(rows) != SEMANTICS:
        raise ValueError('Published v4 semantics changed')
    return rows


def _report(binaries, manifest_sha256, rows):
    report = dict(version='v4', rule='dantzig', corpus_sha256=CORPUS, sources_sha256=SOURCES,
                  binaries=binaries, manifest_sha256=manifest_sha256, rows=rows)
    return dict(report, report_sha256=run.manifest_digest(report))


def verify_control(data):
    """Offline comparison with the two committed tables. The digest detects
    corruption. Only run_control checks executable bytes and replays proofs.
    """
    if not isinstance(data, dict):
        raise ValueError('Missing v4 control')
    binaries, manifest = data.get('binaries'), data.get('manifest_sha256')
    if (not isinstance(binaries, dict) or set(binaries) != {SOLVER, CHECKER} or
            not all(isinstance(v, str) and HASH.fullmatch(v) for v in (manifest, *binaries.values())) or
            binaries[SOLVER] == binaries[CHECKER]):
        raise ValueError('Invalid v4 build digests')
    expected = _published()
    rows = data.get('rows')
    if not isinstance(rows, list) or len(rows) != len(expected):
        raise ValueError('Expected all 45 control results in order')
    for old, new in zip(expected, rows):
        if old != new:
            raise ValueError(f"Control differs from published v4 on {old['name']}")
    if data != _report(binaries, manifest, expected):
        raise ValueError('Changed v4 control settings or digest')


def _build(build):
    path = build / 'manifest.json'
    digest = run.digest(path)
    meta = run.decode_json(path.read_bytes())
    if (not isinstance(meta, dict) or meta.get('version') != 'v4' or
            not isinstance(meta.get('binaries'), dict) or not isinstance(meta.get('defaults'), dict) or
            run.manifest_digest({k: meta.get(k) for k in ('original', 'baseline', 'candidate')}) != SOURCES):
        raise ValueError('Expected a frozen v4 --with-defaults build')
    patches = Path(__file__).with_name('candidates')
    for version, key in enumerate(('v1_patch_sha256', 'v2_patch_sha256', 'baseline_patch_sha256', 'patch_sha256'), 1):
        if version == 4 and meta.get(key) == ORIGINAL_PATCH:
            continue
        if meta.get(key) != run.digest(patches / f'search-v{version}.patch'):
            raise ValueError(f'Unexpected v{version} patch in control manifest')
    binaries = {SOLVER: meta['defaults'].get(SOLVER), CHECKER: meta['binaries'].get(CHECKER)}
    if binaries[SOLVER] != meta['binaries'].get('candidate') or binaries[SOLVER] == binaries[CHECKER]:
        raise ValueError('Unexpected v4 candidate or checker digest')
    protected = {str(path): digest, **{str(build / k): v for k, v in binaries.items()}}
    run.assert_unchanged(protected)
    return binaries, digest, protected


def run_control(build: Path, cache: Path):
    """Use the original checker and Dantzig rule, one solve per frozen input."""
    build = build.resolve()
    binaries, digest, protected = _build(build)
    args = Namespace(corpus='combined', cases_per_split=None, benchmark_cache=cache.resolve(),
                     repeats=1, timeout=30)
    cases, manifest = run.select_cases(args)
    inputs = cases['train'] + cases['holdout']
    if run.manifest_digest(manifest) != CORPUS or len(inputs) != 45:
        raise ValueError('Changed v4 combined corpus')
    solver = dict(command=[str(build / SOLVER), '--rule', 'dantzig'], files={})
    with TemporaryDirectory() as temp:
        work = Path(temp).resolve()
        run.freeze_split(work / 'cases', inputs, protected)
        result = run.evaluate(solver, inputs, build / CHECKER, protected, work, args)
        run.assert_unchanged(protected)
    if not result['eligible']:
        raise ValueError(f"Rejected v4 control: {result['rejection']}")
    rows = []
    for spec, row in zip(manifest, result['cases'], strict=True):
        rows.append(dict(split=spec['split'], semantic_sha256=spec['semantic_sha256'],
                         name=row['name'], family=row['family'], claim=row['claim'], sense=row['sense'],
                         checked_objective=row['checked_objective'], absolute_gap=row['absolute_gap'],
                         reference_minimum=row.get('reference_minimum'), reference_error=row.get('reference_error'),
                         reported_termination=row['reported_termination'][0]))
    data = _report(binaries, digest, rows)
    verify_control(data)
    return data
