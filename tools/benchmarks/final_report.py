"""Rebuild a paired result only from a complete ordered journal and verified evidence.

Counts follow the frozen rules. Three post-run measures make a short limit
comparable with public solver rankings: distance from the listed reference
objective, the shifted geometric mean of charged time and the number of
models finished by each deadline.
"""
from collections import Counter
from contextlib import contextmanager
import csv
from fractions import Fraction as F
import gzip
from io import StringIO
import lzma
from math import exp, fsum, log
from pathlib import Path
import re
import sys

from . import final_catalog as c, final_runner as runner
from .final_corrections import corrected
from .peers import decode, digest, encode, require

MODEL_LIMIT = 64 * 1024**2
NETLIB = c.PUBLIC/'netlib.jsonl.xz'
ARCHIVE_SHA = '362579b2e2d46740475855dca9df54ea6598c5c12dafb7134552023abc254b99'
MIPLIB_ARCHIVES = {
    'v57': 'a211a8914b62d9ef2d2c9d8c1825a9e0d0fdb007e32f533672698f3151399c88',
    'v56-package': '1debe8abe3aa841d29a34636039b09b599df9ef0539224151b80da6c78194fbe',
    'v56': '3ffc8ab008e503295cbddcc6762d9e4fbe817c3d616e2085c43aaf2595fa5194',
    'v55': '2a7e1827315441fc9667fc586e07b3810e13b1d04eb20a98c76bc1104e93936e',
}
# Complete runs at the standard limit, by published name: track and archive digest.
STANDARD = {
    'netlib-v60-30s': ('lp', 'b9e36759edf45d8d4092caec0a9198cccdadf660f22de0fc598b55e042a7c869'),
    'netlib-v59-30s': ('lp', '23f9d3e5f8b007bde393103d6f0d6c9e3f927376cc9d5d0123b76542f6e4519b'),
    'netlib-v57-30s': ('lp', '0fd357ae71544e02aa483eabac9f7b30e9b51cc7cf3dd495af1123e6f84b52f7'),
    'miplib-v57-30s': ('milp', '3b9a2186d29f4b3a1f13488110943a230607be8ef558499aca7525d743c6a616'),
}
FIELDS = set('suite name sha256 engine repeat status objective bound proof elapsed_ns'.split())
ENGINES = ('oa','highs')
CAP = runner.WALL * 10**9
TOL = F(1,10**6)
# The shift and the charge for unfinished models follow the Mittelmann tables.
SHIFT = 10 * 10**9
DEADLINES = (10**8, 10**9, 10**10, 3 * 10**10)
VALUES = {'optimal','rounded_optimum','numerical','feasible','upper_bound'}
LATE = {'wall_limit','checkpoint'}
OPT = {'exact_integer_optimal','exact_optimal','optimal'}
INF = {'exact_infeasible','infeasible'}
PROOFS = {'exact_integer_optimal':(True,True), 'exact_optimal':(True,True),
          'exact_feasible':(True,False), 'certified_lower_bound':(False,True),
          'certified_global_gap':(True,True), 'exact_infeasible':(False,False)}
FAILURES = {'oa':{'error','wall_limit','unsupported_size','rejected','no_claim','invalid_proof'},
            'highs':{'error','wall_limit','import_error'}}


def record(fh):
    line = fh.readline(25*1024**2)
    require(line.endswith(b'\n'),'Truncated or missing trial')
    data = decode(line)
    require(type(data) is dict and line==encode(data)+b'\n','Noncanonical trial')
    return data


def header(meta, track, rows, published=False):
    """Return the charged limit and whether stopped HiGHS runs kept incumbents."""
    require(type(meta) is dict,'Missing journal header')
    legacy = meta.get('schema')==runner.LEGACY
    tier = 'quick' if legacy else meta.get('tier')
    require(type(tier) is str and tier in runner.TIERS,'Unknown time tier')
    fixed = dict(schema=runner.LEGACY if legacy else runner.SCHEMA,track=track,
                 population_sha256=digest(encode(rows)),repeats=runner.REPEATS,threads=1,
                 queues=runner.QUEUES,wall_seconds=runner.TIERS[tier],highs=runner.HIGHS,
                 worker_sha256=runner.file_sha(runner.LEGACY_WORKER if legacy else runner.WORKER),
                 collector_sha256=runner.LEGACY_COLLECTOR if legacy else
                 runner.file_sha(Path(runner.__file__)))
    if not legacy:
        fixed['tier'] = tier
        if published:
            # The pinned archive digest fixes its collector. The live one may have moved on.
            for key in ('worker_sha256','collector_sha256'):
                require(re.fullmatch('[a-f0-9]{64}',str(meta.get(key))),'Missing collector digest')
                fixed[key] = meta[key]
    strings = {'python','numpy','system','machine','binary_sha256'}
    require(set(meta)==set(fixed)|strings|{'cli_flags'} and
            all(encode(meta[k])==encode(v) for k,v in fixed.items()) and
            all(isinstance(meta[k],str) and meta[k] for k in strings) and
            re.fullmatch('[a-f0-9]{64}',meta['binary_sha256']) and
            meta['cli_flags'] in ([],['--adaptive']),'Incorrect solver, budget or population')
    return runner.TIERS[tier]*10**9, not legacy


def value(token, engine):
    if token is None:
        return None
    if engine=='oa':
        require(isinstance(token,str) and len(token)<=8194 and
                re.fullmatch(r'-?\d{1,4096}(/[1-9]\d{0,4095})?',token) and
                str(F(token))==token,'Invalid exact endpoint')
    else:
        require(type(token) in (float,int) and abs(token)<1e29,'Invalid numerical endpoint')
    return F(str(token))


def trial(t, row, rep, engine, verify, cap=CAP, kept=False):
    require(set(t)==FIELDS and all(t[k]==row[k] for k in ('suite','name','sha256'))
            and t['engine']==engine and type(t['repeat']) is int and t['repeat']==rep,
            'Missing, duplicate or misidentified trial for '+row['name'])
    s, proof, ns = t['status'],t['proof'],t['elapsed_ns']
    require(type(s) is str and type(ns) is int and ns>0 and
            (ns>=cap if s in LATE else ns<=cap),'Invalid trial time or status')
    u, l = (value(t[k],engine) for k in ('objective','bound'))
    if s in FAILURES[engine]:
        require(proof is u is l is None,'Failure with result')
    elif engine=='oa':
        require(s in PROOFS and PROOFS[s]==(u is not None,l is not None)
                and (u is None or l is None or (u==l if s in OPT else u>l))
                and isinstance(proof,dict) and set(proof)=={'format','sha256','evidence'}
                and proof['format']=='oa-mps-1' and proof['sha256']==row['sha256'],
                'Unbound or inconsistent certificate')
        if verify:
            checked = verify(proof)
            require(checked['accepted'] is True and checked['claim']==s
                    and checked['objective']==t['objective'] and checked['global_bound']==t['bound'],
                    'Replayed certificate differs from claim')
    else:
        # A checkpoint is the last incumbent reported before a hard stop.
        require(s in ('optimal','infeasible','time_limit','other')+(('checkpoint',) if kept else ())
                and proof is None and (s!='checkpoint' or u is not None) and
                (s!='optimal' or (u is not None and l is not None and abs(u-l)<=TOL*max(1,abs(u))))
                and (s!='infeasible' or u is None),'Invalid HiGHS result')
    return s,u,l,ns


def summarize_pair(row, engine, pair, cap=CAP):
    statuses, points, bounds, times = zip(*pair)
    u = max(points) if None not in points else None
    l = min(bounds) if None not in bounds else None
    tol = TOL if engine=='highs' else 0
    # Even when the worse endpoints do not cross, the two trials might disagree.
    for x in points:
        if x is not None:
            require(not INF.intersection(statuses) and
                    all(y is None or y<=x+tol*max(1,abs(x)) for y in bounds),
                    'Contradictory outcomes for '+row['name'])
    optimal = all(s in OPT for s in statuses)
    infeasible = all(s in INF for s in statuses)
    gap = None if l is None or u is None else max(0,u-l)/max(1,abs(u))
    capped = sum(ns if s in OPT|INF else cap for s,ns in zip(statuses,times))
    check = 'uncompared'
    if optimal and row['reference_kind'] in ('optimal','rounded_optimum','numerical'):
        ref = F(row['reference'])
        check = 'close' if all(abs(v-ref)<=TOL*max(1,abs(ref)) for v in points) else 'differs'
    if (row['reference_kind']=='infeasible' and any(x is not None for x in points) or
            row['reference_kind'] in ('optimal','feasible') and INF.intersection(statuses)):
        check = 'state_conflict'
    # Signed distance of the worse objective from the listed value. The solver's
    # own bound plays no part, so a plan without any bound is still measured.
    away = None
    if u is not None and row['reference_kind'] in VALUES:
        ref = F(row['reference'])
        away = (u-ref)/max(1,abs(ref))
    return dict(status_1=statuses[0], status_2=statuses[1], elapsed_ns_1=times[0], elapsed_ns_2=times[1],
                capped_ns=capped, objective=u, bound=l, gap=gap, feasible=u is not None,
                bounded=l is not None, within_1pct=gap is not None and gap<=F(1,100),
                optimal=optimal, infeasible=infeasible, reference_check=check,
                reference_gap=away, near_reference=away is not None and away<=F(1,100),
                reference_10pct=away is not None and away<=F(1,10),
                solved_ns=max(times) if optimal or infeasible else None)


def better(a,b):
    """Which engine has the lower worse-run objective, whatever either can prove."""
    u,v = a['objective'],b['objective']
    if u is None or v is None:
        return 'neither' if u is v else 'highs_only' if u is None else 'oa_only'
    return 'tie' if abs(u-v)<=TOL*max(1,abs(u),abs(v)) else 'oa' if u<v else 'highs'


def compare(a,b):
    # Numerical outcomes can conflict with exact certificates. Surface them for review.
    for x,y in ((a,b),(b,a)):
        u,l = x['objective'],y['bound']
        if u is not None and (y['infeasible'] or (l is not None and l>u+TOL*max(1,abs(u)))):
            return 'conflict'
    return 'agree' if a['optimal'] and b['optimal'] or a['infeasible'] and b['infeasible'] else 'open'


def totals(records, cap=CAP):
    result = {}
    listed = sum(r['reference_kind'] in VALUES for r in records)
    for engine in ENGINES:
        pairs = [r[engine] for r in records]
        counts = {k:sum(p[k] for p in pairs) for k in ('feasible','bounded','within_1pct','optimal',
                                                      'infeasible','near_reference','reference_10pct')}
        status = Counter(p[key] for p in pairs for key in ('status_1','status_2'))
        # Each model is charged the mean of its runs. Unfinished runs cost the limit.
        mean = fsum(log((p['capped_ns']/runner.REPEATS+SHIFT)/1e9) for p in pairs)/len(pairs)
        result[engine] = dict(models=len(pairs),**counts,trial_status=dict(status),
            unresolved=len(pairs)-counts['optimal']-counts['infeasible'],
            capped_ns=sum(p['capped_ns'] for p in pairs),
            shifted_geomean_ms=round((exp(mean)*1e9-SHIFT)/1e6),
            solved_within_ms={str(d//10**6):sum(p['solved_ns'] is not None and p['solved_ns']<=d
                                               for p in pairs) for d in DEADLINES if d<=cap},
            reference_values=listed,
            references=dict(Counter(p['reference_check'] for p in pairs)))
    return result


@contextmanager
def verifier(checker):
    sys.path.insert(0,str(c.ROOT/'tools/rsi'))
    try:
        from advance import batch55, check
        saved = batch55.EXECUTABLE
        try:
            batch55.EXECUTABLE = str(checker.resolve(strict=True)) if checker else None
            yield check.replay
        finally:
            batch55.EXECUTABLE = saved
    finally:
        sys.path.pop(0)


def model_bytes(source,row):
    require(int(row['bytes'])<=MODEL_LIMIT,'Certificate over input size limit')
    if isinstance(source,bytes):
        data = source
    else:
        with (gzip.open(source,'rb') if source.suffix=='.gz' else source.open('rb')) as f:
            data = f.read(MODEL_LIMIT+1)
    require(len(data)==int(row['bytes']) and digest(data)==row['sha256'],'Stale witness input')
    return data


def report(track, archive, *, replay=True, checker=None):
    require(track in c.MPS,'Expected a complete MPS track')
    rows = c.catalog(track)
    sha = runner.file_sha(archive)
    # CI can reproduce the recorded numbers offline only for an immutable,
    # previously replayed archive. A new submission always needs the originals.
    published = ((track,sha) in STANDARD.values() or
                 (sha==ARCHIVE_SHA if track=='lp' else sha in MIPLIB_ARCHIVES.values()))
    require(replay or published,'Unverified journal')
    # Published archives keep the references they were scored with.
    judged = rows if published else corrected(rows)
    sources = c.sources(track) if replay else None
    entries = []
    with (lzma.open if archive.suffix=='.xz' else gzip.open)(archive,'rb') as fh, verifier(checker) as verify:
        meta = record(fh)
        cap, kept = header(meta,track,rows,published)
        for i,row in enumerate(rows):
            if replay:
                item = next(sources,None)
                require(item and item[0]==row,'Missing or reordered source')
            data = None

            def verify_proof(proof):
                nonlocal data
                if data is None:
                    data = model_bytes(item[1],row)
                return verify(data,proof)

            pair = {e:[] for e in ENGINES}
            for rep,e in runner.order(i):
                pair[e].append(trial(record(fh),row,rep,e,verify_proof if replay else None,cap,kept))
            row = judged[i]
            a,b = (summarize_pair(row,e,pair[e],cap) for e in ENGINES)
            entries.append(dict(suite=row['suite'],name=row['name'],sha256=row['sha256'],
                                reference_kind=row['reference_kind'],reference=row['reference'],
                                comparison=compare(a,b),better_objective=better(a,b),oa=a,highs=b))
        require(not fh.read(1) and (not replay or next(sources,None) is None),'Trailing inputs or trials')
    require(runner.file_sha(archive)==sha,'Changed trial archive')
    suites = {s:totals([r for r in entries if r['suite']==s],cap) for s in c.TRACKS[track][1]}
    overview = dict(Counter(r['comparison'] for r in entries))
    results = totals(entries,cap)
    review = ('conflict' in overview or 'invalid_proof' in results['oa']['trial_status'] or
              any(r[e]['reference_check']=='state_conflict' or
                  (r['reference_kind']=='optimal' and r[e]['reference_check']=='differs')
                  for r in entries for e in ENGINES))
    summary = dict(protocol=c.VERSION,meta=meta,archive_sha256=sha,models=len(rows),
                   trials=len(rows)*runner.REPEATS*len(ENGINES),results=results,suites=suites,
                   comparison=overview,objectives=dict(Counter(r['better_objective'] for r in entries)),
                   review_required=review)
    output = StringIO()
    for i,r in enumerate(entries):
        flat = {k:v for k,v in r.items() if k not in ENGINES}
        for e in ENGINES:
            flat.update({e+'_'+k:v for k,v in r[e].items()})
        if not i:
            writer = csv.DictWriter(output,list(flat),lineterminator='\n')
            writer.writeheader()
        writer.writerow(flat)
    return summary,output.getvalue().encode()


def check_archive():
    summary,table = report('lp',NETLIB,replay=False)
    require(not summary['review_required'] and (c.PUBLIC/'netlib.json').read_bytes()==c.formatted(summary)
            and (c.PUBLIC/'netlib.csv').read_bytes()==table,'Stale Netlib report')
    for version, sha in MIPLIB_ARCHIVES.items():
        stem = c.PUBLIC/('miplib-' + version)
        details, table = report('milp', stem.with_suffix('.jsonl.xz'), replay=False)
        require(details['archive_sha256']==sha and details['meta']['cli_flags']==[]
                and stem.with_suffix('.json').read_bytes()==c.formatted(details)
                and stem.with_suffix('.csv').read_bytes()==table, 'Stale MIPLIB report ' + version)
    for name,(track,sha) in STANDARD.items():
        details, table = report(track, c.PUBLIC/(name+'.jsonl.xz'), replay=False)
        require(details['archive_sha256']==sha and details['meta']['tier']=='standard'
                and details['meta']['cli_flags']==[]
                and not details['review_required']
                and (c.PUBLIC/(name+'.json')).read_bytes()==c.formatted(details)
                and (c.PUBLIC/(name+'.csv')).read_bytes()==table, 'Stale report ' + name)
    return summary
