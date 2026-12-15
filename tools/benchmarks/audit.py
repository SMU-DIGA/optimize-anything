"""Bind attempts to the frozen public screen, replay evidence and regenerate coverage tables."""
import argparse
from collections import Counter, defaultdict
import csv
from fractions import Fraction as F
import gzip
from io import StringIO
import json
from math import isfinite
from pathlib import Path
from statistics import median
import sys

from protocol import (CACHE, ENGINES, PUBLIC, REPEATS, SUITES, WALL, decode, digest, encode,
                      frozen, require, schedule)
from run import payload, sources

INPUTS = ('run.json', 'trials.jsonl.gz', 'proofs.jsonl.gz')
EXACT = ('exact_optimal', 'exact_integer_optimal')
FAILURES = ('worker_error', 'import_error', 'wall_limit', 'time_limit', 'arithmetic_limit',
            'iteration_limit', 'node_limit')


def records(path):
    with gzip.open(path, 'rb') as stream:
        for line in stream:
            row = decode(line)
            require(encode(row)+b'\n' == line, 'Noncanonical evidence')
            yield row


def declared(r):
    if 'claim' not in r:
        require(r['status'] in FAILURES and not {'proof_sha256','point','objective','lower'} & r.keys(),
                'Result missing a claim')
        return None, None
    require(r['status'] in ('verified_candidate','optimal_candidate','iteration_limit',
                            'node_limit','arithmetic_limit') and 'proof_sha256' in r,
            'Invalid evidence status')
    claim, hi = r['claim'], F(r['objective'])
    require(claim in (*EXACT, 'certified_interval', 'exact_feasible'), 'Unknown claim')
    lo = hi if claim in EXACT else F(r['lower']) if claim=='certified_interval' else None
    require(('lower' not in r or lo == F(r['lower'])) and
            (claim != 'certified_interval' or lo < hi), 'Invalid interval')
    return hi, lo


def validate(r, slot, spec):
    labels = ('family','name','repeat','position','engine')
    require(all(type(r[k]) is type(v) and r[k]==v for k,v in zip(labels, slot, strict=True)),
            'Missing, repeated or reordered trial')
    require(r['sha256']==spec['sha256'] and spec['scope']=='attempt', 'Mismatched model')
    t = r['elapsed_s']
    require(type(t) in (float,int) and isfinite(t) and t>0 and
            (t>WALL)==(r['status']=='wall_limit'), 'Inconsistent wall time')
    require(('returncode' in r)==(r['status']=='worker_error'), 'Hidden worker error')
    return declared(r)


def replay(directory, data, cache=None, checker=None):
    """An offline replay checks pinned verdicts. A full replay derives them from models."""
    meta = decode((directory/'run.json').read_bytes())
    require(meta['source']==sources(), 'Changed run sources')
    archive, groups, seen = {}, defaultdict(list), {}
    for cert in records(directory/'proofs.jsonl.gz'):
        sha = digest(encode(cert))
        require(sha not in archive and set(cert) in ({'proof'},{'bundle'}), 'Malformed proof archive')
        archive[sha] = cert
    full = cache is not None
    if full:
        import evidence
        import highspy
        require(highspy.Highs().version() == '1.10.0', 'Expected HiGHS 1.10.0 reader')
    path = directory/'checks.json'
    saved = {} if full else decode(path.read_bytes())
    verdicts = {}
    for slot,r in zip(schedule(data), records(directory/'trials.jsonl.gz'), strict=True):
        family, name, _, _, engine = slot
        spec = data[family, name]
        hi, lo = validate(r, slot, spec)
        key = r.get('proof_sha256')
        cert = archive.get(key)
        require((key is None)==(cert is None), 'Proof missing from archive')
        if full:
            raw = payload(cache, spec)
        if key is None:
            verdict = 'no_point'
            if full:
                evidence.check(raw, r, None, checker, False)
        else:
            # Identical certificates may recur with different times and search
            # counters. All fields that affect a claim must agree.
            identity = {k:r.get(k) for k in ('family','name','sha256','route','status','claim',
                                              'objective','lower','point')}
            require(seen.setdefault(key, identity)==identity, 'Reused certificate under a new claim')
            if full:
                # A shared proof must also be legal for each engine using it.
                # Replay every submission, even when the payload was deduplicated.
                if 'bundle' in cert:
                    require(checker is not None and checker.is_file(), 'Rust checker required')
                try:
                    result = evidence.check(raw, r, cert, checker, True)
                except ValueError as error:
                    outcome = 'rejected: '+str(error)
                else:
                    require(result==(hi,lo), 'Reported and verified endpoints differ')
                    outcome = 'accepted'
                require(verdicts.setdefault(key, outcome)==outcome,
                        'Inconsistent verification of shared evidence')
            else:
                verdicts[key] = saved[key]
            verdict = verdicts[key]
            require(verdict=='accepted' or verdict.startswith('rejected: '), 'Unknown verdict')
        groups[family,name,engine].append((r,verdict))
    require(archive.keys()==seen.keys()==verdicts.keys(), 'Unused evidence')
    return groups, verdicts


def describe(attempts):
    require(len(attempts)==REPEATS, 'Missing trial')
    valid = [(r,declared(r)) for r,v in attempts if v=='accepted']
    checked = len(valid)==REPEATS
    bounded = checked and all(lo is not None for _,(_,lo) in valid)
    proved = checked and all(r['claim'] in EXACT for r,_ in valid)
    hi = max(hi for _,(hi,_) in valid) if checked else None
    lo = min(lo for _,(_,lo) in valid) if bounded else None
    require((not bounded or hi>=lo) and (not proved or hi==lo), 'Disagreeing endpoints')
    statuses = [r['status'] if v in ('accepted','no_point') else 'rejected' for r,v in attempts]
    return dict(status='|'.join(statuses), checked=int(checked), bounded=int(bounded),
                proved=int(proved), worst_objective=hi, weakest_lower=lo,
                absolute_gap=hi-lo if bounded else None,
                median_ms=round(1000*median(r['elapsed_s'] for r,_ in attempts),3),
                par2_ms=round(1000*sum(r['elapsed_s'] if v=='accepted' and r['claim'] in EXACT
                                      else 2*WALL for r,v in attempts)/REPEATS,3))


def score(data, groups):
    expected = {(f,n,e) for f,n,_,_,e in schedule(data)}
    require(expected==groups.keys(), 'Unexpected measured population')
    families, rows, changes = {}, [], {}
    for family, engines in ENGINES.items():
        families[family] = {}
        for split in ('fresh','prior'):
            cases = [r for r in data.values() if r['family']==family and r['split']==split]
            attempted = sum(r['scope']=='attempt' for r in cases)
            block = dict(total=len(cases), attempted=attempted, engines={})
            families[family][split] = block
            if not engines:
                continue
            for engine in engines:
                a = [describe(groups[family,r['name'],engine]) for r in cases if r['scope']=='attempt']
                counts = {k:sum(s[k] for s in a) for k in ('checked','bounded','proved')}
                totals = Counter(status for s in a for status in s['status'].split('|'))
                block['engines'][engine] = dict(counts, statuses=dict(totals),
                    median_ms=round(median(s['median_ms'] for s in a),3) if a else None,
                    par2_ms=round(sum(s['par2_ms'] for s in a)/len(a),3) if a else None)
            changes[family,split] = block['changes'] = {k:[] for k in
                ('new_proofs','lost_proofs','new_points','lost_points','cheaper','dearer',
                 'stronger_bounds','weaker_bounds')}

    for (family, name), model in data.items():
        pair = []
        for engine in ENGINES[family] or ('',):
            base = dict(**model, engine=engine)
            if model['scope']=='attempt':
                metrics = describe(groups[family,name,engine])
                rows.append(dict(base, **metrics))
                pair.append(metrics)
            else:
                rows.append(dict(base, status='not_run'))
        if not pair:
            continue
        old, new = pair
        block = changes[family,model['split']]
        for field, gain, loss in [('proved','new_proofs','lost_proofs'),
                                  ('checked','new_points','lost_points')]:
            if old[field]!=new[field]:
                block[gain if new[field] else loss].append(name)
        for field, higher, lower in [('worst_objective','dearer','cheaper'),
                                     ('weakest_lower','stronger_bounds','weaker_bounds')]:
            a,b = old[field],new[field]
            if a is not None and b is not None and a!=b:
                block[higher if b>a else lower].append(name)
    out = StringIO()
    writer = csv.DictWriter(out, fieldnames=next(r.keys() for r in rows if 'proved' in r),
                            lineterminator='\n')
    writer.writeheader()
    writer.writerows(rows)
    return dict(families=families, models=len(data), attempts=len(groups)*REPEATS),out.getvalue().encode()


def audit(directory, cache=None, checker=None, write=False):
    require(not write or cache is not None, 'Publishing requires full replay')
    data = frozen()
    groups, verdicts = replay(directory, data, cache, checker)
    summary, results = score(data, groups)
    checks = encode(verdicts)+b'\n'
    summary.update(proofs=len(verdicts), rejected=sum(v!='accepted' for v in verdicts.values()),
                   files={f:digest((directory/f).read_bytes()) for f in INPUTS})
    summary['files'].update({'checks.json':digest(checks), 'results.csv':digest(results)})
    for filename, raw in (('checks.json',checks), ('results.csv',results),
                          ('summary.json',(json.dumps(summary,sort_keys=True,indent=2)+'\n').encode())):
        file = directory/filename
        if write:
            with file.open('xb') as out:
                out.write(raw)
        else:
            require(file.read_bytes()==raw, 'Stale or changed '+filename)
    return summary


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--directory', type=Path, default=PUBLIC)
    p.add_argument('--cache', type=Path, default=CACHE)
    p.add_argument('--full', action='store_true', help='Replay original MPS files with HiGHS as reader')
    p.add_argument('--checker', type=Path)
    p.add_argument('--write', action='store_true')
    args = p.parse_args()
    s = audit(args.directory, args.cache if args.full else None, args.checker, args.write)
    print('Full replay:' if args.full else 'Offline accounting:', s['attempts'], 'trials,',
          s['proofs'], 'distinct certificates,', s['rejected'], 'rejected')
    for k,v in s['families'].items():
        print(k, 'new public cases:', v['fresh']['total'], 'attempted:', v['fresh']['attempted'],
              'proofs:', {e:q['proved'] for e,q in v['fresh']['engines'].items()})
