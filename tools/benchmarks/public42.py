"""Standalone v42 lower-bound study on the 97 earlier MIPLIB problems.

--collect NEW_DIRECTORY uses the frozen caches, highspy and one worker.
--check audits the archived journal, source hashes, endpoint and scoring tables.
--replay also reconstructs eligibility and verifies each certificate against
the original MPS bytes in artifacts/v39/blind and artifacts/gap/holdout.
"""
import argparse
from collections import Counter
from fractions import Fraction as F
import gzip
import json
from pathlib import Path
from statistics import median
import sys
from time import monotonic

from . import fresh39, fresh39_conflict, regression41
from .peers import ROOT, decode, digest, encode, require, table

sys.path.insert(0, str(ROOT/'tools/rsi'))
from advance import check, cover42, separate42

PUBLIC = ROOT/'docs/rsi-v42'
BASELINE = '1cda1443b09c1cca7616f2ea6bdf070c56c136e34bcc951de54ebd381c6013ce'
JOURNAL = 'public-trials.jsonl.gz'
BUDGET = 1.25
PANELS = ('prior42', 'dev55')


def models():
    path = regression41.PUBLIC/'regression.csv'
    fresh39.checked(path.read_bytes(), BASELINE)
    items = [m for m in table(path) if m['panel'] in PANELS]
    require(len(items) == len({m['sha256'] for m in items}) == 97, 'Changed input panel')
    return items


def screen(m):
    raw = regression41.original(m['panel'], m)
    if m['sha256'] == fresh39_conflict.DIGEST:
        require(fresh39_conflict.verify(raw), 'Changed decimal conflict')
        return 'reference_conflict', raw, None
    try:
        p = check.read(raw)
    except ValueError:
        require(m['v41_rejected'] == '1', 'Unexpected MPS rejection')
        return 'input_rejected', raw, None
    if all(p['integer']) or not any(p['integer']):
        return 'not_mixed', raw, None
    try:
        basis = cover42.Basis(p)
    except ValueError:
        return 'basis_limits', raw, None
    if not basis.link:
        return 'no_link', raw, None
    return 'eligible', raw, p


def bundle(m, proof):
    return dict(format=check.SCHEMA, sha256=m['sha256'], evidence=dict(point=None, prices=None, cuts=proof))


def replay(m, raw, proof):
    result = check.replay(raw, bundle(m, proof))
    require(result['accepted'] and result['claim'] == 'certified_lower_bound', 'Failed exact replay')
    return result['global_bound']


def collect():
    for m in models():
        status, raw, p = screen(m)
        elapsed = proof = bound = None
        if p is not None:
            start = monotonic()
            candidate = separate42.propose(p, start+BUDGET)
            elapsed = monotonic()-start
            if candidate is not None:
                proof = check.wire(candidate)
                bound = replay(m, raw, proof)
        yield dict(name=m['name'], sha256=m['sha256'], screen=status, seconds=elapsed,
                   proof=proof, bound=bound, proof_sha256=None if proof is None else digest(encode(proof)))


def evaluate(m, record, exact=False):
    state = record['screen']
    proof, seconds, value = (record[k] for k in ('proof', 'seconds', 'bound'))
    require(state in {'eligible', 'reference_conflict', 'not_mixed', 'input_rejected',
                      'basis_limits', 'no_link'}, 'Bad eligibility status')
    require((state == 'reference_conflict') == (m['reference_conflict'] == 'True')
            and (state == 'input_rejected') == (m['v41_rejected'] == '1'), 'Changed disposition')
    require(record == dict(name=m['name'], sha256=m['sha256'], screen=state, seconds=seconds,
                           proof=proof, bound=value,
                           proof_sha256=None if proof is None else digest(encode(proof))),
            'Changed model, order or certificate')
    eligible = state == 'eligible'
    if eligible:
        require(type(seconds) in (float, int) and seconds >= 0, 'Missing component duration')
    else:
        require(proof is None and seconds is None, 'Unexpected component run')
    require((value is None) == (proof is None), 'Unbacked bound')
    if exact:
        status, raw, _ = screen(m)
        require(state == status, 'Eligibility mismatch')
        if proof is not None:
            require(replay(m, raw, proof) == value, 'Claim mismatch')
    old = F(m['v41_lower']) if m['v41_lower'] else None
    upper = F(m['v41_upper']) if m['v41_upper'] else None
    ref = F(m['value']) if m['reference'] == 'opt' else None
    if proof is not None:
        require(proof.get('kind') == 'residual_cover' and str(F(value)) == value, 'Invalid proposal')
        for key in ('v40_upper', 'v41_upper'):
            require(not m[key] or F(value) <= F(m[key]), 'Exceeds checked incumbent')
        if ref is not None:
            require(F(value) <= ref + max(1, abs(ref))/10**6, 'Exceeds MIPLIB reference')
    # Late proposals, even if valid, do not earn credit. A lower bound
    # alone on a known infeasible model is not a scored improvement.
    chosen = old
    if not eligible:
        result = 'skipped'
    elif seconds > BUDGET:
        result = 'late'
    elif value is None:
        result = 'none'
    elif ref is None:
        result = 'known_infeasible'
    else:
        new = F(value)
        chosen = max(old, new) if old is not None else new
        result = ('first' if old is None else 'stronger' if new > old else
                  'weaker' if new < old else 'tie')
    before = after = ''
    if old is not None and upper is not None and ref is not None and state != 'reference_conflict':
        require(chosen <= upper, 'Negative gap')
        before, after = (str(100*(upper-b)/max(1, abs(upper))) for b in (old, chosen))
    return dict(panel=m['panel'], name=m['name'], sha256=m['sha256'], group=m['group'],
                reference=m['reference'], value=m['value'], screen=state, outcome=result,
                v41_upper=m['v41_upper'], v41_lower=m['v41_lower'], proposal=value or '',
                retained_lower=str(chosen) if chosen is not None else '',
                old_gap_pct=before, retained_gap_pct=after)


def summarize(rows):
    def gaps(group):
        pairs = [r for r in group if r['old_gap_pct']]
        def typical(key):
            return round(float(median(F(r[key]) for r in pairs)), 6) if pairs else None
        return dict(shared=len(pairs), before_pct=typical('old_gap_pct'),
                    after_pct=typical('retained_gap_pct'))
    pool = [r for r in rows if r['screen'] == 'eligible']
    return dict(models=len(rows), eligible=len(pool), disposition=Counter(r['screen'] for r in rows),
                proposals=sum(bool(r['proposal']) for r in rows),
                outcomes=Counter(r['outcome'] for r in rows), gap=gaps(rows), eligible_gap=gaps(pool),
                stronger=[r['name'] for r in pool if r['outcome'] == 'stronger'],
                added=[r['name'] for r in pool if r['outcome'] == 'first'])


def report(blob, exact=False):
    lines = gzip.decompress(blob).splitlines()
    population = models()
    require(len(lines) == len(population), 'Wrong journal size')
    rows = []
    for m, line in zip(population, lines, strict=True):
        record = decode(line)
        require(encode(record) == line, 'Changed serialization')
        rows.append(evaluate(m, record, exact))
    results = fresh39.csv_bytes(rows)
    info = dict(version='v42', diagnostic_only=True, seconds_per_call=BUDGET,
                method='One separate42.propose call per eligible model. No CLI rerun or speed ranking. '
                       'Keep v41 worst cost and the greater of its weakest bound and an on-time '
                       'replayed proposal. Compare median 100*(cost-bound)/max(1,abs(cost)) only on '
                       'previously bounded plans with a reference optimum. neos-1223462 remains '
                       'listed and unscored due to the exact decimal conflict. Reference tolerance '
                       '1e-6 times max(1,abs(reference)). Input and replay are outside the call cap.',
                source_sha256={Path(m.__file__).name: digest(Path(m.__file__).read_bytes())
                               for m in (cover42, separate42)},
                sha256={JOURNAL: digest(blob), 'public.csv': digest(results), 'v41/regression.csv': BASELINE},
                all=summarize(rows),
                panels={key: summarize([r for r in rows if r['panel'] == key]) for key in PANELS})
    return {'public.csv': results, 'public.json': (json.dumps(info, sort_keys=True, indent=2)+'\n').encode()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--collect', type=Path)
    mode.add_argument('--check', action='store_true')
    mode.add_argument('--replay', action='store_true')
    args = parser.parse_args()
    if args.collect:
        args.collect.mkdir(parents=True, exist_ok=False)
        blob = gzip.compress(b''.join(encode(r)+b'\n' for r in collect()), mtime=0)
        (args.collect/JOURNAL).write_bytes(blob)
        for name, content in report(blob, exact=True).items():
            (args.collect/name).write_bytes(content)
    else:
        blob = (PUBLIC/JOURNAL).read_bytes()
        require(digest(gzip.decompress(blob)) ==
                'c9bb6d5d78f89ac0a2bea62c2042bc2ad0d03da79e2ad52348c5ee8c7406cdf3',
                'Archived public results changed')
        for name, content in report(blob, exact=args.replay).items():
            require((PUBLIC/name).read_bytes() == content, 'Changed '+name)
    print('Verified v42 component audit on 97 historical MIPLIB problems')


if __name__ == '__main__':
    main()
