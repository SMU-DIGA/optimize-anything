"""Serial MIPLIB v14 → v17 → v18 → v19. Only inputs and code enter each worker."""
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

import rounds
from rounds import CACHE, HERE, ROOT, WALL, REPEATS, RESERVE, decode, digest, encode, require
from run import THREADS, identity

PUBLIC = ROOT/'docs/rsi-v19'
PROTOCOL = '21d13aa174c130680e89e053bb95c7efbf385412f65c524866c1061ac867e12e'
STAGES = ('v14', 'v17', 'v18', 'v19')
BUDGETS = dict(v17=1.2, v18=1.0, v19=1.2)
SPLITS = ('regression', 'related', 'held_out')


def screen():
    data = (PUBLIC/'protocol.json').read_bytes()
    require(digest(data) == PROTOCOL, 'Changed v19 protocol')
    rules = decode(data)
    require(rules['limits'] == dict(threads=1, seconds=WALL, worker_reserve_s=RESERVE,
                                    repetitions=REPEATS, **BUDGETS), 'Changed limits')
    for path, key in [(PUBLIC/'feedback.json', 'feedback'), (rounds.PUBLIC/'run.json', 'previous_run'),
                      (rounds.PUBLIC/'results.csv', 'previous_results')]:
        require(digest(path.read_bytes()) == rules[key+'_sha256'], 'Changed '+path.name)
    models = rounds.screen()
    for name, row in models.items():
        if row['split'] != 'outside':
            row['split'] = 'regression'
        elif row['variables'] <= 3072 and row['constraints'] <= 6144:
            row['split'] = 'related' if name in rules['related'] else 'held_out'
    held = [n for group in rules['held_out_groups'] for n in group]
    for key, names in [('related', rules['related']), ('held_out', held)]:
        require(sorted(n for n, r in models.items() if r['split'] == key) == sorted(names),
                'Changed '+key+' families')
    require(Counter(r['split'] for r in models.values()) ==
            dict(regression=42, related=6, held_out=16, outside=176), 'Changed cohort')
    return models


def payload(cache, spec):
    with gzip.open(cache/'mip'/(spec['name']+'.mps.gz'), 'rb') as stream:
        data = stream.read(64*1024**2+1)
    require(len(data) <= 64*1024**2 and digest(data) == spec['sha256'], 'Wrong input '+spec['name'])
    return data


def frozen():
    source = rounds.frozen()['source']
    require(source == decode((rounds.PUBLIC/'run.json').read_bytes())['source'], 'Changed v14')
    for name in ('cascade', 'series', 'check17', 'bounds17', 'repair18', 'neighborhood19',
                 'audit', 'review'):
        path = HERE/(name+'.py')
        source[str(path.relative_to(ROOT))] = digest(path.read_bytes())
    return dict(source=source, protocol=PROTOCOL, schedule=digest(encode(list(rounds.schedule(screen())))))


def launch(path, binary):
    env = dict(os.environ, **{key: '1' for key in THREADS})
    start = monotonic()
    args = (start, start+WALL-RESERVE, rounds.POLISH, rounds.REFINE, *BUDGETS.values())
    command = [sys.executable, HERE/'cascade.py', path, binary, *map(str, args)]
    with subprocess.Popen(command, cwd=path.parent, env=env, start_new_session=True,
                          stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE) as proc:
        try:
            _, errors = proc.communicate(timeout=max(0, WALL-(monotonic()-start)))
        except subprocess.TimeoutExpired:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            proc.communicate()
            return dict(status='wall_limit', wall_s=monotonic()-start)
        elapsed = monotonic()-start
        if elapsed > WALL:
            return dict(status='wall_limit', wall_s=elapsed)
        if proc.returncode:
            print('Worker exit', proc.returncode, errors[-400:], flush=True)
            return dict(status='worker_error', wall_s=elapsed)
    return dict(decode((path.parent/'stages.json').read_bytes()), status='ok', wall_s=elapsed)


def archive(result, sha, proofs, seen):
    def store(item, fields):
        witness = {k:item.pop(k) for k in fields if k in item}
        if witness:
            body = encode(witness)
            key = item['proof_sha256'] = digest(body)
            if key not in seen:
                proofs.write(body+b'\n')
                seen.add(key)

    if result['status'] != 'ok':
        return
    store(result['v12']['record'], ('proof', 'bundle'))
    if 'certificate' in result['v17']:
        result['v17']['model'] = sha
        store(result['v17'], ('model', 'certificate'))
    for stage in ('v13', 'v14', 'v18', 'v19'):
        for event in result[stage]['events']:
            event['model'] = sha
            store(event, ('model', 'point'))


def run(build, cache, output):
    models = screen()
    meta = dict(**frozen(), fallback=identity(build), highspy=version('highspy'))
    require(meta['highspy'] == '1.10.0', 'Expected HiGHS 1.10.0')
    output.mkdir(parents=True, exist_ok=False)
    (output/'run.json').write_bytes(encode(meta)+b'\n')
    print('Frozen sources and schedule', digest(encode(meta)), flush=True)
    steps = list(rounds.schedule(models))
    inputs = {n:payload(cache, spec) for n,spec in models.items() if spec['split'] != 'outside'}
    seen = set()
    with gzip.GzipFile(str(output/'proofs.jsonl.gz'), mode='xb', mtime=0) as proofs, \
            gzip.GzipFile(str(output/'trials.jsonl.gz'), mode='xb', mtime=0) as trials:
        for i, step in enumerate(steps, 1):
            data = inputs[step['name']]
            with TemporaryDirectory() as directory:
                path = Path(directory).resolve()/'model.mps'
                path.write_bytes(data)
                result = launch(path, build/'v5-oa')
                require(path.read_bytes() == data, 'Changed input')
            archive(result, step['sha256'], proofs, seen)
            trials.write(encode(dict(**step, result=result))+b'\n')
            if i % 8 == 0:
                trials.flush()
                print(i, '/', len(steps), flush=True)
    require(meta['source'] == frozen()['source'] and meta['fallback'] == identity(build),
            'Sources or binaries changed')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--build', type=Path, required=True)
    parser.add_argument('--cache', type=Path, default=CACHE)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    run(args.build.resolve(), args.cache, args.output)
