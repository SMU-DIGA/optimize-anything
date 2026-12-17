"""One frozen, size-independent definition of each final RSI population."""
from collections import Counter
import csv
from decimal import Decimal
from importlib import import_module
from io import StringIO
import json
from pathlib import Path
import re

from .peers import digest, encode, require

ROOT = Path(__file__).resolve().parents[2]
PUBLIC = ROOT/'docs/benchmarks/final'
FIELDS = 'family,suite,name,format,sense,reference_kind,reference,sha256,bytes,source'.split(',')
VERSION = 'rsi-final-3'
PINS = {
    'linear': '056aa91e435a67c71bea1a5baa687de36e5e8a53434d131aa10fcdd577bc388b',
    'or': '21b53522ee68c6818a52d98bb6bc1aa58c8652f678ca7906f0f93af353c32cf1',
    'qp': '522dc95e3a380eb97879da68dddd52dd09d2542bc2c0591c3440e813644e2150',
    'routes': '0f7e3b456da44405715af808dfaf961e3758ebc9e88d6dc8f5a4d9ac4a50120a',
    'schedule': '9e7e1ba258e0a4289f6b93d83b3c37fbfb5228de5747a1be310202e6a390db9a',
    'bbob': '200691e8fd32cc789b92729cecabb126ae7379820ca9b159ecdc84745ce30035',
}
# The track is fixed by the claim. There is no public final-report option
# for a release version to supply its own list, size test or successful subset.
TRACKS = {
    'lp': ('linear', {'netlib':98}),
    'milp': ('linear', {'miplib2017':240}),
    'knapsack': ('or', {'or-mknapcb':270,'or-mknap1':7,'or-mknap2':48}),
    'assignment': ('or', {'or-gap':60,'or-gap-min':24}),
    'facility': ('or', {'or-cap':49}),
    'set-cover': ('or', {'or-scp':80,'or-rail':7}),
    'convex-qp': ('qp', {'maros-meszaros':138}),
    'qplib': ('qp', {'qplib':453}),
    'tsp': ('routes', {'tsplib95-tsp':111}),
    'cvrp': ('routes', {'cvrplib-x':100,'cvrplib-xml100':10000}),
    'scheduling': ('schedule', {'psplib-j30':480,'psplib-j60':480,'psplib-j90':480,'psplib-j120':600}),
    'bbob': ('bbob', {'coco-bbob':2160}),
}
# The public ranking each track is read against, and how far the track is from it.
# same: the ranking's own instances. partial: a shared library under other limits or
# splits. none: no maintained ranking. A track never inherits a rank from its board.
PLATO = 'https://plato.asu.edu/'
BOARDS = {
    'lp': ('Mittelmann LPopt', PLATO+'ftp/lpopt.html', 'none',
           'The board uses 65 larger models, a 15,000 s limit and shifted geometric means. Netlib only checks correctness.'),
    'milp': ('Mittelmann MILP on MIPLIB 2017', PLATO+'ftp/milp.html', 'same',
             'The board allows 2 hours on 12 threads and ranks by shifted geometric mean time and solved counts.'),
    'knapsack': None, 'assignment': None, 'facility': None, 'set-cover': None,
    'convex-qp': ('Mittelmann convex QP', PLATO+'bench.html', 'partial',
                  'Instance overlap with the board is unchecked.'),
    'qplib': ('Mittelmann QPLIB tables', PLATO+'bench.html', 'partial',
              'The board ranks QUBO, binary, discrete, continuous non-convex and convex models in separate tables.'),
    'tsp': ('Mittelmann TSPLIB', PLATO+'bench.html', 'partial',
            'The board compares Concorde, Hexaly and LKH. Report the distance from each published optimum.'),
    'cvrp': ('CVRPLIB best known solutions', 'https://galgos.inf.puc-rio.br/cvrplib/en/instances', 'partial',
             'Report the distance from each best known cost. Larger sets and the Mittelmann CVRP table are outside this track.'),
    'scheduling': ('PSPLIB best known makespans', 'https://www.om-db.wi.tum.de/psplib/', 'partial',
                   'Published heuristic comparisons stop after 1,000, 5,000 or 50,000 schedules, without a time limit.'),
    'bbob': ('COCO data archive', 'https://coco-platform.org/', 'partial',
             'COCO measures evaluations until each target is hit and sets no budget. A final-target count alone cannot enter the archive.'),
}
UNCOVERED = ['Mittelmann LPfeas and network LP', 'MILP feasibility, infeasibility detection and pathological cases',
             'SOCP, SDP and MISOCP', 'AMPL-NLP', 'MINLP', 'MPEC', 'ATSP']
MPS = tuple(t for t,(source,_) in TRACKS.items() if source in ('linear','or'))
COUNTS = {s:n for _,suites in TRACKS.values() for s,n in suites.items()}
SIZE = sum(COUNTS.values())
KINDS = {'optimal','rounded_optimum','numerical','feasible','lower_bound','upper_bound'}
STATES = {'infeasible','unbounded','unknown'}


def validate(rows, counts):
    require(Counter(r['suite'] for r in rows)==counts,'Incorrect benchmark denominator')
    require(len({(r['suite'],r['name']) for r in rows})==len(rows),'Duplicate benchmark key')
    for r in rows:
        require(list(r)==FIELDS and r['name'] and r['family'] and r['sense'] in ('min','max')
                and re.fullmatch('[a-z0-9]+', r['format'])
                and re.fullmatch('[0-9a-f]{64}',r['sha256']) and int(r['bytes'])>0
                and r['source'].startswith('https://'),'Invalid entry '+r['name'])
        kind = r['reference_kind']
        require((kind in STATES and not r['reference']) or
                (kind in KINDS and r['reference'] and Decimal(r['reference']).is_finite()),
                'Invalid reference '+r['name'])


def catalog(track='all', root=PUBLIC):
    require(track=='all' or track in TRACKS,'Unknown final track')
    counts = COUNTS if track=='all' else TRACKS[track][1]
    rows = []
    for source in (PINS if track=='all' else [TRACKS[track][0]]):
        raw = (root/(source+'.csv')).read_bytes()
        require(digest(raw)==PINS[source],'Changed final roster '+source)
        reader = csv.DictReader(StringIO(raw.decode('utf-8')))
        require(reader.fieldnames==FIELDS,'Changed columns')
        rows.extend(r for r in reader if track=='all' or r['suite'] in counts)
    validate(rows,counts)
    return rows


def protocol(rows):
    """The census counts named tasks. Never pool results across problem types."""
    validate(rows,COUNTS)
    from . import final_report as report, final_runner as runner
    tracks = {}
    for name,(source,suites) in TRACKS.items():
        members = [r for r in rows if r['suite'] in suites]
        board = BOARDS[name]
        tracks[name] = dict(manifest=source+'.csv',suites=suites, models=len(members),
                            population_sha256=digest(encode(members)),
                            formats=sorted({r['format'] for r in members}),
                            references=dict(Counter(r['reference_kind'] for r in members)),
                            input_bytes=sum(int(r['bytes']) for r in members),
                            adapter='paired-mps' if name in MPS else 'external',
                            leaderboard=board and dict(zip(('name','url','instances','differs'),board)))
        classes = Counter(r['family'] for r in members)
        if len(classes) > 1:
            # Mixed model classes inside one library are ranked separately in public tables.
            tracks[name]['classes'] = dict(classes)
    return dict(version=VERSION, frozen='2026-12-17', models=len(rows), suites=len(COUNTS),
                tracks=tracks, sha256={k+'.csv':v for k,v in PINS.items()},
                uncovered=UNCOVERED,
                metrics=dict(
                    reference='Signed (U-R)/max(1,|R|) from the worse objective U to the listed value R, with or without a bound. Count models within 1% and 10% of all listed values.',
                    time=f'Shifted geometric mean of charged time, shift {report.SHIFT//10**9} s. Charge each model the mean of its runs. Every run without an optimum or infeasibility claim costs the limit.',
                    deadlines=f'Models finished in both runs within {", ".join(str(d/10**9).rstrip("0").rstrip(".") for d in report.DEADLINES)} s, up to the limit. Read the growth per step as the trend beyond the limit.',
                    objectives='Lower worse-run objective per model, ties within 1e-6 relative. One-sided and missing plans are counted apart.',
                    limits='A short limit ranks solvers by early progress. Counts are not comparable with any published table.'),
                rules=dict(development='Sampled results are diagnostic only.',
                           population='Every listed identifier, including aliases. No filters by size, format, reference, exposure or outcome.',
                           unit='A named task, never a seed or a run. Report each suite separately. No pooled ranking.',
                           results='Require two cold attempts per model and engine, even on timeout or unsupported inputs.',
                           quality='Use the worse objective and weaker bound across repeats. Count plans, bounds, 1% gaps, optimal and infeasible separately.',
                           references='Post-run only. Keep conflicts visible. A reference match cannot certify an optimum.',
                           scope='Only the complete track can support a track result. Named solver comparisons require identical coverage and limits.',
                           eligibility='Full coverage is necessary. Independent evidence validation is also required before reporting performance.',
                           common='No time comparison on successes alone. Charge failures the cap for capped time. Give the denominator for every conditional metric.'),
                mps=dict(engines=['oa','highs'],highs='1.10.0',repeats=2,threads=1,queues=2,
                         wall_seconds=runner.WALL,highs_exit_reserve_seconds=0.25,
                         tiers=runner.TIERS,schema=runner.SCHEMA,
                         checkpoint='A stopped HiGHS run keeps the last incumbent it reported before its deadline. The run stays unfinished and is charged the limit.',
                         clock='Cold process through exit, including reading and export. Separate replay outside the clock.',
                         proof='Require fresh verification against the exact model. HiGHS reports numerical results.'),
                other=dict(repeats=2,wall_seconds=runner.WALL,threads=1,
                           bbob='COCO 2.8.2 bbob default instances, 100 times dimension calls per attempt. Count final-target hits separately.',
                           adapter='Export a complete queue. A coverage audit alone never certifies a solver result.'))


def formatted(obj):
    return (json.dumps(obj,ensure_ascii=False,allow_nan=False,indent=2,sort_keys=True)+'\n').encode()


def check():
    rows = catalog()
    standard = protocol(rows)
    require((PUBLIC/'protocol.json').read_bytes()==formatted(standard),'Stale final protocol')
    from . import final_runner as runner
    limits = standard['mps']
    require((limits['highs'],limits['repeats'],limits['wall_seconds'],limits['queues'])==
            (runner.HIGHS,runner.REPEATS,runner.WALL,runner.QUEUES) and
            limits['tiers']==runner.TIERS and set(BOARDS)==set(TRACKS) and
            standard['other']['repeats']==runner.REPEATS and standard['other']['wall_seconds']==runner.WALL,
            'Execution budget differs from frozen protocol')
    from .final_bbob import descriptors
    require([r for r,_ in descriptors()]==catalog('bbob'),'Changed COCO descriptors')
    return standard


def sources(track, download=False):
    """Validate the original roster and stream at most one problem per yield."""
    rows = catalog(track)
    expected = {(r['suite'],r['name']):r for r in rows}
    groups = PINS if track=='all' else (TRACKS[track][0],)
    for group in groups:
        provider = import_module('.final_'+group,__package__)
        options = {} if track=='all' else {'suites':tuple(TRACKS[track][1])}
        if group == 'linear':
            data = provider.inputs(download,**options)
        elif group == 'bbob':
            data = provider.iter_models(download)
        else:
            data = provider.iter_models(download,**options)
        for r,src in data:
            key = r['suite'],r['name']
            require(expected.pop(key,None)==r,'Unexpected or stale model '+str(key))
            if isinstance(src,bytes):
                require(len(src)==int(r['bytes']) and digest(src)==r['sha256'],'Input changed '+str(key))
            else:
                require(group=='linear' and isinstance(src,Path),'Unknown input stream type')
            yield r,src
    require(not expected,'Missing input files')


def verify(track,download=False):
    count = Counter()
    for row,_ in sources(track,download):
        count[row['suite']] += 1
    require(count==(COUNTS if track=='all' else TRACKS[track][1]),'Incomplete inputs')
    return count
