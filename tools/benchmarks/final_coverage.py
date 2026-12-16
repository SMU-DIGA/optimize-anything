"""External adapter work orders and coverage-only checks for one complete track.

The journal records launch metadata and terminal outcomes. This module cannot
authenticate execution, validate solutions, certify bounds or rank solvers.
"""
from collections import Counter
from hashlib import sha256
import re

from . import final_catalog as c
from .final_bbob import VERSION as COCO
from .final_runner import HIGHS, REPEATS, WALL
from .peers import decode, digest, encode, require

SCHEMA = 'oa-final-coverage-1'
TERMINAL = {'completed','timeout','error','unsupported_format','unsupported_size',
            'unsupported_feature','license_limit'}
IDENTITY = ('engine_version','engine_sha256','config_sha256')
RESULT = {*IDENTITY,'launch_id','input_sha256','elapsed_ns','status'}
BBOB_RESULT = {'evaluations','final_target_hit'}
MAX_LINE = 4096


def _population(track, peer):
    require(track in c.TRACKS, 'Select one complete track')
    require(type(peer) is str and re.fullmatch('[a-z][a-z0-9-]{0,31}',peer)
            and peer not in ('oa','all'), 'Invalid peer name')
    rows = c.catalog(track)
    common = dict(schema=SCHEMA, protocol=c.VERSION, population_sha256=digest(encode(rows)),
                  track=track, peer=peer, threads=1, wall_seconds=WALL, cold_start=True)
    return rows, common


def _task(common, rows, task_id):
    # Each repeat swaps the two engines. Task numbers bind model, repeat
    # and engine even when workers finish in a different order.
    index, slot = divmod(task_id,2*REPEATS)
    repeat, position = divmod(slot,2)
    row = rows[index]
    engine = ('oa',common['peer'])[(index+repeat+position)%2]
    task = dict(common, task_id=task_id, engine=engine, repeat=repeat,
                suite=row['suite'], name=row['name'], format=row['format'], sense=row['sense'],
                input=f'inputs/{index:05}.{row["format"]}', sha256=row['sha256'], bytes=int(row['bytes']))
    if common['track']=='bbob':
        dimension = int(row['name'].rsplit('_d',1)[1])
        task.update(coco_version=COCO, dimension=dimension, evaluation_limit=100*dimension)
    return task


def write_plan(track, peer, dest):
    """Write a new headerless queue, without reference values or solution links."""
    rows, common = _population(track,peer)
    count = 2*REPEATS*len(rows)
    dest.parent.mkdir(parents=True,exist_ok=True)
    with dest.open('xb') as out:
        for i in range(count):
            out.write(encode(_task(common,rows,i))+b'\n')
    return count


def _check_result(record, task, identities, launches):
    extra = RESULT | BBOB_RESULT if task['track']=='bbob' else RESULT
    require(record.keys() == task.keys() | extra, 'Missing or unexpected coverage fields')
    # JSON numbers, strings and booleans are distinct even when Python
    # would treat True, 1 and 1.0 as equal.
    require(encode({k:record[k] for k in task}) == encode(task), 'Changed task or protocol')
    require(record['input_sha256'] == task['sha256'], 'Input digest mismatch')
    engine = task['engine']
    version = record['engine_version']
    require(type(version) is str and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9.+_-]{0,95}',version)
            and version.lower() not in {'unknown','latest','head','main','master'},
            'Missing fixed engine version')
    if task['track'] in c.MPS and engine=='highs':
        require(version==HIGHS, 'Wrong HiGHS version for MPS')
    for key,length in [('launch_id',32),('engine_sha256',64),('config_sha256',64)]:
        value = record[key]
        require(type(value) is str and len(value)==length and re.fullmatch('[a-f0-9]+',value),
                'Invalid '+key)
    identity = {k:record[k] for k in IDENTITY}
    require(identities.setdefault(engine,identity)==identity, 'Changed solver build or configuration')
    launch = record['launch_id']
    require(launch not in launches, 'Reused cold launch')
    launches.add(launch)
    status,elapsed = record['status'],record['elapsed_ns']
    require(type(status) is str and status in TERMINAL, 'Missing terminal outcome')
    cap = WALL*10**9
    require(type(elapsed) is int and elapsed>0 and
            (elapsed>=cap if status=='timeout' else elapsed<=cap), 'Invalid wall time or terminal outcome')
    if task['track']=='bbob':
        calls,hit = record['evaluations'],record['final_target_hit']
        require(type(calls) is int and 0<=calls<=task['evaluation_limit']
                and (calls>0 or status!='completed'), 'Invalid BBOB evaluation count')
        require(type(hit) is bool and (not hit or (calls>0 and status=='completed')),
                'Invalid BBOB target flag')


def audit(track, peer, path):
    """Require every planned trial exactly once. Report terminal counts only."""
    rows, common = _population(track,peer)
    trials = 2*REPEATS*len(rows)
    seen, launches, identities = set(), set(), {}
    suites = {s:dict(models=n, attempts_per_engine=REPEATS*n,
                     terminal_counts={k:Counter() for k in ('oa',peer)})
              for s,n in c.TRACKS[track][1].items()}
    journal = sha256()
    with path.open('rb') as file:
        for no, raw in enumerate(iter(lambda:file.readline(MAX_LINE+1),b''),1):
            require(len(raw)<=MAX_LINE, f'Coverage line {no} too long')
            journal.update(raw)
            try:
                record = decode(raw.decode('utf-8'))
                require(type(record) is dict, 'Expected JSON object')
                i = record.get('task_id')
                require(type(i) is int and 0<=i<trials and i not in seen,'Unknown or duplicate task')
                task = _task(common,rows,i)
                _check_result(record,task,identities,launches)
            except (ValueError,RecursionError) as exc:
                raise ValueError(f'Invalid coverage line {no} ({exc})') from exc
            seen.add(i)
            suites[task['suite']]['terminal_counts'][task['engine']][record['status']] += 1
    require(len(seen)==trials, f'Incomplete coverage ({len(seen)} of {trials} attempts)')
    return dict(common, coverage_only=True, publishable=False, models=len(rows), trials=trials,
                journal_sha256=journal.hexdigest(), engines=identities, suites=suites,
                note='Coverage only. Solver execution, solutions, times and proofs require independent validation.')
