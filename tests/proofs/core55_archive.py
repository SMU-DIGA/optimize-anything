#!/usr/bin/env python3
"""Independent exact audit of the archived v55 proofs.

    python3 -S -m tools.benchmarks.external55 --download
    python3 -S tests/proofs/core55_archive.py --run

Decode the OR-Library file directly and compare every coefficient to the
strict MPS reader used by the independent v54 audit. Compile a standalone
checker using only the Rust standard library. No solver, production parser,
batch checker or claimed point is available to its exclusion search.
"""
import argparse
from collections import Counter
from fractions import Fraction
import gzip
from hashlib import sha256
from itertools import chain, product
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from core54_archive import read_panel_mps, require, totals

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.benchmarks import external55


def originals(cache):
    raw = (cache/'source/mknapcb4.txt').read_bytes()
    require(sha256(raw).hexdigest() == external55.SOURCES['mknapcb4'], 'Changed source')
    data = map(int, raw.split())

    def row(n):
        return tuple(next(data) for _ in range(n))

    require(next(data) == 30, 'Wrong number of OR-Library instances')
    models = {}
    for i in range(1, 31):
        require(row(3) == (100, 10, 0), 'Unexpected OR-Library header')
        profits = row(100)
        loads = [row(100) for _ in range(10)]
        models[f'mknapcb4-{i}'] = list(zip(profits, *loads, strict=True)), row(10)
    require(next(data, None) is None, 'Extra OR-Library tokens')
    return models


def natural(text, maximum):
    require(type(text) is str and text.isascii() and text.isdecimal() and
            str(int(text)) == text and int(text) <= maximum, 'Invalid integer')
    return int(text)


def plan(columns, capacity, bits):
    require(len(bits) == len(columns) and all(b in (0, 1) for b in bits), 'Invalid plan')
    profit, *loads = totals(columns, bits)
    require(all(w <= b for w, b in zip(loads, capacity, strict=True)), 'Infeasible plan')
    return profit


def check(executable, model, proof, result):
    columns, capacity = model
    require(set(proof) == {'point', 'prices', 'cuts'} and proof['prices'] is None, 'Extra proof')
    profit = plan(columns, capacity, [natural(b, 1) for b in proof['point']])
    cert = proof['cuts']
    require(set(cert) == {'kind', 'target', 'width', 'weights', 'prices'} and
            cert['kind'] == 'batch_core' and cert['width'] == '19', 'Unexpected recipe')
    target = natural(cert['target'], 128_000_000_001)
    require(0 < profit < target, 'Inconsistent profit and target')
    prices = [[natural(y, 10**9) for y in row] for row in [cert['weights'], *cert['prices']]]
    require(len(prices) == 25 and all(len(y) == 10 for y in prices), 'Wrong prices')
    # Search twice, from scratch. At the second target the declared plan
    # proves that a witness exists, but only its profit is passed to Rust.
    values = chain([target, profit], capacity, *prices, *columns)
    output = subprocess.check_output([executable], input=' '.join(map(str, values)),
                                     text=True, timeout=300).splitlines()
    require(len(output) == 2, 'Incomplete audit')
    work, found = output[0].split()
    require(found == 'none', 'A qualifying plan contradicts the archived bound')
    _, witness = output[1].split()
    require(witness != 'none' and 0 <= int(witness) < 1 << len(columns),
            'Missed a false exclusion at the submitted profit')
    bits = [(int(witness) >> j) & 1 for j in range(len(columns))]
    require(plan(columns, capacity, bits) >= profit, 'False mutation witness')
    optimal = profit == target-1
    require(Fraction(result['objective']) == -profit and Fraction(result['bound']) == 1-target
            and result['status'] == ('exact_integer_optimal' if optimal else 'certified_global_gap'),
            'Wrong reported endpoints')
    return int(work), optimal


def run(cache):
    models = originals(cache)
    inputs = external55.inputs(cache)
    for name, raw in inputs.items():
        require(read_panel_mps(raw) == models[name], 'MPS differs from source model')
    blob = (external55.PUBLIC/external55.JOURNAL).read_bytes()
    require(sha256(blob).hexdigest() == external55.ARCHIVE, 'Changed archive')
    seen, counts = set(), Counter()
    with TemporaryDirectory() as directory:
        executable = Path(directory)/'audit'
        subprocess.run(['rustc', '--edition=2021', '-O', '-C', 'overflow-checks=on',
                        Path(__file__).with_suffix('.rs'), '-o', executable], check=True)
        for line in gzip.decompress(blob).splitlines()[1:]:
            trial = json.loads(line)
            if trial['engine'] != 'v55':
                continue
            name, repeat = trial['name'], trial['repeat']
            key = name, repeat
            require(key not in seen, 'Duplicate trial')
            seen.add(key)
            bundle = trial['proof']
            require(bundle['format'] == 'oa-mps-1' and
                    sha256(inputs[name]).hexdigest() == bundle['sha256'] == trial['sha256'],
                    'Wrong model hash')
            work, optimal = check(executable, models[name], bundle['evidence'], trial['result'])
            counts.update(proofs=1, optimal=int(optimal), prefixes=work, tampered=1)
            print(name, repeat, 'prefixes', work, flush=True)
    require(seen == set(product(inputs, (0, 1))) and counts['proofs'] == 24, 'Incomplete panel')
    print(f"PASS: {counts['proofs']} proofs, {counts['optimal']} optimal, "
          f"{counts['prefixes']:,} prefixes, {counts['tampered']} false exclusions "
          "rejected with independently recovered witnesses")


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run', required=True, action='store_true')
    parser.add_argument('--cache', type=Path, default=external55.CACHE)
    run(parser.parse_args().cache)
