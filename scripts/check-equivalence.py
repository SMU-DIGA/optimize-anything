#!/usr/bin/env python3
"""Re-extract the shipped kernels, compare source snapshots and audit Lean."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess

from equivalence.python_lean import extract

ROOT = Path(__file__).resolve().parents[1]
# File digests include imports, surrounding code, harnesses and erased diagnostics.
# The digest forces review on changes. It carries no semantic guarantee.
SOURCES = (
    'solver-tracks/src/mip/branch.rs',
    'crates/solver-core/src/rational.rs',
    'crates/solver-core/src/lib.rs',
    'crates/solver-checker/Cargo.toml',
    'crates/solver-checker/src/exact.rs',
    'crates/solver-checker/src/lib.rs',
    'crates/solver-checker/src/mip.rs',
    'crates/optimize-cli/src/mps.rs',
    'crates/optimize-cli/src/main.rs',
    'crates/optimize-cli/src/bin/oa.rs',
    'crates/optimize-cli/src/batch55.rs',
    'tools/rsi/advance/batch55.py',
    'crates/optimize-cli/src/cover56.rs',
    'crates/optimize-cli/src/project57.rs',
    'tools/rsi/advance/project57.py',
    'tools/rsi/advance/support57.py',
    'tools/rsi/milp/model.py',
    'tools/rsi/advance/model56.py',
    'tools/rsi/advance/check.py',
    'tools/rsi/advance/cover56.py',
    'tools/rsi/advance/search56.py',
    'tools/rsi/advance/lp.py',
    'tools/rsi/advance/lp59.py',
    'tools/rsi/advance/uniform59.py',
    'tools/rsi/advance/equitable60.py',
    'tools/rsi/advance/construct61.py',
    'tools/rsi/advance/blocks61.py',
    'tools/rsi/advance/start61.py',
    'tools/rsi/advance/pattern61.py',
    'tools/rsi/advance/basis60.py',
    'tools/rsi/advance/sparse56.py',
    'tools/rsi/advance/exact56.py',
    'tools/rsi/advance/cuts.py',
    'tools/rsi/advance/worker.py',
    'tools/rsi/advance/loader.py',
    'tools/rsi/advance/clock.py',
    'tools/rsi/advance/large.py',
    'tools/rsi/advance/stockbound.py',
    'tools/rsi/advance/cover42.py',
    'tools/rsi/advance/tree43.py',
    'tools/rsi/advance/core54.py',
    'tools/rsi/milp/verify.py',
)


def rust_source(source):
    return subprocess.check_output([
        'cargo', 'run', '--quiet', '--locked', '--manifest-path',
        'proofs/extract-rust/Cargo.toml', '--target-dir', 'target/lift',
        '--', str(source),
    ], cwd=ROOT, text=True)


def snapshot(root):
    return {name: sha256((root / name).read_bytes()).hexdigest() for name in SOURCES}


def generate(root):
    sources = snapshot(root)
    outputs = {
        'proofs/OptimizeProofs/FromRust.lean': rust_source(root / 'crates/solver-core/src'),
        'proofs/OptimizeProofs/FromTracks.lean': rust_source(root / 'solver-tracks/src/mip/branch.rs'),
        'proofs/OptimizeProofs/FromPython.lean': extract(root),
        'proofs/sources.json': json.dumps(sources, indent=2, sort_keys=True) + '\n',
    }
    if sources != snapshot(root):
        raise ValueError('Production files changed during extraction')
    return outputs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--write', action='store_true',
                        help='refresh the generated files and digests for review')
    args = parser.parse_args()
    stale = []
    for name, source in generate(ROOT).items():
        path = ROOT / name
        if args.write:
            path.write_text(source, encoding='utf-8')
        elif not path.exists() or path.read_text(encoding='utf-8') != source:
            stale.append(name)
    if stale:
        raise SystemExit('Source or extraction changed. Review before using --write. '
                         'Stale files: ' + ', '.join(stale))
    subprocess.run(['bash', 'scripts/check-proofs.sh'], cwd=ROOT, check=True)
    print('PASS: Rust and Python extractions match the reviewed source snapshots')


if __name__ == '__main__':
    main()
