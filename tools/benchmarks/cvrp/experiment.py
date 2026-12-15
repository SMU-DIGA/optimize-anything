"""Freeze and run the public CVRP X comparison. No synthetic or reference routes enter the worker."""
import argparse
import gzip
from hashlib import sha256
from itertools import permutations
import json
from pathlib import Path
import platform
import subprocess
from tempfile import TemporaryDirectory
from time import monotonic_ns

from . import catalog

HERE = Path(__file__).resolve().parent
PUBLIC = catalog.INDEX.parent
METHODS = ('savings', 'descent', 'iterated')
FLAGS = ['--edition', '2021', '-O']
WALL = 5
REPEATS = 2
BINS = (200, 400, 600, 800, 1000)


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def encode(o):
    return json.dumps(o, separators=(',',':'), sort_keys=True, allow_nan=False).encode()


def decode(b):
    def unique(items):
        result = dict(items)
        require(len(items)==len(result), 'Duplicate JSON key')
        return result
    return json.loads(b, object_pairs_hook=unique)


def digest(raw):
    return sha256(raw).hexdigest()


def schedule(rows):
    orders = list(permutations(METHODS))
    for rep in range(1,REPEATS+1):
        for r in sorted(rows, key=lambda m:digest(encode([m['sha256'],rep]))):
            order = orders[int(r['sha256'],16)%len(orders)]
            for position, method in enumerate(order if rep==1 else reversed(order),1):
                yield dict(name=r['name'],sha256=r['sha256'],repeat=rep,position=position,method=method)


def protocol():
    rows = catalog.catalog()
    trials = list(schedule(rows))
    sources = {file:digest((HERE/file).read_bytes()) for file in
               ('worker.rs','experiment.py','catalog.py','bounds.py','verify.py')}
    return dict(population='All 100 Uchoa X models. First CVRP experiment, no tuning on X. '
                'All become regression cases after this run.', catalog=catalog.INDEX_SHA256,
                methods=METHODS, source=sources, models=len(rows), attempts=len(trials),
                schedule_sha256=digest(encode(trials)), rustc_flags=FLAGS, repeats=REPEATS,
                wall_s=WALL, threads=1, customer_bin_upper=BINS,
                task='Free route count. Each customer exactly once. Depot returns, capacity, '
                     'rounded EUC_2D integer distances. Minimize total distance.',
                controls='One serial process per attempt, original input bytes via stdin. '
                         'Wall time includes startup and input. External verification excluded. '
                         'Reverse order on repeat. No warm starts, reference costs or route files.',
                design='savings: parallel Clarke-Wright plus intra-route 2-opt. descent adds up to '
                       'eight sweeps of relocations, swaps and 2-opt*. iterated also tries eight '
                       'deterministic removals and greedy repairs with descent, keeping the best.',
                primary='Retain iterated for research if all 100 verify on both repeats, no worse '
                        'cost than savings on any model and the median of per-model reference '
                        'gaps drops by at least one percentage point. No speed claim.',
                reporting='Worst checked cost over both trials. Gap percent = 100*(cost/reference-1). '
                          'Report all failures. Summaries on passed pairs only. Median wall time '
                          'over per-model two-run medians in ms. Wins/ties/losses vs savings. '
                          'Split by CVRPLIB optimal flag and by customer bins. No official rank.',
                proof='Independent lower = max(degree, radial) from original integer edge costs. '
                      'Require equality to this bound for proof. Matching the reference alone '
                      'does not count as an independent proof.')


def frozen():
    value = protocol()
    require((PUBLIC/'protocol.json').read_bytes()==encode(value)+b'\n', 'Changed CVRP protocol')
    return value


def attempt(binary, method, raw, directory):
    start = monotonic_ns()
    try:
        run = subprocess.run([binary,method], input=raw, capture_output=True,
                             timeout=WALL, cwd=directory)
    except subprocess.TimeoutExpired:
        return dict(status='timeout', elapsed_ns=monotonic_ns()-start)
    elapsed = monotonic_ns()-start
    if elapsed > WALL*10**9:
        return dict(status='timeout', elapsed_ns=elapsed)
    if run.returncode:
        return dict(status='worker_error', elapsed_ns=elapsed, returncode=run.returncode)
    try:
        result = decode(run.stdout)
        require(isinstance(result,dict) and set(result)=={'cost','routes'},'Unexpected result')
        encode(result)
    except (ValueError,TypeError):
        return dict(status='bad_output', elapsed_ns=elapsed)
    return dict(status='submitted',elapsed_ns=elapsed,**result)


def run(cache, output):
    rules = frozen()
    rows = catalog.catalog()
    files = catalog.originals(cache)
    inputs = {k:p.read_bytes() for k,p in files.items()}
    output.mkdir(parents=True, exist_ok=False)
    with TemporaryDirectory() as tmp:
        binary = Path(tmp).resolve()/'route'
        subprocess.run(['rustc',*FLAGS,HERE/'worker.rs','-o',binary],check=True)
        info = dict(protocol=digest(encode(rules)+b'\n'), binary_sha256=digest(binary.read_bytes()),
                    rustc=subprocess.check_output(['rustc','--version'],text=True).strip(),
                    platform=platform.platform(),python=platform.python_version())
        (output/'run.json').write_bytes(encode(info)+b'\n')
        with gzip.GzipFile(str(output/'routes.jsonl.gz'),mode='xb',mtime=0) as out:
            for i,slot in enumerate(schedule(rows),1):
                raw = inputs[slot['name']]
                require(digest(raw)==slot['sha256'], 'Changed input')
                with TemporaryDirectory() as work:
                    record = attempt(binary, slot['method'], raw, work)
                out.write(encode(dict(**slot,**record))+b'\n')
                if i%100==0:
                    print(i, 'attempts', flush=True)
        require(digest(binary.read_bytes())==info['binary_sha256'] and frozen()==rules,
                'Worker changed during experiment')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--freeze', action='store_true')
    mode.add_argument('--check', action='store_true')
    mode.add_argument('--run', type=Path, help='Fresh output directory')
    parser.add_argument('--cache', type=Path, default=catalog.CACHE)
    args = parser.parse_args()
    if args.freeze:
        with (PUBLIC/'protocol.json').open('xb') as out:
            out.write(encode(protocol())+b'\n')
    if args.run:
        run(args.cache,args.run)
    print('Frozen CVRP X comparison:',frozen()['attempts'],'attempts')
