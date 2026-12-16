#!/usr/bin/env python3
"""Audit all scheduled cells, rehydrate each proof, optionally run oa-check-all."""
import argparse
from collections import defaultdict
import csv
from fractions import Fraction
import gzip
from io import StringIO
import json
from pathlib import Path
from random import Random
import re
from statistics import mean, median
import subprocess

import validation_scale as sweep
from registry import require

SUMMARY = 'scale-summary.csv'
PROOFS = 'scale-proofs.jsonl.gz'
# The published sweep predates the CLI integration. Only the reconstruction
# of its source inventory changed. Bind the old metadata and the new reader
# independently, keeping fresh runs tied to their actual measurement script.
PUBLISHED_META = '9f0908ce4327e6722b6116f1af3b88d3e00192b4b8ec47b678edc48660372769'
REBUILD_SCRIPT = '014fbea0aae07897e356e612f75fcf3214202f4cba747beceefb8ad0eb7bab76'


def audit_row(row, key, slot, model_hash, optimum):
    family, n, seed = key
    require(list(row.values())[:8] == list(map(str, (family, n, seed, model_hash, optimum, *slot))),
            'Model, reference or run order changed')
    us, vs = int(row['solve_us']), int(row['check_us'])
    claim, objective, h = (row[f] for f in ('outcome', 'objective', 'bundle_sha256'))
    require(0 < us and 0 <= vs, 'Invalid clock')
    require((us > sweep.LIMIT_MS*1000) == (claim == 'timeout'), 'Solver deadline mismatch')
    require((vs > sweep.VERIFY_MS*1000) == (claim == 'check_timeout'), 'Verifier deadline mismatch')
    if claim in sweep.run.LIMITS | {'timeout'}:
        require(not h and not vs and not objective, 'Unverified result')
        return
    require(re.fullmatch('[0-9a-f]{64}', h) and vs, 'Missing verifier run')
    if claim == 'check_timeout':
        require(not objective, 'Unchecked objective')
        return
    require(claim in (sweep.EXACT[family], 'exact_feasible'), 'Wrong proof type')
    delta = Fraction(objective)-Fraction(optimum)
    require(delta == 0 or (claim == 'exact_feasible' and (delta > 0 if family == 'qp' else delta < 0)),
            'Contradiction with independent optimum')


def read_trials(path):
    """Check the exact sequence, even when a missing cell is replaced by a duplicate."""
    groups = defaultdict(lambda: defaultdict(list))
    proofs = {}
    with path.open(newline='') as stream:
        reader = csv.DictReader(stream)
        require(reader.fieldnames == list(sweep.FIELDS), 'Wrong schema')
        previous = None
        for (key, slot), row in zip(sweep.design(), reader, strict=True):
            require(None not in row and None not in row.values(), 'Ragged journal')
            if key != previous:
                model, optimum = sweep.make(*key)
                model_hash = sweep.digest(sweep.encode(model))
                previous = key
            audit_row(row, key, slot, model_hash, optimum)
            groups[key][row['engine']].append(row)
            h = row['bundle_sha256']
            if h and row['outcome'] != 'check_timeout':
                record = (key, row['outcome'], row['objective'])
                require(proofs.setdefault(h, record) == record, 'Contradictory evidence')
    return groups, proofs


def cost_us(row):
    # Same denominator for every version, including timeouts and feasible-only results.
    return (int(row['solve_us']) if row['outcome'] == sweep.EXACT[row['family']]
            else 2000*sweep.LIMIT_MS)


def paired_interval(groups):
    """Resample paired models within each family × size, keeping their three trials together."""
    rng = Random(171923)
    strata = []
    for family, grid in sweep.GRIDS.items():
        for n in grid:
            values = []
            for seed in sweep.SEEDS:
                pair = groups[family, n, seed]
                values.append(tuple(sum(map(cost_us, pair[e])) for e in ('original', 'v4')))
            strata.append(values)
    a, b = (sum(pair[i] for group in strata for pair in group) for i in (0, 1))
    draws = []
    for _ in range(10000):
        x = y = 0
        for group in strata:
            for before, after in rng.choices(group, k=len(group)):
                x += before
                y += after
        draws.append(1-y/x)
    draws.sort()
    return dict(reduction=round(1-b/a, 6), low=round(draws[250], 6), high=round(draws[9749], 6))


def summarize(groups):
    rows = []
    for f, grid in sweep.GRIDS.items():
        for n in grid:
            pairs = [groups[f, n, s] for s in sweep.SEEDS]
            for engine in sweep.ENGINES:
                cells = [p[engine] for p in pairs]
                ok = sweep.EXACT[f]

                def complete(observations):
                    return len(observations) == 3 and all(x['outcome'] == ok for x in observations)

                def latency(observations):
                    return median(int(x['solve_us']) for x in observations)/1000

                solved = [complete(cell) for cell in cells]
                original = [complete(p['original']) for p in pairs]
                common = [latency(p[engine]) for p in pairs if all(complete(o) for o in p.values())]
                # One PAR-2 score per scheduled trial. No omission of slow failures.
                costs = [cost_us(x)/1000 for cell in cells for x in cell]
                rows.append(dict(family=f, n=n, engine=engine, models=len(cells), proven=sum(solved),
                                 gained=sum(b and not a for a, b in zip(original, solved)),
                                 lost=sum(a and not b for a, b in zip(original, solved)),
                                 timed_out=sum(any(x['outcome'].endswith('timeout') for x in cell)
                                               for cell in cells),
                                 common=len(common), median_common_ms=f'{median(common):.3f}' if common else '',
                                 par2_ms=f'{mean(costs):.3f}'))
    text = StringIO()
    w = csv.DictWriter(text, list(rows[0]), lineterminator='\n')
    w.writeheader()
    w.writerows(rows)
    return text.getvalue().encode()


def pack(directory, proofs):
    # Store only the changing parts. All models come from the deterministic grid.
    with gzip.GzipFile(filename=str(directory/PROOFS), mode='xb', mtime=0) as out:
        for h, (key, _, _) in proofs.items():
            raw = gzip.decompress((directory/'proofs'/h).read_bytes())
            require(sweep.digest(raw) == h, 'Bad stored bundle')
            bundle = json.loads(raw)
            del bundle['problem' if key[0] == 'qp' else 'model']
            out.write(sweep.encode([h, bundle])+b'\n')


def replay(directory, proofs, checker):
    with gzip.open(directory/PROOFS, 'rb') as stream:
        for (h, (key, claim, objective)), line in zip(proofs.items(), stream, strict=True):
            recorded, bundle = sweep.run.decode_json(line)
            require(recorded == h, 'Wrong proof order')
            bundle['problem' if key[0] == 'qp' else 'model'] = sweep.make(*key)[0]
            raw = sweep.encode(bundle)
            require(sweep.digest(raw) == h, 'Proof does not belong to this input')
            if checker:
                proc = subprocess.run([checker, '-'], input=raw, capture_output=True, timeout=60, check=True)
                result = sweep.run.decode_json(proc.stdout)
                require(result.get('accepted') is True and result.get('claim') == claim and
                        Fraction(result['objective']) == Fraction(objective), 'Rejected archived proof')


def audit(directory, create=False, checker=None, repeat=None):
    raw = (directory/'scale.json').read_bytes()
    meta = json.loads(raw)
    published = sweep.digest(raw) == PUBLISHED_META
    if directory.resolve() == sweep.PUBLIC.resolve():
        require(published, 'Published scale metadata changed')
    script = sweep.run.digest(sweep.__file__)
    require(meta['solver_ms'] == sweep.LIMIT_MS and meta['checker_ms'] == sweep.VERIFY_MS
            and meta['arguments'] == ['--rule', 'dantzig'] and meta['checker'] == sweep.CHECKER
            and script == (REBUILD_SCRIPT if published else meta['script']), 'Protocol changed')
    hashes = meta['binaries']
    require(set(hashes) == {*sweep.ENGINES.values(), sweep.CHECKER} and len(set(hashes.values())) == 4
            and all(re.fullmatch('[0-9a-f]{64}', x) for x in hashes.values()), 'Binary inventory')
    groups, proofs = read_trials(directory/'scale.csv')
    summary = summarize(groups)
    if create:
        pack(directory, proofs)
        (directory/SUMMARY).write_bytes(summary)
    require((directory/SUMMARY).read_bytes() == summary, 'Stale size curves')
    replay(directory, proofs, checker)
    if repeat:
        require((repeat/'scale.json').read_bytes() == (directory/'scale.json').read_bytes(),
                'Repeat must use the same binaries and protocol')
        rerun, other_proofs = read_trials(repeat/'scale.csv')
        require(other_proofs == proofs, 'Separate archives needed for different evidence')
        extra = {'scale-repeat.csv': (repeat/'scale.csv').read_bytes(),
                 'scale-repeat-summary.csv': summarize(rerun),
                 'scale-intervals.json': sweep.encode([paired_interval(g) for g in (groups, rerun)])+b'\n'}
        for name, data in extra.items():
            with (directory/name).open('xb') as out:
                out.write(data)
    elif directory.resolve() == sweep.PUBLIC.resolve() or (directory/'scale-repeat.csv').exists():
        again, repeat_proofs = read_trials(directory/'scale-repeat.csv')
        require(proofs == repeat_proofs, 'Reproduction has different proof content')
        require(summarize(again) == (directory/'scale-repeat-summary.csv').read_bytes(),
                'Stale repeat curves')
        intervals = [paired_interval(panel) for panel in (groups, again)]
        require(json.loads((directory/'scale-intervals.json').read_text()) == intervals,
                'Unreproducible paired intervals')
        print('Replication audit passed', intervals)
    print(f'{len(groups)} models, {len(proofs)} unique bundles. ' +
          ('Checked with oa-check-all.' if checker else 'Hashes only. Use --checker for proof replay.'))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--directory', type=Path, default=sweep.PUBLIC)
    parser.add_argument('--pack', action='store_true', help='Create the archive from a fresh collection')
    parser.add_argument('--repeat', type=Path, help='Attach a second sweep using the same proof set')
    parser.add_argument('--checker', type=Path, help='Path to a trusted oa-check-all executable')
    args = parser.parse_args()
    audit(args.directory, args.pack, args.checker, args.repeat)
