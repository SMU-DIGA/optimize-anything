#!/usr/bin/env python3
"""Rebuild a fixed search experiment and its predecessor in a fresh source copy.

Undo exact checker promotion, the native ports, the CLI integration and rounds 1–5
in the copy before building any historical binary. No Git history is needed.
"""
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
V5 = PATCH.with_name('search-v5.patch')
SIMPLEX = 'crates/solver-core/src/simplex.rs'
V3_FILES = {SIMPLEX, 'crates/solver-mip/src/lib.rs'}
CHANGED = {'crates/solver-core/src/simplex.rs', 'crates/solver-global/src/search.rs',
           'crates/solver-mip/src/lib.rs'}
STAGES = {
    'v1': (PATCH, CHANGED),
    'v2': (V2, {SIMPLEX}),
    'v3': (V3, V3_FILES),
    'v4': (V4, V3_FILES),
    'v5': (V5, {'crates/solver-mip/src/lib.rs'}),
}
SUITES = ('solver-core', 'solver-mip', 'solver-global', 'solver-quadratic',
          'solver-checker', 'prototype-api', 'solver-lab')

# The product delta includes mesh error handling, rustfmt and documentation. The
# historical manifests cover documentation as well as the Rust sources.
INTEGRATION = PATCH.with_name('v5-to-cli.patch')
PRODUCT_FILES = {'crates/solver-global/src/search.rs',
                 'crates/solver-mip/src/lib.rs', 'crates/solver-mip/README.md',
                 'crates/solver-mip/README.zh-CN.md'}
# Restore the pre-promotion checker, lockfile and callers from eb64530.
# Do this before undoing the native ports that also touched optimization.rs.
EXACT = PATCH.with_name('exact-checker.patch')
EXACT_ADDITION = 'crates/solver-checker/src/exact.rs'
BEFORE_EXACT = {
    'Cargo.lock': 'f9bea35e26eb5bd42eeeed51f6f4bb5323c9009c135a2e4c0120b1107064d545',
    'crates/solver-core/README.md': '8318fa995eded74373044a5b58203ca9404c12bd440a045935faf33d7a1005ff',
    'crates/solver-core/README.zh-CN.md': 'c6eeb417cf01d7ea94eed90ea0a4a47c4893b83e8416842d4ba1fc0db3e0f427',
    'crates/solver-checker/Cargo.toml': 'dd478734a512e24cae675ffcb98bea33781f7a76682da19d77b92e9818d077f4',
    'crates/solver-checker/README.md': 'd89d2a68ec543001d00ac144fbdb12aa56dfaba289541c0ffbdbccf260d2399a',
    'crates/solver-checker/README.zh-CN.md': 'f2c36fcb3e65d6c878984b6ebb44f855ba50f8311942d146b1830c82866f1193',
    'crates/solver-checker/src/lib.rs': 'a62580eb0fe9cb79f618f5c3d4026d1a290d7de8a5faf2913197216a9b09336a',
    'crates/solver-checker/src/mip.rs': 'f710cf97b8916fd12471dc5cbfc3446f5f748f8b657e7e078a9daf65b582d63c',
    'crates/prototype-api/src/optimization.rs': '88ede32a34d3af78367061a1f68d70b9152189f4e622560f20c9845e65107293',
    'crates/optimize-cli/tests/cli.rs': '2e3cb1ec121ac9a926b5b05f5d2a99311c905a3215abcec1d7244c5102c56cc2',
}
# Reconstruct the CLI as it stood at 811530c first. New files have no
# historical counterpart, so leave them out of the isolated source copy.
BATCH_ENTRY = PATCH.with_name('batch-entry.patch')
# The connection of the routing searches, which is undone before everything else.
ROUTES = PATCH.with_name('route-entry.patch')
ROUTES_FILES = {
    'Cargo.lock',
    'Cargo.toml',
    'crates/optimize-cli/src/lib.rs',
    'crates/optimize-cli/src/voice.rs',
    'crates/prototype-api/Cargo.toml',
    'crates/prototype-api/src/optimization.rs',
    'crates/prototype-server/src/cli_provider.rs',
    'crates/prototype-server/src/planning.rs',
    'crates/optimize-cli/src/presentation.rs',
}
ROUTES_ADDITIONS = {
    'crates/optimize-cli/src/models.rs',
    'crates/optimize-cli/src/routes.rs',
    'crates/prototype-api/src/optimization/proof.rs',
}
ROUTES_CRATES = ('crates/route-checker', 'solver-tracks', 'tree-checker')
COVER_ENTRY = PATCH.with_name('cover-entry.patch')
PROJECT_ENTRY = PATCH.with_name('project-entry.patch')
MPS = PATCH.with_name('mps-cli.patch')
RELEASE = PATCH.with_name('native-release.patch')
RELEASE_FILES = {
    'crates/optimize-cli/src/dashboard.rs',
    'crates/optimize-cli/src/lib.rs',
    'crates/optimize-cli/src/presentation.rs',
    'crates/optimize-cli/src/terminal.rs',
    'crates/prototype-api/src/optimization.rs',
    'crates/prototype-api/src/optimization/combinatorial.rs',
    'crates/prototype-server/src/planning.rs',
    'crates/solver-core/README.md',
    'crates/solver-core/README.zh-CN.md',
    'crates/solver-core/src/simplex.rs',
    'crates/solver-mip/README.md',
    'crates/solver-mip/README.zh-CN.md',
    'crates/solver-mip/src/lib.rs',
}
RELEASE_ADDITIONS = {
    'crates/prototype-api/src/optimization/exclusion.rs',
    'crates/prototype-api/src/optimization/integer.rs',
    'crates/prototype-api/src/optimization/integer_bound.rs',
    'crates/prototype-api/src/optimization/routing.rs',
    'crates/prototype-api/src/optimization/tour.rs',
    'crates/prototype-api/src/optimization/vehicle.rs',
    'crates/prototype-api/src/optimization/vehicle/prices.rs',
    'crates/prototype-api/src/optimization/vehicle/routes.rs',
    'crates/prototype-api/src/optimization/vehicle/tests.rs',
    'crates/solver-core/src/simplex/recovery.rs',
    'crates/solver-mip/src/dive.rs',
    'crates/solver-mip/src/packing.rs',
    'crates/solver-mip/src/residual.rs',
    'crates/solver-mip/src/seeds.rs',
    'crates/solver-mip/src/tests.rs',
    'examples/cvrp.json',
    'examples/tour.json',
}
PATCH_HASHES = {
    ROUTES: 'ccc1f40a1376278d70f1fb9cdcc84f65889321f731de2c26209229724e3eb290',
    PROJECT_ENTRY: 'aa8d89a911812fa35d77c48ba20d527d41556376614a64a33e5481ed644f3147',
    COVER_ENTRY: '0aac96cba9defdf4110b7b475d5ae7aee772d88232bfa5ebde48621111532406',
    BATCH_ENTRY: '7e85ec5d4305f2808bc38aa0a241f4280dbee64a810ccb993739cffa33a7b707',
    EXACT: 'f53fca76f631746ac8fd536caddccec1d29ea2e0d0904636c3f8947d74f23d00',
    MPS: 'bc098ac874865151fffee814552885ce5038756839134c4174ff5642d77a7aaf',
    RELEASE: '595c2a0c9fff112b970f056bf5dbcc797dc1c4b5a03407b34844cd893d4e13ee',
    INTEGRATION: 'b8b337c1b4c69616373fbf4bf94a0e428e566a2348be29da14ea39605b867169',
    PATCH: '4c5f1fbc38350888315129e6afec125f194e9690555d7ad1c91b12195e710951',
    V2: 'c9940fc74ad66aa2011e57c3201f42798926add6788eddab988cd74da6773ea3',
    V3: 'd0d50e80acfe7b0801ee76d3ecdb6cffbc3cc1416a4f898a39371c026dd45a39',
    V4: '1c4c1fe0060ce8ffbb2e9adc549b01934c463f12fad3e543554fa1cc3c93fb01',
    V5: 'c0206d7dab543fe6e64fe56a5f271a87bd1de4d6f6853c50589a041f7a5eba4d',
}
# Pre-integration source hashes from f4f2add.
BASELINE = {
    SIMPLEX: 'b291747d61cf0c06862a268936fcdd12f4fd15c693e7fcd06de230be85f4d84a',
    'crates/solver-global/src/search.rs': '8a16aa87a8fa45312170496a61c3cade07f84d758e054ea930245ed6df39537b',
    'crates/solver-mip/src/lib.rs': 'b9a8407a0e0f86b085f397d9ec5c0c917b1e8780f390b1b66c930aa87812d081',
    'crates/solver-mip/README.md': 'af8c6826e28e5ead0c747e43760a6adffa7e7a9744ff692e8a1aa910faa8dcdd',
    'crates/solver-mip/README.zh-CN.md': '526d0dea96ad433debd48e6d3537278ad1533f387552a1a2d01a2a872c9e666e',
}


def isolated_env(directory):
    env = {k: v for k, v in os.environ.items() if not k.startswith('GIT_')}
    env.update(GIT_CEILING_DIRECTORIES=str(directory), GIT_CONFIG_NOSYSTEM='1',
               GIT_CONFIG_GLOBAL=os.devnull)
    return env


def apply_stage(work, before, patch, allowed, reverse=False):
    # These reviewed patches have a separate scope from agent proposals.
    if sha(patch) != PATCH_HASHES[patch]:
        raise ValueError(f'changed search patch: {patch.name}')
    flags = ['--reverse'] if reverse else []
    subprocess.run(['git', 'apply', '--whitespace=error', *flags, str(patch)],
                   cwd=work, env=isolated_env(work.parent), check=True)
    after = inventory(work)
    if before.keys() != after.keys() or {p for p in before if before[p] != after[p]} != allowed:
        raise ValueError('unexpected changes in the experimental workspace')
    return after


def original_sources(work, with_defaults):
    work.mkdir(parents=True, exist_ok=False)
    copy_source(ROOT, work)
    if with_defaults:
        # The macOS CLI build compiles and embeds these two platform inputs.
        for name in ('macos.m', 'Info.plist'):
            path = Path('crates/optimize-cli/src/voice') / name
            if (ROOT / path).is_symlink() or not (ROOT / path).is_file():
                raise ValueError(f'missing regular source file: {path}')
            shutil.copy2(ROOT / path, work / path)
    for name in ROUTES_ADDITIONS:
        (work / name).unlink()
    for name in ROUTES_CRATES:
        shutil.rmtree(work / name)
    apply_stage(work, inventory(work), ROUTES, ROUTES_FILES, reverse=True)
    (work / EXACT_ADDITION).unlink()
    prior = apply_stage(work, inventory(work), EXACT, BEFORE_EXACT.keys(), reverse=True)
    for path, expected in BEFORE_EXACT.items():
        if prior.get(path) != expected:
            raise ValueError(f'cannot reproduce the pre-promotion baseline: {path}')
    # Remove newer entry points in reverse order only in the isolated
    # build copy. Keep the original source and v1–v5 manifest pins intact.
    for module, patch in (('project57.rs', PROJECT_ENTRY), ('cover56.rs', COVER_ENTRY),
                          ('batch55.rs', BATCH_ENTRY)):
        (work / 'crates/optimize-cli/src' / module).unlink()
        apply_stage(work, inventory(work), patch,
                    {'crates/optimize-cli/src/main.rs', 'crates/optimize-cli/src/bin/oa.rs'}, reverse=True)
    (work / 'crates/optimize-cli/src/mps.rs').unlink()
    apply_stage(work, inventory(work), MPS, {'crates/optimize-cli/src/lib.rs'}, reverse=True)
    for name in RELEASE_ADDITIONS:
        (work / name).unlink()
    prior = apply_stage(work, inventory(work), RELEASE, RELEASE_FILES, reverse=True)
    original = apply_stage(work, prior, INTEGRATION, PRODUCT_FILES, reverse=True)
    for patch, allowed in reversed(STAGES.values()):
        original = apply_stage(work, original, patch, allowed, reverse=True)
    for path, expected in BASELINE.items():
        if original.get(path) != expected:
            raise ValueError(f'cannot reproduce the historical search baseline: {path}')
    return original


def build(directory, version='v1', with_defaults=False):
    if version not in STAGES:
        raise ValueError('Unknown candidate version')
    earlier = list(STAGES)[:list(STAGES).index(version)]
    if with_defaults and len(earlier) < 2:
        raise ValueError('The direct comparison requires at least the v3 build chain')
    directory = directory.resolve()
    directory.mkdir(parents=True, exist_ok=False)
    work = directory / 'source'
    original = original_sources(work, with_defaults)
    env = isolated_env(directory)
    env['CARGO_TARGET_DIR'] = str(directory / 'target')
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
    baseline = original
    for name in earlier:
        path, allowed = STAGES[name]
        baseline = apply_stage(work, baseline, path, allowed)
    if earlier:
        run(*command, '--bin', 'oa-solver-lab')
        defaults(earlier[-1])
    shutil.copy2(release / 'oa-solver-lab', directory / 'baseline')
    patch, allowed = STAGES[version]
    changed = apply_stage(work, baseline, patch, allowed)
    run('cargo', 'test', '--offline', '--locked', *(arg for suite in SUITES for arg in ('-p', suite)))
    run(*command, '--bin', 'oa-solver-lab')
    defaults(version)
    if inventory(work) != changed:
        raise ValueError('source changed during tests or build')
    shutil.copy2(release / 'oa-solver-lab', directory / 'candidate')
    manifest = {'version': version, 'patch_sha256': sha(patch), 'original': original, 'candidate': changed,
                'binaries': {name: sha(directory / name) for name in ('baseline', 'candidate', 'oa-check-all')}}
    if earlier:
        manifest.update(baseline=baseline, baseline_patch_sha256=sha(STAGES[earlier[-1]][0]))
        for name in earlier[:-1]:
            manifest[name + '_patch_sha256'] = sha(STAGES[name][0])
    if with_defaults:
        stages = ('product', earlier[-1], version)
        manifest['defaults'] = {f'{stage}-{name}': sha(directory / f'{stage}-{name}')
                                for stage in stages for name in ('oa', 'oa-solver-lab')}
    (directory / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--version', choices=list(STAGES), default='v1')
    parser.add_argument('--with-defaults', action='store_true',
                        help='also build product, predecessor and candidate CLI and lab executables')
    args = parser.parse_args()
    try:
        build(args.output, args.version, args.with_defaults)
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f'Search experiment build failed: {exc}\n')
