"""Exact SCIP on a folder of MPS files, with every certificate completed and checked.

    nice python3 -m tools.tracks.scip_exact INSTANCES --scip PATH --vipr FOLDER --output RUNS.jsonl --jobs 7
    python3 -m tools.tracks.scip_exact report --ours RUNS.jsonl --output RUNS.jsonl

SCIP 10 can solve without numerical tolerances and writes a VIPR certificate. `viprcomp` completes the steps that SCIP
leaves open and `viprchk` replays the result, both from https://github.com/scipopt/vipr in the folder `--vipr`. An
optimum counts if SCIP closes the gap within the limit and `viprchk` accepts its certificate. Completing and checking
do not count against the limit. Nobody checks here that the problem inside the certificate is the one in the file.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction as F
import json
from pathlib import Path
import random
import re
import shutil
import subprocess
import tempfile
import time

from .proof_unseen import proved
from .structured_random import MAKE
from .unseen import sign


def call(command, limit):
    began = time.monotonic()
    try:
        done = subprocess.run(command, capture_output=True, text=True, errors='replace', timeout=limit)
        code, text = done.returncode, done.stdout + done.stderr
    except subprocess.TimeoutExpired:
        code, text = 'timeout', ''
    return code, text, round(time.monotonic() - began, 1)


def solve(path, args, root):
    # Certificates reach half a gigabyte, so each run has its own folder, which goes away at the end.
    with tempfile.TemporaryDirectory(dir=root) as work:
        proof = Path(work)/'c.vipr'
        steps = ['set exact enable TRUE', f'set limits time {args.limit}', 'set lp advanced threads 1', f'set certificate filename {proof}',
                 f'read {path}', 'optimize', 'quit']
        code, text, seconds = call([args.scip, *(x for step in steps for x in ('-c', step))], args.limit + 60)
        if 'not available' in text:
            raise SystemExit(text[-800:])
        record = dict(name=path.stem, limit=args.limit, exit=code, seconds=seconds)
        for key, words in (('status', 'SCIP Status'), ('primal', 'Exact Primal Bound'), ('dual', 'Exact Dual Bound')):
            found = re.search(rf'{words}\s*: (.*)', text)
            record[key] = found[1].strip() if found else None
        try:
            record['closed'] = abs(F(record['primal']) - F(record['dual'])) <= abs(F(record['primal']))/10**6
        except (TypeError, ValueError):
            record['closed'] = False
        record['bytes'] = proof.stat().st_size if proof.exists() else None
        record['verified'] = False
        if record['closed'] and proof.exists():
            record['complete'], _, record['complete_seconds'] = call([args.vipr/'viprcomp', '--verbosity=0', '--soplex=on', '--threads=1', proof], args.patience)
            full = Path(work)/'c_complete.vipr'
            if full.exists():
                record['complete_bytes'] = full.stat().st_size
                record['check'], text, record['check_seconds'] = call([args.vipr/'viprchk', full], args.patience)
                record['verified'] = 'Successfully verified optimal value range' in text
                if not record['verified']:
                    record['message'] = text.strip()[-400:]
    return record


def run(args):
    paths = sorted(args.instances.glob('*.mps'))
    random.Random(1).shuffle(paths)
    with tempfile.TemporaryDirectory(dir=args.work, prefix='scip-exact-') as root, args.output.open('w') as out, ThreadPoolExecutor(args.jobs) as pool:
        for record in pool.map(lambda path: solve(path.resolve(), args, root), paths):
            out.write(json.dumps(record) + '\n')
            out.flush()


def report(args):
    exact = {r['name']: r for r in map(json.loads, args.output.read_text().splitlines())}
    ours = {r['name']: r for r in map(json.loads, args.ours.read_text().splitlines()) if r['method'] == 'native:'}
    print('| Problem | Instances | Certified by us | Certified by exact SCIP | only ours | only SCIP | p |\n|---|---|---|---|---|---|---|')
    for track in MAKE:
        names = [n for n in ours if n.startswith(track) and n in exact]
        a, b = {n for n in names if proved(ours[n])}, {n for n in names if exact[n]['verified']}
        print(f'| {track} | {len(names)} | {len(a)} | {len(b)} | {len(a - b)} | {len(b - a)} | {sign(len(a - b), len(b - a)):.2g} |')
        for n in a & b:
            if abs(F(ours[n]['objective']) - F(exact[n]['primal'])) > abs(F(exact[n]['primal']))/10**6:
                print(f'**Conflict**: two optima for {n}')
    print('Refused certificates:', [n for n, r in exact.items() if r['closed'] and not r['verified']] or 'none')
    print('Runs that ended with an error:', [n for n, r in exact.items() if r['exit']] or 'none')


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('instances', type=Path, help='Folder of MPS files, or the word report')
    parser.add_argument('--scip', type=lambda p: shutil.which(p) or parser.error(f'{p} not found'))
    parser.add_argument('--vipr', type=lambda p: Path(p).resolve())
    parser.add_argument('--ours', type=Path)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--limit', type=int, default=30)
    parser.add_argument('--patience', type=int, default=1200, help='Seconds for completing and for checking a certificate')
    parser.add_argument('--work', type=Path, default=Path('/dev/shm'), help='Fast space for the certificates: a slow disk slows SCIP down')
    parser.add_argument('--jobs', type=int, default=7)
    args = parser.parse_args()
    if str(args.instances) == 'report':
        return report(args) if args.ours else parser.error('--ours is needed')
    if not args.scip or not args.vipr:
        parser.error('--scip and --vipr are needed')
    run(args)


if __name__ == '__main__':
    main()
