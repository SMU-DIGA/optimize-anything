"""Post-hoc HiGHS sensitivity on the v54 panel with a full internal 10 s."""
import json
from pathlib import Path
import sys
from time import monotonic

SOLVER_SECONDS = 10.0
WALL = 15


def worker(filename, start, output):
    # Reuse the exact peer setup and callbacks. Only this fresh process
    # replaces the remaining-time calculation with a fixed allowance.
    import peers_worker as cli
    setup = []

    def internal(_):
        setup.append(monotonic()-start)
        return SOLVER_SECONDS

    cli.remaining = internal
    result = cli.highs(Path(filename), None, cli.Clock(start))
    if len(setup) != 1:
        raise RuntimeError('Expected one time-limit setting')
    for key in ('objective', 'bound'):
        result[key] = cli.finite(result.get(key))
    result.update(setup_s=setup[0], internal_s=SOLVER_SECONDS)
    Path(output).write_text(json.dumps(result, allow_nan=False))


if __name__ == '__main__' and sys.argv[1:2] == ['--worker']:
    worker(sys.argv[2], float(sys.argv[3]), sys.argv[4])
    raise SystemExit


import argparse
from concurrent.futures import ThreadPoolExecutor
import os
import platform
import subprocess
from tempfile import TemporaryDirectory

from . import external54 as panel, fresh39, peers
from .peers import digest, encode, decode, require

PUBLIC = panel.PUBLIC
JOURNAL = 'reserve-trials.jsonl'


def protocol():
    spec = panel.frozen()
    return dict(diagnostic_only=True, original_protocol=panel.FROZEN, original_trials=panel.ARCHIVE,
                highs=spec['highs'], queues=spec['queues'], repeats=spec['repeats'], threads=spec['threads'],
                worker=digest((peers.HERE/'peers_worker.py').read_bytes()), schedule=spec['schedule_sha256'],
                internal_seconds=SOLVER_SECONDS, wall_seconds=WALL,
                collector=digest(Path(__file__).read_bytes().split(b'\n# END OF COLLECTOR\n')[0]))


def attempt(data):
    with TemporaryDirectory() as folder:
        root = Path(folder).resolve()
        path, out = root/'input.mps', root/'result.json'
        path.write_bytes(data)
        env = dict(os.environ, PYTHONPATH=str(peers.LIBRARIES['highs']))
        start = monotonic()
        command = [sys.executable, str(Path(__file__).resolve()), '--worker', str(path), repr(start), str(out)]
        try:
            run = subprocess.run(command, cwd=root, env=env, capture_output=True, timeout=WALL)
        except subprocess.TimeoutExpired:
            return dict(status='wall_limit', elapsed_s=monotonic()-start)
        elapsed = monotonic()-start
        require(run.returncode==0 and out.exists(), f'Peer failed {run.stderr[:240]!r}')
        require(path.read_bytes()==data, 'Changed original')
        return dict(decode(out.read_bytes()), elapsed_s=elapsed)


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
                require(task['queue']==i and digest(data)==task['sha256'], 'Changed order or inputs')
                result = attempt(data)
                stream.write(encode(dict(task,result=result))+b'\n')
                stream.flush()
                print(i,task['name'],task['repeat'],result['status'],round(result['elapsed_s'],3),flush=True)

    with ThreadPoolExecutor(max_workers=spec['queues']) as pool:
        list(pool.map(queue, range(spec['queues'])))


# END OF COLLECTOR
ARCHIVE = '38dc3ff288eb3b83343f4c92fb94be2c0f3d62c7c9e6d338d6df4d72fd306e6f'


def archive(directory):
    order = list(panel.schedule(panel.frozen()['models']))
    lines = [(directory/'meta.json').read_bytes()]
    queues = [(directory/f'q{i}.jsonl').read_bytes().splitlines() for i in range(panel.base.QUEUES)]
    require(all(len(stream)*len(queues)==len(order) for stream in queues), 'Incomplete queue')
    lines.extend(queues[t['queue']][k//len(queues)] for k,t in enumerate(order))
    return b'\n'.join(lines)+b'\n'


def normalized(model, trial):
    # The original ten-second wall filter would discard legitimate results
    # here. This follow-up accepts the full 15-second watchdog window.
    elapsed = trial['elapsed_s']
    require(0 < elapsed < 60, 'Invalid elapsed time')
    if trial['status']=='wall_limit' or elapsed > WALL:
        return dict(elapsed_s=elapsed, status='wall_limit', objective=None, bound=None)
    require(trial['status'] in ('optimal','time_limit') and trial['integer'] is True
            and trial['cols']==model['variables'] and trial['rows']==model['constraints']
            and trial['internal_s']==SOLVER_SECONDS and 0 < trial['setup_s'] < elapsed
            and type(trial['nodes']) is int and trial['nodes']>=0, 'Unexpected solver record')
    for k in ('objective','bound'):
        value = trial[k]
        require(value is None or (type(value) in (int,float) and abs(value)<1e29), 'Invalid endpoint')
    if trial['status']=='optimal':
        u,b = trial['objective'],trial['bound']
        require(None not in (u,b) and abs(u-b)<=1e-6*max(1,abs(u)), 'Invalid numerical optimum')
    return trial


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
        for label, result in [('v54',old['v54']),('highs_wall',old['highs']),('highs_full',new['highs'])]:
            row.update({label+'_'+k:result[k] for k in ('upper','lower','optimal','tight','gap_pct','median_ms')})
        for field in ('cost','bound'):
            row['v54_vs_wall_'+field] = old['highs_'+field]
            row['v54_vs_full_'+field] = new['highs_'+field]
        rows.append(row)
    csv = fresh39.csv_bytes(rows)
    before, after = panel.summarize(frozen), panel.summarize(followup)
    summary = dict(diagnostic_only=True, models=len(rows), trials=len(order), beyond_original_wall=late,
                   machine=machine, protocol=protocol(), v54=before['v54'], highs_wall=before['highs'],
                   highs_full=after['highs'], v54_vs_wall_cost=before['highs_cost'],
                   v54_vs_wall_bound=before['highs_bound'], v54_vs_full_cost=after['highs_cost'],
                   v54_vs_full_bound=after['highs_bound'],
                   sha256={JOURNAL:digest(blob), 'reserve.csv':digest(csv)},
                   note='Post-hoc HiGHS-only rerun. Original v54 endpoints unchanged. Full solver allowance '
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
    print('Checked 24 full-allowance HiGHS runs on 12 v54 models.')


if __name__ == '__main__':
    main()
