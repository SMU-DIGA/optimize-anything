"""Cold, bounded runs of the installed CLI. Save witnesses before scoring them."""
import argparse
import csv
import gzip
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
from tempfile import TemporaryDirectory
from time import monotonic

ROOT = Path(__file__).resolve().parents[3]
PUBLIC = ROOT/'docs/rsi-v31'
REPEATS = {'lp':2, 'mip':3}
EXPANDED = PUBLIC.with_name('rsi-v38')
PANEL_SHA = 'e034223cd21df1f77cf3af0ccdb11e29b5b4f15a1887945f9dd64ab1b64d2355'


def digest(data):
    return hashlib.sha256(data).hexdigest()


def rows(path):
    with path.open() as f:
        return list(csv.DictReader(f))


def encode(data):
    return json.dumps(data, sort_keys=True, allow_nan=False, separators=(',', ':')).encode()


def cases():
    catalog = {(k, r['name']):r for k in REPEATS for r in rows(ROOT/f'docs/benchmarks/{k}.csv')}
    keys = [(r['family'], r['name']) for r in rows(ROOT/'docs/peers/results.csv')
            if r['engine'] == 'copt' and r['ran'] == '1']
    if len(set(keys)) != 131 or len(keys) != 131:
        raise ValueError('Peer panel changed')
    return {k:catalog[k]['sha256'] for k in keys}


def additional():
    path = EXPANDED/'expanded.csv'
    if digest(path.read_bytes()) != PANEL_SHA:
        raise ValueError('Changed expansion panel')
    prior = {r['name'] for r in rows(ROOT/'docs/peers/results.csv') if r['family']=='mip'}
    selected = [r for r in rows(ROOT/'docs/benchmarks/mip.csv') if r['name'] not in prior
                and int(r['variables']) <= 8192 and int(r['constraints']) <= 16384]
    if (len(prior)!=64 or len(selected)!=31 or
        [{k:r[k] for k in ('name','variables','constraints','sha256')} for r in selected] != rows(path)):
        raise ValueError('Unexpected expansion eligibility')
    return {('mip',r['name']):r['sha256'] for r in selected}


def load(key, fingerprint):
    family, name = key
    path = ROOT/'artifacts/benchmarks'/family/(name+'.mps')
    raw = path.read_bytes() if family == 'lp' else gzip.decompress(path.with_suffix('.mps.gz').read_bytes())
    if digest(raw) != fingerprint:
        raise ValueError('Unexpected source ' + name)
    return raw


def attempt(binary, original, witness, family, mode, keys=None):
    command = [binary,'solve',original,'--json','--rsi-trace','--output',witness]
    if mode == 'hybrid':
        command.append('--hybrid')
    start = monotonic()
    with subprocess.Popen(command, cwd=original.parent, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, start_new_session=True) as proc:
        try:
            out, err = proc.communicate(timeout=max(.001, start+10-monotonic()))
        except subprocess.TimeoutExpired:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                # A restricted host may require draining the alarm-bounded worker.
                pass
            proc.communicate()
            return 'timeout', monotonic()-start, {}
    seconds = monotonic()-start
    if seconds > 10:
        return 'timeout', seconds, {}
    if proc.returncode == 1 and not out and keys is not None:
        return 'rejected', seconds, {}
    if proc.returncode not in (0,1) or not out:
        raise RuntimeError((proc.returncode, err[-500:]))
    response = json.loads(out)
    proof = response['bundle']
    if proof:
        if proc.returncode or json.loads(witness.read_bytes()) != proof:
            raise ValueError('Missing exported proof')
        replay = json.loads(subprocess.check_output([binary,'verify',witness,'--model',original,'--json'],
                                                    cwd=original.parent, timeout=35))
        if (not replay['accepted'] or replay['claim'] != response['verification']['claim'] or
            any(replay[k] != response['result'][k]
                for k in ('objective','global_bound','absolute_gap','solution','columns'))):
            raise ValueError('CLI replay mismatch')
    elif not proc.returncode or response['verification']['accepted']:
        raise ValueError('Invalid success status')
    stamps = response['stages']
    records = {}
    if keys is None:
        keys = ('24', '25') if family == 'lp' else ('30','32','33','34')
    if mode == 'hybrid':
        keys = ('hybrid',)
    for i in keys:
        t, proposal = stamps[i]
        if proposal == 'final':
            proposal = proof['evidence'] if proof else None
        if proposal and all(v is None for v in proposal.values()):
            proposal = None
        records[str(i)] = [t, proposal]
    return response['verification']['claim'], seconds, records


def run(binary, output, family, shard, shards, mode, extend=False):
    output = output / mode
    output.mkdir(parents=True, exist_ok=True)
    extra = additional() if extend else {}
    data = cases() | extra
    binary = binary.resolve()
    frozen = digest(binary.read_bytes())
    selected = [k for k in data if k[0] == family][shard::shards]
    for repeat in range(REPEATS[family]):
        for key in sorted(selected,key=lambda k:digest(encode([repeat, *k]))):
            path = output/f'{family}-{key[1]}-{repeat}.json.gz'
            if path.exists():
                raise FileExistsError(path)
            raw = load(key,data[key])
            with TemporaryDirectory() as tmp:
                original = Path(tmp).resolve()/'input.mps'
                original.write_bytes(raw)
                keys = None
                if extend:
                    keys = ('38',) if key in extra else ('34','35','36','37')
                state, seconds, stages = attempt(binary, original, original.with_suffix('.json'),
                                                 family, mode, keys)
                if original.read_bytes() != raw:
                    raise ValueError('Modified input')
            trial = dict(mode=mode,family=family,name=key[1],repeat=repeat,sha256=data[key],binary=frozen,
                         state=state,seconds=round(seconds,6),stages=stages)
            path.write_bytes(gzip.compress(encode(trial), compresslevel=2, mtime=0))
            print(family,key[1],repeat,state,round(seconds,3),flush=True)
    if digest(binary.read_bytes()) != frozen:
        raise ValueError('Changed executable')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--binary',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--family',choices=REPEATS,required=True)
    parser.add_argument('--shard',type=int,default=0)
    parser.add_argument('--shards',type=int,default=1)
    parser.add_argument('--mode',choices=('default','hybrid'),default='default')
    parser.add_argument('--extend',action='store_true',help='v35–38 and the larger MILP panel')
    opt=parser.parse_args()
    if opt.extend and opt.family!='mip':
        parser.error('Extension requires MILP')
    if opt.mode=='hybrid' and opt.family!='mip':
        parser.error('Hybrid requires MILP')
    if not 0 <= opt.shard < opt.shards:
        parser.error('Expect 0 <= shard < shards')
    run(opt.binary,opt.output,opt.family,opt.shard,opt.shards,opt.mode,opt.extend)
