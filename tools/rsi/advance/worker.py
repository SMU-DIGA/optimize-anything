"""Optional sparse MPS backend. Only original bytes and run options enter the worker."""
from fractions import Fraction
from hashlib import sha256
import json
import sys
from time import monotonic
from advance import check


def solve(raw, start, hybrid=False, trace=False):
    p = check.read(raw)
    discrete = any(p['integer'])
    end = start + 8.7
    stages = {}
    def record(stage, proof):
        if trace:
            stages[str(stage)] = (round(monotonic() - start, 6), proof)
    if not discrete:
        from advance import lp
        proof = lp.solve(p, end, 25, record)
        record(25, proof)
    else:
        from advance import mip, packing, cuts, restore, intensify, distance
        proof = mip.solve(p, end, 28, record)
        if not proof.get('point') and proof.get('prices') is None and not proof.get('bound17'):
            proof = None
        record(28, proof)
        point = list(map(Fraction, proof['point'])) if proof and proof['point'] is not None else None
        def offer(candidate):
            nonlocal proof, point
            from milp.verify import objective
            if candidate is None:
                return
            try:
                value = objective(p, candidate)
            except ValueError:
                return
            if point is not None and value >= objective(p, point):
                return
            tokens = list(map(str, candidate))
            if max(map(len, tokens)) <= 2048:
                proof = dict(proof or {'prices': None}, point=tokens)
                point = candidate
        offer(packing.improve(p, point, min(end, monotonic()+1.1)))
        record(29, proof)
        proof = cuts.improve(p, proof, min(end, monotonic()+0.75))
        record(30, proof)
        if point is None:
            offer(restore.restore(p, min(end, monotonic()+1.0)))
        record(32, proof)
        offer(intensify.improve(p, point, min(end, monotonic()+1.3)))
        record(33, proof)
        cert = distance.propose(p, min(end, monotonic()+0.65))
        if cert is not None:
            _, bound = check.canonical(p, proof) if proof else (None, None)
            stronger = distance.verify(p, cert)
            if bound is None or stronger > bound:
                proof = dict(proof or {'point': None, 'prices': None}, cuts=cert)
            if point is None or check.canonical(p, proof)[0] > stronger:
                offer(distance.point(p, cert, end))
        record(34, proof)
        if hybrid:
            from advance import hybrid as extra
            incumbent, bound = check.canonical(p, proof) if proof else (None, None)
            if incumbent is None or incumbent != bound:
                offer(extra.improve(p, point, end))
            record('hybrid', proof)
    if proof is not None:
        status = check.report(p, proof)
        bundle = dict(format=check.SCHEMA, sha256=sha256(raw).hexdigest(), evidence=check.wire(proof))
    else:
        status = dict(accepted=False, claim='no_claim', kernel_formally_verified=False)
        bundle = None
    answer = dict(result=dict(status=status['claim'], algorithm='sparse_mps',
                              proposal='highs_mip' if discrete and hybrid else 'continuous_lp',
                              **{k:v for k,v in status.items() if k not in ('accepted','claim')}),
                  verification={k:status[k] for k in ('accepted','claim','kernel_formally_verified')},
                  bundle=bundle)
    if trace:
        # Reuse the final witness by reference instead of copying long rationals.
        answer['stages'] = {k:[t, 'final' if v == proof else check.wire(v)] for k,(t,v) in stages.items()}
    return answer


def main(start):
    operation, mode, trace = sys.argv[1:4]
    stream = sys.stdin.buffer
    cert = None
    if operation == 'verify':
        size = int(stream.readline())
        cert = json.loads(stream.read(size), object_pairs_hook=check.unique)
    raw = stream.read()
    if operation == 'verify':
        answer = check.replay(raw, cert)
    else:
        answer = solve(raw, start, mode == 'hybrid', trace == 'trace')
    print(json.dumps(answer, allow_nan=False, separators=(',', ':')))
