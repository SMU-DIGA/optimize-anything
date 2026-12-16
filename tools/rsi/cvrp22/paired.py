"""CVRPLIB v22/v23. Pin the pipeline and time serial cold starts."""
import argparse
import gzip
from hashlib import sha256
from importlib.metadata import version
import json
import os
from pathlib import Path
import platform
import select
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic

from tools.benchmarks.cvrp import catalog as x
from . import panel

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
PUBLIC = ROOT / 'docs/rsi-v23'
LEGACY = ROOT / 'tools/benchmarks/cvrp'
STAGES = ('base', 'v22', 'v23')
SEEDS = (22, 122, 222)
WALL = 10
THREADS = (
    'OMP_NUM_THREADS',
    'OPENBLAS_NUM_THREADS',
    'VECLIB_MAXIMUM_THREADS',
    'MKL_NUM_THREADS',
    'NUMEXPR_NUM_THREADS',
    'BLIS_NUM_THREADS',
)


def digest(data):
    return sha256(data).hexdigest()


def encode(obj):
    return json.dumps(obj, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def require(ok, message):
    if not ok:
        raise ValueError(message)


def models():
    return {
        r['name']: dict(**r, split=split)
        for split, rows in [('regression', x.catalog()), ('held_out', panel.catalog())]
        for r in rows
    }


def schedule():
    names = models()
    return [
        dict(name=name, repeat=i, seed=seed)
        for i, seed in enumerate(SEEDS)
        for name in sorted(names, key=lambda k: digest(encode([i, k])))
    ]


def frozen():
    sources = [LEGACY / f for f in ('worker.rs', 'catalog.py', 'verify.py', 'bounds.py')]
    sources += [
        HERE / f for f in ('panel.py', 'routes.rs', 'worker.rs', 'paired.py', 'flow.py', 'check.py')
    ]
    sources += [PUBLIC / 'heldout.csv', x.INDEX, x.INDEX.parent / 'results.csv']
    raw = (PUBLIC / 'protocol.json').read_bytes()
    rules = json.loads(raw)
    require(
        rules['limits'] == dict(threads=1, wall_s=WALL, seeds=list(SEEDS))
        and rules['source']
        == {str(p.relative_to(ROOT)): digest(p.read_bytes()) for p in sources if p.name != 'paired.py'},
        'Review the frozen CVRP protocol',
    )
    return dict(
        protocol=digest(raw),
        schedule=digest(encode(schedule())),
        source={str(p.relative_to(ROOT)): digest(p.read_bytes()) for p in sources},
    )


def build(output, test=False):
    # Keep the prior benchmark byte-identical. Its reader and search have
    # module-private visibility, so compile the two entry points separately.
    prefix, _ = (LEGACY / 'worker.rs').read_text().split('\nfn main() {', 1)
    module = f'\n#[path = {json.dumps(str(HERE / "routes.rs"))}] mod routes;\n'
    code = prefix + module + (HERE / 'worker.rs').read_text()
    flags = ['--test'] if test else []
    subprocess.run(
        ['rustc', '--edition', '2021', '-O', *flags, '-', '-o', output], input=code.encode(), check=True
    )


def routes(binary, raw, seed, start, env, cwd):
    # Timestamp each complete line in the parent. A slow second checkpoint
    # cannot move the first one. Both children share the same deadline.
    with subprocess.Popen(
        [binary, str(seed)], cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=env
    ) as p:
        try:
            p.stdin.write(raw)
            p.stdin.close()
            buf, result = b'', []
            while len(result) < 2:
                if not select.select([p.stdout], [], [], max(0.0, start + WALL - monotonic()))[0]:
                    raise subprocess.TimeoutExpired('routing', WALL)
                chunk = os.read(p.stdout.fileno(), 65536)
                require(chunk, 'Early EOF in route search')
                buf += chunk
                while b'\n' in buf:
                    line, buf = buf.split(b'\n', 1)
                    result.append(dict(seconds=monotonic() - start, **json.loads(line)))
            require(p.wait(timeout=max(0.0, start + WALL - monotonic())) == 0, 'Rust search failed')
            return result
        finally:
            if p.poll() is None:
                p.kill()


def launch(binary, raw, seed):
    env = dict(os.environ, **{k: '1' for k in THREADS}, PYTHONHASHSEED='0')
    with TemporaryDirectory() as cwd:
        start = monotonic()
        try:
            first, improved = routes(binary, raw, seed, start, env, cwd)
            improved['lower'] = first['lower']
            data = encode(
                dict(raw=raw.decode('ascii'), routes=improved['routes'], until=start + WALL - 0.6)
            )
            child = subprocess.run(
                [sys.executable, HERE / 'flow.py'],
                env=env,
                cwd=cwd,
                input=data,
                stdout=subprocess.PIPE,
                timeout=max(0.0, start + WALL - monotonic()),
                check=True,
            )
            answer = json.loads(child.stdout)
            lower, witness = answer if answer is not None else (first['lower'], None)
            final = dict(
                cost=improved['cost'],
                lower=max(lower, first['lower']),
                flow=witness,
                seconds=monotonic() - start,
            )
            wall = final['seconds']
            if wall <= WALL:
                return dict(status='ok', wall_s=wall, stages=dict(base=first, v22=improved, v23=final))
        except subprocess.TimeoutExpired:
            pass
        except (ValueError, subprocess.CalledProcessError, BrokenPipeError) as error:
            return dict(status='error', wall_s=monotonic() - start, error=str(error))
        return dict(status='timeout', wall_s=monotonic() - start)


def run(output):
    meta = dict(
        **frozen(),
        python=platform.python_version(),
        platform=platform.platform(),
        highspy=version('highspy'),
        numpy=version('numpy'),
        rustc=subprocess.check_output(['rustc', '--version'], text=True).strip(),
    )
    require((meta['highspy'], meta['numpy']) == ('1.10.0', '2.2.6'), 'Check solver dependencies')
    paths = {**x.originals(), **panel.originals()}
    inputs = {k: panel.search_input(p.read_bytes()) for k, p in paths.items()}
    require(len(set(map(digest, inputs.values()))) == len(models()) == 154, 'Bad panel')
    output.mkdir(parents=True, exist_ok=False)
    steps = schedule()
    with TemporaryDirectory() as tmp:
        binary = Path(tmp).resolve() / 'routes'
        build(binary)
        meta['binary'] = digest(binary.read_bytes())
        (output / 'run.json').write_bytes(encode(meta) + b'\n')
        print('Frozen', digest(encode(meta)), flush=True)
        seen = set()
        with gzip.GzipFile(str(output / 'trials.jsonl.gz'), 'xb', mtime=0) as trials, gzip.GzipFile(
            str(output / 'proofs.jsonl.gz'), 'xb', mtime=0
        ) as proofs:
            for i, step in enumerate(steps, 1):
                name = step['name']
                row = launch(binary, inputs[name], step['seed'])
                if row['status'] != 'ok':
                    print(step, row, flush=True)
                for stage, item in row.get('stages', {}).items():
                    witness = {k: item.pop(k) for k in ('routes', 'labels', 'flow') if k in item}
                    blob = encode(dict(name=name, stage=stage, witness=witness))
                    key = item['proof_sha256'] = digest(blob)
                    if key not in seen:
                        proofs.write(blob + b'\n')
                        seen.add(key)
                trials.write(encode(dict(**step, **row)) + b'\n')
                if i % 20 == 0 or i == len(steps):
                    trials.flush()
                    print(i, '/', len(steps), flush=True)
    require(meta['source'] == frozen()['source'], 'Sources changed during run')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--output', type=Path)
    group.add_argument('--test-rust', action='store_true')
    args = parser.parse_args()
    if args.test_rust:
        with TemporaryDirectory() as tmp:
            binary = Path(tmp).resolve() / 'test'
            build(binary, True)
            subprocess.run([binary], check=True)
    else:
        run(args.output)
