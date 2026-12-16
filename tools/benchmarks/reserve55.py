"""Post-hoc HiGHS sensitivity on the v55 panel with a full internal ten seconds."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import platform

from . import external55 as panel, fresh39, peers, reserve54 as prior
from .peers import digest, encode, decode, require

PUBLIC = panel.PUBLIC
JOURNAL = 'reserve-trials.jsonl'
SOLVER_SECONDS, WALL = prior.SOLVER_SECONDS, prior.WALL


def protocol():
    spec = panel.frozen()
    return dict(diagnostic_only=True, original_protocol=panel.FROZEN, original_trials=panel.ARCHIVE,
                highs=spec['highs'], queues=spec['queues'], repeats=spec['repeats'], threads=spec['threads'],
                worker=digest((peers.HERE/'peers_worker.py').read_bytes()), schedule=spec['schedule_sha256'],
                internal_seconds=SOLVER_SECONDS, wall_seconds=WALL,
                helper=digest(Path(prior.__file__).read_bytes()),
                collector=digest(Path(__file__).read_bytes().split(b'\n# END OF COLLECTOR\n')[0]))


def collect(cache, directory):
    spec = protocol()
    require(peers.installed('highs') == spec['highs'], 'Wrong HiGHS version')
    models = panel.frozen()['models']
    order = list(panel.schedule(models))
    raw = panel.inputs(cache)
    directory.mkdir(parents=True, exist_ok=False)
    meta = dict(protocol=spec, machine=platform.machine(), system=platform.system(), python=platform.python_version())
    (directory/'meta.json').write_bytes(encode(meta))

    def queue(i):
        with (directory/f'q{i}.jsonl').open('xb') as stream:
            for task in order[i::spec['queues']]:
                data = raw[task['name']]
                require(task['queue'] == i and digest(data) == task['sha256'], 'Changed order or inputs')
                result = prior.attempt(data)
                stream.write(encode(dict(task, result=result))+b'\n')
                stream.flush()
                print(i, task['name'], task['repeat'], result['status'], round(result['elapsed_s'], 3), flush=True)

    with ThreadPoolExecutor(max_workers=spec['queues']) as pool:
        list(pool.map(queue, range(spec['queues'])))


# END OF COLLECTOR
ARCHIVE = '135dc6c349b9017bdb14aab2caa86bc40a630fa8afc411ae16e9db1513af43ea'


def archive(directory):
    order = list(panel.schedule(panel.frozen()['models']))
    lines = [(directory/'meta.json').read_bytes()]
    queues = [(directory/f'q{i}.jsonl').read_bytes().splitlines() for i in range(panel.base.QUEUES)]
    require(all(len(stream)*len(queues)==len(order) for stream in queues), 'Incomplete queue')
    lines.extend(queues[t['queue']][k//len(queues)] for k,t in enumerate(order))
    return b'\n'.join(lines)+b'\n'


def normalized(model, trial):
    elapsed = trial['elapsed_s']
    require(type(elapsed) in (int, float), 'Invalid elapsed time')
    if trial['status'] == 'wall_limit':
        require(elapsed >= WALL and set(trial) == {'elapsed_s', 'status'}, 'Invalid watchdog record')
    else:
        require(set(trial) == {'elapsed_s', 'status', 'cols', 'rows', 'integer', 'nodes',
                               'objective', 'bound', 'internal_s', 'setup_s'}, 'Unexpected record')
    return prior.normalized(model, trial)


def report(blob, cache=None):
    original = (PUBLIC/panel.JOURNAL).read_bytes()
    require(digest(original)==panel.ARCHIVE, 'Changed frozen comparison')
    models, samples, runs, _ = panel.audit(original, cache)
    order = list(panel.schedule(models))
    lines = blob.splitlines()
    require(len(lines)==1+len(order)==25, 'Missing reserve trials')
    machine = {k:runs['highs'][k] for k in ('machine','system','python')}
    require(lines[0]==encode(dict(protocol=protocol(), **machine)), 'Changed machine or protocol')
    frozen = panel.score(models,samples)
    by_name = {m['name']:m for m in models}
    for name in by_name:
        samples[name,'highs'] = []
    late = 0
    for line,task in zip(lines[1:],order,strict=True):
        record = decode(line)['result']
        require(line==encode(dict(task,result=record)), 'Different input, queue, or repeat')
        trial = normalized(by_name[task['name']],record)
        late += trial['elapsed_s'] > 10
        samples[task['name'],'highs'].append(trial)
    followup = panel.score(models,samples)
    require(not any(r['conflict'] for r in followup), 'Conflicting endpoints')
    rows = []
    for old,new in zip(frozen,followup,strict=True):
        row = dict(name=new['name'],group=new['group'],sha256=new['sha256'],reference=new['reference'])
        for label, result in [('v55',old['v55']),('highs_wall',old['highs']),('highs_full',new['highs'])]:
            row.update({label+'_'+k:result[k] for k in ('upper','lower','optimal','tight','gap_pct','median_ms')})
        for field in ('cost','bound'):
            row['v55_vs_wall_'+field] = old['highs_'+field]
            row['v55_vs_full_'+field] = new['highs_'+field]
        rows.append(row)
    csv = fresh39.csv_bytes(rows)
    before, after = panel.summarize(frozen), panel.summarize(followup)
    summary = dict(diagnostic_only=True, models=len(rows), trials=len(order), beyond_original_wall=late,
                   machine=machine, protocol=protocol(), v55=before['v55'], highs_wall=before['highs'],
                   highs_full=after['highs'], v55_vs_wall_cost=before['highs_cost'],
                   v55_vs_wall_bound=before['highs_bound'], v55_vs_full_cost=after['highs_cost'],
                   v55_vs_full_bound=after['highs_bound'],
                   sha256={JOURNAL:digest(blob), 'reserve.csv':digest(csv)},
                   note='Post-hoc HiGHS-only rerun. Original v55 endpoints unchanged. Full solver allowance '
                        'excludes startup and import. Fifteen-second parent watchdog. This follow-up has '
                        'no effect on the original ten-second decision. Timings are not directly comparable.')
    return {'reserve.csv':csv,'reserve.json':panel.prior.formatted(summary)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--collect',type=Path)
    group.add_argument('--publish',type=Path)
    group.add_argument('--check',action='store_true')
    group.add_argument('--replay',action='store_true')
    parser.add_argument('--cache',type=Path,default=panel.CACHE)
    parser.add_argument('--output',type=Path,default=PUBLIC)
    args = parser.parse_args()
    if args.collect:
        collect(args.cache,args.collect)
        return
    if args.publish:
        blob = archive(args.publish)
        files = {JOURNAL:blob,**report(blob,args.cache)}
        args.output.mkdir(exist_ok=True,parents=True)
        for k,v in files.items():
            with (args.output/k).open('xb') as stream:
                stream.write(v)
    else:
        blob = (PUBLIC/JOURNAL).read_bytes()
        require(digest(blob)==ARCHIVE, 'Changed reserve archive')
        for k,v in report(blob,args.cache if args.replay else None).items():
            require((PUBLIC/k).read_bytes()==v, 'Changed '+k)
    print('Checked 24 full-allowance HiGHS runs on 12 v55 models.')


if __name__ == '__main__':
    main()
