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
V3 = PATCH.with_name('search-v3.patch')
V4 = PATCH.with_name('search-v4.patch')
SIMPLEX = 'crates/solver-core/src/simplex.rs'
V3_FILES = {SIMPLEX, 'crates/solver-mip/src/lib.rs'}
CHANGED = {'crates/solver-core/src/simplex.rs', 'crates/solver-global/src/search.rs',
           'crates/solver-mip/src/lib.rs'}
SUITES = ('solver-core', 'solver-mip', 'solver-global', 'solver-quadratic',
          'solver-checker', 'prototype-api', 'solver-lab')


def build(directory, version='v1', with_defaults=False):
    if with_defaults and version not in ('v3', 'v4'):
        raise ValueError('The direct comparison requires the v3 or v4 build chain')
    directory = directory.resolve()
    directory.mkdir(parents=True, exist_ok=False)
    work = directory / 'source'
    copy_source(ROOT, work)
    if with_defaults:
        # The macOS CLI build compiles and embeds these two platform inputs.
        for name in ('macos.m', 'Info.plist'):
            path = Path('crates/optimize-cli/src/voice') / name
            if (ROOT / path).is_symlink() or not (ROOT / path).is_file():
                raise ValueError(f'missing regular source file: {path}')
            shutil.copy2(ROOT / path, work / path)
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
    def defaults(stage):
        if with_defaults:
            run('cargo', 'build', '--offline', '--locked', '--release',
                '-p', 'optimize-cli', '--bin', 'oa')
            for name in ('oa', 'oa-solver-lab'):
                shutil.copy2(release / name, directory / f'{stage}-{name}')

    run(*command, '--bins')
    shutil.copy2(release / 'oa-check-all', directory / 'oa-check-all')
    defaults('product')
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
    if version in ('v2', 'v3', 'v4'):
        baseline = apply(PATCH, original, CHANGED)
        patch = V2
        if version in ('v3', 'v4'):
            baseline = apply(V2, baseline, {SIMPLEX})
            patch = V3
        if version == 'v4':
            baseline = apply(V3, baseline, V3_FILES)
            patch = V4
        run(*command, '--bin', 'oa-solver-lab')
        defaults('v3' if version == 'v4' else 'v2')
    shutil.copy2(release / 'oa-solver-lab', directory / 'baseline')
    changed = apply(patch, baseline, {'v1': CHANGED, 'v2': {SIMPLEX}, 'v3': V3_FILES,
                                      'v4': V3_FILES}[version])
    run('cargo', 'test', '--offline', '--locked', *(arg for suite in SUITES for arg in ('-p', suite)))
    run(*command, '--bin', 'oa-solver-lab')
    defaults(version)
    if inventory(work) != changed:
        raise ValueError('source changed during tests or build')
    shutil.copy2(release / 'oa-solver-lab', directory / 'candidate')
    manifest = {'version': version, 'patch_sha256': sha(patch), 'original': original, 'candidate': changed,
                'binaries': {name: sha(directory / name) for name in ('baseline', 'candidate', 'oa-check-all')}}
    if version == 'v2':
        manifest.update(baseline=baseline, baseline_patch_sha256=sha(PATCH))
    if version == 'v3':
        manifest.update(baseline=baseline, baseline_patch_sha256=sha(V2), v1_patch_sha256=sha(PATCH))
    if version == 'v4':
        manifest.update(baseline=baseline, baseline_patch_sha256=sha(V3),
                        v1_patch_sha256=sha(PATCH), v2_patch_sha256=sha(V2))
    if with_defaults:
        stages = ('product', 'v3', 'v4') if version == 'v4' else ('product', 'v2', 'v3')
        manifest['defaults'] = {f'{stage}-{name}': sha(directory / f'{stage}-{name}')
                                for stage in stages for name in ('oa', 'oa-solver-lab')}
    (directory / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--version', choices=['v1', 'v2', 'v3', 'v4'], default='v1')
    parser.add_argument('--with-defaults', action='store_true',
                        help='also build product, predecessor and candidate CLI and lab executables')
    args = parser.parse_args()
    try:
        build(args.output, args.version, args.with_defaults)
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f'Search experiment build failed: {exc}\n')
