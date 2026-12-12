#!/usr/bin/env python3
"""Fetch or validate the pinned MPS files. RSI itself only reads the local cache."""
import argparse
from fractions import Fraction
import gzip
import hashlib
import json
from pathlib import Path
import tempfile
import urllib.request

from benchmark_mps import load_mps

CACHE = Path(__file__).resolve().parents[2] / 'artifacts/rsi/sources'
COIN = 'https://raw.githubusercontent.com/coin-or-tools/'
NETLIB = COIN + 'Data-Netlib/f1cc423067407d55d579c9c35fb01edf860dbc24/'
MIPLIB = COIN + 'Data-miplib3/36c786b3274f75d9a0062471589813b92d3da91b/'
# id, split, dimensions, published minimum, absolute rounding allowance, compressed SHA-256.
# Netlib reports scientific notation to 11 significant digits. Keep SC50 variants together.
MPS = (
    ('netlib-sc50a', 'train', (48, 50), '-64.575077059', '0.0000000005',
     '31d687049d391fcae5019f607251ddffd15bd0177b48da74fbb4185b32bfd1f2'),
    ('netlib-sc50b', 'train', (48, 50), '-70', '0.0000000005',
     'd1f7547f417bb7499d807d2dae8cfbe6ca4bc790a2a7cd0a9ac05a31ac4e0dbd'),
    ('miplib3-p0033', 'train', (33, 16), '3089', '0',
     '815a50e5129884f15817deb9642fec1be4784d6ed58c71f72dd545a27b96e072'),
    ('miplib3-stein27', 'train', (27, 118), '18', '0',
     'fea07a38e2eed889ef4c6a8d6fee2ae2c63b09c1c9b9fe1d066498b1aaecb941'),
    ('netlib-afiro', 'holdout', (32, 27), '-464.75314286', '0.000000005',
     '7bf2faf46c75b9feae51b65354d1b86914b4733a2e71e26c1efe9c817df1554e'),
    ('miplib3-flugpl', 'holdout', (18, 18), '1201500', '0',
     '69e6bd80fbf91ba6c7156d88280c4a9680434ff357fa3101225712cf485834df'),
    ('miplib3-markshare1', 'holdout', (62, 6), '1', '0',
     '6646d11fab6082a5be65e70ddbddc80f65985ad26cac039b130dd67fed7bacff'),
)
FUNCTIONS = {
    'train': ('sfu-matyas', 'sfu-rosenbrock-2d', 'sfu-beale'),
    'holdout': ('sfu-booth', 'sfu-three-hump-camel', 'sfu-goldstein-price'),
}

# Includes both splits, normalized mathematical models, source URLs, archive
# hashes, and reference intervals. Update deliberately when revising the suite.
PUBLIC_V1_SHA256 = '76f968f42360fae642576b583e9608fcec1fa0f5b59c5c2202f4c5006508f7ae'


def manifest_digest(manifest):
    return hashlib.sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()


def validate_public_manifest(manifest):
    public = [row for row in manifest if row.get('reference') is not None]
    if manifest_digest(public) != PUBLIC_V1_SHA256:
        raise ValueError('public benchmark split, model or reference changed')


def source(name):
    library, key = name.split('-', 1)
    return NETLIB + key + '.mps.gz' if library == 'netlib' else MIPLIB + key + '.gz'


def read_source(directory, name, sha256, fetch=False):
    url = source(name)
    path = directory / url.rsplit('/', 1)[-1]
    cached = path.is_file()
    if cached:
        raw = path.read_bytes()
    elif fetch:
        with urllib.request.urlopen(url, timeout=30) as response:
            raw = response.read(1024 * 1024)
    else:
        raise ValueError(f'missing {path.name}, run python3 tools/rsi/public_benchmarks.py --fetch first')
    if hashlib.sha256(raw).hexdigest() != sha256:
        raise ValueError(f'{name}: source SHA-256 mismatch, refusing to load or replace it')
    if not cached:
        directory.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=directory, delete=False) as temp:
            temp.write(raw)
        Path(temp.name).replace(path)
    return gzip.decompress(raw)


def mps_cases(directory, fetch=False):
    for name, split, dimensions, objective, tolerance, sha in MPS:
        model = load_mps(read_source(directory, name, sha, fetch), name)
        if (len(model['variables']), len(model['constraints'])) != dimensions:
            raise ValueError(f'{name}: MPS dimensions changed')
        yield split, name, model, dict(source=source(name), source_sha256=sha,
                                       minimum=objective, tolerance=tolerance)


def public_cases(directory):
    from benchmark_functions import functions
    yield from mps_cases(directory)
    functions_by_name = functions()
    for split, names in FUNCTIONS.items():
        for name in names:
            model, objective, url = functions_by_name[name]
            yield split, name, model, dict(source=url, minimum=objective, tolerance='0')


def reference_error(reference, verified):
    """Sanity-check a frozen verifier's result. Numeric agreement cannot confer a proof."""
    if 'infeasible' in verified['claim']:
        raise ValueError('infeasible claim contradicts a known feasible benchmark')
    try:
        objective = Fraction(verified['objective'])
        minimum = Fraction(reference['minimum'])
        tolerance = Fraction(reference['tolerance'])
        lower = (Fraction(verified['global_bound']) if verified['claim'] == 'certified_global_gap'
                 else None if verified['claim'] == 'exact_feasible' else objective)
    except (KeyError, TypeError, ValueError, ZeroDivisionError) as exc:
        raise ValueError('missing or invalid checked benchmark objective') from exc
    if objective < minimum - tolerance or (lower is not None and lower > minimum + tolerance):
        raise ValueError('certificate contradicts the published minimum')
    return str(max(Fraction(0), objective - minimum - tolerance))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--fetch', action='store_true', help='download missing archives from COIN-OR')
    parser.add_argument('--cache', type=Path, default=CACHE)
    args = parser.parse_args()
    try:
        for split, name, model, _ in mps_cases(args.cache, args.fetch):
            print(f"{split:8} {name:20} {len(model['variables']):2} columns, {len(model['constraints']):3} rows")
    except (ValueError, OSError) as exc:
        parser.exit(1, f'Benchmark preparation failed: {exc}\n')
