"""Cold-start MPS collector. Inputs contain no reference values or instance names.

Each model gets both engines twice in alternating order. The CLI must also
reproduce its claims in a separate verify invocation. Never discard a trial.
A stopped HiGHS run keeps the last incumbent it reported before its deadline.
"""
from concurrent.futures import ThreadPoolExecutor
import gzip
from hashlib import sha256
from math import isfinite
import os
from pathlib import Path
import platform
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic_ns

from .peers import decode, digest, encode, require

HERE = Path(__file__).resolve().parent
# Final reports use the standard limit. The quick one is the CLI default, kept
# for development and for comparison with the archived v55 to v57 runs.
TIERS = {'quick': 10, 'standard': 30}
WALL = TIERS['standard']
RESERVE = 0.25
REPEATS = 2
QUEUES = 2
HIGHS = '1.10.0'
WORKER = HERE/'final_worker.py'
# Journals collected before incumbents were kept. Their collector is pinned by digest.
LEGACY = 'oa-final-mps-1'
LEGACY_WORKER = HERE/'peers_worker.py'
LEGACY_COLLECTOR = 'abef73404d0eb55ae7fbbe7c11438acb73ecd9db972a49c9240edf970bc6b1ae'
THREADS = ('OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','VECLIB_MAXIMUM_THREADS')
LIMIT = 16 * 1024**2
SCHEMA = 'oa-final-mps-2'


def file_sha(path):
    h = sha256()
    with path.open('rb') as stream:
        while data := stream.read(1 << 20):
            h.update(data)
    return h.hexdigest()


def identity(binary, python, adaptive, tier='standard'):
    packages = subprocess.check_output([str(python),'-I','-c',
        "import highspy,numpy,sys,json; print(json.dumps([sys.version.split()[0],"
        "highspy.Highs().version(),numpy.__version__]))"],timeout=30)
    py, version, numpy = decode(packages)
    require(version==HIGHS, 'Wrong HiGHS version')
    return dict(schema=SCHEMA, binary_sha256=file_sha(binary), python=py, highs=version, numpy=numpy,
                cli_flags=['--adaptive'] if adaptive else [], machine=platform.machine(),
                system=platform.system(), queues=QUEUES, repeats=REPEATS, threads=1,
                tier=tier, wall_seconds=TIERS[tier], worker_sha256=file_sha(WORKER),
                collector_sha256=file_sha(Path(__file__)))


def order(index):
    for repeat in range(REPEATS):
        for engine in (('oa','highs') if (index+repeat)%2==0 else ('highs','oa')):
            yield repeat,engine


def checkpoint(path, wall):
    """The last incumbent a stopped HiGHS run reported before its own deadline."""
    try:
        kept = decode(path.read_bytes())
        objective, bound, at = kept['objective'], kept['bound'], kept['at_s']
        ok = (kept['status']=='checkpoint' and type(objective) is float and isfinite(objective)
              and (bound is None or type(bound) is float and isfinite(bound))
              and type(at) is float and 0 <= at <= wall-RESERVE)
    except (ValueError,TypeError,KeyError,OSError):
        return None
    return dict(objective=objective,bound=bound) if ok else None


def attempt(engine, path, binary, python, flags, env, wall=WALL):
    proof = path.with_suffix('.json')
    output = path.with_suffix('.peer')
    partial = output.with_name(output.name+'.partial')
    for file in (proof,output,partial):
        file.unlink(missing_ok=True)
    start = monotonic_ns()
    if engine=='oa':
        # Packages before the time option always use the quick limit.
        limit = [] if wall==TIERS['quick'] else ['--time-limit',str(wall)]
        cmd = [binary,'solve',path,*flags,*limit,'--json','--output',proof]
    else:
        # Same interpreter, LP library, thread count and solver wall as OA.
        # Allow a short shutdown margin inside the common external deadline.
        cmd = [python,'-I',WORKER,path,repr(start/1e9),repr(start/1e9+wall-RESERVE),output]
    answer = dict(status='error',objective=None,bound=None,proof=None,elapsed_ns=None)
    try:
        proc = subprocess.run(cmd,capture_output=True,cwd=path.parent,env=env,timeout=wall)
    except subprocess.TimeoutExpired:
        proc = None
    answer['elapsed_ns'] = elapsed = monotonic_ns()-start
    if proc is None or elapsed > wall*10**9:
        kept = checkpoint(partial,wall) if engine=='highs' else None
        return dict(answer,status='checkpoint',**kept) if kept else dict(answer,status='wall_limit')
    if engine=='highs':
        if proc.returncode or not output.is_file():
            return answer
        try:
            result = decode(output.read_bytes())
            return dict(answer,status=result['status'],objective=result['objective'],bound=result['bound'])
        except (ValueError,TypeError,KeyError):
            return answer
    if path.stat().st_size>LIMIT and proc.returncode==1 and not proc.stdout:
        return dict(answer,status='unsupported_size')
    if proc.returncode==1 and not proc.stdout:
        return dict(answer,status='rejected')
    try:
        result = decode(proc.stdout)
        bundle = result['bundle']
        if bundle is None and proc.returncode==1 and not result['verification']['accepted']:
            return dict(answer,status='no_claim')
        require(proc.returncode==0 and result['verification']['accepted']
                and decode(proof.read_bytes())==bundle,'Missing CLI export')
        checked = subprocess.run([binary,'verify',proof,'--model',path,'--json'],env=env,
                                 cwd=path.parent,capture_output=True,timeout=60,check=True)
        verified = decode(checked.stdout)
        require(verified['accepted'] and verified['claim']==result['result']['status']
                and verified['claim']==result['verification']['claim']
                and all(verified[k]==result['result'][k] for k in
                        ('solution','columns','objective','global_bound','absolute_gap')),
                'Verification mismatch')
        return dict(answer,status=verified['claim'],objective=verified['objective'],
                    bound=verified['global_bound'],proof=bundle)
    except (ValueError,TypeError,KeyError,OSError,subprocess.SubprocessError):
        return dict(answer,status='invalid_proof')


def collect(track, rows, sources, directory, binary, python, adaptive, tier='standard'):
    """Input staging and independent verification are outside the timed processes."""
    require(tier in TIERS, 'Unknown time tier')
    require(rows and all(r['format']=='mps' and r['sense']=='min' for r in rows),
            'This collector only implements minimization MPS')
    binary, python = binary.resolve(strict=True),python.absolute()
    meta = dict(identity(binary,python,adaptive,tier),track=track,population_sha256=digest(encode(rows)))
    wall = TIERS[tier]
    env = dict(os.environ,OA_MPS_PYTHON=str(python),**{k:'1' for k in THREADS})
    directory.mkdir(parents=True,exist_ok=False)
    parts = directory/'parts'
    parts.mkdir()

    def model(i, row, source):
        from .final_linear import stage
        with TemporaryDirectory() as td:
            path = Path(td).resolve()/'input.mps'
            if isinstance(source,Path):
                stage(row,source,path)
            else:
                require(len(source)==int(row['bytes']) and digest(source)==row['sha256'],'Changed MPS')
                path.write_bytes(source)
            records = []
            for repeat,engine in order(i):
                run = attempt(engine,path,binary,python,meta['cli_flags'],env,wall)
                require(file_sha(path)==row['sha256'],'Solver changed model')
                records.append(dict(run,suite=row['suite'],name=row['name'],sha256=row['sha256'],
                                    engine=engine,repeat=repeat))
            with (parts/f'{i:05}.gz').open('xb') as file:
                file.write(gzip.compress(b''.join(encode(t)+b'\n' for t in records),mtime=0))
            print(i+1,len(rows),row['suite'],row['name'],*[t['status'] for t in records],flush=True)

    pending = []
    by_id = {(r['suite'],r['name']):i for i,r in enumerate(rows)}
    seen = set()
    with ThreadPoolExecutor(QUEUES) as pool:
        for row, source in sources:
            i = by_id[row['suite'],row['name']]
            require(row==rows[i] and i not in seen,'Duplicate or modified model')
            seen.add(i)
            pending.append(pool.submit(model,i,row,source))
            if len(pending)==QUEUES:
                pending.pop(0).result()
        for job in pending:
            job.result()
    require(len(seen)==len(rows),'Missing inputs')
    require(all(meta[k]==v for k,v in identity(binary,python,adaptive,tier).items()),'Changed environment')
    # Concatenated gzip streams avoid holding all models or all witnesses in memory.
    with (directory/'trials.jsonl.gz').open('xb') as archive:
        archive.write(gzip.compress(encode(meta)+b'\n',mtime=0))
        for i in range(len(rows)):
            archive.write((parts/f'{i:05}.gz').read_bytes())
