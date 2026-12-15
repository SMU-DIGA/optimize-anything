"""Frozen, cumulative MIPLIB experiment for rounds 13 and 14."""
import argparse
from collections import Counter
import gzip
from importlib.metadata import version
import os
from pathlib import Path
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic

import panel
from panel import CACHE, HERE, ROOT, WALL, REPEATS, RESERVE, decode, digest, encode, require
from run import THREADS, identity

PUBLIC = ROOT/'docs/rsi-v14'
PROTOCOL = 'a7096c8303a7c78d5b6ba4759f9aed50b0e63e7e511c57fb6a85fde2456c7d2c'
STAGES = ('v12', 'v13', 'v14')
POLISH, REFINE = 0.8, 1.5


def payload(cache, model):
    # The original 8 MiB benchmark staging cap truncates one larger input.
    # This transport limit is independent of the CLI and solver readers.
    with gzip.open(cache/'mip'/(model['name']+'.mps.gz'), 'rb') as stream:
        raw = stream.read(16*1024**2+1)
    require(len(raw) <= 16*1024**2 and digest(raw) == model['sha256'],
            'Original MPS mismatch '+model['name'])
    return raw


def screen():
    data = (PUBLIC/'protocol.json').read_bytes()
    require(digest(data) == PROTOCOL, 'Protocol changed')
    rules = decode(data)
    for path, key in [(PUBLIC/'feedback.json', 'feedback'), (panel.PUBLIC/'run.json', 'previous_run'),
                      (panel.PUBLIC/'results.csv', 'previous_results')]:
        require(digest(path.read_bytes()) == rules[key+'_sha256'], 'Changed '+path.name)
    require(rules['limits'] == dict(threads=1, seconds=WALL, worker_reserve_s=RESERVE,
                                    repetitions=REPEATS, polish_s=POLISH, refine_s=REFINE), 'Limits changed')
    related = set(rules['related'])
    held = {n for group in rules['held_out_groups'] for n in group}
    models = panel.screen()
    for name, m in models.items():
        if m['split'] != 'outside':
            m['split'] = 'regression'
        elif m['variables'] <= 2048 and m['constraints'] <= 4096:
            m['split'] = 'related' if name in related else 'held_out'
    for group, expected in [('related', related), ('held_out', held)]:
        require({n for n, m in models.items() if m['split'] == group} == expected, 'Wrong '+group)
    require(Counter(m['split'] for m in models.values()) ==
            dict(regression=28, related=5, held_out=9, outside=198), 'Unexpected split')
    return models


def schedule(models):
    for repeat in range(REPEATS):
        for name in sorted(models, key=lambda n: digest(encode([repeat, n]))):
            if models[name]['split'] != 'outside':
                yield dict(name=name, repeat=repeat, sha256=models[name]['sha256'])


def frozen():
    source = panel.frozen()['source']
    require(source == decode((panel.PUBLIC/'run.json').read_bytes())['source'], 'Changed v12 sources')
    for filename in ('rounds.py', 'improve.py', 'polish.py', 'refine.py'):
        path = HERE/filename
        source[str(path.relative_to(ROOT))] = digest(path.read_bytes())
    return dict(protocol=PROTOCOL, schedule=digest(encode(list(schedule(screen())))), source=source)


def attempt(path, binary):
    env = dict(os.environ, **{key: '1' for key in THREADS})
    start = monotonic()
    command = [sys.executable, HERE/'improve.py', path, binary, str(start), str(start+WALL-RESERVE),
               str(POLISH), str(REFINE)]
    with subprocess.Popen(command, cwd=path.parent, env=env, start_new_session=True,
                          stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE) as proc:
        try:
            _, err = proc.communicate(timeout=max(0, WALL-(monotonic()-start)))
        except subprocess.TimeoutExpired:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            proc.communicate()
            return dict(status='wall_limit', wall_s=monotonic()-start)
        wall = monotonic()-start
        if wall > WALL:
            return dict(status='wall_limit', wall_s=wall)
        if proc.returncode:
            print('Worker failure', proc.returncode, err[-400:], flush=True)
            return dict(status='worker_error', wall_s=wall)
    return dict(decode((path.parent/'stages.json').read_bytes()), status='ok', wall_s=wall)


def run(build, cache, output):
    models = screen()
    meta = dict(**frozen(), fallback=identity(build), highspy=version('highspy'))
    require(meta['highspy'] == '1.10.0', 'Expected HiGHS 1.10.0')
    output.mkdir(parents=True, exist_ok=False)
    (output/'run.json').write_bytes(encode(meta)+b'\n')
    print('Frozen sources and schedule', digest(encode(meta)), flush=True)
    steps = list(schedule(models))
    inputs = {n: payload(cache, m) for n, m in models.items() if m['split'] != 'outside'}
    seen = set()
    with gzip.GzipFile(str(output/'proofs.jsonl.gz'), mode='xb', mtime=0) as proofs, \
            gzip.GzipFile(str(output/'trials.jsonl.gz'), mode='xb', mtime=0) as trials:
        def store(record, fields):
            witness = {k: record.pop(k) for k in fields if k in record}
            if witness:
                data = encode(witness)
                key = record['proof_sha256'] = digest(data)
                if key not in seen:
                    proofs.write(data+b'\n')
                    seen.add(key)

        for i, step in enumerate(steps, 1):
            raw = inputs[step['name']]
            with TemporaryDirectory() as directory:
                path = Path(directory).resolve()/'model.mps'
                path.write_bytes(raw)
                result = attempt(path, build/'v5-oa')
                require(path.read_bytes() == raw, 'Changed input')
            if result['status'] == 'ok':
                store(result['v12']['record'], ('proof', 'bundle'))
                for engine in STAGES[1:]:
                    for event in result[engine]['events']:
                        event['model'] = step['sha256']
                        store(event, ('model', 'point'))
            trials.write(encode(dict(**step, result=result))+b'\n')
            if i % 6 == 0:
                trials.flush()
                print(i, '/', len(steps), flush=True)
    require(frozen()['source'] == meta['source'] and identity(build) == meta['fallback'],
            'Worker or binary changed')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--build', type=Path, required=True)
    parser.add_argument('--cache', type=Path, default=CACHE)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    run(args.build.resolve(), args.cache, args.output)
