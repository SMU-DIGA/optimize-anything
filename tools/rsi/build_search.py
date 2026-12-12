#!/usr/bin/env python3
"""Rebuild a fixed search experiment and its predecessor in a fresh source copy."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess

from agent_propose import ROOT, copy_source, inventory, sha

PATCH = Path(__file__).resolve().parent / 'candidates/search-v1.patch'
V2 = PATCH.with_name('search-v2.patch')
CHANGED = {'crates/solver-core/src/simplex.rs', 'crates/solver-global/src/search.rs',
           'crates/solver-mip/src/lib.rs'}
SUITES = ('solver-core', 'solver-mip', 'solver-global', 'solver-quadratic',
          'solver-checker', 'prototype-api', 'solver-lab')


def build(directory, version='v1'):
    directory = directory.resolve()
    directory.mkdir(parents=True, exist_ok=False)
    work = directory / 'source'
    copy_source(ROOT, work)
    original = inventory(work)
    env = {k: v for k, v in os.environ.items() if not k.startswith('GIT_')}
    env.update(GIT_CEILING_DIRECTORIES=str(directory), GIT_CONFIG_NOSYSTEM='1',
               GIT_CONFIG_GLOBAL=os.devnull, CARGO_TARGET_DIR=str(directory / 'target'))
    env.setdefault('CARGO_BUILD_JOBS', '2')
    for key in ('RUSTC_WRAPPER', 'RUSTC_WORKSPACE_WRAPPER', 'CARGO_BUILD_RUSTC_WRAPPER'):
        env.pop(key, None)

    def run(*args):
        subprocess.run(args, cwd=work, env=env, check=True)

    release = directory / 'target/release'
    command = ('cargo', 'build', '--offline', '--locked', '--release', '-p', 'solver-lab')
    run(*command, '--bins')
    shutil.copy2(release / 'oa-check-all', directory / 'oa-check-all')
    # This is a fixed reviewed experiment. Do not extend the coding agent's
    # editable paths, or apply an arbitrary user-supplied patch.
    def apply(patch, before, allowed):
        run('git', 'apply', '--whitespace=error', str(patch))
        after = inventory(work)
        if before.keys() != after.keys() or {p for p in before if before[p] != after[p]} != allowed:
            raise ValueError('unexpected changes in the experimental workspace')
        return after

    patch = PATCH
    baseline = original
    if version == 'v2':
        baseline = apply(PATCH, original, CHANGED)
        run(*command, '--bin', 'oa-solver-lab')
        patch = V2
    shutil.copy2(release / 'oa-solver-lab', directory / 'baseline')
    changed = apply(patch, baseline, CHANGED if version == 'v1' else {'crates/solver-core/src/simplex.rs'})
    run('cargo', 'test', '--offline', '--locked', *(arg for suite in SUITES for arg in ('-p', suite)))
    run(*command, '--bin', 'oa-solver-lab')
    if inventory(work) != changed:
        raise ValueError('source changed during tests or build')
    shutil.copy2(release / 'oa-solver-lab', directory / 'candidate')
    manifest = {'version': version, 'patch_sha256': sha(patch), 'original': original, 'candidate': changed,
                'binaries': {name: sha(directory / name) for name in ('baseline', 'candidate', 'oa-check-all')}}
    if version == 'v2':
        manifest.update(baseline=baseline, baseline_patch_sha256=sha(PATCH))
    (directory / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--version', choices=['v1', 'v2'], default='v1')
    args = parser.parse_args()
    try:
        build(args.output, args.version)
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f'Search experiment build failed: {exc}\n')
