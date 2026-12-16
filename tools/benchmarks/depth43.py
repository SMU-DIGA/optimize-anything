"""Retrospective v43 component diagnostic. No parameter selection or promotion.

Download the seven OR-Library files with external43 --download before --replay
or --collect. --check only verifies the archived accounting.
"""
import argparse
import gzip
from fractions import Fraction as F
from pathlib import Path
from statistics import median
import sys
from time import monotonic

from . import external43 as panel, fresh39
from .peers import ROOT, decode, digest, encode, require
from .starts42 import count_runs

sys.path.insert(0, str(ROOT/'tools/rsi'))
from advance import check, search43, tree43

JOURNAL = 'depth-trials.jsonl.gz'
BASELINE = '2dd20c710f2d8150530e1458d22bf27db797c065015ef81f13020b8601f7fcd0'
GUARD = 30
STAGES = dict(single=dict(max_nodes=3, use_cuts=True, node_cuts=False),
              bare=dict(max_nodes=255, use_cuts=False, node_cuts=False),
              root=dict(max_nodes=251, use_cuts=True, node_cuts=False),
              feedback=dict(max_nodes=243, use_cuts=True, node_cuts=True))


def cases(cache):
    blob = (panel.PUBLIC/panel.JOURNAL).read_bytes()
    require(digest(blob) == BASELINE, 'Wrong public trials')
    models, samples, _, _, _ = panel.audit(blob, cache)
    data = panel.inputs(cache) if cache is not None else {}
    first = {}
    for line in gzip.decompress(blob).splitlines()[1:]:
        t = decode(line)
        if t['engine'] == 'v42' and t['repeat'] == 0:
            first[t['name']] = t['proof']['evidence']
    for model in models:
        name = model['name']
        baseline = panel.base.assess(samples[name, 'v42'])
        proof = first[name]
        costs = [F(r['objective']) for r in samples[name, 'v42']]
        require(costs[0] == costs[1] == baseline['upper'], 'Different v42 costs')
        cert = proof.get('cuts', {})
        initial = cert['rows'] if cert.get('kind') == 'residual_cover' else []
        meta = dict(name=name, group=model['group'], sha256=model['sha256'])
        yield meta, data.get(name), list(map(F, proof['point'])), initial, baseline['upper'], baseline['lower']


def collect(models):
    for meta, raw, point, initial, upper, _ in models:
        for key, flags in STAGES.items():
            p = check.read(raw)
            stats = {}
            end = monotonic()+GUARD
            with count_runs() as calls:
                improved, cert = search43.search(p, point.copy(), end, stats, **flags,
                                                initial=initial if flags['use_cuts'] else ())
            require(improved is None, 'Expected fixed incumbent')
            require(len(calls) == stats['lp_calls'], 'Unexpected solver work')
            require(monotonic()+0.2 < end, 'Time guard approached')
            value = tree43.verify(p, cert) if cert is not None else None
            require(value is not None and value <= upper, 'Unverified lower bound')
            yield encode(dict(meta, stage=key, stats=stats, cert=cert, lower=str(value)))+b'\n'


def verify(line, meta, raw, stage, upper):
    t = decode(line)
    s, cert, lower = t['stats'], t['cert'], F(t['lower'])
    require(line == encode(dict(meta, stage=stage, stats=s, cert=cert, lower=str(lower)))+b'\n',
            'Unexpected trial')
    flags = STAGES[stage]
    require(s['ran'] is True and s['stopped'] in ('complete', 'open', 'node_limit', 'proof_limit'),
            'Unexpected interruption')
    for field in ('splits', 'cuts', 'depth', 'lp_calls', 'nodes', 'feedback', 'rays'):
        require(type(s[field]) is int and s[field] >= 0, 'Bad work count')
    expected = s['nodes'] + 3*int(flags['use_cuts']) + 8*int(flags['node_cuts'])
    require(1 <= s['nodes'] <= flags['max_nodes'] and s['nodes'] <= s['lp_calls'] <= min(255, expected),
            'Excess search work')
    size, depth, cuts = panel.shape(dict(evidence=dict(cuts=cert)))
    require(0 < size <= s['nodes'] and depth <= s['depth'] and cuts <= s['cuts']
            and (flags['use_cuts'] or s['cuts'] == 0) and (flags['node_cuts'] or s['feedback'] == 0)
            and lower <= upper, 'Unexpected proof structure')
    if raw is not None:
        bundle = dict(format=check.SCHEMA, sha256=meta['sha256'],
                      evidence=dict(point=None, prices=None, cuts=cert))
        replay = check.replay(raw, bundle)
        require(replay['accepted'] and F(replay['global_bound']) == lower, 'Replayed endpoint changed')
    return lower, s


def gap(upper, lower):
    return 100*(upper-lower)/max(1, abs(upper))


def summary(rows):
    stats = dict(models=len(rows))
    for key in ('v42', *STAGES):
        gaps = [gap(r['upper'], r[key+'_lower']) for r in rows]
        stats[key] = dict(median_gap_pct=panel.base.pct(median(gaps)), optimal=gaps.count(0),
                          tight=sum(g <= 1 for g in gaps),
                          improved=sum(r[key+'_lower'] > r['v42_lower'] for r in rows))
        if key in STAGES:
            stats[key].update(calls=sum(r[key+'_lp_calls'] for r in rows),
                              max_calls=max(r[key+'_lp_calls'] for r in rows),
                              node_cap_hits=sum(r[key+'_stopped'] == 'node_limit' for r in rows))
    for a, b in (('root', 'single'), ('root', 'bare'), ('feedback', 'root')):
        stats[a+'_vs_'+b] = dict(wins=sum(r[a+'_lower'] > r[b+'_lower'] for r in rows),
                                 losses=sum(r[a+'_lower'] < r[b+'_lower'] for r in rows))
    return stats


def report(models, blob):
    lines = gzip.decompress(blob).splitlines(keepends=True)
    require(len(lines) == len(models)*len(STAGES), 'Wrong trial count')
    trials = iter(lines)
    rows = []
    for meta, raw, _, initial, upper, baseline in models:
        row = dict(meta, upper=upper, v42_lower=baseline, initial_cuts=len(initial),
                   v42_gap_pct=panel.base.pct(gap(upper, baseline)))
        for stage in STAGES:
            proposal, stats = verify(next(trials), meta, raw, stage, upper)
            lower = max(baseline, proposal)
            row[stage+'_proposed'] = proposal
            row[stage+'_lower'] = lower
            row[stage+'_gap_pct'] = panel.base.pct(gap(upper, lower))
            row.update({stage+'_'+k: stats[k] for k in ('lp_calls', 'nodes', 'depth', 'cuts', 'feedback', 'stopped')})
        rows.append(row)
    table = fresh39.csv_bytes(rows)
    info = dict(diagnostic_only=True, trials=len(lines), all=summary(rows), stages=STAGES,
                by_group={g: summary([r for r in rows if r['group'] == g]) for g in ('cap', 'gap', 'mknap')},
                sha256={JOURNAL: digest(blob), panel.JOURNAL: BASELINE, 'depth.csv': digest(table)},
                sources={Path(m.__file__).name: digest(Path(m.__file__).read_bytes())
                         for m in (sys.modules[__name__], search43, tree43)},
                guard_seconds=GUARD, note='Same v42 plan from repeat 0, retain the stronger of each proposal '
                    'and the weaker v42 lower bound. Counts are Highs.run calls. Budgets differ. '
                    'Root cut variants reuse v42 residual cover rows if available. '
                    'Search statistics count visited nodes, not just the exported proof.')
    return {'depth.csv': table, 'depth.json': panel.prior.formatted(info)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--check', action='store_true')
    mode.add_argument('--replay', action='store_true')
    mode.add_argument('--collect', type=Path)
    parser.add_argument('--cache', type=Path, default=panel.CACHE)
    args = parser.parse_args()
    models = list(cases(None if args.check else args.cache))
    if args.collect:
        blob = gzip.compress(b''.join(collect(models)), mtime=0)
        files = report(models, blob)
        args.collect.mkdir(parents=True, exist_ok=False)
        for name, raw in {JOURNAL: blob, **files}.items():
            (args.collect/name).write_bytes(raw)
    else:
        for name, raw in report(models, (panel.PUBLIC/JOURNAL).read_bytes()).items():
            require((panel.PUBLIC/name).read_bytes() == raw, 'Changed '+name)
    print('Verified 64 post-hoc lower-bound records on the 16 public models.')


if __name__ == '__main__':
    main()
