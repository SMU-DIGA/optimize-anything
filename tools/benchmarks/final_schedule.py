"""All four single-mode PSPLIB sets with source-checked makespan labels."""
import argparse
from collections import Counter
import csv
from hashlib import sha256
from io import BytesIO, StringIO
import json
from pathlib import Path
import re
from urllib.request import urlopen
from zipfile import ZipFile

from tools.rsi import track_schedule as j30

ROOT = Path(__file__).resolve().parents[2]
INDEX = ROOT / 'docs/benchmarks/final/schedule.csv'
INDEX_SHA256 = '9e7e1ba258e0a4289f6b93d83b3c37fbfb5228de5747a1be310202e6a390db9a'
FIELDS = 'family,suite,name,format,sense,reference_kind,reference,sha256,bytes,source'.split(',')
CACHE = ROOT / 'artifacts/benchmarks/psplib'
SOURCE = 'https://www.om-db.wi.tum.de/psplib/'
COUNTS = {'psplib-j30':480, 'psplib-j60':480, 'psplib-j90':480, 'psplib-j120':600}
PROVEN = {'psplib-j30':480, 'psplib-j60':382, 'psplib-j90':375, 'psplib-j120':90}
PINS = {
    'j60.sm.zip': 'bdb4e04c7ea3991d95180dda9d8cb2d5498a5770f5b546515d65c9a932594eab',
    'j60.json': '773a270b3f132ed705c866ff21a030c7488e4b9ed27a978a2f4f8696e687875f',
    'j60.hrs': '20d9a9ef4525bf7c50d34895a4b9b4f89f2a4dcf5fec4b31fab03fa8a31b6d1e',
    'j60.lb': 'a4107cb3cfc23ecc7880ab2324b94b060e28721f4d62b12f3de44b05c292c528',
    'j90.sm.zip': '9aa629891a2bb25db8f860a722e1b710c2005dbe5871aa7e0add8abdaeb6e9ce',
    'j90.json': '59b798716950689ea456e6797523577bf4366314911c613b998648e2c4f84118',
    'j90.hrs': '95eb65b9ab9a2edbbe915e81af2242f1ae008cf4d1cf51acfac18264f97bf521',
    'j90.lb': 'da373da386e0bf44c1d27ade69d0da7e43f180515b0d94334c469e968479994f',
    'j120.sm.zip': '52a42df7146a0a409ede597be8b864d8748a4578a3d94bd477469172a5477b3b',
    'j120.json': '6237b5ed306b809d90f00e8b467bc1be9d9af68f7d7485230d6eb9fba97cc001',
    'j120.hrs': '24d2d91d8b4e6067eb68b848daf18d0a39b8d48d1795402bc2b206850cd3537b',
    'j120.lb': '5adea8a0578349a3e104165794fcb4154408e85937a70605b592bc8e5f7b8662',
}


def require(test, message):
    if not test:
        raise ValueError(message)


def _url(name):
    if name in j30.FILES:
        return j30.SOURCE + j30.FILES[name][0]
    prefix, suffix = name.split('.',1)
    if suffix == 'sm.zip':
        return SOURCE + f'download_dataset.php?set={prefix}&mode=sm&format=zip'
    if suffix == 'json':
        return SOURCE + f'download_merged.php?set={prefix}&mode=sm'
    return SOURCE + f'download_solution.php?set={prefix}&mode=sm&type={suffix}'


def _source(name, download):
    if name in j30.FILES:
        return j30._source(ROOT/'artifacts/rsi/tracks-schedule', name, download)
    path = CACHE/name
    missing = download and not path.exists()
    if missing:
        with urlopen(_url(name), timeout=60) as stream:
            data = stream.read(5_000_000)
    else:
        data = path.read_bytes()
    require(sha256(data).hexdigest() == PINS[name], 'Unexpected PSPLIB source '+name)
    if missing:
        path.parent.mkdir(exist_ok=True, parents=True)
        with path.open('xb') as f:
            f.write(data)
    return data


def _table(data):
    entries = re.findall(rb'(?m)^[ \t]*(\d+)[ \t]+(\d+)[ \t]+(\d+)\b',data)
    values = {(int(a),int(b)):int(v) for a,b,v in entries}
    require(len(values) == len(entries), 'Repeated PSPLIB reference')
    return values


def _references(suite, download):
    prefix = suite.removeprefix('psplib-')
    if prefix == 'j30':
        return {k:('optimal',v) for k,v in _table(_source('j30.opt',download)).items()}
    data = json.loads(_source(prefix+'.json',download))
    upper = _table(_source(prefix+'.hrs',download))
    lower = _table(_source(prefix+'.lb',download))
    require(data['instance_set']==prefix and data['summary']['total_instances']==COUNTS[suite]
            and data['summary']['num_proven_optimal']==PROVEN[suite]
            and len(data['solutions'])==len(upper)==COUNTS[suite] and lower.keys() <= upper.keys(),
            'Incomplete PSPLIB references for '+suite)
    result = {}
    for item in data['solutions']:
        key = item['parameter'], item['instance']
        ub, lb = upper[key], lower.get(key)
        # J120 group 18, replicate 3 has equal bounds and a positive proof
        # flag, but the optional optimal_makespan field is null.
        proven = (lb == ub)
        require(item['upper_bound']==ub and item.get('lower_bound')==lb
                and (lb is None or 0 < lb <= ub)
                and item['is_proven_optimal'] is proven
                and (item['optimal_makespan'] is None or (proven and item['optimal_makespan']==ub)),
                'Conflicting PSPLIB bounds for '+prefix+str(key))
        result[key] = ('optimal' if proven else 'feasible',ub)
    return result


def _validate(data, jobs, upper):
    """Validate topology, single-mode demands and resource counts for all sizes."""
    lines = data.decode('ascii').splitlines()
    n = jobs+2
    require(len(lines)==2*n+27 and int(lines[5].split()[-1])==n
            and lines[14].split()[:3]==['1', str(jobs), '0']
            and lines[16]=='PRECEDENCE RELATIONS:' and lines[n+19]=='REQUESTS/DURATIONS:'
            and lines[-4]=='RESOURCEAVAILABILITIES:', 'Unexpected PSPLIB layout')
    capacity = list(map(int,lines[-2].split()))
    require(len(capacity)==4 and min(capacity)>0, 'Expected four renewable resources')
    horizon = 0
    start = [0]*n
    for j in range(n):
        idx, modes, count, *successors = map(int,lines[18+j].split())
        act, mode, duration, *loads = map(int,lines[n+22+j].split())
        require(idx==act==j+1 and modes==mode==1 and count==len(set(successors))==len(successors)
                and all(idx < k <= n for k in successors), 'Bad PSPLIB precedence relation')
        require(duration>=0 and len(loads)==4 and all(0<=q<=c for q,c in zip(loads,capacity))
                and (j not in (0,n-1) or duration==sum(loads)==0), 'Invalid PSPLIB activity')
        horizon += duration
        for k in successors:
            start[k-1] = max(start[k-1],start[j]+duration)
    require(horizon==int(lines[6].split()[-1]) and 0<start[-1]<=upper<=horizon,
            'Inconsistent PSPLIB makespan or horizon')


def keys(suite):
    return [(g,i) for g in range(1,COUNTS[suite]//10+1) for i in range(1,11)]


def _read(download, suites):
    for suite in COUNTS:
        if suite not in suites:
            continue
        prefix = suite.removeprefix('psplib-')
        source = prefix+'.sm.zip'
        refs = _references(suite,download)
        names = {k:f'{prefix}{k[0]}_{k[1]}' for k in keys(suite)}
        require(refs.keys()==names.keys() and sum(k=='optimal' for k,_ in refs.values())==PROVEN[suite],
                'Missing references or changed status in '+suite)
        with ZipFile(BytesIO(_source(source,download))) as z:
            require(sorted(z.namelist())==sorted(name+'.sm' for name in names.values()),
                    'Unexpected archive roster for '+suite)
            for key,name in names.items():
                kind, value = refs[key]
                raw = z.read(name+'.sm')
                _validate(raw,int(prefix[1:]),value)
                yield dict(family='rcpsp',suite=suite,name=name,format='sm',sense='min',
                           reference_kind=kind,reference=str(value),sha256=sha256(raw).hexdigest(),
                           bytes=str(len(raw)),source=_url(source)+'#'+name+'.sm'),raw


def catalog(path=INDEX):
    blob = path.read_bytes()
    require(sha256(blob).hexdigest()==INDEX_SHA256,'Changed final PSPLIB manifest')
    reader = csv.DictReader(StringIO(blob.decode('utf-8')))
    rows = list(reader)
    require(reader.fieldnames==FIELDS and Counter(r['suite'] for r in rows)==COUNTS
            and Counter(r['suite'] for r in rows if r['reference_kind']=='optimal')==PROVEN
            and len({r['name'] for r in rows})==len({r['sha256'] for r in rows})==len(rows),
            'Missing or duplicated PSPLIB records')
    return rows


def iter_models(download=False, *, suites=None):
    selected = COUNTS if suites is None else set(suites)
    require(set(selected)<=COUNTS.keys(), 'Unknown PSPLIB suite')
    rows = (r for r in catalog() if r['suite'] in selected)
    for expected, (item,data) in zip(rows,_read(download,selected),strict=True):
        require(expected==item,'Changed PSPLIB instance '+expected['name'])
        yield item,data


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--download', action='store_true', help='Fetch missing pinned sources and verify')
    mode.add_argument('--verify', action='store_true', help='Verify cached inputs and source references')
    mode.add_argument('--check', action='store_true', help='Check the frozen manifest offline')
    args = parser.parse_args()
    n = len(catalog()) if args.check else sum(1 for _ in iter_models(args.download))
    print(n, 'PSPLIB manifest rows checked' if args.check else 'PSPLIB inputs verified')
