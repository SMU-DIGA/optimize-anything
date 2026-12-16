"""Retrospective v46/v47 diagnostics on v43 cases and analytic stress controls.

--check audits the archive plus generated models. --replay uses the v43 input
caches to replay every price with no numerical solver. --collect DIR needs
highspy 1.10.0 and writes a new, independently timed sample into DIR.
"""
import argparse
from collections import Counter
from fractions import Fraction as F
import gzip
from math import floor, inf
from pathlib import Path
from statistics import median
from time import perf_counter_ns

from . import fresh39, package43 as package, transfer42
from .peers import ROOT, decode, digest, encode, require
from advance import check, cuts, price46, repair47, search43, tree43
from milp import dual

PUBLIC = ROOT/'docs/rsi-v53'
JOURNAL = 'pricing-trials.jsonl.gz'
ARCHIVE = '1bc63eeae379b8fe76a484166ed89cf9a405f97a2d8ca2451308698c1881b4f2'
REPEATS = 6


def control(n, scale, boxed):
    """Coupled 2x2 blocks with a common binary variable and known optimum."""
    p = dict(cost=[1, -1]*(n//2)+[-5], lower=[-10 if boxed else None]*n+[0],
             upper=[10 if boxed else None]*n+[1], integer=[False]*n+[True],
             offset=F(-3, 8), rows=[])
    opt = p['offset'] - 5
    for j in range(0, n, 2):
        a, x = scale+j % 8, 1 + (j//2) % 3
        # y = (+1/a, -1/a). Subtraction gives x_j - x_{j+1} = 2*x
        # regardless of z. Hence z=1 and (+x, -x) attain the lower bound.
        for i, sign in ((j, 1), (j+1, -1)):
            b = sign*a*x + 1
            p['rows'].append((b, {i: a+1, i ^ 1: 1, n: 1}, b))
        opt += 2*x
    return p, opt


def cases(exact):
    data = gzip.decompress((package.ext.PUBLIC/package.JOURNAL).read_bytes())
    require(digest(data) == package.ARCHIVE, 'Changed v43 price source')
    for line, (panel, meta, raw) in zip(data.splitlines(), package.inputs(exact), strict=True):
        t = decode(line)
        identity = dict(panel=panel, name=meta['name'], sha256=meta['sha256'])
        require(all(t[k] == v for k, v in identity.items()), 'Wrong v43 model')
        if raw is not None:
            require(digest(raw) == t['sha256'], 'Mismatched input')
        cert = t['proof']['evidence'].get('cuts') or {}
        yield identity, check.read(raw) if raw is not None else None, cert, None
    for n in (32, 512):
        for scale in (3, 1000003):
            for boxed in (False, True):
                p, optimum = control(n, scale, boxed)
                label = 'box' if boxed else 'free'
                identity = dict(panel='control', name=f'{label}-{n}-{scale}', sha256=None)
                yield identity, p, {}, optimum


def queries(p, root):
    for key in ('price', 'ray'):
        if key in root:
            yield p, root[key], key == 'ray'
    if 'split' in root:
        j, k, left, right = root['split']
        a, b = cuts.children(p, int(j), int(k)) if p is not None else (None, None)
        yield from queries(a, left)
        yield from queries(b, right)


def timed_prices(p, cert, repeats):
    if cert.get('kind') != 'branch_cut':
        return
    q = tree43.extend(p, cert['rows'])
    calls = list(queries(q, cert['root']))
    runs = dict(v43=[], v46=[])
    expected = None
    for i in range(repeats):
        for label in (('v46', 'v43') if i % 2 else ('v43', 'v46')):
            start = perf_counter_ns()
            price = tree43.priced if label == 'v43' else price46.Pricer(q).priced
            values = [price(*call) for call in calls]
            runs[label].append(perf_counter_ns()-start)
            if expected is None:
                expected = values
            require(values == expected, 'Different single-box endpoint')
    return dict(ns=runs, values_sha256=digest(encode(list(map(str, expected)))))


def bound(p, sparse):
    if sparse is None:
        return
    try:
        return str(tree43.priced(p, sparse))
    except ValueError:
        return


def sparse(y):
    return [[str(i), str(v)] for i, v in enumerate(y) if v] if y is not None else None


def split(p, x):
    choices = [(abs(v-round(v)), -j, floor(v)) for j, (v, flag) in
               enumerate(zip(x, p['integer'], strict=True)) if flag and abs(v-round(v)) > 1e-7
               and (p['lower'][j] is None or p['lower'][j] <= floor(v))
               and (p['upper'][j] is None or p['upper'][j] >= floor(v)+1)]
    if choices:
        _, neg_j, k = max(choices)
        return [-neg_j, k]


def measure(p):
    import highspy
    h = highspy.Highs()
    require(h.version() == '1.10.0', 'Unexpected LP proposer')
    for key, value in [('output_flag', False), ('threads', 1), ('parallel', 'off'),
                       ('solver', 'simplex'), ('presolve', 'off')]:
        require(h.setOptionValue(key, value) == highspy.HighsStatus.kOk, 'Unsupported option')
    require(h.passModel(dual._relaxation(p, None)) != highspy.HighsStatus.kError, 'Bad LP')
    require(h.run() != highspy.HighsStatus.kError, 'LP solve failed')
    if h.getModelStatus() == highspy.HighsModelStatus.kInfeasible:
        return dict(status='infeasible'), None
    sol, basis = h.getSolution(), h.getBasis()
    require(h.getModelStatus() == highspy.HighsModelStatus.kOptimal and basis.valid and sol.dual_valid,
            'No LP optimum with basis')
    state = highspy.HighsBasisStatus.kBasic
    seed = search43._sparse(p, sol.row_dual)
    initial = bound(p, seed)
    lower = F(initial) if initial is not None else None
    # Give the old repair every basis, including already-priced fractional nodes.
    legacy = sparse(dual._basis_prices(p, basis, inf))
    scaled = None
    if initial is None:
        scaled = sparse(dual._rescale(p, dual._rationalize(p['rows'], sol.row_dual)))
    start = perf_counter_ns()
    candidate = repair47.propose(p, h, seed, lower, inf)
    elapsed = perf_counter_ns()-start
    prices = dict(direct=seed, basis=legacy, scaled=scaled, repaired=candidate)
    record = dict(status='optimal', lp=h.getObjectiveValue(), ns=elapsed, prices=prices,
                  lower={k: bound(p, v) for k, v in prices.items()},
                  basic=[j for j, s in enumerate(basis.col_status) if s == state],
                  active=[i for i, s in enumerate(basis.row_status) if s != state])
    return record, split(p, sol.col_value)


def collect():
    for meta, p, cert, _ in cases(True):
        timing = timed_prices(p, cert, REPEATS)
        root, branch = measure(p)
        children = [measure(q)[0] for q in cuts.children(p, *branch)] if branch else []
        yield encode(dict(meta, timing=timing, root=root, split=branch, children=children))+b'\n'


def audit_timing(meta, p, cert, timing):
    if cert.get('kind') != 'branch_cut':
        require(timing is None, 'Unexpected price workload')
        return
    calls = list(queries(None, cert['root']))
    if p is not None:
        actual = timed_prices(p, cert, 1)
        require(actual['values_sha256'] == timing['values_sha256'], 'Archived values changed')
    ns = timing['ns']
    require(set(ns) == {'v43', 'v46'} and all(len(seq) == REPEATS and
            all(type(x) is int and x > 0 for x in seq) for seq in ns.values()), 'Bad paired timings')
    a, b = (median(ns[k]) for k in ('v43', 'v46'))
    return dict(meta, calls=len(calls), rays=sum(ray for _, _, ray in calls),
                v43_ns=a, v46_ns=b, speedup=round(a/b, 4), values_sha256=timing['values_sha256'])


def audit_box(meta, tag, p, run, optimum):
    status = run['status']
    row = dict(meta, box=tag, lp_status=status, lp=None, basic=None, direct=None, basis=None,
               scaled=None, repaired=None, legacy_best=None, v47_best=None, repair_us=None,
               vs_direct=None, vs_legacy=None, analytic_optimum=optimum)
    if status == 'infeasible':
        # This is a floating LP status, never an exact refutation.
        require(tag != 'root' and run == {'status': 'infeasible'}, 'Unexpected infeasible LP')
        return row
    lo, y = run['lower'], run['prices']
    require(status == 'optimal' and set(lo) == set(y) == {'direct', 'basis', 'scaled', 'repaired'}
            and run['ns'] > 0 and (y['repaired'] is None) == (lo['repaired'] is None), 'Bad repair')
    v = {k: F(value) if value is not None else -inf for k, value in lo.items()}
    require(lo['repaired'] is None or v['repaired'] > v['direct'], 'Non-improving repair')
    if p is not None:
        require({k: bound(p, a) for k, a in y.items()} == lo, 'Endpoint does not replay')
        basic, active = set(run['basic']), set(run['active'])
        require(basic <= set(range(len(p['cost']))) and active <= set(range(len(p['rows'])))
                and len(basic) == len(active), 'Malformed basis')
        proposal = repair47._correct(p, basic, active, y['direct'], v['direct'], inf)
        require(proposal == y['repaired'], 'Changed exact basis reconstruction')
    legacy = max(v['direct'], v['basis'], v['scaled'])
    repaired = max(v['direct'], v['repaired'])
    if optimum is not None:
        require(legacy <= optimum == repaired, 'Missed analytic control')

    def change(a):
        if a == repaired:
            return 'absent' if repaired == -inf else 'tie'
        if a > repaired:
            return 'loss'
        return 'new' if a == -inf else 'win'

    row.update(lo, lp=run['lp'], basic=len(run['basic']), repair_us=run['ns']/1000,
               legacy_best=legacy if legacy != -inf else None,
               v47_best=repaired if repaired != -inf else None,
               vs_direct=change(v['direct']), vs_legacy=change(legacy))
    return row


def timing_summary(rows):
    old, new = (sum(r[k] for r in rows) for k in ('v43_ns', 'v46_ns'))
    return dict(trees=len(rows), calls=sum(r['calls'] for r in rows), rays=sum(r['rays'] for r in rows),
                v43_ms=round(old/1e6, 3), v46_ms=round(new/1e6, 3), speedup=round(old/new, 4),
                faster=sum(r['v46_ns'] < r['v43_ns'] for r in rows))


def repair_summary(rows):
    ok = [r for r in rows if r['lp_status'] == 'optimal']
    return dict(boxes=len(rows), optimal_lp=len(ok), median_repair_us=round(median(r['repair_us'] for r in ok), 4),
                finite={k: sum(r[k] is not None for r in ok) for k in ('direct', 'legacy_best', 'v47_best')},
                vs_direct=Counter(r['vs_direct'] for r in ok), vs_legacy=Counter(r['vs_legacy'] for r in ok),
                changes=[r['name']+'/'+r['box'] for r in ok if r['vs_legacy'] not in ('tie', 'absent')])


def report(blob, exact=False, *, pinned=True):
    data = gzip.decompress(blob)
    require(not pinned or digest(data) == ARCHIVE, 'Changed pricing archive')
    timing, bounds = [], []
    for line, (meta, p, cert, optimum) in zip(data.splitlines(), cases(exact), strict=True):
        row = decode(line)
        require(all(row[k] == v for k, v in meta.items()), 'Wrong pricing case')
        trial = audit_timing(meta, p, cert, row['timing'])
        if trial is not None:
            timing.append(trial)
        bounds.append(audit_box(meta, 'root', p, row['root'], optimum))
        branch = row['split']
        children = cuts.children(p, *branch) if p is not None and branch else (None, None)
        require((branch is None) == (optimum is not None), 'Changed fractional roots')
        for side, box, run in zip(('left', 'right') if branch else (), children if branch else (),
                                  row['children'], strict=True):
            bounds.append(audit_box(meta, side, box, run, None))
    files = {'pricing46.csv': fresh39.csv_bytes(timing), 'pricing47.csv': fresh39.csv_bytes(bounds)}
    history = [r for r in bounds if r['panel'] != 'control']
    controls = [r for r in bounds if r['panel'] == 'control']
    info = dict(
        diagnostic_only=True, package43_uncompressed_sha256=package.ARCHIVE, repeats=REPEATS,
        v46=dict(all=timing_summary(timing),
                 **{p: timing_summary([r for r in timing if r['panel'] == p]) for p in package.PANELS}),
        v47=dict(history=repair_summary(history), controls=repair_summary(controls),
                 roots=repair_summary([r for r in history if r['box'] == 'root']),
                 children=repair_summary([r for r in history if r['box'] != 'root']),
                 control_optima={k: sum(r[k] == r['analytic_optimum'] for r in controls)
                                 for k in ('legacy_best', 'v47_best')}),
        sha256={JOURNAL: digest(blob), **{k: digest(v) for k, v in files.items()}},
        note='v46 compares exact single-box pricing on the same exported trees. '
             'Timings sum per-tree medians including a cold pricer each repeat. '
             'v47 compares independent LP box prices with no incumbent or inherited bound. '
             'HiGHS 1.10.0 simplex, one thread, presolve off. No end-to-end solver comparison.')
    return dict(files, **{'pricing.json': transfer42.formatted(info)})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--check', action='store_true')
    mode.add_argument('--replay', action='store_true')
    mode.add_argument('--collect', type=Path)
    args = parser.parse_args()
    if args.collect:
        blob = gzip.compress(b''.join(collect()), mtime=0)
        files = {JOURNAL: blob, **report(blob, True, pinned=False)}
        args.collect.mkdir(parents=True, exist_ok=True)
        for name, contents in files.items():
            with (args.collect/name).open('xb') as stream:
                stream.write(contents)
    else:
        for name, contents in report((PUBLIC/JOURNAL).read_bytes(), args.replay).items():
            require((PUBLIC/name).read_bytes() == contents, 'Changed '+name)
    print('Checked v46 price workloads and v47 root, branch and analytic controls.')


if __name__ == '__main__':
    main()
